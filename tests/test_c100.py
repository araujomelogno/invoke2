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


@pytest.mark.parametrize("prendido", [True, False], ids=["prendido", "apagado"])
def test_r100_8_un_estudio_sin_franjas_guarda_sus_parametros(cur, esc, prendido):
    """Criterio de R100.8 («sin franjas definidas sigue funcionando como hoy, con el interruptor en cualquier
    posición») en la pantalla de Parámetros: manda las franjas con cada Guardar, y sin franjas manda la lista vacía.
    El aviso y el guardado aceptan eso (no es borrarlas): el interruptor y el tope se guardan."""
    e, adm, _, _ = _en_campo(esc, cur)
    cur.execute("DELETE FROM invoke.franja WHERE estudio_id = %s", (e["id"],))
    cuerpo = {"franjas": [], "control_franjas": not prendido, "tope_intentos_caso": 9}
    aviso = estudios.consecuencias(cur, e["id"], cuerpo)
    assert aviso["dispara"] and "franjas" not in aviso["cambios"]
    estudios.actualizar(cur, e["id"], cuerpo, adm.uid)
    est = db.uno(cur, "SELECT control_franjas, tope_intentos_caso FROM invoke.estudio WHERE id = %s", (e["id"],))
    assert (est["control_franjas"], est["tope_intentos_caso"]) == (not prendido, 9)
    assert "franjas" not in _ultimo_modificado(cur, e)["datos"]
    # Borrar todas las franjas de un estudio que sí las tiene sigue sin poderse.
    otro, _, _, _ = _en_campo(esc, cur)
    for f in (estudios.consecuencias, lambda cur, i, d: estudios.actualizar(cur, i, d, adm.uid)):
        with pytest.raises(ErrorHttp, match="al menos una franja"):
            f(cur, otro["id"], {"franjas": []})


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


# ═════════════════════════════ R100.3 qué hace el recálculo con cada caso ═════════════════════════════

TODO_EL_DIA = (("todo", "00:00", "23:59:59"),)
JUEVES = MARTES + dt.timedelta(days=2)
MIERCOLES = MARTES + dt.timedelta(days=1)


def _regla(cur, e, codigo, **cols):
    sets = ", ".join(f"{k} = %s" for k in cols)
    cur.execute(f"UPDATE invoke.regla_reintento SET {sets} WHERE estudio_id = %s AND codigo_telefono = %s",
                (*cols.values(), e["id"], codigo))


def _tope(cur, e, n):
    cur.execute("UPDATE invoke.estudio SET tope_intentos_caso = %s WHERE id = %s", (n, e["id"]))


def _recalcular(cur, e, quien, limite=500):
    from invoke.servicios import recalculo

    rid = recalculo.pedir(cur, e["id"], quien.uid)
    return rid, recalculo.correr(cur, rid, limite)


def _recalculados(cur, e, caso=None):
    return db.todos(cur, """SELECT * FROM invoke.evento WHERE estudio_id = %s AND tipo = 'caso_recalculado'
                            AND (%s::bigint IS NULL OR caso_id = %s) ORDER BY id""",
                    (e["id"], caso and caso["id"], caso and caso["id"]))


def _intentos(cur, e, caso, quien, horarios, codigo=6):
    for t in horarios:
        _intento(cur, e, caso, quien, t, codigo)


SEIS = [_local(MARTES, 10), _local(MARTES, 13), _local(MARTES, 17), _local(MARTES, 19), _local(MIERCOLES, 10),
        _local(MIERCOLES, 13)]


def _agendar(cur, e, caso, quien, t, agenda, clase="hard"):
    """Un intento con «4 Contesta» y la encuesta agendada (5) para `agenda`."""
    lid = _intento(cur, e, caso, quien, t, 4)
    _ev(cur, e, "disposicion_encuesta", t + dt.timedelta(seconds=1), caso_id=caso["id"], llamada_id=lid,
        participante_id=quien.participante_id,
        datos={"codigo": 5, "origen": "encuestador", "agenda_desde": agenda.isoformat(), "clase": clase})


@pytest.mark.parametrize("ventana,antes,despues", [("rotar", _local(MARTES, 16, 30), None),
                                                   ("cualquiera", _local(MARTES, 12), _local(MARTES, 14))])
def test_r100_3_espera_de_no_contesta_120_a_240_toma_14_como_base(cur, esc, ventana, antes, despues):
    """Criterio: espera de «6 No contesta» de 120 a 240 min. Un caso con «No contesta» a las 10:00 pasa a la hora que da
    calcular_proximo_intento con 14:00 como base. Con la ventana «rotar» (la del diccionario) las 14:00 siguen en la
    mañana y la próxima franja sigue siendo la tarde de las 16:30: no cambia y no deja evento (R100.4); con
    «cualquiera», 14:00."""
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    _regla(cur, e, 6, ventana=ventana)
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    assert esc.caso_estado(c["id"])["disponible_desde"] == antes
    _regla(cur, e, 6, espera_min=240)
    esperado = _proximo(cur, e, _local(MARTES, 14), ventana, "manana", {"manana": 1})
    _, r = _recalcular(cur, e, adm)
    assert r["estado"] == "terminado"
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["disponible_desde"]) == ("pendiente", esperado)
    evs = _recalculados(cur, e, c)
    if despues is None:
        assert esperado == antes and evs == []
    else:
        assert esperado == despues and [x["datos"]["accion"] for x in evs] == ["reprogramado"]
        assert evs[0]["datos"]["motivo"] == "proximo_intento"


def test_r100_3_hora_pasada_queda_disponible_ya(cur, esc):
    # «Si la hora resultante ya pasó, el caso queda disponible ya»: se guarda la hora calculada (pasada) y el pool la
    # entrega por <= ahora.
    e = _estudio(esc, franjas=TODO_EL_DIA)
    adm, a = _admin(esc), esc.usuario()
    _regla(cur, e, 6, ventana="cualquiera", espera_min=60 * 24 * 365)
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    assert esc.caso_estado(c["id"])["disponible_desde"] > dt.datetime.now(MVD)
    _regla(cur, e, 6, espera_min=30)
    _recalcular(cur, e, adm)
    assert esc.caso_estado(c["id"])["disponible_desde"] == _local(MARTES, 10, 30)
    assert c["id"] in {x["caso_id"] for x in db.todos(cur, "SELECT caso_id FROM invoke.pool_elegible(%s, now())", (e["id"],))}


def test_r100_3_tope_por_caso_8_a_5_cierra_el_pendiente_con_6(cur, esc):
    e = _estudio(esc, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    c, cinco, fresco = esc.caso(e), esc.caso(e), esc.caso(e)
    _intentos(cur, e, c, a, SEIS)
    _intentos(cur, e, cinco, a, SEIS[:4])
    assert (esc.caso_estado(c["id"])["estado"], esc.caso_estado(c["id"])["intentos"]) == ("pendiente", 6)
    _tope(cur, e, 5)
    _recalcular(cur, e, adm)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["intentos"]) == ("cerrado", "tope_intentos", 6)
    assert [x["datos"]["accion"] for x in _recalculados(cur, e, c)] == ["cerrado"]
    cierre = db.uno(cur, "SELECT autor, datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_cerrado'", (c["id"],))
    assert cierre["autor"] == "sistema" and cierre["datos"]["motivo"] == "tope_intentos" and cierre["datos"]["recalculo"]
    # No se vuelve a entregar; el de 4 intentos y el fresco siguen.
    pool = {x["caso_id"] for x in db.todos(cur, "SELECT caso_id FROM invoke.pool_elegible(%s, now())", (e["id"],))}
    assert c["id"] not in pool and esc.caso_estado(cinco["id"])["estado"] == "pendiente"
    assert _recalculados(cur, e, fresco) == []


def test_r100_3_tope_por_caso_5_a_8_reabre_solo_los_de_tope(cur, esc):
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=5)
    adm, a = _admin(esc), esc.usuario()
    tope, nvll = esc.caso(e), esc.caso(e)
    _intentos(cur, e, tope, a, SEIS[:5])
    _intentos(cur, e, nvll, a, SEIS[:4])
    _intento(cur, e, nvll, a, _local(MIERCOLES, 13), 5)   # «No volver a llamar»
    assert esc.caso_estado(tope["id"])["motivo_cierre"] == "tope_intentos"
    assert (esc.caso_estado(nvll["id"])["estado"], esc.caso_estado(nvll["id"])["intentos"]) == ("cerrado", 5)
    _tope(cur, e, 8)
    _recalcular(cur, e, adm)
    ce = esc.caso_estado(tope["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["cerrado_en"]) == ("pendiente", None, None)
    ev = _recalculados(cur, e, tope)
    assert [(x["datos"]["accion"], x["datos"]["motivo"]) for x in ev] == [("reabierto", "tope")]
    # Disponible a la hora que da la regla desde su última disposición (rotar: la tarde del miércoles).
    assert ce["disponible_desde"] == _local(MIERCOLES, 16, 30)
    assert esc.caso_estado(nvll["id"])["estado"] == "cerrado" and _recalculados(cur, e, nvll) == []


def test_r100_3_reabierto_conserva_intentos_e_historial(cur, esc):
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=3)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intentos(cur, e, c, a, SEIS[:3])
    antes = esc.caso_estado(c["id"])
    historia = db.todos(cur, "SELECT id, tipo FROM invoke.evento WHERE caso_id = %s ORDER BY id", (c["id"],))
    _tope(cur, e, 8)
    _recalcular(cur, e, adm)
    ce = esc.caso_estado(c["id"])
    assert ce["estado"] == "pendiente"
    assert {k: ce[k] for k in ("intentos", "intentos_por_franja", "intentos_por_disposicion", "ultima_disp_tel")} == {
        k: antes[k] for k in ("intentos", "intentos_por_franja", "intentos_por_disposicion", "ultima_disp_tel")}
    despues = db.todos(cur, "SELECT id, tipo FROM invoke.evento WHERE caso_id = %s ORDER BY id", (c["id"],))
    assert despues[:len(historia)] == historia and [x["tipo"] for x in despues[len(historia):]] == ["caso_recalculado"]
    # Y vuelve a cerrarse por tope cuando llega: la próxima disposición cuenta sobre los mismos intentos.
    _tope(cur, e, 4)
    _intento(cur, e, c, a, _local(JUEVES, 10), 6)
    assert esc.caso_estado(c["id"])["motivo_cierre"] == "tope_intentos"


def test_r100_3_agenda_hard_del_jueves_18_sigue_igual(cur, esc):
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _agendar(cur, e, c, a, _local(MARTES, 10), _local(JUEVES, 18))
    antes = esc.caso_estado(c["id"])
    assert (antes["estado"], antes["agenda_desde"], antes["agenda_clase"]) == ("agendado", _local(JUEVES, 18), "hard")
    _regla(cur, e, 6, espera_min=240)
    _regla(cur, e, 4, espera_min=10)
    _tope(cur, e, 5)
    _recalcular(cur, e, adm)
    ce = esc.caso_estado(c["id"])
    assert {k: ce[k] for k in ("estado", "agenda_desde", "agenda_hasta", "agenda_clase", "disponible_desde")} == {
        k: antes[k] for k in ("estado", "agenda_desde", "agenda_hasta", "agenda_clase", "disponible_desde")}
    assert _recalculados(cur, e, c) == []


def test_r100_3_agendado_que_supera_un_tope_se_cierra_y_pierde_la_reserva(cur, esc):
    # Un agendado llegó con intentos == tope (la agenda es la llamada que le queda: el tope se mira en las
    # reintentables). Solo se cierra si el tope bajó respecto de la última corrida (DI-238).
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=5)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intentos(cur, e, c, a, SEIS[:4])
    _agendar(cur, e, c, a, _local(MIERCOLES, 13), _local(JUEVES, 18))
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["intentos"]) == ("agendado", 5)
    assert ce["reservado_para"] == a.participante_id      # la agenda hard reserva el caso para quien agendó
    _recalcular(cur, e, adm)            # la base: tope 5
    assert esc.caso_estado(c["id"])["estado"] == "agendado" and _recalculados(cur, e, c) == []
    _tope(cur, e, 4)
    _recalcular(cur, e, adm)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["agenda_desde"], ce["agenda_clase"]) == ("cerrado", "tope_intentos", None, None)
    assert ce["reservado_para"] is None
    lib = db.uno(cur, "SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'reserva_liberada' ORDER BY id DESC LIMIT 1",
                 (c["id"],))
    assert lib["datos"]["motivo"] == "caso_cerrado"


def test_r100_3_topes_sin_base_solo_si_el_tope_bajo(cur, esc):
    """DI-238: un caso sin base (agendado tras una encuesta) solo se cierra por un tope que bajó; nunca por el de franjas
    ni porque ya estaba en el tope al agendarse."""
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=5)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intentos(cur, e, c, a, SEIS[:4])
    _agendar(cur, e, c, a, _local(MIERCOLES, 13), _local(JUEVES, 18))
    for _ in range(2):
        _recalcular(cur, e, adm)
        assert esc.caso_estado(c["id"])["estado"] == "agendado"
    cur.execute("UPDATE invoke.estudio SET tope_intentos_franja = 1 WHERE id = %s", (e["id"],))
    _recalcular(cur, e, adm)
    assert esc.caso_estado(c["id"])["estado"] == "agendado" and _recalculados(cur, e, c) == []
    _tope(cur, e, 6)
    _recalcular(cur, e, adm)
    _tope(cur, e, 5)                    # bajó de 6 a 5: con 5 intentos, se cierra
    _recalcular(cur, e, adm)
    assert esc.caso_estado(c["id"])["motivo_cierre"] == "tope_intentos"


def test_r100_3_fresco_en_llamada_y_cerrado_por_otro_motivo_no_se_tocan(cur, esc):
    e = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="preview")
    adm, a = _admin(esc), esc.usuario()
    esc.sesion(a, e)
    fresco, en_llamada, nvll = esc.caso(e), esc.caso(e), esc.caso(e)
    _intento(cur, e, nvll, a, _local(MARTES, 10), 5)
    _intento(cur, e, en_llamada, a, _local(MARTES, 10), 6)
    with _como_superusuario(cur):
        cur.execute("UPDATE invoke.caso_estado SET disponible_desde = now() - interval '1 day' WHERE caso_id = %s",
                    (en_llamada["id"],))
        cur.execute("UPDATE invoke.caso_estado SET disponible_desde = now() + interval '1 day' WHERE caso_id = %s",
                    (fresco["id"],))
    assert estacion.siguiente_caso(cur, a)["id"] == en_llamada["id"]
    estacion.llamar(cur, a, {"caso_id": en_llamada["id"], "telefono_id": en_llamada["telefono_id"]})
    assert esc.caso_estado(en_llamada["id"])["estado"] == "en_llamada"
    antes = {c["id"]: esc.caso_estado(c["id"]) for c in (fresco, en_llamada, nvll)}
    _tope(cur, e, 1)
    _regla(cur, e, 6, espera_min=999)
    _recalcular(cur, e, adm)
    assert {c["id"]: esc.caso_estado(c["id"]) for c in (fresco, en_llamada, nvll)} == antes
    assert _recalculados(cur, e) == []


