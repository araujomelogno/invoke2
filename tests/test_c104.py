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
        from urllib.parse import parse_qsl

        ruta, _, query = ruta.partition("?")
        r = rutas.despachar(Peticion(metodo, ruta, dict(parse_qsl(query)),
                                     json.dumps(cuerpo).encode() if cuerpo is not None else b"", {"X-Dev-Uid": u.uid}))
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
    assert dom.CATEGORIAS["Liquidación"] == ("liquidacion_configurada", "liquidacion_cerrada", "liquidacion_reabierta",
                                            "liquidacion_descargada")
    assert dom.grupo("liquidacion_configurada") == "operativo"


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


def _cerrar(cur, u, mes, total=None, encuestadores=None, zona=ZONA):
    """Cierra el mes como la pantalla: con el total y los encuestadores que muestra el resumen (o los que se pasen)."""
    if total is None or encuestadores is None:
        t = _resumen(cur, u, mes, zona)["totales"]
        total = t["total"] if total is None else total
        encuestadores = t["encuestadores"] if encuestadores is None else encuestadores
    return db.uno(cur, "SELECT invoke.cerrar_liquidacion(%s, %s, %s, %s, %s) AS id",
                  (u.uid, mes, zona, Decimal(str(total)), encuestadores))["id"]


def _reabrir(cur, u, mes, motivo="faltaba una corrección", total=None, zona=ZONA):
    """Reabre el mes con el total cerrado que muestra el resumen (o el que se pase)."""
    if total is None:
        total = _resumen(cur, u, mes, zona)["cierre"]["total"]
    return db.uno(cur, "SELECT invoke.reabrir_liquidacion(%s, %s, %s, %s) AS id",
                  (u.uid, mes, motivo, Decimal(str(total))))["id"]


@pytest.mark.usefixtures("dsn_base")
def test_r104_1_no_en_mes_cerrado(cur, esc):
    """Una vigencia nueva no empieza en un día de un mes cerrado, aunque sea la primera (la carga inicial). Reabierto
    el mes, vuelve a valer."""
    adm = _admin(esc)
    e = esc.estudio()
    hoy = _hoy(cur)
    mes_pasado = (hoy.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
    ultimo_dia = hoy.replace(day=1) - dt.timedelta(days=1)
    _cerrar(cur, adm, mes_pasado)
    assert db.uno(cur, "SELECT invoke.liquidacion_historial(%s, 'sistema', NULL, %s) ->> 'ultimo_cerrado' AS m",
                  (adm.uid, ZONA))["m"] == mes_pasado.isoformat()
    for desde in (ultimo_dia, mes_pasado):
        with pytest.raises(psycopg.errors.RaiseException, match=re.escape(
                f"{desde.strftime('%d/%m/%Y')} cae en un mes cerrado")), cur.connection.transaction():
            _valor(cur, adm, e, desde, "200")
    assert _valor(cur, adm, e, hoy.replace(day=1), "200")       # el mes abierto, desde su primer día
    _reabrir(cur, adm, mes_pasado)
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
def test_r104_1_montos_finitos_y_con_tope(cur, esc, api):
    """Los montos van en pesos con dos decimales: la base no guarda NaN ni Infinity (en numeric pasan «>= 0» y
    «= round(x, 2)» y volverían NaN el mes entero) ni un monto de más de 12 cifras enteras, aunque se llame a la
    función directamente. Por la ruta, un monto enorme es el 400 con el texto, no un error interno."""
    adm = _admin(esc)
    e = esc.estudio()
    hoy = _hoy(cur)
    assert _valor(cur, adm, e, hoy, "999999999999.99") and _parametros(cur, adm, hoy, "999999999999.99", "0", 240, 180)
    for mal in ("NaN", "Infinity", "-Infinity", "1000000000000"):
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            _valor(cur, adm, e, hoy, mal)
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            _parametros(cur, adm, hoy, mal, "1500", 240, 180)
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            _parametros(cur, adm, hoy, "1200", mal, 240, 180)
    texto = "los montos van en pesos, de 0 en adelante y con hasta dos decimales"
    for mal in ("1" * 27, "1e30", 10 ** 30, "1000000000000", "NaN", "Infinity"):
        estado, cuerpo = api(adm, "POST", f"/api/estudios/{e['id']}/liquidacion", {"desde": hoy.isoformat(), "valor_caso": mal})
        assert (estado, cuerpo["error"]) == (400, texto), mal
        estado, cuerpo = api(adm, "POST", "/api/liquidacion/parametros", {
            "desde": hoy.isoformat(), "jornal_minimo": mal, "jornal_calificado": "1500", "minimo_semana_min": 240,
            "minimo_finde_min": 180})
        assert (estado, cuerpo["error"]) == (400, texto), mal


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


# ═════════════════════════════ R104.2 el cálculo vive en la base ═════════════════════════════

def _h(cur, dia, hhmm, zona=ZONA):
    """El instante de `dia` a la hora `hhmm` en `zona` (los días de la liquidación son de la zona del sistema)."""
    return db.uno(cur, "SELECT (%s::date + %s::time)::timestamp AT TIME ZONE %s AS t", (dia, hhmm, zona))["t"]


def _semana(cur) -> dict:
    """Lunes, martes, sábado y domingo de hace dos semanas (días cerrados: ninguna sesión abierta suma)."""
    hoy = _hoy(cur)
    lun = hoy - dt.timedelta(days=hoy.isoweekday() - 1 + 14)
    return {"lun": lun, "mar": lun + dt.timedelta(days=1), "vie": lun + dt.timedelta(days=4),
            "sab": lun + dt.timedelta(days=5), "dom": lun + dt.timedelta(days=6)}


def _sesion(cur, e, u, ini, fin, escucha=False):
    """Una sesión de `u` en `e`, de `ini` a `fin` (la de escucha no suma horas)."""
    import uuid

    sid = str(uuid.uuid4())
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (e["id"], u.uid))
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=ini,
              datos={"sesion_id": sid, **({"escucha": True} if escucha else {})})
    if not escucha:
        db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=ini,
                  datos={"estado": "disponible"})
    db.evento(cur, "sesion_finalizada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=fin,
              datos={"sesion_id": sid, "motivo": "salir"})


def _entrevista(cur, esc, e, u, t, codigo=3, caso=None):
    """Un intento del puesto en `t`: tomar el caso, llamar, conectar, clasificar (teléfono 4 y encuesta `codigo`) y
    soltarlo. La disposición de encuesta queda con la hora de la clasificación (t + 6 min). Devuelve (caso, llamada)."""
    import uuid

    caso = caso or esc.caso(e)
    ll = str(uuid.uuid4())
    p = u.participante_id
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=p, ocurrido_en=t)
    db.evento(cur, "llamada_originada", caso_id=caso["id"], llamada_id=ll, participante_id=p, ocurrido_en=t,
              datos={"telefono_id": caso["telefono_id"], "modo": "preview"})
    db.evento(cur, "llamada_conectada", caso_id=caso["id"], llamada_id=ll, participante_id=p, ocurrido_en=t)
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=ll, participante_id=p,
              ocurrido_en=t + dt.timedelta(minutes=5), datos={"causa": 16})
    db.evento(cur, "disposicion_telefono", caso_id=caso["id"], llamada_id=ll, participante_id=p,
              ocurrido_en=t + dt.timedelta(minutes=6), datos={"codigo": 4})
    datos = {"codigo": codigo, "origen": "encuestador"}
    if codigo == 7:
        datos["motivo"] = "se cortó"
    if codigo == 5:
        datos.update({"agenda_desde": (t + dt.timedelta(days=1)).isoformat(), "clase": "soft"})
    db.evento(cur, "disposicion_encuesta", caso_id=caso["id"], llamada_id=ll, participante_id=p,
              ocurrido_en=t + dt.timedelta(minutes=6), datos=datos)
    db.evento(cur, "caso_liberado", caso_id=caso["id"], participante_id=p, ocurrido_en=t + dt.timedelta(minutes=7))
    return caso, ll


def _crudo(cur, tipo, t, **cols):
    """Un hecho insertado como el dueño y sin disparadores: para lo que la aplicación no escribe así (un recálculo, un
    agente). El cálculo lee solo eventos (regla 2), así que alcanza con que esté en el log."""
    with _como_superusuario(cur):
        cur.execute("SET LOCAL session_replication_role = replica")
        try:
            k = {"tipo": tipo, "ocurrido_en": t, "registrado_en": t, **cols}
            if "datos" in k:
                k["datos"] = db.Jsonb(k["datos"])
            return db.uno(cur, f"INSERT INTO invoke.evento ({', '.join(k)}) VALUES ({', '.join(['%s'] * len(k))}) RETURNING id",
                          tuple(k.values()))["id"]
        finally:
            cur.execute("SET LOCAL session_replication_role = origin")


def _vigencia(cur, tabla, quien, **cols):
    """Una vigencia cargada como el dueño, en cualquier orden: lo que se prueba acá es qué rige cada día, no la regla
    del desde (R104.1, probada arriba)."""
    with _como_superusuario(cur):
        k = {**cols, "creado_por": quien.uid}
        return db.uno(cur, f"INSERT INTO invoke.{tabla} ({', '.join(k)}) VALUES ({', '.join(['%s'] * len(k))}) RETURNING id",
                      tuple(k.values()))["id"]


def _calculo(cur, desde, hasta, zona=ZONA):
    """La regla tal cual (invoke.liquidacion_calculo, sin GRANT: la llaman las funciones de la pantalla y del cierre)."""
    with _como_superusuario(cur):
        return db.todos(cur, "SELECT * FROM invoke.liquidacion_calculo(%s, %s, %s) ORDER BY participante_id, dia, estudio_id NULLS FIRST",
                        (desde, hasta, zona))


def _dias(cur, u, desde, hasta, zona=ZONA) -> dict:
    """Las filas 'dia' de un encuestador, por día."""
    return {f["dia"]: f for f in _calculo(cur, desde, hasta, zona) if f["clase"] == "dia" and f["participante_id"] == u.participante_id}


def _estudios(cur, u, desde, hasta, zona=ZONA) -> dict:
    """Las filas 'estudio' de un encuestador, por (día, estudio)."""
    return {(f["dia"], f["estudio_id"]): f for f in _calculo(cur, desde, hasta, zona)
            if f["clase"] == "estudio" and f["participante_id"] == u.participante_id}


def _montos(f):
    return (f["completas"], f["por_casos"], f["complemento"], f["total"])


def jornada_de_ana(cur, esc, x, s):
    """Las horas y las completas del ejemplo: lunes 3 en A y 1 en B con 5 h (3 h en A y 2 h en B); martes 2 en A con
    3 h 30 min; sábado ninguna con 3 h exactas; domingo 6 en A con 4 h. Devuelve las entrevistas del lunes en A."""
    ana, a, b = x["ana"], x["a"], x["b"]
    _sesion(cur, a, ana, _h(cur, s["lun"], "09:00"), _h(cur, s["lun"], "12:00"))
    _sesion(cur, b, ana, _h(cur, s["lun"], "12:00"), _h(cur, s["lun"], "14:00"))
    lunes_a = [_entrevista(cur, esc, a, ana, _h(cur, s["lun"], f"{9 + i}:10")) for i in range(3)]
    _entrevista(cur, esc, b, ana, _h(cur, s["lun"], "12:30"))
    _sesion(cur, a, ana, _h(cur, s["mar"], "09:00"), _h(cur, s["mar"], "12:30"))
    for i in range(2):
        _entrevista(cur, esc, a, ana, _h(cur, s["mar"], f"{9 + i}:10"))
    _sesion(cur, a, ana, _h(cur, s["sab"], "10:00"), _h(cur, s["sab"], "13:00"))
    _sesion(cur, a, ana, _h(cur, s["dom"], "10:00"), _h(cur, s["dom"], "14:00"))
    for i in range(6):
        _entrevista(cur, esc, a, ana, _h(cur, s["dom"], f"10:{10 + 5 * i:02d}"))
    return lunes_a


def _ana(cur, esc, b_calificado=False):
    s = _semana(cur)
    x = cargar_ejemplo_de_ana(cur, esc, s["lun"] - dt.timedelta(days=7), b_calificado=b_calificado)
    x["lunes_a"] = jornada_de_ana(cur, esc, x, s)
    x["sup"] = esc.usuario("Sup", roles=("supervisor",))
    return x, s


D = Decimal


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_ejemplo_de_ana(cur, esc):
    """El ejemplo del pedido, con montos exactos: lunes $862,50 + $337,50 = $1.200,00; martes $460,00 (no llegó a
    4 h); sábado $1.200,00 (3 h exactas, ninguna completa); domingo $1.380,00 (superó el mínimo). Mes $4.240,00."""
    x, s = _ana(cur, esc)
    r = _dias(cur, x["ana"], s["lun"], s["dom"])
    assert set(r) == {s["lun"], s["mar"], s["sab"], s["dom"]}
    assert _montos(r[s["lun"]]) == (4, D("862.50"), D("337.50"), D("1200.00"))
    assert _montos(r[s["mar"]]) == (2, D("460.00"), D("0"), D("460.00"))
    assert _montos(r[s["sab"]]) == (0, D("0"), D("1200.00"), D("1200.00"))
    assert _montos(r[s["dom"]]) == (6, D("1380.00"), D("0"), D("1380.00"))
    assert sum(f["total"] for f in r.values()) == D("4240.00")
    # Las horas, el mínimo y el jornal que aplicaron (R104.3: el detalle los muestra).
    assert [(r[d]["logueado_s"], r[d]["minimo_horas_s"], r[d]["jornal_tipo"], r[d]["jornal"]) for d in sorted(r)] == [
        (5 * 3600, 4 * 3600, "comun", D("1200")), (3 * 3600 + 1800, 4 * 3600, "comun", D("1200")),
        (3 * 3600, 3 * 3600, "comun", D("1200")), (4 * 3600, 3 * 3600, "comun", D("1200"))]
    assert all(f["condicion"] == "fijo" and (f["pct_antiguedad"], f["pct_idiomas"]) == (D("10"), D("5")) for f in r.values())
    # Estudio por estudio: (600 + 150) × 1,15 el lunes, sin redondear.
    e = _estudios(cur, x["ana"], s["lun"], s["dom"])
    lun_a, lun_b = e[(s["lun"], x["a"]["id"])], e[(s["lun"], x["b"]["id"])]
    assert (lun_a["completas"], lun_a["valor_caso"], lun_a["por_casos"], lun_a["logueado_s"]) == (3, D("200"), D("690"), 3 * 3600)
    assert (lun_b["completas"], lun_b["valor_caso"], lun_b["por_casos"], lun_b["logueado_s"]) == (1, D("150"), D("172.5"), 2 * 3600)


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_ejemplo_de_ana_variable(cur, esc):
    """Si Ana fuera variable, cobraría solo la columna «Por casos»: 862,50 + 460,00 + 0 + 1.380,00 = $2.702,50."""
    x, s = _ana(cur, esc)
    _vigencia(cur, "liquidacion_condicion", x["adm"], usuario_uid=x["ana"].uid, desde=s["lun"], condicion="variable",
              pct_antiguedad=10, pct_idiomas=5)
    r = _dias(cur, x["ana"], s["lun"], s["dom"])
    assert [_montos(r[d]) for d in sorted(r)] == [(4, D("862.50"), D("0"), D("862.50")), (2, D("460.00"), D("0"), D("460.00")),
                                                 (0, D("0"), D("0"), D("0")), (6, D("1380.00"), D("0"), D("1380.00"))]
    assert sum(f["total"] for f in r.values()) == D("2702.50")
    assert all(f["condicion"] == "variable" and f["jornal"] is None and f["jornal_tipo"] is None for f in r.values())


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_ejemplo_de_ana_con_b_calificado(cur, esc):
    """Si B fuera calificado, con un jornal mínimo calificado de $1.500, el lunes rige ese jornal porque trabajó en B:
    complemento $637,50 y total $1.500,00. Los otros días, solo en A, siguen con el común. Mes $4.540,00."""
    x, s = _ana(cur, esc, b_calificado=True)
    r = _dias(cur, x["ana"], s["lun"], s["dom"])
    assert _montos(r[s["lun"]]) == (4, D("862.50"), D("637.50"), D("1500.00"))
    assert (r[s["lun"]]["jornal_tipo"], r[s["lun"]]["jornal"], r[s["lun"]]["calificado"]) == ("calificado", D("1500"), True)
    assert _montos(r[s["sab"]]) == (0, D("0"), D("1200.00"), D("1200.00")) and r[s["sab"]]["jornal_tipo"] == "comun"
    assert [r[d]["total"] for d in (s["mar"], s["dom"])] == [D("460.00"), D("1380.00")]
    assert sum(f["total"] for f in r.values()) == D("4540.00")


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_horas_iguales_al_informe_c99(cur, esc):
    """Las horas son las de inactividad_por_dia (C99): para cada día y encuestador, el logueado de la liquidación es el
    del informe de inactividad del mismo día, y estudio por estudio el de inactividad_por_dia. El escenario del informe:
    una sesión que cruza la medianoche, una de escucha que no suma y dos estudios."""
    from tests.test_c91_c99 import _escenario_informe

    x = _escenario_informe(cur, esc)
    nuestros = {x["u1"].participante_id, x["u2"].participante_id}
    filas = [f for f in _calculo(cur, x["d1"], x["d3"]) if f["participante_id"] in nuestros]
    dias = {(f["dia"], f["participante_id"]): f["logueado_s"] for f in filas if f["clase"] == "dia"}
    por_estudio = {(f["dia"], f["participante_id"], f["estudio_id"]): f["logueado_s"] for f in filas if f["clase"] == "estudio"}
    informe, c99 = {}, {}
    for d in (x["d1"], x["d2"], x["d3"]):
        for f in db.todos(cur, "SELECT * FROM invoke.informe_inactividad(%s, %s, %s, NULL)", (d, d, ZONA)):
            if f["participante_id"] in nuestros:
                informe[(f["dia"], f["participante_id"])] = f["logueado_s"]
    for f in db.todos(cur, "SELECT * FROM invoke.inactividad_por_dia(%s, %s, %s, NULL)", (x["d1"], x["d3"], ZONA)):
        if f["participante_id"] in nuestros and f["logueado_s"] > 0:
            c99[(f["dia"], f["participante_id"], f["estudio_id"])] = f["logueado_s"]
    assert dias == informe and por_estudio == c99
    u1, u2 = x["u1"].participante_id, x["u2"].participante_id
    assert dias == {(x["d1"], u1): 7200, (x["d2"], u1): 3600, (x["d2"], u2): 3600, (x["d3"], u2): 3600}


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_correccion_c60_deja_de_contar(cur, esc):
    """Una completa corregida a otro código (C60) deja de contar: el lunes de Ana queda con 3 completas y $632,50 por
    casos, y el complemento sube a $567,50 (el total sigue en el jornal)."""
    from invoke.servicios import reclasificar

    x, s = _ana(cur, esc)
    reclasificar.corregir(cur, x["sup"], x["lunes_a"][0][1], 4, "no era completa")
    r = _dias(cur, x["ana"], s["lun"], s["dom"])
    assert _montos(r[s["lun"]]) == (3, D("632.50"), D("567.50"), D("1200.00"))
    assert sum(f["total"] for f in r.values()) == D("4240.00")
    assert x["sup"].participante_id not in {f["participante_id"] for f in _calculo(cur, s["lun"], _hoy(cur))}


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_correccion_a_completa_cuenta_al_encuestador_del_intento_en_el_dia_de_la_entrevista(cur, esc):
    """Un rechazo del domingo corregido a completa hoy por un supervisor cuenta para Ana el domingo, no hoy, y el
    supervisor que corrigió no cobra nada."""
    from invoke.servicios import reclasificar

    x, s = _ana(cur, esc)
    _, ll = _entrevista(cur, esc, x["a"], x["ana"], _h(cur, s["dom"], "13:00"), codigo=4)
    assert _dias(cur, x["ana"], s["lun"], s["dom"])[s["dom"]]["completas"] == 6
    reclasificar.corregir(cur, x["sup"], ll, 3, "sí era completa")
    hoy = _hoy(cur)
    r = _dias(cur, x["ana"], s["lun"], hoy)
    assert (r[s["dom"]]["completas"], r[s["dom"]]["por_casos"]) == (7, D("1610.00"))
    assert hoy not in r
    assert x["sup"].participante_id not in {f["participante_id"] for f in _calculo(cur, s["lun"], hoy)}


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_promocion_cuenta_al_encuestador_del_intento(cur, esc):
    """Una Interrumpida del martes que un supervisor promueve hoy (sin encuestador ni llamada) suma una completa a Ana
    el martes."""
    from invoke.servicios import supervision

    x, s = _ana(cur, esc)
    caso, _ = _entrevista(cur, esc, x["a"], x["ana"], _h(cur, s["mar"], "11:40"), codigo=7)
    assert _dias(cur, x["ana"], s["lun"], s["dom"])[s["mar"]]["completas"] == 2
    supervision.promover_parcial(cur, x["sup"], caso["id"], "la terminó")
    hoy = _hoy(cur)
    r = _dias(cur, x["ana"], s["lun"], hoy)
    assert (r[s["mar"]]["completas"], r[s["mar"]]["por_casos"]) == (3, D("690.00")) and hoy not in r
    c = [f for f in _completas(cur, s["mar"], s["mar"]) if f["caso_id"] == caso["id"]]
    assert [(f["participante_id"], f["dia"], f["origen"]) for f in c] == [(x["ana"].participante_id, s["mar"], "promocion")]


