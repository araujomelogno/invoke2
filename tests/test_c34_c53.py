"""C34 a C53 (specs/INVOKE 2 — C34 a C53 lo que le falta al editor de cuestionarios.md): lo que se
prueba del lado del servidor. Los motores gemelos se prueban con la batería compartida
(tests/compartidos/cuestionario.json) y el editor con tests/js/editor_modelo.test.mjs.
"""
import copy
import io
import json
from pathlib import Path

import pytest
from google.api_core.exceptions import NotFound

from invoke import db
from invoke.dominio import cuestionario as cq
from invoke.enrutador import ErrorHttp
from invoke.servicios import cuestionarios, cuotas, descargas, estacion, exportacion
from services.descargas import main as trabajo
from tests.test_c20 import RECHAZADA, _equipo, _filtro, _llamada, _pedido, _wav

# ─────────────────────────── C53: la descarga de grabaciones ───────────────────────────


class EscritorBlob(io.RawIOBase):
    """Como `google.cloud.storage.fileio.BlobWriter`: se escribe de corrido, no se vuelve atrás y
    flush() se rechaza salvo que se abra con ignore_flush=True (R53.2). Al cerrar queda el objeto."""

    def __init__(self, blob, ignore_flush=None, **_kw):
        self.blob, self.ignore_flush, self.buf = blob, bool(ignore_flush), io.BytesIO()

    def writable(self):
        return True

    def seekable(self):
        return False

    def write(self, b):
        return self.buf.write(b)

    def tell(self):
        return self.buf.tell()

    def flush(self):
        if not self.ignore_flush:
            raise io.UnsupportedOperation("Cannot flush without finalizing upload. Use close() instead, "
                                          "or set ignore_flush=True when constructing this class (see docstring).")

    def close(self):
        if not self.closed:
            self.blob.cliente.objetos[f"gs://{self.blob.bucket}/{self.blob.nombre}"] = self.buf.getvalue()
        self.ignore_flush = True             # el close() del BlobWriter real no pasa por flush()
        super().close()


class _Blob:
    def __init__(self, cliente, bucket, nombre):
        self.cliente, self.bucket, self.nombre = cliente, bucket, nombre

    def open(self, modo, **kw):
        assert modo == "wb"
        self.cliente.aperturas.append(kw)
        return EscritorBlob(self, **kw)

    def download_as_bytes(self):
        try:
            return self.cliente.objetos[f"gs://{self.bucket}/{self.nombre}"]
        except KeyError:
            raise NotFound("no está") from None

    def delete(self):
        if self.cliente.objetos.pop(f"gs://{self.bucket}/{self.nombre}", None) is None:
            raise NotFound("no está")


class ClienteGcs:
    """El cliente de Cloud Storage, en memoria, con el comportamiento del BlobWriter real."""

    def __init__(self):
        self.objetos: dict[str, bytes] = {}
        self.aperturas: list[dict] = []

    def bucket(self, nombre):
        cliente = self

        class _B:
            def blob(self, objeto):
                return _Blob(cliente, nombre, objeto)

        return _B()

    def en(self, bucket):
        return {k: v for k, v in self.objetos.items() if k.startswith(f"gs://{bucket}/")}


def test_r53_2_el_escritor_falso_rechaza_flush_como_el_de_cloud_storage():
    cli = ClienteGcs()
    w = cli.bucket("b").blob("x").open("wb")
    with pytest.raises(io.UnsupportedOperation, match="ignore_flush"):
        w.flush()
    cli.bucket("b").blob("y").open("wb", ignore_flush=True).flush()


def test_r53_1_el_trabajo_cierra_el_zip_contra_el_escritor_de_cloud_storage(cur, esc):
    """Con el código anterior (blob.open sin ignore_flush) este test falla al cerrar la parte."""
    e, a, b, sup, _ = _equipo(esc)
    cli = ClienteGcs()
    for c in (esc.caso(e), esc.caso(e)):
        ll = _llamada(esc, a, e, c, disp_enc=RECHAZADA)
        cli.objetos[f"gs://grabaciones-prueba/{e['codigo']}/{ll}.wav"] = _wav(1)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    assert trabajo.vaciar_cola(trabajo.LectorGcs(cli), trabajo.DestinoGcs(cli, "descargas")) == 1
    p = _pedido(cur, d["id"])
    assert p["estado"] == "lista", p["error"]
    assert all(kw.get("ignore_flush") is True for kw in cli.aperturas)
    (parte,) = p["partes"]
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(cli.objetos[f"gs://descargas/{parte['objeto']}"]))
    assert len(z.namelist()) == 3 and z.testzip() is None


