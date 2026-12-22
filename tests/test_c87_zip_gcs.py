"""C87: prueba de punta a punta del ZIP de grabaciones contra un emulador de Cloud Storage
(R87.1 a R87.4 de specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md,
que vienen de R53.5).

El trabajo `services/descargas` corre tal cual, con el `storage.Client()` real de google-cloud-storage
apuntado por STORAGE_EMULATOR_HOST a gcp-storage-emulator, levantado en este mismo proceso en
127.0.0.1 y en memoria. Así corren el BlobWriter real (el que rechaza flush() sin ignore_flush), la
subida por tramos real, la descarga y el borrado reales, y el NotFound real. Nada toca el disco ni la red.

Ojo con lo que prueba cada pieza: la restricción de flush() la pone la librería (BlobWriter), no el
emulador; el emulador es lo que permite correr esa librería entera, sin dobles, en CI.
"""
from __future__ import annotations

import contextlib
import csv
import io
import ipaddress
import logging
import socket
import zipfile

import pytest

from invoke import db
from invoke.servicios import descargas
from services.descargas import armado
from services.descargas import main as trabajo
from tests.test_c20 import RECHAZADA, _equipo, _filtro, _llamada, _pedido, _wav

pytestmark = pytest.mark.usefixtures("dsn_base")

BUCKET_GRABACIONES = "grabaciones-prueba"     # el que usa _llamada de tests/test_c20.py en las uri
BUCKET_DESCARGAS = "descargas"


# ─────────────────────────── el emulador ───────────────────────────

def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _es_loopback(direccion) -> bool:
    if not isinstance(direccion, tuple):          # sockets de unix: no salen de la máquina
        return True
    host = direccion[0]
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class Emulador:
    """El cliente real de Cloud Storage contra el emulador, más lo que se conectó durante la prueba."""

    def __init__(self, cliente, conexiones: list):
        self.cliente, self.conexiones = cliente, conexiones

    def subir(self, uri: str, datos: bytes) -> None:
        nombre_bucket, objeto = uri[5:].split("/", 1)
        self.cliente.bucket(nombre_bucket).blob(objeto).upload_from_string(datos)

    def objetos(self, bucket: str) -> list[str]:
        return sorted(b.name for b in self.cliente.list_blobs(bucket))

    def bajar(self, bucket: str, objeto: str) -> bytes:
        return self.cliente.bucket(bucket).blob(objeto).download_as_bytes()


@pytest.fixture
def gcs(monkeypatch):
    """R87.1 y R87.3: gcp-storage-emulator en proceso, en 127.0.0.1 y en un puerto libre, sin credenciales.

    No se saltea si falta la dependencia: R87.3 pide que corra en CI, así que falla con el comando para
    instalarla. El import va acá adentro para que una dependencia faltante no rompa la colección."""
    try:
        from gcp_storage_emulator.server import create_server
    except ImportError:
        pytest.fail("falta gcp-storage-emulator: pip install -r requirements-dev.txt")
    import google.auth
    from google.cloud import storage

    # Sin credenciales de GCP: si algo las buscara, la prueba se cae.
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)

    def _sin_credenciales(*_a, **_kw):
        raise AssertionError("C87 no usa credenciales de GCP")

    monkeypatch.setattr(google.auth, "default", _sin_credenciales)

    # Sin red: solo se conecta a loopback (psycopg conecta por libpq, en C, y no pasa por acá).
    for var in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    conexiones: list = []
    connect_original = socket.socket.connect

    def _solo_loopback(self, direccion):
        conexiones.append(direccion)
        if not _es_loopback(direccion):
            raise AssertionError(f"C87 no sale a la red: se intentó conectar a {direccion!r}")
        return connect_original(self, direccion)

    monkeypatch.setattr(socket.socket, "connect", _solo_loopback)

    puerto = _puerto_libre()
    srv = create_server("127.0.0.1", puerto, in_memory=True)
    srv.start()
    try:
        monkeypatch.setenv("STORAGE_EMULATOR_HOST", f"http://127.0.0.1:{puerto}")
        monkeypatch.setenv("DESCARGAS_BUCKET", BUCKET_DESCARGAS)
        cliente = storage.Client()
        for nombre in (BUCKET_GRABACIONES, BUCKET_DESCARGAS):
            cliente.create_bucket(nombre)
        yield Emulador(cliente, conexiones)
    finally:
        srv.stop()


# ─────────────────────────── ayudas ───────────────────────────

