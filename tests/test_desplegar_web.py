"""C5 y C6 (Correcciones del despliegue, segunda tanda): scripts/desplegar_web.sh, el paso 12.3.

En el despliegue real faltaba python3.12, $PROYECTO quedó vacío y `firebase deploy`, sin
`--project`, eligió solo otro proyecto de la organización. El script verifica todo antes
de escribir el .firebaserc o llamar a firebase, y nunca llama a firebase sin --project.
Se corre con gcloud, firebase y python3.12 simulados, en una copia mínima del repositorio.
"""
from __future__ import annotations

import pathlib
import shutil
import subprocess

import pytest

RAIZ_REPO = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = RAIZ_REPO / "scripts" / "desplegar_web.sh"

CONFIG_REAL = """window.INVOKE_CONFIG = window.INVOKE_CONFIG || {
  firebase: {
    apiKey: 'AIzaSyEjemploDeClavePublica000000000000',
    authDomain: 'invoke-prueba.firebaseapp.com',
    projectId: 'invoke-prueba',
    appId: '1:1:web:1',
  },
  salaWs: 'wss://sala-xxxx-rj.a.run.app/sala',
  zonaHoraria: 'America/Montevideo',
};
"""

SIMULADOS = {
    # gcloud config get-value project → el de GCLOUD_PROYECTO
    "gcloud": '#!/usr/bin/env bash\nprintf "%s\\n" "${GCLOUD_PROYECTO:-}"\n',
    # firebase anota cada llamada
    "firebase": '#!/usr/bin/env bash\necho "firebase $*" >> "$REGISTRO"\n',
    # python3.12 -m venv DIR crea un pip que solo anota
    "python3.12": ('#!/usr/bin/env bash\nmkdir -p "$3/bin"\n'
                   'printf \'#!/usr/bin/env bash\\necho "pip $*" >> "$REGISTRO"\\n\' > "$3/bin/pip"\n'
                   'chmod +x "$3/bin/pip"\n'),
}


@pytest.fixture
def repo(tmp_path):
    """Copia mínima del repositorio, lista para desplegar a invoke-prueba."""
    r = tmp_path / "repo"
    (r / "web" / "js").mkdir(parents=True)
    (r / "functions").mkdir()
    shutil.copy(RAIZ_REPO / "firebase.json", r / "firebase.json")
    shutil.copy(RAIZ_REPO / "web" / "js" / "config.ejemplo.js", r / "web" / "js" / "config.ejemplo.js")
    (r / "web" / "js" / "config.js").write_text(CONFIG_REAL)
    (r / "functions" / "requirements.txt").write_text("firebase-functions\n")
    (r / "functions" / ".env.invoke-prueba").write_text("INVOKE_DB_POOL=10\n")
    binario = tmp_path / "bin"
    binario.mkdir()
    # PATH cerrado: solo lo simulado y lo que usan los scripts (así no aparece un python3.12 del sistema).
    herramientas = tmp_path / "herramientas"
    herramientas.mkdir()
    for nombre in ("bash", "grep", "mkdir", "chmod"):
        (herramientas / nombre).symlink_to(shutil.which(nombre))
    for nombre, cuerpo in SIMULADOS.items():
        (binario / nombre).write_text(cuerpo)
        (binario / nombre).chmod(0o755)
    return r


def correr(repo, *args, sin=(), **entorno):
    binario = repo.parent / "bin"
    for nombre in sin:
        (binario / nombre).unlink()
    env = {"PATH": f"{binario}:{repo.parent / 'herramientas'}", "REGISTRO": str(repo.parent / "registro"),
           "GCLOUD_PROYECTO": "invoke-prueba", "PROYECTO": "invoke-prueba", **entorno}
    env = {k: v for k, v in env.items() if v is not None}
    r = subprocess.run(["bash", str(SCRIPT), *args], cwd=repo, env=env, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=30, check=False)
    registro = repo.parent / "registro"
    return r, registro.read_text().splitlines() if registro.exists() else []


