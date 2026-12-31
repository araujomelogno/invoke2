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


# ───────────────────────────── C106: el cuestionario y los estudios que lo usan ─────────────────────────────
# El cuestionario (`invoke.cuestionario_base`) tiene nombre y versiones; cada estudio usa uno
# (`invoke.estudio_cuestionario`, la última fila). Las rutas por estudio de antes siguen: resuelven el cuestionario
# que usa el estudio.

MAX_LISTA = 50


def _con_c106(cur) -> bool:
    """¿La base tiene la 0051? Los tests de migración corren este código sobre esquemas anteriores."""
    return db.uno(cur, "SELECT to_regprocedure('invoke.cuestionario_de_entrevista(bigint)') IS NOT NULL AS si")["si"]


def de_entrevista(cur, caso_id: int) -> int | None:
    """C106, R106.2: la versión con que sigue (o empieza) la entrevista del caso (invoke.cuestionario_de_entrevista). En
    una base anterior a la 0051, la vigente del estudio, como antes."""
    if _con_c106(cur):
        return db.uno(cur, "SELECT invoke.cuestionario_de_entrevista(%s::bigint) AS q", (caso_id,))["q"]
    f = db.uno(cur, """SELECT q.id FROM invoke.caso c JOIN invoke.cuestionario_vigente q ON q.estudio_id = c.estudio_id
                       WHERE c.id = %s""", (caso_id,))
    return f["id"] if f else None


def base_id_de_estudio(cur, estudio_id: int) -> int | None:
    """El cuestionario que usa el estudio, o None (no tiene, o se lo quitaron)."""
    f = db.uno(cur, "SELECT base_id FROM invoke.estudio_cuestionario_vigente WHERE estudio_id = %s", (estudio_id,))
    return f["base_id"] if f else None


def usado_en(cur, base_id: int) -> list[dict]:
    """R106.1: los estudios que usan el cuestionario, por código; `en_campo` = activo (DI-267)."""
    return db.todos(cur, """SELECT e.id, e.codigo, e.nombre, e.estado, e.estado = 'activo' AS en_campo
                            FROM invoke.estudio_cuestionario_vigente ec JOIN invoke.estudio e ON e.id = ec.estudio_id
                            WHERE ec.base_id = %s ORDER BY e.codigo, e.id""", (base_id,))


def versiones_base(cur, base_id: int) -> list[dict]:
    return db.todos(cur, """SELECT id, version, creado_en, publicado_en, definicion ->> 'nombre' AS nombre
                            FROM invoke.cuestionario WHERE base_id = %s ORDER BY version DESC""", (base_id,))


def base(cur, base_id: int) -> dict:
    """El cuestionario: nombre, versiones y los estudios que lo usan."""
    b = db.uno(cur, """SELECT b.id, b.nombre, b.creado_por, b.creado_en, coalesce(u.nombre, b.creado_por) AS creado_por_nombre
                       FROM invoke.cuestionario_base b LEFT JOIN invoke.usuario u ON u.uid = b.creado_por
                       WHERE b.id = %s""", (base_id,))
    if not b:
        raise ErrorHttp(404, "cuestionario inexistente")
    b["versiones"] = versiones_base(cur, base_id)
    b["usado_en"] = usado_en(cur, base_id)
    b["vigente"] = next(({"id": v["id"], "version": v["version"]} for v in b["versiones"] if v["publicado_en"]), None)
    return b


