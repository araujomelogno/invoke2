"""C107: tipos de pausa (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md, «C107 Tipos de pausa»).

Un test por criterio de aceptación, con el número del requisito y los ejemplos del pedido (Ana: 5 h logueada, 45 min de
Almuerzo y 30 min de Capacitación son 4 h 15 min trabajadas y cobra el complemento; con 1 h 30 min de Almuerzo, 3 h 30
min y no lo cobra). La regla vive en la base (migración 0052): los tipos versionados, el disparador que valida y sella
la pausa, las horas trabajadas (`invoke.trabajado_por_dia`) y la liquidación de C104 que las usa.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import pathlib
import re
import uuid
from decimal import Decimal

import psycopg
import pytest

from invoke import db
from invoke.enrutador import ErrorHttp
from invoke.servicios import estacion, sesiones, supervision
from tests.test_c104 import (ZONA, _admin, _ajustes, _cerrar, _como_superusuario, _crudo, _dias, _entrevista, _estudios,
                             _h, _lineas, _meses, _reabrir, api, cargar_ejemplo_de_ana)

RAIZ = pathlib.Path(__file__).resolve().parent.parent
M0052 = next((RAIZ / "db" / "migrations").glob("0052_*.sql"))
D = Decimal
SIN_LATIDO, INACTIVIDAD = 90, 1200

__all__ = ["api"]   # la fixture de test_c104: una ruta de invoke/api.py con el usuario de desarrollo


# ─────────────────────────── ayudas ───────────────────────────

def _ahora(cur) -> dt.datetime:
    return db.uno(cur, "SELECT clock_timestamp() AS t")["t"]


def _t(t0, s):
    return t0 + dt.timedelta(seconds=s)


def _vigentes(cur) -> dict:
    """Los tipos por nombre, con su versión vigente."""
    return {f["nombre"]: f for f in db.todos(cur, "SELECT * FROM invoke.tipos_pausa_vigentes()")}


def _id(cur, nombre) -> int:
    return _vigentes(cur)[nombre]["tipo_pausa_id"]


def _configurar(cur, u, tipo, nombre, activo=True, cuenta=True, minutos=None, orden=50):
    return db.uno(cur, "SELECT invoke.configurar_tipo_pausa(%s, %s, %s, %s, %s, %s, %s) AS id",
                  (u.uid, tipo, nombre, activo, cuenta, minutos, orden))["id"]


def _admin_tipos(cur, u) -> dict:
    return {t["nombre"]: t for t in db.uno(cur, "SELECT invoke.tipos_pausa_admin(%s) AS t", (u.uid,))["t"]}


def _pausa(cur, u, e, t, tipo_id, **kw):
    return db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=t,
                     datos={"estado": "pausa", "tipo_pausa_id": tipo_id, **kw})


def _disponible(cur, u, e, t):
    return db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=t,
                     datos={"estado": "disponible"})


def _en_sesion(cur, e, u, t, estado="disponible"):
    """Una sesión abierta en `t`, con audio, en `estado` desde entonces (la sesion_iniciada siembra el latido)."""
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (e["id"], u.uid))
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=t,
              datos={"sesion_id": str(uuid.uuid4())})
    db.evento(cur, "audio_conectado", participante_id=u.participante_id, ocurrido_en=t, datos={"canal": f"c-{u.participante_id}"})
    if estado != "pausa":
        _disponible(cur, u, e, t)


def _latido_en(cur, u, *, visto_hace, interaccion_hace):
    cur.execute("""UPDATE invoke.latido SET visto_en = clock_timestamp() - make_interval(secs => %s),
                                            interaccion_en = clock_timestamp() - make_interval(secs => %s)
                   WHERE participante_id = %s""", (visto_hace, interaccion_hace, u.participante_id))


def _ultimo_estado(cur, u):
    return db.uno(cur, """SELECT * FROM invoke.evento WHERE participante_id = %s AND tipo = 'estado_participante'
                          ORDER BY id DESC LIMIT 1""", (u.participante_id,))


def _habil(d: dt.date) -> dt.date:
    """El primer día hábil desde `d`: el mínimo de 4 h es el de lunes a viernes (el de fin de semana es 3 h)."""
    while d.isoweekday() > 5:
        d += dt.timedelta(days=1)
    return d


def _sesion_con_pausas(cur, esc, e, u, dia, pausas, ini="09:00", fin="14:00", entrevistas=0):
    """Una sesión de `u` en `e` el `dia`, de `ini` a `fin`, con `entrevistas` completas (09:10, 10:10, …) y las pausas
    (nombre, desde, hasta), cada una terminada por la vuelta a disponible (una hora menor es del día siguiente). Las pausas van como las pide el puesto:
    autor nulo, con su tipo; la base las sella."""
    sid = str(uuid.uuid4())
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (e["id"], u.uid))
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=_h(cur, dia, ini),
              datos={"sesion_id": sid})
    _disponible(cur, u, e, _h(cur, dia, ini))
    for i in range(entrevistas):
        _entrevista(cur, esc, e, u, _h(cur, dia, f"{9 + i}:10"))
    for nombre, desde, hasta in pausas:
        _pausa(cur, u, e, _h(cur, dia, desde), _id(cur, nombre))
        _disponible(cur, u, e, _h(cur, dia + dt.timedelta(days=1) if hasta < desde else dia, hasta))
    fin_dia = dia + dt.timedelta(days=1) if fin < ini else dia
    db.evento(cur, "sesion_finalizada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=_h(cur, fin_dia, fin),
              datos={"sesion_id": sid, "motivo": "salir"})
    return sid


def ana_del_pedido(cur, esc, pausas):
    """El ejemplo de C104 (Ana fija, 10 % + 5 %; jornal $1.200; mínimo 4 h de semana; A vale $200), un día hábil de
    «noviembre»: logueada de 09:00 a 14:00 con 3 completas en A ($690 por casos), y las pausas del pedido."""
    m0, m1, m2 = _meses(cur)
    x = cargar_ejemplo_de_ana(cur, esc, m0)
    d = _habil(m0 + dt.timedelta(days=11))
    _sesion_con_pausas(cur, esc, x["a"], x["ana"], d, pausas, entrevistas=3)
    x.update(d=d, m0=m0, m1=m1, m2=m2)
    return x


def _trabajado(cur, desde, hasta, zona=ZONA) -> list[dict]:
    """invoke.trabajado_por_dia tal cual (sin GRANT: la usan la liquidación y el informe)."""
    with _como_superusuario(cur):
        return db.todos(cur, "SELECT * FROM invoke.trabajado_por_dia(%s, %s, %s)", (desde, hasta, zona))


def _de(filas, u):
    return [f for f in filas if f["participante_id"] == u.participante_id]


ALMUERZO_45_CAPACITACION_30 = [("Almuerzo", "11:30", "12:15"), ("Capacitación", "12:30", "13:00")]
ALMUERZO_1H30 = [("Almuerzo", "11:30", "13:00")]


# ═════════════════════════════ R107.1 tipos de pausa en Administración ═════════════════════════════

@pytest.mark.usefixtures("dsn_base")
def test_r107_1_tipos_de_arranque(cur, esc):
    """De arranque: Almuerzo (no cuenta, editable) y Capacitación (cuenta, editable); Inactividad y No atendió son del
    sistema, cuentan («como hoy») y no se editan. El puesto ofrece exactamente Almuerzo y Capacitación, en su orden."""
    v = _vigentes(cur)
    arranque = {n: (v[n]["codigo_sistema"], v[n]["activo"], v[n]["cuenta_trabajadas"], v[n]["minutos_maximos"])
                for n in ("Almuerzo", "Capacitación", "Inactividad", "No atendió")}
    assert arranque == {"Almuerzo": (None, True, False, None), "Capacitación": (None, True, True, None),
                        "Inactividad": ("inactividad", True, True, None), "No atendió": ("no_atendio", True, True, None)}
    ofrecidos = db.todos(cur, "SELECT * FROM invoke.tipos_pausa_ofrecidos()")
    assert [o["nombre"] for o in ofrecidos][:2] == ["Almuerzo", "Capacitación"]
    adm = _admin(esc)
    t = _admin_tipos(cur, adm)
    assert (t["Almuerzo"]["editable"], t["Capacitación"]["editable"]) == (True, True)
    assert (t["Inactividad"]["editable"], t["No atendió"]["editable"]) == (False, False)
    assert t["Almuerzo"]["historial"][0]["quien"] is None, "lo de arranque no tiene quién"
    # La carga de arranque no escribe hechos (no hay quién).
    assert db.uno(cur, """SELECT count(*) AS n FROM invoke.evento WHERE tipo = 'tipo_pausa_configurado'
                          AND (datos ->> 'tipo_pausa_id')::bigint IN (%s, %s)""",
                  (_id(cur, "Almuerzo"), _id(cur, "Capacitación")))["n"] == 0


@pytest.mark.usefixtures("dsn_base")
def test_r107_1_solo_administracion_crea_edita_y_desactiva(cur, esc, api):
    """«Solo administración crea, edita y desactiva tipos. Cada cambio queda como hecho, con quién.» Por la función y
    por la API; supervisión y encuestador, InsufficientPrivilege en la base y 403 en la API."""
    adm = _admin(esc)
    tid = _configurar(cur, adm, None, "Baño", cuenta=True, minutos=10, orden=30)
    _configurar(cur, adm, tid, "Baño", cuenta=False, minutos=10, orden=30)
    _configurar(cur, adm, tid, "Baño", activo=False, cuenta=False, minutos=10, orden=30)
    _configurar(cur, adm, tid, "Baño", activo=True, cuenta=False, minutos=10, orden=30)
    evs = db.todos(cur, """SELECT autor, datos FROM invoke.evento WHERE tipo = 'tipo_pausa_configurado'
                           AND (datos ->> 'tipo_pausa_id')::bigint = %s ORDER BY id""", (tid,))
    assert [(e["autor"], e["datos"]["accion"], e["datos"]["activo"], e["datos"]["cuenta_trabajadas"]) for e in evs] == [
        (adm.uid, "creado", True, True), (adm.uid, "editado", True, False), (adm.uid, "desactivado", False, False),
        (adm.uid, "reactivado", True, False)]
    hist = _admin_tipos(cur, adm)["Baño"]["historial"]
    assert [h["accion"] for h in hist] == ["reactivado", "desactivado", "editado", "creado"] and hist[0]["quien"] == adm.nombre
    # Guardar sin cambios no escribe nada.
    _configurar(cur, adm, tid, "Baño", activo=True, cuenta=False, minutos=10, orden=30)
    assert db.uno(cur, """SELECT count(*) AS n FROM invoke.evento WHERE tipo = 'tipo_pausa_configurado'
                          AND (datos ->> 'tipo_pausa_id')::bigint = %s""", (tid,))["n"] == 4
    sup, enc = esc.usuario("Sup", roles=("supervisor",)), esc.usuario("Enc")
    for u in (sup, enc):
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo la administración"), cur.connection.transaction():
            _configurar(cur, u, None, "Otro")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
            db.uno(cur, "SELECT invoke.tipos_pausa_admin(%s)", (u.uid,))
        assert api(u, "GET", "/api/tipos-pausa")[0] == 403
        assert api(u, "POST", "/api/tipos-pausa", {"nombre": "Otro", "cuenta_trabajadas": True})[0] == 403
    # Un hecho escrito a mano no entra: ni de otro autor ni sin su versión.
    with pytest.raises(psycopg.errors.InsufficientPrivilege), cur.connection.transaction():
        db.evento(cur, "tipo_pausa_configurado", autor=sup.uid, datos={"tipo_pausa_id": tid, "version_id": 1, "accion": "creado"})
    with pytest.raises(psycopg.errors.CheckViolation, match="configurar_tipo_pausa"), cur.connection.transaction():
        db.evento(cur, "tipo_pausa_configurado", autor=adm.uid, datos={"tipo_pausa_id": tid, "version_id": 999999,
                                                                      "accion": "creado"})


@pytest.mark.usefixtures("dsn_base")
def test_r107_1_rutas_de_administracion(cur, esc, api):
    """La pantalla «Tipos de pausa»: GET la lista, POST crea (orden al final si no se dice), PUT edita y desactiva."""
    adm = _admin(esc)
    estado, lista = api(adm, "GET", "/api/tipos-pausa")
    assert estado == 200 and {"Almuerzo", "Capacitación", "Inactividad", "No atendió"} <= {t["nombre"] for t in lista}
    assert [t["sistema"] for t in lista][-2:] == [True, True], "los del sistema, al final"
    estado, r = api(adm, "POST", "/api/tipos-pausa", {"nombre": "  Reunión ", "cuenta_trabajadas": True, "minutos_maximos": 20})
    assert estado == 200 and r["tipo"]["nombre"] == "Reunión" and r["tipo"]["minutos_maximos"] == 20
    assert r["tipo"]["orden"] > max(t["orden"] for t in lista if not t["sistema"])
    estado, r2 = api(adm, "PUT", f"/api/tipos-pausa/{r['id']}", {"nombre": "Reunión", "activo": False})
    assert estado == 200 and r2["tipo"]["activo"] is False and r2["tipo"]["cuenta_trabajadas"] is True
    assert api(adm, "POST", "/api/tipos-pausa", {"nombre": ""})[0] == 400
    assert api(adm, "POST", "/api/tipos-pausa", {"nombre": "X", "cuenta_trabajadas": True, "minutos_maximos": 0})[0] == 400
    assert api(adm, "POST", "/api/tipos-pausa", {"nombre": "X"})[0] == 400, "falta decir si cuenta"
    assert api(adm, "PUT", "/api/tipos-pausa/999999", {"nombre": "X", "cuenta_trabajadas": True})[0] == 404
    assert api(adm, "DELETE", f"/api/tipos-pausa/{r['id']}")[0] in (404, 405), "no hay borrar"


@pytest.mark.usefixtures("dsn_base")
def test_r107_1_tipos_del_sistema_se_ven_pero_no_se_editan_ni_se_ofrecen(cur, esc, api):
    """«Los tipos del sistema se ven en la lista pero no se editan ni se ofrecen al encuestador.»"""
    adm = _admin(esc)
    t = _admin_tipos(cur, adm)
    for nombre in ("Inactividad", "No atendió"):
        assert t[nombre]["sistema"] and not t[nombre]["editable"] and not t[nombre]["ofrecido"]
        with pytest.raises(psycopg.errors.CheckViolation, match="los tipos del sistema no se editan"), cur.connection.transaction():
            _configurar(cur, adm, t[nombre]["id"], nombre + " 2")
        assert api(adm, "PUT", f"/api/tipos-pausa/{t[nombre]['id']}", {"nombre": "Otro", "cuenta_trabajadas": False})[0] == 409
    ofrecidos = {o["nombre"] for o in db.todos(cur, "SELECT * FROM invoke.tipos_pausa_ofrecidos()")}
    assert not ofrecidos & {"Inactividad", "No atendió"}
    enc = esc.usuario("Enc")
    assert {o["nombre"] for o in api(enc, "GET", "/api/estacion/tipos-pausa")[1]} == ofrecidos
    # Tampoco se elige uno del sistema al pausar.
    e = esc.estudio()
    _en_sesion(cur, e, enc, _t(_ahora(cur), -600))
    with pytest.raises(psycopg.errors.CheckViolation, match="sin tipo no se pausa"), cur.connection.transaction():
        _pausa(cur, enc, e, None, _id(cur, "Inactividad"))


@pytest.mark.usefixtures("dsn_base")
def test_r107_1_un_tipo_usado_no_se_borra_se_desactiva(cur, esc):
    """«Un tipo inactivo no se ofrece; un tipo usado no se borra, se desactiva.» Las tablas son de solo agregar."""
    adm = _admin(esc)
    tid = _configurar(cur, adm, None, "Trámite", cuenta=False)
    assert "Trámite" in {o["nombre"] for o in db.todos(cur, "SELECT * FROM invoke.tipos_pausa_ofrecidos()")}
    with _como_superusuario(cur):
        for sql in ("UPDATE invoke.tipo_pausa_version SET nombre = 'x' WHERE tipo_pausa_id = %s" % tid,
                    "DELETE FROM invoke.tipo_pausa_version WHERE tipo_pausa_id = %s" % tid,
                    "DELETE FROM invoke.tipo_pausa WHERE id = %s" % tid,
                    "TRUNCATE invoke.tipo_pausa_version CASCADE", "TRUNCATE invoke.tipo_pausa CASCADE"):
            with pytest.raises(psycopg.errors.RaiseException), cur.connection.transaction():
                cur.execute(sql)
    for priv in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        for tabla in ("tipo_pausa", "tipo_pausa_version"):
            assert not db.uno(cur, "SELECT has_table_privilege('invoke_app', %s, %s) AS ok", (f"invoke.{tabla}", priv))["ok"]
    _configurar(cur, adm, tid, "Trámite", activo=False, cuenta=False)
    assert "Trámite" not in {o["nombre"] for o in db.todos(cur, "SELECT * FROM invoke.tipos_pausa_ofrecidos()")}
    assert _admin_tipos(cur, adm)["Trámite"]["activo"] is False


@pytest.mark.usefixtures("dsn_base")
def test_r107_1_nombres_unicos_y_reservados(cur, esc):
    """Dos tipos no se llaman igual (sin mirar mayúsculas ni espacios) y los nombres de las pausas automáticas están
    reservados."""
    adm = _admin(esc)
    with pytest.raises(psycopg.errors.UniqueViolation, match="ya hay un tipo de pausa"), cur.connection.transaction():
        _configurar(cur, adm, None, "almuerzo ")
    for nombre in ("Inactividad", "no_atendio", "FIN_INACTIVIDAD"):
        with pytest.raises(psycopg.errors.CheckViolation, match="nombre reservado"), cur.connection.transaction():
            _configurar(cur, adm, None, nombre)
    with pytest.raises(psycopg.errors.CheckViolation, match="hasta 40"), cur.connection.transaction():
        _configurar(cur, adm, None, "x" * 41)
    with pytest.raises(psycopg.errors.CheckViolation, match="1 a 1440"), cur.connection.transaction():
        _configurar(cur, adm, None, "Largo", minutos=1441)
    # Renombrar uno al nombre de otro, tampoco.
    tid = _configurar(cur, adm, None, "Café")
    with pytest.raises(psycopg.errors.UniqueViolation), cur.connection.transaction():
        _configurar(cur, adm, tid, "CAPACITACIÓN")


# ═════════════════════════════ R107.2 el encuestador elige el tipo al pausar ═════════════════════════════

@pytest.mark.usefixtures("dsn_base")
def test_r107_2_sin_tipo_no_se_pausa(cur, esc, api):
    """«Al tocar "Pausa" […] el puesto pide el tipo, de la lista de tipos activos. Sin tipo no se pausa.» «El tipo viaja
    en el motivo del evento estado_participante, junto con su identificador.» La base lo vuelve a exigir."""
    e = esc.estudio()
    a = esc.usuario("Ana")
    esc.sesion(a, e)
    with pytest.raises(ErrorHttp) as err:
        estacion.cambiar_estado(cur, a, "pausa")
    assert err.value.estado == 400 and "sin tipo no se pausa" in err.value.mensaje
    assert api(a, "POST", "/api/estacion/estado", {"estado": "pausa"})[0] == 400
    for datos in ({"estado": "pausa"}, {"estado": "pausa", "tipo_pausa_id": "uno"}, {"estado": "pausa", "tipo_pausa_id": 999999}):
        with pytest.raises(psycopg.errors.CheckViolation, match="sin tipo no se pausa"), cur.connection.transaction():
            db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=a.participante_id, datos=datos)
    with pytest.raises(psycopg.errors.CheckViolation, match="solo una pausa lleva tipo"), cur.connection.transaction():
        db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=a.participante_id,
                  datos={"estado": "disponible", "tipo_pausa_id": 1})
    # Una pausa automática de otro autor o con otro motivo, tampoco.
    for autor, motivo in (("sistema", "no_atendio"), ("pacer", "inactividad"), ("pacer", "Almuerzo")):
        with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
            db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=a.participante_id, autor=autor,
                      datos={"estado": "pausa", "motivo": motivo})
    # Con Almuerzo: el motivo es el nombre (uno inventado por el cliente no cuenta), con su id, su versión y la sesión.
    alm = _vigentes(cur)["Almuerzo"]
    r = estacion.cambiar_estado(cur, a, "pausa", alm["tipo_pausa_id"])
    assert r["estado"] == "pausa"
    assert _ultimo_estado(cur, a)["datos"] == {"estado": "pausa", "motivo": "Almuerzo", "tipo_pausa_id": alm["tipo_pausa_id"],
                                               "tipo_pausa_version": alm["version_id"], "sesion_id": str(r["sesion_id"])}
    estacion.cambiar_estado(cur, a, "disponible")
    db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=a.participante_id,
              datos={"estado": "pausa", "tipo_pausa_id": alm["tipo_pausa_id"], "motivo": "me voy", "otro": 1})
    assert _ultimo_estado(cur, a)["datos"]["motivo"] == "Almuerzo" and "otro" not in _ultimo_estado(cur, a)["datos"]
    estacion.cambiar_estado(cur, a, "disponible")
    estado, cuerpo = api(a, "POST", "/api/estacion/estado", {"estado": "pausa", "tipo_pausa_id": _id(cur, "Capacitación")})
    assert estado == 200 and cuerpo["estado"] == "pausa" and _ultimo_estado(cur, a)["datos"]["motivo"] == "Capacitación"


def _caso_en_llamada(cur, esc, e, u):
    """Un caso en mano con una llamada de preview conectada."""
    caso = esc.caso(e)
    if esc.estado(u)["estado"] == "desconectado":
        esc.sesion(u, e)
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    r = estacion.llamar(cur, u, {"caso_id": caso["id"], "telefono_id": caso.get("telefono_id") or caso["telefonos"][0]["id"]})
    db.evento(cur, "llamada_conectada", caso_id=caso["id"], llamada_id=r["llamada_id"], participante_id=u.participante_id)
    return caso, r["llamada_id"]


def _disposiciones(cur, ll):
    return db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_telefono'", (ll,))["n"]


@pytest.mark.usefixtures("dsn_base")
def test_r107_2_pausa_al_terminar_pide_el_tipo_y_empieza_al_terminar(cur, esc):
    """«"Pausa al terminar" pide el tipo al tocarlo, y la pausa empieza con ese tipo al terminar el caso.» Sin el tipo,
    no se escribe nada (ni la disposición)."""
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    caso, ll = _caso_en_llamada(cur, esc, e, a)
    with pytest.raises(ErrorHttp) as err:
        estacion.calificar_llamada(cur, a, {"caso_id": caso["id"], "llamada_id": ll, "codigo": 9, "siguiente_estado": "pausa"})
    assert err.value.estado == 400 and _disposiciones(cur, ll) == 0
    r = estacion.calificar_llamada(cur, a, {"caso_id": caso["id"], "llamada_id": ll, "codigo": 9, "siguiente_estado": "pausa",
                                            "tipo_pausa_id": _id(cur, "Almuerzo")})
    assert "pausa_rechazada" not in r and _disposiciones(cur, ll) == 1
    assert esc.estado(a)["estado"] == "pausa"
    ult = _ultimo_estado(cur, a)
    assert ult["datos"]["motivo"] == "Almuerzo" and ult["id"] > db.uno(
        cur, "SELECT max(id) AS m FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_telefono'", (ll,))["m"]


@pytest.mark.usefixtures("dsn_base")
def test_r107_2_tipo_desactivado_antes_de_terminar(cur, esc):
    """La administración desactiva el tipo entre que el encuestador toca «Pausa al terminar» y termina el caso: la
    clasificación queda, la pausa no (el puesto la vuelve a pedir) y no queda disponible: el discador no le entrega."""
    e = esc.estudio(modo_discado="preview")
    a, adm = esc.usuario("Ana"), _admin(esc)
    tid = _configurar(cur, adm, None, "Merienda", cuenta=False)
    caso, ll = _caso_en_llamada(cur, esc, e, a)
    _configurar(cur, adm, tid, "Merienda", activo=False, cuenta=False)
    r = estacion.calificar_llamada(cur, a, {"caso_id": caso["id"], "llamada_id": ll, "codigo": 9, "siguiente_estado": "pausa",
                                            "tipo_pausa_id": tid})
    assert r["pausa_rechazada"] == "el tipo de pausa «Merienda» ya no está activo: elegí otro"
    assert _disposiciones(cur, ll) == 1
    assert esc.estado(a)["estado"] not in ("pausa", "disponible")
    # El puesto cuelga (la llamada ya estaba clasificada) y pide el tipo de nuevo: el desactivado no entra.
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=ll, participante_id=a.participante_id, datos={"causa": 16})
    assert esc.estado(a)["estado"] not in ("pausa", "disponible")
    with pytest.raises(ErrorHttp) as err:
        estacion.cambiar_estado(cur, a, "pausa", tid)
    assert err.value.estado == 409 and "ya no está activo" in err.value.mensaje
    assert estacion.cambiar_estado(cur, a, "pausa", _id(cur, "Almuerzo"))["estado"] == "pausa"


@pytest.mark.usefixtures("dsn_base")
def test_r107_2_desactivado_deja_de_ofrecerse_y_las_pausas_hechas_lo_siguen_mostrando(cur, esc, monkeypatch):
    """«Un tipo desactivado deja de ofrecerse, pero las pausas ya hechas con él siguen mostrándolo»: en la card de la
    sala, en el informe por tipo y en la auditoría."""
    from invoke.dominio import auditoria as dom

    e = esc.estudio()
    a, adm = esc.usuario("Ana"), _admin(esc)
    tid = _configurar(cur, adm, None, "Gimnasia", cuenta=False)
    ahora = _ahora(cur)
    _en_sesion(cur, e, a, _t(ahora, -3600))
    ev = _pausa(cur, a, e, _t(ahora, -600), tid)
    _configurar(cur, adm, tid, "Gimnasia", activo=False, cuenta=False)
    assert "Gimnasia" not in {o["nombre"] for o in db.todos(cur, "SELECT * FROM invoke.tipos_pausa_ofrecidos()")}
    p = {x["participante_id"]: x for x in supervision.sala(cur, e["id"])}[a.participante_id]
    assert p["pausa_tipo"] == "Gimnasia"
    hoy = db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date AS d", (ZONA,))["d"]
    filas = db.todos(cur, "SELECT * FROM invoke.informe_pausas(%s, %s, %s, %s)", (hoy - dt.timedelta(days=1), hoy, ZONA, [e["id"]]))
    assert {(f["tipo"], f["participante_id"]) for f in filas} == {("Gimnasia", a.participante_id)}
    fila = db.uno(cur, "SELECT * FROM invoke.evento WHERE id = %s", (ev,))
    from tests.test_c102_c103 import CTX

    assert "Gimnasia" in dom.fila({**fila, "autor_nombre": None}, CTX)["descripcion"]


@pytest.mark.usefixtures("dsn_base")
def test_r107_2_para_cambiar_de_tipo_vuelve_a_disponible(cur, esc):
    """«Para cambiar de tipo, el encuestador vuelve a disponible y pausa de nuevo.»"""
    e = esc.estudio()
    a = esc.usuario("Ana")
    esc.sesion(a, e)
    estacion.cambiar_estado(cur, a, "pausa", _id(cur, "Almuerzo"))
    with pytest.raises(ErrorHttp) as err:
        estacion.cambiar_estado(cur, a, "pausa", _id(cur, "Capacitación"))
    assert err.value.estado == 409 and "volvé a disponible" in err.value.mensaje
    estacion.cambiar_estado(cur, a, "disponible")
    estacion.cambiar_estado(cur, a, "pausa", _id(cur, "Capacitación"))
    assert _ultimo_estado(cur, a)["datos"]["motivo"] == "Capacitación"


@pytest.mark.usefixtures("dsn_base")
def test_r107_2_pausas_automaticas_con_tipo_del_sistema(cur, esc):
    """Las pausas automáticas quedan con su tipo del sistema (Inactividad, No atendió), con el motivo de siempre, y la
    vuelta de la inactividad (R99.6) sigue andando. De la pausa automática se sale con una pausa con tipo."""
    v = _vigentes(cur)
    e = esc.estudio(tolerancia_inactividad_min=5, modo_discado="preview")
    a = esc.usuario("Ana")
    caso = esc.caso(e)
    ahora = _ahora(cur)
    _en_sesion(cur, e, a, _t(ahora, -1500))
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=a.participante_id, ocurrido_en=_t(ahora, -900))
    _latido_en(cur, a, visto_hace=0, interaccion_hace=600)
    assert sesiones.latir(cur, a.participante_id, 600) == "inactividad_iniciada"
    pausa = _ultimo_estado(cur, a)
    sid = str(esc.estado(a)["sesion_id"])
    assert pausa["autor"] == "sistema" and pausa["datos"]["motivo"] == "inactividad"
    assert (pausa["datos"]["tipo_pausa_id"], pausa["datos"]["tipo_pausa_version"], pausa["datos"]["sesion_id"]) == (
        v["Inactividad"]["tipo_pausa_id"], v["Inactividad"]["version_id"], sid)
    assert sesiones.latir(cur, a.participante_id, 0) == "inactividad_terminada"
    assert esc.estado(a)["estado"] == "preview" and _ultimo_estado(cur, a)["datos"]["motivo"] == "fin_inactividad"
    # No atendió: la escribe el pacer; la base le pone su tipo.
    db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=a.participante_id, autor="pacer",
              datos={"estado": "pausa", "motivo": "no_atendio"})
    na = _ultimo_estado(cur, a)["datos"]
    assert (na["motivo"], na["tipo_pausa_id"], na["tipo_pausa_version"]) == (
        "no_atendio", v["No atendió"]["tipo_pausa_id"], v["No atendió"]["version_id"])
    assert estacion.cambiar_estado(cur, a, "pausa", _id(cur, "Almuerzo"))["estado"] == "pausa", \
        "de la pausa automática se pasa a una con tipo sin volver a disponible"


# ═════════════════════════════ R107.3 la sala ve el tipo y la duración ═════════════════════════════

@pytest.mark.usefixtures("dsn_base")
def test_r107_3_card_tipo_y_duracion(cur, esc):
    """«La card del encuestador en pausa muestra el tipo y cuánto lleva: "Almuerzo · 18 min".» «Si el tipo tiene minutos
    máximos y se pasan, la card lo marca: "Almuerzo · 42 min de 30".» El texto lo arma la web (textoPausa, probado en
    tests/js/c107.test.mjs) con lo que manda la sala: el tipo, los segundos y el máximo."""
    e = esc.estudio()
    adm = _admin(esc)
    ana, beto, caro, dani = esc.usuario("Ana"), esc.usuario("Beto"), esc.usuario("Caro"), esc.usuario("Dani")
    con_max = _configurar(cur, adm, None, "Almuerzo corto", cuenta=False, minutos=30)
    ahora = _ahora(cur)
    for u in (ana, beto, dani):
        _en_sesion(cur, e, u, _t(ahora, -4000))
    _en_sesion(cur, e, caro, _t(ahora, -4000), estado="pausa")
    _pausa(cur, ana, e, _t(ahora, -18 * 60), _id(cur, "Almuerzo"))
    _pausa(cur, beto, e, _t(ahora, -42 * 60), con_max)
    # Dani: no atendió hace 20 min y después pidió Almuerzo hace 5 (la proyección no mueve `desde`).
    db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=dani.participante_id, autor="pacer",
              ocurrido_en=_t(ahora, -20 * 60), datos={"estado": "pausa", "motivo": "no_atendio"})
    sala = {x["participante_id"]: x for x in supervision.sala(cur, e["id"])}
    p = sala[ana.participante_id]
    assert (p["pausa_tipo"], p["pausa_max_min"], p["pausa_sistema"]) == ("Almuerzo", None, False)
    assert abs(p["pausa_s"] - 18 * 60) <= 5
    q = sala[beto.participante_id]
    assert (q["pausa_tipo"], q["pausa_max_min"]) == ("Almuerzo corto", 30) and abs(q["pausa_s"] - 42 * 60) <= 5
    c = sala[caro.participante_id]
    assert c["estado"] == "pausa" and (c["pausa_tipo"], c["pausa_s"]) == (None, None), "la pausa del inicio no tiene tipo"
    d = sala[dani.participante_id]
    assert d["no_atendio"] and d["pausa_sistema"] and d["pausa_tipo"] == "No atendió"
    _pausa(cur, dani, e, _t(ahora, -5 * 60), _id(cur, "Almuerzo"))
    d = {x["participante_id"]: x for x in supervision.sala(cur, e["id"])}[dani.participante_id]
    assert not d["no_atendio"] and d["pausa_tipo"] == "Almuerzo" and abs(d["pausa_s"] - 300) <= 5
    # Pasar el máximo no corta la pausa ni saca al encuestador.
    assert esc.estado(beto)["estado"] == "pausa"


@pytest.mark.usefixtures("dsn_base")
def test_r107_3_sesion_en_pausa_con_tipo_no_vence_por_inactividad(cur, esc):
    """El arreglo de C16 (DI-272): en una pausa con tipo pedida por el encuestador, la sesión no se cierra a los 20 min
    sin interacción («no corta la pausa ni saca al encuestador»); sí sin latido. La pausa del inicio de la sesión o una
    automática siguen cerrándose a los 20 min."""
    e = esc.estudio()
    ana, beto = esc.usuario("Ana"), esc.usuario("Beto")
    ahora = _ahora(cur)
    _en_sesion(cur, e, ana, _t(ahora, -4000))
    _en_sesion(cur, e, beto, _t(ahora, -4000), estado="pausa")
    _pausa(cur, ana, e, _t(ahora, -45 * 60), _id(cur, "Almuerzo"))
    _latido_en(cur, ana, visto_hace=5, interaccion_hace=45 * 60)
    _latido_en(cur, beto, visto_hace=5, interaccion_hace=21 * 60)

    def vencidas():
        return {v["participante_id"]: v["motivo"] for v in sesiones.vencidas(cur, SIN_LATIDO, INACTIVIDAD)
                if v["participante_id"] in (ana.participante_id, beto.participante_id)}
    assert vencidas() == {beto.participante_id: "inactividad"}
    _latido_en(cur, ana, visto_hace=95, interaccion_hace=45 * 60)
    assert vencidas() == {ana.participante_id: "sin_latido", beto.participante_id: "inactividad"}


# ═════════════════════════════ R107.4 horas trabajadas ═════════════════════════════

@pytest.mark.usefixtures("dsn_base")
def test_r107_4_ana_trabajo_4h15_y_cobra_el_complemento(cur, esc):
    """«Ejemplo: Ana estuvo logueada 5 h, con 45 min de Almuerzo y 30 min de Capacitación. Sus horas trabajadas son 4 h
    15 min; con un mínimo de 4 h, cobra el complemento.» $690 por casos + $510 de complemento = $1.200."""
    x = ana_del_pedido(cur, esc, ALMUERZO_45_CAPACITACION_30)
    d, ana = x["d"], x["ana"]
    t = _de(_trabajado(cur, d, d), ana)
    assert [(f["logueado_s"], f["trabajado_s"]) for f in t] == [(5 * 3600, 4 * 3600 + 15 * 60)]
    r = _dias(cur, ana, d, d)[d]
    assert (r["logueado_s"], r["minimo_horas_s"]) == (15300, 4 * 3600), "las horas para el mínimo son las trabajadas"
    assert (r["por_casos"], r["complemento"], r["total"]) == (D("690.00"), D("510.00"), D("1200.00"))
    # Las pausas por tipo: 45 min de Almuerzo (no cuenta) y 30 de Capacitación (cuenta).
    with _como_superusuario(cur):
        p = db.todos(cur, "SELECT tipo_pausa_id, pausa_s, cuenta FROM invoke.pausas_por_dia(%s, %s, %s) WHERE participante_id = %s "
                          "ORDER BY tipo_pausa_id", (d, d, ZONA, ana.participante_id))
    assert [(f["tipo_pausa_id"], f["pausa_s"], f["cuenta"]) for f in p] == [
        (_id(cur, "Almuerzo"), 2700, False), (_id(cur, "Capacitación"), 1800, True)]


@pytest.mark.usefixtures("dsn_base")
def test_r107_4_con_1h30_de_almuerzo_no_cobra_complemento(cur, esc):
    """«El mismo día con 1 h 30 min de Almuerzo da 3 h 30 min trabajadas: no cobra complemento.» Solo los $690."""
    x = ana_del_pedido(cur, esc, ALMUERZO_1H30)
    d, ana = x["d"], x["ana"]
    assert [(f["logueado_s"], f["trabajado_s"]) for f in _de(_trabajado(cur, d, d), ana)] == [(18000, 12600)]
    r = _dias(cur, ana, d, d)[d]
    assert (r["logueado_s"], r["por_casos"], r["complemento"], r["total"]) == (12600, D("690.00"), D("0"), D("690.00"))
    # Estudio por estudio, las mismas horas trabajadas (la pausa es del estudio en que estaba).
    assert _estudios(cur, ana, d, d)[(d, x["a"]["id"])]["logueado_s"] == 12600


def _pausa_tardia(cur, u, e, desde, hasta, nombre):
    """Una pausa con tipo de un día de un mes ya cerrado, registrada ahora (un hecho atrasado, como un recálculo)."""
    v = _vigentes(cur)[nombre]
    ahora = _ahora(cur)
    _crudo(cur, "estado_participante", desde, registrado_en=ahora, estudio_id=e["id"], participante_id=u.participante_id,
           datos={"estado": "pausa", "motivo": nombre, "tipo_pausa_id": v["tipo_pausa_id"], "tipo_pausa_version": v["version_id"]})
    _crudo(cur, "estado_participante", hasta, registrado_en=ahora, estudio_id=e["id"], participante_id=u.participante_id,
           datos={"estado": "disponible"})


def _dia_de(lineas, u, d):
    return next(f for f in lineas if f["clase"] == "dia" and f["participante_id"] == u.participante_id and f["dia"] == d)


@pytest.mark.usefixtures("dsn_base")
def test_r107_4_mes_cerrado_no_cambia_y_reabierto_recalcula(cur, esc):
    """«Un mes ya cerrado en C104 no cambia; si se reabre, se recalcula con las horas trabajadas.» La pausa que llega
    tarde a un mes cerrado va como ajuste al primer mes abierto (DI-252), como cualquier hecho atrasado."""
    x = ana_del_pedido(cur, esc, [])
    adm, ana, d, m0, m1 = x["adm"], x["ana"], x["d"], x["m0"], x["m1"]
    _cerrar(cur, adm, m0)
    antes = _dia_de(_lineas(cur, adm, m0), ana, d)
    assert (antes["logueado_s"], antes["total"]) == (18000, D("1200.00"))
    _pausa_tardia(cur, ana, x["a"], _h(cur, d, "11:30"), _h(cur, d, "13:00"), "Almuerzo")
    despues = _dia_de(_lineas(cur, adm, m0), ana, d)
    assert (despues["logueado_s"], despues["complemento"], despues["total"]) == (18000, D("510.00"), D("1200.00"))
    assert [(a["participante_id"], a["monto"]) for a in _ajustes(cur, adm, m1)] == [(ana.participante_id, D("-510.00"))]
    _reabrir(cur, adm, m0)
    r = _dia_de(_lineas(cur, adm, m0), ana, d)
    assert (r["logueado_s"], r["complemento"], r["total"]) == (12600, D("0"), D("690.00"))


@pytest.mark.usefixtures("dsn_base")
def test_r107_4_aplicar_c107_no_genera_ajustes(cur, esc):
    """Las pausas de antes de C107 (sin tipo) cuentan como trabajadas: para todos los días de antes, trabajado =
    logueado, y aplicar la migración no deja ajustes aunque el encuestador se recalcule."""
    x = ana_del_pedido(cur, esc, [])
    adm, ana, d, m0, m1 = x["adm"], x["ana"], x["d"], x["m0"], x["m1"]
    _cerrar(cur, adm, m0)
    ahora = _ahora(cur)
    # Una pausa vieja, sin tipo, de 1 h 30 (escrita como antes de 0052, sin el disparador)…
    _crudo(cur, "estado_participante", _h(cur, d, "11:30"), registrado_en=ahora, estudio_id=x["a"]["id"],
           participante_id=ana.participante_id, datos={"estado": "pausa"})
    _crudo(cur, "estado_participante", _h(cur, d, "13:00"), registrado_en=ahora, estudio_id=x["a"]["id"],
           participante_id=ana.participante_id, datos={"estado": "disponible"})
    # …y una sesión atrasada en B (registrada ahora: el encuestador se recalcula).
    sid = str(uuid.uuid4())
    _crudo(cur, "sesion_iniciada", _h(cur, d, "15:00"), registrado_en=ahora, estudio_id=x["b"]["id"],
           participante_id=ana.participante_id, datos={"sesion_id": sid})
    _crudo(cur, "sesion_finalizada", _h(cur, d, "15:10"), registrado_en=ahora, estudio_id=x["b"]["id"],
           participante_id=ana.participante_id, datos={"sesion_id": sid, "motivo": "salir"})
    t = _de(_trabajado(cur, d, d), ana)
    assert all(f["trabajado_s"] == f["logueado_s"] for f in t) and sum(f["logueado_s"] for f in t) == 18000 + 600
    assert _ajustes(cur, adm, m1) == []


@pytest.mark.usefixtures("dsn_base")
def test_r107_4_cambiar_si_cuenta_no_cambia_las_pausas_hechas(cur, esc):
    """Cada pausa guarda la versión de su tipo: si la administración cambia «cuenta como horas trabajadas», las pausas
    ya hechas siguen valiendo lo que valían (rige para las que vienen)."""
    x = ana_del_pedido(cur, esc, ALMUERZO_1H30)
    d, ana, adm = x["d"], x["ana"], x["adm"]
    alm = _vigentes(cur)["Almuerzo"]
    _configurar(cur, adm, alm["tipo_pausa_id"], "Almuerzo", cuenta=True, orden=alm["orden"])
    d2 = _habil(d + dt.timedelta(days=1))
    _sesion_con_pausas(cur, esc, x["a"], ana, d2, ALMUERZO_1H30)
    t = {f["dia"]: f["trabajado_s"] for f in _de(_trabajado(cur, d, d2), ana)}
    assert (t[d], t[d2]) == (12600, 18000)


def _api_crudo(u, ruta, query):
    from invoke import api as rutas
    from invoke.enrutador import Peticion

    return rutas.despachar(Peticion("GET", ruta, query, b"", {"X-Dev-Uid": u.uid}))


def _segundos(v):
    if isinstance(v, dt.timedelta):
        return round(v.total_seconds())
    if isinstance(v, dt.time):
        return v.hour * 3600 + v.minute * 60 + v.second
    return round(float(v) * 86400)


@pytest.mark.usefixtures("dsn_base")
def test_r107_4_informe_por_tipo_y_horas_trabajadas(cur, esc, monkeypatch):
    """«El informe de inactividad (C99) suma, por encuestador y día, el tiempo en cada tipo de pausa y las horas
    trabajadas, además del tiempo logueado de hoy, que no cambia.» JSON, CSV y Excel con los mismos números; una pausa
    que cruza la medianoche se parte en los dos días; el filtro de estudios rige."""
    from openpyxl import load_workbook

    monkeypatch.setenv("INVOKE_TZ", ZONA)
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    x = ana_del_pedido(cur, esc, ALMUERZO_45_CAPACITACION_30)
    d, ana, a, b = x["d"], x["ana"], x["a"], x["b"]
    sup = esc.usuario("Sup", roles=("supervisor",))
    noche = d + dt.timedelta(days=1)
    # De 22:00 a 02:00, en B, con Almuerzo de 23:30 a 00:30: 30 min en cada día.
    _sesion_con_pausas(cur, esc, b, ana, noche, [("Almuerzo", "23:30", "00:30")], ini="22:00", fin="02:00")
    q = {"desde": d.isoformat(), "hasta": (noche + dt.timedelta(days=1)).isoformat()}
    r = _api_crudo(sup, "/api/supervision/inactividad", q)
    assert r.estado == 200, r.cuerpo
    j = json.loads(r.cuerpo)
    alm, cap = _id(cur, "Almuerzo"), _id(cur, "Capacitación")
    campos = [c["campo"] for c in j["columnas"]]
    assert campos[:7] == ["dia", "encuestador", "estudios", "logueado_s", "asignado_s", "inactivo_s", "tramos"]
    assert campos[7:] == [f"pausa_{alm}_s", f"pausa_{cap}_s", "trabajado_s"]
    assert [c["titulo"] for c in j["columnas"]][7:] == ["Almuerzo", "Capacitación", "Horas trabajadas"]
    filas = {f["dia"]: f for f in j["filas"] if f["participante_id"] == ana.participante_id}
    d1, d2, d3 = d.isoformat(), noche.isoformat(), (noche + dt.timedelta(days=1)).isoformat()
    assert (filas[d1]["logueado_s"], filas[d1][f"pausa_{alm}_s"], filas[d1][f"pausa_{cap}_s"], filas[d1]["trabajado_s"]) == (
        18000, 2700, 1800, 15300)
    assert (filas[d2]["logueado_s"], filas[d2][f"pausa_{alm}_s"], filas[d2]["trabajado_s"]) == (7200, 1800, 5400)
    assert (filas[d3]["logueado_s"], filas[d3][f"pausa_{alm}_s"], filas[d3]["trabajado_s"]) == (7200, 1800, 5400)
    for f in filas.values():
        assert f["trabajado_s"] == f["logueado_s"] - f[f"pausa_{alm}_s"]
    assert j["totales"]["trabajado_s"] == sum(f["trabajado_s"] for f in j["filas"])
    # CSV: claves estables por id del tipo.
    r = _api_crudo(sup, "/api/supervision/inactividad", {**q, "formato": "csv"})
    lineas = list(csv.reader(io.StringIO(r.cuerpo.decode("utf-8-sig")), delimiter=";"))
    assert lineas[0][7:] == [f"pausa_{alm}_s", f"pausa_{cap}_s", "trabajado_s"]
    por_csv = {ln[0]: [int(v) for v in ln[7:]] for ln in lineas[1:] if ln[1] == "Ana"}   # el nombre del participante
    assert por_csv[d1] == [2700, 1800, 15300] and por_csv[d3] == [1800, 0, 5400]
    # Excel: el nombre de hoy del tipo y duraciones [h]:mm:ss.
    r = _api_crudo(sup, "/api/supervision/inactividad", {**q, "formato": "xlsx"})
    hoja = load_workbook(io.BytesIO(r.cuerpo))["Inactividad por día"]
    cab = [c.value for c in hoja[1]]
    assert cab[7:] == ["Almuerzo", "Capacitación", "Horas trabajadas"]
    por_xlsx = {str(f[0])[:10]: [_segundos(v) for v in f[7:]] for f in hoja.iter_rows(min_row=2, values_only=True)
                if f[1] == "Ana"}
    assert por_xlsx[d1] == [2700, 1800, 15300]
    assert hoja.cell(row=2, column=10).number_format == "[h]:mm:ss"
    # Filtro de estudios: solo A (el día de las pausas del pedido); la noche en B no aparece.
    j = json.loads(_api_crudo(sup, "/api/supervision/inactividad", {**q, "estudios": str(a["id"])}).cuerpo)
    assert {f["dia"] for f in j["filas"] if f["participante_id"] == ana.participante_id} == {d1}


@pytest.mark.usefixtures("dsn_base")
def test_r107_4_horas_trabajadas_iguales_en_informe_y_liquidacion(cur, esc, monkeypatch):
    """Las horas trabajadas son las mismas en el informe de inactividad y en la liquidación (el mínimo del jornal): para
    cada día y encuestador, la línea del día es el trabajado del informe; estudio por estudio, el de trabajado_por_dia."""
    from invoke.servicios import inactividad

    monkeypatch.setenv("INVOKE_TZ", ZONA)
    x = ana_del_pedido(cur, esc, ALMUERZO_45_CAPACITACION_30)
    d, ana, a, b = x["d"], x["ana"], x["a"], x["b"]
    d2 = _habil(d + dt.timedelta(days=1))
    _sesion_con_pausas(cur, esc, a, ana, d2, [("Almuerzo", "09:30", "10:00")], ini="09:00", fin="11:00")
    _sesion_con_pausas(cur, esc, b, ana, d2, [("Capacitación", "12:00", "12:20"), ("Almuerzo", "12:30", "12:40")],
                       ini="11:30", fin="13:00")
    inf = {(f["dia"], f["participante_id"]): f["trabajado_s"]
           for f in inactividad.informe(cur, {"desde": d.isoformat(), "hasta": d2.isoformat()})["filas"]}
    dias = _dias(cur, ana, d, d2)
    assert {k: dias[k]["logueado_s"] for k in dias} == {k[0]: v for k, v in inf.items() if k[1] == ana.participante_id}
    assert dias[d2]["logueado_s"] == 2 * 3600 - 1800 + 5400 - 600
    tpd = {(f["dia"], f["estudio_id"]): f["trabajado_s"] for f in _de(_trabajado(cur, d, d2), ana)}
    assert {k: f["logueado_s"] for k, f in _estudios(cur, ana, d, d2).items()} == tpd


def _sesion_larga(cur, e, u, ini, pausa_desde, pausa_hasta, fin, nombre="Almuerzo"):
    """Una sesión que dura días: la pestaña queda abierta y latiendo en una pausa con tipo, que C16 ya no cierra por
    inactividad (DI-272). Disponible desde `ini`, la pausa de `pausa_desde` a `pausa_hasta`, sale en `fin`."""
    sid = str(uuid.uuid4())
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (e["id"], u.uid))
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=ini,
              datos={"sesion_id": sid})
    _disponible(cur, u, e, ini)
    _pausa(cur, u, e, pausa_desde, _id(cur, nombre))
    _disponible(cur, u, e, pausa_hasta)
    db.evento(cur, "sesion_finalizada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=fin,
              datos={"sesion_id": sid, "motivo": "salir"})


@pytest.mark.usefixtures("dsn_base")
def test_r107_4_una_pausa_de_mas_de_un_dia_se_resta_igual_en_el_informe_de_un_dia_y_en_el_de_un_rango(cur, esc):
    """Horas trabajadas = logueado menos las pausas de tipos que no cuentan, también con una pausa de más de un día: la
    pestaña de Ana queda en Almuerzo desde las 20:30 del día d-2 hasta las 09:00 del día d, y sale a las 10:00. El día d
    tiene 10 h logueadas y 1 h trabajada, se pida solo ese día o un rango que lo contiene; el d-1, ninguna trabajada."""
    m0, _, _ = _meses(cur)
    x = cargar_ejemplo_de_ana(cur, esc, m0)
    d = _habil(m0 + dt.timedelta(days=11))
    d2 = d - dt.timedelta(days=2)
    _sesion_larga(cur, x["a"], x["ana"], _h(cur, d2, "20:00"), _h(cur, d2, "20:30"), _h(cur, d, "09:00"), _h(cur, d, "10:00"))
    solo = {f["dia"]: (f["logueado_s"], f["trabajado_s"]) for f in _de(_trabajado(cur, d, d), x["ana"])}
    rango = {f["dia"]: (f["logueado_s"], f["trabajado_s"]) for f in _de(_trabajado(cur, d2, d), x["ana"])}
    assert solo == {d: (36000, 3600)}
    assert rango == {d2: (14400, 1800), d - dt.timedelta(days=1): (86400, 0), d: (36000, 3600)}


@pytest.mark.usefixtures("dsn_base")
def test_r107_4_una_pausa_que_cruza_el_inicio_del_mes_no_cuenta_el_dia_1(cur, esc):
    """La liquidación de C104 compara el mínimo con las horas trabajadas también el día 1 del mes, cuando la pausa que no
    cuenta empezó más de un día antes: Almuerzo desde las 18:00 de dos días antes del 1 hasta las 09:00 del 1, y sale a
    las 11:00. El 1 tiene 2 h trabajadas, menos que el mínimo (3 h de fin de semana, 4 h de semana): sin complemento."""
    m0, m1, _ = _meses(cur)
    x = cargar_ejemplo_de_ana(cur, esc, m0)
    ult = m1 - dt.timedelta(days=2)
    _sesion_larga(cur, x["a"], x["ana"], _h(cur, ult, "17:00"), _h(cur, ult, "18:00"), _h(cur, m1, "09:00"), _h(cur, m1, "11:00"))
    r = _dias(cur, x["ana"], m1, m1)[m1]
    assert (r["logueado_s"], r["complemento"], r["total"]) == (2 * 3600, D("0"), D("0"))


@pytest.mark.usefixtures("dsn_base")
def test_r107_4_pausa_tardia_que_empezo_antes_del_mes_cerrado_va_como_ajuste(cur, esc):
    """«Un mes ya cerrado en C104 no cambia»: la pausa que llega tarde va como ajuste al primer mes abierto (DI-252),
    también si empezó más de un día antes del mes. Ana estuvo logueada desde tres días antes del 1 hasta las 10:00 del
    2 (registrado a tiempo) y cobró el complemento esos dos días; se cierra el mes y llega tarde un Almuerzo desde
    antes del mes hasta las 09:00 del 2: los dos complementos vuelven como ajuste."""
    m0, m1, _ = _meses(cur)
    x = cargar_ejemplo_de_ana(cur, esc, m0)
    adm, ana, a = x["adm"], x["ana"], x["a"]
    ini, fin = _h(cur, m0 - dt.timedelta(days=3), "20:00"), _h(cur, m0 + dt.timedelta(days=1), "10:00")
    sid = str(uuid.uuid4())
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (a["id"], ana.uid))
    _crudo(cur, "sesion_iniciada", ini, estudio_id=a["id"], participante_id=ana.participante_id, datos={"sesion_id": sid})
    _crudo(cur, "estado_participante", ini, estudio_id=a["id"], participante_id=ana.participante_id,
           datos={"estado": "disponible", "sesion_id": sid})
    _crudo(cur, "sesion_finalizada", fin, estudio_id=a["id"], participante_id=ana.participante_id,
           datos={"sesion_id": sid, "motivo": "salir"})
    _cerrar(cur, adm, m0)
    dias = (m0, m0 + dt.timedelta(days=1))
    cobrado = sum(_dia_de(_lineas(cur, adm, m0), ana, d)["complemento"] for d in dias)
    assert cobrado > 0
    _pausa_tardia(cur, ana, a, _h(cur, m0 - dt.timedelta(days=3), "20:30"), _h(cur, m0 + dt.timedelta(days=1), "09:00"),
                  "Almuerzo")
    ajustes = _ajustes(cur, adm, m1)
    assert {x["participante_id"] for x in ajustes} == {ana.participante_id}
    assert sum(x["monto"] for x in ajustes) == -cobrado


# ═════════════════════════════ la migración 0052 ═════════════════════════════

def test_0052_forma():
    """Candados primero, la guarda de evento_pausa_idx (DI-233) antes del CREATE INDEX IF NOT EXISTS, los GRANT exactos
    (ninguno a PUBLIC; nada de escritura sobre las tablas nuevas), las funciones que corren como el dueño, y el CHECK al
    final, NOT VALID, con la lista de la 0049 más tipo_pausa_configurado: 70 tipos. Sin VALIDATE ni CONCURRENTLY."""
    from tests.test_c91_c99 import _sentencias
    from tests.test_c102_c103 import _tipos_en

    sentencias, bloques = _sentencias(M0052)
    assert sentencias[:3] == ["SET LOCAL lock_timeout = '5s'", "DO_CANDADOS", "DO_CANDADOS"]
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks == [("invoke.evento", "ACCESS EXCLUSIVE", "")] and "EXCEPTION WHEN lock_not_available" in bloques[0]
    assert "indisvalid" in bloques[1] and "reltuples" in bloques[1] and "evento_pausa_idx" in bloques[1]
    assert sentencias[3].startswith("CREATE INDEX IF NOT EXISTS evento_pausa_idx ON invoke.evento (ocurrido_en)")
    assert sentencias[-2] == "ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check"
    assert sentencias[-1].startswith("ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check") and sentencias[-1].endswith("NOT VALID")
    texto = "\n".join(sentencias)
    assert not re.search(r"\bVALIDATE\b|\bCONCURRENTLY\b|\bPUBLIC\b", texto)
    grants = [re.sub(r"\s+", " ", g) for g in re.findall(r"GRANT [^;]*?TO [a-z_, ]+(?=\n|$)", texto)]
    assert grants == [
        "GRANT SELECT ON invoke.tipo_pausa, invoke.tipo_pausa_version TO invoke_app, invoke_lectura",
        "GRANT EXECUTE ON FUNCTION invoke.configurar_tipo_pausa(text, bigint, text, boolean, boolean, integer, integer), "
        "invoke.tipos_pausa_admin(text), invoke.tipos_pausa_ofrecidos() TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.tipos_pausa_vigentes(), invoke.pausas_por_dia(date, date, text, bigint[], boolean), "
        "invoke.informe_trabajado(date, date, text, bigint[]), invoke.informe_pausas(date, date, text, bigint[]) "
        "TO invoke_app, invoke_lectura"], grants
    definer = re.findall(r"ALTER FUNCTION (invoke\.\w+)\([^)]*\)\s+SECURITY DEFINER SET search_path = invoke, pg_temp", texto)
    assert definer == ["invoke.configurar_tipo_pausa", "invoke.tipos_pausa_admin", "invoke.tg_evento_pausa",
                       "invoke.informe_trabajado"]
    assert "ALTER FUNCTION invoke.liquidacion_ajustes" in texto and "plan_cache_mode = force_custom_plan" in texto
    for tabla in ("tipo_pausa", "tipo_pausa_version"):
        assert f"CREATE TRIGGER {tabla}_inmutable BEFORE UPDATE OR DELETE ON invoke.{tabla}" in texto
        assert f"CREATE TRIGGER {tabla}_inmutable_truncate BEFORE TRUNCATE ON invoke.{tabla}" in texto
    assert re.search(r"CREATE TRIGGER evento_validar_pausa BEFORE INSERT ON invoke\.evento\s+FOR EACH ROW WHEN "
                     r"\(NEW\.tipo IN \('estado_participante', 'tipo_pausa_configurado'\)\)", texto)
    m49 = next((RAIZ / "db" / "migrations").glob("0049_*.sql")).read_text()
    tipos = _tipos_en(M0052.read_text())
    assert tipos == _tipos_en(m49) | {"tipo_pausa_configurado"} and len(tipos) == 70
    # Ninguna otra migración sin aplicar rehace el CHECK: la lista de 0052 es la única.
    for m in ("0050", "0051"):
        assert "evento_tipo_check" not in next((RAIZ / "db" / "migrations").glob(f"{m}_*.sql")).read_text()


@pytest.mark.usefixtures("dsn_base")
def test_0052_el_check_queda_not_valid_y_validarlo_pasa(cur):
    from tests.test_c91_c99 import _tipos_del_check

    tipos, validada = _tipos_del_check(cur)
    # C108: la 0053 suma los dos del aviso de caída del tronco (72 tipos), también NOT VALID.
    assert "tipo_pausa_configurado" in tipos and len(tipos) == 72 and validada is False
    with _como_superusuario(cur):
        with cur.connection.transaction():
            cur.execute("ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check")
            assert _tipos_del_check(cur)[1] is True
            raise psycopg.Rollback()
    assert _tipos_del_check(cur)[1] is False


def _guarda_0052():
    return re.findall(r"DO \$\$.*?\$\$;", M0052.read_text(), flags=re.S)[1]


@pytest.mark.usefixtures("dsn_base")
def test_0052_la_guarda_rechaza_un_indice_invalido(cur):
    """La guarda corre antes del CREATE INDEX IF NOT EXISTS: un evento_pausa_idx que un CONCURRENTLY dejó inválido, uno
    con otra definición o uno que falta en una base grande hacen fallar la migración sin cambiar nada. Válido, con la
    definición que espera la guarda (la misma que arma la guía)."""
    guarda = _guarda_0052()
    literal = re.search(r"\('evento_pausa_idx',\s*('CREATE INDEX.*?')\)", guarda, re.S).group(1)
    esperado = db.uno(cur, f"SELECT {literal} AS d")["d"]
    with _como_superusuario(cur):
        cur.execute("SET LOCAL search_path = pg_catalog")
        r = db.uno(cur, """SELECT i.indisvalid, pg_get_indexdef(i.indexrelid) AS d FROM pg_index i
                           WHERE i.indexrelid = 'invoke.evento_pausa_idx'::regclass""")
        cur.execute("SET LOCAL search_path = DEFAULT")
        assert r["indisvalid"] and r["d"] == esperado, (r, esperado)
        cur.execute(guarda)

        def rechaza(preparar, patron):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState, match=patron), cur.connection.transaction():
                for sql in preparar:
                    cur.execute(sql)
                cur.execute(guarda)

        rechaza(["UPDATE pg_index SET indisvalid = false WHERE indexrelid = 'invoke.evento_pausa_idx'::regclass"], "quedó inválido")
        rechaza(["DROP INDEX invoke.evento_pausa_idx", "CREATE INDEX evento_pausa_idx ON invoke.evento (participante_id)"],
                "no es el esperado")
        rechaza(["DROP INDEX invoke.evento_pausa_idx", "UPDATE pg_class SET reltuples = 2e6 WHERE oid = 'invoke.evento'::regclass"],
                "falta el índice")
        with cur.connection.transaction():
            cur.execute("DROP INDEX invoke.evento_pausa_idx")
            cur.execute("UPDATE pg_class SET reltuples = 100 WHERE oid = 'invoke.evento'::regclass")
            cur.execute(guarda)      # base chica: lo arma la migración misma
            raise psycopg.Rollback()
        assert db.uno(cur, "SELECT to_regclass('invoke.evento_pausa_idx') IS NOT NULL AS hay")["hay"]


@pytest.mark.usefixtures("dsn_base")
def test_0052_trabajado_inlinable_y_usa_indices(cur):
    """pausas_por_dia, trabajado_por_dia y liquidacion_calculo son SQL, STABLE, sin SECURITY DEFINER ni SET: el planner
    las inlina (la pantalla del mes en ~1 s, como C104). Usan evento_pausa_idx y evento_sesion_fin_idx. La aplicación
    no ejecuta trabajado_por_dia ni el cálculo (como logueado_por_dia, test_c104)."""
    fuentes = db.todos(cur, """SELECT proname, prosecdef, proisstrict, proconfig, provolatile,
                                      (SELECT lanname FROM pg_language WHERE oid = prolang) AS l
                               FROM pg_proc WHERE pronamespace = 'invoke'::regnamespace AND proname IN
                                 ('pausas_por_dia', 'trabajado_por_dia', 'liquidacion_calculo')""")
    assert len(fuentes) == 3
    assert all(not f["prosecdef"] and not f["proisstrict"] and f["proconfig"] is None and f["provolatile"] == "s"
               and f["l"] == "sql" for f in fuentes), fuentes
    with _como_superusuario(cur):
        plan = "\n".join(r["QUERY PLAN"] for r in db.todos(cur, """EXPLAIN SELECT count(*)
            FROM invoke.liquidacion_calculo('2026-11-01', '2026-11-30', 'America/Montevideo')"""))
    assert "Function Scan on trabajado_por_dia" not in plan and "Function Scan on pausas_por_dia" not in plan, plan
    assert "evento_pausa_idx" in plan and "evento_sesion_fin_idx" in plan, plan
    for firma in ("trabajado_por_dia(date, date, text)", "liquidacion_calculo(date, date, text, bigint[])"):
        for rol in ("invoke_app", "invoke_lectura"):
            assert db.uno(cur, "SELECT has_function_privilege(%s, %s, 'EXECUTE') AS ok", (rol, f"invoke.{firma}"))["ok"] is False


@pytest.mark.skipif(not __import__("os").environ.get("INVOKE_TEST_LENTO"), reason="INVOKE_TEST_LENTO=1: la medición con 4,7 M de eventos")
def test_lento_liquidacion_con_pausas_en_menos_de_5_segundos():
    """La pantalla del mes con pausas Almuerzo y Capacitación por encuestador y día (scripts/medir_liquidacion.py)."""
    import os
    import subprocess
    import sys

    r = subprocess.run([sys.executable, str(RAIZ / "scripts" / "medir_liquidacion.py"), "--dsn", os.environ["INVOKE_TEST_DSN"]],
                       capture_output=True, text=True, timeout=3600)
    assert r.returncode == 0, r.stdout + r.stderr
