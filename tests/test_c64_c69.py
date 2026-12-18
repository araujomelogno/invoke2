"""C64 a C69 (specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md).

Un test por criterio de aceptación, con el número del requisito. Lo que es regla vive en la base
(migraciones 0033 y 0034); la estación, la carga de guía y la administración le preguntan. C65 y C69
son de pantalla: sus pruebas están en tests/js/c64_c69.test.mjs.
"""
import json

import psycopg
import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion, muestra, telefonia

NACIONALES = {"fijo", "celular", "gratuito", "tarifado", "corto"}
ARGENTINO = "+54 11 4123 4567"


@pytest.fixture
def auth_dev(monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")


def _pedir(metodo, ruta, uid, cuerpo=None, query=None):
    r = api.despachar(Peticion(metodo, ruta, query or {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo)


def _admin(esc):
    return esc.usuario("Adm", roles=("administrador",))


def _habilitados(cur, estudio_id):
    return {r["tipo"] for r in db.todos(cur, "SELECT tipo FROM invoke.estudio_tipo_numero WHERE estudio_id = %s",
                                        (estudio_id,))}


def _con_argentina(cur, esc, e):
    telefonia.fijar_tipos_de_estudio(cur, _admin(esc), e["id"], sorted(_habilitados(cur, e["id"]) | {"int_ar"}))


def _originar(cur, e, caso, numero, participante_id):
    db.evento(cur, "llamada_originada", estudio_id=e["id"], caso_id=caso["id"], participante_id=participante_id,
              llamada_id="00000000-0000-0000-0000-000000000064", datos={"numero": numero, "modo": "manual", "tipo": "encuesta"})


# ───────────────────────────── C64 ─────────────────────────────

def test_r64_1_un_estudio_nuevo_arranca_con_los_predeterminados(cur, esc):
    e = esc.estudio()
    assert _habilitados(cur, e["id"]) == NACIONALES
    arg = db.uno(cur, "SELECT * FROM invoke.tipo_numero WHERE clave = 'int_ar'")
    assert (arg["internacional"], arg["predeterminado"], arg["carga_en_guia"]) == (True, False, True)
    assert arg["plantilla"] == "PJSIP/+{numero}@trunk", "R64.5: su propia plantilla, no la de +598"


def test_r64_1_un_tipo_nacional_nuevo_es_predeterminado_y_uno_internacional_no(cur, esc):
    adm = _admin(esc)
    sat = telefonia.crear_tipo(cur, adm, {"clave": "satelital", "nombre": "Satelital", "patron": "^7[0-9]{7}$",
                                          "ejemplo": "7123 4567", "plantilla": "PJSIP/{numero}@trunk"})
    # +881 es satelital: el catálogo no lo trae (solo códigos de país), un administrador lo puede cargar.
    br = telefonia.crear_tipo(cur, adm, {"clave": "iridium", "nombre": "Iridium (+881)", "patron": "^881[0-9]{9}$",
                                         "ejemplo": "+881 6 3123 4567", "plantilla": "PJSIP/+{numero}@trunk",
                                         "internacional": True})
    assert (sat["predeterminado"], br["predeterminado"]) == (True, False)
    assert _habilitados(cur, esc.estudio()["id"]) == NACIONALES | {"satelital"}


def test_r64_3_la_guia_rechaza_el_argentino_con_su_motivo_y_el_resto_carga(cur, esc):
    e = esc.estudio()
    csv = ("telefono;identificador\n"
           "099 123 456;A\n"
           f"{ARGENTINO};B\n"
           "12345;C\n"
           "2400 1234;D\n")
    r = muestra.cargar_guia(cur, e["id"], "clientes", csv, "admin", semilla=1)
    assert r["casos"] == 2
    motivos = {x["linea"]: x["motivo"] for x in r["rechazadas"]}
    assert set(motivos) == {3, 4}
    # Dos problemas distintos para quien carga la muestra.
    assert "es de tipo «Argentina (+54)», que este estudio no disca" in motivos[3]
    assert "que este estudio no disca" not in motivos[4] and "queda en 5 dígitos" in motivos[4]


def test_r64_3_la_revision_y_la_regla_hablan_del_estudio(cur, esc):
    e = esc.estudio()
    an = muestra.analizar_guia(cur, f"telefono\n{ARGENTINO}\n", estudio_id=e["id"])
    assert "Argentina" not in " ".join(t["nombre"] for t in an["regla_telefono"]["tipos"])
    assert "Este estudio no disca números del exterior: un administrador" in an["regla_telefono"]["texto"]
    # Los doscientos destinos no se nombran uno por uno.
    assert "Brasil" not in an["regla_telefono"]["texto"]
    assert next(x for x in an["regla_telefono"]["rechaza"] if x["numero"] == ARGENTINO)
    _con_argentina(cur, esc, e)
    regla = muestra.regla_telefono(cur, e["id"])
    assert "Argentina (+54): 12 o 13 dígitos que empiezan con 54" in regla["texto"]
    assert "Este estudio no disca otros números del exterior" in regla["texto"]
    assert regla["exterior"]["habilitados"] == 1
    assert next(x for x in regla["acepta"] if x["numero"] == ARGENTINO)
    r = muestra.cargar_guia(cur, e["id"], "clientes", f"telefono\n{ARGENTINO}\n", "admin", semilla=1)
    assert r["casos"] == 1 and not r["rechazadas"]


def test_r64_4_el_discado_manual_rechaza_y_explica(cur, esc):
    e = esc.estudio(modo_discado="manual")
    a = esc.usuario()
    esc.sesion(a, e)
    c = esc.caso(e)
    db.evento(cur, "caso_asignado", estudio_id=e["id"], caso_id=c["id"], participante_id=a.participante_id,
              datos={"paso": "prueba"})
    r = estacion.clasificar_numero(cur, a, ARGENTINO, c["id"])
    assert (r["situacion"], r["tipo"], r["numero_normalizado"]) == ("tipo_no_habilitado", "int_ar", "541141234567")
    assert r["mensaje"].startswith("Este estudio no disca números de tipo «Argentina (+54)»")
    # Un número que no es de ningún tipo es otra situación.
    assert estacion.clasificar_numero(cur, a, "12345", c["id"])["situacion"] == "no_discable"
    for opcion in ("mismo_caso", "administrativa"):
        with pytest.raises(ErrorHttp) as err:
            estacion.resolver_numero(cur, a, {"opcion": opcion, "numero": ARGENTINO})
        assert err.value.estado == 409 and "Este estudio no disca" in err.value.mensaje
    with pytest.raises(ErrorHttp, match="Este estudio no disca"):
        estacion.llamar(cur, a, {"administrativa": True, "numero": ARGENTINO})
    assert not db.uno(cur, "SELECT 1 FROM invoke.comando_telefonia WHERE datos ->> 'numero_normalizado' = '541141234567'")


def test_r64_2_la_base_frena_toda_originacion_aunque_alguien_escriba_el_hecho(cur, esc):
    e = esc.estudio()
    c = esc.caso(e)
    for pid in (None, esc.usuario().participante_id):
        cur.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.RaiseException, match="Este estudio no disca números de tipo «Argentina"):
            _originar(cur, e, c, ARGENTINO, pid)
        cur.execute("ROLLBACK TO SAVEPOINT s")


def test_r64_2_el_pool_no_reparte_un_caso_que_el_estudio_no_disca(cur, esc):
    e = esc.estudio(modo_discado="preview")
    c = esc.caso(e, telefono=ARGENTINO)
    a = esc.usuario()
    esc.sesion(a, e)
    assert db.uno(cur, "SELECT invoke.caso_tiene_telefono(%s, false) AS t", (c["id"],))["t"] is False
    assert db.uno(cur, "SELECT invoke.por_que_no_discable(%s) AS p", (c["id"],))["p"] == "tipo_no_habilitado"
    assert estacion.siguiente(cur, a)["caso"] is None
    _con_argentina(cur, esc, e)
    assert db.uno(cur, "SELECT invoke.caso_tiene_telefono(%s, false) AS t", (c["id"],))["t"] is True
    assert estacion.siguiente(cur, a)["caso"]["id"] == c["id"]


def test_r64_5_con_argentina_habilitada_sale_con_su_plantilla(cur, esc):
    e = esc.estudio(modo_discado="manual")
    _con_argentina(cur, esc, e)
    a = esc.usuario()
    esc.sesion(a, e)
    c = esc.caso(e)
    db.evento(cur, "caso_asignado", estudio_id=e["id"], caso_id=c["id"], participante_id=a.participante_id,
              datos={"paso": "prueba"})
    assert estacion.clasificar_numero(cur, a, ARGENTINO, c["id"])["situacion"] == "desconocido"
    r = estacion.resolver_numero(cur, a, {"opcion": "mismo_caso", "numero": ARGENTINO})
    ll = estacion.llamar(cur, a, {"caso_id": r["caso_id"], "telefono_id": r["telefono_id"]})
    ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'",
                (ll["llamada_id"],))["datos"]
    assert (ev["tipo_numero"], ev["cadena"]) == ("int_ar", "PJSIP/+541141234567@trunk")
    cmd = db.uno(cur, "SELECT datos FROM invoke.comando_telefonia WHERE llamada_id = %s AND tipo = 'originar'",
                 (ll["llamada_id"],))["datos"]
    assert cmd["cadena"] == "PJSIP/+541141234567@trunk"


def test_r64_5_el_catalogo_trae_un_destino_por_codigo_de_pais(cur):
    """Cualquier país se habilita sin escribir un patrón: la 0033 carga un tipo por código (DI-175)."""
    ext = db.todos(cur, "SELECT clave, nombre, patron, ejemplo, predeterminado, pacer, plantilla, carga_en_guia,"
                        " invoke.patron_descripcion(patron) AS d FROM invoke.tipo_numero WHERE internacional")
    assert len(ext) >= 200
    assert {(t["predeterminado"], t["pacer"], t["carga_en_guia"], t["plantilla"]) for t in ext} == {
        (False, False, True, "PJSIP/+{numero}@trunk")}
    por_nombre = {t["nombre"]: t for t in ext}
    for nombre, numero in [("Argentina (+54)", "+54 9 11 4123 4567"), ("Brasil (+55)", "+55 11 91234 5678"),
                           ("España (+34)", "+34 612 34 56 78"), ("Chile (+56)", "+56 2 2123 4567"),
                           ("Paraguay (+595)", "+595 981 123456"), ("México (+52)", "+52 55 1234 5678"),
                           ("Rusia y Kazajistán (+7)", "+7 912 345 6789")]:
        clave = db.uno(cur, "SELECT invoke.telefono_discable(invoke.normalizar_telefono(%s)) AS t", (numero,))["t"]
        assert clave == por_nombre[nombre]["clave"], numero
    assert next(n for n in por_nombre if n.endswith("(+1)")).startswith("Estados Unidos, Canadá")
    # Uruguay no es un destino del exterior, ni los códigos que no son de un país.
    assert not [t for t in ext if t["patron"].startswith(("^598", "^800", "^881", "^882", "^883", "^979"))]
    # Nueve dígitos o más con el código: un número uruguayo, aun mal escrito, nunca es del exterior.
    assert min(min(t["d"]["largos"]) for t in ext) >= 9
    assert max(max(t["d"]["largos"]) for t in ext) <= 15
    for n in ("2900123", "29001234", "99123456", "8001234", "9001234", "1930", "51234567"):
        t = db.uno(cur, "SELECT invoke.telefono_discable(%s) AS t", (n,))["t"]
        assert t is None or not t.startswith("int_"), n


@pytest.mark.parametrize("tipos", [sorted(NACIONALES), sorted(NACIONALES | {"int_ar"}), ["corto"], ["fijo"]])
def test_r64_7_el_911_nunca(cur, esc, tipos):
    e = esc.estudio(modo_discado="manual")
    telefonia.fijar_tipos_de_estudio(cur, _admin(esc), e["id"], tipos)
    a = esc.usuario()
    esc.sesion(a, e)
    assert estacion.clasificar_numero(cur, a, "911", None)["situacion"] == "prohibido"
    with pytest.raises(estacion.DiscadoProhibido):
        estacion.llamar(cur, a, {"administrativa": True, "numero": "911"})
    c = esc.caso(e)
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="nunca se discan"):
        _originar(cur, e, c, "911", a.participante_id)
    cur.execute("ROLLBACK TO SAVEPOINT s")


