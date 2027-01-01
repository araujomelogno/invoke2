"""C90: tope global de llamadas simultáneas (specs/INVOKE 2 — C90 tope global de llamadas simultáneas.md).

Un test por criterio de aceptación, con el nombre que prescribe la spec. La regla vive en la base
(migración 0042): `invoke.tg_evento_validar_discado` rechaza con SQLSTATE 53400 la originación que pasaría
el tope, el pacer descuenta antes de pedir y el puesto conserva el caso. Los rechazos no son hechos: se
cuentan en `invoke.rechazo_por_tope`, nunca en `invoke.evento`.

Los tests corren en una base compartida por la sesión: el tope se fija relativo a lo que ya está en curso
(`_base`), así el conteo global no depende de lo que hayan dejado otros.
"""
import json
import re
import uuid

import psycopg
import pytest

from invoke import api, db
from invoke.dominio import pacer as pc
from invoke.enrutador import SIN_CANALES, Peticion
from invoke.servicios import estacion, observabilidad

TOPE = "max_llamadas_simultaneas"
UMBRAL = "umbral_huerfanas_min"


@pytest.fixture
def auth_dev(monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")


def _pedir(metodo, ruta, uid, cuerpo=None):
    r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo)


def _admin(esc):
    return esc.usuario("Adm", roles=("administrador",))


def _fijar(cur, uid, clave, valor):
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (uid,))
    return db.uno(cur, "SELECT * FROM invoke.fijar_parametro_global(%s, %s)", (clave, valor))


def _base(cur) -> int:
    return db.uno(cur, "SELECT invoke.llamadas_en_curso() AS n")["n"]


def _tope(cur, esc, n_libres):
    """El tope en «lo que ya está en curso + n_libres»."""
    _fijar(cur, _admin(esc).uid, TOPE, _base(cur) + n_libres)


def _abiertas(cur, esc, e, k, hace_min=None, participante_id=None) -> list[str]:
    """k llamadas del pacer, originadas y sin terminar (con `hace_min`, originadas hace esos minutos)."""
    llamadas = []
    for _ in range(k):
        c = esc.caso(e)
        ll = str(uuid.uuid4())
        cur.execute("""INSERT INTO invoke.evento (tipo, estudio_id, caso_id, llamada_id, participante_id, datos, ocurrido_en)
                       VALUES ('llamada_originada', %s, %s, %s, %s, %s,
                               clock_timestamp() - make_interval(mins => %s))""",
                    (e["id"], c["id"], ll, participante_id, db.Jsonb({"numero": c["numero"], "modo": "power", "tipo": "encuesta"}),
                     hace_min or 0))
        llamadas.append(ll)
    return llamadas


def _finalizar(cur, llamada_id):
    caso = db.uno(cur, "SELECT caso_id FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'", (llamada_id,))
    db.evento(cur, "llamada_finalizada", caso_id=caso["caso_id"], llamada_id=llamada_id, datos={"causa": 16})


def _originar(cur, esc, e):
    """Una originación del pacer más, en un savepoint (para poder seguir después de un rechazo)."""
    with cur.connection.transaction():
        return _abiertas(cur, esc, e, 1)[0]


def _rechazos(cur, origen=None) -> int:
    return db.uno(cur, "SELECT count(*)::int AS n FROM invoke.rechazo_por_tope WHERE %s::text IS NULL OR origen = %s",
                  (origen, origen))["n"]


def _preview_con_caso(cur, esc, **params):
    """Un encuestador con un caso de preview asignado, listo para apretar Llamar."""
    e = esc.estudio(modo_discado="preview", **params)
    u = esc.usuario()
    esc.sesion(u, e)
    esc.caso(e)
    r = estacion.siguiente(cur, u)
    return e, u, r["caso"]


# ─────────────────────────── el parámetro ───────────────────────────

def test_r90_1_la_migracion_siembra_los_parametros(cur):
    # La spec dice 30 en R90.1, pero su Despliegue y su tabla de decisiones dicen «la migración siembra
    # 200, se baja a 30 después» (el pacer viejo no sabe manejar el rechazo): se siembra 200 (DI-210).
    filas = {r["clave"]: r["valor"] for r in db.todos(cur, "SELECT clave, valor FROM invoke.parametro_global")}
    # C108 (R108.5) suma los tres del aviso de caída del tronco (tests/test_c108.py).
    assert {k: v for k, v in filas.items() if not k.startswith("alerta_red_")} == {TOPE: 200, UMBRAL: 120}
    altas = db.todos(cur, "SELECT clave, antes, despues, autor FROM invoke.parametro_global_cambio WHERE antes IS NULL ORDER BY id")
    assert [(a["clave"], a["despues"], a["autor"]) for a in altas[:2]] == [(TOPE, 200, "migración 0042"), (UMBRAL, 120, "migración 0042")]


