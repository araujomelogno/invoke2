"""C32: descarga del detalle de llamadas (R32.1 a R32.7).

Dos formatos, y el que manda es el propio (P-C32):

* **invoke** (por defecto): `invoke.detalle_llamadas`, una fila por llamada con el vocabulario del
  sistema, sacada del log. Le sobrevive a `cdr_compat`.
* **cdr**: la forma exacta de `invoke.cdr_compat`, para el tablero viejo o una planilla armada sobre
  esas columnas. Se retira con la vista (criterio de retiro de la 0008); la pantalla lo dice.

C108 (R108.6 y P1): al lado de `causa_fin`, `causa_texto` («Falla temporaria» para la 41, «causa no descripta» si
no está en la tabla `invoke.causa_q850`) y `sip_fin` (el código SIP final, vacío si Asterisk no lo mandó).

CSV en UTF-8 con BOM y punto y coma (Excel en castellano), con las horas en la zona del estudio. Hasta
`UMBRAL_DIRECTA` llamadas la descarga es directa; más que eso va por la cola de C20 (el mismo trabajo,
el mismo bucket y el mismo enlace de 24 horas). `GET /api/cdr` conserva su tope: es del tablero.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
from typing import Any, Iterable

from .. import db
from ..enrutador import ErrorHttp, Usuario
from . import descargas

UMBRAL_DIRECTA = 50_000          # llamadas; un mes de un operativo grande entra holgado
PRIMERAS = 10                    # R32.6: las filas que se ven antes de bajar
FORMATOS = ("invoke", "cdr")
MODOS = ("manual", "preview", "power", "predictivo")
TIPO_CSV = "text/csv; charset=utf-8"
AVISO_CDR = ("Formato de transición: es la forma del CDR de la solución anterior y se retira junto con el tablero "
             "viejo, el día que no quede ningún estudio corriendo en ella.")

# (clave de la fila, encabezado del archivo)
COLUMNAS_INVOKE = [
    ("llamada_id", "llamada"), ("fecha", "fecha"), ("hora", "hora"), ("estudio", "estudio"), ("caso_id", "caso"),
    ("identificador", "identificador"), ("muestra", "muestra"), ("encuestador", "encuestador"), ("modo", "modo"),
    ("disparo", "disparo"), ("tipo", "tipo"), ("numero", "numero"), ("atendida", "atendida"), ("conectada", "conectada"),
    ("segundos_total", "duracion_s"), ("segundos_conectada", "conversacion_s"), ("amd", "amd"), ("causa_fin", "causa_fin"),
    # C108: el texto de la causa Q.850 de la tabla única (R108.6) y el código SIP final cuando Asterisk lo manda (P1).
    ("causa_texto", "causa_texto"), ("sip_fin", "sip_fin"),
    ("disp_tel", "disp_tel"), ("disp_tel_etiqueta", "disp_tel_etiqueta"), ("disp_tel_automatica", "disp_tel_automatica"),
    ("disp_enc", "disp_enc"), ("disp_enc_etiqueta", "disp_enc_etiqueta"), ("motivo", "motivo"),
]
COLUMNAS_CDR = ["calldate", "campana", "es_estudio", "agente", "dst", "uniqueid", "duration", "billsec", "disposition",
                "disposicion", "intentos_manana", "intentos_tarde", "estrato", "origen_caso", "tipo_marcador", "tipo_llamada"]


def filtro_de(d: dict) -> dict:
    """El filtro como se guarda: fechas obligatorias, listas sin vacíos (los filtros de C15)."""
    f = {k: v for k, v in descargas.filtro_de({**d, "numero_llamado": None, "numero_original": None, "caso": None}).items()}
    modos = d.get("modos") or []
    if not isinstance(modos, list):
        modos = [modos]
    modos = sorted({str(m) for m in modos if str(m).strip()})
    if any(m not in MODOS for m in modos):
        raise ErrorHttp(400, f"modo inválido: {', '.join(MODOS)}")
    if modos:
        f["modos"] = modos
    return f


def _formato(d: dict) -> str:
    formato = (d.get("formato") or "invoke").lower()
    if formato not in FORMATOS:
        raise ErrorHttp(400, "el formato es invoke (el de INVOKE 2) o cdr (el compatible con el CDR anterior)")
    return formato


def _estudio(cur, u: Usuario, estudio_id: int) -> dict:
    e = db.uno(cur, "SELECT id, codigo, nombre, zona_horaria FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not e:
        raise ErrorHttp(404, "estudio inexistente")
    if not db.uno(cur, "SELECT invoke.puede_descargar_detalle(%s, %s) AS ok", (u.uid, estudio_id))["ok"]:
        raise ErrorHttp(403, "solo la supervisión, la administración y la investigación descargan el detalle de llamadas")
    return e


def nombre_archivo(codigo: str, f: dict, formato: str) -> str:
    """R32.2: el nombre dice estudio y rango."""
    return f"{codigo}_llamadas_{f['desde']}_a_{f['hasta']}{'_cdr' if formato == 'cdr' else ''}.csv"


def _consulta(formato: str) -> str:
    return ("SELECT * FROM invoke.detalle_llamadas(%s, %s)" if formato == "invoke"
            else "SELECT * FROM invoke.detalle_llamadas_cdr(%s, %s)")


def _texto(v: Any, zona: str | None = None) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "sí" if v else "no"
    if isinstance(v, dt.datetime):
        # cdr_compat trae timestamptz: en la zona del estudio, sin offset (R32.2).
        if zona:
            from zoneinfo import ZoneInfo

            v = v.astimezone(ZoneInfo(zona))
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, (dt.date, dt.time)):
        return v.isoformat()
    return str(v)


def encabezados(formato: str) -> list[str]:
    return [h for _, h in COLUMNAS_INVOKE] if formato == "invoke" else list(COLUMNAS_CDR)


def fila_texto(f: dict, formato: str, zona: str) -> list[str]:
    claves = [k for k, _ in COLUMNAS_INVOKE] if formato == "invoke" else COLUMNAS_CDR
    return [_texto(f.get(k), zona) for k in claves]


def a_csv(formato: str, filas: Iterable[dict], zona: str, salida: io.TextIOBase | None = None) -> str | None:
    """UTF-8 con BOM (lo pone quien codifica) y punto y coma: Excel en castellano lo abre bien."""
    buf = salida or io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(encabezados(formato))
    for f in filas:
        w.writerow(fila_texto(f, formato, zona))
    return None if salida else buf.getvalue()


def _contar(cur, estudio_id: int, f: dict) -> int:
    return db.uno(cur, "SELECT count(*)::int AS n FROM invoke.detalle_llamadas(%s, %s)", (estudio_id, db.Jsonb(f)))["n"]


def resumen(cur, u: Usuario, estudio_id: int, d: dict) -> dict:
    """R32.1 y R32.6: cuántas llamadas, cuánto pesa (estimado con las primeras) y las primeras filas."""
    e = _estudio(cur, u, estudio_id)
    f, formato = filtro_de(d), _formato(d)
    n = _contar(cur, estudio_id, f)
    muestra = db.todos(cur, _consulta(formato) + " LIMIT 200", (estudio_id, db.Jsonb(f)))
    por_fila = (len(a_csv(formato, muestra, e["zona_horaria"]).encode()) / len(muestra)) if muestra else 0
    return {"llamadas": n, "bytes": int(por_fila * n) + 3, "directa": n <= UMBRAL_DIRECTA, "umbral": UMBRAL_DIRECTA,
            "formato": formato, "filtro": f, "nombre": nombre_archivo(e["codigo"], f, formato),
            "aviso": AVISO_CDR if formato == "cdr" else None,
            "columnas": encabezados(formato),
            "primeras": [fila_texto(x, formato, e["zona_horaria"]) for x in muestra[:PRIMERAS]]}


def descargar(cur, u: Usuario, estudio_id: int, d: dict) -> tuple[bytes, str, str]:
    """La descarga directa (R32.3: por debajo del umbral no pasa por el bucket). Queda el hecho."""
    e = _estudio(cur, u, estudio_id)
    f, formato = filtro_de(d), _formato(d)
    n = _contar(cur, estudio_id, f)
    if n == 0:
        raise ErrorHttp(409, "el pedido no tiene llamadas: no hay nada que descargar")
    if n > UMBRAL_DIRECTA:
        raise ErrorHttp(409, f"son {n} llamadas: más de {UMBRAL_DIRECTA} se arman aparte. Pedilo y bajalo desde «Mis descargas».")
    filas = db.todos(cur, _consulta(formato), (estudio_id, db.Jsonb(f)))
    cur.execute("SELECT invoke.registrar_detalle_llamadas(%s, %s, %s, %s, %s)", (estudio_id, u.uid, db.Jsonb(f), formato, n))
    return ("﻿" + a_csv(formato, filas, e["zona_horaria"])).encode("utf-8"), TIPO_CSV, nombre_archivo(e["codigo"], f, formato)


def pedir(cur, u: Usuario, estudio_id: int, d: dict) -> dict:
    """R32.3: el pedido grande va a la cola de C20. El tamaño estimado viaja con el pedido."""
    r = resumen(cur, u, estudio_id, d)
    if not r["llamadas"]:
        raise ErrorHttp(409, "el pedido no tiene llamadas: no hay nada que descargar")
    did = db.uno(cur, "SELECT invoke.pedir_detalle_llamadas(%s, %s, %s, %s, %s) AS id",
                 (estudio_id, u.uid, db.Jsonb(r["filtro"]), r["formato"], r["bytes"]))["id"]
    return descargas.de(cur, u, did)


def opciones(cur, u: Usuario, estudio_id: int) -> dict:
    _estudio(cur, u, estudio_id)
    o = descargas.opciones(cur, estudio_id)
    return {**o, "modos": list(MODOS), "umbral": UMBRAL_DIRECTA, "aviso_cdr": AVISO_CDR}


# ─────────────────────────── C55: todo el sistema ───────────────────────────
# Solo administración (la base lo vuelve a mirar en cada función). Una sola zona para todo el
# archivo: la del sistema (INVOKE_TZ), escrita en el nombre y en la pantalla. Solo el formato propio.

TIPOS = ("encuesta", "administrativa")
COLUMNAS_SISTEMA = COLUMNAS_INVOKE[:10] + [("tipo", "tipo")] + [c for c in COLUMNAS_INVOKE[10:] if c[0] != "tipo"]


def _zona() -> str:
    from ..config import config

    return config().zona_horaria


def _admin(u: Usuario) -> None:
    if not u.tiene("administrador"):
        raise ErrorHttp(403, "solo la administración descarga el detalle de llamadas de todo el sistema")


def filtro_sistema(d: dict) -> dict:
    """El filtro de C32 más los estudios (varios a la vez; vacío es todos), el tipo y la zona."""
    f = filtro_de(d)
    est = d.get("estudios") or []
    if not isinstance(est, list):
        est = [est]
    try:
        est = sorted({int(x) for x in est if str(x).strip()})
    except (TypeError, ValueError):
        raise ErrorHttp(400, "estudio inválido en el filtro") from None
    if est:
        f["estudios"] = est
    tipos = d.get("tipos") or []
    if not isinstance(tipos, list):
        tipos = [tipos]
    tipos = sorted({str(t) for t in tipos if str(t).strip()})
    if any(t not in TIPOS for t in tipos):
        raise ErrorHttp(400, "tipo: encuesta o administrativa")
    if tipos and len(tipos) < len(TIPOS):
        f["tipos"] = tipos
    f["zona"] = _zona()
    return f


def nombre_sistema(f: dict) -> str:
    """R55.6: detalle-sistema-AAAAMMDD-AAAAMMDD-America_Montevideo.csv"""
    return f"detalle-sistema-{f['desde'].replace('-', '')}-{f['hasta'].replace('-', '')}-{f['zona'].replace('/', '_')}.csv"


CONSULTA_SISTEMA = "SELECT * FROM invoke.detalle_llamadas_sistema(%s, %s)"


def encabezados_sistema() -> list[str]:
    return [h for _, h in COLUMNAS_SISTEMA]


def fila_sistema(f: dict) -> list[str]:
    return [_texto(f.get(k)) for k, _ in COLUMNAS_SISTEMA]


def csv_sistema(filas: Iterable[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(encabezados_sistema())
    for f in filas:
        w.writerow(fila_sistema(f))
    return buf.getvalue()


def _contar_sistema(cur, u: Usuario, f: dict) -> int:
    return db.uno(cur, "SELECT count(*)::int AS n FROM invoke.detalle_llamadas_sistema(%s, %s)", (u.uid, db.Jsonb(f)))["n"]


def resumen_sistema(cur, u: Usuario, d: dict) -> dict:
    """R55.1: el total y las primeras 10 filas antes de bajar, como en C32."""
    _admin(u)
    f = filtro_sistema(d)
    n = _contar_sistema(cur, u, f)
    muestra = db.todos(cur, CONSULTA_SISTEMA + " LIMIT 200", (u.uid, db.Jsonb(f)))
    por_fila = (len(csv_sistema(muestra).encode()) / len(muestra)) if muestra else 0
    return {"llamadas": n, "bytes": int(por_fila * n) + 3, "directa": n <= UMBRAL_DIRECTA, "umbral": UMBRAL_DIRECTA,
            "formato": "invoke", "filtro": f, "zona": f["zona"], "nombre": nombre_sistema(f),
            "columnas": encabezados_sistema(), "primeras": [fila_sistema(x) for x in muestra[:PRIMERAS]]}


def descargar_sistema(cur, u: Usuario, d: dict) -> tuple[bytes, str, str]:
    _admin(u)
    f = filtro_sistema(d)
    n = _contar_sistema(cur, u, f)
    if n == 0:
        raise ErrorHttp(409, "el pedido no tiene llamadas: no hay nada que descargar")
    if n > UMBRAL_DIRECTA:
        raise ErrorHttp(409, f"son {n} llamadas: más de {UMBRAL_DIRECTA} se arman aparte. Pedilo y bajalo desde «Mis descargas».")
    filas = db.todos(cur, CONSULTA_SISTEMA, (u.uid, db.Jsonb(f)))
    cur.execute("SELECT invoke.registrar_detalle_sistema(%s, %s, %s)", (u.uid, db.Jsonb(f), n))
    return ("﻿" + csv_sistema(filas)).encode("utf-8"), TIPO_CSV, nombre_sistema(f)


def pedir_sistema(cur, u: Usuario, d: dict) -> dict:
    """R55.4: más de 50 000 llamadas, por la cola de C20, con estudio nulo."""
    r = resumen_sistema(cur, u, d)
    if not r["llamadas"]:
        raise ErrorHttp(409, "el pedido no tiene llamadas: no hay nada que descargar")
    did = db.uno(cur, "SELECT invoke.pedir_detalle_sistema(%s, %s, %s) AS id",
                 (u.uid, db.Jsonb(r["filtro"]), r["bytes"]))["id"]
    return descargas.de(cur, u, did)


def opciones_sistema(cur, u: Usuario) -> dict:
    """Lo que la pantalla ofrece para filtrar: estudios, encuestadores, modos y las disposiciones."""
    _admin(u)
    estudios = db.todos(cur, """SELECT id, codigo, nombre, estado FROM invoke.estudio
                               ORDER BY estado = 'activo' DESC, nombre""")
    encuestadores = db.todos(cur, """SELECT u.uid, u.nombre, u.activo FROM invoke.usuario u
                                    WHERE 'encuestador' = ANY (u.roles) ORDER BY u.activo DESC, u.nombre""")
    ver = db.uno(cur, "SELECT max(version) AS v FROM invoke.version_diccionario")["v"]
    tel = db.todos(cur, """SELECT codigo, etiqueta FROM invoke.disposicion_telefono
                          WHERE version_diccionario = %s AND codigo NOT IN (1, 2) ORDER BY codigo""", (ver,))
    enc = db.todos(cur, """SELECT codigo, etiqueta FROM invoke.disposicion_encuesta
                          WHERE version_diccionario = %s AND NOT es_estado_interno ORDER BY codigo""", (ver,))
    return {"estudios": estudios, "encuestadores": encuestadores, "modos": list(MODOS), "tipos": list(TIPOS),
            "telefono": tel, "encuesta": enc, "zona": _zona(), "umbral": UMBRAL_DIRECTA}