def test_r64_6_el_cambio_deja_rastro(cur, esc):
    e = esc.estudio()
    adm = _admin(esc)
    d = telefonia.fijar_tipos_de_estudio(cur, adm, e["id"], ["fijo", "celular", "int_ar"])
    assert {t["clave"] for t in d["tipos"] if t["habilitado"]} == {"fijo", "celular", "int_ar"}
    hist = [(h["tipo"], h["accion"], h["autor"]) for h in d["historial"]]
    assert ("int_ar", "habilita", adm.uid) in hist
    assert {(t, a) for t, a, _ in hist if a == "deshabilita"} == {(t, "deshabilita") for t in ("corto", "gratuito", "tarifado")}
    assert all(h["autor_nombre"] == adm.nombre for h in d["historial"] if h["autor"] == adm.uid)
    # Repetir lo mismo no escribe nada.
    n = len(d["historial"])
    assert len(telefonia.fijar_tipos_de_estudio(cur, adm, e["id"], ["int_ar", "celular", "fijo"])["historial"]) == n
    assert "aviso_internacional" in d and "tarifa" in d["aviso_internacional"]


def test_r64_6_sin_autor_no_se_cambia_y_el_historial_no_se_escribe_a_mano(cur, esc):
    e = esc.estudio()
    cur.execute("SELECT set_config('invoke.autor', '', true)")
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.RaiseException, match="necesita autor"):
        cur.execute("DELETE FROM invoke.estudio_tipo_numero WHERE estudio_id = %s AND tipo = 'corto'", (e["id"],))
    cur.execute("ROLLBACK TO SAVEPOINT s")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        cur.execute("INSERT INTO invoke.estudio_tipo_numero_cambio (estudio_id, tipo, accion, autor) VALUES (%s, 'x', 'habilita', 'yo')",
                    (e["id"],))


