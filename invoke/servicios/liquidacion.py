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

R104.5, la descarga: el Excel de tres hojas (resumen con la leyenda en A1, detalle diario y ajustes) y el CSV del
detalle (DI-254). Antes de armarlo, `invoke.registrar_liquidacion_descargada` deja el hecho y dice qué se baja (el mes
abierto, su cierre vigente o un cierre anterior); los números son los de `invoke.liquidacion_resumen` y
`invoke.liquidacion_mes` con ese cierre, los mismos de la pantalla. Python solo los acomoda en celdas: no suma nada.
P1 (DI-255): lo cobrado en el mes en la card del puesto, el total de su fila en el resumen.

R104.6: antes de llamar, la misma función de la base que vuelve a mirar el rol (`invoke.es_administrador` para
configurar, `invoke.puede_ver_liquidacion` para ver), para responder 403: `insufficient_privilege` no está mapeado en el
enrutador y saldría como 500 (DI-250).
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from .. import db
from ..enrutador import ErrorHttp, Usuario

SIN_ACCESO_CONFIGURAR = "solo la administración configura la liquidación"
SIN_ACCESO_VER = "la liquidación la ven solo la supervisión y la administración"
SIN_ACCESO_CERRAR = "solo la administración cierra y reabre el mes"
TEXTO_TOTAL = "falta el total que se confirmó, en pesos con hasta dos decimales"
TEXTO_MOTIVO = "reabrir un mes pide un motivo"
TEXTO_MONTO = "los montos van en pesos, de 0 en adelante y con hasta dos decimales"
TEXTO_PORCENTAJE = "los porcentajes van de 0 a 100, con hasta dos decimales"
# El mismo tope que los CHECK de la 0049 y que montoValido de la web: 12 cifras enteras.
MONTO_MAXIMO = Decimal("999999999999.99")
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


def _decimal(valor: Any, texto: str, maximo: Decimal) -> Decimal:
    """Un número con hasta dos decimales, de 0 a `maximo`. Decimal(str(v)): 10.555 como float sigue siendo 10.555. El
    tope va antes del quantize: con más de 26 cifras enteras, quantize se pasa de la precisión y lanza (era un 500)."""
    if valor is None or isinstance(valor, bool) or (isinstance(valor, str) and not valor.strip()):
        raise ErrorHttp(400, texto)
    try:
        d = Decimal(str(valor).strip().replace(",", "."))
        if not d.is_finite() or d < 0 or d > maximo or d != d.quantize(Decimal("0.01")):
            raise ErrorHttp(400, texto)
    except InvalidOperation as e:
        raise ErrorHttp(400, texto) from e
    return d


