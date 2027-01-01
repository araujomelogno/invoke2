"""C108: fallas de red en el discado (specs/INVOKE 2 — C108 fallas de red en el discado.md).

Un test por criterio de aceptación, con los ejemplos del pedido, más la forma de la migración 0053. Las llamadas de
power y predictivo van por el pacer (`invoke.reservar_casos_pacer`) y los hechos de services/ari a mano o por el
traductor; preview con disparo automático va por la estación.
"""
from __future__ import annotations

import os
import pathlib
import re
import uuid
from datetime import timedelta

import psycopg
import pytest

from invoke import db
from invoke.dominio import telefonia as tel
from invoke.enrutador import ErrorHttp
from invoke.servicios import diccionario, estacion, estudios, tablero, tablero_excel
from services.ari.traductor import Traductor
from tests.test_c105 import (_abierta, _accion_recalculo, _admin, _caso_con, _como_superusuario, _cuerpo, _disp,
                             _estudio_cadena, _reconstruido_igual, _regla, _reservar, _sin_respuesta, _solo_cambia)
from tests.test_c91_c99 import _activo, _guia_suplentes, _hechos, _rechaza

pytestmark = pytest.mark.usefixtures("dsn_base")

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGRACIONES = RAIZ / "db" / "migrations"
M0053 = MIGRACIONES / "0053_fallas_de_red_en_el_discado.sql"
SOLO_EL_SISTEMA = "la 33 «Falla de red telefónica» la pone solo el sistema"
FALLA_DE_RED = (33, "Falla de red telefónica", 20, "reintentable", False, False, "UD", False, None, True)


# ─────────────────────────── ayudas ───────────────────────────

def _falla_de_red(cur, caso_id, llamada, participante_id=None, causa=41):
    """Lo que escribe services/ari cuando una llamada termina por una causa de red en un estudio con la 33."""
    db.evento(cur, "llamada_finalizada", caso_id=caso_id, llamada_id=llamada, participante_id=participante_id,
              datos={"causa": causa})
    return db.evento(cur, "disposicion_telefono", caso_id=caso_id, llamada_id=llamada, autor="sistema",
                     datos={"codigo": 33, "automatica": True, "causa": causa, "causa_texto": tel.texto_causa(causa)})


def _fila_33(cur, version):
    return db.uno(cur, """SELECT codigo, etiqueta, comportamiento, estado, cuenta_intento, es_estado_interno, simbolo,
                                 activa_sustituto, equivalente_cdr, sin_equivalente
                          FROM invoke.disposicion_telefono WHERE version_diccionario = %s AND codigo = 33""", (version,))


def _reglas(cur, e):
    return {r["codigo_telefono"]: (r["espera_min"], r["tope"], r["ventana"])
            for r in db.todos(cur, "SELECT * FROM invoke.regla_reintento WHERE estudio_id = %s", (e["id"],))}


def _fin(llamada, causa, **extra):
    """El ChannelDestroyed de una llamada, por el traductor de services/ari contra la base (el puerto real). `extra`
    son otros campos del evento de Asterisk (`tech_cause`)."""
    from services.ari.main import PuertoReal

    Traductor(PuertoReal(None)).manejar({"type": "ChannelDestroyed", "channel": {"id": llamada}, "cause": causa,
                                         **extra})


def _sql_de(texto, inicio):
    """El cuerpo de una función LANGUAGE sql: desde `inicio` hasta el `$$;` que la cierra."""
    i = texto.index(inicio)
    return texto[i:texto.index("\n$$;", i) + len("\n$$;")]


def _migracion(n):
    return next(MIGRACIONES.glob(f"{n}_*.sql")).read_text()


def _base_hasta(nombre_previa):
    """Una base nueva con las migraciones anteriores a `nombre_previa`: (dsn, nombre)."""
    from migrar import migraciones

    admin = os.environ.get("INVOKE_TEST_DSN")
    if not admin:
        pytest.skip("INVOKE_TEST_DSN no definido")
    nombre = f"invoke_c108_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre
    with psycopg.connect(dsn, autocommit=True) as c:
        for r in migraciones():
            if r.name < nombre_previa:
                c.execute(r.read_text(encoding="utf-8"))
    return admin, dsn, nombre


# ═════════════════════════════ R108.1 la disposición «Falla de red telefónica», en la versión 3 ═════════════════════════════

def test_r108_1_un_estudio_creado_despues_del_despliegue_tiene_la_version_3_y_la_disposicion_33(cur, esc):
    e = esc.estudio()
    assert e["version_diccionario"] == 3
    assert db.uno(cur, "SELECT invoke.ultima_version_diccionario() AS v")["v"] == 3
    assert _fila_33(cur, 3) and tuple(_fila_33(cur, 3).values()) == FALLA_DE_RED
    cat = {d["codigo"]: d for d in estudios.catalogo(cur, e["id"])["telefono"]}
    d = cat[33]
    assert (d["codigo"], d["etiqueta"], d["estado"], d["cuenta_intento"], d["simbolo"], d["activa_sustituto"],
            d["sin_equivalente"]) == (33, "Falla de red telefónica", "reintentable", False, "UD", False, True)
    # La regla de reintento por defecto: espera 30 minutos, tope 5 por caso, ventana «cualquiera».
    assert _reglas(cur, e)[33] == (30, 5, "cualquiera")
    v3 = db.uno(cur, "SELECT * FROM invoke.version_diccionario WHERE version = 3")
    assert (v3["basada_en"], v3["publicada_por"]) == (2, "migracion_0053")
    doc = db.uno(cur, "SELECT * FROM invoke.version_documento WHERE documento = 'diccionario' AND version = 3")
    assert str(doc["fecha"]) == "2026-12-31" and "33 «Falla de red telefónica»" in doc["motivo"]
    # La 3 es la 2 más la 33: lo demás, igual.
    for tabla, cols in (("disposicion_telefono", "codigo, etiqueta, comportamiento, estado, cuenta_intento, "
                                                 "es_estado_interno, simbolo, activa_sustituto, equivalente_cdr, sin_equivalente"),
                        ("disposicion_encuesta", "codigo, etiqueta, comportamiento, final, es_estado_interno, extendido, "
                                                 "simbolo, efecto_caso, activa_sustituto, visible_encuestador, "
                                                 "equivalente_cdr, sin_equivalente"),
                        ("regla_reintento_defecto", "codigo_telefono, espera_min, tope, ventana")):
        fila = lambda v: {tuple(r.values()) for r in db.todos(  # noqa: E731
            cur, f"SELECT {cols} FROM invoke.{tabla} WHERE version_diccionario = %s", (v,))}
        assert {x for x in fila(3) if x[0] != 33} == fila(2), tabla


def test_r108_1_las_versiones_1_y_2_quedan_iguales_un_test_compara_sus_filas_antes_y_despues():
    """Una base en 0052 con un estudio en la versión 1, otro en la 2 y un borrador de C80 clonado de la 2. Se toma la
    foto de las filas de las versiones 1 y 2 (documento, versión, teléfono, encuesta y reglas), se aplica la 0053 y la
    foto da igual. Los estudios conservan su versión y sus reglas; el borrador ya no se puede publicar (la 33 es
    obligatoria) y un estudio nuevo está en la 3."""
    from psycopg.rows import dict_row

    from migrar import migraciones
    from tests.conftest import Escenario

    admin, dsn, nombre = _base_hasta(M0053.name)
    foto_sql = [f"""SELECT md5(COALESCE(string_agg(t::text, '|' ORDER BY t::text), '')) AS h FROM invoke.{tabla} t
                    WHERE {col} IN (1, 2)"""
                for tabla, col in (("version_documento", "CASE WHEN documento = 'diccionario' THEN version END"),
                                   ("version_diccionario", "version"), ("disposicion_telefono", "version_diccionario"),
                                   ("disposicion_encuesta", "version_diccionario"),
                                   ("regla_reintento_defecto", "version_diccionario"))]

    def foto(cur):
        return [db.uno(cur, q)["h"] for q in foto_sql]

    try:
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as cur:
                cur.execute("SET ROLE invoke_app")
                esc = Escenario(cur)
                e1, e2 = esc.estudio(version_diccionario=1), esc.estudio(version_diccionario=2)
                adm = _admin(esc)
                diccionario.clonar(cur, adm)
                reglas = {e["id"]: _reglas(cur, e) for e in (e1, e2)}
                cur.execute("RESET ROLE")
                antes = foto(cur)
            c.commit()
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in migraciones():
                if r.name >= M0053.name:
                    c.execute(r.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as cur:
                assert foto(cur) == antes
                cur.execute("SET ROLE invoke_app")
                esc = Escenario(cur)
                for e, v in ((e1, 1), (e2, 2)):
                    assert db.uno(cur, "SELECT version_diccionario AS v FROM invoke.estudio WHERE id = %s", (e["id"],))["v"] == v
                    assert _reglas(cur, e) == reglas[e["id"]] and 33 not in reglas[e["id"]]
                b = diccionario.borrador(cur)
                assert b["basada_en"] == 2
                # Revisión: la etiqueta de la 33 (no «?») y el remedio, no «no se puede sacar».
                assert b["problemas"] == [
                    "El borrador está basado en la versión 2, que no tiene la disposición de teléfono 33 "
                    "«Falla de red telefónica»: descartalo y cloná la vigente."], b["problemas"]
                with pytest.raises(psycopg.errors.RaiseException, match="teléfono 33"), c.transaction():
                    diccionario.publicar(cur, adm, "con el borrador de antes")
                assert esc.estudio()["version_diccionario"] == 3
            c.rollback()
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')


def test_r108_1_la_33_no_aparece_entre_las_disposiciones_que_el_encuestador_puede_elegir(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    assert 33 not in estacion.CALIFICAR_LLAMADA
    c = esc.caso(e)
    assert estacion.siguiente_caso(cur, a)["id"] == c["id"]
    r = estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id)
    with pytest.raises(ErrorHttp) as x:
        estacion.calificar_llamada(cur, a, {"caso_id": c["id"], "llamada_id": r["llamada_id"], "codigo": 33})
    assert x.value.estado == 400
    # Por «finalizar», la base la rechaza: la pone solo el sistema (Python no repite la regla).
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id,
              datos={"causa": 41})
    with pytest.raises(psycopg.errors.RaiseException, match=SOLO_EL_SISTEMA), cur.connection.transaction():
        estacion.finalizar(cur, a, {"caso_id": c["id"], "llamada_id": r["llamada_id"], "disposicion_telefono": 33})
    # Automática pero con una causa que no es de red (17 Usuario ocupado), o sin causa: tampoco.
    for datos in ({"codigo": 33, "automatica": True, "causa": 17}, {"codigo": 33, "automatica": True},
                  {"codigo": 33, "automatica": True, "causa": "41"}, {"codigo": 33, "causa": 41}):
        with pytest.raises(psycopg.errors.RaiseException, match=SOLO_EL_SISTEMA), cur.connection.transaction():
            db.evento(cur, "disposicion_telefono", caso_id=c["id"], llamada_id=r["llamada_id"], autor="sistema", datos=datos)
    # Con causa 41, la del sistema entra.
    db.evento(cur, "disposicion_telefono", caso_id=c["id"], llamada_id=r["llamada_id"], autor="sistema",
              datos={"codigo": 33, "automatica": True, "causa": 41, "causa_texto": "Falla temporaria"})
    assert esc.caso_estado(c["id"])["ultima_disp_tel"] == 33


def test_r108_1_en_c93_falla_de_red_no_se_ofrece_como_condicion_de_suplente(cur, esc):
    adm = _admin(esc)
    e3 = esc.estudio(sustitutos_habilitados=True)
    e2 = esc.estudio(sustitutos_habilitados=True, version_diccionario=2)
    condiciones = lambda e: [tuple(r.values()) for r in db.todos(  # noqa: E731
        cur, "SELECT * FROM invoke.condiciones_suplente(%s)", (e["id"],))]
    assert ("telefono", 33) not in {x[:2] for x in condiciones(e3)}
    assert ("telefono", 33) not in {(c["tabla"], c["codigo"]) for c in estudios.obtener(cur, e3["id"])["suplentes"]["condiciones"]}
    with pytest.raises(ErrorHttp) as x:
        estudios.actualizar(cur, e3["id"], {"condiciones_suplente": [{"tabla": "telefono", "codigo": 33, "levanta": True}]},
                            adm.uid)
    assert x.value.estado == 400
    _rechaza(cur, "INSERT INTO invoke.estudio_condicion_suplente VALUES (%s, 'telefono', 33, true)", (e3["id"],))
    # En la versión 2 la lista es la de antes (la consulta de la 0044, sin la línea nueva), y en la 3 es la misma.
    antes = _sql_de(_migracion("0044"), "CREATE FUNCTION invoke.condiciones_suplente(p_estudio bigint)")
    consulta = antes.split("AS $$", 1)[1].rsplit("$$;", 1)[0].replace("p_estudio", "%(e)s")
    consulta = f"""SELECT * FROM ({consulta}) x (tabla, codigo, etiqueta, cuando, diccionario, anulacion, vale)
                   ORDER BY 1, 2"""
    assert condiciones(e2) == [tuple(r.values()) for r in db.todos(cur, consulta, {"e": e2["id"]})]
    assert condiciones(e3) == condiciones(e2)