def _completas(cur, desde, hasta, zona=ZONA):
    with _como_superusuario(cur):
        return db.todos(cur, "SELECT * FROM invoke.liquidacion_completas(%s, %s, %s)", (desde, hasta, zona))


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_promocion_de_una_corregida(cur, esc):
    """Una completa del lunes que un supervisor corrige a Interrumpida y después promueve: cuenta para Ana (el intento
    original) el lunes, una sola vez."""
    from invoke.servicios import reclasificar, supervision

    x, s = _ana(cur, esc)
    caso, ll = x["lunes_a"][1]
    reclasificar.corregir(cur, x["sup"], ll, 7, "se cortó antes del final")
    assert _dias(cur, x["ana"], s["lun"], s["dom"])[s["lun"]]["completas"] == 3
    supervision.promover_parcial(cur, x["sup"], caso["id"], "estaba completa")
    assert _dias(cur, x["ana"], s["lun"], _hoy(cur))[s["lun"]]["completas"] == 4
    c = [f for f in _completas(cur, s["lun"], _hoy(cur)) if f["caso_id"] == caso["id"]]
    assert len(c) == 1 and (c[0]["participante_id"], c[0]["dia"], c[0]["origen"]) == (x["ana"].participante_id, s["lun"], "promocion")
    intento = db.uno(cur, "SELECT id FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_encuesta' ORDER BY id LIMIT 1", (ll,))
    assert c[0]["intento_id"] == intento["id"]


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_dia_sin_completas_paga_jornal_al_fijo(cur, esc):
    """Un día sin completas y con las horas mínimas paga el jornal completo a un fijo: el calificado si tuvo tiempo
    logueado, por poco que sea, en un estudio calificado; si no, el común. Un variable nunca tiene jornal, ni en un
    estudio calificado."""
    s = _semana(cur)
    adm = _admin(esc)
    fijo, otro, var = esc.usuario("Fijo"), esc.usuario("Fijo2"), esc.usuario("Var")
    a, cal = esc.estudio(), esc.estudio()
    desde = s["lun"] - dt.timedelta(days=7)
    _parametros(cur, adm, desde, "1200", "1500", 240, 180)
    _valor(cur, adm, a, desde, "200")
    _valor(cur, adm, cal, desde, "300", calificado=True)
    _condicion(cur, adm, fijo, desde, "fijo")
    _condicion(cur, adm, otro, desde, "fijo")
    _condicion(cur, adm, var, desde, "variable")
    lun = s["lun"]
    _sesion(cur, a, fijo, _h(cur, lun, "09:00"), _h(cur, lun, "13:00"))
    _sesion(cur, a, otro, _h(cur, lun, "09:00"), _h(cur, lun, "12:59:59"))
    _sesion(cur, cal, otro, _h(cur, lun, "12:59:59"), _h(cur, lun, "13:00"))     # un segundo en el calificado
    _sesion(cur, cal, var, _h(cur, lun, "09:00"), _h(cur, lun, "14:00"))
    f, o, v = (_dias(cur, u, lun, lun)[lun] for u in (fijo, otro, var))
    assert (_montos(f), f["jornal_tipo"]) == ((0, D("0"), D("1200.00"), D("1200.00")), "comun")
    assert (_montos(o), o["jornal_tipo"], o["logueado_s"]) == ((0, D("0"), D("1500.00"), D("1500.00")), "calificado", 4 * 3600)
    assert (_montos(v), v["jornal"], v["calificado"]) == ((0, D("0"), D("0"), D("0")), None, True)


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_horas_minimas_limite_y_fin_de_semana(cur, esc):
    """El mínimo exacto paga y un segundo menos no. De lunes a viernes rige el mínimo de semana (4 h) aunque sea
    feriado: no hay lista de feriados; sábado y domingo, el de fin de semana (3 h)."""
    s = _semana(cur)
    adm = _admin(esc)
    justo, corto = esc.usuario("Justo"), esc.usuario("Corto")
    a = esc.estudio()
    desde = s["lun"] - dt.timedelta(days=7)
    _parametros(cur, adm, desde, "1200", "1500", 240, 180)
    _valor(cur, adm, a, desde, "200")
    for u in (justo, corto):
        _condicion(cur, adm, u, desde, "fijo")
    for d in (s["mar"], s["vie"], s["sab"], s["dom"]):
        _sesion(cur, a, justo, _h(cur, d, "09:00"), _h(cur, d, "13:00" if d.isoweekday() < 6 else "12:00"))
        _sesion(cur, a, corto, _h(cur, d, "09:00"), _h(cur, d, "12:59:59" if d.isoweekday() < 6 else "11:59:59"))
    _sesion(cur, a, corto, _h(cur, s["lun"], "09:00"), _h(cur, s["lun"], "12:00"))   # 3 h un lunes: no alcanza
    j, c = _dias(cur, justo, s["lun"], s["dom"]), _dias(cur, corto, s["lun"], s["dom"])
    for d in (s["mar"], s["vie"], s["sab"], s["dom"]):
        assert j[d]["minimo_horas_s"] == (4 if d.isoweekday() < 6 else 3) * 3600 == j[d]["logueado_s"]
        assert j[d]["complemento"] == D("1200.00") and c[d]["complemento"] == D("0")
        assert c[d]["logueado_s"] == j[d]["logueado_s"] - 1
    assert (c[s["lun"]]["logueado_s"], c[s["lun"]]["minimo_horas_s"], c[s["lun"]]["total"]) == (3 * 3600, 4 * 3600, D("0"))


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_vigencias_por_dia(cur, esc):
    """Cada día se liquida con lo vigente ese día: el valor de A cambia el miércoles y los días anteriores siguen con el
    viejo; Ana pasa de fija a variable el viernes (hasta el jueves tiene mínimo, desde el viernes no); dos vigencias con
    el mismo desde: rige la última."""
    s = _semana(cur)
    adm = _admin(esc)
    ana = esc.usuario("Ana")
    a = esc.estudio()
    lun = s["lun"]
    dias = [lun + dt.timedelta(days=i) for i in range(5)]
    _vigencia(cur, "liquidacion_parametros", adm, desde=lun, jornal_minimo=1200, jornal_calificado=1500,
              minimo_semana_min=60, minimo_finde_min=60)
    _vigencia(cur, "liquidacion_valor_estudio", adm, estudio_id=a["id"], desde=lun, valor_caso=100, calificado=False)
    _vigencia(cur, "liquidacion_valor_estudio", adm, estudio_id=a["id"], desde=dias[2], valor_caso=999, calificado=False)
    _vigencia(cur, "liquidacion_valor_estudio", adm, estudio_id=a["id"], desde=dias[2], valor_caso=300, calificado=False)
    _vigencia(cur, "liquidacion_condicion", adm, usuario_uid=ana.uid, desde=lun, condicion="fijo", pct_antiguedad=0, pct_idiomas=0)
    _vigencia(cur, "liquidacion_condicion", adm, usuario_uid=ana.uid, desde=dias[4], condicion="variable", pct_antiguedad=0,
              pct_idiomas=0)
    for d in dias:
        _sesion(cur, a, ana, _h(cur, d, "09:00"), _h(cur, d, "11:00"))
        _entrevista(cur, esc, a, ana, _h(cur, d, "09:30"))
    r = _dias(cur, ana, lun, dias[-1])
    assert [r[d]["por_casos"] for d in dias] == [D("100.00"), D("100.00"), D("300.00"), D("300.00"), D("300.00")]
    assert [r[d]["condicion"] for d in dias] == ["fijo"] * 4 + ["variable"]
    assert [r[d]["total"] for d in dias] == [D("1200.00")] * 4 + [D("300.00")]


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_sin_condicion_es_variable_y_se_marca(cur, esc):
    """Un encuestador sin condición cargada se liquida como variable y sin sobreprecios; la línea lo dice (condición
    vacía) para que la pantalla lo marque."""
    s = _semana(cur)
    adm = _admin(esc)
    nadie = esc.usuario("Nadie")
    a = esc.estudio()
    _parametros(cur, adm, s["lun"], "1200", "1500", 60, 60)
    _valor(cur, adm, a, s["lun"], "200")
    _sesion(cur, a, nadie, _h(cur, s["lun"], "09:00"), _h(cur, s["lun"], "14:00"))
    _entrevista(cur, esc, a, nadie, _h(cur, s["lun"], "10:00"))
    f = _dias(cur, nadie, s["lun"], s["lun"])[s["lun"]]
    assert (f["condicion"], f["pct_antiguedad"], f["pct_idiomas"]) == (None, D("0"), D("0"))
    assert _montos(f) == (1, D("200.00"), D("0"), D("200.00")) and f["jornal"] is None


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_estudio_sin_valor_se_marca(cur, esc):
    """Un estudio con completas y sin valor cargado ese día: la línea del estudio no tiene valor y suma 0 (es el aviso
    de la pantalla y lo que no deja cerrar el mes)."""
    x, s = _ana(cur, esc)
    sin = esc.estudio()
    _entrevista(cur, esc, sin, x["ana"], _h(cur, s["mar"], "11:30"))
    e = _estudios(cur, x["ana"], s["mar"], s["mar"])[(s["mar"], sin["id"])]
    assert (e["completas"], e["valor_caso"], e["por_casos"]) == (1, None, D("0"))
    assert _dias(cur, x["ana"], s["mar"], s["mar"])[s["mar"]]["completas"] == 3


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_completa_fuera_de_marco_cuenta(cur, esc):
    """Una completa en un caso fuera de marco (derivado o de una lista externa) cuenta como cualquier otra."""
    x, s = _ana(cur, esc)
    madre = x["lunes_a"][0][0]
    for origen in ("derivado", "lista_externa"):
        extra = {"caso_origen": madre["id"], "motivo": "derivado del caso"} if origen == "derivado" else {}
        caso = esc.caso(x["a"], origen=origen, usuario_creador=x["sup"].uid, **extra)
        _entrevista(cur, esc, x["a"], x["ana"], _h(cur, s["mar"], "11:00" if origen == "derivado" else "11:20"), caso=caso)
    assert _dias(cur, x["ana"], s["mar"], s["mar"])[s["mar"]]["completas"] == 4


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_fuera_de_cuota_reabierto_que_completa(cur, esc):
    """Ana deja un caso en 6 Fuera de Cuota, el recálculo lo reabre (C100) y Beto lo completa otro día: la completa es
    de Beto ese día, y Ana no tiene nada por ese caso."""
    s = _semana(cur)
    adm = _admin(esc)
    ana, beto = esc.usuario("Ana"), esc.usuario("Beto")
    a = esc.estudio()
    _valor(cur, adm, a, s["lun"], "200")
    caso = esc.caso(a)
    lun, mar = _h(cur, s["lun"], "10:00"), _h(cur, s["mar"], "10:00")
    _crudo(cur, "disposicion_encuesta", lun, estudio_id=a["id"], caso_id=caso["id"], participante_id=ana.participante_id,
           datos={"codigo": 6, "origen": "encuestador"})
    _crudo(cur, "caso_recalculado", lun + dt.timedelta(hours=3), estudio_id=a["id"], caso_id=caso["id"], autor=adm.uid,
           datos={"accion": "reabierto", "motivo": "fuera_de_cuota", "estado": "pendiente"})
    _crudo(cur, "disposicion_encuesta", mar, estudio_id=a["id"], caso_id=caso["id"], participante_id=beto.participante_id,
           datos={"codigo": 3, "origen": "encuestador"})
    c = [f for f in _completas(cur, s["lun"], s["mar"]) if f["caso_id"] == caso["id"]]
    assert [(f["participante_id"], f["dia"]) for f in c] == [(beto.participante_id, s["mar"])]
    # Sin la reapertura, el 6 de Ana (posterior en el orden del caso) seguiría siendo la vigente si viniera después.
    assert ana.participante_id not in {f["participante_id"] for f in _calculo(cur, s["lun"], s["mar"]) if f["completas"]}


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_una_completa_por_caso(cur, esc):
    """A lo sumo una completa por caso, la vigente del caso: corregir a completa un intento viejo que no decidió el caso
    no cuenta (el caso sigue con lo que dijo el último intento, C60); un estado extendido 18 «Corregir» sobre una
    completa se la saca a quien la hizo, y la completa nueva de otro encuestador cuenta para él."""
    from invoke.servicios import reclasificar, supervision

    x, s = _ana(cur, esc)
    beto = esc.usuario("Beto")
    _condicion(cur, x["adm"], beto, s["lun"] - dt.timedelta(days=7), "variable")
    # 1. Ana deja un caso Rechazada el lunes, un supervisor lo reabre (18) y Beto lo deja Rechazada el martes: corregir
    #    a completa el intento de Ana no cambia el caso, que sigue con lo que dijo el último intento.
    caso, ll_ana = _entrevista(cur, esc, x["a"], x["ana"], _h(cur, s["lun"], "13:00"), codigo=4)
    supervision.aplicar_estado_extendido(cur, x["sup"], caso["id"], 18, "volver a llamar")
    _entrevista(cur, esc, x["a"], beto, _h(cur, s["mar"], "13:00"), codigo=4, caso=caso)
    reclasificar.corregir(cur, x["sup"], ll_ana, 3, "era completa")
    assert not [f for f in _completas(cur, s["lun"], _hoy(cur)) if f["caso_id"] == caso["id"]]
    assert _dias(cur, x["ana"], s["lun"], s["lun"])[s["lun"]]["completas"] == 4
    # 2. Un 18 sobre una completa de Ana del lunes se la saca; Beto la vuelve a hacer hoy y cuenta para él, hoy.
    caso2, _ = x["lunes_a"][2]
    supervision.aplicar_estado_extendido(cur, x["sup"], caso2["id"], 18, "hay que volver a hacerla")
    assert _dias(cur, x["ana"], s["lun"], s["lun"])[s["lun"]]["completas"] == 3
    hoy = _hoy(cur)
    t = db.uno(cur, "SELECT clock_timestamp() - interval '10 minutes' AS t")["t"]
    _entrevista(cur, esc, x["a"], beto, t, caso=caso2)
    dia = db.uno(cur, "SELECT ((%s::timestamptz + interval '6 minutes') AT TIME ZONE %s)::date AS d", (t, ZONA))["d"]
    c = [f for f in _completas(cur, s["lun"], hoy) if f["caso_id"] == caso2["id"]]
    assert [(f["participante_id"], f["dia"]) for f in c] == [(beto.participante_id, dia)]
    assert len({f["caso_id"] for f in _completas(cur, s["lun"], hoy)}) == len(_completas(cur, s["lun"], hoy))


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_redondeo_al_centavo_por_dia(cur, esc):
    """El total del día va en pesos con dos decimales, redondeado al centavo por día (DI-247): las líneas por estudio
    quedan sin redondear y el día se redondea una vez. $133,33 × 3 × (1 + 7,5 % + 2,25 %) = $438,989025 → $438,99; y
    dos estudios de $1,005 cada uno dan $2,01 en el día (redondeando cada estudio darían $2,02)."""
    s = _semana(cur)
    adm = _admin(esc)
    ana, beto = esc.usuario("Ana"), esc.usuario("Beto")
    a, b, c = esc.estudio(), esc.estudio(), esc.estudio()
    desde = s["lun"]
    _valor(cur, adm, a, desde, "133.33")
    _valor(cur, adm, b, desde, "1")
    _valor(cur, adm, c, desde, "1")
    _condicion(cur, adm, ana, desde, "variable", "7.5", "2.25")
    _condicion(cur, adm, beto, desde, "variable", "0.5", "0")
    for i in range(3):
        _entrevista(cur, esc, a, ana, _h(cur, s["mar"], f"1{i}:00"))
    _entrevista(cur, esc, b, beto, _h(cur, s["mar"], "10:00"))
    _entrevista(cur, esc, c, beto, _h(cur, s["mar"], "11:00"))
    assert _estudios(cur, ana, s["mar"], s["mar"])[(s["mar"], a["id"])]["por_casos"] == D("438.989025")
    assert _dias(cur, ana, s["mar"], s["mar"])[s["mar"]]["total"] == D("438.99")
    e = _estudios(cur, beto, s["mar"], s["mar"])
    assert [e[(s["mar"], x["id"])]["por_casos"] for x in (b, c)] == [D("1.005"), D("1.005")]
    assert _dias(cur, beto, s["mar"], s["mar"])[s["mar"]]["total"] == D("2.01")


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_medianoche_en_la_zona_del_sistema(cur, esc):
    """El día de una completa es el de la entrevista en la zona del sistema (INVOKE_TZ), no en la del estudio: a las
    23:54 y a las 00:01 de Montevideo, en un estudio de Madrid, son dos días distintos de Montevideo."""
    s = _semana(cur)
    adm = _admin(esc)
    ana = esc.usuario("Ana")
    madrid = esc.estudio(zona_horaria="Europe/Madrid")
    _valor(cur, adm, madrid, s["lun"], "200")
    _entrevista(cur, esc, madrid, ana, _h(cur, s["lun"], "23:48"))           # clasificada a las 23:54
    _entrevista(cur, esc, madrid, ana, _h(cur, s["mar"], "00:01") - dt.timedelta(minutes=6))  # a las 00:01
    r = _dias(cur, ana, s["lun"], s["mar"])
    assert (r[s["lun"]]["completas"], r[s["mar"]]["completas"]) == (1, 1)
    # Con otra zona del sistema, cortan distinto: en Madrid las dos son del martes.
    r = _dias(cur, ana, s["lun"], s["mar"], zona="Europe/Madrid")
    assert s["lun"] not in r and r[s["mar"]]["completas"] == 2


