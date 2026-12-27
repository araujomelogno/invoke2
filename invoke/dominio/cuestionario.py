"""Motor de cuestionario sin interfaz (ADR-006 y ADR-007).

Ejecuta el JSON del cuestionario: visibilidad, orden aleatorio reproducible,
validaciones por tipo, saltos y sustitución de texto. No sabe nada de pantallas
HTML: el puesto del encuestador (web/js/motor.js, gemelo de este módulo) lo usa
para renderizar, y el servidor lo usa para validar una entrevista antes de
aceptarla como completa. Un agente de IA sería otro consumidor del mismo motor.

La aleatorización es reproducible: la semilla es el id del caso, así que retomar
una entrevista muestra el mismo orden. FNV-1a + mulberry32, idénticos en JS.

C84: cada elemento que se ordena elige su modo. `true` es «Aleatorizar» (barajar con la semilla) y
"rotar" es «Rotar»: un corrimiento cíclico según el ordinal de rotación del caso dentro del estudio
(lo asigna la base en su primer `encuesta_iniciada`), así que con n ítems cada uno sale primero en uno
de cada n casos. Sin ordinal (el link de prueba, la previa del editor) se usa la semilla.
"""
from __future__ import annotations

import datetime as _dt
import json
import pathlib
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from . import expresiones as ex

ESQUEMA = json.loads(
    (pathlib.Path(__file__).resolve().parents[2] / "schemas" / "cuestionario.schema.json").read_text(encoding="utf-8")
)

COMPLETA = 3
FUERA_DE_CUOTA = 6

# C91: un enunciado es un texto que se lee y no pregunta nada. No ocupa variable (no hay columna, ni fila
# en invoke.respuesta, ni entrada en el diccionario), admite mostrar_si y no se puede referenciar.
ENUNCIADO = "enunciado"
# Lo único que lleva un enunciado. `oculta` es de C98: un enunciado oculto no se muestra.
CAMPOS_ENUNCIADO = frozenset({"id", "tipo", "texto", "ayuda", "mostrar_si", "oculta"})


def es_enunciado(q: Mapping[str, Any] | None) -> bool:
    """C91: si la pregunta es un enunciado (lo usan también C95, que no lo cuenta, y C98)."""
    return bool(q) and q.get("tipo") == ENUNCIADO


def referenciable(q: Mapping[str, Any]) -> bool:
    """C91 y C98: si el resto del cuestionario puede nombrar esta pregunta. Un enunciado no tiene valor y una
    oculta no se contesta. Gemelo de `referenciable` de web/js/estructura.js (los operandos del armador)."""
    return not es_enunciado(q) and not q.get("oculta")


# ───────────────────────── aleatoriedad reproducible ─────────────────────────

def fnv1a(texto: str) -> int:
    h = 0x811C9DC5
    for b in texto.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def mulberry32(semilla: int):
    estado = semilla & 0xFFFFFFFF

    def siguiente() -> float:
        nonlocal estado
        estado = (estado + 0x6D2B79F5) & 0xFFFFFFFF
        t = estado
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296

    return siguiente


def barajar(items: list, semilla: int, clave: str, fijo=lambda x: False) -> list:
    """Fisher-Yates con semilla derivada de (semilla, clave). Los fijos no se mueven."""
    rnd = mulberry32(fnv1a(f"{semilla}:{clave}"))
    movibles = [i for i, x in enumerate(items) if not fijo(x)]
    valores = [items[i] for i in movibles]
    for i in range(len(valores) - 1, 0, -1):
        j = int(rnd() * (i + 1))
        valores[i], valores[j] = valores[j], valores[i]
    resultado = list(items)
    for pos, v in zip(movibles, valores):
        resultado[pos] = v
    return resultado


def rotar(items: list, indice: int, fijo=lambda x: False) -> list:
    """C84, R84.1: corrimiento cíclico de los movibles, `indice mod n` lugares. Los fijos no se mueven.

    Con n movibles, los casos con índice 0, 1, …, n-1 ven cada ítem primero exactamente una vez."""
    movibles = [i for i, x in enumerate(items) if not fijo(x)]
    resultado = list(items)
    n = len(movibles)
    if n < 2:
        return resultado
    k = indice % n
    valores = [items[i] for i in movibles]
    valores = valores[k:] + valores[:k]
    for pos, v in zip(movibles, valores):
        resultado[pos] = v
    return resultado


ROTAR = "rotar"


# ───────────────────────────── validación de esquema ─────────────────────────────

def _orden(definicion: Mapping[str, Any]) -> dict[str, dict]:
    """Cada pregunta con su lugar en el cuestionario: índice global, pantalla, bloque."""
    out: dict[str, dict] = {}
    i = 0
    for b in definicion.get("bloques", []):
        for pi, p in enumerate(b.get("pantallas", [])):
            for q in p.get("preguntas", []):
                out.setdefault(q["id"], {"i": i, "pantalla": p["id"], "bloque": b, "q": q})
                i += 1
    return out


def _origenes(desde: Any) -> list[dict]:
    return desde if isinstance(desde, list) else ([desde] if desde else [])


def opciones_estaticas(definicion: Mapping[str, Any], qid: str, _vistos: frozenset = frozenset()) -> list[dict]:
    """Todas las opciones que una pregunta puede llegar a mostrar: las heredadas de sus orígenes (todas,
    C37) y las propias. Es lo que usan la exportación, el documento y el armador."""
    lugar = _orden(definicion).get(qid)
    if lugar is None or qid in _vistos:
        return []
    q = lugar["q"]
    out: dict[str, dict] = {}
    for o in _origenes(q.get("opciones_desde")):
        for x in opciones_estaticas(definicion, o["pregunta"], _vistos | {qid}):
            out.setdefault(x["codigo"], {k: x[k] for k in ("codigo", "texto", "exclusiva", "fija", "otro") if k in x})
    for o in q.get("opciones", []):
        out.setdefault(o["codigo"], o)
    return list(out.values())


def filas_estaticas(definicion: Mapping[str, Any], q: Mapping[str, Any]) -> list[dict] | None:
    """Las filas que una grilla, suma o tabla puede llegar a mostrar. None si salen de una expresión."""
    if "filas_veces" in q:
        n = q["filas_veces"]
        return [{"codigo": str(i), "texto": str(i)} for i in range(1, n + 1)] if isinstance(n, int) else None
    out: dict[str, dict] = {}
    for o in _origenes(q.get("filas_desde")):
        for x in opciones_estaticas(definicion, o["pregunta"]):
            out.setdefault(x["codigo"], {"codigo": x["codigo"], "texto": x["texto"]})
    for f in q.get("filas", []):
        out.setdefault(f["codigo"], f)
    return list(out.values())


def vueltas_estaticas(definicion: Mapping[str, Any], bloque: Mapping[str, Any]) -> list[dict] | None:
    """Las vueltas que un bloque puede llegar a tener. None si `veces` es una expresión."""
    rep = bloque.get("repetir")
    if not rep:
        return []
    if "veces" in rep:
        n = rep["veces"]
        return [{"codigo": str(i), "texto": str(i)} for i in range(1, n + 1)] if isinstance(n, int) else None
    return [{"codigo": o["codigo"], "texto": o["texto"]} for o in opciones_estaticas(definicion, rep["por"])]


def validar_definicion(definicion: Mapping[str, Any]) -> list[str]:
    """Errores del documento: esquema JSON más reglas que el esquema no expresa."""
    import jsonschema

    if _profundidad(definicion) > 200:
        # Antes del esquema: jsonschema recorre recursivamente y un documento
        # patológico agotaría la pila (encargo de cierre, M1).
        return ["el documento está anidado de más (máximo 200 niveles)"]
    errores = [
        f"{'/'.join(str(p) for p in e.absolute_path) or '$'}: {e.message}"
        for e in jsonschema.Draft202012Validator(ESQUEMA).iter_errors(definicion)
    ]
    if errores:
        return errores
    ids_pantalla: set[str] = set()
    ids_variable: set[str] = set()
    for b in definicion["bloques"]:
        for p in b["pantallas"]:
            if p["id"] in ids_pantalla:
                errores.append(f"pantalla duplicada: {p['id']}")
            ids_pantalla.add(p["id"])
            if p.get("avance_automatico") and (motivo := motivo_sin_avance(p)):
                errores.append(f"{p['id']}: avance automático: {MOTIVOS_SIN_AVANCE[motivo]} (R95.2, R95.4)")
            for q in p["preguntas"]:
                if q["id"] in ids_variable:
                    errores.append(f"pregunta duplicada: {q['id']}")
                if q["id"] in ("guia", "iter"):
                    errores.append(f"una pregunta no puede llamarse {q['id']}: {{{q['id']}.x}} es una referencia reservada")
                ids_variable.add(q["id"])
                if es_enunciado(q) and set(q) - CAMPOS_ENUNCIADO:
                    errores.append(f"{q['id']}: un enunciado solo lleva texto, ayuda y condición de visualización "
                                   f"(sobra: {', '.join(sorted(set(q) - CAMPOS_ENUNCIADO))})")
                for lista in ("opciones", "filas"):
                    codigos = [o["codigo"] for o in q.get(lista, [])]
                    if len(codigos) != len(set(codigos)):
                        errores.append(f"{q['id']}: códigos de {'opción' if lista == 'opciones' else 'fila'} repetidos")
                cols = [c["id"] for c in q.get("columnas", [])]
                if len(cols) != len(set(cols)):
                    errores.append(f"{q['id']}: columnas repetidas")
                for c in q.get("columnas", []):
                    if c["tipo"] in ("simple", "multiple") and not c.get("opciones"):
                        errores.append(f"{q['id']}: la columna {c['id']} necesita opciones")
                    if "total" in c and c["tipo"] != "numero":
                        errores.append(f"{q['id']}: la columna {c['id']} tiene total y no es numérica")
                    codigos = [o["codigo"] for o in c.get("opciones", [])]
                    if len(codigos) != len(set(codigos)):
                        errores.append(f"{q['id']}: códigos repetidos en la columna {c['id']}")
                for patron in [q.get("patron")] + [c.get("patron") for c in q.get("columnas", [])]:
                    if patron:
                        try:
                            re.compile(patron)
                        except re.error as e:
                            errores.append(f"{q['id']}: patrón inválido ({e})")
    for ruta, expr in _expresiones(definicion):
        errores.extend(f"{ruta}: {e}" for e in ex.validar(expr))
    errores.extend(_validar_origenes(definicion))
    errores.extend(_validar_enunciados(definicion))
    errores.extend(texto_ocultas(ocultas_referenciadas(definicion)))
    bloque_de_pantalla = {p["id"]: b for b in definicion["bloques"] for p in b["pantallas"]}
    for b in definicion["bloques"]:
        for p in b["pantallas"]:
            destinos = [r.get("ir_a") for r in p.get("siguiente", [])]
            destinos += [o.get("ir_a") for q in p["preguntas"] for o in q.get("opciones", [])]
            for d in destinos:
                if d and d not in ids_pantalla:
                    errores.append(f"{p['id']}: salto a pantalla inexistente {d}")
                elif d and (b.get("repetir") or bloque_de_pantalla[d].get("repetir")) and bloque_de_pantalla[d] is not b:
                    errores.append(f"{p['id']}: un salto que entra o sale de un bloque que se repite solo puede ir a una "
                                   f"pantalla del mismo bloque ({d} es de otro)")
    vistos: set[str] = set()
    bloques = {b["id"] for b in definicion["bloques"]}
    # C84: un bloque está a lo sumo en un grupo, sea para aleatorizar o para rotar.
    for clave in ("aleatorizar_bloques", "rotar_bloques"):
        for grupo in definicion.get(clave, []):
            for x in grupo:
                if x not in bloques:
                    errores.append(f"{clave}: el bloque {x} no existe")
                elif x in vistos:
                    errores.append(f"{clave}: el bloque {x} está en más de un grupo")
                vistos.add(x)
    ramas = [r["id"] for r in definicion.get("ramas", [])]
    if len(ramas) != len(set(ramas)):
        errores.append("ramas: ids repetidos")
    for b in definicion["bloques"]:
        if b.get("mostrar_al_azar") and b["mostrar_al_azar"] > len(b["pantallas"]):
            errores.append(f"{b['id']}: mostrar_al_azar es mayor que la cantidad de pantallas")
    return errores


