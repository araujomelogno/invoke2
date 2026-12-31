"""C59: el link de prueba del cuestionario.

Una foto del borrador que cualquiera con el link recorre, sin usuario de INVOKE. Las entrevistas se
guardan aparte (`invoke.link_prueba`, `invoke.entrevista_prueba`): no son casos, no escriben en
`invoke.evento` ni en `invoke.respuesta`, y ningún reporte, cuota ni exportación real las lee.

Del token solo se guarda el SHA-256. Las rutas públicas lo reciben en cada pedido; la base hace cumplir
el vencimiento, la revocación y el tope (`invoke.crear_entrevista_prueba` y el trigger de
`entrevista_prueba`, regla 3). Cada pantalla se valida con el motor Python, igual que en el puesto.
"""
from __future__ import annotations

import hashlib
import secrets
from typing import Any

import psycopg

from .. import db
from ..dominio.cuestionario import COMPLETA, Motor, claves_guia, describir, validar_definicion
from ..dominio.expresiones import ErrorExpresion
from ..enrutador import ErrorHttp
from . import cuestionarios, exportacion

DIAS, MAX_DIAS = 14, 90
TOPE, MAX_TOPE = 200, 1000
MAX_TEXTO_GUIA = 200
MAX_COMENTARIO = 2000

MOTIVOS = {
    "invalido": "El link no es válido.",
    "vencido": "El link venció.",
    "revocado": "El link fue revocado.",
    "tope": "El link ya llegó a su tope de entrevistas.",
}


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


# ─────────────────────────── la guía del link ───────────────────────────

def catalogo_de(cur, claves: list[str]) -> list[dict]:
    """Del catálogo, lo que la página necesita de cada propiedad que el cuestionario usa (sin ids)."""
    if not claves:
        return []
    props = db.todos(cur, """SELECT p.id, p.clave, p.etiqueta, p.tipo FROM invoke.propiedad_guia p
                             WHERE p.clave = ANY (%s) AND p.activa""", (claves,))
    cats = db.todos(cur, """SELECT propiedad_id, clave, etiqueta FROM invoke.propiedad_categoria
                            WHERE propiedad_id = ANY (%s) AND activa ORDER BY orden, etiqueta, id""", ([p["id"] for p in props],))
    por = {p["clave"]: p for p in props}
    out = []
    for clave in claves:
        p = por.get(clave)
        if not p:
            continue
        out.append({"clave": clave, "etiqueta": p["etiqueta"], "tipo": p["tipo"],
                    "categorias": [{"clave": c["clave"], "etiqueta": c["etiqueta"]} for c in cats if c["propiedad_id"] == p["id"]]})
    return out


def leer_guia(valores: Any, catalogo: list[dict], permitidas: list[str]) -> tuple[dict, dict]:
    """Valida los valores de guía elegidos (clave → valor; vacío es «sin valor»).

    Devuelve (guía, textos): la guía es lo que ven las expresiones (la clave de la categoría, el número,
    el texto); los textos, lo que se muestra (la etiqueta de la categoría)."""
    if valores is None:
        valores = {}
    if not isinstance(valores, dict):
        raise ErrorHttp(400, "guia: un objeto clave → valor")
    por = {c["clave"]: c for c in catalogo}
    guia: dict[str, Any] = {}
    textos: dict[str, str] = {}
    for clave, v in valores.items():
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        if clave not in permitidas:
            raise ErrorHttp(400, f"la propiedad «{clave}» no se elige en este link")
        c = por.get(clave)
        tipo = c["tipo"] if c else "texto"
        if tipo == "categorica":
            cat = next((x for x in c["categorias"] if x["clave"] == str(v)), None)
            if not cat:
                raise ErrorHttp(400, f"«{v}» no es una categoría de {c['etiqueta']}")
            guia[clave], textos[clave] = cat["clave"], cat["etiqueta"]
        elif tipo == "numerica":
            try:
                n = float(v)
            except (TypeError, ValueError) as e:
                raise ErrorHttp(400, f"{c['etiqueta']} es un número") from e
            if n != n or n in (float("inf"), float("-inf")):
                raise ErrorHttp(400, f"{c['etiqueta']} es un número")
            guia[clave] = int(n) if n.is_integer() else n
            textos[clave] = str(guia[clave])
        else:
            s = str(v).strip()
            if len(s) > MAX_TEXTO_GUIA:
                raise ErrorHttp(400, f"el valor de «{clave}» es demasiado largo")
            guia[clave] = textos[clave] = s
    return guia, textos