def test_r90_1_el_tope_no_puede_ser_cero_ni_negativo(cur, esc, auth_dev):
    adm = _admin(esc)
    for valor in (0, -3):
        with pytest.raises(psycopg.errors.CheckViolation) as e, cur.connection.transaction():
            _fijar(cur, adm.uid, TOPE, valor)
        assert e.value.diag.constraint_name == "parametro_global_valor_positivo"
    st, r = _pedir("PUT", f"/api/parametros-globales/{TOPE}", adm.uid, {"valor": 0})
    assert st == 422 and r["restriccion"] == "parametro_global_valor_positivo"
    st, _ = _pedir("PUT", f"/api/parametros-globales/{TOPE}", adm.uid, {"valor": "treinta"})
    assert st == 400
    assert db.uno(cur, "SELECT invoke.valor_parametro(%s) AS v", (TOPE,))["v"] == 200


def test_r90_1_invoke_app_no_escribe_parametros(cur, dsn_base):
    from verificar_accesos import verificar

    assert db.uno(cur, "SELECT current_user AS u")["u"] == "invoke_app"
    for sql in ("UPDATE invoke.parametro_global SET valor = 1",
                "INSERT INTO invoke.parametro_global (clave, valor, descripcion, modificado_por) VALUES ('x', 1, 'x', 'x')",
                "DELETE FROM invoke.parametro_global",
                "UPDATE invoke.parametro_global_cambio SET despues = 1",
                "INSERT INTO invoke.rechazo_por_tope (origen, camino, en_curso, tope) VALUES ('manual', 'llamar', 0, 0)"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
            cur.execute(sql)
    assert db.uno(cur, "SELECT invoke.valor_parametro(%s) AS v", (TOPE,))["v"] == 200
    assert verificar(dsn_base) == []


def test_r90_2_el_cambio_queda_auditado(cur, esc, auth_dev):
    adm = _admin(esc)
    st, r = _pedir("PUT", f"/api/parametros-globales/{TOPE}", adm.uid, {"valor": 30})
    assert st == 200 and r["valor"] == 30 and r["modificado_por"] == adm.uid
    ultimo = db.uno(cur, """SELECT *, clock_timestamp() - en < interval '1 minute' AS recien
                           FROM invoke.parametro_global_cambio ORDER BY id DESC LIMIT 1""")
    assert (ultimo["clave"], ultimo["antes"], ultimo["despues"], ultimo["autor"], ultimo["recien"]) == (TOPE, 200, 30, adm.uid, True)
    st, g = _pedir("GET", "/api/parametros-globales", adm.uid)
    assert st == 200
    tope = next(p for p in g["parametros"] if p["clave"] == TOPE)
    assert tope["valor"] == 30 and tope["modificado_por_nombre"] == adm.nombre
    assert g["historial"][0]["autor_nombre"] == adm.nombre and g["uso"]["tope"] == 30
    # Tiene efecto inmediato: el próximo insert ya lo ve, sin reiniciar nada.
    assert db.uno(cur, "SELECT invoke.valor_parametro(%s) AS v", (TOPE,))["v"] == 30


def test_r90_2_solo_el_administrador_ve_el_campo(cur, esc, auth_dev):
    import pathlib

    for rol in ("supervisor", "encuestador", "investigador"):
        u = esc.usuario(rol, roles=(rol,))
        assert _pedir("GET", "/api/parametros-globales", u.uid)[0] == 403
        assert _pedir("PUT", f"/api/parametros-globales/{TOPE}", u.uid, {"valor": 5})[0] == 403
    assert _pedir("GET", "/api/parametros-globales", _admin(esc).uid)[0] == 200
    assert db.uno(cur, "SELECT invoke.valor_parametro(%s) AS v", (TOPE,))["v"] == 200
    # En la pantalla el campo está en la sección Telefonía, que solo existe para el administrador.
    admin_js = (pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "admin.js").read_text()
    assert "...(ADMIN ? [{ id: 'usuarios', icono: '👥', texto: 'Usuarios' }, { id: 'telefonia'" in admin_js
    assert "id=\"tope-llamadas\"" in admin_js


def test_r90_2_bajar_el_tope_no_corta_llamadas(cur, esc):
    e = esc.estudio(modo_discado="power")
    base = _base(cur)
    _abiertas(cur, esc, e, 3)
    antes = db.uno(cur, """SELECT (SELECT count(*) FROM invoke.comando_telefonia WHERE tipo = 'colgar') AS colgar,
                                  (SELECT count(*) FROM invoke.evento WHERE tipo IN ('llamada_finalizada', 'llamada_descartada')) AS fin""")
    _fijar(cur, _admin(esc).uid, TOPE, max(1, base + 1))
    despues = db.uno(cur, """SELECT (SELECT count(*) FROM invoke.comando_telefonia WHERE tipo = 'colgar') AS colgar,
                                    (SELECT count(*) FROM invoke.evento WHERE tipo IN ('llamada_finalizada', 'llamada_descartada')) AS fin""")
    assert despues == antes
    assert _base(cur) == base + 3
    with pytest.raises(psycopg.errors.ConfigurationLimitExceeded):
        _originar(cur, esc, e)


# ─────────────────────────── el tope ───────────────────────────

def test_r90_3_en_el_tope_no_se_origina(cur, esc):
    e = esc.estudio(modo_discado="power")
    _tope(cur, esc, 3)
    _abiertas(cur, esc, e, 3)
    with pytest.raises(psycopg.errors.ConfigurationLimitExceeded) as x:
        _originar(cur, esc, e)
    assert x.value.sqlstate == "53400"


def test_r90_3_bajo_el_tope_se_origina(cur, esc):
    e = esc.estudio(modo_discado="power")
    _tope(cur, esc, 3)
    _abiertas(cur, esc, e, 2)
    ll = _originar(cur, esc, e)
    datos = db.uno(cur, "SELECT datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'", (ll,))["datos"]
    assert datos["tipo_numero"] == "celular" and datos["cadena"], "la lógica de la 0033 sigue: cadena y tipo"


def test_r90_3_conserva_las_reglas_de_c64(cur, esc):
    """C90 reescribe el disparador sobre la 0033: un número prohibido, uno de un tipo que el estudio no
    disca y uno que el pacer no disca siguen dando su propio motivo, no «sin canales»."""
    e = esc.estudio(modo_discado="power")
    adm = _admin(esc)
    from invoke.servicios import telefonia

    c = esc.caso(e)

    def originar(numero, participante_id=None):
        db.evento(cur, "llamada_originada", estudio_id=e["id"], caso_id=c["id"], llamada_id=str(uuid.uuid4()),
                  participante_id=participante_id, datos={"numero": numero, "modo": "power", "tipo": "encuesta"})

    telefonia.agregar_prohibido(cur, adm, {"numero": "099 999 990", "motivo": "prueba"})
    with pytest.raises(psycopg.errors.RaiseException, match="nunca se discan"), cur.connection.transaction():
        originar("099 999 990")
    telefonia.fijar_tipos_de_estudio(cur, adm, e["id"], ["fijo"])
    with pytest.raises(psycopg.errors.RaiseException, match="no disca números de tipo"), cur.connection.transaction():
        originar("099 123 456")
    with pytest.raises(psycopg.errors.RaiseException, match="no es de ningún tipo"), cur.connection.transaction():
        originar("12345678901234")


def test_r90_4_el_conteo_es_global(cur, esc):
    e1, e2 = esc.estudio(modo_discado="power"), esc.estudio(modo_discado="power")
    _tope(cur, esc, 4)
    _abiertas(cur, esc, e1, 2)
    _abiertas(cur, esc, e2, 2)
    for e in (e1, e2, esc.estudio(modo_discado="power")):
        with pytest.raises(psycopg.errors.ConfigurationLimitExceeded):
            _originar(cur, esc, e)


def test_r90_4_las_finalizadas_no_cuentan(cur, esc):
    e = esc.estudio(modo_discado="power")
    _tope(cur, esc, 2)
    una, _ = _abiertas(cur, esc, e, 2)
    with pytest.raises(psycopg.errors.ConfigurationLimitExceeded):
        _originar(cur, esc, e)
    _finalizar(cur, una)
    _originar(cur, esc, e)
    # Es la definición de siempre (R90.4), leída de evento: la de la vista, con la misma ventana.
    vista = db.uno(cur, """SELECT count(*)::int AS n FROM invoke.llamada
                          WHERE finalizada_en IS NULL AND originada_en > clock_timestamp() - interval '120 minutes'""")["n"]
    assert _base(cur) == vista


def test_r90_9_las_huerfanas_no_cuentan(cur, esc):
    e = esc.estudio(modo_discado="power")
    _tope(cur, esc, 1)
    base = _base(cur)
    _abiertas(cur, esc, e, 1, hace_min=180)
    assert _base(cur) == base
    _originar(cur, esc, e)


def test_r90_9_el_umbral_es_configurable(cur, esc, auth_dev):
    e = esc.estudio(modo_discado="power")
    adm = _admin(esc)
    abiertas_10 = """SELECT count(*)::int AS n FROM invoke.evento o
                     WHERE o.tipo = 'llamada_originada' AND o.ocurrido_en > clock_timestamp() - interval '10 minutes'
                       AND NOT EXISTS (SELECT 1 FROM invoke.evento f WHERE f.llamada_id = o.llamada_id
                                       AND f.tipo = 'llamada_finalizada')"""
    base, base_10 = _base(cur), db.uno(cur, abiertas_10)["n"]
    _abiertas(cur, esc, e, 1, hace_min=11)
    assert _base(cur) == base + 1, "con el umbral en 120 min, la de hace 11 min cuenta"
    _abiertas(cur, esc, e, 1, hace_min=9)
    assert _base(cur) == base + 2
    _fijar(cur, adm.uid, UMBRAL, 10)
    assert _base(cur) == base_10 + 1, "a los 10 min deja de contar la de hace 11; la de hace 9 sigue contando"
    # Más corto que 10 min arriesga descontar llamadas vivas: la base no lo acepta.
    st, r = _pedir("PUT", f"/api/parametros-globales/{UMBRAL}", adm.uid, {"valor": 5})
    assert st == 422 and r["restriccion"] == "parametro_global_umbral_minimo"


# ─────────────────────────── el rechazo ───────────────────────────

def test_r90_6_el_encuestador_conserva_el_caso(cur, esc, auth_dev):
    e, u, caso = _preview_con_caso(cur, esc)
    otro = esc.estudio(modo_discado="power")
    _tope(cur, esc, 1)
    _abiertas(cur, esc, otro, 1)
    antes = esc.caso_estado(caso["id"])
    estado_antes = esc.estado(u)
    st, r = _pedir("POST", "/api/estacion/llamar", u.uid, {"caso_id": caso["id"], "telefono_id": caso["telefonos"][0]["id"]})
    assert st == 409 and r["detalle"] == {"motivo": "sin_canales"}
    assert esc.caso_estado(caso["id"]) == antes
    assert (antes["asignado_a"], antes["estado"]) == (u.participante_id, "asignado")
    assert esc.estado(u)["estado"] == estado_antes["estado"] and not esc.estado(u).get("llamada_id")

    # Con el disparo automático (C25): la llamada sale dentro de «siguiente», después de asignar. El
    # rechazo no se lleva la asignación: el caso queda y la ficha ofrece reintentar.
    e2 = esc.estudio(modo_discado="preview", disparo_automatico=True)
    u2 = esc.usuario()
    esc.sesion(u2, e2)
    c2 = esc.caso(e2)
    st, r = _pedir("POST", "/api/estacion/siguiente", u2.uid)
    assert st == 200 and r["caso"]["id"] == c2["id"]
    assert r["caso"]["disparo"] == {"ok": False, "motivo": SIN_CANALES, "reintentar": True, "sin_canales": True}
    ce = esc.caso_estado(c2["id"])
    assert (ce["asignado_a"], ce["estado"]) == (u2.participante_id, "asignado")


def test_r90_6_el_rechazo_no_escribe_evento(cur, esc, auth_dev):
    e, u, caso = _preview_con_caso(cur, esc)
    _tope(cur, esc, 1)
    _abiertas(cur, esc, esc.estudio(modo_discado="power"), 1)
    eventos = db.uno(cur, "SELECT count(*) AS n, max(id) AS ultimo FROM invoke.evento")
    intentos = esc.caso_estado(caso["id"])["intentos"]
    rechazos = _rechazos(cur)
    st, _ = _pedir("POST", "/api/estacion/llamar", u.uid, {"caso_id": caso["id"], "telefono_id": caso["telefonos"][0]["id"]})
    assert st == 409
    assert db.uno(cur, "SELECT count(*) AS n, max(id) AS ultimo FROM invoke.evento") == eventos, "ni originada, ni disposición, nada"
    assert esc.caso_estado(caso["id"])["intentos"] == intentos
    assert not db.uno(cur, "SELECT 1 AS x FROM invoke.comando_telefonia WHERE participante_id = %s AND tipo = 'originar'",
                      (u.participante_id,))
    assert _rechazos(cur) == rechazos + 1
    fila = db.uno(cur, "SELECT * FROM invoke.rechazo_por_tope ORDER BY id DESC LIMIT 1")
    assert (fila["origen"], fila["camino"], fila["estudio_id"], fila["participante_id"]) == ("manual", "llamar", e["id"], u.participante_id)

    # Por «Reintentar» del disparo automático, también una sola fila y ningún evento.
    e2 = esc.estudio(modo_discado="preview", disparo_automatico=True)
    u2 = esc.usuario()
    esc.sesion(u2, e2)
    c2 = esc.caso(e2)
    assert _pedir("POST", "/api/estacion/siguiente", u2.uid)[0] == 200
    assert _rechazos(cur) == rechazos + 2
    eventos = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento")
    st, r = _pedir("POST", f"/api/estacion/casos/{c2['id']}/disparar", u2.uid, {})
    assert st == 409 and r["detalle"]["motivo"] == "sin_canales"
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento") == eventos
    assert _rechazos(cur) == rechazos + 3
    assert db.uno(cur, "SELECT camino FROM invoke.rechazo_por_tope ORDER BY id DESC LIMIT 1")["camino"] == "disparo"


def test_r90_6_el_mensaje_habla_de_canales(cur, esc, auth_dev):
    e, u, caso = _preview_con_caso(cur, esc)
    _tope(cur, esc, 1)
    _abiertas(cur, esc, esc.estudio(modo_discado="power"), 1)
    tel = caso["telefonos"][0]
    st, r = _pedir("POST", "/api/estacion/llamar", u.uid, {"caso_id": caso["id"], "telefono_id": tel["id"]})
    assert st == 409
    texto = r["error"]
    assert "canales libres" in texto and "intent" in texto
    assert "error" not in texto.lower()
    normalizado = db.uno(cur, "SELECT numero_normalizado FROM invoke.telefono WHERE id = %s", (tel["id"],))["numero_normalizado"]
    assert tel["numero"] not in texto and normalizado not in texto
    assert r["detalle"]["motivo"] == "sin_canales"
    # La llamada administrativa (estudio manual) dice lo mismo.
    m = esc.estudio(modo_discado="manual")
    u3 = esc.usuario()
    esc.sesion(u3, m)
    st, r = _pedir("POST", "/api/estacion/llamar", u3.uid, {"administrativa": True, "numero": "099 555 444"})
    assert st == 409 and r["error"] == texto
    assert db.uno(cur, "SELECT camino FROM invoke.rechazo_por_tope ORDER BY id DESC LIMIT 1")["camino"] == "administrativa"


def test_r90_6_el_reintento_funciona(cur, esc, auth_dev):
    e, u, caso = _preview_con_caso(cur, esc)
    _tope(cur, esc, 1)
    otra, = _abiertas(cur, esc, esc.estudio(modo_discado="power"), 1)
    pedido = {"caso_id": caso["id"], "telefono_id": caso["telefonos"][0]["id"]}
    assert _pedir("POST", "/api/estacion/llamar", u.uid, pedido)[0] == 409
    _finalizar(cur, otra)
    st, r = _pedir("POST", "/api/estacion/llamar", u.uid, pedido)
    assert st == 200 and r["llamada_id"]
    assert db.uno(cur, "SELECT 1 AS x FROM invoke.comando_telefonia WHERE llamada_id = %s AND tipo = 'originar'", (r["llamada_id"],))
    assert esc.caso_estado(caso["id"])["estado"] == "en_llamada"


# ─────────────────────────── el pacer ───────────────────────────

def _power(cur, esc, agentes, casos, n=3.0):
    e = esc.estudio(modo_discado="power", n_inicial=n, ajuste_automatico=False)
    for _ in range(agentes):
        esc.sesion(esc.usuario(), e)
    for _ in range(casos):
        esc.caso(e)
    return db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (e["id"],))