@pytest.mark.usefixtures("dsn_base")
def test_r104_2_agente_ia_no_se_liquida(cur, esc):
    """Un agente no tiene usuario ni condición: sus completas no se liquidan."""
    s = _semana(cur)
    adm = _admin(esc)
    a = esc.estudio()
    _valor(cur, adm, a, s["lun"], "200")
    with _como_superusuario(cur):
        agente = db.uno(cur, "INSERT INTO invoke.participante (tipo, nombre) VALUES ('agente_ia', 'Robot') RETURNING id")["id"]
    caso = esc.caso(a)
    _crudo(cur, "disposicion_encuesta", _h(cur, s["lun"], "10:00"), estudio_id=a["id"], caso_id=caso["id"],
           participante_id=agente, datos={"codigo": 3, "origen": "sistema"})
    assert [f["participante_id"] for f in _completas(cur, s["lun"], s["lun"]) if f["caso_id"] == caso["id"]] == [agente]
    assert agente not in {f["participante_id"] for f in _calculo(cur, s["lun"], s["lun"])}


# ═════════════════════════════ R104.3 pantalla en la sala ═════════════════════════════

LEYENDA = "Liquidación de producción: no incluye aportes ni impuestos y no es un recibo de sueldo"


def _mes_pasado(cur) -> dt.date:
    return (_hoy(cur).replace(day=1) - dt.timedelta(days=1)).replace(day=1)


def _resumen(cur, u, mes, zona=ZONA):
    """El resumen con los montos exactos (Decimal), como lo da la base."""
    texto = db.uno(cur, "SELECT invoke.liquidacion_resumen(%s, %s, %s)::text AS r", (u.uid, mes, zona))["r"]
    return json.loads(texto, parse_float=Decimal)


def _filas(r, *usuarios):
    pids = {u.participante_id: u for u in usuarios}
    return {pids[f["participante_id"]].nombre: f for f in r["filas"] if f["participante_id"] in pids}


@pytest.mark.usefixtures("dsn_base")
def test_r104_3_una_fila_por_encuestador_con_produccion_u_horas(cur, esc):
    """Una fila por encuestador con producción u horas en el mes (quien no trabajó no aparece), con condición,
    completas, por casos, complementos, ajustes y total, y la fila Total de la base."""
    mes = _mes_pasado(cur)
    x = cargar_ejemplo_de_ana(cur, esc, mes)
    ana, a = x["ana"], x["a"]
    beto, carla = esc.usuario("Beto"), esc.usuario("Carla")
    sup = esc.usuario("Sup", roles=("supervisor",))
    d10, d11 = mes + dt.timedelta(days=9), mes + dt.timedelta(days=10)
    _sesion(cur, a, ana, _h(cur, d10, "09:00"), _h(cur, d10, "14:00"))
    for i in range(3):
        _entrevista(cur, esc, a, ana, _h(cur, d10, f"1{i}:00"))
    _sesion(cur, a, beto, _h(cur, d11, "09:00"), _h(cur, d11, "10:00"))       # solo horas, sin condición
    r = _resumen(cur, sup, mes)
    f = _filas(r, ana, beto, carla)
    assert set(f) == {ana.nombre, beto.nombre}
    assert (f[ana.nombre]["condicion"], f[ana.nombre]["completas"], f[ana.nombre]["por_casos"]) == ("fijo", 3, D("690.00"))
    # 5 h llegan al mínimo de semana y al de fin de semana: complemento 1.200 − 690.
    assert (f[ana.nombre]["complementos"], f[ana.nombre]["ajustes"], f[ana.nombre]["total"]) == (D("510.00"), D("0"), D("1200.00"))
    assert (f[beto.nombre]["condicion"], f[beto.nombre]["sin_condicion"], f[beto.nombre]["total"]) == (None, True, D("0"))
    assert r["totales"] == {"encuestadores": len(r["filas"]), "completas": sum(x["completas"] for x in r["filas"]),
                            "por_casos": sum(x["por_casos"] for x in r["filas"]),
                            "complementos": sum(x["complementos"] for x in r["filas"]),
                            "ajustes": sum(x["ajustes"] for x in r["filas"]), "total": sum(x["total"] for x in r["filas"])}
    assert (r["mes"], r["estado"], r["anterior_al_inicio"], r["zona"]) == (mes.isoformat(), "abierto", False, ZONA)
    assert r["meses"][0] == r["mes_actual"] and mes.isoformat() in r["meses"] and len(r["meses"]) == 24


@pytest.mark.usefixtures("dsn_base")
def test_r104_3_mes_por_omision_es_el_actual_en_invoke_tz(cur, esc, api, monkeypatch):
    """La pantalla abre en el mes actual de la zona del sistema (INVOKE_TZ); con ?mes=AAAA-MM, ese mes."""
    from zoneinfo import ZoneInfo

    sup = esc.usuario("Sup", roles=("supervisor",))
    for zona in ("America/Montevideo", "Pacific/Kiritimati", "Pacific/Pago_Pago"):
        monkeypatch.setenv("INVOKE_TZ", zona)
        estado, r = api(sup, "GET", "/api/liquidacion")
        assert estado == 200, r
        actual = dt.datetime.now(ZoneInfo(zona)).date().replace(day=1).isoformat()
        assert (r["mes"], r["mes_actual"], r["zona"]) == (actual, actual, zona)
        assert r["leyenda"] == LEYENDA
    estado, r = api(sup, "GET", "/api/liquidacion?mes=2026-11")
    assert estado == 200 and r["mes"] == "2026-11-01"
    assert api(sup, "GET", "/api/liquidacion?mes=noviembre")[0] == 400


@pytest.mark.usefixtures("dsn_base")
def test_r104_3_un_mes_abierto_se_recalcula_al_abrir(cur, esc, api):
    """Un mes abierto se recalcula al abrir la pantalla: refleja las completas y las correcciones hasta ese momento."""
    from invoke.servicios import reclasificar

    mes = _mes_pasado(cur)
    x = cargar_ejemplo_de_ana(cur, esc, mes)
    ana, a = x["ana"], x["a"]
    sup = esc.usuario("Sup", roles=("supervisor",))
    d = mes + dt.timedelta(days=4)
    _, ll = _entrevista(cur, esc, a, ana, _h(cur, d, "10:00"))
    ruta = f"/api/liquidacion?mes={mes:%Y-%m}"
    fila = lambda r: next(f for f in r["filas"] if f["participante_id"] == ana.participante_id)  # noqa: E731
    assert (fila(api(sup, "GET", ruta)[1])["completas"], fila(api(sup, "GET", ruta)[1])["total"]) == (1, 230.0)
    _entrevista(cur, esc, a, ana, _h(cur, d, "11:00"))
    assert fila(api(sup, "GET", ruta)[1])["total"] == 460.0
    reclasificar.corregir(cur, sup, ll, 4, "no era completa")
    assert (fila(api(sup, "GET", ruta)[1])["completas"], fila(api(sup, "GET", ruta)[1])["total"]) == (1, 230.0)


@pytest.mark.usefixtures("dsn_base")
def test_r104_3_detalle_dia_por_dia(cur, esc, api):
    """Al abrir una fila: el detalle día por día (completas por estudio, por casos, horas, mínimo de horas y jornal que
    aplicaron, complemento y total) y los ajustes con su motivo (todavía ninguno en un mes sin cierres)."""
    mes = _mes_pasado(cur)
    x = cargar_ejemplo_de_ana(cur, esc, mes, b_calificado=True)
    ana, a, b = x["ana"], x["a"], x["b"]
    sup = esc.usuario("Sup", roles=("supervisor",))
    d = mes + dt.timedelta(days=(8 - mes.isoweekday()) % 7)        # el primer lunes del mes
    _sesion(cur, a, ana, _h(cur, d, "09:00"), _h(cur, d, "12:00"))
    _sesion(cur, b, ana, _h(cur, d, "12:00"), _h(cur, d, "14:00"))
    for i in range(3):
        _entrevista(cur, esc, a, ana, _h(cur, d, f"{9 + i}:10"))
    _entrevista(cur, esc, b, ana, _h(cur, d, "12:30"))
    estado, r = api(sup, "GET", f"/api/liquidacion/encuestadores/{ana.participante_id}?mes={mes:%Y-%m}")
    assert estado == 200, r
    assert (r["nombre"], r["mes"], r["ajustes"]) == (ana.nombre, mes.isoformat(), [])
    [dia] = r["dias"]
    assert (dia["dia"], dia["completas"], dia["por_casos"], dia["logueado_s"], dia["minimo_horas_s"], dia["jornal_tipo"],
            dia["jornal"], dia["complemento"], dia["total"]) == (d.isoformat(), 4, 862.5, 18000, 14400, "calificado", 1500.0,
                                                                 637.5, 1500.0)
    assert [(e["codigo"], e["completas"], e["valor_caso"], e["calificado"], e["por_casos"], e["logueado_s"])
            for e in dia["estudios"]] == [(a["codigo"], 3, 200.0, False, 690.0, 10800), (b["codigo"], 1, 150.0, True, 172.5, 7200)]
    assert api(sup, "GET", f"/api/liquidacion/encuestadores/999999999?mes={mes:%Y-%m}")[0] == 404


@pytest.mark.usefixtures("dsn_base")
def test_r104_3_avisos_estudio_sin_valor_y_sin_condicion(cur, esc):
    """Arriba, los avisos: estudios con completas y sin valor (con cuántas) y encuestadores sin condición; también un
    fijo sin parámetros del sistema vigentes (su complemento queda en 0)."""
    mes = _mes_pasado(cur)
    adm = _admin(esc)
    sup = esc.usuario("Sup", roles=("supervisor",))
    nadie, fijo = esc.usuario("Nadie"), esc.usuario("Fijo")
    sin, con = esc.estudio(), esc.estudio()
    _valor(cur, adm, con, mes, "200")
    _condicion(cur, adm, fijo, mes, "fijo")
    d = mes + dt.timedelta(days=3)
    for i in range(2):
        _entrevista(cur, esc, sin, nadie, _h(cur, d, f"1{i}:00"))
    _entrevista(cur, esc, con, fijo, _h(cur, d, "12:00"))
    _sesion(cur, con, fijo, _h(cur, d, "08:00"), _h(cur, d, "16:00"))
    r = _resumen(cur, sup, mes)
    assert [(x["estudio_id"], x["codigo"], x["completas"]) for x in r["avisos"]["estudios_sin_valor"]] == [(sin["id"], sin["codigo"], 2)]
    assert [x["participante_id"] for x in r["avisos"]["sin_condicion"]] == [nadie.participante_id]
    assert [x["participante_id"] for x in r["avisos"]["fijos_sin_parametros"]] == [fijo.participante_id]
    f = _filas(r, nadie, fijo)
    assert (f[fijo.nombre]["complementos"], f[fijo.nombre]["total"]) == (D("0"), D("200.00"))
    _parametros(cur, adm, mes, "1200", "1500", 240, 180)
    _valor(cur, adm, sin, mes, "0")                      # una capacitación: vale 0 y deja de avisar
    r = _resumen(cur, sup, mes)
    assert r["avisos"]["estudios_sin_valor"] == [] and r["avisos"]["fijos_sin_parametros"] == []
    assert _filas(r, fijo)[fijo.nombre]["total"] == D("1200.00")


@pytest.mark.usefixtures("dsn_base")
def test_r104_3_leyenda_literal(api, cur, esc):
    """La leyenda del pedido, tal cual, en la respuesta de la sala y en la pantalla."""
    from invoke.servicios import liquidacion

    spec = (RAIZ / "specs" / "INVOKE 2 — C104 liquidación de los encuestadores.md").read_text()
    assert f"«{LEYENDA}»" in spec and liquidacion.LEYENDA == LEYENDA
    assert f"export const LEYENDA = '{LEYENDA}';" in (RAIZ / "web" / "js" / "liquidacion-reglas.js").read_text()
    sup = esc.usuario("Sup", roles=("supervisor",))
    assert api(sup, "GET", "/api/liquidacion")[1]["leyenda"] == LEYENDA


@pytest.mark.usefixtures("dsn_base")
def test_r104_3_pantalla_en_menos_de_5_segundos(cur, esc):
    """La pantalla carga en menos de 5 segundos con 100 encuestadores y 30.000 completas en el mes (el mes pasado,
    entero), con JIT encendido en la base: el envoltorio lo apaga. Siembra masiva por SQL, en orden cronológico, como
    el test de tiempos del tablero, pero sin disparadores: el cálculo lee solo eventos. Solo con INVOKE_TEST_LENTO=1."""
    import os
    import time

    if not os.environ.get("INVOKE_TEST_LENTO"):
        pytest.skip("test lento: INVOKE_TEST_LENTO=1")
    from invoke.servicios import liquidacion

    mes = _mes_pasado(cur)
    sup = esc.usuario("Sup", roles=("supervisor",))
    cur.execute("RESET ROLE")
    cur.execute("SET LOCAL session_replication_role = replica")
    _sql_varias(cur, SIEMBRA_LIQUIDACION, {"mes": mes, "uid": sup.uid})
    cur.execute("SET LOCAL session_replication_role = origin")
    cur.execute("ANALYZE invoke.evento")
    cur.execute("SET LOCAL jit = on")
    cur.execute("SET ROLE invoke_app")
    completas = db.uno(cur, """SELECT count(*) AS n FROM invoke.evento WHERE tipo = 'disposicion_encuesta'
                               AND datos ->> 'codigo' = '3' AND participante_id >= 900000""")["n"]
    assert completas == 30000
    # Siete veces en la misma conexión, como una del pool que ya atendió varios pedidos: plpgsql guarda el plan y, desde
    # la sexta, podía pasar al genérico (minutos). El tope de 20 s corta ese caso en vez de colgar el test.
    cur.execute("SET LOCAL statement_timeout = '20s'")
    tiempos, t_detalle = [], []
    for _ in range(7):
        t = time.perf_counter()
        r = liquidacion.resumen(cur, sup, f"{mes:%Y-%m}")
        tiempos.append(time.perf_counter() - t)
    for _ in range(6):
        t = time.perf_counter()
        det = liquidacion.encuestador(cur, sup, 900001, f"{mes:%Y-%m}")
        t_detalle.append(time.perf_counter() - t)
    nuestros = [f for f in r["filas"] if f["participante_id"] >= 900000]
    print("liquidación:", [round(x, 2) for x in tiempos], "detalle:", [round(x, 2) for x in t_detalle])
    assert len(nuestros) == 100 and sum(f["completas"] for f in nuestros) == 30000 and len(det["dias"]) == 25
    assert max(tiempos) < 5.0 and max(t_detalle) < 5.0, (tiempos, t_detalle)