def test_r100_3_asignado_sin_llamada_se_saca_si_cierra_o_queda_en_el_futuro(cur, esc):
    e = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="preview")
    adm, a = _admin(esc), esc.usuario()
    esc.sesion(a, e)
    _regla(cur, e, 6, ventana="cualquiera", espera_min=0)
    futuro, cierra = esc.caso(e), esc.caso(e)
    hace_rato = dt.datetime.now(MVD) - dt.timedelta(hours=2)
    _intento(cur, e, futuro, a, hace_rato, 6)
    _intento(cur, e, cierra, a, hace_rato + dt.timedelta(minutes=1), 6)
    with _como_superusuario(cur):
        cur.execute("UPDATE invoke.caso_estado SET disponible_desde = now() + interval '1 day' WHERE caso_id = %s", (cierra["id"],))
    assert estacion.siguiente_caso(cur, a)["id"] == futuro["id"]
    # Próximo intento en el futuro: sale de la pantalla y queda pendiente para esa hora.
    _regla(cur, e, 6, espera_min=60 * 48)
    rid, _ = _recalcular(cur, e, adm)
    ce = esc.caso_estado(futuro["id"])
    assert (ce["estado"], ce["asignado_a"], ce["disponible_desde"]) == ("pendiente", None, hace_rato + dt.timedelta(hours=48))
    ev = _recalculados(cur, e, futuro)[-1]["datos"]
    assert (ev["accion"], ev["motivo"], ev["estado"]) == ("sacado_de_pantalla", "proximo_intento", "pendiente")
    lib = db.uno(cur, "SELECT participante_id, autor, datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado' "
                      "ORDER BY id DESC LIMIT 1", (futuro["id"],))
    assert lib["participante_id"] == a.participante_id and lib["autor"] == "sistema"
    assert lib["datos"]["motivo"] == "recalculo" and lib["datos"]["automatica"] is True and lib["datos"]["recalculo"] == rid
    assert lib["datos"]["detalle"].startswith("Este caso ya no corresponde llamarlo: su próximo intento es el ")
    assert esc.estado(a)["caso_id"] is None
    # La liberación no cuenta como intento ni como disposición.
    assert ce["intentos"] == 1 and ce["ultima_disp_tel"] == 6
    # Cierra: sale de la pantalla y queda cerrado.
    with _como_superusuario(cur):
        cur.execute("UPDATE invoke.caso_estado SET disponible_desde = now() - interval '1 minute' WHERE caso_id = %s", (cierra["id"],))
    _regla(cur, e, 6, espera_min=0)
    assert estacion.siguiente_caso(cur, a)["id"] == cierra["id"]
    _tope(cur, e, 1)
    _recalcular(cur, e, adm)
    ce = esc.caso_estado(cierra["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["asignado_a"]) == ("cerrado", "tope_intentos", None)
    ev = _recalculados(cur, e, cierra)[-1]["datos"]
    assert (ev["accion"], ev["motivo"], ev["estado"]) == ("sacado_de_pantalla", "tope_intentos", "cerrado")
    lib = db.uno(cur, "SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado' ORDER BY id DESC LIMIT 1",
                 (cierra["id"],))
    assert lib["datos"]["detalle"] == "Este caso ya no corresponde llamarlo: está cerrado (llegó al tope de intentos)"


def _titular_y_suplente(cur, esc, e):
    from tests.test_c91_c99 import _guia_suplentes

    t = esc.caso(e, identificador="T1")
    s = esc.caso(e, guia_id=_guia_suplentes(cur, e), sustituto="T1", grupo_sustituto=1)
    return t, s


def _suplentes(cur, e):
    return db.todos(cur, "SELECT caso_id, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'suplente_activado'",
                    (e["id"],))


def test_r100_3_cerrado_por_tope_con_suplente_no_se_reabre(cur, esc):
    e = _estudio(esc, sustitutos_habilitados=True, tope_intentos_caso=2, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    t, s = _titular_y_suplente(cur, esc, e)
    _intentos(cur, e, t, a, SEIS[:2], codigo=8)           # «8 Desconectado» levanta suplente al agotar intentos
    assert esc.caso_estado(t["id"])["motivo_cierre"] == "tope_intentos" and len(_suplentes(cur, e)) == 1
    _tope(cur, e, 5)
    rid, _ = _recalcular(cur, e, adm)
    assert esc.caso_estado(t["id"])["estado"] == "cerrado" and _recalculados(cur, e, t) == []
    fin = db.uno(cur, "SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_terminado' ORDER BY id DESC LIMIT 1",
                 (e["id"],))["datos"]
    assert fin["recalculo"] == rid and fin["totales"]["no_reabre_suplente"] == 1
    consec = db.uno(cur, "SELECT invoke.consecuencias_recalculo(%s, invoke.config_recalculo(%s)) AS c", (e["id"], e["id"]))["c"]
    assert consec["no_reabre_suplente"] == 1 and consec["reabierto"]["tope"] == 0


def test_r100_3_cierre_por_recalculo_levanta_suplente(cur, esc):
    e = _estudio(esc, sustitutos_habilitados=True, tope_intentos_caso=5, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    t, s = _titular_y_suplente(cur, esc, e)
    _intentos(cur, e, t, a, SEIS[:2], codigo=8)
    assert _suplentes(cur, e) == [] and not esc.caso_estado(s["id"])["activo"]
    _tope(cur, e, 2)
    _recalcular(cur, e, adm)
    assert esc.caso_estado(t["id"])["motivo_cierre"] == "tope_intentos"
    (sup,) = _suplentes(cur, e)
    assert sup["caso_id"] == t["id"] and sup["datos"]["motivo_cierre"] == "tope_intentos"
    assert sup["datos"]["disparo"]["tabla"] == "telefono" and sup["datos"]["disparo"]["codigo"] == 8
    assert esc.caso_estado(s["id"])["activo"]


def test_r100_3_gana_el_ultimo(cur, esc):
    from invoke.servicios import recalculo

    e = _estudio(esc)
    adm = _admin(esc)
    primero = recalculo.pedir(cur, e["id"], adm.uid)
    segundo = recalculo.pedir(cur, e["id"], adm.uid)
    assert recalculo.tanda(cur, primero)["estado"] == "abandonado"
    fin = db.uno(cur, """SELECT autor, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_terminado'
                         AND datos ->> 'recalculo' = %s""", (e["id"], str(primero)))
    assert fin["datos"]["resultado"] == "abandonado" and fin["datos"]["reemplazado_por"] == segundo
    assert recalculo.correr(cur, segundo)["estado"] == "terminado"
    assert recalculo.estado(cur, e["id"])["id"] == segundo
    # Un estudio cerrado no recalcula.
    cur.execute("UPDATE invoke.estudio SET estado = 'cerrado', cerrado_en = now() WHERE id = %s", (e["id"],))
    assert recalculo.pedir(cur, e["id"], adm.uid) is None


# ─────────────────────────── R100.3: concurrencia (con commits, en conexiones propias) ───────────────────────────

def _conexion(dsn_base):
    from psycopg.rows import dict_row

    c = psycopg.connect(dsn_base, row_factory=dict_row)
    c.execute("SET ROLE invoke_app")
    return c


# Lo confirmado queda en la base de la sesión de tests (el log no se borra): llamadas de hace tres días, para no
# sumarse a los tests que cuentan las llamadas de hoy de todo el sistema.
HACE_TRES_DIAS = (dt.datetime.now(MVD) - dt.timedelta(days=3)).replace(hour=12, minute=0, second=0, microsecond=0)


def _preparar(dsn_base, n, **params):
    """Un estudio con `n` casos con un «6 No contesta» de hace tres días, confirmado."""
    from tests.conftest import Escenario

    c0 = _conexion(dsn_base)
    cur0 = c0.cursor()
    db.usar_conexion(c0)
    try:
        esc = Escenario(cur0)
        e = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="preview", **params)
        adm, a, b = _admin(esc), esc.usuario(), esc.usuario()
        esc.sesion(b, e)
        _regla(cur0, e, 6, ventana="cualquiera", espera_min=0)
        casos = [esc.caso(e) for _ in range(n)]
        for i, c in enumerate(casos):
            _intento(cur0, e, c, a, HACE_TRES_DIAS + dt.timedelta(minutes=i), 6)
        c0.commit()
    finally:
        db.usar_conexion(None)
        c0.close()
    return e, adm, a, b, casos


def test_r100_3_tanda_no_bloquea_el_pool(dsn_base):
    """Criterio: mientras corre, el discador y el pool siguen entregando: una tanda toma solo sus casos (SKIP LOCKED),
    nunca el estudio entero."""
    e, adm, a, b, casos = _preparar(dsn_base, 4)
    ca, cb = _conexion(dsn_base), _conexion(dsn_base)
    try:
        cura = ca.cursor()
        cura.execute("UPDATE invoke.regla_reintento SET espera_min = 5 WHERE estudio_id = %s AND codigo_telefono = 6", (e["id"],))
        rid = db.uno(cura, "SELECT invoke.pedir_recalculo(%s, %s) AS id", (e["id"], adm.uid))["id"]
        r = db.uno(cura, "SELECT invoke.recalcular_tanda(%s, 2) AS r", (rid,))["r"]
        assert r["estado"] == "corriendo" and r["hechos"] == 2     # la tanda tiene tomados los dos primeros, sin confirmar
        curb = cb.cursor()
        curb.execute("SET lock_timeout = '1s'")
        db.usar_conexion(cb)
        try:
            dado = estacion.siguiente_caso(curb, b)
        finally:
            db.usar_conexion(None)
        assert dado and dado["id"] in {casos[2]["id"], casos[3]["id"]}
        cb.commit()
        ca.commit()
        while r["estado"] not in ("terminado", "abandonado"):
            r = db.uno(cura, "SELECT invoke.recalcular_tanda(%s, 2) AS r", (rid,))["r"]
            ca.commit()
        assert r["estado"] == "terminado"
    finally:
        ca.close()
        cb.close()


def test_r100_3_disposicion_durante_el_recalculo(dsn_base):
    """Un caso que otra transacción tiene tomado (una disposición en vuelo) no frena la tanda: queda para el final y se
    recalcula con la configuración del recálculo cuando se libera; la última vuelta lo espera."""
    import threading
    import time

    e, adm, a, b, casos = _preparar(dsn_base, 3)
    x = casos[1]
    ca, cb = _conexion(dsn_base), _conexion(dsn_base)
    try:
        cura, curb = ca.cursor(), cb.cursor()
        cura.execute("UPDATE invoke.estudio SET tope_intentos_caso = 2 WHERE id = %s", (e["id"],))
        ca.commit()
        _intento(curb, e, x, a, HACE_TRES_DIAS + dt.timedelta(hours=1), 6)   # la disposición en vuelo
        rid = db.uno(cura, "SELECT invoke.pedir_recalculo(%s, %s) AS id", (e["id"], adm.uid))["id"]
        r = db.uno(cura, "SELECT invoke.recalcular_tanda(%s, 10) AS r", (rid,))["r"]
        assert (r["estado"], r["saltados"]) == ("corriendo", 1)
        ca.commit()
        fila = db.uno(cura, "SELECT cursor_caso, pendientes FROM invoke.recalculo WHERE id = %s", (rid,))
        assert fila["cursor_caso"] is None and fila["pendientes"] == [x["id"]]
        # La última vuelta espera al caso: se confirma la disposición medio segundo después.
        out = {}
        hilo = threading.Thread(target=lambda: out.update(r=db.uno(cura, "SELECT invoke.recalcular_tanda(%s, 10) AS r", (rid,))["r"]))
        hilo.start()
        time.sleep(0.5)
        cb.commit()
        hilo.join(10)
        ca.commit()
        assert out["r"]["estado"] == "terminado"
        # La disposición confirmada ya había cerrado el caso con el tope nuevo (2 intentos): el recálculo lo ve cerrado
        # y no tiene nada que hacer; los otros dos (1 intento) siguen pendientes.
        estados = {c["id"]: db.uno(cura, "SELECT estado, motivo_cierre FROM invoke.caso_estado WHERE caso_id = %s", (c["id"],))
                   for c in casos}
        assert estados[x["id"]] == {"estado": "cerrado", "motivo_cierre": "tope_intentos"}
        resto = db.todos(cura, "SELECT * FROM invoke.recalculo_objetivos(%s, invoke.config_recalculo(%s), now()) WHERE accion IS NOT NULL",
                         (e["id"], e["id"]))
        assert resto == []
    finally:
        ca.close()
        cb.close()


# ═════════════════════════════ R100.4 cada caso tocado deja un evento ═════════════════════════════

def test_r100_4_caso_que_no_cambia_no_genera_evento(cur, esc):
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    casos = [esc.caso(e) for _ in range(3)]
    for c in casos:
        _intento(cur, e, c, a, _local(MARTES, 10), 6)
    rid, r = _recalcular(cur, e, adm)
    assert r["estado"] == "terminado" and _recalculados(cur, e) == []
    ini = db.uno(cur, "SELECT autor, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_iniciado'", (e["id"],))
    assert ini["autor"] == adm.uid and ini["datos"]["total"] == 3 and ini["datos"]["motivo"] == "pedido"
    # Una segunda corrida con la misma configuración tampoco.
    _recalcular(cur, e, adm)
    assert _recalculados(cur, e) == []


def test_r100_4_el_evento_trae_recalculo_accion_motivo_y_valores(cur, esc):
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    _regla(cur, e, 6, ventana="cualquiera")
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    _regla(cur, e, 6, espera_min=240)
    rid, _ = _recalcular(cur, e, adm)
    (ev,) = _recalculados(cur, e, c)
    d = ev["datos"]
    assert ev["autor"] == adm.uid
    assert (d["recalculo"], d["accion"], d["motivo"], d["estado"]) == (rid, "reprogramado", "proximo_intento", "pendiente")
    assert dt.datetime.fromisoformat(d["disponible_desde"]) == _local(MARTES, 14)
    assert d["intentos_por_franja"] == {"manana": 1} and d["ultima_franja"] == "manana"
    assert d["antes"]["estado"] == "pendiente" and dt.datetime.fromisoformat(d["antes"]["disponible_desde"]) == _local(MARTES, 12)


def test_r100_4_aplicar_no_relee_la_configuracion(cur, esc):
    # aplicar_evento_caso copia los valores del evento: un caso_recalculado con valores que la configuración no daría
    # queda tal cual (lo escribe la tanda; acá se lo inserta como ella, con la marca y los permisos del dueño).
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    rid, _ = _recalcular(cur, e, adm)
    with _como_superusuario(cur):
        cur.execute("SELECT set_config('invoke.recalculando', %s, true)", (str(rid),))
        _ev(cur, e, "caso_recalculado", dt.datetime.now(MVD), caso_id=c["id"], autor=adm.uid,
            datos={"recalculo": rid, "accion": "reprogramado", "motivo": "proximo_intento", "estado": "pendiente",
                   "disponible_desde": _local(JUEVES, 3, 17).isoformat(), "intentos_por_franja": {"otra": 7},
                   "ultima_franja": "otra"})
        cur.execute("SELECT set_config('invoke.recalculando', '', true)")
    ce = esc.caso_estado(c["id"])
    assert (ce["disponible_desde"], ce["intentos_por_franja"], ce["ultima_franja"]) == (_local(JUEVES, 3, 17), {"otra": 7}, "otra")


def test_r100_4_caso_recalculado_solo_lo_escribe_la_tanda(cur, esc):
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    rid, _ = _recalcular(cur, e, adm)
    datos = {"recalculo": rid, "accion": "reprogramado", "motivo": "proximo_intento", "estado": "pendiente",
             "disponible_desde": _local(JUEVES, 3).isoformat(), "intentos_por_franja": {}}
    for marca in ("", str(rid)):
        cur.execute("SAVEPOINT s")
        cur.execute("SELECT set_config('invoke.recalculando', %s, true)", (marca,))
        with pytest.raises(psycopg.errors.RaiseException, match="solo el recálculo"):
            _ev(cur, e, "caso_recalculado", dt.datetime.now(MVD), caso_id=c["id"], autor=adm.uid, datos=datos)
        cur.execute("ROLLBACK TO SAVEPOINT s")
    for tipo in ("recalculo_iniciado", "recalculo_terminado"):
        cur.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.RaiseException, match="solo el recálculo"):
            _ev(cur, e, tipo, dt.datetime.now(MVD), autor=adm.uid, datos={"recalculo": rid})
        cur.execute("ROLLBACK TO SAVEPOINT s")
    # Y la cola, la aplicación solo la lee.
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        cur.execute("UPDATE invoke.recalculo SET estado = 'terminado' WHERE id = %s", (rid,))
    cur.execute("ROLLBACK TO SAVEPOINT s")


def _fila(cur, caso_id):
    return db.uno(cur, "SELECT * FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))


def test_r100_4_reconstruir_da_lo_mismo_aunque_la_configuracion_cambie_despues(cur, esc):
    e = _estudio(esc, tope_intentos_franja=10, sustitutos_habilitados=False)
    adm, a = _admin(esc), esc.usuario()
    _regla(cur, e, 6, ventana="cualquiera")
    repro, cerrado, reab = esc.caso(e), esc.caso(e), esc.caso(e)
    _intento(cur, e, repro, a, _local(MARTES, 10), 6)
    _intentos(cur, e, cerrado, a, SEIS[:4])
    _intentos(cur, e, reab, a, SEIS[:2])
    _tope(cur, e, 2)
    _intento(cur, e, reab, a, _local(MIERCOLES, 15), 6)     # cerrado por tope en vivo (3 intentos)
    _tope(cur, e, 4)
    _regla(cur, e, 6, espera_min=240)
    _recalcular(cur, e, adm)
    acciones = {x["caso_id"]: x["datos"]["accion"] for x in _recalculados(cur, e)}
    assert acciones == {repro["id"]: "reprogramado", cerrado["id"]: "cerrado", reab["id"]: "reabierto"}
    vivo = {c["id"]: _fila(cur, c["id"]) for c in (repro, cerrado, reab)}
    # La configuración vuelve a cambiar (franjas, espera, tope) y se reconstruye.
    _regla(cur, e, 6, espera_min=15)
    _tope(cur, e, 8)
    cur.execute("UPDATE invoke.franja SET hasta = '12:00' WHERE estudio_id = %s AND nombre = 'manana'", (e["id"],))
    cur.execute("UPDATE invoke.franja SET desde = '12:00' WHERE estudio_id = %s AND nombre = 'tarde'", (e["id"],))
    with _como_superusuario(cur):
        for c in (repro, cerrado, reab):
            cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (c["id"],))
    assert {c["id"]: _fila(cur, c["id"]) for c in (repro, cerrado, reab)} == vivo


def _reconstruida(cur, caso_id):
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso_id,))
    return _fila(cur, caso_id)


def test_r100_4_reconstruir_un_cerrado_por_tope_bajado_con_agenda_previa(cur, esc):
    """Criterio de R100.4 con una agenda en el historial: 3 «6 No contesta», «4 Contesta» con agenda hard para el jueves
    a las 18 y un «6» dentro de la agenda (sigue agendado, 5 intentos). Recálculo con tope 8, después tope 3: queda
    cerrado por tope. Reconstruir no vuelve a programar lo anterior con el tope nuevo (chocaba con el CHECK de
    `caso_estado` en la agenda): parte de lo que dejó el recálculo (DI-235)."""
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=8)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intentos(cur, e, c, a, SEIS[:3])
    _agendar(cur, e, c, a, _local(MIERCOLES, 10), _local(JUEVES, 18))
    _intento(cur, e, c, a, _local(JUEVES, 18, 5), 6)
    assert (esc.caso_estado(c["id"])["estado"], esc.caso_estado(c["id"])["intentos"]) == ("agendado", 5)
    _recalcular(cur, e, adm)
    _tope(cur, e, 3)
    _recalcular(cur, e, adm)
    vivo = _fila(cur, c["id"])
    assert (vivo["estado"], vivo["motivo_cierre"]) == ("cerrado", "tope_intentos")
    assert _reconstruida(cur, c["id"]) == vivo


def test_r100_4_reconstruir_da_lo_mismo_con_casos_que_el_recalculo_no_toca(cur, esc):
    """Criterio de R100.4, cuando la configuración cambia después y el recálculo no deja evento: (a) un caso
    reprogramado y después agendado, con un «6» dentro de la agenda (fijo: la espera nueva no lo toca); (b) un caso
    recalculado que después cerró con una Completa (cerrado por otro motivo: bajar el tope no lo toca); (c) uno cerrado
    por «5 No volver a llamar» cuando se renombra una franja. Reconstruir da la proyección en vivo: cada disposición
    guarda lo que programó con la configuración de su momento (`evento_resultado`)."""
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=8)
    adm, a = _admin(esc), esc.usuario()
    _regla(cur, e, 6, ventana="cualquiera")
    fijo, completa, cinco = esc.caso(e), esc.caso(e), esc.caso(e)
    _intento(cur, e, fijo, a, _local(MARTES, 10), 6)
    _intentos(cur, e, completa, a, SEIS[:3])
    _intento(cur, e, cinco, a, _local(MARTES, 10), 6)
    _intento(cur, e, cinco, a, _local(MARTES, 17), 5)
    _regla(cur, e, 6, espera_min=180)
    _recalcular(cur, e, adm)
    assert {x["caso_id"] for x in _recalculados(cur, e)} == {fijo["id"], completa["id"]}
    _agendar(cur, e, fijo, a, _local(MARTES, 14), _local(JUEVES, 18))
    _intento(cur, e, fijo, a, _local(JUEVES, 18, 10), 6)
    _intento(cur, e, completa, a, _local(MIERCOLES, 10), 6)
    lid = _intento(cur, e, completa, a, _local(JUEVES, 10), 4)
    _ev(cur, e, "disposicion_encuesta", _local(JUEVES, 10, 20), caso_id=completa["id"], llamada_id=lid,
        participante_id=a.participante_id, datos={"codigo": 3, "origen": "encuestador"})
    assert (esc.caso_estado(completa["id"])["estado"], esc.caso_estado(completa["id"])["motivo_cierre"]) == (
        "cerrado", "disposicion_final")
    vivo = {c["id"]: _fila(cur, c["id"]) for c in (fijo, completa, cinco)}
    antes = len(_recalculados(cur, e))
    _regla(cur, e, 6, espera_min=60)
    _tope(cur, e, 4)          # el agendado tiene 3 intentos: sigue; la Completa (5) se reconstruía cerrada por tope
    cur.execute("UPDATE invoke.franja SET nombre = 'am' WHERE estudio_id = %s AND nombre = 'manana'", (e["id"],))
    _recalcular(cur, e, adm)
    nuevos = {x["caso_id"]: x["datos"] for x in _recalculados(cur, e)[antes:]}
    assert completa["id"] not in nuevos and cinco["id"] not in nuevos
    # El agendado solo recuenta sus intentos por franja (R100.5): ni su agenda ni su próximo intento cambian.
    assert (nuevos[fijo["id"]]["accion"], nuevos[fijo["id"]]["motivo"]) == ("reprogramado", "franjas")
    vivo[fijo["id"]] = _fila(cur, fijo["id"])
    for c in (fijo, completa, cinco):
        assert _reconstruida(cur, c["id"]) == vivo[c["id"]]


def test_r100_4_reconstruir_lo_anterior_sin_resultado_guardado_no_choca(cur, esc):
    """Lo anterior a la 0048 no tiene resultado guardado y se reaplica con la configuración vigente. Si el tope bajó
    después, un «6» viejo ya cierra el caso al reaplicarlo; la disposición de teléfono que sigue prueba que en vivo no
    estaba cerrado, y la reconstrucción deshace ese cierre en vez de chocar con el CHECK en la agenda."""
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=8)
    a = esc.usuario()
    c = esc.caso(e)
    _intentos(cur, e, c, a, SEIS[:3])
    _agendar(cur, e, c, a, _local(MIERCOLES, 10), _local(JUEVES, 18))
    _intento(cur, e, c, a, _local(JUEVES, 18, 5), 6)
    with _como_superusuario(cur):
        cur.execute("ALTER TABLE invoke.evento_resultado DISABLE TRIGGER evento_resultado_inmutable")
        cur.execute("DELETE FROM invoke.evento_resultado WHERE caso_id = %s", (c["id"],))
        cur.execute("ALTER TABLE invoke.evento_resultado ENABLE TRIGGER evento_resultado_inmutable")
    _tope(cur, e, 3)
    ce = _reconstruida(cur, c["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["intentos"]) == ("cerrado", "tope_intentos", 5)


def test_r100_4_el_resultado_guardado_es_inmutable_y_no_lo_escribe_la_aplicacion(cur, esc):
    e, adm, a, c = _en_campo(esc, cur)
    with _como_superusuario(cur):
        (fila,) = db.todos(cur, "SELECT * FROM invoke.evento_resultado WHERE caso_id = %s", (c["id"],))
    assert fila["fila"]["intentos"] == 1 and fila["fila"]["ultima_franja"] == "manana"
    for sql in ("SELECT * FROM invoke.evento_resultado WHERE caso_id = %s",
                "INSERT INTO invoke.evento_resultado VALUES (0, %s, '{}')", "DELETE FROM invoke.evento_resultado WHERE caso_id = %s"):
        cur.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(sql, (c["id"],))
        cur.execute("ROLLBACK TO SAVEPOINT s")
    with _como_superusuario(cur):
        cur.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.RaiseException):
            cur.execute("UPDATE invoke.evento_resultado SET fila = '{}' WHERE caso_id = %s", (c["id"],))
        cur.execute("ROLLBACK TO SAVEPOINT s")


def test_reconstruir_no_duplica_caso_cerrado(cur, esc):
    # DI-235: antes de la 0048, cada reconstrucción de un caso cerrado por tope escribía otro caso_cerrado.
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=2)
    a = esc.usuario()
    c = esc.caso(e)
    _intentos(cur, e, c, a, SEIS[:2])
    n = lambda: db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_cerrado'",  # noqa: E731
                       (c["id"],))["n"]
    assert n() == 1
    vivo = _fila(cur, c["id"])
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (c["id"],))
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (c["id"],))
    assert n() == 1 and _fila(cur, c["id"]) == vivo
    # La marca no queda puesta: el próximo cierre en vivo sí deja su hecho.
    d = esc.caso(e)
    _intentos(cur, e, d, a, SEIS[:2])
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_cerrado'", (d["id"],))["n"] == 1