def monto(valor: Any) -> Decimal:
    return _decimal(valor, TEXTO_MONTO, MONTO_MAXIMO)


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
    está abierto) más la leyenda y los nombres de las descargas: la del mes como está y la de cada cierre del
    historial (R104.5)."""
    _exigir(cur, u)
    d = db.uno(cur, "SELECT invoke.liquidacion_resumen(%s, %s, %s) AS r", (u.uid, mes_de(mes), _zona()))["r"]
    mes_d = dt.date.fromisoformat(d["mes"])
    estado = "cerrada" if d["estado"] == "cerrado" else "abierta"
    for h in d["historial"]:
        if h["tipo"] == "cerrado":
            n = None if h["vigente"] else h["numero"]
            h["nombre"] = {f: nombre_archivo(mes_d, "cerrada", f, n) for f in FORMATOS}
    return {**d, "leyenda": LEYENDA, "nombre": {f: nombre_archivo(mes_d, estado, f) for f in FORMATOS}}


def totales(cur, u: Usuario, mes: str | None, participantes: str | None) -> dict:
    """P1: lo que lleva cobrado cada encuestador en el mes (el actual, sin mes), para la card del puesto en la sala:
    el total de su fila en el resumen, el mismo número que la pantalla Liquidación. `participantes`, ids separados por
    coma (vacío: todos los que tienen fila); quien no tiene fila no cobró nada todavía."""
    _exigir(cur, u)
    try:
        pids = {int(x) for x in str(participantes or "").split(",") if x.strip()}
    except ValueError:
        raise ErrorHttp(400, "participantes: una lista de números separados por coma") from None
    d = _resumen_exacto(cur, u, mes_de(mes))
    return {"mes": d["mes"], "totales": {str(f["participante_id"]): f["total"] for f in d["filas"]
                                         if not pids or f["participante_id"] in pids}}


# ─────────────────────────── la descarga (R104.5, DI-254) ───────────────────────────

FORMATOS = ("xlsx", "csv")
TIPO_CSV = "text/csv; charset=utf-8"
MONTO, PCT, HORAS = "#,##0.00", "0.00", "[h]:mm"
COLUMNAS_RESUMEN = ["Encuestador", "Condición", "Completas", "Por casos", "Complementos", "Ajustes", "Total"]
# C107 (R107.4): las horas de la liquidación son horas trabajadas (las del mínimo del jornal); el CSV conserva sus claves.
COLUMNAS_DETALLE = ["Encuestador", "Día", "Estudio", "Completas", "Valor del caso", "Antigüedad %", "Idiomas %",
                    "Por casos", "Horas trabajadas del estudio", "Horas trabajadas del día", "Por casos del día",
                    "Mínimo de horas", "Jornal", "Jornal $", "Complemento", "Total del día"]
COLUMNAS_AJUSTES = ["Encuestador", "Mes de origen", "Día", "Caso", "Motivo", "Monto"]
# El CSV del detalle: (encabezado, campo de la fila del detalle, cómo se escribe).
COLUMNAS_CSV = [("encuestador", "encuestador", "texto"), ("dia", "dia", "fecha"), ("estudio", "estudio", "texto"),
                ("completas", "completas", "entero"), ("valor_caso", "valor_caso", "numero"),
                ("antiguedad_pct", "pct_antiguedad", "numero"), ("idiomas_pct", "pct_idiomas", "numero"),
                ("por_casos", "por_casos", "numero"), ("horas_estudio", "logueado_estudio_s", "horas"),
                ("horas_estudio_s", "logueado_estudio_s", "entero"), ("horas_dia", "logueado_s", "horas"),
                ("horas_dia_s", "logueado_s", "entero"), ("por_casos_dia", "por_casos_dia", "numero"),
                ("minimo_horas", "minimo_horas_s", "horas"), ("minimo_horas_s", "minimo_horas_s", "entero"),
                ("jornal_tipo", "jornal_tipo", "texto"), ("jornal", "jornal", "numero"),
                ("complemento", "complemento", "numero"), ("total_dia", "total", "numero")]
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
          "diciembre")
_JORNAL = {"comun": "común", "calificado": "calificado"}


def nombre_archivo(mes: dt.date, estado: str, formato: str, cierre_n: int | None = None) -> str:
    """El nombre dice el mes y si está cerrado: liquidacion_2026-12_abierta.xlsx, liquidacion_2026-11_cerrada.xlsx. Un
    cierre anterior, ya reabierto, lleva su número en el mes: liquidacion_2026-11_cerrada_cierre-1.xlsx."""
    return f"liquidacion_{mes:%Y-%m}_{estado}{'' if cierre_n is None else f'_cierre-{cierre_n}'}.{formato}"


def _texto_mes(mes: dt.date) -> str:
    return f"{_MESES[mes.month - 1]} de {mes.year}"


def _resumen_exacto(cur, u: Usuario, mes: dt.date | None, cierre: int | None = None) -> dict:
    """El resumen con los montos en Decimal exacto (el jsonb como texto): el Excel y el CSV no pasan por float."""
    texto = db.uno(cur, "SELECT invoke.liquidacion_resumen(%s, %s, %s, %s)::text AS r",
                   (u.uid, mes, _zona(), cierre))["r"]
    return json.loads(texto, parse_float=Decimal)


def _hora_local(texto: str | None, zona: str) -> str:
    if not texto:
        return "—"
    return dt.datetime.fromisoformat(texto).astimezone(ZoneInfo(zona)).strftime("%d/%m/%Y %H:%M")


def _condicion(f: dict) -> str:
    if not f.get("condicion") and not f.get("sin_condicion"):
        return "Solo ajustes"
    if not f.get("condicion"):
        return "Sin condición cargada"
    return f["condicion"] + (" · algunos días sin condición" if f.get("sin_condicion") else "")


def _estado_texto(d: dict) -> str:
    c = d.get("cierre")
    if d["estado"] == "cerrado" and c:
        cuando = f"el {_hora_local(c['cerrado_en'], d['zona'])} por {c['nombre']}"
        if not d.get("vigente", True):
            return f"Cierre anterior, ya reabierto: cerrado {cuando}"
        return f"Cerrado {cuando}"
    return f"Abierto: cifras al {_hora_local(d.get('calculado_en'), d['zona'])}"


def _avisos(av: dict) -> list[str]:
    r = []
    if av.get("estudios_sin_valor"):
        r.append("Estudios con completas y sin valor del caso (suman $0): " + ", ".join(
            f"{e['codigo']} ({e['completas']} {'completa' if e['completas'] == 1 else 'completas'})"
            for e in av["estudios_sin_valor"]))
    if av.get("sin_condicion"):
        r.append("Sin condición cargada (se liquidan como variables, sin sobreprecios): "
                 + ", ".join(e["nombre"] for e in av["sin_condicion"]))
    if av.get("fijos_sin_parametros"):
        r.append("Fijos con días sin parámetros del sistema (sin complemento): "
                 + ", ".join(e["nombre"] for e in av["fijos_sin_parametros"]))
    return r


def _detalle(lineas: list[dict], nombres: dict[int, str], codigos: dict[int, str]) -> list[dict]:
    """Una fila por encuestador, día y estudio, con las columnas del día (horas, por casos del día, mínimo, jornal,
    complemento y total) solo en la primera fila de cada día: así la suma de «Total del día» da el mes sin ajustes y
    nada se cuenta dos veces. Un día sin líneas de estudio tiene una sola fila, con el estudio vacío."""
    por_dia: dict[tuple[int, dt.date], list[dict]] = {}
    for x in lineas:
        if x["clase"] == "estudio":
            por_dia.setdefault((x["participante_id"], x["dia"]), []).append(x)
    dias = sorted((x for x in lineas if x["clase"] == "dia"),
                  key=lambda x: (nombres.get(x["participante_id"], ""), x["participante_id"], x["dia"]))
    filas = []
    for d in dias:
        estudios = sorted(por_dia.get((d["participante_id"], d["dia"]), []),
                          key=lambda e: (codigos.get(e["estudio_id"], ""), e["estudio_id"])) or [None]
        for i, e in enumerate(estudios):
            fila = {"encuestador": nombres.get(d["participante_id"], str(d["participante_id"])), "dia": d["dia"],
                    "estudio": codigos.get(e["estudio_id"], str(e["estudio_id"])) if e else None,
                    "completas": e["completas"] if e else 0, "valor_caso": e["valor_caso"] if e else None,
                    "sin_valor": bool(e) and e["valor_caso"] is None,
                    "pct_antiguedad": d["pct_antiguedad"], "pct_idiomas": d["pct_idiomas"],
                    "por_casos": e["por_casos"] if e else None, "logueado_estudio_s": e["logueado_s"] if e else None}
            if i == 0:
                fila.update({"logueado_s": d["logueado_s"], "por_casos_dia": d["por_casos"],
                             "minimo_horas_s": d["minimo_horas_s"], "jornal_tipo": d["jornal_tipo"], "jornal": d["jornal"],
                             "complemento": d["complemento"], "total": d["total"]})
            filas.append(fila)
    return filas


def _armar(cur, u: Usuario, mes: dt.date, cierre: int | None) -> dict:
    """Todo lo que lleva el archivo, de la base: el resumen (filas, totales, estado y avisos) y las líneas del mismo
    mes y el mismo cierre, con los nombres de los encuestadores y los códigos de los estudios."""
    d = _resumen_exacto(cur, u, mes, cierre)
    lineas = db.todos(cur, "SELECT * FROM invoke.liquidacion_mes(%s, %s, %s, NULL, %s)", (u.uid, mes, _zona(), cierre))
    nombres = {f["participante_id"]: f["nombre"] for f in d["filas"]}
    ids = sorted({x["estudio_id"] for x in lineas if x["estudio_id"] is not None})
    codigos = {e["id"]: e["codigo"] for e in db.todos(
        cur, "SELECT id, codigo FROM invoke.estudio WHERE id = ANY (%s::bigint[])", (ids,))} if ids else {}
    ajustes = sorted((x for x in lineas if x["clase"] == "ajuste"),
                     key=lambda x: (nombres.get(x["participante_id"], ""), x["participante_id"], x["mes_origen"], x["dia"],
                                    x["caso_id"] is None, x["caso_id"] or 0))
    return {"resumen": d, "detalle": _detalle(lineas, nombres, codigos),
            "ajustes": [{"encuestador": nombres.get(x["participante_id"], str(x["participante_id"])),
                         "mes_origen": x["mes_origen"], "dia": x["dia"], "caso_id": x["caso_id"], "motivo": x["motivo"],
                         "monto": x["monto"]} for x in ajustes]}


def _dur(s: int | None) -> dt.timedelta | None:
    return None if s is None else dt.timedelta(seconds=int(s))


def a_xlsx(datos: dict) -> bytes:
    """El Excel de tres hojas (R104.5): «Resumen», con la leyenda del pedido en A1 y en negrita, el mes, su estado, la
    zona y los avisos, y una fila por encuestador con la fila Total; «Detalle diario», y «Ajustes». Montos con dos
    decimales, porcentajes y horas que se suman en Excel."""
    from . import tablero_excel

    d = datos["resumen"]
    libro = tablero_excel._Libro(d["zona"])
    antes = [[LEYENDA], ["Mes", _texto_mes(dt.date.fromisoformat(d["mes"]))], ["Estado", _estado_texto(d)],
             ["Zona", d["zona"]]] + [["Aviso", a] for a in _avisos(d["avisos"])] + [[]]
    t = d["totales"]
    filas = [[f["nombre"], _condicion(f), f["completas"], f["por_casos"], f["complementos"], f["ajustes"], f["total"]]
             for f in d["filas"]]
    if d["filas"]:
        filas.append(["Total", f"{t['encuestadores']} {'encuestador' if t['encuestadores'] == 1 else 'encuestadores'}",
                      t["completas"], t["por_casos"], t["complementos"], t["ajustes"], t["total"]])
    montos = {c: MONTO for c in ("Por casos", "Complementos", "Ajustes", "Total")}
    libro.hoja("Resumen", COLUMNAS_RESUMEN, filas, antes=antes, formatos=montos)
    libro.hoja("Detalle diario", COLUMNAS_DETALLE,
               [[x["encuestador"], x["dia"], x["estudio"], x["completas"], "sin valor" if x["sin_valor"] else x["valor_caso"],
                 x["pct_antiguedad"], x["pct_idiomas"], x["por_casos"], _dur(x["logueado_estudio_s"]), _dur(x.get("logueado_s")),
                 x.get("por_casos_dia"), _dur(x.get("minimo_horas_s")),
                 _JORNAL.get(x.get("jornal_tipo")) if x.get("jornal") is not None else None, x.get("jornal"),
                 x.get("complemento"), x.get("total")] for x in datos["detalle"]],
               formatos={**{c: MONTO for c in ("Valor del caso", "Por casos", "Por casos del día", "Jornal $",
                                                "Complemento", "Total del día")},
                         "Antigüedad %": PCT, "Idiomas %": PCT,
                         **{c: HORAS for c in ("Horas trabajadas del estudio", "Horas trabajadas del día", "Mínimo de horas")}})
    libro.hoja("Ajustes", COLUMNAS_AJUSTES,
               [[x["encuestador"], _texto_mes(x["mes_origen"]) if x["mes_origen"] else None, x["dia"], x["caso_id"],
                 x["motivo"], x["monto"]] for x in datos["ajustes"]], formatos={"Monto": MONTO})
    return libro.bytes()


def _csv_valor(v: Any, como: str) -> str:
    if v is None:
        return ""
    if como == "fecha":
        return v.isoformat()
    if como == "horas":
        s = int(v)
        return f"{s // 3600}:{s % 3600 // 60:02d}"
    if como == "numero":
        x = Decimal(v)
        texto = f"{x:.2f}" if x == x.quantize(Decimal("0.01")) else format(x.normalize(), "f")
        return texto.replace(".", ",")
    return str(v)


def a_csv(datos: dict) -> bytes:
    """El CSV del detalle diario (R104.5): UTF-8 con BOM, punto y coma y fin de línea de Windows (abre en Excel, como
    el de inactividad); coma decimal sin separador de miles; horas en h:mm y también en segundos. Las columnas del día,
    solo en la primera fila de cada día, como en el Excel."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([h for h, _, _ in COLUMNAS_CSV])
    for x in datos["detalle"]:
        w.writerow([_csv_valor(x.get(campo), como) for _, campo, como in COLUMNAS_CSV])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def descargar(cur, u: Usuario, datos: dict) -> tuple[bytes, str, str]:
    """R104.5: `{mes, formato: xlsx|csv, cierre?}` → (contenido, tipo, nombre). Primero el hecho
    `liquidacion_descargada` (quién, qué mes, qué estado y qué formato); la base decide qué se baja: sin cierre, el mes
    como está (su cierre vigente o, abierto, el cálculo de ahora); con cierre, ese cierre del mes tal como se guardó,
    aunque se haya reabierto."""
    _exigir(cur, u)
    datos = datos or {}
    mes = _mes_requerido(datos)
    formato = datos.get("formato")
    if formato not in FORMATOS:
        raise ErrorHttp(400, "formato: xlsx o csv")
    cierre = datos.get("cierre")
    if cierre is not None and (isinstance(cierre, bool) or not isinstance(cierre, int)):
        raise ErrorHttp(400, "cierre: el número de un cierre del historial del mes")
    r = db.uno(cur, "SELECT invoke.registrar_liquidacion_descargada(%s, %s, %s, %s) AS r", (u.uid, mes, formato, cierre))["r"]
    nombre = nombre_archivo(mes, r["estado"], formato, None if r["vigente"] else r["numero"])
    armado = _armar(cur, u, mes, r.get("cierre_id"))
    if formato == "csv":
        return a_csv(armado), TIPO_CSV, nombre
    from . import tablero_excel

    return a_xlsx(armado), tablero_excel.TIPO_XLSX, nombre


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
        if not d.is_finite() or d != d.quantize(Decimal("0.01")):     # quantize lanza si se pasa de la precisión
            raise ErrorHttp(400, TEXTO_TOTAL)
    except InvalidOperation as e:
        raise ErrorHttp(400, TEXTO_TOTAL) from e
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
