"""C18b: el supervisor asigna casos y administra las agendas (R18.4 a R18.8 de
specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).

Asignar es reservar con origen `supervisor` (C18a): exclusiva hasta el cierre del día de
operación, primera en el asignador de quien la recibe. Reasignar es liberar y volver a reservar.
"""
import datetime as dt
import json

import psycopg
import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import agendas, estacion, telefonia

from tests.test_c18a import (CONTESTA, NO_CONTESTA, _agendar, _cerrar, _cierre, _en_sesion, _estudio_al_mediodia,
                             _eventos, _paso, _pedir, _t)

pytestmark = pytest.mark.usefixtures("dsn_base")


# ─────────────────────────── ayudas ───────────────────────────

def _equipo(esc, **params):
    """Un estudio (mediodía local), Ana y Bruno asignados a él y una supervisora."""
    e = _estudio_al_mediodia(esc, **params)
    a, b, sup = esc.usuario("Ana"), esc.usuario("Bruno"), esc.usuario("Sup", ("supervisor",))
    for u in (a, b):
        esc.cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s)", (e["id"], u.uid))
    return e, a, b, sup


def _asignar(esc, sup, e, casos, para, nota=""):
    return agendas.asignar(esc.cur, sup, e["id"], [c["id"] for c in casos], para.uid, nota)


def _http(uid, metodo, ruta, cuerpo=None):
    ruta, _, q = ruta.partition("?")
    query = dict(x.split("=", 1) for x in q.split("&")) if q else {}
    r = api.despachar(Peticion(metodo, ruta, query, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo or b"null")


def _sin_sesion(esc, u):
    if esc.estado(u)["estado"] != "desconectado":
        estacion.cerrar_sesion(esc.cur, u)


# ─────────────────────────── R18.4: buscar y asignar ───────────────────────────

def test_r18_4_buscar_por_telefono_escrito_como_sea_por_numero_o_identificador(cur, esc):
    e, *_ = _equipo(esc)
    c1 = esc.caso(e, telefono="099 123 456", identificador="H-17")
    c2 = esc.caso(e, telefono="+598 99123456")   # el mismo número en otro hogar
    esc.caso(e, telefono="098 000 111")
    for q in ("099123456", "+598 99 123 456", "0059899123456"):
        assert [c["caso_id"] for c in agendas.buscar(cur, e["id"], q)] == [c1["id"], c2["id"]], q
    assert [c["caso_id"] for c in agendas.buscar(cur, e["id"], "H-17")] == [c1["id"]]
    assert [c["caso_id"] for c in agendas.buscar(cur, e["id"], str(c2["id"]))] == [c2["id"]]
    (f,) = agendas.buscar(cur, e["id"], "H-17")
    assert f["asignable"] and f["aviso"] == "" and f["telefonos"][0]["numero"] == "099 123 456"
    with pytest.raises(ErrorHttp):
        agendas.buscar(cur, e["id"], "  ")


def test_r18_4_no_busca_en_otro_estudio(cur, esc):
    e, *_ = _equipo(esc)
    otro = esc.estudio()
    esc.caso(otro, telefono="099 765 432")
    assert agendas.buscar(cur, e["id"], "099765432") == []


@pytest.mark.parametrize("borde", ["cerrado", "lista_negra", "no_discable", "abierto_por_otro"])
def test_r18_4_los_bordes_se_dicen_y_la_base_no_deja(cur, esc, borde):
    e, a, b, sup = _equipo(esc)
    caso = esc.caso(e, telefono="099 555 001")
    if borde == "cerrado":
        _en_sesion(esc, b, e)
        db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=b.participante_id)
        _cerrar(esc, b, caso)
        aviso = "cerrado"
    elif borde == "lista_negra":
        # El mismo número pidió que no lo llamen más desde otro estudio: la lista es transversal.
        otro = esc.estudio()
        esc.sesion(b, otro)
        c_otro = esc.caso(otro, telefono="+598 99 555 001")
        db.evento(cur, "caso_asignado", caso_id=c_otro["id"], participante_id=b.participante_id)
        esc.intento(b, c_otro, 5)
        aviso = "no volver a llamar"
    elif borde == "no_discable":
        # Cargado cuando se discaba; después la administración lo prohibió (C17).
        telefonia.agregar_prohibido(cur, esc.usuario("Adm", ("administrador",)), {"numero": "099 555 001", "motivo": "prueba"})
        aviso = "no tiene un teléfono"
    else:
        _en_sesion(esc, b, e)
        db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=b.participante_id)
        aviso = "Lo tiene abierto"
    (f,) = [x for x in agendas.buscar(cur, e["id"], str(caso["id"]))]
    assert not f["asignable"] and aviso in f["aviso"]
    with pytest.raises(ErrorHttp) as err:
        with cur.connection.transaction():
            _asignar(esc, sup, e, [caso], a)
    assert err.value.estado == 409
    assert esc.caso_estado(caso["id"])["reservado_para"] is None