@pytest.mark.usefixtures("dsn_base")
def test_r104_3_cada_llamada_con_su_plan(cur):
    """La pantalla carga en menos de 5 segundos también en una conexión del pool que ya la pidió varias veces: las
    funciones de plpgsql que calculan el mes (el resumen, el detalle, el cierre y los ajustes) planifican cada
    llamada con sus valores. Con el plan genérico que plpgsql elige desde la sexta ejecución, el resumen de 100
    encuestadores y 30.000 completas pasaba de un segundo a minutos (el test lento lo mide)."""
    filas = db.todos(cur, """SELECT p.proname, p.proconfig FROM pg_proc p
                             WHERE p.pronamespace = 'invoke'::regnamespace
                               AND p.proname IN ('liquidacion_resumen', 'liquidacion_mes', 'cerrar_liquidacion',
                                                 'liquidacion_ajustes')""")
    assert {f["proname"]: "plan_cache_mode=force_custom_plan" in (f["proconfig"] or []) for f in filas} == {
        "liquidacion_resumen": True, "liquidacion_mes": True, "cerrar_liquidacion": True, "liquidacion_ajustes": True}


def _sql_varias(cur, texto, params):
    for sentencia in (x.strip() for x in texto.split(";\n")):
        if sentencia:
            cur.execute(sentencia, params)


# 100 encuestadores, 10 estudios, los días 1 a 25 del mes: una sesión de 09:00 a 15:00 y 30 intentos cada 12 minutos,
# 12 completas y 18 rechazos, con sus eventos de caso y de llamada. Más la sesión de 30 días antes (la historia que
# recorre el reloj).
SIEMBRA_LIQUIDACION = """
INSERT INTO invoke.usuario (uid, email, nombre, roles)
  SELECT 'liq-' || i, 'liq-' || i || '@equipos.test', 'Liq ' || lpad(i::text, 3, '0'), ARRAY['encuestador'] FROM generate_series(1, 100) i;
INSERT INTO invoke.participante (id, tipo, usuario_uid, nombre)
  SELECT 900000 + i, 'encuestador_webrtc', 'liq-' || i, 'Liq ' || i FROM generate_series(1, 100) i;
INSERT INTO invoke.estudio (id, codigo, nombre, estado, zona_horaria)
  SELECT 900000 + i, 'LIQ' || i, 'Liq ' || i, 'activo', 'America/Montevideo' FROM generate_series(1, 10) i;
INSERT INTO invoke.guia (id, estudio_id, nombre, semilla) SELECT 900000 + i, 900000 + i, 'base', 7 FROM generate_series(1, 10) i;
INSERT INTO invoke.liquidacion_valor_estudio (estudio_id, desde, valor_caso, calificado, creado_por)
  SELECT 900000 + i, %(mes)s::date, 100 + i, i = 1, %(uid)s FROM generate_series(1, 10) i;
INSERT INTO invoke.liquidacion_condicion (usuario_uid, desde, condicion, pct_antiguedad, pct_idiomas, creado_por)
  SELECT 'liq-' || i, %(mes)s::date, CASE WHEN i %% 2 = 0 THEN 'fijo' ELSE 'variable' END, i %% 7, i %% 3, %(uid)s FROM generate_series(1, 100) i;
INSERT INTO invoke.liquidacion_parametros (desde, jornal_minimo, jornal_calificado, minimo_semana_min, minimo_finde_min, creado_por)
  VALUES (%(mes)s::date, 1200, 1500, 240, 180, %(uid)s);
CREATE TEMP TABLE liq_jornada ON COMMIT DROP AS
  SELECT row_number() OVER () AS j, p, d, 900001 + (p %% 10) AS est, ((%(mes)s::date + d - 1) + time '09:00') AT TIME ZONE 'America/Montevideo' AS t0
  FROM generate_series(1, 100) p, generate_series(0, 25) d;
CREATE TEMP TABLE liq_intento ON COMMIT DROP AS
  SELECT row_number() OVER () AS n, j.*, k, j.t0 + make_interval(mins => 12 * k) AS t, CASE WHEN k %% 5 < 2 THEN 3 ELSE 4 END AS enc,
         gen_random_uuid() AS ll
  FROM liq_jornada j, generate_series(0, 29) k WHERE j.d > 0;
INSERT INTO invoke.caso (id, estudio_id, guia_id, propiedades, orden_aleatorio)
  SELECT 90000000 + n, est, est, '{}', random() FROM liq_intento;
INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, participante_id, datos)
  SELECT x.tipo, x.t, x.t, j.est, 900000 + j.p, jsonb_build_object('sesion_id', 'liq-' || j.j)
  FROM liq_jornada j
  CROSS JOIN LATERAL (VALUES ('sesion_iniciada', CASE WHEN j.d = 0 THEN j.t0 - interval '30 days' ELSE j.t0 END),
                             ('sesion_finalizada', CASE WHEN j.d = 0 THEN j.t0 - interval '30 days' ELSE j.t0 END + interval '6 hours')) x(tipo, t)
  ORDER BY x.t;
INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, caso_id, llamada_id, participante_id, datos)
  SELECT x.tipo, x.t, x.t, i.est, 90000000 + i.n, x.ll, 900000 + i.p, x.datos
  FROM liq_intento i
  CROSS JOIN LATERAL (VALUES
    ('caso_asignado', i.t, NULL::uuid, '{}'::jsonb),
    ('llamada_originada', i.t + interval '5 s', i.ll, '{"modo": "preview"}'::jsonb),
    ('llamada_conectada', i.t + interval '20 s', i.ll, '{}'::jsonb),
    ('llamada_finalizada', i.t + interval '8 min', i.ll, '{"causa": 16}'::jsonb),
    ('disposicion_telefono', i.t + interval '8 min 10 s', i.ll, '{"codigo": 4}'::jsonb),
    ('disposicion_encuesta', i.t + interval '8 min 20 s', i.ll, jsonb_build_object('codigo', i.enc, 'origen', 'encuestador')),
    ('caso_liberado', i.t + interval '8 min 30 s', NULL::uuid, '{}'::jsonb)) x(tipo, t, ll, datos)
  ORDER BY x.t
"""

# ═════════════════════════════ R104.4 cierre del mes, ajustes y reapertura ═════════════════════════════

def _meses(cur) -> tuple[dt.date, dt.date, dt.date]:
    """«Noviembre», «diciembre» y el mes actual del ejemplo, relativos a hoy: hace dos meses, el pasado y el actual
    (los dos primeros ya terminaron y se pueden cerrar)."""
    m2 = _hoy(cur).replace(day=1)
    m1 = (m2 - dt.timedelta(days=1)).replace(day=1)
    return (m1 - dt.timedelta(days=1)).replace(day=1), m1, m2


def _texto_mes(mes: dt.date, mayuscula=False) -> str:
    meses = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
             "noviembre", "diciembre")
    t = f"{meses[mes.month - 1]} de {mes.year}"
    return t[0].upper() + t[1:] if mayuscula else t


def _ajustes(cur, u, mes, zona=ZONA):
    return [x for x in db.todos(cur, "SELECT * FROM invoke.liquidacion_mes(%s, %s, %s)", (u.uid, mes, zona))
            if x["clase"] == "ajuste"]


def _lineas(cur, u, mes, cierre=None, zona=ZONA):
    return db.todos(cur, "SELECT * FROM invoke.liquidacion_mes(%s, %s, %s, NULL, %s)", (u.uid, mes, zona, cierre))


