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
    assert fila["T.1.edad"] == 40 and fila["T.2.sexo"] == "1" and fila["T.1.trab_1"] == 1 and fila["T.1.trab_2"] == 0
    # DI-221: T.2.trab no tiene valor (el puesto guarda null en una celda múltiple de tabla sin marcar): vacía, no «No».
    assert fila["T.2.trab_1"] is None and fila["T.2.trab_2"] is None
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


# ─────────────────────────── C41: la librería ───────────────────────────

@pytest.mark.usefixtures("dsn_base")
def test_r41_la_libreria_lista_busca_sin_tildes_y_desactiva(cur, esc):
    from invoke.servicios import libreria

    adm = esc.usuario("Admin", ("administrador",))
    fabrica = libreria.listar(cur)
    assert fabrica and all(x["autor"] == "sistema" for x in fabrica[:9])  # R41.5: las piezas de fábrica, primero
    q = {"id": "NSE", "tipo": "simple", "texto": "¿Nivel socioeconómico?", "opciones": [{"codigo": "1", "texto": "Alto"}]}
    x = libreria.guardar(cur, {"nombre": "Nivel socioeconómico", "tipo": "pregunta", "definicion": q,
                               "etiquetas": ["demografía"]}, adm.uid)
    assert [e["id"] for e in libreria.listar(cur, buscar="SOCIOECONOMICO")] == [x["id"]]
    assert [e["id"] for e in libreria.listar(cur, etiqueta="demografía")] == [x["id"]]
    assert all(e["tipo"] == "pregunta" for e in libreria.listar(cur, tipo="pregunta"))
    with pytest.raises(ErrorHttp) as err:
        libreria.guardar(cur, {"nombre": "x", "tipo": "encuesta", "definicion": q}, adm.uid)
    assert err.value.estado == 400
    libreria.editar(cur, x["id"], {"activo": False})
    assert libreria.listar(cur, buscar="socioeconómico") == []


# ─────────────────────────── C45: comentarios ───────────────────────────

@pytest.mark.usefixtures("dsn_base")
def test_r45_2_comentarios_en_el_borrador_y_solo_lectura_en_la_publicada(cur, esc):
    from invoke.servicios import libreria

    e = esc.estudio()
    adm = esc.usuario("Admin", ("administrador",))
    publicada = cuestionarios.vigente(cur, e["id"])
    with pytest.raises(ErrorHttp) as err:
        libreria.comentar(cur, publicada["id"], {"elemento": "P1", "texto": "hola"}, adm.uid)
    assert err.value.estado == 409
    b = cuestionarios.guardar(cur, e["id"], copy.deepcopy(DEFS["azar"]), adm.uid)
    k = libreria.comentar(cur, b["id"], {"elemento": "P4", "texto": "¿Falta «No sabe»?"}, adm.uid)
    assert [c["elemento"] for c in libreria.comentarios(cur, b["id"])] == ["P4"]
    assert libreria.comentarios(cur, publicada["id"]) == []  # la versión anterior no ve los del borrador nuevo
    r = libreria.resolver(cur, k["id"], adm.uid)
    assert r["resuelto"] and r["resuelto_por"] == adm.uid
    cuestionarios.publicar(cur, b["id"])
    assert libreria.comentarios(cur, b["id"])[0]["resuelto"]  # siguen visibles en la versión publicada


# ─────────────────────────── C39: el documento ───────────────────────────

@pytest.mark.usefixtures("dsn_base")
def test_r39_el_documento_lleva_las_preguntas_en_orden_y_las_condiciones_leidas(cur, esc):
    from docx import Document

    from invoke.dominio import lectura
    from invoke.servicios import documento, propiedades

    e = esc.estudio()
    adm = esc.usuario("Admin", ("administrador",))
    d = copy.deepcopy(DEFS["avanzado"])
    b = cuestionarios.guardar(cur, e["id"], d, adm.uid)
    html, tipo, nombre = documento.documento(cur, b["id"], "html")
    texto = html.decode()
    assert tipo.startswith("text/html") and "BORRADOR" in texto and nombre.endswith(".html")
    # R39.1: cada pregunta, en el orden del cuestionario
    ids = [q["id"] for bl in d["bloques"] for p in bl["pantallas"] for q in p["preguntas"]]
    posiciones = [texto.index(f">{i} ") if f">{i} " in texto else texto.index(i) for i in ids]
    assert posiciones == sorted(posiciones)
    # R39.2: las condiciones se leen con las mismas palabras que el armador (batería lectura.json)
    ops = lectura.operandos(d, [p for p in propiedades.listar(cur, solo_activas=False) if p.get("activa", True)])
    for bl in d["bloques"]:
        for p in bl["pantallas"]:
            if p.get("mostrar_si") is not None:
                frase = formato_escapado(lectura.leer(p["mostrar_si"], ops))
                assert f"Mostrar solo si {frase}." in texto
    docx_, tipo, nombre = documento.documento(cur, b["id"], "docx")
    assert nombre.endswith(".docx")
    w = Document(io.BytesIO(docx_))
    cuerpo = "\n".join(p.text for p in w.paragraphs)
    assert "BORRADOR" in "\n".join(p.text for s in w.sections for p in s.footer.paragraphs) + cuerpo
    with pytest.raises(ErrorHttp):
        documento.documento(cur, b["id"], "pdf")
    publicada = cuestionarios.vigente(cur, esc.estudio(cuestionario=d)["id"])
    assert "BORRADOR" not in documento.documento(cur, publicada["id"], "html")[0].decode()