def test_r100_4_recalculo_terminado_con_totales_desde_eventos_y_duracion(cur, esc):
    e = _estudio(esc, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    _regla(cur, e, 6, ventana="cualquiera")
    repro, cierra, igual = esc.caso(e), esc.caso(e), esc.caso(e)
    _intento(cur, e, repro, a, _local(MARTES, 10), 6)
    _intentos(cur, e, cierra, a, SEIS)
    _intento(cur, e, igual, a, _local(MARTES, 10), 3)        # «3 Ocupado»: su regla no cambia
    _recalcular(cur, e, adm)                                 # la base
    _tope(cur, e, 5)
    _regla(cur, e, 6, espera_min=240)
    rid, r = _recalcular(cur, e, adm, limite=1)
    assert r["tandas"] >= 3
    ini = db.uno(cur, "SELECT autor, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_iniciado' "
                      "AND datos ->> 'recalculo' = %s", (e["id"], str(rid)))
    assert ini["autor"] == adm.uid
    assert ini["datos"]["cambios"]["tope_caso"] == {"antes": 8, "despues": 5}
    assert ini["datos"]["cambios"]["reglas"]["6"]["antes"]["espera"] == 120
    fins = db.todos(cur, "SELECT autor, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_terminado' "
                         "AND datos ->> 'recalculo' = %s", (e["id"], str(rid)))
    assert len(fins) == 1 and fins[0]["autor"] == "sistema"
    d = fins[0]["datos"]
    assert d["resultado"] == "terminado" and d["casos"] == 3 and isinstance(d["segundos"], (int, float)) and d["segundos"] >= 0
    assert d["totales"] == {"reprogramado": 1, "cerrado": {"tope_intentos": 1, "tope_disposicion": 0, "tope_franjas": 0},
                            "reabierto": {"tope": 0, "fuera_de_cuota": 0}, "sacado_de_pantalla": 0, "no_reabre_suplente": 0}
    with _como_superusuario(cur):
        assert d["totales"] == {**db.uno(cur, "SELECT invoke.totales_recalculo(%s) AS t", (rid,))["t"], "no_reabre_suplente": 0}


def test_r100_2_el_aviso_cuenta_lo_mismo_que_la_corrida(cur, esc):
    # El núcleo es uno: el aviso (sin escribir) da los totales que después deja la corrida.
    e = _estudio(esc, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    _regla(cur, e, 6, ventana="cualquiera")
    for horarios in (SEIS, SEIS[:2], SEIS[:1]):
        _intentos(cur, e, esc.caso(e), a, horarios)
    _tope(cur, e, 5)
    _regla(cur, e, 6, espera_min=240)
    n = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s", (e["id"],))["n"]
    aviso = db.uno(cur, "SELECT invoke.consecuencias_recalculo(%s, invoke.config_recalculo(%s)) AS c", (e["id"], e["id"]))["c"]
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s", (e["id"],))["n"] == n
    rid, _ = _recalcular(cur, e, adm)
    fin = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'recalculo_terminado' AND estudio_id = %s", (e["id"],))["datos"]
    assert aviso["casos"] == 3 and aviso["en_curso"] is None
    assert {k: aviso[k] for k in ("reprogramado", "cerrado", "reabierto", "sacado_de_pantalla", "no_reabre_suplente")} == fin["totales"]
    assert aviso["reprogramado"] == 2 and aviso["cerrado"]["tope_intentos"] == 1


def test_r100_4_la_ficha_muestra_recalculado_por_cambio_de_configuracion(cur, esc):
    from invoke.servicios import muestra

    e = _estudio(esc, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intentos(cur, e, c, a, SEIS)
    assert muestra.ficha_caso(cur, c["id"])["recalculos"] == []
    _tope(cur, e, 5)
    _recalcular(cur, e, adm)
    (linea,) = muestra.ficha_caso(cur, c["id"])["recalculos"]
    nombre = db.uno(cur, "SELECT nombre FROM invoke.usuario WHERE uid = %s", (adm.uid,))["nombre"]
    assert linea["texto"] == f"Recalculado por cambio de configuración de {nombre}: cerrado (tope de intentos)"
    assert (linea["accion"], linea["motivo"], linea["autor"]) == ("cerrado", "tope_intentos", nombre)


# ─────────────────────────── R100.5 y R100.8 con el recálculo ───────────────────────────

def test_r100_5_renombrar_una_franja_no_deja_intentos_huerfanos(cur, esc):
    """Criterio: renombrar una franja no deja intentos huérfanos. Sin esperar a la próxima disposición: el recálculo
    los recuenta por la hora de cada llamada con los nombres nuevos (R100.3, punto 1)."""
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intentos(cur, e, c, a, [_local(MARTES, 10), _local(MARTES, 17)])
    assert esc.caso_estado(c["id"])["intentos_por_franja"] == {"manana": 1, "tarde": 1}
    estudios.actualizar(cur, e["id"], {"franjas": [{"nombre": "am", "desde": "09:00", "hasta": "16:30"},
                                                   {"nombre": "pm", "desde": "16:30", "hasta": "21:00"}]}, adm.uid)
    _recalcular(cur, e, adm)
    ce = esc.caso_estado(c["id"])
    assert (ce["intentos_por_franja"], ce["ultima_franja"]) == ({"am": 1, "pm": 1}, "pm")
    assert [x["datos"]["accion"] for x in _recalculados(cur, e, c)] == ["reprogramado"]


def test_r100_5_renombrar_una_franja_recuenta_tambien_a_los_agendados(cur, esc):
    """Criterio de R100.5 para un agendado (fijo: el recálculo no toca su agenda ni su próximo intento): sus intentos
    por franja también se recuentan con el nombre nuevo, con un `caso_recalculado` «reprogramado» de motivo `franjas`
    que el aviso no cuenta como reprogramado. Reconstruir da lo mismo que en vivo."""
    e = _estudio(esc)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    _agendar(cur, e, c, a, _local(MIERCOLES, 10), _local(JUEVES, 18))
    antes = _fila(cur, c["id"])
    assert (antes["estado"], antes["intentos_por_franja"]) == ("agendado", {"manana": 2})
    franjas = [{"nombre": "am", "desde": "09:00", "hasta": "16:30"}, {"nombre": "tarde", "desde": "16:30", "hasta": "21:00"}]
    aviso = estudios.consecuencias(cur, e["id"], {"franjas": franjas})
    assert aviso["totales"]["reprogramado"] == 0
    rid = estudios.actualizar(cur, e["id"], {"franjas": franjas}, adm.uid)["recalculo_iniciado"]
    from invoke.servicios import recalculo

    recalculo.correr(cur, rid)
    (ev,) = _recalculados(cur, e, c)
    assert (ev["datos"]["accion"], ev["datos"]["motivo"], ev["datos"]["estado"]) == ("reprogramado", "franjas", "agendado")
    ce = _fila(cur, c["id"])
    assert (ce["intentos_por_franja"], ce["ultima_franja"]) == ({"am": 2}, "am")
    assert {k: ce[k] for k in ("agenda_desde", "agenda_hasta", "disponible_desde", "estado", "reservado_para")} == {
        k: antes[k] for k in ("agenda_desde", "agenda_hasta", "disponible_desde", "estado", "reservado_para")}
    fin = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'recalculo_terminado' AND datos ->> 'recalculo' = %s",
                 (str(rid),))["datos"]
    assert fin["totales"]["reprogramado"] == 0
    assert _reconstruida(cur, c["id"]) == ce
    (linea,) = recalculo.del_caso(cur, c["id"], e["id"])
    assert linea["texto"].endswith(": intentos por franja recontados con las franjas nuevas (el próximo intento no cambia)")


def test_r100_8_al_prender_cuenta_las_llamadas_hechas_apagado(cur, esc):
    """Criterio: tope por franja 3 y un caso con 4 llamadas de mañana hechas con el control apagado: al prenderlo, su
    próximo intento va a la tarde; si tampoco le queda tarde, se cierra con tope_franjas."""
    e = _estudio(esc, tope_intentos_franja=3, tope_intentos_caso=10)
    adm, a = _admin(esc), esc.usuario()
    _control(cur, e, False)
    manana = [_local(MARTES, 9, 30), _local(MARTES, 10, 30), _local(MARTES, 11, 30), _local(MARTES, 12, 30)]
    tarde, sin_tarde = esc.caso(e), esc.caso(e)
    _intentos(cur, e, tarde, a, manana)
    _intentos(cur, e, sin_tarde, a, [_local(MARTES, 17), _local(MARTES, 18), _local(MARTES, 19)] + manana)
    assert esc.caso_estado(tarde["id"])["disponible_desde"] == _local(MARTES, 14, 30)
    assert esc.caso_estado(tarde["id"])["intentos_por_franja"] == {"manana": 4}
    _control(cur, e, True)
    _recalcular(cur, e, adm)
    ce = esc.caso_estado(tarde["id"])
    assert (ce["estado"], ce["disponible_desde"]) == ("pendiente", _local(MARTES, 16, 30))
    ce = esc.caso_estado(sin_tarde["id"])
    assert (ce["estado"], ce["motivo_cierre"]) == ("cerrado", "tope_franjas")


# ═════════════════════════════ R100.1 qué dispara un recálculo ═════════════════════════════
# El disparo vive en la base (DI-237): cada cambio anota la foto de antes y la confirmación la compara con la de
# después. Los servicios confirman al terminar de guardar; un disparador diferido lo hace al COMMIT por cualquier otro
# camino. La fixture nunca confirma: `_al_commit` adelanta lo diferido.

SEXO_2 = {"op": "==", "args": [{"var": "SEXO"}, "2"]}          # cuota de entrevista (lee una respuesta)
POOL = {"op": "in", "args": [{"guia": "area"}, "norte"]}        # cuota de pool (solo la guía)


def _iniciados(cur, e):
    return db.todos(cur, """SELECT id, autor, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_iniciado'
                            ORDER BY id""", (e["id"],))


def _en_campo(esc, cur, **params):
    """Un estudio de mañana y tarde que ya llamó (un caso con un «6 No contesta» el martes a las 10)."""
    e = _estudio(esc, **params)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intento(cur, e, c, a, _local(MARTES, 10), 6)
    return e, adm, a, c


def _reglas(cur, e, **cambios):
    """Lo que manda la pantalla: todas las reglas, con los cambios de `cambios` ({codigo: {campo: valor}})."""
    reglas = db.todos(cur, """SELECT codigo_telefono, espera_min, tope, ventana FROM invoke.regla_reintento
                              WHERE estudio_id = %s ORDER BY codigo_telefono""", (e["id"],))
    for r in reglas:
        r.update(cambios.get(str(r["codigo_telefono"]), {}))
    return reglas


def _al_commit(cur):
    cur.execute("SET CONSTRAINTS invoke.recalculo_confirmar IMMEDIATE")
    cur.execute("SET CONSTRAINTS invoke.recalculo_confirmar DEFERRED")


def _vivo(cur, e):
    return db.uno(cur, "SELECT * FROM invoke.recalculo WHERE estudio_id = %s AND estado IN ('pendiente', 'corriendo')", (e["id"],))


def test_r100_1_espera_ventana_y_tope_de_disposicion_disparan_un_recalculo(cur, esc):
    """Criterio: cada cambio guardado deja un `recalculo_iniciado` con quién lo pidió, qué cambió (antes y después) y
    un identificador de recálculo. Ejemplo de la especificación: espera de «6 No contesta» de 120 a 240."""
    e, adm, _, _ = _en_campo(esc, cur)
    pasos = [({"6": {"espera_min": 240}}, {"espera": 240}), ({"6": {"ventana": "cualquiera"}}, {"ventana": "cualquiera"}),
             ({"6": {"tope": 3}}, {"tope": 3})]
    for i, (cambio, esperado) in enumerate(pasos, start=1):
        r = estudios.actualizar(cur, e["id"], {"reintentos": _reglas(cur, e, **cambio)}, adm.uid)
        ini = _iniciados(cur, e)
        assert len(ini) == i
        assert ini[-1]["autor"] == adm.uid and ini[-1]["datos"]["recalculo"] == r["recalculo_iniciado"]
        assert ini[-1]["datos"]["motivo"] == "configuracion"
        (regla,) = ini[-1]["datos"]["cambios"]["reglas"].values()
        assert list(ini[-1]["datos"]["cambios"]) == ["reglas"] and list(ini[-1]["datos"]["cambios"]["reglas"]) == ["6"]
        assert {k: regla["despues"][k] for k in esperado} == esperado and regla["antes"] != regla["despues"]
        # La fila de la cola es la del hecho, pendiente, y la pantalla la ve.
        assert r["recalculo"]["id"] == r["recalculo_iniciado"] and r["recalculo"]["estado"] == "pendiente"
        assert r["recalculo"]["pedido_por"] == adm.uid
    # estudio_modificado: solo la regla que cambió, con antes y después.
    mod = _ultimo_modificado(cur, e)["datos"]["cambios"]["reintentos"]
    assert mod == [{"codigo_telefono": 6, "antes": {"espera_min": 240, "tope": None, "ventana": "cualquiera"},
                    "despues": {"espera_min": 240, "tope": 3, "ventana": "cualquiera"}}]


def test_r100_1_tope_por_caso_y_por_franja_disparan(cur, esc):
    e, adm, _, _ = _en_campo(esc, cur)
    estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 5}, adm.uid)
    estudios.actualizar(cur, e["id"], {"tope_intentos_franja": 2}, adm.uid)
    ini = _iniciados(cur, e)
    assert [x["datos"]["cambios"] for x in ini] == [{"tope_caso": {"antes": 8, "despues": 5}},
                                                    {"tope_franja": {"antes": 3, "despues": 2}}]


def test_r100_1_alta_baja_horario_y_nombre_de_franja_disparan(cur, esc):
    e, adm, _, _ = _en_campo(esc, cur)
    base = [{"nombre": "manana", "desde": "09:00", "hasta": "16:30"}, {"nombre": "tarde", "desde": "16:30", "hasta": "21:00"}]
    pasos = [base + [{"nombre": "noche", "desde": "21:00", "hasta": "22:00"}],                     # alta
             base,                                                                                # baja
             [base[0], {"nombre": "tarde", "desde": "16:30", "hasta": "20:00"}],                  # horario
             [base[0], {"nombre": "vespertina", "desde": "16:30", "hasta": "20:00"}]]             # nombre
    for i, franjas in enumerate(pasos, start=1):
        estudios.actualizar(cur, e["id"], {"franjas": franjas}, adm.uid)
        ini = _iniciados(cur, e)
        assert len(ini) == i and list(ini[-1]["datos"]["cambios"]) == ["franjas"]
    cambio = _iniciados(cur, e)[-1]["datos"]["cambios"]["franjas"]
    assert {f["nombre"] for f in cambio["antes"]} == {"manana", "tarde"}
    assert {f["nombre"] for f in cambio["despues"]} == {"manana", "vespertina"}
    # Solo uno vivo: cada guardado abandonó al anterior (gana el último).
    estados = [x["estado"] for x in db.todos(cur, "SELECT estado FROM invoke.recalculo WHERE estudio_id = %s ORDER BY id", (e["id"],))]
    assert estados == ["abandonado", "abandonado", "abandonado", "pendiente"]


def test_r100_1_prender_y_apagar_control_de_franjas_dispara(cur, esc):
    e, adm, _, _ = _en_campo(esc, cur)
    for prendido in (False, True):
        estudios.actualizar(cur, e["id"], {"control_franjas": prendido}, adm.uid)
        assert _ultimo_modificado(cur, e)["datos"]["cambios"] == {"control_franjas": prendido}
        assert _iniciados(cur, e)[-1]["datos"]["cambios"] == {"control_franjas": {"antes": not prendido, "despues": prendido}}
    assert len(_iniciados(cur, e)) == 2


def test_r100_1_zona_horaria_dispara(cur, esc):
    # DI-237: la zona mueve la franja de cada instante y el próximo intento.
    e, adm, _, _ = _en_campo(esc, cur)
    estudios.actualizar(cur, e["id"], {"zona_horaria": "America/Argentina/Buenos_Aires"}, adm.uid)
    assert _iniciados(cur, e)[-1]["datos"]["cambios"] == {
        "zona": {"antes": "America/Montevideo", "despues": "America/Argentina/Buenos_Aires"}}


def test_r100_1_cuota_de_entrevista_objetivo_porcentaje_condicion_activa_y_borrar_disparan(cur, esc):
    from invoke.servicios import cuotas

    e, adm, _, _ = _en_campo(esc, cur, objetivo_completas=100)
    q = cuotas.crear(cur, e["id"], {"nombre": "Mujeres", "objetivo": 50, "condicion": SEXO_2}, adm.uid)
    assert q["momento"] == "entrevista" and q["recalculo_iniciado"]
    clave = str(q["id"])
    pasos = [{"objetivo": 60}, {"objetivo": None, "porcentaje": 30}, {"condicion": {"op": "==", "args": [{"var": "SEXO"}, "1"]}},
             {"activa": False}]
    for cambio in pasos:
        r = cuotas.actualizar(cur, q["id"], cambio, adm.uid)
        assert r["recalculo_iniciado"]
    r = cuotas.borrar(cur, q["id"], adm.uid)
    assert r["recalculo_iniciado"]
    cambios = [x["datos"]["cambios"]["cuotas"][clave] for x in _iniciados(cur, e)]
    assert cambios[0]["antes"] is None and cambios[0]["despues"]["objetivo"] == 50
    assert [c["despues"]["objetivo"] for c in cambios[1:3]] == [60, 30]       # 30 % de 100
    assert cambios[3]["despues"]["condicion"]["args"][1] == "1" and cambios[4]["despues"]["activa"] is False
    assert cambios[5]["despues"] is None
    # DI-244: cada cambio de cuota deja rastro con quién, antes y después.
    mods = db.todos(cur, """SELECT autor, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado'
                            AND datos ->> 'cuota_id' = %s ORDER BY id""", (e["id"], clave))
    assert [m["datos"]["accion"] for m in mods] == ["cuota_creada"] + ["cuota_modificada"] * 4 + ["cuota_borrada"]
    assert {m["autor"] for m in mods} == {adm.uid}
    assert mods[1]["datos"]["antes"]["objetivo"] == 50 and mods[1]["datos"]["despues"]["objetivo"] == 60


def test_r100_1_cuota_de_pool_no_dispara(cur, esc):
    """Criterio: un cambio en una cuota de pool no dispara recálculo (ya se evalúa en cada entrega). Sí deja rastro."""
    from invoke.servicios import cuotas

    e, adm, _, _ = _en_campo(esc, cur)
    q = cuotas.crear(cur, e["id"], {"nombre": "Norte", "objetivo": 5, "condicion": POOL}, adm.uid)
    assert q["momento"] == "pool" and q["recalculo_iniciado"] is None
    cuotas.actualizar(cur, q["id"], {"objetivo": 7, "activa": False}, adm.uid)
    cuotas.borrar(cur, q["id"], adm.uid)
    assert _iniciados(cur, e) == []
    assert not db.uno(cur, "SELECT 1 AS x FROM invoke.recalculo WHERE estudio_id = %s", (e["id"],))
    acciones = [m["datos"]["accion"] for m in db.todos(cur, """SELECT datos FROM invoke.evento WHERE estudio_id = %s
                                                               AND tipo = 'estudio_modificado' ORDER BY id""", (e["id"],))]
    assert acciones[-3:] == ["cuota_creada", "cuota_modificada", "cuota_borrada"]
    # El nombre de una cuota de entrevista tampoco cambia lo que usa el recálculo.
    q = cuotas.crear(cur, e["id"], {"nombre": "Mujeres", "objetivo": 5, "condicion": SEXO_2}, adm.uid)
    assert cuotas.actualizar(cur, q["id"], {"nombre": "Ellas"}, adm.uid)["recalculo_iniciado"] is None


def test_r100_1_objetivo_completas_dispara_solo_con_cuota_de_entrevista_por_porcentaje(cur, esc):
    from invoke.servicios import cuotas

    e, adm, _, _ = _en_campo(esc, cur, objetivo_completas=100)
    estudios.actualizar(cur, e["id"], {"objetivo_completas": 200}, adm.uid)
    assert _iniciados(cur, e) == []                                  # sin cuotas de entrevista
    cuotas.crear(cur, e["id"], {"nombre": "Norte", "porcentaje": 20, "condicion": POOL}, adm.uid)
    cuotas.crear(cur, e["id"], {"nombre": "Mujeres", "objetivo": 50, "condicion": SEXO_2}, adm.uid)
    n = len(_iniciados(cur, e))
    estudios.actualizar(cur, e["id"], {"objetivo_completas": 300}, adm.uid)
    assert len(_iniciados(cur, e)) == n                              # pool por porcentaje y entrevista absoluta
    q = cuotas.crear(cur, e["id"], {"nombre": "Varones", "porcentaje": 40, "condicion": {"op": "==", "args": [{"var": "SEXO"}, "1"]}},
                     adm.uid)
    estudios.actualizar(cur, e["id"], {"objetivo_completas": 400}, adm.uid)
    ini = _iniciados(cur, e)[-1]["datos"]["cambios"]
    assert ini["cuotas"][str(q["id"])]["antes"]["objetivo"] == 120 and ini["cuotas"][str(q["id"])]["despues"]["objetivo"] == 160


def test_r100_1_guardar_sin_cambios_no_dispara_ni_deja_reintentos_en_estudio_modificado(cur, esc):
    """Lo que manda la pantalla en cada Guardar (todas las reglas, todas las franjas, los topes) sin cambios no
    recalcula ni deja rastro (antes, cada Guardar dejaba las reglas en estudio_modificado)."""
    e, adm, _, _ = _en_campo(esc, cur)
    actual = estudios.obtener(cur, e["id"])
    cuerpo = {"reintentos": _reglas(cur, e), "franjas": [{"tipo_dia": f["tipo_dia"], "nombre": f["nombre"], "desde": str(f["desde"]),
                                                           "hasta": str(f["hasta"])} for f in actual["franjas"]],
              "tope_intentos_caso": actual["tope_intentos_caso"], "tope_intentos_franja": actual["tope_intentos_franja"],
              "control_franjas": True}
    antes = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s", (e["id"],))["n"]
    r = estudios.actualizar(cur, e["id"], cuerpo, adm.uid)
    assert r["recalculo_iniciado"] is None and r["recalculo"] is None
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s", (e["id"],))["n"] == antes
    assert not db.uno(cur, "SELECT 1 AS x FROM invoke.recalculo WHERE estudio_id = %s", (e["id"],))
    # Un cambio que no recalcula (el nombre) deja su estudio_modificado sin reintentos ni recálculo.
    estudios.actualizar(cur, e["id"], {**cuerpo, "nombre": "Otro nombre"}, adm.uid)
    assert _ultimo_modificado(cur, e)["datos"]["cambios"] == {"nombre": "Otro nombre"} and _iniciados(cur, e) == []
    # Ida y vuelta en la misma transacción: la foto de después es igual a la de antes, no queda nada.
    cur.execute("UPDATE invoke.regla_reintento SET espera_min = 999 WHERE estudio_id = %s AND codigo_telefono = 6", (e["id"],))
    cur.execute("UPDATE invoke.regla_reintento SET espera_min = 120 WHERE estudio_id = %s AND codigo_telefono = 6", (e["id"],))
    _al_commit(cur)
    assert _iniciados(cur, e) == [] and not db.uno(cur, "SELECT 1 AS x FROM invoke.recalculo WHERE estudio_id = %s", (e["id"],))