def noviembre(cur, esc):
    """El ejemplo del pedido: el 12 de «noviembre» Ana (fija, 10 % + 5 %) hace 3 completas en A ($230 cada una) con
    5 h: $690 por casos y $510 de complemento, $1.200. Beto (variable, 10 % + 5 %) hace 1 completa: $230. Total
    $1.430,00 para 2 encuestadores."""
    m0, m1, m2 = _meses(cur)
    x = cargar_ejemplo_de_ana(cur, esc, m0)
    adm, ana, a = x["adm"], x["ana"], x["a"]
    beto = esc.usuario("Beto")
    _condicion(cur, adm, beto, m0, "variable", "10", "5")
    d12 = m0 + dt.timedelta(days=11)
    _sesion(cur, a, ana, _h(cur, d12, "09:00"), _h(cur, d12, "14:00"))
    x["ana_12"] = [_entrevista(cur, esc, a, ana, _h(cur, d12, f"{9 + i}:10")) for i in range(3)]
    x["beto_12"] = _entrevista(cur, esc, a, beto, _h(cur, d12, "10:30"))
    x.update(beto=beto, sup=esc.usuario("Sup", roles=("supervisor",)), d12=d12, m0=m0, m1=m1, m2=m2)
    return x


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_no_se_cierra_con_estudio_sin_valor_ni_con_el_mes_anterior_abierto(cur, esc):
    """No se puede cerrar un mes si queda un estudio con completas y sin valor, ni si el mes anterior está abierto
    (los cerrados son un tramo seguido desde el primero que se cerró; el primer cierre es libre). Tampoco un mes que
    no terminó, uno ya cerrado, uno anterior al inicio ni con un fijo sin parámetros. El resumen dice lo mismo."""
    x = noviembre(cur, esc)
    adm, m0, m1, m2 = x["adm"], x["m0"], x["m1"], x["m2"]
    m_1 = (m0 - dt.timedelta(days=1)).replace(day=1)
    sin_valor = esc.estudio(codigo="SINVALOR" + m0.strftime("%y%m"))
    _entrevista(cur, esc, sin_valor, x["beto"], _h(cur, x["d12"], "16:00"))
    texto = f"Hay estudios con completas y sin valor del caso: {sin_valor['codigo']}"
    r = _resumen(cur, adm, m0)
    assert (r["puede_cerrar"], r["por_que_no_cerrar"]) == (False, [texto])
    with pytest.raises(psycopg.errors.RaiseException, match=re.escape(texto)), cur.connection.transaction():
        _cerrar(cur, adm, m0)
    _valor(cur, adm, sin_valor, m0, "100")
    # El primer cierre de todos es libre: se cierra el mes anterior al ejemplo, sin nada.
    _cerrar(cur, adm, m_1)
    texto = f"Primero se cierra {_texto_mes(m0)}: el mes anterior está abierto"
    assert _resumen(cur, adm, m1)["por_que_no_cerrar"] == [texto]
    with pytest.raises(psycopg.errors.RaiseException, match=re.escape(texto)), cur.connection.transaction():
        _cerrar(cur, adm, m1)
    otros = {
        m2: f"{_texto_mes(m2, True)} todavía no terminó: se puede cerrar desde el "
            f"{(m2 + dt.timedelta(days=32)).replace(day=1):%d/%m/%Y}",
        m_1: f"{_texto_mes(m_1, True)} ya está cerrado",
        (m_1 - dt.timedelta(days=1)).replace(day=1):
            f"{_texto_mes((m_1 - dt.timedelta(days=1)).replace(day=1), True)} es anterior al inicio de la liquidación "
            f"({_texto_mes(m_1)})",
    }
    for mes, texto in otros.items():
        assert _resumen(cur, adm, mes)["por_que_no_cerrar"] == [texto]
        with pytest.raises(psycopg.errors.RaiseException, match=re.escape(texto)), cur.connection.transaction():
            _cerrar(cur, adm, mes, 0, 0)
    # Un fijo sin parámetros del sistema vigentes tampoco: los parámetros empiezan después del día 12.
    with _como_superusuario(cur):
        cur.execute("SET LOCAL session_replication_role = replica")
        cur.execute("DELETE FROM invoke.liquidacion_parametros")
        cur.execute("SET LOCAL session_replication_role = origin")
    texto = f"Hay fijos sin parámetros del sistema: {x['ana'].nombre}"
    assert _resumen(cur, adm, m0)["por_que_no_cerrar"] == [texto]
    with pytest.raises(psycopg.errors.RaiseException, match=re.escape(texto)), cur.connection.transaction():
        _cerrar(cur, adm, m0)


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_cierre_pide_confirmacion_con_total_y_encuestadores(cur, esc, api):
    """El cierre pide confirmación con el total del mes y la cantidad de encuestadores: la base cierra solo con los
    que se confirmaron, y si cambiaron mientras tanto (una completa más) dice los de ahora y no guarda nada."""
    x = noviembre(cur, esc)
    adm, m0 = x["adm"], x["m0"]
    r = _resumen(cur, adm, m0)
    assert (r["totales"]["total"], r["totales"]["encuestadores"], r["puede_cerrar"], r["por_que_no_cerrar"]) == \
        (D("1430.00"), 2, True, [])
    _entrevista(cur, esc, x["a"], x["beto"], _h(cur, x["d12"], "15:00"))
    with pytest.raises(psycopg.errors.RaiseException, match=re.escape(
            "el total cambió mientras confirmabas: ahora es $1.660,00 para 2 encuestadores")), cur.connection.transaction():
        _cerrar(cur, adm, m0, "1430.00", 2)
    with pytest.raises(psycopg.errors.RaiseException, match="ahora es"), cur.connection.transaction():
        _cerrar(cur, adm, m0, "1660.00", 3)
    assert _resumen(cur, adm, m0)["estado"] == "abierto"
    estado, cuerpo = api(adm, "POST", "/api/liquidacion/cerrar", {"mes": f"{m0:%Y-%m}", "total": 1430, "encuestadores": 2})
    assert estado == 409 and "ahora es $1.660,00 para 2 encuestadores" in cuerpo["error"]
    estado, cuerpo = api(adm, "POST", "/api/liquidacion/cerrar", {"mes": f"{m0:%Y-%m}", "total": "1660.00", "encuestadores": 2})
    assert estado == 200, cuerpo
    r = _resumen(cur, adm, m0)
    assert (r["estado"], r["cierre"]["id"], r["cierre"]["total"], r["cierre"]["encuestadores"], r["cierre"]["cerrado_por"]) == \
        ("cerrado", cuerpo["cierre_id"], D("1660.00"), 2, adm.uid)
    [ev] = db.todos(cur, "SELECT autor, estudio_id, participante_id, datos FROM invoke.evento WHERE tipo = 'liquidacion_cerrada'")
    assert ev == {"autor": adm.uid, "estudio_id": None, "participante_id": None,
                  "datos": {"mes": m0.isoformat(), "cierre_id": cuerpo["cierre_id"], "zona": ZONA, "total": 1660.00,
                            "encuestadores": 2}}


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_el_cierre_guarda_lo_mismo_que_se_veia(cur, esc):
    """Al cerrar se guardan las líneas por encuestador, día y estudio (las mismas que se veían abierto) y las completas
    pagadas; el mes cerrado devuelve lo guardado y no se recalcula: una completa nueva del mes no lo cambia."""
    x = noviembre(cur, esc)
    adm, m0 = x["adm"], x["m0"]
    antes = _lineas(cur, adm, m0)
    cierre = _cerrar(cur, adm, m0)
    assert _lineas(cur, adm, m0) == antes == _lineas(cur, adm, m0, cierre)
    with _como_superusuario(cur):
        completas = db.todos(cur, "SELECT caso_id, participante_id, dia, origen FROM invoke.liquidacion_completa WHERE cierre_id = %s ORDER BY caso_id",
                             (cierre,))
    casos = sorted([c["id"] for c, _ in x["ana_12"]] + [x["beto_12"][0]["id"]])
    assert [c["caso_id"] for c in completas] == casos and {c["dia"] for c in completas} == {x["d12"]}
    _entrevista(cur, esc, x["a"], x["ana"], _h(cur, x["d12"], "13:00"))     # llega tarde (una sincronización)
    r = _resumen(cur, adm, m0)
    assert (r["estado"], r["totales"]["total"], _lineas(cur, adm, m0) == antes) == ("cerrado", D("1430.00"), True)


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_ejemplo_noviembre_correccion_entra_como_ajuste_en_diciembre(cur, esc, api):
    """Se cierra noviembre; en diciembre se corrige una completa del 12 de noviembre. Noviembre no cambia; diciembre
    muestra el ajuste de ese encuestador con su motivo: «Corrección del caso N del 12/11: completa → rechazada,
    −$230,00». A Ana (fija) la misma corrección le baja $230 y le sube el complemento $230: su total no cambia y
    cada peso se explica."""
    from invoke.servicios import reclasificar

    x = noviembre(cur, esc)
    adm, sup, ana, beto, m0, m1 = x["adm"], x["sup"], x["ana"], x["beto"], x["m0"], x["m1"]
    _cerrar(cur, adm, m0)
    caso_b, ll_b = x["beto_12"]
    caso_a, ll_a = x["ana_12"][0]
    reclasificar.corregir(cur, sup, ll_b, 4, "no era completa")
    reclasificar.corregir(cur, sup, ll_a, 4, "no era completa")
    r0 = _resumen(cur, sup, m0)
    assert (r0["estado"], r0["totales"]["total"]) == ("cerrado", D("1430.00"))
    dd = x["d12"].strftime("%d/%m")
    aj = {(a["participante_id"], a["caso_id"]): a for a in _ajustes(cur, sup, m1)}
    assert set(aj) == {(beto.participante_id, caso_b["id"]), (ana.participante_id, caso_a["id"]), (ana.participante_id, None)}
    b = aj[(beto.participante_id, caso_b["id"])]
    assert (b["monto"], b["completas_delta"], b["mes_origen"], b["dia"], b["estudio_id"]) == (D("-230.00"), -1, m0, x["d12"], x["a"]["id"])
    assert b["motivo"] == f"Corrección del caso {caso_b['id']} del {dd}: completa → rechazada, −$230,00"
    assert aj[(ana.participante_id, caso_a["id"])]["motivo"] == f"Corrección del caso {caso_a['id']} del {dd}: completa → rechazada, −$230,00"
    resto = aj[(ana.participante_id, None)]
    assert (resto["monto"], resto["completas_delta"], resto["horas_delta_s"]) == (D("230.00"), 0, 0)
    assert resto["motivo"] == f"Complemento del {dd} recalculado: $510,00 → $740,00, +$230,00"
    r1 = _resumen(cur, sup, m1)
    f = _filas(r1, ana, beto)
    assert (f[beto.nombre]["ajustes"], f[beto.nombre]["total"], f[ana.nombre]["ajustes"], f[ana.nombre]["total"]) == \
        (D("-230.00"), D("-230.00"), D("0.00"), D("0.00"))
    # Un total negativo se muestra así; no se arrastra solo.
    assert r1["totales"]["total"] == D("-230.00")
    # El detalle de la fila, por la ruta.
    estado, det = api(sup, "GET", f"/api/liquidacion/encuestadores/{beto.participante_id}?mes={m1:%Y-%m}")
    assert estado == 200 and [(a["monto"], a["motivo"]) for a in det["ajustes"]] == [(-230.0, b["motivo"])]


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_ajustes_se_recalculan_abierto_y_quedan_fijos_al_cerrar(cur, esc):
    """Los ajustes se calculan de nuevo mientras el mes donde caen está abierto (se deshace la corrección: el ajuste
    desaparece; se vuelve a corregir: vuelve) y quedan fijos cuando se cierra: un cambio posterior sobre el mismo caso
    entra en el mes siguiente, sin tocar lo guardado."""
    from invoke.servicios import reclasificar

    x = noviembre(cur, esc)
    adm, sup, beto, m0, m1, m2 = x["adm"], x["sup"], x["beto"], x["m0"], x["m1"], x["m2"]
    _cerrar(cur, adm, m0)
    caso, ll = x["beto_12"]
    reclasificar.corregir(cur, sup, ll, 4, "no era completa")
    assert [a["monto"] for a in _ajustes(cur, sup, m1)] == [D("-230.00")]
    reclasificar.corregir(cur, sup, ll, 3, "sí era completa")
    assert _ajustes(cur, sup, m1) == []
    reclasificar.corregir(cur, sup, ll, 4, "al final no")
    assert [a["monto"] for a in _ajustes(cur, sup, m1)] == [D("-230.00")]
    cierre1 = _cerrar(cur, adm, m1)
    guardado = _lineas(cur, adm, m1)
    assert [(a["monto"], a["caso_id"]) for a in guardado if a["clase"] == "ajuste"] == [(D("-230.00"), caso["id"])]
    reclasificar.corregir(cur, sup, ll, 3, "era completa, de verdad")
    assert _lineas(cur, adm, m1) == guardado == _lineas(cur, adm, m1, cierre1)
    [a] = _ajustes(cur, sup, m2)
    assert (a["monto"], a["mes_origen"], a["participante_id"]) == (D("230.00"), m0, beto.participante_id)
    assert a["motivo"] == f"Corrección del caso {caso['id']} del {x['d12']:%d/%m}: rechazada → completa, +$230,00"


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_promocion_y_horas_tras_el_cierre(cur, esc):
    """Una promoción de una Interrumpida del mes cerrado suma la completa como ajuste; una sesión del último día que
    se cierra después del cierre (el cierre por vencimiento escribe el fin con la hora del último latido) cambia las
    horas del día: entra como resto del día con sus horas."""
    from invoke.servicios import supervision

    x = noviembre(cur, esc)
    adm, sup, beto, ana, m0, m1 = x["adm"], x["sup"], x["beto"], x["ana"], x["m0"], x["m1"]
    caso, _ = _entrevista(cur, esc, x["a"], beto, _h(cur, x["d12"], "12:00"), codigo=7)
    ultimo = m1 - dt.timedelta(days=1)
    ini = _h(cur, ultimo, "10:00")
    import uuid
    sid = str(uuid.uuid4())
    db.evento(cur, "sesion_iniciada", estudio_id=x["a"]["id"], participante_id=ana.participante_id, ocurrido_en=ini,
              datos={"sesion_id": sid})
    db.evento(cur, "estado_participante", estudio_id=x["a"]["id"], participante_id=ana.participante_id, ocurrido_en=ini,
              datos={"estado": "disponible"})
    _cerrar(cur, adm, m0)
    supervision.promover_parcial(cur, sup, caso["id"], "la terminó")
    db.evento(cur, "sesion_finalizada", estudio_id=x["a"]["id"], participante_id=ana.participante_id,
              ocurrido_en=ini + dt.timedelta(hours=2), datos={"sesion_id": sid, "motivo": "vencida"})
    aj = {(a["participante_id"], a["caso_id"]): a for a in _ajustes(cur, sup, m1)}
    p = aj[(beto.participante_id, caso["id"])]
    assert (p["monto"], p["completas_delta"]) == (D("230.00"), 1)
    assert p["motivo"] == f"Promoción del caso {caso['id']} del {x['d12']:%d/%m}: interrumpida → completa, +$230,00"
    # Al cerrar, la sesión abierta contaba hasta el fin del día; cerrada a las 12:00 son 2 h, que no llegan al mínimo:
    # el complemento del día se cae y el resto lo explica, con las horas.
    [guardada] = [f for f in _lineas(cur, adm, m0) if f["clase"] == "dia" and f["participante_id"] == ana.participante_id
                  and f["dia"] == ultimo]
    h = aj[(ana.participante_id, None)]
    assert (h["dia"], h["horas_delta_s"], h["monto"]) == (ultimo, 7200 - guardada["logueado_s"], -guardada["total"])
    assert guardada["logueado_s"] == 14 * 3600 and guardada["total"] == D("1200.00")
    assert h["motivo"] == f"Complemento del {ultimo:%d/%m} recalculado: $1.200,00 → $0,00, horas 14 h → 2 h, −$1.200,00"


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_ajuste_suma_cuadra_con_redondeo(cur, esc):
    """La suma de los ajustes de un mes es exactamente lo de hoy menos lo cerrado: B vale $150 y Beto tiene 10 % +
    5,25 %; dos completas el mismo día pagan round(2 × 172,875) = $345,75 y cada una, sola, $172,88. Corregida una,
    el día pasa a $172,88 (−$172,87): la fila del intento dice −$172,88 y el resto del día, «Redondeo del dd/mm»,
    +$0,01."""
    from invoke.servicios import reclasificar

    x = noviembre(cur, esc)
    adm, sup, beto, m0, m1 = x["adm"], x["sup"], x["beto"], x["m0"], x["m1"]
    otro = esc.usuario("Otro")
    _condicion(cur, adm, otro, m0, "variable", "10", "5.25")
    d = x["d12"] + dt.timedelta(days=1)
    _, ll = _entrevista(cur, esc, x["b"], otro, _h(cur, d, "10:00"))
    _entrevista(cur, esc, x["b"], otro, _h(cur, d, "11:00"))
    assert _filas(_resumen(cur, adm, m0), otro)[otro.nombre]["total"] == D("345.75")
    _cerrar(cur, adm, m0)
    reclasificar.corregir(cur, sup, ll, 4, "no era completa")
    aj = [a for a in _ajustes(cur, sup, m1) if a["participante_id"] == otro.participante_id]
    assert sorted((a["monto"], a["motivo"].split(":")[0] if a["caso_id"] is None else "intento") for a in aj) == \
        [(D("-172.88"), "intento"), (D("0.01"), f"Redondeo del {d:%d/%m}, +$0,01")]
    assert sum(a["monto"] for a in aj) == D("172.88") - D("345.75")
    assert beto.participante_id not in {a["participante_id"] for a in aj}


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_un_redondeo_congelado_no_es_complemento(cur, esc):
    """Cada peso se explica (DI-252): un «Redondeo» que quedó congelado en un cierre no pasa por complemento en la
    corrección siguiente del mismo día. Otro (variable, 10 % + 5,25 %) hace 4 completas en B el 13: round(4 ×
    172,875) = $691,50. Cerrado noviembre, se corrige una: diciembre trae −$172,88 y «Redondeo del 13/mm, +$0,01».
    Cerrado diciembre, se corrigen dos más: el mes actual trae dos −$172,88 y otra vez «Redondeo», no «Complemento
    recalculado: $0,01 → $0,00» (un variable nunca tuvo complemento)."""
    from invoke.servicios import reclasificar

    x = noviembre(cur, esc)
    adm, sup, m0, m1, m2 = x["adm"], x["sup"], x["m0"], x["m1"], x["m2"]
    otro = esc.usuario("Otro")
    _condicion(cur, adm, otro, m0, "variable", "10", "5.25")
    d = x["d12"] + dt.timedelta(days=1)
    lls = [_entrevista(cur, esc, x["b"], otro, _h(cur, d, f"1{i}:00"))[1] for i in range(4)]
    assert _filas(_resumen(cur, adm, m0), otro)[otro.nombre]["total"] == D("691.50")
    _cerrar(cur, adm, m0)
    reclasificar.corregir(cur, sup, lls[0], 4, "no era completa")

    def del_otro(mes):
        return sorted(((a["monto"], a["motivo"] if a["caso_id"] is None else "intento")
                       for a in _ajustes(cur, sup, mes) if a["participante_id"] == otro.participante_id),
                      key=lambda t: (t[0], t[1]))

    redondeo = (D("0.01"), f"Redondeo del {d:%d/%m}, +$0,01")
    assert del_otro(m1) == [(D("-172.88"), "intento"), redondeo]
    _cerrar(cur, adm, m1)
    reclasificar.corregir(cur, sup, lls[1], 4, "no era completa")
    reclasificar.corregir(cur, sup, lls[2], 4, "no era completa")
    aj = del_otro(m2)
    assert aj == [(D("-172.88"), "intento"), (D("-172.88"), "intento"), redondeo]
    # Lo cerrado (691,50) + lo congelado en diciembre (−172,87) + lo de ahora (−345,75) = una completa sola, 172,88.
    assert D("691.50") + D("-172.87") + sum(m for m, _ in aj) == D("172.88")


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_corregir_y_rehacer_la_entrevista(cur, esc):
    """El flujo de «Corregir» (18): cerrado noviembre, la supervisión le aplica 18 a la completa de Beto del 12 y Beto
    rehace la entrevista del mismo caso el 4 de diciembre. Diciembre le paga la completa nueva por casos ($230) y el
    ajuste dice por qué se le resta la de noviembre: «completa → corregir», no «completa → completa»."""
    from invoke.servicios import supervision

    x = noviembre(cur, esc)
    adm, sup, beto, m0, m1 = x["adm"], x["sup"], x["beto"], x["m0"], x["m1"]
    _cerrar(cur, adm, m0)
    caso, _ = x["beto_12"]
    supervision.aplicar_estado_extendido(cur, sup, caso["id"], 18, "retomar")
    d4 = m1 + dt.timedelta(days=3)
    _entrevista(cur, esc, x["a"], beto, _h(cur, d4, "10:00"), caso=caso)
    aj = [(a["monto"], a["dia"], a["motivo"]) for a in _ajustes(cur, sup, m1)]
    assert aj == [(D("-230.00"), x["d12"],
                   f"Estado extendido «Corregir» del caso {caso['id']} del {x['d12']:%d/%m}: completa → corregir, −$230,00")]
    f = _filas(_resumen(cur, sup, m1), beto)[beto.nombre]
    assert (f["completas"], f["por_casos"], f["ajustes"], f["total"]) == (1, D("230.00"), D("-230.00"), D("0.00"))


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_no_se_reabre_si_el_siguiente_esta_cerrado(cur, esc, api):
    """Solo el último mes cerrado: para reabrir noviembre con diciembre cerrado, primero se reabre diciembre. El
    botón lo explica (el resumen trae el porqué) y la ruta responde 409 con el mismo texto."""
    x = noviembre(cur, esc)
    adm, m0, m1 = x["adm"], x["m0"], x["m1"]
    _cerrar(cur, adm, m0)
    _cerrar(cur, adm, m1)
    texto = f"Para reabrir {_texto_mes(m0)}, primero se reabre {_texto_mes(m1)}"
    r = _resumen(cur, adm, m0)
    assert (r["puede_reabrir"], r["por_que_no_reabrir"]) == (False, [texto])
    with pytest.raises(psycopg.errors.RaiseException, match=re.escape(texto)), cur.connection.transaction():
        _reabrir(cur, adm, m0)
    estado, cuerpo = api(adm, "POST", "/api/liquidacion/reabrir", {"mes": f"{m0:%Y-%m}", "motivo": "x", "total": 1430})
    assert estado == 409 and cuerpo["error"] == texto
    assert _resumen(cur, adm, m1)["puede_reabrir"] is True
    _reabrir(cur, adm, m1)
    assert _resumen(cur, adm, m0)["puede_reabrir"] is True
    texto = f"{_texto_mes(m1, True)} no está cerrado"
    assert _resumen(cur, adm, m1)["por_que_no_reabrir"] == [texto]
    with pytest.raises(psycopg.errors.RaiseException, match=re.escape(texto)), cur.connection.transaction():
        _reabrir(cur, adm, m1, total=0)


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_reabrir_pide_motivo_y_el_total_cerrado(cur, esc, api):
    """Reabrir pide el motivo y muestra el total cerrado que se va a reabrir: sin motivo no reabre, y con otro total
    (una pantalla vieja) tampoco. El hecho liquidacion_reabierta guarda quién, cuándo, motivo, el cierre y su total."""
    x = noviembre(cur, esc)
    adm, m0 = x["adm"], x["m0"]
    cierre = _cerrar(cur, adm, m0)
    for motivo in ("", "   ", None):
        with pytest.raises(psycopg.errors.RaiseException, match="reabrir un mes pide un motivo"), cur.connection.transaction():
            _reabrir(cur, adm, m0, motivo=motivo)
    assert api(adm, "POST", "/api/liquidacion/reabrir", {"mes": f"{m0:%Y-%m}", "motivo": " ", "total": 1430})[0] == 400
    texto = f"el cierre de {_texto_mes(m0)} es de $1.430,00: volvé a cargar la pantalla antes de reabrirlo"
    with pytest.raises(psycopg.errors.RaiseException, match=re.escape(texto)), cur.connection.transaction():
        _reabrir(cur, adm, m0, total="1200")
    estado, cuerpo = api(adm, "POST", "/api/liquidacion/reabrir", {"mes": f"{m0:%Y-%m}", "motivo": "  faltaba una corrección ",
                                                                   "total": 1430})
    assert estado == 200, cuerpo
    ev = db.uno(cur, "SELECT id, autor, datos FROM invoke.evento WHERE tipo = 'liquidacion_reabierta'")
    assert (ev["id"], ev["autor"]) == (cuerpo["evento_id"], adm.uid)
    assert ev["datos"] == {"mes": m0.isoformat(), "motivo": "faltaba una corrección", "cierre_id": cierre, "total_cerrado": 1430.00}
    assert _resumen(cur, adm, m0)["estado"] == "abierto"


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_ejemplo_reabrir_noviembre_absorbe_el_ajuste(cur, esc):
    """Noviembre cerrado, diciembre abierto con un ajuste de −$230 que viene de noviembre. Se reabre noviembre: el
    ajuste desaparece de diciembre y noviembre muestra la corrección en su día. El cierre anterior no se borra: sus
    líneas siguen y su descarga también; al volver a cerrarlo se guarda un cierre nuevo."""
    from invoke.servicios import reclasificar

    x = noviembre(cur, esc)
    adm, sup, beto, ana, m0, m1 = x["adm"], x["sup"], x["beto"], x["ana"], x["m0"], x["m1"]
    viejo = _cerrar(cur, adm, m0)
    guardado = _lineas(cur, adm, m0)
    reclasificar.corregir(cur, sup, x["beto_12"][1], 4, "no era completa")
    assert [a["monto"] for a in _ajustes(cur, sup, m1)] == [D("-230.00")]
    _reabrir(cur, adm, m0)
    assert _ajustes(cur, sup, m1) == []
    r = _resumen(cur, sup, m0)
    f = _filas(r, ana, beto)
    assert (r["estado"], r["totales"]["total"], beto.nombre in f, f[ana.nombre]["total"]) == ("abierto", D("1200.00"), False, D("1200.00"))
    assert _lineas(cur, adm, m0, viejo) == guardado
    nuevo = _cerrar(cur, adm, m0)
    assert nuevo != viejo and _resumen(cur, adm, m0)["cierre"]["id"] == nuevo
    with _como_superusuario(cur):
        assert db.uno(cur, "SELECT count(*) AS n FROM invoke.liquidacion_cierre WHERE mes = %s", (m0,))["n"] == 2


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_historial_de_cierres_y_reaperturas(cur, esc, api):
    """La pantalla del mes muestra su historial de cierres y reaperturas: quién, cuándo, total, encuestadores y
    motivo, en orden; el vigente marcado. Lo da la ruta del resumen."""
    x = noviembre(cur, esc)
    adm, m0 = x["adm"], x["m0"]
    otra = _admin(esc, "Otra")
    c1 = _cerrar(cur, adm, m0)
    _reabrir(cur, otra, m0, motivo="faltaba una corrección")
    c2 = _cerrar(cur, otra, m0)
    estado, r = api(x["sup"], "GET", f"/api/liquidacion?mes={m0:%Y-%m}")
    assert estado == 200
    h = [(e["tipo"], e["autor"], e["quien"], e["cierre_id"], e["total"], e["encuestadores"], e["motivo"], e["vigente"])
         for e in r["historial"]]
    assert h == [("cerrado", adm.uid, adm.nombre, c1, 1430.0, 2, None, False),
                 ("reabierto", otra.uid, otra.nombre, c1, 1430.0, 2, "faltaba una corrección", False),
                 ("cerrado", otra.uid, otra.nombre, c2, 1430.0, 2, None, True)]
    assert all(e["cuando"] for e in r["historial"])
    assert (r["cierre"]["id"], r["cierre"]["nombre"]) == (c2, otra.nombre)
    assert _resumen(cur, adm, x["m1"])["historial"] == []


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_auditoria_del_cierre_y_la_reapertura(cur, esc):
    """Los dos hechos quedan en la auditoría, con solo agregados (DI-249)."""
    x = noviembre(cur, esc)
    adm, m0 = x["adm"], x["m0"]
    _cerrar(cur, adm, m0)
    _reabrir(cur, adm, m0, motivo="faltaba una corrección")
    evs = db.todos(cur, "SELECT tipo, datos FROM invoke.evento WHERE tipo IN ('liquidacion_cerrada', 'liquidacion_reabierta') ORDER BY id")
    assert [e["tipo"] for e in evs] == ["liquidacion_cerrada", "liquidacion_reabierta"]
    assert dom.PLANTILLAS["liquidacion_cerrada"]({"datos": evs[0]["datos"]}, None) == \
        f"Liquidación de {_texto_mes(m0)} cerrada: $1.430,00, 2 encuestadores"
    assert dom.PLANTILLAS["liquidacion_reabierta"]({"datos": evs[1]["datos"]}, None) == \
        f"Liquidación de {_texto_mes(m0)} reabierta (el cierre era de $1.430,00): faltaba una corrección"
    assert {"liquidacion_cerrada", "liquidacion_reabierta"} <= set(dom.CATEGORIAS["Liquidación"]) and \
        {"liquidacion_cerrada", "liquidacion_reabierta"} <= dom.OPERATIVOS


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_cierres_a_la_vez(dsn_base):
    """Dos administradores cierran el mismo mes a la vez: el candado de la liquidación los ordena; el segundo espera,
    ve el mes cerrado y no guarda nada. (Un mes lejano y vacío de la base compartida; se limpia al final.)"""
    import threading
    import time
    import uuid

    from psycopg.rows import dict_row

    uid = f"uid-{uuid.uuid4().hex[:10]}"
    mes = dt.date(2001, 1, 1)
    with psycopg.connect(dsn_base, autocommit=True) as c:
        c.execute("INSERT INTO invoke.usuario (uid, email, nombre, roles) VALUES (%s, %s, 'Adm', ARRAY['administrador'])",
                  (uid, f"{uid}@equipos.test"))
    res = {}
    try:
        with psycopg.connect(dsn_base, row_factory=dict_row) as a:
            a.execute("SET ROLE invoke_app")
            a.execute("SELECT invoke.cerrar_liquidacion(%s, %s, %s, 0, 0)", (uid, mes, ZONA))

            def segundo():
                try:
                    with psycopg.connect(dsn_base) as b:
                        b.execute("SET ROLE invoke_app")
                        b.execute("SELECT invoke.cerrar_liquidacion(%s, %s, %s, 0, 0)", (uid, mes, ZONA))
                    res["b"] = "ok"
                except psycopg.Error as ex:
                    res["b"] = str(ex).splitlines()[0]

            h = threading.Thread(target=segundo)
            h.start()
            time.sleep(0.8)
            assert "b" not in res          # espera el candado
            a.commit()
            h.join(30)
        assert res["b"] == "Enero de 2001 ya está cerrado"
        with psycopg.connect(dsn_base) as c:
            assert c.execute("SELECT count(*) FROM invoke.liquidacion_cierre WHERE mes = %s", (mes,)).fetchone()[0] == 1
    finally:
        with psycopg.connect(dsn_base, autocommit=True) as c:
            c.execute("SET session_replication_role = replica")
            ids = [r[0] for r in c.execute("SELECT id FROM invoke.liquidacion_cierre WHERE cerrado_por = %s", (uid,))]
            c.execute("DELETE FROM invoke.liquidacion_completa WHERE cierre_id = ANY (%s)", (ids,))
            c.execute("DELETE FROM invoke.liquidacion_linea WHERE cierre_id = ANY (%s)", (ids,))
            c.execute("DELETE FROM invoke.evento WHERE tipo IN ('liquidacion_cerrada', 'liquidacion_reabierta') AND autor = %s", (uid,))
            c.execute("DELETE FROM invoke.liquidacion_cierre WHERE id = ANY (%s)", (ids,))
            c.execute("DELETE FROM invoke.usuario WHERE uid = %s", (uid,))


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_solo_administracion_cierra_y_reabre(cur, esc, api):
    """La supervisión ve la liquidación pero no cierra ni reabre: la base lo rechaza (insufficient_privilege), la ruta
    da 403 y el resumen lo dice para el botón."""
    x = noviembre(cur, esc)
    adm, sup, m0 = x["adm"], x["sup"], x["m0"]
    r = _resumen(cur, sup, m0)
    assert (r["puede_cerrar"], r["por_que_no_cerrar"]) == (False, ["Solo la administración cierra el mes"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo la administración cierra el mes"), cur.connection.transaction():
        _cerrar(cur, sup, m0)
    assert api(sup, "POST", "/api/liquidacion/cerrar", {"mes": f"{m0:%Y-%m}", "total": 1430, "encuestadores": 2})[0] == 403
    _cerrar(cur, adm, m0)
    r = _resumen(cur, sup, m0)
    assert (r["puede_reabrir"], r["por_que_no_reabrir"]) == (False, ["Solo la administración reabre el mes"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo la administración reabre el mes"), cur.connection.transaction():
        _reabrir(cur, sup, m0, total=1430)
    assert api(sup, "POST", "/api/liquidacion/reabrir", {"mes": f"{m0:%Y-%m}", "motivo": "x", "total": 1430})[0] == 403
    # Cuerpos mal formados: 400 antes de llegar a la base.
    for cuerpo in ({}, {"mes": f"{m0:%Y-%m}"}, {"mes": f"{m0:%Y-%m}", "total": "1.430,00", "encuestadores": 2},
                   {"mes": f"{m0:%Y-%m}", "total": 1430, "encuestadores": "2"}, {"mes": f"{m0:%Y-%m}", "total": 1430.001, "encuestadores": 2},
                   {"mes": f"{m0:%Y-%m}", "total": "1e30", "encuestadores": 2}, {"mes": f"{m0:%Y-%m}", "total": 10 ** 30, "encuestadores": 2}):
        assert api(adm, "POST", "/api/liquidacion/cerrar", cuerpo)[0] == 400, cuerpo


@pytest.mark.usefixtures("dsn_base")
def test_r104_4_cierre_inmutable_y_hechos_falsos_rechazados(cur, esc):
    """Lo guardado en un cierre no cambia: UPDATE, DELETE y TRUNCATE fallan aunque los intente el dueño, y la
    aplicación no lo lee ni lo escribe directo. Un liquidacion_cerrada o liquidacion_reabierta escrito a mano no
    entra: el cierre lo escribe solo cerrar_liquidacion y la reapertura pide motivo y el último mes cerrado."""
    x = noviembre(cur, esc)
    adm, m0, m1 = x["adm"], x["m0"], x["m1"]
    cierre = _cerrar(cur, adm, m0)
    for tabla, cambio in (("liquidacion_cierre", "total = 0"), ("liquidacion_linea", "monto = 0"),
                          ("liquidacion_completa", "dia = dia")):
        with _como_superusuario(cur):
            for sql, op in ((f"UPDATE invoke.{tabla} SET {cambio}", "UPDATE"), (f"DELETE FROM invoke.{tabla}", "DELETE"),
                            (f"TRUNCATE invoke.{tabla} CASCADE", "TRUNCATE")):
                with pytest.raises(psycopg.errors.RaiseException, match=r"liquidacion_\w+ es inmutable: " + op), \
                        cur.connection.transaction():
                    cur.execute(sql)
        for sql in (f"SELECT * FROM invoke.{tabla}", f"INSERT INTO invoke.{tabla} DEFAULT VALUES"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
                cur.execute(sql)

    def falso(error, tipo, datos, autor=adm.uid, **kw):
        with pytest.raises(error), cur.connection.transaction():
            db.evento(cur, tipo, autor=autor, datos=datos, **kw)

    bueno = {"mes": m0.isoformat(), "cierre_id": cierre, "zona": ZONA, "total": 1430.0, "encuestadores": 2}
    falso(psycopg.errors.CheckViolation, "liquidacion_cerrada", bueno)                         # ya tiene su hecho
    falso(psycopg.errors.CheckViolation, "liquidacion_cerrada", {**bueno, "cierre_id": 999999})
    falso(psycopg.errors.CheckViolation, "liquidacion_cerrada", {**bueno, "mes": m1.isoformat()})
    falso(psycopg.errors.CheckViolation, "liquidacion_cerrada", {**bueno, "detalle": [1]})
    falso(psycopg.errors.InsufficientPrivilege, "liquidacion_cerrada", bueno, autor=x["sup"].uid)
    falso(psycopg.errors.CheckViolation, "liquidacion_reabierta", {"mes": m0.isoformat()})
    falso(psycopg.errors.CheckViolation, "liquidacion_reabierta", {"mes": m1.isoformat(), "motivo": "x"})
    falso(psycopg.errors.CheckViolation, "liquidacion_reabierta", {"mes": m0.isoformat(), "motivo": "x"},
          participante_id=x["ana"].participante_id)
    # Una reapertura con motivo del último cerrado sí entra (como la de la función), y el disparador completa el cierre.
    db.evento(cur, "liquidacion_reabierta", autor=adm.uid, datos={"mes": m0.isoformat(), "motivo": "a mano", "total_cerrado": 1})
    ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'liquidacion_reabierta'")
    assert ev["datos"] == {"mes": m0.isoformat(), "motivo": "a mano", "cierre_id": cierre, "total_cerrado": 1430.0}
    for firma in ("liquidacion_ajustes(date)", "liquidacion_viva(date, text, bigint[])",
                  "liquidacion_cambios(bigint, date, text, bigint[])", "liquidacion_codigo_vigente(bigint, bigint)",
                  "liquidacion_motivos_cierre(date, text)", "liquidacion_motivos_reapertura(date)"):
        assert db.uno(cur, "SELECT has_function_privilege('invoke_app', %s, 'EXECUTE') AS ok", (f"invoke.{firma}",))["ok"] is False


# ═════════════════════════════ R104.5 descarga ═════════════════════════════

@pytest.fixture
def bajar(monkeypatch):
    """POST /api/liquidacion/descargar con el usuario de desarrollo: (estado, cabeceras, cuerpo en bytes o el json del
    error)."""
    from invoke import api as rutas
    from invoke.enrutador import Peticion

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")

    def llamar(u, cuerpo):
        r = rutas.despachar(Peticion("POST", "/api/liquidacion/descargar", {}, json.dumps(cuerpo).encode(),
                                     {"X-Dev-Uid": u.uid}))
        cab = {**r.cabeceras, "Content-Type": r.tipo}
        if r.tipo.startswith("application/json"):
            return r.estado, cab, json.loads(r.cuerpo)
        return r.estado, cab, r.cuerpo
    return llamar


def _libro(cuerpo: bytes):
    import io

    from openpyxl import load_workbook

    return load_workbook(io.BytesIO(cuerpo))


def _filas_hoja(ws, desde: int) -> list[list]:
    return [list(f) for f in ws.iter_rows(min_row=desde, values_only=True)]


def _encabezado(ws, titulo="Encuestador") -> int:
    """La fila del encabezado (la primera que empieza con «Encuestador»)."""
    return next(i for i, f in enumerate(ws.iter_rows(values_only=True), start=1) if f and f[0] == titulo)


def _csv(cuerpo: bytes) -> list[dict]:
    import csv
    import io

    assert cuerpo.startswith("\ufeff".encode())
    texto = cuerpo.decode("utf-8")[1:]
    assert "\r\n" in texto and "\n" not in texto.replace("\r\n", "")
    return list(csv.DictReader(io.StringIO(texto, newline=""), delimiter=";"))


def _archivo(cab) -> str:
    return re.fullmatch(r'attachment; filename="(.+)"', cab["Content-Disposition"]).group(1)


def ana_en_el_mes(cur, esc, mes):
    """El ejemplo de Ana en la primera semana completa de `mes` (lunes, martes, sábado y domingo): $4.240,00."""
    lun = mes + dt.timedelta(days=(8 - mes.isoweekday()) % 7)
    s = {"lun": lun, "mar": lun + dt.timedelta(days=1), "sab": lun + dt.timedelta(days=5), "dom": lun + dt.timedelta(days=6)}
    x = cargar_ejemplo_de_ana(cur, esc, mes)
    x["lunes_a"] = jornada_de_ana(cur, esc, x, s)
    x["sup"] = esc.usuario("Sup", roles=("supervisor",))
    return x, s


def _seg(v) -> int | None:
    """Una duración de una celda [h]:mm, en segundos (openpyxl la lee como timedelta, time o días)."""
    if v is None:
        return None
    if isinstance(v, dt.timedelta):
        return round(v.total_seconds())
    if isinstance(v, dt.time):
        return v.hour * 3600 + v.minute * 60 + v.second
    return round(v * 86400)


@pytest.mark.usefixtures("dsn_base")
def test_r104_5_excel_tres_hojas_con_la_leyenda_primero(cur, esc, bajar):
    """Un Excel con tres hojas (resumen por encuestador, detalle diario y ajustes) y la leyenda de R104.3 en la primera,
    en A1 y en negrita; arriba de la tabla, el mes, su estado y la zona. El encabezado queda congelado."""
    mes = _mes_pasado(cur)
    x, _ = ana_en_el_mes(cur, esc, mes)
    estado, cab, cuerpo = bajar(x["sup"], {"mes": f"{mes:%Y-%m}", "formato": "xlsx"})
    assert estado == 200, cuerpo
    from invoke.servicios import tablero_excel

    assert cab["Content-Type"] == tablero_excel.TIPO_XLSX
    wb = _libro(cuerpo)
    assert wb.sheetnames == ["Resumen", "Detalle diario", "Ajustes"]
    ws = wb["Resumen"]
    assert ws["A1"].value == LEYENDA and ws["A1"].font.bold
    arriba = {f[0]: f[1] for f in ws.iter_rows(min_row=2, max_row=4, values_only=True)}
    assert arriba["Mes"] == _texto_mes(mes) and arriba["Zona"] == ZONA
    assert arriba["Estado"].startswith("Abierto: cifras al ")
    h = _encabezado(ws)
    assert _filas_hoja(ws, h)[0] == ["Encuestador", "Condición", "Completas", "Por casos", "Complementos", "Ajustes", "Total"]
    assert ws.freeze_panes == f"A{h + 1}"
    d = wb["Detalle diario"]
    assert _filas_hoja(d, 1)[0] == ["Encuestador", "Día", "Estudio", "Completas", "Valor del caso", "Antigüedad %", "Idiomas %",
                                    # C107: son horas trabajadas.
                                    "Por casos", "Horas trabajadas del estudio", "Horas trabajadas del día", "Por casos del día", "Mínimo de horas",
                                    "Jornal", "Jornal $", "Complemento", "Total del día"]
    assert d.freeze_panes == "A2"
    assert _filas_hoja(wb["Ajustes"], 1) == [["Encuestador", "Mes de origen", "Día", "Caso", "Motivo", "Monto"]]


@pytest.mark.usefixtures("dsn_base")
def test_r104_5_excel_de_un_mes_entero_en_segundos(cur, esc):
    """La descarga es directa (sin la cola) y pasa por Hosting, que corta a los 60 s: el Excel de un mes de 100
    encuestadores (unas 3.000 filas del detalle, casi todas las columnas con formato) se arma en pocos segundos. Con
    el lunes de Ana repetido 3.000 veces; el formato queda en la fila que corresponde, también en la última."""
    import time

    from invoke.servicios import liquidacion

    mes = _mes_pasado(cur)
    x, _ = ana_en_el_mes(cur, esc, mes)
    datos = liquidacion._armar(cur, x["sup"], mes, None)
    primera = datos["detalle"][0]
    datos["detalle"] = [dict(primera) for _ in range(3000)]
    t = time.perf_counter()
    cuerpo = liquidacion.a_xlsx(datos)
    tiempo = time.perf_counter() - t
    assert tiempo < 10.0, tiempo
    d = _libro(cuerpo)["Detalle diario"]
    assert d.max_row == 3001
    for fila in (2, 3001):
        assert (d.cell(fila, 8).value, d.cell(fila, 8).number_format) == (float(primera["por_casos"]), "#,##0.00")
        assert d.cell(fila, 6).number_format == "0.00" and d.cell(fila, 9).number_format == "[h]:mm"


@pytest.mark.usefixtures("dsn_base")
def test_r104_5_excel_y_csv_con_los_montos_de_ana(cur, esc, bajar):
    """Los montos del ejemplo de Ana, exactos, en las dos descargas: lunes $862,50 + $337,50 = $1.200,00 (3 en A y 1 en
    B); martes $460,00; sábado $1.200,00 (3 h exactas, ninguna completa); domingo $1.380,00. Mes $4.240,00. Las
    columnas del día van solo en la primera fila de cada día: la suma de «Total del día» da el mes."""
    mes = _mes_pasado(cur)
    x, s = ana_en_el_mes(cur, esc, mes)
    ana, a, b = x["ana"], x["a"], x["b"]
    estado, _, cuerpo = bajar(x["sup"], {"mes": f"{mes:%Y-%m}", "formato": "xlsx"})
    assert estado == 200, cuerpo
    wb = _libro(cuerpo)
    ws = wb["Resumen"]
    filas = _filas_hoja(ws, _encabezado(ws) + 1)
    [fila] = [f for f in filas if f[0] == ana.nombre]
    assert fila[1] == "fijo" and fila[2] == 12
    assert [D(str(v)) for v in fila[3:]] == [D("2702.50"), D("1537.50"), D("0"), D("4240.00")]
    assert filas[-1][0] == "Total" and D(str(filas[-1][6])) == D(str(sum(D(str(f[6])) for f in filas[:-1])))
    assert ws.cell(row=_encabezado(ws) + 1, column=4).number_format == "#,##0.00"
    det = [f for f in _filas_hoja(wb["Detalle diario"], 2) if f[0] == ana.nombre]
    dias = [(f[1].date(), f[2], f[3]) for f in det]
    assert dias == [(s["lun"], a["codigo"], 3), (s["lun"], b["codigo"], 1), (s["mar"], a["codigo"], 2), (s["sab"], a["codigo"], 0),
                    (s["dom"], a["codigo"], 6)]
    lun_a, lun_b, mar, sab, dom_ = det
    # Estudio por estudio: el valor, los sobreprecios, el por casos sin redondear y las horas del estudio.
    assert [D(str(v)) for v in lun_a[4:8]] == [D("200"), D("10"), D("5"), D("690")] and _seg(lun_a[8]) == 3 * 3600
    assert [D(str(v)) for v in lun_b[4:8]] == [D("150"), D("10"), D("5"), D("172.5")] and _seg(lun_b[8]) == 2 * 3600
    # El día, solo en su primera fila: horas, por casos del día, mínimo, jornal, complemento y total.
    assert _seg(lun_a[9]) == 5 * 3600 and _seg(lun_a[11]) == 4 * 3600
    assert (D(str(lun_a[10])), lun_a[12], D(str(lun_a[13])), D(str(lun_a[14])), D(str(lun_a[15]))) == \
        (D("862.50"), "común", D("1200"), D("337.50"), D("1200.00"))
    assert lun_b[9:] == [None] * 7
    assert [D(str(f[15])) for f in (mar, sab, dom_)] == [D("460.00"), D("1200.00"), D("1380.00")]
    assert _seg(sab[11]) == 3 * 3600 and D(str(sab[14])) == D("1200.00")
    assert sum(D(str(f[15])) for f in det if f[15] is not None) == D("4240.00")
    hoja = wb["Detalle diario"]
    assert hoja.cell(row=2, column=9).number_format == "[h]:mm" and hoja.cell(row=2, column=6).number_format == "0.00"
    # El CSV del detalle: los mismos números, con coma decimal, y las horas en h:mm y en segundos.
    estado, cab, cuerpo = bajar(x["sup"], {"mes": f"{mes:%Y-%m}", "formato": "csv"})
    assert estado == 200 and cab["Content-Type"].startswith("text/csv")
    filas = [f for f in _csv(cuerpo) if f["encuestador"] == ana.nombre]
    assert list(filas[0]) == ["encuestador", "dia", "estudio", "completas", "valor_caso", "antiguedad_pct", "idiomas_pct",
                              "por_casos", "horas_estudio", "horas_estudio_s", "horas_dia", "horas_dia_s", "por_casos_dia",
                              "minimo_horas", "minimo_horas_s", "jornal_tipo", "jornal", "complemento", "total_dia"]
    l = filas[0]
    assert (l["dia"], l["estudio"], l["completas"], l["valor_caso"], l["antiguedad_pct"], l["por_casos"], l["horas_estudio"],
            l["horas_estudio_s"], l["horas_dia"], l["horas_dia_s"], l["por_casos_dia"], l["minimo_horas"], l["jornal_tipo"],
            l["jornal"], l["complemento"], l["total_dia"]) == \
        (s["lun"].isoformat(), a["codigo"], "3", "200,00", "10,00", "690,00", "3:00", "10800", "5:00", "18000", "862,50",
         "4:00", "comun", "1200,00", "337,50", "1200,00")
    assert filas[1]["total_dia"] == "" and filas[2]["horas_dia"] == "3:30" and filas[2]["total_dia"] == "460,00"
    assert sum(D(f["total_dia"].replace(",", ".")) for f in filas if f["total_dia"]) == D("4240.00")


def test_r104_5_nombre_dice_mes_y_estado():
    """El nombre dice el mes y si está cerrado, como el pedido; un cierre anterior ya reabierto lleva su número."""
    from invoke.servicios import liquidacion

    assert liquidacion.nombre_archivo(dt.date(2026, 12, 1), "abierta", "xlsx") == "liquidacion_2026-12_abierta.xlsx"
    assert liquidacion.nombre_archivo(dt.date(2026, 11, 1), "cerrada", "xlsx") == "liquidacion_2026-11_cerrada.xlsx"
    assert liquidacion.nombre_archivo(dt.date(2026, 11, 1), "cerrada", "csv") == "liquidacion_2026-11_cerrada.csv"
    assert liquidacion.nombre_archivo(dt.date(2026, 11, 1), "cerrada", "xlsx", 1) == "liquidacion_2026-11_cerrada_cierre-1.xlsx"


@pytest.mark.usefixtures("dsn_base")
def test_r104_5_nombre_del_archivo_lo_da_el_servidor(cur, esc, api, bajar):
    """Con «noviembre» cerrado y «diciembre» abierto: liquidacion_<noviembre>_cerrada.xlsx y
    liquidacion_<diciembre>_abierta.xlsx, en el Content-Disposition y en el resumen (para el botón)."""
    x = noviembre(cur, esc)
    adm, sup, m0, m1 = x["adm"], x["sup"], x["m0"], x["m1"]
    _cerrar(cur, adm, m0)
    for mes, estado in ((m0, "cerrada"), (m1, "abierta")):
        for formato in ("xlsx", "csv"):
            codigo, cab, _ = bajar(sup, {"mes": f"{mes:%Y-%m}", "formato": formato})
            assert codigo == 200 and _archivo(cab) == f"liquidacion_{mes:%Y-%m}_{estado}.{formato}"
        assert api(sup, "GET", f"/api/liquidacion?mes={mes:%Y-%m}")[1]["nombre"] == {
            "xlsx": f"liquidacion_{mes:%Y-%m}_{estado}.xlsx", "csv": f"liquidacion_{mes:%Y-%m}_{estado}.csv"}


@pytest.mark.usefixtures("dsn_base")
def test_r104_5_nombre_del_servidor_aunque_la_pantalla_quede_vieja(cur, esc, api, bajar):
    """El nombre dice el mes y si está cerrado, también si la pantalla quedó vieja: el supervisor abrió «noviembre»
    abierto (el resumen dice _abierta), la administración lo cierra y él, sin recargar, baja el Excel. El servidor
    arma el cierre y lo nombra _cerrada en el Content-Disposition; la web guarda el archivo con ese nombre (el de la
    pantalla queda de respaldo: tests/js/c104.test.mjs)."""
    x = noviembre(cur, esc)
    adm, sup, m0 = x["adm"], x["sup"], x["m0"]
    pantalla = api(sup, "GET", f"/api/liquidacion?mes={m0:%Y-%m}")[1]
    assert pantalla["nombre"]["xlsx"] == f"liquidacion_{m0:%Y-%m}_abierta.xlsx"
    _cerrar(cur, adm, m0)
    codigo, cab, cuerpo = bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "xlsx"})
    assert codigo == 200 and _archivo(cab) == f"liquidacion_{m0:%Y-%m}_cerrada.xlsx"
    arriba = {f[0]: f[1] for f in _libro(cuerpo)["Resumen"].iter_rows(min_row=2, max_row=4, values_only=True)}
    assert arriba["Estado"].startswith("Cerrado el ")


@pytest.mark.usefixtures("dsn_base")
def test_r104_5_cada_descarga_deja_un_evento(cur, esc, bajar):
    """Cada descarga deja un evento con quién, qué mes, qué estado y qué formato (sin montos), que la auditoría traduce.
    La investigación y el encuestador no descargan (403, sin evento); un pedido mal formado tampoco deja nada. Un
    liquidacion_descargada escrito a mano solo entra si dice el estado que dice la base."""
    x = noviembre(cur, esc)
    adm, sup, m0, m1 = x["adm"], x["sup"], x["m0"], x["m1"]
    inv = _sin_participante(cur, "Ines", ("investigador",))
    cierre = _cerrar(cur, adm, m0)
    assert bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "xlsx"})[0] == 200
    assert bajar(adm, {"mes": f"{m1:%Y-%m}", "formato": "csv"})[0] == 200
    assert bajar(inv, {"mes": f"{m0:%Y-%m}", "formato": "xlsx"})[0] == 403
    assert bajar(x["ana"], {"mes": f"{m0:%Y-%m}", "formato": "xlsx"})[0] == 403
    for malo in ({"formato": "xlsx"}, {"mes": f"{m0:%Y-%m}", "formato": "pdf"}, {"mes": f"{m0:%Y-%m}", "formato": "csv", "cierre": "1"}):
        assert bajar(sup, malo)[0] == 400, malo
    evs = db.todos(cur, """SELECT autor, estudio_id, caso_id, participante_id, datos FROM invoke.evento
                           WHERE tipo = 'liquidacion_descargada' ORDER BY id""")
    assert evs == [
        {"autor": sup.uid, "estudio_id": None, "caso_id": None, "participante_id": None,
         "datos": {"mes": m0.isoformat(), "estado": "cerrada", "formato": "xlsx", "vigente": True, "cierre_id": cierre}},
        {"autor": adm.uid, "estudio_id": None, "caso_id": None, "participante_id": None,
         "datos": {"mes": m1.isoformat(), "estado": "abierta", "formato": "csv", "vigente": True}}]
    assert dom.PLANTILLAS["liquidacion_descargada"]({"datos": evs[0]["datos"]}, None) == \
        f"Liquidación de {_texto_mes(m0)} descargada en Excel (cerrada)"
    assert dom.PLANTILLAS["liquidacion_descargada"]({"datos": evs[1]["datos"]}, None) == \
        f"Liquidación de {_texto_mes(m1)} descargada en CSV (abierta)"
    assert "liquidacion_descargada" in dom.CATEGORIAS["Liquidación"] and "liquidacion_descargada" in dom.OPERATIVOS

    def falso(error, datos, autor=sup.uid, **kw):
        with pytest.raises(error), cur.connection.transaction():
            db.evento(cur, "liquidacion_descargada", autor=autor, datos=datos, **kw)

    abierta = {"mes": m1.isoformat(), "estado": "abierta", "formato": "xlsx", "vigente": True}
    cerrada = {"mes": m0.isoformat(), "estado": "cerrada", "formato": "xlsx", "vigente": True, "cierre_id": cierre}
    falso(psycopg.errors.InsufficientPrivilege, abierta, autor=inv.uid)
    falso(psycopg.errors.InsufficientPrivilege, abierta, autor=x["ana"].uid)
    falso(psycopg.errors.CheckViolation, {**abierta, "mes": m0.isoformat()})                 # noviembre está cerrado
    falso(psycopg.errors.CheckViolation, {**cerrada, "mes": m1.isoformat()})                 # el cierre es de noviembre
    falso(psycopg.errors.CheckViolation, {**cerrada, "vigente": False})
    falso(psycopg.errors.CheckViolation, {**cerrada, "estado": "abierta"})
    falso(psycopg.errors.CheckViolation, {**abierta, "formato": "pdf"})
    falso(psycopg.errors.CheckViolation, {**abierta, "total": 1430.0})                        # sin montos
    falso(psycopg.errors.CheckViolation, abierta, estudio_id=x["a"]["id"])
    db.evento(cur, "liquidacion_descargada", autor=sup.uid, datos=cerrada)                    # lo que dice la base, entra


@pytest.mark.usefixtures("dsn_base")
def test_r104_5_un_mes_cerrado_baja_lo_guardado(cur, esc, bajar):
    """Un mes cerrado baja lo que se guardó al cerrarlo, aunque después cambie algo: la corrección de una completa del
    12 de noviembre no cambia el Excel de noviembre ($1.430,00) y aparece en la hoja Ajustes del de diciembre, con su
    motivo y −$230,00."""
    from invoke.servicios import reclasificar

    x = noviembre(cur, esc)
    adm, sup, beto, m0, m1 = x["adm"], x["sup"], x["beto"], x["m0"], x["m1"]
    _cerrar(cur, adm, m0)
    antes = bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "csv"})[2]
    caso_b, ll_b = x["beto_12"]
    reclasificar.corregir(cur, sup, ll_b, 4, "no era completa")
    _, _, cuerpo = bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "xlsx"})
    ws = _libro(cuerpo)["Resumen"]
    assert ws["B3"].value.startswith("Cerrado el ")
    filas = _filas_hoja(ws, _encabezado(ws) + 1)
    assert filas[-1][0] == "Total" and D(str(filas[-1][6])) == D("1430.00")
    assert {f[0]: D(str(f[6])) for f in filas[:-1]} == {x["ana"].nombre: D("1200.00"), beto.nombre: D("230.00")}
    assert bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "csv"})[2] == antes
    _, _, cuerpo = bajar(sup, {"mes": f"{m1:%Y-%m}", "formato": "xlsx"})
    aj = [f for f in _filas_hoja(_libro(cuerpo)["Ajustes"], 2) if f[0] == beto.nombre]
    assert len(aj) == 1
    assert (aj[0][1], aj[0][2].date(), aj[0][3], D(str(aj[0][5]))) == (_texto_mes(m0), x["d12"], caso_b["id"], D("-230.00"))
    assert aj[0][4] == f"Corrección del caso {caso_b['id']} del {x['d12']:%d/%m}: completa → rechazada, −$230,00"


