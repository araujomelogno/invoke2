"""C80: la administración de disposiciones. Clonar la versión vigente, editar el borrador, publicar.

Una versión publicada no se edita (R80.8): la base lo rechaza. Los problemas que impiden publicar los
calcula la base (`invoke.problemas_diccionario`) y `invoke.publicar_diccionario` los vuelve a mirar;
acá solo se arma lo que la pantalla muestra y se limita qué campos se cambian. Los avisos (un símbolo
de cálculo que cambia, R80 «Lo que esta pantalla no resuelve») no impiden publicar.
"""
from __future__ import annotations

from typing import Any

from .. import db
from ..enrutador import ErrorHttp, Usuario

TABLAS = ("telefono", "encuesta")
# Lo que se puede cambiar de una disposición. El código, el estado, el efecto sobre el caso y el resto
# los interpreta el código: no se tocan desde una pantalla.
EDITABLES = {
    "telefono": {"etiqueta", "comportamiento", "simbolo", "incluida"},
    "encuesta": {"etiqueta", "comportamiento", "simbolo", "visible_encuestador", "incluida"},
}


def comportamientos(cur) -> list[dict]:
    """R80.3: la lista cerrada. La pantalla no ofrece crear comportamientos."""
    return db.todos(cur, "SELECT codigo, nombre FROM invoke.comportamiento ORDER BY codigo")


def obligatorias(cur) -> list[dict]:
    return db.todos(cur, "SELECT * FROM invoke.disposiciones_obligatorias()")


def versiones(cur) -> list[dict]:
    return db.todos(cur, """
        SELECT v.version, v.basada_en, v.publicada_en, coalesce(u.nombre, v.publicada_por) AS publicada_por, d.motivo,
               (SELECT count(*) FROM invoke.estudio e WHERE e.version_diccionario = v.version) AS estudios,
               (SELECT count(*) FROM invoke.disposicion_telefono t WHERE t.version_diccionario = v.version) AS telefono,
               (SELECT count(*) FROM invoke.disposicion_encuesta x WHERE x.version_diccionario = v.version) AS encuesta,
               v.version = invoke.ultima_version_diccionario() AS vigente
        FROM invoke.version_diccionario v
        JOIN invoke.version_documento d ON d.documento = 'diccionario' AND d.version = v.version
        LEFT JOIN invoke.usuario u ON u.uid = v.publicada_por
        ORDER BY v.version DESC""")


def version(cur, numero: int) -> dict:
    v = next((x for x in versiones(cur) if x["version"] == numero), None)
    if not v:
        raise ErrorHttp(404, f"la versión {numero} del diccionario no existe")
    v["telefono"] = db.todos(cur, "SELECT * FROM invoke.disposicion_telefono WHERE version_diccionario = %s ORDER BY codigo", (numero,))
    v["encuesta"] = db.todos(cur, "SELECT * FROM invoke.disposicion_encuesta WHERE version_diccionario = %s ORDER BY codigo", (numero,))
    return v


def resumen(cur) -> dict:
    """Lo que abre la pantalla: las versiones, la vigente entera, el borrador si hay, y las listas cerradas."""
    vs = versiones(cur)
    return {"versiones": vs, "vigente": version(cur, vs[0]["version"]) if vs else None, "borrador": borrador(cur),
            "comportamientos": comportamientos(cur), "obligatorias": obligatorias(cur)}


def _avisos(cur, b: dict) -> list[str]:
    """Lo que no impide publicar pero hay que saber: un símbolo que cambia mueve el mapeo AAPOR, que vive
    en el documento de fórmulas (se implementa literalmente y tiene su propia versión)."""
    base = {("telefono", r["codigo"]): r for r in db.todos(cur, "SELECT codigo, simbolo FROM invoke.disposicion_telefono WHERE version_diccionario = %s", (b["basada_en"],))}
    base |= {("encuesta", r["codigo"]): r for r in db.todos(cur, "SELECT codigo, simbolo FROM invoke.disposicion_encuesta WHERE version_diccionario = %s", (b["basada_en"],))}
    avisos = []
    for tabla in TABLAS:
        de = "de teléfono" if tabla == "telefono" else "de encuesta"
        for d in b[tabla]:
            antes = base.get((tabla, d["codigo"]))
            if antes and d.get("incluida", True) and (d.get("simbolo") or None) != (antes["simbolo"] or None):
                avisos.append(f"La disposición {de} {d['codigo']} «{d['etiqueta']}» cambia de símbolo de cálculo "
                              f"({antes['simbolo'] or 'ninguno'} → {d.get('simbolo') or 'ninguno'}): cambia el mapeo AAPOR. "
                              "Hay que actualizar también el documento de fórmulas y su versión.")
            if antes and not d.get("incluida", True) and antes["simbolo"]:
                avisos.append(f"La disposición {de} {d['codigo']} «{d['etiqueta']}» sale de la versión y tenía símbolo "
                              f"{antes['simbolo']}: los estudios nuevos ya no la usan en el cálculo.")
    return avisos


