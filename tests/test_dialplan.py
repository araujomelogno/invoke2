"""C8 (Correcciones del despliegue, segunda tanda): el dialplan acepta puestos de cualquier largo.

`_sala-X.` exigía dos o más caracteres después de `sala-` (X es un dígito y `.` uno o
más), así que los puestos 1 a 9 —todos los de un despliegue nuevo— nunca conectaban su
pata de audio. Esta prueba lee el `infra/asterisk/extensions.conf` real y le aplica las
reglas de patrones de Asterisk; el laboratorio (scripts/probar_pbx.py) lo confirma contra
el PBX con `dialplan show`.
"""
import re
from pathlib import Path

import pytest

CONF = Path(__file__).resolve().parents[1] / "infra" / "asterisk" / "extensions.conf"


def _regex(patron: str) -> re.Pattern:
    """Patrón de extensión de Asterisk → expresión regular (pbx.c: X, Z, N, [..], '.', '!')."""
    if not patron.startswith("_"):
        return re.compile(re.escape(patron) + r"\Z")
    salida, i = [], 1
    while i < len(patron):
        c = patron[i]
        if c == "X":
            salida.append("[0-9]")
        elif c == "Z":
            salida.append("[1-9]")
        elif c == "N":
            salida.append("[2-9]")
        elif c == ".":
            salida.append(".+")
        elif c == "!":
            salida.append(".*")
        elif c == "[":
            fin = patron.index("]", i)
            salida.append("[" + patron[i + 1:fin].replace("\\", "\\\\") + "]")
            i = fin
        else:
            salida.append(re.escape(c))
        i += 1
    return re.compile("".join(salida) + r"\Z")


def _plan() -> dict[str, list[tuple[str, list[str]]]]:
    """{contexto: [(patrón, [pasos en orden])]} con `same => n` y etiquetas."""
    plan: dict[str, list[tuple[str, list[str]]]] = {}
    contexto = None
    for linea in CONF.read_text().splitlines():
        linea = linea.split(";", 1)[0].strip()
        if not linea:
            continue
        if m := re.fullmatch(r"\[([^\]]+)\]", linea):
            contexto = m.group(1)
            plan.setdefault(contexto, [])
        elif m := re.fullmatch(r"exten\s*=>\s*([^,]+),\s*1,(.*)", linea):
            plan[contexto].append((m.group(1).strip(), [m.group(2)]))
        elif m := re.fullmatch(r"same\s*=>\s*n(?:\(([^)]+)\))?,(.*)", linea):
            etiqueta = f"({m.group(1)})" if m.group(1) else ""
            plan[contexto][-1][1].append(etiqueta + m.group(2))
    return plan


def _extension(contexto: str, numero: str):
    """La extensión que Asterisk elegiría: las exactas primero, después los patrones."""
    candidatos = _plan()[contexto]
    for patron, pasos in candidatos:
        if not patron.startswith("_") and patron == numero:
            return patron, pasos
    coinciden = [(p, s) for p, s in candidatos if p.startswith("_") and _regex(p).match(numero)]
    return coinciden[0] if coinciden else None


def _ejecutar_puesto(numero: str, endpoint: str) -> str:
    """Corre los pasos de [invoke-puesto] hasta la primera aplicación terminal."""
    ext = _extension("invoke-puesto", numero)
    assert ext, f"{numero}@invoke-puesto no existe"
    pasos = ext[1]
    variables = {"${EXTEN:5}": numero[5:], "${CHANNEL(endpoint)}": endpoint}
    i = 0
    while i < len(pasos):
        paso = re.sub(r"^\([^)]+\)", "", pasos[i])
        for k, v in variables.items():
            paso = paso.replace(k, v)
        if m := re.fullmatch(r'GotoIf\(\$\["([^"]*)" = "([^"]*)"\]\?(\w+):(\w+)\)', paso):
            destino = m.group(3) if m.group(1) == m.group(2) else m.group(4)
            i = next(j for j, p in enumerate(pasos) if p.startswith(f"({destino})"))
            continue
        if paso.startswith(("Stasis(", "Hangup(")):
            return paso
        i += 1
    raise AssertionError("el plan terminó sin Stasis ni Hangup")


@pytest.mark.parametrize("puesto", ["1", "9", "12", "123", "4567"])
def test_sala_de_cualquier_largo_entra_a_stasis(puesto):
    assert _extension("invoke-puesto", f"sala-{puesto}"), f"sala-{puesto}@invoke-puesto no existe"
    assert _ejecutar_puesto(f"sala-{puesto}", f"p{puesto}") == f"Stasis(invoke,puesto,{puesto})"


@pytest.mark.parametrize("numero,endpoint", [("sala-9", "p7"), ("sala-1", "p12"), ("sala-12", "p1"),
                                             ("sala-x", "p7"), ("sala-1", "trunk")])
def test_otro_endpoint_se_rechaza(numero, endpoint):
    assert _ejecutar_puesto(numero, endpoint) == "Hangup(21)"


def test_sala_sin_numero_no_existe():
    assert _extension("invoke-puesto", "sala-") is None


@pytest.mark.parametrize("numero", ["s", "5", "59", "59899123456", "+59899123456"])
def test_entrante_siempre_cuelga(numero):
    ext = _extension("invoke-entrante", numero)
    assert ext, f"{numero}@invoke-entrante no existe"
    assert ext[1] == ["Hangup(21)"]


def test_el_traductor_de_patrones():
    # La regla que causó C8, para que el traductor no se equivoque igual.
    assert not _regex("_sala-X.").match("sala-1")
    assert _regex("_sala-X.").match("sala-12")
    assert _regex("_X.").match("12") and not _regex("_X.").match("1")