class _LectorQueSeCae(trabajo.LectorGcs):
    def __init__(self, cliente, despues):
        super().__init__(cliente)
        self.n, self.despues = 0, despues

    def leer(self, uri):
        self.n += 1
        if self.n > self.despues:
            raise ConnectionError("se cortó la lectura del bucket")
        return super().leer(uri)


def test_r53_3_un_fallo_a_mitad_no_deja_partes_a_medias_y_se_reintenta(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    cli = ClienteGcs()
    for c in (esc.caso(e), esc.caso(e), esc.caso(e)):
        ll = _llamada(esc, a, e, c, disp_enc=RECHAZADA)
        cli.objetos[f"gs://grabaciones-prueba/{e['codigo']}/{ll}.wav"] = _wav(1)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    # La primera parte se cierra (límite chico) y la segunda se corta a mitad.
    trabajo.vaciar_cola(_LectorQueSeCae(cli, 2), trabajo.DestinoGcs(cli, "descargas"), limite_parte=20_000)
    p = _pedido(cur, d["id"])
    assert p["estado"] == "fallo"
    assert cli.en("descargas") == {}, "ni la parte cerrada ni la que se estaba escribiendo quedan en el bucket"
    # R53.4: el mensaje dice qué hacer, en castellano, y lleva el detalle para soporte.
    assert p["error"].startswith("No se pudo armar el archivo. Tocá «Reintentar»") and "Error" not in p["error"]
    descargas.reintentar(cur, sup, d["id"])
    trabajo.vaciar_cola(trabajo.LectorGcs(cli), trabajo.DestinoGcs(cli, "descargas"), limite_parte=20_000)
    p = _pedido(cur, d["id"])
    assert p["estado"] == "lista" and sum(x["grabaciones"] for x in p["partes"]) == 3
    assert len(cli.en("descargas")) == len(p["partes"]) >= 2
    import csv
    import zipfile
    for parte in p["partes"]:                 # todas las partes bien cerradas, cada una con su índice
        z = zipfile.ZipFile(io.BytesIO(cli.objetos[f"gs://descargas/{parte['objeto']}"]))
        assert z.testzip() is None
        filas = list(csv.DictReader(io.StringIO(z.read("indice.csv").decode("utf-8-sig"))))
        assert len(filas) == parte["grabaciones"]


def test_r53_4_sin_grabaciones_en_el_bucket_el_mensaje_lo_dice(cur, esc):
    e, a, b, sup, _ = _equipo(esc)
    _llamada(esc, a, e, esc.caso(e), disp_enc=RECHAZADA)
    d = descargas.pedir(cur, sup, e["id"], _filtro(cur, e))
    cli = ClienteGcs()
    trabajo.vaciar_cola(trabajo.LectorGcs(cli), trabajo.DestinoGcs(cli, "descargas"))
    assert _pedido(cur, d["id"])["error"] == "No se armó la descarga: ninguna grabación del pedido está en el bucket."
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE tipo = 'descarga_fallida'")["n"] >= 1


# ─────────────────────────── en la base: C36, C38, C43, C46, C49, C52 ───────────────────────────
# Lo que sigue necesita Postgres (INVOKE_TEST_DSN); sin él, pytest lo saltea como al resto.

DEFS = json.loads((Path(__file__).parent / "compartidos" / "definiciones_c34_c53.json").read_text())
# Una entrevista entera del cuestionario «avanzado»: el encuestador contestó dos marcas en P4, volvió
# atrás y dejó una sola. P6[3] y P7[3] quedaron de la vuelta vieja (el caso de la batería compartida).
CAMBIO_A_MITAD = {"DEPTO": "1", "LOC": "11", "CIUDAD": "mvd", "EDAD": 40, "NPERS": 0, "RK": ["2", "1"], "SUMA.a": 60, "SUMA.b": 40,
                  "P4": ["1"], "P5": "1", "P6[1]": "4", "P6[3]": "2", "P7[3]": "viejo", "G.1": ["1"]}


def _completa(esc, definicion, respuestas, durante=None):
    from tests.test_c24_c33 import COMPLETA, CONTESTA, _caso_en_mano, _d, _llamada

    e = esc.estudio(cuestionario=definicion, modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(esc.cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(esc.cur, a, _d(c, ll, salida="acepta"))
    estacion.guardar_respuestas(esc.cur, a, c["id"], respuestas, ll)
    if durante:
        durante(a, c, ll)
    estacion.terminar_encuesta(esc.cur, a, _d(c, ll, codigo=COMPLETA))
    return e, a, c, ll


def _vigentes(cur, caso_id):
    return {r["variable"]: r["valor"] for r in db.todos(cur, "SELECT variable, valor FROM invoke.respuesta_vigente WHERE caso_id = %s", (caso_id,))}


@pytest.mark.usefixtures("dsn_base")
def test_r52_la_completa_descarta_lo_que_quedo_fuera_del_recorrido(cur, esc):
    e, _, c, _ = _completa(esc, DEFS["avanzado"], CAMBIO_A_MITAD)
    v = _vigentes(cur, c["id"])
    # R52.2: la respuesta vieja no se borra (la tabla es de solo agregar): la vigente pasa a nula.
    assert v["P6[3]"] is None and v["P7[3]"] is None
    assert v["P6[1]"] == "4" and v["EDAD"] == 40
    ev = db.todos(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'respuesta_descartada' AND caso_id = %s ORDER BY id", (c["id"],))
    assert {x["datos"]["variable"]: x["datos"]["valor_anterior"] for x in ev} == {"P6[3]": "2", "P7[3]": "viejo"}
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.respuesta WHERE caso_id = %s AND variable = 'P6[3]'", (c["id"],))["n"] == 2
    # La exportación ya no muestra la vuelta que no se hizo.
    columnas, filas, _ = exportacion.datos(cur, e["id"])
    fila = next(f for f in filas if f["caso_id"] == c["id"])
    assert "P6[3]" in columnas and fila["P6[3]"] is None and fila["P6[1]"] == "4"
    assert "fuera_de_recorrido" not in columnas


@pytest.mark.usefixtures("dsn_base")
def test_r52_3_conservar_no_descarta_y_lo_marca_en_la_exportacion(cur, esc):
    d = copy.deepcopy(DEFS["avanzado"])
    d["fuera_de_recorrido"] = "conservar"
    e, _, c, _ = _completa(esc, d, CAMBIO_A_MITAD)
    assert _vigentes(cur, c["id"])["P6[3]"] == "2"
    assert not db.todos(cur, "SELECT 1 FROM invoke.evento WHERE tipo = 'respuesta_descartada' AND caso_id = %s", (c["id"],))
    columnas, filas, _ = exportacion.datos(cur, e["id"])
    fila = next(f for f in filas if f["caso_id"] == c["id"])
    assert fila["P6[3]"] == "2"
    assert set(fila["fuera_de_recorrido"].split()) >= {"P6[3]", "P7[3]"}


@pytest.mark.usefixtures("dsn_base")
def test_r38_r43_r49_las_columnas_de_la_exportacion(cur, esc):
    r = {**CAMBIO_A_MITAD, "NPERS": 2, "T.1.edad": 40, "T.1.sexo": "2", "T.1.trab": ["1"], "T.2.edad": 8, "T.2.sexo": "1"}
    del r["P6[3]"], r["P7[3]"]
    e, _, c, _ = _completa(esc, DEFS["avanzado"], r)
    columnas, filas, meta = exportacion.datos(cur, e["id"])
    fila = next(f for f in filas if f["caso_id"] == c["id"])
    # C38: una columna por vuelta posible, con la etiqueta de la vuelta.
    for cod in ("1", "2", "3", "4", "9"):
        assert f"P6[{cod}]" in columnas
    assert meta["P6[3]"]["texto"].endswith("— Marca C")
    # C43: ranking en posiciones, grilla múltiple en 0/1.
    assert (fila["RK_1"], fila["RK_2"]) == ("2", "1") and "RK_3" not in columnas
    assert (fila["G.1_1"], fila["G.1_2"]) == (1, 0)
    # C43 suma y C49 tabla: las filas de una expresión salen de los datos.
    assert (fila["SUMA.a"], fila["SUMA.b"]) == (60, 40)
    assert fila["T.1.edad"] == 40 and fila["T.2.sexo"] == "1" and fila["T.1.trab_1"] == 1 and fila["T.2.trab_1"] == 0
    assert "Fila 2" in meta["T.2.edad"]["texto"]
    # C42: la rama es la que el motor eligió con el caso como semilla.
    assert fila["_RAMA"] == cq.Motor(DEFS["avanzado"], {}, c["id"]).rama in ("A", "B")
    # P-C38: en SPSS los corchetes y los puntos pasan a guión bajo.
    usados: set[str] = set()
    assert [exportacion._nombre_spss(x, usados) for x in ("P6[3]", "T.3.edad", "P6[3]_1", "G.1_2")] == ["P6_3", "T_3_edad", "P6_3_1", "G_1_2"]
    sav = exportacion.exportar(cur, e["id"], "sav")[0]
    assert len(sav) > 0


@pytest.mark.usefixtures("dsn_base")
def test_r36_confirmar_un_aviso_deja_el_hecho_y_sale_en_la_exportacion(cur, esc):
    from openpyxl import load_workbook

    from tests.test_c24_c33 import _400

    respuestas = {**CAMBIO_A_MITAD, "EDAD": 95}

    def confirmar(a, c, ll):            # en la entrevista, antes de cerrar
        datos = {"pantalla": "S4", "indice": 0, "respuestas": respuestas, "llamada_id": ll}
        estacion.confirmar_aviso(cur, a, c["id"], datos)
        ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'aviso_confirmado' AND caso_id = %s", (c["id"],))
        assert ev["datos"]["pantalla"] == "S4" and ev["datos"]["error"] == "Edad muy alta: confirmala"
        # R36.3: solo lo que la condición lee, no la entrevista entera.
        assert ev["datos"]["respuestas"] == {"EDAD": 95}
        # Una validación que bloquea no se confirma; una pantalla que no existe, tampoco.
        _400(lambda: estacion.confirmar_aviso(cur, a, c["id"], {**datos, "indice": 1}))
        _400(lambda: estacion.confirmar_aviso(cur, a, c["id"], {**datos, "pantalla": "S99"}))

    e, a, c, ll = _completa(esc, DEFS["avanzado"], respuestas, confirmar)
    columnas, filas, _ = exportacion.datos(cur, e["id"], con_avisos=True)
    assert "avisos_confirmados" in columnas
    assert next(f for f in filas if f["caso_id"] == c["id"])["avisos_confirmados"] == 1
    assert "avisos_confirmados" not in exportacion.datos(cur, e["id"])[0]
    libro = load_workbook(io.BytesIO(exportacion.exportar(cur, e["id"], "xlsx", con_avisos=True)[0]))
    hoja = list(libro["avisos"].values)
    assert hoja[0][:5] == ("caso_id", "fecha", "encuestador", "pantalla", "aviso") and hoja[1][3] == "S4"


@pytest.mark.usefixtures("dsn_base")
def test_r46_dos_editores_no_se_pisan(cur, esc):
    e = esc.estudio()
    adm = esc.usuario("Admin", ("administrador",))
    otro = esc.usuario("Beto", ("administrador",))
    d = copy.deepcopy(DEFS["avanzado"])
    b = cuestionarios.guardar(cur, e["id"], d, adm.uid)
    assert b["revision"] == 1
    # Los dos abrieron la revisión 1. Beto guarda primero.
    d2 = copy.deepcopy(d)
    d2["nombre"] = "de Beto"
    assert cuestionarios.guardar(cur, e["id"], d2, otro.uid, revision=1)["revision"] == 2
    with pytest.raises(ErrorHttp) as x:
        cuestionarios.guardar(cur, e["id"], d, adm.uid, revision=1)
    assert x.value.estado == 409 and "Beto" in x.value.mensaje
    assert x.value.detalle["conflicto"]["revision"] == 2 and x.value.detalle["conflicto"]["guardado_por"] == otro.nombre
    assert cuestionarios.obtener(cur, b["id"])["definicion"]["nombre"] == "de Beto"
    # Con la revisión al día, sí.
    assert cuestionarios.guardar(cur, e["id"], d, adm.uid, revision=2)["revision"] == 3


@pytest.mark.usefixtures("dsn_base")
@pytest.mark.parametrize("var,acepta", [("RK", False), ("SUMA.a", False), ("T.1.edad", False), ("G.1", False),
                                        ("P6[3]", True), ("EDAD", True)])
def test_r43_r49_una_cuota_no_usa_ranking_suma_tabla_ni_grilla_multiple(cur, esc, var, acepta):
    import psycopg

    e = esc.estudio(cuestionario=DEFS["avanzado"])
    cond = {"op": "==", "args": [{"var": var}, "1"]}
    if acepta:
        assert cuotas.crear(cur, e["id"], {"nombre": "q", "objetivo": 1, "condicion": cond})
        return
    with pytest.raises((psycopg.errors.RaiseException, psycopg.errors.CheckViolation, ErrorHttp)):
        with cur.connection.transaction():
            cuotas.crear(cur, e["id"], {"nombre": "q", "objetivo": 1, "condicion": cond})
