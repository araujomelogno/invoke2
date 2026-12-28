"""C100 (specs/INVOKE 2 — C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md).

Un test por criterio de aceptación, con el número del requisito y los ejemplos de la especificación. Lo que es regla
vive en la base (migración 0048); la administración le pregunta. La parte del navegador está en
tests/js/c100.test.mjs. Secciones por requisito.
"""
from __future__ import annotations

import datetime as dt
import os
import uuid

import psycopg
import pytest

from invoke import db
from invoke.enrutador import ErrorHttp
from invoke.servicios import estacion, estudios, tablero
from tests.test_c64_c69 import DOMINGO, MARTES, MVD, SABADO, _ev, _llamada, _local, _lo_que_se_publica

MANANA_TARDE = (("manana", "09:00", "16:30"), ("tarde", "16:30", "21:00"))
TIPOS_CON_FRANJA = ("llamada_originada", "llamada_descartada", "caso_asignado", "disposicion_encuesta")


def _admin(esc):
    return esc.usuario("Adm", roles=("administrador",))


def _estudio(esc, franjas=MANANA_TARDE, **params):
    return esc.estudio(franjas=franjas, zona_horaria="America/Montevideo", **params)


def _intento(cur, e, caso, quien, t_disp, codigo):
    """Un intento cuya disposición de teléfono es exactamente a `t_disp` (la llamada se origina 4 minutos antes)."""
    lid = str(uuid.uuid4())
    _ev(cur, e, "llamada_originada", t_disp - dt.timedelta(minutes=4), caso_id=caso["id"], llamada_id=lid,
        participante_id=quien.participante_id,
        datos={"tipo": "encuesta", "numero": caso["numero"], "modo": "preview", "telefono_id": caso["telefono_id"]})
    _ev(cur, e, "llamada_finalizada", t_disp - dt.timedelta(seconds=10), caso_id=caso["id"], llamada_id=lid,
        participante_id=quien.participante_id, datos={"causa": 16})
    _ev(cur, e, "disposicion_telefono", t_disp, caso_id=caso["id"], llamada_id=lid,
        participante_id=quien.participante_id, datos={"codigo": codigo})
    return lid


def _datos_originada(cur, llamada_id):
    return db.uno(cur, "SELECT datos, ocurrido_en, estudio_id FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'",
                  (llamada_id,))


def _franja_de(cur, e, t):
    return db.uno(cur, "SELECT invoke.franja_de(%s, %s) AS f", (e["id"], t))["f"]


def _control(cur, e, prendido):
    cur.execute("UPDATE invoke.estudio SET control_franjas = %s WHERE id = %s", (prendido, e["id"]))


def _proximo(cur, e, t, ventana, previa, por_franja):
    return db.uno(cur, "SELECT invoke.calcular_proximo_intento(%s, %s, %s, %s, %s) AS t",
                  (e["id"], t, ventana, previa, db.Jsonb(por_franja)))["t"]


def _cierre(cur, e, t):
    return db.uno(cur, "SELECT invoke.cierre_de_operacion(%s, %s) AS t", (e["id"], t))["t"]


def _ultimo_modificado(cur, e):
    return db.uno(cur, """SELECT autor, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado'
                          ORDER BY id DESC LIMIT 1""", (e["id"],))


def _ayer():
    return (dt.datetime.now(MVD) - dt.timedelta(days=1)).date()


def _como_superusuario(cur):
    """RESET ROLE dentro de un bloque: la fixture trabaja como invoke_app."""
    class _Ctx:
        def __enter__(self):
            cur.execute("RESET ROLE")

        def __exit__(self, *_):
            cur.execute("SET ROLE invoke_app")
    return _Ctx()


# ═════════════════════════════ R100.5 franjas cambiables con el estudio en campo ═════════════════════════════