def formato_escapado(s):
    from invoke.dominio import formato

    return formato.escapar(s)


# ─────────────────────────── C40: la exportación simulada ───────────────────────────

@pytest.mark.usefixtures("dsn_base")
def test_r40_3_la_simulacion_exporta_sin_escribir_y_es_reproducible(cur, esc):
    from invoke.servicios import simulacion

    e = esc.estudio(cuestionario=DEFS["avanzado"])
    c = cuestionarios.vigente(cur, e["id"])
    antes = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento")["n"]
    a, tipo, nombre = simulacion.exportar(cur, c["id"], {"n": 30, "semilla": 4, "formato": "csv"})
    b, _, _ = simulacion.exportar(cur, c["id"], {"n": 30, "semilla": 4, "formato": "csv"})
    assert a == b and nombre == f"{e['codigo']}-v1-SIMULADO-30x4.csv"
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento")["n"] == antes
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.respuesta")["n"] == 0
    cabecera = a.decode("utf-8-sig").splitlines()[0].split(",")
    assert cabecera[:len(exportacion.COLUMNAS_FIJAS)] == exportacion.COLUMNAS_FIJAS and cabecera[-1] == "simulado"
    assert set(exportacion._variables(DEFS["avanzado"])[0]) <= set(cabecera)
    assert simulacion.exportar(cur, c["id"], {"n": 30, "semilla": 5, "formato": "csv"})[0] != a
    xlsx = simulacion.exportar(cur, c["id"], {"n": 10, "semilla": 4, "formato": "xlsx"})
    assert xlsx[2].endswith("SIMULADO-10x4.xlsx")
    for malo in ({"n": 5}, {"n": 6000}, {"n": "x"}, {"formato": "pdf"}):
        with pytest.raises(ErrorHttp):
            simulacion.exportar(cur, c["id"], malo)


# ─────────────────────────── C47: armar desde un Word ───────────────────────────

class _Flujo:
    def __init__(self, mensaje):
        self.mensaje = mensaje

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def get_final_message(self):
        return self.mensaje


class ClienteClaude:
    """Lo mínimo del SDK de Anthropic que usa desde_word: beta.messages.stream(...).get_final_message()."""

    def __init__(self, *respuestas):
        self.respuestas, self.pedidos = list(respuestas), []
        self.beta = self
        self.messages = self

    def stream(self, **kw):
        self.pedidos.append(copy.deepcopy({k: v for k, v in kw.items() if k != "messages"}) | {"messages": list(kw["messages"])})
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return _Flujo(r)


def _mensaje(datos, entrada=1000, salida=2000, stop="end_turn"):
    from types import SimpleNamespace as N

    return N(stop_reason=stop, model="modelo-de-prueba",
             content=[N(type="thinking", thinking=""), N(type="text", text=json.dumps(datos, ensure_ascii=False))],
             usage=N(input_tokens=entrada, output_tokens=salida, cache_creation_input_tokens=0, cache_read_input_tokens=0))


def _word(*parrafos):
    import base64

    from docx import Document

    d = Document()
    d.add_heading("Encuesta de prueba", 1)
    for p in parrafos:
        d.add_paragraph(p)
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "1", "Sí", "2", "No"
    b = io.BytesIO()
    d.save(b)
    return base64.b64encode(b.getvalue()).decode()


