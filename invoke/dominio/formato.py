"""C51: texto con formato en el cuestionario. Gemelo de web/js/formato.js (regla 9).

Marcas permitidas: **negrita**, *cursiva*, __subrayado__ y el salto de línea. Nada más: ni enlaces,
ni HTML, ni imágenes. El texto se escapa entero antes de aplicar las marcas, así que un «<script>»
se muestra tal cual. Las referencias (C13) se reemplazan después, con su valor escapado
(Motor.texto(..., escapar=True)): una respuesta abierta con asteriscos no se vuelve negrita.
La batería compartida tests/compartidos/formato.json corre contra los dos.
"""
from __future__ import annotations

import re

_ESC = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}
# Una marca no abre seguida de un espacio ni cierra después de uno: «5 * 3 * 2» no es cursiva.
_NEGRITA = re.compile(r"\*\*(?!\s)(.+?)(?<!\s)\*\*")
_SUBRAYADO = re.compile(r"__(?!\s)(.+?)(?<!\s)__")
_CURSIVA = re.compile(r"\*(?!\s)(.+?)(?<!\s)\*")
_ETIQUETA = re.compile(r"(<b>|</b>|<i>|</i>|<u>|</u>|<br>)")
# C83: los separadores de palabras, iguales en los dos gemelos. str.split() de Python corta también en U+001C a
# U+001F y U+0085, que el \s de JS no incluye, y no corta en U+FEFF (el BOM que se pega desde Word), que \s de JS
# sí incluye: se usa la unión explícita en los dos lados.
_SEPARADORES = re.compile(r"[\s\x1c-\x1f\x85\ufeff]+")


def escapar(texto: object) -> str:
    return "".join(_ESC.get(c, c) for c in ("" if texto is None else str(texto)))


def marcar(texto: str | None) -> str:
    """El texto escapado, con las marcas pasadas a <b>, <i>, <u> y <br>."""
    h = escapar(texto)
    h = _NEGRITA.sub(r"<b>\1</b>", h)
    h = _SUBRAYADO.sub(r"<u>\1</u>", h)
    h = _CURSIVA.sub(r"<i>\1</i>", h)
    return h.replace("\r\n", "\n").replace("\n", "<br>")


def sin_marcas(texto: str | None) -> str:
    """El texto como lo lee alguien: sin asteriscos ni guiones bajos de formato."""
    return desescapar(_ETIQUETA.sub(lambda m: "\n" if m.group(1) == "<br>" else "", marcar(texto)))


def contar_palabras(texto: str | None) -> int:
    """C83, R83.2: las palabras de un texto, para la duración estimada. Una palabra es lo que queda entre
    espacios (incluido el NBSP, el salto de línea, U+0085 y el BOM U+FEFF) con al menos una letra o un dígito:
    «—» o «¿?» sueltos no cuentan. Se usa sobre sin_marcas(), así los asteriscos de formato no suman. Gemela de
    contarPalabras: los separadores son _SEPARADORES, el mismo conjunto que usa ella."""
    return sum(1 for w in _SEPARADORES.split(texto or "") if any(c.isalnum() for c in w))


def desescapar(h: str) -> str:
    for c, e in _ESC.items():
        if c != "&":
            h = h.replace(e, c)
    return h.replace("&amp;", "&")


def trozos(html: str) -> list[tuple[str, frozenset[str]]]:
    """El HTML de marcar() en trozos de texto con su estilo ({'b', 'i', 'u'}); un salto es '\\n'.
    Lo usa el documento de C39 para armar los runs de Word."""
    activos: set[str] = set()
    out: list[tuple[str, frozenset[str]]] = []
    for parte in _ETIQUETA.split(html):
        if not parte:
            continue
        if parte == "<br>":
            out.append(("\n", frozenset(activos)))
        elif _ETIQUETA.fullmatch(parte):
            (activos.discard if parte.startswith("</") else activos.add)(parte.strip("</>"))
        else:
            out.append((desescapar(parte), frozenset(activos)))
    return out