@pytest.mark.usefixtures("dsn_base")
def test_r104_5_la_descarga_de_un_cierre_anterior_sigue_tras_reabrir(cur, esc, api, bajar):
    """El cierre anterior no se borra y su descarga sigue disponible después de reabrir el mes (y después de volver a
    cerrarlo): baja lo que se guardó, con su nombre (…_cerrada_cierre-1) y lo dice en el estado. El mes reabierto
    baja lo de ahora, abierto. El historial del resumen trae el nombre de cada cierre."""
    from invoke.servicios import reclasificar

    x = noviembre(cur, esc)
    adm, sup, m0, m1 = x["adm"], x["sup"], x["m0"], x["m1"]
    viejo = _cerrar(cur, adm, m0)
    reclasificar.corregir(cur, sup, x["beto_12"][1], 4, "no era completa")
    _reabrir(cur, adm, m0)

    def total(cuerpo):
        ws = _libro(cuerpo)["Resumen"]
        return ws["B3"].value, D(str(_filas_hoja(ws, _encabezado(ws) + 1)[-1][6]))

    codigo, cab, cuerpo = bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "xlsx"})
    assert (codigo, _archivo(cab)) == (200, f"liquidacion_{m0:%Y-%m}_abierta.xlsx")
    assert total(cuerpo)[0].startswith("Abierto") and total(cuerpo)[1] == D("1200.00")
    codigo, cab, cuerpo = bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "xlsx", "cierre": viejo})
    assert (codigo, _archivo(cab)) == (200, f"liquidacion_{m0:%Y-%m}_cerrada_cierre-1.xlsx")
    assert total(cuerpo)[0].startswith("Cierre anterior, ya reabierto: cerrado el ") and total(cuerpo)[1] == D("1430.00")
    ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'liquidacion_descargada' ORDER BY id DESC LIMIT 1")["datos"]
    assert ev == {"mes": m0.isoformat(), "estado": "cerrada", "formato": "xlsx", "vigente": False, "cierre_id": viejo}
    assert dom.PLANTILLAS["liquidacion_descargada"]({"datos": ev}, None) == \
        f"Liquidación de {_texto_mes(m0)} descargada en Excel (un cierre anterior, ya reabierto)"
    nuevo = _cerrar(cur, adm, m0)
    assert _archivo(bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "csv"})[1]) == f"liquidacion_{m0:%Y-%m}_cerrada.csv"
    assert _archivo(bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "csv", "cierre": nuevo})[1]) == f"liquidacion_{m0:%Y-%m}_cerrada.csv"
    codigo, cab, cuerpo = bajar(sup, {"mes": f"{m0:%Y-%m}", "formato": "xlsx", "cierre": viejo})
    assert _archivo(cab) == f"liquidacion_{m0:%Y-%m}_cerrada_cierre-1.xlsx" and total(cuerpo)[1] == D("1430.00")
    h = [(e["tipo"], e.get("nombre")) for e in api(sup, "GET", f"/api/liquidacion?mes={m0:%Y-%m}")[1]["historial"]]
    assert h == [("cerrado", {"xlsx": f"liquidacion_{m0:%Y-%m}_cerrada_cierre-1.xlsx", "csv": f"liquidacion_{m0:%Y-%m}_cerrada_cierre-1.csv"}),
                 ("reabierto", None),
                 ("cerrado", {"xlsx": f"liquidacion_{m0:%Y-%m}_cerrada.xlsx", "csv": f"liquidacion_{m0:%Y-%m}_cerrada.csv"})]
    # Un cierre de otro mes no se baja como si fuera de este.
    codigo, _, cuerpo = bajar(sup, {"mes": f"{m1:%Y-%m}", "formato": "xlsx", "cierre": viejo})
    assert codigo == 409 and "no es de" in cuerpo["error"]


