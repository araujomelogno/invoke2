"""C100: el recálculo de casos al cambiar reintentos, franjas, topes y cuota (R100.1 a R100.4 y P1).

La regla vive en la base (migración 0048): `invoke.recalculo_objetivos` decide qué pasa con cada caso,
`invoke.recalcular_tanda` lo aplica de a tandas y deja un `caso_recalculado` por caso que cambia, y
`invoke.consecuencias_recalculo` es el aviso, con la misma función y sin escribir nada. El disparo también es de la
base (cada cambio anota la foto de antes y `invoke.confirmar_recalculos` la compara con la de después). Acá solo se
la llama, se lanza el trabajo `descargas` después del commit y se arma lo que muestran la ficha, la pantalla del
estudio y Observabilidad.
"""
from __future__ import annotations

from typing import Any

from .. import db
from ..dominio import auditoria as dominio

# Lo que pueden devolver las tandas: los dos finales y los que siguen.
FINALES = ("terminado", "abandonado")

# P1: un pendiente que nadie tomó en un minuto, o uno corriendo que no avanza hace dos, está trabado (el trabajo no
# arrancó o se cortó): al mirarlo se vuelve a lanzar el trabajo. Los dos minutos son los de `invoke.tomar_recalculo`.
_TRABADO = """((r.estado = 'pendiente' AND GREATEST(r.pedido_en, r.reintentado_en) < clock_timestamp() - interval '1 minute')
               OR (r.estado = 'corriendo' AND r.avanzado_en < clock_timestamp() - interval '2 minutes'))"""


def pedir(cur, estudio_id: int, uid: str, motivo: str = "pedido") -> int | None:
    """Pide un recálculo con la configuración de ahora (P2: recalcular a pedido). None si el estudio está cerrado."""
    return db.uno(cur, "SELECT invoke.pedir_recalculo(%s, %s, %s) AS id", (estudio_id, uid, motivo))["id"]


def tanda(cur, recalculo_id: int, limite: int = 500) -> dict:
    """Una tanda, en la transacción de `cur` (el trabajo confirma cada una por separado)."""
    return db.uno(cur, "SELECT invoke.recalcular_tanda(%s, %s) AS r", (recalculo_id, limite))["r"]


def correr(cur, recalculo_id: int, limite: int = 500) -> dict:
    """Todas las tandas de un recálculo, en la transacción de `cur` (tests y uso local; el trabajo usa `tanda`)."""
    r = tanda(cur, recalculo_id, limite)
    tandas = 1
    while r["estado"] not in FINALES and r["estado"] != "fallido":
        r = tanda(cur, recalculo_id, limite)
        tandas += 1
    return {**r, "tandas": tandas}


def consecuencias(cur, estudio_id: int, cfg: dict) -> dict:
    """R100.2: lo que haría un recálculo con la foto `cfg` (la de `invoke.config_recalculo` con los cambios encima)."""
    return db.uno(cur, "SELECT invoke.consecuencias_recalculo(%s, %s) AS c", (estudio_id, db.Jsonb(cfg)))["c"]


_COLUMNAS = f"""r.id, r.estudio_id, r.estado, r.motivo, r.hechos, r.total, r.pedido_por,
               COALESCE(u.nombre, r.pedido_por) AS pedido_por_nombre, r.pedido_en, r.tomado_en, r.avanzado_en,
               r.terminado_en, r.cambios, r.reemplazado_por, r.intentos, r.error, r.reintentado_por, r.reintentado_en,
               {_TRABADO} AS trabado,
               round(EXTRACT(epoch FROM COALESCE(r.terminado_en, clock_timestamp()) - COALESCE(r.tomado_en, r.pedido_en))::numeric)::int
                 AS duracion_s,
               (SELECT e.datos FROM invoke.evento e
                WHERE e.estudio_id = r.estudio_id AND e.id > r.desde_evento AND e.tipo = 'recalculo_terminado'
                  AND e.datos ->> 'recalculo' = r.id::text ORDER BY e.id LIMIT 1) AS fin"""