# ─────────────────────────── la investigación: crear, listar, exportar ───────────────────────────

def _entero(datos: dict, campo: str, defecto: int, maximo: int) -> int:
    try:
        v = int(datos.get(campo) if datos.get(campo) not in (None, "") else defecto)
    except (TypeError, ValueError) as e:
        raise ErrorHttp(400, f"{campo}: un número entero") from e
    if not 1 <= v <= maximo:
        raise ErrorHttp(400, f"{campo}: entre 1 y {maximo}")
    return v


def _insertar(cur, u, base: dict, datos: dict, duplicado_de: int | None = None) -> dict:
    nombre = str(datos.get("nombre") or "").strip()
    if not nombre:
        raise ErrorHttp(400, "el link lleva un nombre (por ejemplo, «Cliente: revisión 1»)")
    if len(nombre) > 120:
        raise ErrorHttp(400, "el nombre tiene hasta 120 caracteres")
    dias = _entero(datos, "dias", DIAS, MAX_DIAS)
    tope = _entero(datos, "tope", TOPE, MAX_TOPE)
    claves = claves_guia(base["definicion"])
    catalogo = base.get("guia_catalogo") if duplicado_de else catalogo_de(cur, claves)
    fija, _ = leer_guia(datos.get("guia_fija"), catalogo, claves)
    token = secrets.token_urlsafe(32)
    link = db.uno(cur, """
        INSERT INTO invoke.link_prueba (estudio_id, cuestionario_id, version, nombre, token_hash, definicion, revision, borrador_en,
                                        guia_fija, guia_catalogo, vence_en, tope, creado_por, duplicado_de)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now() + make_interval(days => %s), %s, %s, %s) RETURNING id""",
        (base["estudio_id"], base["cuestionario_id"], base["version"], nombre, hash_token(token), db.Jsonb(base["definicion"]),
         base["revision"], base["borrador_en"], db.Jsonb(fija), db.Jsonb(catalogo), dias, tope, u.uid, duplicado_de))
    # El token se muestra una sola vez: va después del #, así no queda en los logs de Hosting.
    return {"link": obtener(cur, link["id"]), "token": token, "ruta": f"/prueba.html#{token}"}


def crear(cur, u, cuestionario_id: int, datos: dict) -> dict:
    """R59.1: un link con la foto del borrador tal como está guardado: definición, revisión y fecha.

    Un borrador que no se podría publicar (esquema o referencias de C13) no se comparte."""
    c = cuestionarios.obtener(cur, cuestionario_id)
    errores = validar_definicion(c["definicion"])
    if errores:
        raise ErrorHttp(422, "no se comparte un cuestionario que no se podría publicar: " + "; ".join(errores[:5]))
    rotas = cuestionarios.referencias(cur, c["definicion"])
    if rotas:
        raise ErrorHttp(422, "no se comparte con referencias rotas: " + "; ".join(describir(r) for r in rotas[:5]),
                        {"referencias": rotas})
    base = {"estudio_id": c["estudio_id"], "cuestionario_id": c["id"], "version": c["version"], "definicion": c["definicion"],
            "revision": c["revision"], "borrador_en": c["guardado_en"] or c["creado_en"]}
    return _insertar(cur, u, base, datos)