def test_r64_fijar_valida_lo_que_recibe(cur, esc):
    e = esc.estudio()
    adm = _admin(esc)
    with pytest.raises(ErrorHttp, match="inexistentes: marte"):
        telefonia.fijar_tipos_de_estudio(cur, adm, e["id"], ["fijo", "marte"])
    with pytest.raises(ErrorHttp, match="al menos un tipo"):
        telefonia.fijar_tipos_de_estudio(cur, adm, e["id"], [])


def test_r64_rutas_por_rol(conn, esc, auth_dev):
    cur = conn.cursor()
    e = esc.estudio()
    adm, sup = _admin(esc), esc.usuario("Sup", roles=("supervisor",))
    estado, r = _pedir("GET", f"/api/estudios/{e['id']}/tipos-numero", sup.uid)
    assert estado == 200 and {t["clave"] for t in r["tipos"] if t["habilitado"]} == NACIONALES
    # P-C64b: habilitar un destino caro lo decide el administrador.
    assert _pedir("PUT", f"/api/estudios/{e['id']}/tipos-numero", sup.uid, {"tipos": ["fijo"]})[0] == 403
    estado, r = _pedir("PUT", f"/api/estudios/{e['id']}/tipos-numero", adm.uid, {"tipos": ["fijo", "int_ar"]})
    assert estado == 200 and _habilitados(cur, e["id"]) == {"fijo", "int_ar"}
    estado, r = _pedir("GET", "/api/regla-telefono", adm.uid, query={"estudio": str(e["id"])})
    assert estado == 200 and [t["clave"] for t in r["tipos"]] == ["fijo", "int_ar"]
    assert _pedir("GET", "/api/regla-telefono", adm.uid, query={"estudio": "x"})[0] == 400


