"""Genera tests/compartidos/comparar.json: pares de versiones con su comparación de C45 (R82.2).

La comparación la calcula invoke/dominio/comparar.py, el gemelo de `comparar` de web/js/editor_modelo.js; el
test JS (tests/js/compartidos.test.mjs) exige que la pantalla dé exactamente lo mismo, con las mismas
palabras por cambio (`encabezadoCambio`). Así el anexo del documento de C82 y «Comparar con…» no pueden
decir cosas distintas. Cada caso parte de un cuestionario de tests/compartidos/ (`a`) y le aplica una
mutación (`b`, completo). Se regenera con
    python tests/compartidos/generar_comparar.py
y el diff del JSON se revisa en el PR.
"""
import copy
import json
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from invoke.dominio import comparar as cmp  # noqa: E402
from invoke.dominio.lectura import operandos  # noqa: E402
from tests.compartidos.generar_lectura import CATALOGO, definiciones  # noqa: E402


def _bloque(d, bid):
    return next(b for b in d["bloques"] if b["id"] == bid)


def _pantalla(d, pid):
    return next(p for b in d["bloques"] for p in b["pantallas"] if p["id"] == pid)


def _pregunta(d, qid):
    return next(q for b in d["bloques"] for p in b["pantallas"] for q in p["preguntas"] if q["id"] == qid)


def _sacar_pregunta(d, qid):
    for b in d["bloques"]:
        for p in b["pantallas"]:
            for i, q in enumerate(p["preguntas"]):
                if q["id"] == qid:
                    return p["preguntas"].pop(i)
    raise KeyError(qid)


def _mutar(f):
    def m(d):
        f(d)
        return d
    return m


def _con(q, **cambios):
    for k, v in cambios.items():
        if v is None and k.startswith("sin_"):
            q.pop(k[4:], None)
        else:
            q[k] = v


def _reordenar_claves(d):
    """El mismo objeto con las claves en otro orden: no es una diferencia de campos."""
    q = _pregunta(d, "CIUDAD")
    for k in list(q)[::-1]:
        q[k] = q.pop(k)


