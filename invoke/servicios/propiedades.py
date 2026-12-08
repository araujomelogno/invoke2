"""Catálogo de propiedades de guía (C12).

Una propiedad de guía es un dato de cada caso que viene en la muestra. Se define una vez, acá,
y la comparten todos los estudios: clave, etiqueta, tipo (categórica, numérica o texto) y, en
las categóricas, sus categorías canónicas. Las reglas (clave como identificador, clave y tipo
fijos con valores, no borrar lo que tiene valores, autor y fecha de cada cambio) son de la base,
migración 0018; acá solo se arman las consultas.
"""
from __future__ import annotations

import re
import unicodedata

from .. import db
from ..dominio.cuestionario import RESERVADAS_GUIA
from ..enrutador import ErrorHttp, Usuario

TIPOS = ("categorica", "numerica", "texto")


def plano(texto: str) -> str:
    """Forma de comparar encabezados, claves y etiquetas: sin mayúsculas, tildes, espacios ni
    signos. «Departamento », «departamento» y «DEPARTAMENTO» coinciden; «Género» y «genero» también."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", t)


def clave_sugerida(texto: str) -> str:
    """Una clave válida a partir de una etiqueta: «Nivel educativo» → «nivel_educativo»."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    return t if re.match(r"^[a-z]", t) else ("p_" + t if t else "")


def _autor(cur, u: Usuario) -> None:
    # La base no acepta un cambio de catálogo sin autor (invoke.autor_catalogo, 0018).
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (u.uid,))


def listar(cur, *, solo_activas: bool = False) -> list[dict]:
    props = db.todos(cur, f"""
        SELECT p.*, (SELECT count(*) FROM invoke.caso_propiedad v WHERE v.propiedad_id = p.id) AS valores,
               ult.autor AS modificada_por, ult.en AS modificada_en, COALESCE(u.nombre, ult.autor) AS modificada_por_nombre
        FROM invoke.propiedad_guia p
        LEFT JOIN LATERAL (SELECT autor, en FROM invoke.propiedad_guia_cambio h
                           WHERE h.propiedad_id = p.id ORDER BY h.id DESC LIMIT 1) ult ON true
        LEFT JOIN invoke.usuario u ON u.uid = ult.autor
        {"WHERE p.activa" if solo_activas else ""}
        ORDER BY p.orden, p.etiqueta, p.id""")
    cats = db.todos(cur, f"""
        SELECT c.*, (SELECT count(*) FROM invoke.caso_propiedad v WHERE v.categoria_id = c.id) AS valores
        FROM invoke.propiedad_categoria c
        {"WHERE c.activa" if solo_activas else ""}
        ORDER BY c.propiedad_id, c.orden, c.etiqueta, c.id""")
    por_prop: dict[int, list[dict]] = {}
    for c in cats:
        por_prop.setdefault(c["propiedad_id"], []).append(c)
    for p in props:
        p["categorias"] = por_prop.get(p["id"], []) if p["tipo"] == "categorica" else []
    return props


def _propiedad(cur, propiedad_id: int) -> dict:
    p = next((x for x in listar(cur) if x["id"] == propiedad_id), None)
    if not p:
        raise ErrorHttp(404, "propiedad inexistente")
    return p


def _no_reservada(clave: str) -> None:
    """estrato y area son columnas del caso que el cuestionario y las cuotas citan como {"guia": …} (C14)."""
    if clave in RESERVADAS_GUIA:
        raise ErrorHttp(422, f"«{clave}» es una columna reservada de la guía: el cuestionario y las cuotas ya la usan como propiedad")


def crear(cur, u: Usuario, datos: dict) -> dict:
    etiqueta = (datos.get("etiqueta") or "").strip()
    clave = (datos.get("clave") or "").strip() or clave_sugerida(etiqueta)
    tipo = datos.get("tipo")
    if not etiqueta:
        raise ErrorHttp(400, "la propiedad necesita una etiqueta")
    if tipo not in TIPOS:
        raise ErrorHttp(400, "el tipo es categorica, numerica o texto")
    _no_reservada(clave)
    _autor(cur, u)
    orden = datos.get("orden")
    if orden is None:
        orden = db.uno(cur, "SELECT COALESCE(max(orden), 0) + 1 AS o FROM invoke.propiedad_guia")["o"]
    p = db.uno(cur, """INSERT INTO invoke.propiedad_guia (clave, etiqueta, tipo, descripcion, orden)
                       VALUES (%s, %s, %s, %s, %s) RETURNING id""",
               (clave, etiqueta, tipo, (datos.get("descripcion") or "").strip(), int(orden)))
    for c in datos.get("categorias") or []:
        crear_categoria(cur, u, p["id"], c)
    return _propiedad(cur, p["id"])


