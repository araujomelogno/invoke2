"""C18b: el supervisor asigna casos y administra las agendas desde la sala; el encuestador ve las
suyas (R18.4, R18.5, R18.7 y R18.8 de
specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).

C21 a C23 (specs/INVOKE 2 — C21 y C22 cuota llena y guía desactivada en casos reservados y agenda.md):
la búsqueda y el listado dicen qué casos no se van a entregar (fuera de cuota, guía desactivada), la
clase de cada agenda (hard o soft) y las hard que hay que rescatar.

Las reglas viven en la base (0023 y 0024): quién puede reservar, para quién, la exclusividad, el
fin de la exclusividad y la liberación. Acá se busca, se lista y se llama a esas funciones.
"""
from __future__ import annotations

import psycopg

from .. import db
from ..enrutador import ErrorHttp, Usuario

HUERFANA_MIN = 30  # R18.8: una reserva de alguien no conectado cuya ventana empieza antes de esto
POR_EMPEZAR_MIN = 30  # R23.4: una hard cuya ventana empieza antes de esto está «por empezar»
LIMITE_BUSQUEDA = 20


def _estudio(cur, estudio_id: int) -> dict:
    e = db.uno(cur, "SELECT id, codigo, nombre, estado, modo_discado, zona_horaria FROM invoke.estudio WHERE id = %s",
               (estudio_id,))
    if not e:
        raise ErrorHttp(404, "estudio inexistente")
    return e


_CASO = """
    SELECT c.id AS caso_id, c.identificador, ce.estado, ce.intentos, ce.motivo_cierre,
           ce.agenda_desde, ce.agenda_hasta, ce.reserva_hasta, ce.reserva_origen,
           dt.etiqueta AS ultima_disp_tel, de.etiqueta AS ultima_disp_enc,
           pa.nombre AS abierto_por, pr.nombre AS reservado_para, ce.reservado_para AS reservado_para_id,
           invoke.caso_tiene_telefono(c.id, false) AS tiene_telefono,
           invoke.cuota_que_excluye(c.id, (SELECT invoke.cuotas_pool_llenas_detalle(c.estudio_id))) AS fuera_de_cuota,
           g.activa AS guia_activa, g.nombre AS guia,
           -- C105, R105.1: el principal primero, con su rótulo y quién agregó cada secundario.
           coalesce((SELECT jsonb_agg(jsonb_build_object(
                        'numero', t.numero, 'principal', t.principal,
                        'agregado_por', t.agregado_por, 'agregado_por_nombre', u.nombre,
                        'lista_negra', EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado))
                        ORDER BY t.principal DESC, t.orden, t.id)
                     FROM invoke.telefono t LEFT JOIN invoke.usuario u ON u.uid = t.agregado_por
                     WHERE t.caso_id = c.id), '[]') AS telefonos
    FROM invoke.caso c
    JOIN invoke.caso_estado ce ON ce.caso_id = c.id
    JOIN invoke.estudio e ON e.id = c.estudio_id
    JOIN invoke.guia g ON g.id = c.guia_id
    LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = e.version_diccionario AND dt.codigo = ce.ultima_disp_tel
    LEFT JOIN invoke.disposicion_encuesta de ON de.version_diccionario = e.version_diccionario AND de.codigo = ce.ultima_disp_enc
    LEFT JOIN invoke.participante pa ON pa.id = ce.asignado_a
    LEFT JOIN invoke.participante pr ON pr.id = ce.reservado_para
"""


def _asignable(c: dict) -> tuple[bool, str]:
    """Los bordes de R18.4, para decirlos en pantalla. La base los vuelve a mirar al reservar."""
    if c["estado"] == "cerrado":
        return False, "El caso está cerrado: no se puede asignar."
    if not c["tiene_telefono"]:
        if any(t["lista_negra"] for t in c["telefonos"]):
            return False, "El número está en la lista de no volver a llamar: no se puede asignar."
        return False, "El caso no tiene un teléfono que se pueda discar: no se puede asignar."
    if c["fuera_de_cuota"]:
        # R21.3: la base también lo rechaza (invoke.reservar_caso), así una pantalla vieja no lo saltea.
        return False, f"Este caso está fuera de cuota («{c['fuera_de_cuota']}»): no se le va a entregar a nadie."
    if c["abierto_por"]:
        return False, f"Lo tiene abierto {c['abierto_por']}: se puede asignar cuando lo suelte."
    aviso = ""
    if c["reservado_para"]:
        aviso = f"Está reservado para {c['reservado_para']}: asignarlo a otro lo reasigna."
    if not c["guia_activa"]:
        # R22.4: se puede (la reserva sobrevive a la desactivación), pero no se entrega hasta reactivarla.
        aviso = (aviso + " " if aviso else "") + f"Su guía («{c['guia']}») está desactivada: no se entrega hasta que se reactive."
    return True, aviso


