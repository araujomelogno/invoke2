"""C77: la lista negra reportada por el encuestador y validada por la supervisión, y la baja.

Todo es un hecho en `invoke.evento` (R77.6). La base valida cada uno (`invoke.tg_evento_lista_negra`):
que el número sea del caso, que el motivo esté activo, que haya reportes pendientes para validar o
descartar, que el número esté en la lista para darlo de baja. Acá solo se arma el pedido y se leen
las vistas. `invoke.lista_negra` la escribe el disparador; la aplicación no puede.
"""
from __future__ import annotations

from typing import Any

from .. import db
from ..enrutador import ErrorHttp, Usuario
from .estacion import _exigir_caso_propio, _participante

MAX_LISTADO = 500
ACCIONES = {"validar": "lista_negra_validada", "descartar": "lista_negra_descartada"}


# ───────────────────────────── el catálogo de motivos (R77.10) ─────────────────────────────

def motivos(cur, todos: bool = False) -> list[dict]:
    """Los motivos activos (lo que se le ofrece al encuestador); con `todos`, también los dados de baja."""
    return db.todos(cur, f"""
        SELECT m.id, m.nombre, m.activo, m.creado_en, coalesce(c.nombre, m.creado_por) AS creado_por,
               m.baja_en, coalesce(b.nombre, m.baja_por) AS baja_por,
               (SELECT count(*) FROM invoke.evento e WHERE e.tipo = 'lista_negra_reporte'
                  AND (e.datos ->> 'motivo_id')::bigint = m.id) AS reportes
        FROM invoke.motivo_lista_negra m
        LEFT JOIN invoke.usuario c ON c.uid = m.creado_por
        LEFT JOIN invoke.usuario b ON b.uid = m.baja_por
        {'' if todos else 'WHERE m.activo'}
        ORDER BY NOT m.activo, lower(m.nombre)""")


def crear_motivo(cur, nombre: str, autor: str) -> dict:
    nombre = " ".join(str(nombre or "").split())
    if not nombre:
        raise ErrorHttp(400, "falta el nombre del motivo")
    if db.uno(cur, "SELECT 1 FROM invoke.motivo_lista_negra WHERE activo AND lower(btrim(nombre)) = lower(%s)", (nombre,)):
        raise ErrorHttp(409, f"ya hay un motivo «{nombre}»")
    return db.uno(cur, "INSERT INTO invoke.motivo_lista_negra (nombre, creado_por) VALUES (%s, %s) RETURNING *", (nombre, autor))


def baja_motivo(cur, motivo_id: int, autor: str) -> dict:
    """Deja de ofrecerse. Los reportes hechos con él no cambian: guardan su nombre."""
    m = db.uno(cur, """UPDATE invoke.motivo_lista_negra SET activo = false, baja_por = %s, baja_en = now()
                       WHERE id = %s AND activo RETURNING *""", (autor, motivo_id))
    if not m:
        raise ErrorHttp(404, "ese motivo no existe o ya está dado de baja")
    return m


# ───────────────────────────── el puesto (R77.1) ─────────────────────────────

def reportar(cur, u: Usuario, caso_id: int, datos: dict[str, Any]) -> dict:
    """El encuestador reporta un número del caso que tiene en pantalla, con un motivo del catálogo.
    No bloquea: el número sigue saliendo hasta que la supervisión lo valide (R77.2)."""
    pid = _participante(cur, u)
    llamada_id = datos.get("llamada_id") or None
    _exigir_caso_propio(cur, pid, caso_id, llamada_id)
    try:
        telefono_id, motivo_id = int(datos.get("telefono_id")), int(datos.get("motivo_id"))
    except (TypeError, ValueError):
        raise ErrorHttp(400, "elegí el número y el motivo") from None
    t = db.uno(cur, "SELECT numero, estudio_id FROM invoke.telefono WHERE id = %s AND caso_id = %s", (telefono_id, caso_id))
    if not t:
        raise ErrorHttp(404, "ese número no es de este caso")
    if db.uno(cur, "SELECT 1 FROM invoke.lista_negra_pendientes r JOIN invoke.telefono x ON x.numero_normalizado = r.numero_normalizado "
                   "WHERE x.id = %s AND r.participante_id = %s", (telefono_id, pid)):
        raise ErrorHttp(409, "ya reportaste este número; está esperando a la supervisión")
    e = db.evento(cur, "lista_negra_reporte", estudio_id=t["estudio_id"], caso_id=caso_id, llamada_id=llamada_id,
                  participante_id=pid, autor=u.uid, datos={"numero": t["numero"], "motivo_id": motivo_id})
    return {"ok": True, "evento_id": e, "texto": "Número reportado. Sigue saliendo hasta que la supervisión lo valide."}