def _validar_origenes(definicion: Mapping[str, Any]) -> list[str]:
    """C37, C38, C44 y C48: cada pregunta que toma algo de otra la nombra bien y la tiene antes."""
    orden = _orden(definicion)
    errores: list[str] = []

    def previa(desde: str, qid: str, que: str, tipos=("simple", "multiple"), misma_pantalla=False,
               bloque_repetido_ok=None) -> dict | None:
        src, dst = orden.get(qid), orden.get(desde)
        if src is None:
            errores.append(f"{desde}: {que} nombra a {qid}, que no existe")
            return None
        if es_enunciado(src["q"]):
            return None                       # C91: lo informa _validar_enunciados, con dónde está
        if dst is not None and (src["i"] >= dst["i"] or (not misma_pantalla and src["pantalla"] == dst["pantalla"])):
            errores.append(f"{desde}: {que} tiene que ser una pregunta anterior ({qid} no lo es)")
            return None
        if tipos and src["q"]["tipo"] not in tipos:
            errores.append(f"{desde}: {que} tiene que ser una pregunta {' o '.join(tipos)} ({qid} es {src['q']['tipo']})")
            return None
        if src["bloque"].get("repetir") and (dst is None or src["bloque"] is not dst["bloque"]):
            errores.append(f"{desde}: {que} no puede ser una pregunta de un bloque que se repite ({qid})")
            return None
        return src

    for b in definicion["bloques"]:
        rep = b.get("repetir")
        if rep and "por" in rep:
            primera = next((q["id"] for p in b["pantallas"] for q in p["preguntas"]), None)
            if primera is None:
                errores.append(f"{b['id']}: un bloque que se repite necesita alguna pregunta")
            else:
                previa(primera, rep["por"], f"el bloque {b['id']} se repite por una pregunta que")
    for qid, lugar in orden.items():
        q = lugar["q"]
        for campo in ("opciones_desde", "filas_desde"):
            if campo not in q:
                continue
            if campo == "opciones_desde" and q["tipo"] not in ("simple", "multiple", "ranking"):
                errores.append(f"{qid}: opciones_desde va en una pregunta simple, múltiple o ranking")
            if campo == "filas_desde" and q["tipo"] not in ("grilla", "suma", "tabla"):
                errores.append(f"{qid}: filas_desde va en una grilla, suma o tabla")
            heredadas: dict[str, str] = {}
            for o in _origenes(q[campo]):
                if previa(qid, o["pregunta"], f"{campo} ({o['pregunta']})") is None:
                    continue
                for x in opciones_estaticas(definicion, o["pregunta"]):
                    heredadas.setdefault(x["codigo"], x["texto"])
            propias = q.get("opciones" if campo == "opciones_desde" else "filas", [])
            for o in propias:
                if o["codigo"] in heredadas:
                    errores.append(f"{qid}: el código propio {o['codigo']} choca con uno heredado de {campo}")
        if q.get("cascada_de"):
            src = previa(qid, q["cascada_de"], "cascada_de", tipos=("simple",), misma_pantalla=True)
            if src is not None:
                codigos = {o["codigo"] for o in opciones_estaticas(definicion, q["cascada_de"])}
                for o in q.get("opciones", []):
                    if "padre" in o and o["padre"] not in codigos:
                        errores.append(f"{qid}: el padre {o['padre']} de la opción {o['codigo']} no es un código de {q['cascada_de']}")
        pre = q.get("precargar") or {}
        if "pregunta" in pre:
            src = previa(qid, pre["pregunta"], "precargar", tipos=())
            if src is not None and not _compatibles(src["q"]["tipo"], q["tipo"]):
                errores.append(f"{qid}: no se puede precargar con {pre['pregunta']}: es {src['q']['tipo']} y la pregunta es {q['tipo']}")
            elif src is not None and q["tipo"] in ("simple", "multiple"):
                faltan = {o["codigo"] for o in opciones_estaticas(definicion, pre["pregunta"])} - {
                    o["codigo"] for o in opciones_estaticas(definicion, qid)}
                if faltan:
                    errores.append(f"{qid}: para precargar con {pre['pregunta']} tiene que tener sus códigos (faltan {', '.join(sorted(faltan))})")
        if "precargar" in q and q["tipo"] in ("tabla", "suma", "grilla", "ranking", "formula", ENUNCIADO):
            errores.append(f"{qid}: una pregunta {q['tipo']} no se precarga")
    return errores


def _validar_enunciados(definicion: Mapping[str, Any]) -> list[str]:
    """C91, R91.3: un enunciado no tiene valor, así que nada lo puede nombrar: ni una expresión (condición,
    flujo, validación, fórmula, cantidad de filas o de vueltas) ni un origen (opciones_desde, filas_desde,
    cascada_de, repetir.por, precargar). Las llaves {E1} de los textos las informa validar_referencias."""
    enunciados = {qid for qid, l in _orden(definicion).items() if es_enunciado(l["q"])}
    if not enunciados:
        return []
    return [f"{r['ubicacion']} · {r['campo']}: {r['variable']} es un enunciado: no tiene valor y no se puede usar"
            for r in referencias_a_preguntas(definicion)
            if r["pregunta"] in enunciados and r["fuente"] != "texto"]


def _base(variable: str) -> str:
    """La pregunta de una variable: «P6[3].otro» → «P6», «T.1.edad» → «T». Igual que invoke.pregunta_de_variable
    y baseDe de web/js."""
    m = re.match(r"[A-Za-z_][A-Za-z0-9_]*", variable)
    return m.group(0) if m else variable


def referencias_a_preguntas(definicion: Mapping[str, Any]):
    """Cada lugar del cuestionario que nombra una pregunta (C91 y C98, el único recorrido de referencias).

    Devuelve dicts {pregunta, variable, fuente, ubicacion, campo, desde}: `pregunta` es la base nombrada,
    `variable` lo que dice textualmente (P6[3].otro), `desde` el id de la pregunta que contiene la referencia
    (None si está en una pantalla, un bloque o la presentación). `fuente` es uno de: condicion (mostrar_si de
    bloque, pantalla, pregunta, opción, fila, columna u opción de una columna), flujo, validacion, formula,
    filas_veces, repetir (veces y por), opciones_desde, filas_desde, cascada_de, precargar y texto (las llaves
    {X} de los textos y de los mensajes de las validaciones). La ubicación tiene la forma de _condiciones."""
    def de_expresion(expr: Any, fuente: str, ubicacion: str, campo: str, desde: str | None):
        for v in sorted(ex.variables(expr)):
            yield {"pregunta": _base(v), "variable": v, "fuente": fuente, "ubicacion": ubicacion, "campo": campo, "desde": desde}

    def de_nombre(qid: str, fuente: str, ubicacion: str, campo: str, desde: str | None):
        return {"pregunta": qid, "variable": qid, "fuente": fuente, "ubicacion": ubicacion, "campo": campo, "desde": desde}

    def de_texto(t: Any, ubicacion: str, campo: str, desde: str | None):
        for m in _LLAVE.finditer(t if isinstance(t, str) else ""):
            v = _REF_VAR.fullmatch(m.group(1))
            if v and v.group(1) not in ("guia", "iter", "ficha"):
                yield {"pregunta": v.group(1), "variable": m.group(1), "fuente": "texto", "ubicacion": ubicacion,
                       "campo": campo, "desde": desde}

    for b in definicion.get("bloques", []):
        lb = f"Bloque {b['id']}"
        if "mostrar_si" in b:
            yield from de_expresion(b["mostrar_si"], "condicion", lb, "mostrar solo si", None)
        rep = b.get("repetir") or {}
        if isinstance(rep.get("veces"), dict):
            yield from de_expresion(rep["veces"], "repetir", lb, "cantidad de vueltas", None)
        if rep.get("por"):
            yield de_nombre(rep["por"], "repetir", lb, "se repite por", None)
        for p in b.get("pantallas", []):
            lugar = f"{lb} › Pantalla {p['id']}"
            if "mostrar_si" in p:
                yield from de_expresion(p["mostrar_si"], "condicion", lugar, "mostrar solo si", None)
            for i, r in enumerate(p.get("siguiente", [])):
                if "si" in r:
                    yield from de_expresion(r["si"], "flujo", lugar, f"flujo, regla {i + 1}", None)
            for i, v in enumerate(p.get("validaciones", [])):
                yield from de_expresion(v.get("si"), "validacion", lugar, f"validación {i + 1}", None)
                yield from de_texto(v.get("error"), lugar, f"mensaje de la validación {i + 1}", None)
            for q in p.get("preguntas", []):
                lq, qid = f"{lugar} › Pregunta {q['id']}", q["id"]
                if "mostrar_si" in q:
                    yield from de_expresion(q["mostrar_si"], "condicion", lq, "mostrar solo si", qid)
                if "expresion" in q:
                    yield from de_expresion(q["expresion"], "formula", lq, "fórmula", qid)
                if isinstance(q.get("filas_veces"), dict):
                    yield from de_expresion(q["filas_veces"], "filas_veces", lq, "cantidad de filas", qid)
                for o in q.get("opciones", []) + q.get("filas", []):
                    if "mostrar_si" in o:
                        yield from de_expresion(o["mostrar_si"], "condicion", lq, f"mostrar solo si de {o['codigo']}", qid)
                for c in q.get("columnas", []):
                    if "mostrar_si" in c:
                        yield from de_expresion(c["mostrar_si"], "condicion", lq, f"mostrar solo si de la columna {c['id']}", qid)
                    # La celda de una tabla se valida contra las opciones visibles de su columna: esa condición corre.
                    for o in c.get("opciones", []):
                        if "mostrar_si" in o:
                            yield from de_expresion(o["mostrar_si"], "condicion", lq,
                                                    f"mostrar solo si de la opción {o['codigo']} de la columna {c['id']}", qid)
                for campo in ("opciones_desde", "filas_desde"):
                    for o in _origenes(q.get(campo)):
                        yield de_nombre(o["pregunta"], campo, lq, campo, qid)
                if q.get("cascada_de"):
                    yield de_nombre(q["cascada_de"], "cascada_de", lq, "cascada_de", qid)
                if (q.get("precargar") or {}).get("pregunta"):
                    yield de_nombre(q["precargar"]["pregunta"], "precargar", lq, "precargar", qid)
    for lugar, campo, t in textos(definicion):
        desde = lugar.rsplit(" › Pregunta ", 1)[1] if " › Pregunta " in lugar else None
        yield from de_texto(t, lugar, campo, desde)


# C98, R98.5: lo que dice el rechazo. El editor (textoOcultas de web/js/editor_modelo.js) dice lo mismo.
OCULTA_USADA = "está oculta y la usan"


