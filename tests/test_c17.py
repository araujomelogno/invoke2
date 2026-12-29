"""C17 — Tipos de número discables (specs/INVOKE 2 — C17 a C20 …, sección C17).

Un test por criterio, con el número del requisito. La regla vive en la base (migración 0021):
la tabla de tipos, la lista de números que nunca se discan y los disparadores que las hacen
cumplir en toda originación. La estación y el pacer solo le preguntan.
"""
import json
import pathlib
import re

import psycopg
import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion, muestra, telefonia
from services.ari.main import ejecutar_comando
from services.ari.traductor import Traductor

RAIZ = pathlib.Path(__file__).resolve().parent.parent
TELEFONOS = json.loads((RAIZ / "tests/compartidos/telefonos.json").read_text())


def _admin(esc):
    return esc.usuario("Adm", roles=("administrador",))


def _autor(cur, uid="prueba"):
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (uid,))


def _comando(cur, llamada_id):
    return db.uno(cur, "SELECT * FROM invoke.comando_telefonia WHERE llamada_id = %s AND tipo = 'originar'", (llamada_id,))


def _originada(cur, llamada_id):
    return db.uno(cur, "SELECT * FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'", (llamada_id,))


class _Http:
    def __init__(self):
        self.pedidos = []

    def post(self, ruta, params=None, json=None):
        self.pedidos.append((ruta, params, json))
        return type("R", (), {"raise_for_status": lambda self: None})()


class _Ari:
    def __init__(self):
        self.http = _Http()


def _manual(cur, esc, numero):
    """Un encuestador con un caso abierto disca a mano `numero` como «otro teléfono del caso»."""
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    c = esc.caso(e)
    db.evento(cur, "caso_asignado", estudio_id=e["id"], caso_id=c["id"], participante_id=a.participante_id,
              datos={"paso": "prueba"})
    r = estacion.resolver_numero(cur, a, {"opcion": "mismo_caso", "numero": numero})
    ll = estacion.llamar(cur, a, {"caso_id": r["caso_id"], "telefono_id": r["telefono_id"]})
    return e, a, c, ll


# ───────────────────────────── R17.1 tabla de tipos ─────────────────────────────

def test_r17_1_los_tipos_iniciales(cur):
    tipos = {t["clave"]: t for t in db.todos(cur, "SELECT * FROM invoke.tipo_numero")}
    # C64, R64.5: el catálogo suma un destino internacional por código de país (no predeterminados);
    # los cinco de la 0021 siguen igual y son los únicos nacionales.
    assert {c for c, t in tipos.items() if not t["internacional"]} == {"fijo", "celular", "gratuito", "tarifado", "corto"}
    assert all(c.startswith("int_") and not t["predeterminado"] for c, t in tipos.items() if t["internacional"])
    assert (tipos["fijo"]["patron"], tipos["fijo"]["carga_en_guia"], tipos["fijo"]["pacer"]) == ("^[24][0-9]{7}$", True, True)
    assert (tipos["celular"]["patron"], tipos["celular"]["carga_en_guia"], tipos["celular"]["pacer"]) == ("^9[0-9]{7}$", True, True)
    # 0800/0900 verificados contra el plan de URSEC: siete dígitos, 800 y 805; 900 a 908 (DI-84).
    assert (tipos["gratuito"]["patron"], tipos["gratuito"]["carga_en_guia"], tipos["gratuito"]["pacer"]) == ("^80[05][0-9]{4}$", True, False)
    assert (tipos["tarifado"]["patron"], tipos["tarifado"]["carga_en_guia"], tipos["tarifado"]["pacer"]) == ("^90[0-8][0-9]{4}$", True, False)
    assert (tipos["corto"]["patron"], tipos["corto"]["carga_en_guia"], tipos["corto"]["pacer"]) == ("^[0-9]{3,4}$", False, False)


def test_r17_1_telefono_discable_devuelve_el_tipo(cur):
    f = lambda n: db.uno(cur, "SELECT invoke.telefono_discable(%s) AS t", (n,))["t"]
    assert (f("24001234"), f("99123456"), f("8001234"), f("9001234"), f("1930")) == \
           ("fijo", "celular", "gratuito", "tarifado", "corto")
    assert f("51234567") is None and f("911") is None, "sin tipo, o prohibido: NULL"
    assert db.uno(cur, "SELECT pg_get_function_result('invoke.telefono_discable(text)'::regprocedure) AS r")["r"] == "text"


