"""scripts/infra.sh: apagar y prender la infraestructura entre pruebas (docs/despliegue.md, «Apagar entre pruebas»).

Se corre con un gcloud simulado que anota cada llamada. Lo que importa es el orden: al apagar,
`pacer` primero y `ari` al final (un comando pendiente no vence y `ari` lo discaría al prender),
y nunca con llamadas en curso por el trunk; al prender, la base primero y Cloud Run al final.
"""
from __future__ import annotations

import pathlib
import shutil
import subprocess

import pytest

RAIZ_REPO = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = RAIZ_REPO / "scripts" / "infra.sh"

GCLOUD = r"""#!/usr/bin/env bash
echo "gcloud $*" >> "$REGISTRO"
case "$*" in
  "config get-value project") printf '%s\n' "${GCLOUD_PROYECTO:-}" ;;
  "sql instances describe"*) printf 'ALWAYS\tRUNNABLE\n' ;;
  "compute instances describe"*) printf '%s\n' "${VM_ESTADO:-RUNNING}" ;;
  "run services describe"*) printf 'spec:\n  template:\n    metadata:\n      annotations:\n        autoscaling.knative.dev/minScale: %s\n' "${MIN_SCALE:-\'1\'}" ;;
  "compute ssh"*) [ -z "${SSH_FALLA:-}" ] || exit 255; printf '%b' "${CANALES:-}" ;;
esac
"""

SLEEP = '#!/usr/bin/env bash\necho "sleep $*" >> "$REGISTRO"\n'

CANAL_PUESTO = "PJSIP/p1-00000001!invoke-puesto!s!1!Up!Stasis!invoke!p1!!!3!120!!puesto-1\n"
CANAL_TRUNK = "PJSIP/trunk-00000002!invoke-entrante!s!1!Up!Stasis!invoke!!!!3!40!!\n"


@pytest.fixture
def entorno(tmp_path):
    binario = tmp_path / "bin"
    binario.mkdir()
    for nombre, cuerpo in (("gcloud", GCLOUD), ("sleep", SLEEP)):
        (binario / nombre).write_text(cuerpo)
        (binario / nombre).chmod(0o755)
    # PATH cerrado: lo simulado y lo mínimo que usa el script.
    for nombre in ("bash", "grep", "sed"):
        (binario / nombre).symlink_to(shutil.which(nombre))
    return tmp_path


def correr(entorno, *args, **variables):
    env = {"PATH": str(entorno / "bin"), "REGISTRO": str(entorno / "registro"), "GCLOUD_PROYECTO": "invoke-prueba",
           "PROYECTO": "invoke-prueba", "REGION": "southamerica-east1", "ZONA": "southamerica-east1-a", **variables}
    env = {k: v for k, v in env.items() if v is not None}
    r = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=30, check=False)
    registro = entorno / "registro"
    llamadas = registro.read_text().splitlines() if registro.exists() else []
    return r, llamadas


def cambios(llamadas):
    """Solo lo que modifica algo (y la espera), sin las consultas."""
    claves = ("services update", "instances stop", "instances start", "instances patch", "sleep")
    return [l for l in llamadas if any(c in l for c in claves)]


def test_apagar_en_orden(entorno):
    r, llamadas = correr(entorno, "apagar", CANALES=CANAL_PUESTO)
    assert r.returncode == 0, r.stderr
    assert any(l.startswith("gcloud compute ssh pbx") for l in llamadas)
    assert cambios(llamadas) == [
        "gcloud run services update pacer --region=southamerica-east1 --min-instances=0 --quiet",
        "gcloud run services update sala --region=southamerica-east1 --min-instances=0 --quiet",
        "sleep 20",
        "gcloud run services update ari --region=southamerica-east1 --min-instances=0 --quiet",
        "gcloud compute instances stop pbx turn --zone=southamerica-east1-a --quiet",
        "gcloud sql instances patch invoke --activation-policy=NEVER --quiet",
    ]


def test_no_apaga_con_llamadas_por_el_trunk(entorno):
    r, llamadas = correr(entorno, "apagar", CANALES=CANAL_PUESTO + CANAL_TRUNK)
    assert r.returncode != 0 and "hay 1 llamada(s) por el trunk" in r.stderr
    assert cambios(llamadas) == []


def test_no_apaga_a_ciegas_si_no_puede_preguntar(entorno):
    r, llamadas = correr(entorno, "apagar", SSH_FALLA="1")
    assert r.returncode != 0 and "No apago a ciegas" in r.stderr
    assert cambios(llamadas) == []


def test_apagar_con_el_pbx_ya_detenido_no_entra(entorno):
    r, llamadas = correr(entorno, "apagar", VM_ESTADO="TERMINATED")
    assert r.returncode == 0, r.stderr
    assert not any("compute ssh" in l for l in llamadas)
    assert cambios(llamadas)[-1] == "gcloud sql instances patch invoke --activation-policy=NEVER --quiet"


def test_prender_en_orden(entorno):
    r, llamadas = correr(entorno, "prender")
    assert r.returncode == 0, r.stderr
    assert cambios(llamadas) == [
        "gcloud sql instances patch invoke --activation-policy=ALWAYS --quiet",
        "gcloud compute instances start pbx turn --zone=southamerica-east1-a --quiet",
        "gcloud run services update ari --region=southamerica-east1 --min-instances=1 --quiet",
        "gcloud run services update sala --region=southamerica-east1 --min-instances=1 --quiet",
        "gcloud run services update pacer --region=southamerica-east1 --min-instances=1 --quiet",
    ]


@pytest.mark.parametrize("min_scale,esperado", [("'1'", "1"), ("'0'", "0"), ("", "0")])
def test_estado(entorno, min_scale, esperado):
    r, llamadas = correr(entorno, "estado", MIN_SCALE=min_scale)
    assert r.returncode == 0, r.stderr
    assert "base     ALWAYS\tRUNNABLE" in r.stdout and "pbx      RUNNING" in r.stdout
    assert f"ari      instancias mínimas: {esperado}" in r.stdout
    assert cambios(llamadas) == []


@pytest.mark.parametrize("accion", ["apagar", "prender"])
def test_gcloud_en_otro_proyecto_no_toca_nada(entorno, accion):
    r, llamadas = correr(entorno, accion, GCLOUD_PROYECTO="draga-inn")
    assert r.returncode != 0 and "gcloud apunta a 'draga-inn'" in r.stderr
    assert llamadas == ["gcloud config get-value project"]


@pytest.mark.parametrize("falta", ["PROYECTO", "REGION", "ZONA"])
def test_sin_valores_no_toca_nada(entorno, falta):
    r, llamadas = correr(entorno, "apagar", **{falta: None})
    assert r.returncode != 0 and f"falta {falta}" in r.stderr
    assert llamadas == []


def test_accion_desconocida(entorno):
    r, llamadas = correr(entorno, "reiniciar")
    assert r.returncode != 0 and "uso:" in r.stderr and llamadas == []


def test_sirve_con_el_bash_de_macos():
    """macOS trae bash 3.2: sin arreglos asociativos, mapfile ni cambios de mayúsculas."""
    texto = SCRIPT.read_text()
    for prohibido in ("declare -A", "mapfile", "readarray", ",,}", "^^}"):
        assert prohibido not in texto, prohibido
