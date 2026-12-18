"""Tipos de número y números que nunca se discan (C17).

Los tipos (`invoke.tipo_numero`) dicen qué número se puede discar, si se carga en la guía, si
lo disca el pacer y con qué plantilla sale hacia Asterisk. La lista de números que nunca se
discan (`invoke.numero_prohibido`) la hace cumplir la base en toda originación. Las reglas
(patrones que no se solapan, ejemplo que cumple su patrón, plantilla válida, autor de cada
cambio y su historial) son de la migración 0021; acá solo se arman las consultas.
"""
from __future__ import annotations

import uuid

from .. import db
from ..enrutador import ErrorHttp, Usuario
from . import muestra

CAMPOS_TIPO = ("nombre", "patron", "ejemplo", "carga_en_guia", "pacer", "plantilla", "orden",
               "predeterminado", "internacional")


def _autor(cur, u: Usuario) -> None:
    # La base no acepta un cambio de catálogo sin autor (invoke.autor_catalogo).
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (u.uid,))


def listar(cur) -> dict:
    tipos = db.todos(cur, """
        SELECT t.*, invoke.normalizar_telefono(t.ejemplo) AS ejemplo_normalizado,
               invoke.patron_descripcion(t.patron) AS descripcion,
               replace(t.plantilla, '{numero}', invoke.normalizar_telefono(t.ejemplo)) AS cadena_ejemplo,
               COALESCE(u.nombre, t.modificado_por) AS modificado_por_nombre
        FROM invoke.tipo_numero t LEFT JOIN invoke.usuario u ON u.uid = t.modificado_por
        ORDER BY t.orden, t.clave""")
    for t in tipos:
        # La misma descripción que ve quien carga la guía (R17.7).
        t["en_palabras"] = muestra.tipo_en_palabras({**t, **t["descripcion"]}, con_ejemplo=False)
    prohibidos = db.todos(cur, """
        SELECT n.*, COALESCE(u.nombre, n.creado_por) AS creado_por_nombre
        FROM invoke.numero_prohibido n LEFT JOIN invoke.usuario u ON u.uid = n.creado_por
        ORDER BY n.numero_normalizado""")
    return {"tipos": tipos, "prohibidos": prohibidos, "historial": historial(cur)}


def historial(cur, limite: int = 100) -> list[dict]:
    return db.todos(cur, """
        SELECT h.*, COALESCE(u.nombre, h.autor) AS autor_nombre
        FROM invoke.telefonia_cambio h LEFT JOIN invoke.usuario u ON u.uid = h.autor
        ORDER BY h.id DESC LIMIT %s""", (limite,))


def _campos(d: dict, *, todos: bool) -> dict:
    v = {k: d[k] for k in CAMPOS_TIPO if k in d}
    for k in ("nombre", "patron", "ejemplo", "plantilla"):
        if k in v:
            v[k] = str(v[k] or "").strip()
    if todos:
        faltan = [k for k in ("nombre", "patron", "ejemplo", "plantilla") if not v.get(k)]
        if faltan:
            raise ErrorHttp(400, f"faltan: {', '.join(faltan)}")
    return v


def crear_tipo(cur, u: Usuario, d: dict) -> dict:
    clave = str(d.get("clave") or "").strip()
    if not clave:
        raise ErrorHttp(400, "falta la clave")
    v = _campos(d, todos=True)
    v.setdefault("carga_en_guia", False)
    # El pacer no disca un tipo nuevo hasta que alguien lo decida (P2: qué hace el detector de
    # contestador frente a un menú de opciones).
    v.setdefault("pacer", False)
    # C64: un tipo nacional nuevo lo disca todo estudio nuevo, como antes de C64; uno internacional,
    # ninguno hasta que un administrador lo habilite (R64.1).
    v.setdefault("internacional", False)
    v.setdefault("predeterminado", not v["internacional"])
    v.setdefault("orden", (db.uno(cur, "SELECT COALESCE(max(orden), 0) + 1 AS o FROM invoke.tipo_numero") or {})["o"])
    _autor(cur, u)
    cols = ["clave", *v.keys()]
    return db.uno(cur, f"""INSERT INTO invoke.tipo_numero ({', '.join(cols)}, modificado_por)
                           VALUES ({', '.join(['%s'] * len(cols))}, %s) RETURNING *""",
                  (clave, *v.values(), u.uid))


def actualizar_tipo(cur, u: Usuario, clave: str, d: dict) -> dict:
    v = _campos(d, todos=False)
    if not v:
        raise ErrorHttp(400, "nada para cambiar")
    _autor(cur, u)
    r = db.uno(cur, f"""UPDATE invoke.tipo_numero SET {', '.join(f'{k} = %s' for k in v)}
                        WHERE clave = %s RETURNING *""", (*v.values(), clave))
    if not r:
        raise ErrorHttp(404, "tipo inexistente")
    return r


