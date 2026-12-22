"""Regenera los golden de R81.3 (C81): el documento del cuestionario SIN plantilla.

R81.3 pide que un cuestionario sin plantilla se exporte «igual, con el formato actual». Los golden se fijaron
con documento.py de antes de C81; tests/test_c81_c89.py::test_r81_3_... compara contra ellos. Regenerarlos es
una decisión: solo cuando un pedido cambia a propósito el documento sin plantilla (por ejemplo, un texto de la
lógica), y se explica en el commit.

    python tests/generar_golden_documento.py

Escribe en tests/golden/: documento_sin_plantilla_{publicado,borrador}.html, los XML que arma el código
(word/document.xml y el pie) de cada .docx y documento_sin_plantilla_docx.json con el sha256 de cada miembro
del zip (se compara por miembro porque el zip trae la fecha de guardado).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import pathlib
import sys
import zipfile

RAIZ = pathlib.Path(__file__).resolve().parent.parent
GOLDEN = RAIZ / "tests" / "golden"
# Los miembros del .docx que arma el código; el resto sale de la plantilla de python-docx.
XML_PROPIOS = ("word/document.xml", "word/footer1.xml")


def entrada() -> tuple[dict, list[dict], dict[str, dict]]:
    e = json.loads((GOLDEN / "documento_entrada.json").read_text(encoding="utf-8"))
    cs = {}
    for estado in ("publicado", "borrador"):
        c = dict(e[estado], definicion=e["definicion"])
        if c["publicado_en"]:
            c["publicado_en"] = dt.datetime.fromisoformat(c["publicado_en"])
        cs[estado] = c
    return e["definicion"], e["catalogo"], cs


def miembros(docx: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(docx)) as z:
        return {i.filename: z.read(i.filename) for i in z.infolist()}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def salidas() -> dict[str, tuple[bytes, dict[str, bytes]]]:
    """Por estado: (html, miembros del docx) con el documento.py de hoy y sin plantilla."""
    sys.path.insert(0, str(RAIZ))
    from invoke.servicios import documento

    d, catalogo, cs = entrada()
    doc = documento.armar_definicion(d, catalogo)
    return {estado: (documento.a_html(doc, c), miembros(documento.a_docx(doc, c))) for estado, c in cs.items()}


def main() -> None:
    hashes = {}
    for estado, (html, zipm) in salidas().items():
        (GOLDEN / f"documento_sin_plantilla_{estado}.html").write_bytes(html)
        for m in XML_PROPIOS:
            (GOLDEN / f"documento_sin_plantilla_{estado}_{m.split('/')[-1]}").write_bytes(zipm[m])
        hashes[estado] = {m: sha(b) for m, b in sorted(zipm.items())}
    (GOLDEN / "documento_sin_plantilla_docx.json").write_text(json.dumps(hashes, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