def _observacion(**kw):
    base = dict(agentes_disponibles=4, llamadas_en_curso=0, tasa_contacto=None, intentos_observados=0,
                abandonadas_ventana=0, conectadas_ventana=0, fp_amd_ventana=0, ocio_promedio_s=0.0)
    return pc.Observacion(**{**base, **kw})


PARAMS = pc.ParametrosEstudio(modo="power", n_inicial=3.0, n_maximo=3.0, abandono_objetivo=0.03, ajuste_automatico=False)


@pytest.mark.usefixtures("dsn_base")
def test_r90_7_el_pacer_descuenta_el_global(cur, esc):
    from services.pacer import main as pacer

    est = _power(cur, esc, agentes=1, casos=4)
    _tope(cur, esc, 2)
    _abiertas(cur, esc, esc.estudio(modo_discado="power"), 2)
    rechazos = _rechazos(cur, "pacer")
    d = pacer.ciclo_estudio(est)
    assert d.a_originar == 0 and "tope global" in d.motivo
    assert not db.uno(cur, "SELECT 1 AS x FROM invoke.evento WHERE estudio_id = %s AND tipo = 'llamada_originada'", (est["id"],))
    assert _rechazos(cur, "pacer") == rechazos, "no lo intentó: descontó antes"
    assert pc.decidir(PARAMS, _observacion(canales_libres=0), None).a_originar == 0
    assert pc.decidir(PARAMS, _observacion(canales_libres=-3), None).a_originar == 0


