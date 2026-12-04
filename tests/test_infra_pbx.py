"""Scripts del PBX que corren en la VM y no recorre el laboratorio del apéndice A.

C1 del primer despliegue (docs/decisiones.md, DI-37): cargar_entorno.sh salía con 1
en modo producción y systemd nunca llegaba al `docker run`. Se verifica el código de
salida en los dos modos, no solo el contenido del archivo. C2 (DI-38): el PBX llega a
la base por el Cloud SQL Auth Proxy de la VM, y las unidades de systemd lo exigen.
"""
from __future__ import annotations

import os
import pathlib
import stat
import subprocess

import pytest

RAIZ_REPO = pathlib.Path(__file__).resolve().parent.parent
CARGAR_ENTORNO = RAIZ_REPO / "infra" / "asterisk" / "cargar_entorno.sh"

PBX_CONF = """\
INVOKE_PBX_DOMINIO=pbx.ejemplo.invalid
PBX_IP_PUBLICA=203.0.113.10
PBX_IP_PRIVADA=10.10.0.10
TRUNK_HOST=sip.proveedor.invalid
TRUNK_IP=198.51.100.20
TRUNK_DOMINIO=sip.proveedor.invalid
TRUNK_USUARIO=usuario
DB_NOMBRE=invoke
"""

# gcloud simulado: `gcloud secrets versions access latest --secret=X` imprime valor-X,
# salvo los secretos listados en GCLOUD_FALLA (sale con 1) o GCLOUD_VACIO (no imprime).
GCLOUD = """\
#!/usr/bin/env bash
nombre="${@: -1}"; nombre="${nombre#--secret=}"
[[ " ${GCLOUD_FALLA:-} " == *" $nombre "* ]] && { echo "PERMISSION_DENIED" >&2; exit 1; }
[[ " ${GCLOUD_VACIO:-} " == *" $nombre "* ]] && exit 0
printf 'valor-%s' "$nombre"
"""


@pytest.fixture
def host(tmp_path):
    """Árbol de archivos de la VM en un directorio temporal, con gcloud simulado."""
    (tmp_path / "etc/invoke/keys").mkdir(parents=True)
    (tmp_path / "etc/invoke/keys/pbx.crt").write_text("crt")
    (tmp_path / "etc/invoke/keys/pbx.key").write_text("key")
    (tmp_path / "etc/invoke/pbx.conf").write_text(PBX_CONF)
    binario = tmp_path / "bin"
    binario.mkdir()
    (binario / "gcloud").write_text(GCLOUD)
    (binario / "gcloud").chmod(0o755)
    return tmp_path


def correr(host, **entorno):
    destino = host / "run/invoke-pbx.env"
    destino.parent.mkdir(exist_ok=True)
    env = {
        "PATH": f"{host / 'bin'}:/usr/bin:/bin",
        "INVOKE_RAIZ": str(host),
        **entorno,
    }
    r = subprocess.run(["bash", str(CARGAR_ENTORNO), str(destino)], env=env,
                       capture_output=True, text=True, timeout=30)
    valores = {}
    if destino.exists():
        for linea in destino.read_text().splitlines():
            clave, _, valor = linea.partition("=")
            valores[clave] = valor
    return r, destino, valores


def test_modo_produccion_sale_con_cero(host):
    r, destino, v = correr(host)
    assert r.returncode == 0, r.stderr
    assert "INVOKE_PBX_LABORATORIO" not in v
    assert v["PBX_IP_PUBLICA"] == "203.0.113.10"
    assert v["TRUNK_CLAVE"] == "valor-TRUNK_CLAVE"
    assert v["ARI_CLAVE"] == "valor-ARI_CLAVE"
    assert v["DB_CLAVE_ASTERISK"] == "valor-DB_CLAVE_ASTERISK"
    assert v["DB_NOMBRE"] == "invoke"
    # C2: Asterisk va en claro al Cloud SQL Auth Proxy local, que pone el TLS (DI-38).
    assert (v["DB_PUERTO"], v["PGSSLMODE"]) == ("5432", "disable")
    assert "DB_HOST" not in v  # el host es 127.0.0.1, fijo en res_pgsql.conf
    # Tiene secretos: solo root lo lee.
    assert stat.S_IMODE(destino.stat().st_mode) == 0o600
    assert (host / "etc/invoke/sonidos").is_dir()
    assert (host / "var/lib/invoke/grabaciones").is_dir()


def test_modo_laboratorio_sale_con_cero(host):
    with open(host / "etc/invoke/pbx.conf", "a") as f:
        f.write("INVOKE_PBX_LABORATORIO=1\n")
    r, _, v = correr(host)
    assert r.returncode == 0, r.stderr
    assert v["INVOKE_PBX_LABORATORIO"] == "1"


def test_sin_certificado_no_arranca(host):
    (host / "etc/invoke/keys/pbx.key").unlink()
    r, destino, _ = correr(host)
    assert r.returncode != 0
    assert "Falta /etc/invoke/keys/pbx.key" in r.stderr
    assert not destino.exists()


@pytest.mark.parametrize("variable", ["GCLOUD_FALLA", "GCLOUD_VACIO"])
def test_un_secreto_ilegible_o_vacio_no_arranca(host, variable):
    r, destino, _ = correr(host, **{variable: "TRUNK_CLAVE"})
    assert r.returncode != 0
    assert "TRUNK_CLAVE" in r.stderr
    assert not destino.exists()


def test_sin_gcloud_lo_dice(host):
    (host / "bin/gcloud").unlink()
    env_path = f"{host / 'bin'}:/usr/bin:/bin"
    if any(pathlib.Path(d, "gcloud").exists() for d in env_path.split(":") + ["/snap/bin", "/usr/lib/google-cloud-sdk/bin"]):
        pytest.skip("hay un gcloud real en el PATH de esta máquina")
    r, _, _ = correr(host)
    assert r.returncode != 0
    assert "No se encuentra gcloud" in r.stderr
