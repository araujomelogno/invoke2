"""Cuestionarios: borradores, publicación y versión vigente (ADR-006)."""
from __future__ import annotations

import json
import math

from .. import db
from ..dominio.cuestionario import (OCULTA_USADA, _orden, avisos_definicion, describir, es_enunciado, ocultas_referenciadas,
                                    texto_ocultas, validar_definicion, validar_referencias)
from ..dominio.simulador import MAX_ENTREVISTAS, MIN_ENTREVISTAS
from ..enrutador import ErrorHttp

# C88: «el guardado no trae cuadro» (un PUT con la definición sola, un script, desde_word). No es lo mismo
# que None, que lo borra (R88.2).
SIN_CAMBIO = object()
TIPOS_CUADRO = ("categorica", "numerica", "texto")
CLAVES_FILA = {"valor", "texto", "desde", "hasta", "sin_valor", "n"}
MAX_PROPIEDADES_CUADRO = 200
MAX_FILAS_CUADRO = 500
MAX_BYTES_CUADRO = 200 * 1024      # la base acepta hasta 256 KB (0039); acá se corta antes, con un 422 legible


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
    orden = _orden(definicion)
    for q in db.todos(cur, """SELECT nombre, v FROM invoke.cuota, unnest(invoke.condicion_variables(condicion)) v
                              WHERE estudio_id = %s ORDER BY nombre, v""", (estudio_id,)):
        base = db.uno(cur, "SELECT invoke.pregunta_de_variable(%s) AS p", (q["v"],))["p"]
        if base not in orden:
            out.append(f"la cuota «{q['nombre']}» usa {q['v']}, que el cuestionario ya no tiene: revisala antes de publicar")
        elif es_enunciado(orden[base]["q"]):
            # C91: si una pregunta pasó a enunciado, la cuota que la usaba no se llenaría nunca.
            out.append(f"la cuota «{q['nombre']}» usa {q['v']}, que es un enunciado: no tiene valor y la cuota no se llenaría nunca")
    return out


def cuotas_variables(cur, estudio_id: int) -> list[dict]:
    """C98: las cuotas del estudio con las preguntas que lee su condición (la base, sin vuelta ni campo). El
    editor las usa para no dejar ocultar una pregunta que una cuota usa; no calcula el avance."""
    return db.todos(cur, """
        SELECT id, nombre, activa, momento,
               ARRAY(SELECT DISTINCT invoke.pregunta_de_variable(v) FROM unnest(invoke.condicion_variables(condicion)) v
                      ORDER BY 1) AS variables
        FROM invoke.cuota WHERE estudio_id = %s ORDER BY nombre, id""", (estudio_id,))


def _exigir_valida(cur, estudio_id: int, definicion: dict, prefijo: str) -> None:
    """El documento cumple el esquema y las reglas, y no oculta nada que se use (C98, R98.4 y R98.5).

    Lo que usa una oculta dentro del cuestionario lo dice validar_definicion; las cuotas viven en el estudio y
    se miran acá, al guardar y otra vez al publicar (pueden cambiar en el medio). El 422 trae la lista en
    `detalle.ocultas` para que el editor la muestre."""
    errores = validar_definicion(definicion)
    if not errores:
        usos = [u for u in ocultas_referenciadas(definicion, cuotas_variables(cur, estudio_id)) if u["fuente"] == "cuota"]
        errores = texto_ocultas(usos)
    if errores:
        ocultas = any(OCULTA_USADA in e for e in errores)
        raise ErrorHttp(422, prefijo + "; ".join(errores[:10]),
                        {"ocultas": ocultas_referenciadas(definicion, cuotas_variables(cur, estudio_id))} if ocultas else None)