def _con_fin(r: dict) -> dict:
    fin = r.pop("fin") or {}
    r["totales"] = fin.get("totales")
    r["segundos"] = fin.get("segundos")
    return r


def estado(cur, estudio_id: int) -> dict | None:
    """P1: el último recálculo del estudio: su avance (`hechos` de `total` casos) y, si terminó, los totales de su
    `recalculo_terminado`; quién lo pidió, si falló el error y si está trabado."""
    r = db.uno(cur, f"""
        SELECT {_COLUMNAS}
        FROM invoke.recalculo r LEFT JOIN invoke.usuario u ON u.uid = r.pedido_por
        WHERE r.estudio_id = %s AND r.estado <> 'anotado' ORDER BY r.id DESC LIMIT 1""", (estudio_id,))
    return _con_fin(r) if r else None


def lista(cur, horas: int = 24, limite: int = 50) -> list[dict]:
    """P1, Observabilidad: los recálculos de las últimas `horas` y los que siguen vivos o fallidos, el más nuevo
    primero, con su estudio, duración y error."""
    return [_con_fin(r) for r in db.todos(cur, f"""
        SELECT {_COLUMNAS}, e.codigo AS estudio, e.nombre AS estudio_nombre
        FROM invoke.recalculo r JOIN invoke.estudio e ON e.id = r.estudio_id
        LEFT JOIN invoke.usuario u ON u.uid = r.pedido_por
        WHERE r.estado <> 'anotado'
          AND (r.estado IN ('pendiente', 'corriendo', 'fallido') OR r.pedido_en > clock_timestamp() - make_interval(hours => %s))
        ORDER BY r.id DESC LIMIT %s""", (horas, limite))]


def confirmar(cur) -> list[int]:
    """R100.1: confirma lo que anotaron los cambios de configuración de esta transacción (un recálculo por estudio
    si cambió algo de lo que usa; ninguno si no). Los servicios la llaman al terminar de guardar, para devolver el
    estado en la respuesta; si no, la confirmación corre igual al hacer COMMIT."""
    return [f["id"] for f in db.todos(cur, "SELECT invoke.confirmar_recalculos() AS id")]


def reintentar(cur, uid: str, recalculo_id: int) -> dict:
    """P1: vuelve a pendiente un recálculo fallido (solo administración y solo el que sigue vigente: lo dice la base,
    con un 409). Retoma desde el cursor."""
    return db.uno(cur, "SELECT * FROM invoke.reintentar_recalculo(%s, %s)", (recalculo_id, uid))


def lanzar_si_hay(solo_trabados: bool = False) -> bool:
    """Lanza el trabajo `descargas` si hay un recálculo pendiente (o, con `solo_trabados`, si alguno está trabado).
    Va después del commit: el trabajo tiene que ver lo confirmado. Sin `DESCARGAS_JOB` (local, tests) no hace nada."""
    from . import descargas

    condicion = _TRABADO if solo_trabados else "r.estado = 'pendiente'"
    with db.transaccion() as cur:
        hay = db.uno(cur, f"SELECT EXISTS (SELECT 1 FROM invoke.recalculo r WHERE {condicion}) AS hay")["hay"]
    return descargas.lanzar_trabajo() if hay else False


# ─────────────────────────── R100.2: el aviso en palabras ───────────────────────────

MOTIVOS_CIERRE = {"tope_intentos": "tope de intentos", "tope_disposicion": "tope de disposición",
                  "tope_franjas": "tope de franjas"}
MOTIVOS_REAPERTURA = {"tope": "por tope", "fuera_de_cuota": "por Fuera de Cuota"}


def numero(n: int) -> str:
    """Con separador de miles, como en la pantalla (es-UY): 12.000."""
    return f"{int(n):,}".replace(",", ".")


def _casos(n: int, singular: str, plural: str) -> str:
    return f"{numero(n)} {'caso ' + singular if n == 1 else 'casos ' + plural}"