def duplicar(cur, u, link_id: int, datos: dict) -> dict:
    """R59.7: otro link con la misma foto y otra guía fijada."""
    l = db.uno(cur, "SELECT * FROM invoke.link_prueba WHERE id = %s", (link_id,))
    if not l:
        raise ErrorHttp(404, "link inexistente")
    base = {k: l[k] for k in ("estudio_id", "cuestionario_id", "version", "definicion", "revision", "borrador_en", "guia_catalogo")}
    return _insertar(cur, u, base, datos, duplicado_de=link_id)


_LISTA = """
    SELECT l.id, l.estudio_id, l.cuestionario_id, l.version, l.nombre, l.revision, l.borrador_en, l.guia_fija, l.vence_en, l.tope,
           l.creado_en, l.creado_por, COALESCE(uc.nombre, l.creado_por) AS creado_por_nombre, l.revocado_en,
           COALESCE(ur.nombre, l.revocado_por) AS revocado_por_nombre, l.duplicado_de,
           count(e.id)::int AS entrevistas,
           (count(e.id) FILTER (WHERE e.estado = 'en_curso'))::int AS en_curso,
           (count(e.id) FILTER (WHERE e.estado = 'completa'))::int AS completas,
           (count(e.id) FILTER (WHERE e.estado = 'abandonada'))::int AS abandonadas,
           CASE WHEN l.revocado_en IS NOT NULL THEN 'revocado' WHEN l.vence_en <= now() THEN 'vencido'
                WHEN count(e.id) >= l.tope THEN 'tope' ELSE 'activo' END AS estado
    FROM invoke.link_prueba l
    LEFT JOIN invoke.entrevista_prueba e ON e.link_id = l.id
    LEFT JOIN invoke.usuario uc ON uc.uid = l.creado_por
    LEFT JOIN invoke.usuario ur ON ur.uid = l.revocado_por
    WHERE {donde}
    GROUP BY l.id, uc.nombre, ur.nombre
    ORDER BY l.creado_en DESC, l.id DESC"""


def listar(cur, estudio_id: int) -> list[dict]:
    """R59.5: cada link con su estado, vencimiento y cuántas entrevistas tiene de cada estado. C106: los del cuestionario
    que usa el estudio (y los que se crearon desde el estudio, de cualquier cuestionario)."""
    donde = """(l.estudio_id = %s OR l.base_id = (SELECT ec.base_id FROM invoke.estudio_cuestionario_vigente ec
                                                 WHERE ec.estudio_id = %s))"""
    cur.execute(f"SELECT invoke.abandonar_entrevistas_prueba(l.id) FROM invoke.link_prueba l WHERE {donde}", (estudio_id, estudio_id))
    return db.todos(cur, _LISTA.format(donde=donde), (estudio_id, estudio_id))


def listar_cuestionario(cur, cuestionario_id: int) -> list[dict]:
    """C78, R78.1: los links de ese cuestionario (de cualquier revisión de su borrador), con estado y
    contadores. Nunca el token: de él solo se guarda el hash (R78.4)."""
    c = db.uno(cur, "SELECT estudio_id FROM invoke.cuestionario WHERE id = %s", (cuestionario_id,))
    if not c:
        raise ErrorHttp(404, "cuestionario inexistente")
    cur.execute("SELECT invoke.abandonar_entrevistas_prueba(id) FROM invoke.link_prueba WHERE cuestionario_id = %s", (cuestionario_id,))
    return db.todos(cur, _LISTA.format(donde="l.cuestionario_id = %s"), (cuestionario_id,))


def obtener(cur, link_id: int) -> dict:
    l = db.uno(cur, _LISTA.format(donde="l.id = %s"), (link_id,))
    if not l:
        raise ErrorHttp(404, "link inexistente")
    return l


def entrevistas(cur, link_id: int) -> dict:
    """R59.5: las entrevistas de un link, cada una con sus valores de guía y sus respuestas."""
    obtener(cur, link_id)
    cur.execute("SELECT invoke.abandonar_entrevistas_prueba(%s)", (link_id,))
    filas = db.todos(cur, """SELECT id, estado, fin, pantalla, rama, guia, respuestas, iniciada_en, actividad_en, terminada_en
                             FROM invoke.entrevista_prueba WHERE link_id = %s ORDER BY iniciada_en, id""", (link_id,))
    return {"link": obtener(cur, link_id), "entrevistas": filas}


