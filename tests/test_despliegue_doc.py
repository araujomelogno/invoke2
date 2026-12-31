"""Los bloques de comandos de las guías de despliegue se pegan tal cual en bash y en zsh (DI-39).

C3 y C4 del primer despliegue fueron comandos del documento que fallaban al pegarlos:
`read -rsp` (en zsh, `-p` lee de un coproceso) y marcadores `<…>` (el shell los lee
como redirección). Se revisa la sintaxis de cada bloque `bash` con `bash -n` y `zsh -n`,
sin ejecutar nada, y se rechazan esos dos patrones.
"""
from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import textwrap

import pytest

DOCS = pathlib.Path(__file__).resolve().parent.parent / "docs"
GUIAS = [DOCS / "despliegue.md", DOCS / "aplicar-correcciones-primer-despliegue.md",
         DOCS / "aplicar-correcciones-segunda-tanda.md", DOCS / "apagar-y-prender.md", DOCS / "DESPLIEGUE - tablero de operativos.md",
         DOCS / "DESPLIEGUE - C11 clasificar sin llamada pierde el intento.md",
         DOCS / "DESPLIEGUE - C17 a C20 números cortos, reservas de casos, desactivación y descarga.md",
         DOCS / "DESPLIEGUE - C21 a C23 cuota llena, guía desactivada y agendas hard y soft.md",
         DOCS / "DESPLIEGUE - C24 a C33 pantalla del encuestador, descarga del CDR y documentación del asignador.md",
         DOCS / "DESPLIEGUE - pacer predictivo trabado al subir N.md",
         DOCS / "DESPLIEGUE - C34 a C53 editor de cuestionarios y descarga de grabaciones.md",
         DOCS / "DESPLIEGUE - C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md",
         DOCS / "DESPLIEGUE - C60 a C62 reclasificar, duplicados y el atajo de la sala.md",
         DOCS / "DESPLIEGUE - C63 orden de códecs alaw.md",
         DOCS / "DESPLIEGUE - C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md",
         DOCS / "DESPLIEGUE - C70 a C80 editor de cuestionarios, lista negra y diccionario.md",
         DOCS / "DESPLIEGUE - C81 a C89 lo que quedó pendiente del editor y el simulador.md",
         DOCS / "DESPLIEGUE - C90 a C99 tope de llamadas, editor, exportación, suplentes e inactividad.md",
         DOCS / "DESPLIEGUE - pasar el tronco de Twilio al de Antel.md",
         DOCS / "DESPLIEGUE - C101 respuestas fuera del recorrido.md",
         DOCS / "DESPLIEGUE - C102 y C103 auditoría de caso y de estudio.md",
         DOCS / "DESPLIEGUE - C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md",
         DOCS / "DESPLIEGUE - C104 liquidación de los encuestadores.md",
         DOCS / "DESPLIEGUE - C105 a C107 teléfonos principal y secundarios.md",
         DOCS / "DESPLIEGUE - C108 fallas de red en el discado.md"]

# Un marcador <algo>: `<` pegado a una letra y cerrado en la misma línea. No toca
# los heredocs (<<EOF), las redirecciones (< archivo, </dev/null) ni <(…).
MARCADOR = re.compile(r"(?<![<\w])<[A-Za-zÁÉÍÓÚáéíóúñ][^<>\n]*>")
READ_CON_PROMPT = re.compile(r"\bread\s+(-\w*\s+)*-\w*p")


def bloques(guia: pathlib.Path) -> list[tuple[str, str]]:
    texto = guia.read_text()
    encontrados = []
    for m in re.finditer(r"^([ \t]*)```bash\n(.*?)^\1```$", texto, re.M | re.S):
        linea = texto.count("\n", 0, m.start()) + 1
        encontrados.append((f"{guia.name}:{linea}", textwrap.dedent(m.group(2))))
    return encontrados


BLOQUES = [b for guia in GUIAS for b in bloques(guia)]


@pytest.mark.parametrize("guia,minimo", [(GUIAS[0], 30), (GUIAS[1], 15), (GUIAS[2], 15), (GUIAS[3], 6), (GUIAS[4], 8), (GUIAS[5], 9), (GUIAS[6], 20), (GUIAS[7], 10), (GUIAS[8], 14), (GUIAS[9], 6), (GUIAS[10], 18), (GUIAS[11], 30), (GUIAS[12], 12), (GUIAS[13], 14), (GUIAS[14], 12), (GUIAS[15], 14), (GUIAS[16], 15), (GUIAS[17], 24), (GUIAS[18], 30), (GUIAS[19], 26), (GUIAS[20], 26), (GUIAS[21], 38), (GUIAS[22], 28), (GUIAS[23], 44), (GUIAS[24], 34)], ids=lambda g: getattr(g, "name", g))
def test_hay_bloques(guia, minimo):
    assert len(bloques(guia)) >= minimo


@pytest.mark.parametrize("linea,bloque", BLOQUES, ids=[n for n, _ in BLOQUES])
def test_sin_marcadores_ni_read_p(linea, bloque):
    assert not MARCADOR.search(bloque), (
        f"marcador <…> en el bloque {linea}: usar PALABRA_EN_MAYÚSCULAS")
    assert not READ_CON_PROMPT.search(bloque), (
        f"`read -p` en el bloque {linea}: en zsh lee de un coproceso")


@pytest.mark.parametrize("shell", ["bash", "zsh"])
@pytest.mark.parametrize("linea,bloque", BLOQUES, ids=[n for n, _ in BLOQUES])
def test_sintaxis(shell, linea, bloque, tmp_path):
    if not shutil.which(shell):
        pytest.skip(f"{shell} no está instalado")
    archivo = tmp_path / "bloque.sh"
    archivo.write_text(bloque)
    r = subprocess.run([shell, "-n", str(archivo)], capture_output=True, text=True, timeout=10)
    assert r.returncode == 0, f"{shell} -n falla en el bloque {linea}:\n{r.stderr}"


@pytest.mark.parametrize("guia", GUIAS, ids=lambda g: g.name)
def test_zsh_con_comentarios_esta_explicado(guia):
    # zsh interactivo no reconoce `#` sin esta opción: toda guía con comentarios en sus bloques lo explica.
    if any(re.search(r"(^|\s)#", b, re.M) for _, b in bloques(guia)):
        assert "setopt interactivecomments" in guia.read_text()


@pytest.mark.parametrize("ejemplo", [
    "git checkout <etiqueta o commit>",
    "sudo certbot -m <correo de sistemas>",
    "read -rsp 'Clave: ' T",
])
def test_los_patrones_detectan_c3_y_c4(ejemplo):
    assert MARCADOR.search(ejemplo) or READ_CON_PROMPT.search(ejemplo)


@pytest.mark.parametrize("ejemplo", [
    "cat > /tmp/pbx.conf <<EOF", "openssl s_client </dev/null 2>/dev/null", "psql < db/roles.sql",
    "read -rs T", "diff <(sort a) b",
])
def test_los_patrones_no_dan_falsos_positivos(ejemplo):
    assert not MARCADOR.search(ejemplo) and not READ_CON_PROMPT.search(ejemplo)