def buscar(cur, estudio_id: int, q: str) -> list[dict]:
    """R18.4: por teléfono, escrito como sea (se normaliza con la función de la carga), por número
    de caso o por identificador. Un teléfono que está en más de un caso los trae a todos."""
    _estudio(cur, estudio_id)
    q = (q or "").strip()
    if not q:
        raise ErrorHttp(400, "escribí un teléfono, un número de caso o un identificador")
    norm = db.uno(cur, "SELECT invoke.normalizar_telefono(%s) AS n", (q,))["n"]
    filas = db.todos(cur, _CASO + """
        WHERE c.estudio_id = %s AND (
              c.id::text = %s OR c.identificador = %s
              OR (%s <> '' AND EXISTS (SELECT 1 FROM invoke.telefono t WHERE t.caso_id = c.id AND t.numero_normalizado = %s)))
        ORDER BY c.id LIMIT %s""", (estudio_id, q, q, norm, norm, LIMITE_BUSQUEDA))
    for f in filas:
        f["asignable"], f["aviso"] = _asignable(f)
    return filas


def encuestadores(cur, estudio_id: int) -> list[dict]:
    """A quién se le puede asignar: usuarios activos asignados al estudio (R19.2), con si están
    conectados a este estudio ahora (P-C18b: también se le asigna a quien no está; le llega al entrar)."""
    _estudio(cur, estudio_id)
    return db.todos(cur, """
        SELECT u.uid, u.nombre, p.id AS participante_id,
               COALESCE(pe.estado <> 'desconectado' AND pe.estudio_id = eu.estudio_id, false) AS conectado
        FROM invoke.estudio_usuario eu
        JOIN invoke.usuario u ON u.uid = eu.usuario_uid AND u.activo
        LEFT JOIN invoke.participante p ON p.usuario_uid = u.uid
        LEFT JOIN invoke.participante_estado pe ON pe.participante_id = p.id
        WHERE eu.estudio_id = %s AND 'encuestador' = ANY (u.roles)
        ORDER BY u.nombre""", (estudio_id,))


def _participante_de(cur, estudio_id: int, uid: str) -> int:
    u = db.uno(cur, """SELECT u.uid, u.nombre FROM invoke.usuario u
                       JOIN invoke.estudio_usuario eu ON eu.usuario_uid = u.uid AND eu.estudio_id = %s
                       WHERE u.uid = %s AND u.activo""", (estudio_id, uid))
    if not u:
        raise ErrorHttp(409, "solo se asigna a un encuestador activo asignado al estudio")
    # Quien nunca entró al puesto todavía no es participante: se crea, como al entrar.
    return db.uno(cur, """INSERT INTO invoke.participante (tipo, usuario_uid, nombre) VALUES ('encuestador_webrtc', %s, %s)
                          ON CONFLICT (usuario_uid) DO UPDATE SET nombre = invoke.participante.nombre RETURNING id""",
                  (u["uid"], u["nombre"]))["id"]


def _caso_del_estudio(cur, estudio_id: int, caso_id: int) -> None:
    if not db.uno(cur, "SELECT 1 FROM invoke.caso WHERE id = %s AND estudio_id = %s", (caso_id, estudio_id)):
        raise ErrorHttp(404, f"el caso {caso_id} no es de este estudio")


def _error_de_base(e: psycopg.Error) -> ErrorHttp:
    msg = (e.diag.message_primary if e.diag else None) or str(e)
    return ErrorHttp(409, msg[:1].upper() + msg[1:] + ("" if msg.endswith(".") else "."))