# ═════════════════════════════ P1 lo cobrado en la card del puesto ═════════════════════════════

@pytest.mark.usefixtures("dsn_base")
def test_p1_totales_del_mes_por_participante(cur, esc, api):
    """En la card del encuestador en la sala, lo que lleva cobrado en el mes: el total de su fila en la liquidación
    (el mismo número), solo para supervisión y administración. Sin mes, el actual."""
    x = noviembre(cur, esc)
    sup, ana, beto, m0 = x["sup"], x["ana"], x["beto"], x["m0"]
    estado, r = api(sup, "GET", f"/api/liquidacion/totales?mes={m0:%Y-%m}")
    assert estado == 200 and r["mes"] == m0.isoformat()
    assert {k: v for k, v in r["totales"].items() if k in (str(ana.participante_id), str(beto.participante_id))} == \
        {str(ana.participante_id): 1200.0, str(beto.participante_id): 230.0}
    filas = {str(f["participante_id"]): f["total"] for f in api(sup, "GET", f"/api/liquidacion?mes={m0:%Y-%m}")[1]["filas"]}
    assert r["totales"] == filas
    estado, r = api(x["adm"], "GET", f"/api/liquidacion/totales?mes={m0:%Y-%m}&participantes={ana.participante_id}")
    assert estado == 200 and r["totales"] == {str(ana.participante_id): 1200.0}
    estado, r = api(sup, "GET", "/api/liquidacion/totales")
    assert estado == 200 and r["mes"] == _hoy(cur).replace(day=1).isoformat()
    assert api(sup, "GET", "/api/liquidacion/totales?participantes=a,b")[0] == 400
    assert api(_sin_participante(cur, "Ines", ("investigador",)), "GET", "/api/liquidacion/totales")[0] == 403
    assert api(ana, "GET", "/api/liquidacion/totales")[0] == 403
    js = (RAIZ / "web" / "js" / "supervision.js").read_text()
    assert "p-cobrado" in js and "rutaTotales" in js


