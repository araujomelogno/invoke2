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
]


def definicion(nombre: str) -> dict:
    if nombre.endswith(".json"):
        return json.loads((RAIZ / nombre).read_text())
    return json.loads((RAIZ / "tests/compartidos/definiciones_c34_c53.json").read_text())[nombre]


def main() -> None:
    casos = []
    for c in CORRIDAS:
        esperado = simular(definicion(c["definicion"]), c["n"], c["semilla"], c.get("fijadas"))
        casos.append({**c, "esperado": esperado})
    destino = RAIZ / "tests/compartidos/simulacion.json"
    destino.write_text(json.dumps({"casos": casos}, ensure_ascii=False, indent=1) + "\n")
    print(f"{destino}: {len(casos)} corridas")


if __name__ == "__main__":
    main()
