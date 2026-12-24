"""C16: la sesión del encuestador. El latido, los cierres automáticos, el cierre desde la sala y
la pausa por una llamada entregada a nadie.

El latido llega por el WebSocket de la sala (services/sala) y se guarda en invoke.latido, que no es
un hecho; con él la base detecta también la inactividad de C99 (invoke.registrar_latido), que sí lo
es. Quién se cierra y a qué hora lo decide la base (invoke.sesiones_vencidas); el único que lo
pregunta es el bucle del pacer, que corre en una sola instancia. Un cierre es siempre la misma
secuencia de hechos: el caso vuelve a la cola sin intento, se cuelga lo que haya que colgar y se
registra sesion_finalizada con el motivo, el autor y la hora real.
"""
from __future__ import annotations

import datetime as dt

from .. import db
from ..enrutador import ErrorHttp, Usuario

# Cierres que el encuestador no hizo: el caso vuelve aunque tenga una llamada, la llamada se cuelga,
# y al volver a entrar se le dice por qué. El motivo con que el caso vuelve a la cola, por cada uno.
AJENOS = {"supervisor": "cierre_supervisor", "sin_latido": "sin_latido", "inactividad": "inactividad",
          # C19: desactivar al usuario, y pausar o cerrar el estudio. Al pausar o cerrar no se corta una
          # llamada en curso: esa sesión se cierra recién cuando el encuestador clasifica.
          "desactivado": "usuario_desactivado", "estudio_pausado": "estudio_pausado",
          "estudio_cerrado": "estudio_cerrado",
          # C56: quitarlo de la lista de encuestadores del estudio en el que está trabajando.
          "quitado_del_estudio": "encuestador_fuera_del_estudio"}

# El motivo del cierre según el estado al que pasó el estudio.
POR_ESTADO = {"pausado": "estudio_pausado", "cerrado": "estudio_cerrado"}


def latir(cur, participante_id: int, sin_interaccion_s: float | None) -> str | None:
    """El latido del navegador: está vivo, y la última interacción fue hace tantos segundos.
    La última interacción no retrocede: otra pestaña quieta no borra la actividad de esta.

    C99: la base detecta además el tramo inactivo (invoke.registrar_latido) y lo escribe como hecho, con
    la pausa automática y su vuelta. Devuelve el evento de inactividad que escribió, o None."""
    s = max(0.0, min(float(sin_interaccion_s or 0), 86400.0))
    return db.uno(cur, "SELECT invoke.registrar_latido(%s, %s) AS r", (participante_id, s))["r"]


def cerrar(cur, participante_id: int, motivo: str, *, autor: str | None = None,
           ocurrido_en: dt.datetime | None = None) -> dict | None:
    """Cierra la sesión abierta del participante. None si no tenía.

    Si la cerró él («cierre», «nueva_sesion»), un caso con una llamada sigue siendo suyo: lo tiene
    que clasificar al volver. Si no (AJENOS), el caso vuelve a la cola igual, sin contar intento (el
    intento se cuenta al clasificar), y la llamada en curso se cuelga.
    """
    pe = db.uno(cur, "SELECT * FROM invoke.participante_estado WHERE participante_id = %s", (participante_id,))
    if not pe or pe["estado"] == "desconectado":
        return None
    ajeno = motivo in AJENOS
    datos: dict = {"sesion_id": str(pe["sesion_id"]) if pe.get("sesion_id") else None, "motivo": motivo}
    for caso in db.todos(cur, "SELECT caso_id, estado FROM invoke.caso_estado WHERE asignado_a = %s", (participante_id,)):
        if caso["estado"] == "asignado" or ajeno:
            # Con la hora del cierre, como la sesion_finalizada: el vencimiento cierra en el último latido, y
            # con él el tramo inactivo que el caso liberado termina (C99, criterio 8).
            db.evento(cur, "caso_liberado", caso_id=caso["caso_id"], participante_id=participante_id, autor=autor,
                      datos={"motivo": AJENOS.get(motivo, motivo)}, ocurrido_en=ocurrido_en)
            datos["caso_devuelto"] = caso["caso_id"]
            if caso["estado"] == "en_llamada" and not pe.get("llamada_id"):
                datos["intento_sin_clasificar"] = True
    if ajeno and pe.get("llamada_id"):
        cur.execute("INSERT INTO invoke.comando_telefonia (tipo, llamada_id, autor) VALUES ('colgar', %s, %s)",
                    (pe["llamada_id"], autor or "sistema"))
        datos["llamada_colgada"] = str(pe["llamada_id"])
    if pe.get("canal_audio"):
        cur.execute("INSERT INTO invoke.comando_telefonia (tipo, participante_id, datos) VALUES ('colgar', %s, %s)",
                    (participante_id, db.Jsonb({"canal": pe["canal_audio"]})))
    db.evento(cur, "sesion_finalizada", estudio_id=pe.get("estudio_id"), participante_id=participante_id,
              autor=autor, datos=datos, ocurrido_en=ocurrido_en)
    return datos