def ocultas_referenciadas(definicion: Mapping[str, Any], cuotas: Iterable[Mapping[str, Any]] = ()) -> list[dict]:
    """C98, R98.4: cada uso de una pregunta oculta. Una oculta no se contesta nunca, así que lo que la nombra
    (una condición, un salto, una validación, una fórmula, una lista, una cascada, una precarga, las vueltas de
    un bloque, una llave {X} de un texto o una cuota) dejaría de funcionar en silencio.

    La regla es sobre el documento entero, así cubre las dos direcciones: ocultar algo que se usa y usar algo
    oculto (o volver a mostrar una pregunta que usa a una oculta). Lo que está dentro de una oculta (incluida
    ella misma) no cuenta: no corre. `cuotas` son las del estudio, {nombre, activa, variables}; una inactiva
    no cuenta (la base no la deja reactivar sobre una oculta). Devuelve dicts {pregunta, fuente, ubicacion,
    campo, desde}, sin repetidos y en el orden del documento. Gemelo de ocultasReferenciadas (editor_modelo.js)."""
    ocultas = {qid for qid, l in _orden(definicion).items() if l["q"].get("oculta")}
    if not ocultas:
        return []
    out: list[dict] = []
    vistos: set[tuple] = set()
    for r in referencias_a_preguntas(definicion):
        if r["pregunta"] not in ocultas or r["desde"] in ocultas:
            continue
        clave = (r["pregunta"], r["fuente"], r["ubicacion"], r["campo"])
        if clave not in vistos:
            vistos.add(clave)
            out.append({k: r[k] for k in ("pregunta", "fuente", "ubicacion", "campo", "desde")})
    for c in cuotas:
        if not c.get("activa", True):
            continue
        for qid in sorted({_base(v) for v in c.get("variables") or ()} & ocultas):
            out.append({"pregunta": qid, "fuente": "cuota", "ubicacion": f"Cuota «{c['nombre']}»", "campo": "condición",
                        "desde": None})
    return out


def texto_ocultas(usos: Iterable[Mapping[str, Any]]) -> list[str]:
    """C98, R98.5: un mensaje por pregunta oculta que nombra a quién la usa, para arreglarlo primero."""
    por: dict[str, list[str]] = {}
    for u in usos:
        por.setdefault(u["pregunta"], []).append(f"{u['ubicacion']} ({u['campo']})")
    return [f"{q} {OCULTA_USADA}: {'; '.join(lugares)}. Quitá esas referencias o volvé a mostrarla"
            for q, lugares in por.items()]


# C44, R44.2: qué tipo de origen sirve para precargar cada tipo de pregunta.
_PRECARGA = {
    "simple": {"simple"}, "multiple": {"multiple", "simple"}, "numero": {"numero", "codigo", "formula"},
    "codigo": {"codigo", "numero"}, "texto": {"texto", "simple", "numero", "codigo", "fecha", "hora", "formula"},
    "fecha": {"fecha"}, "hora": {"hora"},
}
# Y con una propiedad de la guía, según su tipo en el catálogo (C12).
PRECARGA_GUIA = {
    "simple": {"categorica"}, "multiple": {"categorica"}, "numero": {"numerica"}, "codigo": {"numerica"},
    "texto": {"texto", "numerica", "categorica"}, "fecha": {"texto"}, "hora": {"texto"},
}


def _compatibles(origen: str, destino: str) -> bool:
    return origen in _PRECARGA.get(destino, set())


def avisos_definicion(definicion: Mapping[str, Any]) -> list[str]:
    """Lo que el guardado avisa sin rechazar (C37, R37.7: un código con dos textos entre orígenes)."""
    avisos = []
    for qid, lugar in _orden(definicion).items():
        q = lugar["q"]
        if es_enunciado(q) and not str(q.get("texto") or "").strip():
            # C91: el editor lo crea vacío y el guardado en vivo no lo puede rechazar.
            avisos.append(f"{qid}: enunciado sin texto")
        for campo in ("opciones_desde", "filas_desde"):
            textos: dict[str, tuple[str, str]] = {}
            for o in _origenes(q.get(campo)):
                for x in opciones_estaticas(definicion, o["pregunta"]):
                    previo = textos.setdefault(x["codigo"], (x["texto"], o["pregunta"]))
                    if previo[0] != x["texto"]:
                        avisos.append(f"{qid}: el código {x['codigo']} es «{previo[0]}» en {previo[1]} y «{x['texto']}» "
                                      f"en {o['pregunta']}; se muestra el primero")
        # C84: Rotar reparte parejo una lista fija; si la lista cambia de largo según el caso, deja de ser exacto.
        variables = [k for k in ("opciones_desde", "cascada_de", "opciones_al_azar") if k in q] \
            if q.get("aleatorizar_opciones") == ROTAR else []
        variables += [k for k in ("filas_desde", "filas_veces") if k in q] if q.get("aleatorizar_filas") == ROTAR else []
        if variables:
            avisos.append(f"{qid}: rota una lista que cambia según el caso ({', '.join(variables)}); "
                          "el reparto entre los casos no va a ser exacto")
    return avisos


def _profundidad(doc: Any) -> int:
    """Profundidad máxima de un documento JSON, sin recursión."""
    maxima, pila = 0, [(doc, 1)]
    while pila:
        nodo, prof = pila.pop()
        maxima = max(maxima, prof)
        if isinstance(nodo, dict):
            pila.extend((v, prof + 1) for v in nodo.values())
        elif isinstance(nodo, list):
            pila.extend((v, prof + 1) for v in nodo)
    return maxima


def _expresiones(definicion: Mapping[str, Any]):
    """Todas las expresiones del cuestionario, con su ubicación."""
    for b in definicion["bloques"]:
        if "mostrar_si" in b:
            yield f"{b['id']}.mostrar_si", b["mostrar_si"]
        if isinstance((b.get("repetir") or {}).get("veces"), dict):
            yield f"{b['id']}.repetir.veces", b["repetir"]["veces"]
        for p in b["pantallas"]:
            if "mostrar_si" in p:
                yield f"{p['id']}.mostrar_si", p["mostrar_si"]
            for i, r in enumerate(p.get("siguiente", [])):
                if "si" in r:
                    yield f"{p['id']}.siguiente[{i}]", r["si"]
            for i, v in enumerate(p.get("validaciones", [])):
                yield f"{p['id']}.validaciones[{i}]", v["si"]
            for q in p["preguntas"]:
                if "mostrar_si" in q:
                    yield f"{q['id']}.mostrar_si", q["mostrar_si"]
                if "expresion" in q:
                    yield f"{q['id']}.expresion", q["expresion"]
                if isinstance(q.get("filas_veces"), dict):
                    yield f"{q['id']}.filas_veces", q["filas_veces"]
                for o in q.get("opciones", []) + q.get("filas", []):
                    if "mostrar_si" in o:
                        yield f"{q['id']}.{o['codigo']}.mostrar_si", o["mostrar_si"]
                for c in q.get("columnas", []):
                    if "mostrar_si" in c:
                        yield f"{q['id']}.{c['id']}.mostrar_si", c["mostrar_si"]
                    for o in c.get("opciones", []):
                        if "mostrar_si" in o:
                            yield f"{q['id']}.{c['id']}.{o['codigo']}.mostrar_si", o["mostrar_si"]


def _condiciones(definicion: Mapping[str, Any]):
    """Las expresiones con una ubicación legible, como la de los textos: (ubicación, campo, expresión)."""
    for b in definicion.get("bloques", []):
        if "mostrar_si" in b:
            yield f"Bloque {b['id']}", "mostrar solo si", b["mostrar_si"]
        if isinstance((b.get("repetir") or {}).get("veces"), dict):
            yield f"Bloque {b['id']}", "cantidad de vueltas", b["repetir"]["veces"]
        for p in b.get("pantallas", []):
            lugar = f"Bloque {b['id']} › Pantalla {p['id']}"
            if "mostrar_si" in p:
                yield lugar, "mostrar solo si", p["mostrar_si"]
            for i, r in enumerate(p.get("siguiente", [])):
                if "si" in r:
                    yield lugar, f"flujo, regla {i + 1}", r["si"]
            for i, v in enumerate(p.get("validaciones", [])):
                yield lugar, f"validación {i + 1}", v.get("si")
            for q in p.get("preguntas", []):
                lq = f"{lugar} › Pregunta {q['id']}"
                if "mostrar_si" in q:
                    yield lq, "mostrar solo si", q["mostrar_si"]
                if "expresion" in q:
                    yield lq, "fórmula", q["expresion"]
                if isinstance(q.get("filas_veces"), dict):
                    yield lq, "cantidad de filas", q["filas_veces"]
                for o in q.get("opciones", []) + q.get("filas", []):
                    if "mostrar_si" in o:
                        yield lq, f"mostrar solo si de {o['codigo']}", o["mostrar_si"]
                for c in q.get("columnas", []):
                    if "mostrar_si" in c:
                        yield lq, f"mostrar solo si de la columna {c['id']}", c["mostrar_si"]
                    for o in c.get("opciones", []):
                        if "mostrar_si" in o:
                            yield lq, f"mostrar solo si de la opción {o['codigo']} de la columna {c['id']}", o["mostrar_si"]


# Columnas reservadas de la guía que el cuestionario y las cuotas pueden citar como propiedad (C14):
# están en el caso, no en el catálogo, y el catálogo no admite esas claves.
RESERVADAS_GUIA = ("estrato", "area")

# ─────────────────────────── referencias en los textos (C13) ───────────────────────────

_LLAVE = re.compile(r"\{([^{}]*)\}")
_REF_GUIA = re.compile(r"guia\.([a-z][a-z0-9_]*)")
_REF_VAR = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)(\[[A-Za-z0-9_-]+\])?((?:\.[A-Za-z0-9_]+)*)")
_FORMA = "se escribe {guia.clave}, {VARIABLE} o {VARIABLE.texto}, sin espacios ni tildes"


def textos(definicion: Mapping[str, Any]):
    """Cada texto que el puesto muestra con referencias reemplazadas: (ubicación, campo, texto)."""
    pres = definicion.get("presentacion") or {}
    for k, campo in (("texto", "speech"), ("ayuda", "ayuda")):
        if pres.get(k):
            yield "Presentación", campo, pres[k]
    for b in definicion.get("bloques", []):
        for p in b.get("pantallas", []):
            lugar = f"Bloque {b['id']} › Pantalla {p['id']}"
            for k, campo in (("texto", "speech"), ("ayuda", "ayuda")):
                if p.get(k):
                    yield lugar, campo, p[k]
            for q in p.get("preguntas", []):
                lq = f"{lugar} › Pregunta {q['id']}"
                for k, campo in (("texto", "texto de la pregunta"), ("ayuda", "ayuda")):
                    if q.get(k):
                        yield lq, campo, q[k]
                nombre = "columna" if q.get("tipo") == "grilla" else "opción"
                for o in q.get("opciones", []):
                    if o.get("texto"):
                        yield lq, f"{nombre} {o['codigo']}", o["texto"]
                for f in q.get("filas", []):
                    if f.get("texto"):
                        yield lq, f"fila {f['codigo']}", f["texto"]
                for c in q.get("columnas", []):
                    if c.get("texto"):
                        yield lq, f"columna {c['id']}", c["texto"]
                    for o in c.get("opciones", []):
                        if o.get("texto"):
                            yield lq, f"columna {c['id']}, opción {o['codigo']}", o["texto"]