def _grabaciones(esc, emu, e, a, n, segundos=1.0, sin_subir=0):
    """`n` llamadas con su grabación en el bucket emulado y `sin_subir` más que figuran subidas pero no están."""
    subidas = {}
    for _ in range(n):
        datos = _wav(segundos)
        ll = _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA, wav=datos)
        emu.subir(f"gs://{BUCKET_GRABACIONES}/{e['codigo']}/{ll}.wav", datos)
        subidas[ll] = datos
    faltantes = [_llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA) for _ in range(sin_subir)]
    return subidas, faltantes


def _indice(z: zipfile.ZipFile) -> list[dict]:
    return list(csv.DictReader(io.StringIO(z.read("indice.csv").decode("utf-8-sig"))))


def _abrir(emu, parte) -> zipfile.ZipFile:
    """R87.2: el ZIP se baja del bucket emulado y se vuelve a abrir."""
    assert parte["bucket"] == BUCKET_DESCARGAS
    datos = emu.bajar(BUCKET_DESCARGAS, parte["objeto"])
    assert zipfile.is_zipfile(io.BytesIO(datos)), "lo que quedó en el bucket no es un ZIP"
    z = zipfile.ZipFile(io.BytesIO(datos))
    assert z.testzip() is None, "el ZIP tiene un archivo corrupto"
    # `bytes` de la parte es la estimación del armado: las grabaciones más la sobrecarga de cada entrada.
    assert 0 < sum(i.file_size for i in z.infolist() if i.filename != "indice.csv") <= parte["bytes"]
    return z


@contextlib.contextmanager
def _escribir_antes_del_arreglo(self, objeto, tipo="application/zip"):
    # Copia literal de DestinoGcs.escribir en services/descargas/main.py antes del arreglo de C53
    # (commit 5b0607b, «C34 a C53…»): blob.open sin ignore_flush=True. Va copiada porque CI clona sin
    # historia y no puede hacer `git show 5b0607b^`.
    blob = self.cliente.bucket(self.bucket).blob(objeto)
    with blob.open("wb", content_type=tipo, chunk_size=32 * 1024 * 1024) as fp:
        yield fp


# ─────────────────────────── R87.1: el ZIP se arma contra el emulador ───────────────────────────

def test_r87_1_el_trabajo_arma_el_zip_contra_el_emulador_de_cloud_storage(cur, esc, gcs):
    e, a, b, sup, _ = _equipo(esc)
    _grabaciones(esc, gcs, e, a, 2)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    trabajo.main()                       # el Cloud Run Job tal cual: crea su propio storage.Client()
    p = _pedido(cur, d["id"])
    assert p["estado"] == "lista", p["error"]
    (parte,) = p["partes"]
    assert gcs.objetos(BUCKET_DESCARGAS) == [parte["objeto"]], "la parte quedó en el bucket, no en el disco"


# ─────────────────────────── R87.2: y se vuelve a abrir ───────────────────────────

def test_r87_2_el_zip_se_baja_del_bucket_y_se_vuelve_a_abrir(cur, esc, gcs):
    e, a, b, sup, _ = _equipo(esc)
    subidas, (faltante,) = _grabaciones(esc, gcs, e, a, 2, sin_subir=1)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    trabajo.main()
    p = _pedido(cur, d["id"])
    assert p["estado"] == "lista", p["error"]
    (parte,) = p["partes"]
    assert parte["grabaciones"] == 2
    z = _abrir(gcs, parte)
    filas = {f["llamada"]: f for f in _indice(z)}
    assert sorted(filas) == sorted([*subidas, faltante])
    # Cada grabación con el nombre que arma armado.nombre_archivo y los mismos bytes que se subieron.
    esperados = {}
    usados: set[str] = set()
    for f in trabajo.filas_del_pedido({**d, "estudio_id": e["id"], "filtro": p["filtro"]}):
        if str(f["llamada_id"]) in subidas:
            esperados[armado.nombre_archivo(f, "wav", usados)] = subidas[str(f["llamada_id"])]
    assert sorted(z.namelist()) == sorted([*esperados, "indice.csv"])
    for nombre, datos in esperados.items():
        assert nombre.endswith(f"_4-{RECHAZADA}.wav"), nombre
        assert z.read(nombre) == datos, nombre
    for ll in subidas:
        assert filas[ll]["archivo"] in esperados and filas[ll]["parte"] == "1"
    # La que figura subida pero no está: pasó por el NotFound real del cliente y queda anotada.
    assert filas[faltante]["archivo"] == "" and filas[faltante]["parte"] == "0"
    assert "no se encontró en el bucket" in filas[faltante]["nota"]