def test_r100_5_se_puede_editar_una_franja_de_un_estudio_que_ya_llamo(cur, esc):
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    _llamada(cur, e, esc.caso(e), a, _local(MARTES, 17), 6)
    assert db.uno(cur, "SELECT invoke.estudio_primera_llamada(%s) AS t", (e["id"],))["t"] == _local(MARTES, 17)
    assert "franjas_fijas_desde" not in estudios.obtener(cur, e["id"])
    # Criterio: la mañana pasa de 9:00–16:30 a 9:00–13:00 (y la tarde arranca a las 13:00) con el estudio ya en campo.
    nuevas = [{"nombre": "manana", "desde": "09:00", "hasta": "13:00"}, {"nombre": "tarde", "desde": "13:00", "hasta": "21:00"}]
    r = estudios.actualizar(cur, e["id"], {"franjas": nuevas}, adm.uid)
    assert {(f["tipo_dia"], f["nombre"], str(f["desde"])[:5], str(f["hasta"])[:5]) for f in r["franjas"]} == {
        (t, n, d, h) for t in ("semana", "sabado", "domingo") for n, d, h in (("manana", "09:00", "13:00"), ("tarde", "13:00", "21:00"))}
    ev = _ultimo_modificado(cur, e)
    assert ev["autor"] == adm.uid and ev["datos"]["accion"] == "parametros"
    cambio = ev["datos"]["cambios"]["franjas"]
    assert {"tipo_dia": "semana", "nombre": "manana", "desde": "09:00:00", "hasta": "16:30:00"} in cambio["antes"]
    assert {"tipo_dia": "semana", "nombre": "manana", "desde": "09:00:00", "hasta": "13:00:00"} in cambio["despues"]
    assert len(cambio["antes"]) == len(cambio["despues"]) == 6
    # Guardar las mismas franjas (la pantalla las manda siempre) no toca la tabla ni deja rastro de franjas.
    n = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado'", (e["id"],))["n"]
    estudios.actualizar(cur, e["id"], {"franjas": nuevas}, adm.uid)
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado'",
                  (e["id"],))["n"] == n
    # Y la base ya no lo frena, aunque alguien escriba la tabla a mano (como invoke_app).
    for sql in ("UPDATE invoke.franja SET hasta = '22:00' WHERE estudio_id = %s AND nombre = 'tarde'",
                "INSERT INTO invoke.franja (estudio_id, tipo_dia, nombre, desde, hasta) VALUES (%s, 'semana', 'noche', '22:00', '23:00')",
                "DELETE FROM invoke.franja WHERE estudio_id = %s AND nombre = 'noche'"):
        cur.execute(sql, (e["id"],))
    assert not db.uno(cur, "SELECT 1 AS x FROM pg_trigger WHERE tgname = 'franja_congelada'")
    # Sin franjas no se guarda (como antes).
    with pytest.raises(ErrorHttp, match="al menos una franja"):
        estudios.actualizar(cur, e["id"], {"franjas": []}, adm.uid)


def test_r100_5_cada_llamada_guarda_su_franja_al_originarse(cur, esc):
    # Por el puesto: la franja del instante en que se originó (la del estudio de prueba cubre todo el día).
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario()
    esc.sesion(a, e)
    caso = esc.caso(e)
    assert estacion.siguiente_caso(cur, a)["id"] == caso["id"]
    ll = estacion.llamar(cur, a, {"caso_id": caso["id"], "telefono_id": caso["telefono_id"]})
    o = _datos_originada(cur, ll["llamada_id"])
    assert "franja" in o["datos"] and o["datos"]["franja"] == _franja_de(cur, e, o["ocurrido_en"])
    # Lo que ya agregaba otro disparador sigue (los dos BEFORE suman sus claves sin pisarse).
    assert o["datos"]["numero_normalizado"] and o["datos"]["tipo_numero"]
    assert db.uno(cur, "SELECT franja FROM invoke.llamada WHERE llamada_id = %s", (ll["llamada_id"],))["franja"] == o["datos"]["franja"]
    # Por el pacer (reservar_casos_pacer inserta en la base, sin Python).
    p = esc.estudio(modo_discado="power")
    b = esc.usuario()
    esc.sesion(b, p)
    esc.caso(p)
    lid = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 1)", (p["id"],))[0]["llamada_id"]
    o = _datos_originada(cur, lid)
    assert "franja" in o["datos"] and o["datos"]["franja"] == _franja_de(cur, p, o["ocurrido_en"])
    # Fuera de toda franja la clave está y vale null; un domingo guarda la franja del domingo (C67).
    d = _estudio(esc)
    cur.execute("INSERT INTO invoke.franja (estudio_id, tipo_dia, nombre, desde, hasta) VALUES (%s, 'domingo', 'tarde domingo', '21:00', '23:00')",
                (d["id"],))
    c, z = esc.caso(d), esc.usuario()
    fuera = _datos_originada(cur, _intento(cur, d, c, z, _local(MARTES, 22, 4), 6))["datos"]
    assert "franja" in fuera and fuera["franja"] is None
    assert _datos_originada(cur, _intento(cur, d, c, z, _local(DOMINGO, 22, 4), 6))["datos"]["franja"] == "tarde domingo"
    assert _datos_originada(cur, _intento(cur, d, c, z, _local(SABADO, 10, 4), 6))["datos"]["franja"] == "manana"


def test_r100_5_la_franja_la_pone_la_base(cur, esc):
    """Es un hecho del momento, no un dato de quien inserta: una franja que viene en el evento se reemplaza."""
    e = _estudio(esc)
    caso, a = esc.caso(e), esc.usuario()
    lid = str(uuid.uuid4())
    _ev(cur, e, "llamada_originada", _local(MARTES, 10), caso_id=caso["id"], llamada_id=lid, participante_id=a.participante_id,
        datos={"tipo": "encuesta", "numero": caso["numero"], "modo": "preview", "franja": "inventada"})
    assert _datos_originada(cur, lid)["datos"]["franja"] == "manana"