def test_r108_1_la_33_es_obligatoria(cur, esc):
    adm = _admin(esc)
    obligatorias = {(o["tabla"], o["codigo"]): o["porque"] for o in diccionario.obligatorias(cur)}
    assert "6 No contesta" in obligatorias[("telefono", 33)]
    b = diccionario.clonar(cur, adm)
    assert b["basada_en"] == 3
    diccionario.editar(cur, adm, {"tabla": "telefono", "codigo": 33, "cambios": {"incluida": False}})
    assert any("teléfono 33 «Falla de red telefónica»" in x for x in diccionario.borrador(cur)["problemas"])
    diccionario.editar(cur, adm, {"tabla": "telefono", "codigo": 33, "cambios": {"incluida": True}})
    assert diccionario.publicar(cur, adm, "sin cambios")["version"] == 4
    assert tuple(_fila_33(cur, 4).values()) == FALLA_DE_RED
    assert db.uno(cur, """SELECT espera_min, tope, ventana FROM invoke.regla_reintento_defecto
                          WHERE version_diccionario = 4 AND codigo_telefono = 33""") == \
        {"espera_min": 30, "tope": 5, "ventana": "cualquiera"}


def test_r108_1_no_se_clona_una_version_sin_la_33(cur, esc):
    """Revisión: la 33 es obligatoria, así que un borrador basado en la versión 1 o 2 no se podría publicar nunca y la
    pantalla no agrega códigos. La base no lo clona y el mensaje (el que ve la administración) dice qué hacer."""
    adm = _admin(esc)
    for v in (1, 2):
        with pytest.raises(psycopg.errors.RaiseException) as x, cur.connection.transaction():
            diccionario.clonar(cur, adm, v)
        assert x.value.diag.message_primary == (
            f"La versión {v} no tiene la disposición de teléfono 33 «Falla de red telefónica»: no se puede publicar "
            "una versión sin ella. Cloná la vigente.")
    assert diccionario.borrador(cur) is None
    assert diccionario.clonar(cur, adm, 3)["basada_en"] == 3

def test_r108_1_un_borrador_que_pasa_a_la_version_3_recibe_la_regla_de_la_33(cur, esc):
    e = db.uno(cur, """INSERT INTO invoke.estudio (codigo, nombre, version_diccionario) VALUES (%s, 'borrador', 2)
                       RETURNING *""", (f"E{uuid.uuid4().hex[:6]}",))
    assert e["estado"] == "borrador" and 33 not in _reglas(cur, e)
    _regla(cur, e, 6, espera=45)   # una regla ya ajustada no se pisa
    antes = _reglas(cur, e)
    cur.execute("UPDATE invoke.estudio SET version_diccionario = 3 WHERE id = %s", (e["id"],))
    assert _reglas(cur, e) == {**antes, 33: (30, 5, "cualquiera")}
    cur.execute("UPDATE invoke.estudio SET nombre = 'otro nombre' WHERE id = %s", (e["id"],))
    assert _reglas(cur, e) == {**antes, 33: (30, 5, "cualquiera")}


# ═════════════════════════════ R108.2 las causas de red van a «Falla de red telefónica» ═════════════════════════════

def _doble(falla_de_red):
    from tests.test_ari import Doble

    return Doble({"L41": {"caso_id": 5, "participante_id": None, "tipo": "encuesta", "falla_de_red": falla_de_red}})


def test_r108_2_en_un_estudio_en_la_version_3_una_llamada_que_termina_con_causa_41_queda_como_33_falla_de_red_telefonica(cur, esc):
    d = _doble(33)
    Traductor(d).manejar({"type": "ChannelDestroyed", "channel": {"id": "L41"}, "cause": 41})
    assert d.eventos[-1] == ("disposicion_telefono", {"llamada_id": "L41", "caso_id": 5, "ocurrido_en": None, "datos": {
        "codigo": 33, "automatica": True, "causa": 41, "causa_texto": "Falla temporaria"}})
    # De punta a punta: el puerto real le pregunta a la base por la versión del estudio.
    e = _estudio_cadena(esc)
    c = esc.caso(e)
    ((_, _, ll),) = _reservar(cur, e)
    _fin(ll, 41)
    disp = _disp(cur, ll)["datos"]
    assert (disp["codigo"], disp["automatica"], disp["causa"], disp["causa_texto"]) == (33, True, 41, "Falla temporaria")
    assert esc.caso_estado(c["id"])["ultima_disp_tel"] == 33


def test_r108_2_el_mismo_caso_en_un_estudio_en_la_version_2_queda_como_6_no_contesta_no_como_8_desconectado(cur, esc):
    d = _doble(6)
    Traductor(d).manejar({"type": "ChannelDestroyed", "channel": {"id": "L41"}, "cause": 41})
    assert d.eventos[-1][1]["datos"] == {"codigo": 6, "automatica": True, "causa": 41, "causa_texto": "Falla temporaria"}
    e = _estudio_cadena(esc, version_diccionario=2)
    c = esc.caso(e)
    ((_, _, ll),) = _reservar(cur, e)
    _fin(ll, 41)
    assert _disp(cur, ll)["datos"]["codigo"] == 6
    ce = esc.caso_estado(c["id"])
    assert (ce["ultima_disp_tel"], ce["intentos"]) == (6, 1)
    # Y en la 2 la base no acepta una 33.
    c2 = esc.caso(e)
    ((_, _, l2),) = _reservar(cur, e)
    with pytest.raises(psycopg.errors.RaiseException, match="no es una disposición de intento"), cur.connection.transaction():
        _falla_de_red(cur, c2["id"], l2)


def test_r108_2_las_causas_1_17_18_19_20_21_22_27_28_se_clasifican_igual_que_antes():
    antes = {1: 7, 17: 3, 18: 6, 19: 6, 20: 8, 21: 6, 22: 7, 27: 8, 28: 7, 2: 7, 3: 7, None: 6, 16: 6, 99: 6}
    for con in (True, False):
        def fin(**kw):
            base = {"atendida": False, "conectada": False, "amd": None, "causa": None, "abandonada": False}
            return tel.disposicion_por_fin(**{**base, **kw}, con_falla_de_red=con)

        assert {causa: fin(causa=causa) for causa in antes} == antes
        # AMD, abandono y conectada quedan igual, aunque la causa sea de red.
        assert fin(atendida=True, amd="MACHINE", causa=41) == tel.CONTESTADOR_DETECTADO
        assert fin(atendida=True, abandonada=True, causa=41) == tel.ABANDONADA
        assert fin(atendida=True, amd="HUMAN", causa=16) == tel.ABANDONADA
        assert fin(atendida=True, conectada=True, causa=41) is None


def test_r108_2_las_causas_34_38_41_42_dan_33_con_la_version_3_y_6_sin_ella():
    for causa in (34, 38, 41, 42):
        fin = lambda con: tel.disposicion_por_fin(atendida=False, conectada=False, amd=None,  # noqa: E731
                                                  causa=causa, abandonada=False, con_falla_de_red=con)
        assert (fin(True), fin(False)) == (33, 6), causa
    assert tel.CAUSAS_DE_RED == {34, 38, 41, 42} and not tel.CAUSAS_DE_RED & set(tel._CAUSAS)
    with pytest.raises(TypeError):   # el llamador decide siempre: sin valor por defecto
        tel.disposicion_por_fin(atendida=False, conectada=False, amd=None, causa=41, abandonada=False)


def test_r108_2_disposicion_falla_de_red_da_33_en_v3_y_6_en_v1_y_v2(cur, esc):
    for v, esperado in ((1, 6), (2, 6), (3, 33)):
        e = esc.estudio(version_diccionario=v)
        assert db.uno(cur, "SELECT invoke.disposicion_falla_de_red(%s) AS d", (e["id"],))["d"] == esperado
    assert db.uno(cur, "SELECT invoke.disposicion_falla_de_red(NULL) AS d")["d"] == 6
    # El puerto de ari la trae en la consulta que ya hace por cada llamada.
    from services.ari.main import PuertoReal

    e = _estudio_cadena(esc, version_diccionario=2)
    esc.caso(e)
    ((_, _, ll),) = _reservar(cur, e)
    assert PuertoReal(None).llamada(ll)["falla_de_red"] == 6


def test_r108_2_no_hay_copia_de_la_traduccion(cur):
    """La regla «33 o 6» vive en la base y las causas de red son las de la tabla única: el gemelo de Python coincide.
    La traducción no tiene copia en JS (los motores gemelos no se tocan)."""
    de_red = {r["codigo"] for r in db.todos(cur, "SELECT codigo FROM invoke.causa_q850 WHERE de_red")}
    assert tel.CAUSAS_DE_RED == de_red == {34, 38, 41, 42}
    for js in (RAIZ / "web" / "js").glob("*.js"):
        texto = js.read_text()
        assert "disposicion_por_fin" not in texto and "Falla temporaria" not in texto, js.name


# ═════════════════════════════ R108.3 no gasta el tope del caso, pero tiene uno propio ═════════════════════════════

def test_r108_3_un_caso_con_2_intentos_recibe_tres_fallas_de_red_seguidas_sigue_con_2_intentos_y_queda_reprogramado_a_los_30_minutos(cur, esc):
    e = _estudio_cadena(esc)
    assert _reglas(cur, e)[33] == (30, 5, "cualquiera")
    c = esc.caso(e, telefono="099 108 001")
    # Para no esperar entre llamadas, las primeras sin espera; la última, con la regla por defecto (30 minutos).
    _regla(cur, e, 6, espera=0)
    _regla(cur, e, 33, espera=0, tope=5)
    for _ in range(2):
        ((_, _, ll),) = _reservar(cur, e)
        _sin_respuesta(cur, c["id"], ll, 6)
    assert esc.caso_estado(c["id"])["intentos"] == 2
    for i in range(3):
        if i == 2:
            _regla(cur, e, 33, espera=30, tope=5)
        ((caso, _, ll),) = _reservar(cur, e)
        assert caso == c["id"]
        _falla_de_red(cur, c["id"], ll)
    ce = esc.caso_estado(c["id"])
    assert ce["intentos"] == 2 and ce["intentos_por_franja"] == {"todo": 2}
    assert ce["intentos_por_disposicion"] == {"6": 2, "33": 3}
    assert (ce["estado"], ce["asignado_a"]) == ("pendiente", None)
    assert ce["disponible_desde"] == _disp(cur, ll)["ocurrido_en"] + timedelta(minutes=30)
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None
    _reconstruido_igual(cur, esc, c["id"])


def test_r108_3_la_quinta_falla_de_red_del_caso_lo_cierra_con_tope_disposicion(cur, esc):
    e = _estudio_cadena(esc)
    _regla(cur, e, 33, espera=0, tope=5)
    c = esc.caso(e)
    for n in range(1, 6):
        ((_, _, ll),) = _reservar(cur, e)
        _falla_de_red(cur, c["id"], ll, causa=(34, 38, 41, 42, 41)[n - 1])
        ce = esc.caso_estado(c["id"])
        assert ce["intentos"] == 0 and ce["intentos_por_disposicion"] == {"33": n}
        assert ce["estado"] == ("cerrado" if n == 5 else "pendiente"), n
    assert ce["motivo_cierre"] == "tope_disposicion"
    assert db.uno(cur, "SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_cerrado'",
                  (c["id"],))["datos"] == {"motivo": "tope_disposicion"}
    assert _reservar(cur, e) == []
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None
    _reconstruido_igual(cur, esc, c["id"])


def test_r108_3_la_falla_de_red_no_gasta_el_tope_por_caso(cur, esc):
    e = _estudio_cadena(esc, tope_intentos_caso=3)
    _regla(cur, e, 6, espera=0)
    _regla(cur, e, 33, espera=0, tope=10)
    c = esc.caso(e)
    for _ in range(2):
        ((_, _, ll),) = _reservar(cur, e)
        _sin_respuesta(cur, c["id"], ll, 6)
    for _ in range(4):
        ((_, _, ll),) = _reservar(cur, e)
        _falla_de_red(cur, c["id"], ll)
        assert esc.caso_estado(c["id"])["estado"] == "pendiente"
    assert esc.caso_estado(c["id"])["intentos"] == 2
    ((_, _, ll),) = _reservar(cur, e)
    _sin_respuesta(cur, c["id"], ll, 6)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["intentos"]) == ("cerrado", "tope_intentos", 3)
    _reconstruido_igual(cur, esc, c["id"])


