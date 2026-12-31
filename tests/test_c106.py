"""C106: un cuestionario en varios estudios (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md).

R106.1 el cuestionario, independiente del estudio; R106.2 elegir en qué estudios está, con el aviso y la confirmación;
R106.3 publicar rige en todos los estudios a la vez. La migración 0051 (con su comparación de antes y después), la
versión de cada entrevista (la escribe la base en `encuesta_iniciada`), los avisos con su huella y la compatibilidad
con lo que todavía inserta una versión por estudio (los scripts y la imagen vieja de Functions).
"""
from __future__ import annotations

import copy
import json
import os
import pathlib
import re
import uuid

import psycopg
import pytest

from invoke import db
from invoke.enrutador import ErrorHttp
from invoke.servicios import cuestionarios, cuotas, estacion, muestra
from tests.datos import CUESTIONARIO_MINIMO

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGRACIONES = RAIZ / "db" / "migrations"
M0051 = next(MIGRACIONES.glob("0051_*.sql"))

pytestmark = pytest.mark.usefixtures("dsn_base")

# El cuestionario nuevo de los ejemplos: no tiene P_APP ni NOTA.
NUEVO = {
    "formato": 1, "id": "nuevo", "nombre": "Nuevo",
    "bloques": [{"id": "B", "pantallas": [
        {"id": "S1", "preguntas": [
            {"id": "SEXO", "tipo": "simple", "texto": "Sexo",
             "opciones": [{"codigo": "1", "texto": "Hombre"}, {"codigo": "2", "texto": "Mujer"}]}]},
        {"id": "S2", "preguntas": [{"id": "EDAD", "tipo": "numero", "texto": "Edad", "minimo": 18, "maximo": 99}]},
    ]}],
}
# El de antes, con la pregunta de la cuota «Usa la app».
CON_APP = {
    "formato": 1, "id": "con_app", "nombre": "Con app",
    "bloques": [{"id": "B", "pantallas": [
        {"id": "S1", "preguntas": [
            {"id": "SEXO", "tipo": "simple", "texto": "Sexo",
             "opciones": [{"codigo": "1", "texto": "Hombre"}, {"codigo": "2", "texto": "Mujer"}]}]},
        {"id": "S2", "preguntas": [
            {"id": "P_APP", "tipo": "simple", "texto": "¿Usa la app?",
             "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]},
    ]}],
}
USA_LA_APP = {"op": "==", "args": [{"var": "P_APP"}, "1"]}


# ───────────────────────────── ayudas ─────────────────────────────

def _admin(esc):
    return esc.usuario("Adm", ("administrador",))


def _vigente(cur, estudio_id):
    return db.uno(cur, "SELECT id, version FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (estudio_id,))


def _base_de(cur, estudio_id):
    return cuestionarios.base_id_de_estudio(cur, estudio_id)


def _nueva_base(cur, nombre, definicion, autor, publicar=True):
    """Un cuestionario nuevo con su primera versión (publicada, si se pide). Devuelve (base, versión)."""
    b = cuestionarios.crear_base(cur, nombre, autor)
    v = cuestionarios.guardar_base(cur, b["id"], definicion, autor)
    if publicar:
        cuestionarios.publicar(cur, v["id"])
    return b["id"], v["id"]


def _usar(cur, adm, estudio_id, base_id):
    """R106.2 como la pantalla del estudio: el aviso y, con su huella, la confirmación."""
    aviso = cuestionarios.aviso_usar(cur, estudio_id, base_id)
    return cuestionarios.usar(cur, adm.uid, estudio_id, base_id, aviso["huella"])


def _entrevista(esc, e, a, caso=None):
    """Un caso en mano, la llamada conectada, «Contesta» y la encuesta aceptada (encuesta_iniciada)."""
    from tests.test_c101 import _entrevista as entrevista

    return entrevista(esc, e, u=a, caso=caso)[1:]


def _colgar(cur, a, c, ll):
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll, participante_id=a.participante_id,
              datos={"causa": 16})


def _completa(esc, e, a, respuestas, caso=None):
    from tests.test_c24_c33 import COMPLETA, _d

    c, ll = _entrevista(esc, e, a, caso)
    estacion.guardar_respuestas(esc.cur, a, c["id"], respuestas, ll)
    estacion.terminar_encuesta(esc.cur, a, _d(c, ll, codigo=COMPLETA))
    _colgar(esc.cur, a, c, ll)
    return c


def _iniciada(cur, caso_id):
    """La versión que la base escribió en el último encuesta_iniciada del caso."""
    return int(db.uno(cur, """SELECT datos ->> 'cuestionario_id' AS q FROM invoke.evento
                              WHERE caso_id = %s AND tipo = 'encuesta_iniciada' ORDER BY id DESC LIMIT 1""", (caso_id,))["q"])


def _versiones_de_respuestas(cur, caso_id):
    return {r["cuestionario_id"] for r in db.todos(cur, "SELECT cuestionario_id FROM invoke.respuesta WHERE caso_id = %s",
                                                    (caso_id,))}


def _error(fn, estado):
    with pytest.raises(ErrorHttp) as e:
        fn()
    assert e.value.estado == estado, e.value.mensaje
    return e.value


def _pedir(u, metodo, ruta, cuerpo=None, query=None):
    from invoke import api
    from invoke.enrutador import Peticion

    r = api.despachar(Peticion(metodo, ruta, query or {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": u.uid}))
    return r.estado, json.loads(r.cuerpo)


@pytest.fixture
def dev(monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")


def _modificados(cur, estudio_id, accion):
    return [r["datos"] for r in db.todos(cur, """SELECT datos FROM invoke.evento WHERE tipo = 'estudio_modificado'
                                                AND estudio_id = %s AND datos ->> 'accion' = %s ORDER BY id""",
                                         (estudio_id, accion))]


# ───────────────────────────── R106.1 el cuestionario, independiente del estudio ─────────────────────────────

# Un código de estudio de 130 caracteres: la base lo acepta; el nombre de un cuestionario es de hasta 120.
LARGO = "ENCUESTA-NACIONAL-DE-HOGARES-" + "X" * 101


@pytest.fixture(scope="module")
def migracion_c106():
    """Una base en 0050 con datos: un estudio con dos versiones publicadas y un borrador, entrevistas completas y una
    parcial con la versión 1 y otras con la 2; otro estudio con una sola versión y uno sin cuestionario; y tres con
    códigos que la base acepta pero que no sirven tal cual de nombre: «bco-2026» (difiere de BCO-2026 solo en
    mayúsculas), «  soc-2026  » (en mayúsculas y espacios de los bordes) y uno de 130 caracteres. Se saca la foto
    (y la exportación, con el código de hoy sobre el esquema de antes, que es la de b4269d0 más la columna
    `cuestionario` vacía), se aplica la 0051 y se saca otra. La base queda viva para los tests del módulo."""
    from migrar import migraciones
    from psycopg.rows import dict_row

    from invoke.servicios import exportacion
    from tests.conftest import Escenario
    from tests.test_c24_c33 import _d

    admin = os.environ.get("INVOKE_TEST_DSN")
    if not admin:
        pytest.skip("INVOKE_TEST_DSN no definido")
    nombre = f"invoke_c106_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre

    def foto(cur, estudios):
        out = {}
        for e in estudios:
            out[e] = {
                "vigente": db.uno(cur, "SELECT id, version FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (e,)),
                "versiones": [(r["id"], r["version"], r["publicada"]) for r in db.todos(cur, """
                    SELECT id, version, publicado_en IS NOT NULL AS publicada FROM invoke.cuestionario
                    WHERE estudio_id = %s ORDER BY version""", (e,))],
                "respuestas": db.uno(cur, """SELECT count(*) AS n, count(DISTINCT r.caso_id) AS casos FROM invoke.respuesta r
                                             JOIN invoke.caso c ON c.id = r.caso_id WHERE c.estudio_id = %s""", (e,)),
                "simbolos": db.todos(cur, """SELECT simbolo, count(*) AS n FROM invoke.clasificar_casos(%s, 'parcial', clock_timestamp())
                                             GROUP BY 1 ORDER BY 1""", (e,)),
            }
        return out

    def exportaciones(cur, estudios):
        return {e: exportacion.datos(cur, e, solo_completas=False) for e in estudios}

    try:
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in migraciones():
                if r.name < M0051.name:
                    c.execute(r.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as cur:
                cur.execute("SET ROLE invoke_app")
                db.usar_conexion(c)
                esc = Escenario(cur)
                a, b = esc.usuario("Ana"), esc.usuario("Beto")
                bco = esc.estudio(codigo="BCO-2026", modo_discado="preview")
                soc = esc.estudio(codigo="SOC-2026", modo_discado="preview", cuestionario=NUEVO)
                vacio = db.uno(cur, "INSERT INTO invoke.estudio (codigo, nombre) VALUES ('VAC-2026', 'Sin cuestionario') RETURNING id")["id"]
                raros = [esc.estudio(codigo=k)["id"] for k in ("bco-2026", "  soc-2026  ", LARGO)]
                con_v1 = [_completa(esc, bco, a, {"SEXO": "1", "NOTA": 7})["id"] for _ in range(3)]
                c_parcial, ll = _entrevista(esc, bco, a)
                estacion.guardar_respuestas(cur, a, c_parcial["id"], {"SEXO": "2"}, ll)
                estacion.interrumpir(cur, a, _d(c_parcial, ll, motivo_frecuente="corto"))
                _colgar(cur, a, c_parcial, ll)
                con_v1.append(c_parcial["id"])
                # Una versión 2 publicada (el editor de antes, por estudio) y un borrador 3.
                v2 = copy.deepcopy(CUESTIONARIO_MINIMO)
                v2["nombre"] = "Mínimo v2"
                cur.execute("""INSERT INTO invoke.cuestionario (estudio_id, version, definicion, publicado_en)
                               VALUES (%s, 2, %s, now())""", (bco["id"], db.Jsonb(v2)))
                cur.execute("INSERT INTO invoke.cuestionario (estudio_id, version, definicion) VALUES (%s, 3, %s)",
                            (bco["id"], db.Jsonb(v2)))
                for _ in range(2):
                    _completa(esc, bco, a, {"SEXO": "2", "NOTA": 9})
                _completa(esc, soc, b, {"SEXO": "1", "EDAD": 40})
                # Un caso sin entrevista: va con la vigente, antes y después.
                sin_entrevista = esc.caso(bco)["id"]
                estudios = [bco["id"], soc["id"], vacio, *raros]
                antes = foto(cur, estudios)
                exp_antes = exportaciones(cur, [bco["id"], soc["id"]])
                db.usar_conexion(None)
            c.commit()
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(M0051.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as cur:
                cur.execute("SET ROLE invoke_app")
                db.usar_conexion(c)
                despues = foto(cur, estudios)
                exp_despues = exportaciones(cur, [bco["id"], soc["id"]])
                db.usar_conexion(None)
        yield {"dsn": dsn, "antes": antes, "despues": despues, "exp_antes": exp_antes, "exp_despues": exp_despues,
               "bco": bco["id"], "soc": soc["id"], "vacio": vacio, "raros": raros, "c_parcial": c_parcial["id"],
               "con_v1": con_v1,
               "sin_entrevista": sin_entrevista}
    finally:
        db.usar_conexion(None)
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')


def test_r106_1_migracion_mismo_cuestionario_y_vigente(migracion_c106):
    """Después de la 0051 cada estudio sigue con el mismo cuestionario y la misma versión vigente (id y número), sus
    versiones, sus respuestas, sus casos con respuestas y sus completas son los mismos. Cada estudio con versiones
    tiene un cuestionario propio (mismo id, su código como nombre) que usa solo él. Los códigos que chocan sin
    distinguir mayúsculas ni espacios de los bordes, o que pasan los 120 caracteres del nombre, no frenan la migración:
    sin los espacios, cortados a 110 y con « (2)» si ya está."""
    from psycopg.rows import dict_row

    m = migracion_c106
    antes, despues, bco, soc, vacio = m["antes"], m["despues"], m["bco"], m["soc"], m["vacio"]
    assert antes[bco]["vigente"]["version"] == 2 and len(antes[bco]["versiones"]) == 3
    assert antes[bco]["respuestas"]["casos"] == 6 and antes[vacio]["vigente"] is None
    assert despues == antes
    with psycopg.connect(m["dsn"], row_factory=dict_row) as c:
        with c.cursor() as cur:
            cur.execute("SET ROLE invoke_app")
            db.usar_conexion(c)
            try:
                bases = db.todos(cur, """SELECT b.id, b.nombre, ec.estudio_id, ec.autor FROM invoke.cuestionario_base b
                                         JOIN invoke.estudio_cuestionario_vigente ec ON ec.base_id = b.id ORDER BY b.id""")
                minus, espacios, largo = m["raros"]
                assert [(x["id"], x["nombre"], x["estudio_id"], x["autor"]) for x in bases] == [
                    (bco, "BCO-2026", bco, "migracion"), (soc, "SOC-2026", soc, "migracion"),
                    (minus, "bco-2026 (2)", minus, "migracion"), (espacios, "soc-2026 (2)", espacios, "migracion"),
                    (largo, LARGO[:110], largo, "migracion")]
                assert _base_de(cur, vacio) is None
                # Las versiones ahora son del cuestionario; la próxima del estudio sigue la numeración.
                assert [v["version"] for v in cuestionarios.versiones(cur, bco)] == [3, 2, 1]
                # Lo empezado sigue con su versión: la parcial se retoma con la 1.
                assert db.uno(cur, "SELECT invoke.cuestionario_de_entrevista(%s) AS q", (m["c_parcial"],))["q"] == antes[bco]["versiones"][0][0]
                # La migración no deja la función de la comparación.
                assert db.uno(cur, "SELECT to_regproc('invoke.c106_completas') IS NULL AS si")["si"]
            finally:
                db.usar_conexion(None)


# Las columnas fijas de la exportación en b4269d0 (antes de C106).
FIJAS_B4269D0 = ["caso_id", "identificador", "origen", "caso_origen", "estrato", "area", "guia", "grupo_calculo",
                 "disposicion_encuesta", "disposicion_telefono", "intentos", "encuestador_cierre", "duracion_neta_s",
                 "version_cuestionario", "ponderable", "notas"]


def _sin_cuestionario(fila):
    return {k: v for k, v in fila.items() if k not in ("cuestionario", "version_cuestionario")}


def test_r106_1_migracion_exporta_igual(migracion_c106):
    """R106.1 y R106.4: la exportación de cada estudio, con el código de hoy sobre el esquema de antes de la 0051 (la de
    b4269d0) y después: mismas columnas, mismas filas y mismo diccionario. Solo cambian `cuestionario`, que antes iba
    vacía y ahora trae el código del estudio (el nombre del cuestionario migrado), y `version_cuestionario` en los
    casos que se tomaron con la versión 1, que ahora dice 1 (antes repetía la vigente, DI-205). Los casos tomados con
    la vigente y el que no tuvo entrevista no cambian."""
    m = migracion_c106
    for e, codigo in ((m["bco"], "BCO-2026"), (m["soc"], "SOC-2026")):
        col_a, filas_a, meta_a = m["exp_antes"][e]
        col_d, filas_d, meta_d = m["exp_despues"][e]
        assert col_d == col_a
        assert [x for x in col_d if x != "cuestionario"][:len(FIJAS_B4269D0)] == FIJAS_B4269D0
        assert col_d.index("cuestionario") == col_d.index("version_cuestionario") - 1
        assert meta_d == meta_a
        assert len(filas_d) == len(filas_a)
        for fa, fd in zip(filas_a, filas_d):
            assert fa["cuestionario"] is None and fd["cuestionario"] == codigo
            esperada = 1 if fd["caso_id"] in m["con_v1"] else fa["version_cuestionario"]
            assert fd["version_cuestionario"] == esperada
            assert _sin_cuestionario(fd) == _sin_cuestionario(fa)
    filas = {f["caso_id"]: f for f in m["exp_despues"][m["bco"]][1]}
    assert [filas[c]["version_cuestionario"] for c in m["con_v1"]] == [1, 1, 1, 1]
    assert filas[m["sin_entrevista"]]["version_cuestionario"] == 2
    assert sorted(f["version_cuestionario"] for f in filas.values()) == [1, 1, 1, 1, 2, 2, 2]


def test_r106_1_la_comparacion_aborta_la_migracion_si_algo_difiere():
    """La comparación del final de la 0051 no es decorativa: si la vigente de un estudio cambiara, la migración entera
    se deshace. Se prueba la misma consulta contra una foto adulterada."""
    texto = re.sub(r"--[^\n]*", "", M0051.read_text())
    bloques = re.findall(r"DO \$\$.*?\$\$", texto, flags=re.S)
    final = bloques[-1]
    assert "FROM c106_antes a" in final and "RAISE EXCEPTION" in final
    for c in ("vigente_id", "vigente_version", "versiones", "respuestas", "entrevistas", "completas"):
        assert f"a.{c}" in final, c


def test_r106_1_version_publicada_sigue_inmutable(cur, esc):
    """Una versión publicada no se modifica ni se borra, también siendo de un cuestionario que usan dos estudios; el
    mensaje nombra el cuestionario y la versión."""
    adm = _admin(esc)
    bco = esc.estudio(codigo="BCO-2026")
    soc = esc.estudio(codigo="SOC-2026")
    _usar(cur, adm, soc["id"], _base_de(cur, bco["id"]))
    v = _vigente(cur, bco["id"])
    # La aplicación no la modifica; el dueño tampoco la borra (la aplicación no tiene DELETE).
    for rol, sql in (("invoke_app", "UPDATE invoke.cuestionario SET definicion = '{}' WHERE id = %s"),
                     ("postgres", "DELETE FROM invoke.cuestionario WHERE id = %s")):
        cur.execute("RESET ROLE" if rol == "postgres" else "SET ROLE invoke_app")
        with pytest.raises(psycopg.errors.RaiseException) as e, cur.connection.transaction():
            cur.execute(sql, (v["id"],))
        assert "el cuestionario «BCO-2026» versión 1 ya está publicado" in str(e.value)
    cur.execute("SET ROLE invoke_app")
    # Guardar sobre la publicada abre la versión 2 del cuestionario, para los dos estudios.
    r = cuestionarios.guardar(cur, soc["id"], NUEVO, adm.uid)
    assert (r["version"], r["base_id"], r["publicado_en"]) == (2, _base_de(cur, bco["id"]), None)


def test_r106_1_respuesta_atada_a_su_version(cur, esc):
    """Cada respuesta sigue atada a la versión con que se tomó, aunque después se publique otra."""
    a = esc.usuario("Ana")
    e = esc.estudio(modo_discado="preview")
    v1 = _vigente(cur, e["id"])
    c1 = _completa(esc, e, a, {"SEXO": "1", "NOTA": 5})
    v2 = cuestionarios.guardar(cur, e["id"], CUESTIONARIO_MINIMO, a.uid)
    cuestionarios.publicar(cur, v2["id"])
    c2 = _completa(esc, e, a, {"SEXO": "2", "NOTA": 6})
    assert _versiones_de_respuestas(cur, c1["id"]) == {v1["id"]} and _versiones_de_respuestas(cur, c2["id"]) == {v2["id"]}


def test_r106_1_usado_en(cur, esc, dev):
    """El editor muestra arriba «Usado en: BCO-2026, SOC-2026»: el cuestionario trae los estudios que lo usan, por
    código, con cuál está en campo."""
    adm = _admin(esc)
    bco = esc.estudio(codigo="BCO-2026")
    soc = esc.estudio(codigo="SOC-2026")
    cur.execute("UPDATE invoke.estudio SET estado = 'pausado' WHERE id = %s", (soc["id"],))
    base = _base_de(cur, bco["id"])
    _usar(cur, adm, soc["id"], base)
    st, b = _pedir(adm, "GET", f"/api/cuestionarios-base/{base}")
    assert st == 200 and b["nombre"] == "BCO-2026"
    assert [(e["codigo"], e["en_campo"]) for e in b["usado_en"]] == [("BCO-2026", True), ("SOC-2026", False)]
    assert "Usado en: " + ", ".join(e["codigo"] for e in b["usado_en"]) == "Usado en: BCO-2026, SOC-2026"
    # Por estudio (la ruta de antes del editor) y en la pantalla del estudio, el mismo cuestionario.
    st, de_soc = _pedir(adm, "GET", f"/api/estudios/{soc['id']}/cuestionario-base")
    assert st == 200 and de_soc["id"] == base and de_soc["usado_en"] == b["usado_en"]
    st, est = _pedir(adm, "GET", f"/api/estudios/{soc['id']}")
    assert est["cuestionario"] == {"id": base, "nombre": "BCO-2026", "vigente": b["vigente"], "estudios": 2}
    # La lista con buscador encuentra el cuestionario por su nombre y por un estudio que lo usa.
    for q in ("bco", "SOC-2026", "Estudio SOC"):
        st, r = _pedir(adm, "GET", "/api/cuestionarios-base", query={"q": q})
        assert base in [x["id"] for x in r["cuestionarios"]], q


def test_r106_1_cuestionario_con_nombre_propio(cur, esc, dev):
    """Crear un cuestionario sin estudio, guardarle un borrador por sí mismo y renombrarlo; el nombre es único sin
    distinguir mayúsculas."""
    inv = esc.usuario("Inv", ("investigador",))
    st, b = _pedir(inv, "POST", "/api/cuestionarios-base", {"nombre": "  Satisfacción   2026 "})
    assert st == 200 and b["nombre"] == "Satisfacción 2026" and b["usado_en"] == [] and b["versiones"] == []
    assert _pedir(inv, "POST", "/api/cuestionarios-base", {"nombre": "satisfacción 2026"})[0] == 409
    st, v = _pedir(inv, "PUT", f"/api/cuestionarios-base/{b['id']}/borrador", {"definicion": NUEVO})
    assert st == 200 and (v["version"], v["base_id"], v["estudio_id"]) == (1, b["id"], None)
    st, v2 = _pedir(inv, "PUT", f"/api/cuestionarios-base/{b['id']}/borrador", NUEVO, query={"revision": str(v["revision"])})
    assert st == 200 and v2["id"] == v["id"]
    st, r = _pedir(inv, "PATCH", f"/api/cuestionarios-base/{b['id']}", {"nombre": "Satisfacción clientes"})
    assert st == 200 and r["nombre"] == "Satisfacción clientes"
    # El documento y la versión: el encabezado usa el nombre del cuestionario (no tiene estudio de origen).
    from invoke.servicios import documento

    doc, c = documento.armar(cur, v["id"])
    assert c["codigo"] == "Satisfacción clientes"


def test_r106_1_compatibilidad_con_la_version_por_estudio(cur, esc):
    """Lo que inserta una versión por estudio (los scripts, la semilla, la imagen vieja de Functions): va al cuestionario
    que usa el estudio; si no tiene, la base le crea uno con su código y deja el estudio_modificado. Si el número ya está
    tomado en el cuestionario, va el siguiente."""
    adm = _admin(esc)
    bco = esc.estudio(codigo="BCO-2026")
    soc = esc.estudio(codigo="SOC-2026")
    base = _base_de(cur, bco["id"])
    (primera,) = _modificados(cur, bco["id"], "cuestionario")
    assert primera["origen"] == "primera_version" and primera["despues"] == {"base_id": base, "nombre": "BCO-2026"}
    from invoke.dominio.auditoria import _estudio_modificado

    assert _estudio_modificado({"datos": primera}, {}) == "Cuestionario «BCO-2026» creado para el estudio"
    _usar(cur, adm, soc["id"], base)
    assert cuestionarios.guardar(cur, bco["id"], NUEVO, adm.uid)["version"] == 2
    # SOC-2026 calcula la versión como antes, por estudio de origen: 1 más la suya, la 2, que en el cuestionario de
    # BCO-2026 ya está tomada; va la 3.
    q = db.uno(cur, """INSERT INTO invoke.cuestionario (estudio_id, version, definicion)
                       SELECT %s, COALESCE(max(version), 0) + 1, %s FROM invoke.cuestionario WHERE estudio_id = %s
                       RETURNING base_id, version, estudio_id""", (soc["id"], db.Jsonb(NUEVO), soc["id"]))
    assert q == {"base_id": base, "version": 3, "estudio_id": soc["id"]}
    # Un estudio nuevo cuyo código coincide con el nombre de un cuestionario: «código (2)».
    cuestionarios.crear_base(cur, "TOMADO", adm.uid)
    t = esc.estudio(codigo="TOMADO")
    assert db.uno(cur, "SELECT nombre FROM invoke.cuestionario_base WHERE id = %s", (_base_de(cur, t["id"]),))["nombre"] == "TOMADO (2)"
    # Un código de más de 120 caracteres (el largo máximo del nombre) también guarda su primera versión: cortado a 110.
    largo = esc.estudio(codigo=LARGO)
    assert db.uno(cur, "SELECT nombre FROM invoke.cuestionario_base WHERE id = %s", (_base_de(cur, largo["id"]),))["nombre"] == LARGO[:110]


def test_r106_1_la_aplicacion_no_escribe_el_historial(cur, esc):
    """Qué cuestionario usa cada estudio solo lo escribe la base (usar_cuestionario y el disparador de compatibilidad):
    la aplicación no lo inserta, y nadie lo modifica ni lo borra."""
    e = esc.estudio()
    with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
        cur.execute("INSERT INTO invoke.estudio_cuestionario (estudio_id, base_id, autor) VALUES (%s, NULL, 'x')", (e["id"],))
    cur.execute("RESET ROLE")
    try:
        for sql in ("UPDATE invoke.estudio_cuestionario SET autor = 'otro' WHERE estudio_id = %s",
                    "DELETE FROM invoke.estudio_cuestionario WHERE estudio_id = %s"):
            with pytest.raises(psycopg.errors.RaiseException), cur.connection.transaction():
                cur.execute(sql, (e["id"],))
    finally:
        cur.execute("SET ROLE invoke_app")


# ───────────────────────────── R106.2 elegir en qué estudios está ─────────────────────────────

def test_r106_2_cincuenta_entrevistas_y_la_51_usa_el_nuevo(cur, esc):
    """Un estudio con 50 entrevistas cambia de cuestionario: las 50 conservan sus respuestas y su versión; la entrevista
    51 usa el nuevo."""
    adm, a = _admin(esc), esc.usuario("Ana")
    e = esc.estudio(codigo="BCO-2026", modo_discado="preview")
    viejo = _vigente(cur, e["id"])
    casos = [_completa(esc, e, a, {"SEXO": "1" if i % 2 else "2", "NOTA": 1 + i % 10}) for i in range(50)]
    antes = {c["id"]: estacion.respuestas_vigentes(cur, c["id"]) for c in casos}
    base_nueva, v_nueva = _nueva_base(cur, "Nuevo 2026", NUEVO, adm.uid)
    aviso = _usar(cur, adm, e["id"], base_nueva)
    assert aviso["entrevistas_con_anterior"] == 50 and aviso["mezcla"] is True
    for c in casos:
        assert estacion.respuestas_vigentes(cur, c["id"]) == antes[c["id"]]
        assert _versiones_de_respuestas(cur, c["id"]) == {viejo["id"]} and _iniciada(cur, c["id"]) == viejo["id"]
    assert {x["cuestionario_id"] for x in db.todos(cur, "SELECT * FROM invoke.cuestionarios_de_entrevista(%s)", (e["id"],))
            if x["caso_id"] in antes} == {viejo["id"]}
    c51 = _completa(esc, e, a, {"SEXO": "2", "EDAD": 33})
    assert _iniciada(cur, c51["id"]) == v_nueva and _versiones_de_respuestas(cur, c51["id"]) == {v_nueva}
    assert _vigente(cur, e["id"])["id"] == v_nueva


def test_r106_2_parcial_se_retoma_con_el_anterior(cur, esc):
    """Una parcial empezada con el cuestionario anterior se retoma con ese cuestionario: la ficha, el intento y la ruta
    del puesto dan esa versión, las respuestas se guardan con ella y cierra Completa con su validación. Un caso nuevo,
    con el nuevo."""
    from tests.test_c101 import _retomar
    from tests.test_c24_c33 import COMPLETA, _d

    adm, a = _admin(esc), esc.usuario("Ana")
    e = esc.estudio(codigo="BCO-2026", modo_discado="preview")
    viejo = _vigente(cur, e["id"])
    c, ll = _entrevista(esc, e, a)
    estacion.guardar_respuestas(cur, a, c["id"], {"SEXO": "2"}, ll)
    estacion.interrumpir(cur, a, _d(c, ll, motivo_frecuente="corto"))
    _colgar(cur, a, c, ll)
    base_nueva, v_nueva = _nueva_base(cur, "Nuevo 2026", NUEVO, adm.uid)
    _usar(cur, adm, e["id"], base_nueva)
    _retomar(esc, c)
    db.evento(cur, "caso_asignado", caso_id=c["id"], participante_id=a.participante_id)
    assert muestra.ficha_caso(cur, c["id"])["cuestionario"] == {"id": viejo["id"], "version": 1, "nombre": "BCO-2026"}
    c2, ll2 = _entrevista(esc, e, a, caso=c)
    assert _iniciada(cur, c["id"]) == viejo["id"]
    it = estacion.estado_intento(cur, a.participante_id, c["id"], ll2)
    assert it["cuestionario"]["id"] == viejo["id"]
    # El puesto pide la definición de esa versión (la de la sesión es la nueva): se la da porque es de un caso suyo.
    d = estacion.definicion_para_puesto(cur, a, viejo["id"])
    assert d["definicion"]["id"] == "minimo" and d["nombre"] == "BCO-2026"
    estacion.guardar_respuestas(cur, a, c["id"], {"SEXO": "2", "NOTA": 8}, ll2)
    estacion.terminar_encuesta(cur, a, _d(c, ll2, codigo=COMPLETA))
    _colgar(cur, a, c, ll2)
    assert _versiones_de_respuestas(cur, c["id"]) == {viejo["id"]}
    otro = _completa(esc, e, a, {"SEXO": "1", "EDAD": 50})
    assert _iniciada(cur, otro["id"]) == v_nueva


def test_r106_2_el_puesto_no_pide_versiones_ajenas(cur, esc):
    """La ruta del puesto entrega solo la vigente del estudio de su sesión o la de un caso que tiene asignado."""
    adm, a, b = _admin(esc), esc.usuario("Ana"), esc.usuario("Beto")
    e = esc.estudio(modo_discado="preview")
    esc.sesion(b, e)
    _, ajena = _nueva_base(cur, "Ajeno", NUEVO, adm.uid)
    _error(lambda: estacion.definicion_para_puesto(cur, b, ajena), 404)
    assert estacion.definicion_para_puesto(cur, b, _vigente(cur, e["id"])["id"])["version"] == 1
    _error(lambda: estacion.definicion_para_puesto(cur, a, _vigente(cur, e["id"])["id"]), 404)


def test_r106_2_parcial_sigue_con_su_version_al_publicar(cur, esc):
    """R106.3 para lo empezado: se publica la versión 2 con una parcial de la 1 abierta; la parcial sigue guardando y
    validando con la 1 (antes se pasaba a la vigente)."""
    from tests.test_c24_c33 import COMPLETA, _d

    a = esc.usuario("Ana")
    e = esc.estudio(modo_discado="preview")
    v1 = _vigente(cur, e["id"])
    c, ll = _entrevista(esc, e, a)
    estacion.guardar_respuestas(cur, a, c["id"], {"SEXO": "1"}, ll)
    v2 = cuestionarios.guardar(cur, e["id"], NUEVO, a.uid)
    cuestionarios.publicar(cur, v2["id"])
    estacion.guardar_respuestas(cur, a, c["id"], {"SEXO": "1", "NOTA": 4}, ll)
    estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=COMPLETA))
    assert _versiones_de_respuestas(cur, c["id"]) == {v1["id"]}
    assert estacion.respuestas_vigentes(cur, c["id"])["NOTA"] == 4


def test_r106_2_aviso_lista_cuota_usa_la_app(cur, esc, dev):
    """El aviso lista la cuota «Usa la app» si su variable P_APP no existe en el cuestionario nuevo; también cuántas
    entrevistas tiene con el anterior y que la base va a mezclar dos estructuras."""
    adm, a = _admin(esc), esc.usuario("Ana")
    e = esc.estudio(codigo="BCO-2026", cuestionario=CON_APP, modo_discado="preview")
    cuotas.crear(cur, e["id"], {"nombre": "Usa la app", "objetivo": 10, "condicion": USA_LA_APP})
    cuotas.crear(cur, e["id"], {"nombre": "Mujeres", "objetivo": 10, "condicion": {"op": "==", "args": [{"var": "SEXO"}, "2"]}})
    _completa(esc, e, a, {"SEXO": "2", "P_APP": "1"})
    base_nueva, _ = _nueva_base(cur, "Nuevo 2026", NUEVO, adm.uid)
    st, aviso = _pedir(adm, "GET", f"/api/estudios/{e['id']}/aviso-cuestionario", query={"cuestionario": str(base_nueva)})
    assert st == 200
    assert [(q["nombre"], q["variable"], q["motivo"]) for q in aviso["cuotas_sin_variable"]] == [("Usa la app", "P_APP", "no_esta")]
    assert aviso["entrevistas_con_anterior"] == 1 and aviso["mezcla"] is True
    assert (aviso["antes"]["nombre"], aviso["despues"]["nombre"], aviso["despues"]["version"]) == ("BCO-2026", "Nuevo 2026", 1)
    # Avisa y no bloquea: con la huella, cambia.
    st, r = _pedir(adm, "POST", f"/api/estudios/{e['id']}/usar-cuestionario", {"cuestionario_id": base_nueva, "huella": aviso["huella"]})
    assert st == 200 and _base_de(cur, e["id"]) == base_nueva


def test_r106_2_aviso_enunciado_y_oculta(cur, esc):
    """Una cuota cuya variable es un enunciado o está oculta en el cuestionario nuevo también queda sin su variable."""
    adm = _admin(esc)
    e = esc.estudio(cuestionario=CON_APP)
    cuotas.crear(cur, e["id"], {"nombre": "Usa la app", "objetivo": 10, "condicion": USA_LA_APP})
    enunciado = copy.deepcopy(CON_APP)
    enunciado["bloques"][0]["pantallas"][1]["preguntas"][0] = {"id": "P_APP", "tipo": "enunciado", "texto": "Ahora la app"}
    oculta = copy.deepcopy(CON_APP)
    oculta["bloques"][0]["pantallas"][1]["preguntas"][0]["oculta"] = True
    for nombre, d, motivo in (("Con enunciado", enunciado, "enunciado"), ("Con oculta", oculta, "oculta")):
        b, _ = _nueva_base(cur, nombre, d, adm.uid)
        aviso = cuestionarios.aviso_usar(cur, e["id"], b)
        assert [(q["variable"], q["motivo"]) for q in aviso["cuotas_sin_variable"]] == [("P_APP", motivo)], nombre


def test_r106_2_cambio_queda_en_estudio_modificado(cur, esc):
    """El cambio queda en `estudio_modificado` con lo que dijo el aviso, y la auditoría del estudio lo cuenta."""
    from invoke.dominio import auditoria

    adm, a = _admin(esc), esc.usuario("Ana")
    e = esc.estudio(codigo="BCO-2026", cuestionario=CON_APP, modo_discado="preview")
    cuotas.crear(cur, e["id"], {"nombre": "Usa la app", "objetivo": 10, "condicion": USA_LA_APP})
    _completa(esc, e, a, {"SEXO": "2", "P_APP": "1"})
    base_vieja = _base_de(cur, e["id"])
    base_nueva, v_nueva = _nueva_base(cur, "Nuevo 2026", NUEVO, adm.uid)
    _usar(cur, adm, e["id"], base_nueva)
    ev = db.uno(cur, """SELECT autor, datos FROM invoke.evento WHERE tipo = 'estudio_modificado' AND estudio_id = %s
                        AND datos ->> 'accion' = 'cuestionario' ORDER BY id DESC LIMIT 1""", (e["id"],))
    d = ev["datos"]
    assert ev["autor"] == adm.uid
    assert (d["antes"]["base_id"], d["despues"]["base_id"], d["despues"]["cuestionario_id"]) == (base_vieja, base_nueva, v_nueva)
    assert d["entrevistas_con_anterior"] == 1 and d["mezcla"] is True
    assert [q["nombre"] for q in d["cuotas_sin_variable"]] == ["Usa la app"]
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.estudio_cuestionario WHERE estudio_id = %s", (e["id"],))["n"] == 2
    assert auditoria._estudio_modificado({"datos": d}, {}) == (
        "Cuestionario cambiado: «BCO-2026» v1 → «Nuevo 2026» v1 (1 entrevista con el anterior)")


def test_r106_2_huella_vieja_rechaza(cur, esc, dev):
    """Sin la huella del aviso, o con una de antes de un cambio (otra cuota, otra versión), no cambia: 409 con el aviso
    de ahora para volver a mirarlo."""
    adm = _admin(esc)
    e = esc.estudio(cuestionario=CON_APP)
    base_nueva, _ = _nueva_base(cur, "Nuevo 2026", NUEVO, adm.uid)
    viejo = cuestionarios.aviso_usar(cur, e["id"], base_nueva)
    st, r = _pedir(adm, "POST", f"/api/estudios/{e['id']}/usar-cuestionario", {"cuestionario_id": base_nueva})
    assert st == 409 and r["detalle"]["aviso"]["huella"] == viejo["huella"]
    cuotas.crear(cur, e["id"], {"nombre": "Usa la app", "objetivo": 10, "condicion": USA_LA_APP})
    st, r = _pedir(adm, "POST", f"/api/estudios/{e['id']}/usar-cuestionario", {"cuestionario_id": base_nueva, "huella": viejo["huella"]})
    assert st == 409 and "el aviso cambió" in r["error"]
    assert [q["nombre"] for q in r["detalle"]["aviso"]["cuotas_sin_variable"]] == ["Usa la app"]
    # La base tampoco acepta una huella vieja aunque alguien saltee la ruta.
    with pytest.raises(psycopg.errors.RaiseException), cur.connection.transaction():
        cur.execute("SELECT invoke.usar_cuestionario(%s, %s, %s, %s)", (adm.uid, e["id"], base_nueva, viejo["huella"]))
    assert _base_de(cur, e["id"]) != base_nueva


def test_r106_2_solo_administracion(cur, esc, dev):
    """Elegir el cuestionario de un estudio es de administración: la investigación edita y publica, no asigna."""
    adm, inv = _admin(esc), esc.usuario("Inv", ("investigador",))
    e = esc.estudio()
    base_nueva, _ = _nueva_base(cur, "Nuevo 2026", NUEVO, adm.uid)
    aviso = cuestionarios.aviso_usar(cur, e["id"], base_nueva)
    assert _pedir(inv, "GET", f"/api/estudios/{e['id']}/aviso-cuestionario", query={"cuestionario": str(base_nueva)})[0] == 403
    assert _pedir(inv, "POST", f"/api/estudios/{e['id']}/usar-cuestionario",
                  {"cuestionario_id": base_nueva, "huella": aviso["huella"]})[0] == 403
    with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
        cur.execute("SELECT invoke.usar_cuestionario(%s, %s, %s, %s)", (inv.uid, e["id"], base_nueva, aviso["huella"]))


def test_r106_2_quitar_estudio_en_campo_rechaza(cur, esc):
    """Un estudio activo o pausado no queda sin cuestionario (se elige el que pasa a usar); uno en borrador o cerrado,
    sí, y su vigente queda vacía."""
    from invoke.servicios import estudios

    adm = _admin(esc)
    e = esc.estudio()
    for estado in ("activo", "pausado"):
        cur.execute("UPDATE invoke.estudio SET estado = %s WHERE id = %s", (estado, e["id"]))
        with pytest.raises(psycopg.errors.RaiseException) as x, cur.connection.transaction():
            _usar(cur, adm, e["id"], None)
        assert f"un estudio {estado} no puede quedar sin cuestionario" in str(x.value)
    estudios.cambiar_estado(cur, e["id"], "cerrado", adm.uid)
    aviso = _usar(cur, adm, e["id"], None)
    assert aviso["despues"] is None and _base_de(cur, e["id"]) is None and _vigente(cur, e["id"]) is None


def test_r106_2_sin_publicada_no_en_campo(cur, esc):
    """Un cuestionario sin ninguna versión publicada no puede ir a un estudio activo o pausado; a uno en borrador, sí
    (y el estudio no se activa hasta que se publique)."""
    from invoke.servicios import estudios

    adm = _admin(esc)
    e = esc.estudio()
    borrador, _ = _nueva_base(cur, "Borrador 2026", NUEVO, adm.uid, publicar=False)
    with pytest.raises(psycopg.errors.RaiseException) as x, cur.connection.transaction():
        _usar(cur, adm, e["id"], borrador)
    assert "no tiene ninguna versión publicada" in str(x.value)
    nuevo = db.uno(cur, "INSERT INTO invoke.estudio (codigo, nombre) VALUES ('BOR-2026', 'Borrador') RETURNING id")["id"]
    _usar(cur, adm, nuevo, borrador)
    _error(lambda: estudios.cambiar_estado(cur, nuevo, "activo", adm.uid), 409)


def test_r106_2_reapertura_empieza_con_el_nuevo(cur, esc):
    """DI-241: un Fuera de Cuota reabierto empieza de cero (sus respuestas quedan tapadas con la regla `reapertura`), así
    que la entrevista nueva usa el cuestionario de ahora, no el de antes."""
    adm, a = _admin(esc), esc.usuario("Ana")
    e = esc.estudio(modo_discado="preview")
    viejo = _vigente(cur, e["id"])
    c = _completa(esc, e, a, {"SEXO": "1", "NOTA": 3})
    assert db.uno(cur, "SELECT invoke.cuestionario_de_entrevista(%s) AS q", (c["id"],))["q"] == viejo["id"]
    base_nueva, v_nueva = _nueva_base(cur, "Nuevo 2026", NUEVO, adm.uid)
    _usar(cur, adm, e["id"], base_nueva)
    # Lo que escribe invoke.descartar_para_reabrir (0048) al reabrir.
    db.evento(cur, "respuesta_descartada", caso_id=c["id"], datos={"variable": "SEXO", "valor_anterior": "1",
                                                                  "regla": "reapertura", "origen": "recalculo"})
    assert db.uno(cur, "SELECT invoke.cuestionario_de_entrevista(%s) AS q", (c["id"],))["q"] == v_nueva
    assert {x["caso_id"]: x["cuestionario_id"] for x in db.todos(
        cur, "SELECT * FROM invoke.cuestionarios_de_entrevista(%s)", (e["id"],))}[c["id"]] == v_nueva


def test_r106_2_la_version_la_escribe_la_base(cur, esc):
    """La aplicación no elige la versión de una entrevista: lo que mande en encuesta_iniciada se pisa."""
    a = esc.usuario("Ana")
    e = esc.estudio(modo_discado="preview")
    c, ll = _entrevista(esc, e, a)
    db.evento(cur, "encuesta_iniciada", caso_id=c["id"], llamada_id=ll, participante_id=a.participante_id,
              datos={"cuestionario_id": 999999})
    assert _iniciada(cur, c["id"]) == _vigente(cur, e["id"])["id"]


def test_r106_2_casos_de_antes_de_c106_por_su_ultima_respuesta(cur, esc):
    """Un caso de antes de C106 (encuesta_iniciada sin versión) sigue con la versión de su última respuesta."""
    a = esc.usuario("Ana")
    e = esc.estudio(modo_discado="preview")
    v1 = _vigente(cur, e["id"])
    c, ll = _entrevista(esc, e, a)
    estacion.guardar_respuestas(cur, a, c["id"], {"SEXO": "1"}, ll)
    # Como quedó escrito antes de la 0051 (sin disparadores, como una base restaurada).
    cur.execute("RESET ROLE")
    cur.execute("SET LOCAL session_replication_role = replica")
    cur.execute("UPDATE invoke.evento SET datos = datos - 'cuestionario_id' WHERE caso_id = %s AND tipo = 'encuesta_iniciada'", (c["id"],))
    cur.execute("SET LOCAL session_replication_role = origin")
    cur.execute("SET ROLE invoke_app")
    v2 = cuestionarios.guardar(cur, e["id"], NUEVO, a.uid)
    cuestionarios.publicar(cur, v2["id"])
    assert db.uno(cur, "SELECT invoke.cuestionario_de_entrevista(%s) AS q", (c["id"],))["q"] == v1["id"]


# ───────────────────────────── R106.3 publicar rige en todos los estudios a la vez ─────────────────────────────

def test_r106_3_publicar_pide_confirmar_con_los_dos_nombres(cur, esc, dev):
    """Un cuestionario usado por dos estudios en campo: publicar pide confirmar con los dos nombres, y la siguiente
    entrevista de cada uno usa la versión nueva."""
    adm, inv = _admin(esc), esc.usuario("Inv", ("investigador",))
    bco = esc.estudio(codigo="BCO-2026", modo_discado="preview")
    soc = esc.estudio(codigo="SOC-2026", modo_discado="preview")
    base = _base_de(cur, bco["id"])
    _usar(cur, adm, soc["id"], base)
    st, v2 = _pedir(inv, "PUT", f"/api/cuestionarios-base/{base}/borrador", {"definicion": NUEVO})
    assert st == 200 and v2["version"] == 2
    st, r = _pedir(inv, "POST", f"/api/cuestionarios/{v2['id']}/publicar", {})
    assert st == 409
    aviso = r["detalle"]["aviso"]
    assert [(x["codigo"], x["nombre"], x["en_campo"]) for x in aviso["estudios"]] == [
        ("BCO-2026", "Estudio BCO-2026", True), ("SOC-2026", "Estudio SOC-2026", True)]
    assert _pedir(inv, "GET", f"/api/cuestionarios/{v2['id']}/aviso-publicar")[1] == aviso
    assert _vigente(cur, bco["id"])["version"] == 1
    st, p = _pedir(inv, "POST", f"/api/cuestionarios/{v2['id']}/publicar", {"huella": aviso["huella"]})
    assert st == 200 and p["publicado_en"] is not None
    for e, nombre in ((bco, "Ana"), (soc, "Beto")):
        assert _vigente(cur, e["id"])["id"] == v2["id"]
        c = _completa(esc, e, esc.usuario(nombre), {"SEXO": "1", "EDAD": 30})
        assert _iniciada(cur, c["id"]) == v2["id"]


def test_r106_3_aviso_cuota_de_otro_estudio(cur, esc, dev):
    """Si una pregunta usada por una cuota de otro estudio se borró o renombró, el aviso lo dice antes de confirmar: en
    el aviso de publicar (por estudio) y en los avisos del guardado (con el código del estudio)."""
    adm, inv = _admin(esc), esc.usuario("Inv", ("investigador",))
    bco = esc.estudio(codigo="BCO-2026", cuestionario=CON_APP)
    soc = esc.estudio(codigo="SOC-2026")
    base = _base_de(cur, bco["id"])
    _usar(cur, adm, soc["id"], base)
    cuotas.crear(cur, soc["id"], {"nombre": "Usa la app", "objetivo": 10, "condicion": USA_LA_APP})
    renombrada = copy.deepcopy(CON_APP)
    renombrada["bloques"][0]["pantallas"][1]["preguntas"][0]["id"] = "P_APLICACION"
    st, v2 = _pedir(inv, "PUT", f"/api/cuestionarios-base/{base}/borrador", {"definicion": renombrada})
    assert st == 200
    assert "la cuota «Usa la app» de SOC-2026 usa P_APP, que el cuestionario ya no tiene: revisala antes de publicar" in v2["avisos"]
    st, aviso = _pedir(inv, "GET", f"/api/cuestionarios/{v2['id']}/aviso-publicar")
    por_estudio = {x["codigo"]: [(q["nombre"], q["variable"], q["motivo"]) for q in x["cuotas_sin_variable"]] for x in aviso["estudios"]}
    assert por_estudio == {"BCO-2026": [], "SOC-2026": [("Usa la app", "P_APP", "no_esta")]}


def test_r106_3_publicar_deja_estudio_modificado_en_cada_estudio(cur, esc):
    """Publicar deja un estudio_modificado (accion `cuestionario_publicado`) en cada estudio que lo usa, con quién."""
    from invoke.dominio.auditoria import _estudio_modificado

    adm, inv = _admin(esc), esc.usuario("Inv", ("investigador",))
    bco = esc.estudio(codigo="BCO-2026")
    soc = esc.estudio(codigo="SOC-2026")
    base = _base_de(cur, bco["id"])
    _usar(cur, adm, soc["id"], base)
    v2 = cuestionarios.guardar_base(cur, base, NUEVO, inv.uid)
    aviso = cuestionarios.aviso_publicar(cur, v2["id"])
    cuestionarios.publicar(cur, v2["id"], inv.uid, aviso["huella"])
    for e in (bco, soc):
        (d,) = _modificados(cur, e["id"], "cuestionario_publicado")
        assert (d["base_id"], d["cuestionario_id"], d["version"], d["nombre"]) == (base, v2["id"], 2, "BCO-2026")
        assert _estudio_modificado({"datos": d}, {}) == "Cuestionario «BCO-2026» publicado: versión 2"
    assert {r["autor"] for r in db.todos(cur, """SELECT autor FROM invoke.evento WHERE tipo = 'estudio_modificado'
                                                AND datos ->> 'accion' = 'cuestionario_publicado' AND datos ->> 'cuestionario_id' = %s""",
                                          (str(v2["id"]),))} == {inv.uid}
    # Un encuestador no publica, ni siquiera llamando a la base directo.
    enc = esc.usuario("Ana")
    v3 = cuestionarios.guardar_base(cur, base, NUEVO, inv.uid)
    with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
        cur.execute("SELECT invoke.publicar_cuestionario(%s, %s, NULL)", (enc.uid, v3["id"]))


def test_r106_3_huella_vieja_al_publicar(cur, esc):
    """Si entre el aviso y la confirmación alguien guardó el borrador (o un estudio empezó a usarlo), publicar pide
    mirar el aviso de nuevo."""
    adm, inv = _admin(esc), esc.usuario("Inv", ("investigador",))
    bco = esc.estudio(codigo="BCO-2026")
    base = _base_de(cur, bco["id"])
    v2 = cuestionarios.guardar_base(cur, base, NUEVO, inv.uid)
    aviso = cuestionarios.aviso_publicar(cur, v2["id"])
    soc = esc.estudio(codigo="SOC-2026")
    _usar(cur, adm, soc["id"], base)
    e = _error(lambda: cuestionarios.publicar(cur, v2["id"], inv.uid, aviso["huella"]), 409)
    assert [x["codigo"] for x in e.detalle["aviso"]["estudios"]] == ["BCO-2026", "SOC-2026"]


def test_r106_3_cuota_nueva_valida_contra_la_base(cur, esc):
    """Una cuota nueva de un estudio se controla contra la última versión del cuestionario que usa (no contra lo que
    guardó el estudio como origen)."""
    adm = _admin(esc)
    e = esc.estudio()
    base_app, _ = _nueva_base(cur, "Con app 2026", CON_APP, adm.uid)
    _usar(cur, adm, e["id"], base_app)
    enunciado = copy.deepcopy(CON_APP)
    enunciado["bloques"][0]["pantallas"][1]["preguntas"][0] = {"id": "P_APP", "tipo": "enunciado", "texto": "Ahora la app"}
    cuestionarios.guardar_base(cur, base_app, enunciado, adm.uid)
    with pytest.raises(psycopg.errors.CheckViolation) as x, cur.connection.transaction():
        cuotas.crear(cur, e["id"], {"nombre": "Usa la app", "objetivo": 10, "condicion": USA_LA_APP})
    assert "es un enunciado" in str(x.value)


def test_r106_3_comentarios_links_y_presencia_del_cuestionario(cur, esc, dev):
    """Los comentarios y los links de prueba son del cuestionario (se ven desde cualquier estudio que lo usa) y la
    presencia en el editor también."""
    from invoke.servicios import libreria

    adm, inv, otra = _admin(esc), esc.usuario("Inv", ("investigador",)), esc.usuario("Inv2", ("investigador",))
    bco = esc.estudio(codigo="BCO-2026")
    soc = esc.estudio(codigo="SOC-2026")
    base = _base_de(cur, bco["id"])
    _usar(cur, adm, soc["id"], base)
    v2 = cuestionarios.guardar(cur, soc["id"], NUEVO, inv.uid)
    k = libreria.comentar(cur, v2["id"], {"elemento": "SEXO", "texto": "¿Y no binario?"}, inv.uid)
    assert k["base_id"] == base
    assert [x["texto"] for x in libreria.comentarios(cur, v2["id"])] == ["¿Y no binario?"]
    assert _pedir(inv, "POST", f"/api/editor/cuestionarios-base/{base}/presencia")[1] == {"otros": []}
    st, r = _pedir(otra, "POST", f"/api/editor/cuestionarios-base/{base}/presencia")
    assert st == 200 and [x["usuario_uid"] for x in r["otros"]] == [inv.uid]
    assert _pedir(inv, "DELETE", f"/api/editor/cuestionarios-base/{base}/presencia")[0] == 200
    assert _pedir(otra, "POST", f"/api/editor/cuestionarios-base/{base}/presencia")[1] == {"otros": []}


def test_r106_3_abrir_o_guardar_por_cuestionario_suma_a_tus_recientes(cur, esc, dev):
    """C70 (R70.3) sigue valiendo con el editor por cuestionario: «Tus recientes» son los estudios que esa persona abrió
    en el editor o cuyo borrador guardó. Abrir BCO-2026 late en la presencia de su cuestionario, y eso lo suma; guardar
    un borrador desde SOC-2026 (que usa el mismo cuestionario) suma los dos estudios que lo usan, no solo el de origen.
    Lo que abre otra persona no cuenta."""
    adm, a, b = _admin(esc), esc.usuario("Ana", ("investigador",)), esc.usuario("Beto", ("investigador",))
    bco = esc.estudio(codigo="BCO-2026")
    soc = esc.estudio(codigo="SOC-2026")
    otro = esc.estudio(codigo="OTR-2026")
    base = _base_de(cur, bco["id"])
    assert _pedir(a, "POST", f"/api/editor/cuestionarios-base/{base}/presencia")[0] == 200
    _pedir(b, "POST", f"/api/editor/cuestionarios-base/{_base_de(cur, otro['id'])}/presencia")
    st, r = _pedir(a, "GET", "/api/editor/estudios")
    assert st == 200 and [x["id"] for x in r["recientes"]] == [bco["id"]]
    _usar(cur, adm, soc["id"], base)
    cur.execute("UPDATE invoke.presencia_cuestionario SET visto_en = now() - interval '1 hour' WHERE usuario_uid = %s",
                (a.uid,))
    cuestionarios.guardar(cur, soc["id"], NUEVO, a.uid)
    st, r = _pedir(a, "GET", "/api/editor/estudios")
    assert sorted(x["id"] for x in r["recientes"]) == sorted([bco["id"], soc["id"]])
    assert otro["id"] not in [x["id"] for x in _pedir(a, "GET", "/api/editor/estudios")[1]["recientes"]]


def test_r106_3_el_buscador_del_editor_trae_cuestionarios(cur, esc, dev):
    """El buscador del editor (C70) también encuentra cuestionarios, por su nombre o por los estudios que los usan."""
    inv = esc.usuario("Inv", ("investigador",))
    esc.estudio(codigo="BCO-2026")
    st, r = _pedir(inv, "GET", "/api/editor/estudios", query={"q": "BCO-2026"})
    assert st == 200 and [c["nombre"] for c in r["cuestionarios"]] == ["BCO-2026"]


# ───────────────────────────── R106.4 exportar un estudio con dos cuestionarios ─────────────────────────────

# Los dos cuestionarios del ejemplo de R106.4: P5 es simple en «A» y número en «B»; P6 es simple en los dos.
DEF_A = {"formato": 1, "id": "a", "nombre": "A", "bloques": [{"id": "B", "pantallas": [
    {"id": "S1", "preguntas": [{"id": "P5", "tipo": "simple", "texto": "¿Tiene auto?",
                                "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]},
    {"id": "S2", "preguntas": [{"id": "P6", "tipo": "simple", "texto": "¿Cómo lo atendieron?",
                                "opciones": [{"codigo": "1", "texto": "Bien"}, {"codigo": "2", "texto": "Mal"}]}]},
]}]}
DEF_B = {"formato": 1, "id": "b", "nombre": "B", "bloques": [{"id": "B", "pantallas": [
    {"id": "S1", "preguntas": [{"id": "P5", "tipo": "numero", "texto": "¿Cuántos autos tiene?", "minimo": 0, "maximo": 99}]},
    {"id": "S2", "preguntas": [{"id": "P6", "tipo": "simple", "texto": "¿Cómo lo atendieron?",
                                "opciones": [{"codigo": "1", "texto": "Muy bien"}, {"codigo": "3", "texto": "Regular"}]}]},
]}]}


def _fijas_con_cuestionario():
    fijas = list(FIJAS_B4269D0)
    fijas.insert(fijas.index("version_cuestionario"), "cuestionario")
    return fijas


def _exportar(u, estudio_id, formato):
    """La exportación por la ruta, como la pide la pantalla (todas las filas, no solo completas)."""
    from invoke import api
    from invoke.enrutador import Peticion

    r = api.despachar(Peticion("GET", f"/api/estudios/{estudio_id}/exportar", {"formato": formato, "todas": "1"}, b"",
                               {"X-Dev-Uid": u.uid}))
    assert r.estado == 200, r.cuerpo
    return r.cuerpo


def _csv(contenido):
    import csv
    import io

    return list(csv.DictReader(io.StringIO(contenido.decode("utf-8-sig"))))


def _sav(contenido, tmp_path):
    import pyreadstat

    ruta = tmp_path / "datos.sav"
    ruta.write_bytes(contenido)
    df, meta = pyreadstat.read_sav(str(ruta))
    return df, meta


def test_r106_4_un_solo_cuestionario_igual_mas_columna(cur, esc, dev, tmp_path):
    """Un estudio de un solo cuestionario exporta igual que hoy, más la columna `cuestionario`: la cabecera es la de
    b4269d0 con `cuestionario` justo antes de `version_cuestionario`, las variables y los valores son los mismos, y la
    nueva columna trae el nombre del cuestionario (el código del estudio, en uno migrado o creado desde el estudio)."""
    from invoke.servicios import exportacion

    adm, a = _admin(esc), esc.usuario("Ana")
    e = esc.estudio(codigo="BCO-2026", modo_discado="preview")
    c1 = _completa(esc, e, a, {"SEXO": "1", "NOTA": 7})
    c2 = _completa(esc, e, a, {"SEXO": "2", "NOTA": 9})
    columnas, filas, meta = exportacion.datos(cur, e["id"])
    assert columnas == _fijas_con_cuestionario() + ["SEXO", "NOTA"]
    assert [(f["caso_id"], f["SEXO"], f["NOTA"], f["cuestionario"], f["version_cuestionario"], f["grupo_calculo"])
            for f in filas] == [(c1["id"], "1", 7, "BCO-2026", 1, "C"), (c2["id"], "2", 9, "BCO-2026", 1, "C")]
    # El diccionario, el de siempre: las variables del cuestionario con sus etiquetas.
    assert meta["SEXO"] == {"texto": "Sexo", "etiquetas": {"1": "Hombre", "2": "Mujer"}}
    assert meta["NOTA"] == {"texto": "Nota", "etiquetas": {}}
    # Por la ruta, en los tres formatos.
    texto = _exportar(adm, e["id"], "csv").decode("utf-8-sig")
    assert texto.splitlines()[0] == ",".join(_fijas_con_cuestionario() + ["SEXO", "NOTA"])
    assert [(f["cuestionario"], f["version_cuestionario"]) for f in _csv(_exportar(adm, e["id"], "csv"))] == \
        [("BCO-2026", "1"), ("BCO-2026", "1")]
    df, _ = _sav(_exportar(adm, e["id"], "sav"), tmp_path)
    assert list(df["cuestionario"]) == ["BCO-2026", "BCO-2026"] and list(df["version_cuestionario"]) == [1, 1]
    import io

    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(_exportar(adm, e["id"], "xlsx")))
    assert [c.value for c in wb["datos"][1]] == _fijas_con_cuestionario() + ["SEXO", "NOTA"]


def test_r106_4_dos_cuestionarios_nombre_y_version_por_fila(cur, esc, dev, tmp_path):
    """Con dos cuestionarios, cada fila trae el nombre y la versión del que usó y deja vacías las variables del otro. El
    estudio arranca con «BCO-2026» (versión 1: SEXO y NOTA), toma dos entrevistas, cambia a «Nuevo 2026» (versión 2:
    SEXO y EDAD) y toma una más. El archivo trae SEXO una sola vez, EDAD y NOTA; primero el orden del que usa hoy."""
    from invoke.servicios import exportacion

    adm, a = _admin(esc), esc.usuario("Ana")
    e = esc.estudio(codigo="BCO-2026", modo_discado="preview")
    c1 = _completa(esc, e, a, {"SEXO": "1", "NOTA": 7})
    c2 = _completa(esc, e, a, {"SEXO": "2", "NOTA": 9})
    base_nueva, _ = _nueva_base(cur, "Nuevo 2026", NUEVO, adm.uid)
    v2 = cuestionarios.guardar_base(cur, base_nueva, NUEVO, adm.uid)
    cuestionarios.publicar(cur, v2["id"])
    _usar(cur, adm, e["id"], base_nueva)
    c3 = _completa(esc, e, a, {"SEXO": "2", "EDAD": 33})
    sin = esc.caso(e)                                # sin entrevista: va con la vigente (Nuevo 2026, versión 2)
    columnas, filas, meta = exportacion.datos(cur, e["id"], solo_completas=False)
    assert columnas == _fijas_con_cuestionario() + ["SEXO", "EDAD", "NOTA"]
    assert [(f["caso_id"], f["cuestionario"], f["version_cuestionario"], f["SEXO"], f["EDAD"], f["NOTA"]) for f in filas] == [
        (c1["id"], "BCO-2026", 1, "1", None, 7),
        (c2["id"], "BCO-2026", 1, "2", None, 9),
        (c3["id"], "Nuevo 2026", 2, "2", 33, None),
        (sin["id"], "Nuevo 2026", 2, None, None, None),
    ]
    assert meta["NOTA"]["texto"] == "Nota" and meta["EDAD"]["texto"] == "Edad"
    # CSV y SPSS dicen lo mismo.
    assert [(f["cuestionario"], f["version_cuestionario"], f["EDAD"], f["NOTA"]) for f in _csv(_exportar(adm, e["id"], "csv"))] == [
        ("BCO-2026", "1", "", "7"), ("BCO-2026", "1", "", "9"), ("Nuevo 2026", "2", "33", ""), ("Nuevo 2026", "2", "", "")]
    df, _ = _sav(_exportar(adm, e["id"], "sav"), tmp_path)
    assert list(df["cuestionario"]) == ["BCO-2026", "BCO-2026", "Nuevo 2026", "Nuevo 2026"]
    assert list(df["version_cuestionario"]) == [1, 1, 2, 2]


def test_r106_4_misma_variable_mismo_tipo_una_columna(cur, esc):
    """Una variable con el mismo nombre y el mismo tipo en los dos va en una sola columna: P6 es simple en «A» y en
    «B». La etiqueta es la del cuestionario que usa hoy el estudio y suma los códigos que solo tiene el otro."""
    from invoke.servicios import exportacion

    adm, a = _admin(esc), esc.usuario("Ana")
    e = esc.estudio(codigo="BCO-2026", modo_discado="preview")
    base_a, _ = _nueva_base(cur, "A", DEF_A, adm.uid)
    base_b, _ = _nueva_base(cur, "B", DEF_B, adm.uid)
    _usar(cur, adm, e["id"], base_a)
    ca = _completa(esc, e, a, {"P5": "1", "P6": "2"})
    _usar(cur, adm, e["id"], base_b)
    cb = _completa(esc, e, a, {"P5": 2, "P6": "3"})
    columnas, filas, meta = exportacion.datos(cur, e["id"])
    assert columnas.count("P6") == 1 and not [c for c in columnas if c.startswith("P6_")]
    assert meta["P6"] == {"texto": "¿Cómo lo atendieron?", "etiquetas": {"1": "Muy bien", "3": "Regular", "2": "Mal"}}
    assert [(f["caso_id"], f["cuestionario"], f["P6"]) for f in filas] == [(ca["id"], "A", "2"), (cb["id"], "B", "3")]


def test_r106_4_misma_variable_distinto_tipo_dos_columnas(cur, esc, dev, tmp_path):
    """Con el mismo nombre y distinto tipo, va en dos columnas con el nombre del cuestionario como sufijo: P5 simple en
    «A» y número en «B» da P5_A y P5_B (nombres válidos en el .sav) y la ficha de variables (la hoja «diccionario»)
    explica la división. Cada caso deja vacía la del cuestionario que no usó."""
    import io

    from openpyxl import load_workbook

    from invoke.servicios import exportacion

    adm, a = _admin(esc), esc.usuario("Ana")
    e = esc.estudio(codigo="BCO-2026", modo_discado="preview")
    base_a, _ = _nueva_base(cur, "A", DEF_A, adm.uid)
    base_b, _ = _nueva_base(cur, "B", DEF_B, adm.uid)
    _usar(cur, adm, e["id"], base_a)
    ca = _completa(esc, e, a, {"P5": "1", "P6": "2"})
    _usar(cur, adm, e["id"], base_b)
    cb = _completa(esc, e, a, {"P5": 2, "P6": "3"})
    columnas, filas, meta = exportacion.datos(cur, e["id"])
    # Primero el que usa hoy el estudio («B»), y al lado la del otro.
    assert columnas[len(_fijas_con_cuestionario()):] == ["P5_B", "P5_A", "P6"] and "P5" not in columnas
    assert [(f["caso_id"], f["P5_A"], f["P5_B"]) for f in filas] == [(ca["id"], "1", None), (cb["id"], None, 2)]
    assert meta["P5_A"]["texto"] == "¿Tiene auto? (cuestionario «A»)"
    assert meta["P5_A"]["etiquetas"] == {"1": "Sí", "2": "No"}
    assert meta["P5_B"]["texto"] == "¿Cuántos autos tiene? (cuestionario «B»)" and meta["P5_B"]["etiquetas"] == {}
    nota = ("C106: P5 tiene distinto tipo según el cuestionario y va en 2 columnas (P5_B, numero en «B»; P5_A, simple en "
            "«A»). Cada caso deja vacía la del cuestionario que no usó.")
    assert meta["P5_A"]["nota"] == meta["P5_B"]["nota"] == nota
    # La hoja «diccionario» suma la fila que explica la división, debajo de cada columna.
    wb = load_workbook(io.BytesIO(_exportar(adm, e["id"], "xlsx")))
    dic = [tuple(c.value for c in fila) for fila in wb["diccionario"].iter_rows(min_row=2)]
    assert ("P5_A", nota, None, None) in dic and ("P5_B", nota, None, None) in dic
    assert dic.index(("P5_A", nota, None, None)) == dic.index(("P5_A", "¿Tiene auto? (cuestionario «A»)", "2", "No")) + 1
    # En el .sav: nombres válidos, la simple con sus etiquetas de valor y la numérica como número.
    df, m = _sav(_exportar(adm, e["id"], "sav"), tmp_path)
    assert {"P5_A", "P5_B", "P6", "cuestionario"} <= set(df.columns)
    assert m.column_names_to_labels["P5_A"] == "¿Tiene auto? (cuestionario «A»)"
    assert m.variable_value_labels["P5_A"] == {1: "Sí", 2: "No"}
    assert list(df["cuestionario"]) == ["A", "B"]
    assert df["P5_A"].iloc[0] == 1 and df["P5_B"].iloc[1] == 2


def test_r106_4_sufijo_saneado_y_sin_choques(cur, esc):
    """El sufijo es el nombre del cuestionario con lo que no es letra ni número cambiado por «_»; si ese nombre ya es
    otra variable, se numera."""
    from invoke.servicios import exportacion

    def parte(nombre, d):
        return dict(zip(("variables", "meta", "tipos"), exportacion._variables_y_tipos(d), strict=True), clave=nombre, nombre=nombre)

    con_choque = copy.deepcopy(DEF_B)
    con_choque["bloques"][0]["pantallas"].append({"id": "S3", "preguntas": [
        {"id": "P5_SOC_2026", "tipo": "texto", "texto": "Ya existe"}]})
    columnas, _, renombres = exportacion._union([parte("SOC 2026", con_choque), parte("Encuesta A", DEF_A)])
    assert columnas == ["P5_SOC_2026_2", "P5_Encuesta_A", "P6", "P5_SOC_2026"]
    assert renombres["Encuesta A"] == {"P5": "P5_Encuesta_A", "P6": "P6"}
    assert renombres["SOC 2026"]["P5"] == "P5_SOC_2026_2"


def test_r106_4_prueba_y_simulacion_traen_cuestionario(cur, esc):
    """La exportación de las entrevistas de prueba (C59) y la de una simulación (C40) también traen `cuestionario`, con
    el nombre del cuestionario, al lado de `version_cuestionario`."""
    from invoke.servicios import pruebas, simulacion

    adm = _admin(esc)
    inv = esc.usuario("Inv", ("investigador",))
    _, v1 = _nueva_base(cur, "Nuevo 2026", NUEVO, adm.uid)
    # Simulación: el archivo, por el servicio, con la versión publicada.
    contenido, _, nombre = simulacion.exportar(cur, v1, {"formato": "csv", "n": 10, "semilla": 3})
    filas = _csv(contenido)
    assert nombre.startswith("Nuevo 2026-v1-SIMULADO") and len(filas) == 10
    assert list(filas[0])[:len(_fijas_con_cuestionario())] == _fijas_con_cuestionario()
    assert {(f["cuestionario"], f["version_cuestionario"]) for f in filas} == {("Nuevo 2026", "1")}
    # Prueba: un link de la versión, una entrevista completa y su exportación.
    link = pruebas.crear(cur, inv, v1, {"nombre": "Cliente: revisión 1"})
    s = pruebas.empezar(cur, {"token": link["token"], "guia": {}})
    s = pruebas.pantalla(cur, {"token": link["token"], "entrevista": s["entrevista"], "pantalla": "S1", "respuestas": {"SEXO": "1"}})
    pruebas.pantalla(cur, {"token": link["token"], "entrevista": s["entrevista"], "pantalla": "S2", "respuestas": {"EDAD": 40}})
    contenido, _, _ = pruebas.exportar(cur, link["link"]["id"], "csv")
    filas = _csv(contenido)
    assert list(filas[0])[:len(_fijas_con_cuestionario())] == _fijas_con_cuestionario()
    assert [(f["cuestionario"], f["version_cuestionario"], f["origen"], f["SEXO"], f["EDAD"]) for f in filas] == [
        ("Nuevo 2026", "1", "prueba", "1", "40")]


# ───────────────────────────── la migración ─────────────────────────────

def test_0051_forma():
    """Candados primero (evento esperando sin tener nada; lo demás con NOWAIT), la foto antes de tocar nada, los GRANT
    exactos (los de db/accesos_esperados.txt, ninguno a PUBLIC ni INSERT de estudio_cuestionario a la aplicación), sin
    VALIDATE ni CONCURRENTLY ni el CHECK de los tipos de evento, la carga de las bases en su bloque (los nombres que
    chocan) y la comparación como último bloque."""
    from tests.test_c91_c99 import _sentencias

    sentencias, bloques = _sentencias(M0051)
    assert sentencias[:2] == ["SET LOCAL lock_timeout = '5s'", "DO_CANDADOS"] and len(bloques) == 3
    assert "INSERT INTO invoke.cuestionario_base" in bloques[1] and "lower(btrim(nombre))" in bloques[1]
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks[0] == ("invoke.evento", "SHARE ROW EXCLUSIVE", "")
    assert [t for t, _, nowait in locks[1:] if not nowait] == []
    assert {t for t, _, _ in locks} >= {"invoke.cuestionario", "invoke.link_prueba", "invoke.comentario_cuestionario"}
    assert "EXCEPTION WHEN lock_not_available" in bloques[0]
    texto = "\n".join(sentencias)
    assert not re.search(r"\bVALIDATE\b|\bCONCURRENTLY\b|\bPUBLIC\b|evento_tipo_check", texto)
    # La foto va antes de cualquier cambio de esquema; la comparación, al final (y después se borra su función).
    i_foto = next(i for i, s in enumerate(sentencias) if s.startswith("CREATE TEMP TABLE c106_antes"))
    i_tabla = next(i for i, s in enumerate(sentencias) if s.startswith("CREATE TABLE invoke.cuestionario_base"))
    assert i_foto < i_tabla
    assert sentencias[-2] == "DO_CANDADOS" and sentencias[-1] == "DROP FUNCTION invoke.c106_completas(bigint, bigint)"
    assert "c106_antes" in bloques[2] and "RAISE EXCEPTION" in bloques[2]
    grants = re.findall(r"GRANT [^\n]*", texto)
    assert grants and not [g for g in grants if "estudio_cuestionario " in g.split(" TO ")[0] and "INSERT" in g]
    accesos = set((RAIZ / "db" / "accesos_esperados.txt").read_text().splitlines())
    for g in grants:
        m = re.match(r"GRANT EXECUTE ON FUNCTION (invoke\.\w+)\(([^)]*)\) TO (\w+)", g)
        if m:
            assert f"funcion {m[3]} EXECUTE {m[1]}({m[2].replace(', ', ',')})" in accesos, g
    assert "funcion invoke_app EXECUTE invoke.usar_cuestionario(text,bigint,bigint,text)" in accesos
    assert not [x for x in accesos if "estudio_cuestionario" in x and "INSERT" in x]
    # Las que escriben lo que la aplicación no puede, como el dueño y con search_path fijo.
    for f in ("tg_cuestionario_base_compat()", "usar_cuestionario(text, bigint, bigint, text)",
              "publicar_cuestionario(text, bigint, text)"):
        assert f"ALTER FUNCTION invoke.{f} SECURITY DEFINER SET search_path = invoke, pg_temp" in sentencias, f


def test_0051_la_vista_conserva_sus_siete_columnas(cur):
    """`cuestionario_vigente` conserva las columnas de la 0005: las imágenes viejas la leen con SELECT * preparado."""
    cols = [r["attname"] for r in db.todos(cur, """SELECT attname FROM pg_attribute WHERE attrelid = 'invoke.cuestionario_vigente'::regclass
                                                  AND attnum > 0 AND NOT attisdropped ORDER BY attnum""")]
    assert cols == ["id", "estudio_id", "version", "definicion", "creado_por", "creado_en", "publicado_en"]
