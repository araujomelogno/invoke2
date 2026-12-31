"""Puesto del encuestador: sesión, caso, discado, entrevista y clasificación.

Cada acción es un hecho en el log (invoke.evento) y las invariantes las hace
cumplir la base: exclusividad de asignación, "solo 4 habilita encuesta", motivo
obligatorio en "termina y explica", no hay llamadas huérfanas (ADR-008).
"""
from __future__ import annotations

import uuid
from typing import Any

import psycopg

from .. import db
from ..config import config
from ..dominio.cuestionario import COMPLETA, FUERA_DE_CUOTA, Motor, partir
from ..dominio.expresiones import ErrorExpresion
from ..dominio.expresiones import variables as ex_variables
from ..dominio.fuera_de_recorrido import CIERRE, regla_de
from ..enrutador import SIN_CANALES, ErrorHttp, Usuario
from . import credenciales, cuestionarios, estudios, muestra, notas, sesiones, tipos_pausa
from . import fuera_de_recorrido as fdr

ESTADOS_ELEGIBLES = ("disponible", "pausa")
CLASES_AGENDA = ("hard", "soft")  # C23: compromiso de hora o preferencia

# C29: lo que el encuestador decide de la línea con la llamada conectada (R29.1). Las demás las
# registra el sistema (ocupado, no contesta, fuera de servicio, contestador detectado).
CONTESTA = 4
CALIFICAR_LLAMADA = (CONTESTA, 5, 8, 9)
# C29, R29.2: las salidas de «Calificar encuesta» que cierran el caso (No es un hogar, Rechazada y
# No cumple condición). La otra salida, «Acepta», no es una disposición: abre el cuestionario.
CALIFICAR_ENCUESTA = (22, 4, 8)
AGENDADA, INTERRUMPIDA = 5, 7
# C26, R26.3: a lo sumo estos casos no discables se liberan solos en un mismo pedido; si siguen
# llegando, el puesto queda esperando y lo vuelve a pedir (nunca un bucle sin fin).
MAX_NO_DISCABLES = 10
EN_CURSO = "Solo se puede {} con una llamada en curso"
# C107, R107.2.
SIN_TIPO_DE_PAUSA = "elegí el tipo de pausa: sin tipo no se pausa"
CAMBIAR_TIPO_DE_PAUSA = "ya estás en pausa: para cambiar de tipo, volvé a disponible y pausá de nuevo"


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
                                         "preservar_encuestador", "tipo_marco", "disparo_automatico",
                                         "permite_devolver")},
        # C27: la lista corta de motivos frecuentes de una interrupción.
        "motivos_interrupcion": db.todos(cur, "SELECT * FROM invoke.motivo_interrupcion ORDER BY orden"),
        # C107, R107.2: los tipos de pausa que se ofrecen (el puesto los vuelve a pedir al abrir el selector).
        "tipos_pausa": tipos_pausa.ofrecidos(cur),
        "catalogo": estudios.catalogo(cur, estudio_id),
        # C106: la vigente del estudio. Cada caso dice la suya (ficha y estado_intento); si es otra, el puesto la pide.
        "cuestionario": cq and {"id": cq["id"], "version": cq["version"], "definicion": cq["definicion"]},
        "sip": credenciales.rotar_sip(cur, pid, u.nombre),
        "ice": credenciales.ice(u.uid),
    }


def _tipo_pausa(valor: Any) -> int:
    """C107, R107.2: el tipo de una pausa del encuestador. Sin tipo no se pausa (la base lo vuelve a exigir)."""
    if valor is None or isinstance(valor, bool) or str(valor).strip() == "":
        raise ErrorHttp(400, SIN_TIPO_DE_PAUSA)
    try:
        return int(valor)
    except (TypeError, ValueError):
        raise ErrorHttp(400, SIN_TIPO_DE_PAUSA) from None


def en_pausa_con_tipo(cur, pid: int, pe: dict) -> bool:
    """C107, R107.2: está en una pausa que pidió él, con su tipo, en la sesión actual (no la del inicio de la sesión ni
    una automática). Es la misma condición con que la base exime la pausa del cierre por inactividad (0052)."""
    if pe.get("estado") != "pausa" or not pe.get("sesion_id"):
        return False
    u = db.uno(cur, """SELECT autor, datos FROM invoke.evento WHERE participante_id = %s AND tipo = 'estado_participante'
                       ORDER BY ocurrido_en DESC, id DESC LIMIT 1""", (pid,))
    return bool(u and u["autor"] is None and "tipo_pausa_version" in u["datos"]
                and u["datos"].get("sesion_id") == str(pe["sesion_id"]))


def _pausar(cur, pid: int, estudio_id: int | None, tipo: int) -> None:
    """La pausa con su tipo. La base la rechaza si el tipo ya no está activo: 409 con su texto, sin escribir nada."""
    try:
        with cur.connection.transaction():
            db.evento(cur, "estado_participante", estudio_id=estudio_id, participante_id=pid,
                      datos={"estado": "pausa", "tipo_pausa_id": tipo})
    except psycopg.errors.CheckViolation as e:
        raise ErrorHttp(409, e.diag.message_primary or SIN_TIPO_DE_PAUSA) from None


def cambiar_estado(cur, u: Usuario, estado: str, tipo_pausa_id: Any = None) -> dict:
    if estado not in ESTADOS_ELEGIBLES:
        raise ErrorHttp(400, "el encuestador solo elige entre disponible y pausa")
    tipo = _tipo_pausa(tipo_pausa_id) if estado == "pausa" else None
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if pe["estado"] == "desconectado":
        raise ErrorHttp(409, "no hay sesión abierta")
    if pe["estado"] == "en_llamada":
        raise ErrorHttp(409, "no se cambia de estado en medio de una llamada")
    if tipo is not None:
        # R107.2: para cambiar de tipo, vuelve a disponible y pausa de nuevo.
        if en_pausa_con_tipo(cur, pid, pe):
            raise ErrorHttp(409, CAMBIAR_TIPO_DE_PAUSA)
        _pausar(cur, pid, pe["estudio_id"], tipo)
    else:
        db.evento(cur, "estado_participante", estudio_id=pe["estudio_id"], participante_id=pid, datos={"estado": estado})
    return _estado(cur, pid)


def cerrar_si_no_activo(cur, u: Usuario) -> dict | None:
    """C19, R19.3 y C56, R56.4: si el estudio de la sesión se pausó o se cerró (o lo quitaron de él) mientras el encuestador tenía una
    llamada, al terminar con ella (clasificar, devolver el caso o pedir otro) sale del estudio.
    Devuelve el cierre ({motivo, sesion_id}) para que el puesto vuelva a la elección de estudio sin
    esperar el aviso de la sala; None si sigue trabajando."""
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if pe["estado"] == "desconectado" or not pe.get("estudio_id"):
        return None
    est = db.uno(cur, """SELECT estado, invoke.participante_habilitado(%s, id) AS habilitado
                         FROM invoke.estudio WHERE id = %s""", (pid, pe["estudio_id"]))
    # C56: o lo quitaron de la lista de encuestadores del estudio.
    motivo = (sesiones.POR_ESTADO.get(est["estado"]) or (None if est["habilitado"] else "quitado_del_estudio")) if est else None
    if not motivo or sesiones.tiene_llamada(cur, pid):
        return None
    datos = sesiones.cerrar(cur, pid, motivo, autor="sistema")
    return datos and {"motivo": motivo, "sesion_id": datos.get("sesion_id")}


def siguiente_caso(cur, u: Usuario) -> dict | None:
    return siguiente(cur, u)["caso"]


