"""Puesto del encuestador: sesión, caso, discado, entrevista y clasificación.

Cada acción es un hecho en el log (invoke.evento) y las invariantes las hace
cumplir la base: exclusividad de asignación, "solo 4 habilita encuesta", motivo
obligatorio en "termina y explica", no hay llamadas huérfanas (ADR-008).
"""
from __future__ import annotations

import uuid
from typing import Any

from .. import db
from ..config import config
from ..dominio.cuestionario import COMPLETA, Motor
from ..dominio.expresiones import ErrorExpresion
from ..enrutador import ErrorHttp, Usuario
from . import credenciales, cuestionarios, estudios, muestra, sesiones

ESTADOS_ELEGIBLES = ("disponible", "pausa")
CLASES_AGENDA = ("hard", "soft")  # C23: compromiso de hora o preferencia


def _participante(cur, u: Usuario) -> int:
    if u.participante_id:
        return u.participante_id
    p = db.uno(cur, """INSERT INTO invoke.participante (tipo, usuario_uid, nombre) VALUES ('encuestador_webrtc', %s, %s)
                       ON CONFLICT (usuario_uid) DO UPDATE SET nombre = EXCLUDED.nombre RETURNING id""",
               (u.uid, u.nombre))
    u.participante_id = p["id"]
    return p["id"]


def _estado(cur, pid: int) -> dict:
    return db.uno(cur, "SELECT * FROM invoke.participante_estado WHERE participante_id = %s", (pid,)) or {
        "estado": "desconectado", "estudio_id": None, "caso_id": None}


def estudios_disponibles(cur, u: Usuario) -> list[dict]:
    return db.todos(cur, """
        SELECT e.id, e.codigo, e.nombre, e.modo_discado, e.cliente
        FROM invoke.estudio e JOIN invoke.estudio_usuario eu ON eu.estudio_id = e.id
        WHERE eu.usuario_uid = %s AND e.estado = 'activo' ORDER BY e.nombre""", (u.uid,))


def iniciar_sesion(cur, u: Usuario, estudio_id: int, escucha: bool = False) -> dict:
    # El supervisor abre sesión en cualquier estudio activo: su "puesto" es el audio de escucha.
    asignado = db.uno(cur, """SELECT 1 FROM invoke.estudio e
                              WHERE e.id = %s AND e.estado = 'activo'
                                AND (%s OR EXISTS (SELECT 1 FROM invoke.estudio_usuario eu
                                                   WHERE eu.estudio_id = e.id AND eu.usuario_uid = %s))""",
                      (estudio_id, u.tiene("supervisor", "administrador"), u.uid))
    if not asignado:
        raise ErrorHttp(403, "no estás asignado a ese estudio o el estudio no está activo")
    pid = _participante(cur, u)
    pendiente = db.uno(cur, """SELECT ce.caso_id, ce.estudio_id, ce.estado, e.codigo FROM invoke.caso_estado ce
                              JOIN invoke.estudio e ON e.id = ce.estudio_id WHERE ce.asignado_a = %s""", (pid,))
    if pendiente and pendiente["estudio_id"] != estudio_id and pendiente["estado"] == "en_llamada":
        raise ErrorHttp(409, f"tenés el caso {pendiente['caso_id']} de {pendiente['codigo']} sin clasificar: "
                             "volvé a ese estudio y clasificalo antes de cambiar")
    sesiones.cerrar(cur, pid, "nueva_sesion")
    sesion = str(uuid.uuid4())
    datos = {"sesion_id": sesion}
    if escucha and u.tiene("supervisor", "administrador"):
        # C16: la sesión de escucha de la consola no se cierra por inactividad (sí sin latido).
        datos["escucha"] = True
    db.evento(cur, "sesion_iniciada", estudio_id=estudio_id, participante_id=pid, datos=datos)
    est = estudios.obtener(cur, estudio_id)
    cq = cuestionarios.vigente(cur, estudio_id)
    return {
        "sesion_id": sesion,
        "participante_id": pid,
        "estudio": {k: est[k] for k in ("id", "codigo", "nombre", "modo_discado", "fuera_marco_habilitado",
                                         "preservar_encuestador", "tipo_marco")},
        "catalogo": estudios.catalogo(cur, estudio_id),
        "cuestionario": cq and {"id": cq["id"], "version": cq["version"], "definicion": cq["definicion"]},
        "sip": credenciales.rotar_sip(cur, pid, u.nombre),
        "ice": credenciales.ice(u.uid),
    }