def actualizar(cur, u: Usuario, propiedad_id: int, datos: dict) -> dict:
    campos = {k: v for k, v in datos.items() if k in ("clave", "etiqueta", "tipo", "descripcion", "activa", "orden")}
    if not campos:
        raise ErrorHttp(400, "nada para actualizar")
    for k in ("clave", "etiqueta", "descripcion"):
        if k in campos:
            campos[k] = (campos[k] or "").strip()
    if "clave" in campos:
        _no_reservada(campos["clave"])
    _autor(cur, u)
    sets = ", ".join(f"{k} = %s" for k in campos)
    if not db.uno(cur, f"UPDATE invoke.propiedad_guia SET {sets} WHERE id = %s RETURNING id", (*campos.values(), propiedad_id)):
        raise ErrorHttp(404, "propiedad inexistente")
    return _propiedad(cur, propiedad_id)


def borrar(cur, u: Usuario, propiedad_id: int) -> dict:
    _autor(cur, u)
    if not db.uno(cur, "DELETE FROM invoke.propiedad_guia WHERE id = %s RETURNING id", (propiedad_id,)):
        raise ErrorHttp(404, "propiedad inexistente")
    return {"ok": True}


def crear_categoria(cur, u: Usuario, propiedad_id: int, datos: dict) -> dict:
    etiqueta = (datos.get("etiqueta") or "").strip()
    clave = (datos.get("clave") or "").strip() or clave_sugerida(etiqueta).removeprefix("p_") or ""
    if not etiqueta:
        raise ErrorHttp(400, "la categoría necesita una etiqueta")
    _autor(cur, u)
    orden = datos.get("orden")
    if orden is None:
        orden = db.uno(cur, "SELECT COALESCE(max(orden), 0) + 1 AS o FROM invoke.propiedad_categoria WHERE propiedad_id = %s",
                       (propiedad_id,))["o"]
    return db.uno(cur, """INSERT INTO invoke.propiedad_categoria (propiedad_id, clave, etiqueta, orden)
                          VALUES (%s, %s, %s, %s) RETURNING *""", (propiedad_id, clave, etiqueta, int(orden)))


def actualizar_categoria(cur, u: Usuario, categoria_id: int, datos: dict) -> dict:
    campos = {k: v for k, v in datos.items() if k in ("clave", "etiqueta", "activa", "orden")}
    if not campos:
        raise ErrorHttp(400, "nada para actualizar")
    for k in ("clave", "etiqueta"):
        if k in campos:
            campos[k] = (campos[k] or "").strip()
    _autor(cur, u)
    sets = ", ".join(f"{k} = %s" for k in campos)
    c = db.uno(cur, f"UPDATE invoke.propiedad_categoria SET {sets} WHERE id = %s RETURNING *", (*campos.values(), categoria_id))
    if not c:
        raise ErrorHttp(404, "categoría inexistente")
    return c


def borrar_categoria(cur, u: Usuario, categoria_id: int) -> dict:
    _autor(cur, u)
    if not db.uno(cur, "DELETE FROM invoke.propiedad_categoria WHERE id = %s RETURNING id", (categoria_id,)):
        raise ErrorHttp(404, "categoría inexistente")
    return {"ok": True}


def historial(cur, propiedad_id: int) -> list[dict]:
    return db.todos(cur, """
        SELECT h.id, h.categoria_id, h.accion, h.antes, h.despues, h.autor, h.en, u.nombre AS autor_nombre
        FROM invoke.propiedad_guia_cambio h LEFT JOIN invoke.usuario u ON u.uid = h.autor
        WHERE h.propiedad_id = %s ORDER BY h.id DESC LIMIT 200""", (propiedad_id,))