@pytest.mark.parametrize("patron,con", [
    ("^9001234$", "tarifado"),       # un número suelto dentro de un tipo
    ("^[0-9]{7}$", "gratuito"),      # cualquier número de siete dígitos
    ("^[0-9]{3}$", "corto"),
    ("^4[0-9]{7}$", "fijo"),
])
def test_r17_1_ningun_patron_se_solapa(cur, patron, con):
    _autor(cur)
    nombre = db.uno(cur, "SELECT nombre FROM invoke.tipo_numero WHERE clave = %s", (con,))["nombre"]
    with pytest.raises(psycopg.errors.RaiseException, match=f"se solapa con el del tipo «{re.escape(nombre)}»"):
        cur.execute("""INSERT INTO invoke.tipo_numero (clave, nombre, patron, ejemplo, carga_en_guia, pacer, plantilla)
                       VALUES ('otro', 'Otro', %s, '9001234', false, false, 'PJSIP/{numero}@trunk')""", (patron,))


def test_r17_1_un_patron_que_no_se_solapa_entra_y_el_cambio_tambien_se_revisa(cur):
    _autor(cur)
    cur.execute("""INSERT INTO invoke.tipo_numero (clave, nombre, patron, ejemplo, carga_en_guia, pacer, plantilla)
                   VALUES ('satelital', 'Satelital', '^7[0-9]{7}$', '7123 4567', false, false, 'PJSIP/{numero}@trunk')""")
    assert db.uno(cur, "SELECT invoke.telefono_discable('71234567') AS t")["t"] == "satelital"
    with pytest.raises(psycopg.errors.RaiseException, match="se solapa"):
        cur.execute("UPDATE invoke.tipo_numero SET patron = '^[79][0-9]{7}$', ejemplo = '7123 4567' WHERE clave = 'satelital'")


@pytest.mark.parametrize("patron", ["^.*$", "^[0-9]+$", "[24][0-9]{7}", "^(2|4)[0-9]{7}$", "^[0-9]{20}$", "^[a-z]{3}$"])
def test_r17_1_el_patron_es_del_lenguaje_restringido(cur, patron):
    # Sin * ni + ni alternativas: así el solapamiento se puede decidir.
    _autor(cur)
    with pytest.raises(psycopg.errors.CheckViolation, match="tipo_numero_patron_restringido"):
        cur.execute("""INSERT INTO invoke.tipo_numero (clave, nombre, patron, ejemplo, carga_en_guia, pacer, plantilla)
                       VALUES ('otro', 'Otro', %s, '12', false, false, 'PJSIP/{numero}@trunk')""", (patron,))


def test_r17_1_el_ejemplo_cumple_su_patron(cur):
    _autor(cur)
    with pytest.raises(psycopg.errors.RaiseException, match="el ejemplo «099 123 456» no es de este tipo"):
        cur.execute("UPDATE invoke.tipo_numero SET ejemplo = '099 123 456' WHERE clave = 'fijo'")


def test_r17_1_no_hay_una_segunda_implementacion_en_javascript():
    # La estación le pregunta a la base (/api/estacion/numero/clasificar): ninguna regla de
    # teléfonos escrita en el navegador.
    for f in (RAIZ / "web/js").glob("*.js"):
        texto = f.read_text()
        assert not re.search(r"\[249\]|\[24\]\[0-9\]|normalizar_?[Tt]elefono|00598", texto), f.name


# ───────────────────────────── R17.2 plantilla por tipo ─────────────────────────────

def test_r17_2_un_corto_a_mano_sale_con_la_plantilla_de_su_tipo(cur, esc, monkeypatch):
    monkeypatch.setenv("INVOKE_TRUNK", "PJSIP/+598{numero}@viejo")  # ya no es la fuente
    _, _, _, ll = _manual(cur, esc, "1930")
    cmd = _comando(cur, ll["llamada_id"])
    assert cmd["datos"]["cadena"] == "PJSIP/1930@trunk"
    ari = _Ari()
    assert ejecutar_comando(ari, cmd) == "originada"
    assert ari.http.pedidos[-1][1]["endpoint"] == "PJSIP/1930@trunk"


