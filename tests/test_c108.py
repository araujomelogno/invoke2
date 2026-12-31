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


def _fin(llamada, causa):
    """El ChannelDestroyed de una llamada, por el traductor de services/ari contra la base (el puerto real)."""
    from services.ari.main import PuertoReal

    Traductor(PuertoReal(None)).manejar({"type": "ChannelDestroyed", "channel": {"id": llamada}, "cause": causa})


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
                assert any("Falta la disposición de teléfono 33" in x for x in b["problemas"]), b["problemas"]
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
    _solo_cambia(viejo, nuevo, [contador, "to_jsonb(COALESCE((ce.intentos_por_disposicion ->> v_cod::text)::int, 0) + 1));"])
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
    viejas = _sql_de(_migracion("0037"), "CREATE FUNCTION invoke.disposiciones_obligatorias()")
    _solo_cambia(viejas, _sql_de(m53, "CREATE OR REPLACE FUNCTION invoke.disposiciones_obligatorias()"),
                 ["CREATE", "('telefono', 33::smallint, 'la registra el sistema cuando la llamada falla por la red del operador"])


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
                      "GRANT EXECUTE ON FUNCTION invoke.disposicion_falla_de_red(bigint) TO invoke_app"], grants
    accesos = (RAIZ / "db" / "accesos_esperados.txt").read_text().splitlines()
    for linea in ("tabla invoke_app SELECT invoke.causa_q850", "tabla invoke_lectura SELECT invoke.causa_q850",
                  "funcion invoke_app EXECUTE invoke.disposicion_falla_de_red(bigint)"):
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