@pytest.mark.usefixtures("dsn_base")
def test_r90_7_el_pacer_respeta_lo_que_ocupan_otros(cur, esc):
    from services.pacer import main as pacer

    est = _power(cur, esc, agentes=4, casos=14)
    _tope(cur, esc, 10)
    _abiertas(cur, esc, esc.estudio(modo_discado="power"), 5)
    d = pacer.ciclo_estudio(est)
    assert d.a_originar == 5, "el objetivo es 12 (4 × 3) y quedan 5 canales"
    assert db.uno(cur, "SELECT count(*)::int AS n FROM invoke.evento WHERE estudio_id = %s AND tipo = 'llamada_originada'",
                  (est["id"],))["n"] == 5
    assert pacer.ciclo_estudio(est).a_originar == 0
    # Lo puro: recorta a lo que queda; sin tope conocido decide como antes.
    assert pc.decidir(PARAMS, _observacion(canales_libres=5), None).a_originar == 5
    assert pc.decidir(PARAMS, _observacion(canales_libres=None), None).a_originar == 12
    assert pc.decidir(PARAMS, _observacion(canales_libres=20), None).a_originar == 12


def test_r90_7_el_pacer_que_pierde_la_carrera_no_explota(cur, esc):
    """La red de seguridad: si el tope se llena entre la observación y la reserva, reservar_casos_pacer
    corta la ráfaga, cuenta el rechazo y no lanza."""
    est = _power(cur, esc, agentes=1, casos=3)
    _tope(cur, esc, 1)
    rechazos = _rechazos(cur, "pacer")
    filas = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 3)", (est["id"],))
    assert len(filas) == 1
    assert _rechazos(cur, "pacer") == rechazos + 1