def test_r17_2_el_evento_guarda_el_tipo_y_la_cadena(cur, esc):
    _, _, _, ll = _manual(cur, esc, "0800 1234")
    ev = _originada(cur, ll["llamada_id"])["datos"]
    assert (ev["tipo_numero"], ev["cadena"], ev["numero_normalizado"]) == ("gratuito", "PJSIP/8001234@trunk", "8001234")


def test_r17_2_cambiar_la_plantilla_afecta_solo_a_las_llamadas_que_empiezan_despues(cur, esc):
    e, a, c, ll = _manual(cur, esc, "1930")
    _autor(cur)
    cur.execute("UPDATE invoke.tipo_numero SET plantilla = 'PJSIP/nuevo{numero}@trunk' WHERE clave = 'corto'")
    # La que ya empezó conserva su cadena, aunque su comando se escriba (o se reintente) después.
    assert _comando(cur, ll["llamada_id"])["datos"]["cadena"] == "PJSIP/1930@trunk"
    cur.execute("""INSERT INTO invoke.comando_telefonia (tipo, llamada_id, datos) VALUES ('originar', %s, %s)
                   RETURNING datos""", (ll["llamada_id"], db.Jsonb({"numero_normalizado": "1930"})))
    assert cur.fetchone()["datos"]["cadena"] == "PJSIP/1930@trunk"
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll["llamada_id"], participante_id=a.participante_id,
              datos={"causa": 16})
    estacion.finalizar(cur, a, {"caso_id": c["id"], "llamada_id": ll["llamada_id"], "disposicion_telefono": 6})
    # C100, R100.6: el caso espera su reintento; se vuelve a discar antes de hora solo con la reserva del supervisor.
    db.uno(cur, "SELECT invoke.reservar_caso(%s, %s, 'sup-prueba', NULL)", (c["id"], a.participante_id))
    db.evento(cur, "caso_asignado", estudio_id=e["id"], caso_id=c["id"], participante_id=a.participante_id,
              datos={"paso": "prueba"})
    tel = db.uno(cur, "SELECT id FROM invoke.telefono WHERE caso_id = %s AND numero_normalizado = '1930'", (c["id"],))["id"]
    ll2 = estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": tel})
    assert _comando(cur, ll2["llamada_id"])["datos"]["cadena"] == "PJSIP/nuevo1930@trunk"


@pytest.mark.parametrize("plantilla", ["PJSIP/@trunk", "PJSIP/{numero}{numero}@trunk", "PJSIP/{numero}@trunk;x=1",
                                       "PJSIP/{numero} @trunk", "PJSIP/{otro}{numero}@trunk"])
def test_r17_2_la_plantilla_lleva_el_numero_una_vez_y_nada_raro(cur, plantilla):
    _autor(cur)
    with pytest.raises(psycopg.errors.CheckViolation, match="tipo_numero_plantilla"):
        cur.execute("UPDATE invoke.tipo_numero SET plantilla = %s WHERE clave = 'corto'", (plantilla,))


def test_r17_2_las_plantillas_se_editan_desde_administracion(cur, esc):
    adm = _admin(esc)
    t = telefonia.actualizar_tipo(cur, adm, "gratuito", {"plantilla": "PJSIP/0{numero}@trunk"})
    assert t["plantilla"] == "PJSIP/0{numero}@trunk" and t["modificado_por"] == adm.uid
    h = telefonia.historial(cur)[0]
    assert (h["tabla"], h["clave"], h["accion"], h["autor"]) == ("tipo_numero", "gratuito", "cambio", adm.uid)
    assert (h["antes"]["plantilla"], h["despues"]["plantilla"]) == ("PJSIP/{numero}@trunk", "PJSIP/0{numero}@trunk")


# ───────────────────────────── R17.3 normalización ─────────────────────────────