def _es_entero(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _es_numero(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _problema_cuadro(c) -> str | None:
    """Lo que está mal en la forma de un cuadro de la guía simulada (C88), o None.

    Solo la forma y el tamaño: que las filas sumen N y que las categorías sigan activas lo reconcilia
    el editor contra el catálogo al abrir la simulación (guia-simulada.js, cuadroDesdeGuardado)."""
    if not isinstance(c, dict) or set(c) != {"n", "propiedades"}:
        return "tiene que ser {n, propiedades}"
    if not _es_entero(c["n"]) or not MIN_ENTREVISTAS <= c["n"] <= MAX_ENTREVISTAS:
        return f"las entrevistas van de {MIN_ENTREVISTAS} a {MAX_ENTREVISTAS}"
    props = c["propiedades"]
    if not isinstance(props, dict) or len(props) > MAX_PROPIEDADES_CUADRO:
        return f"las propiedades son un objeto de hasta {MAX_PROPIEDADES_CUADRO}"
    for clave, p in props.items():
        if not isinstance(p, dict) or set(p) != {"tipo", "filas"} or p["tipo"] not in TIPOS_CUADRO:
            return f"«{clave}» tiene que ser {{tipo, filas}} con tipo {', '.join(TIPOS_CUADRO)}"
        if not isinstance(p["filas"], list) or len(p["filas"]) > MAX_FILAS_CUADRO:
            return f"las filas de «{clave}» son una lista de hasta {MAX_FILAS_CUADRO}"
        for f in p["filas"]:
            if not isinstance(f, dict) or not set(f) <= CLAVES_FILA or "n" not in f:
                return f"cada fila de «{clave}» lleva n y solo {', '.join(sorted(CLAVES_FILA))}"
            if not _es_entero(f["n"]) or f["n"] < 0:
                return f"en «{clave}» las cantidades son enteros desde 0"
            if any(k in f and not isinstance(f[k], str) for k in ("valor", "texto")) \
                    or any(k in f and not _es_numero(f[k]) for k in ("desde", "hasta")) \
                    or ("sin_valor" in f and not isinstance(f["sin_valor"], bool)):
                return f"en «{clave}» hay una fila con un valor de otro tipo"
    if len(json.dumps(c, ensure_ascii=False).encode()) > MAX_BYTES_CUADRO:
        return f"pesa más de {MAX_BYTES_CUADRO // 1024} KB"
    return None


def guardar(cur, estudio_id: int, definicion: dict, autor: str, revision: int | None = None,
            cuadro_guia=SIN_CAMBIO) -> dict:
    """Guarda como borrador: reemplaza el último borrador o abre una versión nueva.

    Un documento que no cumple el esquema no se guarda: el motor no lo puede ejecutar.
    Una referencia rota sí (C13): el borrador se guarda y la respuesta lista dónde está.

    C46: `revision` es la del borrador que el editor tenía abierto. Si otro lo guardó en el medio, no
    coincide y se rechaza con 409, quién y cuándo, para no pisar su trabajo. Sin revisión (un script,
    una importación) no se controla.

    C88: `cuadro_guia` es el último cuadro de la guía simulada, que viaja en el mismo guardado (R88.3) y
    queda en su propia columna, fuera de la definición. Un dict lo reemplaza y None lo borra (R88.2).
    Sin pasarlo (SIN_CAMBIO) el borrador conserva el suyo, y una versión nueva hereda el de la última.
    """
    _exigir_valida(cur, estudio_id, definicion, "cuestionario inválido: ")
    if cuadro_guia is not SIN_CAMBIO and cuadro_guia is not None:
        problema = _problema_cuadro(cuadro_guia)
        if problema:
            raise ErrorHttp(422, f"cuadro de la guía simulada inválido: {problema}")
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
    cuadro = None if cuadro_guia is SIN_CAMBIO or cuadro_guia is None else db.Jsonb(cuadro_guia)
    if borrador:
        c = db.uno(cur, f"""UPDATE invoke.cuestionario SET definicion = %s, creado_por = %s, revision = revision + 1, guardado_en = now()
                            {'' if cuadro_guia is SIN_CAMBIO else ', cuadro_guia = %s'}
                            WHERE id = %s RETURNING *""",
                   (db.Jsonb(definicion), autor, *(() if cuadro_guia is SIN_CAMBIO else (cuadro,)), borrador["id"]))
    elif cuadro_guia is SIN_CAMBIO:
        # La versión nueva hereda el cuadro de la última del estudio (la publicada lo congeló).
        c = db.uno(cur, """
            INSERT INTO invoke.cuestionario (estudio_id, version, definicion, creado_por, cuadro_guia)
            SELECT %s, COALESCE(max(version), 0) + 1, %s, %s,
                   (SELECT cuadro_guia FROM invoke.cuestionario WHERE estudio_id = %s ORDER BY version DESC LIMIT 1)
            FROM invoke.cuestionario WHERE estudio_id = %s
            RETURNING *""", (estudio_id, db.Jsonb(definicion), autor, estudio_id, estudio_id))
    else:
        c = db.uno(cur, """
            INSERT INTO invoke.cuestionario (estudio_id, version, definicion, creado_por, cuadro_guia)
            VALUES (%s, COALESCE((SELECT max(version) FROM invoke.cuestionario WHERE estudio_id = %s), 0) + 1, %s, %s, %s)
            RETURNING *""", (estudio_id, estudio_id, db.Jsonb(definicion), autor, cuadro))
    return {**c, "referencias": referencias(cur, definicion), "avisos": avisos(cur, estudio_id, definicion)}


def publicar(cur, cuestionario_id: int) -> dict:
    c = obtener(cur, cuestionario_id)
    if c["publicado_en"] is not None:
        raise ErrorHttp(409, "esa versión ya está publicada")
    _exigir_valida(cur, c["estudio_id"], c["definicion"], "no se publica un cuestionario inválido: ")
    rotas = referencias(cur, c["definicion"])
    if rotas:
        n = len(rotas)
        raise ErrorHttp(422, f"no se publica con {n} referencia{'s' if n > 1 else ''} rota{'s' if n > 1 else ''}: "
                        + "; ".join(describir(r) for r in rotas[:5]) + (" …" if n > 5 else ""), {"referencias": rotas})
    return db.uno(cur, "UPDATE invoke.cuestionario SET publicado_en = now() WHERE id = %s RETURNING *", (cuestionario_id,))