def test_r108_3_ninguna_33_activa_un_sustituto_ni_un_suplente_aunque_el_estudio_tenga_condiciones_de_suplente(cur, esc):
    adm = _admin(esc)
    e = _estudio_cadena(esc, sustitutos_habilitados=True)
    estudios.actualizar(cur, e["id"], {"condiciones_suplente": [
        {"tabla": "telefono", "codigo": cod, "levanta": True} for cod in (6, 7, 8)]}, adm.uid)
    _regla(cur, e, 33, espera=0, tope=5)
    assert _fila_33(cur, 3)["activa_sustituto"] is False
    t = esc.caso(e, identificador="T1")
    s = esc.caso(e, guia_id=_guia_suplentes(cur, e), sustituto="T1", grupo_sustituto=1)
    assert _activo(esc, t) and not _activo(esc, s)
    for _ in range(5):
        ((caso, _, ll),) = _reservar(cur, e)
        assert caso == t["id"]
        _falla_de_red(cur, t["id"], ll)
    ce = esc.caso_estado(t["id"])
    assert (ce["estado"], ce["motivo_cierre"]) == ("cerrado", "tope_disposicion")
    assert not _activo(esc, s) and _hechos(cur, e) == []
    assert _reservar(cur, e) == []


def test_r108_3_un_caso_agendado_en_el_tope_por_caso_que_recibe_una_falla_de_red_sigue_agendado(cur, esc):
    """Revisión: con el caso justo en el tope por caso (una 6 y una 4 con 5 Agendada, tope 2), la llamada de la agenda
    que falla por la red no lo cierra con `tope_intentos`: la 33 no gasta el tope (R108.3). Sigue agendado, con su
    agenda, reprogramado a los 30 minutos por la regla de la 33, y sin suplente."""
    e = esc.estudio(tope_intentos_caso=2, tope_intentos_franja=10)
    _regla(cur, e, 6, espera=0)
    a = esc.usuario()
    esc.sesion(a, e)
    c = esc.caso(e, telefono="099 108 401")
    esc.intento(a, estacion.siguiente_caso(cur, a), 6)
    ahora = db.uno(cur, "SELECT clock_timestamp() AS t")["t"]
    esc.intento(a, estacion.siguiente_caso(cur, a), 4, 5,
                agenda={"desde": (ahora - timedelta(minutes=5)).isoformat(),
                        "hasta": (ahora + timedelta(hours=2)).isoformat(), "preservar_encuestador": False})
    antes = esc.caso_estado(c["id"])
    assert (antes["estado"], antes["intentos"]) == ("agendado", 2)
    assert estacion.siguiente_caso(cur, a)["id"] == c["id"]
    ll = str(estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})["llamada_id"])
    _falla_de_red(cur, c["id"], ll, participante_id=a.participante_id)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["intentos"]) == ("agendado", None, 2)
    assert ce["intentos_por_disposicion"] == {"4": 1, "6": 1, "33": 1}
    assert (ce["agenda_desde"], ce["agenda_hasta"]) == (antes["agenda_desde"], antes["agenda_hasta"])
    assert ce["disponible_desde"] == _disp(cur, ll)["ocurrido_en"] + timedelta(minutes=30)
    assert _hechos(cur, e) == []
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None
    _reconstruido_igual(cur, esc, c["id"])
    # C100: si el recálculo baja el tope por caso por debajo de sus intentos, lo cierra aunque la última sea una 33.
    r = db.uno(cur, """SELECT accion, motivo FROM invoke.recalculo_objetivos(
                            %(e)s, invoke.config_recalculo(%(e)s) || '{"tope_caso": 1}', now(), NULL,
                            invoke.config_recalculo(%(e)s)) WHERE caso_id = %(c)s""", {"e": e["id"], "c": c["id"]})
    assert (r["accion"], r["motivo"]) == ("cerrado", "tope_intentos"), r


@pytest.mark.parametrize("principal", [33, 3])
def test_r108_3_en_la_cadena_el_tope_de_la_33_no_levanta_suplente_por_la_disposicion_del_secundario(cur, esc, principal):
    """Revisión: el principal da 33 y el secundario 6, que levanta suplente. La quinta cadena cierra el caso por el tope
    de la 33 (la regla del principal): ninguna 33 activa un suplente, aunque el hecho que cerró sea la 6 del
    secundario. Con el principal en 3 Ocupado (que sí es intento) sigue como en C105: levanta el suplente."""
    adm = _admin(esc)
    e = _estudio_cadena(esc, llamar_secundarios=True, sustitutos_habilitados=True, tope_intentos_caso=20)
    estudios.actualizar(cur, e["id"], {"condiciones_suplente": [{"tabla": "telefono", "codigo": 6, "levanta": True}]},
                        adm.uid)
    _regla(cur, e, principal, espera=0, tope=5)
    _regla(cur, e, 6, espera=0, tope=10)
    t = _caso_con(esc, e, "099 108 301", "099 108 302")
    with _como_superusuario(cur):
        cur.execute("UPDATE invoke.caso SET identificador = 'T1' WHERE id = %s", (t["id"],))
    s = esc.caso(e, guia_id=_guia_suplentes(cur, e), sustituto="T1", grupo_sustituto=1)
    for _ in range(5):
        ((caso, _, l1),) = _reservar(cur, e)
        assert caso == t["id"]
        if principal == 33:
            _falla_de_red(cur, t["id"], l1)
        else:
            _sin_respuesta(cur, t["id"], l1, 3)
        ((caso, numero, l2),) = _reservar(cur, e)
        assert (caso, numero) == (t["id"], "99108302")
        _sin_respuesta(cur, t["id"], l2, 6)
    ce = esc.caso_estado(t["id"])
    assert (ce["estado"], ce["motivo_cierre"]) == ("cerrado", "tope_disposicion")
    assert ce["intentos_por_disposicion"] == {"6": 5, str(principal): 5}
    if principal == 33:
        assert _hechos(cur, e) == [] and not _activo(esc, s)
    else:
        (h,) = _hechos(cur, e)
        assert h["datos"]["disparo"]["codigo"] == 6 and _activo(esc, s)
    _reconstruido_igual(cur, esc, t["id"])


def test_r108_3_el_recalculo_coincide_con_el_tope_de_la_33(cur, esc):
    """C100: con la misma configuración el recálculo no hace nada; si se baja el tope de la 33 por debajo de las que
    ya tiene el caso, lo cierra por tope de disposición, como el núcleo."""
    e = _estudio_cadena(esc)
    _regla(cur, e, 33, espera=0, tope=5)
    c = esc.caso(e)
    for _ in range(3):
        ((_, _, ll),) = _reservar(cur, e)
        _falla_de_red(cur, c["id"], ll)
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None
    _regla(cur, e, 33, espera=0, tope=3)
    r = db.uno(cur, """SELECT accion, motivo FROM invoke.recalculo_objetivos(%s, invoke.config_recalculo(%s), now())
                       WHERE caso_id = %s""", (e["id"], e["id"], c["id"]))
    assert (r["accion"], r["motivo"]) == ("cerrado", "tope_disposicion"), r


def test_r108_3_v1_y_v2_sin_cambios_en_la_proyeccion(cur, esc):
    for v in (1, 2):
        e = _estudio_cadena(esc, version_diccionario=v)
        _regla(cur, e, 6, espera=0)
        c = esc.caso(e)
        ((_, _, ll),) = _reservar(cur, e)
        _sin_respuesta(cur, c["id"], ll, 6)
        ce = esc.caso_estado(c["id"])
        assert (ce["intentos"], ce["intentos_por_franja"], ce["intentos_por_disposicion"]) == (1, {"todo": 1}, {"6": 1})
        ((_, _, l2),) = _reservar(cur, e)
        with pytest.raises(psycopg.errors.RaiseException, match="no es una disposición de intento"), \
                cur.connection.transaction():
            _falla_de_red(cur, c["id"], l2)


def test_0053_nucleo_solo_cambia_el_contador_por_disposicion():
    """Las funciones que la 0053 rehace son las de antes con solo lo de C108."""
    m53 = M0053.read_text()
    inicio = "CREATE OR REPLACE FUNCTION invoke.aplicar_evento_caso_0004(e invoke.evento)"
    viejo, nuevo = _cuerpo(_migracion("0050"), inicio), _cuerpo(m53, inicio)
    contador = "ce.intentos_por_disposicion := jsonb_set(ce.intentos_por_disposicion, ARRAY[v_cod::text],"
    # Revisión: además, el tope por caso lo corta solo una disposición que cuenta como intento.
    _solo_cambia(viejo, nuevo, [contador, "to_jsonb(COALESCE((ce.intentos_por_disposicion ->> v_cod::text)::int, 0) + 1));",
                                "ce.intentos >= est.tope_intentos_caso THEN"])
    assert "ELSIF dt.cuenta_intento AND ce.intentos >= est.tope_intentos_caso THEN" in nuevo
    # El contador por disposición estaba dentro del IF de cuenta_intento y ahora va después.
    fin_if = lambda t: t.index("    END IF;\n", t.index("IF dt.cuenta_intento THEN"))  # noqa: E731
    assert viejo.index(contador) < fin_if(viejo) and fin_if(nuevo) < nuevo.index(contador)
    _solo_cambia(_sql_de(_migracion("0048"), "CREATE FUNCTION invoke.candidato_recalculo("),
                 _sql_de(m53, "CREATE OR REPLACE FUNCTION invoke.candidato_recalculo("),
                 ["CREATE", "SELECT ((ce.intentos > 0 OR ce.intentos_por_disposicion <> '{}'::jsonb)",
                  "SELECT (ce.intentos > 0"])
    _solo_cambia(_sql_de(_migracion("0044"), "CREATE FUNCTION invoke.condiciones_suplente(p_estudio bigint)"),
                 _sql_de(m53, "CREATE OR REPLACE FUNCTION invoke.condiciones_suplente(p_estudio bigint)"),
                 ["CREATE", "AND (d.estado = 'final' OR d.cuenta_intento)"])
    m48 = _migracion("0048")
    _solo_cambia(_sql_de(m48, "CREATE OR REPLACE FUNCTION invoke.tasa_contacto_observada("),
                 _sql_de(m53, "CREATE OR REPLACE FUNCTION invoke.tasa_contacto_observada("),
                 ["AND NOT l.descartada AND l.disp_tel IS NOT NULL"])
    _solo_cambia(_sql_de(m48, "CREATE OR REPLACE FUNCTION invoke.tablero_calcular("),
                 _sql_de(m53, "CREATE OR REPLACE FUNCTION invoke.tablero_calcular("),
                 ["dtv.cuenta_intento AS cuenta_vig", "AS intentos,", "AS contactos_humanos", "fallas_red",
                  "count(*) FILTER (WHERE NOT descartada AND atendida_en IS NULL",
                  "AND causa_fin IN (SELECT q.codigo::text FROM invoke.causa_q850 q WHERE q.de_red)",
                  "COALESCE(v.frescos, 0), COALESCE(v.reintentos, 0)"])
    _solo_cambia(_cuerpo(_migracion("0003"), "CREATE FUNCTION invoke.tg_estudio_defectos()"),
                 _cuerpo(m53, "CREATE OR REPLACE FUNCTION invoke.tg_estudio_defectos()"),
                 ["CREATE", "IF TG_OP = 'UPDATE' THEN", "INSERT INTO invoke.regla_reintento",
                  "SELECT NEW.id, codigo_telefono", "FROM invoke.regla_reintento_defecto", "ON CONFLICT DO NOTHING",
                  "RETURN NEW;", "END IF;"])
    # Revisión: el recálculo repite el tope por caso del núcleo; levantar_suplente mira la regla que cerró; clonar y
    # los problemas de un borrador, con una versión base sin una obligatoria.
    inicio = "CREATE OR REPLACE FUNCTION invoke.recalculo_objetivos("
    _solo_cambia(_cuerpo(_migracion("0050"), inicio), _cuerpo(m53, inicio),
                 ["dt.sigue, dt.retener", "u.franja AS u_franja", "WHEN k.intentos >= v_tope"])
    assert "CASE WHEN k.intentos >= v_tope AND (k.u_cuenta IS NOT FALSE OR v_tope_bajo) THEN 'tope_intentos'" in m53
    inicio = "FUNCTION invoke.levantar_suplente(p_ev invoke.evento, p_t timestamptz)"
    viejo, nuevo = _cuerpo(m48, "CREATE " + inicio), _cuerpo(m53, "CREATE OR REPLACE " + inicio)
    corte = nuevo[nuevo.index("  IF ce.motivo_cierre = 'tope_disposicion' THEN\n"):nuevo.index("  SELECT * INTO cond FROM")]
    _solo_cambia(viejo, nuevo.replace(corte, ""), ["CREATE", "v_regla smallint;"])
    m37 = _migracion("0037")
    inicio = "FUNCTION invoke.clonar_diccionario(p_autor text, p_version integer DEFAULT NULL)"
    viejo, nuevo = _cuerpo(m37, "CREATE " + inicio), _cuerpo(m53, "CREATE OR REPLACE " + inicio)
    rechazo = nuevo[nuevo.index("  SELECT format('La versión %s no tiene"):nuevo.index("  IF EXISTS (SELECT 1 FROM invoke.diccionario_borrador)")]
    _solo_cambia(viejo, nuevo.replace(rechazo, ""), ["CREATE", "v_falta text;"])
    inicio = "FUNCTION invoke.problemas_diccionario(p_borrador bigint)"
    viejo, nuevo = _cuerpo(m37, "CREATE " + inicio), _cuerpo(m53, "CREATE OR REPLACE " + inicio)
    texto = nuevo[nuevo.index("  SELECT CASE WHEN ba.codigo IS NULL"):nuevo.index("  FROM invoke.disposiciones_obligatorias() o")]
    ultima = nuevo[nuevo.index("  LEFT JOIN LATERAL ("):nuevo.index("  WHERE f.codigo IS NULL OR NOT f.incluida")]
    _solo_cambia(viejo, nuevo.replace(texto, "").replace(ultima, ""),
                 ["CREATE", "SELECT format('Falta la disposición %s %s «%s»: no se puede sacar porque %s.',",
                  "CASE o.tabla WHEN 'telefono' THEN 'de teléfono' ELSE 'de encuesta' END, o.codigo,",
                  "COALESCE(ba.etiqueta, '?'), o.porque)"])
    for f in ("recalculo_objetivos(bigint, jsonb, timestamptz, bigint[], jsonb)", "levantar_suplente(invoke.evento, timestamptz)"):
        assert f"ALTER FUNCTION invoke.{f} SECURITY DEFINER SET search_path = invoke, pg_temp;" in m53, f
    viejas = _sql_de(_migracion("0037"), "CREATE FUNCTION invoke.disposiciones_obligatorias()")
    _solo_cambia(viejas, _sql_de(m53, "CREATE OR REPLACE FUNCTION invoke.disposiciones_obligatorias()"),
                 ["CREATE", "('telefono', 33::smallint, 'la registra el sistema cuando la llamada falla por la red del operador"])