def test_r100_5_los_eventos_que_ubica_el_tablero_guardan_su_franja(cur, esc):
    """Los cuatro tipos que el tablero ubica en una franja (DI-49); los demás no la llevan."""
    e = esc.estudio(modo_discado="power")
    a = esc.usuario()
    esc.sesion(a, e)
    esc.caso(e)
    desde = db.uno(cur, "SELECT COALESCE(max(id), 0) AS m FROM invoke.evento")["m"]
    lid = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 1)", (e["id"],))[0]["llamada_id"]
    caso_id = db.uno(cur, "SELECT caso_id FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'", (lid,))["caso_id"]
    db.evento(cur, "llamada_descartada", caso_id=caso_id, llamada_id=lid, datos={"motivo": "sin_agente"})
    m = _estudio(esc)
    caso, b = esc.caso(m), esc.usuario()
    db.evento(cur, "caso_asignado", estudio_id=m["id"], caso_id=caso["id"], participante_id=b.participante_id,
              datos={"paso": "prueba"})
    _llamada(cur, m, caso, b, _local(MARTES, 10), 4, encuesta=3)
    ev = db.todos(cur, """SELECT tipo, datos, ocurrido_en, estudio_id FROM invoke.evento
                          WHERE id > %s AND estudio_id IN (%s, %s) ORDER BY id""", (desde, e["id"], m["id"]))
    con = {x["tipo"] for x in ev if "franja" in x["datos"]}
    assert con == set(TIPOS_CON_FRANJA), con
    for x in ev:
        if x["tipo"] in TIPOS_CON_FRANJA:
            assert x["datos"]["franja"] == db.uno(cur, "SELECT invoke.franja_de(%s, %s) AS f", (x["estudio_id"], x["ocurrido_en"]))["f"]
    assert all("franja" not in x["datos"] for x in ev if x["tipo"] in ("disposicion_telefono", "llamada_finalizada",
                                                                        "llamada_conectada"))
    assert next(x for x in ev if x["tipo"] == "disposicion_encuesta")["datos"]["franja"] == "manana"


def test_r100_5_manana_de_9_a_13_la_llamada_de_ayer_a_las_15_sigue_en_manana(cur, esc):
    """Criterio: la mañana pasa de 9:00–16:30 a 9:00–13:00. Una llamada de ayer a las 15:00 sigue en «mañana» en el
    tablero y en el CDR. Para el tope por franja del caso, esa llamada cuenta en la franja que hoy cubre las 15:00."""
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario("Ana")
    caso = esc.caso(e)
    ayer = _ayer()
    lid = _intento(cur, e, caso, a, _local(ayer, 15, 4), 6)
    antes = tablero.operativo(cur, e["id"], desde=str(ayer), hasta=str(ayer))
    assert {f["franja"]: f["llamadas"] for f in antes["por_franja"]} == {"manana": 1, "tarde": 0}
    assert esc.caso_estado(caso["id"])["intentos_por_franja"] == {"manana": 1}

    estudios.actualizar(cur, e["id"], {"franjas": [{"nombre": "manana", "desde": "09:00", "hasta": "13:00"},
                                                   {"nombre": "tarde", "desde": "13:00", "hasta": "21:00"}]}, adm.uid)
    assert _franja_de(cur, e, _local(ayer, 15)) == "tarde"
    assert db.uno(cur, "SELECT franja FROM invoke.llamada WHERE llamada_id = %s", (lid,))["franja"] == "manana"
    # El tablero: tablero_actualizar rehace ayer con tablero_calcular, y la llamada sigue en la mañana.
    despues = tablero.operativo(cur, e["id"], desde=str(ayer), hasta=str(ayer))
    assert {f["franja"]: f["llamadas"] for f in despues["por_franja"]} == {"manana": 1, "tarde": 0}
    assert db.todos(cur, "SELECT dia, franja, llamadas FROM invoke.tablero_dia WHERE estudio_id = %s AND llamadas > 0",
                    (e["id"],)) == [{"dia": ayer, "franja": "manana", "llamadas": 1}]
    # El CDR compatible y su descarga.
    cdr = db.uno(cur, "SELECT intentos_manana, intentos_tarde FROM invoke.cdr_compat WHERE uniqueid = %s", (lid,))
    assert (cdr["intentos_manana"], cdr["intentos_tarde"]) == (1, 0)
    det = db.todos(cur, "SELECT intentos_manana, intentos_tarde FROM invoke.detalle_llamadas_cdr(%s, %s)",
                   (e["id"], db.Jsonb({"desde": str(ayer), "hasta": str(ayer)})))
    assert [(r["intentos_manana"], r["intentos_tarde"]) for r in det] == [(1, 0)]
    # La tasa de contacto del pacer.
    desde = _local(ayer, 0)
    assert db.uno(cur, "SELECT intentos FROM invoke.tasa_contacto_observada(%s, 'manana', %s)", (e["id"], desde))["intentos"] == 1
    assert db.uno(cur, "SELECT intentos FROM invoke.tasa_contacto_observada(%s, 'tarde', %s)", (e["id"], desde))["intentos"] == 0
    # El tope por franja: la próxima disposición del caso recuenta por la hora con las franjas de hoy.
    _intento(cur, e, caso, a, _local(ayer, 19, 4), 6)
    assert esc.caso_estado(caso["id"])["intentos_por_franja"] == {"tarde": 2}
    assert db.uno(cur, "SELECT invoke.recuento_por_franja(%s, invoke.config_recalculo(%s)) AS r",
                  (caso["id"], e["id"]))["r"] == {"tarde": 2}