def test_r100_1_varios_cambios_en_un_guardado_dejan_un_solo_recalculo_iniciado(cur, esc):
    e, adm, _, _ = _en_campo(esc, cur)
    estudios.actualizar(cur, e["id"], {
        "reintentos": _reglas(cur, e, **{"6": {"espera_min": 240}, "3": {"ventana": "cualquiera"}}),
        "tope_intentos_caso": 5, "control_franjas": False,
        "franjas": [{"nombre": "manana", "desde": "09:00", "hasta": "13:00"}, {"nombre": "tarde", "desde": "13:00", "hasta": "21:00"}],
    }, adm.uid)
    (ini,) = _iniciados(cur, e)
    assert set(ini["datos"]["cambios"]) == {"reglas", "tope_caso", "control_franjas", "franjas"}
    assert set(ini["datos"]["cambios"]["reglas"]) == {"3", "6"}
    _al_commit(cur)                                     # la red del COMMIT no encuentra nada más
    assert len(_iniciados(cur, e)) == 1


def test_r100_1_estudio_pausado_corre_y_cerrado_no_dispara(cur, esc):
    from invoke.servicios import recalculo

    e, adm, _, _ = _en_campo(esc, cur, tope_intentos_franja=10)
    estudios.actualizar(cur, e["id"], {"estado": "pausado"}, adm.uid)
    r = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 5}, adm.uid)
    assert r["recalculo_iniciado"] and recalculo.correr(cur, r["recalculo_iniciado"])["estado"] == "terminado"
    estudios.actualizar(cur, e["id"], {"estado": "cerrado"}, adm.uid)
    n = len(_iniciados(cur, e))
    r = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 4, "reintentos": _reglas(cur, e, **{"6": {"espera_min": 30}})}, adm.uid)
    assert r["recalculo_iniciado"] is None and len(_iniciados(cur, e)) == n
    assert not db.uno(cur, "SELECT 1 AS x FROM invoke.recalculo WHERE estudio_id = %s AND estado = 'anotado'", (e["id"],))
    # Un recálculo vivo de un estudio que se cierra se abandona en su próxima tanda.
    with _como_superusuario(cur):
        cur.execute("UPDATE invoke.estudio SET estado = 'activo', cerrado_en = NULL WHERE id = %s", (e["id"],))
    _al_commit(cur)                                     # reabrir un cerrado recalcula (con la configuración nueva)
    vivo = _vivo(cur, e)
    assert vivo and vivo["motivo"] == "reapertura"
    cur.execute("UPDATE invoke.estudio SET estado = 'cerrado', cerrado_en = now() WHERE id = %s", (e["id"],))
    assert recalculo.tanda(cur, vivo["id"])["estado"] == "abandonado"


def test_r100_1_reabrir_un_estudio_cerrado_recalcula(cur, esc):
    e, adm, _, _ = _en_campo(esc, cur)
    estudios.actualizar(cur, e["id"], {"estado": "cerrado"}, adm.uid)
    estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 4}, adm.uid)        # cerrado: no dispara
    r = estudios.actualizar(cur, e["id"], {"estado": "activo"}, adm.uid)
    (ini,) = _iniciados(cur, e)
    assert ini["datos"]["motivo"] == "reapertura" and ini["datos"]["recalculo"] == r["recalculo_iniciado"]
    assert ini["autor"] == adm.uid


def test_r100_1_estudio_sin_llamadas_no_dispara(cur, esc):
    # Un estudio nuevo o en borrador no tiene intentos, topes ni Fuera de Cuota: guardar no anota nada.
    from invoke.servicios import cuotas

    adm = _admin(esc)
    e = estudios.crear(cur, {"codigo": f"N{uuid.uuid4().hex[:5]}", "nombre": "Nuevo"}, adm.uid)
    esc.caso(_estudio(esc))                              # otro estudio, para que haya casos en la base
    r = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 3, "reintentos": _reglas(cur, e, **{"6": {"espera_min": 5}}),
                                           "control_franjas": False}, adm.uid)
    cuotas.crear(cur, e["id"], {"nombre": "Mujeres", "objetivo": 5, "condicion": SEXO_2}, adm.uid)
    _al_commit(cur)
    assert r["recalculo_iniciado"] is None and _iniciados(cur, e) == []
    assert not db.uno(cur, "SELECT 1 AS x FROM invoke.recalculo WHERE estudio_id = %s", (e["id"],))


def test_r100_1_segundo_cambio_abandona_el_primero_y_termina_con_la_configuracion_final(cur, esc):
    """Criterio: si llega un segundo cambio mientras corre un recálculo, el primero se abandona y el segundo recalcula
    con la configuración final. Ningún caso queda calculado con una configuración intermedia al terminar."""
    from invoke.servicios import recalculo

    e = _estudio(esc, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    _regla(cur, e, 6, ventana="cualquiera")
    casos = [esc.caso(e) for _ in range(4)]
    for c in casos:
        _intentos(cur, e, c, a, SEIS[:3])
    primero = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 3}, adm.uid)["recalculo_iniciado"]
    assert recalculo.tanda(cur, primero, 2)["estado"] == "corriendo"            # una tanda hecha: dos casos cerrados
    assert [esc.caso_estado(c["id"])["estado"] for c in casos] == ["cerrado", "cerrado", "pendiente", "pendiente"]
    segundo = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 6}, adm.uid)["recalculo_iniciado"]
    fila = db.uno(cur, "SELECT estado, reemplazado_por FROM invoke.recalculo WHERE id = %s", (primero,))
    assert (fila["estado"], fila["reemplazado_por"]) == ("abandonado", segundo)
    fin = db.todos(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'recalculo_terminado' AND datos ->> 'recalculo' = %s",
                   (str(primero),))
    assert len(fin) == 1 and fin[0]["datos"]["resultado"] == "abandonado" and fin[0]["datos"]["reemplazado_por"] == segundo
    assert recalculo.tanda(cur, primero)["estado"] == "abandonado"               # ya no toca casos
    assert recalculo.correr(cur, segundo, 1)["estado"] == "terminado"
    # Con la final (tope 6) ninguno supera el tope: los dos cerrados por la intermedia se reabren.
    assert [esc.caso_estado(c["id"])["estado"] for c in casos] == ["pendiente"] * 4
    cfg = db.uno(cur, "SELECT invoke.config_recalculo(%s) AS c", (e["id"],))["c"]
    assert db.todos(cur, "SELECT * FROM invoke.recalculo_objetivos(%s, %s, now()) WHERE accion IS NOT NULL", (e["id"], db.Jsonb(cfg))) == []


def _agendados_al_tope(cur, esc, n=2):
    """Casos sin base (DI-238): 6 «No contesta» y un «4 Contesta» con agenda hard; 7 intentos, agendados, tope 8."""
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=8)
    adm, a = _admin(esc), esc.usuario()
    casos = [esc.caso(e) for _ in range(n)]
    for c in casos:
        _intentos(cur, e, c, a, SEIS)
        _agendar(cur, e, c, a, _local(MIERCOLES, 19), _local(JUEVES, 18))
    assert {(esc.caso_estado(c["id"])["estado"], esc.caso_estado(c["id"])["intentos"]) for c in casos} == {("agendado", 7)}
    return e, adm, casos


@pytest.mark.parametrize("tandas", [0, 1], ids=["sin_tanda", "con_una_tanda"])
@pytest.mark.parametrize("segundo", ["tope_6", "espera"])
def test_r100_1_sin_corrida_terminada_el_segundo_hereda_la_base_del_primero(cur, esc, tandas, segundo):
    """Criterio de R100.1 («ningún caso queda calculado con una configuración intermedia») en el primer ajuste de un
    estudio, que no tiene ninguna corrida terminada: el tope baja de 8 a 5, corre (o no) una tanda de un caso, y un
    segundo cambio (el tope a 6, o la espera de la 6) abandona al primero. El segundo cuenta «el tope bajó» contra la
    base del primero (8), no contra la configuración intermedia: los dos agendados quedan cerrados por tope, como con
    la configuración final sola. El aviso del segundo lo cuenta igual."""
    from invoke.servicios import recalculo

    e, adm, casos = _agendados_al_tope(cur, esc)
    r1 = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 5}, adm.uid)["recalculo_iniciado"]
    if tandas:
        recalculo.tanda(cur, r1, 1)
    cambio = ({"tope_intentos_caso": 6} if segundo == "tope_6"
              else {"reintentos": _reglas(cur, e, **{"6": {"espera_min": 240}})})
    aviso = estudios.consecuencias(cur, e["id"], cambio)
    r2 = estudios.actualizar(cur, e["id"], cambio, adm.uid)["recalculo_iniciado"]
    assert db.uno(cur, "SELECT estado FROM invoke.recalculo WHERE id = %s", (r1,))["estado"] == "abandonado"
    assert recalculo.correr(cur, r2)["estado"] == "terminado"
    assert [(esc.caso_estado(c["id"])["estado"], esc.caso_estado(c["id"])["motivo_cierre"]) for c in casos] == [
        ("cerrado", "tope_intentos")] * 2
    assert aviso["totales"]["cerrado"]["tope_intentos"] == len(casos) - tandas
    base = db.uno(cur, "SELECT base FROM invoke.recalculo WHERE id = %s", (r2,))["base"]
    assert base["tope_caso"] == 8


@pytest.mark.parametrize("cual", ["suplente", "agenda"])
def test_r100_1_gana_el_ultimo_sin_suplentes_ni_agendas_perdidas_por_la_intermedia(cur, esc, cual):
    """Criterio de R100.1: el tope se tipea 2 en vez de 5 y se corrige mientras corre la primera tanda. La intermedia
    cerró al titular (o al agendado con su reserva); con la configuración final ninguno se cierra. Al terminar, el
    titular está pendiente sin suplente activado, y el agendado sigue agendado para el jueves a las 18 con su reserva:
    lo que no se deshace (el suplente, la reserva) lo deja el final de una corrida terminada (B4)."""
    from invoke.servicios import recalculo

    e = _estudio(esc, sustitutos_habilitados=True, tope_intentos_caso=5, tope_intentos_franja=10,
                 preservar_encuestador=True)
    adm, a = _admin(esc), esc.usuario()
    if cual == "suplente":
        c, s = _titular_y_suplente(cur, esc, e)
        _intentos(cur, e, c, a, SEIS[:2], codigo=8)
    else:
        c = esc.caso(e)
        _intentos(cur, e, c, a, SEIS[:2])
        _agendar(cur, e, c, a, _local(MIERCOLES, 13), _local(JUEVES, 18))
        assert esc.caso_estado(c["id"])["reservado_para"] == a.participante_id
    otro = esc.caso(e)
    _intento(cur, e, otro, a, _local(MARTES, 11), 6)
    antes = _fila(cur, c["id"])
    r1 = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 2}, adm.uid)["recalculo_iniciado"]
    recalculo.tanda(cur, r1, 1)
    assert esc.caso_estado(c["id"])["estado"] == "cerrado"
    r2 = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 5}, adm.uid)["recalculo_iniciado"]
    assert recalculo.correr(cur, r2)["estado"] == "terminado"
    f = _fila(cur, c["id"])
    assert _suplentes(cur, e) == []
    assert (f["estado"], f["agenda_desde"], f["agenda_hasta"], f["reservado_para"], f["cerrado_en"]) == (
        antes["estado"], antes["agenda_desde"], antes["agenda_hasta"], antes["reservado_para"], None)
    if cual == "agenda":
        (ev,) = [x["datos"] for x in _recalculados(cur, e, c) if x["datos"]["recalculo"] == r2]
        assert (ev["accion"], ev["motivo"], ev["estado"]) == ("reabierto", "tope", "agendado")
        linea = recalculo.del_caso(cur, c["id"], e["id"])[0]["texto"]
        assert linea.endswith(f"reabierto (ya no supera los topes); vuelve agendado para el {JUEVES:%Y-%m-%d} 18:00")
        assert db.todos(cur, "SELECT id FROM invoke.evento WHERE caso_id = %s AND tipo = 'reserva_liberada'", (c["id"],)) == []
    assert _reconstruida(cur, c["id"]) == f


def test_r100_3_el_suplente_y_la_reserva_los_deja_el_final_de_la_corrida(cur, esc):
    """R100.3 con la regla de arriba: cerrar por tope un agendado con reserva y un titular con suplente no los
    libera ni los reemplaza en cada tanda, sino al terminar la corrida; si la configuración final los deja cerrados,
    los dos quedan como siempre (reserva liberada con motivo caso_cerrado, suplente activado por el cierre)."""
    from invoke.servicios import recalculo

    e = _estudio(esc, sustitutos_habilitados=True, tope_intentos_caso=5, tope_intentos_franja=10,
                 preservar_encuestador=True)
    adm, a = _admin(esc), esc.usuario()
    t, s = _titular_y_suplente(cur, esc, e)
    _intentos(cur, e, t, a, SEIS[:2], codigo=8)
    ag = esc.caso(e)
    _intentos(cur, e, ag, a, SEIS[:2])
    _agendar(cur, e, ag, a, _local(MIERCOLES, 13), _local(JUEVES, 18))
    rid = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 2}, adm.uid)["recalculo_iniciado"]
    recalculo.tanda(cur, rid, 1)
    recalculo.tanda(cur, rid, 1)
    assert esc.caso_estado(t["id"])["estado"] == esc.caso_estado(ag["id"])["estado"] == "cerrado"
    assert _suplentes(cur, e) == [] and esc.caso_estado(ag["id"])["reservado_para"] == a.participante_id
    assert recalculo.correr(cur, rid)["estado"] == "terminado"
    (sup,) = _suplentes(cur, e)
    assert sup["caso_id"] == t["id"] and sup["datos"]["disparo"]["codigo"] == 8 and esc.caso_estado(s["id"])["activo"]
    assert esc.caso_estado(ag["id"])["reservado_para"] is None
    lib = db.uno(cur, "SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'reserva_liberada'", (ag["id"],))
    assert lib["datos"] == {"motivo": "caso_cerrado", "recalculo": rid}


def test_r100_1_un_solo_recalculo_vivo_por_estudio(cur, esc):
    from invoke.servicios import recalculo

    e, adm, _, _ = _en_campo(esc, cur)
    rid = recalculo.pedir(cur, e["id"], adm.uid)
    with _como_superusuario(cur):
        cur.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.UniqueViolation):
            cur.execute("""INSERT INTO invoke.recalculo (estudio_id, motivo, pedido_por, estado)
                           VALUES (%s, 'pedido', 'x', 'pendiente')""", (e["id"],))
        cur.execute("ROLLBACK TO SAVEPOINT s")
    assert _vivo(cur, e)["id"] == rid


def test_r100_1_la_aplicacion_no_escribe_la_cola_ni_anota(cur, esc):
    e, adm, _, _ = _en_campo(esc, cur)
    for sql, error in (("SELECT invoke.anotar_recalculo(%s, 'configuracion', true)", psycopg.errors.InsufficientPrivilege),
                       ("INSERT INTO invoke.recalculo (estudio_id, motivo, pedido_por) VALUES (%s, 'pedido', 'x')",
                        psycopg.errors.InsufficientPrivilege)):
        cur.execute("SAVEPOINT s")
        with pytest.raises(error):
            cur.execute(sql, (e["id"],))
        cur.execute("ROLLBACK TO SAVEPOINT s")
    # Y un recalculo_iniciado inventado se rechaza (lo escribe solo la base).
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="solo el recálculo"):
        _ev(cur, e, "recalculo_iniciado", dt.datetime.now(MVD), autor=adm.uid, datos={"recalculo": 1, "cambios": {}})
    cur.execute("ROLLBACK TO SAVEPOINT s")


def test_r100_1_un_camino_sin_python_tambien_dispara(dsn_base):
    """Un UPDATE por SQL (psql, un script) con COMMIT deja su recálculo: lo confirma el disparador diferido, con el
    autor de la transacción."""
    e, adm, a, b, casos = _preparar(dsn_base, 2)
    c = _conexion(dsn_base)
    try:
        cur = c.cursor()
        cur.execute("SELECT set_config('invoke.autor', %s, true)", (adm.uid,))
        cur.execute("UPDATE invoke.regla_reintento SET espera_min = 15 WHERE estudio_id = %s AND codigo_telefono = 6", (e["id"],))
        cur.execute("UPDATE invoke.estudio SET tope_intentos_caso = 4 WHERE id = %s", (e["id"],))
        assert db.uno(cur, "SELECT estado FROM invoke.recalculo WHERE estudio_id = %s", (e["id"],))["estado"] == "anotado"
        c.commit()
        (ini,) = db.todos(cur, "SELECT autor, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_iniciado'", (e["id"],))
        assert ini["autor"] == adm.uid and set(ini["datos"]["cambios"]) == {"reglas", "tope_caso"}
        rid = ini["datos"]["recalculo"]
        assert db.uno(cur, "SELECT estado FROM invoke.recalculo WHERE id = %s", (rid,))["estado"] == "pendiente"
        # Lo corre el trabajo (acá, su bucle sin Cloud Run), cada tanda confirmada por separado.
        r = db.uno(cur, "SELECT invoke.recalcular_tanda(%s, 1) AS r", (rid,))["r"]
        c.commit()
        while r["estado"] not in ("terminado", "abandonado"):
            r = db.uno(cur, "SELECT invoke.recalcular_tanda(%s, 1) AS r", (rid,))["r"]
            c.commit()
        assert r["estado"] == "terminado"
    finally:
        c.close()


# ═════════════════════════════ R100.2 aviso de consecuencias antes de guardar ═════════════════════════════

def _foto(cur, e):
    return {"eventos": db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s", (e["id"],))["n"],
            "cola": db.todos(cur, "SELECT id, estado FROM invoke.recalculo WHERE estudio_id = %s ORDER BY id", (e["id"],)),
            "casos": db.todos(cur, "SELECT * FROM invoke.caso_estado WHERE estudio_id = %s ORDER BY caso_id", (e["id"],)),
            "cfg": db.uno(cur, "SELECT invoke.config_recalculo(%s) AS c", (e["id"],))["c"]}


def _ejemplos(cur, esc):
    """Los ejemplos de R100.3: uno con 6 intentos (tope 8 → 5 lo cierra), uno cerrado por tope 5 que vuelve a abrir,
    uno con «No contesta» a las 10:00 que se reprograma (espera 120 → 240, ventana cualquiera) y una agenda."""
    e = _estudio(esc, tope_intentos_franja=10, tope_intentos_caso=6)
    adm, a = _admin(esc), esc.usuario()
    _regla(cur, e, 6, ventana="cualquiera")
    seis, cinco_mas, nc = esc.caso(e), esc.caso(e), esc.caso(e)
    _intentos(cur, e, seis, a, SEIS[:5])
    _intentos(cur, e, cinco_mas, a, SEIS)                       # cerrado por tope (6 de 6)
    _intento(cur, e, nc, a, _local(MARTES, 10), 6)
    _agendar(cur, e, esc.caso(e), a, _local(MARTES, 10), _local(JUEVES, 18))
    return e, adm, (seis, cinco_mas, nc)


def test_r100_2_el_aviso_no_escribe_nada(cur, esc):
    e, adm, _ = _ejemplos(cur, esc)
    antes = _foto(cur, e)
    cuerpo = {"tope_intentos_caso": 5, "reintentos": _reglas(cur, e, **{"6": {"espera_min": 240}}),
              "franjas": [{"nombre": "manana", "desde": "09:00", "hasta": "13:00"}, {"nombre": "tarde", "desde": "13:00", "hasta": "21:00"}]}
    c = estudios.consecuencias(cur, e["id"], cuerpo)
    assert c["dispara"] and c["totales"]["reprogramado"] >= 1
    _al_commit(cur)
    assert _foto(cur, e) == antes


def test_r100_2_el_aviso_da_los_mismos_totales_que_la_corrida(cur, esc):
    """El aviso se calcula con la misma función que el recálculo: lo que anuncia es lo que después deja la corrida
    (`recalculo_terminado`), en los ejemplos de R100.3 (tope 6 → 5 y espera 120 → 240; después tope 5 → 8)."""
    from invoke.servicios import recalculo

    e, adm, (seis, cinco_mas, nc) = _ejemplos(cur, esc)
    for cuerpo in ({"tope_intentos_caso": 5, "reintentos": _reglas(cur, e, **{"6": {"espera_min": 240}})},
                   {"tope_intentos_caso": 8}):
        aviso = estudios.consecuencias(cur, e["id"], cuerpo)
        assert aviso["dispara"] and aviso["casos"] == 4
        rid = estudios.actualizar(cur, e["id"], cuerpo, adm.uid)["recalculo_iniciado"]
        assert recalculo.correr(cur, rid)["estado"] == "terminado"
        fin = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'recalculo_terminado' AND datos ->> 'recalculo' = %s",
                     (str(rid),))["datos"]
        assert aviso["totales"] == fin["totales"]
    # El primero: cierra el de 5 intentos (tope 5) y reprograma el de las 10:00; el segundo reabre los dos de tope.
    assert esc.caso_estado(seis["id"])["estado"] == esc.caso_estado(cinco_mas["id"])["estado"] == "pendiente"