def revocar(cur, u, link_id: int) -> dict:
    l = obtener(cur, link_id)
    if l["revocado_en"] is None:
        cur.execute("UPDATE invoke.link_prueba SET revocado_en = now(), revocado_por = %s WHERE id = %s", (u.uid, link_id))
    return obtener(cur, link_id)


def borrar_entrevistas(cur, link_id: int) -> dict:
    """R59.5: se pueden borrar porque no son hechos del estudio."""
    obtener(cur, link_id)
    cur.execute("DELETE FROM invoke.entrevista_prueba WHERE link_id = %s", (link_id,))
    return {"borradas": cur.rowcount}


def tabla(link: dict, filas_e: list[dict]) -> tuple[list[str], list[dict], dict]:
    """R59.5: las columnas de la exportación real de esa versión, más link, estado y guia.clave."""
    definicion = link["definicion"]
    variables, meta = exportacion._variables(definicion, [e["respuestas"] for e in filas_e])
    claves = sorted({k for e in filas_e for k in (e["guia"] or {})} | set(claves_guia(definicion)))
    meta["link"] = {"texto": "Link de prueba (C59)", "etiquetas": {}}
    meta["estado"] = {"texto": "Estado de la entrevista de prueba", "etiquetas": {}}
    for k in claves:
        meta[f"guia.{k}"] = {"texto": f"Propiedad de guía elegida «{k}» (C59)", "etiquetas": {}}
    filas = []
    for e in filas_e:
        fila: dict[str, Any] = {k: None for k in exportacion.COLUMNAS_FIJAS}
        fila.update({"caso_id": e["id"], "identificador": f"PRUEBA-{e['id']}", "origen": "prueba",
                     "grupo_calculo": "C" if e["fin"] == COMPLETA else None, "disposicion_encuesta": e["fin"],
                     "cuestionario": link.get("cuestionario"),   # C106, R106.4: el nombre del cuestionario
                     "version_cuestionario": link["version"], "ponderable": 0})
        fila.update(exportacion.valores(variables, meta, e["respuestas"], definicion, e["semilla"], guia=e["guia"]))
        fila.update({"link": link["nombre"], "estado": e["estado"]})
        fila.update({f"guia.{k}": (e["guia"] or {}).get(k) for k in claves})
        filas.append(fila)
    return exportacion.COLUMNAS_FIJAS + variables + ["link", "estado"] + [f"guia.{k}" for k in claves], filas, meta


def exportar(cur, link_id: int, formato: str) -> tuple[bytes, str, str]:
    if formato not in exportacion.TIPOS:
        raise ErrorHttp(400, "formato: csv, xlsx o sav")
    obtener(cur, link_id)
    cur.execute("SELECT invoke.abandonar_entrevistas_prueba(%s)", (link_id,))
    link = db.uno(cur, """SELECT l.*, COALESCE(e.codigo, b.nombre) AS codigo, b.nombre AS cuestionario
                          FROM invoke.link_prueba l LEFT JOIN invoke.estudio e ON e.id = l.estudio_id
                          LEFT JOIN invoke.cuestionario_base b ON b.id = l.base_id
                          WHERE l.id = %s""", (link_id,))
    filas_e = db.todos(cur, "SELECT * FROM invoke.entrevista_prueba WHERE link_id = %s ORDER BY iniciada_en, id", (link_id,))
    columnas, filas, meta = tabla(link, filas_e)
    contenido = {"csv": lambda: exportacion.a_csv(columnas, filas), "xlsx": lambda: exportacion.a_xlsx(columnas, filas, meta),
                 "sav": lambda: exportacion.a_sav(columnas, filas, meta)}[formato]()
    tipo, ext = exportacion.TIPOS[formato]
    return contenido, tipo, f"{link['codigo']}-v{link['version']}-PRUEBA-{link_id}.{ext}"