def test_tablero_excel_hoja_sin_antes_no_cambia():
    """`_Libro.hoja` sin `antes` ni `formatos` escribe lo mismo de siempre (encabezado en la fila 1, congelado debajo,
    el formato que elige cada celda); con `antes`, el encabezado baja y la primera celda va en negrita; `formatos` pisa
    el formato de los números de su columna."""
    import io

    from openpyxl import load_workbook

    from invoke.servicios import tablero_excel

    libro = tablero_excel._Libro(ZONA)
    libro.hoja("Vieja", ["A", "B", "C"], [["x", D("1.5"), dt.timedelta(hours=2)]])
    libro.hoja("Nueva", ["A", "B", "C"], [["x", D("1.5"), dt.timedelta(hours=2)], ["y", None, None]],
               antes=[["Leyenda"], ["Mes", "noviembre de 2026"], []], formatos={"B": "#,##0.00", "C": "[h]:mm"})
    wb = load_workbook(io.BytesIO(libro.bytes()))
    v = wb["Vieja"]
    assert [list(f) for f in v.iter_rows(values_only=True)] == [["A", "B", "C"], ["x", 1.5, dt.timedelta(hours=2)]]
    assert v.freeze_panes == "A2" and v["A1"].font.bold and v["B2"].number_format == "General"
    assert v["C2"].number_format == "[h]:mm:ss"
    n = wb["Nueva"]
    assert n["A1"].value == "Leyenda" and n["A1"].font.bold and n["B2"].value == "noviembre de 2026"
    assert [c.value for c in n[4]] == ["A", "B", "C"] and n.freeze_panes == "A5"
    assert (n["B5"].value, n["B5"].number_format, n["C5"].number_format) == (1.5, "#,##0.00", "[h]:mm")
    assert n["B6"].value is None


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


@pytest.mark.usefixtures("dsn_base")
def test_r104_6_acceso_en_la_base(cur, esc, api):
    """Ven la liquidación la supervisión y la administración activas; la investigación, el encuestador y un usuario
    inactivo no: la base lo vuelve a mirar en cada función (insufficient_privilege) y la ruta responde 403 antes.
    invoke_app no ejecuta las funciones del cálculo: solo las de la pantalla, que miran el rol."""
    mes = _mes_pasado(cur)
    sup, adm = esc.usuario("Sup", roles=("supervisor",)), _admin(esc)
    inv = _sin_participante(cur, "Ines", ("investigador",))
    enc = esc.usuario("Enc")
    baja = esc.usuario("Baja", roles=("supervisor",))
    with _como_superusuario(cur):
        cur.execute("UPDATE invoke.usuario SET activo = false WHERE uid = %s", (baja.uid,))
    for u in (sup, adm):
        assert _resumen(cur, u, mes)["mes"] == mes.isoformat()
        assert db.todos(cur, "SELECT * FROM invoke.liquidacion_mes(%s, %s, %s)", (u.uid, mes, ZONA)) is not None
        assert api(u, "GET", f"/api/liquidacion?mes={mes:%Y-%m}")[0] == 200
    for u in (inv, enc, baja):
        for sql in ("SELECT invoke.liquidacion_resumen(%s, %s, %s)", "SELECT * FROM invoke.liquidacion_mes(%s, %s, %s)"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
                cur.execute(sql, (u.uid, mes, ZONA))
    assert api(inv, "GET", "/api/liquidacion")[0] == 403
    assert api(enc, "GET", "/api/liquidacion")[0] == 403
    assert api(inv, "GET", f"/api/liquidacion/encuestadores/{enc.participante_id}")[0] == 403
    for firma in ("logueado_por_dia(date, date, text)", "liquidacion_completas(date, date, text, bigint[], bigint[])",
                  "liquidacion_calculo(date, date, text, bigint[])", "liquidacion_inicio()", "pesos_texto(numeric)"):
        assert db.uno(cur, "SELECT has_function_privilege('invoke_app', %s, 'EXECUTE') AS ok", (f"invoke.{firma}",))["ok"] is False
        assert db.uno(cur, "SELECT has_function_privilege('invoke_lectura', %s, 'EXECUTE') AS ok", (f"invoke.{firma}",))["ok"] is False
    for firma in ("liquidacion_mes(text, date, text, bigint, bigint)", "liquidacion_resumen(text, date, text, bigint)",
                  "registrar_liquidacion_descargada(text, date, text, bigint)"):
        assert db.uno(cur, "SELECT has_function_privilege('invoke_lectura', %s, 'EXECUTE') AS ok", (f"invoke.{firma}",))["ok"] is False


# ═════════════════════════════ la migración 0049 ═════════════════════════════

def test_0049_forma():
    """Candados primero (evento esperando sin tener nada; estudio, usuario y participante con NOWAIT), los GRANT
    exactos (solo EXECUTE a invoke_app; ninguno sobre tablas, a invoke_lectura ni a PUBLIC), las funciones que corren
    como el dueño, y el CHECK al final NOT VALID con la lista de la 0048 más los cuatro tipos nuevos, sin VALIDATE."""
    from tests.test_c91_c99 import _sentencias
    from tests.test_c102_c103 import _tipos_en

    sentencias, bloques = _sentencias(M0049)
    assert sentencias[:3] == ["SET LOCAL lock_timeout = '5s'", "DO_CANDADOS", "DO_CANDADOS"] and len(bloques) == 2
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks == [("invoke.evento", "ACCESS EXCLUSIVE", ""), ("invoke.estudio", "SHARE ROW EXCLUSIVE", " NOWAIT"),
                     ("invoke.usuario", "SHARE ROW EXCLUSIVE", " NOWAIT"),
                     ("invoke.participante", "SHARE ROW EXCLUSIVE", " NOWAIT")]
    assert "EXCEPTION WHEN lock_not_available" in bloques[0]
    # La guarda de índices de la 0047 (DI-233) y los dos índices de sesión (DI-246), con IF NOT EXISTS.
    assert "indisvalid" in bloques[1] and "reltuples" in bloques[1] and "1e6" in bloques[1]
    assert sentencias[3].startswith("CREATE INDEX IF NOT EXISTS evento_sesion_fin_idx ON invoke.evento")
    assert sentencias[4].startswith("CREATE INDEX IF NOT EXISTS evento_sesion_ini_idx ON invoke.evento")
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
        "GRANT EXECUTE ON FUNCTION invoke.liquidacion_condiciones(text, text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.liquidacion_mes(text, date, text, bigint, bigint) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.liquidacion_resumen(text, date, text, bigint) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.cerrar_liquidacion(text, date, text, numeric, integer) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.reabrir_liquidacion(text, date, text, numeric) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.registrar_liquidacion_descargada(text, date, text, bigint) TO invoke_app"]
    definer = re.findall(r"ALTER FUNCTION (invoke\.\w+)\([^)]*\)\s+SECURITY DEFINER SET search_path = invoke, pg_temp", texto)
    assert definer == ["invoke.puede_ver_liquidacion", "invoke.configurar_valor_estudio", "invoke.configurar_condicion",
                       "invoke.configurar_parametros", "invoke.liquidacion_historial", "invoke.liquidacion_condiciones",
                       "invoke.liquidacion_mes", "invoke.liquidacion_resumen", "invoke.cerrar_liquidacion",
                       "invoke.reabrir_liquidacion", "invoke.registrar_liquidacion_descargada",
                       "invoke.tg_evento_liquidacion"]
    # La sala y el cierre, con JIT apagado (compilar el plan cuesta más que correrlo).
    assert len(re.findall(r"SECURITY DEFINER SET search_path = invoke, pg_temp SET jit = off", texto)) == 3
    # Los GRANT van todos juntos, después de las funciones y antes del CHECK.
    assert texto.index("GRANT ") > texto.index("CREATE TRIGGER evento_validar_liquidacion")
    # Las tres vigencias y las tres tablas del cierre, protegidas por fila y contra TRUNCATE.
    for tabla in ("liquidacion_valor_estudio", "liquidacion_condicion", "liquidacion_parametros", "liquidacion_cierre",
                  "liquidacion_linea", "liquidacion_completa"):
        assert f"CREATE TRIGGER {tabla}_inmutable BEFORE UPDATE OR DELETE ON invoke.{tabla}" in texto
        assert f"CREATE TRIGGER {tabla}_inmutable_truncate BEFORE TRUNCATE ON invoke.{tabla}" in texto
    m48 = next((RAIZ / "db" / "migrations").glob("0048_*.sql")).read_text()
    tipos = _tipos_en(M0049.read_text())
    assert tipos == _tipos_en(m48) | {"liquidacion_configurada", "liquidacion_cerrada", "liquidacion_reabierta",
                                      "liquidacion_descargada"}
    assert len(tipos) == 69
    # El disparador valida los cuatro.
    assert re.search(r"CREATE TRIGGER evento_validar_liquidacion BEFORE INSERT ON invoke\.evento\s+FOR EACH ROW WHEN "
                     r"\(NEW\.tipo IN \('liquidacion_configurada', 'liquidacion_cerrada', 'liquidacion_reabierta',\s+"
                     r"'liquidacion_descargada'\)\)", texto)


@pytest.mark.usefixtures("dsn_base")
def test_0049_el_check_queda_not_valid_y_validarlo_pasa(cur, esc):
    from tests.test_c91_c99 import _tipos_del_check

    tipos, validada = _tipos_del_check(cur)
    # C107: tipo_pausa_configurado (0052 rehace el CHECK con 70 tipos); C108: los dos del aviso de caída del tronco (0053,
    # 72 tipos).
    assert {"liquidacion_configurada", "liquidacion_descargada"} <= tipos and len(tipos) == 72 and validada is False
    with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
        db.evento(cur, "liquidacion_inventada", autor="sistema")
    with _como_superusuario(cur):
        with cur.connection.transaction():
            cur.execute("ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check")
            assert _tipos_del_check(cur)[1] is True
            raise psycopg.Rollback()
    assert _tipos_del_check(cur)[1] is False



def _guarda_0049():
    """El bloque DO de la guarda de índices de la 0049 (el segundo, después de los candados)."""
    return re.findall(r"DO \$\$.*?\$\$;", M0049.read_text(), flags=re.S)[1]


@pytest.mark.usefixtures("dsn_base")
def test_0049_indices_de_sesion_validos_y_con_la_definicion_esperada(cur):
    """Los dos índices de sesión quedan válidos y con la definición que espera la guarda (la misma que arma la guía con
    CONCURRENTLY). Las funciones del cálculo no son SECURITY DEFINER, ni STRICT, ni tienen SET: el planner las inlina."""
    literales = dict(re.findall(r"\('(evento_sesion\w*)',\s*('CREATE INDEX.*?')\)", _guarda_0049(), re.S))
    esperados = {k: db.uno(cur, f"SELECT {v} AS d")["d"] for k, v in literales.items()}
    assert set(esperados) == {"evento_sesion_fin_idx", "evento_sesion_ini_idx"}
    cur.execute("SET LOCAL search_path = pg_catalog")
    try:
        for nombre, definicion in esperados.items():
            r = db.uno(cur, """SELECT i.indisvalid, pg_get_indexdef(i.indexrelid) AS d FROM pg_index i
                               WHERE i.indexrelid = to_regclass(%s)""", (f"invoke.{nombre}",))
            assert r and r["indisvalid"] and r["d"] == definicion, (nombre, r)
    finally:
        cur.execute("SET LOCAL search_path = DEFAULT")
    fuentes = db.todos(cur, """SELECT proname, prosecdef, proisstrict, proconfig, provolatile, (SELECT lanname FROM pg_language WHERE oid = prolang) AS l
                               FROM pg_proc WHERE pronamespace = 'invoke'::regnamespace AND proname IN
                                 ('logueado_por_dia', 'liquidacion_completas', 'liquidacion_calculo')""")
    assert len(fuentes) == 3
    assert all(not f["prosecdef"] and not f["proisstrict"] and f["proconfig"] is None and f["provolatile"] == "s"
               and f["l"] == "sql" for f in fuentes), fuentes
    with _como_superusuario(cur):
        plan = "\n".join(r["QUERY PLAN"] for r in db.todos(cur, """EXPLAIN SELECT count(*)
            FROM invoke.logueado_por_dia('2026-11-01', '2026-11-30', 'America/Montevideo')"""))
    assert "Function Scan on logueado_por_dia" not in plan and "evento_sesion_fin_idx" in plan, plan


@pytest.mark.usefixtures("dsn_base")
def test_0049_la_guarda_rechaza_un_indice_invalido(cur):
    """La guarda corre antes de los CREATE INDEX IF NOT EXISTS: un índice que un CONCURRENTLY dejó inválido, uno con
    otra definición o uno que falta en una base grande hacen fallar la migración sin cambiar nada."""
    guarda = _guarda_0049()
    with _como_superusuario(cur):
        cur.execute(guarda)

        def rechaza(preparar, patron):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState, match=patron), cur.connection.transaction():
                for sql in preparar:
                    cur.execute(sql)
                cur.execute(guarda)

        rechaza(["UPDATE pg_index SET indisvalid = false WHERE indexrelid = 'invoke.evento_sesion_fin_idx'::regclass"],
                "quedó inválido")
        rechaza(["DROP INDEX invoke.evento_sesion_ini_idx",
                 "CREATE INDEX evento_sesion_ini_idx ON invoke.evento (participante_id)"], "no es el esperado")
        rechaza(["DROP INDEX invoke.evento_sesion_fin_idx",
                 "UPDATE pg_class SET reltuples = 2e6 WHERE oid = 'invoke.evento'::regclass"], "falta el índice")
        with cur.connection.transaction():
            cur.execute("DROP INDEX invoke.evento_sesion_fin_idx")
            cur.execute("UPDATE pg_class SET reltuples = 100 WHERE oid = 'invoke.evento'::regclass")
            cur.execute(guarda)      # base chica: lo arma la migración misma
            raise psycopg.Rollback()
        assert db.uno(cur, "SELECT to_regclass('invoke.evento_sesion_fin_idx') IS NOT NULL AS hay")["hay"]
        assert db.uno(cur, "SHOW search_path")["search_path"] != "pg_catalog"


@pytest.mark.usefixtures("dsn_base")
def test_0049_pesos_texto(cur):
    """Los montos que escribe la base (los motivos de los ajustes) como los del pedido: «$1.200,00», «−$230,00»."""
    with _como_superusuario(cur):
        r = db.uno(cur, """SELECT invoke.pesos_texto(1200) AS a, invoke.pesos_texto(-230) AS b, invoke.pesos_texto(0.005) AS c,
                                  invoke.pesos_texto(1234567.891) AS d, invoke.pesos_texto(-0.001) AS e""")
    assert r == {"a": "$1.200,00", "b": "\u2212$230,00", "c": "$0,01", "d": "$1.234.567,89", "e": "$0,00"}
