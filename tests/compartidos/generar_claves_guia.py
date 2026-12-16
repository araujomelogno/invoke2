"""Genera tests/compartidos/claves_guia.json: qué propiedades de guía usa cada cuestionario (C58).

La salida la calcula `claves_guia` de invoke/dominio/cuestionario.py; el test JS
(tests/js/compartidos.test.mjs) exige lo mismo de `clavesGuia` (web/js/guia-simulada.js). Si cambia
a propósito, se regenera con
    python tests/compartidos/generar_claves_guia.py
"""
import json
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from invoke.dominio.cuestionario import claves_guia  # noqa: E402
from tests.compartidos.generar_simulacion import definicion  # noqa: E402

DEFINICIONES = ["schemas/ejemplos/satisfaccion_clientes.json", "avanzado", "azar", "guia"]


def main() -> None:
    casos = [{"definicion": d, "esperado": claves_guia(definicion(d))} for d in DEFINICIONES]
    destino = RAIZ / "tests/compartidos/claves_guia.json"
    destino.write_text(json.dumps({"casos": casos}, ensure_ascii=False, indent=1) + "\n")
    print(f"{destino}: {len(casos)} definiciones")


if __name__ == "__main__":
    main()