def test_r18_4_el_proximo_caso_que_pide_ana_es_ese(cur, esc):
    e, a, b, sup = _equipo(esc)
    for _ in range(3):
        esc.caso(e)
    elegido = esc.caso(e)
    r = _asignar(esc, sup, e, [elegido], a, "Pidió que la llame una mujer")
    assert r["asignados"] == 1 and r["hasta"] == _cierre(cur, e, _t(cur, 0))
    ce = esc.caso_estado(elegido["id"])
    assert (ce["reservado_para"], ce["reserva_origen"]) == (a.participante_id, "supervisor")
    (ev,) = _eventos(cur, "caso_reservado", elegido["id"])
    assert ev["autor"] == sup.uid and ev["datos"]["nota"] == "Pidió que la llame una mujer"
    assert _pedir(esc, b, e)["id"] != elegido["id"]
    ficha = _pedir(esc, a, e)
    assert ficha["id"] == elegido["id"] and _paso(cur, elegido["id"]) == 2
    assert ficha["nota_supervisor"]["nota"] == "Pidió que la llame una mujer"
    assert ficha["nota_supervisor"]["autor"] == sup.nombre


def test_r18_4_si_ana_tiene_otro_caso_abierto_le_llega_al_terminarlo(cur, esc):
    e, a, b, sup = _equipo(esc)
    casos = [esc.caso(e), esc.caso(e)]
    abierto = _pedir(esc, a, e)
    (elegido,) = [c for c in casos if c["id"] != abierto["id"]]
    _asignar(esc, sup, e, [elegido], a)
    assert _pedir(esc, a, e)["id"] == abierto["id"], "el que tiene abierto no se le saca"
    _cerrar(esc, a, {"id": abierto["id"], "telefono_id": abierto["telefonos"][0]["id"]})
    assert _pedir(esc, a, e)["id"] == elegido["id"]


def test_r18_4_tambien_a_quien_no_esta_conectada_le_llega_al_entrar(cur, esc):
    """P-C18b: se le puede asignar a quien no está conectado; queda marcado y le llega al entrar."""
    e, a, b, sup = _equipo(esc)
    elegido = esc.caso(e)
    assert esc.estado(a)["estado"] == "desconectado"
    _asignar(esc, sup, e, [elegido], a)
    (fila,) = agendas.listado(cur, e["id"])
    assert fila["para_uid"] == a.uid and not fila["conectado"] and fila["huerfana"]
    assert _pedir(esc, a, e)["id"] == elegido["id"]


def test_r18_4_quien_nunca_entro_al_puesto_tambien(cur, esc):
    e, _, _, sup = _equipo(esc)
    cur.execute("INSERT INTO invoke.usuario (uid, email, nombre, roles) VALUES ('uid-nuevo-c18b', 'n@equipos.test', 'Nueva', '{encuestador}')")
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, 'uid-nuevo-c18b')", (e["id"],))
    caso = esc.caso(e)
    agendas.asignar(cur, sup, e["id"], [caso["id"]], "uid-nuevo-c18b")
    pid = db.uno(cur, "SELECT id FROM invoke.participante WHERE usuario_uid = 'uid-nuevo-c18b'")["id"]
    assert esc.caso_estado(caso["id"])["reservado_para"] == pid