def texto_consecuencias(c: dict) -> str:
    """R100.2: lo que va a pasar, en castellano: reprogramados, cerrados por motivo, reabiertos por tope y por Fuera
    de Cuota, sacados de la pantalla y cerrados que no se reabren por su suplente. Los ceros no se nombran."""
    partes = []
    if c.get("reprogramado"):
        partes.append(_casos(c["reprogramado"], "se reprograma", "se reprograman"))
    cerrado = c.get("cerrado") or {}
    if sum(cerrado.values()):
        por = ", ".join(f"{numero(n)} por {MOTIVOS_CIERRE[k]}" for k, n in cerrado.items() if n)
        partes.append(f"{_casos(sum(cerrado.values()), 'se cierra', 'se cierran')} ({por})")
    reabierto = c.get("reabierto") or {}
    if sum(reabierto.values()):
        por = ", ".join(f"{numero(n)} {MOTIVOS_REAPERTURA[k]}" for k, n in reabierto.items() if n)
        partes.append(f"{_casos(sum(reabierto.values()), 'se reabre', 'se reabren')} ({por})")
    if c.get("sacado_de_pantalla"):
        partes.append(_casos(c["sacado_de_pantalla"], "sale de la pantalla de un encuestador",
                             "salen de la pantalla de un encuestador"))
    if c.get("no_reabre_suplente"):
        n = c["no_reabre_suplente"]
        partes.append(f"{numero(n)} {'caso cerrado no se reabre porque ya activó' if n == 1 else 'casos cerrados no se reabren porque ya activaron'} un suplente")
    if not partes:
        return "Al guardar se recalcula el estudio, pero ningún caso cambia."
    return "Al guardar se recalcula el estudio: " + "; ".join(partes) + "."


def del_caso(cur, caso_id: int, estudio_id: int) -> list[dict[str, Any]]:
    """R100.4: las líneas «Recalculado por cambio de configuración» de la ficha, con la misma traducción que la
    auditoría (una sola, DI-227)."""
    from . import auditoria

    evs = auditoria.eventos(cur, "SELECT * FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_recalculado'", (caso_id,))
    if not evs:
        return []
    ctx = auditoria.contexto(cur, estudio_id)
    return [{"ocurrido_en": e["ocurrido_en"], "recalculo": e["datos"].get("recalculo"), "accion": e["datos"].get("accion"),
             "motivo": e["datos"].get("motivo"), "autor": e["autor_nombre"], "texto": dominio.describir(e, ctx)}
            for e in reversed(evs)]


# Por qué un guardado no recalcula (R100.1), en las palabras del aviso.
NO_DISPARA = {"sin_cambios": "Lo que cambia no mueve ningún caso: no se recalcula.",
              "cerrado": "El estudio está cerrado: no se recalcula.",
              "sin_llamadas": "El estudio todavía no llamó: no hay casos que recalcular."}
TOTALES = ("reprogramado", "cerrado", "reabierto", "sacado_de_pantalla", "no_reabre_suplente")


def consecuencias_de(cur, estudio_id: int, propuesta: dict) -> dict:
    """R100.2: el aviso de un guardado. `propuesta` son los cambios ya validados en la forma de
    `invoke.config_propuesta`; la base arma la foto propuesta, decide si dispara y cuenta con el núcleo, sin escribir
    nada. Devuelve {dispara, no_dispara?, cambios, casos, totales, en_curso, texto}."""
    a = db.uno(cur, "SELECT invoke.aviso_recalculo(%s, invoke.config_propuesta(%s, %s)) AS a",
               (estudio_id, estudio_id, db.Jsonb(propuesta)))["a"]
    if not a["dispara"]:
        return {**a, "totales": None, "casos": None, "en_curso": None, "texto": NO_DISPARA[a["no_dispara"]]}
    totales = {k: a.pop(k) for k in TOTALES}
    texto = texto_consecuencias(totales)
    if a.get("en_curso"):
        c = a["en_curso"]
        texto += (f" Hay un recálculo en curso ({numero(c.get('hechos') or 0)} de {numero(c.get('total') or 0)} casos): "
                  "se abandona y este recalcula todos los casos con la configuración final.")
    return {**a, "totales": totales, "texto": texto}