MUTACIONES = [
    ("idénticas", "satisfaccion", lambda d: d),
    ("R45.1: cambia el texto de una opción", "satisfaccion", _mutar(lambda d: _pregunta(d, "F1")["opciones"][0].update(texto="Sí, cliente activo"))),
    ("opción agregada, quitada y reordenada", "avanzado", _mutar(lambda d: _pregunta(d, "CIUDAD").update(
        opciones=[*reversed(_pregunta(d, "CIUDAD")["opciones"][1:]), {"codigo": "99", "texto": "Otra ciudad «nueva» 🙂"}]))),
    ("pregunta agregada, quitada y con otro texto", "satisfaccion", _mutar(lambda d: (
        _sacar_pregunta(d, "FNAC"),
        _pantalla(d, "S_CIERRE")["preguntas"].append({"id": "NPS", "tipo": "numero", "texto": "Del 0 al 10, ¿nos recomendaría?", "minimo": 0, "maximo": 10}),
        _pregunta(d, "COMENT").update(texto="¿Algún **comentario** sobre {guia.segmento}?")))),
    ("pregunta movida de pantalla y dentro de la pantalla", "avanzado", _mutar(lambda d: (
        _pantalla(d, "S2")["preguntas"].append(_sacar_pregunta(d, "APODO")),
        _pantalla(d, "S1")["preguntas"].reverse()))),
    ("pantalla movida de bloque y bloques reordenados", "avanzado", _mutar(lambda d: (
        _bloque(d, "B3")["pantallas"].insert(0, _bloque(d, "B1")["pantallas"].pop(1)),
        d["bloques"].insert(0, d["bloques"].pop(2))))),
    ("mostrar_si cambiado, agregado, quitado y en null", "avanzado", _mutar(lambda d: (
        _pantalla(d, "S5").update(mostrar_si={"op": "==", "args": [{"var": "CIUDAD"}, "2"]}),
        _pregunta(d, "P5").update(mostrar_si={"op": "and", "args": [{"op": ">=", "args": [{"var": "EDAD"}, 18]},
                                                                    {"op": "==", "args": [{"guia": "segmento"}, "publico"]}]}),
        _pantalla(d, "S8").pop("mostrar_si"),
        _pregunta(d, "APODO").update(mostrar_si=None)))),
    ("flujo con y sin si, y validación cambiada", "satisfaccion", _mutar(lambda d: (
        _pantalla(d, "S_FILTRO")["siguiente"].insert(0, {"si": {"op": "<", "args": [{"var": "EDAD"}, 18]}, "fin": "menor"}),
        _pantalla(d, "S_FILTRO")["siguiente"].append({"ir_a": "S_CIERRE"}),
        _pantalla(d, "S_CIERRE")["validaciones"][0].update(error="Revisá la cédula, por favor")))),
    ("fórmula y comparación entre preguntas que el armador no representa", "avanzado", _mutar(lambda d: (
        _pregunta(d, "F6").update(expresion={"op": "*", "args": [{"var": "EDAD"}, 1.5]}),
        _pregunta(d, "PB").update(mostrar_si={"op": "==", "args": [{"var": "EDAD"}, {"var": "NPERS"}]})))),
    ("columna de tabla con opciones anidadas", "avanzado", _mutar(lambda d: (
        _pregunta(d, "T")["columnas"].append({"id": "C9", "texto": "Nueva", "tipo": "simple", "opciones": [{"codigo": 1, "texto": "Sí"}]}),
        _pregunta(d, "T")["columnas"][0].update(texto="Encabezado cambiado"),
        [c.update(opciones=c["opciones"][:-1]) for c in _pregunta(d, "T")["columnas"] if c.get("opciones")]))),
    ("raíz: nombre, ramas y aleatorizar_bloques", "avanzado", _mutar(lambda d: (
        d.update(nombre="Avanzado — v2"),
        d["ramas"][0].update(peso=3),
        d.update(aleatorizar_bloques=[["B2", "B3"]])))),
    ("repetir como objeto y números enteros escritos con decimales", "avanzado", _mutar(lambda d: (
        _bloque(d, "B2").update(repetir={**_bloque(d, "B2")["repetir"], "tomar": "todas"}),
        _pregunta(d, "EDAD").update(minimo=1.0, maximo=120.5, decimales=0.0001, largo_maximo=1e-7),
        _pregunta(d, "P7").update(marcas={"b": 1, "10": 2.0, "2": [3, None]})))),
    ("código numérico frente a código de texto", "satisfaccion", _mutar(lambda d: _pregunta(d, "F1")["opciones"].__setitem__(
        0, {**_pregunta(d, "F1")["opciones"][0], "codigo": int(_pregunta(d, "F1")["opciones"][0]["codigo"])}
        if str(_pregunta(d, "F1")["opciones"][0]["codigo"]).isdigit() else {**_pregunta(d, "F1")["opciones"][0], "codigo": 7}))),
    ("claves en otro orden: sin diferencias", "avanzado", _mutar(_reordenar_claves)),
    ("textos con tildes, comillas, saltos y emoji", "azar", _mutar(lambda d: (
        d["bloques"][0]["pantallas"][0].update(texto='Línea 1\n«Dijo "hola"» \\ fin 🙂'),
        d["bloques"][0]["pantallas"][0]["preguntas"][0].update(ayuda="\tcon tabulador", error=None)))),
]


def main() -> None:
    defs = definiciones()
    casos = []
    for nombre, base, mutar in MUTACIONES:
        a = defs[base]
        b = mutar(copy.deepcopy(a))
        esperado = cmp.comparar(a, b, cmp.lector(operandos(b, CATALOGO)))
        casos.append({"nombre": nombre, "a": base, "b": b, "esperado": esperado,
                      "encabezados": [cmp.encabezado(c) for c in esperado], "resumen": cmp.texto_diferencias(len(esperado))})
    destino = RAIZ / "tests/compartidos/comparar.json"
    destino.write_text(json.dumps({"catalogo": CATALOGO, "casos": casos}, ensure_ascii=False, indent=1) + "\n")
    print(f"{destino}: {len(casos)} pares")


if __name__ == "__main__":
    main()