def test_r18_4_solo_a_un_encuestador_activo_del_estudio(cur, esc):
    e, a, b, sup = _equipo(esc)
    ajeno = esc.usuario("Ajeno")
    caso = esc.caso(e)
    with pytest.raises(ErrorHttp, match="asignado al estudio"):
        _asignar(esc, sup, e, [caso], ajeno)
    nombres = [x["nombre"] for x in agendas.encuestadores(cur, e["id"])]
    assert a.nombre in nombres and b.nombre in nombres and ajeno.nombre not in nombres
    cur.execute("SET ROLE postgres")
    cur.execute("ALTER TABLE invoke.usuario DISABLE TRIGGER usuario_activo")
    cur.execute("UPDATE invoke.usuario SET activo = false WHERE uid = %s", (b.uid,))
    cur.execute("ALTER TABLE invoke.usuario ENABLE TRIGGER usuario_activo")
    cur.execute("SET ROLE invoke_app")
    assert b.nombre not in [x["nombre"] for x in agendas.encuestadores(cur, e["id"])]
    with pytest.raises(ErrorHttp, match="asignado al estudio"):
        _asignar(esc, sup, e, [caso], b)


def test_r18_4_en_power_el_pacer_no_lo_disca_y_le_llega_en_preview(cur, esc):
    e, a, b, sup = _equipo(esc, modo_discado="power")
    elegido = esc.caso(e)
    otro = esc.caso(e)
    _asignar(esc, sup, e, [elegido], a)
    llamadas = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 5)", (e["id"],))
    assert [x["caso_id"] for x in llamadas] == [otro["id"]]
    assert _pedir(esc, a, e)["id"] == elegido["id"]


def test_r18_4_no_espera_el_reintento_pero_si_la_ventana_de_su_agenda(cur, esc):
    e, a, b, sup = _equipo(esc)
    # Un no contesta: el caso espera su reintento. Asignado por el supervisor, llega ya.
    reintento = esc.caso(e)
    _en_sesion(esc, b, e)
    db.evento(cur, "caso_asignado", caso_id=reintento["id"], participante_id=b.participante_id)
    esc.intento(b, reintento, NO_CONTESTA)
    assert esc.caso_estado(reintento["id"])["disponible_desde"] > _t(cur, 0)
    # Una agenda general para dentro de dos horas: «a las 18» no se llama antes, ni asignada.
    futura = _agendar(esc, b, e, 120, 150, preservar=False)
    r = _asignar(esc, sup, e, [futura], a)
    assert r["hasta"] == _cierre(cur, e, esc.caso_estado(futura["id"])["agenda_hasta"])
    _asignar(esc, sup, e, [reintento], a)
    assert _pedir(esc, a, e)["id"] == reintento["id"]
    _cerrar(esc, a, reintento)
    assert _pedir(esc, a, e) is None, "la agenda asignada todavía no empezó"
    assert esc.caso_estado(futura["id"])["reservado_para"] == a.participante_id


# ─────────────────────────── R18.5: reasignar, liberar, en bloque ───────────────────────────

def test_r18_5_reasignar_son_dos_hechos_con_autor(cur, esc):
    e, a, b, sup = _equipo(esc)
    caso = _agendar(esc, a, e, -5, 25)
    _sin_sesion(esc, a)
    _asignar(esc, sup, e, [caso], b, "Ana no vino hoy")
    (lib,) = _eventos(cur, "reserva_liberada", caso["id"])
    assert (lib["participante_id"], lib["datos"]["motivo"], lib["autor"]) == (a.participante_id, "supervisor", sup.uid)
    res = _eventos(cur, "caso_reservado", caso["id"])
    assert [(r["participante_id"], r["datos"]["origen"]) for r in res] == \
        [(a.participante_id, "agenda_propia"), (b.participante_id, "supervisor")]
    assert res[-1]["datos"]["nota"] == "Ana no vino hoy" and res[-1]["id"] > lib["id"]
    ce = esc.caso_estado(caso["id"])
    assert (ce["reservado_para"], ce["estado"]) == (b.participante_id, "agendado")
    assert _pedir(esc, b, e)["id"] == caso["id"] and _paso(cur, caso["id"]) == 1


def test_r18_5_asignar_al_mismo_no_libera(cur, esc):
    e, a, b, sup = _equipo(esc)
    caso = esc.caso(e)
    _asignar(esc, sup, e, [caso], a)
    _asignar(esc, sup, e, [caso], a, "otra nota")
    assert _eventos(cur, "reserva_liberada", caso["id"]) == []
    assert agendas.nota_del_caso(cur, caso["id"])["nota"] == "otra nota"