# ─────────────────────────── las rutas públicas ───────────────────────────

def _no_sirve(motivo: str) -> ErrorHttp:
    return ErrorHttp(410 if motivo != "invalido" else 404, MOTIVOS[motivo], {"motivo": motivo})


def _link(cur, token: Any, *, para_crear: bool = False) -> dict:
    """El link del token, o el motivo por el que no sirve. Nada del cuestionario sale antes de esto."""
    if not isinstance(token, str) or not 20 <= len(token) <= 100:
        raise _no_sirve("invalido")
    l = db.uno(cur, """SELECT l.*, invoke.problema_link_prueba(l) AS problema, COALESCE(e.nombre, b.nombre) AS estudio
                       FROM invoke.link_prueba l LEFT JOIN invoke.estudio e ON e.id = l.estudio_id
                       LEFT JOIN invoke.cuestionario_base b ON b.id = l.base_id
                       WHERE l.token_hash = %s""", (hash_token(token),))
    if not l:
        raise _no_sirve("invalido")
    if l["problema"]:
        raise _no_sirve(l["problema"])
    if para_crear:
        n = db.uno(cur, "SELECT count(*) AS n FROM invoke.entrevista_prueba WHERE link_id = %s", (l["id"],))["n"]
        if n >= l["tope"]:
            raise _no_sirve("tope")
    return l


def _cabecera(l: dict) -> dict:
    return {"estudio": l["estudio"], "borrador_en": l["borrador_en"], "revision": l["revision"], "version": l["version"],
            "nombre_cuestionario": l["definicion"].get("nombre")}


def abrir(cur, datos: dict) -> dict:
    """R59.3: valida el token y dice qué se elige antes de empezar (las propiedades que el link no fijó)."""
    l = _link(cur, datos.get("token"), para_crear=True)
    fijas = set(l["guia_fija"])
    elegir = [c for c in l["guia_catalogo"] if c["clave"] not in fijas]
    # Una propiedad que el cuestionario cita y el catálogo ya no tenía al crear el link se escribe como texto.
    sueltas = [k for k in claves_guia(l["definicion"]) if k not in fijas and all(c["clave"] != k for c in l["guia_catalogo"])]
    elegir += [{"clave": k, "etiqueta": k, "tipo": "texto", "categorias": []} for k in sueltas]
    return {**_cabecera(l), "elegir": elegir}


def _motor(l: dict, e: dict) -> Motor:
    _, textos = leer_guia(e["guia"], l["guia_catalogo"], list(e["guia"]))
    return Motor(l["definicion"], e["guia"], e["semilla"], textos)


def _estado(l: dict, e: dict) -> dict:
    _, textos = leer_guia(e["guia"], l["guia_catalogo"], list(e["guia"]))
    return {**_cabecera(l), "entrevista": str(e["clave"]), "definicion": l["definicion"], "guia": e["guia"], "textos": textos,
            "semilla": e["semilla"], "respuestas": e["respuestas"], "pantalla": e["pantalla"], "recorrido": e["recorrido"],
            "estado": e["estado"], "fin": e["fin"]}


def empezar(cur, datos: dict) -> dict:
    """R59.3: una entrevista nueva con la guía elegida (más la fijada) y una semilla nueva."""
    l = _link(cur, datos.get("token"), para_crear=True)
    claves = claves_guia(l["definicion"])
    fijas = set(l["guia_fija"])
    elegida, _ = leer_guia(datos.get("guia"), l["guia_catalogo"], [k for k in claves if k not in fijas])
    guia = {**elegida, **l["guia_fija"]}
    semilla = secrets.randbelow(2**31)
    textos = leer_guia(guia, l["guia_catalogo"], list(guia))[1]
    try:
        m = Motor(l["definicion"], guia, semilla, textos)
        primera = m.primera({})
    except ErrorExpresion as ex:
        raise ErrorHttp(422, f"el cuestionario tiene una expresión inválida: {ex}") from ex
    try:
        e = db.uno(cur, "SELECT * FROM invoke.crear_entrevista_prueba(%s, %s, %s, %s)",
                   (hash_token(datos["token"]), db.Jsonb(guia), semilla, m.rama))
    except psycopg.errors.RaiseException as ex:
        motivo = str(ex.diag.message_primary or "").removeprefix("link de prueba ").strip()
        raise _no_sirve(motivo if motivo in MOTIVOS else "invalido") from ex
    if primera.pantalla is None:
        e = db.uno(cur, """UPDATE invoke.entrevista_prueba SET estado = 'completa', fin = %s, terminada_en = now()
                           WHERE id = %s RETURNING *""", (primera.fin, e["id"]))
    else:
        e = db.uno(cur, "UPDATE invoke.entrevista_prueba SET pantalla = %s WHERE id = %s RETURNING *", (primera.pantalla, e["id"]))
    return _estado(l, e)


