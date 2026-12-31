"""C105 (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md).

Un test por criterio de aceptación, con el número del requisito y los ejemplos de la especificación. Lo que es regla
vive en la base (migración 0050): el principal (`invoke.telefono.principal`, uno por caso), qué número se disca
(`invoke.telefono_a_discar` sobre `invoke.telefonos_discables`) y «Agregar teléfono»
(`invoke.agregar_telefono_del_puesto`); la carga de guía, la estación y la administración le preguntan. La parte del
navegador está en tests/js/c105.test.mjs. Secciones por requisito.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import uuid
from datetime import timedelta

import psycopg
import pytest

from invoke import api, db
from invoke.dominio import telefonia as telefonia_dominio
from invoke.dominio.cuestionario import COMPLETA
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import agendas, estacion, estudios, muestra, supervision, telefonia

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGRACIONES = RAIZ / "db" / "migrations"
M0050 = next(MIGRACIONES.glob("0050_*.sql"))

# El ejemplo de R105.1: una guía con `telefono` y `telefono2`.
GUIA = "identificador,telefono,telefono2\nA,099111222,099333444\n"
MAPEO_TELEFONO2 = {"identificador": {"destino": "reservada", "reservada": "identificador"},
                   "telefono": {"destino": "telefono"},
                   "telefono2": {"destino": "telefono", "principal": True}}
CELULARES_Y_FIJO = ["celular", "gratuito", "tarifado", "corto"]   # los predeterminados sin «fijo»


# ─────────────────────────── ayudas ───────────────────────────

def _admin(esc, nombre="Adm"):
    return esc.usuario(nombre, roles=("administrador",))


def _como_superusuario(cur):
    """RESET ROLE dentro de un bloque: la fixture trabaja como invoke_app."""
    class _Ctx:
        def __enter__(self):
            cur.execute("RESET ROLE")

        def __exit__(self, *_):
            cur.execute("SET ROLE invoke_app")
    return _Ctx()


def _a_lista_negra(cur, numero):
    with _como_superusuario(cur):
        cur.execute("INSERT INTO invoke.lista_negra (numero_normalizado) VALUES (invoke.normalizar_telefono(%s))", (numero,))


def _telefonos(cur, caso_id):
    return db.todos(cur, """SELECT id, numero, numero_normalizado, orden, principal, agregado_por FROM invoke.telefono
                            WHERE caso_id = %s ORDER BY orden, id""", (caso_id,))


def _caso_con(esc, e, principal, *secundarios):
    """Un caso con su principal (el primer teléfono que entra) y sus secundarios, en ese orden."""
    c = esc.caso(e, telefono=principal)
    for i, n in enumerate(secundarios, start=2):
        esc.cur.execute("INSERT INTO invoke.telefono (caso_id, estudio_id, numero, orden) VALUES (%s, %s, %s, %s)",
                        (c["id"], e["id"], n, i))
    return c


def _a_discar(cur, caso_id, pacer=False):
    return db.uno(cur, "SELECT (invoke.telefono_a_discar(%s, %s)).numero_normalizado AS n", (caso_id, pacer))["n"]


def _en_mano(esc, u, e, caso):
    """El caso asignado al encuestador, sin llamada."""
    if esc.estado(u)["estado"] == "desconectado":
        esc.sesion(u, e)
    db.evento(esc.cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    return caso


def _409(fn, patron=""):
    with pytest.raises(ErrorHttp) as err:
        fn()
    assert err.value.estado == 409, err.value.mensaje
    assert patron in err.value.mensaje, err.value.mensaje
    return err.value


def _pedir(metodo, ruta, uid, cuerpo=None):
    r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo)


def _control_un_principal(cur, estudio_id):
    """Casos del estudio con más de un principal o con teléfonos y ninguno: tiene que dar cero."""
    return db.uno(cur, """SELECT count(*) AS n FROM (SELECT caso_id FROM invoke.telefono WHERE estudio_id = %s
                          GROUP BY caso_id HAVING count(*) FILTER (WHERE principal) <> 1) x""", (estudio_id,))["n"]


# ═════════════════════════════ R105.1 principal y secundarios ═════════════════════════════

def test_r105_1_guia_con_telefono2_principal(cur, esc):
    """Una guía con `telefono` y `telefono2`, eligiendo `telefono2` como principal, carga casos con `telefono2`
    principal y `telefono` secundario."""
    e = esc.estudio()
    adm = _admin(esc)
    r = muestra.cargar_guia(cur, e["id"], "g", GUIA, adm.uid, semilla=1, mapeo=MAPEO_TELEFONO2)
    assert r["casos"] == 1 and r["principal"] == "telefono2" and r["sin_principal"] == 0
    caso = db.uno(cur, "SELECT id FROM invoke.caso WHERE guia_id = %s AND identificador = 'A'", (r["guia_id"],))["id"]
    assert [(t["numero"], t["orden"], t["principal"]) for t in _telefonos(cur, caso)] == [
        ("099333444", 1, True), ("099111222", 2, False)]
    # El hecho de la carga dice cuál fue la principal.
    ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'muestra_cargada' AND estudio_id = %s", (e["id"],))["datos"]
    assert ev["mapeo"]["telefono2"] == {"destino": "telefono", "principal": True}
    assert ev["mapeo"]["telefono"] == {"destino": "telefono"}
    # Y lo que se disca es el principal.
    assert _a_discar(cur, caso) == "99333444"


def test_r105_1_por_defecto_la_primera_columna_de_telefono(cur, esc):
    e = esc.estudio()
    adm = _admin(esc)
    an = muestra.analizar_guia(cur, GUIA, estudio_id=e["id"])
    assert an["principal_sugerido"] == "telefono"
    # Sin mapeo (lo de siempre) y con un mapeo que no marca ninguna: «telefono» es la principal.
    r1 = muestra.cargar_guia(cur, e["id"], "sin mapeo", GUIA, adm.uid, semilla=1)
    sin_marca = {k: {kk: vv for kk, vv in v.items() if kk != "principal"} for k, v in MAPEO_TELEFONO2.items()}
    r2 = muestra.cargar_guia(cur, e["id"], "sin marca", GUIA.replace("A,", "B,"), adm.uid, semilla=1, mapeo=sin_marca)
    for r in (r1, r2):
        assert r["principal"] == "telefono"
        caso = db.uno(cur, "SELECT id FROM invoke.caso WHERE guia_id = %s", (r["guia_id"],))["id"]
        assert [(t["numero"], t["principal"]) for t in _telefonos(cur, caso)] == [("099111222", True), ("099333444", False)]
    # La revisión lo dice antes de confirmar.
    rev = muestra.analizar_guia(cur, GUIA, sin_marca, estudio_id=e["id"])["revision"]
    assert rev["principal"] == {"columna": "telefono", "sin_principal": {"total": 0, "ejemplos": []}}


def test_r105_1_mapeo_con_dos_principales_o_principal_no_telefono_es_400(cur, esc):
    e = esc.estudio()
    dos = {**MAPEO_TELEFONO2, "telefono": {"destino": "telefono", "principal": True}}
    no_tel = {**MAPEO_TELEFONO2, "identificador": {"destino": "reservada", "reservada": "identificador", "principal": True}}
    for mapeo, texto in ((dos, "solo una columna de teléfono es la principal"),
                         (no_tel, "la columna «identificador» no es de teléfono: no puede ser la principal")):
        for fn in (lambda: muestra.analizar_guia(cur, GUIA, mapeo, estudio_id=e["id"]),
                   lambda: muestra.cargar_guia(cur, e["id"], "g", GUIA, "adm", semilla=1, mapeo=mapeo)):
            with pytest.raises(ErrorHttp) as err:
                fn()
            assert err.value.estado == 400 and texto in err.value.mensaje
    assert not db.uno(cur, "SELECT 1 FROM invoke.guia WHERE estudio_id = %s AND nombre = 'g'", (e["id"],))


def test_r105_1_linea_sin_principal_hace_de_principal_el_primer_secundario(cur, esc):
    """`telefono2` es la principal: en una línea viene vacío y en otra no se carga (911 está prohibido). Hace de principal
    el primer secundario que se carga, y la revisión y el resumen lo cuentan (es un dato, no un problema)."""
    e = esc.estudio()
    csv = "identificador,telefono,telefono2\nA,099111222,099333444\nB,098111222,\nC,097111222,911\n"
    rev = muestra.analizar_guia(cur, csv, MAPEO_TELEFONO2, estudio_id=e["id"])["revision"]
    assert rev["principal"]["columna"] == "telefono2"
    assert rev["principal"]["sin_principal"] == {"total": 2, "ejemplos": [{"linea": 3, "numero": ""}, {"linea": 4, "numero": "911"}]}
    r = muestra.cargar_guia(cur, e["id"], "g", csv, "adm", semilla=1, mapeo=MAPEO_TELEFONO2)
    assert r["casos"] == 3 and r["sin_principal"] == 2 and r["revision"]["sin_principal"] == 2
    por_id = {c["identificador"]: c["id"] for c in db.todos(cur, "SELECT id, identificador FROM invoke.caso WHERE guia_id = %s",
                                                              (r["guia_id"],))}
    assert [(t["numero"], t["principal"]) for t in _telefonos(cur, por_id["A"])] == [("099333444", True), ("099111222", False)]
    assert [(t["numero"], t["principal"]) for t in _telefonos(cur, por_id["B"])] == [("098111222", True)]
    assert [(t["numero"], t["principal"]) for t in _telefonos(cur, por_id["C"])] == [("097111222", True)]
    assert _control_un_principal(cur, e["id"]) == 0


def test_r105_1_hay_exactamente_un_principal(cur, esc):
    e = esc.estudio(fuera_marco_habilitado=True)
    a = esc.usuario()
    # agregar_telefono: el primero del caso es el principal (esc.caso), los que se agregan, secundarios.
    c = esc.caso(e, telefono="099 100 001")
    nuevo = db.uno(cur, "SELECT invoke.agregar_telefono(%s, '099 100 002', %s) AS id", (c["id"], a.uid))["id"]
    assert [(t["id"], t["principal"]) for t in _telefonos(cur, c["id"])] == [(c["telefono_id"], True), (nuevo, False)]
    # crear_caso_fuera_de_marco: su único teléfono es el principal.
    derivado = db.uno(cur, "SELECT invoke.crear_caso_fuera_de_marco(%s, '099 100 003', 'derivado', %s, 'colega') AS id",
                      (c["id"], a.uid))["id"]
    assert [t["principal"] for t in _telefonos(cur, derivado)] == [True]
    # Varias filas en una sola sentencia: una sola principal, la primera.
    otro = db.uno(cur, "INSERT INTO invoke.caso (estudio_id, guia_id) VALUES (%s, %s) RETURNING id", (e["id"], e["guia_id"]))["id"]
    cur.execute("""INSERT INTO invoke.telefono (caso_id, estudio_id, numero, orden)
                   VALUES (%(c)s, %(e)s, '099 100 004', 1), (%(c)s, %(e)s, '099 100 005', 2), (%(c)s, %(e)s, '099 100 006', 3)""",
                {"c": otro, "e": e["id"]})
    assert [(t["numero"], t["principal"]) for t in _telefonos(cur, otro)] == [
        ("099 100 004", True), ("099 100 005", False), ("099 100 006", False)]
    # Pedir otro principal en un caso que ya tiene uno se rechaza.
    with pytest.raises(psycopg.errors.UniqueViolation, match="ya tiene un teléfono principal"), cur.connection.transaction():
        cur.execute("INSERT INTO invoke.telefono (caso_id, estudio_id, numero, principal) VALUES (%s, %s, '099 100 007', true)",
                    (c["id"], e["id"]))
    # La aplicación no cambia el principal de un teléfono (ni lo borra): no tiene UPDATE ni DELETE.
    with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
        cur.execute("UPDATE invoke.telefono SET principal = NOT principal WHERE caso_id = %s", (c["id"],))
    # El control: ningún caso con más de un principal ni con teléfonos y ninguno.
    assert _control_un_principal(cur, e["id"]) == 0


def test_r105_1_la_migracion_marca_el_de_orden_1():
    """Una base en 0049 con casos ya cargados: empates en orden 1 (como la semilla), uno agregado en una llamada, uno
    cargado con el de orden 1 después del de orden 2, y un principal de la guía que después entró en la lista de números
    prohibidos. Después de la 0050 cada caso con teléfonos tiene un solo principal: el de orden 1 (a igualdad, el de
    menor id), y `telefono_discable` sigue ahí, NOT VALID, con la definición de la 0021."""
    from migrar import migraciones
    from psycopg.rows import dict_row

    from tests.conftest import Escenario

    admin = os.environ.get("INVOKE_TEST_DSN")
    if not admin:
        pytest.skip("INVOKE_TEST_DSN no definido")
    nombre = f"invoke_c105_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre
    try:
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in migraciones():
                if r.name < M0050.name:
                    c.execute(r.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as cur:
                cur.execute("SET ROLE invoke_app")
                esc = Escenario(cur)
                e = esc.estudio()
                adm = _admin(esc)
                a = esc.usuario()
                empate = esc.caso(e, telefono="099 200 001")
                cur.execute("INSERT INTO invoke.telefono (caso_id, estudio_id, numero) VALUES (%s, %s, '099 200 002')",
                            (empate["id"], e["id"]))
                agregado = esc.caso(e, telefono="099 200 003")
                cur.execute("SELECT invoke.agregar_telefono(%s, '099 200 004', %s)", (agregado["id"], a.uid))
                al_reves = db.uno(cur, "INSERT INTO invoke.caso (estudio_id, guia_id) VALUES (%s, %s) RETURNING id",
                                  (e["id"], e["guia_id"]))["id"]
                cur.execute("""INSERT INTO invoke.telefono (caso_id, estudio_id, numero, orden)
                               VALUES (%s, %s, '099 200 005', 2), (%s, %s, '099 200 006', 1)""",
                            (al_reves, e["id"], al_reves, e["id"]))
                prohibido = esc.caso(e, telefono="0800 2000")
                cur.execute("INSERT INTO invoke.telefono (caso_id, estudio_id, numero, orden) VALUES (%s, %s, '099 200 007', 2)",
                            (prohibido["id"], e["id"]))
                telefonia.agregar_prohibido(cur, adm, {"numero": "0800 2000", "motivo": "Línea de denuncias"})
                sin_telefono = db.uno(cur, "INSERT INTO invoke.caso (estudio_id, guia_id) VALUES (%s, %s) RETURNING id",
                                      (e["id"], e["guia_id"]))["id"]
                # Antes de la 0050 la ficha ya rotula: hace de principal el de orden más bajo, como lo va a marcar la migración.
                assert [(t["numero"], t["principal"], t["discable"]) for t in muestra.telefonos_del_caso(cur, al_reves)] == [
                    ("099 200 006", True, None), ("099 200 005", False, None)]
                cur.execute("RESET ROLE")
                definicion = db.uno(cur, """SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint
                                            WHERE conname = 'telefono_discable'""")["d"]
            c.commit()
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(M0050.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as cur:
                principales = {r["caso_id"]: r["numero"] for r in db.todos(cur, """
                    SELECT caso_id, numero FROM invoke.telefono WHERE principal AND estudio_id = %s""", (e["id"],))}
                assert principales == {empate["id"]: "099 200 001", agregado["id"]: "099 200 003",
                                       al_reves: "099 200 006", prohibido["id"]: "0800 2000"}
                assert sin_telefono not in principales
                assert _control_un_principal(cur, e["id"]) == 0
                r = db.uno(cur, """SELECT convalidated, pg_get_constraintdef(oid) AS d FROM pg_constraint
                                   WHERE conname = 'telefono_discable' AND conrelid = 'invoke.telefono'::regclass""")
                assert r == {"convalidated": False, "d": definicion}
                assert definicion == "CHECK ((invoke.telefono_discable(numero_normalizado) IS NOT NULL)) NOT VALID"
                # Lo que se disca de ese caso es el secundario: el principal ya no se puede discar (R105.2).
                assert _a_discar(cur, prohibido["id"]) == "99200007"
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')


def test_r105_1_ficha_rotula_principal_y_secundarios(cur, esc):
    """La ficha del puesto y la de la sala: el principal primero, con `principal`, quién agregó cada secundario que no
    vino en la guía y si se puede discar. La búsqueda de la sala y la lista de no discables, con el mismo orden."""
    e = esc.estudio()
    a = esc.usuario("Ana")
    c = _caso_con(esc, e, "099 300 001", "099 300 002")
    cur.execute("SELECT invoke.agregar_telefono(%s, '099 300 003', %s)", (c["id"], a.uid))
    _a_lista_negra(cur, "099 300 002")
    f = muestra.ficha_caso(cur, c["id"])
    assert [(t["numero"], t["principal"], t["agregado_por_nombre"], t["discable"], t["bloqueado"]) for t in f["telefonos"]] == [
        ("099 300 001", True, None, True, False), ("099 300 002", False, None, False, True),
        ("099 300 003", False, a.nombre, True, False)]
    assert f["telefonos"] == muestra.telefonos_del_caso(cur, c["id"])
    # La sala: la búsqueda por teléfono.
    (fila,) = agendas.buscar(cur, e["id"], "099 300 003")
    assert [(t["numero"], t["principal"], t["agregado_por_nombre"]) for t in fila["telefonos"]] == [
        ("099 300 001", True, None), ("099 300 002", False, None), ("099 300 003", False, a.nombre)]
    # Y la lista de los que un encuestador devolvió por no discables.
    esc.sesion(a, e)
    db.evento(cur, "caso_asignado", caso_id=c["id"], participante_id=a.participante_id)
    db.evento(cur, "caso_liberado", caso_id=c["id"], participante_id=a.participante_id,
              datos={"motivo": "telefono_no_discable", "detalle": "no anda"})
    (nd,) = supervision.no_discables(cur, e["id"])
    assert [(t["numero"], t["principal"]) for t in nd["telefonos"]] == [
        ("099 300 001", True), ("099 300 002", False), ("099 300 003", False)]


# ═════════════════════════════ R105.2 qué número se disca ═════════════════════════════

@pytest.mark.parametrize("llamar_secundarios", [False, True])
def test_r105_2_principal_no_discable_lo_reemplaza_el_primer_secundario(cur, esc, llamar_secundarios):
    """Lista negra, número prohibido o tipo que el estudio no disca: el primer secundario discable hace de principal,
    con el parámetro prendido o apagado, para el puesto y para el pacer."""
    e = esc.estudio(llamar_secundarios=llamar_secundarios)
    adm = _admin(esc)
    negra = _caso_con(esc, e, "099 400 001", "099 400 002", "099 400 003")
    prohibido = _caso_con(esc, e, "0800 4000", "099 400 004", "099 400 005")
    fijo = _caso_con(esc, e, "2400 4000", "099 400 006", "099 400 007")
    sano = _caso_con(esc, e, "099 400 008", "099 400 009")
    _a_lista_negra(cur, "099 400 001")
    telefonia.agregar_prohibido(cur, adm, {"numero": "0800 4000", "motivo": "Línea de denuncias"})
    telefonia.fijar_tipos_de_estudio(cur, adm, e["id"], CELULARES_Y_FIJO)
    for pacer in (False, True):
        assert _a_discar(cur, negra["id"], pacer) == "99400002"
        assert _a_discar(cur, prohibido["id"], pacer) == "99400004"
        assert _a_discar(cur, fijo["id"], pacer) == "99400006"
        assert _a_discar(cur, sano["id"], pacer) == "99400008"
    # El orden de los que se pueden discar: el principal efectivo primero, después los secundarios por orden.
    assert [r["puesto"] for r in db.todos(cur, "SELECT * FROM invoke.telefonos_discables(%s)", (negra["id"],))] == [1, 2]
    # El 0800 no lo disca el discador automático: para el pacer, el principal efectivo es el celular.
    gratuito = _caso_con(esc, e, "0800 4001", "099 400 010")
    assert _a_discar(cur, gratuito["id"]) == "8004001"
    assert _a_discar(cur, gratuito["id"], True) == "99400010"


def test_r105_2_apagado_siempre_el_principal(cur, esc):
    """Con el parámetro apagado, el discador automático llama al principal en cada asignación: ya no rota al menos
    llamado. Tres vueltas del pacer, cada una con «6 No contesta», van las tres al principal."""
    e = esc.estudio(modo_discado="power", tope_intentos_caso=10, tope_intentos_franja=10)
    cur.execute("UPDATE invoke.regla_reintento SET espera_min = 0, ventana = 'cualquiera', tope = NULL "
                "WHERE estudio_id = %s AND codigo_telefono = 6", (e["id"],))
    c = _caso_con(esc, e, "099 500 001", "099 500 002")
    for _ in range(3):
        (r,) = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 1)", (e["id"],))
        assert (r["caso_id"], r["numero_normalizado"]) == (c["id"], "99500001")
        db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=r["llamada_id"], datos={"causa": 19})
        db.evento(cur, "disposicion_telefono", caso_id=c["id"], llamada_id=r["llamada_id"], autor="sistema",
                  datos={"codigo": 6})
    assert db.uno(cur, """SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'llamada_originada'
                          AND (datos ->> 'telefono_id')::bigint = %s""", (c["id"], c["telefono_id"]))["n"] == 3
    assert _a_discar(cur, c["id"]) == _a_discar(cur, c["id"], True) == "99500001"
    assert esc.caso_estado(c["id"])["intentos"] == 3


def test_r105_2_el_parametro_queda_en_estudio_modificado(cur, esc):
    e = esc.estudio()
    adm = _admin(esc)
    assert estudios.obtener(cur, e["id"])["llamar_secundarios"] is False, "apagado por defecto"
    r = estudios.actualizar(cur, e["id"], {"llamar_secundarios": True}, adm.uid)
    assert r["llamar_secundarios"] is True and r["recalculo_iniciado"] is None, "no mueve casos: no recalcula"
    ev = db.uno(cur, """SELECT autor, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado'
                        ORDER BY id DESC LIMIT 1""", (e["id"],))
    assert ev == {"autor": adm.uid, "datos": {"accion": "parametros", "cambios": {"llamar_secundarios": True}}}
    with pytest.raises(ErrorHttp) as err:
        estudios.actualizar(cur, e["id"], {"llamar_secundarios": "sí"}, adm.uid)
    assert err.value.estado == 400 and "prendido (true) o apagado (false)" in err.value.mensaje
    assert "llamar_secundarios" not in estudios.RECALCULABLES


# ═════════════════════════════ R105.3 la cadena de discado automático ═════════════════════════════
#
# Power y predictivo van por el pacer (`invoke.reservar_casos_pacer`) y los hechos de services/ari a mano: una llamada
# que no conecta termina (`llamada_finalizada`) y el sistema le pone la disposición, sin participante. Preview con
# disparo automático va por la estación (`siguiente`, `disparar`, `finalizar`).

def _estudio_cadena(esc, modo="power", **params):
    params.setdefault("tope_intentos_caso", 10)
    params.setdefault("tope_intentos_franja", 10)
    if modo == "preview_auto":
        return esc.estudio(modo_discado="preview", disparo_automatico=True, **params)
    return esc.estudio(modo_discado=modo, **params)


def _regla(cur, e, codigo, espera=0, tope=None, ventana="cualquiera"):
    cur.execute("UPDATE invoke.regla_reintento SET espera_min = %s, tope = %s, ventana = %s "
                "WHERE estudio_id = %s AND codigo_telefono = %s", (espera, tope, ventana, e["id"], codigo))


def _reservar(cur, e):
    """Una vuelta del pacer con lugar para una llamada: [(caso, número normalizado, llamada)]."""
    return [(r["caso_id"], r["numero_normalizado"], str(r["llamada_id"]))
            for r in db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 1)", (e["id"],))]


# Las causas Q.850 con que services/ari termina una llamada que no conectó (invoke/dominio/telefonia.py).
CAUSA = {3: 17, 6: 19, 7: 1, 8: 20}


def _sin_respuesta(cur, caso_id, llamada, codigo, participante_id=None):
    """Lo que escribe services/ari cuando la llamada no conecta: la llamada termina y el sistema pone la disposición."""
    db.evento(cur, "llamada_finalizada", caso_id=caso_id, llamada_id=llamada, participante_id=participante_id,
              datos={"causa": CAUSA.get(codigo)})
    return db.evento(cur, "disposicion_telefono", caso_id=caso_id, llamada_id=llamada, autor="sistema",
                     datos={"codigo": codigo, "automatica": True, "causa": CAUSA.get(codigo)})


def _atiende_una_persona(cur, caso_id, llamada):
    """El pacer: atiende una persona (el detector dice HUMAN) y la llamada pasa al encuestador disponible."""
    db.evento(cur, "llamada_atendida", caso_id=caso_id, llamada_id=llamada)
    db.evento(cur, "amd_resultado", caso_id=caso_id, llamada_id=llamada, datos={"resultado": "HUMAN"})
    return db.uno(cur, "SELECT invoke.tomar_participante_para(%s) AS p", (llamada,))["p"]


def _originadas(cur, caso_id):
    return db.todos(cur, """SELECT llamada_id::text AS llamada_id, participante_id, datos FROM invoke.evento
                            WHERE caso_id = %s AND tipo = 'llamada_originada' ORDER BY id""", (caso_id,))


def _disp(cur, llamada):
    return db.uno(cur, "SELECT id, ocurrido_en, datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_telefono'",
                  (llamada,))


def _abierta(cur, caso_id):
    return db.uno(cur, "SELECT invoke.eslabon_abierto(%s) AS e", (caso_id,))["e"]


def _accion_recalculo(cur, e, caso_id):
    """C100: qué haría un recálculo con la configuración vigente (la misma con la que se programó)."""
    return db.uno(cur, """SELECT accion FROM invoke.recalculo_objetivos(%s, invoke.config_recalculo(%s), now())
                          WHERE caso_id = %s""", (e["id"], e["id"], caso_id))


def _reconstruido_igual(cur, esc, caso_id):
    """reconstruir_caso_estado da la misma fila: desde la última foto (C100) y también desde cero, reaplicando todos
    los hechos con las marcas de la cadena."""
    vivo = esc.caso_estado(caso_id)
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso_id,))
        desde_foto = db.uno(cur, "SELECT * FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
        cur.execute("SET LOCAL session_replication_role = replica")
        cur.execute("DELETE FROM invoke.evento_resultado WHERE caso_id = %s", (caso_id,))
        cur.execute("SET LOCAL session_replication_role = origin")
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso_id,))
        desde_cero = db.uno(cur, "SELECT * FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
    sin_ultimo = lambda f: {k: v for k, v in f.items() if k != "ultimo_evento"}  # noqa: E731
    assert desde_foto == vivo
    assert sin_ultimo(desde_cero) == sin_ultimo(vivo)


@pytest.mark.parametrize("modo", ["power", "predictivo"])
def test_r105_3_principal_no_contesta_secundario_ocupado_el_segundo_contesta(cur, esc, modo):
    """Ejemplo: principal «6 No contesta», secundario 1 «3 Ocupado», secundario 2 contesta. Hay tres llamadas, el caso
    suma tres intentos y la entrevista sigue en la tercera. El pacer origina cada eslabón sin pasar por un encuestador
    y sin soltar el caso: un caso nuevo que compite en el pool espera."""
    e = _estudio_cadena(esc, modo, llamar_secundarios=True)
    a = esc.usuario()
    esc.sesion(a, e)
    c = _caso_con(esc, e, "099 101 001", "099 101 002", "099 101 003")
    antes = esc.caso_estado(c["id"])["disponible_desde"]
    ((caso, numero, l1),) = _reservar(cur, e)
    assert (caso, numero) == (c["id"], "99101001")
    otro = esc.caso(e, telefono="099 101 999")   # un caso fresco que compite en el pool
    _sin_respuesta(cur, c["id"], l1, 6)
    assert _disp(cur, l1)["datos"]["eslabon"] == {"raiz": l1, "n": 1, "por": "pacer", "sigue": True, "regla": 6}
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["asignado_a"], ce["disponible_desde"], ce["intentos"]) == ("pendiente", None, antes, 1)
    assert _abierta(cur, c["id"]) == {"raiz": l1, "n": 1, "por": "pacer"}
    assert _a_discar(cur, c["id"], True) == "99101002"
    ((caso, numero, l2),) = _reservar(cur, e)
    assert (caso, numero) == (c["id"], "99101002"), "el eslabón sale antes que el caso nuevo del pool"
    _sin_respuesta(cur, c["id"], l2, 3)
    assert _disp(cur, l2)["datos"]["eslabon"] == {"raiz": l1, "n": 2, "por": "pacer", "sigue": True, "regla": 6}
    ((caso, numero, l3),) = _reservar(cur, e)
    assert (caso, numero) == (c["id"], "99101003")
    assert _atiende_una_persona(cur, c["id"], l3) == a.participante_id
    estacion.calificar_encuesta(cur, a, {"caso_id": c["id"], "llamada_id": l3, "salida": "acepta"})
    orig = _originadas(cur, c["id"])
    assert [o["llamada_id"] for o in orig] == [l1, l2, l3]
    assert [o["datos"]["rol_telefono"] for o in orig] == ["principal", "secundario", "secundario"]
    assert [o["datos"]["eslabon"]["n"] for o in orig] == [1, 2, 3]
    assert orig[0]["datos"]["poblacion"] == "fresco" and all("poblacion" not in o["datos"] for o in orig[1:]), \
        "los eslabones no son una entrega del pool"
    assert all(o["participante_id"] is None for o in orig)
    ce = esc.caso_estado(c["id"])
    assert ce["intentos"] == 3 and ce["estado"] == "en_llamada" and ce["asignado_a"] == a.participante_id
    assert db.uno(cur, "SELECT llamada_id::text AS l FROM invoke.evento WHERE caso_id = %s AND tipo = 'encuesta_iniciada'",
                  (c["id"],))["l"] == l3
    assert _disp(cur, l3)["datos"]["eslabon"] == {"raiz": l1, "n": 3, "por": "pacer", "sigue": False}, \
        "contesta corta la cadena: sin regla"
    assert _abierta(cur, c["id"]) is None
    assert _originadas(cur, otro["id"]) == []
    _reconstruido_igual(cur, esc, c["id"])


def test_r105_3_principal_no_contesta_secundario_ocupado_el_segundo_contesta_preview_con_disparo(cur, esc):
    """El mismo ejemplo en preview con disparo automático: el caso sigue asignado al encuestador entre eslabón y
    eslabón, y el puesto pide cada llamada (`disparar`) cuando el sistema puso la disposición."""
    e = _estudio_cadena(esc, "preview_auto", llamar_secundarios=True)
    a = esc.usuario()
    esc.sesion(a, e)
    c = _caso_con(esc, e, "099 102 001", "099 102 002", "099 102 003")
    r = estacion.siguiente(cur, a)
    assert r["caso"]["id"] == c["id"] and r["caso"]["disparo"]["ok"]
    l1 = r["caso"]["disparo"]["llamada_id"]
    pid = a.participante_id
    _sin_respuesta(cur, c["id"], l1, 6, participante_id=pid)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["asignado_a"], ce["intentos"]) == ("asignado", pid, 1), "no suelta el caso"
    assert muestra.ficha_caso(cur, c["id"])["eslabon"] == {"raiz": l1, "n": 1, "por": "puesto"}
    assert estacion.caso_actual(cur, a)["id"] == c["id"]
    l2 = estacion.disparar(cur, a, c["id"])["llamada_id"]
    _sin_respuesta(cur, c["id"], l2, 3, participante_id=pid)
    assert esc.caso_estado(c["id"])["estado"] == "asignado"
    l3 = estacion.disparar(cur, a, c["id"])["llamada_id"]
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=l3, participante_id=pid)
    estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": l3, "codigo": 4})
    it = estacion.calificar_encuesta(cur, a, {"caso_id": c["id"], "llamada_id": l3, "salida": "acepta"})["intento"]
    assert it["encuesta_iniciada"] and it["en_curso"]
    orig = _originadas(cur, c["id"])
    assert [(o["llamada_id"], o["datos"]["numero_normalizado"], o["datos"]["disparo"], o["datos"]["eslabon"]["n"],
             o["datos"]["eslabon"]["por"]) for o in orig] == [
        (l1, "99102001", "automatico", 1, "puesto"), (l2, "99102002", "automatico", 2, "puesto"),
        (l3, "99102003", "automatico", 3, "puesto")]
    assert esc.caso_estado(c["id"])["intentos"] == 3
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado'",
                  (c["id"],))["n"] == 0
    _reconstruido_igual(cur, esc, c["id"])


@pytest.mark.parametrize("modo", ["power", "preview_auto"])
def test_r105_3_ocupado_y_no_contesta_reprograma_con_la_regla_de_ocupado(cur, esc, modo):
    """Ejemplo: principal «3 Ocupado», único secundario «6 No contesta». El caso suma dos intentos y se reprograma con
    la regla de Ocupado (la del principal), no con la de No contesta. Un recálculo con la misma configuración no lo
    toca (C100)."""
    e = _estudio_cadena(esc, modo, llamar_secundarios=True)
    _regla(cur, e, 3, espera=15)
    _regla(cur, e, 6, espera=120)
    a = esc.usuario()
    esc.sesion(a, e)
    c = _caso_con(esc, e, "099 103 001", "099 103 002")
    pid = a.participante_id if modo == "preview_auto" else None
    if modo == "power":
        ((_, _, l1),) = _reservar(cur, e)
    else:
        l1 = estacion.siguiente(cur, a)["caso"]["disparo"]["llamada_id"]
    _sin_respuesta(cur, c["id"], l1, 3, participante_id=pid)
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None, "a mitad de la cadena, el recálculo no lo mueve"
    if modo == "power":
        ((_, numero, l2),) = _reservar(cur, e)
        assert numero == "99103002"
    else:
        l2 = estacion.disparar(cur, a, c["id"])["llamada_id"]
    _sin_respuesta(cur, c["id"], l2, 6, participante_id=pid)
    d2 = _disp(cur, l2)
    assert d2["datos"]["eslabon"]["regla"] == 3 and d2["datos"]["eslabon"]["sigue"] is False
    ce = esc.caso_estado(c["id"])
    assert (ce["intentos"], ce["estado"], ce["asignado_a"]) == (2, "pendiente", None)
    assert ce["disponible_desde"] == d2["ocurrido_en"] + timedelta(minutes=15), "la espera de Ocupado, no la de No contesta"
    assert ce["intentos_por_disposicion"] == {"3": 1, "6": 1}, "cada llamada cuenta con su código"
    assert _abierta(cur, c["id"]) is None
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None
    if modo == "power":
        assert _reservar(cur, e) == [], "reprogramado: no se vuelve a discar enseguida"
    _reconstruido_igual(cur, esc, c["id"])


def test_r105_3_la_cadena_termina_con_el_tope_por_disposicion_del_principal(cur, esc):
    """El tope por disposición es el de la regla del principal y se mira cuando la cadena termina: a mitad de la
    cadena solo corta el tope por caso. Con Ocupado tope 1, principal 3 y secundario 6, se llama al secundario y el
    caso se cierra por tope de disposición. El recálculo con la misma configuración no lo reabre."""
    e = _estudio_cadena(esc, llamar_secundarios=True)
    _regla(cur, e, 3, espera=15, tope=1)
    c = _caso_con(esc, e, "099 104 001", "099 104 002")
    ((_, _, l1),) = _reservar(cur, e)
    _sin_respuesta(cur, c["id"], l1, 3)
    assert esc.caso_estado(c["id"])["estado"] == "pendiente"
    ((_, numero, l2),) = _reservar(cur, e)
    assert numero == "99104002"
    _sin_respuesta(cur, c["id"], l2, 6)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["intentos"]) == ("cerrado", "tope_disposicion", 2)
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None
    _reconstruido_igual(cur, esc, c["id"])


@pytest.mark.parametrize("modo", ["power", "preview_auto"])
def test_r105_3_tope_5_con_4_intentos_cierra_por_tope_sin_secundarios(cur, esc, modo):
    """Ejemplo: tope por caso 5, el caso lleva 4 intentos y tiene principal y dos secundarios. El principal no
    contesta: el caso llega a 5 y se cierra por tope sin llamar a los secundarios."""
    e = _estudio_cadena(esc, modo, tope_intentos_caso=5)
    _regla(cur, e, 6, espera=0)
    adm = _admin(esc)
    a = esc.usuario()
    esc.sesion(a, e)
    pid = a.participante_id if modo == "preview_auto" else None
    c = _caso_con(esc, e, "099 105 001", "099 105 002", "099 105 003")

    def un_intento():
        if modo == "power":
            ((_, _, ll),) = _reservar(cur, e)
        else:
            ll = estacion.siguiente(cur, a)["caso"]["disparo"]["llamada_id"]
        _sin_respuesta(cur, c["id"], ll, 6, participante_id=pid)
        return ll

    for _ in range(4):   # cuatro intentos con el parámetro apagado: van al principal
        un_intento()
    assert esc.caso_estado(c["id"])["intentos"] == 4
    estudios.actualizar(cur, e["id"], {"llamar_secundarios": True}, adm.uid)
    l5 = un_intento()
    assert _disp(cur, l5)["datos"]["eslabon"] == {"raiz": l5, "n": 1, "por": "pacer" if modo == "power" else "puesto",
                                                  "sigue": False, "regla": 6}
    ce = esc.caso_estado(c["id"])
    assert (ce["intentos"], ce["estado"], ce["motivo_cierre"]) == (5, "cerrado", "tope_intentos")
    assert db.uno(cur, "SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_cerrado'",
                  (c["id"],))["datos"] == {"motivo": "tope_intentos"}
    assert [o["datos"]["numero_normalizado"] for o in _originadas(cur, c["id"])] == ["99105001"] * 5, "ningún secundario"
    assert _abierta(cur, c["id"]) is None
    if modo == "power":
        assert _reservar(cur, e) == []
    else:
        assert estacion.siguiente(cur, a)["caso"] is None
    _reconstruido_igual(cur, esc, c["id"])


def test_r105_3_apagado_una_sola_llamada_al_principal_por_asignacion(cur, esc):
    """Con el parámetro apagado, un caso con secundarios hace una sola llamada al principal por asignación: en power
    el pacer no sigue con los secundarios, y en preview con disparo automático el caso se suelta."""
    e = _estudio_cadena(esc, "power")
    c = _caso_con(esc, e, "099 106 001", "099 106 002", "099 106 003")
    ((_, numero, l1),) = _reservar(cur, e)
    assert numero == "99106001"
    _sin_respuesta(cur, c["id"], l1, 6)
    assert "eslabon" not in _originadas(cur, c["id"])[0]["datos"] and "eslabon" not in _disp(cur, l1)["datos"]
    assert esc.caso_estado(c["id"])["estado"] == "pendiente" and _abierta(cur, c["id"]) is None
    assert _reservar(cur, e) == [], "reprogramado con la regla de No contesta: no hay otra llamada en esta asignación"
    assert len(_originadas(cur, c["id"])) == 1
    # Preview con disparo automático: el sistema pone 6 y el caso se va de la pantalla.
    e2 = _estudio_cadena(esc, "preview_auto")
    a = esc.usuario()
    esc.sesion(a, e2)
    c2 = _caso_con(esc, e2, "099 106 101", "099 106 102")
    l = estacion.siguiente(cur, a)["caso"]["disparo"]["llamada_id"]
    _sin_respuesta(cur, c2["id"], l, 6, participante_id=a.participante_id)
    assert esc.caso_estado(c2["id"])["asignado_a"] is None
    assert estacion.caso_actual(cur, a) is None
    with pytest.raises(ErrorHttp):
        estacion.disparar(cur, a, c2["id"])
    assert len(_originadas(cur, c2["id"])) == 1


def test_r105_3_secundario_en_lista_negra_se_saltea(cur, esc):
    """Un secundario en la lista negra o prohibido se saltea."""
    e = _estudio_cadena(esc, llamar_secundarios=True)
    adm = _admin(esc)
    c = _caso_con(esc, e, "099 107 001", "099 107 002", "0800 1070", "099 107 004")
    _a_lista_negra(cur, "099 107 002")
    telefonia.agregar_prohibido(cur, adm, {"numero": "0800 1070", "motivo": "Línea de denuncias"})
    ((_, _, l1),) = _reservar(cur, e)
    _sin_respuesta(cur, c["id"], l1, 7)
    ((_, numero, l2),) = _reservar(cur, e)
    assert numero == "99107004"
    _sin_respuesta(cur, c["id"], l2, 6)
    assert _disp(cur, l2)["datos"]["eslabon"]["sigue"] is False, "no quedan números discables"
    assert esc.caso_estado(c["id"])["estado"] == "pendiente"


@pytest.mark.parametrize("codigo", [30, 5])
def test_r105_3_otro_resultado_corta_la_cadena(cur, esc, codigo):
    """Cualquier otro resultado corta la cadena y el caso sigue su flujo normal: 30 Abandonada se reprograma con su
    propia regla; 5 No volver a llamar cierra el caso."""
    e = _estudio_cadena(esc, llamar_secundarios=True)
    _regla(cur, e, 30, espera=45)
    c = _caso_con(esc, e, "099 108 001", "099 108 002")
    ((_, _, l1),) = _reservar(cur, e)
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=l1, datos={"causa": 16})
    db.evento(cur, "disposicion_telefono", caso_id=c["id"], llamada_id=l1, autor="sistema",
              datos={"codigo": codigo, "automatica": True})
    d = _disp(cur, l1)
    assert d["datos"]["eslabon"] == {"raiz": l1, "n": 1, "por": "pacer", "sigue": False}
    assert _abierta(cur, c["id"]) is None and _reservar(cur, e) == []
    ce = esc.caso_estado(c["id"])
    if codigo == 30:
        assert ce["estado"] == "pendiente" and ce["disponible_desde"] == d["ocurrido_en"] + timedelta(minutes=45)
    else:
        assert (ce["estado"], ce["motivo_cierre"]) == ("cerrado", "disposicion_final")


def test_r105_3_9_del_encuestador_sigue_la_cadena(cur, esc):
    """La disposición la pone el encuestador (9 Contestador verificado, 8 Desconectado) o el sistema. En preview con
    disparo automático, finalizar no suelta el caso y sale la llamada al siguiente número. Si la línea todavía está
    abierta, el disparo espera a que termine (el puesto lo vuelve a pedir)."""
    e = _estudio_cadena(esc, "preview_auto", llamar_secundarios=True)
    a = esc.usuario()
    esc.sesion(a, e)
    pid = a.participante_id
    c = _caso_con(esc, e, "099 109 001", "099 109 002", "099 109 003")
    l1 = estacion.siguiente(cur, a)["caso"]["disparo"]["llamada_id"]
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=l1, participante_id=pid)
    r = estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": l1, "codigo": 9})
    assert r["caso"]["id"] == c["id"] and r["caso"]["eslabon"] == {"raiz": l1, "n": 1, "por": "puesto"}
    assert r["caso"]["disparo"] == {"ok": False, "motivo": "ya hay una llamada en curso", "reintentar": True,
                                    "llamada_en_curso": True}
    assert esc.caso_estado(c["id"])["asignado_a"] == pid
    # Mientras la línea no terminó, el disparo dice por qué (y el puesto reintenta).
    err = _409(lambda: estacion.disparar(cur, a, c["id"]), "ya hay una llamada en curso")
    assert err.detalle == {"motivo": "llamada_en_curso"}
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=l1, participante_id=pid, datos={"causa": 16})
    l2 = estacion.disparar(cur, a, c["id"])["llamada_id"]
    assert _originadas(cur, c["id"])[1]["datos"]["numero_normalizado"] == "99109002"
    # 8 con la línea ya terminada: el disparo sale en el mismo finalizar.
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=l2, participante_id=pid)
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=l2, participante_id=pid, datos={"causa": 16})
    r = estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": l2, "codigo": 8})
    assert r["caso"]["disparo"]["ok"] and r["caso"]["disparo"]["numero"] == "099 109 003"
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado'",
                  (c["id"],))["n"] == 0
    assert esc.caso_estado(c["id"])["intentos"] == 2
    assert [_disp(cur, ll)["datos"]["eslabon"]["regla"] for ll in (l1, l2)] == [9, 9]


def test_r105_3_31_amd_en_predictivo(cur, esc):
    """31 Contestador detectado (AMD) en predictivo: el pacer sigue con el secundario."""
    e = _estudio_cadena(esc, "predictivo", llamar_secundarios=True)
    c = _caso_con(esc, e, "099 110 001", "099 110 002")
    ((_, _, l1),) = _reservar(cur, e)
    db.evento(cur, "llamada_atendida", caso_id=c["id"], llamada_id=l1)
    db.evento(cur, "amd_resultado", caso_id=c["id"], llamada_id=l1, datos={"resultado": "MACHINE"})
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=l1, datos={"causa": 16})
    db.evento(cur, "disposicion_telefono", caso_id=c["id"], llamada_id=l1, autor="sistema",
              datos={"codigo": telefonia_dominio.disposicion_por_fin(atendida=True, conectada=False, amd="MACHINE",
                                                                     causa=16, abandonada=False,
                                                                     con_falla_de_red=True), "automatica": True})
    assert _disp(cur, l1)["datos"]["codigo"] == 31 and _disp(cur, l1)["datos"]["eslabon"]["sigue"] is True
    ((caso, numero, _),) = _reservar(cur, e)
    assert (caso, numero) == (c["id"], "99110002")


def test_r105_3_eslabon_dentro_del_tope_global(cur, esc):
    """En predictivo, el pacer origina la llamada siguiente dentro del tope global de llamadas simultáneas (C90): con el
    tope lleno no sale, el rechazo se cuenta y el caso queda con la cadena abierta para la vuelta siguiente."""
    from tests.test_c90 import _abiertas, _base, _fijar

    e = _estudio_cadena(esc, "predictivo", llamar_secundarios=True)
    adm = _admin(esc)
    c = _caso_con(esc, e, "099 111 001", "099 111 002")
    ((_, _, l1),) = _reservar(cur, e)
    _sin_respuesta(cur, c["id"], l1, 6)
    _abiertas(cur, esc, _estudio_cadena(esc, "predictivo"), 1)   # otra llamada en curso, de otro estudio
    _fijar(cur, adm.uid, "max_llamadas_simultaneas", _base(cur))
    with _como_superusuario(cur):
        rechazos = db.uno(cur, "SELECT count(*) AS n FROM invoke.rechazo_por_tope")["n"]
    assert _reservar(cur, e) == []
    with _como_superusuario(cur):
        assert db.uno(cur, "SELECT count(*) AS n FROM invoke.rechazo_por_tope")["n"] == rechazos + 1
    assert esc.caso_estado(c["id"])["estado"] == "pendiente" and _abierta(cur, c["id"])["n"] == 1
    _fijar(cur, adm.uid, "max_llamadas_simultaneas", _base(cur) + 1)
    ((caso, numero, _),) = _reservar(cur, e)
    assert (caso, numero) == (c["id"], "99111002")


def test_r105_3_eslabon_descartado_se_vuelve_a_discar(cur, esc):
    """El pacer descarta un eslabón (la sala se vació antes de que atiendan): no fue un intento, la cadena sigue abierta
    y la vuelta siguiente vuelve a discar el mismo número."""
    e = _estudio_cadena(esc, llamar_secundarios=True)
    c = _caso_con(esc, e, "099 112 001", "099 112 002", "099 112 003")
    ((_, _, l1),) = _reservar(cur, e)
    _sin_respuesta(cur, c["id"], l1, 6)
    ((_, numero, l2),) = _reservar(cur, e)
    assert numero == "99112002"
    db.evento(cur, "llamada_descartada", caso_id=c["id"], llamada_id=l2)
    assert esc.caso_estado(c["id"])["estado"] == "pendiente" and esc.caso_estado(c["id"])["intentos"] == 1
    ((_, numero, l3),) = _reservar(cur, e)
    assert numero == "99112002"
    assert _originadas(cur, c["id"])[2]["datos"]["eslabon"] == {"raiz": l1, "n": 2, "por": "pacer"}
    _sin_respuesta(cur, c["id"], l3, 6)
    ((_, numero, _),) = _reservar(cur, e)
    assert numero == "99112003"


def test_r105_3_el_discado_automatico_no_puede_saltear_el_eslabon(cur, esc):
    """La base exige que el eslabón vaya al número que toca (regla 3): otra llamada automática con la cadena abierta se
    rechaza."""
    e = _estudio_cadena(esc, llamar_secundarios=True)
    c = _caso_con(esc, e, "099 113 001", "099 113 002", "099 113 003")
    ((_, _, l1),) = _reservar(cur, e)
    _sin_respuesta(cur, c["id"], l1, 6)
    tercero = _telefonos(cur, c["id"])[2]
    with pytest.raises(psycopg.errors.RaiseException, match="sigue por otro teléfono"), cur.connection.transaction():
        db.evento(cur, "llamada_originada", caso_id=c["id"], llamada_id=str(uuid.uuid4()),
                  datos={"telefono_id": tercero["id"], "numero": tercero["numero"], "modo": "power", "tipo": "encuesta"})


def test_r105_3_parametro_cambiado_a_mitad_rige_en_la_proxima_asignacion(cur, esc):
    """Cambiar el parámetro rige desde la próxima asignación: apagarlo a mitad de una cadena no la corta, y prenderlo
    con la llamada al principal en curso no la empieza."""
    e = _estudio_cadena(esc, llamar_secundarios=True)
    _regla(cur, e, 6, espera=0)
    adm = _admin(esc)
    c = _caso_con(esc, e, "099 114 001", "099 114 002")
    ((_, _, l1),) = _reservar(cur, e)
    _sin_respuesta(cur, c["id"], l1, 6)
    estudios.actualizar(cur, e["id"], {"llamar_secundarios": False}, adm.uid)
    ((_, numero, l2),) = _reservar(cur, e)
    assert numero == "99114002", "la asignación en curso sigue con su cadena"
    _sin_respuesta(cur, c["id"], l2, 6)
    ((_, numero, l3),) = _reservar(cur, e)
    assert numero == "99114001" and "eslabon" not in _originadas(cur, c["id"])[2]["datos"], "la próxima, apagado"
    estudios.actualizar(cur, e["id"], {"llamar_secundarios": True}, adm.uid)
    _sin_respuesta(cur, c["id"], l3, 6)
    assert "eslabon" not in _disp(cur, l3)["datos"] and _abierta(cur, c["id"]) is None
    ((_, numero, _),) = _reservar(cur, e)
    assert numero == "99114001" and _originadas(cur, c["id"])[3]["datos"]["eslabon"]["n"] == 1


def _liberado(cur, caso_id):
    return db.uno(cur, """SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado'
                          ORDER BY id DESC LIMIT 1""", (caso_id,))["datos"]


@pytest.mark.parametrize("salida", ["cerrar_sesion", "saltar_caso"])
@pytest.mark.parametrize("prendido_despues", [False, True])
def test_r105_3_apagado_una_sola_llamada_al_principal_por_asignacion_aunque_quede_una_cadena(cur, esc, salida,
                                                                                            prendido_despues):
    """«Con el parámetro apagado, un caso con secundarios hace una sola llamada al principal por asignación» y el
    parámetro «rige desde la próxima asignación»: una cadena vive dentro de su asignación. En preview con disparo
    automático el principal (099 202 001) no contesta y el encuestador suelta el caso con la cadena abierta (cierra la
    sesión o lo devuelve a la cola). La cadena termina ahí: el caso se reprograma con la regla del principal y la
    próxima asignación, de otro encuestador, empieza por el principal; con el parámetro apagado no encadena, prendido
    empieza una cadena nueva."""
    e = _estudio_cadena(esc, "preview_auto", llamar_secundarios=True)
    _regla(cur, e, 6, espera=0)
    adm = _admin(esc)
    a, b = esc.usuario("A"), esc.usuario("B")
    esc.sesion(a, e)
    c = _caso_con(esc, e, "099 202 001", "099 202 002")
    l1 = estacion.siguiente(cur, a)["caso"]["disparo"]["llamada_id"]
    _sin_respuesta(cur, c["id"], l1, 6, participante_id=a.participante_id)
    assert _abierta(cur, c["id"]) == {"raiz": l1, "n": 1, "por": "puesto"}
    if salida == "saltar_caso":
        estacion.saltar_caso(cur, a, c["id"], "saltado")
    else:
        estacion.cerrar_sesion(cur, a)
    assert _liberado(cur, c["id"])["eslabon"] == {"raiz": l1, "regla": 6, "disposicion": _disp(cur, l1)["id"]}
    assert _abierta(cur, c["id"]) is None
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["asignado_a"], ce["intentos"]) == ("pendiente", None, 1)
    if not prendido_despues:
        estudios.actualizar(cur, e["id"], {"llamar_secundarios": False}, adm.uid)
    esc.sesion(b, e)
    r = estacion.siguiente(cur, b)
    assert r["caso"]["id"] == c["id"] and r["caso"]["disparo"]["numero"] == "099 202 001"
    l2 = r["caso"]["disparo"]["llamada_id"]
    orig = _originadas(cur, c["id"])[-1]["datos"]
    if prendido_despues:
        assert orig["eslabon"] == {"raiz": l2, "n": 1, "por": "puesto"}, "una cadena nueva"
    else:
        assert "eslabon" not in orig
        _sin_respuesta(cur, c["id"], l2, 6, participante_id=b.participante_id)
        ce = esc.caso_estado(c["id"])
        assert (ce["asignado_a"], ce["intentos"]) == (None, 2) and _abierta(cur, c["id"]) is None
    _reconstruido_igual(cur, esc, c["id"])


def test_r105_3_soltar_el_caso_a_mitad_de_la_cadena_reprograma_con_la_regla_del_principal(cur, esc):
    """«Si ninguno da otro resultado, el caso se reprograma con la regla de la disposición del principal»: soltar el
    caso con la cadena sin terminar es terminarla sin éxito. El principal da 3 Ocupado y el encuestador devuelve el
    caso: queda pendiente con la espera de Ocupado (60 minutos desde esa disposición), no enseguida. Un recálculo con
    la misma configuración no lo toca y la reconstrucción da lo mismo."""
    e = _estudio_cadena(esc, "preview_auto", llamar_secundarios=True)
    _regla(cur, e, 3, espera=60)
    a, b = esc.usuario("A"), esc.usuario("B")
    esc.sesion(a, e)
    c = _caso_con(esc, e, "099 203 001", "099 203 002")
    l1 = estacion.siguiente(cur, a)["caso"]["disparo"]["llamada_id"]
    _sin_respuesta(cur, c["id"], l1, 3, participante_id=a.participante_id)
    antes = esc.caso_estado(c["id"])["disponible_desde"]
    estacion.saltar_caso(cur, a, c["id"], "saltado")
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["asignado_a"]) == ("pendiente", None)
    assert ce["disponible_desde"] >= _disp(cur, l1)["ocurrido_en"] + timedelta(minutes=60) > antes
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None
    esc.sesion(b, e)
    assert estacion.siguiente(cur, b)["caso"] is None, "espera la regla de Ocupado"
    _reconstruido_igual(cur, esc, c["id"])


def test_r105_3_la_cadena_es_de_a_una_llamada_el_pacer_espera_el_fin_de_la_linea(cur, esc):
    """No objetivo: «Llamar a dos números a la vez. La cadena es de a una llamada». En power, el principal
    (099 301 001) atiende, el detector no está seguro y la llamada pasa al encuestador, que califica 9 Contestador
    verificado con la línea todavía abierta. El pacer no origina el eslabón siguiente (ni por la cadena ni por el pool)
    hasta que la línea termina; después sí, a 099 301 002."""
    e = _estudio_cadena(esc, llamar_secundarios=True)
    a = esc.usuario()
    esc.sesion(a, e)
    pid = a.participante_id
    c = _caso_con(esc, e, "099 301 001", "099 301 002")
    ((caso, numero, l1),) = _reservar(cur, e)
    assert (caso, numero) == (c["id"], "99301001")
    db.evento(cur, "llamada_atendida", caso_id=c["id"], llamada_id=l1)
    db.evento(cur, "amd_resultado", caso_id=c["id"], llamada_id=l1, datos={"resultado": "NOTSURE"})
    assert db.uno(cur, "SELECT invoke.tomar_participante_para(%s) AS p", (l1,))["p"] == pid
    estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": l1, "codigo": 9})
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["asignado_a"]) == ("pendiente", None) and _abierta(cur, c["id"])["n"] == 1
    assert db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 2)", (e["id"],)) == []
    assert len(_originadas(cur, c["id"])) == 1
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=l1, participante_id=pid, datos={"causa": 16})
    ((caso, numero, _),) = _reservar(cur, e)
    assert (caso, numero) == (c["id"], "99301002") and _originadas(cur, c["id"])[1]["datos"]["eslabon"]["n"] == 2


def test_r105_2_un_caso_no_queda_sin_llamar_por_su_principal_si_el_pacer_no_disca_el_secundario(cur, esc):
    """«Así un caso no queda sin llamar por su principal»: una cadena del puesto con un secundario que el pacer no disca
    (+54 11 4321 0000, internacional) no traba el caso cuando el estudio pasa a power. El principal 099 601 001 no
    contesta, el encuestador devuelve el caso y cierra la sesión, y el estudio pasa a power: el pacer disca el
    principal."""
    e = _estudio_cadena(esc, "preview_auto", llamar_secundarios=True)
    _regla(cur, e, 6, espera=0)
    adm = _admin(esc)
    tipos = {r["tipo"] for r in db.todos(cur, "SELECT tipo FROM invoke.estudio_tipo_numero WHERE estudio_id = %s",
                                         (e["id"],))}
    telefonia.fijar_tipos_de_estudio(cur, adm, e["id"], sorted(tipos | {"int_ar"}))
    a = esc.usuario()
    esc.sesion(a, e)
    c = _caso_con(esc, e, "099 601 001", "+54 11 4321 0000")
    l1 = estacion.siguiente(cur, a)["caso"]["disparo"]["llamada_id"]
    _sin_respuesta(cur, c["id"], l1, 6, participante_id=a.participante_id)
    assert _abierta(cur, c["id"])["por"] == "puesto"
    estacion.saltar_caso(cur, a, c["id"], "saltado")
    estacion.cerrar_sesion(cur, a)
    estudios.actualizar(cur, e["id"], {"modo_discado": "power"}, adm.uid)
    assert _a_discar(cur, c["id"], pacer=True) == "99601001"
    ((caso, numero, _),) = _reservar(cur, e)
    assert (caso, numero) == (c["id"], "99601001")


# ═════════════════════════════ R105.4 «Llamar a otro número» ═════════════════════════════
#
# La llamada se corta con la entrevista en la pantalla 5: las respuestas de las pantallas 1 a 4 ya están guardadas (son
# del caso). «Llamar a otro número» llama a otro teléfono discable del caso; la base marca la llamada nueva con `retoma`
# y, cuando contesta, la entrevista sigue en ella. Si no contesta, el caso no se suelta (`retener`).

# Un cuestionario de seis pantallas, una pregunta por pantalla: la entrevista se corta en la 5.
SEIS_PANTALLAS = {"formato": 1, "id": "c105", "nombre": "Seis pantallas", "bloques": [{"id": "B", "pantallas": [
    {"id": f"P{i}", "preguntas": [{"id": f"Q{i}", "tipo": "numero", "texto": f"Pregunta {i}", "minimo": 1, "maximo": 10}]}
    for i in range(1, 7)]}]}
HASTA_LA_4 = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4}


def _entrevista_cortada(cur, esc, modo, *telefonos, primero=0, **params):
    """Una entrevista cortada en la pantalla 5, en cada modo: en power y predictivo la llamada la origina el pacer y
    pasa al encuestador cuando atiende una persona; en manual y preview la hace el encuestador (`primero`: a cuál de
    los teléfonos). Contesta, acepta, guarda las pantallas 1 a 4 y la llamada termina."""
    params.setdefault("tope_intentos_caso", 10)
    e = esc.estudio(cuestionario=SEIS_PANTALLAS, modo_discado=modo, **params)
    a = esc.usuario("Ana")
    esc.sesion(a, e)
    pid = a.participante_id
    c = _caso_con(esc, e, *telefonos)
    tels = _telefonos(cur, c["id"])
    if modo in ("power", "predictivo"):
        ((caso, _, l1),) = _reservar(cur, e)
        assert caso == c["id"] and _atiende_una_persona(cur, c["id"], l1) == pid
    else:
        if modo == "preview":
            assert estacion.siguiente(cur, a)["caso"]["id"] == c["id"]
        else:
            _en_mano(esc, a, e, c)
        l1 = estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": tels[primero]["id"]})["llamada_id"]
        db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=l1, participante_id=pid)
        estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": l1, "codigo": 4})
    estacion.calificar_encuesta(cur, a, {"caso_id": c["id"], "llamada_id": l1, "salida": "acepta"})
    for i in range(1, 5):
        estacion.guardar_respuestas(cur, a, c["id"], {f"Q{i}": i}, l1, pantalla={"id": f"P{i}", "segundos": 5})
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=l1, participante_id=pid, datos={"causa": 16})
    return e, a, c, tels, l1


def _otros(cur, a, c, llamada):
    """Los números que ofrece «Llamar a otro número» (los mismos en el intento y en la ficha)."""
    it = estacion.estado_intento(cur, a.participante_id, c["id"], llamada)
    assert muestra.ficha_caso(cur, c["id"])["otros_numeros"] == it["otros_numeros"]
    return [(o["numero"], o["principal"]) for o in it["otros_numeros"]]


def _llamar_otro(cur, a, c, tel):
    return estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": tel["id"], "otro_numero": True})["llamada_id"]


def test_r105_4_power_corte_en_pantalla_5_sigue_en_el_secundario(cur, esc):
    """Ejemplo: en power, la llamada al principal se corta en la pantalla 5. El encuestador toca «Llamar a otro
    número», elige el secundario, la persona atiende y la entrevista sigue en la pantalla 5: mismas respuestas, misma
    rotación, sin volver a calificar la encuesta. La llamada nueva cuenta para el tope."""
    e, a, c, tels, l1 = _entrevista_cortada(cur, esc, "power", "099 115 001", "099 115 002")
    pid = a.participante_id
    it1 = estacion.estado_intento(cur, pid, c["id"], l1)
    assert it1["en_curso"] and it1["terminada"] and it1["encuesta_iniciada"] and it1["entrevista"] == l1
    assert _otros(cur, a, c, l1) == [("099 115 002", False)]
    l2 = _llamar_otro(cur, a, c, tels[1])
    orig = _originadas(cur, c["id"])[-1]["datos"]
    assert (orig["retoma"], orig["rol_telefono"], orig["numero"]) == (l1, "secundario", "099 115 002")
    assert "eslabon" not in orig and "disparo" not in orig
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=l2, participante_id=pid)
    it2 = estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": l2, "codigo": 4})["intento"]
    assert it2["encuesta_iniciada"] and it2["en_curso"] and it2["retoma"] == l1 and it2["disp_tel"] == 4
    assert it2["rotacion"] == it1["rotacion"] is not None
    # Sin «Calificar encuesta»: la entrevista ya empezó.
    _409(lambda: estacion.calificar_encuesta(cur, a, {"caso_id": c["id"], "llamada_id": l2, "salida": "acepta"}),
         "la entrevista ya empezó")
    assert estacion.respuestas_del_caso(cur, a, c["id"]) == HASTA_LA_4
    # Sigue en la pantalla 5 y termina en la 6, en la llamada nueva.
    estacion.guardar_respuestas(cur, a, c["id"], {"Q5": 5}, l2, pantalla={"id": "P5", "segundos": 5})
    estacion.guardar_respuestas(cur, a, c["id"], {"Q6": 6}, l2, pantalla={"id": "P6", "segundos": 5})
    estacion.terminar_encuesta(cur, a, {"caso_id": c["id"], "llamada_id": l2, "codigo": COMPLETA})
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["ultima_disp_enc"], ce["intentos"]) == ("cerrado", COMPLETA, 2)
    assert db.uno(cur, "SELECT llamada_id::text AS l FROM invoke.evento WHERE caso_id = %s AND tipo = 'disposicion_encuesta'",
                  (c["id"],))["l"] == l2
    # La misma rotación y la misma versión del cuestionario (C106, la escribe la base) que la entrevista de la llamada 1.
    q1 = db.uno(cur, """SELECT datos ->> 'cuestionario_id' AS q FROM invoke.evento WHERE llamada_id = %s
                        AND tipo = 'encuesta_iniciada'""", (l1,))["q"]
    assert db.uno(cur, """SELECT datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'encuesta_iniciada'""",
                  (l2,))["datos"] == {"retoma": l1, "rotacion": it1["rotacion"], "cuestionario_id": int(q1)}
    _reconstruido_igual(cur, esc, c["id"])


@pytest.mark.parametrize("modo", ["manual", "preview", "power", "predictivo"])
def test_r105_4_el_boton_esta_en_manual_preview_power_y_predictivo(cur, esc, modo):
    """«Llamar a otro número» está en los cuatro modos: el servidor lo acepta igual en todos y la entrevista sigue."""
    e, a, c, tels, l1 = _entrevista_cortada(cur, esc, modo, "099 116 001", "099 116 002")
    assert _otros(cur, a, c, l1) == [("099 116 002", False)]
    l2 = _llamar_otro(cur, a, c, tels[1])
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=l2, participante_id=a.participante_id)
    it = estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": l2, "codigo": 4})["intento"]
    assert it["encuesta_iniciada"] and it["retoma"] == l1
    assert estacion.respuestas_del_caso(cur, a, c["id"]) == HASTA_LA_4


def test_r105_4_otro_numero_no_contesta_el_caso_sigue_con_la_entrevista(cur, esc):
    """El otro número no contesta: el intento cuenta, pero el caso no se suelta ni se reprograma. La entrevista sigue en
    la pantalla del encuestador, que puede probar otro número (el principal vuelve a estar en la lista) o cerrarla con
    Agendar o Interrumpir. Un 9 del encuestador en la llamada nueva tampoco lo suelta. Un recálculo con la misma
    configuración no lo toca."""
    e, a, c, tels, l1 = _entrevista_cortada(cur, esc, "manual", "099 117 001", "099 117 002", "099 117 003")
    pid = a.participante_id
    antes = esc.caso_estado(c["id"])["disponible_desde"]
    l2 = _llamar_otro(cur, a, c, tels[1])
    _sin_respuesta(cur, c["id"], l2, 6, participante_id=pid)
    assert _disp(cur, l2)["datos"]["retener"] is True
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["asignado_a"], ce["intentos"], ce["disponible_desde"]) == ("asignado", pid, 2, antes)
    assert estacion.caso_actual(cur, a)["entrevista"] == l1
    assert estacion.estado_intento(cur, pid, c["id"], l1)["en_curso"], "Agendar e Interrumpir siguen en la entrevista"
    assert _otros(cur, a, c, l1) == [("099 117 001", True), ("099 117 003", False)]
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None
    # El segundo secundario atiende un contestador: el encuestador califica 9 y el caso sigue en su pantalla.
    l3 = _llamar_otro(cur, a, c, tels[2])
    assert _originadas(cur, c["id"])[-1]["datos"]["retoma"] == l1
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=l3, participante_id=pid)
    r = estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": l3, "codigo": 9})
    assert r["caso"]["id"] == c["id"] and r["caso"]["entrevista"] == l1
    assert esc.caso_estado(c["id"])["asignado_a"] == pid and esc.caso_estado(c["id"])["intentos"] == 3
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado'",
                  (c["id"],))["n"] == 0
    assert estacion.respuestas_del_caso(cur, a, c["id"]) == HASTA_LA_4
    _reconstruido_igual(cur, esc, c["id"])
    # La cierra con Interrumpir, en la llamada de la entrevista: ahí sí se va.
    estacion.interrumpir(cur, a, {"caso_id": c["id"], "llamada_id": l1, "motivo_frecuente": "corto"})
    ce = esc.caso_estado(c["id"])
    assert ce["asignado_a"] is None and ce["ultima_disp_enc"] == 7
    assert muestra.entrevista_abierta(cur, c["id"], pid) is None


def test_r105_4_si_la_llamada_fue_a_un_secundario_ofrece_el_principal(cur, esc):
    """La lista son los otros teléfonos discables: los secundarios y, si la llamada fue a un secundario, también el
    principal (primero)."""
    e, a, c, tels, l1 = _entrevista_cortada(cur, esc, "manual", "099 118 001", "099 118 002", "099 118 003", primero=1)
    assert _otros(cur, a, c, l1) == [("099 118 001", True), ("099 118 003", False)]
    l2 = _llamar_otro(cur, a, c, tels[0])
    assert _originadas(cur, c["id"])[-1]["datos"]["rol_telefono"] == "principal"
    assert _originadas(cur, c["id"])[-1]["datos"]["retoma"] == l1


def test_r105_4_no_aparece_sin_otro_numero_discable_y_llamar_da_409(cur, esc):
    """No aparece si el caso no tiene otro número discable (un solo teléfono, o el otro en la lista negra): la lista
    viene vacía y el servidor rechaza la llamada. Tampoco con la línea de la llamada que terminó sin calificar."""
    e, a, c, tels, l1 = _entrevista_cortada(cur, esc, "manual", "099 119 001")
    assert _otros(cur, a, c, l1) == []
    _409(lambda: _llamar_otro(cur, a, c, tels[0]), "Ese no es otro número discable del caso")
    _a_lista_negra(cur, "099 119 102")
    e, a, c, tels, l1 = _entrevista_cortada(cur, esc, "manual", "099 119 101", "099 119 102")
    assert _otros(cur, a, c, l1) == []
    _409(lambda: _llamar_otro(cur, a, c, tels[1]), "Ese no es otro número discable del caso")
    # Conectó y se cortó antes de calificar la línea: primero se califica (si no, ese intento quedaría sin resultado).
    e = esc.estudio(modo_discado="manual")
    b = esc.usuario()
    c = _en_mano(esc, b, e, _caso_con(esc, e, "099 119 201", "099 119 202"))
    tels = _telefonos(cur, c["id"])
    ll = estacion.llamar(cur, b, {"caso_id": c["id"], "telefono_id": tels[0]["id"]})["llamada_id"]
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=ll, participante_id=b.participante_id)
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll, participante_id=b.participante_id, datos={"causa": 16})
    _409(lambda: _llamar_otro(cur, b, c, tels[1]), "Primero calificá la línea")


def test_r105_4_cuenta_para_el_tope(cur, esc):
    """La llamada nueva cuenta para el tope de intentos. Con el tope 2: la entrevista se cortó en el primer intento, el
    otro número no contesta (segundo intento) y ya no quedan intentos: la lista viene vacía y el servidor lo dice. El
    caso no se cierra a mitad de la entrevista: se cierra con Agendar o Interrumpir."""
    e, a, c, tels, l1 = _entrevista_cortada(cur, esc, "power", "099 120 001", "099 120 002", "099 120 003",
                                            tope_intentos_caso=2)
    pid = a.participante_id
    l2 = _llamar_otro(cur, a, c, tels[1])
    _sin_respuesta(cur, c["id"], l2, 6, participante_id=pid)
    ce = esc.caso_estado(c["id"])
    assert (ce["intentos"], ce["estado"], ce["asignado_a"]) == (2, "asignado", pid)
    assert _otros(cur, a, c, l1) == []
    _409(lambda: _llamar_otro(cur, a, c, tels[2]), "No quedan intentos: el caso ya hizo 2 de 2")
    estacion.agendar(cur, a, {"caso_id": c["id"], "llamada_id": l1, "agenda": {
        "desde": "2030-01-01T18:00:00-03:00", "hasta": "2030-01-01T19:00:00-03:00", "clase": "soft"}})
    assert esc.caso_estado(c["id"])["ultima_disp_enc"] == 5


def test_r105_4_cuenta_para_el_tope_tambien_con_el_llamar_de_la_ficha(cur, esc):
    """«La llamada nueva cuenta para el tope» lo hace cumplir la base, para cualquier llamada del encuestador con la
    entrevista abierta: también el «Llamar» de cada número en la ficha (manual), no solo «Llamar a otro número». Con
    el tope 2, la entrevista se corta en el primer intento, el «Llamar» del secundario no contesta (segundo intento) y
    el «Llamar» del otro secundario se rechaza: el caso queda con 2 intentos, con la entrevista abierta."""
    e, a, c, tels, l1 = _entrevista_cortada(cur, esc, "manual", "099 121 001", "099 121 002", "099 121 003",
                                            tope_intentos_caso=2)
    pid = a.participante_id
    l2 = estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": tels[1]["id"]})["llamada_id"]
    assert _originadas(cur, c["id"])[-1]["datos"]["retoma"] == l1
    _sin_respuesta(cur, c["id"], l2, 6, participante_id=pid)
    ce = esc.caso_estado(c["id"])
    assert (ce["intentos"], ce["estado"], ce["asignado_a"]) == (2, "asignado", pid)
    for tel in (tels[2], tels[0]):
        _409(lambda: estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": tel["id"]}),
             "No quedan intentos: el caso ya hizo 2 de 2")
    assert len(_originadas(cur, c["id"])) == 2
    ce = esc.caso_estado(c["id"])
    assert (ce["intentos"], ce["estado"]) == (2, "asignado")
    assert estacion.estado_intento(cur, pid, c["id"], l1)["en_curso"], "se cierra con Agendar o Interrumpir"


# ═════════════════════════════ R105.5 «Agregar teléfono» ═════════════════════════════

def test_r105_5_agregar_099_123_456_queda_secundario_con_el_encuestador(cur, esc):
    """Agregar «099 123 456» a un caso lo muestra en la ficha como secundario, con el nombre del encuestador."""
    e = esc.estudio()
    a = esc.usuario("Ana")
    c = _en_mano(esc, a, e, _caso_con(esc, e, "099 600 001", "099 600 002"))
    r = estacion.agregar_telefono(cur, a, c["id"], "099 123 456")
    t = db.uno(cur, "SELECT * FROM invoke.telefono WHERE id = %s", (r["telefono_id"],))
    assert (t["principal"], t["orden"], t["agregado_por"]) == (False, 3, a.uid)
    ev = db.uno(cur, "SELECT autor, datos, participante_id FROM invoke.evento WHERE tipo = 'telefono_agregado' AND caso_id = %s",
                (c["id"],))
    assert ev == {"autor": a.uid, "datos": {"telefono_id": r["telefono_id"], "numero": "099 123 456"}, "participante_id": None}
    # Lo devuelve con los demás, en el orden de la ficha, listo para «Llamar».
    assert [(x["numero"], x["principal"], x["agregado_por_nombre"], x["discable"]) for x in r["telefonos"]] == [
        ("099 600 001", True, None, True), ("099 600 002", False, None, True), ("099 123 456", False, a.nombre, True)]
    assert muestra.ficha_caso(cur, c["id"])["telefonos"] == r["telefonos"]
    # No reemplaza al principal: lo que se disca sigue siendo el principal.
    assert _a_discar(cur, c["id"]) == "99600001"
    # Y se puede llamar enseguida.
    ll = estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": r["telefono_id"]})
    assert ll["numero"] == "099 123 456"


def test_r105_5_numero_en_lista_negra_no_se_agrega_y_dice_por_que(cur, esc, monkeypatch):
    """Un número en la lista negra no se agrega y el puesto dice por qué. Tampoco un prohibido (y como no se disca, no
    deja `discado_prohibido`), uno de un tipo que el estudio no disca ni uno que no es de ningún tipo."""
    e = esc.estudio()
    adm = _admin(esc)
    a = esc.usuario()
    c = _en_mano(esc, a, e, esc.caso(e, telefono="099 700 001"))
    _a_lista_negra(cur, "099 700 002")
    telefonia.agregar_prohibido(cur, adm, {"numero": "0800 7000", "motivo": "Línea de denuncias"})
    telefonia.fijar_tipos_de_estudio(cur, adm, e["id"], CELULARES_Y_FIJO)
    eventos_antes = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s OR tipo = 'discado_prohibido'",
                           (c["id"],))["n"]
    for numero, texto, situacion in (
            ("099 700 002", "Ese número pidió no ser llamado nunca más: no se agrega.", "lista_negra"),
            ("0800 7000", "Este número no se puede discar: no se agrega.", "prohibido"),
            ("2400 7000", "Este estudio no disca números de tipo «Fijo» (24007000)", "tipo_no_habilitado"),
            ("12", "no es un número que se pueda discar: no se agrega", "no_discable")):
        err = _409(lambda: estacion.agregar_telefono(cur, a, c["id"], numero), texto)
        assert err.detalle == {"situacion": situacion}
    assert [t["numero"] for t in _telefonos(cur, c["id"])] == ["099 700 001"]
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s OR tipo = 'discado_prohibido'",
                  (c["id"],))["n"] == eventos_antes
    # Por la API, el mismo texto.
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    st, r = _pedir("POST", f"/api/estacion/casos/{c['id']}/telefonos", a.uid, {"numero": "099 700 002"})
    assert st == 409 and r["error"] == "Ese número pidió no ser llamado nunca más: no se agrega."


def test_r105_5_numero_en_otro_caso_del_estudio_no_se_agrega(cur, esc):
    """Si el número ya está en otro caso del estudio, se avisa y no se agrega, aunque el estudio admita repetidos."""
    e = esc.estudio(impedir_telefonos_repetidos=False)
    a = esc.usuario()
    otro = esc.caso(e, telefono="099 800 001")
    c = _en_mano(esc, a, e, esc.caso(e, telefono="099 800 002"))
    _409(lambda: estacion.agregar_telefono(cur, a, c["id"], "099 800 001"),
         f"Ese número ya está en el caso {otro['id']} de este estudio: no se agrega.")
    _409(lambda: estacion.agregar_telefono(cur, a, c["id"], "+598 99 800 002"), "Ese número ya es de este caso.")
    assert [t["numero"] for t in _telefonos(cur, c["id"])] == ["099 800 002"]
    # «Otro teléfono del mismo caso» del discado a mano pasa por la misma regla.
    _409(lambda: estacion.resolver_numero(cur, a, {"opcion": "mismo_caso", "numero": "099 800 001"}),
         f"Ese número ya está en el caso {otro['id']}")
    r = estacion.resolver_numero(cur, a, {"opcion": "mismo_caso", "numero": "099 800 003"})
    assert r["caso_id"] == c["id"] and db.uno(cur, "SELECT principal FROM invoke.telefono WHERE id = %s",
                                              (r["telefono_id"],))["principal"] is False


def test_r105_5_sin_caso_asignado_no_se_agrega(cur, esc):
    e = esc.estudio()
    a, b = esc.usuario(), esc.usuario()
    suelto = esc.caso(e, telefono="099 900 001")
    de_otro = _en_mano(esc, b, e, esc.caso(e, telefono="099 900 002"))
    esc.sesion(a, e)
    for c in (suelto, de_otro):
        _409(lambda: estacion.agregar_telefono(cur, a, c["id"], "099 900 003"), "Sin un caso asignado no se agrega un teléfono")
        with pytest.raises(psycopg.errors.CheckViolation, match="sin caso asignado no se agrega un teléfono"), \
                cur.connection.transaction():
            cur.execute("SELECT invoke.agregar_telefono_del_puesto(%s, %s, '099 900 003', %s)", (a.participante_id, c["id"], a.uid))
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.telefono WHERE numero = '099 900 003'")["n"] == 0


def test_r105_5_la_ruta_es_del_encuestador(cur, esc, monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    a = esc.usuario()
    adm = _admin(esc)
    c = _en_mano(esc, a, e, esc.caso(e, telefono="099 950 001"))
    st, _ = _pedir("POST", f"/api/estacion/casos/{c['id']}/telefonos", adm.uid, {"numero": "099 950 002"})
    assert st == 403
    st, r = _pedir("POST", f"/api/estacion/casos/{c['id']}/telefonos", a.uid, {"numero": "099 950 002"})
    assert st == 200 and [t["numero"] for t in r["telefonos"]] == ["099 950 001", "099 950 002"]
    st, r = _pedir("POST", f"/api/estacion/casos/{c['id']}/telefonos", a.uid, {"numero": "  "})
    assert st == 400 and r["error"] == "Escribí el número que te dieron."


# ═════════════════════════════ P1: la auditoría dice principal o secundario ═════════════════════════════

@pytest.mark.usefixtures("dsn_base")
def test_p1_auditoria_dice_principal_o_secundario(cur, esc):
    """P1: la auditoría de caso (C102) suma si cada llamada fue al principal o a un secundario, y la entrevista que
    siguió en otra llamada se ve como tal. Con el ejemplo de R105.4 (power, corte en la pantalla 5)."""
    from invoke.dominio import auditoria as dom
    from invoke.servicios import auditoria

    e, a, c, tels, l1 = _entrevista_cortada(cur, esc, "power", "099 121 001", "099 121 002")
    l2 = _llamar_otro(cur, a, c, tels[1])
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=l2, participante_id=a.participante_id)
    estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": l2, "codigo": 4})
    sup = esc.usuario("Sup", roles=("supervisor",))
    textos = [f["descripcion"] for f in auditoria.buscar_caso(cur, sup, e["id"], "099 121 001")["lineas"][c["id"]]]
    assert "Seleccionado del estudio por el discador power (principal)" in textos
    assert "Llamada al 099 121 002 (secundario, retoma la entrevista)" in textos
    assert textos.count("Encuesta iniciada") == 1 and "Entrevista retomada en otra llamada" in textos
    # Las de antes de la 0050 no tienen la marca y se leen como siempre; el disparo automático se suma.
    ctx = dom.Contexto()
    base = {"tipo": "llamada_originada", "participante_id": 1, "datos": {"numero": "099 121 003", "tipo": "encuesta"}}
    d = lambda datos: dom.describir({**base, "datos": {**base["datos"], **datos}}, ctx)  # noqa: E731
    assert d({}) == "Llamada al 099 121 003"
    assert d({"rol_telefono": "principal"}) == "Llamada al 099 121 003 (principal)"
    assert d({"rol_telefono": "secundario", "disparo": "automatico"}) == "Llamada al 099 121 003 (secundario, disparo automático)"


# ═════════════════════════════ la migración 0050 ═════════════════════════════

def test_0050_forma():
    """Candados primero (evento esperando sin tener nada; telefono y estudio con NOWAIT), los GRANT exactos (los de
    db/accesos_esperados.txt, ninguno a PUBLIC), sin VALIDATE ni CONCURRENTLY, `telefono_discable` repuesto NOT VALID
    con la definición exacta de la 0021 y sin tocar el CHECK de los tipos de evento."""
    from tests.test_c91_c99 import _sentencias

    sentencias, bloques = _sentencias(M0050)
    assert sentencias[:2] == ["SET LOCAL lock_timeout = '5s'", "DO_CANDADOS"] and len(bloques) == 1
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks == [("invoke.evento", "SHARE ROW EXCLUSIVE", ""), ("invoke.telefono", "ACCESS EXCLUSIVE", " NOWAIT"),
                     ("invoke.estudio", "ACCESS EXCLUSIVE", " NOWAIT")]
    assert "EXCEPTION WHEN lock_not_available" in bloques[0]
    texto = "\n".join(sentencias)
    assert not re.search(r"\bVALIDATE\b|\bCONCURRENTLY\b|\bPUBLIC\b|evento_tipo_check", texto)
    grants = re.findall(r"GRANT [^\n]*", texto)
    assert grants == ["GRANT EXECUTE ON FUNCTION invoke.telefonos_discables(bigint, boolean) TO invoke_app",
                      "GRANT EXECUTE ON FUNCTION invoke.agregar_telefono_del_puesto(bigint, bigint, text, text) TO invoke_app",
                      "GRANT EXECUTE ON FUNCTION invoke.siguiente_eslabon(bigint, uuid, boolean) TO invoke_app",
                      "GRANT EXECUTE ON FUNCTION invoke.eslabon_abierto(bigint) TO invoke_app",
                      "GRANT EXECUTE ON FUNCTION invoke.entrevista_abierta(bigint, bigint) TO invoke_app",
                      "GRANT EXECUTE ON FUNCTION invoke.otros_telefonos(bigint, uuid) TO invoke_app"]
    accesos = (RAIZ / "db" / "accesos_esperados.txt").read_text().splitlines()
    for g in grants:
        m = re.match(r"GRANT EXECUTE ON FUNCTION (invoke\.\w+)\(([^)]*)\) TO (\w+)", g)
        assert f"funcion {m[3]} EXECUTE {m[1]}({m[2].replace(', ', ',')})" in accesos
    # Los GRANT van al final, todos juntos.
    assert all(s.startswith("GRANT ") for s in sentencias[-len(grants):])
    # El CHECK sale antes del relleno y vuelve después, NOT VALID, con el texto de la 0021.
    m21 = re.sub(r"--[^\n]*", "", next(MIGRACIONES.glob("0021_*.sql")).read_text())
    agregar = re.search(r"ALTER TABLE invoke\.telefono\s+ADD CONSTRAINT telefono_discable [^;]*", m21)[0]
    i_drop = sentencias.index("ALTER TABLE invoke.telefono DROP CONSTRAINT telefono_discable")
    i_upd = next(i for i, s in enumerate(sentencias) if s.startswith("UPDATE invoke.telefono t SET principal = true"))
    i_add = next(i for i, s in enumerate(sentencias) if "ADD CONSTRAINT telefono_discable" in s)
    assert i_drop + 1 == i_upd and i_upd + 1 == i_add
    assert " ".join(sentencias[i_add].split()) == " ".join(agregar.split())
    assert sentencias[i_add].endswith("NOT VALID")
    # El orden de la migración: no usa la clave de datos `cadena` (la de la 0042) en su encabezado.
    assert "`cadena`" not in M0050.read_text().split("SET LOCAL", 1)[0]
    _forma_de_la_cadena(sentencias)


def _cuerpo(texto, inicio):
    i = texto.index(inicio)
    return texto[i:texto.index("END $$;", i) + len("END $$;")]


def _solo_cambia(original, copia, cambios):
    """La copia es el original salvo las líneas de `cambios` (agregadas o quitadas, comentarios aparte)."""
    import difflib

    distintas = [ln[1:].strip() for ln in difflib.ndiff(original.splitlines(), copia.splitlines())
                 if ln[:1] in "+-" and ln[1:].strip() and not ln[1:].strip().startswith("--")]
    sobran = [ln for ln in distintas if not any(c in ln for c in cambios)]
    assert sobran == [], sobran


def _forma_de_la_cadena(sentencias):
    """R105.3: el disparador de las marcas corre después de las validaciones que rechazan una llamada (por nombre) y
    las funciones que se rehacen son las de antes con solo lo de la cadena: el núcleo de la 0004 (rama reintentable y
    la liberación que corta una cadena, que reprograma igual que el final de la rama reintentable), la envoltura,
    recalculo_objetivos y reservar_casos_pacer de la 0048, con su SECURITY DEFINER repuesto."""
    texto = M0050.read_text()
    m = re.search(r"CREATE TRIGGER (\w+) BEFORE INSERT ON invoke\.evento\s+FOR EACH ROW WHEN \(NEW\.tipo IN "
                  r"\('llamada_originada', 'disposicion_telefono', 'caso_liberado'\) AND NEW\.caso_id IS NOT NULL\)\s+"
                  r"EXECUTE FUNCTION invoke\.tg_evento_eslabon\(\);", texto)
    assert m and m[1] == "evento_validar_telefono_eslabon"
    for previo in ("evento_validar", "evento_validar_caso_elegible", "evento_validar_discado", "evento_rotacion",
                   "evento_franja", "evento_validar_exclusividad", "evento_validar_reservado", "evento_validar_suplente"):
        assert previo < m[1], previo
    m04 = (MIGRACIONES / "0004_eventos.sql").read_text()
    m48 = next(MIGRACIONES.glob("0048_*.sql")).read_text()
    nucleo = _cuerpo(texto, "CREATE OR REPLACE FUNCTION invoke.aplicar_evento_caso_0004(e invoke.evento)")
    # La liberación que corta una cadena (DI-260): sale aparte y se compara con el final de la rama reintentable.
    i = nucleo.index("    IF e.datos ? 'eslabon' AND ce.estado <> 'cerrado' THEN\n")
    j = nucleo.index("\n\n  WHEN 'llamada_originada' THEN")
    liberacion, nucleo = nucleo[i:j], nucleo[:i] + nucleo[j:]
    nucleo = nucleo.replace("  v_desde     timestamptz;\n", "")
    resto = {ln.strip() for ln in nucleo.splitlines()}
    propias = [ln.strip() for ln in liberacion.splitlines()[1:]
               if ln.strip() and not ln.strip().startswith("--")
               and ln.strip().replace("v_desde", "e.ocurrido_en") not in resto]
    assert propias == ["v_regla_cod := (e.datos #>> '{eslabon,regla}')::smallint;",
                       "SELECT x.ocurrido_en INTO v_desde FROM invoke.evento x WHERE x.id = (e.datos #>> '{eslabon,disposicion}')::bigint;",
                       "v_franja := COALESCE(ce.ultima_franja, 'fuera_de_franja');",
                       "IF regla.tope IS NOT NULL AND v_n_disp >= regla.tope THEN"], propias
    _solo_cambia(_cuerpo(m04, "CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento)"), nucleo,
                 ["aplicar_evento_caso", "v_regla_cod", "v_sigue", "v_por", "eslabon", "UPDATE invoke.caso_estado",
                  # R105.4: la llamada que retenía una entrevista va primero (el tope por caso pasa a ELSIF)
                  "retener", "ce.intentos >= est.tope_intentos_caso THEN",
                  "SET estado = CASE WHEN v_por", "WHEN agenda_desde IS NOT NULL THEN 'agendado' ELSE 'pendiente' END,",
                  "WHERE caso_id = e.caso_id;",
                  # lo que se reemplaza: la regla y el tope por disposición salen de v_regla_cod
                  "AND codigo_telefono = v_cod;", "(ce.intentos_por_disposicion ->> v_cod::text)::int, 0);"])
    _solo_cambia(_cuerpo(m48, "CREATE FUNCTION invoke.recalculo_objetivos("),
                 _cuerpo(texto, "CREATE OR REPLACE FUNCTION invoke.recalculo_objetivos("),
                 ["recalculo_objetivos(", "cod_regla", "sigue", "retener",
                  # lo que se reemplaza: la última, la última reintentable, la regla y la base
                  "dt.codigo, dt.d_estado, dt.franja", "SELECT DISTINCT ON (dt.caso_id) dt.caso_id, dt.codigo",
                  "-> u.codigo::text AS regla", "(u.d_estado = 'reintentable' AND (o.agenda_id",
                  "l.tipo = 'caso_liberado'"])
    _solo_cambia(_cuerpo(m48, "CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento)"),
                 _cuerpo(texto, "CREATE OR REPLACE FUNCTION invoke.aplicar_evento_caso(e invoke.evento)"),
                 ["aplicar_evento_caso(e invoke.evento)", "e.tipo = 'caso_liberado' AND e.datos ? 'eslabon'",
                  "IF e.tipo IN ('disposicion_telefono', 'caso_recalculado') AND e.caso_id IS NOT NULL",
                  "AND e.caso_id IS NOT NULL AND NOT v_reconstruyendo THEN"])
    # El pacer: el principio y la vuelta del pool de la 0048 tal cual; antes, la vuelta de los eslabones.
    viejo = _cuerpo(m48, "CREATE OR REPLACE FUNCTION invoke.reservar_casos_pacer(")
    nuevo = _cuerpo(texto, "CREATE OR REPLACE FUNCTION invoke.reservar_casos_pacer(")
    cabeza, pool = viejo.split("  FOR i IN 1..p_cantidad LOOP\n")
    inicio = cabeza.split("BEGIN\n", 1)[1]
    # La única línea nueva de la vuelta del pool: un caso con una llamada abierta no se disca (la cadena es de a una).
    salida = "    EXIT WHEN v_pedido.caso_id IS NULL OR v_pedido.caso_id = ANY (v_saltados);\n"
    pool = pool.replace(salida, salida + "    IF invoke.caso_con_llamada_abierta(v_pedido.caso_id) THEN "
                                         "v_saltados := v_saltados || v_pedido.caso_id; CONTINUE; END IF;\n")
    assert inicio in nuevo and nuevo.endswith("  FOR i IN 1..(p_cantidad - v_hechas) LOOP\n" + pool)
    eslabones = nuevo.split(inicio)[1].split("  FOR i IN 1..(p_cantidad - v_hechas) LOOP\n")[0]
    assert eslabones.startswith("  FOR v_caso IN SELECT x FROM invoke.eslabones_pendientes(p_estudio, p_cantidad) x LOOP")
    assert "poblacion" not in eslabones and "sorteo" not in eslabones
    for f in ("recalculo_objetivos(bigint, jsonb, timestamptz, bigint[], jsonb)", "reservar_casos_pacer(bigint, integer)",
              "tg_evento_eslabon()"):
        assert f"ALTER FUNCTION invoke.{f} SECURITY DEFINER SET search_path = invoke, pg_temp" in sentencias, f


@pytest.mark.usefixtures("dsn_base")
def test_0050_el_indice_y_el_disparador(cur):
    """Un solo principal por caso, a nivel de índice; el disparador corre antes de cada inserción."""
    idx = db.uno(cur, "SELECT indexdef FROM pg_indexes WHERE schemaname = 'invoke' AND indexname = 'telefono_un_principal'")
    assert idx["indexdef"] == "CREATE UNIQUE INDEX telefono_un_principal ON invoke.telefono USING btree (caso_id) WHERE principal"
    assert db.uno(cur, """SELECT count(*) AS n FROM pg_trigger WHERE tgname = 'telefono_principal'
                          AND tgrelid = 'invoke.telefono'::regclass""")["n"] == 1