def siguiente(cur, u: Usuario) -> dict:
    """El próximo caso del encuestador: {caso, liberados}.

    * C26, R26.3: un caso asignado del que no se puede discar nada lo libera el sistema
      (`invoke.liberar_no_discable`, autor `sistema`) y se pide el siguiente. `liberados` dice
      cuáles y por qué, para que el puesto lo cuente. En manual no: ahí el encuestador puede
      marcar otro número del caso con el teclado.
    * C25, R25.3: con el disparo automático, la llamada sale en cuanto el caso queda asignado, por
      cualquiera de los caminos (pool, reservas, agendas). Si no puede salir (R25.4) el caso queda
      en pantalla y `caso.disparo` dice por qué.
    """
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if pe["estado"] == "desconectado":
        raise ErrorHttp(409, "no hay sesión abierta")
    est = db.uno(cur, "SELECT modo_discado, disparo_automatico FROM invoke.estudio WHERE id = %s", (pe["estudio_id"],))
    liberados: list[dict] = []
    for _ in range(MAX_NO_DISCABLES):
        previo = db.uno(cur, "SELECT caso_id FROM invoke.caso_estado WHERE asignado_a = %s", (pid,))
        caso_id = db.uno(cur, "SELECT invoke.asignar_caso(%s, %s) AS caso", (pid, pe["estudio_id"]))["caso"]
        if caso_id is None:
            return {"caso": None, "liberados": liberados}
        estado = db.uno(cur, "SELECT estado FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))["estado"]
        if estado == "asignado" and est["modo_discado"] != "manual":
            por = db.uno(cur, "SELECT invoke.liberar_no_discable(%s, %s) AS por", (caso_id, pid))["por"]
            if por:
                c = db.uno(cur, "SELECT id, identificador FROM invoke.caso WHERE id = %s", (caso_id,))
                liberados.append({"caso_id": c["id"], "identificador": c["identificador"], "por": por,
                                  "texto": texto_no_discable(por)})
                continue
        ficha = muestra.ficha_caso(cur, caso_id)
        if est["disparo_automatico"] and estado == "asignado" and previo is None:
            ficha["disparo"] = _disparar(cur, u, caso_id)
        return {"caso": ficha, "liberados": liberados}
    return {"caso": None, "liberados": liberados}


def texto_no_discable(por: str) -> str:
    """R25.4: por qué no se llamó, en las palabras del puesto."""
    return {
        "sin_telefono": "no tiene teléfonos",
        "lista_negra": "su número pidió no ser llamado nunca más",
        "prohibido": "su número está en la lista de números que nunca se discan",
        "tipo_no_habilitado": "sus números son de un tipo que este estudio no disca",
    }.get(por, "ninguno de sus números se puede discar")


def _disparar(cur, u: Usuario, caso_id: int, propagar: bool = False) -> dict:
    """C25: origina la llamada al teléfono que elige `invoke.telefono_a_discar`. Lo que el botón
    Llamar frena, frena acá (R25.4): sin audio no sale, y la pantalla ofrece reintentar. Con `propagar`
    (la ruta «Reintentar») los rechazos que se cuentan aparte suben, para contarlos en otra transacción."""
    tel = db.uno(cur, "SELECT (invoke.telefono_a_discar(%s)).id AS id", (caso_id,))["id"]
    if tel is None:
        return {"ok": False, "motivo": "El caso no tiene un teléfono que se pueda discar.", "reintentar": False}
    try:
        r = llamar(cur, u, {"caso_id": caso_id, "telefono_id": tel, "disparo": "automatico"})
    except DiscadoProhibido:
        raise
    except SinCanales as e:
        # C90, R90.6: el tope global está lleno. El caso queda asignado (la originación se deshizo sola,
        # en su savepoint) y la ficha ofrece reintentar. El rechazo se cuenta acá, en la misma transacción.
        if propagar:
            raise
        registrar_sin_canales(cur, e)
        return {"ok": False, "motivo": e.mensaje, "reintentar": True, "sin_canales": True}
    except CasoNoElegible as e:
        # C100, R100.6: el caso ya no corresponde llamarlo; reintentar no sirve.
        if propagar:
            raise
        registrar_no_elegible(cur, e)
        return {"ok": False, "motivo": e.mensaje, "reintentar": False, "no_elegible": True}
    except ErrorHttp as e:
        d = {"ok": False, "motivo": e.mensaje, "reintentar": True}
        # C105, R105.3: la llamada anterior todavía no terminó (el encuestador calificó 9 u 8 con la línea abierta): el
        # puesto la corta y vuelve a pedir el disparo cuando el sistema registra que terminó.
        if (e.detalle or {}).get("motivo") == LLAMADA_EN_CURSO:
            d["llamada_en_curso"] = True
        return d
    return {"ok": True, **r}


def disparar(cur, u: Usuario, caso_id: int) -> dict:
    """R25.4: «Reintentar» después de un disparo que no salió (el audio volvió)."""
    pid = _participante(cur, u)
    ce = db.uno(cur, """SELECT ce.estado, ce.asignado_a, e.disparo_automatico FROM invoke.caso_estado ce
                        JOIN invoke.estudio e ON e.id = ce.estudio_id WHERE ce.caso_id = %s""", (caso_id,))
    if not ce or ce["asignado_a"] != pid:
        _no_asignado(cur, "disparo", caso_id, pid)
    if not ce["disparo_automatico"]:
        raise ErrorHttp(409, "en este estudio la llamada no sale sola: usá Llamar")
    if ce["estado"] != "asignado":
        raise ErrorHttp(409, "el caso ya tiene una llamada")
    # C90: sin canales, el rechazo sube como SinCanales y lo cuenta la ruta, en una transacción aparte. C100: lo mismo
    # un caso que ya no corresponde llamar (CasoNoElegible).
    d = _disparar(cur, u, caso_id, propagar=True)
    if not d["ok"]:
        raise ErrorHttp(409, d["motivo"], {"motivo": LLAMADA_EN_CURSO} if d.get("llamada_en_curso") else None)
    return d


def caso_actual(cur, u: Usuario) -> dict | None:
    pid = _participante(cur, u)
    fila = db.uno(cur, "SELECT caso_id FROM invoke.caso_estado WHERE asignado_a = %s", (pid,))
    return muestra.ficha_caso(cur, fila["caso_id"]) if fila else None


def liberado_por_recalculo(cur, u: Usuario) -> dict | None:
    """C100, R100.6: si lo último que le pasó a este puesto con un caso es que un recálculo se lo sacó de la pantalla,
    {caso_id, texto} con «Este caso ya no corresponde llamarlo: <motivo>» (el texto lo armó la base). Es lo que ve el
    puesto que no recibió el aviso de la sala, en su próxima consulta. None si después le llegó otro caso o si el
    último caso lo soltó por otra razón."""
    pid = _participante(cur, u)
    f = db.uno(cur, """SELECT tipo, caso_id, datos FROM invoke.evento
                       WHERE participante_id = %s AND tipo IN ('caso_asignado', 'caso_liberado')
                       ORDER BY ocurrido_en DESC, id DESC LIMIT 1""", (pid,))
    if not f or f["tipo"] != "caso_liberado" or (f["datos"] or {}).get("motivo") != LIBERADO_POR_RECALCULO:
        return None
    return {"caso_id": f["caso_id"], "texto": f["datos"].get("detalle") or NO_CORRESPONDE}


NO_DISCABLE = "telefono_no_discable"
# C105, R105.3: el motivo del 409 de un discado con la llamada anterior del puesto todavía abierta.
LLAMADA_EN_CURSO = "llamada_en_curso"


def saltar_caso(cur, u: Usuario, caso_id: int, motivo: str, detalle: str = "") -> None:
    """Devuelve a la cola un caso asignado que todavía no se llamó (preview).

    Con motivo «teléfono no discable» (C11) no es un salteo común: la base empuja
    `disponible_desde` unas horas y el caso queda en la lista de la coordinación
    (migración 0017). No es un intento y no cuenta como tal.
    """
    pid = _participante(cur, u)
    ce = db.uno(cur, """SELECT ce.*, e.permite_devolver FROM invoke.caso_estado ce
                        JOIN invoke.estudio e ON e.id = ce.estudio_id WHERE ce.caso_id = %s""", (caso_id,))
    if not ce or ce["asignado_a"] != pid:
        raise ErrorHttp(409, "ese caso no está asignado a vos")
    if ce["estado"] == "en_llamada":
        raise ErrorHttp(409, "el caso ya tiene una llamada: clasificalo")
    datos = {"motivo": (motivo or "").strip() or "saltado", "salteo": True}
    # C26, R26.2: con el parámetro apagado no hay salteo común, aunque lo pida una pantalla vieja.
    # La base lo vuelve a mirar (evento_validar_salteo).
    if not ce["permite_devolver"] and datos["motivo"] != NO_DISCABLE:
        raise ErrorHttp(409, "en este estudio no se devuelven casos a la cola")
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


class SinCanales(ErrorHttp):
    """C90, R90.6: el tope global de llamadas simultáneas frenó un discado del puesto. No es un hecho del
    caso (nunca hubo llamada): no hay evento, ni intento, ni disposición, y el caso sigue como estaba.
    Quien lo atrapa lo cuenta en `invoke.rechazo_por_tope` (R90.11), que no es el registro de eventos."""

    def __init__(self, camino: str, estudio_id: int | None, participante_id: int | None):
        super().__init__(409, SIN_CANALES, {"motivo": "sin_canales"})
        self.camino, self.estudio_id, self.participante_id = camino, estudio_id, participante_id


def registrar_sin_canales(cur, e: SinCanales) -> None:
    db.uno(cur, "SELECT invoke.registrar_rechazo_por_tope(%s, %s, %s)", (e.camino, e.estudio_id, e.participante_id))


# C100, R100.6: la liberación que hace el recálculo (motivo del `caso_liberado`) y el comienzo de lo que lee el puesto.
LIBERADO_POR_RECALCULO = "recalculo"
NO_CORRESPONDE = "Este caso ya no corresponde llamarlo"
PISTA_NO_ELEGIBLE = "caso_no_elegible:"


class CasoNoElegible(ErrorHttp):
    """C100, R100.6: la base rechazó discar un caso que ya no es elegible (cerrado, de otro encuestador o con su próximo
    intento en el futuro), aunque el puesto todavía lo mostrara. Como SinCanales, no es un hecho del caso: no hubo
    llamada ni intento. Quien lo atrapa lo cuenta en `invoke.discado_rechazado`. `por`: cerrado, no_asignado o
    no_disponible."""

    def __init__(self, mensaje: str, por: str, camino: str, estudio_id: int | None, caso_id: int | None,
                 participante_id: int | None):
        super().__init__(409, mensaje, {"motivo": "no_elegible", "por": por})
        self.por, self.camino = por, camino
        self.estudio_id, self.caso_id, self.participante_id = estudio_id, caso_id, participante_id


def registrar_no_elegible(cur, e: CasoNoElegible) -> None:
    db.uno(cur, "SELECT invoke.registrar_discado_rechazado(%s, %s, %s, %s, %s)",
           (e.camino, e.estudio_id, e.caso_id, e.participante_id, e.por))


def _no_asignado(cur, camino: str, caso_id: int, pid: int) -> None:
    """El caso de la pantalla ya no está a nombre de este puesto. Si es porque ya no corresponde llamarlo (un recálculo
    lo cerró o lo dejó para más tarde, o lo tiene otro), se dice eso, con las palabras de la base (R100.6); si no, el
    409 de siempre."""
    r = db.uno(cur, "SELECT * FROM invoke.caso_no_discable(%s, %s)", (caso_id, pid))
    if r and r["motivo"]:
        raise CasoNoElegible(r["texto"], r["motivo"], camino, r["estudio_id"], caso_id, pid)
    raise ErrorHttp(409, "ese caso no está asignado a vos")


def _originar(cur, camino: str, **kw) -> None:
    """La `llamada_originada` del puesto, en un savepoint: si el tope la rechaza se deshace solo el
    insert y lo que vino antes en la transacción (la asignación del caso, en el disparo de C25) queda.
    C100, R100.6: lo mismo si la base dice que el caso ya no corresponde llamarlo."""
    try:
        with cur.connection.transaction():
            db.evento(cur, "llamada_originada", **kw)
    except psycopg.errors.ConfigurationLimitExceeded:
        raise SinCanales(camino, kw.get("estudio_id"), kw.get("participante_id")) from None
    except psycopg.errors.CheckViolation as e:
        # C105, R105.4: con una entrevista abierta y el caso en el tope de intentos, la base no deja salir otra llamada
        # («Llamar» o «Llamar a otro número»): la llamada nueva cuenta para el tope.
        if (e.diag.message_hint or "") != "sin_intentos":
            raise
        raise ErrorHttp(409, e.diag.message_primary) from None
    except psycopg.errors.ObjectNotInPrerequisiteState as e:
        pista = e.diag.message_hint or ""
        if not pista.startswith(PISTA_NO_ELEGIBLE):
            raise
        raise CasoNoElegible(e.diag.message_primary or NO_CORRESPONDE, pista[len(PISTA_NO_ELEGIBLE):], camino,
                             kw.get("estudio_id"), kw.get("caso_id"), kw.get("participante_id")) from None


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
    elif r["situacion"] == "tipo_no_habilitado":
        r["mensaje"] = texto_tipo_no_habilitado(r["tipo_nombre"], r["numero_normalizado"])
    return r


def _discable(cur, numero: str, estudio_id: int | None = None) -> str:
    """Normaliza con la función de la base y corta si no se puede discar a mano: un número de
    cualquier tipo (C17, R17.5) que no esté en la lista de los que nunca se discan. C64, R64.4: y
    que el estudio disque (lo vuelve a mirar el disparador de llamada_originada)."""
    r = db.uno(cur, """SELECT n.n, invoke.numero_es_prohibido(n.n) AS prohibido, t.clave AS tipo, t.nombre,
                              invoke.tipo_habilitado(%s::bigint, t.clave) AS habilitado
                       FROM (SELECT invoke.normalizar_telefono(%s) AS n) n
                       LEFT JOIN invoke.tipo_numero t ON t.clave = invoke.tipo_de_numero(n.n)""", (estudio_id, numero))
    if r["prohibido"]:
        raise DiscadoProhibido(numero, r["n"])
    if not r["tipo"]:
        raise ErrorHttp(400, f"«{numero}» no es un número que se pueda discar. Se disca un número de alguno de "
                             f"estos tipos: {_tipos_discables(cur, estudio_id)}")
    if not r["habilitado"]:
        raise ErrorHttp(409, texto_tipo_no_habilitado(r["nombre"], r["n"]))
    return r["n"]


def texto_tipo_no_habilitado(nombre: str, normalizado: str) -> str:
    """R64.4: el número es válido; es este estudio el que no disca ese tipo."""
    return (f"Este estudio no disca números de tipo «{nombre}» ({normalizado}). Si hace falta llamarlo, "
            "pedile a un administrador que lo habilite en los parámetros del estudio.")


def _tipos_discables(cur, estudio_id: int | None = None) -> str:
    """Todos los tipos que el estudio disca, también los que no se cargan en la guía: a mano se
    disca cualquiera de ellos."""
    return "; ".join(f"{t['nombre']} (ej. {t['ejemplo']})"
                     for t in db.todos(cur, """SELECT nombre, ejemplo FROM invoke.tipo_numero
                                              WHERE invoke.tipo_habilitado(%s::bigint, clave) ORDER BY orden, clave""",
                                       (estudio_id,)))


def resolver_numero(cur, u: Usuario, datos: dict) -> dict:
    """Diálogo de tres opciones (política de casos fuera de marco). No se puede saltear."""
    pid = _participante(cur, u)
    opcion = datos.get("opcion")
    numero = (datos.get("numero") or "").strip()
    if opcion in ("mismo_caso", "derivado", "reemplazo_manual", "administrativa"):
        _discable(cur, numero, _estado(cur, pid)["estudio_id"])
    if opcion == "mismo_caso":
        caso = db.uno(cur, "SELECT caso_id, estudio_id FROM invoke.caso_estado WHERE asignado_a = %s", (pid,))
        if not caso:
            raise ErrorHttp(409, "«otro teléfono del mismo caso» requiere un caso abierto")
        # C105 (DI-263): la misma función que «Agregar teléfono»; suma lista negra y otro caso, que antes solo miraba
        # la pantalla con clasificar.
        tel = _agregar_del_puesto(cur, u, pid, caso["caso_id"], caso["estudio_id"], numero)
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


# ─────────────────────────────── C105: «Agregar teléfono» ───────────────────────────────

def texto_no_se_agrega(cur, r: dict, numero: str, estudio_id: int | None) -> str:
    """C105, R105.5: por qué un número no se agrega al caso, con las palabras del discado a mano. Decide la base
    (`clasificar_numero`, dentro de `agregar_telefono_del_puesto`)."""
    situacion = r.get("situacion")
    if situacion == "prohibido":
        return f"{PROHIBIDO}: no se agrega."
    if situacion == "no_discable":
        return (f"«{numero}» no es un número que se pueda discar: no se agrega. Se disca un número de alguno de "
                f"estos tipos: {_tipos_discables(cur, estudio_id)}")
    if situacion == "tipo_no_habilitado":
        return texto_tipo_no_habilitado(r.get("tipo_nombre") or r.get("tipo") or "", r.get("numero_normalizado") or numero)
    if situacion == "lista_negra":
        return "Ese número pidió no ser llamado nunca más: no se agrega."
    if situacion == "en_caso_actual":
        return "Ese número ya es de este caso."
    if situacion == "en_otro_caso":
        return f"Ese número ya está en el caso {r.get('caso_id')} de este estudio: no se agrega."
    return "Ese número no se puede agregar."


def _agregar_del_puesto(cur, u: Usuario, pid: int, caso_id: int, estudio_id: int, numero: str) -> int:
    r = db.uno(cur, "SELECT invoke.agregar_telefono_del_puesto(%s, %s, %s, %s) AS r", (pid, caso_id, numero, u.uid))["r"]
    if not r["agregado"]:
        raise ErrorHttp(409, texto_no_se_agrega(cur, r, numero, estudio_id), {"situacion": r.get("situacion")})
    return r["telefono_id"]


def agregar_telefono(cur, u: Usuario, caso_id: int, numero: str) -> dict:
    """C105, R105.5: con un caso asignado, el encuestador agrega un número sin discarlo. Queda secundario, al final, con
    `telefono_agregado` y él como autor (lo hace la base). Nada se disca, así que un prohibido no deja
    `discado_prohibido`. Devuelve los teléfonos del caso, para que el número quede enseguida para «Llamar»."""
    pid = _participante(cur, u)
    ce = db.uno(cur, "SELECT asignado_a, estudio_id FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
    if not ce or ce["asignado_a"] != pid:
        raise ErrorHttp(409, "Sin un caso asignado no se agrega un teléfono: ese caso no está asignado a vos.")
    numero = (numero or "").strip()
    if not any(ch.isdigit() for ch in numero):
        raise ErrorHttp(400, "Escribí el número que te dieron.")
    tel = _agregar_del_puesto(cur, u, pid, caso_id, ce["estudio_id"], numero)
    return {"telefono_id": tel, "telefonos": muestra.telefonos_del_caso(cur, caso_id)}


def llamar(cur, u: Usuario, datos: dict) -> dict:
    """Manual y preview: el encuestador inicia la llamada (desde la ficha o el teclado). C105, R105.4: con
    `otro_numero`, «Llamar a otro número» después de un corte, en cualquier modo (_otro_numero)."""
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if pe["estado"] == "desconectado":
        raise ErrorHttp(409, "no hay sesión abierta")
    if pe.get("llamada_id"):
        raise ErrorHttp(409, "ya hay una llamada en curso", {"motivo": LLAMADA_EN_CURSO})
    if not pe.get("canal_audio"):
        raise ErrorHttp(409, "el audio del puesto no está conectado")
    est = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (pe["estudio_id"],))
    llamada = str(uuid.uuid4())
    if datos.get("administrativa"):
        numero = (datos.get("numero") or "").strip()
        if est["modo_discado"] != "manual":
            raise ErrorHttp(409, "las llamadas administrativas se hacen en estudios con discado manual")
        normalizado = _discable(cur, numero, est["id"])
        _originar(cur, "administrativa", estudio_id=est["id"], llamada_id=llamada, participante_id=pid,
                  datos={"numero": numero, "numero_normalizado": normalizado, "modo": "manual",
                         "tipo": "administrativa", "grabar": False})
    else:
        caso_id = int(datos["caso_id"])
        ce = db.uno(cur, "SELECT * FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
        if not ce or ce["asignado_a"] != pid:
            _no_asignado(cur, "disparo" if datos.get("disparo") == "automatico" else "llamar", caso_id, pid)
        tel = db.uno(cur, """SELECT t.*, EXISTS (SELECT 1 FROM invoke.lista_negra l WHERE l.numero_normalizado = t.numero_normalizado) AS bloqueado,
                                    invoke.telefono_discable(t.numero_normalizado) AS discable
                             FROM invoke.telefono t WHERE t.id = %s AND t.caso_id = %s""",
                     (datos.get("telefono_id"), caso_id))
        if not tel:
            raise ErrorHttp(409, "el número no pertenece al caso: clasificalo primero")
        if datos.get("otro_numero"):
            _otro_numero(cur, pid, ce, tel["id"])
        if tel["bloqueado"]:
            raise ErrorHttp(409, "ese número está en la lista de no volver a llamar")
        if not tel["discable"]:
            if db.uno(cur, "SELECT invoke.numero_es_prohibido(%s) AS p", (tel["numero_normalizado"],))["p"]:
                raise DiscadoProhibido(tel["numero"], tel["numero_normalizado"])
            # Solo un teléfono cargado antes de la 0013, o de un tipo que se borró después.
            raise ErrorHttp(409, f"«{tel['numero']}» no es de ningún tipo de número que se pueda discar")
        # C64: un teléfono del caso de un tipo que el estudio no disca lo frena la base al originar
        # (evento_validar_discado), con el motivo; el pool y el disparo automático ya no lo eligen.
        numero, normalizado = tel["numero"], tel["numero_normalizado"]
        extra = {}
        if datos.get("disparo") == "automatico":
            # C25, R25.3: el mismo hecho que una llamada a mano, con un dato que dice que salió sola.
            if not est["disparo_automatico"]:
                raise ErrorHttp(409, "en este estudio la llamada no sale sola")
            extra["disparo"] = "automatico"
        _originar(cur, "disparo" if extra else "llamar", estudio_id=est["id"], caso_id=caso_id, llamada_id=llamada,
                  participante_id=pid,
                  datos={"telefono_id": tel["id"], "numero": numero, "numero_normalizado": normalizado,
                         "modo": est["modo_discado"], "tipo": "encuesta",
                         # Encargo de cierre H2: se graban todas las llamadas de encuesta.
                         "grabar": True, **extra})
    cur.execute("""INSERT INTO invoke.comando_telefonia (tipo, participante_id, llamada_id, datos)
                   VALUES ('originar', %s, %s, %s)""",
                (pid, llamada, db.Jsonb({"numero": numero, "numero_normalizado": normalizado,
                                         "canal_participante": pe["canal_audio"]})))
    return {"llamada_id": llamada, "numero": numero}


def _otro_numero(cur, pid: int, ce: dict, telefono_id: int) -> None:
    """C105, R105.4: «Llamar a otro número» llama a uno de los otros teléfonos discables del caso (los de la ficha,
    `muestra.otros_numeros`). La llamada que terminó tiene que estar calificada: si conectó con el encuestador y todavía
    no tiene disposición, primero se califica la línea (si no, ese intento quedaría sin resultado); con el detector
    diciendo que atendió una persona es Contesta y la escribe el sistema, como al aceptar (_asegurar_contesta). Si había
    una entrevista abierta, la base marca la llamada nueva con `retoma` y la entrevista sigue en ella."""
    caso_id = ce["caso_id"]
    u = db.uno(cur, """
        SELECT u.llamada_id::text AS llamada_id,
               EXISTS (SELECT 1 FROM invoke.evento d WHERE d.llamada_id = u.llamada_id AND d.tipo = 'disposicion_telefono') AS calificada,
               EXISTS (SELECT 1 FROM invoke.evento a WHERE a.llamada_id = u.llamada_id AND a.tipo = 'amd_resultado'
                         AND upper(a.datos ->> 'resultado') = 'HUMAN') AS persona
        FROM (SELECT e.llamada_id FROM invoke.evento e WHERE e.caso_id = %s AND e.tipo = 'llamada_originada'
                AND e.datos ->> 'tipo' = 'encuesta' ORDER BY e.id DESC LIMIT 1) u
        WHERE EXISTS (SELECT 1 FROM invoke.evento c WHERE c.llamada_id = u.llamada_id AND c.tipo = 'llamada_conectada'
                        AND c.participante_id = %s)""", (caso_id, pid))
    if u and not u["calificada"]:
        if not u["persona"]:
            raise ErrorHttp(409, "Primero calificá la línea de la llamada que terminó; después podés llamar a otro número.")
        _asegurar_contesta(cur, pid, caso_id, u["llamada_id"], {"disp_tel_sistema": True})
    otros = muestra.otros_numeros(cur, caso_id)
    if any(o["id"] == telefono_id for o in otros):
        return
    tope = db.uno(cur, "SELECT tope_intentos_caso AS t FROM invoke.estudio WHERE id = %s", (ce["estudio_id"],))["t"]
    if ce["intentos"] >= tope:
        raise ErrorHttp(409, f"No quedan intentos: el caso ya hizo {ce['intentos']} de {tope}. "
                             "Cerrá la entrevista con Agendar o Interrumpir.")
    raise ErrorHttp(409, "Ese no es otro número discable del caso.")


# Lo que el puesto puede pedir sobre la llamada en curso: solo lo que services/ari ejecuta. «transferir»
# no está: la transferencia de llamada (C90, P-07) se descartó el 22/12 y ari la rechazaba con «comando
# no soportado», así que encolarla era encolar un comando para que muera (DI-201).
COMANDOS_DE_LLAMADA = ("colgar", "mudo", "dtmf")


def comando(cur, u: Usuario, tipo: str, datos: dict | None = None) -> None:
    pid = _participante(cur, u)
    pe = _estado(cur, pid)
    if tipo not in COMANDOS_DE_LLAMADA:
        raise ErrorHttp(400, "comando inválido")
    if not pe.get("llamada_id"):
        raise ErrorHttp(409, "no hay llamada en curso")
    cur.execute("""INSERT INTO invoke.comando_telefonia (tipo, participante_id, llamada_id, datos, autor)
                   VALUES (%s, %s, %s, %s, %s)""", (tipo, pid, pe["llamada_id"], db.Jsonb(datos or {}), u.uid))


# ─────────────────────────────── entrevista ───────────────────────────────

def respuestas_vigentes(cur, caso_id: int) -> dict[str, Any]:
    return fdr.vigentes(cur, caso_id)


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
    # C91: los enunciados de la versión, calculados en la base (no viaja la definición entera). C106, R106.2: la versión
    # es la de la entrevista del caso (invoke.cuestionario_de_entrevista), no la vigente del estudio: una parcial que
    # se retoma después de un cambio de cuestionario sigue guardando con el suyo.
    cq = db.uno(cur, """SELECT q.id, ARRAY(SELECT x ->> 'id' FROM jsonb_path_query(q.definicion,
                               'strict $.bloques[*].pantallas[*].preguntas[*] ? (@.tipo == "enunciado")') x) AS enunciados
                        FROM invoke.cuestionario q WHERE q.id = %s""", (cuestionarios.de_entrevista(cur, caso_id),))
    # Un enunciado no ocupa variable (R91.2): lo que diga ser suyo se descarta en silencio. Es la defensa contra
    # un puesto que no recargó y lo lee como pregunta (mandaría E1: null); un 400 trabaría la pantalla entera.
    enunciados = set(cq["enunciados"] or ()) if cq else set()
    respuestas = {k: v for k, v in respuestas.items() if partir(k)[0].split(".", 1)[0] not in enunciados}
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


def definicion_para_puesto(cur, u: Usuario, cuestionario_id: int) -> dict:
    """C106: la definición de una versión que el puesto puede necesitar: la vigente del estudio de su sesión, o la de la
    entrevista de un caso que tiene asignado (una parcial empezada con otro cuestionario o con otra versión)."""
    pid = _participante(cur, u)
    q = db.uno(cur, """
        SELECT q.id, q.version, q.definicion, b.nombre FROM invoke.cuestionario q
        JOIN invoke.cuestionario_base b ON b.id = q.base_id
        WHERE q.id = %(q)s AND q.publicado_en IS NOT NULL
          AND (EXISTS (SELECT 1 FROM invoke.participante_estado pe JOIN invoke.cuestionario_vigente v ON v.estudio_id = pe.estudio_id
                       WHERE pe.participante_id = %(p)s AND v.id = q.id)
               OR EXISTS (SELECT 1 FROM invoke.caso_estado ce WHERE ce.asignado_a = %(p)s
                          AND invoke.cuestionario_de_entrevista(ce.caso_id) = q.id))""", {"q": cuestionario_id, "p": pid})
    if not q:
        raise ErrorHttp(404, "esa versión del cuestionario no es de tu sesión ni de un caso tuyo")
    return q


def iniciar_encuesta(cur, u: Usuario, caso_id: int, llamada_id: str | None) -> None:
    pid = _participante(cur, u)
    _exigir_caso_propio(cur, pid, caso_id)
    db.evento(cur, "encuesta_iniciada", caso_id=caso_id, participante_id=pid, llamada_id=llamada_id)


def evaluar_cuotas(cur, u: Usuario, caso_id: int, respuestas: dict) -> list[dict]:
    """Las cuotas llenas en que cae el caso, en vivo. La base suma las respuestas vigentes a las en curso (0019).
    C101, R101.3: solo con las del recorrido actual. El puesto manda todo lo que tiene en memoria, también lo de
    una rama abandonada, así que el filtro lo hace el servidor."""
    _exigir_caso_propio(cur, _participante(cur, u), caso_id)
    return fdr.cuotas_llenas(cur, caso_id, respuestas)


def finalizar(cur, u: Usuario, datos: dict, cuotas: list[int] | None = None) -> dict:
    """Clasificación del intento: disposición de teléfono y, si contestó, de encuesta.

    C100, R100.7: `cuotas` son las cuotas llenas que sacaron al caso Fuera de Cuota (las calcula
    `terminar_encuesta`; nunca vienen del cuerpo de la ruta) y quedan en la disposición 6.

    C101, R101.4: todas las salidas del puesto con disposición de encuesta pasan por acá (terminar, interrumpir,
    agendar, calificar la encuesta), así que acá corre el descarte de lo que quedó fuera del recorrido: Completa lo
    valida y descarta con la regla de cierre; las demás descartan con la regla de su disposición, sin frenar el
    cierre si el cuestionario tiene una expresión inválida."""
    pid = _participante(cur, u)
    caso_id = int(datos["caso_id"])
    llamada_id = datos.get("llamada_id")
    siguiente = datos.get("siguiente_estado") or "disponible"
    # C107, R107.2: «Pausa al terminar» trae el tipo que eligió al tocarlo; sin tipo no se escribe nada.
    tipo_pausa = _tipo_pausa(datos.get("tipo_pausa_id")) if siguiente == "pausa" else None
    # Una disposición de teléfono es el resultado de una llamada: sin llamada no hay
    # intento, y sin intento no hay nada que clasificar (C11). Antes esto se salteaba el
    # registro en silencio y liberaba el caso intacto, que volvía a entregarse enseguida.
    if not llamada_id:
        raise ErrorHttp(400, "no se puede clasificar un intento sin llamada: devolvé el caso a la cola")
    _exigir_caso_propio(cur, pid, caso_id, llamada_id)
    disp_tel = datos.get("disposicion_telefono")
    disp_enc = datos.get("disposicion_encuesta")
    aviso_cuota = None
    nota = (datos.get("nota") or "").strip()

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
            _validar_completa(cur, caso_id, pid, llamada_id)
        else:
            fdr.descartar_sin_frenar(cur, caso_id, regla=regla_de(disp_enc, fdr.efecto(cur, caso_id, disp_enc)),
                                     participante_id=pid, llamada_id=llamada_id)
        # R101.5: la marca de que la entrevista se tomó con el recorrido actual (fdr.MARCA_RECORRIDO).
        d = {"codigo": disp_enc, "origen": datos.get("origen", "encuestador"), **fdr.MARCA_RECORRIDO}
        if d["origen"] not in ("encuestador", "sistema"):
            raise ErrorHttp(400, "origen inválido")
        if cuotas and disp_enc == FUERA_DE_CUOTA and d["origen"] == "sistema":
            d["cuotas"] = sorted({int(x) for x in cuotas})
        if datos.get("motivo"):
            d["motivo"] = str(datos["motivo"]).strip()
        # C27: el motivo frecuente y las observaciones de una interrupción, aparte del texto.
        for k in ("motivo_frecuente", "observaciones"):
            if str(datos.get(k) or "").strip():
                d[k] = str(datos[k]).strip()
        if datos.get("agenda"):
            ag = datos["agenda"]
            # C23, R23.1: la clase es parte de la agenda y no tiene valor por defecto. La base la
            # vuelve a exigir; acá se dice con un 400 antes de escribir nada.
            if ag.get("clase") not in CLASES_AGENDA:
                raise ErrorHttp(400, "elegí si la hora es un compromiso (hard: la persona dijo «llamame a esa hora») "
                                     "o una preferencia (soft: «probá a la tarde»)")
            d.update({"agenda_desde": ag["desde"], "agenda_hasta": ag.get("hasta"), "clase": ag["clase"],
                      "preservar_encuestador": bool(ag.get("preservar_encuestador", True))})
        if nota:
            # C31, R31.3: la nota del diálogo de agenda se escribe antes de la disposición: si la nota
            # no pasa (vacía, larga), no queda agendado a medias.
            escribir_nota(cur, u, caso_id, nota, llamada_id=llamada_id, origen="agenda")
        db.evento(cur, "disposicion_encuesta", caso_id=caso_id, llamada_id=llamada_id, participante_id=pid, datos=d)
        if datos.get("agenda"):
            aviso_cuota = _aviso_cuota_llena(cur, caso_id)
    elif disp_tel == 4:
        raise ErrorHttp(400, "si contestó, la encuesta necesita su disposición")

    # Si el caso quedó asignado sin acción pendiente, se libera. Con la guardia de arriba solo
    # se llega acá con el intento registrado, que es cuando corresponde liberar.
    ce = db.uno(cur, "SELECT estado, asignado_a FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
    ce["eslabon"] = muestra.eslabon_abierto(cur, caso_id)
    if ce["asignado_a"] == pid and disp_tel != 4 and sigue_la_cadena(ce):
        # C105, R105.3: preview con disparo automático y una disposición de la cadena (9 o 8 del encuestador). La base
        # dejó el caso asignado (no se suelta): sale enseguida la llamada al siguiente número. «Pausa al terminar»
        # espera a que el caso se vaya.
        ficha = muestra.ficha_caso(cur, caso_id)
        ficha["disparo"] = _disparar(cur, u, caso_id)
        return {"caso": ficha}
    if ce["asignado_a"] == pid and disp_tel != 4 and muestra.entrevista_abierta(cur, caso_id, pid):
        # C105, R105.4: la llamada que retomaba una entrevista no dio resultado (9 u 8 del encuestador). La base dejó el
        # caso asignado (`retener`): la entrevista sigue en la pantalla, con «Llamar a otro número», Agendar e
        # Interrumpir. «Pausa al terminar» espera a que el caso se vaya.
        return {"caso": muestra.ficha_caso(cur, caso_id)}
    if ce["asignado_a"] == pid and disp_tel != 4:
        db.evento(cur, "caso_liberado", caso_id=caso_id, participante_id=pid, datos={"motivo": "clasificado"})
    pe = _estado(cur, pid)
    rechazada = None
    if tipo_pausa is not None:
        # C107, R107.2: la pausa empieza con su tipo al terminar el caso; también después de una pausa automática (la
        # de no_atendio). Si la administración desactivó el tipo mientras tanto, la clasificación queda y la pausa no:
        # el puesto queda clasificando (el discador no le entrega nada) y pide el tipo de nuevo.
        if not en_pausa_con_tipo(cur, pid, pe):
            try:
                _pausar(cur, pid, pe["estudio_id"], tipo_pausa)
            except ErrorHttp as e:
                rechazada = e.mensaje
    elif siguiente in ESTADOS_ELEGIBLES and pe["estado"] != siguiente:
        db.evento(cur, "estado_participante", estudio_id=pe["estudio_id"], participante_id=pid, datos={"estado": siguiente})
    r = {"caso": muestra.ficha_caso(cur, caso_id)}
    if rechazada:
        r["pausa_rechazada"] = rechazada
    if aviso_cuota:
        r["aviso"] = aviso_cuota
    return r


def sigue_la_cadena(ce: dict) -> bool:
    """C105, R105.3: la cadena de discado del caso sigue por el puesto que lo tiene (preview con disparo automático): la
    base la dejó abierta (`invoke.eslabon_abierto`) y el caso sigue asignado, sin llamada."""
    return ce["estado"] == "asignado" and (ce.get("eslabon") or {}).get("por") == "puesto"


# ───────────────── C27 a C29: la fila de acciones del intento ─────────────────
#
# Cada acción declara qué escribe y en qué momento se habilita; la pantalla calcula lo mismo
# (web/js/acciones.js) y la API lo vuelve a mirar acá, aunque la pantalla lo haya dejado pasar.
# «Llamada en curso» (DI-125): una llamada de este caso que conectó con este encuestador y que
# todavía no tiene disposición de encuesta. La línea puede haberse cortado ya: si la persona cortó
# a mitad de la entrevista, lo que queda es justamente interrumpirla o agendarla.

def estado_intento(cur, pid: int, caso_id: int, llamada_id: str | None) -> dict:
    if not llamada_id:
        return {"llamada_id": None, "en_curso": False, "conectada": False}
    f = db.uno(cur, """
        SELECT EXISTS (SELECT 1 FROM invoke.evento WHERE llamada_id = %(l)s AND tipo = 'llamada_originada'
                         AND caso_id = %(c)s) AS del_caso,
               EXISTS (SELECT 1 FROM invoke.evento WHERE llamada_id = %(l)s AND tipo = 'llamada_conectada'
                         AND participante_id = %(p)s) AS conectada,
               EXISTS (SELECT 1 FROM invoke.evento WHERE llamada_id = %(l)s AND tipo = 'llamada_finalizada') AS terminada,
               (SELECT (datos ->> 'codigo')::int FROM invoke.evento WHERE llamada_id = %(l)s
                  AND tipo = 'disposicion_telefono' ORDER BY id LIMIT 1) AS disp_tel,
               (SELECT upper(datos ->> 'resultado') FROM invoke.evento WHERE llamada_id = %(l)s
                  AND tipo = 'amd_resultado' ORDER BY id DESC LIMIT 1) AS amd,
               EXISTS (SELECT 1 FROM invoke.evento WHERE llamada_id = %(l)s AND tipo = 'encuesta_iniciada') AS encuesta_iniciada,
               (SELECT datos ->> 'retoma' FROM invoke.evento WHERE llamada_id = %(l)s AND tipo = 'encuesta_iniciada'
                  ORDER BY id LIMIT 1) AS retoma,
               EXISTS (SELECT 1 FROM invoke.evento WHERE llamada_id = %(l)s AND tipo = 'disposicion_encuesta') AS con_disp_enc,
               (SELECT (datos ->> 'rotacion')::int FROM invoke.evento WHERE caso_id = %(c)s AND tipo = 'encuesta_iniciada'
                  AND datos ? 'rotacion' ORDER BY id LIMIT 1) AS rotacion,
               (SELECT asignado_a FROM invoke.caso_estado WHERE caso_id = %(c)s) = %(p)s AS propio""",
                 {"l": llamada_id, "c": caso_id, "p": pid})
    # P-C29: en power y predictivo, con el detector diciendo que atendió una persona, la línea ya
    # está calificada (Contesta) y el encuestador no decide nada.
    amd_humano = f["amd"] == "HUMAN"
    en_curso = bool(f["del_caso"] and f["conectada"] and not f["con_disp_enc"] and f["propio"]
                    and f["disp_tel"] in (None, CONTESTA))
    return {"llamada_id": llamada_id, "en_curso": en_curso, "conectada": f["conectada"], "terminada": f["terminada"],
            "disp_tel": f["disp_tel"] if f["disp_tel"] is not None else (CONTESTA if amd_humano else None),
            "disp_tel_sistema": amd_humano, "encuesta_iniciada": f["encuesta_iniciada"],
            # C84, R84.3: el ordinal de rotación del caso, que la base fijó en su primer encuesta_iniciada.
            # El puesto arma el motor con él, y el servidor también (fuera_de_recorrido.contexto): el mismo orden.
            "rotacion": f["rotacion"],
            # C105, R105.4: la entrevista de esta llamada retoma la de otra (la que se cortó); los otros números del
            # caso para «Llamar a otro número»; y la llamada de la entrevista abierta, a la que vuelve el puesto si la
            # llamada nueva no contesta.
            "retoma": f["retoma"], "otros_numeros": muestra.otros_numeros(cur, caso_id) if f["propio"] else [],
            "entrevista": muestra.entrevista_abierta(cur, caso_id, pid) if f["propio"] else None,
            # C106, R106.2: la versión del cuestionario de la entrevista (la que fijó la base en encuesta_iniciada, o con
            # la que empezaría). Si se publicó otra entre la ficha y «Acepta», el puesto rearma el motor con esta.
            "cuestionario": muestra.cuestionario_del_caso(cur, caso_id) if f["del_caso"] else None}


def _en_curso(cur, pid: int, datos: dict, accion: str) -> tuple[int, str, dict]:
    caso_id = int(datos["caso_id"])
    llamada_id = datos.get("llamada_id")
    it = estado_intento(cur, pid, caso_id, llamada_id)
    if not it["en_curso"]:
        raise ErrorHttp(409, EN_CURSO.format(accion))
    return caso_id, llamada_id, it


def _asegurar_contesta(cur, pid: int, caso_id: int, llamada_id: str, it: dict) -> None:
    """La disposición de encuesta exige 4 en la línea (la base lo hace cumplir). Interrumpir y agendar
    la dejan puesta si falta: son contactos (R27.2, R28.2). Con el detector diciendo persona, la
    escribe el sistema."""
    ya = db.uno(cur, "SELECT 1 FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_telefono'", (llamada_id,))
    if ya:
        return
    datos = {"codigo": CONTESTA, "automatica": bool(it.get("disp_tel_sistema"))}
    if it.get("disp_tel_sistema"):
        datos["por"] = "amd"
    db.evento(cur, "disposicion_telefono", caso_id=caso_id, llamada_id=llamada_id, participante_id=pid, datos=datos)


def _cierre(cur, u: Usuario, datos: dict, cuotas: list[int] | None = None, **disp) -> dict:
    """Las salidas que cierran el intento pasan por `finalizar` (C11, liberar, pausa al terminar)."""
    d = {"caso_id": datos["caso_id"], "llamada_id": datos["llamada_id"], **disp}
    if datos.get("siguiente_estado"):
        d["siguiente_estado"] = datos["siguiente_estado"]
    if datos.get("tipo_pausa_id") is not None:
        d["tipo_pausa_id"] = datos["tipo_pausa_id"]
    return finalizar(cur, u, d, cuotas=cuotas)


def calificar_llamada(cur, u: Usuario, datos: dict) -> dict:
    """R29.1: lo que el encuestador decide de la línea con la llamada conectada. 4 deja el intento
    abierto (lo que sigue es «Calificar encuesta»); las demás lo cierran ahí mismo."""
    pid = _participante(cur, u)
    try:
        codigo = int(datos.get("codigo"))
    except (TypeError, ValueError):
        raise ErrorHttp(400, "falta la disposición de la llamada") from None
    if codigo not in CALIFICAR_LLAMADA:
        raise ErrorHttp(400, "desde el puesto se califica la llamada como Contesta, No volver a llamar, "
                             "Desconectado o Contestador verificado; las demás las registra el sistema")
    caso_id, llamada_id, it = _en_curso(cur, pid, datos, "calificar la llamada")
    if it["disp_tel_sistema"]:
        raise ErrorHttp(409, "el detector ya determinó que atendió una persona: la llamada queda como Contesta")
    if it["disp_tel"] is not None:
        raise ErrorHttp(409, "la llamada ya está calificada")
    if codigo != CONTESTA:
        return _cierre(cur, u, datos, disposicion_telefono=codigo)
    db.evento(cur, "disposicion_telefono", caso_id=caso_id, llamada_id=llamada_id, participante_id=pid,
              datos={"codigo": CONTESTA, "automatica": False})
    _seguir_entrevista(cur, pid, caso_id, llamada_id)
    return {"intento": estado_intento(cur, pid, caso_id, llamada_id)}


def _seguir_entrevista(cur, pid: int, caso_id: int, llamada_id: str) -> None:
    """C105, R105.4: contestó la llamada que retoma una entrevista (la base la marcó con `retoma` al originarla). La
    entrevista sigue donde quedó: `encuesta_iniciada` en esta llamada, con la que retoma; la rotación es la del caso
    (la fija la base en el primer `encuesta_iniciada`) y las respuestas son del caso. El puesto sigue en la misma
    pantalla, sin «Calificar encuesta»."""
    abierta = muestra.entrevista_abierta(cur, caso_id, pid)
    if not abierta or not db.uno(cur, """SELECT 1 AS x FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'
                                         AND datos ? 'retoma'""", (llamada_id,)):
        return
    db.evento(cur, "encuesta_iniciada", caso_id=caso_id, participante_id=pid, llamada_id=llamada_id,
              datos={"retoma": abierta})


def calificar_encuesta(cur, u: Usuario, datos: dict) -> dict:
    """R29.2: con 4 en la línea. «Acepta» abre el cuestionario sin escribir disposición; No es un
    hogar, Rechazada y No cumple condición cierran el caso, con motivo si la disposición lo pide."""
    pid = _participante(cur, u)
    caso_id, llamada_id, it = _en_curso(cur, pid, datos, "calificar la encuesta")
    if it["disp_tel"] != CONTESTA:
        raise ErrorHttp(409, "primero calificá la llamada: la encuesta se califica cuando contestó (4)")
    if it["encuesta_iniciada"]:
        raise ErrorHttp(409, "la entrevista ya empezó: las salidas son Agendar, Interrumpir y Terminar encuesta")
    _asegurar_contesta(cur, pid, caso_id, llamada_id, it)
    salida = datos.get("salida")
    if salida == "acepta":
        db.evento(cur, "encuesta_iniciada", caso_id=caso_id, participante_id=pid, llamada_id=llamada_id)
        return {"intento": estado_intento(cur, pid, caso_id, llamada_id)}
    try:
        codigo = int(salida)
    except (TypeError, ValueError):
        raise ErrorHttp(400, "salida inválida: acepta, 22, 4 u 8") from None
    if codigo not in CALIFICAR_ENCUESTA:
        raise ErrorHttp(400, "salida inválida: acepta, 22 (No es un hogar), 4 (Rechazada) u 8 (No cumple condición)")
    _exigir_motivo(cur, caso_id, codigo, datos.get("motivo"))
    return _cierre(cur, u, datos, disposicion_telefono=CONTESTA, disposicion_encuesta=codigo,
                   motivo=(datos.get("motivo") or "").strip() or None)


def _exigir_motivo(cur, caso_id: int, codigo: int, motivo: str | None) -> None:
    """La base lo vuelve a exigir; acá se dice con un 400 antes de escribir nada."""
    d = db.uno(cur, """SELECT d.comportamiento, d.etiqueta FROM invoke.caso c JOIN invoke.estudio e ON e.id = c.estudio_id
                       JOIN invoke.disposicion_encuesta d ON d.version_diccionario = e.version_diccionario AND d.codigo = %s
                       WHERE c.id = %s""", (codigo, caso_id))
    if not d:
        raise ErrorHttp(400, f"la disposición {codigo} no existe en el diccionario del estudio")
    if d["comportamiento"] == 21 and not (motivo or "").strip():
        raise ErrorHttp(400, f"«{d['etiqueta']}» pide un motivo")


def interrumpir(cur, u: Usuario, datos: dict) -> dict:
    """C27: atajo a la disposición 7, con un motivo de la lista corta y observaciones libres."""
    pid = _participante(cur, u)
    caso_id, llamada_id, it = _en_curso(cur, pid, datos, "interrumpir una entrevista")
    clave = (datos.get("motivo_frecuente") or "").strip()
    m = db.uno(cur, "SELECT * FROM invoke.motivo_interrupcion WHERE clave = %s", (clave,))
    if not m:
        raise ErrorHttp(400, "elegí el motivo de la interrupción")
    obs = (datos.get("observaciones") or "").strip()
    if m["exige_observaciones"] and not obs:
        raise ErrorHttp(400, f"con «{m['etiqueta']}» hay que escribir las observaciones")
    _asegurar_contesta(cur, pid, caso_id, llamada_id, it)
    return _cierre(cur, u, datos, disposicion_telefono=CONTESTA, disposicion_encuesta=INTERRUMPIDA,
                   motivo=f"{m['etiqueta']}: {obs}" if obs else m["etiqueta"], motivo_frecuente=clave,
                   observaciones=obs or None)


def agendar(cur, u: Usuario, datos: dict) -> dict:
    """C28: atajo a la disposición 5, con el mismo diálogo de agenda (día, desde, hasta, «que la
    retome yo», hard o soft) y, de C31, una nota opcional."""
    pid = _participante(cur, u)
    caso_id, llamada_id, it = _en_curso(cur, pid, datos, "agendar")
    if not datos.get("agenda"):
        raise ErrorHttp(400, "falta la agenda: día, desde y hasta")
    _asegurar_contesta(cur, pid, caso_id, llamada_id, it)
    return _cierre(cur, u, datos, disposicion_telefono=CONTESTA, disposicion_encuesta=AGENDADA, agenda=datos["agenda"],
                   nota=datos.get("nota"))


def terminar_encuesta(cur, u: Usuario, datos: dict) -> dict:
    """R29.3: cierra con la disposición que decidió el cuestionario, no con Completa fija. El
    servidor rehace el recorrido con el motor Python y exige que termine ahí. «Fuera de cuota» lo
    decide la cuota: se vuelve a mirar que haya una llena, con las respuestas del recorrido actual
    (C101, R101.3). El descarte de lo que quedó fuera lo hace `finalizar` (R101.4). C100, R100.7: las cuotas
    llenas que lo sacaron quedan en la disposición 6 (son las que vuelven a mirarse para reabrirlo)."""
    pid = _participante(cur, u)
    caso_id, llamada_id, it = _en_curso(cur, pid, datos, "terminar la encuesta")
    if not it["encuesta_iniciada"]:
        raise ErrorHttp(409, "la entrevista no empezó: calificá la encuesta primero")
    llenas = None
    if datos.get("fuera_de_cuota"):
        llenas = [q["cuota_id"] for q in fdr.cuotas_llenas(cur, caso_id, {})]
        if not llenas:
            raise ErrorHttp(409, "ninguna cuota del caso está completa")
        codigo, origen = FUERA_DE_CUOTA, "sistema"
    else:
        try:
            codigo = int(datos.get("codigo"))
        except (TypeError, ValueError):
            raise ErrorHttp(400, "falta la disposición con que termina el cuestionario") from None
        origen = "encuestador"
        if codigo != COMPLETA:     # Completa la valida `finalizar`
            _validar_fin(cur, caso_id, codigo)
        _exigir_motivo(cur, caso_id, codigo, datos.get("motivo"))
    _asegurar_contesta(cur, pid, caso_id, llamada_id, it)
    return _cierre(cur, u, datos, cuotas=llenas, disposicion_telefono=CONTESTA, disposicion_encuesta=codigo,
                   origen=origen, motivo=(datos.get("motivo") or "").strip() or None)


# ─────────────────────────────── C31: notas ───────────────────────────────

def escribir_nota(cur, u: Usuario, caso_id: int, texto: str, llamada_id: str | None = None,
                  origen: str = "panel") -> dict:
    """R31.2: mientras el caso está abierto en el puesto, en cualquier momento."""
    pid = _participante(cur, u)
    _exigir_caso_propio(cur, pid, caso_id, llamada_id)
    return notas.escribir(cur, u, caso_id, texto, participante_id=pid, llamada_id=llamada_id, origen=origen)


def _aviso_cuota_llena(cur, caso_id: int) -> str | None:
    """C21, R21.5: agendar un caso que ya cae en una cuota de pool llena no se impide (la cuota
    puede desocuparse), pero se dice en el momento: si no se desocupa, la agenda no se entrega."""
    f = db.uno(cur, """SELECT invoke.cuota_que_excluye(c.id, invoke.cuotas_pool_llenas_detalle(c.estudio_id)) AS cuota
                       FROM invoke.caso c WHERE c.id = %s""", (caso_id,))
    if not f or not f["cuota"]:
        return None
    return f"La cuota «{f['cuota']}» ya está completa: si no se desocupa, esta agenda no se va a entregar."


def _validar_completa(cur, caso_id: int, pid: int | None = None, llamada_id: str | None = None) -> None:
    """C52, R52.2: al aceptar una completa, cada respuesta vigente de una pantalla que quedó fuera del recorrido se
    reemplaza por un nulo y deja un hecho `respuesta_descartada` con el valor anterior, salvo que el cuestionario diga
    `fuera_de_recorrido: conservar` (R52.3). C101: es la regla de cierre de R101.4."""
    ctx = _validar_fin(cur, caso_id, COMPLETA)
    fdr.descartar(cur, caso_id, regla=CIERRE, participante_id=pid, llamada_id=llamada_id, ctx=ctx)


def _validar_fin(cur, caso_id: int, codigo: int) -> fdr.Contexto:
    """El servidor no confía en el navegador: rehace el recorrido con el motor Python. C29, R29.3:
    vale para cualquier final del cuestionario, no solo para Completa. C101, R101.1: el recorrido lee
    solo las respuestas de su propio camino, así que una respuesta guardada fuera de él no hace
    aceptar ni rechazar el final. Solo valida: el descarte lo hacen `_validar_completa` y `finalizar`."""
    try:
        ctx = fdr.contexto(cur, caso_id)
        if ctx is None:
            raise ErrorHttp(409, "el estudio no tiene cuestionario publicado")
        res = ctx.motor.recorrer(ctx.vigentes)
    except ErrorExpresion as e:
        raise ErrorHttp(422, f"el cuestionario tiene una expresión inválida: {e}") from e
    if res["errores"]:
        pantalla, errs = next(iter(res["errores"].items()))
        raise ErrorHttp(422, f"la entrevista no está completa: {pantalla}: {'; '.join(f'{k}: {v}' for k, v in errs.items())}")
    if res["fin"] != codigo:
        raise ErrorHttp(422, f"el flujo del cuestionario termina con la disposición {res['fin']}, no con {codigo}")
    return ctx


def _que_cuenta_en(cur, caso_id: int, pantalla: str, recibidas: Any) -> dict[str, Any]:
    """C101 (R101.1): lo que cuenta en la pantalla con las respuestas vigentes más las recibidas: lo de una rama
    abandonada no, aunque el navegador lo mande (un puesto viejo manda el almacén entero). Si el cuestionario tiene
    una expresión inválida, lo recibido tal cual."""
    recibidas = recibidas if isinstance(recibidas, dict) else {}
    try:
        ctx = fdr.contexto(cur, caso_id, {**fdr.vigentes(cur, caso_id), **recibidas})
        if ctx is None:
            return recibidas
        return ctx.motor.calcular_formulas(pantalla, ctx.motor.en_recorrido(pantalla, ctx.vigentes))
    except ErrorExpresion:
        return recibidas


def confirmar_aviso(cur, u: Usuario, caso_id: int, datos: dict) -> None:
    """C36, R36.2: el encuestador vio un aviso y siguió. Queda el hecho con la pantalla, la validación,
    su mensaje y las respuestas que la dispararon (las variables que lee su condición). C101: las del recorrido
    actual, con las que el puesto evaluó el aviso; una salteada queda en nulo (_que_cuenta_en)."""
    pid = _participante(cur, u)
    _exigir_caso_propio(cur, pid, caso_id)
    pantalla, indice = str(datos.get("pantalla") or ""), datos.get("indice")
    c = db.uno(cur, "SELECT definicion FROM invoke.cuestionario WHERE id = %s", (cuestionarios.de_entrevista(cur, caso_id),))
    if not c:
        raise ErrorHttp(409, "el estudio no tiene cuestionario publicado")
    m = Motor(c["definicion"])
    if partir(pantalla)[0] not in m.secuencia:
        raise ErrorHttp(400, "pantalla inexistente")
    vals = m.pantalla(pantalla).get("validaciones", [])
    if not isinstance(indice, int) or not 0 <= indice < len(vals) or vals[indice].get("tipo") != "aviso":
        raise ErrorHttp(400, "esa validación no es un aviso")
    _, cod = partir(pantalla)
    respuestas = _que_cuenta_en(cur, caso_id, pantalla, datos.get("respuestas"))
    leidas = {}
    for v in sorted(ex_variables(vals[indice]["si"])):
        clave = f"{v}[{cod}]" if cod is not None and f"{v}[{cod}]" in respuestas else v
        leidas[clave] = respuestas.get(clave)
    db.evento(cur, "aviso_confirmado", caso_id=caso_id, participante_id=pid, llamada_id=datos.get("llamada_id"),
              datos={"pantalla": pantalla, "validacion": indice, "error": vals[indice]["error"], "respuestas": leidas})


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