def borrar_tipo(cur, u: Usuario, clave: str) -> None:
    usados = db.uno(cur, """SELECT count(*) AS n FROM invoke.telefono t JOIN invoke.tipo_numero tn ON tn.clave = %s
                            WHERE t.numero_normalizado ~ tn.patron""", (clave,))["n"]
    if usados:
        # Esos teléfonos quedarían sin tipo: no se discan y la restricción de la tabla los rechazaría
        # si se vuelven a escribir. Mejor sacarle los permisos que borrarlo.
        raise ErrorHttp(409, f"hay {usados} teléfono(s) cargados de este tipo: no se puede borrar")
    _autor(cur, u)
    cur.execute("DELETE FROM invoke.tipo_numero WHERE clave = %s", (clave,))
    if cur.rowcount == 0:
        raise ErrorHttp(404, "tipo inexistente")


def agregar_prohibido(cur, u: Usuario, d: dict) -> dict:
    numero = str(d.get("numero") or "").strip()
    motivo = str(d.get("motivo") or "").strip()
    if not motivo:
        raise ErrorHttp(400, "contá por qué no se disca (por ejemplo, «Emergencias»)")
    norm = db.uno(cur, "SELECT invoke.normalizar_telefono(%s) AS n", (numero,))["n"]
    if not norm:
        raise ErrorHttp(400, f"«{numero}» no tiene dígitos")
    _autor(cur, u)
    r = db.uno(cur, """INSERT INTO invoke.numero_prohibido (numero_normalizado, motivo, creado_por)
                       VALUES (%s, %s, %s) ON CONFLICT DO NOTHING RETURNING *""", (norm, motivo, u.uid))
    if not r:
        raise ErrorHttp(409, f"{norm} ya está en la lista")
    return r


def quitar_prohibido(cur, u: Usuario, numero: str) -> None:
    _autor(cur, u)
    cur.execute("DELETE FROM invoke.numero_prohibido WHERE numero_normalizado = %s", (numero,))
    if cur.rowcount == 0:
        raise ErrorHttp(404, "ese número no está en la lista")


# ───────────────────────────── qué tipos disca cada estudio (C64) ─────────────────────────────

# R64.6 y la advertencia de costo: no se inventa una cifra, se manda a mirar la tarifa del destino.
AVISO_INTERNACIONAL = ("Las llamadas internacionales se cobran según el destino, y algunos superan el dólar por "
                       "minuto. Antes de habilitarlo, mirá la tarifa de ese destino en la página de precios del "
                       "proveedor de telefonía.")


