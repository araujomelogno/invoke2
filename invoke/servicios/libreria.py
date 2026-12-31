"""C41: la librería de preguntas, pantallas y bloques, y los comentarios del borrador (C45, R45.2).

Lo que se inserta desde la librería se copia (lo hace el editor, con `traer` de editor_modelo.js):
cambiar un elemento de la librería no cambia ningún cuestionario que ya lo usó. Una sola librería
para toda la empresa (P-C41, por defecto).
"""
from __future__ import annotations

from .. import db
from ..enrutador import ErrorHttp

TIPOS = ("pregunta", "pantalla", "bloque", "opciones")
# C73, R73.3 y R73.4: de una opción viaja lo que es de la lista (código, texto y marcas); lo que nombra
# al cuestionario de origen (su condición, un salto, el padre de una cascada) no tiene sentido en otro.
CAMPOS_OPCION = ("codigo", "texto", "otro", "exclusiva", "fija")
NO_VIAJAN = ("mostrar_si", "ir_a", "padre")


def listar(cur, buscar: str | None = None, tipo: str | None = None, etiqueta: str | None = None) -> list[dict]:
    """Los elementos activos, con buscador por nombre, descripción o etiqueta, sin distinguir tildes."""
    filtros, params = ["l.activo"], []
    if tipo:
        filtros.append("l.tipo = %s")
        params.append(tipo)
    if etiqueta:
        filtros.append("%s = ANY (l.etiquetas)")
        params.append(etiqueta)
    if buscar and buscar.strip():
        filtros.append("""translate(lower(l.nombre || ' ' || coalesce(l.descripcion, '') || ' ' || array_to_string(l.etiquetas, ' ')),
                                    'áéíóúüñ', 'aeiouun') LIKE '%%' || translate(lower(%s), 'áéíóúüñ', 'aeiouun') || '%%'""")
        params.append(buscar.strip())
    return db.todos(cur, f"""SELECT l.id, l.nombre, l.descripcion, l.tipo, l.definicion, l.etiquetas, l.autor, l.creado_en,
                                    coalesce(u.nombre, l.autor) AS autor_nombre
                             FROM invoke.libreria_elemento l LEFT JOIN invoke.usuario u ON u.uid = l.autor
                             WHERE {' AND '.join(filtros)} ORDER BY l.autor = 'sistema' DESC, lower(l.nombre)""", params)


def _validar(datos: dict) -> tuple[str, str | None, str, dict, list[str]]:
    nombre = str(datos.get("nombre") or "").strip()
    if not nombre:
        raise ErrorHttp(400, "falta el nombre")
    tipo = datos.get("tipo")
    if tipo not in TIPOS:
        raise ErrorHttp(400, "el tipo es pregunta, pantalla, bloque u opciones")
    definicion = datos.get("definicion")
    if not isinstance(definicion, dict) or not definicion.get("id"):
        raise ErrorHttp(400, "falta la definición del elemento")
    if tipo == "opciones":
        definicion, _ = limpiar_opciones(definicion)
    hijos = {"pantalla": "preguntas", "bloque": "pantallas", "opciones": "opciones"}.get(tipo)
    if hijos and not isinstance(definicion.get(hijos), list):
        raise ErrorHttp(400, f"una {tipo} lleva {hijos}")
    if tipo == "pregunta" and not definicion.get("tipo"):
        raise ErrorHttp(400, "una pregunta lleva su tipo")
    etiquetas = sorted({str(e).strip().lower() for e in datos.get("etiquetas") or [] if str(e).strip()})
    descripcion = str(datos.get("descripcion") or "").strip() or None
    return nombre, descripcion, tipo, definicion, etiquetas


def limpiar_opciones(definicion: dict) -> tuple[dict, int]:
    """C73: una lista de opciones para la librería. Devuelve la definición limpia y cuántas opciones
    perdieron una condición, un salto o un padre (el editor lo avisa, R73.4)."""
    opciones = definicion.get("opciones")
    if not isinstance(opciones, list) or not opciones:
        raise ErrorHttp(400, "una lista de opciones lleva al menos una opción")
    limpias, descartadas, codigos = [], 0, set()
    for o in opciones:
        if not isinstance(o, dict) or str(o.get("codigo", "")).strip() == "" or not str(o.get("texto", "")).strip():
            raise ErrorHttp(400, "cada opción lleva código y texto")
        if str(o["codigo"]) in codigos:
            raise ErrorHttp(400, f"el código {o['codigo']} está dos veces en la lista")
        codigos.add(str(o["codigo"]))
        descartadas += any(k in o for k in NO_VIAJAN)
        limpias.append({k: o[k] for k in CAMPOS_OPCION if k in o and (k in ("codigo", "texto") or o[k])})
    # El id es el de la pregunta de la que salió (como en las demás piezas de la librería); no se usa al insertar.
    return {"id": str(definicion.get("id") or "OPCIONES"), "opciones": limpias}, descartadas