def borrador(cur) -> dict | None:
    b = db.uno(cur, """SELECT b.*, coalesce(c.nombre, b.creado_por) AS creado_por_nombre, coalesce(a.nombre, b.actualizado_por) AS actualizado_por_nombre
                       FROM invoke.diccionario_borrador b
                       LEFT JOIN invoke.usuario c ON c.uid = b.creado_por
                       LEFT JOIN invoke.usuario a ON a.uid = b.actualizado_por""")
    if not b:
        return None
    b["problemas"] = [r["problema"] for r in db.todos(cur, "SELECT problema FROM invoke.problemas_diccionario(%s)", (b["id"],))]
    b["avisos"] = _avisos(cur, b)
    return b


def clonar(cur, u: Usuario, numero: int | None = None) -> dict:
    db.uno(cur, "SELECT (invoke.clonar_diccionario(%s, %s)).id", (u.uid, numero))
    return borrador(cur)


def editar(cur, u: Usuario, datos: dict[str, Any]) -> dict:
    """Cambia una disposición del borrador. Control optimista: la pantalla manda la revisión que leyó."""
    b = db.uno(cur, "SELECT * FROM invoke.diccionario_borrador FOR UPDATE")
    if not b:
        raise ErrorHttp(404, "no hay un borrador del diccionario: clonás la versión vigente para empezar uno")
    if datos.get("revision") is not None and int(datos["revision"]) != b["revision"]:
        raise ErrorHttp(409, "alguien cambió el borrador mientras lo mirabas: volvé a abrirlo")
    tabla = datos.get("tabla")
    if tabla not in TABLAS:
        raise ErrorHttp(400, "la tabla es telefono o encuesta")
    cambios = datos.get("cambios") or {}
    fuera = set(cambios) - EDITABLES[tabla]
    if fuera:
        raise ErrorHttp(400, f"eso no se cambia desde esta pantalla: {', '.join(sorted(fuera))}")
    filas = b[tabla]
    fila = next((x for x in filas if x["codigo"] == int(datos.get("codigo", -1))), None)
    if not fila:
        raise ErrorHttp(404, "esa disposición no está en el borrador")
    for k, v in cambios.items():
        if k == "comportamiento":
            v = int(v)
        elif k in ("incluida", "visible_encuestador"):
            v = bool(v)
        elif k == "simbolo":
            v = (str(v).strip().upper() or None) if v is not None else None
        elif k == "etiqueta":
            v = str(v).strip()
        fila[k] = v
    db.uno(cur, f"""UPDATE invoke.diccionario_borrador SET {tabla} = %s, revision = revision + 1,
                    actualizado_por = %s, actualizado_en = now() WHERE id = %s RETURNING id""", (db.Jsonb(filas), u.uid, b["id"]))
    return borrador(cur)


def descartar(cur) -> dict:
    if not db.uno(cur, "DELETE FROM invoke.diccionario_borrador RETURNING id"):
        raise ErrorHttp(404, "no hay un borrador del diccionario")
    return {"ok": True}


def publicar(cur, u: Usuario, motivo: str) -> dict:
    b = db.uno(cur, "SELECT id FROM invoke.diccionario_borrador")
    if not b:
        raise ErrorHttp(404, "no hay un borrador del diccionario")
    v = db.uno(cur, "SELECT invoke.publicar_diccionario(%s, %s, %s) AS v", (b["id"], u.uid, motivo or ""))["v"]
    return {"ok": True, "version": v}