def _entrevista(cur, l: dict, clave: Any, *, bloquear: bool = False) -> dict:
    try:
        clave = str(clave)
        e = db.uno(cur, f"""SELECT * FROM invoke.entrevista_prueba WHERE clave = %s::uuid AND link_id = %s
                            {'FOR UPDATE' if bloquear else ''}""", (clave, l["id"]))
    except psycopg.errors.InvalidTextRepresentation:
        e = None
    if not e:
        raise ErrorHttp(404, "esa entrevista no es de este link")
    return e


def retomar(cur, datos: dict) -> dict:
    """R59.3: recargar la página en medio de una entrevista la retoma."""
    l = _link(cur, datos.get("token"))
    cur.execute("SELECT invoke.abandonar_entrevistas_prueba(%s)", (l["id"],))
    return _estado(l, _entrevista(cur, l, datos.get("entrevista")))


def pantalla(cur, datos: dict) -> dict:
    """R59.4: las respuestas de una pantalla, validadas con el motor Python como en el puesto.

    C101 (R101.1, R101.2): `respuestas` de la entrevista es el almacén: guarda todo, también lo de una rama
    abandonada, para que reaparezca si se vuelve a ella. Del cliente se toma solo lo de esta pantalla
    (Motor.de_pantalla); la validación, las fórmulas y el salto leen solo el recorrido actual (Motor.en_recorrido).
    """
    l = _link(cur, datos.get("token"))
    cur.execute("SELECT invoke.abandonar_entrevistas_prueba(%s)", (l["id"],))
    e = _entrevista(cur, l, datos.get("entrevista"), bloquear=True)
    if e["estado"] != "en_curso":
        raise ErrorHttp(409, "la entrevista ya terminó: empezá otra")
    pid = datos.get("pantalla")
    if pid != e["pantalla"]:
        raise ErrorHttp(409, "la entrevista está en otra pantalla: recargá la página")
    respuestas = datos.get("respuestas") or {}
    if not isinstance(respuestas, dict):
        raise ErrorHttp(400, "respuestas: un objeto variable → valor")
    try:
        m = _motor(l, e)
        almacen = {**e["respuestas"], **m.de_pantalla(pid, respuestas)}
        cuenta = m.calcular_formulas(pid, m.en_recorrido(pid, almacen))
        errores = m.validar_pantalla(pid, cuenta)
        if errores:
            raise ErrorHttp(422, "la pantalla tiene errores: " + "; ".join(f"{k}: {v}" for k, v in errores.items()), {"errores": errores})
        sig = m.siguiente(pid, cuenta)
        r = {**almacen, **m.de_pantalla(pid, cuenta)}
    except ErrorExpresion as ex:
        raise ErrorHttp(422, f"el cuestionario tiene una expresión inválida: {ex}") from ex
    recorrido = [*e["recorrido"], pid]
    if sig.pantalla is None:
        e = db.uno(cur, """UPDATE invoke.entrevista_prueba SET respuestas = %s, recorrido = %s, pantalla = NULL, fin = %s,
                                  estado = 'completa', actividad_en = now(), terminada_en = now()
                           WHERE id = %s RETURNING *""", (db.Jsonb(r), db.Jsonb(recorrido), sig.fin, e["id"]))
    else:
        e = db.uno(cur, """UPDATE invoke.entrevista_prueba SET respuestas = %s, recorrido = %s, pantalla = %s, actividad_en = now()
                           WHERE id = %s RETURNING *""", (db.Jsonb(r), db.Jsonb(recorrido), sig.pantalla, e["id"]))
    return _estado(l, e)