@pytest.mark.parametrize("caso", TELEFONOS["casos"], ids=lambda c: c["numero"])
def test_r17_3_casos_compartidos(cur, caso):
    r = db.uno(cur, """SELECT n, invoke.tipo_de_numero(n) AS tipo, invoke.telefono_cargable(n) AS carga,
                              invoke.numero_es_prohibido(n) AS prohibido, invoke.telefono_discable(n) AS discable
                       FROM invoke.normalizar_telefono(%s) n""", (caso["numero"],))
    assert r["n"] == caso["normalizado"]
    assert r["tipo"] == caso["tipo"]
    assert r["carga"] == caso["carga"]
    assert r["prohibido"] == caso.get("prohibido", False)
    assert r["discable"] == (None if caso.get("prohibido") else caso["tipo"])


def test_r17_3_una_migracion_nueva_no_edita_la_0001():
    base = (RAIZ / "db/migrations/0001_base.sql").read_text()
    assert "WHEN d LIKE '598%' AND length(d) > 9 THEN substr(d, 4)" in base
    assert "CREATE OR REPLACE FUNCTION invoke.normalizar_telefono" in (RAIZ / "db/migrations/0021_tipos_de_numero.sql").read_text()


def test_r17_3_los_numeros_que_ya_se_discaban_normalizan_igual(cur):
    # La regla vieja contra la nueva, sobre todo número que se podía discar.
    viejo = """SELECT ltrim(CASE WHEN d LIKE '00598%%' THEN substr(d, 6) WHEN d LIKE '598%%' AND length(d) > 9
                                 THEN substr(d, 4) ELSE d END, '0')
               FROM (SELECT regexp_replace(%s, '[^0-9]', '', 'g') AS d) s"""
    for n in ("+598 99 123 456", "00598 2 400 1234", "598 4 723 4567", "099 123 456", "2400-1234", "(042) 23 4567"):
        nuevo = db.uno(cur, "SELECT invoke.normalizar_telefono(%s) AS n", (n,))["n"]
        assert nuevo == list(db.uno(cur, viejo, (n,)).values())[0], n


# ───────────────────────────── R17.4 números que nunca se discan ─────────────────────────────

def test_r17_4_el_911_viene_en_la_lista(cur):
    assert db.uno(cur, "SELECT motivo FROM invoke.numero_prohibido WHERE numero_normalizado = '911'")["motivo"] == "Emergencias"