def vencidas(cur, sin_latido_s: float, inactividad_s: float) -> list[dict]:
    """Las sesiones que hay que cerrar ahora, con su motivo y la hora real del cierre."""
    return db.todos(cur, """SELECT * FROM invoke.sesiones_vencidas(make_interval(secs => %s), make_interval(secs => %s))""",
                    (sin_latido_s, inactividad_s))


def cerrar_vencidas(sin_latido_s: float, inactividad_s: float) -> list[dict]:
    """Lo corre el pacer cada 30 s, para todos los estudios. Cada cierre en su transacción: uno que
    falla no frena a los demás, y se vuelve a mirar si sigue vencido antes de cerrar."""
    with db.transaccion() as cur:
        candidatos = vencidas(cur, sin_latido_s, inactividad_s)
    cerrados = []
    for c in candidatos:
        with db.transaccion() as cur:
            ahora = {f["participante_id"]: f for f in vencidas(cur, sin_latido_s, inactividad_s)}
            f = ahora.get(c["participante_id"])
            if f and cerrar(cur, f["participante_id"], f["motivo"], autor="pacer", ocurrido_en=f["cerrada_en"]) is not None:
                cerrados.append(f)
    return cerrados


def marcar_no_atendidas(cur, estudio_id: int, segundos: float) -> list[int]:
    """Power y predictivo: una llamada que el discador entregó a un puesto que no interactuó en los
    `segundos` siguientes lo pasa a pausa (motivo no_atendio), para que no le entreguen otra. La
    llamada sigue en el puesto: la persona ya está en línea."""
    filas = db.todos(cur, """
        SELECT pe.participante_id FROM invoke.participante_estado pe
        LEFT JOIN invoke.latido l ON l.participante_id = pe.participante_id
        WHERE pe.estudio_id = %s AND pe.estado = 'en_llamada' AND pe.llamada_id IS NOT NULL
          AND pe.desde < clock_timestamp() - make_interval(secs => %s)
          AND COALESCE(l.interaccion_en, '-infinity') < pe.desde
          AND EXISTS (SELECT 1 FROM invoke.evento o WHERE o.llamada_id = pe.llamada_id
                        AND o.tipo = 'llamada_originada' AND o.participante_id IS NULL)""", (estudio_id, segundos))
    for f in filas:
        db.evento(cur, "estado_participante", estudio_id=estudio_id, participante_id=f["participante_id"], autor="pacer",
                  datos={"estado": "pausa", "motivo": "no_atendio"})
    return [f["participante_id"] for f in filas]


def cerrar_desde_sala(cur, u: Usuario, participante_id: int) -> dict:
    """P0: «Cerrar sesión» en la tarjeta del puesto. Queda registrado quién la cerró."""
    datos = cerrar(cur, participante_id, "supervisor", autor=u.uid)
    if datos is None:
        raise ErrorHttp(409, "ese puesto no tiene una sesión abierta")
    return datos