# ───────────────────────────── C67 ─────────────────────────────

import datetime as dt  # noqa: E402
import os  # noqa: E402
import uuid  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from invoke.servicios import estudios, tablero  # noqa: E402

MVD = ZoneInfo("America/Montevideo")
MARTES, SABADO, DOMINGO = dt.date(2026, 11, 10), dt.date(2026, 11, 14), dt.date(2026, 11, 15)


def _local(dia, hh, mm=0):
    return dt.datetime(dia.year, dia.month, dia.day, hh, mm, tzinfo=MVD)


def _franjas(cur, e, filas):
    """Escribe las franjas a mano: (tipo_dia, nombre, desde, hasta)."""
    cur.execute("DELETE FROM invoke.franja WHERE estudio_id = %s", (e["id"],))
    for t, n, d, h in filas:
        cur.execute("INSERT INTO invoke.franja (estudio_id, tipo_dia, nombre, desde, hasta) VALUES (%s, %s, %s, %s, %s)",
                    (e["id"], t, n, d, h))


def _franja_de(cur, e, t):
    return db.uno(cur, "SELECT invoke.franja_de(%s, %s) AS f", (e["id"], t))["f"]


def _ev(cur, e, tipo, t, **k):
    cols = {"tipo": tipo, "estudio_id": e["id"], "ocurrido_en": t, "registrado_en": t, **k}
    if "datos" in cols:
        cols["datos"] = db.Jsonb(cols["datos"])
    cur.execute(f"INSERT INTO invoke.evento ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", tuple(cols.values()))


def _llamada(cur, e, caso, quien, t, codigo, encuesta=None):
    """Un intento con fecha: originada, (conectada), finalizada y su disposición."""
    lid = str(uuid.uuid4())
    _ev(cur, e, "llamada_originada", t, caso_id=caso["id"], llamada_id=lid, participante_id=quien.participante_id,
        datos={"tipo": "encuesta", "numero": caso["numero"], "modo": "preview", "telefono_id": caso["telefono_id"]})
    t1 = t + dt.timedelta(seconds=20)
    if codigo == 4:
        _ev(cur, e, "llamada_conectada", t1, caso_id=caso["id"], llamada_id=lid, participante_id=quien.participante_id)
    _ev(cur, e, "llamada_finalizada", t1 + dt.timedelta(minutes=3), caso_id=caso["id"], llamada_id=lid,
        participante_id=quien.participante_id, datos={"causa": 16})
    _ev(cur, e, "disposicion_telefono", t1 + dt.timedelta(minutes=3, seconds=5), caso_id=caso["id"], llamada_id=lid,
        participante_id=quien.participante_id, datos={"codigo": codigo})
    if encuesta:
        _ev(cur, e, "disposicion_encuesta", t1 + dt.timedelta(minutes=3, seconds=6), caso_id=caso["id"], llamada_id=lid,
            participante_id=quien.participante_id, datos={"codigo": encuesta, "origen": "encuestador"})


def _lo_que_se_publica(c, e):
    """Todo lo que un reporte o el tablero muestran de un estudio, y lo que el reintento decide."""
    q = lambda sql, *p: c.execute(sql, p).fetchall()  # noqa: E731
    return {
        "cdr": q("SELECT * FROM invoke.cdr_compat WHERE campana = %s ORDER BY uniqueid", e["codigo"]),
        "franja_de": q("SELECT llamada_id, invoke.franja_de(estudio_id, originada_en) AS f FROM invoke.llamada "
                       "WHERE estudio_id = %s ORDER BY llamada_id", e["id"]),
        "tablero": q("SELECT * FROM invoke.tablero_calcular(%s, %s, %s) ORDER BY dia, franja", e["id"], MARTES, DOMINGO),
        "tasa": [q("SELECT * FROM invoke.tasa_contacto_observada(%s, %s, %s)", e["id"], f, _local(MARTES, 0))
                 for f in (None, "manana", "tarde")],
        "proximo": [q("SELECT invoke.calcular_proximo_intento(%s, %s, %s, %s, %s) AS t", e["id"], _local(d, h), v, p,
                      db.Jsonb(x)) for d in (MARTES, SABADO, DOMINGO) for h in (8, 12, 17, 22)
                    for v in ("misma", "rotar", "cualquiera") for p in (None, "manana", "tarde")
                    for x in ({}, {"tarde": 3})],
        "cierre": [q("SELECT invoke.cierre_de_operacion(%s, %s) AS t", e["id"], _local(d, h))
                   for d in (MARTES, SABADO, DOMINGO) for h in (10, 22)],
        "casos": q("SELECT caso_id, intentos, intentos_por_franja, ultima_franja, disponible_desde, estado "
                   "FROM invoke.caso_estado WHERE estudio_id = %s ORDER BY caso_id", e["id"]),
    }


