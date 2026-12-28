"""C100: el recálculo de casos al cambiar reintentos, franjas, topes y cuota (R100.3 y R100.4).

La regla vive en la base (migración 0048): `invoke.recalculo_objetivos` decide qué pasa con cada caso,
`invoke.recalcular_tanda` lo aplica de a tandas y deja un `caso_recalculado` por caso que cambia, y
`invoke.consecuencias_recalculo` es el aviso, con la misma función y sin escribir nada. Acá solo se la llama y se
arma lo que muestran la ficha y la pantalla del estudio.
"""
from __future__ import annotations

from typing import Any

from .. import db
from ..dominio import auditoria as dominio

# Lo que pueden devolver las tandas: los dos finales y los que siguen.
FINALES = ("terminado", "abandonado")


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


def estado(cur, estudio_id: int) -> dict | None:
    """El último recálculo del estudio: su avance y, si terminó, los totales de su `recalculo_terminado`."""
    r = db.uno(cur, """
        SELECT r.id, r.estado, r.motivo, r.hechos, r.total, r.pedido_por, COALESCE(u.nombre, r.pedido_por) AS pedido_por_nombre,
               r.pedido_en, r.terminado_en, r.cambios, r.reemplazado_por,
               (SELECT e.datos FROM invoke.evento e
                WHERE e.estudio_id = r.estudio_id AND e.id > r.desde_evento AND e.tipo = 'recalculo_terminado'
                  AND e.datos ->> 'recalculo' = r.id::text ORDER BY e.id LIMIT 1) AS fin
        FROM invoke.recalculo r LEFT JOIN invoke.usuario u ON u.uid = r.pedido_por
        WHERE r.estudio_id = %s AND r.estado <> 'anotado' ORDER BY r.id DESC LIMIT 1""", (estudio_id,))
    if not r:
        return None
    fin = r.pop("fin") or {}
    r["totales"] = fin.get("totales")
    r["segundos"] = fin.get("segundos")
    return r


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