def test_r87_2_varias_partes_todas_cerradas_contra_el_emulador(cur, esc, gcs):
    e, a, b, sup, _ = _equipo(esc)
    subidas, _ = _grabaciones(esc, gcs, e, a, 3)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    # main() no recibe el límite de parte: se arma con el mismo lector y destino que usa main().
    trabajo.vaciar_cola(trabajo.LectorGcs(gcs.cliente), trabajo.DestinoGcs(gcs.cliente, BUCKET_DESCARGAS),
                        limite_parte=20_000)
    p = _pedido(cur, d["id"])
    assert p["estado"] == "lista", p["error"]
    assert len(p["partes"]) >= 2
    assert gcs.objetos(BUCKET_DESCARGAS) == sorted(x["objeto"] for x in p["partes"])
    vistas = []
    for i, parte in enumerate(p["partes"], 1):
        z = _abrir(gcs, parte)
        filas = _indice(z)
        assert len(filas) == parte["grabaciones"] == len(z.namelist()) - 1
        assert {f["parte"] for f in filas} == {str(i)}
        for f in filas:
            assert z.read(f["archivo"]) == subidas[f["llamada"]]
        vistas += [f["llamada"] for f in filas]
    assert sorted(vistas) == sorted(subidas)


def test_r87_2_una_parte_de_mas_de_un_tramo_de_subida(cur, esc, gcs, monkeypatch):
    """Unos 36 MB, más que el chunk_size de 32 MiB de DestinoGcs: el BlobWriter real manda un tramo
    intermedio (308) y el último recién en close(), que es justo el paso donde estaba el flush()."""
    e, a, b, sup, _ = _equipo(esc)
    subidas, _ = _grabaciones(esc, gcs, e, a, 3, segundos=750)
    assert sum(map(len, subidas.values())) > 32 * 1024 * 1024
    from google.resumable_media.requests import ResumableUpload

    tramos = []
    transmitir = ResumableUpload.transmit_next_chunk

    def _contar(self, *a, **kw):
        r = transmitir(self, *a, **kw)
        tramos.append(r.status_code)
        return r

    monkeypatch.setattr(ResumableUpload, "transmit_next_chunk", _contar)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    trabajo.main()
    p = _pedido(cur, d["id"])
    assert p["estado"] == "lista", p["error"]
    (parte,) = p["partes"]
    assert parte["bytes"] > 32 * 1024 * 1024
    assert tramos == [308, 200], "un tramo intermedio y el último, que se manda al cerrar"
    z = _abrir(gcs, parte)
    for f in _indice(z):
        assert z.read(f["archivo"]) == subidas[f["llamada"]]


# ─────────────────────────── R87.3: corre en CI sin credenciales ni red ───────────────────────────

def test_r87_3_corre_sin_credenciales_de_gcp_ni_red(cur, esc, gcs):
    import google.auth
    from google.auth.credentials import AnonymousCredentials
    from google.cloud import storage

    with pytest.raises(AssertionError, match="no usa credenciales"):
        google.auth.default()
    cliente = storage.Client()            # el mismo constructor que usa main()
    assert isinstance(cliente._credentials, AnonymousCredentials)
    with pytest.raises(AssertionError, match="no sale a la red"):
        socket.create_connection(("192.0.2.1", 443), timeout=1)    # TEST-NET-1: nunca llega a salir
    e, a, b, sup, _ = _equipo(esc)
    _grabaciones(esc, gcs, e, a, 1)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    trabajo.main()
    assert _pedido(cur, d["id"])["estado"] == "lista"
    hechas = [c for c in gcs.conexiones if c[0] != "192.0.2.1"]
    assert hechas and all(_es_loopback(c) for c in hechas), hechas


# ─────────────────────────── R87.4: con el código anterior, falla ───────────────────────────

def test_r87_4_con_el_escritor_de_antes_del_arreglo_la_prueba_se_pone_en_rojo(cur, esc, gcs, monkeypatch, caplog):
    """La misma prueba de R87.1 con DestinoGcs.escribir como era antes de C53: el BlobWriter real
    rechaza el flush() que hace zipfile al cerrar y el pedido no queda listo. Si alguna vez la librería
    o el emulador dejaran de detectar el defecto, este test se pone en rojo."""
    monkeypatch.setattr(trabajo.DestinoGcs, "escribir", _escribir_antes_del_arreglo)
    e, a, b, sup, _ = _equipo(esc)
    _grabaciones(esc, gcs, e, a, 2)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    with caplog.at_level(logging.ERROR, logger="invoke.descargas"):
        trabajo.main()
    p = _pedido(cur, d["id"])
    assert p["estado"] == "fallo" and not p["partes"]
    assert "Cannot flush without finalizing upload" in caplog.text
    assert gcs.objetos(BUCKET_DESCARGAS) == [], "no queda ningún ZIP roto en el bucket"