def _variables(definicion: Mapping[str, Any]) -> tuple[set[str], set[str], set[str]]:
    """Lo que {X} puede nombrar —preguntas, filas de grilla y de suma, celdas de tabla, «otro» y las
    vueltas P6[k]—, lo que admite {X.texto} y las preguntas cuyas vueltas salen de una expresión (en
    esas, cualquier código entre corchetes es válido)."""
    nombres: set[str] = set()
    con_texto: set[str] = set()
    abiertas: set[str] = set()
    for b in definicion.get("bloques", []):
        vueltas = vueltas_estaticas(definicion, b)
        for p in b.get("pantallas", []):
            for q in p.get("preguntas", []):
                if es_enunciado(q):
                    continue                  # C91: no tiene valor que mostrar
                propios = {q["id"]}
                if q.get("tipo") in ("simple", "multiple", "ranking"):
                    con_texto.add(q["id"])
                if any(o.get("otro") for o in opciones_estaticas(definicion, q["id"])):
                    propios.add(f"{q['id']}.otro")
                if q.get("tipo") in ("grilla", "suma", "tabla"):
                    filas = filas_estaticas(definicion, q) or []
                    if q["tipo"] == "tabla":
                        propios.update(f"{q['id']}.{f['codigo']}.{c['id']}" for f in filas for c in q.get("columnas", []))
                    else:
                        propios.update(f"{q['id']}.{f['codigo']}" for f in filas)
                nombres.update(propios)
                if b.get("repetir"):
                    if vueltas is None:
                        abiertas.add(q["id"])
                    for x in vueltas or []:
                        nombres.update(f"{q['id']}[{x['codigo']}]{v[len(q['id']):]}" for v in propios)
                        if q["id"] in con_texto:
                            con_texto.add(f"{q['id']}[{x['codigo']}]")
    return nombres, con_texto, abiertas


def claves_guia(definicion: Mapping[str, Any]) -> list[str]:
    """Las propiedades del catálogo que el cuestionario cita, en textos o condiciones, en orden de aparición."""
    vistas: dict[str, None] = {}
    for _, _, t in textos(definicion):
        for m in _LLAVE.finditer(t):
            g = _REF_GUIA.fullmatch(m.group(1))
            if g:
                vistas.setdefault(g.group(1), None)
    for _, _, e in _condiciones(definicion):
        for clave in sorted(ex.propiedades(e)):
            vistas.setdefault(clave, None)
    for _, lugar in _orden(definicion).items():
        pre = lugar["q"].get("precargar") or {}
        if "guia" in pre:
            vistas.setdefault(pre["guia"], None)
    return [k for k in vistas if k not in RESERVADAS_GUIA]


def validar_referencias(definicion: Mapping[str, Any], catalogo: Mapping[str, Any]) -> list[dict]:
    """Toda llave de un texto contra la gramática y contra lo que existe (C13), y desde C14 también
    cada operando {"guia": …} de una condición; desde C44, la propiedad con que se precarga.

    `catalogo` es clave → activa, o clave → {"activa", "tipo", "categorias"} para revisar también la
    precarga. Devuelve un error por referencia, con dónde está.
    """
    nombres, con_texto, abiertas = _variables(definicion)
    enunciados = {qid for qid, l in _orden(definicion).items() if es_enunciado(l["q"])}
    errores: list[dict] = []

    def activa(clave: str) -> bool:
        c = catalogo[clave]
        return c.get("activa", True) if isinstance(c, Mapping) else bool(c)

    def propiedad(clave: str) -> str | None:
        if clave in RESERVADAS_GUIA:
            return None
        if clave not in catalogo:
            return f"la propiedad de guía «{clave}» no existe en el catálogo"
        if not activa(clave):
            return f"la propiedad de guía «{clave}» está desactivada"
        return None

    def existe(var: str) -> bool:
        if var in nombres:
            return True
        m = _VUELTA.match(var)
        return bool(m) and m.group(1) in abiertas and f"{m.group(1)}{m.group(3)}" in nombres

    for lugar, campo, t in textos(definicion):
        def error(ref: str, msg: str) -> None:
            errores.append({"ubicacion": lugar, "campo": campo, "referencia": ref, "error": msg})  # noqa: B023

        for m in _LLAVE.finditer(t):
            ref, cuerpo = m.group(0), m.group(1)
            g = _REF_GUIA.fullmatch(cuerpo)
            v = _REF_VAR.fullmatch(cuerpo)
            if g:
                msg = propiedad(g.group(1))
                if msg:
                    error(ref, msg)
            elif cuerpo.strip().startswith("ficha."):
                error(ref, f"{{ficha.x}} ya no existe: usá {{guia.{cuerpo.strip()[6:].strip()}}} con una propiedad del catálogo")
            elif cuerpo in ("iter.codigo", "iter.texto"):
                if not lugar.startswith(tuple(f"Bloque {b['id']} " for b in definicion.get("bloques", []) if b.get("repetir"))):
                    error(ref, f"{ref} solo vale dentro de un bloque que se repite")
            elif v and v.group(1) in enunciados:
                error(ref, f"«{v.group(1)}» es un enunciado: no tiene valor que mostrar")
            elif v and v.group(1) != "guia":
                var = v.group(1) + (v.group(2) or "")
                if v.group(3) == ".texto":
                    base = v.group(1)
                    if not existe(var):
                        error(ref, f"la variable «{var}» no está definida en el cuestionario")
                    elif base not in con_texto:
                        error(ref, f"«{var}» no es una pregunta simple o múltiple: {{{var}.texto}} no tiene etiqueta que mostrar")
                elif not existe(cuerpo):
                    error(ref, f"la variable «{cuerpo}» no está definida en el cuestionario")
            else:
                error(ref, f"no es una referencia válida: {_FORMA}")
        resto = _LLAVE.sub("", t)
        if "{" in resto or "}" in resto:
            error("{" if "{" in resto else "}", "hay una llave sin cerrar o sin abrir")
    for lugar, campo, e in _condiciones(definicion):
        for clave in sorted(ex.propiedades(e)):
            msg = propiedad(clave)
            if msg:
                errores.append({"ubicacion": lugar, "campo": campo, "referencia": f'{{"guia": "{clave}"}}', "error": msg})
    for qid, lugar in _orden(definicion).items():
        q = lugar["q"]
        clave = (q.get("precargar") or {}).get("guia")
        if not clave:
            continue
        donde = f"Bloque {lugar['bloque']['id']} › Pantalla {lugar['pantalla']} › Pregunta {qid}"
        ref = f'{{"guia": "{clave}"}}'
        msg = propiedad(clave)
        if msg:
            errores.append({"ubicacion": donde, "campo": "precargar", "referencia": ref, "error": msg})
            continue
        c = catalogo.get(clave)
        if isinstance(c, Mapping) and c.get("tipo") and c["tipo"] not in PRECARGA_GUIA.get(q["tipo"], set()):
            errores.append({"ubicacion": donde, "campo": "precargar", "referencia": ref,
                            "error": f"la propiedad «{clave}» es {c['tipo']} y no sirve para precargar una pregunta {q['tipo']}"})
        elif isinstance(c, Mapping) and c.get("tipo") == "categorica" and q["tipo"] in ("simple", "multiple"):
            propios = {o["codigo"] for o in opciones_estaticas(definicion, qid)}
            faltan = sorted({x["clave"] for x in c.get("categorias") or []} - propios)
            if faltan:
                errores.append({"ubicacion": donde, "campo": "precargar", "referencia": ref,
                                "error": f"las categorías de «{clave}» tienen que ser códigos de la pregunta (faltan {', '.join(faltan)})"})
    return errores


def describir(error: Mapping[str, str]) -> str:
    """Un error de referencia en una línea, para mensajes de texto."""
    return f"{error['ubicacion']} · {error['campo']}: {error['referencia']} — {error['error']}"


# ──────────────────────────────────── motor ────────────────────────────────────

def _vacio(v: Any) -> bool:
    return v is None or v == "" or v == []


# C85, R85.1 y R85.3: la marca de la exportación que dice si se corrigió una precarga. Son tres estados:
# 2 es «no se vio» (oculta por una condición, fuera del recorrido o la entrevista no llegó), que no es
# ni corrección ni lo contrario. Sin marca (vacío) es que el caso no traía el dato: no hubo precarga.
NO_CORREGIDA, CORREGIDA, NO_VISTA = 0, 1, 2
ETIQUETAS_CORREGIDA = {"0": "No corregida", "1": "Corregida", "2": "No se vio"}


def misma_respuesta(tipo: str, a: Any, b: Any) -> bool:
    """C85, R85.2: si dos respuestas de una pregunta `tipo` son el mismo valor, no el mismo texto.

    Un número reescrito igual («35», 35, «35.0») no cambia; una múltiple es un conjunto (el orden en que
    se marcaron no importa) y acepta un código suelto, que es lo que precarga una simple; el resto se
    compara como texto sin los blancos de los bordes, que el puesto recorta al leer. Borrar lo precargado
    es cambiarlo. Solo lo usa el servidor (la exportación): el navegador no calcula la marca."""
    if _vacio(a) or _vacio(b):
        return _vacio(a) and _vacio(b)
    if tipo == "multiple":
        conjunto = lambda v: {str(x).strip() for x in (v if isinstance(v, list) else [v])}  # noqa: E731
        return conjunto(a) == conjunto(b)
    if tipo in ("numero", "codigo"):
        na, nb = ex._numero(a), ex._numero(b)
        if na is not None and nb is not None:
            return na == nb
    return str(a).strip() == str(b).strip()


# {VAR}, {VAR.texto}, {P6[3]}, {P6[3].texto}, {T.3.edad}, {iter.codigo}, {guia.clave} (C13, C38, C49).
_PIPE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*(?:\[[A-Za-z0-9_-]+\])?(?:\.[A-Za-z0-9_]+)*)\}")
_VUELTA = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\[([A-Za-z0-9_-]+)\](.*)$")
_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_ENTERO = re.compile(r"^-?\d+$")
MAX_VUELTAS = 50
# C101: cuántos juegos de vueltas recuerda cada bloque (el almacén y lo que cuenta en la pantalla, a lo sumo).
_MEMO_VUELTAS = 4
# Tipos cuya lista (de opciones o de filas) se arma en el momento: si queda vacía, la pregunta no se
# muestra, y una pantalla que se queda sin preguntas por eso se saltea (C37, C48, C49).
_DINAMICAS = ("opciones_desde", "filas_desde", "filas_veces", "cascada_de")


def _con_texto(p: Mapping[str, Any]) -> bool:
    """C75: si la pantalla tiene texto propio para mostrar (el speech o la ayuda)."""
    return any(str(p.get(k) or "").strip() for k in ("texto", "ayuda"))


def pantallas_que_pueden_quedar_vacias(definicion: Mapping[str, Any]) -> list[dict]:
    """C75: las pantallas que, según las respuestas, pueden quedar sin preguntas visibles y sin texto,
    y entonces no se muestran. `con_reglas` dice si tienen reglas de flujo, que en ese caso no corren
    (R75.5): son las que pueden cambiar el recorrido de un cuestionario ya publicado."""
    out = []
    for b in definicion.get("bloques", []):
        for p in b.get("pantallas", []):
            if _con_texto(p):
                continue
            # Una pregunta sin condición ni lista que se arme en el momento siempre se ve. Un enunciado
            # sin condición también (C91), salvo que la pantalla tenga una lista que se arma en el momento
            # (no oculta): el enunciado vale como el texto de la pantalla y no sostiene esa lista vacía.
            # Es la misma regla que Motor.pantalla_visible.
            qs = p.get("preguntas", [])
            dinamica = any(k in q for q in qs if not q.get("oculta") for k in _DINAMICAS)
            if any("mostrar_si" not in q and not any(k in q for k in _DINAMICAS) and not q.get("oculta")
                   and not (dinamica and es_enunciado(q))
                   for q in qs):
                continue
            out.append({"bloque": b["id"], "pantalla": p["id"], "con_reglas": bool(p.get("siguiente"))})
    return out


# C95: por qué una pantalla no puede tener avance automático. Gemelo de MOTIVOS en web/js/avance.js (los
# mismos códigos y los mismos textos; la batería tests/compartidos/avance.json corre contra los dos).
MOTIVOS_SIN_AVANCE = {
    "preguntas": "tiene que tener una sola pregunta (los enunciados no cuentan)",
    "tipo": "la pregunta tiene que ser simple",
    "fin": "una regla de flujo termina la entrevista y después del fin no hay Volver",
}