def test_r67_6_la_migracion_no_mueve_ningun_reporte():
    """Una base en 0033 con un estudio en curso (franjas manana y tarde, llamadas un martes, un sábado y
    un domingo, también fuera de franja): después de la 0034 todo lo que se publica da lo mismo."""
    from migrar import migraciones
    from psycopg.rows import dict_row

    from tests.conftest import Escenario

    admin = os.environ["INVOKE_TEST_DSN"]
    nombre = f"invoke_c67_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre
    try:
        todas = migraciones()
        m34 = next(r for r in todas if r.name.startswith("0034"))
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in todas:
                if r.name < m34.name:
                    c.execute(r.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as cur:
                cur.execute("SET ROLE invoke_app")
                esc = Escenario(cur)
                e = esc.estudio(franjas=(("manana", "09:00", "16:30"), ("tarde", "16:30", "21:00")),
                                zona_horaria="America/Montevideo", tope_intentos_franja=3)
                a = esc.usuario("Ana")
                casos = [esc.caso(e) for _ in range(5)]
                for i, (dia, hh) in enumerate((d, h) for d in (MARTES, SABADO, DOMINGO) for h in (10, 18, 22)):
                    # Las completas cierran su caso: cada una con el suyo; los demás intentos se repiten.
                    caso = esc.caso(e) if i % 3 == 1 else casos[i % len(casos)]
                    _llamada(cur, e, caso, a, _local(dia, hh, i), (6, 4, 3)[i % 3], encuesta=(3 if i % 3 == 1 else None))
            c.commit()
            antes = _lo_que_se_publica(c, e)
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(m34.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            despues = _lo_que_se_publica(c, e)
            for caso_id in (r["caso_id"] for r in antes["casos"]):
                c.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso_id,))
            reconstruido = _lo_que_se_publica(c, e)["casos"]
            franjas = c.execute("SELECT tipo_dia, nombre, desde::text, hasta::text FROM invoke.franja WHERE estudio_id = %s "
                                "ORDER BY tipo_dia, desde", (e["id"],)).fetchall()
        assert any(r["intentos_manana"] or r["intentos_tarde"] for r in antes["cdr"]), "el escenario cuenta por franja"
        for k in antes:
            assert despues[k] == antes[k], k
        assert reconstruido == antes["casos"]
        assert [(f["tipo_dia"], f["nombre"], f["desde"], f["hasta"]) for f in franjas] == [
            (t, n, d, h) for t in ("domingo", "sabado", "semana") for n, d, h in (("manana", "09:00:00", "16:30:00"),
                                                                                  ("tarde", "16:30:00", "21:00:00"))]
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')


def test_r67_1_una_franja_sin_tipo_de_dia_vale_para_los_tres(cur, esc):
    e = esc.estudio(franjas=(("todo", "00:00", "23:59:59"),))
    assert {(f["tipo_dia"], f["nombre"]) for f in estudios.obtener(cur, e["id"])["franjas"]} == \
        {("semana", "todo"), ("sabado", "todo"), ("domingo", "todo")}
    # Los valores por defecto de un estudio nuevo, también.
    nuevo = db.uno(cur, "INSERT INTO invoke.estudio (codigo, nombre) VALUES ('C67N', 'nuevo') RETURNING id")
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.franja WHERE estudio_id = %s", (nuevo["id"],))["n"] == 6


def test_r67_2_la_franja_sale_del_tipo_de_dia(cur, esc):
    e = esc.estudio(zona_horaria="America/Montevideo")
    _franjas(cur, e, [("semana", "manana", "09:00", "13:00"), ("semana", "tarde", "18:00", "21:00"),
                      ("domingo", "tarde", "17:00", "20:00"), ("domingo", "tarde domingo", "20:00", "22:00")])
    miercoles = MARTES + dt.timedelta(days=1)
    assert _franja_de(cur, e, _local(miercoles, 19)) == "tarde"
    assert _franja_de(cur, e, _local(miercoles, 17, 30)) is None
    assert _franja_de(cur, e, _local(DOMINGO, 17, 30)) == "tarde"
    assert _franja_de(cur, e, _local(DOMINGO, 21)) == "tarde domingo"
    assert _franja_de(cur, e, _local(DOMINGO, 10)) is None, "el domingo no tiene mañana"
    assert _franja_de(cur, e, _local(SABADO, 19)) is None, "el sábado no tiene franjas"