def test_r100_2_aviso_por_la_ruta_valida_como_el_guardado(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    from tests.test_c54_c59 import _pedir

    e, adm, _ = _ejemplos(cur, esc)
    sup = esc.usuario("Sup", roles=("supervisor",))
    ruta = f"/api/estudios/{e['id']}/recalculo/consecuencias"
    assert _pedir(sup.uid, "POST", ruta, {"tope_intentos_caso": 5})[0] == 403
    st, c = _pedir(adm.uid, "POST", ruta, {"tope_intentos_caso": 5, "nombre": "no cuenta"})
    assert st == 200 and c["dispara"] and c["cambios"] == {"tope_caso": {"antes": 6, "despues": 5}}
    assert c["totales"]["cerrado"]["tope_intentos"] == 1 and "1 caso se cierra (1 por tope de intentos)" in c["texto"]
    for cuerpo, texto in (({"tope_intentos_caso": 0}, "mayor que cero"), ({"franjas": []}, "al menos una franja"),
                          ({"reintentos": [{"codigo_telefono": 6, "espera_min": 10, "ventana": "nunca"}]}, "misma, rotar o cualquiera")):
        st, r = _pedir(adm.uid, "POST", ruta, cuerpo)
        assert st == 400 and texto in r["error"]
    st, c = _pedir(adm.uid, "POST", ruta, {"nombre": "solo el nombre"})
    assert st == 200 and c == {**c, "dispara": False, "no_dispara": "sin_cambios", "totales": None}


def test_r100_2_aviso_de_cuota_de_pool_dice_que_no_dispara(monkeypatch, cur, esc):
    from invoke.servicios import cuotas

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    from tests.test_c54_c59 import _pedir

    e, adm, _, _ = _en_campo(esc, cur)
    ruta = f"/api/estudios/{e['id']}/cuotas/consecuencias"
    st, c = _pedir(adm.uid, "POST", ruta, {"nombre": "Norte", "objetivo": 3, "condicion": POOL})
    assert st == 200 and not c["dispara"] and "cuota de pool" in c["texto"]
    q = cuotas.crear(cur, e["id"], {"nombre": "Mujeres", "objetivo": 3, "condicion": SEXO_2}, adm.uid)
    st, c = _pedir(adm.uid, "POST", ruta, {"cuota_id": q["id"], "objetivo": 4})
    assert st == 200 and c["dispara"] and c["cambios"]["cuotas"][str(q["id"])]["despues"]["objetivo"] == 4
    st, c = _pedir(adm.uid, "POST", ruta, {"cuota_id": q["id"], "borrar": True})
    assert st == 200 and c["dispara"] and c["cambios"]["cuotas"][str(q["id"])]["despues"] is None
    st, c = _pedir(adm.uid, "POST", ruta, {"cuota_id": q["id"], "nombre": "Ellas"})
    assert st == 200 and not c["dispara"] and c["no_dispara"] == "sin_cambios"
    otro = _estudio(esc)
    assert _pedir(adm.uid, "POST", f"/api/estudios/{otro['id']}/cuotas/consecuencias", {"cuota_id": q["id"], "borrar": True})[0] == 404


def test_r100_2_aviso_de_estudio_cerrado_o_sin_llamadas(cur, esc):
    adm = _admin(esc)
    nuevo = _estudio(esc)
    c = estudios.consecuencias(cur, nuevo["id"], {"tope_intentos_caso": 3})
    assert (c["dispara"], c["no_dispara"]) == (False, "sin_llamadas") and "todavía no llamó" in c["texto"]
    e, _, _, _ = _en_campo(esc, cur)
    estudios.actualizar(cur, e["id"], {"estado": "cerrado"}, adm.uid)
    c = estudios.consecuencias(cur, e["id"], {"tope_intentos_caso": 3})
    assert (c["dispara"], c["no_dispara"]) == (False, "cerrado")


def test_r100_2_el_aviso_no_bloquea_el_pacer(dsn_base):
    """El aviso no escribe ni toma candados del estudio: mientras está abierto, el pacer lee el estudio con FOR SHARE
    (como 0042) sin esperar."""
    from invoke.servicios import recalculo

    e, adm, a, b, casos = _preparar(dsn_base, 3)
    ca, cb = _conexion(dsn_base), _conexion(dsn_base)
    try:
        db.usar_conexion(ca)
        try:
            cura = ca.cursor()
            c = estudios.consecuencias(cura, e["id"], {"tope_intentos_caso": 1,
                                                       "reintentos": [{"codigo_telefono": 6, "espera_min": 60, "tope": None,
                                                                       "ventana": "cualquiera"}]})
        finally:
            db.usar_conexion(None)
        assert c["dispara"] and c["totales"]["cerrado"]["tope_intentos"] == 3      # la transacción del aviso sigue abierta
        curb = cb.cursor()
        curb.execute("SET lock_timeout = '200ms'")
        curb.execute("SELECT id FROM invoke.estudio WHERE id = %s FOR SHARE", (e["id"],))
        curb.execute("SELECT 1 FROM invoke.regla_reintento WHERE estudio_id = %s FOR SHARE", (e["id"],))
        cb.commit()
        ca.rollback()
        assert recalculo.texto_consecuencias(c["totales"]).startswith("Al guardar se recalcula el estudio: 3 casos se cierran")
    finally:
        ca.close()
        cb.close()


def test_r100_2_texto_de_consecuencias():
    from invoke.servicios.recalculo import texto_consecuencias

    cero = {"reprogramado": 0, "cerrado": {"tope_intentos": 0, "tope_disposicion": 0, "tope_franjas": 0},
            "reabierto": {"tope": 0, "fuera_de_cuota": 0}, "sacado_de_pantalla": 0, "no_reabre_suplente": 0}
    assert texto_consecuencias(cero) == "Al guardar se recalcula el estudio, pero ningún caso cambia."
    todo = {"reprogramado": 1240, "cerrado": {"tope_intentos": 30, "tope_disposicion": 0, "tope_franjas": 5},
            "reabierto": {"tope": 10, "fuera_de_cuota": 2}, "sacado_de_pantalla": 3, "no_reabre_suplente": 2}
    assert texto_consecuencias(todo) == (
        "Al guardar se recalcula el estudio: 1.240 casos se reprograman; 35 casos se cierran (30 por tope de intentos, "
        "5 por tope de franjas); 12 casos se reabren (10 por tope, 2 por Fuera de Cuota); 3 casos salen de la pantalla "
        "de un encuestador; 2 casos cerrados no se reabren porque ya activaron un suplente.")
    uno = {**cero, "reprogramado": 1, "cerrado": {"tope_intentos": 0, "tope_disposicion": 1, "tope_franjas": 0},
           "reabierto": {"tope": 0, "fuera_de_cuota": 1}, "sacado_de_pantalla": 1, "no_reabre_suplente": 1}
    assert texto_consecuencias(uno) == (
        "Al guardar se recalcula el estudio: 1 caso se reprograma; 1 caso se cierra (1 por tope de disposición); "
        "1 caso se reabre (1 por Fuera de Cuota); 1 caso sale de la pantalla de un encuestador; 1 caso cerrado no se "
        "reabre porque ya activó un suplente.")


def test_r100_2_la_propuesta_sin_cambios_es_la_foto_de_las_tablas(cur, esc):
    # Una sola forma (armar_config): la propuesta vacía es la foto de las tablas, con cuotas de entrevista incluidas.
    from invoke.servicios import cuotas

    e, adm, _, _ = _en_campo(esc, cur, objetivo_completas=100)
    cuotas.crear(cur, e["id"], {"nombre": "Mujeres", "porcentaje": 25, "condicion": SEXO_2}, adm.uid)
    cuotas.crear(cur, e["id"], {"nombre": "Norte", "objetivo": 5, "condicion": POOL}, adm.uid)
    r = db.uno(cur, "SELECT invoke.config_recalculo(%s) AS a, invoke.config_propuesta(%s, '{}') AS b", (e["id"], e["id"]))
    assert r["a"] == r["b"]
    (q,) = r["a"]["cuotas"].values()
    assert (q["objetivo"], q["variables"], q["activa"]) == (25, ["SEXO"], True)


def test_r100_2_el_nucleo_conserva_el_plan_a_medida(cur):
    """R100.2 (DI-234): el aviso de 20.000 casos tarda unos 4 s con el plan a medida y diez veces más con el genérico;
    sacar `plan_cache_mode = force_custom_plan` del núcleo es la regresión que vigila este test barato."""
    fila = db.uno(cur, "SELECT proconfig FROM pg_proc WHERE oid = 'invoke.recalculo_objetivos'::regproc")
    assert "plan_cache_mode=force_custom_plan" in fila["proconfig"]


@pytest.mark.skipif(not os.environ.get("INVOKE_TEST_LENTO"), reason="lento (unos minutos): INVOKE_TEST_LENTO=1, como en CI")
def test_r100_2_con_20000_casos_el_aviso_tarda_menos_de_10_segundos(dsn_base):
    """Criterio de R100.2 («con 20.000 casos el aviso aparece en menos de 10 segundos») y objetivo de R100.3 (la corrida
    de 20.000 casos en menos de 5 minutos), con la carga de `scripts/medir_recalculo.py` en su propia base descartable:
    tope por caso de 8 a 5 y espera de «6 No contesta» de 120 a 240."""
    import sys

    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts"))
    import medir_recalculo

    r = medir_recalculo.medir(os.environ["INVOKE_TEST_DSN"], 20_000, salida=lambda *_: None)
    assert r["aviso_s"] < medir_recalculo.AVISO_MAX_S, r
    assert r["corrida_s"] < medir_recalculo.CORRIDA_MAX_S, r
    assert r["fin"]["resultado"] == "terminado"


# ═════════════════════════════ P1 estado del recálculo y Observabilidad ═════════════════════════════

def _envejecer(cur, rid, **cols):
    with _como_superusuario(cur):
        sets = ", ".join(f"{k} = %s" for k in cols)
        cur.execute(f"UPDATE invoke.recalculo SET {sets} WHERE id = %s", (*cols.values(), rid))


def test_p1_estado_del_recalculo_en_la_ruta(monkeypatch, cur, esc):
    """«Recalculando: 4.200 de 12.000 casos» mientras corre y «Recalculado el … por …» al terminar: la ruta da hechos,
    total, quién y los totales (el texto lo arma la pantalla, tests/js/c100.test.mjs)."""
    from invoke.servicios import descargas, recalculo
    from tests.test_c54_c59 import _pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    lanzados = []
    monkeypatch.setattr(descargas, "lanzar_trabajo", lambda: lanzados.append(1) or True)
    e = _estudio(esc, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    inv = esc.usuario("Inv", roles=("investigador",))
    for _ in range(3):
        _intentos(cur, e, esc.caso(e), a, SEIS)
    ruta = f"/api/estudios/{e['id']}/recalculo"
    assert _pedir(inv.uid, "GET", ruta) == (200, {"recalculo": None})
    st, r = _pedir(adm.uid, "PATCH", f"/api/estudios/{e['id']}", {"tope_intentos_caso": 5})
    assert st == 200 and r["recalculo_iniciado"] and lanzados == [1]          # lanzado después del commit
    st, r = _pedir(inv.uid, "GET", ruta)
    assert st == 200 and (r["recalculo"]["estado"], r["recalculo"]["hechos"], r["recalculo"]["total"]) == ("pendiente", 0, 3)
    recalculo.tanda(cur, r["recalculo"]["id"], 2)
    r = _pedir(inv.uid, "GET", ruta)[1]["recalculo"]
    assert (r["estado"], r["hechos"], r["total"], r["trabado"]) == ("corriendo", 2, 3, False)
    recalculo.correr(cur, r["id"])
    r = _pedir(inv.uid, "GET", ruta)[1]["recalculo"]
    nombre = db.uno(cur, "SELECT nombre FROM invoke.usuario WHERE uid = %s", (adm.uid,))["nombre"]
    assert (r["estado"], r["pedido_por_nombre"]) == ("terminado", nombre) and r["terminado_en"]
    assert r["totales"]["cerrado"]["tope_intentos"] == 3
    assert estudios.obtener(cur, e["id"])["recalculo"]["id"] == r["id"]
    # Guardar sin cambios no lanza nada.
    _pedir(adm.uid, "PATCH", f"/api/estudios/{e['id']}", {"tope_intentos_caso": 5})
    assert lanzados == [1]
    assert _pedir(adm.uid, "GET", "/api/estudios/999999999/recalculo")[0] == 404


def test_p1_trabado_relanza_el_trabajo(monkeypatch, cur, esc):
    from invoke.servicios import descargas, recalculo
    from tests.test_c54_c59 import _pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    lanzados = []
    monkeypatch.setattr(descargas, "lanzar_trabajo", lambda: lanzados.append(1) or True)
    e, adm, _, _ = _en_campo(esc, cur)
    rid = recalculo.pedir(cur, e["id"], adm.uid)
    ruta = f"/api/estudios/{e['id']}/recalculo"
    assert _pedir(adm.uid, "GET", ruta)[1]["recalculo"]["trabado"] is False and lanzados == []
    _envejecer(cur, rid, pedido_en=dt.datetime.now(MVD) - dt.timedelta(minutes=2))        # nadie lo tomó en un minuto
    assert _pedir(adm.uid, "GET", ruta)[1]["recalculo"]["trabado"] is True and lanzados == [1]
    _envejecer(cur, rid, estado="corriendo", avanzado_en=dt.datetime.now(MVD) - dt.timedelta(seconds=90))
    assert _pedir(adm.uid, "GET", ruta)[1]["recalculo"]["trabado"] is False                # corriendo: 2 minutos
    _envejecer(cur, rid, avanzado_en=dt.datetime.now(MVD) - dt.timedelta(minutes=3))
    assert _pedir(adm.uid, "GET", ruta)[1]["recalculo"]["trabado"] is True and lanzados == [1, 1]
    # Observabilidad también lo relanza al mirarlo.
    assert _pedir(adm.uid, "GET", "/api/observabilidad")[0] == 200 and lanzados == [1, 1, 1]


def _trabajo():
    from services.descargas import main as trabajo

    return trabajo


def test_p1_tomar_recalculo_retoma_sin_avance_y_a_los_3_falla(cur, esc):
    from invoke.servicios import recalculo

    e, adm, _, _ = _en_campo(esc, cur)
    rid = recalculo.pedir(cur, e["id"], adm.uid)
    tomar = lambda: db.uno(cur, "SELECT * FROM invoke.tomar_recalculo() WHERE estudio_id = %s", (e["id"],))  # noqa: E731
    r = tomar()
    assert (r["id"], r["estado"], r["intentos"]) == (rid, "corriendo", 1)
    assert tomar() is None                                  # corriendo y avanzando: no se toma dos veces
    for n in (2, 3):
        _envejecer(cur, rid, avanzado_en=dt.datetime.now(MVD) - dt.timedelta(minutes=3))
        assert tomar()["intentos"] == n                     # la ejecución se cortó: otra lo retoma
    _envejecer(cur, rid, avanzado_en=dt.datetime.now(MVD) - dt.timedelta(minutes=3))
    assert tomar() is None
    f = db.uno(cur, "SELECT estado, error FROM invoke.recalculo WHERE id = %s", (rid,))
    assert f["estado"] == "fallido" and "tres veces" in f["error"]


def test_p1_corrida_que_falla_retoma_desde_el_cursor(monkeypatch, cur, esc):
    """Un recálculo fallido no deja casos a medias: las tandas hechas quedan, el error queda en la fila y Reintentar
    lo retoma desde el cursor (cada caso se revisa una sola vez)."""
    from invoke.servicios import recalculo

    trabajo = _trabajo()
    e = _estudio(esc, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    casos = [esc.caso(e) for _ in range(4)]
    for c in casos:
        _intentos(cur, e, c, a, SEIS)
    rid = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 5}, adm.uid)["recalculo_iniciado"]
    original = recalculo.tanda
    llamadas = []

    def tanda(cur_, rid_, limite=500):
        llamadas.append(rid_)
        if len(llamadas) == 2:
            raise RuntimeError("se cayó a mitad")
        return original(cur_, rid_, 2)
    monkeypatch.setattr(recalculo, "tanda", tanda)
    assert trabajo.vaciar_recalculos() >= 1
    f = db.uno(cur, "SELECT estado, error, hechos, cursor_caso FROM invoke.recalculo WHERE id = %s", (rid,))
    assert f["estado"] == "fallido" and "se cayó a mitad" in f["error"] and f["hechos"] == 2
    assert [esc.caso_estado(c["id"])["estado"] for c in casos] == ["cerrado", "cerrado", "pendiente", "pendiente"]
    recalculo.reintentar(cur, adm.uid, rid)
    assert trabajo.vaciar_recalculos() >= 1
    f = db.uno(cur, "SELECT estado, hechos, total, reintentado_por, error FROM invoke.recalculo WHERE id = %s", (rid,))
    assert (f["estado"], f["hechos"], f["total"], f["reintentado_por"], f["error"]) == ("terminado", 4, 4, adm.uid, None)
    assert [esc.caso_estado(c["id"])["estado"] for c in casos] == ["cerrado"] * 4
    assert len(_recalculados(cur, e)) == 4


def test_p1_el_trabajo_reintenta_una_tanda_que_choca(monkeypatch, cur, esc):
    from invoke.servicios import recalculo

    trabajo = _trabajo()
    e, adm, _, _ = _en_campo(esc, cur)
    rid = recalculo.pedir(cur, e["id"], adm.uid)
    original, veces = recalculo.tanda, []

    def tanda(cur_, rid_, limite=500):
        veces.append(1)
        if len(veces) < 3:
            raise psycopg.errors.LockNotAvailable("candado")
        return original(cur_, rid_, limite)
    monkeypatch.setattr(recalculo, "tanda", tanda)
    r = trabajo.correr_recalculo({"id": rid}, espera_s=0)
    assert r["estado"] == "terminado" and len(veces) == 3


def test_p1_reintentar_solo_administracion_y_solo_el_fallido_vivo(monkeypatch, cur, esc):
    from invoke.servicios import descargas, recalculo
    from tests.test_c54_c59 import _pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    monkeypatch.setattr(descargas, "lanzar_trabajo", lambda: True)
    e, adm, _, _ = _en_campo(esc, cur)
    sup = esc.usuario("Sup", roles=("supervisor",))
    rid = recalculo.pedir(cur, e["id"], adm.uid)
    ruta = f"/api/recalculos/{rid}/reintentar"
    st, r = _pedir(adm.uid, "POST", ruta)
    assert st == 409 and "fallido que sigue vigente" in r["error"]               # pendiente: no se reintenta
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.fallar_recalculo(%s, 'se cayó')", (rid,))
    assert _pedir(sup.uid, "POST", ruta)[0] == 403
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="Solo administración"):
        recalculo.reintentar(cur, sup.uid, rid)
    cur.execute("ROLLBACK TO SAVEPOINT s")
    st, r = _pedir(adm.uid, "POST", ruta)
    assert st == 200 and (r["estado"], r["reintentado_por"], r["error"]) == ("pendiente", adm.uid, None)
    # Un fallido que ya reemplazó otro recálculo no se reintenta: gana el último.
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.fallar_recalculo(%s, 'otra vez')", (rid,))
    nuevo = recalculo.pedir(cur, e["id"], adm.uid)
    assert db.uno(cur, "SELECT estado, reemplazado_por FROM invoke.recalculo WHERE id = %s", (rid,)) == {
        "estado": "abandonado", "reemplazado_por": nuevo}
    assert _pedir(adm.uid, "POST", ruta)[0] == 409
    assert _pedir(adm.uid, "POST", "/api/recalculos/999999999/reintentar")[0] == 409


def test_p1_observabilidad_lista_recalculos(cur, esc):
    from invoke.servicios import observabilidad, recalculo

    e, adm, _, _ = _en_campo(esc, cur)
    rid = recalculo.pedir(cur, e["id"], adm.uid)
    recalculo.correr(cur, rid)
    o = observabilidad.estado(cur)["recalculos"]
    fila = next(x for x in o["recalculos"] if x["id"] == rid)
    assert (fila["estudio"], fila["estado"], fila["error"], fila["trabado"]) == (e["codigo"], "terminado", None, False)
    assert isinstance(fila["duracion_s"], int) and fila["totales"] is not None
    assert "fallido" in o["regla"] or "Amarillo" in o["regla"]
    otro = recalculo.pedir(cur, e["id"], adm.uid)
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.fallar_recalculo(%s, 'la base no respondió')", (otro,))
    o = observabilidad.estado(cur)
    fila = next(x for x in o["recalculos"]["recalculos"] if x["id"] == otro)
    assert fila["error"] == "la base no respondió" and o["recalculos"]["semaforo"] == "amarillo"
    assert any(f"el recálculo {otro} falló" in m for m in o["recalculos"]["motivos"])
    assert observabilidad.semaforo_recalculos([]) == ("gris", [])


def test_p1_el_trabajo_vacia_recalculos_sin_bucket(monkeypatch, cur, esc):
    """El trabajo corre los recálculos sin `DESCARGAS_BUCKET` ni cliente de Cloud Storage (se crean recién para la
    primera descarga): primero los recálculos y el latido los cuenta."""
    from invoke.servicios import recalculo

    trabajo = _trabajo()
    monkeypatch.delenv("DESCARGAS_BUCKET", raising=False)
    monkeypatch.setattr(trabajo, "tomar", lambda: None)            # sin descargas pendientes
    monkeypatch.setattr(trabajo.ClientePerezoso, "bucket", lambda *_: pytest.fail("no hacía falta Cloud Storage"))
    e = _estudio(esc, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    c = esc.caso(e)
    _intentos(cur, e, c, a, SEIS)
    rid = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 5}, adm.uid)["recalculo_iniciado"]
    trabajo.main()
    assert db.uno(cur, "SELECT estado FROM invoke.recalculo WHERE id = %s", (rid,))["estado"] == "terminado"
    assert esc.caso_estado(c["id"])["motivo_cierre"] == "tope_intentos"
    latido = db.uno(cur, "SELECT datos FROM invoke.latido_servicio WHERE servicio = 'descargas' ORDER BY visto_en DESC LIMIT 1")
    assert latido["datos"]["resultado"] == "ok" and latido["datos"]["recalculos"] >= 1
    assert recalculo.estado(cur, e["id"])["estado"] == "terminado"