# ─────────────────────────── observabilidad ───────────────────────────

def test_r90_8_muestra_el_uso_contra_el_tope(cur, esc, auth_dev):
    base = _base(cur)
    _abiertas(cur, esc, esc.estudio(modo_discado="power"), 2)
    adm = _admin(esc)
    _fijar(cur, adm.uid, TOPE, 30 + base)
    t = observabilidad.estado(cur)["telefonia"]
    assert (t["en_curso"], t["tope"]) == (base + 2, 30 + base)
    st, r = _pedir("GET", "/api/observabilidad", adm.uid)
    assert st == 200 and (r["telefonia"]["en_curso"], r["telefonia"]["tope"]) == (base + 2, 30 + base)


def test_r90_10_muestra_las_huerfanas(cur, esc):
    t = observabilidad.estado(cur)["telefonia"]
    huerfanas = t["huerfanas"]
    if huerfanas == 0:
        assert not any("sin terminar" in m for m in t["motivos"])
    en_curso = t["en_curso"]
    _abiertas(cur, esc, esc.estudio(modo_discado="power"), 1, hace_min=180)
    t = observabilidad.estado(cur)["telefonia"]
    assert t["huerfanas"] == huerfanas + 1 and t["en_curso"] == en_curso and t["umbral_min"] == 120
    assert t["semaforo"] in ("amarillo", "rojo") and any("sin terminar hace más de 120 min" in m for m in t["motivos"])
    # Lo puro: cero huérfanas no pinta nada; una pinta amarillo.
    assert observabilidad.semaforo_telefonia({"originadas": 0, "fallas_tronco": 0}, {}, 0, 120) == ("verde", [])
    assert observabilidad.semaforo_telefonia({"originadas": 0, "fallas_tronco": 0}, {}, 1, 120)[0] == "amarillo"