def cambiar_estado(cur, u: Usuario, estado: str) -> dict:
    if estado not in ESTADOS_ELEGIBLES:
        raise ErrorHttp(400, "el encuestador solo elige entre disponible y pausa")
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if pe["estado"] == "desconectado":
        raise ErrorHttp(409, "no hay sesión abierta")
    if pe["estado"] == "en_llamada":
        raise ErrorHttp(409, "no se cambia de estado en medio de una llamada")
    db.evento(cur, "estado_participante", estudio_id=pe["estudio_id"], participante_id=pid, datos={"estado": estado})
    return _estado(cur, pid)


def cerrar_si_no_activo(cur, u: Usuario) -> dict | None:
    """C19, R19.3: si el estudio de la sesión se pausó o se cerró mientras el encuestador tenía una
    llamada, al terminar con ella (clasificar, devolver el caso o pedir otro) sale del estudio.
    Devuelve el cierre ({motivo, sesion_id}) para que el puesto vuelva a la elección de estudio sin
    esperar el aviso de la sala; None si sigue trabajando."""
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if pe["estado"] == "desconectado" or not pe.get("estudio_id"):
        return None
    est = db.uno(cur, "SELECT estado FROM invoke.estudio WHERE id = %s", (pe["estudio_id"],))
    motivo = sesiones.POR_ESTADO.get(est["estado"]) if est else None
    if not motivo or sesiones.tiene_llamada(cur, pid):
        return None
    datos = sesiones.cerrar(cur, pid, motivo, autor="sistema")
    return datos and {"motivo": motivo, "sesion_id": datos.get("sesion_id")}


def siguiente_caso(cur, u: Usuario) -> dict | None:
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if pe["estado"] == "desconectado":
        raise ErrorHttp(409, "no hay sesión abierta")
    caso_id = db.uno(cur, "SELECT invoke.asignar_caso(%s, %s) AS caso", (pid, pe["estudio_id"]))["caso"]
    if caso_id is None:
        return None
    return muestra.ficha_caso(cur, caso_id)


def caso_actual(cur, u: Usuario) -> dict | None:
    pid = _participante(cur, u)
    fila = db.uno(cur, "SELECT caso_id FROM invoke.caso_estado WHERE asignado_a = %s", (pid,))
    return muestra.ficha_caso(cur, fila["caso_id"]) if fila else None


NO_DISCABLE = "telefono_no_discable"