def test_r100_5_reconstruir_tablero_tras_cambiar_franjas_da_lo_mismo(cur, esc):
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    ayer = _ayer()
    for hh, cod, enc in ((10, 6, None), (15, 4, 3), (18, 3, None), (22, 6, None)):
        _llamada(cur, e, esc.caso(e), a, _local(ayer, hh), cod, encuesta=enc)
    tablero.operativo(cur, e["id"])
    filas = lambda: db.todos(cur, "SELECT * FROM invoke.tablero_dia WHERE estudio_id = %s ORDER BY dia, franja", (e["id"],))  # noqa: E731
    antes = filas()
    assert {f["franja"] for f in antes if f["llamadas"]} == {"manana", "tarde", "fuera_de_franja"}
    estudios.actualizar(cur, e["id"], {"franjas": [{"nombre": "am", "desde": "08:00", "hasta": "12:00"},
                                                   {"nombre": "pm", "desde": "12:00", "hasta": "23:00"}]}, adm.uid)
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.reconstruir_tablero(%s)", (e["id"],))
    # Lo de hoy (el estudio_modificado) no tiene llamadas: se comparan los días con actividad.
    assert [f for f in filas() if f["llamadas"]] == [f for f in antes if f["llamadas"]]


def test_r100_5_el_tablero_muestra_la_franja_historica_renombrada(cur, esc):
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    ayer = _ayer()
    _llamada(cur, e, esc.caso(e), a, _local(ayer, 10), 6)
    estudios.actualizar(cur, e["id"], {"franjas": [{"nombre": "am", "desde": "09:00", "hasta": "16:30"},
                                                   {"nombre": "tarde", "desde": "16:30", "hasta": "21:00"}]}, adm.uid)
    _llamada(cur, e, esc.caso(e), a, _local(ayer, 11), 6)
    r = tablero.operativo(cur, e["id"], desde=str(ayer), hasta=str(ayer))
    # Las actuales primero, después la histórica con su nombre de entonces: no desaparece en silencio.
    assert [(f["franja"], f["llamadas"]) for f in r["por_franja"]] == [("am", 1), ("tarde", 0), ("manana", 1)]
    assert {(g["franja"]) for g in r["abandono"]["grilla"]} == {"am", "manana"}


def test_r100_5_renombrar_no_deja_huerfanos_en_vivo(cur, esc):
    """Criterio: renombrar una franja no deja intentos huérfanos; el conteo por hora los reubica (en la próxima
    disposición del caso, y la reconstrucción da lo mismo)."""
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    caso = esc.caso(e)
    _intento(cur, e, caso, a, _local(MARTES, 10), 6)
    assert esc.caso_estado(caso["id"])["intentos_por_franja"] == {"manana": 1}
    estudios.actualizar(cur, e["id"], {"franjas": [{"nombre": "am", "desde": "09:00", "hasta": "16:30"},
                                                   {"nombre": "tarde", "desde": "16:30", "hasta": "21:00"}]}, adm.uid)
    _intento(cur, e, caso, a, _local(MARTES, 17), 6)
    vivo = esc.caso_estado(caso["id"])
    assert vivo["intentos_por_franja"] == {"am": 1, "tarde": 1}
    assert vivo["ultima_franja"] == "tarde"
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso["id"],))
    assert esc.caso_estado(caso["id"]) == vivo