def test_r67_2_una_llamada_del_domingo_queda_con_la_franja_del_domingo(cur, esc):
    e = esc.estudio(zona_horaria="America/Montevideo")
    _franjas(cur, e, [("semana", "noche", "18:00", "21:00"), ("domingo", "noche domingo", "18:00", "21:00")])
    a = esc.usuario()
    c = esc.caso(e)
    _llamada(cur, e, c, a, _local(DOMINGO, 19), 6)
    ce = esc.caso_estado(c["id"])
    assert (ce["ultima_franja"], ce["intentos_por_franja"]) == ("noche domingo", {"noche domingo": 1})


def test_r67_3_sin_franjas_de_domingo_el_reintento_nunca_cae_en_domingo(cur, esc):
    e = esc.estudio(zona_horaria="America/Montevideo", tope_intentos_franja=50)
    _franjas(cur, e, [(t, n, d, h) for t in ("semana", "sabado") for n, d, h in (("manana", "09:00", "13:00"),
                                                                              ("tarde", "16:00", "21:00"))])
    vistos = set()
    for dia in (SABADO - dt.timedelta(days=1), SABADO, DOMINGO):
        for hh in range(0, 24, 2):
            for ventana, previa in (("cualquiera", None), ("misma", "manana"), ("rotar", "tarde"), ("rotar", "manana")):
                t = db.uno(cur, "SELECT invoke.calcular_proximo_intento(%s, %s, %s, %s, '{}') AS t",
                           (e["id"], _local(dia, hh), ventana, previa))["t"]
                local = t.astimezone(MVD)
                assert local.isoweekday() != 7, (dia, hh, ventana, previa, local)
                vistos.add(local.isoweekday())
    assert 6 in vistos and 1 in vistos, "el sábado y el lunes sí"
    # Del sábado a la noche, al lunes a las 9.
    t = db.uno(cur, "SELECT invoke.calcular_proximo_intento(%s, %s, 'cualquiera', NULL, '{}') AS t",
               (e["id"], _local(SABADO, 22)))["t"]
    assert t == _local(DOMINGO + dt.timedelta(days=1), 9)


def test_r67_3_el_dia_de_operacion_cierra_con_la_ultima_franja_de_ese_dia(cur, esc):
    e = esc.estudio(zona_horaria="America/Montevideo")
    _franjas(cur, e, [("semana", "tarde", "16:00", "21:00"), ("sabado", "manana", "09:00", "13:00")])
    cierre = lambda t: db.uno(cur, "SELECT invoke.cierre_de_operacion(%s, %s) AS t", (e["id"], t))["t"]  # noqa: E731
    assert cierre(_local(MARTES, 10)) == _local(MARTES, 21)
    assert cierre(_local(SABADO, 10)) == _local(SABADO, 13)
    # Sin franjas de domingo, el domingo cierra con la última del estudio, como antes de C67.
    assert cierre(_local(DOMINGO, 10)) == _local(DOMINGO, 21)


def test_r67_4_con_una_llamada_las_franjas_quedan_fijas(cur, esc):
    e = esc.estudio(zona_horaria="America/Montevideo")
    adm = esc.usuario("Adm", roles=("administrador",))
    sin = estudios.obtener(cur, e["id"])
    assert sin["franjas_fijas_desde"] is None
    # R67.5: mientras no hay llamadas, se editan.
    r = estudios.actualizar(cur, e["id"], {"franjas": [{"tipo_dia": "semana", "nombre": "tarde", "desde": "16:00", "hasta": "21:00"},
                                                       {"tipo_dia": "domingo", "nombre": "tarde domingo", "desde": "17:00", "hasta": "20:00"}]},
                            adm.uid)
    assert [(f["tipo_dia"], f["nombre"]) for f in r["franjas"]] == [("semana", "tarde"), ("domingo", "tarde domingo")]
    a = esc.usuario()
    _llamada(cur, e, esc.caso(e), a, _local(MARTES, 17), 6)
    con = estudios.obtener(cur, e["id"])
    assert con["franjas_fijas_desde"] == _local(MARTES, 17)
    # Guardar los parámetros con las mismas franjas (la pantalla siempre las manda) no las toca.
    mismas = [{"tipo_dia": f["tipo_dia"], "nombre": f["nombre"], "desde": str(f["desde"])[:5], "hasta": str(f["hasta"])[:5]}
              for f in con["franjas"]]
    r = estudios.actualizar(cur, e["id"], {"franjas": mismas, "objetivo_completas": 77}, adm.uid)
    assert r["objetivo_completas"] == 77
    with pytest.raises(ErrorHttp) as err:
        estudios.actualizar(cur, e["id"], {"franjas": mismas[:1]}, adm.uid)
    assert err.value.estado == 409
    assert err.value.mensaje == ("Las franjas de este estudio ya no se pueden cambiar: quedaron fijas con la primera llamada "
                                 "(10/11/2026 17:00). Cambiarlas movería sus reportes, que se calculan con las franjas del estudio.")
    # Y la base, aunque alguien escriba la tabla a mano.
    for sql in ("UPDATE invoke.franja SET hasta = '22:00' WHERE estudio_id = %s",
                "DELETE FROM invoke.franja WHERE estudio_id = %s",
                "INSERT INTO invoke.franja (estudio_id, nombre, desde, hasta) VALUES (%s, 'otra', '08:00', '09:00')"):
        cur.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.CheckViolation, match="quedaron fijas con la primera llamada \\(10/11/2026 17:00\\)"):
            cur.execute(sql, (e["id"],))
        cur.execute("ROLLBACK TO SAVEPOINT s")