def test_0053_la_vista_y_el_detalle_son_los_de_antes_con_la_causa():
    """R108.6: la vista de llamadas es la de la 0048 con `causa_texto` y `sip_fin` al final, y los dos detalles son los
    de la 0027 y la 0029 con las dos columnas al lado de `causa_fin` (DROP y CREATE, con su GRANT de nuevo)."""
    m53 = M0053.read_text()

    def vista(texto):
        i = texto.index("CREATE OR REPLACE VIEW invoke.llamada AS")
        return texto[i:texto.index("WHERE o.tipo = 'llamada_originada';", i)]

    _solo_cambia(vista(_migracion("0048")), vista(m53), [
        "CASE WHEN o.datos ? 'franja' THEN o.datos ->> 'franja' ELSE fp.franja END AS franja",
        "CASE WHEN fin.datos ->> 'causa' IS NOT NULL THEN COALESCE(q.texto, 'causa no descripta') END AS causa_texto",
        "(fin.datos ->> 'sip')              AS sip_fin",
        "LEFT JOIN invoke.causa_q850 q ON q.codigo::text = fin.datos ->> 'causa'"])
    assert vista(m53).index("AS franja,") < vista(m53).index("AS causa_texto") < vista(m53).index("AS sip_fin")
    for n, inicio, alias in (("0027", "CREATE FUNCTION invoke.detalle_llamadas(p_estudio bigint, p_filtro jsonb)", "l"),
                             ("0029", "CREATE FUNCTION invoke.detalle_llamadas_sistema(p_uid text, p_filtro jsonb)", "d")):
        viejo, nuevo = _cuerpo(_migracion(n), inicio), _cuerpo(m53, inicio)
        _solo_cambia(viejo, nuevo, ["amd text, causa_fin text,", f"{alias}.amd, {alias}.causa_fin,"])
        assert "causa_fin text, causa_texto text, sip_fin text, disp_tel smallint" in nuevo
        assert f"{alias}.causa_fin, {alias}.causa_texto, {alias}.sip_fin," in nuevo
        assert f"DROP FUNCTION {inicio.split('(')[0].split()[-1]}(" in m53


# ═════════════════════════════ R108.4 la cadena de secundarios de C105 ═════════════════════════════

@pytest.mark.parametrize("modo", ["power", "preview_auto"])
def test_r108_4_la_33_hace_pasar_al_numero_siguiente(cur, esc, modo):
    """El principal da 33 Falla de red telefónica: se llama al secundario sin soltar el caso. El secundario no contesta:
    la cadena termina con un intento y se reprograma con la regla del principal (33: 30 minutos)."""
    e = _estudio_cadena(esc, modo, llamar_secundarios=True)
    _regla(cur, e, 6, espera=120)
    a = esc.usuario()
    esc.sesion(a, e)
    c = _caso_con(esc, e, "099 108 101", "099 108 102")
    pid = a.participante_id if modo == "preview_auto" else None
    if modo == "power":
        ((_, numero, l1),) = _reservar(cur, e)
        assert numero == "99108101"
    else:
        l1 = estacion.siguiente(cur, a)["caso"]["disparo"]["llamada_id"]
    _falla_de_red(cur, c["id"], l1, participante_id=pid)
    por = "pacer" if modo == "power" else "puesto"
    assert _disp(cur, l1)["datos"]["eslabon"] == {"raiz": l1, "n": 1, "por": por, "sigue": True, "regla": 33}
    assert esc.caso_estado(c["id"])["intentos"] == 0
    assert _abierta(cur, c["id"]) == {"raiz": l1, "n": 1, "por": por}
    if modo == "power":
        ((_, numero, l2),) = _reservar(cur, e)
        assert numero == "99108102"
    else:
        l2 = estacion.disparar(cur, a, c["id"])["llamada_id"]
    _sin_respuesta(cur, c["id"], l2, 6, participante_id=pid)
    d2 = _disp(cur, l2)
    assert d2["datos"]["eslabon"]["sigue"] is False and d2["datos"]["eslabon"]["regla"] == 33
    ce = esc.caso_estado(c["id"])
    assert (ce["intentos"], ce["estado"], ce["asignado_a"]) == (1, "pendiente", None)
    assert ce["intentos_por_disposicion"] == {"33": 1, "6": 1}
    assert ce["disponible_desde"] == d2["ocurrido_en"] + timedelta(minutes=30), "la regla del principal, la 33"
    assert _accion_recalculo(cur, e, c["id"])["accion"] is None
    _reconstruido_igual(cur, esc, c["id"])


def test_r108_4_en_la_cadena_la_33_no_gasta_el_tope(cur, esc):
    e = _estudio_cadena(esc, llamar_secundarios=True, tope_intentos_caso=1)
    c = _caso_con(esc, e, "099 108 201", "099 108 202")
    ((_, _, l1),) = _reservar(cur, e)
    _falla_de_red(cur, c["id"], l1)
    assert _disp(cur, l1)["datos"]["eslabon"]["sigue"] is True, "0 intentos + una 33 no llega al tope de 1"
    ((_, numero, l2),) = _reservar(cur, e)
    assert numero == "99108202"
    _sin_respuesta(cur, c["id"], l2, 6)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["intentos"]) == ("cerrado", "tope_intentos", 1)
    _reconstruido_igual(cur, esc, c["id"])


def test_r108_4_disposiciones_de_eslabon(cur):
    with _como_superusuario(cur):
        assert db.uno(cur, "SELECT invoke.disposiciones_de_eslabon() AS d")["d"] == [3, 6, 7, 8, 9, 31, 33]


# ═════════════════════════════ tablero y tasa de contacto (P1 y DI-282) ═════════════════════════════

def _llamada_con(cur, e, caso, t, causa, codigo, atendida=False, descartada=False, conecta=None):
    """Una llamada de encuesta del pacer con fecha (como la deja el campo) y su desenlace."""
    lid = str(uuid.uuid4())

    def ev(tipo, dt_, **k):
        k.setdefault("estudio_id", e["id"])
        cols = {"tipo": tipo, "ocurrido_en": dt_, "registrado_en": dt_, "caso_id": caso["id"], "llamada_id": lid, **k}
        if "datos" in cols:
            cols["datos"] = db.Jsonb(cols["datos"])
        cur.execute(f"INSERT INTO invoke.evento ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", tuple(cols.values()))

    ev("llamada_originada", t, datos={"tipo": "encuesta", "numero": caso["numero"], "modo": "power",
                                      "telefono_id": caso["telefono_id"]})
    if descartada:
        ev("llamada_descartada", t + timedelta(seconds=5), datos={"motivo": "sin encuestadores disponibles"})
        return lid
    if atendida:
        ev("llamada_atendida", t + timedelta(seconds=5))
    if conecta:
        ev("llamada_conectada", t + timedelta(seconds=6), participante_id=conecta.participante_id)
    ev("llamada_finalizada", t + timedelta(seconds=20), datos={"causa": causa},
       participante_id=conecta.participante_id if conecta else None)
    datos = {"codigo": codigo} if conecta else {"codigo": codigo, "automatica": True, "causa": causa}
    ev("disposicion_telefono", t + timedelta(seconds=21), datos=datos,
       participante_id=conecta.participante_id if conecta else None)
    return lid


def test_p1_tablero_fallas_de_red_por_dia(cur, esc):
    """Cuentan las llamadas no descartadas ni atendidas que terminaron por una causa de red, por causa: anteayer tres
    (41, 34 y 38) y ayer una (42). No cuentan la atendida, la descartada ni las que no son de red."""
    from tests.test_tablero import local

    e = esc.estudio(modo_discado="power", tope_intentos_caso=20)
    hoy = db.uno(cur, "SELECT (now() AT TIME ZONE %s)::date AS d", (e["zona_horaria"],))["d"]
    d1, d2 = hoy - timedelta(days=2), hoy - timedelta(days=1)
    casos = [esc.caso(e) for _ in range(9)]
    for caso, (dia, hh, causa, codigo, kw) in zip(casos, [
            (d1, 10, 41, 33, {}), (d1, 11, 34, 33, {}), (d1, 12, 38, 33, {}),
            (d1, 13, 41, 30, {"atendida": True}),     # atendida: no es una falla de red
            (d1, 14, 41, None, {"descartada": True}),  # descartada
            (d1, 15, 17, 3, {}), (d1, 16, 16, 6, {}),  # causas que no son de red
            (d2, 10, 42, 33, {}), (d2, 11, 19, 6, {})]):
        _llamada_con(cur, e, caso, local(dia, hh), causa, codigo, **kw)
    d = tablero.operativo(cur, e["id"], d1.isoformat(), d2.isoformat())
    assert [s["fallas_red"] for s in d["serie"]] == [3, 1]
    assert d["fallas_red"] == 4
    assert db.uno(cur, "SELECT sum(fallas_red)::int AS n FROM invoke.tablero_dia WHERE estudio_id = %s", (e["id"],))["n"] == 4
    import datetime as dt
    import io

    from openpyxl import load_workbook

    contenido, _ = tablero_excel.operativo(d, dt.datetime.now(dt.timezone.utc))
    ws = load_workbook(io.BytesIO(contenido))["Por día"]
    cab = [c.value for c in ws[1]]
    col = cab.index("Fallas de red")
    assert cab[col - 1] == "Descartadas"
    assert [ws.cell(row=i, column=col + 1).value for i in range(2, ws.max_row + 1)] == [3, 1]


