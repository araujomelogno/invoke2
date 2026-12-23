"""C82 (R82.2): la comparación de versiones de C45, la misma que «Comparar con…» del editor.

Es el gemelo de `comparar` y `cambiosDe` de web/js/editor_modelo.js, línea por línea, como lectura.py lo
es de condiciones.js (DI-139). No es una segunda forma de comparar: la batería
tests/compartidos/comparar.json (la genera tests/compartidos/generar_comparar.py) corre contra las dos
implementaciones y exige el mismo resultado, campo por campo. Un cambio de semántica se hace en las dos y
en la batería (regla 9). Así el anexo del documento (invoke/servicios/documento.py) dice lo mismo que la
pantalla.

Para dar el mismo texto que JavaScript, los valores se escriben como `JSON.stringify` y `String()`:
números sin «.0», claves con forma de índice primero (el orden de `Object.keys`) y clave ausente
(`undefined`, «—») distinta de clave en null.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any, Callable

from . import lectura

EXPR = ("mostrar_si", "si", "expresion")
_FALTA: Any = object()   # la clave no está: lo que en JavaScript es undefined
_INDICE = re.compile(r"0|[1-9][0-9]*")

NOMBRE_ELEMENTO = {"bloque": "Bloque", "pantalla": "Pantalla", "pregunta": "Pregunta", "cuestionario": "Cuestionario"}

Lector = Callable[[Any], str]


# ───────────────────────────── valores como los escribe JavaScript ─────────────────────────────

def _numero_js(x: int | float) -> str:
    """Number.prototype.toString (ECMAScript, Number::toString): 1.0 → «1», 1e-7 → «1e-7»."""
    if isinstance(x, int):
        if abs(x) <= 2 ** 53:
            return str(x)
        x = float(x)   # JSON.parse pierde precisión en los enteros grandes
    if x != x:
        return "NaN"
    if x in (float("inf"), float("-inf")):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "0"
    signo = "-" if x < 0 else ""
    t = Decimal(repr(abs(x))).normalize().as_tuple()   # repr ya es el más corto que vuelve al mismo número, como JS
    s = "".join(map(str, t.digits))
    k = len(s)
    n = int(t.exponent) + k   # x = 0.s × 10^n
    if k <= n <= 21:
        r = s + "0" * (n - k)
    elif 0 < n <= 21:
        r = s[:n] + "." + s[n:]
    elif -6 < n <= 0:
        r = "0." + "0" * (-n) + s
    else:
        e = n - 1
        r = (s if k == 1 else s[0] + "." + s[1:]) + "e" + ("+" if e >= 0 else "-") + str(abs(e))
    return signo + r


def _claves_js(d: dict) -> list:
    """El orden de Object.keys: las claves con forma de índice de arreglo, de menor a mayor; después, las demás."""
    indices = sorted((k for k in d if isinstance(k, str) and _INDICE.fullmatch(k) and int(k) < 2 ** 32 - 1), key=int)
    vistos = set(indices)
    return indices + [k for k in d if k not in vistos]


def json_js(v: Any) -> str:
    """JSON.stringify(v), para los valores que vienen de un JSON."""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return _numero_js(v) if v == v and v not in (float("inf"), float("-inf")) else "null"
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, (list, tuple)):
        return "[" + ",".join("null" if x is _FALTA else json_js(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ",".join(f"{json.dumps(str(k), ensure_ascii=False)}:{json_js(v[k])}" for k in _claves_js(v) if v[k] is not _FALTA) + "}"
    return json.dumps(v, ensure_ascii=False)


def str_js(v: Any) -> str:
    """String(v) / `${v}` de JavaScript."""
    if v is _FALTA:
        return "undefined"
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return _numero_js(v)
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return ",".join("" if x is None or x is _FALTA else str_js(x) for x in v)
    return "[object Object]"


def _o(v: Any, otro: Any) -> Any:
    """v ?? otro."""
    return otro if v is None or v is _FALTA else v


# ───────────────────────────── la lectura de las condiciones ─────────────────────────────

def lector(ops: list[dict]) -> Lector:
    """El `leerCond` del editor (lectorCondiciones de web/js/condiciones.js): sin condición, «siempre»; lo que el
    armador no representa, su JSON. Ojo: no es lectura.leer, que sin condición dice «Sin condición: siempre.»."""
    def leer(e: Any) -> str:
        if e is None or e is _FALTA:
            return "siempre"
        m = lectura.desde_arbol(e)
        return lectura.leer_modelo(m, ops) if m is not None else json_js(e)
    return leer


# ───────────────────────────── comparar (C45) ─────────────────────────────

def _propios(x: dict, hijos: str) -> dict:
    """Los campos de un elemento sin sus hijos."""
    return {k: x[k] for k in _claves_js(x) if k != hijos and k != "id"}


def _cambios_de(a: dict, b: dict, leer: Lector) -> list[dict]:
    """Qué cambió de un elemento a otro, campo por campo (cambiosDe)."""
    r: list[dict] = []

    def fmt(k: str, v: Any) -> str:
        if v is _FALTA:
            return "—"
        if k in EXPR or k == "si":
            return leer(v)
        return v if isinstance(v, str) else json_js(v)

    for k in dict.fromkeys([*_claves_js(a), *_claves_js(b)]):
        xa, xb = a.get(k, _FALTA), b.get(k, _FALTA)
        if k in ("opciones", "filas", "columnas") and isinstance(_o(xa, []), list) and isinstance(_o(xb, []), list):
            clave = "id" if k == "columnas" else "codigo"
            ma = {x.get(clave, _FALTA): x for x in _o(xa, [])}
            mb = {x.get(clave, _FALTA): x for x in _o(xb, [])}
            nombre = "opción" if k == "opciones" else "fila" if k == "filas" else "columna"
            for cod, x in ma.items():
                if cod not in mb:
                    r.append({"campo": f"{nombre} {str_js(cod)}", "antes": _o(x.get("texto", _FALTA), cod), "despues": "—"})
                    continue
                for c in _cambios_de(x, mb[cod], leer):
                    if c["campo"] != clave:
                        r.append({**c, "campo": f"{nombre} {str_js(cod)}: {c['campo']}"})
            for cod, x in mb.items():
                if cod not in ma:
                    r.append({"campo": f"{nombre} {str_js(cod)}", "antes": "—", "despues": _o(x.get("texto", _FALTA), cod)})
            oa = [x for x in ma if x in mb]
            ob = [x for x in mb if x in ma]
            if "\u0000".join(str_js(x) for x in oa) != "\u0000".join(str_js(x) for x in ob):
                r.append({"campo": f"orden de {k}", "antes": ", ".join(str_js(x) for x in oa), "despues": ", ".join(str_js(x) for x in ob)})
            continue
        if k in ("siguiente", "validaciones"):
            def leidas(xs: Any) -> list:
                return [{**x, "si": leer(x["si"])} if "si" in x else dict(x) for x in _o(xs, [])]
            la, lb = json_js(leidas(xa)), json_js(leidas(xb))
            if la != lb:
                r.append({"campo": "flujo" if k == "siguiente" else "validaciones", "antes": la, "despues": lb})
            continue
        va, vb = fmt(k, xa), fmt(k, xb)
        if va != vb:
            r.append({"campo": k, "antes": va, "despues": vb})
    return r


def comparar(a: dict, b: dict, leer: Lector) -> list[dict]:
    """R45.1: lo agregado, lo quitado, lo movido y lo cambiado entre la versión `a` y la `b`."""
    r: list[dict] = []

    def indexar(d: dict) -> dict[str, dict]:
        m: dict[str, dict] = {}
        for bi, bl in enumerate(d["bloques"]):
            m[f"bloque:{str_js(bl['id'])}"] = {"x": bl, "elemento": "bloque", "padre": "", "orden": bi}
            for pi, p in enumerate(bl["pantallas"]):
                m[f"pantalla:{str_js(p['id'])}"] = {"x": p, "elemento": "pantalla", "padre": bl["id"], "orden": pi}
                for qi, q in enumerate(p["preguntas"]):
                    m[f"pregunta:{str_js(q['id'])}"] = {"x": q, "elemento": "pregunta", "padre": p["id"], "orden": qi}
        return m

    ia, ib = indexar(a), indexar(b)
    raiz = _cambios_de(_propios(a, "bloques"), _propios(b, "bloques"), leer)
    if raiz:
        c = {"tipo": "cambiado", "elemento": "cuestionario", "id": _o(b.get("id", _FALTA), a.get("id", _FALTA)), "donde": "", "cambios": raiz}
        if c["id"] is _FALTA:
            del c["id"]
        r.append(c)
    hijos = {"bloque": "pantallas", "pantalla": "preguntas", "pregunta": ""}

    def relativo(m: dict, otro: dict, k: str) -> int:
        """Orden relativo entre los que están en las dos versiones."""
        e = m[k]
        return sum(1 for kk, v in m.items() if v["elemento"] == e["elemento"] and v["padre"] == e["padre"] and kk in otro
                   and otro[kk]["padre"] == e["padre"] and v["orden"] < e["orden"])

    def o_si_falso(v: Any, otro: str) -> str:
        """`${v || otro}`."""
        return otro if v in ("", None, _FALTA, 0, False) else str_js(v)

    for k, ea in ia.items():
        eb = ib.get(k)
        id_ = k.split(":")[1]
        if eb is None:
            r.append({"tipo": "quitado", "elemento": ea["elemento"], "id": id_, "donde": ea["padre"]})
            continue
        if ea["padre"] != eb["padre"]:
            r.append({"tipo": "movido", "elemento": ea["elemento"], "id": id_,
                      "donde": f"de {o_si_falso(ea['padre'], 'la raíz')} a {o_si_falso(eb['padre'], 'la raíz')}"})
        elif relativo(ia, ib, k) != relativo(ib, ia, k):
            r.append({"tipo": "movido", "elemento": ea["elemento"], "id": id_, "donde": f"dentro de {o_si_falso(eb['padre'], 'el cuestionario')}"})
        h = hijos[ea["elemento"]]
        cambios = _cambios_de(_propios(ea["x"], h), _propios(eb["x"], h), leer)
        if cambios:
            r.append({"tipo": "cambiado", "elemento": ea["elemento"], "id": id_, "donde": eb["padre"], "cambios": cambios})
    for k, eb in ib.items():
        if k not in ia:
            r.append({"tipo": "agregado", "elemento": eb["elemento"], "id": k.split(":")[1], "donde": eb["padre"]})
    return r


# ───────────────────────────── cómo se escribe (mostrarComparacion) ─────────────────────────────

def encabezado(c: dict) -> dict:
    """Las palabras de cada cambio en «Comparar con…» (encabezadoCambio de web/js/editor_modelo.js)."""
    donde = c.get("donde")
    detalle = c["tipo"]
    if donde:
        detalle += f" · {str_js(donde) if c['tipo'] == 'movido' else 'en ' + str_js(donde)}"
    return {"elemento": NOMBRE_ELEMENTO.get(c["elemento"], c["elemento"]), "id": str_js(c.get("id", _FALTA)), "detalle": detalle}


def texto_diferencias(n: int) -> str:
    """«3 diferencias», «1 diferencia» (textoDiferencias)."""
    return f"{n} diferencia{'s' if n > 1 else ''}"