@pytest.mark.usefixtures("dsn_base")
def test_r47_el_word_entra_como_borrador_y_deja_el_hecho(cur, esc, monkeypatch):
    from invoke.servicios import desde_word

    monkeypatch.setenv("INVOKE_CLAUDE_MODELO", "modelo-de-prueba")
    e = esc.estudio()
    adm = esc.usuario("Admin", ("administrador",))
    malo = copy.deepcopy(DEFS["avanzado"])
    malo["bloques"][0]["pantallas"][0]["preguntas"][0]["tipo"] = "inventado"
    nota = [{"donde": "P9", "texto": "si no contestó P3 saltar", "motivo": "no hay P3"}]
    cliente = ClienteClaude(_mensaje({"definicion": malo, "no_interpretado": []}),
                            _mensaje({"definicion": DEFS["avanzado"], "no_interpretado": nota}, 500, 700))
    r = desde_word.importar(cur, e["id"], {"nombre": "cuestionario.docx", "contenido": _word("P1. ¿Usted vive en Montevideo?")},
                            adm.uid, cliente=cliente)
    # R47.2: si no valida, se le devuelven los errores una vez; el segundo sirve y queda como borrador
    assert r["intentos"] == 2 and r["errores"] == [] and r["no_interpretado"] == nota
    c = cuestionarios.obtener(cur, r["cuestionario"]["id"])
    assert c["publicado_en"] is None and c["version"] == 2 and c["definicion"] == DEFS["avanzado"]
    primero, segundo = cliente.pedidos
    assert "¿Usted vive en Montevideo?" in primero["messages"][0]["content"] and "| 1 | Sí |" in primero["messages"][0]["content"]
    assert primero["model"] == "modelo-de-prueba" and primero["thinking"] == {"type": "adaptive"}
    assert primero["output_config"]["format"]["type"] == "json_schema"
    assert "definicion" in primero["output_config"]["format"]["schema"]["properties"]
    assert segundo["messages"][1]["role"] == "assistant" and "inventado" in segundo["messages"][2]["content"]
    # R47.3: el hecho, con el tamaño y los tokens de los dos intentos
    h = db.uno(cur, "SELECT autor, datos FROM invoke.evento WHERE tipo = 'cuestionario_importado' AND estudio_id = %s", (e["id"],))
    assert h["autor"] == adm.uid and h["datos"]["tokens_entrada"] == 1500 and h["datos"]["tokens_salida"] == 2700
    assert h["datos"]["bytes"] > 0 and h["datos"]["cuestionario_id"] == c["id"] and h["datos"]["no_interpretado"] == 1
    # Ya hay borrador: sin `reemplazar`, no se pisa
    with pytest.raises(ErrorHttp) as err:
        desde_word.importar(cur, e["id"], {"nombre": "otro.docx", "contenido": _word("x")}, adm.uid, cliente=ClienteClaude())
    assert err.value.estado == 409


@pytest.mark.usefixtures("dsn_base")
def test_r47_sin_resultado_valido_no_guarda_pero_deja_el_costo(cur, esc, monkeypatch):
    import anthropic
    import httpx2

    from invoke.servicios import desde_word

    monkeypatch.setenv("INVOKE_CLAUDE_MODELO", "modelo-de-prueba")
    e = esc.estudio()
    adm = esc.usuario("Admin", ("administrador",))
    malo = {"formato": 1, "id": "x", "nombre": "x", "bloques": []}
    rechazo = anthropic.BadRequestError("output_config.format.schema: not supported",
                                        response=httpx2.Response(400, request=httpx2.Request("POST", "https://api.invalid")), body=None)
    # La API rechaza el esquema adaptado: se vuelve a pedir con el cuestionario como texto (R47.1)
    cliente = ClienteClaude(rechazo, _mensaje({"definicion_json": json.dumps(malo), "no_interpretado": []}),
                            _mensaje({"definicion_json": json.dumps(malo), "no_interpretado": []}))
    r = desde_word.importar(cur, e["id"], {"nombre": "q.docx", "contenido": _word("hola")}, adm.uid, cliente=cliente)
    assert r["cuestionario"] is None and r["errores"] and r["intentos"] == 2
    assert "definicion_json" in cliente.pedidos[1]["output_config"]["format"]["schema"]["properties"]
    assert cuestionarios.vigente(cur, e["id"])["version"] == 1
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.cuestionario WHERE estudio_id = %s", (e["id"],))["n"] == 1
    h = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'cuestionario_importado' AND estudio_id = %s", (e["id"],))
    assert h["datos"]["cuestionario_id"] is None and h["datos"]["tokens_salida"] == 4000
    # Truncado por largo: no se reintenta
    corto = ClienteClaude(_mensaje({}, stop="max_tokens"))
    r = desde_word.importar(cur, e["id"], {"nombre": "q.docx", "contenido": _word("hola")}, adm.uid, cliente=corto)
    assert r["intentos"] == 1 and "largo" in r["errores"][0]