def test_r108_3_el_tablero_y_la_tasa_de_contacto_no_cuentan_la_33_como_intento(cur, esc):
    """Una caída del tronco no baja la contactabilidad: dos 33, un 6 y un 4 son dos intentos y un contacto, en el
    tablero y en la tasa de contacto que usa el pacer (0015: los dos dan el mismo número)."""
    from tests.test_tablero import local

    e = esc.estudio(modo_discado="power", tope_intentos_caso=20)
    a = esc.usuario()
    hoy = db.uno(cur, "SELECT (now() AT TIME ZONE %s)::date AS d", (e["zona_horaria"],))["d"]
    dia = hoy - timedelta(days=1)
    casos = [esc.caso(e) for _ in range(4)]
    _llamada_con(cur, e, casos[0], local(dia, 10), 41, 33)
    _llamada_con(cur, e, casos[1], local(dia, 11), 34, 33)
    _llamada_con(cur, e, casos[2], local(dia, 12), 19, 6)
    _llamada_con(cur, e, casos[3], local(dia, 13), 16, 4, conecta=a)
    d = tablero.operativo(cur, e["id"], dia.isoformat(), dia.isoformat())
    (s,) = d["serie"]
    assert (s["llamadas"], s["intentos"], s["contactos_humanos"], s["fallas_red"]) == (4, 2, 1, 2)
    t = db.uno(cur, "SELECT * FROM invoke.tasa_contacto_observada(%s, NULL, %s)", (e["id"], local(dia, 0)))
    assert (t["intentos"], t["contactos_humanos"]) == (s["intentos"], s["contactos_humanos"]) == (2, 1)


# ═════════════════════════════ R108.5 aviso de caída del tronco ═════════════════════════════

AVISO = "Más del 20 % de las llamadas de los últimos 10 minutos fallan por la red del operador. Revisá el tronco antes de seguir"
CLAVES_AVISO = {"alerta_red_ventana_min": 10, "alerta_red_minimo_llamadas": 20, "alerta_red_umbral_pct": 20}