def test_despliega_con_project_explicito(repo):
    r, llamadas = correr(repo)
    assert r.returncode == 0, r.stderr
    assert "\nDesplegando a: invoke-prueba\n" in r.stdout
    assert llamadas == ["pip install -q -r functions/requirements.txt",
                        "firebase deploy --only functions:invoke --project invoke-prueba",
                        "firebase deploy --only hosting --project invoke-prueba"]
    assert (repo / ".firebaserc").read_text().strip() == '{"projects":{"default":"invoke-prueba"}}'


@pytest.mark.parametrize("que,esperado", [("functions", "functions:invoke"), ("hosting", "hosting")])
def test_uno_solo(repo, que, esperado):
    r, llamadas = correr(repo, que)
    assert r.returncode == 0, r.stderr
    assert [l for l in llamadas if l.startswith("firebase")] == [f"firebase deploy --only {esperado} --project invoke-prueba"]


def _no_toco_nada(repo, llamadas):
    assert llamadas == [] and not (repo / ".firebaserc").exists() and not (repo / "functions" / "venv").exists()


@pytest.mark.parametrize("valor", [None, ""])
def test_sin_proyecto_no_toca_nada(repo, valor):
    r, llamadas = correr(repo, PROYECTO=valor)
    assert r.returncode != 0 and "falta PROYECTO" in r.stderr
    _no_toco_nada(repo, llamadas)


def test_gcloud_en_otro_proyecto(repo):
    r, llamadas = correr(repo, GCLOUD_PROYECTO="draga-inn")
    assert r.returncode != 0 and "gcloud apunta a 'draga-inn'" in r.stderr
    _no_toco_nada(repo, llamadas)


def test_sin_python312(repo):
    r, llamadas = correr(repo, sin=("python3.12",))
    assert r.returncode != 0 and "falta python3.12" in r.stderr and "python3 no sirve" in r.stderr
    _no_toco_nada(repo, llamadas)


def test_sin_config_js(repo):
    (repo / "web" / "js" / "config.js").unlink()
    r, llamadas = correr(repo)
    assert r.returncode != 0 and "falta web/js/config.js" in r.stderr
    _no_toco_nada(repo, llamadas)


@pytest.mark.parametrize("origen", ["ejemplo del repositorio", "ejemplo del paso 12.1"])
def test_config_con_valores_de_ejemplo(repo, origen):
    destino = repo / "web" / "js" / "config.js"
    if origen == "ejemplo del repositorio":
        shutil.copy(repo / "web" / "js" / "config.ejemplo.js", destino)
    else:
        destino.write_text(CONFIG_REAL.replace("AIzaSyEjemploDeClavePublica000000000000", "API_KEY"))
    r, llamadas = correr(repo)
    assert r.returncode != 0 and "valores de ejemplo" in r.stderr
    _no_toco_nada(repo, llamadas)


def test_config_de_otro_entorno(repo):
    (repo / "web" / "js" / "config.js").write_text(CONFIG_REAL.replace("projectId: 'invoke-prueba'", "projectId: 'otro'"))
    r, llamadas = correr(repo)
    assert r.returncode != 0 and "otro entorno" in r.stderr
    _no_toco_nada(repo, llamadas)


def test_auth_dev_nunca_en_un_despliegue(repo):
    (repo / "functions" / ".env.invoke-prueba").write_text("INVOKE_AUTH_DEV=1\n")
    r, llamadas = correr(repo)
    assert r.returncode != 0 and "INVOKE_AUTH_DEV" in r.stderr
    _no_toco_nada(repo, llamadas)


def test_ningun_firebase_del_documento_depende_del_proyecto_activo():
    """Criterio de C5: todo `firebase` que use un proyecto lleva --project (o lo nombra)."""
    sin_proyecto = ("firebase login", "firebase projects:list", "firebase --version", "npm install -g firebase-tools")
    for doc in ("despliegue.md", "aplicar-correcciones-primer-despliegue.md", "aplicar-correcciones-segunda-tanda.md"):
        ruta = RAIZ_REPO / "docs" / doc
        if not ruta.exists():
            continue
        for n, linea in enumerate(ruta.read_text().splitlines(), 1):
            for trozo in linea.split("`"):
                trozo = trozo.strip()
                # «`firebase deploy`» a secas es una mención en el texto, no un comando para correr.
                if not trozo.startswith("firebase ") or trozo.startswith(sin_proyecto) or len(trozo.split()) <= 2:
                    continue
                assert "--project" in trozo or "projects:addfirebase $PROYECTO" in trozo, f"{doc}:{n}: {trozo}"