def atras(cur, datos: dict) -> dict:
    l = _link(cur, datos.get("token"))
    e = _entrevista(cur, l, datos.get("entrevista"), bloquear=True)
    if e["estado"] != "en_curso" or not e["recorrido"]:
        raise ErrorHttp(409, "no hay pantalla anterior")
    *resto, anterior = e["recorrido"]
    e = db.uno(cur, """UPDATE invoke.entrevista_prueba SET recorrido = %s, pantalla = %s, actividad_en = now()
                       WHERE id = %s RETURNING *""", (db.Jsonb(resto), anterior, e["id"]))
    return _estado(l, e)


# ─────────────────────────── C89: comentar desde el link ───────────────────────────

def _preguntas_de_pantalla(definicion: dict, pid: str) -> set[str]:
    """Los ids de las preguntas de una pantalla de la foto («S5[3]» es la vuelta 3 de S5)."""
    base = str(pid).split("[", 1)[0]
    for b in definicion.get("bloques", []):
        for p in b.get("pantallas", []):
            if p.get("id") == base:
                return {q["id"] for q in p.get("preguntas", []) if q.get("tipo") != "formula"}
    return set()


def comentar(cur, datos: dict) -> dict:
    """R89.1 a R89.5: quien prueba comenta una pregunta de la pantalla en la que está.

    El token se valida primero, con el mismo rechazo que las otras rutas del link. Solo se escribe una fila
    en invoke.comentario_cuestionario: ni la entrevista, ni su actividad, ni el link (una entrevista sin
    actividad por 24 horas se trata como terminada sin pasarla a abandonada). El autor, la revisión, el
    estudio y el tope de comentarios (20 por entrevista que el link permite) los pone la base (0040).
    """
    l = _link(cur, datos.get("token"))
    e = _entrevista(cur, l, datos.get("entrevista"))
    vieja = db.uno(cur, "SELECT %s::timestamptz < clock_timestamp() - interval '24 hours' AS v", (e["actividad_en"],))["v"]
    if e["estado"] != "en_curso" or vieja:
        raise ErrorHttp(409, "la entrevista ya terminó: empezá otra")
    texto = str(datos.get("texto") or "").strip()
    if not texto:
        raise ErrorHttp(400, "el comentario está vacío")
    if len(texto) > MAX_COMENTARIO:
        raise ErrorHttp(400, f"el comentario pasa de {MAX_COMENTARIO} caracteres")
    elemento = str(datos.get("elemento") or "").split("[", 1)[0].strip()
    if elemento not in _preguntas_de_pantalla(l["definicion"], e["pantalla"] or ""):
        raise ErrorHttp(400, "esa pregunta no está en la pantalla")
    try:
        k = db.uno(cur, """INSERT INTO invoke.comentario_cuestionario (estudio_id, cuestionario_id, elemento, autor, texto, link_prueba_id)
                           VALUES (%s, %s, %s, %s, %s, %s) RETURNING elemento, creado_en""",
                   (l["estudio_id"], l["cuestionario_id"], elemento, l["nombre"], texto, l["id"]))
    except psycopg.errors.RaiseException as ex:
        msg = str(ex.diag.message_primary or "")
        if "tope de comentarios" in msg:
            raise ErrorHttp(409, "El link ya llegó a su tope de comentarios.") from ex
        motivo = msg.removeprefix("link de prueba ").strip()
        raise _no_sirve(motivo if motivo in MOTIVOS else "invalido") from ex
    return {"elemento": k["elemento"], "creado_en": k["creado_en"]}
