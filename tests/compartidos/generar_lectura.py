"""Genera tests/compartidos/lectura.json: condiciones con su lectura en castellano (R39.2).

La lectura la calcula invoke/dominio/lectura.py; el test JS (tests/js/compartidos.test.mjs) exige que
`leer` de web/js/condiciones.js dé exactamente el mismo texto. Entran todas las condiciones de los
cuestionarios de tests/compartidos/ y una por cada operador del armador. Se regenera con
    python tests/compartidos/generar_lectura.py
y el diff del JSON se revisa en el PR.
"""
import json
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from invoke.dominio.lectura import leer, operandos  # noqa: E402

CATALOGO = [
    {"clave": "segmento", "etiqueta": "Segmento", "tipo": "categorica", "activa": True,
     "categorias": [{"clave": "privado", "etiqueta": "Privado"}, {"clave": "publico", "etiqueta": "Público"},
                    {"clave": "viejo", "etiqueta": "Ya no se usa", "activa": False}]},
    {"clave": "edad", "etiqueta": "Edad del titular", "tipo": "numerica", "activa": True, "categorias": []},
    {"clave": "baja", "etiqueta": "Dada de baja", "tipo": "texto", "activa": False, "categorias": []},
]

SINTETICAS = {
    "avanzado": [
        {"op": "or", "args": [{"op": "contiene", "args": [{"var": "P4"}, "1"]}, {"op": "contiene", "args": [{"var": "P4"}, "3"]}]},
        {"op": "not", "args": [{"op": "contiene", "args": [{"var": "P4"}, "2"]}]},
        {"op": "not", "args": [{"op": "in", "args": [{"var": "CIUDAD"}, "1", "2"]}]},
        {"op": "entre", "args": [{"var": "EDAD"}, 18, 65]},
        {"op": ">=", "args": [{"op": "cantidad", "args": [{"var": "P4"}]}, 2]},
        {"op": "en_posicion", "args": [{"var": "RK"}, "1", 1]},
        {"op": "entre_primeras", "args": [{"var": "RK"}, "2", 2]},
        {"rama": "A"},
        {"op": "==", "args": [{"guia": "segmento"}, "publico"]},
        {"op": "<", "args": [{"guia": "edad"}, 30]},
        {"op": "==", "args": [{"guia": "baja"}, "si"]},
        {"op": "vacio", "args": [{"guia": "estrato"}]},
        {"op": "==", "args": [{"iter": "codigo"}, "2"]},
        {"op": "and", "args": [{"op": "!=", "args": [{"var": "P5"}, "1"]},
                               {"op": "not", "args": [{"op": "or", "args": [{"op": ">", "args": [{"var": "EDAD"}, 90]},
                                                                            {"op": "vacio", "args": [{"var": "NPERS"}]}]}]}]},
        {"op": "==", "args": [{"var": "NO_EXISTE"}, "1"]},
        {"op": "+", "args": [{"var": "EDAD"}, 1]},
        {"op": "==", "args": [{"var": "EDAD"}, {"var": "NPERS"}]},
        {"op": "==", "args": [{"var": "EDAD"}, None]},
        {"op": "==", "args": [{"var": "P5"}, ""]},
        {"op": "==", "args": [{"var": "EDAD"}, 1.5]},
    ],
}


def definiciones() -> dict:
    defs = {"satisfaccion": json.loads((RAIZ / "schemas/ejemplos/satisfaccion_clientes.json").read_text())}
    defs.update(json.loads((RAIZ / "tests/compartidos/definiciones_c34_c53.json").read_text()))
    return defs


def condiciones(nodo, out):
    """Todas las condiciones de un cuestionario: mostrar_si, reglas, validaciones."""
    if isinstance(nodo, list):
        for x in nodo:
            condiciones(x, out)
    elif isinstance(nodo, dict):
        for k, v in nodo.items():
            if k in ("mostrar_si", "si"):
                out.append(v)
            else:
                condiciones(v, out)
    return out


def main() -> None:
    casos = []
    for nombre, d in definiciones().items():
        ops = operandos(d, CATALOGO)
        vistos = set()
        for e in condiciones(d, []) + SINTETICAS.get(nombre, []):
            k = json.dumps(e, sort_keys=True)
            if k in vistos:
                continue
            vistos.add(k)
            casos.append({"definicion": nombre, "expr": e, "esperado": leer(e, ops)})
    destino = RAIZ / "tests/compartidos/lectura.json"
    destino.write_text(json.dumps({"catalogo": CATALOGO, "casos": casos}, ensure_ascii=False, indent=1) + "\n")
    print(f"{destino}: {len(casos)} condiciones")


if __name__ == "__main__":
    main()