def test_r18_5_liberar_la_deja_como_agenda_general(cur, esc):
    e, a, b, sup = _equipo(esc)
    caso = _agendar(esc, a, e, -5, 25)
    suelto = esc.caso(e)
    assert agendas.liberar(cur, sup, e["id"], [caso["id"], suelto["id"]]) == {"liberados": 1}
    (lib,) = _eventos(cur, "reserva_liberada", caso["id"])
    assert lib["datos"]["motivo"] == "supervisor" and lib["autor"] == sup.uid
    ce = esc.caso_estado(caso["id"])
    assert ce["reservado_para"] is None and ce["estado"] == "agendado"
    assert _pedir(esc, b, e)["id"] == caso["id"] and _paso(cur, caso["id"]) == 6


def test_r18_5_en_bloque_es_todo_o_nada(cur, esc):
    e, a, b, sup = _equipo(esc)
    bien = esc.caso(e)
    cerrado = esc.caso(e)
    _en_sesion(esc, b, e)
    db.evento(cur, "caso_asignado", caso_id=cerrado["id"], participante_id=b.participante_id)
    _cerrar(esc, b, cerrado)
    with pytest.raises(ErrorHttp, match="cerrado"):
        with cur.connection.transaction():
            _asignar(esc, sup, e, [bien, cerrado], a)
    assert esc.caso_estado(bien["id"])["reservado_para"] is None
    otros = [esc.caso(e) for _ in range(3)]
    assert _asignar(esc, sup, e, otros, a)["asignados"] == 3
    assert {esc.caso_estado(c["id"])["reservado_para"] for c in otros} == {a.participante_id}


def test_r18_5_la_nota_es_corta(cur, esc):
    e, a, b, sup = _equipo(esc)
    caso = esc.caso(e)
    with pytest.raises(ErrorHttp, match="200"):
        _asignar(esc, sup, e, [caso], a, "x" * 201)
    with pytest.raises(psycopg.Error, match="200"):
        with cur.connection.transaction():
            db.evento(cur, "caso_reservado", caso_id=caso["id"], participante_id=a.participante_id, autor=sup.uid,
                      datos={"origen": "supervisor", "hasta": _t(cur, 60).isoformat(), "nota": "x" * 201})


def test_r18_5_el_listado(cur, esc):
    e, a, b, sup = _equipo(esc)
    esc.caso(e)                                            # en el pool: no está
    general = _agendar(esc, b, e, 60, 90, preservar=False)
    propia = _agendar(esc, a, e, -5, 25)
    asignado = esc.caso(e)
    _asignar(esc, sup, e, [asignado], b, "llamar al celular")
    filas = {f["caso_id"]: f for f in agendas.listado(cur, e["id"])}
    assert set(filas) == {general["id"], propia["id"], asignado["id"]}
    # C23: en el orden del asignador, hard (la del supervisor) antes que soft, y por hora de la ventana.
    assert [f["caso_id"] for f in agendas.listado(cur, e["id"])] == [asignado["id"], propia["id"], general["id"]]
    assert [filas[c]["clase"] for c in (asignado["id"], propia["id"], general["id"])] == ["hard", "soft", "soft"]
    assert (filas[general["id"]]["personal"], filas[general["id"]]["para"]) == (False, None)
    assert (filas[propia["id"]]["para_uid"], filas[propia["id"]]["origen"]) == (a.uid, "agenda_propia")
    assert (filas[asignado["id"]]["origen"], filas[asignado["id"]]["nota"]) == ("supervisor", "llamar al celular")
    assert not any(f["vencida"] for f in filas.values())
    assert filas[propia["id"]]["telefono"] == propia["numero"]


def test_r18_5_vencidas(cur, esc):
    e, a, b, sup = _equipo(esc)
    pasada = _agendar(esc, b, e, -90, -60, preservar=False)
    (f,) = agendas.listado(cur, e["id"])
    assert f["caso_id"] == pasada["id"] and f["vencida"], "una agenda general cuya ventana ya pasó"


# ─────────────────────────── R18.7: el encuestador ve las suyas ───────────────────────────

def test_r18_7_tus_agendas_de_hoy(cur, esc):
    e, a, b, sup = _equipo(esc)
    _agendar(esc, a, e, -5, 25)
    futura = _agendar(esc, a, e, 120, 150)
    _agendar(esc, b, e, 30, 60)                      # de Bruno
    _asignar(esc, sup, e, [esc.caso(e)], a)          # asignada, sin horario
    r = agendas.mis_agendas_hoy(cur, a)
    assert r["cantidad"] == 3
    assert r["proxima"] == esc.caso_estado(futura["id"])["agenda_desde"]
    assert agendas.mis_agendas_hoy(cur, b)["cantidad"] == 1
    _sin_sesion(esc, a)
    assert agendas.mis_agendas_hoy(cur, a) == {"cantidad": 0, "proxima": None}