@pytest.fixture
def auth_dev(monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")


def _reloj(cur):
    """Un reloj fijo, lejos de ahora: lo que otros tests confirman en la base de la corrida no entra en la ventana."""
    return db.uno(cur, "SELECT date_trunc('minute', clock_timestamp()) - interval '30 days' AS t")["t"]


def _llamadas(cur, esc, e, n, causa, desde, hasta):
    """`n` llamadas originadas entre `desde` y `hasta` (repartidas), cada una de un caso, que terminan con `causa`
    (None: sin causa; «sin fin»: todavía timbrando). Como las deja ari: la originada y la finalizada con la causa."""
    paso = (hasta - desde) / max(n - 1, 1)
    for i in range(n):
        c = esc.caso(e)
        t = desde + paso * i
        lid = str(uuid.uuid4())
        for tipo, dt_, datos in (("llamada_originada", t, {"tipo": "encuesta", "numero": c["numero"], "modo": "power",
                                                           "telefono_id": c["telefono_id"]}),
                                 ("llamada_finalizada", t + timedelta(seconds=2), {} if causa is None else {"causa": causa})):
            if tipo == "llamada_finalizada" and causa == "sin fin":
                continue
            cur.execute("""INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, caso_id, llamada_id, datos)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)""", (tipo, dt_, dt_, e["id"], c["id"], lid, db.Jsonb(datos)))


def _evaluar(cur, hasta):
    """La evaluación con un reloj (la que corre ari, `evaluar_alerta_red`, usa ahora). Interna: como superusuario."""
    with _como_superusuario(cur):
        return db.uno(cur, "SELECT invoke._evaluar_alerta_red(%s) AS r", (hasta,))["r"]


def _medicion(cur, hasta):
    return db.uno(cur, "SELECT * FROM invoke.medicion_red_telefonica(%s)", (hasta,))


def _avisos(cur):
    return db.todos(cur, """SELECT id, tipo, ocurrido_en, estudio_id, caso_id, autor, datos FROM invoke.evento
                            WHERE tipo LIKE 'alerta_red%%' ORDER BY ocurrido_en, id""")


def _ejemplo_del_pedido(cur, esc):
    """Tanda A: 30 llamadas originadas hace 15 a 19 minutos, 9 con causa 41 (30 %). Tanda B: 30 hace 1 a 5 minutos, 4
    con causa 41 (13 %). Las demás terminan con 16 (liberación normal)."""
    reloj = _reloj(cur)
    e = esc.estudio(modo_discado="power")
    m = lambda x: timedelta(minutes=x)  # noqa: E731
    _llamadas(cur, esc, e, 9, 41, reloj - m(19), reloj - m(18))
    _llamadas(cur, esc, e, 21, 16, reloj - m(18), reloj - m(15))
    _llamadas(cur, esc, e, 4, 41, reloj - m(5), reloj - m(4))
    _llamadas(cur, esc, e, 26, 16, reloj - m(4), reloj - m(1))
    return reloj, e


def test_r108_5_la_migracion_siembra_los_parametros_del_aviso(cur):
    filas = db.todos(cur, "SELECT clave, valor, descripcion FROM invoke.parametro_global WHERE clave LIKE 'alerta_red%%'")
    assert {f["clave"]: f["valor"] for f in filas} == CLAVES_AVISO
    assert all(f["descripcion"].strip() for f in filas)
    altas = db.todos(cur, """SELECT clave, antes, despues, autor FROM invoke.parametro_global_cambio
                             WHERE clave LIKE 'alerta_red%%' ORDER BY id""")
    assert [(a["clave"], a["antes"], a["despues"], a["autor"]) for a in altas] == [
        ("alerta_red_ventana_min", None, 10, "migración 0053"), ("alerta_red_minimo_llamadas", None, 20, "migración 0053"),
        ("alerta_red_umbral_pct", None, 20, "migración 0053")]


def test_r108_5_parametros_editables_solo_por_la_administracion_y_con_rango(cur, esc, auth_dev):
    """«La ventana de 10 minutos, el mínimo de 20 llamadas y el umbral del 20 % son parámetros del sistema en
    Administración → Telefonía.» Umbral de 1 a 99 %, ventana de 1 a 120 minutos: fuera de rango, 422 con la
    restricción de la base. Solo la administración los ve y los cambia."""
    from tests.test_c90 import _fijar, _pedir

    adm = _admin(esc)
    for clave, valor, restriccion in (("alerta_red_umbral_pct", 100, "parametro_global_alerta_red_umbral"),
                                      ("alerta_red_umbral_pct", 0, "parametro_global_alerta_red_umbral"),
                                      ("alerta_red_ventana_min", 121, "parametro_global_alerta_red_ventana"),
                                      ("alerta_red_minimo_llamadas", 0, "parametro_global_valor_positivo")):
        with pytest.raises(psycopg.errors.CheckViolation) as x, cur.connection.transaction():
            _fijar(cur, adm.uid, clave, valor)
        assert x.value.diag.constraint_name == restriccion
        st, r = _pedir("PUT", f"/api/parametros-globales/{clave}", adm.uid, {"valor": valor})
        assert st == 422 and r["restriccion"] == restriccion
    for clave, valor in (("alerta_red_umbral_pct", 99), ("alerta_red_ventana_min", 120), ("alerta_red_minimo_llamadas", 5)):
        st, r = _pedir("PUT", f"/api/parametros-globales/{clave}", adm.uid, {"valor": valor})
        assert st == 200 and (r["clave"], r["valor"], r["modificado_por"]) == (clave, valor, adm.uid)
    st, g = _pedir("GET", "/api/parametros-globales", adm.uid)
    assert st == 200 and {p["clave"] for p in g["parametros"]} >= set(CLAVES_AVISO)
    assert {(h["clave"], h["antes"], h["despues"]) for h in g["historial"]} >= {
        ("alerta_red_umbral_pct", 20, 99), ("alerta_red_ventana_min", 10, 120), ("alerta_red_minimo_llamadas", 20, 5)}
    m = db.uno(cur, "SELECT ventana_min, minimo, umbral_pct FROM invoke.medicion_red_telefonica()")
    assert (m["ventana_min"], m["minimo"], m["umbral_pct"]) == (120, 5, 99)
    for roles in (("supervisor",), ("encuestador",)):
        u = esc.usuario("Otro", roles=roles)
        assert _pedir("GET", "/api/parametros-globales", u.uid)[0] == 403
        assert _pedir("PUT", "/api/parametros-globales/alerta_red_umbral_pct", u.uid, {"valor": 30})[0] == 403


def test_r108_5_30_llamadas_en_10_minutos_9_con_causa_41_aparece_el_aviso_cuando_baja_a_4_de_30_se_va(cur, esc):
    """El ejemplo del pedido: 30 llamadas en 10 minutos, 9 con causa 41 (30 %): aparece el aviso. Cuando baja a 4 de 30
    (13 %), se va. Queda un evento de inicio y uno de fin, con el porcentaje."""
    from invoke.servicios import observabilidad as obs

    reloj, _ = _ejemplo_del_pedido(cur, esc)
    m = _medicion(cur, reloj - timedelta(minutes=10))
    assert (m["llamadas"], m["fallas"], float(m["porcentaje"]), m["por_causa"], m["supera"]) == (30, 9, 30.0, {"41": 9}, True)
    assert _evaluar(cur, reloj - timedelta(minutes=10)) == "iniciada"
    a = obs.alerta_red(cur)
    assert (a["llamadas"], a["fallas"], a["porcentaje"], a["por_causa"], a["umbral_pct"], a["ventana_min"]) == (
        30, 9, 30.0, {"41": 9}, 20, 10)
    assert obs.texto_alerta_red(a) == AVISO + "."
    m = _medicion(cur, reloj)
    assert (m["llamadas"], m["fallas"], float(m["porcentaje"]), m["baja"]) == (30, 4, 13.3, True)
    assert _evaluar(cur, reloj) == "terminada"
    assert obs.alerta_red(cur) is None
    inicio, fin = _avisos(cur)
    assert (inicio["tipo"], inicio["autor"], inicio["estudio_id"], inicio["caso_id"]) == ("alerta_red_iniciada", "sistema", None, None)
    assert inicio["ocurrido_en"] == reloj - timedelta(minutes=10) and fin["ocurrido_en"] == reloj
    assert (inicio["datos"]["porcentaje"], inicio["datos"]["llamadas"], inicio["datos"]["fallas"]) == (30.0, 30, 9)
    assert (fin["tipo"], fin["datos"]["porcentaje"], fin["datos"]["llamadas"], fin["datos"]["fallas"], fin["datos"]["inicio"]) == (
        "alerta_red_terminada", 13.3, 30, 4, inicio["id"])
    assert set(inicio["datos"]) == {"llamadas", "fallas", "porcentaje", "por_causa", "ventana_min", "minimo", "umbral_pct",
                                    "desde", "hasta"}
    assert set(fin["datos"]) == set(inicio["datos"]) | {"inicio"}
    (ep,) = obs.episodios_red(cur)
    assert (ep["id"], float(ep["porcentaje_inicio"]), ep["llamadas_inicio"], float(ep["porcentaje_fin"]), ep["llamadas_fin"]) == (
        inicio["id"], 30.0, 30, 13.3, 30)


def test_r108_5_con_10_llamadas_aunque_las_10_fallen_no_hay_aviso(cur, esc):
    """No se llegó al mínimo de 20."""
    reloj = _reloj(cur)
    e = esc.estudio(modo_discado="power")
    _llamadas(cur, esc, e, 10, 41, reloj - timedelta(minutes=9), reloj - timedelta(minutes=1))
    m = _medicion(cur, reloj)
    assert (m["llamadas"], m["fallas"], float(m["porcentaje"]), m["supera"], m["baja"]) == (10, 10, 100.0, False, False)
    assert _evaluar(cur, reloj) is None
    assert _avisos(cur) == []


def test_r108_5_mas_del_umbral_es_estricto_y_se_va_al_bajar_del_umbral(cur, esc):
    """«Más del 20 %» y «se va solo cuando el porcentaje baja del umbral»: 4 de 20 (justo 20 %) no lo abre, 5 de 20 sí;
    con el aviso abierto, 4 de 20 lo deja abierto y 3 de 20 lo cierra."""
    reloj = _reloj(cur)
    e = esc.estudio(modo_discado="power")
    m = lambda x: timedelta(minutes=x)  # noqa: E731
    # Cuatro ventanas de 10 minutos que no se pisan, cada una con 20 llamadas.
    for i, fallas in enumerate((4, 5, 4, 3)):
        fin_ventana = reloj + m(15 * i)
        _llamadas(cur, esc, e, fallas, 41, fin_ventana - m(9), fin_ventana - m(8))
        _llamadas(cur, esc, e, 20 - fallas, 16, fin_ventana - m(7), fin_ventana - m(1))
    assert _evaluar(cur, reloj) is None
    assert _evaluar(cur, reloj + m(15)) == "iniciada"
    assert _evaluar(cur, reloj + m(30)) is None
    assert _evaluar(cur, reloj + m(45)) == "terminada"
    assert [a["datos"]["porcentaje"] for a in _avisos(cur)] == [25.0, 15.0]


def test_r108_5_evaluar_dos_veces_no_repite_el_hecho(cur, esc):
    """Idempotente: la segunda evaluación con la misma medición no escribe nada. Con menos del mínimo, un aviso abierto
    sigue abierto (no se va por falta de llamadas: se va cuando baja del umbral)."""
    reloj, _ = _ejemplo_del_pedido(cur, esc)
    t = reloj - timedelta(minutes=10)
    assert [_evaluar(cur, t), _evaluar(cur, t)] == ["iniciada", None]
    vacio = reloj + timedelta(minutes=30)
    assert _medicion(cur, vacio)["llamadas"] == 0
    assert [_evaluar(cur, vacio), _evaluar(cur, vacio)] == [None, None]
    assert [a["tipo"] for a in _avisos(cur)] == ["alerta_red_iniciada"]
    assert _evaluar(cur, reloj) == "terminada" and _evaluar(cur, reloj) is None
    assert [a["tipo"] for a in _avisos(cur)] == ["alerta_red_iniciada", "alerta_red_terminada"]


def test_r108_5_solo_cuentan_las_causas_de_red(cur, esc):
    """34, 38, 41 y 42 (la marca `de_red` de la tabla única) suman; 17, 1, 16, 44, 47, una causa no descripta y una
    llamada sin causa no. Una llamada que todavía timbra cuenta entre las originadas. Las de fuera de la ventana no
    cuentan, de ningún estudio."""
    reloj = _reloj(cur)
    e1, e2 = esc.estudio(modo_discado="power"), esc.estudio(modo_discado="predictivo")
    t0, t1 = reloj - timedelta(minutes=9), reloj - timedelta(minutes=1)
    for causa in (34, 38, 41, 42):
        _llamadas(cur, esc, e1, 1, causa, t0, t1)
    for causa in (17, 1, 16, 44, 47, 99, None, "sin fin"):
        _llamadas(cur, esc, e2, 1, causa, t0, t1)
    _llamadas(cur, esc, e1, 5, 41, reloj - timedelta(minutes=20), reloj - timedelta(minutes=11))   # antes de la ventana
    m = _medicion(cur, reloj)
    assert (m["llamadas"], m["fallas"], m["por_causa"]) == (12, 4, {"34": 1, "38": 1, "41": 1, "42": 1})
    assert m["desde"] == reloj - timedelta(minutes=10) and m["hasta"] == reloj
    assert tel.CAUSAS_DE_RED == {r["codigo"] for r in db.todos(cur, "SELECT codigo FROM invoke.causa_q850 WHERE de_red")}


def test_r108_5_la_aplicacion_no_puede_inventar_el_aviso(cur, esc):
    """Los dos hechos los escribe solo `invoke.evaluar_alerta_red` (definer): invoke_app no puede, ni con la marca de
    transacción puesta, ni llamando a la función interna. Y la base exige su forma y que alternen."""
    datos = {"llamadas": 30, "fallas": 9, "porcentaje": 30.0, "por_causa": {"41": 9}, "ventana_min": 10, "minimo": 20,
             "umbral_pct": 20, "desde": "2026-12-31T20:50:00+00:00", "hasta": "2026-12-31T21:00:00+00:00"}
    insertar = "INSERT INTO invoke.evento (tipo, autor, estudio_id, datos) VALUES (%s, 'sistema', %s, %s)"
    _rechaza(cur, insertar, ("alerta_red_iniciada", None, db.Jsonb(datos)))
    cur.execute("SELECT set_config('invoke.alerta_red', 'evaluando', true)")
    _rechaza(cur, insertar, ("alerta_red_iniciada", None, db.Jsonb(datos)))
    _rechaza(cur, "SELECT invoke._evaluar_alerta_red(NULL)", (), psycopg.errors.InsufficientPrivilege)
    e = esc.estudio()
    reloj, _ = _ejemplo_del_pedido(cur, esc)
    with _como_superusuario(cur):
        cur.execute("SELECT set_config('invoke.alerta_red', 'evaluando', true)")
        _rechaza(cur, insertar, ("alerta_red_terminada", None, db.Jsonb({**datos, "inicio": 1})))   # nada abierto
        _rechaza(cur, insertar, ("alerta_red_iniciada", e["id"], db.Jsonb(datos)))                  # con estudio
        _rechaza(cur, insertar, ("alerta_red_iniciada", None, db.Jsonb({"porcentaje": 30.0})))       # mal formado
        _rechaza(cur, insertar, ("alerta_red_iniciada", None, db.Jsonb({**datos, "inicio": 1})))     # clave de más
        _rechaza(cur, "INSERT INTO invoke.evento (tipo, autor, datos) VALUES ('alerta_red_iniciada', 'pacer', %s)",
                 (db.Jsonb(datos),))
        cur.execute("SELECT set_config('invoke.alerta_red', '', true)")
    assert _evaluar(cur, reloj - timedelta(minutes=10)) == "iniciada"
    (inicio,) = _avisos(cur)
    with _como_superusuario(cur):
        cur.execute("SELECT set_config('invoke.alerta_red', 'evaluando', true)")
        _rechaza(cur, insertar, ("alerta_red_iniciada", None, db.Jsonb(datos)))                     # ya hay uno abierto
        _rechaza(cur, insertar, ("alerta_red_terminada", None, db.Jsonb({**datos, "inicio": inicio["id"] + 1000})))
        _rechaza(cur, """INSERT INTO invoke.evento (tipo, ocurrido_en, autor, datos)
                         VALUES ('alerta_red_terminada', %s, 'sistema', %s)""",
                 (inicio["ocurrido_en"] - timedelta(minutes=1), db.Jsonb({**datos, "inicio": inicio["id"]})))
        cur.execute("SELECT set_config('invoke.alerta_red', '', true)")
    # La aplicación sí evalúa (la función definer): con la medición de ahora no cambia nada.
    assert db.uno(cur, "SELECT current_user AS u")["u"] == "invoke_app"
    assert db.uno(cur, "SELECT invoke.evaluar_alerta_red() AS r")["r"] is None
    assert [a["tipo"] for a in _avisos(cur)] == ["alerta_red_iniciada"]


def test_r108_5_la_medicion_usa_el_indice_por_fecha(cur, esc):
    """Cada 30 s, sobre la ventana y no sobre la historia: la cota de tiempo está en el Index Cond de evento_tipo_idx
    (las cotas van en variables, como `llamadas_en_curso`, DI-210)."""
    from tests.test_c90 import _planes_anidados

    _ejemplo_del_pedido(cur, esc)
    for sql in ("SELECT * FROM invoke.medicion_red_telefonica()", "SELECT invoke.evaluar_alerta_red()"):
        planes = _planes_anidados(cur, sql)
        assert planes, sql
        conds = [c for p in planes for c in re.findall(r'"Index Cond": "([^"]*)"', p) if "llamada_originada" in c]
        assert conds and all("ocurrido_en" in c for c in conds), (sql, planes)


def test_r108_5_no_pausa_el_discador(cur, esc):
    """«No pausa el discador: lo decide la supervisión.» Con el aviso abierto el pacer sigue reservando y el estudio
    queda como estaba; nada en el discador lee el aviso."""
    reloj, _ = _ejemplo_del_pedido(cur, esc)
    assert _evaluar(cur, reloj - timedelta(minutes=10)) == "iniciada"
    e = _estudio_cadena(esc)
    c = esc.caso(e)
    antes = db.uno(cur, "SELECT estado, modo_discado FROM invoke.estudio WHERE id = %s", (e["id"],))
    assert [x[0] for x in _reservar(cur, e)] == [c["id"]]
    assert db.uno(cur, "SELECT estado, modo_discado FROM invoke.estudio WHERE id = %s", (e["id"],)) == antes
    assert "alerta_red" not in (RAIZ / "services" / "pacer" / "main.py").read_text()
    for d in db.todos(cur, """SELECT pg_get_functiondef(p.oid) AS d FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                              WHERE n.nspname = 'invoke' AND p.proname IN ('reservar_casos_pacer', 'tomar_participante_para')"""):
        assert "alerta_red" not in d["d"]


class _Basta(Exception):
    pass


def test_r108_5_ari_evalua_el_aviso_en_su_latido(cur, monkeypatch, caplog):
    """ari lo evalúa cada 30 s, después de latir, con su propio try: una falla queda en el log y el latido sigue."""
    import asyncio
    import logging
    import types

    from services.ari import main as ari

    # La función real, contra la base: sin tráfico no hay aviso.
    assert ari.evaluar_alerta_red() is None
    hechos = []
    resultados = iter(["iniciada", RuntimeError("la base no contesta"), "terminada", None])

    def evaluar():
        hechos.append("evaluar")
        r = next(resultados)
        if isinstance(r, Exception):
            raise r
        return r

    vueltas = []

    async def dormir(segundos):
        vueltas.append(segundos)
        if len(vueltas) == 4:
            raise _Basta()

    monkeypatch.setattr(ari, "latido_ari", lambda puerto: {"asterisk": True})
    monkeypatch.setattr(ari.latidos, "latir", lambda servicio, datos: hechos.append(f"latir {servicio}"))
    monkeypatch.setattr(ari, "evaluar_alerta_red", evaluar)
    monkeypatch.setattr(ari, "asyncio", types.SimpleNamespace(to_thread=asyncio.to_thread, sleep=dormir))
    with caplog.at_level(logging.INFO, logger="invoke.ari"), pytest.raises(_Basta):
        asyncio.run(ari.bucle_latido(None, types.SimpleNamespace(llamadas={})))
    assert hechos == ["latir ari", "evaluar"] * 4 and vueltas == [30] * 4
    mensajes = [(r.levelname, r.getMessage()) for r in caplog.records if r.name == "invoke.ari"]
    assert mensajes == [("WARNING", "aviso de caída del tronco: iniciado"),
                        ("ERROR", "no se pudo evaluar el aviso de caída del tronco"),
                        ("INFO", "aviso de caída del tronco: terminado")]


def test_r108_5_la_sala_refresca_a_todos_los_supervisores(monkeypatch):
    """El aviso es de todo el sistema (sin estudio): su inicio y su fin rehacen la foto de todos los supervisores, con
    o sin estudio elegido. Lo demás sigue como antes (test_api: solo los del estudio y los que no eligieron)."""
    import asyncio

    from services.sala.main import PARA_TODOS, Sala

    assert PARA_TODOS == {"alerta_red_iniciada", "alerta_red_terminada"}
    s = Sala()
    s.supervisores = {"ws1": 1, "ws2": None, "ws3": 2}
    enviados = []

    async def enviar(ws, datos):
        enviados.append((ws, datos["estudio"]))

    monkeypatch.setattr(s, "enviar", enviar)
    monkeypatch.setattr(s, "_foto", lambda est: {"tipo": "sala", "estudio": est})
    for tipo in ("alerta_red_iniciada", "alerta_red_terminada"):
        enviados.clear()
        asyncio.run(s.al_evento({"id": 1, "tipo": tipo, "estudio_id": None, "caso_id": None, "participante_id": None,
                                 "llamada_id": None}))
        asyncio.run(s.difundir_pendientes())
        assert sorted(enviados, key=str) == [("ws1", 1), ("ws2", None), ("ws3", 2)]
    enviados.clear()
    asyncio.run(s.al_evento({"id": 2, "tipo": "pacer_ajuste", "estudio_id": 1, "caso_id": None, "participante_id": None,
                             "llamada_id": None}))
    asyncio.run(s.difundir_pendientes())
    assert sorted(enviados, key=str) == [("ws1", 1), ("ws2", None)]
    enviados.clear()
    asyncio.run(s.difundir_pendientes())
    assert enviados == []
    assert dict(s.destinatarios({1})) == {1: ["ws1"], None: ["ws2"]}


def test_r108_5_la_foto_trae_el_aviso(cur, esc):
    """El cartel de la sala sale de la foto: con el aviso abierto trae su medición; sin aviso, None. Quien entra o
    cambia de estudio también lo ve."""
    from services.sala.main import Sala

    e = esc.estudio()
    assert Sala._foto(e["id"])["alerta_red"] is None and Sala._foto(None)["alerta_red"] is None
    reloj, _ = _ejemplo_del_pedido(cur, esc)
    _evaluar(cur, reloj - timedelta(minutes=10))
    for est in (None, e["id"]):
        a = Sala._foto(est)["alerta_red"]
        assert (a["porcentaje"], a["llamadas"], a["fallas"], a["umbral_pct"], a["ventana_min"]) == (30.0, 30, 9, 20, 10)
        assert a["iniciada_en"] == reloj - timedelta(minutes=10)
    _evaluar(cur, reloj)
    assert Sala._foto(None)["alerta_red"] is None


def test_r108_5_observabilidad_pinta_rojo_con_el_aviso(cur, esc):
    from invoke.servicios import observabilidad as obs

    hora = {"originadas": 0, "fallas_tronco": 0}
    assert obs.semaforo_telefonia(hora, {})[0] == "verde"
    color, motivos = obs.semaforo_telefonia(hora, {}, alerta={"umbral_pct": 20, "ventana_min": 10})
    assert (color, motivos) == ("rojo", [AVISO + "."])
    est = obs.estado(cur)
    assert est["alerta_red"]["vigente"] is None and est["alerta_red"]["episodios"] == []
    assert est["alerta_red"]["medicion"]["minimo"] == 20 and "No pausa el discador" in est["alerta_red"]["regla"]
    assert AVISO + "." not in est["telefonia"]["motivos"]
    reloj, _ = _ejemplo_del_pedido(cur, esc)
    _evaluar(cur, reloj - timedelta(minutes=10))
    est = obs.estado(cur)
    assert est["alerta_red"]["vigente"]["porcentaje"] == 30.0
    assert len(est["alerta_red"]["episodios"]) == 1 and est["alerta_red"]["episodios"][0]["fin"] is None
    assert est["telefonia"]["semaforo"] == "rojo" and AVISO + "." in est["telefonia"]["motivos"]
    assert est["general"]["semaforo"] == "rojo" and f"Telefonía: {AVISO}." in est["general"]["motivos"]
    assert "aviso de caída del tronco" in obs.REGLAS["telefonia"]


def test_r108_5_auditoria_traduce_los_dos_tipos(cur, esc):
    """Para verlo después: los dos hechos, en palabras, con el porcentaje. Son técnicos y sin estudio."""
    from invoke.dominio import auditoria as dom

    reloj, _ = _ejemplo_del_pedido(cur, esc)
    _evaluar(cur, reloj - timedelta(minutes=10))
    _evaluar(cur, reloj)
    inicio, fin = _avisos(cur)
    ctx = dom.Contexto()
    assert dom.describir(inicio, ctx) == ("Aviso de caída del tronco: 30 % de 30 llamadas de los últimos 10 minutos "
                                          "fallaron por la red (umbral 20 %)")
    assert dom.describir(fin, ctx) == "Terminó el aviso de caída del tronco: 13,3 % de 30 llamadas"
    assert all(dom.grupo(a["tipo"]) == "tecnico" and dom.autor({**a, "participante_id": None}) == "sistema"
               for a in (inicio, fin))
    assert dom.describir({"tipo": "alerta_red_iniciada", "datos": {}}, ctx) == "alerta_red_iniciada"


def test_0053_check_not_valid_y_validarlo_pasa(cur):
    """La última sentencia de la 0053: los 70 tipos de la 0052 más los dos del aviso, 72, NOT VALID; validarlo pasa."""
    from tests.test_c91_c99 import _sentencias, _tipos_del_check

    sentencias, _ = _sentencias(M0053)
    assert sentencias[-2] == "ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check"
    assert sentencias[-1].startswith("ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check")
    assert sentencias[-1].endswith("NOT VALID")
    lista = lambda texto: set(re.findall(r"'([a-z_]+)'", re.findall(  # noqa: E731
        r"ADD CONSTRAINT evento_tipo_check CHECK \(tipo IN \((.*?)\)\) NOT VALID;", texto, re.S)[-1]))
    assert lista(M0053.read_text()) == lista(_migracion("0052")) | {"alerta_red_iniciada", "alerta_red_terminada"}
    tipos, validada = _tipos_del_check(cur)
    assert tipos == lista(M0053.read_text()) and len(tipos) == 72 and validada is False
    with _como_superusuario(cur):
        with cur.connection.transaction():
            cur.execute("ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check")
            assert _tipos_del_check(cur)[1] is True
            raise psycopg.Rollback()


# ═════════════════════════════ R108.6 la causa Q.850 de cada llamada, en detalle ═════════════════════════════

def _llamada_41(cur, esc, **extra):
    """El ejemplo del pedido: una llamada del puesto, a un estudio en la versión 3, que termina con causa 41. ari
    (el traductor real contra la base) deja la finalizada y la 33 automática con la causa y su texto."""
    e = esc.estudio()
    a, sup = esc.usuario("Ana Pérez"), esc.usuario("Sup", roles=("supervisor",))
    esc.sesion(a, e)
    c = esc.caso(e, telefono="099123456")
    assert estacion.siguiente_caso(cur, a)["id"] == c["id"]
    ll = str(estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})["llamada_id"])
    _fin(ll, 41, **extra)
    hoy = db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date::text AS d", (e["zona_horaria"],))["d"]
    return e, a, sup, c, ll, hoy