def test_r100_5_la_franja_previa_es_inmutable(cur, esc):
    with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
        cur.execute("INSERT INTO invoke.evento_franja_previa VALUES (1, 'manana')")
    for sql in ("UPDATE invoke.evento_franja_previa SET franja = 'x'", "DELETE FROM invoke.evento_franja_previa"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
            cur.execute(sql)
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento_franja_previa")["n"] >= 0   # la lee
    with _como_superusuario(cur):
        cur.execute("INSERT INTO invoke.evento_franja_previa VALUES (-1, 'manana')")
        for sql in ("UPDATE invoke.evento_franja_previa SET franja = 'x' WHERE evento_id = -1",
                    "DELETE FROM invoke.evento_franja_previa WHERE evento_id = -1",
                    "TRUNCATE invoke.evento_franja_previa"):
            with pytest.raises(psycopg.errors.RaiseException, match="inmutable"), cur.connection.transaction():
                cur.execute(sql)


def test_r100_5_el_modo_de_suplentes_sigue_fijo_con_la_primera_llamada(cur, esc):
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    _llamada(cur, e, esc.caso(e), a, _local(MARTES, 10), 6)
    with pytest.raises(ErrorHttp) as err:
        estudios.actualizar(cur, e["id"], {"modo_suplentes": "cuota"}, adm.uid)
    assert err.value.estado == 409 and "quedó fijo con la primera llamada" in err.value.mensaje
    with pytest.raises(psycopg.errors.CheckViolation, match="quedó fijo"), cur.connection.transaction():
        cur.execute("UPDATE invoke.estudio SET modo_suplentes = 'cuota' WHERE id = %s", (e["id"],))
    assert estudios.obtener(cur, e["id"])["suplentes"]["modo_fijo_desde"] == _local(MARTES, 10)


def test_r100_5_la_migracion_conserva_la_franja_de_cada_llamada():
    """Una base en 0047 con un estudio en curso (martes, sábado y domingo, también fuera de franja y una franja solo de
    domingo): después de la 0048 todo lo que se publica da lo mismo, cada llamada tiene la franja que le daba
    `franja_de`, y cambiar después las franjas no mueve ningún reporte. Los estudios existentes quedan con el control de
    franjas prendido."""
    from migrar import migraciones
    from psycopg.rows import dict_row

    from tests.conftest import Escenario

    admin = os.environ["INVOKE_TEST_DSN"]
    nombre = f"invoke_c100_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre
    try:
        todas = migraciones()
        m48 = next(r for r in todas if r.name.startswith("0048"))
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in todas:
                if r.name < m48.name:
                    c.execute(r.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as cur:
                cur.execute("SET ROLE invoke_app")
                esc = Escenario(cur)
                e = esc.estudio(franjas=MANANA_TARDE, zona_horaria="America/Montevideo", tope_intentos_franja=3)
                otro = esc.estudio()
                cur.execute("INSERT INTO invoke.franja (estudio_id, tipo_dia, nombre, desde, hasta) "
                            "VALUES (%s, 'domingo', 'noche domingo', '21:00', '23:00')", (e["id"],))
                a = esc.usuario("Ana")
                casos = [esc.caso(e) for _ in range(5)]
                for i, (dia, hh) in enumerate((d, h) for d in (MARTES, SABADO, DOMINGO) for h in (10, 15, 18, 22)):
                    caso = esc.caso(e) if i % 3 == 1 else casos[i % len(casos)]
                    _llamada(cur, e, caso, a, _local(dia, hh, i), (6, 4, 3)[i % 3], encuesta=(3 if i % 3 == 1 else None))
            c.commit()
            antes = _lo_que_se_publica(c, e)
            franja_antes = {r["llamada_id"]: r["f"] for r in antes["franja_de"]}
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(m48.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            despues = _lo_que_se_publica(c, e)
            llamadas = c.execute("SELECT llamada_id, franja FROM invoke.llamada WHERE estudio_id = %s", (e["id"],)).fetchall()
            sin_franja = c.execute("""SELECT count(*) AS n FROM invoke.evento ev
                                      WHERE ev.tipo = ANY(%s) AND ev.estudio_id IS NOT NULL AND NOT (ev.datos ? 'franja')
                                        AND NOT EXISTS (SELECT 1 FROM invoke.evento_franja_previa p WHERE p.evento_id = ev.id)""",
                                   (list(TIPOS_CON_FRANJA),)).fetchone()["n"]
            previas = c.execute("SELECT count(*) AS n FROM invoke.evento_franja_previa").fetchone()["n"]
            control = c.execute("SELECT bool_and(control_franjas) AS t, count(*) AS n FROM invoke.estudio WHERE id IN (%s, %s)",
                                (e["id"], otro["id"])).fetchone()
            congelada = c.execute("SELECT count(*) AS n FROM pg_trigger WHERE tgname = 'franja_congelada'").fetchone()["n"]
            for caso_id in (r["caso_id"] for r in antes["casos"]):
                c.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso_id,))
            reconstruido = _lo_que_se_publica(c, e)["casos"]
            # Después se cambian las franjas: la mañana hasta las 13, la tarde desde las 13, y la mañana pasa a «am».
            c.execute("UPDATE invoke.franja SET hasta = '13:00' WHERE estudio_id = %s AND nombre = 'manana'", (e["id"],))
            c.execute("UPDATE invoke.franja SET desde = '13:00' WHERE estudio_id = %s AND nombre = 'tarde'", (e["id"],))
            c.execute("UPDATE invoke.franja SET nombre = 'am' WHERE estudio_id = %s AND nombre = 'manana'", (e["id"],))
            cambiado = _lo_que_se_publica(c, e)
            c.rollback()
        assert any(r["intentos_manana"] or r["intentos_tarde"] for r in antes["cdr"]), "el escenario cuenta por franja"
        assert {None, "manana", "tarde", "noche domingo"} <= set(franja_antes.values())
        for k in antes:
            assert despues[k] == antes[k], k
        assert {r["llamada_id"]: r["franja"] for r in llamadas} == franja_antes
        assert sin_franja == 0 and previas >= len(llamadas)
        assert (control["t"], control["n"]) == (True, 2)
        assert congelada == 0
        assert reconstruido == antes["casos"]
        for k in ("cdr", "tablero", "tasa"):
            assert cambiado[k] == antes[k], k
        assert cambiado["franja_de"] != antes["franja_de"], "franja_de (en vivo) sí cambia"
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')


# ═════════════════════════════ La programación de reintentos sobre una foto (DI-234) ═════════════════════════════

_CALCULAR_0034 = """
CREATE FUNCTION pg_temp.calcular_0034(
  p_estudio bigint, p_desde timestamptz, p_ventana text, p_franja_previa text, p_por_franja jsonb
) RETURNS timestamptz LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_tz text; v_tope integer; v_dia date; v_inicio timestamptz; v_fin timestamptz; v_mejor timestamptz;
  v_cualq timestamptz; f record;
BEGIN
  SELECT zona_horaria, tope_intentos_franja INTO v_tz, v_tope FROM invoke.estudio WHERE id = p_estudio;
  IF NOT EXISTS (SELECT 1 FROM invoke.franja WHERE estudio_id = p_estudio) THEN
    RETURN p_desde;
  END IF;
  FOR i IN 0..14 LOOP
    v_dia := (p_desde AT TIME ZONE v_tz)::date + i;
    FOR f IN SELECT * FROM invoke.franja
             WHERE estudio_id = p_estudio AND tipo_dia = invoke.tipo_dia(v_dia) ORDER BY desde LOOP
      CONTINUE WHEN COALESCE((p_por_franja ->> f.nombre)::int, 0) >= v_tope;
      v_inicio := greatest(p_desde, (v_dia + f.desde) AT TIME ZONE v_tz);
      v_fin    := (v_dia + f.hasta) AT TIME ZONE v_tz;
      CONTINUE WHEN v_inicio >= v_fin;
      IF v_cualq IS NULL THEN v_cualq := v_inicio; END IF;
      IF p_ventana = 'cualquiera' OR p_franja_previa IS NULL
         OR (p_ventana = 'misma' AND f.nombre = p_franja_previa)
         OR (p_ventana = 'rotar' AND f.nombre <> p_franja_previa) THEN
        v_mejor := v_inicio;
        EXIT;
      END IF;
    END LOOP;
    EXIT WHEN v_mejor IS NOT NULL;
  END LOOP;
  RETURN COALESCE(v_mejor, v_cualq);
END $$;
"""


def test_calcular_proximo_intento_igual_a_proximo_intento_cfg(cur, esc):
    """Una sola semántica: con el control prendido, el envoltorio da lo mismo que el algoritmo de la 0034 (copiado acá
    tal cual) y que proximo_intento_cfg sobre la foto, en un muestreo de instantes, ventanas, franja previa y
    intentos por franja; franja_en da lo mismo que franja_de."""
    e = _estudio(esc, tope_intentos_franja=2)
    cur.execute("DELETE FROM invoke.franja WHERE estudio_id = %s AND tipo_dia = 'domingo'", (e["id"],))
    cur.execute("UPDATE invoke.franja SET desde = '10:00', hasta = '13:00' WHERE estudio_id = %s AND tipo_dia = 'sabado' AND nombre = 'manana'",
                (e["id"],))
    cur.execute("DELETE FROM invoke.franja WHERE estudio_id = %s AND tipo_dia = 'sabado' AND nombre = 'tarde'", (e["id"],))
    with _como_superusuario(cur):
        cur.execute(_CALCULAR_0034)
        filas = db.todos(cur, """
            SELECT t, v, p, x::text AS x,
                   invoke.calcular_proximo_intento(%(e)s, t, v, p, x) AS nuevo,
                   pg_temp.calcular_0034(%(e)s, t, v, p, x) AS viejo,
                   invoke.proximo_intento_cfg(invoke.config_recalculo(%(e)s), t, v, p, x) AS cfg,
                   invoke.franja_de(%(e)s, t) IS NOT DISTINCT FROM invoke.franja_en(invoke.config_recalculo(%(e)s), t) AS misma_franja
            FROM generate_series(%(t0)s::timestamptz, %(t1)s::timestamptz, interval '47 minutes') t
            CROSS JOIN unnest(ARRAY['misma', 'rotar', 'cualquiera']) v
            CROSS JOIN unnest(ARRAY[NULL, 'manana', 'tarde', 'fuera_de_franja']) p
            CROSS JOIN unnest(ARRAY['{}', '{"manana": 2}', '{"tarde": 5}', '{"manana": 2, "tarde": 2}']::jsonb[]) x""",
                         {"e": e["id"], "t0": _local(SABADO - dt.timedelta(days=1), 0), "t1": _local(DOMINGO + dt.timedelta(days=1), 23)})
    assert len(filas) > 3000
    distintas = [f for f in filas if not (f["nuevo"] == f["viejo"] == f["cfg"])]
    assert distintas == []
    assert all(f["misma_franja"] for f in filas)
    assert any(f["nuevo"] is None for f in filas), "el muestreo incluye el tope por franja (NULL)"
    assert {f["nuevo"].astimezone(MVD).isoweekday() for f in filas if f["nuevo"]} >= {1, 5, 6}


def test_config_recalculo_es_la_foto_de_lo_que_usa_la_programacion(cur, esc):
    e = _estudio(esc, tope_intentos_caso=7, tope_intentos_franja=2)
    cfg = db.uno(cur, "SELECT invoke.config_recalculo(%s) AS c", (e["id"],))["c"]
    assert {k: cfg[k] for k in ("zona", "tope_caso", "tope_franja", "control_franjas")} == {
        "zona": "America/Montevideo", "tope_caso": 7, "tope_franja": 2, "control_franjas": True}
    assert cfg["version_diccionario"] == e["version_diccionario"]
    assert {"tipo_dia": "semana", "nombre": "manana", "desde": "09:00:00", "hasta": "16:30:00"} in cfg["franjas"]
    assert len(cfg["franjas"]) == 6
    assert cfg["reglas"]["6"] == {"espera": 120, "tope": None, "ventana": "rotar"}


# ═════════════════════════════ R100.8 prender y apagar el control de franjas ═════════════════════════════

def test_r100_8_el_control_esta_prendido_por_defecto(cur, esc):
    assert _estudio(esc)["control_franjas"] is True
    nuevo = db.uno(cur, "INSERT INTO invoke.estudio (codigo, nombre) VALUES ('C100N', 'nuevo') RETURNING control_franjas")
    assert nuevo["control_franjas"] is True
    assert estudios.obtener(cur, _estudio(esc)["id"])["control_franjas"] is True
    # Los existentes: test_r100_5_la_migracion_conserva_la_franja_de_cada_llamada.


@pytest.mark.parametrize("franjas", [MANANA_TARDE, (("manana", "09:00", "11:00"), ("tarde", "16:30", "21:00"))],
                         ids=["las 12 en la misma franja", "las 12 fuera de toda franja"])
def test_r100_8_apagado_no_contesta_a_las_10_con_120_min_queda_a_las_12(cur, esc, franjas):
    """Criterio: con el control apagado, un caso con «6 No contesta» a las 10:00 y espera de 120 min queda disponible a
    las 12:00, aunque las 12:00 caigan en la misma franja o fuera de toda franja. Prendido, la ventana «rotar» lo
    manda a la tarde."""
    e = _estudio(esc, franjas=franjas)
    a = esc.usuario()
    prendido, apagado = esc.caso(e), esc.caso(e)
    _intento(cur, e, prendido, a, _local(MARTES, 10), 6)
    assert esc.caso_estado(prendido["id"])["disponible_desde"] == _local(MARTES, 16, 30)
    _control(cur, e, False)
    _intento(cur, e, apagado, a, _local(MARTES, 10), 6)
    ce = esc.caso_estado(apagado["id"])
    assert (ce["estado"], ce["disponible_desde"]) == ("pendiente", _local(MARTES, 12))
    assert _proximo(cur, e, _local(MARTES, 12), "rotar", "manana", {"manana": 9, "tarde": 9}) == _local(MARTES, 12)


def test_r100_8_apagado_no_cierra_por_tope_de_franja_pero_si_por_tope_de_caso_y_de_disposicion(cur, esc):
    e = _estudio(esc, tope_intentos_franja=1, tope_intentos_caso=3)
    a = esc.usuario()
    # Prendido: una de mañana y una de tarde agotan las dos franjas.
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    _intento(cur, e, c, a, _local(MARTES, 17), 6)
    assert (esc.caso_estado(c["id"])["estado"], esc.caso_estado(c["id"])["motivo_cierre"]) == ("cerrado", "tope_franjas")
    _control(cur, e, False)
    # Apagado: el tope por franja no rige; el de caso sí.
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    _intento(cur, e, c, a, _local(MARTES, 17), 6)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["disponible_desde"]) == ("pendiente", _local(MARTES, 19))
    assert ce["intentos_por_franja"] == {"manana": 1, "tarde": 1}
    _intento(cur, e, c, a, _local(MARTES, 19, 30), 6)
    assert (esc.caso_estado(c["id"])["estado"], esc.caso_estado(c["id"])["motivo_cierre"]) == ("cerrado", "tope_intentos")
    # Y el de la disposición.
    cur.execute("UPDATE invoke.regla_reintento SET tope = 2 WHERE estudio_id = %s AND codigo_telefono = 6", (e["id"],))
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    _intento(cur, e, c, a, _local(MARTES, 13), 6)
    assert (esc.caso_estado(c["id"])["estado"], esc.caso_estado(c["id"])["motivo_cierre"]) == ("cerrado", "tope_disposicion")