def tipos_de_estudio(cur, estudio_id: int) -> dict:
    """Cada tipo del catálogo con si el estudio lo disca, y el historial de los cambios del permiso."""
    if not db.uno(cur, "SELECT 1 FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    tipos = db.todos(cur, """
        SELECT t.clave, t.nombre, t.ejemplo, t.carga_en_guia, t.pacer, t.internacional, t.predeterminado,
               invoke.patron_descripcion(t.patron) AS descripcion,
               et.tipo IS NOT NULL AS habilitado, et.habilitado_en,
               COALESCE(u.nombre, et.habilitado_por) AS habilitado_por
        FROM invoke.tipo_numero t
        LEFT JOIN invoke.estudio_tipo_numero et ON et.tipo = t.clave AND et.estudio_id = %s
        LEFT JOIN invoke.usuario u ON u.uid = et.habilitado_por
        ORDER BY t.orden, t.clave""", (estudio_id,))
    for t in tipos:
        t["en_palabras"] = muestra.tipo_en_palabras({**t, **t.pop("descripcion")}, con_ejemplo=False)
    return {"tipos": tipos, "historial": historial_de_estudio(cur, estudio_id), "aviso_internacional": AVISO_INTERNACIONAL}


def historial_de_estudio(cur, estudio_id: int, limite: int = 100) -> list[dict]:
    return db.todos(cur, """
        SELECT h.id, h.tipo, t.nombre AS tipo_nombre, h.accion, h.en, h.autor, COALESCE(u.nombre, h.autor) AS autor_nombre
        FROM invoke.estudio_tipo_numero_cambio h
        LEFT JOIN invoke.tipo_numero t ON t.clave = h.tipo
        LEFT JOIN invoke.usuario u ON u.uid = h.autor
        WHERE h.estudio_id = %s ORDER BY h.id DESC LIMIT %s""", (estudio_id, limite))


def fijar_tipos_de_estudio(cur, u: Usuario, estudio_id: int, claves: list[str]) -> dict:
    """R64.1 y R64.6: el estudio disca exactamente estos tipos. Solo se escribe lo que cambia: cada
    alta o baja queda en el historial con quién la hizo (lo escribe la base)."""
    if not isinstance(claves, list) or not all(isinstance(c, str) for c in claves):
        raise ErrorHttp(400, "tipos: una lista de claves de tipo de número")
    if not db.uno(cur, "SELECT 1 FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    catalogo = {r["clave"] for r in db.todos(cur, "SELECT clave FROM invoke.tipo_numero")}
    desconocidos = sorted(set(claves) - catalogo)
    if desconocidos:
        raise ErrorHttp(400, f"tipos inexistentes: {', '.join(desconocidos)}")
    if not claves:
        raise ErrorHttp(400, "el estudio tiene que poder discar al menos un tipo de número")
    actuales = {r["tipo"] for r in db.todos(cur, "SELECT tipo FROM invoke.estudio_tipo_numero WHERE estudio_id = %s",
                                            (estudio_id,))}
    _autor(cur, u)
    for c in sorted(actuales - set(claves)):
        cur.execute("DELETE FROM invoke.estudio_tipo_numero WHERE estudio_id = %s AND tipo = %s", (estudio_id, c))
    for c in sorted(set(claves) - actuales):
        cur.execute("INSERT INTO invoke.estudio_tipo_numero (estudio_id, tipo, habilitado_por) VALUES (%s, %s, %s)",
                    (estudio_id, c, u.uid))
    return tipos_de_estudio(cur, estudio_id)


# ───────────────────────────── prueba de discado (R17.6) ─────────────────────────────

def probar(cur, u: Usuario, d: dict) -> dict:
    """Encola una llamada de prueba desde el PBX hacia un número, con la plantilla de su tipo o
    con la que se está por guardar. No es una llamada de un caso ni un intento: queda como
    prueba_discado y su fin, con la causa, como prueba_discado_resultado."""
    numero = str(d.get("numero") or "").strip()
    norm = db.uno(cur, "SELECT invoke.normalizar_telefono(%s) AS n", (numero,))["n"]
    if not norm:
        raise ErrorHttp(400, f"«{numero}» no tiene dígitos")
    prueba = str(uuid.uuid4())
    datos = {"numero_normalizado": norm, "prueba": prueba, "timeout": 30}
    if (d.get("plantilla") or "").strip():
        datos["plantilla"] = d["plantilla"].strip()
    # La cadena (y que el número no esté prohibido) lo decide el disparador del comando.
    cmd = db.uno(cur, """INSERT INTO invoke.comando_telefonia (tipo, datos, autor) VALUES ('probar', %s, %s)
                         RETURNING id, datos""", (db.Jsonb(datos), u.uid))
    db.evento(cur, "prueba_discado", autor=u.uid,
              datos={"prueba": prueba, "numero": numero, "numero_normalizado": norm,
                     "tipo_numero": cmd["datos"].get("tipo_numero"), "cadena": cmd["datos"]["cadena"],
                     "comando_id": cmd["id"]})
    return {"prueba": prueba, "cadena": cmd["datos"]["cadena"], "tipo_numero": cmd["datos"].get("tipo_numero")}


def resultado_prueba(cur, prueba: str) -> dict:
    """En qué quedó: encolada, originada, error al originar (lo que respondió ARI) o terminada
    (atendió o no, y la causa)."""
    try:
        uuid.UUID(prueba)
    except ValueError:
        raise ErrorHttp(404, "prueba inexistente") from None
    cmd = db.uno(cur, """SELECT estado, resultado, datos FROM invoke.comando_telefonia
                         WHERE tipo = 'probar' AND datos ->> 'prueba' = %s""", (prueba,))
    if not cmd:
        raise ErrorHttp(404, "prueba inexistente")
    fin = db.uno(cur, """SELECT datos, ocurrido_en FROM invoke.evento
                         WHERE tipo = 'prueba_discado_resultado' AND datos ->> 'prueba' = %s""", (prueba,))
    r = {"prueba": prueba, "cadena": cmd["datos"].get("cadena"), "comando": cmd["estado"],
         "detalle": cmd["resultado"]}
    if fin:
        r.update(terminada=True, atendio=fin["datos"].get("atendio"), causa=fin["datos"].get("causa"),
                 causa_texto=fin["datos"].get("causa_texto"), en=fin["ocurrido_en"])
    else:
        r["terminada"] = cmd["estado"] == "error"
    return r