def test_r17_4_el_encuestador_escribe_911_y_no_se_crea_ninguna_llamada(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    antes = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE tipo = 'llamada_originada'")["n"]
    r = estacion.clasificar_numero(cur, a, "911", None)
    assert r["situacion"] == "prohibido" and r["mensaje"] == "Este número no se puede discar."
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE tipo = 'llamada_originada'")["n"] == antes
    assert not db.uno(cur, "SELECT 1 FROM invoke.comando_telefonia WHERE datos ->> 'numero_normalizado' = '911'")
    ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'discado_prohibido' ORDER BY id DESC LIMIT 1")
    assert (ev["participante_id"], ev["autor"], ev["estudio_id"]) == (a.participante_id, a.uid, e["id"])
    assert ev["datos"] == {"numero": "911", "numero_normalizado": "911"}


@pytest.fixture
def auth_dev(monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")


def _pedir(metodo, ruta, uid, cuerpo=None):
    r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo)


@pytest.mark.parametrize("ruta,cuerpo", [
    ("/api/estacion/llamar", {"administrativa": True, "numero": "9 1 1"}),
    ("/api/estacion/numero/resolver", {"opcion": "administrativa", "numero": "+598 911"}),
])
def test_r17_4_por_la_api_tambien_queda_el_intento(conn, esc, auth_dev, ruta, cuerpo):
    cur = conn.cursor()
    e = esc.estudio(modo_discado="manual")
    a = esc.usuario()
    esc.sesion(a, e)
    estado, r = _pedir("POST", ruta, a.uid, cuerpo)
    assert estado == 409 and r["error"].startswith("Este número no se puede discar")
    ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'discado_prohibido' ORDER BY id DESC LIMIT 1")
    assert ev["autor"] == a.uid and ev["datos"]["numero_normalizado"] == "911"
    assert not db.uno(cur, "SELECT 1 FROM invoke.evento WHERE tipo = 'llamada_originada' AND datos ->> 'numero_normalizado' = '911'")


def test_r17_4_ni_un_administrador_ni_el_pacer_salen_hacia_la_lista(cur, esc):
    e = esc.estudio()
    c = esc.caso(e)
    # Escribiendo el hecho a mano, con o sin participante.
    for pid in (None, esc.usuario("Adm", roles=("administrador",)).participante_id):
        with pytest.raises(psycopg.errors.RaiseException, match="Este número no se puede discar"):
            cur.execute("SAVEPOINT s")
            try:
                db.evento(cur, "llamada_originada", estudio_id=e["id"], caso_id=c["id"], participante_id=pid,
                          llamada_id="00000000-0000-0000-0000-000000000911",
                          datos={"numero": "911", "tipo": "encuesta", "telefono_id": c["telefono_id"]})
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT s")
    # Escribiendo la cola de Asterisk a mano.
    with pytest.raises(psycopg.errors.RaiseException, match="Este número no se puede discar"):
        cur.execute("INSERT INTO invoke.comando_telefonia (tipo, datos) VALUES ('originar', %s)",
                    (db.Jsonb({"numero_normalizado": "911"}),))


def test_r17_4_un_numero_prohibido_no_entra_a_un_caso(cur, esc):
    e = esc.estudio()
    with pytest.raises(psycopg.errors.CheckViolation, match="telefono_discable"):
        esc.caso(e, telefono="911")


def test_r17_4_sacarlo_de_la_lista_queda_registrado_y_recien_ahi_se_disca(cur, esc):
    adm = _admin(esc)
    telefonia.agregar_prohibido(cur, adm, {"numero": "0800 1999", "motivo": "Línea de denuncias"})
    with pytest.raises(ErrorHttp) as err:
        _manual(cur, esc, "0800 1999")
    assert err.value.estado == 409
    telefonia.quitar_prohibido(cur, adm, "8001999")
    h = [x for x in telefonia.historial(cur) if x["clave"] == "8001999"]
    assert [(x["accion"], x["autor"]) for x in h] == [("baja", adm.uid), ("alta", adm.uid)]
    assert h[1]["despues"]["motivo"] == "Línea de denuncias"
    _, _, _, ll = _manual(cur, esc, "0800 1999")
    assert _comando(cur, ll["llamada_id"])["datos"]["cadena"] == "PJSIP/8001999@trunk"


def test_r17_4_sin_autor_la_base_no_acepta_el_cambio(cur):
    with pytest.raises(psycopg.errors.RaiseException, match="necesita autor"):
        cur.execute("DELETE FROM invoke.numero_prohibido WHERE numero_normalizado = '911'")


def test_r17_4_la_aplicacion_no_escribe_el_historial(cur):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        cur.execute("""INSERT INTO invoke.telefonia_cambio (tabla, clave, accion, autor)
                       VALUES ('numero_prohibido', '911', 'baja', 'nadie')""")


# ───────────────────────────── R17.5 discado manual de cualquier tipo ─────────────────────────────

@pytest.mark.parametrize("numero,tipo", [("1930", "corto"), ("0800 1234", "gratuito"), ("0900 1234", "tarifado"),
                                         ("+598 1930", "corto")])
def test_r17_5_a_mano_se_disca_cualquier_tipo_atado_al_caso(cur, esc, numero, tipo):
    _, a, c, ll = _manual(cur, esc, numero)
    ev = _originada(cur, ll["llamada_id"])
    assert ev["caso_id"] == c["id"] and ev["participante_id"] == a.participante_id
    assert ev["datos"]["tipo_numero"] == tipo
    assert db.uno(cur, "SELECT caso_id FROM invoke.llamada WHERE llamada_id = %s", (ll["llamada_id"],))["caso_id"] == c["id"]


def test_r17_5_la_estacion_ofrece_el_corto_como_desconocido(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    r = estacion.clasificar_numero(cur, a, "1930", None)
    assert r["situacion"] == "desconocido" and r["tipo"] == "corto"


def test_r17_5_la_guia_no_carga_un_corto(cur, esc):
    e = esc.estudio()
    r = muestra.cargar_guia(cur, e["id"], "g", "telefono;identificador\n1930;A\n0800 1234;B\n911;C\n", "admin", semilla=1)
    assert r["casos"] == 1
    motivos = {x["linea"]: x["motivo"] for x in r["rechazadas"]}
    assert "es de tipo «Corto (3 o 4 dígitos)»: se puede discar a mano desde el puesto" in motivos[2]
    assert "está en la lista de números que nunca se discan" in motivos[4]


def test_r17_5_el_pacer_no_toma_un_caso_que_no_puede_discar(cur, esc):
    e = esc.estudio(modo_discado="power")
    solo_gratuito = esc.caso(e, telefono="0800 1234")
    con_celular = esc.caso(e, telefono="0800 1235")
    cur.execute("INSERT INTO invoke.telefono (caso_id, estudio_id, numero) VALUES (%s, %s, '099 555 111')",
                (con_celular["id"], e["id"]))
    r = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 5)", (e["id"],))
    assert [(x["caso_id"], x["numero_normalizado"]) for x in r] == [(con_celular["id"], "99555111")]
    assert db.uno(cur, "SELECT invoke.caso_tiene_telefono(%s, true) AS t", (solo_gratuito["id"],))["t"] is False
    # Y escrito a mano, sin participante (como el pacer), la base tampoco lo deja.
    with pytest.raises(psycopg.errors.RaiseException, match="el discador automático no disca números de tipo «gratuito»"):
        db.evento(cur, "llamada_originada", estudio_id=e["id"], caso_id=solo_gratuito["id"],
                  llamada_id="00000000-0000-0000-0000-000000000800",
                  datos={"numero": "0800 1234", "tipo": "encuesta", "telefono_id": solo_gratuito["telefono_id"]})


# ───────────────────────────── R17.6 prueba de discado ─────────────────────────────

def test_r17_6_prueba_de_discado_de_punta_a_punta(cur, esc):
    adm = _admin(esc)
    p = telefonia.probar(cur, adm, {"numero": "1930"})
    assert (p["cadena"], p["tipo_numero"]) == ("PJSIP/1930@trunk", "corto")
    cmd = db.uno(cur, "SELECT * FROM invoke.comando_telefonia WHERE tipo = 'probar' AND datos ->> 'prueba' = %s", (p["prueba"],))
    ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'prueba_discado' AND datos ->> 'prueba' = %s", (p["prueba"],))
    assert ev["autor"] == adm.uid and ev["caso_id"] is None and ev["llamada_id"] is None
    assert telefonia.resultado_prueba(cur, p["prueba"])["terminada"] is False
    # services/ari: origina un canal «prueba-…» hacia la cadena, hacia la aplicación.
    ari = _Ari()
    assert ejecutar_comando(ari, cmd) == "originada hacia PJSIP/1930@trunk"
    params = ari.http.pedidos[-1][1]
    assert params["endpoint"] == "PJSIP/1930@trunk" and params["channelId"] == f"prueba-{p['prueba']}"
    assert params["appArgs"] == f"prueba,{p['prueba']}"
    # El traductor: atendieron → se corta; al destruirse el canal, el resultado con la causa.

    class Puerto:
        def __init__(self):
            self.colgados = []

        def colgar(self, canal):
            self.colgados.append(canal)

        def evento(self, tipo, **c):
            db.evento(cur, tipo, **c)

    puerto = Puerto()
    t = Traductor(puerto)
    canal = f"prueba-{p['prueba']}"
    t.manejar({"type": "StasisStart", "args": ["prueba", p["prueba"]], "channel": {"id": canal}})
    assert puerto.colgados == [canal]
    t.manejar({"type": "ChannelDestroyed", "channel": {"id": canal}, "cause": 16, "cause_txt": "Normal Clearing"})
    r = telefonia.resultado_prueba(cur, p["prueba"])
    assert (r["terminada"], r["atendio"], r["causa"], r["causa_texto"]) == (True, True, 16, "Normal Clearing")


def test_r17_6_una_prueba_que_no_atienden_dice_la_causa(cur, esc):
    p = telefonia.probar(cur, _admin(esc), {"numero": "0800 1234"})

    class Puerto:
        def evento(self, tipo, **c):
            db.evento(cur, tipo, **c)

    Traductor(Puerto()).manejar({"type": "ChannelDestroyed", "channel": {"id": f"prueba-{p['prueba']}"},
                                 "cause": 1, "cause_txt": "Unallocated (unassigned) number"})
    r = telefonia.resultado_prueba(cur, p["prueba"])
    assert (r["atendio"], r["causa"], r["causa_texto"]) == (False, 1, "Unallocated (unassigned) number")


def test_r17_6_se_prueba_una_plantilla_antes_de_guardarla(cur, esc):
    p = telefonia.probar(cur, _admin(esc), {"numero": "1930", "plantilla": "PJSIP/+598{numero}@trunk"})
    assert p["cadena"] == "PJSIP/+5981930@trunk"
    assert db.uno(cur, "SELECT plantilla FROM invoke.tipo_numero WHERE clave = 'corto'")["plantilla"] == "PJSIP/{numero}@trunk"
    with pytest.raises(psycopg.errors.RaiseException, match="la plantilla .* no es válida"):
        telefonia.probar(cur, _admin(esc), {"numero": "1930", "plantilla": "PJSIP/{numero}@trunk;evil"})


def test_r17_6_ni_la_prueba_sale_hacia_la_lista(cur, esc):
    with pytest.raises(psycopg.errors.RaiseException, match="Este número no se puede discar"):
        telefonia.probar(cur, _admin(esc), {"numero": "911"})


def test_r17_6_solo_el_administrador(conn, esc, auth_dev):
    a = esc.usuario("Sup", roles=("supervisor",))
    assert _pedir("POST", "/api/telefonia/probar", a.uid, {"numero": "1930"})[0] == 403
    assert _pedir("GET", "/api/telefonia", a.uid)[0] == 403
    adm = _admin(esc)
    estado, r = _pedir("GET", "/api/telefonia", adm.uid)
    assert estado == 200 and {t["clave"] for t in r["tipos"]} >= {"fijo", "corto"}
    assert [x["numero_normalizado"] for x in r["prohibidos"]] == ["911"]


# ───────────────────────────── R17.7 formato de carga derivado ─────────────────────────────

def test_r17_7_el_texto_de_carga_sale_de_la_tabla(cur, esc):
    antes = muestra.regla_telefono(cur)["texto"]
    assert "Gratuito (0800, 0805): 7 dígitos que empiezan con 800 o 805 (ej. 0800 1234)" in antes
    telefonia.crear_tipo(cur, _admin(esc), {"clave": "satelital", "nombre": "Satelital", "patron": "^7[0-9]{7}$",
                                             "ejemplo": "7123 4567", "plantilla": "PJSIP/{numero}@trunk",
                                             "carga_en_guia": True})
    despues = muestra.regla_telefono(cur)
    assert "Satelital: 8 dígitos que empiezan con 7 (ej. 7123 4567)" in despues["texto"]
    telefonia.actualizar_tipo(cur, _admin(esc), "gratuito", {"carga_en_guia": False})
    texto = muestra.regla_telefono(cur)["texto"]
    assert "Gratuito (0800, 0805):" not in texto
    assert "Gratuito (0800, 0805) y Corto (3 o 4 dígitos) no se cargan en la guía" in texto


def test_r17_7_la_forma_vieja_sigue_para_la_version_anterior(cur):
    # Functions de antes de C17 leen largos y primeros (0018) durante el despliegue o al volver atrás.
    r = db.uno(cur, "SELECT invoke.regla_telefono() AS r")["r"]
    # C64: la forma vieja es la de un estudio nuevo: los nacionales de siempre, sin los internacionales.
    assert r["largos"] == [7, 8] and r["primeros"] == ["2", "4", "8", "9"]


def test_borrar_un_tipo_con_telefonos_cargados_no_se_puede(cur, esc):
    e = esc.estudio()
    esc.caso(e, telefono="0900 1234")
    with pytest.raises(ErrorHttp) as err:
        telefonia.borrar_tipo(cur, _admin(esc), "tarifado")
    assert err.value.estado == 409 and "1 teléfono(s)" in err.value.mensaje