def test_r100_8_apagado_el_cierre_del_dia_sigue_con_las_franjas(cur, esc):
    """El cierre del día de operación (exclusividad de agendas y reservas, C18 y C23) sigue siendo el fin de la última
    franja del día, con el control en cualquier posición."""
    e = _estudio(esc)
    instantes = [_local(d, h) for d in (MARTES, SABADO, DOMINGO) for h in (8, 12, 20, 22)]
    prendido = [_cierre(cur, e, t) for t in instantes]
    assert prendido[0] == _local(MARTES, 21)
    a = esc.usuario()
    caso = esc.caso(e)
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s)", (e["id"], a.uid))
    cur.execute("SAVEPOINT r")
    hasta_prendido = db.uno(cur, "SELECT invoke.reservar_caso(%s, %s, 'sup', NULL) AS h", (caso["id"], a.participante_id))["h"]
    cur.execute("ROLLBACK TO SAVEPOINT r")
    _control(cur, e, False)
    assert [_cierre(cur, e, t) for t in instantes] == prendido
    hasta_apagado = db.uno(cur, "SELECT invoke.reservar_caso(%s, %s, 'sup', NULL) AS h", (caso["id"], a.participante_id))["h"]
    assert hasta_apagado == hasta_prendido
    assert hasta_apagado == _cierre(cur, e, db.uno(cur, "SELECT clock_timestamp() AS t")["t"])