class _Destino:
    """El bucket del trabajo de descargas, en memoria."""
    bucket = "b"

    def __init__(self):
        self.guardado = {}

    def escribir(self, objeto, tipo="application/zip"):
        import contextlib
        import io

        @contextlib.contextmanager
        def _w():
            buf = io.BytesIO()
            yield buf
            self.guardado[objeto] = (buf.getvalue(), tipo)
        return _w()

    def borrar(self, objeto):
        self.guardado.pop(objeto, None)


def _csv(contenido):
    import csv
    import io

    texto = contenido.decode("utf-8-sig") if isinstance(contenido, bytes) else contenido
    filas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    return [dict(zip(filas[0], f)) for f in filas[1:]], filas[0]


def test_r108_6_un_test_verifica_que_cada_causa_de_causas_y_las_cuatro_de_red_tienen_texto_en_la_tabla(cur):
    assert set(tel._CAUSAS) | {34, 38, 41, 42} <= set(tel.TEXTOS_CAUSA)
    en_la_base = {f["codigo"] for f in db.todos(cur, "SELECT codigo FROM invoke.causa_q850")}
    assert set(tel._CAUSAS) | {34, 38, 41, 42} <= en_la_base
    assert all(tel.TEXTOS_CAUSA[c].strip() for c in set(tel._CAUSAS) | tel.CAUSAS_DE_RED)


def test_r108_6_la_tabla_de_la_base_es_la_de_python(cur):
    """Una tabla única: la de la base y su gemela de Python dicen lo mismo (código, texto y si es de red)."""
    filas = db.todos(cur, "SELECT codigo, texto, de_red FROM invoke.causa_q850")
    assert {f["codigo"]: f["texto"] for f in filas} == tel.TEXTOS_CAUSA
    assert {f["codigo"] for f in filas if f["de_red"]} == tel.CAUSAS_DE_RED


def test_r108_6_ejemplos_del_pedido():
    # «41 Falla temporaria», «34 Sin circuito disponible», «17 Usuario ocupado», «1 Número no asignado».
    assert [(c, tel.texto_causa(c)) for c in (41, 34, 17, 1)] == [
        (41, "Falla temporaria"), (34, "Sin circuito disponible"), (17, "Usuario ocupado"), (1, "Número no asignado")]
    # Las otras dos de red, con el texto de la tabla del pedido.
    assert (tel.texto_causa(38), tel.texto_causa(42)) == ("Red fuera de servicio", "Congestión del equipo de conmutación")
    # «Una causa que no está en la tabla se muestra con su número y "causa no descripta"».
    assert tel.texto_causa(99) == "causa no descripta"
    assert tel.describir_causa(99) == "causa 99, causa no descripta"
    assert tel.describir_causa(41) == "causa 41, Falla temporaria"
    assert tel.describir_causa("41") == "causa 41, Falla temporaria"   # como viene de la vista (texto)
    assert tel.texto_causa(None) is None and tel.describir_causa(None) is None


def test_r108_6_la_exportacion_del_detalle_de_llamadas_trae_causa_fin_41_y_causa_texto_falla_temporaria(cur, esc, monkeypatch):
    from invoke.servicios import detalle_llamadas
    from services.descargas import main as trabajo

    e, a, sup, c, ll, hoy = _llamada_41(cur, esc)
    rango = {"desde": hoy, "hasta": hoy}
    # La descarga directa (C32): `causa_texto` va al lado de `causa_fin`.
    contenido, _, _ = detalle_llamadas.descargar(cur, sup, e["id"], rango)
    (fila,), cab = _csv(contenido)
    i = cab.index("causa_fin")
    assert cab[i:i + 3] == ["causa_fin", "causa_texto", "sip_fin"]
    assert (fila["causa_fin"], fila["causa_texto"]) == ("41", "Falla temporaria")
    assert (fila["disp_tel"], fila["disp_tel_etiqueta"], fila["disp_tel_automatica"]) == (
        "33", "Falla de red telefónica", "sí")
    # Lo que se ve antes de bajar, igual.
    r = detalle_llamadas.resumen(cur, sup, e["id"], rango)
    assert dict(zip(r["columnas"], r["primeras"][0]))["causa_texto"] == "Falla temporaria"
    # El de todo el sistema (C55), con las mismas columnas.
    adm = _admin(esc)
    contenido, _, _ = detalle_llamadas.descargar_sistema(cur, adm, {**rango, "estudios": [e["id"]]})
    (fila,), cab = _csv(contenido)
    i = cab.index("causa_fin")
    assert cab[i:i + 2] == ["causa_fin", "causa_texto"]
    assert (fila["causa_fin"], fila["causa_texto"]) == ("41", "Falla temporaria")
    # Y el pedido grande, que arma el trabajo de descargas.
    did = db.uno(cur, "SELECT invoke.pedir_detalle_llamadas(%s, %s, %s, 'invoke', 100) AS id",
                 (e["id"], sup.uid, db.Jsonb(rango)))["id"]
    d = trabajo.tomar()
    assert d["id"] == did
    destino = _Destino()
    trabajo.procesar(d, lector=None, destino=destino)
    assert db.uno(cur, "SELECT estado FROM invoke.descarga WHERE id = %s", (did,))["estado"] == "lista"
    ((contenido, _),) = destino.guardado.values()
    (fila,), cab = _csv(contenido)
    assert (fila["causa_fin"], fila["causa_texto"]) == ("41", "Falla temporaria")


def test_r108_6_detalle_causa_desconocida_y_sin_causa(cur, esc):
    """Una causa que no está en la tabla dice «causa no descripta»; una llamada sin fin no tiene causa ni texto."""
    e = esc.estudio()
    c1, c2 = esc.caso(e), esc.caso(e)
    llamadas = []
    for c in (c1, c2):
        a = esc.usuario()
        esc.sesion(a, e)
        db.evento(cur, "caso_asignado", caso_id=c["id"], participante_id=a.participante_id)
        llamadas.append(estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})["llamada_id"])
        if c is c1:
            db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=llamadas[-1], datos={"causa": 99})
    v = {str(f["llamada_id"]): f for f in db.todos(
        cur, "SELECT llamada_id, causa_fin, causa_texto, sip_fin FROM invoke.llamada WHERE estudio_id = %s", (e["id"],))}
    assert (v[str(llamadas[0])]["causa_fin"], v[str(llamadas[0])]["causa_texto"]) == ("99", "causa no descripta")
    assert (v[str(llamadas[1])]["causa_fin"], v[str(llamadas[1])]["causa_texto"]) == (None, None)
    assert v[str(llamadas[0])]["sip_fin"] is None


def test_r108_6_la_ficha_del_caso_muestra_causa_41_falla_temporaria_en_ese_intento(cur, esc):
    from invoke.servicios import muestra

    e, a, sup, c, ll, hoy = _llamada_41(cur, esc)
    (h,) = muestra.ficha_caso(cur, c["id"])["historial"]
    assert (str(h["llamada_id"]), h["disp_tel"], h["disp_tel_etiqueta"]) == (ll, 33, "Falla de red telefónica")
    assert h["causa_descripcion"] == "causa 41, Falla temporaria"
    # Una llamada que se conectó no lleva la causa (la puso el encuestador al clasificar).
    c2, b = esc.caso(e), esc.usuario("Beto")
    esc.sesion(b, e)
    db.evento(cur, "caso_asignado", caso_id=c2["id"], participante_id=b.participante_id)
    esc.intento(b, c2, 6, conectar=True)   # finaliza con causa 16
    (h2,) = muestra.ficha_caso(cur, c2["id"])["historial"]
    assert h2["causa"] == "16" and h2["causa_descripcion"] is None
    # Una sin conectar con una causa que no está en la tabla.
    c3, d = esc.caso(e), esc.usuario("Dora")
    esc.sesion(d, e)
    db.evento(cur, "caso_asignado", caso_id=c3["id"], participante_id=d.participante_id)
    l3 = estacion.llamar(cur, d, {"caso_id": c3["id"], "telefono_id": c3["telefono_id"]})["llamada_id"]
    db.evento(cur, "llamada_finalizada", caso_id=c3["id"], llamada_id=l3, datos={"causa": 99})
    (h3,) = muestra.ficha_caso(cur, c3["id"])["historial"]
    assert h3["causa_descripcion"] == "causa 99, causa no descripta"