def test_p1_un_iniciado_y_un_terminado_por_recalculo(cur, esc):
    from invoke.servicios import recalculo

    e, adm, _, _ = _en_campo(esc, cur, tope_intentos_franja=10)
    ids = [estudios.actualizar(cur, e["id"], {"tope_intentos_caso": n}, adm.uid)["recalculo_iniciado"] for n in (5, 6, 7)]
    recalculo.correr(cur, ids[-1])
    cuenta = db.todos(cur, """SELECT datos ->> 'recalculo' AS r, count(*) FILTER (WHERE tipo = 'recalculo_iniciado') AS i,
                                     count(*) FILTER (WHERE tipo = 'recalculo_terminado') AS t
                              FROM invoke.evento WHERE estudio_id = %s AND tipo IN ('recalculo_iniciado', 'recalculo_terminado')
                              GROUP BY 1 ORDER BY 1""", (e["id"],))
    assert {(int(x["r"]), x["i"], x["t"]) for x in cuenta} == {(i, 1, 1) for i in ids}



def test_p1_cerrar_el_estudio_abandona_el_recalculo_fallido(cur, esc):
    """P1: un recálculo fallido en un estudio que se cierra no queda en Observabilidad para siempre (no se puede
    reintentar en un estudio cerrado): cerrarlo lo abandona con su `recalculo_terminado`, igual que al pendiente."""
    from invoke.servicios import observabilidad, recalculo

    e, adm, _, _ = _en_campo(esc, cur)
    rid = recalculo.pedir(cur, e["id"], adm.uid)
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.fallar_recalculo(%s, 'se cayó')", (rid,))
    estudios.actualizar(cur, e["id"], {"estado": "cerrado"}, adm.uid)
    assert db.uno(cur, "SELECT estado FROM invoke.recalculo WHERE id = %s", (rid,))["estado"] == "abandonado"
    (fin,) = db.todos(cur, """SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_terminado'""",
                      (e["id"],))
    assert fin["datos"]["recalculo"] == rid and fin["datos"]["resultado"] == "abandonado"
    o = observabilidad.estado(cur)["recalculos"]
    assert rid not in {x["id"] for x in o["recalculos"] if x["estado"] == "fallido"}
    assert not any(f"el recálculo {rid} falló" in m for m in o["motivos"])


def test_p1_el_avance_no_pasa_del_total(cur, esc):
    """P1 («Recalculando: 4.200 de 12.000 casos»): un caso fresco que recibe su primer intento mientras el recálculo
    espera entra en el recorrido; el total crece con él y nunca se muestra «2 de 1 caso»."""
    from invoke.servicios import recalculo

    e = _estudio(esc, tope_intentos_franja=10)
    adm, a = _admin(esc), esc.usuario()
    viejo, fresco = esc.caso(e), esc.caso(e)
    _intentos(cur, e, viejo, a, SEIS[:2])
    rid = estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 5}, adm.uid)["recalculo_iniciado"]
    assert db.uno(cur, "SELECT total FROM invoke.recalculo WHERE id = %s", (rid,))["total"] == 1
    _intento(cur, e, fresco, a, _local(MIERCOLES, 10), 6)
    r = recalculo.correr(cur, rid)
    assert (r["estado"], r["hechos"], r["total"]) == ("terminado", 2, 2)


# ═════════════════════════════ R100.6 casos en la pantalla del encuestador ═════════════════════════════
# La regla vive en la base (DI-242): `motivo_no_discable` la usan el disparador de `llamada_originada` y el núcleo del
# recálculo para sacar casos de la pantalla. Lo que hace el puesto con el aviso: tests/js/c100.test.mjs.

def _en_pantalla(cur, esc, **params):
    """Un caso con un «6 No contesta» de hace dos horas, en la pantalla de un encuestador en preview (sin llamada)."""
    e = _estudio(esc, franjas=TODO_EL_DIA, modo_discado=params.pop("modo_discado", "preview"), **params)
    adm, a = _admin(esc), esc.usuario()
    esc.sesion(a, e)
    _regla(cur, e, 6, ventana="cualquiera", espera_min=0)
    c = esc.caso(e)
    hace_rato = dt.datetime.now(MVD).replace(microsecond=0) - dt.timedelta(hours=2)
    _intento(cur, e, c, a, hace_rato, 6)
    return e, adm, a, c, hace_rato


def _a_la_pantalla(cur, a, c):
    assert estacion.siguiente_caso(cur, a)["id"] == c["id"]


def _rechazos(cur, e):
    return db.todos(cur, """SELECT camino, caso_id, participante_id, motivo FROM invoke.discado_rechazado
                            WHERE estudio_id = %s ORDER BY id""", (e["id"],))


def _originadas(cur, caso):
    return db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'llamada_originada'",
                  (caso["id"],))["n"]


def _originar_directo(cur, e, caso, participante_id):
    """Lo que hace cualquier camino que disca: insertar la `llamada_originada` (en un savepoint)."""
    with cur.connection.transaction():
        db.evento(cur, "llamada_originada", estudio_id=e["id"], caso_id=caso["id"], llamada_id=str(uuid.uuid4()),
                  participante_id=participante_id,
                  datos={"tipo": "encuesta", "numero": caso["numero"], "modo": "preview", "telefono_id": caso["telefono_id"]})


def _texto_proximo(t):
    local = t.astimezone(MVD)
    return f"Este caso ya no corresponde llamarlo: su próximo intento es el {local:%d/%m} a las {local:%H:%M}"


def _forzar_no_elegible(cur, caso_id, motivo="no_disponible"):
    """Para los caminos a los que el pool nunca les da un caso no elegible (el pacer, el disparo al asignar): la regla
    dice que este caso no se disca. DDL dentro de la transacción del test: se deshace con ella."""
    with _como_superusuario(cur):
        cur.execute(f"""CREATE OR REPLACE FUNCTION invoke.motivo_no_discable(ce invoke.caso_estado, p_participante bigint,
                                                                        p_ahora timestamptz)
                        RETURNS text LANGUAGE sql STABLE AS $$
                          SELECT CASE WHEN ce.caso_id = {int(caso_id)} THEN '{motivo}' END $$""")


def test_r100_6_el_puesto_recibe_este_caso_ya_no_corresponde_llamarlo(monkeypatch, cur, esc):
    """Criterio: el puesto muestra «Este caso ya no corresponde llamarlo: <motivo>» y pide el siguiente, a más tardar en
    10 segundos o en su próxima consulta al servidor. La sala le empuja la liberación con sus datos en el momento; sin
    la sala, GET /api/estacion/caso trae el texto."""
    import asyncio
    import json

    from services.sala import main as sala_main
    from tests.test_c54_c59 import _pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e, adm, a, c, hace_rato = _en_pantalla(cur, esc)
    st, r = _pedir(a.uid, "POST", "/api/estacion/siguiente")
    assert st == 200 and r["caso"]["id"] == c["id"]
    otro = esc.caso(e)
    assert _pedir(a.uid, "GET", "/api/estacion/caso")[1]["liberado"] is None
    _regla(cur, e, 6, espera_min=60 * 48)                  # su próximo intento pasa a dentro de dos días
    _recalcular(cur, e, adm)
    st, r = _pedir(a.uid, "GET", "/api/estacion/caso")
    texto = _texto_proximo(hace_rato + dt.timedelta(hours=48))
    assert st == 200 and r["caso"] is None and r["liberado"] == {"caso_id": c["id"], "texto": texto}

    # La sala se lo empuja al puesto con los datos (el aviso de la base no los trae).
    lib = db.uno(cur, "SELECT id FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado' ORDER BY id DESC LIMIT 1",
                 (c["id"],))

    class WS:
        def __init__(self):
            self.enviados = []

        async def send_text(self, t):
            self.enviados.append(json.loads(t))

    s, ws = sala_main.Sala(), WS()
    s.encuestadores[a.participante_id].add(ws)
    asyncio.run(s.al_evento({"id": lib["id"], "tipo": "caso_liberado", "participante_id": a.participante_id,
                             "estudio_id": e["id"], "caso_id": c["id"]}))
    (m,) = ws.enviados
    assert (m["tipo"], m["caso_id"], m["datos"]["motivo"], m["datos"]["detalle"]) == ("caso_liberado", c["id"], "recalculo", texto)

    # Pide el siguiente: le llega el otro y el aviso ya no vuelve.
    st, r = _pedir(a.uid, "POST", "/api/estacion/siguiente")
    assert st == 200 and r["caso"]["id"] == otro["id"]
    st, r = _pedir(a.uid, "GET", "/api/estacion/caso")
    assert r["caso"]["id"] == otro["id"] and r["liberado"] is None
    # Una liberación que no es del recálculo (el salteo) no trae el aviso.
    estacion.saltar_caso(cur, a, otro["id"], "no atiende nunca")
    assert estacion.liberado_por_recalculo(cur, a) is None


def test_r100_6_servidor_rechaza_discar_un_caso_no_elegible(monkeypatch, cur, esc):
    """Criterio: el servidor rechaza discar un caso que no es elegible en ese momento (cerrado, o `disponible_desde`
    futuro sin agenda vigente), aunque el puesto todavía lo muestre. 409 con el texto, una fila en
    `discado_rechazado` (no es un hecho del caso) y ningún evento."""
    from tests.test_c54_c59 import _pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    llamar = lambda u, c: _pedir(u.uid, "POST", "/api/estacion/llamar", {"caso_id": c["id"], "telefono_id": c["telefono_id"]})

    # Próximo intento en el futuro.
    e, adm, a, c, hace_rato = _en_pantalla(cur, esc)
    _a_la_pantalla(cur, a, c)
    _regla(cur, e, 6, espera_min=60 * 48)
    _recalcular(cur, e, adm)
    st, r = llamar(a, c)
    assert st == 409 and r["error"] == _texto_proximo(hace_rato + dt.timedelta(hours=48))
    assert r["detalle"] == {"motivo": "no_elegible", "por": "no_disponible"}
    assert _rechazos(cur, e) == [{"camino": "llamar", "caso_id": c["id"], "participante_id": a.participante_id,
                                  "motivo": "no_disponible"}]
    assert _originadas(cur, c) == 1 and esc.caso_estado(c["id"])["estado"] == "pendiente"

    # Cerrado.
    e, adm, a, c, _ = _en_pantalla(cur, esc)
    _a_la_pantalla(cur, a, c)
    _tope(cur, e, 1)
    _recalcular(cur, e, adm)
    st, r = llamar(a, c)
    assert st == 409 and r["error"] == "Este caso ya no corresponde llamarlo: está cerrado (llegó al tope de intentos)"
    assert r["detalle"]["por"] == "cerrado" and [x["motivo"] for x in _rechazos(cur, e)] == ["cerrado"]
    assert _originadas(cur, c) == 1

    # Lo tiene otro encuestador (el recálculo lo soltó y el pool se lo dio a otro).
    b = esc.usuario()
    esc.sesion(b, e)
    tomado = esc.caso(e)
    db.evento(cur, "caso_asignado", caso_id=tomado["id"], participante_id=b.participante_id)
    st, r = llamar(a, tomado)
    assert st == 409 and r["error"] == "Este caso ya no corresponde llamarlo: lo tiene otro encuestador"
    assert [x["motivo"] for x in _rechazos(cur, e)] == ["cerrado", "no_asignado"] and _originadas(cur, tomado) == 0

    # La base decide aunque el pedido no pase por el puesto: SQLSTATE 55000 y la pista con el motivo.
    for caso, quien, motivo in ((c, a, "cerrado"), (tomado, a, "no_asignado")):
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState) as err:
            _originar_directo(cur, e, caso, quien.participante_id)
        assert err.value.diag.message_hint == f"caso_no_elegible:{motivo}"
        assert err.value.diag.message_primary.startswith("Este caso ya no corresponde llamarlo: ")
    # Un caso que espera su próximo intento tampoco sale por el pacer (sin participante).
    e2, adm2, a2, c2, _ = _en_pantalla(cur, esc)
    _regla(cur, e2, 6, espera_min=60 * 48)
    _recalcular(cur, e2, adm2)
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState, match="su próximo intento es el"):
        _originar_directo(cur, e2, c2, None)
    # Y la red de seguridad del enrutador lo convierte en 409 con el texto si un camino no lo atrapa.
    from invoke import api

    @api.app.ruta("POST", "/api/test-c100-originar")
    def _sin_atrapar(p):
        with db.transaccion() as k:
            _originar_directo(k, e2, c2, None)

    try:
        st, r = _pedir(a2.uid, "POST", "/api/test-c100-originar")
    finally:
        api.app.rutas.pop()
    assert st == 409 and r["error"].startswith("Este caso ya no corresponde llamarlo: su próximo intento es el ")
    assert r["detalle"] == {"motivo": "no_elegible", "por": "no_disponible"}


def test_r100_6_reserva_del_supervisor_y_agenda_vigente_se_siguen_discando(cur, esc):
    """Un caso que espera su próximo intento se disca igual si le llegó por una reserva del supervisor (que no espera el
    reintento, 0029) o si tiene la agenda vigente: son las entregas que no esperan, y el recálculo tampoco los saca."""
    e = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="preview")
    adm, a, sup = _admin(esc), esc.usuario(), esc.usuario("Sup", ("supervisor",))
    _regla(cur, e, 6, ventana="cualquiera", espera_min=240)
    c = esc.caso(e)
    _intento(cur, e, c, a, dt.datetime.now(MVD) - dt.timedelta(minutes=1), 6)
    assert esc.caso_estado(c["id"])["disponible_desde"] > dt.datetime.now(MVD)
    esc.sesion(a, e)
    db.uno(cur, "SELECT invoke.reservar_caso(%s, %s, %s, NULL)", (c["id"], a.participante_id, sup.uid))
    _a_la_pantalla(cur, a, c)
    _regla(cur, e, 6, espera_min=300)                       # el recálculo no lo saca: le llegó por la reserva
    _recalcular(cur, e, adm)
    assert esc.caso_estado(c["id"])["asignado_a"] == a.participante_id
    r = estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})
    assert r["llamada_id"] and esc.caso_estado(c["id"])["estado"] == "en_llamada"

    # Agenda vigente: se disca aunque `disponible_desde` esté en el futuro; sin la agenda, no.
    d = esc.caso(e)
    b = esc.usuario()
    esc.sesion(b, e)
    with _como_superusuario(cur):
        cur.execute("""UPDATE invoke.caso_estado SET disponible_desde = now() + interval '3 hours',
                       agenda_desde = now() - interval '10 minutes', agenda_hasta = now() + interval '1 hour',
                       estado = 'agendado', asignado_a = NULL WHERE caso_id = %s""", (d["id"],))
    assert db.uno(cur, "SELECT * FROM invoke.caso_no_discable(%s, %s)", (d["id"], b.participante_id))["motivo"] is None
    with _como_superusuario(cur):
        cur.execute("UPDATE invoke.caso_estado SET agenda_desde = NULL, agenda_hasta = NULL, estado = 'pendiente' WHERE caso_id = %s",
                    (d["id"],))
    r = db.uno(cur, "SELECT * FROM invoke.caso_no_discable(%s, %s)", (d["id"], b.participante_id))
    assert r["motivo"] == "no_disponible" and r["texto"].startswith("Este caso ya no corresponde llamarlo: su próximo intento es el ")


@pytest.mark.parametrize("primero", ["recalculo", "llamar"])
def test_r100_6_carrera_recalculo_contra_llamar(dsn_base, primero):
    """Criterio: cubre la carrera entre el recálculo y el botón Llamar. La tanda y el disparador toman la misma fila del
    caso: si la tanda suelta el caso primero, el Llamar que esperaba falla; si la llamada salió primero, el recálculo
    no lo toca."""
    import threading
    import time

    e, adm, a, b, casos = _preparar(dsn_base, 1)
    (x,) = casos
    ca, cb = _conexion(dsn_base), _conexion(dsn_base)
    try:
        cura, curb = ca.cursor(), cb.cursor()
        db.usar_conexion(cb)
        try:
            assert estacion.siguiente_caso(curb, b)["id"] == x["id"]
        finally:
            db.usar_conexion(None)
        cb.commit()
        cura.execute("UPDATE invoke.estudio SET tope_intentos_caso = 1 WHERE id = %s", (e["id"],))
        if primero == "recalculo":
            rid = db.uno(cura, "SELECT invoke.pedir_recalculo(%s, %s) AS id", (e["id"], adm.uid))["id"]
            assert db.uno(cura, "SELECT invoke.recalcular_tanda(%s) AS r", (rid,))["r"]["estado"] == "terminado"
            out = {}

            def _llamar():
                try:
                    estacion.llamar(curb, b, {"caso_id": x["id"], "telefono_id": x["telefono_id"]})
                except Exception as err:  # noqa: BLE001 - lo mira el test
                    out["error"] = err

            hilo = threading.Thread(target=_llamar)
            hilo.start()
            time.sleep(0.5)
            assert hilo.is_alive(), "el Llamar espera la fila que tiene la tanda"
            ca.commit()
            hilo.join(10)
            cb.rollback()
            assert isinstance(out.get("error"), estacion.CasoNoElegible) and out["error"].por == "cerrado"
            assert db.uno(cura, "SELECT estado FROM invoke.caso_estado WHERE caso_id = %s", (x["id"],))["estado"] == "cerrado"
        else:
            # La llamada sale primero y todavía no confirmó: la tanda deja el caso para el final (SKIP LOCKED), la
            # última vuelta espera la fila y, cuando la llamada confirma, ve el caso en llamada y no lo toca. (La llamada se fecha con la historia de _preparar: lo que
            # este test confirma queda en la base de la sesión y no debe sumar llamadas de hoy a otros tests.)
            lid = str(uuid.uuid4())
            db.usar_conexion(cb)
            try:
                db.evento(curb, "llamada_originada", estudio_id=e["id"], caso_id=x["id"], llamada_id=lid,
                          participante_id=b.participante_id, ocurrido_en=HACE_TRES_DIAS + dt.timedelta(hours=1),
                          datos={"tipo": "encuesta", "numero": x["numero"], "modo": "preview", "telefono_id": x["telefono_id"]})
            finally:
                db.usar_conexion(None)
            rid = db.uno(cura, "SELECT invoke.pedir_recalculo(%s, %s) AS id", (e["id"], adm.uid))["id"]
            r1 = db.uno(cura, "SELECT invoke.recalcular_tanda(%s) AS r", (rid,))["r"]
            assert (r1["estado"], r1["saltados"], r1["cambios"]) == ("corriendo", 1, 0)
            out = {}

            def _tanda():
                out["r"] = db.uno(cura, "SELECT invoke.recalcular_tanda(%s) AS r", (rid,))["r"]

            hilo = threading.Thread(target=_tanda)
            hilo.start()
            time.sleep(0.5)
            assert hilo.is_alive(), "la tanda espera la fila que tiene la llamada"
            cb.commit()
            hilo.join(10)
            assert (out["r"]["estado"], out["r"]["cambios"]) == ("terminado", 0)
            ca.commit()
            ce = db.uno(cura, "SELECT estado, asignado_a FROM invoke.caso_estado WHERE caso_id = %s", (x["id"],))
            assert ce == {"estado": "en_llamada", "asignado_a": b.participante_id}
            assert not db.todos(cura, "SELECT 1 FROM invoke.evento WHERE caso_id = %s AND tipo IN ('caso_recalculado', 'caso_liberado')",
                                (x["id"],))
            # Lo confirmado queda en la base de la sesión: la llamada termina, para no contar como llamada en curso.
            db.evento(curb, "llamada_finalizada", caso_id=x["id"], llamada_id=lid, participante_id=b.participante_id,
                      ocurrido_en=HACE_TRES_DIAS + dt.timedelta(hours=1, minutes=1), datos={"causa": 16})
            cb.commit()
    finally:
        ca.close()
        cb.close()