def guardar(cur, datos: dict, autor: str) -> dict:
    nombre, descripcion, tipo, definicion, etiquetas = _validar(datos)
    descartadas = limpiar_opciones(datos["definicion"])[1] if tipo == "opciones" else 0
    e = db.uno(cur, """INSERT INTO invoke.libreria_elemento (nombre, descripcion, tipo, definicion, etiquetas, autor)
                       VALUES (%s, %s, %s, %s, %s, %s) RETURNING *""",
               (nombre, descripcion, tipo, db.Jsonb(definicion), etiquetas, autor))
    if descartadas:
        e["aviso"] = (f"{descartadas} {'opción tenía' if descartadas == 1 else 'opciones tenían'} condición, salto o padre: "
                      "no se guardó, porque nombra preguntas de este cuestionario.")
    return e


def editar(cur, elemento_id: int, datos: dict) -> dict:
    """Cambia el elemento de la librería. Lo que ya se insertó en un cuestionario no cambia: es una copia."""
    actual = db.uno(cur, "SELECT * FROM invoke.libreria_elemento WHERE id = %s AND activo", (elemento_id,))
    if not actual:
        raise ErrorHttp(404, "ese elemento no está en la librería")
    if "activo" in datos and datos["activo"] is False:
        return db.uno(cur, "UPDATE invoke.libreria_elemento SET activo = false WHERE id = %s RETURNING *", (elemento_id,))
    nombre, descripcion, tipo, definicion, etiquetas = _validar({**actual, **datos})
    return db.uno(cur, """UPDATE invoke.libreria_elemento SET nombre = %s, descripcion = %s, tipo = %s, definicion = %s, etiquetas = %s
                          WHERE id = %s RETURNING *""", (nombre, descripcion, tipo, db.Jsonb(definicion), etiquetas, elemento_id))


# ───────────────────────────── comentarios (R45.2) ─────────────────────────────

def comentarios(cur, cuestionario_id: int) -> list[dict]:
    """Los comentarios del estudio de esa versión. Los de un borrador siguen visibles en la versión que
    se publicó a partir de él (el editor los muestra en solo lectura)."""
    c = db.uno(cur, "SELECT base_id FROM invoke.cuestionario WHERE id = %s", (cuestionario_id,))
    if not c:
        raise ErrorHttp(404, "cuestionario inexistente")
    # C106: los comentarios son del cuestionario (base_id), lo use el estudio que lo use.
    # C89: un comentario del link trae su nombre como autor (R89.3), sin cruzarlo con los usuarios, y
    # cada comentario trae la revisión del borrador sobre la que se hizo (R89.4).
    return db.todos(cur, """SELECT k.id, k.cuestionario_id, q.version, k.revision, k.link_prueba_id, k.elemento, k.texto, k.creado_en,
                                   k.resuelto, k.resuelto_en,
                                   CASE WHEN k.link_prueba_id IS NOT NULL THEN k.autor ELSE coalesce(a.nombre, k.autor) END AS autor,
                                   coalesce(r.nombre, k.resuelto_por) AS resuelto_por
                            FROM invoke.comentario_cuestionario k
                            LEFT JOIN invoke.cuestionario q ON q.id = k.cuestionario_id
                            LEFT JOIN invoke.usuario a ON a.uid = k.autor
                            LEFT JOIN invoke.usuario r ON r.uid = k.resuelto_por
                            WHERE k.base_id = %s AND (k.cuestionario_id IS NULL OR q.version <= (SELECT version FROM invoke.cuestionario WHERE id = %s))
                            ORDER BY k.resuelto, k.creado_en""", (c["base_id"], cuestionario_id))


def comentar(cur, cuestionario_id: int, datos: dict, autor: str) -> dict:
    c = db.uno(cur, "SELECT estudio_id, base_id, publicado_en FROM invoke.cuestionario WHERE id = %s", (cuestionario_id,))
    if not c:
        raise ErrorHttp(404, "cuestionario inexistente")
    if c["publicado_en"] is not None:
        raise ErrorHttp(409, "los comentarios se dejan en el borrador; en una versión publicada se leen")
    elemento = str(datos.get("elemento") or "").strip()
    texto = str(datos.get("texto") or "").strip()
    if not elemento or not texto:
        raise ErrorHttp(400, "falta el elemento o el texto del comentario")
    return db.uno(cur, """INSERT INTO invoke.comentario_cuestionario (estudio_id, base_id, cuestionario_id, elemento, autor, texto)
                          VALUES (%s, %s, %s, %s, %s, %s) RETURNING *""",
                  (c["estudio_id"], c["base_id"], cuestionario_id, elemento, autor, texto))


def resolver(cur, comentario_id: int, quien: str, resuelto: bool = True) -> dict:
    k = db.uno(cur, """UPDATE invoke.comentario_cuestionario
                       SET resuelto = %s, resuelto_por = CASE WHEN %s THEN %s END, resuelto_en = CASE WHEN %s THEN now() END
                       WHERE id = %s RETURNING *""", (resuelto, resuelto, quien, resuelto, comentario_id))
    if not k:
        raise ErrorHttp(404, "comentario inexistente")
    return k
