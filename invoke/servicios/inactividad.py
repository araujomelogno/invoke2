"""C99, R99.9 y R99.10: la inactividad que ve la gestión
(specs/INVOKE 2 — C91 a C99 editor, exportación, suplentes e inactividad.md, «Lo que ve el supervisor» y «El informe»).

Todo sale de invoke.inactividad_por_dia, que lee el reloj compartido (invoke.reloj_tramos) y nada más: el informe
y los tableros no pueden dar números distintos, ni distintos del reloj de C94 (asignado = neta + inactivo).

  informe     una fila por encuestador y día, con tiempo logueado, asignado, inactivo y cantidad de tramos, filtrado
              por fechas y por estudios (uno, varios o todos). Una sola zona para todo el archivo, la del sistema
              (INVOKE_TZ), escrita en el nombre y en la ficha: un archivo puede mezclar estudios (como C55).
  tableros    por encuestador y por estudio, en la zona del estudio, como el resto del tablero.

No es una tasa: se muestra tiempo y tramos. Un «% inactivo» sería una fórmula nueva, que la regla 12 pide como
versión nueva del documento de fórmulas.
"""
from __future__ import annotations

import csv
import datetime as dt
import io

from .. import db
from ..enrutador import ErrorHttp

MAX_DIAS = 92          # como el detalle de llamadas (P-C54): un rango más largo se pide en partes
FORMATOS = ("json", "xlsx", "csv")
TIPO_CSV = "text/csv; charset=utf-8"
# (campo, encabezado del CSV, título en pantalla y en el Excel)
COLUMNAS = [("dia", "fecha", "Fecha"), ("encuestador", "encuestador", "Encuestador"), ("estudios", "estudios", "Estudios"),
            ("logueado_s", "logueado_s", "Tiempo logueado"), ("asignado_s", "asignado_s", "Tiempo asignado"),
            ("inactivo_s", "inactivo_s", "Tiempo inactivo"), ("tramos", "tramos", "Tramos inactivos")]
SEGUNDOS = ("logueado_s", "asignado_s", "inactivo_s")
# C107, R107.4: después de las de C99, una columna por tipo de pausa con tiempo en el período (`pausa_<id>_s`, estable
# aunque el tipo cambie de nombre; el título es el nombre de hoy) y las horas trabajadas.
TRABAJADO = ("trabajado_s", "trabajado_s", "Horas trabajadas")
NOTAS = [
    "Una fila por encuestador y día. Con varios estudios, la fila los suma y dice cuáles trabajó ese día.",
    "Tiempo logueado: sus sesiones de trabajo (la escucha del supervisor no cuenta). Tiempo asignado: con un caso "
    "suyo. Tiempo inactivo: con el caso y sin llamada, quieto más que la tolerancia del estudio; se cuenta entero, "
    "desde la última interacción. Logueado ≥ asignado ≥ inactivo, y asignado − inactivo es la duración neta de C94.",
    "Los segundos se parten en la medianoche; un tramo se cuenta el día en que empieza. Lo abierto cuenta hasta "
    "la hora del corte.",
    "Veinte minutos en un tramo es alguien que se fue; veinte minutos en quince tramos es otra cosa: por eso van "
    "los tramos además del total.",
    "Una columna por tipo de pausa con el tiempo en pausas de ese tipo, partido en la medianoche como el resto.",
    "Horas trabajadas: el tiempo logueado menos las pausas de tipos que no cuentan como horas trabajadas (se decide por "
    "tipo en Administración; una pausa conserva lo que valía su tipo cuando se hizo). La pausa con que arranca la "
    "sesión y las de antes de los tipos de pausa cuentan. El tiempo logueado no cambia.",
]


def columnas(tipos: list[dict]) -> list[tuple[str, str, str]]:
    """Las de C99, una por tipo de pausa (en el orden de la lista del puesto, los del sistema al final) y las horas
    trabajadas: (campo, encabezado del CSV, título)."""
    return [*COLUMNAS, *((f"pausa_{t['id']}_s", f"pausa_{t['id']}_s", t["nombre"]) for t in tipos), TRABAJADO]


def es_duracion(campo: str) -> bool:
    return campo.endswith("_s")


def _zona() -> str:
    from ..config import config

    return config().zona_horaria


def _fecha(valor: str | None, nombre: str) -> dt.date:
    if not valor:
        raise ErrorHttp(400, f"{nombre}: la fecha es obligatoria (AAAA-MM-DD)")
    try:
        return dt.date.fromisoformat(valor)
    except ValueError as e:
        raise ErrorHttp(400, f"{nombre}: fecha inválida, se espera AAAA-MM-DD") from e


def filtro(query: dict) -> dict:
    """desde y hasta obligatorios (los dos incluidos, a lo sumo 92 días); estudios como lista separada por comas
    (vacía: todos); la zona, la del sistema."""
    d0, d1 = _fecha(query.get("desde"), "desde"), _fecha(query.get("hasta"), "hasta")
    if d1 < d0:
        raise ErrorHttp(400, "el período termina antes de empezar")
    if (d1 - d0).days + 1 > MAX_DIAS:
        raise ErrorHttp(400, f"a lo sumo {MAX_DIAS} días por informe: pedilo en partes")
    try:
        estudios = sorted({int(x) for x in str(query.get("estudios") or "").split(",") if x.strip()})
    except ValueError:
        raise ErrorHttp(400, "estudios: una lista de números separados por coma") from None
    return {"desde": d0, "hasta": d1, "estudios": estudios, "zona": _zona()}