def test_r18_7_una_agenda_de_otro_dia_no_es_de_hoy(cur, esc):
    e, a, b, sup = _equipo(esc)
    _agendar(esc, a, e, 26 * 60, 26.5 * 60)
    _en_sesion(esc, a, e)
    assert agendas.mis_agendas_hoy(cur, a)["cantidad"] == 0


def test_r18_7_la_nota_solo_si_la_dejo_el_supervisor(cur, esc):
    e, a, b, sup = _equipo(esc)
    propia = _agendar(esc, a, e, -5, 25)
    assert agendas.nota_del_caso(cur, propia["id"]) is None
    _sin_sesion(esc, a)
    _asignar(esc, sup, e, [propia], b, "en la mañana")
    assert agendas.nota_del_caso(cur, propia["id"])["nota"] == "en la mañana"
    agendas.liberar(cur, sup, e["id"], [propia["id"]])
    assert agendas.nota_del_caso(cur, propia["id"]) is None, "liberada, la nota ya no corre"


# ─────────────────────────── R18.8: huérfanas ───────────────────────────

def test_r18_8_huerfana_si_quien_la_tiene_no_esta_y_la_ventana_esta_cerca(cur, esc):
    e, a, b, sup = _equipo(esc)
    cerca = _agendar(esc, a, e, 10, 40)
    lejos = _agendar(esc, a, e, 120, 150)
    _sin_sesion(esc, a)
    filas = {f["caso_id"]: f for f in agendas.listado(cur, e["id"])}
    assert filas[cerca["id"]]["huerfana"] and not filas[lejos["id"]]["huerfana"]
    _en_sesion(esc, a, e)
    filas = {f["caso_id"]: f for f in agendas.listado(cur, e["id"])}
    assert not filas[cerca["id"]]["huerfana"] and filas[cerca["id"]]["conectado"]
    # Conectada a otro estudio también es huérfana para este.
    esc.sesion(a, esc.estudio())
    assert {f["caso_id"]: f for f in agendas.listado(cur, e["id"])}[cerca["id"]]["huerfana"]


# ─────────────────────────── rutas ───────────────────────────

def test_rutas_por_rol(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e, a, b, sup = _equipo(esc)
    caso = esc.caso(e, telefono="099 444 222")
    base = f"/api/supervision/estudios/{e['id']}"
    for metodo, ruta, cuerpo in (("GET", f"{base}/casos?q=1", None), ("GET", f"{base}/encuestadores", None),
                                 ("GET", f"{base}/agendas", None), ("POST", f"{base}/asignar", {"casos": [caso["id"]], "uid": a.uid}),
                                 ("POST", f"{base}/liberar", {"casos": [caso["id"]]})):
        assert _http(a.uid, metodo, ruta, cuerpo)[0] == 403, ruta
    st, r = _http(sup.uid, "GET", f"{base}/casos?q=099444222")
    assert st == 200 and [c["caso_id"] for c in r] == [caso["id"]]
    st, r = _http(sup.uid, "POST", f"{base}/asignar", {"casos": [caso["id"]], "uid": a.uid, "nota": "hola"})
    assert st == 200 and r["asignados"] == 1
    st, r = _http(sup.uid, "GET", f"{base}/agendas")
    assert st == 200 and r[0]["nota"] == "hola"
    _en_sesion(esc, a, e)
    st, r = _http(a.uid, "GET", "/api/estacion/agendas-hoy")
    assert st == 200 and r["cantidad"] == 1
    st, r = _http(sup.uid, "POST", f"{base}/liberar", {"casos": [caso["id"]]})
    assert st == 200 and r == {"liberados": 1}


def test_es_de_hoy(cur, esc):
    """El cierre del día de operación del estudio, como en C18a: la asignación dura hasta hoy."""
    e, a, b, sup = _equipo(esc)
    r = _asignar(esc, sup, e, [esc.caso(e)], a)
    assert r["hasta"] - _t(cur, 0) < dt.timedelta(hours=24)