def test_r100_6_disparo_automatico_y_pacer(monkeypatch, cur, esc):
    """Criterio: también el disparo automático (Reintentar, y el disparo al asignar) y el pacer: el pacer saltea el caso,
    deja el rechazo y sigue."""
    from tests.test_c54_c59 import _pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    # «Reintentar» un disparo que no salió (sin audio) después de que el recálculo cerró el caso.
    e = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="preview", disparo_automatico=True)
    adm, a = _admin(esc), esc.usuario()
    esc.sesion(a, e, audio=False)
    _regla(cur, e, 6, ventana="cualquiera", espera_min=0)
    c = esc.caso(e)
    _intento(cur, e, c, a, dt.datetime.now(MVD) - dt.timedelta(hours=2), 6)
    ficha = estacion.siguiente_caso(cur, a)
    assert ficha["id"] == c["id"] and ficha["disparo"]["ok"] is False and ficha["disparo"]["reintentar"] is True
    db.evento(cur, "audio_conectado", participante_id=a.participante_id, datos={"canal": "canal-c100"})
    _tope(cur, e, 1)
    _recalcular(cur, e, adm)
    st, r = _pedir(a.uid, "POST", f"/api/estacion/casos/{c['id']}/disparar")
    assert st == 409 and r["error"] == "Este caso ya no corresponde llamarlo: está cerrado (llegó al tope de intentos)"
    assert _rechazos(cur, e) == [{"camino": "disparo", "caso_id": c["id"], "participante_id": a.participante_id,
                                  "motivo": "cerrado"}]

    # El disparo al asignar: no sale, no ofrece reintentar y deja el rechazo (en la misma transacción).
    d = esc.caso(e)
    _forzar_no_elegible(cur, d["id"])
    ficha = estacion.siguiente_caso(cur, a)
    assert ficha["id"] == d["id"]
    assert (ficha["disparo"]["ok"], ficha["disparo"]["reintentar"], ficha["disparo"]["no_elegible"]) == (False, False, True)
    assert ficha["disparo"]["motivo"].startswith("Este caso ya no corresponde llamarlo: ")
    assert _rechazos(cur, e)[-1] == {"camino": "disparo", "caso_id": d["id"], "participante_id": a.participante_id,
                                     "motivo": "no_disponible"}
    assert _originadas(cur, d) == 0

    # El pacer: saltea el caso y disca otro.
    p = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="power")
    x, y = esc.caso(p), esc.caso(p)
    _forzar_no_elegible(cur, x["id"])
    llamadas = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 5)", (p["id"],))
    assert x["id"] not in [ll["caso_id"] for ll in llamadas] and _originadas(cur, x) == 0
    assert {"camino": "pacer", "caso_id": x["id"], "participante_id": None, "motivo": "no_disponible"} in _rechazos(cur, p)
    # Si el pool vuelve a dar el mismo caso (lo tiene tomado esta transacción), la ráfaga termina en vez de insistir.
    assert len([f for f in _rechazos(cur, p) if f["caso_id"] == x["id"]]) == 1
    assert [ll["caso_id"] for ll in llamadas] in ([], [y["id"]])


def test_r100_6_la_liberacion_no_cuenta_como_intento_ni_disposicion(cur, esc):
    """Criterio: la liberación no cuenta como intento ni como disposición (en la proyección ni en los reportes)."""
    e, adm, a, c, _ = _en_pantalla(cur, esc)
    _a_la_pantalla(cur, a, c)
    clasif = lambda: db.uno(cur, "SELECT * FROM invoke.clasificar_casos(%s, 'parcial') WHERE caso_id = %s", (e["id"], c["id"]))
    disps = lambda: db.uno(cur, """SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s
                                   AND tipo IN ('disposicion_telefono', 'disposicion_encuesta')""", (c["id"],))["n"]
    antes, ce0, n0 = clasif(), esc.caso_estado(c["id"]), disps()
    _regla(cur, e, 6, espera_min=60 * 48)
    _recalcular(cur, e, adm)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["asignado_a"]) == ("pendiente", None)
    assert (ce["intentos"], ce["intentos_por_disposicion"], ce["ultima_disp_tel"], ce["ultima_disp_enc"]) == \
        (ce0["intentos"], ce0["intentos_por_disposicion"], ce0["ultima_disp_tel"], ce0["ultima_disp_enc"]) == (1, {"6": 1}, 6, None)
    assert clasif() == antes and disps() == n0 == 1


def test_r100_6_con_la_llamada_originada_o_conectada_no_se_saca(cur, esc):
    """Criterio: un caso con la llamada ya originada o conectada no se saca (en llamada no se toca, R100.3): ni el del
    puesto, ni el del pacer antes y después de que atiendan."""
    e, adm, a, c, _ = _en_pantalla(cur, esc)
    _a_la_pantalla(cur, a, c)
    estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})
    p = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="power")
    _regla(cur, p, 6, ventana="cualquiera", espera_min=0)
    x, z = esc.caso(p), esc.caso(p)
    q = esc.usuario()
    for caso in (x, z):
        _intento(cur, p, caso, q, dt.datetime.now(MVD) - dt.timedelta(hours=2), 6)
    llamadas = {ll["caso_id"]: ll for ll in db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 2)", (p["id"],))}
    assert set(llamadas) == {x["id"], z["id"]}
    b = esc.usuario()
    esc.sesion(b, p)
    db.evento(cur, "llamada_conectada", caso_id=z["id"], llamada_id=llamadas[z["id"]]["llamada_id"],
              participante_id=b.participante_id)
    for est, casos in ((e, (c,)), (p, (x, z))):
        _tope(cur, est, 1)
        _recalcular(cur, est, adm)
        for caso in casos:
            assert esc.caso_estado(caso["id"])["estado"] == "en_llamada" and _recalculados(cur, est, caso) == []
    assert esc.caso_estado(c["id"])["asignado_a"] == a.participante_id
    assert esc.caso_estado(z["id"])["asignado_a"] == b.participante_id


# ═════════════════════════════ R100.7 cuotas de entrevista: reabrir los Fuera de Cuota ═════════════════════════════
# La 6 guarda las cuotas que lo sacaron; el núcleo del recálculo lo reabre si ninguna sigue llena y no supera un tope,
# y descarta sus respuestas (DI-241). El ejemplo de la especificación, en chico: «Mujeres 18–29» de 2 a 3 con 2
# logradas y 3 Fuera de Cuota.

MUJERES = {"op": "==", "args": [{"var": "SEXO"}, "2"]}
VARONES = {"op": "==", "args": [{"var": "SEXO"}, "1"]}


def _con_cuota_de_entrevista(cur, esc, objetivo=2, condicion=MUJERES, nombre="Mujeres 18–29", **params):
    """Un estudio en preview, todo el día, con una cuota de entrevista; el administrador y un encuestador en sesión."""
    from invoke.servicios import cuotas

    e = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="preview", **params)
    adm, a = _admin(esc), esc.usuario()
    esc.sesion(a, e)
    q = cuotas.crear(cur, e["id"], {"nombre": nombre, "objetivo": objetivo, "condicion": condicion}, adm.uid)
    return e, adm, a, q


def _entrevistar(esc, e, a, caso=None, **respuestas):
    """Una entrevista en curso (la llamada conectada, Contesta, encuesta aceptada) con esas respuestas guardadas."""
    from tests.test_c101 import _entrevista, _guardar

    _, c, ll = _entrevista(esc, e, u=a, caso=caso)
    if respuestas:
        _guardar(esc, a, c, ll, respuestas)
    return c, ll


def _colgar(cur, a, c, ll):
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll, participante_id=a.participante_id,
              datos={"causa": 16})


def _completa(cur, esc, e, a, caso=None, sexo="2"):
    from tests.test_c24_c33 import _d

    c, ll = _entrevistar(esc, e, a, caso, SEXO=sexo, NOTA=7)
    estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=3))
    _colgar(cur, a, c, ll)
    return c, ll


def _fuera_de_cuota(cur, esc, e, a, caso=None, sexo="2"):
    from tests.test_c24_c33 import _d

    c, ll = _entrevistar(esc, e, a, caso, SEXO=sexo)
    estacion.terminar_encuesta(cur, a, _d(c, ll, fuera_de_cuota=True))
    _colgar(cur, a, c, ll)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["motivo_cierre"], ce["ultima_disp_enc"]) == ("cerrado", "disposicion_final", 6)
    return c


def _la_6(cur, caso):
    return db.uno(cur, """SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'disposicion_encuesta'
                          AND (datos ->> 'codigo')::int = 6 ORDER BY id DESC LIMIT 1""", (caso["id"],))["datos"]


def _correr(cur, rid):
    from invoke.servicios import recalculo

    assert rid, "el cambio tenía que dejar un recálculo"
    r = recalculo.correr(cur, rid)
    assert r["estado"] == "terminado"
    return r


def _ahora(cur):
    return db.uno(cur, "SELECT clock_timestamp() AS t")["t"]


def _en_pool(cur, e, caso):
    return caso["id"] in {x["caso_id"] for x in db.todos(cur, "SELECT caso_id FROM invoke.pool_elegible(%s, clock_timestamp())",
                                                          (e["id"],))}


def _reabiertos(cur, e):
    return {x["caso_id"]: x["datos"] for x in _recalculados(cur, e) if x["datos"]["accion"] == "reabierto"}


def _subir(cur, q, adm, **cambio):
    from invoke.servicios import cuotas

    return cuotas.actualizar(cur, q["id"], cambio, adm.uid)["recalculo_iniciado"]


def test_r100_7_fuera_de_cuota_guarda_las_cuotas_que_lo_sacaron(monkeypatch, cur, esc):
    """Criterio: desde C100, el evento de la 6 guarda los ids de las cuotas llenas que lo sacaron (las que devuelve
    `cuotas.evaluar` en `estacion.terminar`). Con dos cuotas llenas, las dos; una en la que no cae, no. También por la
    ruta. La base solo los acepta en la 6 y si son cuotas del estudio del caso."""
    from invoke.servicios import cuotas
    from tests.test_c24_c33 import _d
    from tests.test_c54_c59 import _pedir

    e, adm, a, q1 = _con_cuota_de_entrevista(cur, esc, objetivo=0)
    q2 = cuotas.crear(cur, e["id"], {"nombre": "Todas las mujeres", "objetivo": 0, "condicion": MUJERES}, adm.uid)
    cuotas.crear(cur, e["id"], {"nombre": "Varones", "objetivo": 0, "condicion": VARONES}, adm.uid)
    c = _fuera_de_cuota(cur, esc, e, a)
    d = _la_6(cur, c)
    assert d["cuotas"] == sorted([q1["id"], q2["id"]]) and d["origen"] == "sistema"
    # Por la ruta del puesto.
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    c2, ll = _entrevistar(esc, e, a, SEXO="2")
    st, r = _pedir(a.uid, "POST", "/api/estacion/terminar", _d(c2, ll, fuera_de_cuota=True))
    assert st == 200, r
    _colgar(cur, a, c2, ll)
    assert _la_6(cur, c2)["cuotas"] == sorted([q1["id"], q2["id"]])
    # El cuerpo de la ruta no las puede inventar: finalizar no las lee del cuerpo.
    c3, ll3 = _entrevistar(esc, e, a, SEXO="2")
    estacion.finalizar(cur, a, {**_d(c3, ll3), "disposicion_encuesta": 6, "origen": "sistema", "cuotas": [999999]})
    _colgar(cur, a, c3, ll3)
    assert "cuotas" not in _la_6(cur, c3)
    # La base: una cuota de otro estudio, o cuotas en otra disposición, no.
    otro, _, _, q_otro = _con_cuota_de_entrevista(cur, esc, objetivo=0)
    c4, ll4 = _entrevistar(esc, e, a, SEXO="2")
    for codigo, ids in ((6, [q_otro["id"]]), (6, []), (6, ["x"]), (4, [q1["id"]])):
        with pytest.raises(psycopg.errors.RaiseException, match="cuotas"), cur.connection.transaction():
            db.evento(cur, "disposicion_encuesta", caso_id=c4["id"], llamada_id=ll4, participante_id=a.participante_id,
                      datos={"codigo": codigo, "origen": "sistema", "cuotas": ids})


def test_r100_7_mujeres_18_29_de_50_a_60_reabre_los_12(cur, esc):
    """Ejemplo de la especificación, en chico: cuota «Mujeres 18–29» de 2 a 3, con 2 logradas y 3 Fuera de Cuota por
    esa cuota. Los 3 vuelven al pool, pendientes y disponibles ya, sin perder intentos ni historial. Cuando se logra la
    3, los siguientes que caen vuelven a terminar como Fuera de Cuota."""
    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=2)
    for _ in range(2):
        _completa(cur, esc, e, a)
    fuera = [_fuera_de_cuota(cur, esc, e, a) for _ in range(3)]
    assert all(_la_6(cur, c)["cuotas"] == [q["id"]] for c in fuera)
    antes = {c["id"]: esc.caso_estado(c["id"]) for c in fuera}
    historia = {c["id"]: db.todos(cur, "SELECT id FROM invoke.evento WHERE caso_id = %s ORDER BY id", (c["id"],)) for c in fuera}
    desde = _ahora(cur)
    rid = _subir(cur, q, adm, objetivo=3)
    r = _correr(cur, rid)
    reab = _reabiertos(cur, e)
    assert set(reab) == {c["id"] for c in fuera}
    for c in fuera:
        ce, d = esc.caso_estado(c["id"]), reab[c["id"]]
        assert (d["recalculo"], d["motivo"], d["estado"], d["cuotas"]) == (rid, "fuera_de_cuota", "pendiente", [q["id"]])
        assert d["antes"] == {"estado": "cerrado", "disponible_desde": d["antes"]["disponible_desde"],
                              "motivo_cierre": "disposicion_final", "agenda_desde": None, "agenda_hasta": None,
                              "agenda_participante": None, "agenda_clase": None}
        assert ce["estado"] == "pendiente" and ce["motivo_cierre"] is None and ce["cerrado_en"] is None
        assert desde <= ce["disponible_desde"] <= _ahora(cur)                  # disponible ya
        assert (ce["intentos"], ce["intentos_por_disposicion"]) == (antes[c["id"]]["intentos"], antes[c["id"]]["intentos_por_disposicion"])
        evs = db.todos(cur, "SELECT id FROM invoke.evento WHERE caso_id = %s ORDER BY id", (c["id"],))
        assert evs[:len(historia[c["id"]])] == historia[c["id"]]
        assert _en_pool(cur, e, c)
    fin = db.uno(cur, """SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_terminado'
                         AND datos ->> 'recalculo' = %s""", (e["id"], str(rid)))["datos"]
    assert fin["totales"]["reabierto"] == {"tope": 0, "fuera_de_cuota": 3} and r["cambios"] == 3
    # Se logra la 3: el siguiente que cae vuelve a terminar Fuera de Cuota, con la cuota en el evento.
    _completa(cur, esc, e, a, caso=fuera[0])
    otra_vez = _fuera_de_cuota(cur, esc, e, a, caso=fuera[1])
    assert _la_6(cur, otra_vez)["cuotas"] == [q["id"]]
    # Y un recálculo con la cuota llena no lo vuelve a abrir.
    _recalcular(cur, e, adm)
    assert esc.caso_estado(fuera[1]["id"])["estado"] == "cerrado"


@pytest.mark.parametrize("cambio", ["objetivo", "porcentaje", "objetivo_completas", "desactivar", "condicion", "borrar"])
def test_r100_7_desactivar_cambiar_condicion_subir_porcentaje_y_objetivo_completas_reabren(cur, esc, cambio):
    """Criterio: cuando una cuota de entrevista deja de estar llena (sube el objetivo o el porcentaje, sube
    `objetivo_completas`, se desactiva, cambia su condición; también si se borra), sus Fuera de Cuota se reabren."""
    from invoke.servicios import cuotas

    e = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="preview", objetivo_completas=10)
    adm, a = _admin(esc), esc.usuario()
    esc.sesion(a, e)
    por_porcentaje = cambio in ("porcentaje", "objetivo_completas")
    datos = {"porcentaje": 10} if por_porcentaje else {"objetivo": 1}
    q = cuotas.crear(cur, e["id"], {"nombre": "Mujeres 18–29", "condicion": MUJERES, **datos}, adm.uid)
    _completa(cur, esc, e, a)
    c = _fuera_de_cuota(cur, esc, e, a)
    if cambio == "objetivo_completas":
        rid = estudios.actualizar(cur, e["id"], {"objetivo_completas": 20}, adm.uid)["recalculo_iniciado"]
    elif cambio == "borrar":
        rid = cuotas.borrar(cur, q["id"], adm.uid)["recalculo_iniciado"]
    else:
        nuevo = {"objetivo": {"objetivo": 2}, "porcentaje": {"porcentaje": 20}, "desactivar": {"activa": False},
                 "condicion": {"condicion": {"op": "in", "args": [{"var": "SEXO"}, "1"]}}}[cambio]
        rid = _subir(cur, q, adm, **nuevo)
    _correr(cur, rid)
    assert esc.caso_estado(c["id"])["estado"] == "pendiente"
    assert _reabiertos(cur, e)[c["id"]]["motivo"] == "fuera_de_cuota"


def test_r100_7_reclasificacion_que_baja_las_logradas_reabre(cur, esc):
    """Criterio: bajan sus logradas. Una Completa corregida (C60) deja la cuota sin llenar: la base pide el recálculo
    (motivo «logradas», a nombre de quien corrigió) y el Fuera de Cuota se reabre. Sin Fuera de Cuota no pide nada."""
    from invoke.servicios import reclasificar

    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=1)
    _, ll = _completa(cur, esc, e, a)
    sup = esc.usuario("Sup", ("supervisor",))
    sin_fuera, _, b, _ = _con_cuota_de_entrevista(cur, esc, objetivo=1)
    _, ll_sin = _completa(cur, esc, sin_fuera, b)
    reclasificar.corregir(cur, sup, ll_sin, 4, "en realidad rechazó")
    assert _iniciados(cur, sin_fuera) == []
    c = _fuera_de_cuota(cur, esc, e, a)
    reclasificar.corregir(cur, sup, ll, 4, "en realidad rechazó")
    (ini,) = _iniciados(cur, e)[-1:]
    assert ini["datos"]["motivo"] == "logradas" and ini["autor"] == sup.uid and ini["datos"]["cambios"] == {}
    _correr(cur, ini["datos"]["recalculo"])
    assert esc.caso_estado(c["id"])["estado"] == "pendiente"


def test_r100_7_estado_extendido_sobre_completa_dispara(cur, esc):
    from invoke.servicios import supervision

    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=1, version_diccionario=1)
    completa, _ = _completa(cur, esc, e, a)
    c = _fuera_de_cuota(cur, esc, e, a)
    sup = esc.usuario("Sup", ("supervisor",))
    supervision.aplicar_estado_extendido(cur, sup, completa["id"], 14, "va a presencial")
    ini = _iniciados(cur, e)[-1]
    assert ini["datos"]["motivo"] == "logradas" and ini["autor"] == sup.uid
    _correr(cur, ini["datos"]["recalculo"])
    assert esc.caso_estado(c["id"])["estado"] == "pendiente"


def test_r100_7_se_reabre_solo_si_ninguna_de_sus_cuotas_sigue_llena(cur, esc):
    from invoke.servicios import cuotas

    e, adm, a, q1 = _con_cuota_de_entrevista(cur, esc, objetivo=0)
    q2 = cuotas.crear(cur, e["id"], {"nombre": "Todas las mujeres", "objetivo": 0, "condicion": MUJERES}, adm.uid)
    c = _fuera_de_cuota(cur, esc, e, a)
    assert _la_6(cur, c)["cuotas"] == sorted([q1["id"], q2["id"]])
    _correr(cur, _subir(cur, q1, adm, objetivo=5))
    assert esc.caso_estado(c["id"])["estado"] == "cerrado" and _recalculados(cur, e, c) == []
    _correr(cur, _subir(cur, q2, adm, objetivo=5))
    assert esc.caso_estado(c["id"])["estado"] == "pendiente"
    assert _reabiertos(cur, e)[c["id"]]["cuotas"] == sorted([q1["id"], q2["id"]])


def test_r100_7_caso_anterior_a_c100_se_deduce_por_sus_respuestas(cur, esc):
    """Criterio: para los casos anteriores a C100 (la 6 sin cuotas) se deduce: las cuotas de entrevista en que caen sus
    respuestas. Una condición negada no lo retiene por una pregunta sin responder (como en la entrevista)."""
    from invoke.servicios import cuotas
    from tests.test_c24_c33 import _d

    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=0)
    neg = cuotas.crear(cur, e["id"], {"nombre": "Nota distinta de 5", "objetivo": 0,
                                      "condicion": {"op": "!=", "args": [{"var": "NOTA"}, 5]}}, adm.uid)
    c, ll = _entrevistar(esc, e, a, SEXO="2")
    estacion.finalizar(cur, a, {**_d(c, ll), "disposicion_encuesta": 6, "origen": "sistema"})   # como antes de C100
    _colgar(cur, a, c, ll)
    assert "cuotas" not in _la_6(cur, c)
    _recalcular(cur, e, adm)
    assert esc.caso_estado(c["id"])["estado"] == "cerrado"               # cae en «Mujeres», que sigue llena
    _correr(cur, _subir(cur, q, adm, objetivo=5))
    assert esc.caso_estado(c["id"])["estado"] == "pendiente"             # la negada no lo retiene: NOTA sin responder
    # Las cuotas que lo sacaron, deducidas: las de entrevista en que caía.
    assert _reabiertos(cur, e)[c["id"]]["cuotas"] == [q["id"]]
    assert neg["id"] not in _reabiertos(cur, e)[c["id"]]["cuotas"]


def test_r100_7_con_suplente_no_se_reabre(cur, esc):
    """Criterio: un caso Fuera de Cuota que ya activó un suplente no se reabre; el aviso y el fin lo cuentan aparte."""
    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=0, sustitutos_habilitados=True)
    cur.execute("INSERT INTO invoke.estudio_condicion_suplente VALUES (%s, 'encuesta', 6, true)", (e["id"],))
    t, s = _titular_y_suplente(cur, esc, e)
    _fuera_de_cuota(cur, esc, e, a, caso=t)
    assert [x["caso_id"] for x in _suplentes(cur, e)] == [t["id"]]
    consec = db.uno(cur, "SELECT invoke.consecuencias_recalculo(%s, invoke.config_propuesta(%s, %s)) AS c",
                    (e["id"], e["id"], db.Jsonb({"cuota": {"id": q["id"], "datos": {"objetivo": 5}}})))["c"]
    assert consec["no_reabre_suplente"] == 1 and consec["reabierto"]["fuera_de_cuota"] == 0
    rid = _subir(cur, q, adm, objetivo=5)
    _correr(cur, rid)
    assert esc.caso_estado(t["id"])["estado"] == "cerrado" and _recalculados(cur, e, t) == []
    fin = db.uno(cur, """SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_terminado'
                         ORDER BY id DESC LIMIT 1""", (e["id"],))["datos"]
    assert fin["recalculo"] == rid and fin["totales"]["no_reabre_suplente"] == 1