def nombre(f: dict, formato: str) -> str:
    """inactividad-AAAAMMDD-AAAAMMDD-America_Montevideo.xlsx, como el detalle de todo el sistema (R55.6)."""
    return (f"inactividad-{f['desde']:%Y%m%d}-{f['hasta']:%Y%m%d}-{f['zona'].replace('/', '_')}.{formato}")


def informe(cur, query: dict) -> dict:
    f = filtro(query)
    codigos = []
    if f["estudios"]:
        encontrados = db.todos(cur, "SELECT id, codigo FROM invoke.estudio WHERE id = ANY (%s::bigint[]) ORDER BY codigo",
                               (f["estudios"],))
        if len(encontrados) != len(f["estudios"]):
            raise ErrorHttp(404, "estudio inexistente en el filtro")
        codigos = [e["codigo"] for e in encontrados]
    args = (f["desde"], f["hasta"], f["zona"], f["estudios"] or None)
    filas = db.todos(cur, "SELECT * FROM invoke.informe_inactividad(%s, %s, %s, %s::bigint[])", args)
    # C107, R107.4: las horas trabajadas y el tiempo en cada tipo de pausa, por encuestador y día (los mismos estudios).
    trabajado = {(t["dia"], t["participante_id"]): t["trabajado_s"]
                 for t in db.todos(cur, "SELECT * FROM invoke.informe_trabajado(%s, %s, %s, %s::bigint[])", args)}
    pausas = db.todos(cur, "SELECT * FROM invoke.informe_pausas(%s, %s, %s, %s::bigint[])", args)
    tipos = sorted({p["tipo_pausa_id"]: {"id": p["tipo_pausa_id"], "nombre": p["tipo"], "orden": p["orden"]}
                    for p in pausas}.values(), key=lambda t: (t["orden"], t["nombre"].lower(), t["id"]))
    por_fila: dict[tuple, dict[str, int]] = {}
    for p in pausas:
        por_fila.setdefault((p["dia"], p["participante_id"]), {})[f"pausa_{p['tipo_pausa_id']}_s"] = p["pausa_s"]
    cols = columnas(tipos)
    for x in filas:
        clave = (x["dia"], x["participante_id"])
        x.update({c: por_fila.get(clave, {}).get(c, 0) for c, _, _ in cols[len(COLUMNAS):-1]})
        x["trabajado_s"] = trabajado.get(clave, x["logueado_s"])
    sumables = [c for c, _, _ in cols if es_duracion(c) or c == "tramos"]
    totales = {c: sum(x[c] for x in filas) for c in sumables}
    return {"filtro": {**f, "estudios_codigos": codigos}, "zona": f["zona"], "corte": db.uno(cur, "SELECT clock_timestamp() AS t")["t"],
            "columnas": [{"campo": c, "titulo": t, "csv": h} for c, h, t in cols], "tipos_pausa": tipos,
            "filas": filas, "totales": totales,
            "nombre": {"xlsx": nombre(f, "xlsx"), "csv": nombre(f, "csv")}, "notas": NOTAS}


def a_csv(d: dict) -> bytes:
    """UTF-8 con BOM y punto y coma (abre en Excel), con los segundos en enteros, como el detalle de llamadas."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([c["csv"] for c in d["columnas"]])
    for x in d["filas"]:
        w.writerow([x["dia"].isoformat() if c["campo"] == "dia" else x[c["campo"]] for c in d["columnas"]])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def exportar(cur, query: dict, formato: str) -> tuple[bytes, str, str]:
    """(contenido, tipo, nombre) del informe en xlsx o csv: los mismos números que el json."""
    if formato not in ("xlsx", "csv"):
        raise ErrorHttp(400, "formato: json, xlsx o csv")
    d = informe(cur, query)
    if formato == "csv":
        return a_csv(d), TIPO_CSV, d["nombre"]["csv"]
    from . import tablero_excel

    contenido, _ = tablero_excel.inactividad(d)
    return contenido, tablero_excel.TIPO_XLSX, d["nombre"]["xlsx"]


# ─────────────────────────── R99.9: los tableros ───────────────────────────

def _por_dia(cur, est: dict, d0: dt.date, d1: dt.date) -> list[dict]:
    return db.todos(cur, "SELECT * FROM invoke.inactividad_por_dia(%s, %s, %s, %s::bigint[])",
                    (d0, d1, est["zona_horaria"], [est["id"]]))


def _sumar(filas: list[dict]) -> dict:
    return {c: sum(f[c] for f in filas) for c in ("logueado_s", "asignado_s", "inactivo_s", "tramos")}


def por_encuestador(cur, est: dict, d0: dt.date, d1: dt.date) -> dict:
    """Por encuestador del estudio en los días [d0, d1] de su zona, y el total del estudio (la misma suma)."""
    filas = _por_dia(cur, est, d0, d1)
    nombres = {r["id"]: r["nombre"] for r in db.todos(
        cur, "SELECT id, nombre FROM invoke.participante WHERE id = ANY (%s::bigint[])", (sorted({f["participante_id"] for f in filas}),))}
    grupos: dict[int, list[dict]] = {}
    for f in filas:
        grupos.setdefault(f["participante_id"], []).append(f)
    lista = sorted(({"participante_id": pid, "nombre": nombres.get(pid), **_sumar(fs)} for pid, fs in grupos.items()),
                   key=lambda x: (x["nombre"] or "", x["participante_id"]))
    return {"por_encuestador": lista, "total": _sumar(filas)}


def del_estudio(cur, est: dict, d0: dt.date, d1: dt.date) -> dict:
    """El total del estudio en los días [d0, d1] de su zona."""
    return _sumar(_por_dia(cur, est, d0, d1))