# ───────────────────────────── la sala (R77.3, R77.5) ─────────────────────────────

def pendientes(cur) -> dict:
    """La cola de la supervisión, agrupada por motivo (R77.10). Un número con reportes de dos motivos
    aparece en los dos grupos; validarlo o descartarlo resuelve todos sus reportes."""
    filas = db.todos(cur, """
        SELECT r.reporte_id, r.numero_normalizado, r.numero, r.motivo_id, r.motivo, r.estudio_id, es.codigo AS estudio,
               r.caso_id, c.identificador, r.ocurrido_en, coalesce(p.nombre, u.nombre, r.autor) AS encuestador
        FROM invoke.lista_negra_pendientes r
        LEFT JOIN invoke.estudio es ON es.id = r.estudio_id
        LEFT JOIN invoke.caso c ON c.id = r.caso_id
        LEFT JOIN invoke.participante p ON p.id = r.participante_id
        LEFT JOIN invoke.usuario u ON u.uid = r.autor
        ORDER BY r.motivo, r.numero_normalizado, r.reporte_id""")
    grupos: dict[str, dict] = {}
    for f in filas:
        g = grupos.setdefault(f["motivo"], {"motivo": f["motivo"], "numeros": {}})
        n = g["numeros"].setdefault(f["numero_normalizado"], {"numero_normalizado": f["numero_normalizado"],
                                                              "numero": f["numero"], "reportes": []})
        n["reportes"].append({k: f[k] for k in ("reporte_id", "estudio", "estudio_id", "caso_id", "identificador",
                                                "ocurrido_en", "encuestador")})
    salida = [{"motivo": g["motivo"], "numeros": list(g["numeros"].values())} for g in grupos.values()]
    return {"grupos": salida, "numeros": len({f["numero_normalizado"] for f in filas}), "reportes": len(filas)}


def resolver(cur, u: Usuario, accion: str, numeros: list[str], nota: str | None = None) -> dict:
    """Valida o descarta uno o varios números a la vez: un evento por número, todos o ninguno."""
    tipo = ACCIONES.get(accion)
    if not tipo:
        raise ErrorHttp(400, "la acción es validar o descartar")
    numeros = list(dict.fromkeys(str(n).strip() for n in numeros or [] if str(n).strip()))
    if not numeros:
        raise ErrorHttp(400, "elegí al menos un número")
    datos_extra = {"nota": nota.strip()} if nota and nota.strip() else {}
    for n in numeros:
        db.evento(cur, tipo, autor=u.uid, datos={"numero": n, **datos_extra})
    return {"ok": True, "numeros": len(numeros)}


def listado(cur, buscar: str | None = None) -> dict:
    """Los números en la lista negra, con de dónde vienen. Hasta MAX_LISTADO, los más nuevos primero."""
    filtro, params = "", []
    if buscar and buscar.strip():
        filtro = "WHERE l.numero_normalizado LIKE '%%' || regexp_replace(%s, '\\D', '', 'g') || '%%'"
        params.append(buscar.strip())
    filas = db.todos(cur, f"""
        SELECT l.numero_normalizado, l.desde, l.origen, l.estudio_id, es.codigo AS estudio, l.caso_id,
               (SELECT x.motivo FROM invoke.lista_negra_historial(l.numero_normalizado) x
                 WHERE x.tipo = 'lista_negra_reporte' ORDER BY x.id DESC LIMIT 1) AS motivo,
               coalesce(u.nombre, p.nombre, e.autor) AS por
        FROM invoke.lista_negra l
        LEFT JOIN invoke.estudio es ON es.id = l.estudio_id
        LEFT JOIN invoke.evento e ON e.id = l.evento_id
        LEFT JOIN invoke.usuario u ON u.uid = e.autor
        LEFT JOIN invoke.participante p ON p.id = e.participante_id
        {filtro}
        ORDER BY l.desde DESC LIMIT {MAX_LISTADO + 1}""", params)
    return {"filas": filas[:MAX_LISTADO], "hay_mas": len(filas) > MAX_LISTADO}


def baja(cur, u: Usuario, numero: str, nota: str | None = None) -> dict:
    """Saca un número de la lista, también uno que bloqueó la 5 «No volver a llamar» (R77.7)."""
    if not str(numero or "").strip():
        raise ErrorHttp(400, "falta el número")
    datos = {"numero": str(numero).strip(), **({"nota": nota.strip()} if nota and nota.strip() else {})}
    db.evento(cur, "lista_negra_baja", autor=u.uid, datos=datos)
    return {"ok": True}


def historial(cur, numero: str) -> list[dict]:
    """R77.8: quién reportó, cuándo y por qué, quién validó o descartó, y las bajas. Sale de los eventos."""
    return db.todos(cur, "SELECT * FROM invoke.lista_negra_historial(%s)", (numero,))
