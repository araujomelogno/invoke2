"""C21 a C23: cuota llena y guía desactivada en casos reservados y agendados, y agendas hard y soft
(specs/INVOKE 2 — C21 y C22 cuota llena y guía desactivada en casos reservados y agenda.md).

C21: una cuota de pool llena saca a sus casos de todo lo que entrega el asignador, no solo del pool:
reservas, agendas generales y pool. C22: desactivar una guía avisa lo que deja sin entregar, deja un
hecho y, si se pide, libera sus reservas. C23: cada agenda dice si es un compromiso de hora (hard) o
una preferencia (soft), y el asignador ordena por eso.
"""
import datetime as dt
import os
import time
import uuid

import psycopg
import pytest

from invoke import db
from invoke.dominio import tablero as calc
from invoke.enrutador import ErrorHttp
from invoke.servicios import agendas, cuotas, estacion, muestra, propiedades, tablero
from tests.test_c18a import (AGENDADA, CONTESTA, _cierre, _en_sesion, _estudio_al_mediodia, _eventos, _falla, _paso,
                             _pedir, _t)
from tests.test_c18b import _asignar, _equipo, _http

pytestmark = pytest.mark.usefixtures("dsn_base")


# ─────────────────────────── ayudas ───────────────────────────

def _segmento(cur, esc):
    """La propiedad de guía «segmento» (premium / privado), para armar cuotas de pool."""
    adm = esc.usuario("Admin", roles=("administrador",))
    seg = propiedades.crear(cur, adm, {"clave": f"segmento_{uuid.uuid4().hex[:6]}", "etiqueta": "Segmento", "tipo": "categorica",
                                       "categorias": [{"clave": "premium", "etiqueta": "Premium"},
                                                      {"clave": "privado", "etiqueta": "Privado"}]})
    return seg