def cuenta_para_avance(q: Mapping[str, Any]) -> bool:
    """C95, R95.2: si la pregunta cuenta para «una sola pregunta». No cuentan el enunciado (C91), la fórmula
    (no se muestra ni se contesta) ni la oculta (C98)."""
    return q.get("tipo") not in (ENUNCIADO, "formula") and not q.get("oculta")


def motivo_sin_avance(p: Mapping[str, Any]) -> str | None:
    """C95: None si la pantalla puede tener avance automático; si no, el código del motivo
    ('preguntas', 'tipo' o 'fin', claves de MOTIVOS_SIN_AVANCE). Es estático: `mostrar_si` no se mira.
    'fin' es R95.4 en INVOKE 2: la única transición sin Volver que la definición puede prever es una regla
    de flujo que termina la entrevista (en el link de prueba el fin cierra la entrevista en el acto)."""
    cuentan = [q for q in p.get("preguntas", []) if cuenta_para_avance(q)]
    if len(cuentan) != 1:
        return "preguntas"
    if cuentan[0].get("tipo") != "simple":
        return "tipo"
    if any("fin" in r for r in p.get("siguiente", [])):
        return "fin"
    return None


def partir(pid: str) -> tuple[str, str | None]:
    """«S5[3]» → («S5», «3»); «S5» → («S5», None). Lo mismo para variables: «P6[3].otro» → («P6», «3»)."""
    m = _VUELTA.match(pid)
    return (m.group(1), m.group(2)) if m else (pid, None)


def _a_texto(v: Any) -> str:
    """Un valor citado en un texto, como lo escribe motor.js (String): un booleano (una fórmula) es «true» o «false»."""
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _escapar_html(texto: str) -> str:
    from .formato import escapar
    return escapar(texto)


_FALTA = object()


def _mismo(a: Any, b: Any) -> bool:
    """Igualdad estricta de valores de respuesta para la memoria de las vueltas: «1», 1, 1.0 y True no son lo
    mismo (un texto los escribe distinto)."""
    if a is b:
        return True
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_mismo(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_mismo(a[k], b[k]) for k in a)
    return a == b


class _Lectura(Mapping):
    """Las respuestas, anotando qué se leyó (con su valor, o _FALTA si no estaba). Si alguien las recorre enteras
    (`todo`), lo calculado depende de todo y no se memoriza."""

    def __init__(self, r: Mapping[str, Any]) -> None:
        self.r = r
        self.leidas: dict[str, Any] = {}
        self.todo = False

    def get(self, k: str, defecto: Any = None) -> Any:
        v = self.r.get(k, _FALTA)
        self.leidas.setdefault(k, v)
        return defecto if v is _FALTA else v

    def __getitem__(self, k: str) -> Any:
        v = self.get(k, _FALTA)
        if v is _FALTA:
            raise KeyError(k)
        return v

    def __contains__(self, k: object) -> bool:
        return self.get(k, _FALTA) is not _FALTA  # type: ignore[arg-type]

    def __bool__(self) -> bool:
        return True

    def __iter__(self):
        self.todo = True
        return iter(self.r)

    def __len__(self) -> int:
        self.todo = True
        return len(self.r)


_CABEZA = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*")


class _VistaVuelta(Mapping):
    """Las respuestas vistas desde la vuelta `codigo` (C38): «P6» (y «P6.otro», «P6.a») de una pregunta del bloque
    es «P6[codigo]» (y «P6[codigo].otro»…) si está; si no, lo que haya bajo «P6». Sin copiar r (C101)."""

    def __init__(self, r: Mapping[str, Any], codigo: str, propias: set[str]) -> None:
        self.r, self.codigo, self.propias = r, codigo, propias

    def _alias(self, k: str) -> str | None:
        m = _CABEZA.match(k)
        if not m or m.group(0) not in self.propias or k[m.end():m.end() + 1] == "[":
            return None
        return f"{m.group(0)}[{self.codigo}]{k[m.end():]}"

    def get(self, k: str, defecto: Any = None) -> Any:
        a = self._alias(k) if isinstance(k, str) else None
        if a is not None:
            v = self.r.get(a, _FALTA)
            if v is not _FALTA:
                return v
        return self.r.get(k, defecto)

    def __getitem__(self, k: str) -> Any:
        v = self.get(k, _FALTA)
        if v is _FALTA:
            raise KeyError(k)
        return v

    def __contains__(self, k: object) -> bool:
        return self.get(k, _FALTA) is not _FALTA  # type: ignore[arg-type]

    def __bool__(self) -> bool:
        return True

    def _claves(self) -> dict[str, None]:
        claves = dict.fromkeys(self.r)
        for k in self.r:
            base, cod = partir(k)
            if cod == self.codigo and base in self.propias:
                claves[base + _VUELTA.match(k).group(3)] = None
        return claves

    def __iter__(self):
        return iter(self._claves())

    def __len__(self) -> int:
        return len(self._claves())


@dataclass
class Resultado:
    pantalla: str | None = None
    fin: int | None = None