def saltar_caso(cur, u: Usuario, caso_id: int, motivo: str, detalle: str = "") -> None:
    """Devuelve a la cola un caso asignado que todavía no se llamó (preview).

    Con motivo «teléfono no discable» (C11) no es un salteo común: la base empuja
    `disponible_desde` unas horas y el caso queda en la lista de la coordinación
    (migración 0017). No es un intento y no cuenta como tal.
    """
    pid = _participante(cur, u)
    ce = db.uno(cur, "SELECT * FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
    if not ce or ce["asignado_a"] != pid:
        raise ErrorHttp(409, "ese caso no está asignado a vos")
    if ce["estado"] == "en_llamada":
        raise ErrorHttp(409, "el caso ya tiene una llamada: clasificalo")
    datos = {"motivo": (motivo or "").strip() or "saltado"}
    if (detalle or "").strip():
        datos["detalle"] = detalle.strip()
    db.evento(cur, "caso_liberado", caso_id=caso_id, participante_id=pid, datos=datos)


# ─────────────────────────────── discado ───────────────────────────────

PROHIBIDO = "Este número no se puede discar"


class DiscadoProhibido(ErrorHttp):
    """Un discado hacia la lista de números que nunca se discan (C17, R17.4). La ruta deshace lo
    que se iba a hacer y, en una transacción aparte, deja el intento como hecho con quién fue."""

    def __init__(self, numero: str, normalizado: str):
        super().__init__(409, f"{PROHIBIDO}: {normalizado} está en la lista de números que nunca se discan.")
        self.numero, self.normalizado = numero, normalizado


def registrar_prohibido(cur, u: Usuario, numero: str, normalizado: str) -> None:
    pid = _participante(cur, u)
    db.evento(cur, "discado_prohibido", estudio_id=_estado(cur, pid)["estudio_id"], participante_id=pid,
              autor=u.uid, datos={"numero": numero, "numero_normalizado": normalizado})


def clasificar_numero(cur, u: Usuario, numero: str, caso_actual_id: int | None) -> dict:
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    r = db.uno(cur, "SELECT invoke.clasificar_numero(%s, %s, %s) AS r",
               (pe["estudio_id"], numero, caso_actual_id))["r"]
    if r["situacion"] == "prohibido":
        # Es lo que la estación pregunta al apretar Llamar: el intento queda acá (R17.4).
        registrar_prohibido(cur, u, numero, r["numero_normalizado"])
        r["mensaje"] = f"{PROHIBIDO}."
    return r


def _discable(cur, numero: str) -> str:
    """Normaliza con la función de la base y corta si no se puede discar a mano: un número de
    cualquier tipo (C17, R17.5) que no esté en la lista de los que nunca se discan."""
    r = db.uno(cur, """SELECT invoke.normalizar_telefono(%s) AS n,
                              invoke.numero_es_prohibido(invoke.normalizar_telefono(%s)) AS prohibido,
                              invoke.tipo_de_numero(invoke.normalizar_telefono(%s)) AS tipo""", (numero, numero, numero))
    if r["prohibido"]:
        raise DiscadoProhibido(numero, r["n"])
    if not r["tipo"]:
        raise ErrorHttp(400, f"«{numero}» no es un número que se pueda discar. Se disca un número de alguno de "
                             f"estos tipos: {_tipos_discables(cur)}")
    return r["n"]


def _tipos_discables(cur) -> str:
    """Todos los tipos, también los que no se cargan en la guía: a mano se disca cualquiera."""
    return "; ".join(f"{t['nombre']} (ej. {t['ejemplo']})"
                     for t in db.todos(cur, "SELECT nombre, ejemplo FROM invoke.tipo_numero ORDER BY orden, clave"))


def resolver_numero(cur, u: Usuario, datos: dict) -> dict:
    """Diálogo de tres opciones (política de casos fuera de marco). No se puede saltear."""
    pid = _participante(cur, u)
    opcion = datos.get("opcion")
    numero = (datos.get("numero") or "").strip()
    if opcion in ("mismo_caso", "derivado", "reemplazo_manual", "administrativa"):
        _discable(cur, numero)
    if opcion == "mismo_caso":
        caso = db.uno(cur, "SELECT caso_id FROM invoke.caso_estado WHERE asignado_a = %s", (pid,))
        if not caso:
            raise ErrorHttp(409, "«otro teléfono del mismo caso» requiere un caso abierto")
        tel = db.uno(cur, "SELECT invoke.agregar_telefono(%s, %s, %s) AS id", (caso["caso_id"], numero, u.uid))["id"]
        return {"caso_id": caso["caso_id"], "telefono_id": tel}
    if opcion in ("derivado", "reemplazo_manual"):
        if db.uno(cur, "SELECT 1 FROM invoke.caso_estado WHERE asignado_a = %s", (pid,)):
            raise ErrorHttp(409, "clasificá el caso actual antes de llamar a una persona derivada")
        origen = datos.get("caso_origen")
        trabajado = db.uno(cur, "SELECT 1 FROM invoke.evento WHERE caso_id = %s AND participante_id = %s LIMIT 1",
                           (origen, pid))
        if not trabajado:
            raise ErrorHttp(409, "el caso origen tiene que ser uno que trabajaste")
        if not (datos.get("motivo") or "").strip():
            raise ErrorHttp(400, "contá brevemente por qué se deriva")
        nuevo = db.uno(cur, "SELECT invoke.crear_caso_fuera_de_marco(%s, %s, %s, %s, %s, %s, %s) AS id",
                       (origen, numero, opcion, u.uid, datos["motivo"].strip(), datos.get("estrato"),
                        db.Jsonb(datos["propiedades"]) if datos.get("propiedades") else None))["id"]
        pe = _estado(cur, pid)
        db.evento(cur, "caso_asignado", estudio_id=pe["estudio_id"], caso_id=nuevo, participante_id=pid,
                  datos={"paso": "fuera_de_marco"})
        tel = db.uno(cur, "SELECT id FROM invoke.telefono WHERE caso_id = %s", (nuevo,))["id"]
        return {"caso_id": nuevo, "telefono_id": tel}
    if opcion == "administrativa":
        return {"administrativa": True, "numero": numero}
    raise ErrorHttp(400, "opción inválida: mismo_caso, derivado, reemplazo_manual o administrativa")


def llamar(cur, u: Usuario, datos: dict) -> dict:
    """Manual y preview: el encuestador inicia la llamada (desde la ficha o el teclado)."""
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if pe["estado"] == "desconectado":
        raise ErrorHttp(409, "no hay sesión abierta")
    if pe.get("llamada_id"):
        raise ErrorHttp(409, "ya hay una llamada en curso")
    if not pe.get("canal_audio"):
        raise ErrorHttp(409, "el audio del puesto no está conectado")
    est = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (pe["estudio_id"],))
    llamada = str(uuid.uuid4())
    if datos.get("administrativa"):
        numero = (datos.get("numero") or "").strip()
        if est["modo_discado"] != "manual":
            raise ErrorHttp(409, "las llamadas administrativas se hacen en estudios con discado manual")
        normalizado = _discable(cur, numero)
        db.evento(cur, "llamada_originada", estudio_id=est["id"], llamada_id=llamada, participante_id=pid,
                  datos={"numero": numero, "numero_normalizado": normalizado, "modo": "manual",
                         "tipo": "administrativa", "grabar": False})
    else:
        caso_id = int(datos["caso_id"])
        ce = db.uno(cur, "SELECT * FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
        if not ce or ce["asignado_a"] != pid:
            raise ErrorHttp(409, "ese caso no está asignado a vos")
        tel = db.uno(cur, """SELECT t.*, EXISTS (SELECT 1 FROM invoke.lista_negra l WHERE l.numero_normalizado = t.numero_normalizado) AS bloqueado,
                                    invoke.telefono_discable(t.numero_normalizado) AS discable
                             FROM invoke.telefono t WHERE t.id = %s AND t.caso_id = %s""",
                     (datos.get("telefono_id"), caso_id))
        if not tel:
            raise ErrorHttp(409, "el número no pertenece al caso: clasificalo primero")
        if tel["bloqueado"]:
            raise ErrorHttp(409, "ese número está en la lista de no volver a llamar")
        if not tel["discable"]:
            if db.uno(cur, "SELECT invoke.numero_es_prohibido(%s) AS p", (tel["numero_normalizado"],))["p"]:
                raise DiscadoProhibido(tel["numero"], tel["numero_normalizado"])
            # Solo un teléfono cargado antes de la 0013, o de un tipo que se borró después.
            raise ErrorHttp(409, f"«{tel['numero']}» no es de ningún tipo de número que se pueda discar")
        numero, normalizado = tel["numero"], tel["numero_normalizado"]
        db.evento(cur, "llamada_originada", estudio_id=est["id"], caso_id=caso_id, llamada_id=llamada,
                  participante_id=pid,
                  datos={"telefono_id": tel["id"], "numero": numero, "numero_normalizado": normalizado,
                         "modo": est["modo_discado"], "tipo": "encuesta",
                         # Encargo de cierre H2: se graban todas las llamadas de encuesta.
                         "grabar": True})
    cur.execute("""INSERT INTO invoke.comando_telefonia (tipo, participante_id, llamada_id, datos)
                   VALUES ('originar', %s, %s, %s)""",
                (pid, llamada, db.Jsonb({"numero": numero, "numero_normalizado": normalizado,
                                         "canal_participante": pe["canal_audio"]})))
    return {"llamada_id": llamada, "numero": numero}


def comando(cur, u: Usuario, tipo: str, datos: dict | None = None) -> None:
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if tipo not in ("colgar", "mudo", "transferir", "dtmf"):
        raise ErrorHttp(400, "comando inválido")
    if not pe.get("llamada_id"):
        raise ErrorHttp(409, "no hay llamada en curso")
    cur.execute("""INSERT INTO invoke.comando_telefonia (tipo, participante_id, llamada_id, datos, autor)
                   VALUES (%s, %s, %s, %s, %s)""", (tipo, pid, pe["llamada_id"], db.Jsonb(datos or {}), u.uid))


# ─────────────────────────────── entrevista ───────────────────────────────

def respuestas_vigentes(cur, caso_id: int) -> dict[str, Any]:
    return {r["variable"]: r["valor"] for r in db.todos(
        cur, "SELECT variable, valor FROM invoke.respuesta_vigente WHERE caso_id = %s", (caso_id,))}


def _exigir_caso_propio(cur, pid: int, caso_id: int, llamada_id: str | None = None) -> None:
    """El caso tiene que ser del encuestador (encargo de cierre D4). También vale si la
    llamada que se clasifica es suya: el sistema puede haber liberado el caso al
    registrar sola una disposición mientras el encuestador clasificaba."""
    ce = db.uno(cur, "SELECT asignado_a FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
    if ce and ce["asignado_a"] == pid:
        return
    if llamada_id and db.uno(cur, """SELECT 1 FROM invoke.evento WHERE llamada_id = %s AND caso_id = %s
                                     AND tipo IN ('llamada_originada', 'llamada_conectada') AND participante_id = %s""",
                             (llamada_id, caso_id, pid)):
        return
    raise ErrorHttp(409, "ese caso no está asignado a vos")


def respuestas_del_caso(cur, u: Usuario, caso_id: int) -> dict[str, Any]:
    _exigir_caso_propio(cur, _participante(cur, u), caso_id)
    return respuestas_vigentes(cur, caso_id)


def guardar_respuestas(cur, u: Usuario, caso_id: int, respuestas: dict[str, Any], llamada_id: str | None,
                       pantalla: dict | None = None) -> dict:
    pid = _participante(cur, u)
    ce = db.uno(cur, "SELECT asignado_a FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
    if not ce or ce["asignado_a"] != pid:
        raise ErrorHttp(409, "ese caso no está asignado a vos")
    cq = db.uno(cur, """SELECT q.id FROM invoke.cuestionario_vigente q JOIN invoke.caso c ON c.estudio_id = q.estudio_id
                        WHERE c.id = %s""", (caso_id,))
    actuales = respuestas_vigentes(cur, caso_id)
    nuevas = {k: v for k, v in respuestas.items() if actuales.get(k, "__ausente__") != v}
    for var, val in nuevas.items():
        cur.execute("""INSERT INTO invoke.respuesta (caso_id, cuestionario_id, participante_id, llamada_id, variable, valor)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (caso_id, cq["id"], pid, llamada_id, var, db.Jsonb(val)))
    if pantalla:
        db.evento(cur, "pantalla", caso_id=caso_id, participante_id=pid, llamada_id=llamada_id,
                  datos={"pantalla": pantalla.get("id"), "segundos": pantalla.get("segundos")})
    return {"guardadas": len(nuevas)}


def iniciar_encuesta(cur, u: Usuario, caso_id: int, llamada_id: str | None) -> None:
    pid = _participante(cur, u)
    _exigir_caso_propio(cur, pid, caso_id)
    db.evento(cur, "encuesta_iniciada", caso_id=caso_id, participante_id=pid, llamada_id=llamada_id)


def evaluar_cuotas(cur, u: Usuario, caso_id: int, respuestas: dict) -> list[dict]:
    from . import cuotas

    _exigir_caso_propio(cur, _participante(cur, u), caso_id)
    # La base suma las respuestas vigentes a las en curso (0019).
    return cuotas.evaluar(cur, caso_id, respuestas)


def finalizar(cur, u: Usuario, datos: dict) -> dict:
    """Clasificación del intento: disposición de teléfono y, si contestó, de encuesta."""
    pid = _participante(cur, u)
    caso_id = int(datos["caso_id"])
    llamada_id = datos.get("llamada_id")
    # Una disposición de teléfono es el resultado de una llamada: sin llamada no hay
    # intento, y sin intento no hay nada que clasificar (C11). Antes esto se salteaba el
    # registro en silencio y liberaba el caso intacto, que volvía a entregarse enseguida.
    if not llamada_id:
        raise ErrorHttp(400, "no se puede clasificar un intento sin llamada: devolvé el caso a la cola")
    _exigir_caso_propio(cur, pid, caso_id, llamada_id)
    disp_tel = datos.get("disposicion_telefono")
    disp_enc = datos.get("disposicion_encuesta")
    aviso_cuota = None

    ya = db.uno(cur, "SELECT (datos ->> 'codigo')::int AS c FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_telefono'",
                (llamada_id,))
    if ya is None and disp_tel is None:
        raise ErrorHttp(400, "falta la disposición de teléfono")
    if ya is None:
        db.evento(cur, "disposicion_telefono", caso_id=caso_id, llamada_id=llamada_id, participante_id=pid,
                  datos={"codigo": int(disp_tel), "automatica": False})
    else:
        disp_tel = ya["c"]

    if disp_enc is not None:
        disp_enc = int(disp_enc)
        if disp_enc == COMPLETA:
            _validar_completa(cur, caso_id)
        d = {"codigo": disp_enc, "origen": datos.get("origen", "encuestador")}
        if d["origen"] not in ("encuestador", "sistema"):
            raise ErrorHttp(400, "origen inválido")
        if datos.get("motivo"):
            d["motivo"] = str(datos["motivo"]).strip()
        if datos.get("agenda"):
            ag = datos["agenda"]
            # C23, R23.1: la clase es parte de la agenda y no tiene valor por defecto. La base la
            # vuelve a exigir; acá se dice con un 400 antes de escribir nada.
            if ag.get("clase") not in CLASES_AGENDA:
                raise ErrorHttp(400, "elegí si la hora es un compromiso (hard: la persona dijo «llamame a esa hora») "
                                     "o una preferencia (soft: «probá a la tarde»)")
            d.update({"agenda_desde": ag["desde"], "agenda_hasta": ag.get("hasta"), "clase": ag["clase"],
                      "preservar_encuestador": bool(ag.get("preservar_encuestador", True))})
        db.evento(cur, "disposicion_encuesta", caso_id=caso_id, llamada_id=llamada_id, participante_id=pid, datos=d)
        if datos.get("agenda"):
            aviso_cuota = _aviso_cuota_llena(cur, caso_id)
    elif disp_tel == 4:
        raise ErrorHttp(400, "si contestó, la encuesta necesita su disposición")

    # Si el caso quedó asignado sin acción pendiente, se libera. Con la guardia de arriba solo
    # se llega acá con el intento registrado, que es cuando corresponde liberar.
    ce = db.uno(cur, "SELECT estado, asignado_a FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
    if ce["asignado_a"] == pid and disp_tel != 4:
        db.evento(cur, "caso_liberado", caso_id=caso_id, participante_id=pid, datos={"motivo": "clasificado"})
    pe = _estado(cur, pid)
    siguiente = datos.get("siguiente_estado", "disponible")
    if siguiente in ESTADOS_ELEGIBLES and pe["estado"] != siguiente:
        db.evento(cur, "estado_participante", estudio_id=pe["estudio_id"], participante_id=pid, datos={"estado": siguiente})
    r = {"caso": muestra.ficha_caso(cur, caso_id)}
    if aviso_cuota:
        r["aviso"] = aviso_cuota
    return r


def _aviso_cuota_llena(cur, caso_id: int) -> str | None:
    """C21, R21.5: agendar un caso que ya cae en una cuota de pool llena no se impide (la cuota
    puede desocuparse), pero se dice en el momento: si no se desocupa, la agenda no se entrega."""
    f = db.uno(cur, """SELECT invoke.cuota_que_excluye(c.id, invoke.cuotas_pool_llenas_detalle(c.estudio_id)) AS cuota
                       FROM invoke.caso c WHERE c.id = %s""", (caso_id,))
    if not f or not f["cuota"]:
        return None
    return f"La cuota «{f['cuota']}» ya está completa: si no se desocupa, esta agenda no se va a entregar."


def _validar_completa(cur, caso_id: int) -> None:
    """El servidor no confía en el navegador: rehace el recorrido con el motor Python."""
    c = db.uno(cur, """SELECT c.id, c.estrato, c.area, q.definicion FROM invoke.caso c
                       JOIN invoke.cuestionario_vigente q ON q.estudio_id = c.estudio_id WHERE c.id = %s""", (caso_id,))
    if not c:
        raise ErrorHttp(409, "el estudio no tiene cuestionario publicado")
    guia, guia_textos = muestra.guia_del_caso(muestra.propiedades_del_caso(cur, caso_id), c)
    try:
        res = Motor(c["definicion"], guia, caso_id, guia_textos).recorrer(respuestas_vigentes(cur, caso_id))
    except ErrorExpresion as e:
        raise ErrorHttp(422, f"el cuestionario tiene una expresión inválida: {e}") from e
    if res["errores"]:
        pantalla, errs = next(iter(res["errores"].items()))
        raise ErrorHttp(422, f"la entrevista no está completa: {pantalla}: {'; '.join(f'{k}: {v}' for k, v in errs.items())}")
    if res["fin"] != COMPLETA:
        raise ErrorHttp(422, f"el flujo del cuestionario termina con la disposición {res['fin']}, no con Completa")


# ─────────────────────────── red, audio y cierre ───────────────────────────

def calidad_red(cur, u: Usuario, muestras: list[dict]) -> None:
    pid = _participante(cur, u)
    for m in muestras[:20]:
        cur.execute("""INSERT INTO invoke.calidad_red (participante_id, llamada_id, perdida_pct, jitter_ms, rtt_ms, relay, codec, mos)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                    (pid, m.get("llamada_id"), m.get("perdida_pct"), m.get("jitter_ms"), m.get("rtt_ms"),
                     m.get("relay"), m.get("codec"), m.get("mos")))


def prueba_audio(cur, u: Usuario, resultado: dict) -> None:
    pid = _participante(cur, u)
    db.evento(cur, "prueba_audio", participante_id=pid, datos=resultado)


def cerrar_sesion(cur, u: Usuario) -> None:
    sesiones.cerrar(cur, _participante(cur, u), "cierre")


def ultimo_cierre(cur, u: Usuario) -> dict:
    """C16: si la última sesión la cerró otro (la supervisión, la conexión, la inactividad), por qué y cuándo."""
    c = sesiones.ultimo_cierre(cur, _participante(cur, u))
    if c:
        # El umbral de inactividad es de la configuración: el texto del puesto no lo inventa.
        c = {**c, "inactividad_min": round(config().sesion_inactividad_s / 60)}
    return {"cierre": c}