@pytest.mark.usefixtures("dsn_base")
def test_r47_apagado_sin_modelo_y_valida_el_archivo(cur, esc, monkeypatch):
    from invoke.servicios import desde_word

    e = esc.estudio()
    adm = esc.usuario("Admin", ("administrador",))
    monkeypatch.delenv("INVOKE_CLAUDE_MODELO", raising=False)
    with pytest.raises(ErrorHttp) as err:
        desde_word.importar(cur, e["id"], {"nombre": "q.docx", "contenido": _word("x")}, adm.uid, cliente=ClienteClaude())
    assert err.value.estado == 503
    monkeypatch.setenv("INVOKE_CLAUDE_MODELO", "modelo-de-prueba")
    for datos, estado in (({"nombre": "q.doc", "contenido": _word("x")}, 422), ({"nombre": "q.docx", "contenido": "%%%"}, 400),
                          ({"nombre": "q.docx", "contenido": "aG9sYQ=="}, 422)):
        with pytest.raises(ErrorHttp) as err:
            desde_word.importar(cur, e["id"], datos, adm.uid, cliente=ClienteClaude())
        assert err.value.estado == estado


def test_r47_1_el_esquema_de_salida_acepta_los_cuestionarios_validos():
    import jsonschema

    from invoke.servicios import desde_word

    s = desde_word.esquema_de_salida()
    for d in DEFS.values():
        assert cq.validar_definicion(d) == []
        jsonschema.validate({"definicion": d, "no_interpretado": []}, s)
    texto = json.dumps(s)
    for fuera in ('"if":', '"not":', '"oneOf":', '"minimum":', '"pattern":'):
        assert fuera not in texto


def test_revisar_cuestionarios_antes_de_desplegar(cur, esc):
    """La guía de despliegue (parte B) pasa cada cuestionario de la base por la validación nueva."""
    import importlib.util

    ruta = Path(__file__).resolve().parent.parent / "scripts" / "revisar_cuestionarios.py"
    spec = importlib.util.spec_from_file_location("revisar_cuestionarios", ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    e = esc.estudio(codigo="REVISAR-OK")
    n, problemas = mod.revisar(cur)
    assert n >= 1 and not [p for p in problemas if p.startswith("REVISAR-")]
    # Un borrador que la validación nueva rechaza (escrito a mano, sin pasar por guardar).
    cur.execute("INSERT INTO invoke.cuestionario (estudio_id, version, definicion) VALUES (%s, 2, %s)",
                (e["id"], db.Jsonb({"id": "x", "bloques": "no es una lista"})))
    _, problemas = mod.revisar(cur)
    (p,) = [p for p in problemas if p.startswith("REVISAR-")]
    assert p.startswith("REVISAR-OK v2 (borrador): ")


@pytest.mark.usefixtures("dsn_base")
def test_r47_la_api_no_tiene_la_base_tomada_y_no_pisa_un_borrador_nuevo(cur, esc, monkeypatch):
    """La llamada a la API va entre dos transacciones cortas. Si en el medio alguien abre un borrador,
    el Word no lo pisa: el hecho queda igual, sin cuestionario, porque los tokens ya se gastaron."""
    import contextlib

    from invoke.servicios import desde_word

    monkeypatch.setenv("INVOKE_CLAUDE_MODELO", "modelo-de-prueba")
    e = esc.estudio()
    adm = esc.usuario("Admin", ("administrador",))
    otro = esc.usuario("Investigadora", ("investigador",))
    abiertas = []

    @contextlib.contextmanager
    def transaccion():
        abiertas.append(True)
        yield cur
        abiertas.pop()

    class ClienteQueMira(ClienteClaude):
        def stream(self, **kw):
            assert not abiertas, "la llamada a la API no puede ir dentro de una transacción"
            cuestionarios.guardar(cur, e["id"], DEFS["azar"], otro.uid)   # alguien guarda mientras tanto
            return super().stream(**kw)

    cliente = ClienteQueMira(_mensaje({"definicion": DEFS["avanzado"], "no_interpretado": []}))
    r = desde_word.importar_en_tres_pasos(transaccion, e["id"], {"nombre": "q.docx", "contenido": _word("hola")},
                                          adm.uid, cliente=cliente)
    assert r["cuestionario"] is None and "ya tiene un borrador" in r["errores"][0]
    assert db.uno(cur, "SELECT creado_por FROM invoke.cuestionario WHERE estudio_id = %s ORDER BY version DESC LIMIT 1",
                  (e["id"],))["creado_por"] == otro.uid
    h = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'cuestionario_importado' AND estudio_id = %s", (e["id"],))
    assert h["datos"]["cuestionario_id"] is None and h["datos"]["tokens_salida"] == 2000