def asignar(cur, u: Usuario, estudio_id: int, caso_ids: list[int], uid: str, nota: str = "") -> dict:
    """R18.4 y R18.5: reserva cada caso para el encuestador; si estaba reservado para otro, lo
    reasigna. Todo o nada: si uno no se puede, no se asigna ninguno y se dice por qué."""
    _estudio(cur, estudio_id)
    if not caso_ids:
        raise ErrorHttp(400, "elegí al menos un caso")
    if len((nota or "").strip()) > 200:
        raise ErrorHttp(400, "la nota para el encuestador es de hasta 200 caracteres")
    pid = _participante_de(cur, estudio_id, uid)
    hasta = None
    for caso_id in caso_ids:
        _caso_del_estudio(cur, estudio_id, int(caso_id))
        try:
            with cur.connection.transaction():
                hasta = db.uno(cur, "SELECT invoke.reservar_caso(%s, %s, %s, %s) AS h",
                               (int(caso_id), pid, u.uid, nota or None))["h"]
        except psycopg.Error as e:
            raise _error_de_base(e) from None
    return {"asignados": len(caso_ids), "hasta": hasta}


def liberar(cur, u: Usuario, estudio_id: int, caso_ids: list[int]) -> dict:
    """R18.5: la reserva se libera y el caso queda como agenda general (o en el pool, si no tenía
    agenda). Un caso que ya no estaba reservado no cuenta."""
    _estudio(cur, estudio_id)
    if not caso_ids:
        raise ErrorHttp(400, "elegí al menos un caso")
    n = 0
    for caso_id in caso_ids:
        _caso_del_estudio(cur, estudio_id, int(caso_id))
        n += db.uno(cur, "SELECT invoke.liberar_reserva(%s, %s) AS ok", (int(caso_id), u.uid))["ok"]
    return {"liberados": n}


def listado(cur, estudio_id: int) -> list[dict]:
    """R18.5: los casos agendados o reservados del estudio. R18.8: marca las huérfanas (de alguien que
    no está conectado, con la ventana por empezar en menos de 30 min). C21 y C22: los que no se van a
    entregar, y por qué (fuera de cuota, con el nombre de la cuota; guía desactivada). C23: la clase
    de cada una (una reserva del supervisor es hard) y la alerta de las hard: «por empezar» o «se
    pasó» (la ventana terminó sin ninguna llamada). Todo se calcula en el momento: si la cuota se
    desocupa o la guía se reactiva, la marca desaparece sola. Va en el orden del asignador: hard antes
    que soft, y por hora de la ventana."""
    _estudio(cur, estudio_id)
    filas = db.todos(cur, """
        SELECT c.id AS caso_id, c.identificador, ce.estado,
               (SELECT t.numero FROM invoke.telefono t WHERE t.caso_id = c.id ORDER BY t.principal DESC, t.orden, t.id LIMIT 1) AS telefono,
               ce.agenda_desde, ce.agenda_hasta, ce.reservado_para IS NOT NULL AS personal,
               pr.nombre AS para, pr.usuario_uid AS para_uid, ce.reserva_origen AS origen, ce.reserva_hasta,
               r.datos ->> 'nota' AS nota, pa.nombre AS abierto_por,
               COALESCE(ce.reserva_hasta <= clock_timestamp(), ce.agenda_hasta < clock_timestamp(), false) AS vencida,
               ce.reservado_para IS NOT NULL AND ce.reserva_hasta > clock_timestamp()
                 AND NOT COALESCE(pe.estado <> 'desconectado' AND pe.estudio_id = ce.estudio_id, false)
                 AND COALESCE(ce.agenda_desde, clock_timestamp()) <= clock_timestamp() + make_interval(mins => %(huerfana)s) AS huerfana,
               COALESCE(pe.estado <> 'desconectado' AND pe.estudio_id = ce.estudio_id, false) AS conectado,
               k.clase,
               invoke.cuota_que_excluye(c.id, q.cuotas) AS fuera_de_cuota,
               NOT g.activa AS guia_desactivada, g.nombre AS guia,
               CASE WHEN k.clase <> 'hard' OR ce.agenda_desde IS NULL THEN NULL
                    WHEN ce.agenda_desde > clock_timestamp()
                     AND ce.agenda_desde <= clock_timestamp() + make_interval(mins => %(por_empezar)s) THEN 'por_empezar'
                    WHEN ce.agenda_hasta < clock_timestamp()
                     AND NOT EXISTS (SELECT 1 FROM invoke.evento l WHERE l.caso_id = ce.caso_id AND l.tipo = 'llamada_originada'
                                     AND l.ocurrido_en BETWEEN ce.agenda_desde AND ce.agenda_hasta) THEN 'se_paso'
               END AS alerta
        FROM invoke.caso_estado ce
        JOIN invoke.caso c ON c.id = ce.caso_id
        JOIN invoke.guia g ON g.id = ce.guia_id
        CROSS JOIN (SELECT invoke.cuotas_pool_llenas_detalle(%(estudio)s) AS cuotas) q
        CROSS JOIN LATERAL (SELECT CASE WHEN ce.reservado_para IS NOT NULL THEN COALESCE(ce.reserva_clase, 'soft')
                                        ELSE COALESCE(ce.agenda_clase, 'soft') END AS clase) k
        LEFT JOIN invoke.participante pr ON pr.id = ce.reservado_para
        LEFT JOIN invoke.participante pa ON pa.id = ce.asignado_a
        LEFT JOIN invoke.participante_estado pe ON pe.participante_id = ce.reservado_para
        LEFT JOIN LATERAL (SELECT x.datos FROM invoke.evento x WHERE x.caso_id = ce.caso_id AND x.tipo = 'caso_reservado'
                           ORDER BY x.id DESC LIMIT 1) r ON ce.reservado_para IS NOT NULL
        WHERE ce.estudio_id = %(estudio)s AND ce.estado <> 'cerrado'
          AND (ce.estado = 'agendado' OR ce.reservado_para IS NOT NULL)
        ORDER BY k.clase, COALESCE(ce.agenda_desde, ce.reserva_hasta), ce.caso_id""",
        {"huerfana": HUERFANA_MIN, "por_empezar": POR_EMPEZAR_MIN, "estudio": estudio_id})
    # C31, R31.8: la última nota del caso (la del encuestador que agendó, casi siempre).
    from .notas import ultima_por_caso

    ultimas = ultima_por_caso(cur, [f["caso_id"] for f in filas])
    for f in filas:
        f["ultima_nota"] = ultimas.get(f["caso_id"])
    return filas