def test_r108_6_auditoria_disposicion_automatica_con_causa(cur, esc):
    from invoke.dominio import auditoria as dom
    from invoke.servicios import auditoria

    ctx = dom.Contexto(etiquetas_tel={6: "No contesta", 33: "Falla de red telefónica", 4: "Contesta"})

    def ev(tipo, datos):
        return {"id": 1, "tipo": tipo, "ocurrido_en": None, "datos": datos, "autor": "sistema"}

    assert dom.describir(ev("disposicion_telefono", {"codigo": 33, "automatica": True, "causa": 41,
                                                     "causa_texto": "Falla temporaria"}), ctx) == (
        "Disposición de teléfono: 33 Falla de red telefónica (causa 41, Falla temporaria)")
    # Un hecho de antes de C108 (sin causa_texto) toma el texto de la tabla.
    assert dom.describir(ev("disposicion_telefono", {"codigo": 6, "automatica": True, "causa": 41}), ctx) == (
        "Disposición de teléfono: 6 No contesta (causa 41, Falla temporaria)")
    # La del encuestador no lleva agregado, ni la automática sin causa.
    assert dom.describir(ev("disposicion_telefono", {"codigo": 4}), ctx) == "Disposición de teléfono: 4 Contesta"
    assert dom.describir(ev("disposicion_telefono", {"codigo": 6, "automatica": True}), ctx) == (
        "Disposición de teléfono: 6 No contesta")
    assert dom.describir(ev("llamada_finalizada", {"causa": 16}), ctx) == "Llamada finalizada (causa 16, Liberación normal)"
    assert dom.describir(ev("llamada_finalizada", {"causa": 99}), ctx) == "Llamada finalizada (causa 99, causa no descripta)"
    assert dom.describir(ev("prueba_discado_resultado", {"atendio": False, "causa": 1, "causa_texto": "Unallocated"}),
                         ctx) == "Prueba de discado: no atendió (causa 1, Número no asignado)"
    # De punta a punta: la auditoría de caso del ejemplo.
    e, a, sup, c, ll, hoy = _llamada_41(cur, esc)
    r = auditoria.buscar_caso(cur, sup, e["id"], "099 123 456")
    textos = [f["descripcion"] for f in r["lineas"][c["id"]]]
    assert "Llamada finalizada (causa 41, Falla temporaria)" in textos
    assert "Disposición de teléfono: 33 Falla de red telefónica (causa 41, Falla temporaria)" in textos


def test_r108_6_el_evento_de_la_disposicion_automatica_guarda_causa_y_texto(cur, esc):
    # Con el doble de ari: la causa, como hoy, y ahora también su texto (también en una que no es de red).
    for causa, codigo, texto in ((41, 33, "Falla temporaria"), (17, 3, "Usuario ocupado"), (99, 6, "causa no descripta")):
        d = _doble(33)
        Traductor(d).manejar({"type": "ChannelDestroyed", "channel": {"id": "L41"}, "cause": causa})
        assert d.eventos[-1] == ("disposicion_telefono", {"llamada_id": "L41", "caso_id": 5, "ocurrido_en": None,
                                                          "datos": {"codigo": codigo, "automatica": True,
                                                                    "causa": causa, "causa_texto": texto}})
    # Sin causa, sin texto.
    d = _doble(33)
    Traductor(d).manejar({"type": "ChannelDestroyed", "channel": {"id": "L41"}})
    assert d.eventos[-1][1]["datos"] == {"codigo": 6, "automatica": True, "causa": None}
    # En la base, el hecho que deja ari.
    e, a, sup, c, ll, hoy = _llamada_41(cur, esc)
    disp = db.uno(cur, "SELECT autor, datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_telefono'",
                  (ll,))
    assert disp["datos"] == {"codigo": 33, "automatica": True, "causa": 41, "causa_texto": "Falla temporaria"}


def test_p1_codigo_sip_del_channel_destroyed(cur, esc):
    """«Guardar también el código SIP final de la llamada (por ejemplo 503), cuando Asterisk lo tenga»: ari lo toma de
    `tech_cause` del ChannelDestroyed que ya recibe (no le pregunta nada a Asterisk, ADR-003)."""
    def finalizada(**extra):
        d = _doble(33)
        Traductor(d).manejar({"type": "ChannelDestroyed", "channel": {"id": "L41"}, "cause": 41, **extra})
        return next(c["datos"] for tipo, c in d.eventos if tipo == "llamada_finalizada")

    assert finalizada(tech_cause=503) == {"causa": 41, "sip": 503}
    assert finalizada(tech_cause="404") == {"causa": 41, "sip": 404}
    # Sin el campo (un Asterisk que no lo manda) o con algo que no es un código SIP, no se guarda.
    for extra in ({}, {"tech_cause": None}, {"tech_cause": 0}, {"tech_cause": 41}, {"tech_cause": 700},
                  {"tech_cause": "x"}, {"tech_cause": True}):
        assert finalizada(**extra) == {"causa": 41}, extra
    # De punta a punta: el detalle de llamadas lo muestra en `sip_fin`.
    from invoke.servicios import detalle_llamadas

    e, a, sup, c, ll, hoy = _llamada_41(cur, esc, tech_cause=503)
    fin = db.uno(cur, "SELECT datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_finalizada'", (ll,))
    assert fin["datos"] == {"causa": 41, "sip": 503}
    contenido, _, _ = detalle_llamadas.descargar(cur, sup, e["id"], {"desde": hoy, "hasta": hoy})
    (fila,), _ = _csv(contenido)
    assert (fila["causa_fin"], fila["causa_texto"], fila["sip_fin"]) == ("41", "Falla temporaria", "503")
    e2, a2, sup2, c2, l2, _ = _llamada_41(cur, esc)
    assert db.uno(cur, "SELECT sip_fin FROM invoke.llamada WHERE llamada_id = %s", (l2,))["sip_fin"] is None


def test_observabilidad_usa_la_tabla_unica(cur, esc):
    from invoke.servicios import observabilidad as obs

    assert not hasattr(obs, "_Q850")
    assert obs.CAUSAS_TRONCO <= set(tel.TEXTOS_CAUSA) and tel.CAUSAS_DE_RED <= obs.CAUSAS_TRONCO
    t0 = db.uno(cur, "SELECT clock_timestamp() - interval '1 minute' AS t")["t"]
    e = esc.estudio()
    for causa in (41, 41, 17, 1):
        _llamada_con(cur, e, esc.caso(e), db.uno(cur, "SELECT clock_timestamp() AS t")["t"], causa,
                     33 if causa == 41 else 3)
    p = obs._telefonia_periodo(cur, t0)
    assert {"causa": 41, "etiqueta": "Falla temporaria", "n": 2} in p["fallas_por_causa"]
    etiquetas = {c["causa"]: c["etiqueta"] for c in p["causas"]}
    assert (etiquetas["41"], etiquetas["17"], etiquetas["1"]) == ("Falla temporaria", "Usuario ocupado",
                                                                 "Número no asignado")



# ═════════════════════════════ la migración 0053 ═════════════════════════════

def test_0053_forma():
    """Candados primero, como en la 0052 (evento esperando sin tener nada; el resto con NOWAIT), los GRANT exactos
    (los de db/accesos_esperados.txt, ninguno a PUBLIC), sin VALIDATE ni CONCURRENTLY, y las versiones 1 y 2 sin tocar:
    solo se insertan filas de la versión nueva."""
    from tests.test_c91_c99 import _sentencias

    sentencias, bloques = _sentencias(M0053)
    assert sentencias[:2] == ["SET LOCAL lock_timeout = '5s'", "DO_CANDADOS"]
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks == [("invoke.evento", "ACCESS EXCLUSIVE", ""), ("invoke.version_diccionario", "EXCLUSIVE", " NOWAIT"),
                     ("invoke.estudio", "SHARE ROW EXCLUSIVE", " NOWAIT"), ("invoke.tablero_dia", "ACCESS EXCLUSIVE", " NOWAIT")]
    assert "EXCEPTION WHEN lock_not_available" in bloques[0]
    assert all("LOCK TABLE" not in b for b in bloques[1:])
    texto = "\n".join(sentencias)
    assert not re.search(r"\bVALIDATE\b|\bCONCURRENTLY\b|\bPUBLIC\b", texto)
    grants = [re.sub(r"\s+", " ", g) for g in re.findall(r"GRANT [^;]*?TO [a-z_, ]+(?=\n|$)", texto)]
    assert grants == ["GRANT SELECT ON invoke.causa_q850 TO invoke_app, invoke_lectura",
                      "GRANT EXECUTE ON FUNCTION invoke.disposicion_falla_de_red(bigint) TO invoke_app",
                      "GRANT EXECUTE ON FUNCTION invoke.detalle_llamadas(bigint, jsonb), "
                      "invoke.detalle_llamadas_sistema(text, jsonb) TO invoke_app",
                      "GRANT EXECUTE ON FUNCTION invoke.medicion_red_telefonica(timestamptz), invoke.alerta_red_vigente(), "
                      "invoke.evaluar_alerta_red() TO invoke_app"], grants
    accesos = (RAIZ / "db" / "accesos_esperados.txt").read_text().splitlines()
    for linea in ("tabla invoke_app SELECT invoke.causa_q850", "tabla invoke_lectura SELECT invoke.causa_q850",
                  "funcion invoke_app EXECUTE invoke.disposicion_falla_de_red(bigint)",
                  "funcion invoke_app EXECUTE invoke.detalle_llamadas(bigint,jsonb)",
                  "funcion invoke_app EXECUTE invoke.detalle_llamadas_sistema(text,jsonb)",
                  "funcion invoke_app EXECUTE invoke.medicion_red_telefonica(timestamp with time zone)",
                  "funcion invoke_app EXECUTE invoke.alerta_red_vigente()",
                  "funcion invoke_app EXECUTE invoke.evaluar_alerta_red()"):
        assert linea in accesos
    # Las versiones publicadas no se tocan (R80.8): ningún UPDATE ni DELETE sobre el diccionario, ninguna versión fija.
    assert not re.search(r"(UPDATE|DELETE FROM|TRUNCATE)\s+invoke\.(disposicion_|regla_reintento_defecto|version_)", texto)
    assert not re.search(r"version_diccionario\s*=\s*[12]\b", texto)
    dicc = bloques[1]
    assert dicc.count("INSERT INTO invoke.") == 5 and dicc.count("v_nueva,") >= 4
    assert "v_nueva integer := invoke.ultima_version_diccionario() + 1" in dicc
    # El disparador de la 33 corre después de evento_validar (por nombre), que ya mira la versión del estudio.
    assert re.search(r"CREATE TRIGGER evento_validar_falla_de_red BEFORE INSERT ON invoke\.evento\s+FOR EACH ROW WHEN "
                     r"\(NEW\.tipo = 'disposicion_telefono' AND NEW\.datos ->> 'codigo' = '33'\)", texto)
    assert "evento_validar" < "evento_validar_falla_de_red"
    assert re.search(r"CREATE TRIGGER estudio_defectos_version AFTER UPDATE OF version_diccionario ON invoke\.estudio\s+"
                     r"FOR EACH ROW WHEN \(NEW\.version_diccionario IS DISTINCT FROM OLD\.version_diccionario\)", texto)
    # La columna nueva del tablero va al final y antes de rehacer tablero_calcular (RETURNS SETOF tablero_dia).
    i_col = sentencias.index("ALTER TABLE invoke.tablero_dia ADD COLUMN fallas_red integer NOT NULL DEFAULT 0")
    i_fun = next(i for i, s in enumerate(sentencias) if s.startswith("CREATE OR REPLACE FUNCTION invoke.tablero_calcular("))
    assert i_col < i_fun


def test_0053_la_tabla_de_causas(cur):
    filas = db.todos(cur, "SELECT codigo, texto, de_red FROM invoke.causa_q850 ORDER BY codigo")
    assert [f["codigo"] for f in filas] == [1, 2, 3, 16, 17, 18, 19, 20, 21, 22, 27, 28, 31, 34, 38, 41, 42, 44, 47]
    assert {f["codigo"]: f["texto"] for f in filas} == tel.TEXTOS_CAUSA
    # La aplicación la lee y no la escribe.
    with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
        cur.execute("UPDATE invoke.causa_q850 SET texto = 'otra' WHERE codigo = 41")
    with _como_superusuario(cur):
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            cur.execute("INSERT INTO invoke.causa_q850 VALUES (200, 'fuera de rango', false)")