def test_config_js_no_esta_en_el_repositorio():
    """Criterio de C6: un clon nuevo no trae valores de ningún entorno."""
    versionados = subprocess.run(["git", "ls-files", "web/js"], cwd=RAIZ_REPO, capture_output=True, text=True,
                                 check=True).stdout.split()
    assert "web/js/config.js" not in versionados and "web/js/config.ejemplo.js" in versionados
    ignorado = subprocess.run(["git", "check-ignore", "-q", "web/js/config.js"], cwd=RAIZ_REPO, check=False)
    assert ignorado.returncode == 0
    import json

    ignore = json.loads((RAIZ_REPO / "firebase.json").read_text())["hosting"]["ignore"]
    assert "js/config.ejemplo.js" in ignore and not any("config.js" in i and "ejemplo" not in i for i in ignore)


MAIN_CON_SECRETOS = 'SECRETOS = ["DATABASE_URL", "TURN_SECRETO", "ANTHROPIC_API_KEY"]\n'


def test_cada_secreto_declarado_existe_antes_de_desplegar(repo):
    """C34 a C53 (C47): functions/main.py declara ANTHROPIC_API_KEY. Si el secreto no existe, firebase
    pregunta su valor en medio del despliegue; el script lo frena antes de tocar nada."""
    (repo / "functions" / "main.py").write_text(MAIN_CON_SECRETOS)
    # gcloud simulado: «secrets describe X» falla si X no está en SECRETOS_EXISTENTES.
    (repo.parent / "bin" / "gcloud").write_text(
        '#!/usr/bin/env bash\n'
        'if [ "$1" = secrets ]; then case " $SECRETOS_EXISTENTES " in *" $3 "*) exit 0 ;; *) exit 1 ;; esac; fi\n'
        'printf "%s\\n" "${GCLOUD_PROYECTO:-}"\n')
    r, llamadas = correr(repo, SECRETOS_EXISTENTES="DATABASE_URL TURN_SECRETO")
    assert r.returncode != 0 and "falta el secreto ANTHROPIC_API_KEY" in r.stderr
    _no_toco_nada(repo, llamadas)
    r, llamadas = correr(repo, SECRETOS_EXISTENTES="DATABASE_URL TURN_SECRETO ANTHROPIC_API_KEY")
    assert r.returncode == 0, r.stderr
    # Solo Hosting no necesita los secretos.
    r, llamadas = correr(repo, "hosting", SECRETOS_EXISTENTES="")
    assert r.returncode == 0, r.stderr


def test_la_funcion_declara_los_secretos_del_paso_3():
    main = (RAIZ_REPO / "functions" / "main.py").read_text()
    despliegue = (RAIZ_REPO / "docs" / "despliegue.md").read_text()
    for s in ("DATABASE_URL", "TURN_SECRETO", "ANTHROPIC_API_KEY"):
        assert f'"{s}"' in main and s in despliegue
    assert main.count("secrets=SECRETOS") == main.count("@https_fn.on_request") == 2
    import re

    assert re.search(r"^SECRETOS = \[[^]]*\]$", main, re.M), "desplegar_web.sh lee la lista de una sola línea"


def test_el_editor_llama_a_armar_desde_word_en_la_region_de_la_funcion():
    """C47: Hosting corta a los 60 s, así que el editor llama directo a la función, que tiene 30 minutos."""
    import re

    main = (RAIZ_REPO / "functions" / "main.py").read_text()
    region = re.search(r'region="([a-z0-9-]+)"', main).group(1)
    js = (RAIZ_REPO / "web" / "js" / "editor_herramientas.js").read_text()
    assert f"https://{region}-${{proyecto}}.cloudfunctions.net/armar_desde_word?estudio=" in js
    assert "def armar_desde_word(" in main and "timeout_sec=1800" in main
