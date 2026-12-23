"""Genera tests/compartidos/simulacion.json: corridas del simulador de C40 con su salida esperada.

La salida la calcula la implementación Python (invoke/dominio/simulador.py); el test JS
(tests/js/compartidos.test.mjs) exige la misma salida exacta, respuestas incluidas. Si cambia la
semántica a propósito, se regenera con
    python tests/compartidos/generar_simulacion.py
y el diff del JSON se revisa en el PR.
"""
import json
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from invoke.dominio.simulador import simular  # noqa: E402

CORRIDAS = [
    {"nombre": "satisfacción, semilla 1", "definicion": "schemas/ejemplos/satisfaccion_clientes.json", "n": 12, "semilla": 1},
    {"nombre": "satisfacción, otra semilla", "definicion": "schemas/ejemplos/satisfaccion_clientes.json", "n": 12, "semilla": 99},
    {"nombre": "avanzado: vueltas, ranking, suma, tabla, cascada, avisos", "definicion": "avanzado", "n": 15, "semilla": 3},
    {"nombre": "avanzado con una respuesta fijada (R40.4)", "definicion": "avanzado", "n": 10, "semilla": 3, "fijadas": {"P4": ["1", "3"]}},
    {"nombre": "azar: bloques rotados, k de n, opciones al azar", "definicion": "azar", "n": 12, "semilla": 5},
    # C58, R58.3: con guía. Categórica con «sin valor», numérica en tramos, texto, y una condición que
    # combina dos propiedades (zona = Interior y edad > 60).
    {"nombre": "guía: categórica, numérica, texto y sin valor", "definicion": "guia", "n": 20, "semilla": 7,
     "guia": {
         "zona": {"tipo": "categorica", "filas": [{"valor": "mvd", "texto": "Montevideo", "n": 8},
                                                   {"valor": "int", "texto": "Interior", "n": 10},
                                                   {"sin_valor": True, "n": 2}]},
         "edad": {"tipo": "numerica", "filas": [{"desde": 18, "hasta": 39, "n": 6}, {"desde": 40, "hasta": 60, "n": 7},
                                                 {"desde": 61, "hasta": 90, "n": 7}]},
         "nombre": {"tipo": "texto", "filas": [{"valor": "Ana", "n": 5}, {"valor": "Luis", "n": 5}, {"sin_valor": True, "n": 10}]},
     }},
    # C74: NOTA (opcional) y TRABA (obligatoria) no se responden nunca; con A = 1 la entrevista queda
    # trabada en S2 y cuenta como «sin terminar», con su validación en la tabla de bloqueos.
    {"nombre": "C74: preguntas que el simulador no puebla", "definicion": "no_simular", "n": 12, "semilla": 4},
    {"nombre": "guía: otra semilla, todo Interior", "definicion": "guia", "n": 10, "semilla": 8,
     "guia": {
         "zona": {"tipo": "categorica", "filas": [{"valor": "int", "texto": "Interior", "n": 10}]},
         "edad": {"tipo": "numerica", "filas": [{"desde": 70, "hasta": 70, "n": 4}, {"sin_valor": True, "n": 6}]},
     }},
    # C86: la columna con total se reparte como la suma, con la fila «Auto» visible o no según AUTO.
    {"nombre": "C86: tabla con total por columna", "definicion": "total_columna", "n": 12, "semilla": 2},
    # C84: la entrevista k es el k-ésimo caso de la rotación; las opciones de P2 siguen al azar.
    {"nombre": "C84: rotar y aleatorizar por elemento", "definicion": "rotar", "n": 8, "semilla": 6},
    # C83: palabras y respuestas por entrevista y por pantalla; la grilla de 12 filas avisa y la de 10 no;
    # A1 a A4 (en dos pantallas, con una fórmula en el medio) avisan y tres abiertas más una numero no.
    {"nombre": "C83: duración y fatiga", "definicion": "duracion", "n": 12, "semilla": 6},
    # C91: el enunciado no se genera, no suma al largo ni respuestas, sus palabras sí y no corta las abiertas.
    {"nombre": "C91: enunciados", "definicion": "enunciados", "n": 8, "semilla": 2},
]


def definicion(nombre: str) -> dict:
    if nombre.endswith(".json"):
        return json.loads((RAIZ / nombre).read_text())
    defs = json.loads((RAIZ / "tests/compartidos/definiciones_c34_c53.json").read_text())
    defs.update(json.loads((RAIZ / "tests/compartidos/definiciones_c58.json").read_text()))
    return defs[nombre]


def main() -> None:
    casos = []
    for c in CORRIDAS:
        esperado = simular(definicion(c["definicion"]), c["n"], c["semilla"], c.get("fijadas"), c.get("guia"))
        casos.append({**c, "esperado": esperado})
    destino = RAIZ / "tests/compartidos/simulacion.json"
    destino.write_text(json.dumps({"casos": casos}, ensure_ascii=False, indent=1) + "\n")
    print(f"{destino}: {len(casos)} corridas")


if __name__ == "__main__":
    main()
