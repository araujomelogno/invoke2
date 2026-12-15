"""Cuestionarios: borradores, publicación y versión vigente (ADR-006)."""
from __future__ import annotations

from .. import db
from ..dominio.cuestionario import _orden, avisos_definicion, describir, validar_definicion, validar_referencias
from ..enrutador import ErrorHttp


def vigente(cur, estudio_id: int) -> dict | None:
    return db.uno(cur, "SELECT * FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (estudio_id,))


def versiones(cur, estudio_id: int) -> list[dict]:
    return db.todos(cur, """SELECT id, version, creado_en, publicado_en, definicion ->> 'nombre' AS nombre
                            FROM invoke.cuestionario WHERE estudio_id = %s ORDER BY version DESC""", (estudio_id,))


def obtener(cur, cuestionario_id: int) -> dict:
    c = db.uno(cur, "SELECT * FROM invoke.cuestionario WHERE id = %s", (cuestionario_id,))
    if not c:
        raise ErrorHttp(404, "cuestionario inexistente")
    return c


def catalogo(cur) -> dict[str, dict]:
    """El catálogo de propiedades con lo que hace falta para validar referencias y precargas (C13, C44)."""
    props = {r["clave"]: {"activa": r["activa"], "tipo": r["tipo"], "categorias": []}
             for r in db.todos(cur, "SELECT id, clave, activa, tipo FROM invoke.propiedad_guia")}
    for c in db.todos(cur, """SELECT p.clave AS propiedad, c.clave FROM invoke.propiedad_categoria c
                              JOIN invoke.propiedad_guia p ON p.id = c.propiedad_id WHERE c.activa ORDER BY c.orden, c.id"""):
        props[c["propiedad"]]["categorias"].append({"clave": c["clave"]})
    return props


def referencias(cur, definicion: dict) -> list[dict]:
    """Las referencias rotas del cuestionario, contra el catálogo tal como está ahora (C13)."""
    return validar_referencias(definicion, catalogo(cur))


def avisos(cur, estudio_id: int, definicion: dict) -> list[str]:
    """Lo que el guardado avisa sin rechazar: códigos con dos textos entre orígenes (R37.7) y cuotas que
    nombran una variable que el borrador ya no tiene, por ejemplo después de renombrarla (R35.4)."""
    out = avisos_definicion(definicion)
    preguntas = set(_orden(definicion))
    for q in db.todos(cur, """SELECT nombre, v FROM invoke.cuota, unnest(invoke.condicion_variables(condicion)) v
                              WHERE estudio_id = %s ORDER BY nombre, v""", (estudio_id,)):
        if db.uno(cur, "SELECT invoke.pregunta_de_variable(%s) AS p", (q["v"],))["p"] not in preguntas:
            out.append(f"la cuota «{q['nombre']}» usa {q['v']}, que el cuestionario ya no tiene: revisala antes de publicar")
    return out


def guardar(cur, estudio_id: int, definicion: dict, autor: str, revision: int | None = None) -> dict:
    """Guarda como borrador: reemplaza el último borrador o abre una versión nueva.

    Un documento que no cumple el esquema no se guarda: el motor no lo puede ejecutar.
    Una referencia rota sí (C13): el borrador se guarda y la respuesta lista dónde está.

    C46: `revision` es la del borrador que el editor tenía abierto. Si otro lo guardó en el medio, no
    coincide y se rechaza con 409, quién y cuándo, para no pisar su trabajo. Sin revisión (un script,
    una importación) no se controla.
    """
    errores = validar_definicion(definicion)
    if errores:
        raise ErrorHttp(422, "cuestionario inválido: " + "; ".join(errores[:10]))
    borrador = db.uno(cur, """SELECT c.id, c.revision, c.guardado_en, c.creado_por, u.nombre
                              FROM invoke.cuestionario c LEFT JOIN invoke.usuario u ON u.uid = c.creado_por
                              WHERE c.estudio_id = %s AND c.publicado_en IS NULL
                              ORDER BY c.version DESC LIMIT 1 FOR UPDATE OF c""", (estudio_id,))
    if borrador and revision is not None and int(revision) != borrador["revision"]:
        quien = borrador["nombre"] or borrador["creado_por"]
        raise ErrorHttp(409, f"{quien} guardó este borrador el {borrador['guardado_en']:%d/%m %H:%M} (revisión {borrador['revision']}); "
                             "el tuyo es de la revisión anterior",
                        {"conflicto": {"revision": borrador["revision"], "guardado_por": quien,
                                       "guardado_en": borrador["guardado_en"].isoformat(), "cuestionario_id": borrador["id"]}})
    if borrador:
        c = db.uno(cur, """UPDATE invoke.cuestionario SET definicion = %s, creado_por = %s, revision = revision + 1, guardado_en = now()
                           WHERE id = %s RETURNING *""", (db.Jsonb(definicion), autor, borrador["id"]))
    else:
        c = db.uno(cur, """
            INSERT INTO invoke.cuestionario (estudio_id, version, definicion, creado_por)
            VALUES (%s, COALESCE((SELECT max(version) FROM invoke.cuestionario WHERE estudio_id = %s), 0) + 1, %s, %s)
            RETURNING *""", (estudio_id, estudio_id, db.Jsonb(definicion), autor))
    return {**c, "referencias": referencias(cur, definicion), "avisos": avisos(cur, estudio_id, definicion)}


def publicar(cur, cuestionario_id: int) -> dict:
    c = obtener(cur, cuestionario_id)
    if c["publicado_en"] is not None:
        raise ErrorHttp(409, "esa versión ya está publicada")
    errores = validar_definicion(c["definicion"])
    if errores:
        raise ErrorHttp(422, "no se publica un cuestionario inválido: " + "; ".join(errores[:10]))
    rotas = referencias(cur, c["definicion"])
    if rotas:
        n = len(rotas)
        raise ErrorHttp(422, f"no se publica con {n} referencia{'s' if n > 1 else ''} rota{'s' if n > 1 else ''}: "
                        + "; ".join(describir(r) for r in rotas[:5]) + (" …" if n > 5 else ""), {"referencias": rotas})
    return db.uno(cur, "UPDATE invoke.cuestionario SET publicado_en = now() WHERE id = %s RETURNING *", (cuestionario_id,))