def test_r90_11_los_rechazos_se_separan_por_origen(cur, esc, auth_dev):
    e, u, caso = _preview_con_caso(cur, esc)
    est = _power(cur, esc, agentes=1, casos=2)
    _tope(cur, esc, 1)
    _abiertas(cur, esc, esc.estudio(modo_discado="power"), 1)
    antes = observabilidad.estado(cur)["telefonia"]["rechazos_hora"]
    assert _pedir("POST", "/api/estacion/llamar", u.uid, {"caso_id": caso["id"], "telefono_id": caso["telefonos"][0]["id"]})[0] == 409
    assert db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 3)", (est["id"],)) == []
    # Una de hace dos horas ya no es «la última hora».
    cur.execute("RESET ROLE")
    cur.execute("""INSERT INTO invoke.rechazo_por_tope (en, origen, camino, en_curso, tope)
                   VALUES (clock_timestamp() - interval '2 hours', 'manual', 'llamar', 1, 1)""")
    cur.execute("SET ROLE invoke_app")
    despues = observabilidad.estado(cur)["telefonia"]["rechazos_hora"]
    assert despues == {"pacer": antes["pacer"] + 1, "manual": antes["manual"] + 1}


def _planes_anidados(cur, sql):
    """Los planes de las consultas que corre `sql` adentro de funciones (auto_explain, en NOTICE)."""
    avisos = []
    conn = cur.connection
    conn.add_notice_handler(lambda d: avisos.append(d.message_primary or ""))
    cur.execute("RESET ROLE")
    try:
        cur.execute("LOAD 'auto_explain'")
    except psycopg.Error:
        pytest.skip("auto_explain no está instalado en este Postgres")
    for k, v in (("auto_explain.log_min_duration", "0"), ("auto_explain.log_nested_statements", "on"),
                 ("auto_explain.log_level", "notice"), ("auto_explain.log_format", "json"),
                 ("enable_seqscan", "off")):
        cur.execute("SELECT set_config(%s, %s, true)", (k, v))
    cur.execute("SET ROLE invoke_app")
    cur.execute(sql)
    cur.fetchall()
    cur.execute("RESET ROLE")
    cur.execute("SELECT set_config('auto_explain.log_min_duration', '-1', true)")
    cur.execute("SET ROLE invoke_app")
    return [a for a in avisos if "evento_tipo_idx" in a]


def test_r90_4_el_conteo_usa_el_indice_por_fecha(cur, esc):
    """R90.4 (Costo: «una consulta de conteo por originación sobre un índice»): la cota de tiempo tiene que
    estar en el Index Cond de evento_tipo_idx, no en un Filter. Con clock_timestamp() adentro del WHERE la
    cota es volátil, el índice se usa solo por tipo y cada originación recorre la historia entera con el
    candado global tomado (DI-210)."""
    _abiertas(cur, esc, esc.estudio(modo_discado="power"), 1)
    for sql in ("SELECT invoke.llamadas_en_curso()", "SELECT * FROM invoke.uso_del_tronco()"):
        planes = _planes_anidados(cur, sql)
        assert planes, sql
        for p in planes:
            conds = [c for c in re.findall(r'"Index Cond": "([^"]*)"', p) if "llamada_originada" in c]
            assert conds and all("ocurrido_en" in c for c in conds), (sql, p)
