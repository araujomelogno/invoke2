"""C104 (specs/INVOKE 2 — C104 liquidación de los encuestadores.md).

Un test por criterio de aceptación, con el número del requisito y los ejemplos de la especificación (Ana, noviembre y
diciembre), con montos exactos en Decimal. Lo que es regla vive en la base (migración 0049); la administración le
pregunta. La parte del navegador está en tests/js/c104.test.mjs. Secciones por requisito.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
from decimal import Decimal

import psycopg
import pytest

from invoke import db
from invoke.dominio import auditoria as dom

RAIZ = pathlib.Path(__file__).resolve().parent.parent
M0049 = next((RAIZ / "db" / "migrations").glob("0049_*.sql"))
ZONA = "America/Montevideo"


# ─────────────────────────── ayudas ───────────────────────────

def _admin(esc, nombre="Adm"):
    return esc.usuario(nombre, roles=("administrador",))


def _hoy(cur, zona=ZONA) -> dt.date:
    return db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date AS d", (zona,))["d"]


def _como_superusuario(cur):
    """RESET ROLE dentro de un bloque: la fixture trabaja como invoke_app."""
    class _Ctx:
        def __enter__(self):
            cur.execute("RESET ROLE")

        def __exit__(self, *_):
            cur.execute("SET ROLE invoke_app")
    return _Ctx()


def _valor(cur, u, estudio, desde, valor, calificado=False, zona=ZONA):
    return db.uno(cur, "SELECT invoke.configurar_valor_estudio(%s, %s, %s, %s, %s, %s) AS id",
                  (u.uid, estudio["id"], desde, Decimal(str(valor)), calificado, zona))["id"]


def _condicion(cur, u, quien, desde, condicion, antiguedad=0, idiomas=0, zona=ZONA):
    return db.uno(cur, "SELECT invoke.configurar_condicion(%s, %s, %s, %s, %s, %s, %s) AS id",
                  (u.uid, quien.uid, desde, condicion, Decimal(str(antiguedad)), Decimal(str(idiomas)), zona))["id"]


def _parametros(cur, u, desde, jornal, calificado, semana_min, finde_min, zona=ZONA):
    return db.uno(cur, "SELECT invoke.configurar_parametros(%s, %s, %s, %s, %s, %s, %s) AS id",
                  (u.uid, desde, Decimal(str(jornal)), Decimal(str(calificado)), semana_min, finde_min, zona))["id"]


def _historial(cur, u, ambito, clave, zona=ZONA):
    return db.uno(cur, "SELECT invoke.liquidacion_historial(%s, %s, %s, %s) AS h", (u.uid, ambito, clave, zona))["h"]


def _eventos(cur, ambito=None):
    return db.todos(cur, """SELECT estudio_id, caso_id, llamada_id, participante_id, autor, datos FROM invoke.evento
                            WHERE tipo = 'liquidacion_configurada' AND (%s::text IS NULL OR datos ->> 'ambito' = %s)
                            ORDER BY id""", (ambito, ambito))


def _fila(cur, tabla, vigencia_id):
    """La fila guardada, leída como el dueño (invoke_app no tiene SELECT sobre las vigencias)."""
    with _como_superusuario(cur):
        return db.uno(cur, f"SELECT * FROM invoke.{tabla} WHERE id = %s", (vigencia_id,))


def _sin_participante(cur, nombre, roles):
    """Un usuario que no encuesta (investigación, o administración sin puesto): sin participante."""
    from invoke.enrutador import Usuario

    uid = f"uid-{nombre.lower()}-{dt.datetime.now().timestamp():.6f}"
    cur.execute("INSERT INTO invoke.usuario (uid, email, nombre, roles) VALUES (%s, %s, %s, %s)",
                (uid, f"{uid}@equipos.test", nombre, list(roles)))
    return Usuario(uid, f"{uid}@equipos.test", nombre, list(roles), None)


def _condicion_del_dia(cur, uid, dia):
    """La vigente un día, con la regla de R104.1 (la de mayor desde <= día; con el mismo desde, la de mayor id)."""
    with _como_superusuario(cur):
        return db.uno(cur, """SELECT condicion, pct_antiguedad, pct_idiomas FROM invoke.liquidacion_condicion
                              WHERE usuario_uid = %s AND desde <= %s ORDER BY desde DESC, id DESC LIMIT 1""", (uid, dia))


@pytest.fixture
def api(monkeypatch):
    """Una ruta de invoke/api.py con el usuario de desarrollo: (estado, cuerpo)."""
    from invoke import api as rutas
    from invoke.enrutador import Peticion

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")

    def llamar(u, metodo, ruta, cuerpo=None):
        r = rutas.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                                     {"X-Dev-Uid": u.uid}))
        return r.estado, json.loads(r.cuerpo or b"null")
    return llamar


def cargar_ejemplo_de_ana(cur, esc, desde, b_calificado=False):
    """El ejemplo del pedido: Ana es fija, con 10 % de antigüedad y 5 % de idiomas; jornal mínimo $1.200 (calificado
    $1.500); horas mínimas 4 h de semana y 3 h de fin de semana; el estudio A vale $200 por caso y el B, $150."""
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    a, b = esc.estudio(codigo="A" + desde.strftime("%y%m%d")), esc.estudio(codigo="B" + desde.strftime("%y%m%d"))
    _parametros(cur, adm, desde, "1200", "1500", 4 * 60, 3 * 60)
    _condicion(cur, adm, ana, desde, "fijo", "10", "5")
    _valor(cur, adm, a, desde, "200", False)
    _valor(cur, adm, b, desde, "150", b_calificado)
    return {"adm": adm, "ana": ana, "a": a, "b": b}


# ═════════════════════════════ R104.1 configuración con vigencia ═════════════════════════════

@pytest.mark.usefixtures("dsn_base")
def test_r104_1_vigente_e_historial_estudio(cur, esc):
    """Cada pantalla muestra el valor vigente y el historial (desde, valor, quién); cada cambio queda como hecho."""
    adm = _admin(esc)
    e = esc.estudio()
    hoy = _hoy(cur)
    primero = hoy.replace(day=1) if hoy.day > 1 else hoy - dt.timedelta(days=3)
    v1 = _valor(cur, adm, e, primero, "180")             # la carga inicial, antes de la primera: puede ser pasada
    v2 = _valor(cur, adm, e, hoy, "200", calificado=True)
    h = _historial(cur, adm, "estudio", str(e["id"]))
    assert h["hoy"] == hoy.isoformat() and h["primera"] == primero.isoformat() and h["codigo"] == e["codigo"]
    assert h["vigente"]["id"] == v2 and Decimal(str(h["vigente"]["valor_caso"])) == Decimal("200.00")
    assert h["vigente"]["calificado"] is True and h["vigente"]["desde"] == hoy.isoformat()
    assert [(x["id"], x["desde"], x["estado"], x["quien"]) for x in h["historial"]] == [
        (v2, hoy.isoformat(), "vigente", adm.nombre), (v1, primero.isoformat(), "anterior", adm.nombre)]
    assert Decimal(str(h["historial"][1]["valor_caso"])) == Decimal("180.00")
    assert _fila(cur, "liquidacion_valor_estudio", v1)["valor_caso"] == Decimal("180")
    # Cada carga deja liquidacion_configurada con el ámbito, la vigencia, el desde y quién, del estudio y sin montos.
    evs = _eventos(cur, "estudio")
    assert [(x["estudio_id"], x["participante_id"], x["caso_id"], x["autor"], x["datos"]) for x in evs] == [
        (e["id"], None, None, adm.uid, {"ambito": "estudio", "vigencia_id": v1, "desde": primero.isoformat()}),
        (e["id"], None, None, adm.uid, {"ambito": "estudio", "vigencia_id": v2, "desde": hoy.isoformat()})]
    # En la auditoría del estudio, en palabras y sin el monto.
    texto = dom.describir({"tipo": "liquidacion_configurada", "datos": evs[1]["datos"]}, dom.Contexto())
    assert texto == f"Liquidación: valor del caso, nueva vigencia desde el {hoy.strftime('%d/%m/%Y')}"
    assert dom.CATEGORIAS["Liquidación"] == ("liquidacion_configurada",) and dom.grupo("liquidacion_configurada") == "operativo"


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_vigente_e_historial_encuestador(cur, esc):
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    hoy = _hoy(cur)
    v1 = _condicion(cur, adm, ana, hoy, "fijo", "10", "5")
    v2 = _condicion(cur, adm, ana, hoy + dt.timedelta(days=20), "variable", "10", "5")
    h = _historial(cur, adm, "encuestador", ana.uid)
    assert h["nombre"] == ana.nombre and h["participante_id"] == ana.participante_id
    assert h["vigente"]["id"] == v1 and h["vigente"]["condicion"] == "fijo"
    assert Decimal(str(h["vigente"]["pct_antiguedad"])) == Decimal("10") and Decimal(str(h["vigente"]["pct_idiomas"])) == Decimal("5")
    assert [(x["id"], x["estado"], x["condicion"], x["quien"]) for x in h["historial"]] == [
        (v2, "programada", "variable", adm.nombre), (v1, "vigente", "fijo", adm.nombre)]
    fila = _fila(cur, "liquidacion_condicion", v1)
    assert (fila["condicion"], fila["pct_antiguedad"], fila["pct_idiomas"], fila["creado_por"]) == (
        "fijo", Decimal("10"), Decimal("5"), adm.uid)
    # El hecho va con el participante del encuestador (no del estudio) y su uid; sin porcentajes.
    evs = _eventos(cur, "encuestador")
    assert [(x["estudio_id"], x["participante_id"], x["datos"]) for x in evs] == [
        (None, ana.participante_id, {"ambito": "encuestador", "vigencia_id": v1, "desde": hoy.isoformat(), "uid": ana.uid}),
        (None, ana.participante_id, {"ambito": "encuestador", "vigencia_id": v2,
                                     "desde": (hoy + dt.timedelta(days=20)).isoformat(), "uid": ana.uid})]
    texto = dom.describir({"tipo": "liquidacion_configurada", "datos": evs[0]["datos"], "encuestador": "Ana Pérez"},
                          dom.Contexto())
    assert texto == f"Liquidación: condición de Ana Pérez, nueva vigencia desde el {hoy.strftime('%d/%m/%Y')}"


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_vigente_e_historial_sistema(cur, esc):
    adm = _admin(esc)
    hoy = _hoy(cur)
    v = _parametros(cur, adm, hoy, "1200", "1500", 240, 180)
    h = _historial(cur, adm, "sistema", None)
    assert h["vigente"]["id"] == v and h["historial"][0]["estado"] == "vigente" and h["historial"][0]["quien"] == adm.nombre
    fila = _fila(cur, "liquidacion_parametros", v)
    assert (fila["jornal_minimo"], fila["jornal_calificado"], fila["minimo_semana_min"], fila["minimo_finde_min"]) == (
        Decimal("1200"), Decimal("1500"), 240, 180)
    (ev,) = _eventos(cur, "sistema")
    assert (ev["estudio_id"], ev["participante_id"], ev["datos"]) == (
        None, None, {"ambito": "sistema", "vigencia_id": v, "desde": hoy.isoformat()})
    assert dom.describir({"tipo": "liquidacion_configurada", "datos": ev["datos"]}, dom.Contexto()) == (
        f"Liquidación: parámetros del sistema, nueva vigencia desde el {hoy.strftime('%d/%m/%Y')}")


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_valores_del_ejemplo_de_ana(cur, esc):
    """El ejemplo de la regla de cálculo, cargado con vigencia: cada día del ejemplo ve esos valores, exactos."""
    hoy = _hoy(cur)
    lunes = hoy + dt.timedelta(days=7 - hoy.weekday())          # el lunes que viene
    x = cargar_ejemplo_de_ana(cur, esc, lunes, b_calificado=True)
    for dia in (lunes, lunes + dt.timedelta(days=1), lunes + dt.timedelta(days=5), lunes + dt.timedelta(days=6)):
        assert _condicion_del_dia(cur, x["ana"].uid, dia) == {
            "condicion": "fijo", "pct_antiguedad": Decimal("10"), "pct_idiomas": Decimal("5")}
    assert _condicion_del_dia(cur, x["ana"].uid, lunes - dt.timedelta(days=1)) is None
    a = _historial(cur, x["adm"], "estudio", str(x["a"]["id"]))["historial"][0]
    b = _historial(cur, x["adm"], "estudio", str(x["b"]["id"]))["historial"][0]
    s = _historial(cur, x["adm"], "sistema", None)["historial"][0]
    assert (Decimal(str(a["valor_caso"])), a["calificado"]) == (Decimal("200"), False)
    assert (Decimal(str(b["valor_caso"])), b["calificado"]) == (Decimal("150"), True)
    assert (Decimal(str(s["jornal_minimo"])), Decimal(str(s["jornal_calificado"])), s["minimo_semana_min"],
            s["minimo_finde_min"]) == (Decimal("1200"), Decimal("1500"), 240, 180)
    # Los sobreprecios se suman entre sí y se aplican al valor del caso: el lunes, (600 + 150) × 1,15 = $862,50.
    assert (Decimal(3 * 200 + 150) * (1 + (Decimal("10") + Decimal("5")) / 100)).quantize(Decimal("0.01")) == Decimal("862.50")


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_vigencia_hoy_o_futura(cur, esc):
    """Una vigencia nueva puede empezar hoy o en una fecha futura, con hoy en la zona que pasa Python (INVOKE_TZ).

    El borde de la medianoche: a las 23:30 en Montevideo ya es el día siguiente en UTC, así que hoy no es
    CURRENT_DATE. Se prueba con dos zonas cuyo día es siempre distinto (UTC+14 y UTC−12): la misma fecha es «hoy» en
    una y «ayer» en la otra."""
    adm = _admin(esc)
    e = esc.estudio()
    hoy = _hoy(cur)
    _valor(cur, adm, e, hoy - dt.timedelta(days=40), "100")          # la primera
    assert _valor(cur, adm, e, hoy, "200")                            # hoy, aceptada
    futura = _valor(cur, adm, e, hoy + dt.timedelta(days=30), "220")  # futura, aceptada y programada
    estados = {x["id"]: x["estado"] for x in _historial(cur, adm, "estudio", str(e["id"]))["historial"]}
    assert estados[futura] == "programada"
    with pytest.raises(psycopg.errors.RaiseException, match=re.escape(
            f"una vigencia nueva empieza hoy ({hoy.strftime('%d/%m/%Y')}) o después")), cur.connection.transaction():
        _valor(cur, adm, e, hoy - dt.timedelta(days=1), "210")
    # El hoy de la base es el de la zona del sistema.
    assert _historial(cur, adm, "estudio", str(e["id"]))["hoy"] == dt.datetime.now(
        __import__("zoneinfo").ZoneInfo(ZONA)).date().isoformat()
    oeste, este = "Etc/GMT+12", "Pacific/Kiritimati"
    hoy_oeste, hoy_este = _hoy(cur, oeste), _hoy(cur, este)
    assert hoy_oeste < hoy_este
    otro = esc.estudio()
    _valor(cur, adm, otro, hoy_oeste - dt.timedelta(days=40), "100", zona=oeste)
    with pytest.raises(psycopg.errors.RaiseException, match="empieza hoy"), cur.connection.transaction():
        _valor(cur, adm, otro, hoy_oeste, "200", zona=este)       # en UTC+14 ya es ayer
    assert _valor(cur, adm, otro, hoy_oeste, "200", zona=oeste)   # en UTC−12 es hoy


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_carga_inicial_antes_de_la_primera(cur, esc):
    """La carga del despliegue: sin vigencias, puede empezar el primer día del mes que se quiere liquidar. Una anterior
    a la primera solo llena días que nunca tuvieron valor; una pasada posterior a la primera no (DI-248)."""
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    hoy = _hoy(cur)
    inicio_mes = hoy.replace(day=1)
    assert _parametros(cur, adm, inicio_mes, "1200", "1500", 240, 180)
    primera = _condicion(cur, adm, ana, hoy - dt.timedelta(days=5), "fijo", "10", "5")
    antes = _condicion(cur, adm, ana, hoy - dt.timedelta(days=10), "variable")
    with pytest.raises(psycopg.errors.RaiseException, match="empieza hoy"), cur.connection.transaction():
        _condicion(cur, adm, ana, hoy - dt.timedelta(days=3), "variable")
    estados = {x["id"]: x["estado"] for x in _historial(cur, adm, "encuestador", ana.uid)["historial"]}
    assert estados == {primera: "vigente", antes: "anterior"}
    # La anterior cubre solo hasta el día previo a la primera.
    assert _condicion_del_dia(cur, ana.uid, hoy - dt.timedelta(days=10))["condicion"] == "variable"
    assert _condicion_del_dia(cur, ana.uid, hoy - dt.timedelta(days=6))["condicion"] == "variable"
    assert _condicion_del_dia(cur, ana.uid, hoy - dt.timedelta(days=5))["condicion"] == "fijo"
    assert _condicion_del_dia(cur, ana.uid, hoy - dt.timedelta(days=11)) is None


def _cerrar_a_mano(cur, mes, cierre_id=1, reabrir=False):
    """Un mes cerrado (o reabierto) como lo cuenta la base: por los hechos liquidacion_cerrada y liquidacion_reabierta.
    Hasta que existan sus tipos, se insertan como el dueño sin el CHECK de tipos, dentro de la transacción del test."""
    with _como_superusuario(cur):
        cur.execute("ALTER TABLE invoke.evento DROP CONSTRAINT IF EXISTS evento_tipo_check")
        db.evento(cur, "liquidacion_reabierta" if reabrir else "liquidacion_cerrada", autor="sistema",
                  datos={"mes": mes.isoformat(), "cierre_id": cierre_id})


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_no_en_mes_cerrado(cur, esc):
    """Una vigencia nueva no empieza en un día de un mes cerrado, aunque sea la primera (la carga inicial). Reabierto
    el mes, vuelve a valer."""
    adm = _admin(esc)
    e = esc.estudio()
    hoy = _hoy(cur)
    mes_pasado = (hoy.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
    ultimo_dia = hoy.replace(day=1) - dt.timedelta(days=1)
    _cerrar_a_mano(cur, mes_pasado)
    assert db.uno(cur, "SELECT invoke.liquidacion_historial(%s, 'sistema', NULL, %s) ->> 'ultimo_cerrado' AS m",
                  (adm.uid, ZONA))["m"] == mes_pasado.isoformat()
    for desde in (ultimo_dia, mes_pasado):
        with pytest.raises(psycopg.errors.RaiseException, match=re.escape(
                f"{desde.strftime('%d/%m/%Y')} cae en un mes cerrado")), cur.connection.transaction():
            _valor(cur, adm, e, desde, "200")
    assert _valor(cur, adm, e, hoy.replace(day=1), "200")       # el mes abierto, desde su primer día
    _cerrar_a_mano(cur, mes_pasado, reabrir=True)
    assert _valor(cur, adm, e, ultimo_dia, "190")                # antes de la primera, con el mes reabierto


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_misma_fecha_gana_la_ultima(cur, esc):
    """Una vigencia mal cargada no se borra: se carga otra con el mismo desde y gana la de mayor id; las dos quedan."""
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    desde = _hoy(cur) + dt.timedelta(days=10)
    vieja = _condicion(cur, adm, ana, desde, "fijo", "10", "0")
    nueva = _condicion(cur, adm, ana, desde, "fijo", "10", "5")
    h = _historial(cur, adm, "encuestador", ana.uid)
    assert [(x["id"], x["estado"]) for x in h["historial"]] == [(nueva, "programada"), (vieja, "corregida")]
    assert _condicion_del_dia(cur, ana.uid, desde)["pct_idiomas"] == Decimal("5")
    assert [x["datos"].get("corrige") for x in _eventos(cur, "encuestador")] == [None, vieja]


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_sin_condicion_cargada(cur, esc, api):
    """Un encuestador sin configurar se liquida como variable y sin sobreprecios, y la pantalla lo marca «Sin
    condición cargada». Una condición programada para después todavía no cuenta hoy."""
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    juan = esc.usuario("Juan", roles=("encuestador",))
    inv = _sin_participante(cur, "Inés", ("investigador",))
    _condicion(cur, adm, juan, _hoy(cur) + dt.timedelta(days=3), "fijo", "10", "5")
    filas = {x["usuario_uid"]: x for x in db.todos(cur, "SELECT * FROM invoke.liquidacion_condiciones(%s, %s)", (adm.uid, ZONA))}
    for quien in (ana, juan):
        f = filas[quien.uid]
        assert (f["condicion"], f["pct_antiguedad"], f["pct_idiomas"], f["desde"], f["configurada"]) == (
            "variable", Decimal("0"), Decimal("0"), None, False)
    assert inv.uid not in filas                    # sin participante: no encuesta, no se liquida
    assert _historial(cur, adm, "encuestador", ana.uid)["vigente"] is None
    estado, cuerpo = api(adm, "GET", "/api/liquidacion/condiciones")
    assert estado == 200
    assert {x["usuario_uid"]: x["configurada"] for x in cuerpo}[ana.uid] is False
    # Quien no encuesta no tiene condición.
    with pytest.raises(psycopg.errors.RaiseException, match="es de quien encuesta"), cur.connection.transaction():
        _condicion(cur, adm, inv, _hoy(cur), "fijo")


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_porcentajes_y_montos(cur, esc, api):
    """Los porcentajes van de 0 a 100 con hasta dos decimales; los montos, en pesos con dos decimales."""
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    e = esc.estudio()
    hoy = _hoy(cur)
    assert _condicion(cur, adm, ana, hoy, "fijo", "0", "100")
    assert _condicion(cur, adm, ana, hoy, "fijo", "12.25", "0.01")
    for mal in ("100.01", "-0.01", "10.555"):
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            _condicion(cur, adm, ana, hoy, "fijo", mal, "0")
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            _condicion(cur, adm, ana, hoy, "fijo", "0", mal)
    with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
        _condicion(cur, adm, ana, hoy, "mixto")
    v = _valor(cur, adm, e, hoy, "1200.5")
    assert _fila(cur, "liquidacion_valor_estudio", v)["valor_caso"] == Decimal("1200.50")
    assert _valor(cur, adm, e, hoy, "0")                       # un estudio de prueba vale 0
    for mal in ("1200.123", "-1"):
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            _valor(cur, adm, e, hoy, mal)
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            _parametros(cur, adm, hoy, mal, "1500", 240, 180)
    for mal in (-1, 1441):
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            _parametros(cur, adm, hoy, "1200", "1500", mal, 180)
    # Por la ruta, 400 con el texto (no el nombre de la restricción).
    ruta = f"/api/usuarios/{ana.uid}/liquidacion"
    for mal in ("100.01", "-0.01", "10.555", "diez", None):
        estado, cuerpo = api(adm, "POST", ruta, {"desde": hoy.isoformat(), "condicion": "fijo", "pct_antiguedad": mal, "pct_idiomas": 0})
        assert (estado, cuerpo["error"]) == (400, "los porcentajes van de 0 a 100, con hasta dos decimales"), mal
    estado, cuerpo = api(adm, "POST", ruta, {"desde": hoy.isoformat(), "condicion": "fijo", "pct_antiguedad": 10.555, "pct_idiomas": 0})
    assert estado == 400                                         # un float también: Decimal(str(10.555))
    estado, cuerpo = api(adm, "POST", f"/api/estudios/{e['id']}/liquidacion", {"desde": hoy.isoformat(), "valor_caso": "1200.123"})
    assert (estado, cuerpo["error"]) == (400, "los montos van en pesos, de 0 en adelante y con hasta dos decimales")
    estado, cuerpo = api(adm, "POST", "/api/liquidacion/parametros", {"desde": hoy.isoformat(), "jornal_minimo": "1200",
                                                                      "jornal_calificado": "1500", "minimo_semana_min": 1500,
                                                                      "minimo_finde_min": 180})
    assert (estado, cuerpo["error"]) == (400, "las horas mínimas van de 0:00 a 24:00")
    estado, cuerpo = api(adm, "POST", ruta, {"desde": hoy.isoformat(), "condicion": "mixto"})
    assert (estado, cuerpo["error"]) == (400, "la condición es fijo o variable")
    estado, cuerpo = api(adm, "POST", ruta, {"desde": "28/12/2026", "condicion": "fijo"})
    assert estado == 400 and "AAAA-MM-DD" in cuerpo["error"]


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_fijo_pasa_a_variable_el_15(cur, esc):
    """Caso borde del pedido: un fijo pasa a variable el día 15; del 1 al 14 tiene mínimo, del 15 en adelante no."""
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    hoy = _hoy(cur)
    mes = (hoy.replace(day=28) + dt.timedelta(days=4)).replace(day=1)          # el mes que viene
    _condicion(cur, adm, ana, mes, "fijo", "10", "5")
    _condicion(cur, adm, ana, mes.replace(day=15), "variable", "10", "5")
    for dia in range(1, 29):
        esperada = "fijo" if dia < 15 else "variable"
        assert _condicion_del_dia(cur, ana.uid, mes.replace(day=dia))["condicion"] == esperada, dia
    assert [x["estado"] for x in _historial(cur, adm, "encuestador", ana.uid)["historial"]] == ["programada", "programada"]


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_rutas_de_configuracion(cur, esc, api):
    """Las tres pantallas por la API: GET da el historial y POST agrega una vigencia y lo devuelve. La base decide la
    fecha: una pasada vuelve 409 con su texto. GET /api/estudios/{id} no trae el valor del caso."""
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    e = esc.estudio()
    hoy = _hoy(cur).isoformat()
    estado, h = api(adm, "GET", f"/api/estudios/{e['id']}/liquidacion")
    assert estado == 200 and h["vigente"] is None and h["historial"] == [] and h["hoy"] == hoy
    estado, h = api(adm, "POST", f"/api/estudios/{e['id']}/liquidacion",
                    {"desde": (_hoy(cur) - dt.timedelta(days=5)).isoformat(), "valor_caso": "200", "calificado": True})
    assert estado == 200 and Decimal(str(h["vigente"]["valor_caso"])) == Decimal("200") and h["vigente"]["calificado"] is True
    estado, h = api(adm, "POST", f"/api/estudios/{e['id']}/liquidacion",
                    {"desde": (_hoy(cur) - dt.timedelta(days=1)).isoformat(), "valor_caso": "150"})
    assert estado == 409 and "empieza hoy" in h["error"]
    assert api(adm, "POST", f"/api/estudios/{e['id']}/liquidacion", {"desde": hoy, "valor_caso": "150"})[0] == 200
    estado, h = api(adm, "POST", f"/api/usuarios/{ana.uid}/liquidacion",
                    {"desde": hoy, "condicion": "fijo", "pct_antiguedad": "10", "pct_idiomas": "5"})
    assert estado == 200 and h["vigente"]["condicion"] == "fijo"
    estado, h = api(adm, "GET", f"/api/usuarios/{ana.uid}/liquidacion")
    assert estado == 200 and len(h["historial"]) == 1
    estado, h = api(adm, "POST", "/api/liquidacion/parametros", {"desde": hoy, "jornal_minimo": "1200", "jornal_calificado": "1500",
                                                                 "minimo_semana_min": 240, "minimo_finde_min": 180})
    assert estado == 200 and h["vigente"]["minimo_semana_min"] == 240
    estado, h = api(adm, "GET", "/api/liquidacion/parametros")
    assert estado == 200 and h["historial"][0]["quien"] == adm.nombre
    assert api(adm, "GET", "/api/estudios/999999999/liquidacion")[0] == 404
    assert api(adm, "GET", "/api/usuarios/no-existe/liquidacion")[0] == 404
    estado, est = api(adm, "GET", f"/api/estudios/{e['id']}")
    assert estado == 200 and "valor_caso" not in json.dumps(est)


# ═════════════════════════════ R104.6 acceso ═════════════════════════════

@pytest.mark.usefixtures("dsn_base")
def test_r104_6_solo_administracion_configura(cur, esc, api):
    """Supervisor, investigador, encuestador y un administrador inactivo: la base lo vuelve a mirar en cada función
    (insufficient_privilege) y la ruta da 403."""
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    e = esc.estudio()
    hoy = _hoy(cur)
    sup = esc.usuario("Sup", roles=("supervisor",))
    inv = esc.usuario("Inés", roles=("investigador",))
    inactivo = _admin(esc, "Ex")
    cur.execute("UPDATE invoke.usuario SET activo = false WHERE uid = %s", (inactivo.uid,))
    for quien in (sup, inv, ana, inactivo):
        for llamada in (lambda q: _valor(cur, q, e, hoy, "200"), lambda q: _condicion(cur, q, ana, hoy, "fijo"),
                        lambda q: _parametros(cur, q, hoy, "1200", "1500", 240, 180),
                        lambda q: _historial(cur, q, "sistema", None),
                        lambda q: db.todos(cur, "SELECT * FROM invoke.liquidacion_condiciones(%s, %s)", (q.uid, ZONA))):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
                llamada(quien)
        for metodo, ruta, cuerpo in (
                ("GET", f"/api/estudios/{e['id']}/liquidacion", None),
                ("POST", f"/api/estudios/{e['id']}/liquidacion", {"desde": hoy.isoformat(), "valor_caso": "200"}),
                ("GET", f"/api/usuarios/{ana.uid}/liquidacion", None),
                ("POST", f"/api/usuarios/{ana.uid}/liquidacion", {"desde": hoy.isoformat(), "condicion": "fijo"}),
                ("GET", "/api/liquidacion/condiciones", None),
                ("GET", "/api/liquidacion/parametros", None),
                ("POST", "/api/liquidacion/parametros", {"desde": hoy.isoformat()})):
            assert api(quien, metodo, ruta, cuerpo)[0] == 403, (quien.nombre, metodo, ruta)
    assert _eventos(cur) == []
    # Ver (no configurar) es de supervisión y administración activas.
    puede = lambda q: db.uno(cur, "SELECT invoke.puede_ver_liquidacion(%s) AS ok", (q.uid,))["ok"]  # noqa: E731
    assert [puede(q) for q in (adm, sup, inv, ana, inactivo)] == [True, True, False, False, False]


@pytest.mark.usefixtures("dsn_base")
def test_r104_6_vigencias_inmutables(cur, esc):
    """Se agregan, nunca se cambian: UPDATE, DELETE y TRUNCATE fallan aunque los intente el dueño, y la aplicación no
    las lee ni las escribe directo (solo por las funciones)."""
    adm = _admin(esc)
    ana = esc.usuario("Ana", roles=("encuestador",))
    e = esc.estudio()
    hoy = _hoy(cur)
    _valor(cur, adm, e, hoy, "200")
    _condicion(cur, adm, ana, hoy, "fijo", "10", "5")
    _parametros(cur, adm, hoy, "1200", "1500", 240, 180)
    for tabla, cambio in (("liquidacion_valor_estudio", "valor_caso = 1"), ("liquidacion_condicion", "pct_idiomas = 0"),
                          ("liquidacion_parametros", "jornal_minimo = 1")):
        with _como_superusuario(cur):
            for sql, op in ((f"UPDATE invoke.{tabla} SET {cambio}", "UPDATE"), (f"DELETE FROM invoke.{tabla}", "DELETE"),
                            (f"TRUNCATE invoke.{tabla}", "TRUNCATE")):
                with pytest.raises(psycopg.errors.RaiseException, match=f"{tabla} es inmutable: {op} rechazado"), \
                        cur.connection.transaction():
                    cur.execute(sql)
        for sql in (f"SELECT * FROM invoke.{tabla}", f"INSERT INTO invoke.{tabla} DEFAULT VALUES"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
                cur.execute(sql)
    # Ni las internas: el estado del mes y la regla del desde las usan solo las funciones, como el dueño.
    for sql in ("SELECT invoke.liquidacion_ultimo_cerrado()", "SELECT invoke.liquidacion_cierre_vigente(current_date)",
                "SELECT invoke.liquidacion_validar_desde(current_date, NULL, 'UTC')"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
            cur.execute(sql)


@pytest.mark.usefixtures("dsn_base")
def test_r104_6_evento_configurada_falso_rechazado(cur, esc):
    """La aplicación puede insertar eventos, pero un liquidacion_configurada solo entra si corresponde a una vigencia
    real del autor, en su ámbito, una sola vez y sin montos: así solo lo escriben las configurar_*."""
    adm = _admin(esc)
    otro = _admin(esc, "Otra")
    sup = esc.usuario("Sup", roles=("supervisor",))
    ana = esc.usuario("Ana", roles=("encuestador",))
    e, e2 = esc.estudio(), esc.estudio()
    hoy = _hoy(cur)
    v = _valor(cur, adm, e, hoy, "200")
    c = _condicion(cur, adm, ana, hoy, "fijo")
    nuevo = lambda: _valor(cur, adm, e, hoy + dt.timedelta(days=5), "210")  # noqa: E731
    d = lambda vid, **kw: {"ambito": "estudio", "vigencia_id": vid, "desde": (hoy + dt.timedelta(days=5)).isoformat(), **kw}  # noqa: E731

    def falso(error, autor=adm.uid, **kw):
        with pytest.raises(error), cur.connection.transaction():
            db.evento(cur, "liquidacion_configurada", autor=autor, **kw)

    falso(psycopg.errors.InsufficientPrivilege, autor=sup.uid, estudio_id=e["id"], datos={"ambito": "estudio", "vigencia_id": v, "desde": hoy.isoformat()})
    falso(psycopg.errors.CheckViolation, estudio_id=e["id"], datos={"ambito": "estudio", "vigencia_id": v, "desde": hoy.isoformat()})  # ya tiene su hecho
    falso(psycopg.errors.CheckViolation, estudio_id=e["id"], datos={"ambito": "estudio", "vigencia_id": 999999, "desde": hoy.isoformat()})
    falso(psycopg.errors.CheckViolation, estudio_id=e["id"],
          datos={"ambito": "estudio", "vigencia_id": v, "desde": hoy.isoformat(), "valor_caso": 200})   # sin montos
    with _como_superusuario(cur):
        # Una vigencia sin su hecho (solo la podría dejar el dueño): ni otro autor, ni otro estudio, ni otro ámbito,
        # ni otra fecha, ni con caso; con todo en orden, entra una sola vez.
        vid = db.uno(cur, """INSERT INTO invoke.liquidacion_valor_estudio (estudio_id, desde, valor_caso, calificado, creado_por)
                             VALUES (%s, %s, 210, false, %s) RETURNING id""", (e["id"], hoy + dt.timedelta(days=5), adm.uid))["id"]
    falso(psycopg.errors.CheckViolation, autor=otro.uid, estudio_id=e["id"], datos=d(vid))
    falso(psycopg.errors.CheckViolation, estudio_id=e2["id"], datos=d(vid))
    falso(psycopg.errors.CheckViolation, datos=d(vid))
    falso(psycopg.errors.CheckViolation, datos={**d(vid), "ambito": "sistema"})
    falso(psycopg.errors.CheckViolation, estudio_id=e["id"], datos={**d(vid), "desde": hoy.isoformat()})
    falso(psycopg.errors.CheckViolation, estudio_id=e["id"], datos=d(vid, corrige=v))
    falso(psycopg.errors.CheckViolation, estudio_id=e["id"], participante_id=ana.participante_id, datos=d(vid))
    caso = esc.caso(e)
    falso(psycopg.errors.CheckViolation, estudio_id=e["id"], caso_id=caso["id"], datos=d(vid))
    db.evento(cur, "liquidacion_configurada", autor=adm.uid, estudio_id=e["id"], datos=d(vid))
    falso(psycopg.errors.CheckViolation, estudio_id=e["id"], datos=d(vid))
    # La condición: con el participante de su uid, no con otro.
    falso(psycopg.errors.CheckViolation, participante_id=sup.participante_id,
          datos={"ambito": "encuestador", "vigencia_id": c, "desde": hoy.isoformat(), "uid": ana.uid})
    # Lo que dejan las funciones sí entra (y el siguiente con el mismo desde dice a cuál corrige).
    nid = nuevo()
    assert _eventos(cur, "estudio")[-1]["datos"] == d(nid, corrige=vid)


# ═════════════════════════════ la migración 0049 ═════════════════════════════

def test_0049_forma():
    """Candados primero (evento esperando sin tener nada; estudio, usuario y participante con NOWAIT), los GRANT
    exactos (solo EXECUTE a invoke_app; ninguno sobre tablas, a invoke_lectura ni a PUBLIC), las funciones que corren
    como el dueño, y el CHECK al final NOT VALID con la lista de la 0048 más el tipo nuevo, sin VALIDATE."""
    from tests.test_c91_c99 import _sentencias
    from tests.test_c102_c103 import _tipos_en

    sentencias, bloques = _sentencias(M0049)
    assert sentencias[:2] == ["SET LOCAL lock_timeout = '5s'", "DO_CANDADOS"] and len(bloques) == 1
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks == [("invoke.evento", "ACCESS EXCLUSIVE", ""), ("invoke.estudio", "SHARE ROW EXCLUSIVE", " NOWAIT"),
                     ("invoke.usuario", "SHARE ROW EXCLUSIVE", " NOWAIT"),
                     ("invoke.participante", "SHARE ROW EXCLUSIVE", " NOWAIT")]
    assert "EXCEPTION WHEN lock_not_available" in bloques[0]
    assert sentencias[-2] == "ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check"
    assert sentencias[-1].startswith("ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check")
    assert sentencias[-1].endswith("NOT VALID")
    texto = "\n".join(sentencias)
    assert not re.search(r"\bVALIDATE\b|\bCONCURRENTLY\b|\bPUBLIC\b|invoke_lectura", texto)
    assert re.findall(r"GRANT [^\n]*", texto) == [
        "GRANT EXECUTE ON FUNCTION invoke.puede_ver_liquidacion(text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.configurar_valor_estudio(text, bigint, date, numeric, boolean, text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.configurar_condicion(text, text, date, text, numeric, numeric, text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.configurar_parametros(text, date, numeric, numeric, integer, integer, text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.liquidacion_historial(text, text, text, text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.liquidacion_condiciones(text, text) TO invoke_app"]
    definer = re.findall(r"ALTER FUNCTION (invoke\.\w+)\([^)]*\)\s+SECURITY DEFINER SET search_path = invoke, pg_temp", texto)
    assert definer == ["invoke.puede_ver_liquidacion", "invoke.configurar_valor_estudio", "invoke.configurar_condicion",
                       "invoke.configurar_parametros", "invoke.liquidacion_historial", "invoke.liquidacion_condiciones",
                       "invoke.tg_evento_liquidacion"]
    # Los GRANT van todos juntos, después de las funciones y antes del CHECK.
    assert texto.index("GRANT ") > texto.index("CREATE TRIGGER evento_validar_liquidacion")
    # Las tres vigencias, protegidas por fila y contra TRUNCATE.
    for tabla in ("liquidacion_valor_estudio", "liquidacion_condicion", "liquidacion_parametros"):
        assert f"CREATE TRIGGER {tabla}_inmutable BEFORE UPDATE OR DELETE ON invoke.{tabla}" in texto
        assert f"CREATE TRIGGER {tabla}_inmutable_truncate BEFORE TRUNCATE ON invoke.{tabla}" in texto
    m48 = next((RAIZ / "db" / "migrations").glob("0048_*.sql")).read_text()
    assert _tipos_en(M0049.read_text()) == _tipos_en(m48) | {"liquidacion_configurada"}


@pytest.mark.usefixtures("dsn_base")
def test_0049_el_check_queda_not_valid_y_validarlo_pasa(cur, esc):
    from tests.test_c91_c99 import _tipos_del_check

    tipos, validada = _tipos_del_check(cur)
    assert "liquidacion_configurada" in tipos and validada is False
    with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
        db.evento(cur, "liquidacion_inventada", autor="sistema")
    with _como_superusuario(cur):
        with cur.connection.transaction():
            cur.execute("ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check")
            assert _tipos_del_check(cur)[1] is True
            raise psycopg.Rollback()
    assert _tipos_del_check(cur)[1] is False