def mis_agendas_hoy(cur, u: Usuario) -> dict:
    """R18.7: cuántos casos tiene reservados el encuestador para hoy en su estudio, y a qué hora
    empieza la próxima ventana (None si ya están todas en curso o sin horario)."""
    pid = u.participante_id or (db.uno(cur, "SELECT id FROM invoke.participante WHERE usuario_uid = %s", (u.uid,)) or {}).get("id")
    pe = db.uno(cur, "SELECT estudio_id, estado FROM invoke.participante_estado WHERE participante_id = %s", (pid,)) if pid else None
    if not pe or pe["estado"] == "desconectado" or not pe["estudio_id"]:
        return {"cantidad": 0, "proxima": None}
    return db.uno(cur, """
        SELECT count(*)::int AS cantidad,
               min(ce.agenda_desde) FILTER (WHERE ce.agenda_desde > clock_timestamp()) AS proxima
        FROM invoke.caso_estado ce
        WHERE ce.reservado_para = %s AND ce.estudio_id = %s AND ce.estado <> 'cerrado'
          AND ce.reserva_hasta > clock_timestamp()
          AND ce.reserva_hasta <= invoke.cierre_de_operacion(ce.estudio_id, clock_timestamp())""", (pid, pe["estudio_id"]))


def nota_del_caso(cur, caso_id: int) -> dict | None:
    """La nota que dejó el supervisor al asignar el caso, mientras la reserva siga: el último hecho
    de reserva del caso es su `caso_reservado` y no venció. Se lee solo del log, que toda liberación
    (vencida, caso cerrado, reasignación, supervisor) deja como hecho."""
    return db.uno(cur, """
        SELECT x.datos ->> 'nota' AS nota, coalesce(u.nombre, x.autor) AS autor, x.ocurrido_en
        FROM (SELECT * FROM invoke.evento e WHERE e.caso_id = %s AND e.tipo IN ('caso_reservado', 'reserva_liberada')
              ORDER BY e.id DESC LIMIT 1) x
        LEFT JOIN invoke.usuario u ON u.uid = x.autor
        WHERE x.tipo = 'caso_reservado' AND x.datos ->> 'origen' = 'supervisor'
          AND (x.datos ->> 'hasta')::timestamptz > clock_timestamp()""", (caso_id,))