def test_r100_7_topes_al_reabrir(cur, esc):
    """Criterio: al reabrirse se le aplican los topes como a cualquier caso (R100.3). Con tantos intentos como el tope
    por caso no se reabre, no se toca y no se descarta nada; el próximo recálculo lo vuelve a mirar (sube el tope:
    vuelve)."""
    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=0, tope_intentos_caso=2)
    _regla(cur, e, 6, ventana="cualquiera", espera_min=0)
    c = esc.caso(e)
    _intento(cur, e, c, a, dt.datetime.now(MVD) - dt.timedelta(hours=2), 6)
    _fuera_de_cuota(cur, esc, e, a, caso=c)
    assert esc.caso_estado(c["id"])["intentos"] == 2
    _correr(cur, _subir(cur, q, adm, objetivo=5))
    assert esc.caso_estado(c["id"])["estado"] == "cerrado" and _recalculados(cur, e, c) == []
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'respuesta_descartada'",
                  (c["id"],))["n"] == 0
    _correr(cur, estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 3}, adm.uid)["recalculo_iniciado"])
    assert esc.caso_estado(c["id"])["estado"] == "pendiente"
    # Y el de franjas: sin franja con intentos en los próximos 15 días, tampoco.
    e2, adm2, b, q2 = _con_cuota_de_entrevista(cur, esc, objetivo=0, tope_intentos_franja=1)
    c2 = _fuera_de_cuota(cur, esc, e2, b)
    _correr(cur, _subir(cur, q2, adm2, objetivo=5))
    assert esc.caso_estado(c2["id"])["estado"] == "cerrado" and _recalculados(cur, e2, c2) == []


def test_r100_7_la_entrevista_empieza_de_cero(monkeypatch, cur, esc):
    """Criterio: la próxima entrevista arranca desde la primera pregunta, sin respuestas precargadas. Las respuestas
    anteriores quedan en el historial del caso; no cuentan para cuotas, flujos ni exportación de vigentes."""
    from invoke.dominio import auditoria as dom
    from invoke.dominio.cuestionario import Motor
    from invoke.servicios import auditoria, exportacion
    from tests.datos import CUESTIONARIO_MINIMO
    from tests.test_c54_c59 import _pedir

    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=0)
    from tests.test_c24_c33 import _d
    c, ll = _entrevistar(esc, e, a, SEXO="2", NOTA=4)
    estacion.terminar_encuesta(cur, a, _d(c, ll, fuera_de_cuota=True))
    _colgar(cur, a, c, ll)
    rid = _subir(cur, q, adm, objetivo=5)
    _correr(cur, rid)
    assert esc.caso_estado(c["id"])["estado"] == "pendiente"
    # Vigentes nulas, cada una con su respuesta_descartada (regla reapertura), a nombre de quien cambió la cuota.
    assert estacion.respuestas_vigentes(cur, c["id"]) == {"SEXO": None, "NOTA": None}
    desc = db.todos(cur, "SELECT autor, datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'respuesta_descartada' ORDER BY id",
                    (c["id"],))
    assert [d["datos"] for d in desc] == [
        {"variable": "NOTA", "valor_anterior": 4, "regla": "reapertura", "origen": "recalculo", "recalculo": rid},
        {"variable": "SEXO", "valor_anterior": "2", "regla": "reapertura", "origen": "recalculo", "recalculo": rid}]
    assert {d["autor"] for d in desc} == {adm.uid}
    # No cuenta para cuotas.
    assert db.todos(cur, "SELECT * FROM invoke.evaluar_cuotas(%s, '{}')", (c["id"],)) == []
    # El puesto: GET respuestas sin nada que precargar; el motor arranca en la primera pantalla.
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    db.evento(cur, "caso_asignado", caso_id=c["id"], participante_id=a.participante_id)
    st, r = _pedir(a.uid, "GET", f"/api/estacion/casos/{c['id']}/respuestas")
    assert st == 200 and all(v is None for v in r.values())
    assert Motor(CUESTIONARIO_MINIMO, {}, 7).primera(r).pantalla == "S1"
    # Exportación de vigentes: celdas vacías; intervenciones conserva al encuestador anterior.
    _, filas, _ = exportacion.datos(cur, e["id"], solo_completas=False)
    (fila,) = [f for f in filas if f["caso_id"] == c["id"]]
    assert fila.get("SEXO") in (None, "") and fila.get("NOTA") in (None, "")
    inter = exportacion.intervenciones_de(cur, e["id"], [c["id"]])
    assert [(x["participante_id"], x["preguntas_respondidas"]) for x in inter] == [(a.participante_id, 2)]
    # La auditoría lo dice.
    ctx = auditoria.contexto(cur, e["id"])
    textos = [dom.describir(x, ctx) for x in auditoria.eventos(
        cur, "SELECT * FROM invoke.evento WHERE caso_id = %s AND tipo IN ('disposicion_encuesta', 'caso_recalculado', "
             "'respuesta_descartada')", (c["id"],))]
    assert "Disposición de encuesta: 6 Fuera de Cuota (cuotas llenas: Mujeres 18–29)" in textos
    assert any(t.endswith(": reabierto (su cuota ya no está llena: Mujeres 18–29)") for t in textos), textos
    assert "Respuesta descartada: SEXO (el caso volvió por cuota y la entrevista empieza de cero)" in textos


def test_r100_7_bajar_el_objetivo_no_cierra_a_nadie(cur, esc):
    """Criterio: bajar el objetivo de una cuota de entrevista no cierra a nadie por adelantado: se sigue controlando
    durante la entrevista, como hoy."""
    from tests.test_c24_c33 import _d

    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=5)
    c, ll = _entrevistar(esc, e, a, SEXO="2")                # la mujer que agendó, a medio responder
    manana = dt.datetime.now(MVD) + dt.timedelta(days=1)
    estacion.agendar(cur, a, _d(c, ll, agenda={"desde": manana.isoformat(),
                                                "hasta": (manana + dt.timedelta(hours=2)).isoformat(), "clase": "soft"}))
    _colgar(cur, a, c, ll)
    antes = esc.caso_estado(c["id"])
    assert antes["estado"] == "agendado"
    _correr(cur, _subir(cur, q, adm, objetivo=0))
    assert esc.caso_estado(c["id"])["estado"] == antes["estado"] != "cerrado"
    assert _recalculados(cur, e) == []
    # En la entrevista sí: la cuota está llena y el caso cae en ella.
    from invoke.servicios import cuotas

    assert [x["cuota_id"] for x in cuotas.evaluar(cur, c["id"], {})] == [q["id"]]


def test_r100_7_simulacion_no_escribe(cur, esc):
    """R100.2 con R100.7: el aviso de una cuota cuenta los Fuera de Cuota que se reabrirían, con la cuota propuesta,
    sin escribir nada (ni eventos ni respuestas)."""
    from invoke.servicios import cuotas

    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=0)
    for _ in range(2):
        _fuera_de_cuota(cur, esc, e, a)

    def cuenta():
        return db.uno(cur, """SELECT (SELECT count(*) FROM invoke.evento WHERE estudio_id = %s) AS ev,
                                     (SELECT count(*) FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id
                                      WHERE c.estudio_id = %s) AS resp,
                                     (SELECT count(*) FROM invoke.recalculo WHERE estudio_id = %s) AS rec""",
                      (e["id"], e["id"], e["id"]))

    n0 = cuenta()
    a1 = cuotas.consecuencias(cur, e["id"], q["id"], {"objetivo": 5})
    assert a1["dispara"] and a1["totales"]["reabierto"] == {"tope": 0, "fuera_de_cuota": 2}
    assert "2 casos se reabren (2 por Fuera de Cuota)" in a1["texto"]
    a2 = cuotas.consecuencias(cur, e["id"], q["id"], {"objetivo": 0, "nombre": "otro"})
    assert not a2["dispara"]
    a3 = cuotas.consecuencias(cur, e["id"], q["id"], None, borrar=True)
    assert a3["totales"]["reabierto"]["fuera_de_cuota"] == 2
    assert cuenta() == n0
    assert all(esc.caso_estado(x["caso_id"])["estado"] == "cerrado"
               for x in db.todos(cur, "SELECT caso_id FROM invoke.caso_estado WHERE estudio_id = %s AND ultima_disp_enc = 6",
                                 (e["id"],)))


def test_r100_7_reconstruir_da_lo_mismo(cur, esc):
    """R100.4 con R100.7: reconstruir el caso reabierto da la misma fila aunque la cuota y los topes cambien después."""
    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=0)
    c = _fuera_de_cuota(cur, esc, e, a)
    _correr(cur, _subir(cur, q, adm, objetivo=5))
    vivo = _fila(cur, c["id"])
    assert vivo["estado"] == "pendiente"
    _correr(cur, _subir(cur, q, adm, objetivo=0))
    _correr(cur, estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 1}, adm.uid)["recalculo_iniciado"])
    vivo2 = _fila(cur, c["id"])
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (c["id"],))
    assert _fila(cur, c["id"]) == vivo2
    cerrados = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_cerrado'", (c["id"],))["n"]
    with _como_superusuario(cur):
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (c["id"],))
    assert _fila(cur, c["id"]) == vivo2
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_cerrado'", (c["id"],))["n"] == cerrados


@pytest.mark.parametrize("cuota", ["sin_cuotas", "llena_ajena"])
def test_r100_7_la_6_del_flujo_del_cuestionario_no_se_reabre(cur, esc, cuota):
    """Criterio de R100.7: se reabren los cerrados con la 6 «por esa cuota». La 6 con que termina una regla de flujo
    del cuestionario (origen encuestador, sin cuotas) no es atribuible a ninguna: ni un recálculo por un tope en un
    estudio sin cuotas, ni uno a pedido con una cuota llena en la que no cae, la reabren ni le borran respuestas."""
    from tests.test_c24_c33 import _d

    if cuota == "sin_cuotas":
        e = _estudio(esc, franjas=TODO_EL_DIA, modo_discado="preview")
        adm, a = _admin(esc), esc.usuario()
        esc.sesion(a, e)
    else:
        e, adm, a, _ = _con_cuota_de_entrevista(cur, esc, objetivo=0)            # «Mujeres» llena
    c, ll = _entrevistar(esc, e, a, SEXO="1", NOTA=3)
    estacion.finalizar(cur, a, {**_d(c, ll), "disposicion_encuesta": 6, "origen": "encuestador"})
    _colgar(cur, a, c, ll)
    respuestas = estacion.respuestas_vigentes(cur, c["id"])
    if cuota == "sin_cuotas":
        _correr(cur, estudios.actualizar(cur, e["id"], {"tope_intentos_caso": 9}, adm.uid)["recalculo_iniciado"])
    else:
        _recalcular(cur, e, adm)
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["ultima_disp_enc"]) == ("cerrado", 6) and _recalculados(cur, e, c) == []
    assert estacion.respuestas_vigentes(cur, c["id"]) == respuestas == {"SEXO": "1", "NOTA": 3}


def test_r100_7_corregir_una_completa_a_6_no_la_reabre(cur, esc):
    """La corrección manual a 6 (C60) es una decisión del supervisor, no de una cuota: el recálculo «logradas» que deja
    la corrección (hay otro Fuera de Cuota) reabre al Fuera de Cuota automático, pero no a la completa corregida, que
    conserva sus respuestas. Corregir la única completa de un estudio sin otro Fuera de Cuota no pide recálculo."""
    from invoke.servicios import reclasificar

    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=1)
    c, ll = _completa(cur, esc, e, a)
    sup = esc.usuario("Sup", ("supervisor",))
    solo, _, b, _ = _con_cuota_de_entrevista(cur, esc, objetivo=1)
    _, ll_solo = _completa(cur, esc, solo, b)
    reclasificar.corregir(cur, sup, ll_solo, 6, "la cuota ya estaba")
    assert _iniciados(cur, solo) == []
    fuera = _fuera_de_cuota(cur, esc, e, a)
    reclasificar.corregir(cur, sup, ll, 6, "la cuota ya estaba")
    (ini,) = _iniciados(cur, e)
    assert ini["datos"]["motivo"] == "logradas"
    _correr(cur, ini["datos"]["recalculo"])
    assert esc.caso_estado(fuera["id"])["estado"] == "pendiente"
    ce = esc.caso_estado(c["id"])
    assert (ce["estado"], ce["ultima_disp_enc"]) == ("cerrado", 6) and _recalculados(cur, e, c) == []
    assert estacion.respuestas_vigentes(cur, c["id"]) == {"SEXO": "2", "NOTA": 7}


def test_r100_7_corregir_varias_completas_deja_un_solo_recalculo(cur, esc):
    """DI-237: un solo `recalculo_iniciado` por guardado, también en la corrección en lote de C60: tres completas
    corregidas con `corregir_varios` dejan un recálculo «logradas» y ninguno abandonado."""
    from invoke.servicios import reclasificar

    e, adm, a, q = _con_cuota_de_entrevista(cur, esc, objetivo=2)
    lls = [_completa(cur, esc, e, a)[1] for _ in range(3)]
    fuera = _fuera_de_cuota(cur, esc, e, a)
    sup = esc.usuario("Sup", ("supervisor",))
    r = reclasificar.corregir_varios(cur, sup, lls, 4, "en realidad rechazaron")
    assert len(r["corregidos"]) == 3 and r["rechazados"] == []
    (ini,) = _iniciados(cur, e)
    assert ini["datos"]["motivo"] == "logradas"
    assert db.todos(cur, "SELECT id FROM invoke.evento WHERE estudio_id = %s AND tipo = 'recalculo_terminado'", (e["id"],)) == []
    _correr(cur, ini["datos"]["recalculo"])
    assert esc.caso_estado(fuera["id"])["estado"] == "pendiente"


# ═════════════════════════════ La migración 0048: forma y despliegue ═════════════════════════════

def _migracion(nombre):
    import pathlib

    return next((pathlib.Path(__file__).resolve().parent.parent / "db" / "migrations").glob(f"{nombre}_*.sql"))


def test_despliegue_0048_forma():
    """Candados primero (evento esperando sin tener nada; estudio, franja, regla_reintento y cuota con NOWAIT), los
    GRANT exactos (ninguno a PUBLIC), y el CHECK al final NOT VALID con la lista de la 0047 más los tres tipos del
    recálculo, sin VALIDATE."""
    import re

    from tests.test_c91_c99 import _sentencias
    from tests.test_c102_c103 import _tipos_en

    m48 = _migracion("0048")
    sentencias, bloques = _sentencias(m48)
    assert sentencias[:2] == ["SET LOCAL lock_timeout = '5s'", "DO_CANDADOS"] and "LOCK TABLE" not in "".join(bloques[1:])
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks == [("invoke.evento", "ACCESS EXCLUSIVE", ""), ("invoke.estudio", "ACCESS EXCLUSIVE", " NOWAIT"),
                     ("invoke.franja", "ACCESS EXCLUSIVE", " NOWAIT"),
                     ("invoke.regla_reintento", "SHARE ROW EXCLUSIVE", " NOWAIT"),
                     ("invoke.cuota", "SHARE ROW EXCLUSIVE", " NOWAIT")]
    assert "EXCEPTION WHEN lock_not_available" in bloques[0]
    assert sentencias[-2] == "ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check"
    assert sentencias[-1].startswith("ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check")
    assert sentencias[-1].endswith("NOT VALID")
    texto = "\n".join(sentencias)
    assert not re.search(r"\bVALIDATE\b|\bCONCURRENTLY\b|\bPUBLIC\b", texto)
    assert re.findall(r"GRANT [^\n]*", texto) == [
        "GRANT SELECT ON invoke.evento_franja_previa TO invoke_app, invoke_lectura",
        "GRANT EXECUTE ON FUNCTION invoke.franja_del_evento(bigint, jsonb) TO invoke_app, invoke_lectura",
        "GRANT EXECUTE ON FUNCTION invoke.config_recalculo(bigint) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.franja_en(jsonb, timestamptz) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.proximo_intento_cfg(jsonb, timestamptz, text, text, jsonb) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.recuento_por_franja(bigint, jsonb, bigint) TO invoke_app",
        "GRANT SELECT ON invoke.recalculo TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.diferencias_config(jsonb, jsonb) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.recalculo_objetivos(bigint, jsonb, timestamptz, bigint[], jsonb) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.consecuencias_recalculo(bigint, jsonb) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.pedir_recalculo(bigint, text, text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.recalcular_tanda(bigint, integer) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.armar_config(jsonb, jsonb, jsonb, jsonb) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.confirmar_recalculos() TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.config_propuesta(bigint, jsonb) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.aviso_recalculo(bigint, jsonb) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.tomar_recalculo() TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.fallar_recalculo(bigint, text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.reintentar_recalculo(bigint, text) TO invoke_app",
        "GRANT SELECT ON invoke.discado_rechazado TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.registrar_discado_rechazado(text, bigint, bigint, bigint, text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.caso_no_discable(bigint, bigint) TO invoke_app"]
    # Los GRANT van todos juntos (sección F), antes del CHECK.
    assert texto.index("GRANT ") > texto.index("CREATE FUNCTION invoke.tg_evento_logradas_recalculo")
    assert _tipos_en(m48.read_text()) == _tipos_en(_migracion("0047").read_text()) | {
        "recalculo_iniciado", "caso_recalculado", "recalculo_terminado"}


@pytest.mark.usefixtures("dsn_base")
def test_despliegue_0048_el_check_queda_not_valid_y_validarlo_pasa(cur, esc):
    from tests.test_c91_c99 import _tipos_del_check

    tipos, validada = _tipos_del_check(cur)
    assert {"recalculo_iniciado", "caso_recalculado", "recalculo_terminado"} <= tipos and validada is False
    e = esc.estudio()
    with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
        db.evento(cur, "recalculo_inventado", estudio_id=e["id"], autor="sistema")
    with _como_superusuario(cur):
        with cur.connection.transaction():
            cur.execute("ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check")
            assert _tipos_del_check(cur)[1] is True
            raise psycopg.Rollback()
    assert _tipos_del_check(cur)[1] is False


def test_despliegue_0048_no_le_aborta_una_escritura_a_la_sala():
    """Como en la 0043 y la 0044 (test_c91_c99): con otra transacción que tiene el estudio, la 0048 espera sus
    candados sin tener ninguno que la sala necesite; la sala inserta un evento de un caso un momento antes de que se
    suelte y entra (antes o después de la migración), nunca la aborta el detector de deadlocks. Si la migración no
    consigue sus candados en 5 s falla limpia (lock_not_available) y se vuelve a correr."""
    import threading
    import time

    from migrar import migraciones

    from tests.conftest import Escenario

    admin = os.environ.get("INVOKE_TEST_DSN")
    if not admin:
        pytest.skip("INVOKE_TEST_DSN no definido")
    nombre = f"invoke_c100_lock_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre
    try:
        todas = migraciones()
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in todas:
                if r.name[:4] < "0048":
                    c.execute(r.read_text(encoding="utf-8"))
        from psycopg.rows import dict_row
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as k:
                esc0 = Escenario(k)
                e, u = esc0.estudio(), esc0.usuario()
                caso = esc0.caso(e)
                db.evento(k, "sesion_iniciada", estudio_id=e["id"], participante_id=u.participante_id,
                          datos={"sesion_id": str(uuid.uuid4())})
            c.commit()
        sql = next(r for r in todas if r.name.startswith("0048")).read_text(encoding="utf-8")
        res = {}

        def migrar():
            try:
                with psycopg.connect(dsn, autocommit=True) as c:
                    c.execute(sql)
                res["migracion"] = "ok"
            except psycopg.errors.LockNotAvailable:
                res["migracion"] = "lock_timeout"

        def sala():
            try:
                with psycopg.connect(dsn) as c:
                    c.execute("INSERT INTO invoke.evento (tipo, caso_id, estudio_id, autor, datos) "
                              "VALUES ('caso_nota', %s, %s, 'sup', '{\"texto\": \"x\"}')", (caso["id"], e["id"]))
                res["sala"] = "ok"
            except psycopg.Error as ex:
                res["sala"] = f"{type(ex).__name__}: {ex}"

        with psycopg.connect(dsn) as bloqueo:
            bloqueo.execute(f"UPDATE invoke.estudio SET nombre = nombre WHERE id = {e['id']}")
            hilos = [threading.Thread(target=migrar)]
            hilos[0].start()
            time.sleep(1.0)                       # la migración ya espera el estudio
            hilos.append(threading.Thread(target=sala))
            hilos[1].start()
            time.sleep(0.3)                       # la sala ya espera (o ya entró)
            bloqueo.commit()
            for h in hilos:
                h.join(30)
        assert res.get("sala") == "ok", res
        if res.get("migracion") == "lock_timeout":
            with psycopg.connect(dsn, autocommit=True) as c:
                c.execute(sql)
        else:
            assert res.get("migracion") == "ok", res
        with psycopg.connect(dsn) as c:
            assert c.execute("SELECT count(*) FROM invoke.evento WHERE tipo = 'caso_nota'").fetchone()[0] == 1
            assert c.execute("SELECT to_regproc('invoke.cuotas_que_retienen') IS NOT NULL").fetchone()[0]
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')
