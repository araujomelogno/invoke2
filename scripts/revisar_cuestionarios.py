"""Revisa con el código nuevo cada cuestionario que ya está en la base (C34 a C53).

Uso:
    python scripts/revisar_cuestionarios.py      # usa DATABASE_URL

Los cambios de los motores (C36 a C38, C42 a C44, C48, C49, C51 y C52) amplían el esquema del
cuestionario y la validación. Antes de desplegar las Functions nuevas, este script toma la última
versión publicada y el borrador de cada estudio y los pasa por `validar_definicion`. Un cuestionario
que la versión nueva rechazara no se podría volver a guardar en el editor. Solo lee: no escribe nada.

Termina en 0 si todos pasan y en 1 si alguno no, con el estudio, la versión y el error.
"""
from __future__ import annotations

import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from invoke.dominio.cuestionario import validar_definicion  # noqa: E402

CONSULTA = """
SELECT e.codigo, c.version, c.publicado_en IS NOT NULL AS publicada, c.definicion
FROM invoke.estudio e
JOIN invoke.cuestionario c ON c.estudio_id = e.id
WHERE c.id IN (
  (SELECT max(id) FROM invoke.cuestionario WHERE publicado_en IS NOT NULL GROUP BY estudio_id)
  UNION
  (SELECT max(id) FROM invoke.cuestionario WHERE publicado_en IS NULL GROUP BY estudio_id))
ORDER BY e.codigo, c.version
"""


def revisar(cur) -> tuple[int, list[str]]:
    """Cuántos cuestionarios se revisaron y un renglón por cada uno que no pasa."""
    cur.execute(CONSULTA)
    filas = cur.fetchall()
    problemas = []
    for f in filas:
        codigo, version, publicada, definicion = (f["codigo"], f["version"], f["publicada"], f["definicion"]) \
            if isinstance(f, dict) else f
        errores = validar_definicion(definicion)
        if errores:
            cual = "publicada" if publicada else "borrador"
            problemas.append(f"{codigo} v{version} ({cual}): " + "; ".join(errores[:5]))
    return len(filas), problemas


def main() -> int:
    import psycopg

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        n, problemas = revisar(cur)
    for p in problemas:
        print(p)
    print(f"revisados {n} cuestionarios: {len(problemas)} con errores")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