def de_estudio(cur, estudio_id: int) -> dict | None:
    """El cuestionario que usa el estudio (con versiones y «Usado en»), o None."""
    if not db.uno(cur, "SELECT 1 FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    b = base_id_de_estudio(cur, estudio_id)
    return base(cur, b) if b is not None else None


def resumen_de_estudio(cur, estudio_id: int) -> dict | None:
    """{id, nombre, vigente: {id, version}} del cuestionario del estudio, para la pantalla del estudio."""
    if not _con_c106(cur):
        return None
    return db.uno(cur, """
        SELECT b.id, b.nombre,
               (SELECT jsonb_build_object('id', v.id, 'version', v.version) FROM invoke.cuestionario_vigente v
                 WHERE v.estudio_id = ec.estudio_id) AS vigente,
               (SELECT count(*) FROM invoke.estudio_cuestionario_vigente o WHERE o.base_id = b.id)::int AS estudios
        FROM invoke.estudio_cuestionario_vigente ec JOIN invoke.cuestionario_base b ON b.id = ec.base_id
        WHERE ec.estudio_id = %s""", (estudio_id,))


def listar_bases(cur, texto: str | None = None, limite: int = MAX_LISTA) -> dict:
    """R106.2: la lista con buscador. Busca en el nombre del cuestionario y en el código, el nombre y el cliente de los
    estudios que lo usan, sin distinguir tildes ni mayúsculas."""
    limite = max(1, min(int(limite or MAX_LISTA), 200))
    t = (texto or "").strip()
    filtro, params = "", []
    if t:
        filtro = """WHERE translate(lower(b.nombre || ' ' || coalesce((
                      SELECT string_agg(e.codigo || ' ' || e.nombre || ' ' || coalesce(e.cliente, ''), ' ')
                      FROM invoke.estudio_cuestionario_vigente ec JOIN invoke.estudio e ON e.id = ec.estudio_id
                      WHERE ec.base_id = b.id), '')), 'áéíóúüñ', 'aeiouun')
                    LIKE '%%' || translate(lower(%s), 'áéíóúüñ', 'aeiouun') || '%%'"""
        params.append(t)
    filas = db.todos(cur, f"""
        SELECT b.id, b.nombre,
               (SELECT jsonb_build_object('id', q.id, 'version', q.version) FROM invoke.cuestionario q
                 WHERE q.base_id = b.id AND q.publicado_en IS NOT NULL ORDER BY q.version DESC LIMIT 1) AS vigente,
               COALESCE((SELECT jsonb_agg(jsonb_build_object('id', e.id, 'codigo', e.codigo, 'nombre', e.nombre,
                                                             'estado', e.estado, 'en_campo', e.estado = 'activo')
                                          ORDER BY e.codigo, e.id)
                         FROM invoke.estudio_cuestionario_vigente ec JOIN invoke.estudio e ON e.id = ec.estudio_id
                         WHERE ec.base_id = b.id), '[]'::jsonb) AS usado_en
        FROM invoke.cuestionario_base b {filtro}
        ORDER BY lower(b.nombre) = lower(%s) DESC, lower(b.nombre), b.id
        LIMIT %s""", (*params, t, limite + 1))
    return {"cuestionarios": filas[:limite], "hay_mas": len(filas) > limite}


def _nombre_valido(nombre) -> str:
    n = " ".join(str(nombre or "").split())
    if not n:
        raise ErrorHttp(400, "el cuestionario necesita un nombre")
    if len(n) > 120:
        raise ErrorHttp(400, "el nombre tiene hasta 120 caracteres")
    return n


def _nombre_libre(cur, nombre: str, salvo: int | None = None) -> None:
    otro = db.uno(cur, "SELECT id FROM invoke.cuestionario_base WHERE lower(btrim(nombre)) = lower(btrim(%s)) AND id IS DISTINCT FROM %s",
                  (nombre, salvo))
    if otro:
        raise ErrorHttp(409, f"ya hay un cuestionario que se llama «{nombre}»")


def crear_base(cur, nombre: str, autor: str) -> dict:
    """Un cuestionario nuevo, sin versiones ni estudios: se le guarda un borrador y después se elige dónde se usa."""
    n = _nombre_valido(nombre)
    _nombre_libre(cur, n)
    b = db.uno(cur, "INSERT INTO invoke.cuestionario_base (nombre, creado_por) VALUES (%s, %s) RETURNING id", (n, autor))
    return base(cur, b["id"])


def renombrar(cur, base_id: int, nombre: str) -> dict:
    n = _nombre_valido(nombre)
    base(cur, base_id)
    _nombre_libre(cur, n, base_id)
    cur.execute("UPDATE invoke.cuestionario_base SET nombre = %s WHERE id = %s", (n, base_id))
    return base(cur, base_id)


def aviso_usar(cur, estudio_id: int, base_id: int | None) -> dict:
    """R106.2: lo que avisa antes de cambiar el cuestionario de un estudio (invoke.aviso_usar_cuestionario)."""
    if not db.uno(cur, "SELECT 1 FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    if base_id is not None and not db.uno(cur, "SELECT 1 FROM invoke.cuestionario_base WHERE id = %s", (base_id,)):
        raise ErrorHttp(404, "cuestionario inexistente")
    return db.uno(cur, "SELECT invoke.aviso_usar_cuestionario(%s, %s) AS a", (estudio_id, base_id))["a"]


def usar(cur, uid: str, estudio_id: int, base_id: int | None, huella: str | None) -> dict:
    """R106.2: el estudio pasa a usar ese cuestionario (o ninguno, en borrador o cerrado). Sin la huella del aviso, o con
    una vieja, 409 con el aviso de ahora para mostrarlo y confirmar. La regla y el hecho, en invoke.usar_cuestionario."""
    aviso = aviso_usar(cur, estudio_id, base_id)
    if not huella or huella != aviso["huella"]:
        raise ErrorHttp(409, "confirmá el cambio de cuestionario después de leer el aviso" if not huella
                        else "el aviso cambió desde que lo viste: volvé a mirarlo antes de confirmar", {"aviso": aviso})
    return db.uno(cur, "SELECT invoke.usar_cuestionario(%s, %s, %s, %s) AS a", (uid, estudio_id, base_id, huella))["a"]


def aviso_publicar(cur, cuestionario_id: int) -> dict:
    """R106.3: los estudios que usan el cuestionario, en campo o no, y por estudio las cuotas que quedan sin su variable."""
    obtener(cur, cuestionario_id)
    return db.uno(cur, "SELECT invoke.aviso_publicar(%s) AS a", (cuestionario_id,))["a"]


def versiones(cur, estudio_id: int) -> list[dict]:
    """Las versiones del cuestionario que usa el estudio (la ruta por estudio de antes)."""
    b = base_id_de_estudio(cur, estudio_id)
    return versiones_base(cur, b) if b is not None else []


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


def _estudios(cur, base_id: int | None, estudio_id: int | None) -> list[dict]:
    """Los estudios cuyas cuotas cuentan para un cuestionario: los que lo usan, o el estudio (si no tiene uno)."""
    if base_id is not None:
        est = db.todos(cur, """SELECT e.id, e.codigo FROM invoke.estudio_cuestionario_vigente ec
                               JOIN invoke.estudio e ON e.id = ec.estudio_id WHERE ec.base_id = %s ORDER BY e.codigo, e.id""",
                       (base_id,))
        if est or estudio_id is None:
            return est
    if estudio_id is None:
        return []
    return db.todos(cur, "SELECT id, codigo FROM invoke.estudio WHERE id = %s", (estudio_id,))


def _avisos(cur, estudios: list[dict], definicion: dict) -> list[str]:
    out = avisos_definicion(definicion)
    orden = _orden(definicion)
    varios = len(estudios) > 1
    for e in estudios:
        de = f" de {e['codigo']}" if varios else ""
        for q in db.todos(cur, """SELECT nombre, v FROM invoke.cuota, unnest(invoke.condicion_variables(condicion)) v
                                  WHERE estudio_id = %s ORDER BY nombre, v""", (e["id"],)):
            pregunta = db.uno(cur, "SELECT invoke.pregunta_de_variable(%s) AS p", (q["v"],))["p"]
            if pregunta not in orden:
                out.append(f"la cuota «{q['nombre']}»{de} usa {q['v']}, que el cuestionario ya no tiene: revisala antes de publicar")
            elif es_enunciado(orden[pregunta]["q"]):
                # C91: si una pregunta pasó a enunciado, la cuota que la usaba no se llenaría nunca.
                out.append(f"la cuota «{q['nombre']}»{de} usa {q['v']}, que es un enunciado: no tiene valor y la cuota no se llenaría nunca")
    return out


def avisos(cur, estudio_id: int, definicion: dict) -> list[str]:
    """Lo que el guardado avisa sin rechazar: códigos con dos textos entre orígenes (R37.7) y cuotas que
    nombran una variable que el borrador ya no tiene, por ejemplo después de renombrarla (R35.4). C106: las cuotas de
    todos los estudios que usan el cuestionario del estudio, con el código del estudio si son varios (R106.3)."""
    return _avisos(cur, _estudios(cur, base_id_de_estudio(cur, estudio_id), estudio_id), definicion)


def avisos_base(cur, base_id: int, definicion: dict) -> list[str]:
    return _avisos(cur, _estudios(cur, base_id, None), definicion)


def _cuotas_variables(cur, estudios: list[dict]) -> list[dict]:
    varios = len(estudios) > 1
    out = []
    for e in estudios:
        for q in db.todos(cur, """
                SELECT id, nombre, activa, momento,
                       ARRAY(SELECT DISTINCT invoke.pregunta_de_variable(v) FROM unnest(invoke.condicion_variables(condicion)) v
                              ORDER BY 1) AS variables
                FROM invoke.cuota WHERE estudio_id = %s ORDER BY nombre, id""", (e["id"],)):
            if varios:
                q = {**q, "nombre": f"{q['nombre']} de {e['codigo']}", "estudio": e["codigo"]}
            out.append(q)
    return out


def cuotas_variables(cur, estudio_id: int) -> list[dict]:
    """C98: las cuotas del estudio con las preguntas que lee su condición (la base, sin vuelta ni campo). El
    editor las usa para no dejar ocultar una pregunta que una cuota usa; no calcula el avance. C106: las de todos los
    estudios que usan su cuestionario."""
    return _cuotas_variables(cur, _estudios(cur, base_id_de_estudio(cur, estudio_id), estudio_id))


def cuotas_variables_base(cur, base_id: int) -> list[dict]:
    return _cuotas_variables(cur, _estudios(cur, base_id, None))


def _exigir_valida(cur, estudios: list[dict], definicion: dict, prefijo: str) -> None:
    """El documento cumple el esquema y las reglas, y no oculta nada que se use (C98, R98.4 y R98.5).

    Lo que usa una oculta dentro del cuestionario lo dice validar_definicion; las cuotas viven en los estudios que lo
    usan y se miran acá, al guardar y otra vez al publicar (pueden cambiar en el medio). El 422 trae la lista en
    `detalle.ocultas` para que el editor la muestre."""
    errores = validar_definicion(definicion)
    cuotas = _cuotas_variables(cur, estudios) if not errores else []
    if not errores:
        usos = [u for u in ocultas_referenciadas(definicion, cuotas) if u["fuente"] == "cuota"]
        errores = texto_ocultas(usos)
    if errores:
        ocultas = any(OCULTA_USADA in e for e in errores)
        raise ErrorHttp(422, prefijo + "; ".join(errores[:10]),
                        {"ocultas": ocultas_referenciadas(definicion, cuotas)} if ocultas else None)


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
    """El guardado por estudio de antes (C106): va al cuestionario que usa el estudio. Si no tiene, la primera versión
    crea uno con el código del estudio y se lo asigna (lo hace la base, tg_cuestionario_base_compat)."""
    if not db.uno(cur, "SELECT 1 FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    return _guardar(cur, base_id_de_estudio(cur, estudio_id), estudio_id, definicion, autor, revision, cuadro_guia)


def guardar_base(cur, base_id: int, definicion: dict, autor: str, revision: int | None = None,
                 cuadro_guia=SIN_CAMBIO) -> dict:
    """Guarda el borrador de un cuestionario (C106: el editor trabaja por cuestionario)."""
    if not db.uno(cur, "SELECT 1 FROM invoke.cuestionario_base WHERE id = %s", (base_id,)):
        raise ErrorHttp(404, "cuestionario inexistente")
    return _guardar(cur, base_id, None, definicion, autor, revision, cuadro_guia)


def _guardar(cur, base_id: int | None, estudio_id: int | None, definicion: dict, autor: str, revision: int | None,
             cuadro_guia) -> dict:
    """Guarda como borrador: reemplaza el último borrador o abre una versión nueva.

    Un documento que no cumple el esquema no se guarda: el motor no lo puede ejecutar.
    Una referencia rota sí (C13): el borrador se guarda y la respuesta lista dónde está.

    C46: `revision` es la del borrador que el editor tenía abierto. Si otro lo guardó en el medio, no
    coincide y se rechaza con 409, quién y cuándo, para no pisar su trabajo. Sin revisión (un script,
    una importación) no se controla.

    C88: `cuadro_guia` es el último cuadro de la guía simulada, que viaja en el mismo guardado (R88.3) y
    queda en su propia columna, fuera de la definición. Un dict lo reemplaza y None lo borra (R88.2).
    Sin pasarlo (SIN_CAMBIO) el borrador conserva el suyo, y una versión nueva hereda el de la última.

    C106: las versiones se numeran por cuestionario. Una versión nueva conserva el estudio de origen de la anterior
    (`estudio_id`, que no decide nada); sin cuestionario (base_id None), el estudio crea el suyo al insertar.
    """
    estudios = _estudios(cur, base_id, estudio_id)
    _exigir_valida(cur, estudios, definicion, "cuestionario inválido: ")
    if cuadro_guia is not SIN_CAMBIO and cuadro_guia is not None:
        problema = _problema_cuadro(cuadro_guia)
        if problema:
            raise ErrorHttp(422, f"cuadro de la guía simulada inválido: {problema}")
    borrador = db.uno(cur, """SELECT c.id, c.revision, c.guardado_en, c.creado_por, u.nombre
                              FROM invoke.cuestionario c LEFT JOIN invoke.usuario u ON u.uid = c.creado_por
                              WHERE c.base_id = %s AND c.publicado_en IS NULL
                              ORDER BY c.version DESC LIMIT 1 FOR UPDATE OF c""", (base_id,)) if base_id is not None else None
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
    elif base_id is None:
        # La primera versión de un estudio sin cuestionario: la base crea el cuestionario y se lo asigna.
        c = db.uno(cur, """INSERT INTO invoke.cuestionario (estudio_id, version, definicion, creado_por, cuadro_guia)
                           VALUES (%s, 1, %s, %s, %s) RETURNING *""", (estudio_id, db.Jsonb(definicion), autor, cuadro))
    else:
        # La versión nueva hereda el estudio de origen y, sin cuadro en el guardado, el cuadro de la última (la
        # publicada lo congeló).
        ultima = db.uno(cur, """SELECT estudio_id, cuadro_guia, version FROM invoke.cuestionario WHERE base_id = %s
                                ORDER BY version DESC LIMIT 1""", (base_id,)) or {}
        c = db.uno(cur, """INSERT INTO invoke.cuestionario (base_id, estudio_id, version, definicion, creado_por, cuadro_guia)
                           VALUES (%s, %s, %s, %s, %s, %s) RETURNING *""",
                   (base_id, ultima.get("estudio_id", estudio_id), (ultima.get("version") or 0) + 1, db.Jsonb(definicion), autor,
                    (db.Jsonb(ultima["cuadro_guia"]) if ultima.get("cuadro_guia") is not None else None)
                    if cuadro_guia is SIN_CAMBIO else cuadro))
    estudios = estudios or _estudios(cur, c["base_id"], estudio_id)
    return {**c, "referencias": referencias(cur, definicion), "avisos": _avisos(cur, estudios, definicion)}


def validar_para_publicar(cur, c: dict) -> None:
    """Lo que impide publicar (422): el esquema, una oculta que usa una cuota de un estudio que lo usa (C98) y las
    referencias rotas (C13)."""
    _exigir_valida(cur, _estudios(cur, c["base_id"], None), c["definicion"], "no se publica un cuestionario inválido: ")
    rotas = referencias(cur, c["definicion"])
    if rotas:
        n = len(rotas)
        raise ErrorHttp(422, f"no se publica con {n} referencia{'s' if n > 1 else ''} rota{'s' if n > 1 else ''}: "
                        + "; ".join(describir(r) for r in rotas[:5]) + (" …" if n > 5 else ""), {"referencias": rotas})


def publicar(cur, cuestionario_id: int, uid: str | None = None, huella: str | None = None) -> dict:
    """Publica una versión. C106, R106.3: rige en todos los estudios que usan el cuestionario a la vez. La ruta exige la
    huella del aviso que se confirmó (aviso_publicar); sin usuario ni huella es una llamada interna (scripts)."""
    c = obtener(cur, cuestionario_id)
    if c["publicado_en"] is not None:
        raise ErrorHttp(409, "esa versión ya está publicada")
    validar_para_publicar(cur, c)
    if huella is not None:
        aviso = aviso_publicar(cur, cuestionario_id)
        if huella != aviso["huella"]:
            raise ErrorHttp(409, "el aviso cambió desde que lo viste: volvé a mirarlo antes de confirmar", {"aviso": aviso})
    aviso = db.uno(cur, "SELECT invoke.publicar_cuestionario(%s, %s, %s) AS a", (uid, cuestionario_id, huella))["a"]
    return {**obtener(cur, cuestionario_id), "aviso": aviso}
