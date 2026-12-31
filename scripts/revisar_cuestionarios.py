"""Revisa con el código nuevo cada cuestionario que ya está en la base (C34 a C53).

Uso:
    python scripts/revisar_cuestionarios.py      # usa DATABASE_URL

Los cambios de los motores (C36 a C38, C42 a C44, C48, C49, C51 y C52) amplían el esquema del
cuestionario y la validación. Antes de desplegar las Functions nuevas, este script toma la última
versión publicada y el borrador de cada estudio (desde C106, de cada cuestionario) y los pasa por `validar_definicion`. Un cuestionario
que la versión nueva rechazara no se podría volver a guardar en el editor. Solo lee: no escribe nada.

Termina en 0 si todos pasan y en 1 si alguno no, con el estudio, la versión y el error.

    python scripts/revisar_cuestionarios.py --vacias

C75: lista las pantallas que, según las respuestas, pueden quedar sin preguntas visibles y sin texto
y que el motor nuevo ya no muestra. Las marcadas «con reglas» tienen reglas de flujo que en ese caso
no corren (R75.5), así que el recorrido puede cambiar: conviene mirarlas antes de desplegar. Solo
informa: termina en 0.
"""
from __future__ import annotations

import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from invoke.dominio.cuestionario import pantallas_que_pueden_quedar_vacias, validar_definicion  # noqa: E402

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

# C106 (0051): las versiones son del cuestionario (base_id), con su nombre propio, lo use un estudio, varios o ninguno.
CONSULTA_C106 = """
SELECT b.nombre AS codigo, c.version, c.publicado_en IS NOT NULL AS publicada, c.definicion
FROM invoke.cuestionario_base b
JOIN invoke.cuestionario c ON c.base_id = b.id
WHERE c.id IN (
  (SELECT max(id) FROM invoke.cuestionario WHERE publicado_en IS NOT NULL GROUP BY base_id)
  UNION
  (SELECT max(id) FROM invoke.cuestionario WHERE publicado_en IS NULL GROUP BY base_id))
ORDER BY b.nombre, c.version
"""


def _consultar(cur) -> list:
    """La última publicada y el borrador de cada cuestionario; antes de la 0051, de cada estudio."""
    cur.execute("SELECT to_regclass('invoke.cuestionario_base') IS NOT NULL")
    f = cur.fetchone()
    c106 = next(iter(f.values())) if isinstance(f, dict) else f[0]
    cur.execute(CONSULTA_C106 if c106 else CONSULTA)
    return cur.fetchall()


def revisar(cur) -> tuple[int, list[str]]:
    """Cuántos cuestionarios se revisaron y un renglón por cada uno que no pasa."""
    filas = _consultar(cur)
    problemas = []
    for f in filas:
        codigo, version, publicada, definicion = (f["codigo"], f["version"], f["publicada"], f["definicion"]) \
            if isinstance(f, dict) else f
        errores = validar_definicion(definicion)
        if errores:
            cual = "publicada" if publicada else "borrador"
            problemas.append(f"{codigo} v{version} ({cual}): " + "; ".join(errores[:5]))
    return len(filas), problemas


def vacias(cur) -> list[str]:
    """C75: un renglón por pantalla que puede quedar vacía, en la última publicada y el borrador."""
    out = []
    for f in _consultar(cur):
        codigo, version, publicada, definicion = (f["codigo"], f["version"], f["publicada"], f["definicion"]) \
            if isinstance(f, dict) else f
        cual = "publicada" if publicada else "borrador"
        for v in pantallas_que_pueden_quedar_vacias(definicion):
            reglas = "con reglas: el recorrido puede cambiar" if v["con_reglas"] else "sin reglas: solo se saltea"
            out.append(f"{codigo} v{version} ({cual}): pantalla {v['pantalla']} del bloque {v['bloque']}, {reglas}")
    return out


def main() -> int:
    import psycopg

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn, conn.cursor() as cur:
        if "--vacias" in sys.argv[1:]:
            renglones = vacias(cur)
            for r in renglones:
                print(r)
            print(f"{len(renglones)} pantallas pueden quedar vacías "
                  f"({sum('con reglas' in r for r in renglones)} con reglas de flujo)")
            return 0
        n, problemas = revisar(cur)
    for p in problemas:
        print(p)
    print(f"revisados {n} cuestionarios: {len(problemas)} con errores")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