def test_r67_4_las_franjas_se_validan(cur, esc):
    e = esc.estudio()
    adm = esc.usuario("Adm", roles=("administrador",))
    for franjas, texto in (([{"tipo_dia": "feriado", "nombre": "x", "desde": "09:00", "hasta": "10:00"}], "tipo de día inválido"),
                           ([{"tipo_dia": "semana", "nombre": "x", "desde": "10:00", "hasta": "09:00"}], "termina antes de empezar"),
                           ([{"tipo_dia": "semana", "nombre": "x", "desde": "09:00", "hasta": "10:00"},
                             {"tipo_dia": "semana", "nombre": "x", "desde": "11:00", "hasta": "12:00"}], "dos veces en semana")):
        with pytest.raises(ErrorHttp, match=texto):
            estudios.actualizar(cur, e["id"], {"franjas": franjas}, adm.uid)


def test_r67_el_tablero_nombra_cada_franja_una_vez(cur, esc):
    e = esc.estudio()
    _franjas(cur, e, [("semana", "tarde", "16:00", "21:00"), ("domingo", "tarde", "17:00", "20:00"),
                      ("sabado", "manana", "09:00", "13:00")])
    assert tablero._franjas(cur, e["id"]) == ["manana", "tarde"]


# ───────────────────────────── C68 ─────────────────────────────

def _codigos_fin(cur, e):
    return [d["codigo"] for d in estudios.disposiciones_de_fin(cur, e["id"])["disposiciones"]]


def test_r68_3_la_lista_son_las_validas_como_fin_con_las_de_revision(cur, esc):
    e = esc.estudio()
    lista = estudios.disposiciones_de_fin(cur, e["id"])["disposiciones"]
    # Diccionario, «Nota de implementación»: 1 Disponible y 2 En Progreso son estados internos.
    # 5 Agendada (comportamiento 22) necesita la ventana de la agenda, que un cuestionario no tiene.
    assert [d["codigo"] for d in lista] == [3, 4, 6, 7, 8, 20, 21, 22, 50, 13, 14, 15, 16, 17, 18]
    # P-C68a: las de revisión (estados extendidos) entran, al final y marcadas.
    assert {d["codigo"] for d in lista if d["extendido"]} == {13, 14, 15, 16, 17, 18}
    assert next(d for d in lista if d["codigo"] == 20) == {
        "codigo": 20, "etiqueta": "Filtrada", "comportamiento": 21, "extendido": False, "pide_motivo": True}


def test_r68_3_la_base_rechaza_lo_que_la_lista_deja_afuera(cur, esc):
    """Lo que no se ofrece es lo que la base no aceptaría como fin de una entrevista."""
    e = esc.estudio()
    caso = esc.caso(e)
    for codigo in (1, 2):
        with pytest.raises(psycopg.errors.RaiseException, match="no es una disposición"):
            with cur.connection.transaction():
                db.evento(cur, "disposicion_encuesta", estudio_id=e["id"], caso_id=caso["id"],
                          llamada_id="00000000-0000-0000-0000-000000000068", datos={"codigo": codigo})


def test_r68_2_la_lista_es_de_la_version_del_estudio(cur, esc):
    # Una versión 2 del diccionario la carga una migración (el dueño de la base), no la aplicación.
    cur.execute("RESET ROLE")
    cur.execute("INSERT INTO invoke.version_documento VALUES ('diccionario', 2, '2026-12-01', 'prueba C68')")
    cur.execute("INSERT INTO invoke.version_diccionario (version) VALUES (2)")
    cur.execute("""INSERT INTO invoke.disposicion_encuesta
                     (version_diccionario, codigo, etiqueta, comportamiento, final, es_estado_interno, extendido,
                      simbolo, efecto_caso, activa_sustituto, visible_encuestador)
                   SELECT 2, codigo, CASE codigo WHEN 20 THEN 'Filtrada por la pregunta de control' ELSE etiqueta END,
                          comportamiento, final, es_estado_interno, extendido, simbolo, efecto_caso, activa_sustituto,
                          visible_encuestador
                   FROM invoke.disposicion_encuesta WHERE version_diccionario = 1 AND codigo <> 50""")
    viejo, nuevo = esc.estudio(), esc.estudio()
    # Como si se hubiera activado con la versión 2 (una vez activo, la versión ya no cambia).
    cur.execute("SET session_replication_role = replica")
    cur.execute("UPDATE invoke.estudio SET version_diccionario = 2 WHERE id = %s", (nuevo["id"],))
    cur.execute("SET session_replication_role = origin")
    cur.execute("SET ROLE invoke_app")
    etiqueta = lambda e: {d["codigo"]: d["etiqueta"] for d in estudios.disposiciones_de_fin(cur, e["id"])["disposiciones"]}  # noqa: E731
    assert etiqueta(viejo)[20] == "Filtrada" and 50 in etiqueta(viejo)
    assert etiqueta(nuevo)[20] == "Filtrada por la pregunta de control" and 50 not in etiqueta(nuevo)
    assert estudios.disposiciones_de_fin(cur, nuevo["id"])["version"] == 2