@pytest.mark.parametrize("prendido", [True, False], ids=["prendido", "apagado"])
def test_r100_8_sin_franjas_funciona_igual_con_el_interruptor_en_cualquier_posicion(cur, esc, prendido):
    """Criterio: un estudio sin franjas sigue funcionando como hoy (sin franjas no hay control): el próximo intento es
    la disposición más la espera y el día cierra a la medianoche."""
    e = _estudio(esc)
    cur.execute("DELETE FROM invoke.franja WHERE estudio_id = %s", (e["id"],))
    _control(cur, e, prendido)
    assert _proximo(cur, e, _local(MARTES, 12), "rotar", "manana", {"manana": 9}) == _local(MARTES, 12)
    assert _cierre(cur, e, _local(MARTES, 12)) == _local(MARTES + dt.timedelta(days=1), 0)
    a = esc.usuario()
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["disponible_desde"], ce["intentos_por_franja"]) == ("pendiente", _local(MARTES, 12),
                                                                                {"fuera_de_franja": 1})


def test_r100_8_prender_o_apagar_deja_estudio_modificado(cur, esc):
    e = _estudio(esc)
    adm = _admin(esc)
    r = estudios.actualizar(cur, e["id"], {"control_franjas": False}, adm.uid)
    assert r["control_franjas"] is False
    ev = _ultimo_modificado(cur, e)
    assert ev["autor"] == adm.uid and ev["datos"] == {"accion": "parametros", "cambios": {"control_franjas": False}}
    estudios.actualizar(cur, e["id"], {"control_franjas": True}, adm.uid)
    assert _ultimo_modificado(cur, e)["datos"]["cambios"] == {"control_franjas": True}
    # Sin cambio no deja nada; y es prendido o apagado.
    n = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado'", (e["id"],))["n"]
    estudios.actualizar(cur, e["id"], {"control_franjas": True}, adm.uid)
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado'",
                  (e["id"],))["n"] == n
    with pytest.raises(ErrorHttp, match="prendido"):
        estudios.actualizar(cur, e["id"], {"control_franjas": "no"}, adm.uid)


def test_r100_8_apagado_las_llamadas_guardan_su_franja_igual(cur, esc):
    e = _estudio(esc)
    _control(cur, e, False)
    a = esc.usuario()
    c = esc.caso(e)
    lid = _intento(cur, e, c, a, _local(MARTES, 17), 6)
    assert _datos_originada(cur, lid)["datos"]["franja"] == "tarde"
    assert db.uno(cur, "SELECT franja FROM invoke.llamada WHERE llamada_id = %s", (lid,))["franja"] == "tarde"
    assert esc.caso_estado(c["id"])["intentos_por_franja"] == {"tarde": 1}
