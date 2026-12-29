"""C104: liquidación de los encuestadores (specs/INVOKE 2 — C104 liquidación de los encuestadores.md).

R104.1, la configuración con vigencia: el valor del caso de cada estudio (y si es calificado), la condición de cada
encuestador (fijo o variable, con sus sobreprecios por antigüedad y por idiomas) y los parámetros del sistema (jornal
mínimo, jornal mínimo calificado y horas mínimas de semana y de fin de semana). Cada cambio es una vigencia nueva que
se agrega; nunca se pisa la anterior (DI-248).

Ninguna regla vive acá (regla 3): la del desde (hoy o después, antes de la primera solo para la carga inicial, nunca en
un mes cerrado), los rangos, el hecho `liquidacion_configurada` y el acceso los decide la base, en
`invoke.configurar_*`, `invoke.liquidacion_historial` e `invoke.liquidacion_condiciones`. Python solo lee el cuerpo:
un número que no es un número, o un monto o un porcentaje con más de dos decimales, vuelve 400 con el texto para la
pantalla en lugar del 422 con el nombre de la restricción.

R104.2 y R104.3, el cálculo y la pantalla de la sala: la regla es `invoke.liquidacion_calculo` (DI-245 a DI-247) y
la pantalla le pide a la base el resumen del mes (`invoke.liquidacion_resumen`: filas, totales, estado y avisos) y el
detalle de un encuestador (`invoke.liquidacion_mes`). Python no suma ni redondea ningún monto: solo agrupa por día las
líneas que da la base y les pone el código del estudio.

R104.4, el cierre y la reapertura: `invoke.cerrar_liquidacion` (con el total y los encuestadores que se confirmaron) e
`invoke.reabrir_liquidacion` (con el motivo y el total cerrado). Qué mes se puede cerrar o reabrir, los bloqueos, la
foto, las líneas guardadas y los ajustes los decide la base (DI-251 a DI-253); un porqué vuelve 409 con su texto.

R104.6: antes de llamar, la misma función de la base que vuelve a mirar el rol (`invoke.es_administrador` para
configurar, `invoke.puede_ver_liquidacion` para ver), para responder 403: `insufficient_privilege` no está mapeado en el
enrutador y saldría como 500 (DI-250).
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal, InvalidOperation
from typing import Any

from .. import db
from ..enrutador import ErrorHttp, Usuario

SIN_ACCESO_CONFIGURAR = "solo la administración configura la liquidación"
SIN_ACCESO_VER = "la liquidación la ven solo la supervisión y la administración"
SIN_ACCESO_CERRAR = "solo la administración cierra y reabre el mes"
TEXTO_TOTAL = "falta el total que se confirmó, en pesos con hasta dos decimales"
TEXTO_MOTIVO = "reabrir un mes pide un motivo"
TEXTO_MONTO = "los montos van en pesos, de 0 en adelante y con hasta dos decimales"
TEXTO_PORCENTAJE = "los porcentajes van de 0 a 100, con hasta dos decimales"
TEXTO_MINUTOS = "las horas mínimas van de 0:00 a 24:00"
CONDICIONES = ("fijo", "variable")
# R104.3 y R104.5: la leyenda literal del pedido, en la pantalla y en la primera hoja del Excel.
LEYENDA = "Liquidación de producción: no incluye aportes ni impuestos y no es un recibo de sueldo"


def _zona() -> str:
    from ..config import config

    return config().zona_horaria


def _exigir(cur, u: Usuario, admin: bool = False, texto: str | None = None) -> None:
    """403 si quien pide no puede (configurar o cerrar, con admin=True; ver, si no). La base lo vuelve a mirar."""
    funcion = "es_administrador" if admin else "puede_ver_liquidacion"
    if not db.uno(cur, f"SELECT invoke.{funcion}(%s) AS ok", (u.uid,))["ok"]:
        raise ErrorHttp(403, texto or (SIN_ACCESO_CONFIGURAR if admin else SIN_ACCESO_VER))


def _desde(datos: dict) -> dt.date:
    valor = datos.get("desde")
    if not valor:
        raise ErrorHttp(400, "falta la fecha desde la que rige (AAAA-MM-DD)")
    try:
        return dt.date.fromisoformat(str(valor))
    except ValueError as e:
        raise ErrorHttp(400, "la fecha desde la que rige es inválida: se espera AAAA-MM-DD") from e


def _decimal(valor: Any, texto: str, maximo: Decimal | None = None) -> Decimal:
    """Un número con hasta dos decimales, de 0 a `maximo`. Decimal(str(v)): 10.555 como float sigue siendo 10.555."""
    if valor is None or isinstance(valor, bool) or (isinstance(valor, str) and not valor.strip()):
        raise ErrorHttp(400, texto)
    try:
        d = Decimal(str(valor).strip().replace(",", "."))
    except InvalidOperation as e:
        raise ErrorHttp(400, texto) from e
    if not d.is_finite() or d < 0 or (maximo is not None and d > maximo) or d != d.quantize(Decimal("0.01")):
        raise ErrorHttp(400, texto)
    return d


def monto(valor: Any) -> Decimal:
    return _decimal(valor, TEXTO_MONTO)


def porcentaje(valor: Any) -> Decimal:
    return _decimal(valor, TEXTO_PORCENTAJE, Decimal(100))


def minutos(valor: Any) -> int:
    if isinstance(valor, bool):
        raise ErrorHttp(400, TEXTO_MINUTOS)
    try:
        m = int(str(valor).strip())
    except (TypeError, ValueError) as e:
        raise ErrorHttp(400, TEXTO_MINUTOS) from e
    if not 0 <= m <= 1440:
        raise ErrorHttp(400, TEXTO_MINUTOS)
    return m


def _historial(cur, u: Usuario, ambito: str, clave: str | None) -> dict:
    return db.uno(cur, "SELECT invoke.liquidacion_historial(%s, %s, %s, %s) AS h", (u.uid, ambito, clave, _zona()))["h"]


# ─────────────────────────── el estudio ───────────────────────────

def _estudio(cur, estudio_id: int) -> None:
    if not db.uno(cur, "SELECT 1 AS ok FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")


def configuracion_estudio(cur, u: Usuario, estudio_id: int) -> dict:
    """El valor del caso vigente hoy, el historial y la primera vigencia (pantalla Parámetros del estudio)."""
    _exigir(cur, u, admin=True)
    _estudio(cur, estudio_id)
    return _historial(cur, u, "estudio", str(estudio_id))


def configurar_estudio(cur, u: Usuario, estudio_id: int, datos: dict) -> dict:
    _exigir(cur, u, admin=True)
    _estudio(cur, estudio_id)
    datos = datos or {}
    calificado = datos.get("calificado", False)
    if not isinstance(calificado, bool):
        raise ErrorHttp(400, "calificado es sí o no")
    db.uno(cur, "SELECT invoke.configurar_valor_estudio(%s, %s, %s, %s, %s, %s) AS id",
           (u.uid, estudio_id, _desde(datos), monto(datos.get("valor_caso")), calificado, _zona()))
    return _historial(cur, u, "estudio", str(estudio_id))


# ─────────────────────────── el encuestador ───────────────────────────

def _usuario(cur, uid: str) -> None:
    if not db.uno(cur, "SELECT 1 AS ok FROM invoke.usuario WHERE uid = %s", (uid,)):
        raise ErrorHttp(404, "usuario inexistente")


def configuracion_encuestador(cur, u: Usuario, uid: str) -> dict:
    """La condición vigente hoy y su historial (Usuarios → Condición de liquidación)."""
    _exigir(cur, u, admin=True)
    _usuario(cur, uid)
    return _historial(cur, u, "encuestador", uid)


def configurar_encuestador(cur, u: Usuario, uid: str, datos: dict) -> dict:
    _exigir(cur, u, admin=True)
    _usuario(cur, uid)
    datos = datos or {}
    condicion = datos.get("condicion")
    if condicion not in CONDICIONES:
        raise ErrorHttp(400, "la condición es fijo o variable")
    db.uno(cur, "SELECT invoke.configurar_condicion(%s, %s, %s, %s, %s, %s, %s) AS id",
           (u.uid, uid, _desde(datos), condicion, porcentaje(datos.get("pct_antiguedad", 0)),
            porcentaje(datos.get("pct_idiomas", 0)), _zona()))
    return _historial(cur, u, "encuestador", uid)


def condiciones(cur, u: Usuario) -> list[dict]:
    """La condición vigente hoy de cada usuario que encuesta (columna «Liquidación» de Usuarios)."""
    _exigir(cur, u, admin=True)
    return db.todos(cur, "SELECT * FROM invoke.liquidacion_condiciones(%s, %s)", (u.uid, _zona()))


# ─────────────────────────── el sistema ───────────────────────────

def parametros(cur, u: Usuario) -> dict:
    """Los parámetros del sistema vigentes hoy y su historial (Administración → Parámetros del sistema)."""
    _exigir(cur, u, admin=True)
    return _historial(cur, u, "sistema", None)


def configurar_parametros(cur, u: Usuario, datos: dict) -> dict:
    _exigir(cur, u, admin=True)
    datos = datos or {}
    db.uno(cur, "SELECT invoke.configurar_parametros(%s, %s, %s, %s, %s, %s, %s) AS id",
           (u.uid, _desde(datos), monto(datos.get("jornal_minimo")), monto(datos.get("jornal_calificado")),
            minutos(datos.get("minimo_semana_min")), minutos(datos.get("minimo_finde_min")), _zona()))
    return _historial(cur, u, "sistema", None)


# ─────────────────────────── la sala: el mes (R104.2, R104.3) ───────────────────────────

def mes_de(texto: str | None) -> dt.date | None:
    """«2026-11» (o «2026-11-01») → el día 1 de ese mes. Sin mes, None: la base usa el actual en la zona del sistema."""
    if texto is None or not str(texto).strip():
        return None
    t = str(texto).strip()
    try:
        if len(t) == 7:
            return dt.date.fromisoformat(t + "-01")
        d = dt.date.fromisoformat(t)
    except ValueError as e:
        raise ErrorHttp(400, "el mes es inválido: se espera AAAA-MM") from e
    return d.replace(day=1)


def resumen(cur, u: Usuario, mes: str | None) -> dict:
    """La pantalla «Liquidación» de un mes: lo que da `invoke.liquidacion_resumen` (calculado al pedirlo, si el mes
    está abierto) más la leyenda."""
    _exigir(cur, u)
    d = db.uno(cur, "SELECT invoke.liquidacion_resumen(%s, %s, %s) AS r", (u.uid, mes_de(mes), _zona()))["r"]
    return {**d, "leyenda": LEYENDA}


def encuestador(cur, u: Usuario, participante_id: int, mes: str | None) -> dict:
    """El detalle de una fila: día por día (completas por estudio, por casos, horas, mínimo de horas, jornal que aplicó
    y complemento) y los ajustes con su motivo. Las líneas y sus montos son los de la base, tal cual."""
    _exigir(cur, u)
    p = db.uno(cur, """SELECT p.id, COALESCE(u.nombre, p.nombre) AS nombre FROM invoke.participante p
                       LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid WHERE p.id = %s""", (participante_id,))
    if not p:
        raise ErrorHttp(404, "encuestador inexistente")
    m = mes_de(mes)
    lineas = db.todos(cur, "SELECT * FROM invoke.liquidacion_mes(%s, %s, %s, %s)", (u.uid, m, _zona(), participante_id))
    ids = sorted({x["estudio_id"] for x in lineas if x["estudio_id"] is not None})
    estudios = {e["id"]: e for e in db.todos(cur, "SELECT id, codigo, nombre FROM invoke.estudio WHERE id = ANY (%s::bigint[])",
                                              (ids,))} if ids else {}
    dias: dict[dt.date, dict] = {}
    for x in lineas:
        if x["clase"] == "dia":
            dias[x["dia"]] = {k: x[k] for k in ("dia", "condicion", "pct_antiguedad", "pct_idiomas", "completas", "calificado",
                                                "por_casos", "logueado_s", "minimo_horas_s", "jornal_tipo", "jornal",
                                                "complemento", "total")} | {"estudios": []}
    for x in lineas:
        if x["clase"] == "estudio":
            e = estudios.get(x["estudio_id"], {})
            dias[x["dia"]]["estudios"].append({
                "estudio_id": x["estudio_id"], "codigo": e.get("codigo"), "nombre": e.get("nombre"),
                **{k: x[k] for k in ("completas", "valor_caso", "calificado", "pct_antiguedad", "pct_idiomas", "por_casos",
                                     "logueado_s")}})
    ajustes = [{k: x[k] for k in ("mes_origen", "dia", "estudio_id", "caso_id", "completas_delta", "horas_delta_s", "monto",
                                  "motivo")} for x in lineas if x["clase"] == "ajuste"]
    return {"participante_id": participante_id, "nombre": p["nombre"],
            "mes": m.isoformat() if m else None, "dias": [dias[d] for d in sorted(dias)], "ajustes": ajustes}


# ─────────────────────────── el cierre y la reapertura (R104.4) ───────────────────────────

def _total(valor: Any) -> Decimal:
    """El total que se confirmó, tal como lo mostró la pantalla: puede ser negativo (un mes con ajustes)."""
    if valor is None or isinstance(valor, bool) or (isinstance(valor, str) and not valor.strip()):
        raise ErrorHttp(400, TEXTO_TOTAL)
    try:
        d = Decimal(str(valor).strip())
    except InvalidOperation as e:
        raise ErrorHttp(400, TEXTO_TOTAL) from e
    if not d.is_finite() or d != d.quantize(Decimal("0.01")):
        raise ErrorHttp(400, TEXTO_TOTAL)
    return d


def _mes_requerido(datos: dict) -> dt.date:
    m = mes_de(datos.get("mes"))
    if m is None:
        raise ErrorHttp(400, "falta el mes (AAAA-MM)")
    return m


def cerrar(cur, u: Usuario, datos: dict) -> dict:
    """Cierra el mes con lo que se confirmó: `{mes, total, encuestadores}`. Si mientras se confirmaba cambió el total,
    o el mes no se puede cerrar, la base lo dice (409) y no guarda nada."""
    _exigir(cur, u, admin=True, texto=SIN_ACCESO_CERRAR)
    datos = datos or {}
    mes = _mes_requerido(datos)
    n = datos.get("encuestadores")
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ErrorHttp(400, "falta la cantidad de encuestadores que se confirmó")
    cierre_id = db.uno(cur, "SELECT invoke.cerrar_liquidacion(%s, %s, %s, %s, %s) AS id",
                       (u.uid, mes, _zona(), _total(datos.get("total")), n))["id"]
    return {"cierre_id": cierre_id, "mes": mes.isoformat()}


def reabrir(cur, u: Usuario, datos: dict) -> dict:
    """Reabre el último mes cerrado: `{mes, motivo, total}` (el total cerrado que se mostró)."""
    _exigir(cur, u, admin=True, texto=SIN_ACCESO_CERRAR)
    datos = datos or {}
    mes = _mes_requerido(datos)
    motivo = datos.get("motivo")
    if not isinstance(motivo, str) or not motivo.strip():
        raise ErrorHttp(400, TEXTO_MOTIVO)
    evento_id = db.uno(cur, "SELECT invoke.reabrir_liquidacion(%s, %s, %s, %s) AS id",
                       (u.uid, mes, motivo.strip(), _total(datos.get("total"))))["id"]
    return {"evento_id": evento_id, "mes": mes.isoformat()}