def _caso(esc, e, seg, valor, **campos):
    c = esc.caso(e, **campos)
    cat = next(x["id"] for x in seg["categorias"] if x["clave"] == valor)
    esc.cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_crudo)
                       VALUES (%s, %s, %s, %s)""", (c["id"], seg["id"], cat, valor))
    return c


def _cuota(cur, e, seg, objetivo=0, nombre="Premium"):
    """Una cuota de pool sobre el segmento; con objetivo 0 ya está llena."""
    return cuotas.crear(cur, e["id"], {"nombre": nombre, "objetivo": objetivo,
                                       "condicion": {"op": "==", "args": [{"guia": seg["clave"]}, "premium"]}})


def _agendar(esc, u, e, caso, desde_min, hasta_min, clase, preservar=False):
    _en_sesion(esc, u, e)
    if esc.caso_estado(caso["id"])["asignado_a"] != u.participante_id:
        db.evento(esc.cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    esc.intento(u, caso, CONTESTA, AGENDADA, agenda={"desde": _t(esc.cur, desde_min).isoformat(), "clase": clase,
                                                     "hasta": _t(esc.cur, hasta_min).isoformat(),
                                                     "preservar_encuestador": preservar})
    return caso


def _guia(cur, e, nombre="Guía B"):
    return db.uno(cur, "INSERT INTO invoke.guia (estudio_id, nombre, semilla) VALUES (%s, %s, 3) RETURNING id", (e["id"], nombre))["id"]


def _set_activa(cur, guia_id, activa, autor="uid-admin"):
    return muestra.actualizar_guia(cur, guia_id, {"activa": activa}, autor)


# ─────────────────────────── C21: cuota llena ───────────────────────────

def test_r21_1_una_reserva_en_una_cuota_llena_no_se_entrega_y_vuelve_al_desocuparse(cur, esc):
    e, a, b, sup = _equipo(esc)
    seg = _segmento(cur, esc)
    premium = _caso(esc, e, seg, "premium")
    privado = _caso(esc, e, seg, "privado")
    _asignar(esc, sup, e, [premium], a)
    q = _cuota(cur, e, seg, objetivo=0)
    assert _pedir(esc, a, e)["id"] == privado["id"], "la reserva en la cuota llena se saltea; sigue el resto"
    ce = esc.caso_estado(premium["id"])
    assert ce["reservado_para"] == a.participante_id, "P-C21: la reserva se conserva"
    esc.intento(a, privado, 5)
    cuotas.actualizar(cur, q["id"], {"objetivo": 10})
    c = _pedir(esc, a, e)
    assert c["id"] == premium["id"] and _paso(cur, premium["id"]) == 2, "se desocupó: vuelve con su prioridad"


def test_r21_1_tampoco_una_agenda_general(cur, esc):
    e, a, b, sup = _equipo(esc)
    seg = _segmento(cur, esc)
    premium = _agendar(esc, b, e, _caso(esc, e, seg, "premium"), -5, 60, "hard")
    privado = _caso(esc, e, seg, "privado")
    _cuota(cur, e, seg)
    assert _pedir(esc, a, e)["id"] == privado["id"]
    assert esc.caso_estado(premium["id"])["estado"] == "agendado"


def test_r21_1_una_cuota_de_entrevista_no_frena_nada(cur, esc):
    """Una cuota que depende de respuestas no se sabe hasta la entrevista: no saca ninguna reserva."""
    e, a, b, sup = _equipo(esc)
    caso = esc.caso(e)
    _asignar(esc, sup, e, [caso], a)
    q = cuotas.crear(cur, e["id"], {"nombre": "Mujeres", "objetivo": 0, "condicion": {"op": "==", "args": [{"var": "SEXO"}, "2"]}})
    assert q["momento"] == "entrevista"
    assert _pedir(esc, a, e)["id"] == caso["id"]


def test_r21_1_un_caso_que_ya_tiene_alguien_no_se_le_saca(cur, esc):
    e, a, b, sup = _equipo(esc)
    seg = _segmento(cur, esc)
    premium = _caso(esc, e, seg, "premium")
    _asignar(esc, sup, e, [premium], a)
    assert _pedir(esc, a, e)["id"] == premium["id"]
    _cuota(cur, e, seg)
    assert esc.caso_estado(premium["id"])["asignado_a"] == a.participante_id, "lo termina quien lo tiene"


def test_r21_2_el_pacer_no_disca_un_caso_fuera_de_cuota(cur, esc):
    e, a, b, sup = _equipo(esc, modo_discado="power")
    seg = _segmento(cur, esc)
    _agendar(esc, b, e, _caso(esc, e, seg, "premium"), -5, 60, "soft")
    privado = _caso(esc, e, seg, "privado")
    _caso(esc, e, seg, "premium")
    _cuota(cur, e, seg)
    llamadas = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 5)", (e["id"],))
    assert [x["caso_id"] for x in llamadas] == [privado["id"]]


def test_r21_3_la_busqueda_avisa_y_la_base_rechaza_la_asignacion(cur, esc):
    e, a, b, sup = _equipo(esc)
    seg = _segmento(cur, esc)
    premium = _caso(esc, e, seg, "premium", telefono="098 111 222")
    _cuota(cur, e, seg, nombre="Premium del norte")
    (f,) = agendas.buscar(cur, e["id"], "098111222")
    assert f["asignable"] is False
    assert f["aviso"] == "Este caso está fuera de cuota («Premium del norte»): no se le va a entregar a nadie."
    with pytest.raises(ErrorHttp) as err:
        _asignar(esc, sup, e, [premium], a)
    assert err.value.estado == 409 and "Premium del norte" in str(err.value)
    _falla(cur, "fuera de cuota", lambda: cur.execute("SELECT invoke.reservar_caso(%s, %s, %s, NULL)",
                                                      (premium["id"], a.participante_id, sup.uid)))


def test_r21_4_y_r21_6_el_listado_marca_fuera_de_cuota_y_se_desmarca_solo(cur, esc):
    e, a, b, sup = _equipo(esc)
    seg = _segmento(cur, esc)
    premium, privado = _caso(esc, e, seg, "premium"), _caso(esc, e, seg, "privado")
    _asignar(esc, sup, e, [premium, privado], a)
    q = _cuota(cur, e, seg, nombre="Premium")
    filas = {f["caso_id"]: f for f in agendas.listado(cur, e["id"])}
    assert filas[premium["id"]]["fuera_de_cuota"] == "Premium" and filas[privado["id"]]["fuera_de_cuota"] is None
    cuotas.actualizar(cur, q["id"], {"objetivo": 10})
    assert all(f["fuera_de_cuota"] is None for f in agendas.listado(cur, e["id"]))


def test_r21_5_agendar_un_caso_en_una_cuota_llena_avisa_pero_deja(cur, esc):
    e, a, b, sup = _equipo(esc)
    seg = _segmento(cur, esc)
    caso = _caso(esc, e, seg, "premium")
    _en_sesion(esc, a, e)
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=a.participante_id)
    _cuota(cur, e, seg, nombre="Premium")
    r = estacion.llamar(cur, a, {"caso_id": caso["id"], "telefono_id": caso["telefono_id"]})
    db.evento(cur, "llamada_conectada", caso_id=caso["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id)
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id,
              datos={"causa": 16})
    res = estacion.finalizar(cur, a, {"caso_id": caso["id"], "llamada_id": r["llamada_id"], "disposicion_telefono": CONTESTA,
                                      "disposicion_encuesta": AGENDADA,
                                      "agenda": {"desde": _t(cur, 60).isoformat(), "hasta": _t(cur, 90).isoformat(), "clase": "hard"}})
    assert res["aviso"] == "La cuota «Premium» ya está completa: si no se desocupa, esta agenda no se va a entregar."
    assert esc.caso_estado(caso["id"])["estado"] == "agendado"


def test_r21_5_sin_cuota_llena_no_hay_aviso(cur, esc):
    e, a, b, sup = _equipo(esc)
    caso = esc.caso(e)
    _en_sesion(esc, a, e)
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=a.participante_id)
    r = estacion.llamar(cur, a, {"caso_id": caso["id"], "telefono_id": caso["telefono_id"]})
    db.evento(cur, "llamada_conectada", caso_id=caso["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id)
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id,
              datos={"causa": 16})
    res = estacion.finalizar(cur, a, {"caso_id": caso["id"], "llamada_id": r["llamada_id"], "disposicion_telefono": CONTESTA,
                                      "disposicion_encuesta": AGENDADA,
                                      "agenda": {"desde": _t(cur, 60).isoformat(), "clase": "soft"}})
    assert "aviso" not in res


# ─────────────────────────── C22: guía desactivada ───────────────────────────

def test_r22_1_lo_que_deja_sin_entregar(cur, esc):
    e, a, b, sup = _equipo(esc)
    g = _guia(cur, e)
    casos = [esc.caso(e, guia_id=g) for _ in range(4)]
    _asignar(esc, sup, e, casos[:1], a)
    for c in casos[1:3]:
        _agendar(esc, b, e, c, -5, 60, "soft")
    c = muestra.consecuencias_desactivar_guia(cur, g)
    assert (c["agendados"], c["reservados"]) == (3, 1)
    assert c["texto"] == ("Esta guía tiene 3 casos agendados, uno de ellos reservado para un encuestador. "
                          "Mientras esté desactivada no se van a entregar.")


def test_r22_1_sin_agendas_se_desactiva_sin_dialogo(cur, esc):
    e, a, b, sup = _equipo(esc)
    g = _guia(cur, e)
    esc.caso(e, guia_id=g)
    c = muestra.consecuencias_desactivar_guia(cur, g)
    assert (c["agendados"], c["reservados"], c["texto"]) == (0, 0, "")


def test_r22_2_activar_y_desactivar_dejan_un_hecho_con_autor_y_cuentas(cur, esc):
    e, a, b, sup = _equipo(esc)
    g = _guia(cur, e, "Interior")
    caso = esc.caso(e, guia_id=g)
    _asignar(esc, sup, e, [caso], a)
    _set_activa(cur, g, False, autor="uid-ana-admin")
    _set_activa(cur, g, True, autor="uid-ana-admin")
    evs = db.todos(cur, """SELECT tipo, autor, estudio_id, datos FROM invoke.evento
                           WHERE tipo IN ('guia_activada', 'guia_desactivada') AND (datos ->> 'guia_id')::bigint = %s
                           ORDER BY id""", (g,))
    assert [x["tipo"] for x in evs] == ["guia_desactivada", "guia_activada"]
    assert all(x["autor"] == "uid-ana-admin" and x["estudio_id"] == e["id"] for x in evs)
    assert evs[0]["datos"] == {"guia_id": g, "nombre": "Interior", "agendados": 1, "reservados": 1}
    _set_activa(cur, g, True, autor="uid-ana-admin")
    assert db.uno(cur, """SELECT count(*) AS n FROM invoke.evento WHERE tipo IN ('guia_activada', 'guia_desactivada')
                          AND (datos ->> 'guia_id')::bigint = %s""", (g,))["n"] == 2, "sin cambio no hay hecho"


def test_r22_3_y_r22_4_la_reserva_sobrevive_no_se_entrega_y_vuelve_al_reactivar(cur, esc):
    e, a, b, sup = _equipo(esc)
    g = _guia(cur, e, "Interior")
    reservado = esc.caso(e, guia_id=g)
    otro = esc.caso(e)
    _asignar(esc, sup, e, [reservado], a)
    _set_activa(cur, g, False)
    assert esc.caso_estado(reservado["id"])["reservado_para"] == a.participante_id
    (f,) = [x for x in agendas.listado(cur, e["id"]) if x["caso_id"] == reservado["id"]]
    assert f["guia_desactivada"] is True and f["guia"] == "Interior"
    (hallado,) = agendas.buscar(cur, e["id"], str(reservado["id"]))
    assert hallado["asignable"] and "Su guía («Interior») está desactivada" in hallado["aviso"]
    assert _pedir(esc, a, e)["id"] == otro["id"]
    esc.intento(a, otro, 5)
    _set_activa(cur, g, True)
    assert _pedir(esc, a, e)["id"] == reservado["id"]


def test_r22_5_liberar_las_reservas_al_desactivar(cur, esc):
    e, a, b, sup = _equipo(esc)
    g = _guia(cur, e)
    reservados = [esc.caso(e, guia_id=g) for _ in range(2)]
    _asignar(esc, sup, e, reservados, a)
    r = muestra.actualizar_guia(cur, g, {"activa": False, "liberar_reservas": True}, "uid-admin")
    assert r["reservas_liberadas"] == 2
    for c in reservados:
        assert esc.caso_estado(c["id"])["reservado_para"] is None
        (lib,) = _eventos(cur, "reserva_liberada", c["id"])
        assert lib["datos"]["motivo"] == "guia_desactivada" and lib["autor"] == "uid-admin"


def test_r22_5_liberar_solo_al_desactivar(cur, esc):
    e, a, b, sup = _equipo(esc)
    g = _guia(cur, e)
    with pytest.raises(ErrorHttp) as err:
        muestra.actualizar_guia(cur, g, {"activa": True, "liberar_reservas": True}, "uid-admin")
    assert err.value.estado == 400
    _falla(cur, "activa", lambda: cur.execute("SELECT invoke.liberar_reservas_guia(%s, 'x')", (g,)))


def test_r22_api(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e, a, b, sup = _equipo(esc)
    adm = esc.usuario("Admin", roles=("administrador",))
    g = _guia(cur, e)
    _asignar(esc, sup, e, [esc.caso(e, guia_id=g)], a)
    assert _http(sup.uid, "GET", f"/api/guias/{g}/consecuencias")[0] == 403
    st, r = _http(adm.uid, "GET", f"/api/guias/{g}/consecuencias")
    assert st == 200 and (r["agendados"], r["reservados"]) == (1, 1) and r["texto"]
    st, r = _http(adm.uid, "PATCH", f"/api/guias/{g}", {"activa": False, "liberar_reservas": True})
    assert st == 200 and r["reservas_liberadas"] == 1
    ev = db.uno(cur, "SELECT autor FROM invoke.evento WHERE tipo = 'guia_desactivada' AND (datos ->> 'guia_id')::bigint = %s", (g,))
    assert ev["autor"] == adm.uid


# ─────────────────────────── C23: hard y soft ───────────────────────────

def test_r23_1_la_clase_es_obligatoria_en_la_api_y_en_la_base(cur, esc):
    e, a, b, sup = _equipo(esc)
    caso = esc.caso(e)
    _en_sesion(esc, a, e)
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=a.participante_id)
    r = estacion.llamar(cur, a, {"caso_id": caso["id"], "telefono_id": caso["telefono_id"]})
    db.evento(cur, "llamada_conectada", caso_id=caso["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id)
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id,
              datos={"causa": 16})
    datos = {"caso_id": caso["id"], "llamada_id": r["llamada_id"], "disposicion_telefono": CONTESTA,
             "disposicion_encuesta": AGENDADA, "agenda": {"desde": _t(cur, 60).isoformat()}}
    for clase in (None, "media", ""):
        d = {**datos, "agenda": {**datos["agenda"], **({"clase": clase} if clase is not None else {})}}
        with pytest.raises(ErrorHttp) as err:
            estacion.finalizar(cur, a, d)
        assert err.value.estado == 400 and "compromiso" in str(err.value)
    _falla(cur, "una agenda lleva su clase", lambda: db.evento(
        cur, "disposicion_encuesta", caso_id=caso["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id,
        datos={"codigo": AGENDADA, "origen": "encuestador", "agenda_desde": _t(cur, 60).isoformat()}))


def test_r23_1_la_clase_se_proyecta_y_se_reconstruye(cur, esc):
    e, a, b, sup = _equipo(esc)
    hard = _agendar(esc, a, e, esc.caso(e), 30, 60, "hard")
    soft = _agendar(esc, a, e, esc.caso(e), 30, 240, "soft", preservar=True)
    asignado = esc.caso(e)
    _asignar(esc, sup, e, [asignado], b)
    antes = {c["id"]: esc.caso_estado(c["id"]) for c in (hard, soft, asignado)}
    assert (antes[hard["id"]]["agenda_clase"], antes[hard["id"]]["reserva_clase"]) == ("hard", None)
    assert (antes[soft["id"]]["agenda_clase"], antes[soft["id"]]["reserva_clase"]) == ("soft", "soft")
    assert antes[asignado["id"]]["reserva_clase"] == "hard", "lo que asigna el supervisor es un compromiso"
    (ev,) = _eventos(cur, "disposicion_encuesta", hard["id"])
    assert ev["datos"]["clase"] == "hard"
    cur.execute("SET ROLE postgres")
    for c in (hard, soft, asignado):
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (c["id"],))
    cur.execute("SET ROLE invoke_app")
    for c in (hard, soft, asignado):
        d = esc.caso_estado(c["id"])
        assert (d["agenda_clase"], d["reserva_clase"]) == (antes[c["id"]]["agenda_clase"], antes[c["id"]]["reserva_clase"])


def test_r23_1_al_salir_de_la_agenda_la_clase_se_borra(cur, esc):
    e, a, b, sup = _equipo(esc)
    caso = _agendar(esc, b, e, esc.caso(e), -5, 60, "hard")
    assert _pedir(esc, a, e)["id"] == caso["id"]
    esc.intento(a, caso, 5)
    assert esc.caso_estado(caso["id"])["agenda_clase"] is None


def test_r23_3_una_hard_general_va_antes_que_una_soft_mia(cur, esc):
    e, a, b, sup = _equipo(esc)
    soft_mia = _agendar(esc, a, e, esc.caso(e), -5, 60, "soft", preservar=True)
    hard_general = _agendar(esc, b, e, esc.caso(e), -5, 60, "hard")
    esc.caso(e)
    assert _pedir(esc, a, e)["id"] == hard_general["id"] and _paso(cur, hard_general["id"]) == 3
    esc.intento(a, hard_general, 5)
    assert _pedir(esc, a, e)["id"] == soft_mia["id"] and _paso(cur, soft_mia["id"]) == 4


def test_r23_3_entre_dos_hard_la_mia_primero(cur, esc):
    e, a, b, sup = _equipo(esc)
    hard_general = _agendar(esc, b, e, esc.caso(e), -10, 60, "hard")
    hard_mia = _agendar(esc, a, e, esc.caso(e), -5, 60, "hard", preservar=True)
    c = _pedir(esc, a, e)
    assert c["id"] == hard_mia["id"] and _paso(cur, hard_mia["id"]) == 1
    datos = db.uno(cur, """SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_asignado'
                           ORDER BY id DESC LIMIT 1""", (hard_mia["id"],))["datos"]
    assert datos["clase"] == "hard" and datos["reserva"] is True
    esc.intento(a, hard_mia, 5)
    assert _pedir(esc, a, e)["id"] == hard_general["id"]


def test_r23_3_una_reserva_sigue_siendo_exclusiva(cur, esc):
    e, a, b, sup = _equipo(esc)
    hard_de_ana = _agendar(esc, a, e, esc.caso(e), -5, 60, "hard", preservar=True)
    soft = _agendar(esc, a, e, esc.caso(e), -5, 60, "soft")
    assert _pedir(esc, b, e)["id"] == soft["id"], "la hard de Ana no le llega a Bruno"
    assert esc.caso_estado(hard_de_ana["id"])["reservado_para"] == a.participante_id


def test_r23_3_con_solo_soft_el_orden_de_c18_no_cambia(cur, esc):
    """Mía en ventana, mía pasada, general (por hora de la ventana) y pool, como C18."""
    e, a, b, sup = _equipo(esc)
    pool = esc.caso(e)
    general = _agendar(esc, b, e, esc.caso(e), -5, 60, "soft")
    pasada = _agendar(esc, a, e, esc.caso(e), -60, -30, "soft", preservar=True)
    ahora = _agendar(esc, a, e, esc.caso(e), -5, 60, "soft", preservar=True)
    orden = []
    for _ in range(4):
        c = _pedir(esc, a, e)
        orden.append((c["id"], _paso(cur, c["id"])))
        esc.intento(a, c, 5)
    assert orden == [(ahora["id"], 4), (pasada["id"], 5), (general["id"], 6), (pool["id"], 7)]


def test_r23_4_el_listado_ordena_por_clase_y_marca_las_hard_a_rescatar(cur, esc):
    e, a, b, sup = _equipo(esc)
    soft = _agendar(esc, b, e, esc.caso(e), 5, 240, "soft")
    por_empezar = _agendar(esc, b, e, esc.caso(e), 10, 40, "hard")
    lejana = _agendar(esc, b, e, esc.caso(e), 120, 150, "hard")
    filas = agendas.listado(cur, e["id"])
    assert [f["caso_id"] for f in filas] == [por_empezar["id"], lejana["id"], soft["id"]]
    assert [f["clase"] for f in filas] == ["hard", "hard", "soft"]
    assert [f["alerta"] for f in filas] == ["por_empezar", None, None]


def test_r23_4_una_hard_que_se_paso_sin_llamada(cur, esc):
    e, a, b, sup = _equipo(esc)
    caso = _agendar(esc, b, e, esc.caso(e), 0.02, 0.04, "hard")
    time.sleep(3)
    (f,) = agendas.listado(cur, e["id"])
    assert f["alerta"] == "se_paso"


def test_r23_5_las_agendas_y_reservas_que_ya_existian_se_convierten():
    """Una base en 0025: las agendas pasan a soft, las reservas del supervisor a hard y las propias
    a soft. Nada más cambia."""
    from migrar import migraciones
    from psycopg.rows import dict_row

    from tests.conftest import Escenario

    admin = os.environ["INVOKE_TEST_DSN"]
    nombre = f"invoke_c23_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre
    try:
        todas = migraciones()
        m26 = next(r for r in todas if r.name.startswith("0026"))
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in todas:
                if r.name < m26.name:
                    c.execute(r.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            c.execute("SET ROLE invoke_app")
            db.usar_conexion(c)
            aviso, estacion._aviso_cuota_llena = estacion._aviso_cuota_llena, lambda cur, caso_id: None
            try:
                with c.cursor() as cur:
                    esc = Escenario(cur)
                    e, a, b, sup = _equipo(esc)
                    general = _agendar(esc, b, e, esc.caso(e), 30, 60, "hard")
                    propia = _agendar(esc, a, e, esc.caso(e), 30, 60, "hard", preservar=True)
                    asignado = esc.caso(e)
                    _asignar(esc, sup, e, [asignado], b)
                    antes = {f["caso_id"]: f for f in cur.execute(
                        "SELECT * FROM invoke.caso_estado WHERE estudio_id = %s", (e["id"],)).fetchall()}
                c.commit()
            finally:
                db.usar_conexion(None)
                estacion._aviso_cuota_llena = aviso
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(m26.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            despues = {f["caso_id"]: f for f in c.execute(
                "SELECT * FROM invoke.caso_estado WHERE estudio_id = %s", (e["id"],)).fetchall()}
        clases = {k: (v["agenda_clase"], v["reserva_clase"]) for k, v in despues.items()}
        assert clases[general["id"]] == ("soft", None), "lo que se agendó antes de la 0026 era una preferencia"
        assert clases[propia["id"]] == ("soft", "soft")
        assert clases[asignado["id"]] == (None, "hard")
        for k, v in antes.items():
            assert {c: despues[k][c] for c in v} == v, "fuera de la clase, nada cambia"
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')


def _agenda_pasada(cur, e, caso, quien, desde, hasta, clase, llamada_en=None):
    """Una agenda (en el log) cuya ventana ya terminó y, si se pide, una llamada a esa hora."""
    def ev(tipo, t, **k):
        cols = {"tipo": tipo, "ocurrido_en": t, "registrado_en": t, "estudio_id": e["id"], "caso_id": caso["id"], **k}
        if "datos" in cols:
            cols["datos"] = db.Jsonb(cols["datos"])
        cur.execute(f"INSERT INTO invoke.evento ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", tuple(cols.values()))

    t0 = desde - dt.timedelta(days=1)
    for t in [t0] + ([llamada_en] if llamada_en else []):
        lid = str(uuid.uuid4())
        ev("llamada_originada", t, llamada_id=lid, datos={"tipo": "encuesta", "numero": caso["numero"], "modo": "preview",
                                                          "telefono_id": caso["telefono_id"]})
        ev("llamada_conectada", t + dt.timedelta(seconds=20), llamada_id=lid, participante_id=quien.participante_id)
        ev("llamada_finalizada", t + dt.timedelta(minutes=5), llamada_id=lid, participante_id=quien.participante_id,
           datos={"causa": 16})
        ev("disposicion_telefono", t + dt.timedelta(minutes=5, seconds=5), llamada_id=lid,
           participante_id=quien.participante_id, datos={"codigo": CONTESTA})
        d = {"codigo": AGENDADA, "origen": "encuestador", "agenda_desde": desde.isoformat(),
             "agenda_hasta": hasta.isoformat(), "clase": clase, "preservar_encuestador": False}
        ev("disposicion_encuesta", t + dt.timedelta(minutes=5, seconds=10), llamada_id=lid,
           participante_id=quien.participante_id, datos=d)


def test_r23_7_el_tablero_mide_cuantas_hard_se_llamaron_en_su_ventana(cur, esc):
    e, a, b, sup = _equipo(esc)
    ahora = db.uno(cur, "SELECT clock_timestamp() AS t")["t"]
    desde, hasta = ahora - dt.timedelta(hours=3), ahora - dt.timedelta(hours=2)
    cumplida, incumplida, soft = esc.caso(e), esc.caso(e), esc.caso(e)
    _agenda_pasada(cur, e, cumplida, a, desde, hasta, "hard", llamada_en=desde + dt.timedelta(minutes=10))
    _agenda_pasada(cur, e, incumplida, a, desde, hasta, "hard")
    _agenda_pasada(cur, e, soft, a, desde, hasta, "soft")
    ag = tablero.muestra(cur, e["id"])["agendas"]
    # La cumplida tiene dos agendas en el log (la de ayer y la que se repitió en la llamada a tiempo).
    assert (ag["agendas"], ag["hard"], ag["hard_en_ventana"]) == (4, 3, 2)
    assert ag["cumplimiento_hard"]["denominador"] == 3


def test_r23_7_la_cuenta_es_pura():
    r = calc.cumplimiento_agendas({"agendas": 10, "hard": 4, "hard_en_ventana": 3})
    assert (r["parte_hard"]["numerador"], r["parte_hard"]["denominador"]) == (4, 10)
    assert (r["cumplimiento_hard"]["numerador"], r["cumplimiento_hard"]["denominador"]) == (3, 4)