@dataclass
class Motor:
    definicion: Mapping[str, Any]
    # Valores de las propiedades de guía del caso (C13): la clave de la categoría en una
    # categórica, el número en una numérica. Es lo que ven las expresiones.
    guia: Mapping[str, Any] = field(default_factory=dict)
    semilla: int = 0
    # Lo que se muestra de cada propiedad en un texto: la etiqueta de la categoría, no su clave.
    guia_textos: Mapping[str, str] = field(default_factory=dict)
    # C84: el ordinal de rotación del caso en su estudio. None: se usa la semilla.
    rotacion: int | None = None

    def _ordenar(self, items: list, modo: Any, clave: str, fijo=lambda x: False) -> list:
        """C84, R84.2: el modo es del elemento. "rotar" corre en forma cíclica; cualquier otro valor
        verdadero baraja con la semilla, igual que antes de C84; falso deja el orden escrito."""
        if modo == ROTAR:
            return rotar(items, self.semilla if self.rotacion is None else self.rotacion, fijo)
        if modo:
            return barajar(items, self.semilla, clave, fijo)
        return list(items)

    def __post_init__(self) -> None:
        self._pantallas: dict[str, dict] = {}
        self._bloque_de: dict[str, dict] = {}
        self._secuencia: list[str] = []
        self._por_bloque: list[tuple[dict, list[str]]] = []
        self._excluidas: set[str] = set()
        self._preguntas: dict[str, dict] = {}
        self._bloque_de_pregunta: dict[str, dict] = {}
        self._vars_bloque: dict[str, set[str]] = {}
        # C101: la pantalla de cada pregunta, para repartir las respuestas por pantalla (pantalla_de).
        self._pantalla_de_pregunta: dict[str, str] = {}
        bloques = list(self.definicion["bloques"])
        # C42, R42.1: cada grupo de bloques se baraja entre las posiciones que ocupa.
        indice = {b["id"]: i for i, b in enumerate(bloques)}
        for g, grupo in enumerate(self.definicion.get("aleatorizar_bloques", [])):
            pos = sorted(indice[x] for x in dict.fromkeys(grupo) if x in indice)
            for i, b in zip(pos, barajar([bloques[i] for i in pos], self.semilla, f"bloques:{g}")):
                bloques[i] = b
        # C84: los grupos de rotar_bloques se corren en forma cíclica entre las posiciones que ocupan.
        for grupo in self.definicion.get("rotar_bloques", []):
            pos = sorted(indice[x] for x in dict.fromkeys(grupo) if x in indice)
            for i, b in zip(pos, self._ordenar([bloques[i] for i in pos], ROTAR, "")):
                bloques[i] = b
        self.orden_bloques: list[str] = [b["id"] for b in bloques]
        for b in bloques:
            pantallas = self._ordenar(list(b["pantallas"]), b.get("aleatorizar"), b["id"])
            if b.get("mostrar_al_azar"):
                # C42, R42.3: k de las pantallas; las otras quedan en la secuencia pero no se muestran.
                elegidas = {p["id"] for p in barajar(list(b["pantallas"]), self.semilla, b["id"] + ":al_azar")[: b["mostrar_al_azar"]]}
                self._excluidas.update(p["id"] for p in b["pantallas"] if p["id"] not in elegidas)
            self._por_bloque.append((b, [p["id"] for p in pantallas]))
            self._vars_bloque[b["id"]] = set()
            for p in pantallas:
                self._pantallas[p["id"]] = p
                self._bloque_de[p["id"]] = b
                self._secuencia.append(p["id"])
                for q in p["preguntas"]:
                    self._preguntas[q["id"]] = q
                    self._bloque_de_pregunta[q["id"]] = b
                    self._pantalla_de_pregunta[q["id"]] = p["id"]
                    self._vars_bloque[b["id"]].add(q["id"])
        self.rama = self._elegir_rama()
        # C101: las vueltas de cada bloque ya calculadas, con lo que se leyó para calcularlas (ver vueltas).
        self._memo_vueltas: dict[str, list[tuple[dict[str, Any], list[dict]]]] = {}

    def _elegir_rama(self) -> str | None:
        """C42, R42.4: la rama del caso, determinística según la semilla y en proporción a los pesos."""
        ramas = self.definicion.get("ramas") or []
        if not ramas:
            return None
        total = sum(r["peso"] for r in ramas)
        x = mulberry32(fnv1a(f"{self.semilla}:ramas"))() * total
        acumulado = 0.0
        for r in ramas:
            acumulado += r["peso"]
            if x < acumulado:
                return r["id"]
        return ramas[-1]["id"]

    # ── contexto de una vuelta (C38) ──

    def _contexto(self, it: Mapping[str, Any] | None) -> dict:
        return {"iter": {"codigo": it["codigo"], "texto": it["texto"]} if it else None, "rama": self.rama}

    def _vista(self, r: Mapping[str, Any], it: Mapping[str, Any] | None) -> Mapping[str, Any]:
        """Dentro de una vuelta, P6 es P6[codigo]: las respuestas de la vuelta en curso, sin corchetes.
        C101: es una vista sobre r (_VistaVuelta), no una copia: se arma en cada texto y cada expresión de la vuelta."""
        if not it:
            return r
        return _VistaVuelta(r, it["codigo"], self._vars_bloque.get(it["bloque"], set()))

    def _ev(self, expr: Any, r: Mapping[str, Any], it: Mapping[str, Any] | None = None) -> Any:
        return ex.evaluar(expr, self._vista(r, it), self.guia, self._contexto(it))

    def _visible(self, nodo: Mapping[str, Any], r: Mapping[str, Any], it: Mapping[str, Any] | None = None) -> bool:
        if "mostrar_si" not in nodo:
            return True
        return ex.verdadero(self._ev(nodo["mostrar_si"], r, it))

    def vueltas(self, bloque: Mapping[str, Any], r: Mapping[str, Any]) -> list[dict]:
        """Las vueltas de un bloque que se repite, en orden: [{codigo, texto}]. Vacío si no se repite.

        C101: recorrer y en_recorrido las piden en cada pantalla (secuencia_de, iteracion), así que se memorizan
        por bloque junto con las respuestas que se leyeron para calcularlas (_Lectura): mientras esas respuestas
        no cambien, el resultado es el mismo. Si el cálculo recorrió todas las respuestas, no se memoriza. La
        guía, la semilla y la rotación son del motor y no cambian. Sin cambio de semántica (lo mismo en motor.js)."""
        rep = bloque.get("repetir")
        if not rep:
            return []
        memo = self._memo_vueltas.setdefault(bloque["id"], [])
        for leidas, items in memo:
            if all(_mismo(r.get(k, _FALTA), v) for k, v in leidas.items()):
                return [dict(x) for x in items]
        lectura = _Lectura(r)
        items = self._vueltas(bloque, lectura)
        if not lectura.todo:
            memo.insert(0, (lectura.leidas, [dict(x) for x in items]))
            del memo[_MEMO_VUELTAS:]
        return items

    def _vueltas(self, bloque: Mapping[str, Any], r: Mapping[str, Any]) -> list[dict]:
        rep = bloque["repetir"]
        if "veces" in rep:
            n = rep["veces"] if isinstance(rep["veces"], int) else ex._numero(self._ev(rep["veces"], r))
            n = max(0, min(MAX_VUELTAS, int(n))) if n is not None else 0
            items = [{"codigo": str(i), "texto": str(i)} for i in range(1, n + 1)]
        else:
            items = [{"codigo": o["codigo"], "texto": self.texto(o.get("texto"), r)}
                     for o in self._de_origen({"pregunta": rep["por"], "tomar": rep.get("tomar", "elegidas")}, r)]
        return self._ordenar(items, bloque.get("aleatorizar"), bloque["id"] + ":vueltas")

    def iteracion(self, pid: str, r: Mapping[str, Any]) -> dict | None:
        """La vuelta de una pantalla «S5[3]»: {bloque, codigo, texto, n, de}; None fuera de un bloque que se repite."""
        base, cod = partir(pid)
        if cod is None:
            return None
        b = self._bloque_de[base]
        items = self.vueltas(b, r)
        for i, x in enumerate(items):
            if x["codigo"] == cod:
                return {"bloque": b["id"], "codigo": cod, "texto": x["texto"], "n": i + 1, "de": len(items)}
        return {"bloque": b["id"], "codigo": cod, "texto": cod, "n": 0, "de": len(items)}

    def _instancia(self, q: Mapping[str, Any], it: Mapping[str, Any] | None) -> dict:
        if not it:
            return dict(q)
        return {**q, "id": f"{q['id']}[{it['codigo']}]", "iteracion": dict(it)}

    # ── orden y visibilidad ──

    @property
    def secuencia(self) -> list[str]:
        """Las pantallas en el orden del caso, sin expandir las vueltas."""
        return list(self._secuencia)

    def secuencia_de(self, r: Mapping[str, Any]) -> list[str]:
        """La secuencia con las vueltas expandidas según las respuestas: S5[2], S6[2], S5[5], S6[5]…"""
        out: list[str] = []
        for b, pids in self._por_bloque:
            if b.get("repetir"):
                for x in self.vueltas(b, r):
                    out.extend(f"{pid}[{x['codigo']}]" for pid in pids)
            else:
                out.extend(pids)
        return out

    def pantallas_de(self, bid: str) -> list[str]:
        """C84, R84.4: las pantallas de un bloque en el orden del caso, sin las que el k de n dejó fuera."""
        for b, pids in self._por_bloque:
            if b["id"] == bid:
                return [pid for pid in pids if pid not in self._excluidas]
        return []

    def pantalla(self, pid: str) -> dict:
        """La definición de una pantalla, también de una vuelta («S5[3]» → S5)."""
        return self._pantallas[partir(pid)[0]]

    def _de_origen(self, origen: Mapping[str, Any], r: Mapping[str, Any]) -> list[dict]:
        """C37: las opciones de la pregunta de origen que corresponden, en su orden y con sus marcas."""
        src = self._preguntas.get(origen["pregunta"])
        if src is None:
            return []
        tomar = origen.get("tomar", "elegidas")
        v = r.get(src["id"])
        elegidas = {str(x) for x in v} if isinstance(v, list) else (set() if _vacio(v) else {str(v)})
        out = []
        for o in self._opciones_base(src, r):
            if not self._visible(o, r):
                continue
            elegida = o["codigo"] in elegidas
            if (tomar == "elegidas" and not elegida) or (tomar == "no_elegidas" and elegida):
                continue
            n = {k: o[k] for k in ("codigo", "texto", "exclusiva", "fija") if k in o}
            if o.get("otro") and elegida and not _vacio(r.get(f"{src['id']}.otro")):
                n["texto"] = f"{o['texto']}: {r.get(src['id'] + '.otro')}"
            out.append(n)
        return out

    def _heredadas(self, desde: Any, r: Mapping[str, Any]) -> list[dict]:
        out: dict[str, dict] = {}
        for origen in desde if isinstance(desde, list) else [desde]:
            for o in self._de_origen(origen, r):
                out.setdefault(o["codigo"], o)
        return list(out.values())

    def _opciones_base(self, q: Mapping[str, Any], r: Mapping[str, Any]) -> list[dict]:
        """Las opciones antes de barajar y de las condiciones: las heredadas (C37), las propias al final,
        la cascada (C48) y las k al azar (C42)."""
        it = q.get("iteracion")
        propias = list(q.get("opciones", []))
        if "opciones_desde" in q:
            heredadas = self._heredadas(q["opciones_desde"], self._vista(r, it))
            codigos = {o["codigo"] for o in heredadas}
            ops = heredadas + [o for o in propias if o["codigo"] not in codigos]
        else:
            ops = propias
        if q.get("cascada_de"):
            padre = self._vista(r, it).get(q["cascada_de"])
            ops = [o for o in ops if "padre" not in o or (not _vacio(padre) and o["padre"] == str(padre))]
        if q.get("opciones_al_azar"):
            libres = [o for o in ops if not o.get("fija")]
            elegidas = {id(o) for o in barajar(libres, self.semilla, q["id"] + ":al_azar")[: q["opciones_al_azar"]]}
            ops = [o for o in ops if o.get("fija") or id(o) in elegidas]
        return ops

    def _filas_base(self, q: Mapping[str, Any], r: Mapping[str, Any]) -> list[dict]:
        it = q.get("iteracion")
        if "filas_veces" in q:
            n = q["filas_veces"] if isinstance(q["filas_veces"], int) else ex._numero(self._ev(q["filas_veces"], r, it))
            n = max(0, min(MAX_VUELTAS, int(n))) if n is not None else 0
            return [{"codigo": str(i), "texto": str(i)} for i in range(1, n + 1)]
        propias = list(q.get("filas", []))
        if "filas_desde" in q:
            heredadas = self._heredadas(q["filas_desde"], self._vista(r, it))
            codigos = {o["codigo"] for o in heredadas}
            return heredadas + [f for f in propias if f["codigo"] not in codigos]
        return propias

    def opciones(self, pregunta: Mapping[str, Any], respuestas: Mapping[str, Any]) -> list[dict]:
        it = pregunta.get("iteracion")
        ops = self._opciones_base(pregunta, respuestas)
        ops = self._ordenar(ops, pregunta.get("aleatorizar_opciones"), pregunta["id"] + ":opciones",
                            fijo=lambda o: o.get("fija", False))
        return [self._con_texto(o, respuestas, it) for o in ops if self._visible(o, respuestas, it)]

    def filas(self, pregunta: Mapping[str, Any], respuestas: Mapping[str, Any]) -> list[dict]:
        it = pregunta.get("iteracion")
        fs = self._filas_base(pregunta, respuestas)
        fs = self._ordenar(fs, pregunta.get("aleatorizar_filas"), pregunta["id"] + ":filas",
                           fijo=lambda o: o.get("fija", False))
        return [self._con_texto(f, respuestas, it) for f in fs if self._visible(f, respuestas, it)]

    def columnas(self, pregunta: Mapping[str, Any], respuestas: Mapping[str, Any]) -> list[dict]:
        """C49: las columnas visibles de una tabla, con su texto ya reemplazado."""
        it = pregunta.get("iteracion")
        return [self._con_texto(c, respuestas, it) for c in pregunta.get("columnas", []) if self._visible(c, respuestas, it)]

    def _con_texto(self, item: Mapping[str, Any], respuestas: Mapping[str, Any], it: Mapping[str, Any] | None = None) -> dict:
        """Opción o fila con las referencias de su texto ya reemplazadas (C13)."""
        return {**item, "texto": self.texto(item.get("texto"), respuestas, it=it)}

    def _lista_vacia(self, q: Mapping[str, Any], r: Mapping[str, Any]) -> bool:
        """C37 y C48: una lista que se arma en el momento y quedó vacía oculta la pregunta. Con
        `opciones_desde` cuenta lo heredado: las propias («Ninguna», «Ns/Nc») no alcanzan para mostrarla."""
        if "opciones_desde" in q:
            return not self._heredadas(q["opciones_desde"], self._vista(r, q.get("iteracion")))
        if q.get("cascada_de"):
            return not any("padre" in o for o in self._opciones_base(q, r))
        if "filas_desde" in q or "filas_veces" in q:
            return not self._filas_base(q, r)
        return False

    def pantalla_visible(self, pid: str, respuestas: Mapping[str, Any]) -> bool:
        base, cod = partir(pid)
        if base in self._excluidas:
            return False
        it = self.iteracion(pid, respuestas)
        if it is not None and not it["n"]:
            return False                      # una vuelta que ya no corresponde (C38)
        p = self._pantallas[base]
        if not (self._visible(self._bloque_de[base], respuestas, it) and self._visible(p, respuestas, it)):
            return False
        if any(k in q for q in p["preguntas"] if not q.get("oculta") for k in _DINAMICAS):
            # C91: un enunciado vale como el texto de la pantalla: no sostiene una lista que quedó vacía.
            # C98: una dinámica oculta no cuenta (no se arma nunca): la pantalla sigue la regla de C75.
            return any(q["tipo"] != ENUNCIADO for q in self.preguntas(pid, respuestas))
        # C75: una pantalla sin ninguna pregunta visible y sin texto no se muestra, y como no se
        # visita, tampoco corren sus reglas de flujo (R75.5). Una de solo texto sí (R75.2). Una
        # fórmula cuenta como pregunta: si la pantalla se salteara, la fórmula no se calcularía. Un
        # enunciado visible también la muestra (C91): se lee.
        return bool(self.preguntas(pid, respuestas)) or _con_texto(p)

    def preguntas(self, pid: str, respuestas: Mapping[str, Any]) -> list[dict]:
        base, _ = partir(pid)
        p = self._pantallas[base]
        it = self.iteracion(pid, respuestas)
        # C91: al aleatorizar o rotar, un enunciado queda en su lugar (sin enunciados, el orden es el de siempre).
        qs = self._ordenar(list(p["preguntas"]), p.get("aleatorizar"), pid + ":preguntas", fijo=es_enunciado)
        out = []
        for q in qs:
            if q.get("oculta"):
                # C98 (R98.2, R98.3): no se muestra y no corre nada suyo (ni su condición, ni sus saltos, ni su
                # fórmula, ni su validación). Se saca después de ordenar: el orden de las demás no cambia.
                continue
            qi = self._instancia(q, it)
            if self._visible(q, respuestas, it) and not self._lista_vacia(qi, respuestas):
                out.append(qi)
        return out

    def primera(self, respuestas: Mapping[str, Any] | None = None) -> Resultado:
        """La primera pantalla. C101 (R101.1): antes de la primera pantalla no hay recorrido, así que solo
        cuenta lo que no es del cuestionario; una respuesta guardada (de una pasada anterior) no la decide."""
        r = self._repartir(respuestas or {})[0]
        return self._desde(self.secuencia_de(r), 0, r)

    def _desde(self, seq: list[str], i: int, respuestas: Mapping[str, Any]) -> Resultado:
        while i < len(seq):
            if self.pantalla_visible(seq[i], respuestas):
                return Resultado(pantalla=seq[i])
            i += 1
        return Resultado(fin=COMPLETA)

    def _despues(self, seq: list[str], pid: str) -> int:
        """El índice que sigue a pid; si pid no está (una vuelta que ya no corresponde), lo que sigue a su lugar."""
        if pid in seq:
            return seq.index(pid) + 1
        base, cod = partir(pid)
        lugar = self._secuencia.index(base)
        b = self._bloque_de[base]
        for i, x in enumerate(seq):
            xb, _ = partir(x)
            if self._secuencia.index(xb) > lugar and not (cod is not None and self._bloque_de[xb] is b):
                return i
        return len(seq)

    # ── texto ──

    def texto(self, plantilla: str | None, respuestas: Mapping[str, Any], anidado: bool = False,
              it: Mapping[str, Any] | None = None, escapar: bool = False) -> str:
        """Reemplaza {guia.clave}, {VAR}, {VAR.texto}, {P6[3]} y, dentro de una vuelta, {iter.codigo} e
        {iter.texto}. Lo que no reconoce queda tal cual: el validador (validar_referencias) es el que
        impide publicarlo, no el reemplazo.

        Con `escapar`, cada valor que entra se escapa para HTML: es lo que se usa sobre un texto ya pasado
        por formato.marcar (C51), para que lo que trae una respuesta no se vuelva marca ni etiqueta."""
        if not plantilla:
            return ""
        r = self._vista(respuestas, it)

        def reemplazo(m: re.Match) -> str:
            v = _reemplazo(m)
            return _escapar_html(v) if escapar else v

        def _reemplazo(m: re.Match) -> str:
            clave = m.group(1)
            if clave.startswith("guia."):
                prop = clave[5:]
                if prop in self.guia_textos:
                    return self.guia_textos[prop]
                v = self.guia.get(prop)
                return "" if v is None else str(v)
            if clave in ("iter.codigo", "iter.texto"):
                return it[clave[5:]] if it else ""
            if clave.endswith(".texto"):
                return self._etiqueta(clave[:-6], r, anidado, it)
            v = r.get(clave)
            if isinstance(v, list):
                return ", ".join(_a_texto(x) for x in v)
            return "" if v is None else _a_texto(v)

        return _PIPE.sub(reemplazo, plantilla)

    def _etiqueta(self, var: str, respuestas: Mapping[str, Any], anidado: bool = False, it: Mapping[str, Any] | None = None) -> str:
        v = respuestas.get(var)
        base, cod = partir(var)
        q = self._preguntas.get(base)
        if q is None or "." in base:
            return ""
        if cod is not None:
            b = self._bloque_de_pregunta[base]
            vuelta = next((x for x in self.vueltas(b, respuestas) if x["codigo"] == cod), {"codigo": cod, "texto": cod})
            q = self._instancia(q, {"bloque": b["id"], **vuelta, "n": 1, "de": 1})
        elif it and base in self._vars_bloque.get(it["bloque"], set()):
            q = self._instancia(q, it)
        # La etiqueta de una opción también lleva sus referencias reemplazadas, un solo nivel: un
        # {X.texto} dentro de una etiqueta citada no se vuelve a expandir.
        textos = {o["codigo"]: o["texto"] if anidado else self.texto(o["texto"], respuestas, True, q.get("iteracion"))
                  for o in self._opciones_base(q, respuestas)}
        vals = v if isinstance(v, list) else ([] if v is None else [v])
        return ", ".join(textos.get(str(x), str(x)) for x in vals)

    # ── precarga (C44) ──

    def precarga(self, pregunta: Mapping[str, Any], respuestas: Mapping[str, Any]) -> Any:
        """El valor con que la pregunta aparece cargada; None si no precarga o el dato no está."""
        origen = pregunta.get("precargar")
        if not origen:
            return None
        if "guia" in origen:
            v = self.guia.get(origen["guia"])
        else:
            v = self._vista(respuestas, pregunta.get("iteracion")).get(origen["pregunta"])
        if _vacio(v):
            return None
        if pregunta["tipo"] in ("simple", "multiple", "ranking"):
            codigos = {o["codigo"] for o in self.opciones(pregunta, respuestas)}
            if isinstance(v, list):
                v = [str(x) for x in v if str(x) in codigos]
                return v or None
            return str(v) if str(v) in codigos else None
        return v

    # ── fórmulas ──

    def calcular_formulas(self, pid: str, respuestas: dict[str, Any]) -> dict[str, Any]:
        r = dict(respuestas)
        for q in self.preguntas(pid, r):
            if q["tipo"] == "formula":
                r[q["id"]] = self._ev(q["expresion"], r, q.get("iteracion"))
        return r

    # ── validación ──

    def validar_pantalla(self, pid: str, respuestas: Mapping[str, Any]) -> dict[str, str]:
        """Errores por variable ('*' para validaciones de pantalla que bloquean). Vacío = válida.
        Los avisos (C36) no bloquean: los devuelve avisos()."""
        errores: dict[str, str] = {}
        for q in self.preguntas(pid, respuestas):
            error = self._validar_pregunta(q, respuestas)
            if error:
                errores[q["id"]] = error
        if not errores:
            it = self.iteracion(pid, respuestas)
            for v in self.pantalla(pid).get("validaciones", []):
                if v.get("tipo", "bloquea") == "bloquea" and ex.verdadero(self._ev(v["si"], respuestas, it)):
                    errores["*"] = v["error"]
                    break
        return errores

    def avisos(self, pid: str, respuestas: Mapping[str, Any]) -> list[dict]:
        """C36: las validaciones de aviso que se cumplen, con su índice en la pantalla y su mensaje."""
        it = self.iteracion(pid, respuestas)
        return [{"indice": i, "error": v["error"]} for i, v in enumerate(self.pantalla(pid).get("validaciones", []))
                if v.get("tipo") == "aviso" and ex.verdadero(self._ev(v["si"], respuestas, it))]

    def _validar_pregunta(self, q: Mapping[str, Any], r: Mapping[str, Any]) -> str | None:
        tipo = q["tipo"]
        obligatoria = q.get("obligatoria", True)
        msg = q.get("error")
        if tipo in ("formula", ENUNCIADO):
            return None
        if tipo == "grilla":
            celdas = {o["codigo"] for o in self.opciones(q, r)}
            celda = q.get("tipo_celda", "simple")
            for f in self.filas(q, r):
                var = f"{q['id']}.{f['codigo']}"
                v = r.get(var)
                if _vacio(v):
                    if obligatoria:
                        return msg or f"Falta responder la fila «{f['texto']}»"
                    continue
                if celda == "simple" and str(v) not in celdas:
                    return msg or f"Respuesta inválida en «{f['texto']}»"
                if celda == "multiple" and (not isinstance(v, list) or len({str(x) for x in v}) != len(v)
                                            or any(str(x) not in celdas for x in v)):
                    return msg or f"Respuesta inválida en «{f['texto']}»"
                if celda == "numero" and self._numero_invalido(q, v):
                    return msg or f"Valor fuera de rango en «{f['texto']}»"
            return None
        if tipo == "suma":
            return self._suma_constante(q, [(f["texto"], r.get(f"{q['id']}.{f['codigo']}")) for f in self.filas(q, r)], msg)
        if tipo == "tabla":
            cols = self.columnas(q, r)
            filas = self.filas(q, r)
            for f in filas:
                for c in cols:
                    celda = {k: x for k, x in c.items() if k not in ("id", "texto", "mostrar_si", "total")}
                    celda.update(id=f"{q['id']}.{f['codigo']}.{c['id']}", obligatoria=c.get("obligatoria", obligatoria))
                    if q.get("iteracion"):
                        celda["iteracion"] = q["iteracion"]
                    e = self._validar_pregunta(celda, r)
                    if e:
                        return f"Fila «{f['texto']}», {c.get('texto') or c['id']}: {e}"
            # C86, R49.6: el total de una columna numérica, con la misma validación que la suma (R86.3)
            # y solo sobre las filas y columnas visibles (R86.4). Va después de las celdas.
            for c in cols:
                if c["tipo"] == "numero" and "total" in c:
                    e = self._suma_constante(c, [(f["texto"], r.get(f"{q['id']}.{f['codigo']}.{c['id']}")) for f in filas], None)
                    if e:
                        return f"Columna «{c.get('texto') or c['id']}»: {e}"
            return None

        v = r.get(q["id"])
        if _vacio(v):
            return (msg or "Respuesta obligatoria") if obligatoria else None

        if tipo == "simple":
            ops = {o["codigo"]: o for o in self.opciones(q, r)}
            if isinstance(v, list) or str(v) not in ops:
                return msg or "Opción inválida"
            if ops[str(v)].get("otro") and _vacio(r.get(f"{q['id']}.otro")):
                return "Especificá la opción «otro»"
        elif tipo == "multiple":
            ops = {o["codigo"]: o for o in self.opciones(q, r)}
            if not isinstance(v, list):
                return msg or "Se esperaba una lista de opciones"
            vals = [str(x) for x in v]
            if len(set(vals)) != len(vals) or any(x not in ops for x in vals):
                return msg or "Opción inválida"
            minimo = q.get("min_respuestas", 1 if obligatoria else 0)
            maximo = q.get("max_respuestas", len(ops))
            if not (minimo <= len(vals) <= maximo):
                return msg or f"Elegí entre {minimo} y {maximo} opciones"
            if len(vals) > 1 and any(ops[x].get("exclusiva") for x in vals):
                return "Una opción exclusiva no se combina con otras"
            if any(ops[x].get("otro") for x in vals) and _vacio(r.get(f"{q['id']}.otro")):
                return "Especificá la opción «otro»"
        elif tipo == "ranking":
            ops = {o["codigo"] for o in self.opciones(q, r)}
            if not isinstance(v, list):
                return msg or "Se esperaba una lista ordenada"
            vals = [str(x) for x in v]
            k = min(q.get("posiciones", len(ops)), len(ops))
            if len(set(vals)) != len(vals) or any(x not in ops for x in vals):
                return msg or "Opción inválida o repetida"
            if len(vals) != k:
                return msg or f"Ordená {k} opciones"
        elif tipo == "texto":
            if not isinstance(v, str):
                return msg or "Se esperaba texto"
            if q.get("largo_maximo") and len(v) > q["largo_maximo"]:
                return msg or f"Máximo {q['largo_maximo']} caracteres"
            if q.get("patron") and not re.fullmatch(q["patron"], v):
                return msg or "Formato inválido"
        elif tipo in ("numero", "codigo"):
            if tipo == "codigo" and not _ENTERO.match(str(v).strip()):
                return msg or "Se esperaba un código entero"
            if self._numero_invalido(q, v):
                return msg or self._rango(q)
        elif tipo == "fecha":
            if not isinstance(v, str) or not _FECHA.match(v):
                return msg or "Fecha inválida (AAAA-MM-DD)"
            try:
                _dt.date.fromisoformat(v)
            except ValueError:
                return msg or "Fecha inválida"
        elif tipo == "hora":
            if not isinstance(v, str) or not _HORA.match(v):
                return msg or "Hora inválida (HH:MM)"
        return None

    @staticmethod
    def _rango(q: Mapping[str, Any]) -> str:
        if "minimo" in q and "maximo" in q:
            return f"Ingresá un valor entre {ex._normalizar(q['minimo'])} y {ex._normalizar(q['maximo'])}"
        return "Valor numérico inválido"

    def _suma_constante(self, spec: Mapping[str, Any], items: list[tuple[str, Any]], msg: str | None) -> str | None:
        """R43.3 y R86.3, la única validación de una suma constante: la usan la pregunta `suma` y la columna
        numérica de una `tabla` con `total`. Cada ítem cargado es un número válido (desde 0 si no dice otro
        mínimo) y, si hay `total`, lo suman. Solo llegan los ítems visibles (R86.4)."""
        total = 0.0
        for texto, v in items:
            if _vacio(v):
                continue
            if self._numero_invalido({"minimo": 0, **spec}, v):
                return msg or f"Valor inválido en «{texto}»"
            total += ex._numero(v)
        if "total" in spec and abs(total - spec["total"]) > 1e-9:
            return msg or f"La suma tiene que dar {ex._normalizar(spec['total'])} (da {ex._normalizar(total)})"
        return None

    @staticmethod
    def _numero_invalido(q: Mapping[str, Any], v: Any) -> bool:
        n = ex._numero(v)
        if n is None:
            return True
        if "minimo" in q and n < q["minimo"]:
            return True
        if "maximo" in q and n > q["maximo"]:
            return True
        decimales = q.get("decimales", 0)
        texto = str(v).strip()
        if "." in texto and len(texto.split(".", 1)[1].rstrip("0")) > decimales:
            return True
        return False

    # ── flujo ──

    def siguiente(self, pid: str, respuestas: Mapping[str, Any]) -> Resultado:
        p = self.pantalla(pid)
        it = self.iteracion(pid, respuestas)
        for q in self.preguntas(pid, respuestas):
            if q["tipo"] == "simple":
                elegida = respuestas.get(q["id"])
                for o in q.get("opciones", []):
                    if o["codigo"] == str(elegida) and o.get("ir_a"):
                        return self._ir(o["ir_a"], respuestas, it)
        for regla in p.get("siguiente", []):
            if "si" in regla and not ex.verdadero(self._ev(regla["si"], respuestas, it)):
                continue
            if "fin" in regla:
                return Resultado(fin=int(regla["fin"]))
            return self._ir(regla["ir_a"], respuestas, it)
        return self._desde(self.secuencia_de(respuestas), self._despues(self.secuencia_de(respuestas), pid), respuestas)

    def _ir(self, destino: str, respuestas: Mapping[str, Any], it: Mapping[str, Any] | None) -> Resultado:
        """Un salto. Dentro de una vuelta queda en la vuelta (C38): el validador exige que el destino
        sea del mismo bloque."""
        if it:
            destino = f"{destino}[{it['codigo']}]"
        if self.pantalla_visible(destino, respuestas):
            return Resultado(pantalla=destino)
        seq = self.secuencia_de(respuestas)
        return self._desde(seq, self._despues(seq, destino), respuestas)

    # ── el recorrido actual (C101) ──

    def pantalla_de(self, variable: str) -> str | None:
        """C101: la pantalla que guarda una variable, con su vuelta: «P6[3].otro» → «S6[3]», «G.a» → «S_GRILLA»,
        «T.1.edad» → la pantalla de T. None si no es del cuestionario (lo «libre»: claves del puesto, etc.)."""
        base, cod = partir(variable.split(".", 1)[0])
        pid = self._pantalla_de_pregunta.get(base)
        if pid is None:
            return None
        return pid if cod is None else f"{pid}[{cod}]"

    def _repartir(self, respuestas: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        """C101: (libres, por_pantalla). Lo libre no es del cuestionario y cuenta siempre."""
        libres: dict[str, Any] = {}
        por: dict[str, dict[str, Any]] = {}
        for k, v in respuestas.items():
            pid = self.pantalla_de(k)
            if pid is None:
                libres[k] = v
            else:
                por.setdefault(pid, {})[k] = v
        return libres, por

    def de_pantalla(self, pid: str, respuestas: Mapping[str, Any]) -> dict[str, Any]:
        """C101: solo las respuestas que guarda la pantalla pid (todas sus preguntas, visibles o no)."""
        return {k: v for k, v in respuestas.items() if self.pantalla_de(k) == pid}

    def _caminar(self, respuestas: Mapping[str, Any], *, validar: bool = True, hasta: str | None = None) -> dict[str, Any]:
        """El núcleo de recorrer y en_recorrido. El recorrido se arma a medida que se camina: cada pantalla
        ve lo libre, lo de las pantallas visitadas antes y lo suyo; una respuesta guardada de una pantalla
        que no está en el camino vale como no contestada (R101.1). Con `hasta`, se detiene al llegar a esa
        pantalla, sin sumar lo suyo."""
        libres, por = self._repartir(respuestas)
        r = dict(libres)
        visitadas: list[str] = []
        errores: dict[str, dict[str, str]] = {}
        paso = self._desde(self.secuencia_de(r), 0, r)
        while paso.pantalla is not None:
            pid = paso.pantalla
            if pid == hasta:
                return {"visitadas": visitadas, "fin": None, "errores": errores, "respuestas": r, "llego": True}
            if pid in visitadas:
                errores[pid] = {"*": "el flujo vuelve a una pantalla ya visitada (ciclo)"}
                return {"visitadas": visitadas, "fin": None, "errores": errores, "respuestas": r, "llego": False}
            visitadas.append(pid)
            r.update(por.get(pid, {}))
            r = self.calcular_formulas(pid, r)
            if validar:
                e = self.validar_pantalla(pid, r)
                if e:
                    errores[pid] = e
                    return {"visitadas": visitadas, "fin": None, "errores": errores, "respuestas": r, "llego": False}
            paso = self.siguiente(pid, r)
        return {"visitadas": visitadas, "fin": paso.fin, "errores": errores, "respuestas": r, "llego": hasta is None}

    def recorrer(self, respuestas: Mapping[str, Any], *, validar: bool = True) -> dict[str, Any]:
        """Rehace una entrevista desde el principio con sus respuestas guardadas.

        Devuelve {"visitadas": [...], "fin": código | None, "errores": {pantalla: {...}}, "respuestas": {...}}.
        Lo usa el servidor antes de aceptar una completa: el navegador ya validó, pero el servidor no confía
        en eso. Los avisos (C36) no frenan el recorrido.

        C101 (R101.1): cada pantalla decide solo con lo de las pantallas visitadas antes y lo suyo (_caminar).
        `respuestas` viene siempre y son las del recorrido, con las fórmulas recalculadas: no trae lo que
        quedó fuera (para eso, fuera_de_recorrido con las respuestas guardadas). Con `validar` (lo de
        siempre) corta en el primer error, con esa pantalla incluida en `visitadas`; sin `validar` no corta
        por errores y en una pantalla sin contestar sigue el flujo por omisión (cuotas y descarte)."""
        res = self._caminar(respuestas, validar=validar)
        res.pop("llego")
        return res

    def en_recorrido(self, pid: str | None, respuestas: Mapping[str, Any]) -> dict[str, Any]:
        """C101 (R101.1, R101.2): lo que cuenta estando en la pantalla pid: lo libre, lo de las pantallas del
        camino hasta pid (sin cortar por errores) y lo de pid. Es lo que el puesto, el link de prueba y la
        vista previa les pasan a siguiente, preguntas, validar_pantalla y los textos; las escrituras siguen
        yendo al almacén completo. Con pid None, solo lo libre. Si el camino no llega a pid (un estado que
        no debería darse), devuelve lo caminado más lo de pid."""
        if pid is None:
            return self._repartir(respuestas)[0]
        res = self._caminar(respuestas, validar=False, hasta=pid)
        return {**res["respuestas"], **self.de_pantalla(pid, respuestas)}

    # ── si se corrigió una precarga (C85) ──

    def precargas_vistas(self, respuestas: Mapping[str, Any], recorrido: Mapping[str, Any] | None = None) -> dict[str, int | None]:
        """C85, R85.1 a R85.3: por cada pregunta precargada que se vio, si la respuesta final difiere de
        la precarga (CORREGIDA) o no (NO_CORREGIDA); None si se vio pero el caso no traía el dato.

        Se vio quiere decir las tres cosas: su pantalla está en el recorrido final, la pregunta es visible
        con las respuestas de ese momento y su variable se guardó alguna vez (el puesto guarda todas las
        preguntas visibles de una pantalla al avanzar, aunque queden vacías). Lo que no está en el
        resultado no se vio (NO_VISTA): lo decide quien llama. La precarga se recalcula con la guía del
        caso, que no cambia después de cargada la muestra. `recorrido` es el de `recorrer(respuestas)`,
        si ya se calculó."""
        res = recorrido if recorrido is not None else self.recorrer(respuestas)
        # C101: la precarga y la visibilidad se evalúan con las respuestas del recorrido; `respuestas` (todas
        # las guardadas) sigue diciendo si la variable se guardó y con qué valor quedó.
        r = dict(res["respuestas"] if "respuestas" in res else self.recorrer(respuestas)["respuestas"])
        out: dict[str, int | None] = {}
        for pid in res["visitadas"]:
            r = self.calcular_formulas(pid, r)
            for q in self.preguntas(pid, r):
                if not q.get("precargar") or q["id"] not in respuestas:
                    continue
                pre = self.precarga(q, r)
                if pre is None:
                    out[q["id"]] = None
                else:
                    out[q["id"]] = NO_CORREGIDA if misma_respuesta(q["tipo"], respuestas[q["id"]], pre) else CORREGIDA
        return out

    # ── fuera del recorrido (C52) ──

    def variables_de(self, pid: str, respuestas: Mapping[str, Any]) -> list[str]:
        """Las variables que guarda una pantalla (todas sus preguntas, visibles o no), con su vuelta. Un
        enunciado no guarda nada (C91)."""
        it = self.iteracion(pid, respuestas)
        return [self._instancia(q, it)["id"] for q in self.pantalla(pid)["preguntas"] if not es_enunciado(q)]

    def fuera_de_recorrido(self, respuestas: Mapping[str, Any], visitadas: list[str]) -> list[str]:
        """C52, R52.2: las variables respondidas que son de una pantalla que no está en `visitadas`.
        Lo que no es del cuestionario (respuestas de la guía, otras claves) no se toca."""
        propias = {v for pid in visitadas for v in self.variables_de(pid, respuestas)}
        out = []
        for k, v in respuestas.items():
            if v is None:
                continue
            base, _ = partir(k)
            raiz = k.split(".", 1)[0]
            q = self._preguntas.get(base.split(".", 1)[0])
            if q is None or es_enunciado(q):
                continue                      # C91: un valor que diga ser de un enunciado no es una respuesta
            if q.get("oculta"):
                continue                      # C98 (R98.6): lo que se contestó antes de ocultarla queda
            if raiz in propias or any(k == x or k.startswith(x + ".") for x in propias):
                continue
            out.append(k)
        return sorted(out)

    # ── lo que muestra una pantalla, para la batería compartida y la simulación ──

    def describir_pantalla(self, pid: str, respuestas: Mapping[str, Any]) -> dict:
        """Todo lo que el puesto muestra de una pantalla, en datos: la batería compartida lo compara entre
        los dos motores (regla 9)."""
        it = self.iteracion(pid, respuestas)
        p = self.pantalla(pid)
        qs = []
        for q in self.preguntas(pid, respuestas):
            d: dict[str, Any] = {"id": q["id"], "tipo": q["tipo"], "texto": self.texto(q.get("texto"), respuestas, it=it)}
            if q["tipo"] in ("simple", "multiple", "grilla", "ranking"):
                d["opciones"] = [[o["codigo"], o["texto"]] for o in self.opciones(q, respuestas)]
            if q["tipo"] in ("grilla", "suma", "tabla"):
                d["filas"] = [[f["codigo"], f["texto"]] for f in self.filas(q, respuestas)]
            if q["tipo"] == "tabla":
                d["columnas"] = [c["id"] for c in self.columnas(q, respuestas)]
            pre = self.precarga(q, respuestas)
            if pre is not None:
                d["precarga"] = pre
            qs.append(d)
        out: dict[str, Any] = {"pantalla": pid, "texto": self.texto(p.get("texto"), respuestas, it=it), "preguntas": qs}
        if it:
            out["vuelta"] = f"{it['texto']} ({it['n']} de {it['de']})"
        return out
