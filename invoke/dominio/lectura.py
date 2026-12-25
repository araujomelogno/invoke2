"""R39.2: la lectura en castellano de una condición, la misma que muestra el armador.

Es el port de `operandos`, `desdeArbol` y `leer` de web/js/condiciones.js. No evalúa nada (no es una
tercera implementación del lenguaje): traduce el árbol a una frase. Si diverge, el cliente aprueba una
cosa en el documento de C39 y el puesto ejecuta otra; por eso la batería
tests/compartidos/lectura.json exige el mismo texto de los dos lados.

Lo que el armador no sabe representar (una fórmula, una comparación entre dos preguntas) se lee como
su JSON, igual que en el editor.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from .cuestionario import _orden, filas_estaticas, opciones_estaticas, referenciable, vueltas_estaticas

RESERVADAS = [{"clave": "estrato", "etiqueta": "Estrato"}, {"clave": "area", "etiqueta": "Área"}]
COMPARADORES = {"==": "=", "!=": "≠", "<": "<", "<=": "≤", ">": ">", ">=": "≥"}
_LITERAL = (str, int, float, bool, type(None))


def _tipo(t: str) -> str:
    return "categorica" if t == "simple" else "multiple" if t == "multiple" else "numerica" if t in ("numero", "codigo", "formula") else "texto"


def _ops(xs: list) -> list[dict]:
    return [{"valor": str(o["codigo"]), "etiqueta": o.get("texto") or str(o["codigo"])} for o in xs]


def _variables_de(definicion: Mapping[str, Any], q: Mapping[str, Any]) -> list[dict]:
    if not referenciable(q):
        return []                     # C91: un enunciado no tiene valor (C98: una oculta no se contesta)
    t = q["tipo"]
    propias = _ops(opciones_estaticas(definicion, q["id"]) if t in ("simple", "multiple", "ranking") else q.get("opciones", []))
    filas = (filas_estaticas(definicion, q) or []) if t in ("grilla", "suma", "tabla") else []
    r: list[dict] = []
    if t == "grilla":
        celda = q.get("tipo_celda", "simple")
        for f in filas:
            r.append({"sufijo": f".{f['codigo']}", "detalle": f.get("texto") or f["codigo"],
                      "tipo": "multiple" if celda == "multiple" else "categorica" if celda == "simple" else _tipo(celda),
                      "opciones": propias if celda in ("simple", "multiple") else []})
    elif t == "suma":
        for f in filas:
            r.append({"sufijo": f".{f['codigo']}", "detalle": f.get("texto") or f["codigo"], "tipo": "numerica", "opciones": []})
    elif t == "tabla":
        for f in filas:
            for c in q.get("columnas", []):
                r.append({"sufijo": f".{f['codigo']}.{c['id']}", "detalle": f"fila {f.get('texto') or f['codigo']}, {c.get('texto') or c['id']}",
                          "tipo": _tipo(c["tipo"]), "opciones": _ops(c.get("opciones", []))})
    elif t == "ranking":
        r.append({"sufijo": "", "detalle": "", "tipo": "ranking", "opciones": propias})
    else:
        r.append({"sufijo": "", "detalle": "", "tipo": _tipo(t), "opciones": propias if t in ("simple", "multiple") else []})
    if t != "tabla" and any(o.get("otro") for o in opciones_estaticas(definicion, q["id"])):
        r.append({"sufijo": ".otro", "detalle": "especificar", "tipo": "texto", "opciones": []})
    return r


def _det(x: str) -> str:
    return f" ({x})" if x else ""


def operandos(definicion: Mapping[str, Any], catalogo: list[Mapping[str, Any]] | None = None) -> list[dict]:
    """Los operandos del armador sin bloque ni cuota: lo que usan el editor para leer y el documento."""
    r: list[dict] = []
    for qid, lugar in _orden(definicion).items():
        q, b = lugar["q"], lugar["bloque"]
        vueltas = (vueltas_estaticas(definicion, b) or []) if b.get("repetir") else None
        for v in _variables_de(definicion, q):
            if vueltas is None:
                ident = qid + v["sufijo"]
                r.append({"ref": {"var": ident}, "etiqueta": ident + _det(v["detalle"]), "tipo": v["tipo"], "opciones": v["opciones"]})
                continue
            ident = qid + v["sufijo"]
            r.append({"ref": {"var": ident}, "etiqueta": f"{ident}{_det(v['detalle'])} — en la vuelta en curso", "tipo": v["tipo"], "opciones": v["opciones"]})
            for x in vueltas:
                ident = f"{qid}[{x['codigo']}]{v['sufijo']}"
                det = ", ".join(y for y in (v["detalle"], x["texto"]) if y)
                r.append({"ref": {"var": ident}, "etiqueta": ident + _det(det), "tipo": v["tipo"], "opciones": v["opciones"]})
    if any(b.get("repetir") for b in definicion.get("bloques", [])):
        r.append({"ref": {"iter": "codigo"}, "etiqueta": "Vuelta en curso (solo dentro de un bloque que se repite)", "tipo": "categorica", "opciones": []})
    if definicion.get("ramas"):
        r.append({"ref": {"rama": True}, "etiqueta": "Rama", "tipo": "rama",
                  "opciones": [{"valor": x["id"], "etiqueta": x["id"]} for x in definicion["ramas"]]})
    for p in catalogo or []:
        if p.get("activa") is False:
            continue
        r.append({"ref": {"guia": p["clave"]}, "etiqueta": p.get("etiqueta") or p["clave"], "tipo": p.get("tipo", "texto"),
                  "opciones": [{"valor": c["clave"], "etiqueta": c.get("etiqueta") or c["clave"]}
                               for c in p.get("categorias") or [] if c.get("activa") is not False]})
    for x in RESERVADAS:
        r.append({"ref": {"guia": x["clave"]}, "etiqueta": x["etiqueta"], "tipo": "texto", "opciones": []})
    return r


def _clave(ref: Mapping[str, Any]) -> str:
    if "var" in ref:
        return f"var:{ref['var']}"
    if "guia" in ref:
        return f"guia:{ref['guia']}"
    if "iter" in ref:
        return f"iter:{ref['iter']}"
    return "rama"


def _nombre(ref: Mapping[str, Any]) -> str:
    if "var" in ref:
        return ref["var"]
    if "guia" in ref:
        return ref["guia"]
    if "iter" in ref:
        return f"vuelta ({ref['iter']})"
    return "rama"


# ───────────────────────────── árbol → modelo (desdeArbol) ─────────────────────────────

def _es_literal(v: Any) -> bool:
    return isinstance(v, _LITERAL)


def _es_ref(v: Any) -> bool:
    return (isinstance(v, dict) and len(v) == 1
            and (isinstance(v.get("var"), str) or isinstance(v.get("guia"), str) or isinstance(v.get("iter"), str)))


def _es(e: Any, op: str) -> bool:
    return isinstance(e, dict) and e.get("op") == op and isinstance(e.get("args", []), list)


def _args(e: Mapping[str, Any]) -> list:
    return e.get("args") or []


def _cond(ref: Any, op: str, valores: list, cmp: str | None = None) -> dict:
    c = {"tipo": "cond", "operando": dict(ref), "op": op, "valores": valores}
    if cmp is not None:
        c["cmp"] = cmp
    return c


def _contiene_varios(e: Any) -> dict | None:
    if not _es(e, "or") or len(_args(e)) < 2:
        return None
    xs = _args(e)
    if not all(_es(x, "contiene") and len(_args(x)) == 2 and _es_ref(_args(x)[0]) and _es_literal(_args(x)[1]) for x in xs):
        return None
    k = _clave(_args(xs[0])[0])
    if not all(_clave(_args(x)[0]) == k for x in xs):
        return None
    return {"ref": _args(xs[0])[0], "valores": [_args(x)[1] for x in xs]}


def _arbol_a_cond(e: Any) -> dict | None:
    if not isinstance(e, dict):
        return None
    a = _args(e)
    varios = _contiene_varios(e)
    if varios:
        return _cond(varios["ref"], "contiene", varios["valores"])
    if _es(e, "not") and len(a) == 1:
        x = a[0]
        v2 = _contiene_varios(x)
        if v2:
            return _cond(v2["ref"], "ncontiene", v2["valores"])
        if _es(x, "in") and len(_args(x)) >= 2 and _es_ref(_args(x)[0]) and all(_es_literal(y) for y in _args(x)[1:]):
            return _cond(_args(x)[0], "nin", _args(x)[1:])
        if _es(x, "contiene") and len(_args(x)) == 2 and _es_ref(_args(x)[0]) and _es_literal(_args(x)[1]):
            return _cond(_args(x)[0], "ncontiene", [_args(x)[1]])
        return None
    if e.get("op") in COMPARADORES and len(a) == 2 and _es_literal(a[1]) and a[1] is not None:
        if _es_ref(a[0]):
            return _cond(a[0], e["op"], [a[1]])
        if _es(a[0], "cantidad") and len(_args(a[0])) == 1 and _es_ref(_args(a[0])[0]) and set(a[0]) <= {"op", "args"}:
            return _cond(_args(a[0])[0], "cantidad", [a[1]], e["op"])
        return None
    if _es(e, "entre") and len(a) == 3 and _es_ref(a[0]) and _es_literal(a[1]) and _es_literal(a[2]):
        return _cond(a[0], "entre", [a[1], a[2]])
    if _es(e, "in") and len(a) >= 2 and _es_ref(a[0]) and all(_es_literal(y) for y in a[1:]):
        return _cond(a[0], "in", a[1:])
    if e.get("op") in ("en_posicion", "entre_primeras") and len(a) == 3 and _es_ref(a[0]) and _es_literal(a[1]) and _es_literal(a[2]):
        return _cond(a[0], e["op"], [a[1], a[2]])
    if _es(e, "vacio") and len(a) == 1 and _es_ref(a[0]):
        return _cond(a[0], "vacio", [])
    if _es(e, "contiene") and len(a) == 2 and _es_ref(a[0]) and _es_literal(a[1]):
        return _cond(a[0], "contiene", [a[1]])
    return None


def _limpio(e: Mapping[str, Any]) -> bool:
    return set(e) <= {"op", "args"}


def _arbol_a_nodo(e: Any) -> dict | None:
    if isinstance(e, dict) and len(e) == 1 and isinstance(e.get("rama"), str):
        return _cond({"rama": True}, "rama", [e["rama"]])
    if not isinstance(e, dict) or not _limpio(e):
        return None
    c = _arbol_a_cond(e)
    if c:
        return c
    negado, g = False, e
    if _es(e, "not") and len(_args(e)) == 1 and (_es(_args(e)[0], "and") or _es(_args(e)[0], "or")) and _limpio(_args(e)[0]):
        negado, g = True, _args(e)[0]
    if not _es(g, "and") and not _es(g, "or"):
        return None
    hijos = []
    for x in _args(g):
        h = _arbol_a_nodo(x)
        if not h:
            return None
        hijos.append(h)
    return {"tipo": "grupo", "conector": g["op"], "negado": negado, "hijos": hijos}


def desde_arbol(expr: Any) -> dict | None:
    if expr is None:
        return {"tipo": "grupo", "conector": "and", "negado": False, "hijos": [], "simple": True}
    n = _arbol_a_nodo(expr)
    if not n:
        return None
    if n["tipo"] == "cond":
        return {"tipo": "grupo", "conector": "and", "negado": False, "hijos": [n], "simple": True}
    return {**n, "simple": len(n["hijos"]) != 1}


# ───────────────────────────── lectura ─────────────────────────────

def _str(v: Any) -> str:
    """Un valor como lo escribe String() de JavaScript."""
    if v is True:
        return "true"
    if v is False:
        return "false"
    if v is None:
        return "null"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def leer_modelo(raiz: Mapping[str, Any], ops: list[dict]) -> str:
    por_clave = {}
    for o in ops:
        por_clave.setdefault(_clave(o["ref"]), o)

    def cond(c: Mapping[str, Any]) -> str:
        opd = por_clave.get(_clave(c["operando"]))
        nombre = opd["etiqueta"] if opd else _nombre(c["operando"])

        def val(v: Any) -> str:
            if v is None or v == "":
                return "…"
            x = next((p for p in (opd or {}).get("opciones", []) if p["valor"] == _str(v)), None)
            return x["etiqueta"] if x else _str(v)

        def lista(vs: list) -> str:
            return ", ".join(val(v) for v in vs) if vs else "…"

        v = c.get("valores") or []
        v0 = v[0] if v else None
        v1 = v[1] if len(v) > 1 else None
        num = (opd or {}).get("tipo") == "numerica"
        op = c["op"]
        if op == "==":
            return f"{nombre} {'=' if num else 'es'} {val(v0)}"
        if op == "!=":
            return f"{nombre} {'≠' if num else 'no es'} {val(v0)}"
        if op in ("<", "<=", ">", ">="):
            return f"{nombre} {COMPARADORES[op]} {val(v0)}"
        if op == "entre":
            return f"{nombre} entre {val(v0)} y {val(v1)}"
        if op == "in":
            return f"{nombre} es alguna de {lista(v)}"
        if op == "nin":
            return f"{nombre} no es ninguna de {lista(v)}"
        if op == "vacio":
            return f"{nombre} está vacía"
        if op == "contiene":
            return f"{nombre} contiene alguna de {lista(v)}" if len(v) > 1 else f"{nombre} contiene {lista(v)}"
        if op == "ncontiene":
            return f"{nombre} no contiene ninguna de {lista(v)}" if len(v) > 1 else f"{nombre} no contiene {lista(v)}"
        if op == "cantidad":
            # La cantidad es un número, no una opción: no se busca su etiqueta.
            return f"cantidad elegida en {nombre} {COMPARADORES[c.get('cmp') or '>=']} {'…' if v0 is None else _str(v0)}"
        if op == "en_posicion":
            return f"{nombre} tiene {val(v0)} en la posición {'…' if v1 is None else _str(v1)}"
        if op == "entre_primeras":
            return f"{nombre} tiene {val(v0)} entre las primeras {'…' if v1 is None else _str(v1)}"
        if op == "rama":
            return f"la rama es {val(v0)}"
        return f"{nombre} ?"

    def nodo(n: Mapping[str, Any], anidado: bool) -> str:
        if n["tipo"] == "cond":
            return cond(n)
        partes = [nodo(x, True) for x in n["hijos"]]
        t = f" {'y' if n['conector'] == 'and' else 'o'} ".join(partes) or "(grupo vacío)"
        if n.get("negado"):
            return f"no ({t})"
        if anidado and len(n["hijos"]) > 1:
            t = f"({t})"
        return t

    if not raiz["hijos"]:
        return "Sin condición: siempre."
    return nodo(raiz, False)


def leer(expr: Any, ops: list[dict]) -> str:
    """La frase de una condición; el JSON si el armador no la sabe mostrar."""
    m = desde_arbol(expr)
    if m is None:
        return json.dumps(expr, ensure_ascii=False, separators=(",", ":"))
    return leer_modelo(m, ops)