def test_r68_ruta_por_rol(conn, esc, auth_dev):
    e = esc.estudio()
    inv, enc = esc.usuario("Inv", roles=("investigador",)), esc.usuario("Enc", roles=("encuestador",))
    estado, r = _pedir("GET", f"/api/estudios/{e['id']}/disposiciones-fin", inv.uid)
    assert estado == 200 and r["version"] == 1 and r["disposiciones"][0]["codigo"] == 3
    assert _pedir("GET", f"/api/estudios/{e['id']}/disposiciones-fin", enc.uid)[0] == 403
    assert _pedir("GET", "/api/estudios/999999/disposiciones-fin", inv.uid)[0] == 404


# ───────────────────────────── C66 ─────────────────────────────
# El servidor ya hacía todo (spec: «casi todo está hecho»); estos tests fijan lo que el botón usa.

def _dos_estudios(cur, esc):
    e1, e2 = esc.estudio(), esc.estudio()
    a = esc.usuario()
    for e in (e1, e2):
        cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s)", (e["id"], a.uid))
    return e1, e2, a


def _eventos_de(cur, a, desde):
    return db.todos(cur, """SELECT tipo, estudio_id, datos FROM invoke.evento
                            WHERE participante_id = %s AND id > %s AND tipo IN ('sesion_finalizada', 'sesion_iniciada', 'caso_liberado')
                            ORDER BY id""", (a.participante_id, desde))


def _ultimo_id(cur):
    return db.uno(cur, "SELECT coalesce(max(id), 0) AS m FROM invoke.evento")["m"]


def test_r66_1_los_estudios_son_los_mismos_que_al_entrar(cur, esc):
    e1, e2, a = _dos_estudios(cur, esc)
    estacion.iniciar_sesion(cur, a, e1["id"])
    assert {e["id"] for e in estacion.estudios_disponibles(cur, a)} == {e1["id"], e2["id"]}


def test_r66_4_en_pausa_el_cambio_es_directo_y_deja_su_rastro(cur, esc):
    e1, e2, a = _dos_estudios(cur, esc)
    antes = estacion.iniciar_sesion(cur, a, e1["id"])
    assert esc.estado(a)["estado"] == "pausa"
    desde = _ultimo_id(cur)
    nueva = estacion.iniciar_sesion(cur, a, e2["id"])
    ev = _eventos_de(cur, a, desde)
    assert [(x["tipo"], x["estudio_id"]) for x in ev] == [("sesion_finalizada", e1["id"]), ("sesion_iniciada", e2["id"])]
    assert ev[0]["datos"]["motivo"] == "nueva_sesion" and ev[0]["datos"]["sesion_id"] == antes["sesion_id"]
    assert ev[1]["datos"]["sesion_id"] == nueva["sesion_id"] != antes["sesion_id"]
    assert esc.estado(a)["estudio_id"] == e2["id"]


def test_r66_3_el_caso_en_mano_vuelve_a_la_cola(cur, esc):
    e1, e2, a = _dos_estudios(cur, esc)
    esc.sesion(a, e1)
    caso = esc.caso(e1)
    assert estacion.siguiente_caso(cur, a)["id"] == caso["id"]
    desde = _ultimo_id(cur)
    estacion.iniciar_sesion(cur, a, e2["id"])
    ev = _eventos_de(cur, a, desde)
    assert [x["tipo"] for x in ev] == ["caso_liberado", "sesion_finalizada", "sesion_iniciada"]
    assert ev[1]["datos"]["motivo"] == "nueva_sesion" and ev[1]["datos"]["caso_devuelto"] == caso["id"]
    assert esc.caso_estado(caso["id"])["asignado_a"] is None


def test_r66_5_un_caso_sin_clasificar_no_deja_cambiar(cur, esc):
    e1, e2 = esc.estudio(modo_discado="power"), esc.estudio()
    a = esc.usuario()
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s), (%s, %s)", (e1["id"], a.uid, e2["id"], a.uid))
    esc.sesion(a, e1)
    caso = esc.caso(e1)
    ll = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 1)", (e1["id"],))[0]["llamada_id"]
    assert db.uno(cur, "SELECT invoke.tomar_participante_para(%s) AS p", (ll,))["p"] == a.participante_id
    desde = _ultimo_id(cur)
    with pytest.raises(ErrorHttp, match=f"tenés el caso {caso['id']} de {e1['codigo']} sin clasificar"):
        estacion.iniciar_sesion(cur, a, e2["id"])
    assert _eventos_de(cur, a, desde) == [] and esc.estado(a)["estudio_id"] == e1["id"]