def ultimo_cierre(cur, participante_id: int) -> dict | None:
    """El cierre que el encuestador no hizo, si todavía no volvió a abrir sesión: motivo y hora."""
    f = db.uno(cur, """
        SELECT f.ocurrido_en AS cerrada_en, f.datos ->> 'motivo' AS motivo, u.nombre AS cerrada_por
        FROM invoke.evento f LEFT JOIN invoke.usuario u ON u.uid = f.autor
        WHERE f.participante_id = %s AND f.tipo = 'sesion_finalizada'
          AND NOT EXISTS (SELECT 1 FROM invoke.evento i WHERE i.participante_id = f.participante_id
                            AND i.tipo = 'sesion_iniciada' AND i.id > f.id)
        ORDER BY f.id DESC LIMIT 1""", (participante_id,))
    if not f or f["motivo"] not in AJENOS:
        return None
    return f


def datos_evento(cur, evento_id: int) -> dict:
    """Lo que la sala le agrega al aviso de un cierre o una pausa: el aviso de la base no trae datos."""
    f = db.uno(cur, "SELECT datos, ocurrido_en FROM invoke.evento WHERE id = %s", (evento_id,))
    return {"datos": f["datos"], "ocurrido_en": f["ocurrido_en"]} if f else {}


def tiene_llamada(cur, participante_id: int) -> bool:
    """Una llamada en curso, o una que terminó y todavía no se clasificó, o una entrevista. No mira
    `llamada_id`: el puesto cuelga después de clasificar, y hasta que Asterisk lo informa la llamada
    sigue anotada aunque ya no haya nada que hacer con ella."""
    pe = db.uno(cur, "SELECT estado FROM invoke.participante_estado WHERE participante_id = %s", (participante_id,))
    if pe and pe["estado"] in ("en_llamada", "clasificando"):
        return True
    return db.uno(cur, """SELECT 1 FROM invoke.caso_estado WHERE asignado_a = %s AND estado = 'en_llamada'""",
                  (participante_id,)) is not None


def cerrar_por_estudio(cur, estudio_id: int, estado: str, autor: str) -> dict:
    """C19, R19.3: pausar o cerrar un estudio saca de él a quien estaba trabajando, con el mismo
    cierre de C16. Quien tiene una llamada (en curso o sin clasificar) la termina y la clasifica:
    su sesión se cierra en ese momento (estacion.cerrar_si_no_activo). Las sesiones de escucha de
    la consola no se tocan."""
    motivo = POR_ESTADO[estado]
    cerradas, en_llamada = [], []
    for f in db.todos(cur, """
            SELECT pe.participante_id FROM invoke.participante_estado pe
            LEFT JOIN invoke.latido l ON l.participante_id = pe.participante_id
            WHERE pe.estudio_id = %s AND pe.estado <> 'desconectado' AND NOT COALESCE(l.escucha, false)
            ORDER BY pe.participante_id""", (estudio_id,)):
        pid = f["participante_id"]
        if tiene_llamada(cur, pid):
            en_llamada.append(pid)
        elif cerrar(cur, pid, motivo, autor=autor) is not None:
            cerradas.append(pid)
    return {"cerradas": cerradas, "en_llamada": en_llamada}


def cerrar_quitados(cur, estudio_id: int, uids: list[str], autor: str) -> dict:
    """C56, R56.4: quitar a un encuestador del estudio en el que trabaja lo saca como pausar el
    estudio, pero solo a él. Quien tiene una llamada la termina y la clasifica, y se cierra entonces
    (estacion.cerrar_si_no_activo). El supervisor y el administrador no necesitan estar asignados:
    no se tocan."""
    cerradas, en_llamada = [], []
    for f in db.todos(cur, """
            SELECT pe.participante_id FROM invoke.participante_estado pe
            JOIN invoke.participante p ON p.id = pe.participante_id
            JOIN invoke.usuario u ON u.uid = p.usuario_uid
            WHERE pe.estudio_id = %s AND pe.estado <> 'desconectado' AND u.uid = ANY(%s)
              AND NOT invoke.participante_habilitado(pe.participante_id, %s)
            ORDER BY pe.participante_id""", (estudio_id, list(uids), estudio_id)):
        pid = f["participante_id"]
        if tiene_llamada(cur, pid):
            en_llamada.append(pid)
        elif cerrar(cur, pid, "quitado_del_estudio", autor=autor) is not None:
            cerradas.append(pid)
    return {"cerradas": cerradas, "en_llamada": en_llamada}
