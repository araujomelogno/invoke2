"""C11: clasificar sin llamada pierde el intento
(specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md).

Una disposición de teléfono es el resultado de una llamada. Sin llamada la API responde 400 y no
escribe nada; el caso cuyo teléfono no se puede discar sale con «Devolver a la cola» y el motivo
«teléfono no discable», que lo empuja unas horas y lo lista para la coordinación (migración 0017).
"""
import datetime as dt
import json

import psycopg
import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion, supervision

pytestmark = pytest.mark.usefixtures("dsn_base")

# Tres franjas que cubren el día, para que la regla de «No contesta» (120 min, rotar) tenga a dónde ir.
FRANJAS = (("manana", "00:00", "11:59:59"), ("tarde", "12:00", "17:59:59"), ("noche", "18:00", "23:59:59"))


def _eventos(cur) -> int:
    return db.uno(cur, "SELECT count(*) AS n FROM invoke.evento")["n"]


def _con_caso(esc, n_casos=2):
    e = esc.estudio(franjas=FRANJAS)
    casos = [esc.caso(e, telefono=f"0991234{i:02d}") for i in range(n_casos)]
    a = esc.usuario()
    esc.sesion(a, e)
    return e, casos, a


def test_finalizar_sin_llamada_responde_400_y_no_escribe_nada(cur, esc):
    _e, _casos, a = _con_caso(esc)
    caso = estacion.siguiente_caso(cur, a)
    antes = _eventos(cur)
    for sin in ({}, {"llamada_id": None}, {"llamada_id": ""}):
        with pytest.raises(ErrorHttp) as err:
            estacion.finalizar(cur, a, {"caso_id": caso["id"], "disposicion_telefono": 6, **sin})
        assert err.value.estado == 400
        assert "sin llamada" in err.value.mensaje and "devolvé el caso a la cola" in err.value.mensaje
    assert _eventos(cur) == antes, "un intento sin llamada no deja ningún hecho"
    ce = esc.caso_estado(caso["id"])
    assert ce["asignado_a"] == a.participante_id and ce["intentos"] == 0, "y tampoco libera el caso"


def test_originar_clasificar_6_y_pedir_entrega_otro_caso(cur, esc):
    """El que habría atajado el defecto: el intento queda y el caso sale del pool."""
    _e, _casos, a = _con_caso(esc)
    caso = estacion.siguiente_caso(cur, a)
    ll = estacion.llamar(cur, a, {"caso_id": caso["id"], "telefono_id": caso["telefonos"][0]["id"]})
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=ll["llamada_id"],
              participante_id=a.participante_id, datos={"causa": 16})
    estacion.finalizar(cur, a, {"caso_id": caso["id"], "llamada_id": ll["llamada_id"], "disposicion_telefono": 6})
    ce = esc.caso_estado(caso["id"])
    ahora = db.uno(cur, "SELECT clock_timestamp() AS t")["t"]
    assert ce["intentos"] == 1 and ce["ultima_disp_tel"] == 6 and ce["asignado_a"] is None
    assert ce["disponible_desde"] > ahora
    siguiente = estacion.siguiente_caso(cur, a)
    assert siguiente is not None and siguiente["id"] != caso["id"]


def test_la_llamada_terminada_se_sigue_clasificando(cur, esc):
    """Llamar, hablar, colgar, clasificar: el flujo normal no cambia."""
    _e, _casos, a = _con_caso(esc)
    caso = estacion.siguiente_caso(cur, a)
    ll = esc.intento(a, caso, 4, disp_enc=4)
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE llamada_id = %s AND tipo IN "
                       "('disposicion_telefono', 'disposicion_encuesta')", (ll,))["n"] == 2
    assert esc.caso_estado(caso["id"])["estado"] == "cerrado"


def test_api_finalizar_sin_llamada(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    _e, _casos, a = _con_caso(esc)
    caso = estacion.siguiente_caso(esc.cur, a)
    antes = _eventos(esc.cur)
    r = api.despachar(Peticion("POST", "/api/estacion/finalizar", {},
                               json.dumps({"caso_id": caso["id"], "llamada_id": None, "disposicion_telefono": 6}).encode(),
                               {"X-Dev-Uid": a.uid}))
    assert r.estado == 400 and "devolvé el caso a la cola" in json.loads(r.cuerpo)["error"]
    assert _eventos(esc.cur) == antes


def test_telefono_no_discable_empuja_el_caso_y_lo_lista(cur, esc):
    e, _casos, a = _con_caso(esc)
    sup = esc.usuario("Sup", roles=("supervisor",))
    caso = estacion.siguiente_caso(cur, a)
    estacion.saltar_caso(cur, a, caso["id"], estacion.NO_DISCABLE, "  le falta un dígito ")
    lib = db.uno(cur, "SELECT * FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado' ORDER BY id DESC LIMIT 1",
                 (caso["id"],))
    # C26: desde la 0027 la devolución del encuestador lleva `salteo` (la sala los cuenta).
    assert lib["datos"] == {"motivo": "telefono_no_discable", "detalle": "le falta un dígito", "salteo": True}
    ce = esc.caso_estado(caso["id"])
    assert ce["asignado_a"] is None and ce["estado"] == "pendiente"
    assert ce["intentos"] == 0 and ce["ultima_disp_tel"] is None, "no es un intento"
    assert ce["disponible_desde"] == lib["ocurrido_en"] + dt.timedelta(hours=4)
    # La proyección se reconstruye igual desde el log.
    cur.execute("RESET ROLE")
    cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso["id"],))
    cur.execute("SET ROLE invoke_app")
    assert esc.caso_estado(caso["id"])["disponible_desde"] == ce["disponible_desde"]

    # No vuelve en el mismo turno: el pedido siguiente entrega otro.
    otro = estacion.siguiente_caso(cur, a)
    assert otro is not None and otro["id"] != caso["id"]

    lista = supervision.no_discables(cur, e["id"])
    assert [f["caso_id"] for f in lista] == [caso["id"]]
    assert lista[0]["detalle"] == "le falta un dígito" and lista[0]["reportes"] == 1
    assert lista[0]["telefonos"][0]["discable"] is True

    # La coordinación corrige el número: sale de la lista.
    with pytest.raises(ErrorHttp) as err:
        supervision.corregir_telefono(cur, sup, caso["id"], "099 12 34")
    assert err.value.estado == 400
    supervision.corregir_telefono(cur, sup, caso["id"], "099 765 432")
    assert supervision.no_discables(cur, e["id"]) == []


def test_un_salteo_comun_no_empuja_ni_lista(cur, esc):
    e, _casos, a = _con_caso(esc)
    caso = estacion.siguiente_caso(cur, a)
    antes = esc.caso_estado(caso["id"])["disponible_desde"]
    estacion.saltar_caso(cur, a, caso["id"], "no es momento")
    assert esc.caso_estado(caso["id"])["disponible_desde"] == antes
    assert supervision.no_discables(cur, e["id"]) == []


def test_cerrar_desde_la_lista_lo_saca(cur, esc):
    e, _casos, a = _con_caso(esc)
    sup = esc.usuario("Sup", roles=("supervisor",))
    caso = estacion.siguiente_caso(cur, a)
    estacion.saltar_caso(cur, a, caso["id"], estacion.NO_DISCABLE)
    # C80, R80.10: con la 20 «Filtrada» (antes, con el extendido 14, que la versión 2 ya no tiene).
    supervision.cerrar_no_discable(cur, sup, caso["id"], "sin teléfono, va a presencial")
    assert supervision.no_discables(cur, e["id"]) == []
    assert esc.caso_estado(caso["id"])["estado"] == "cerrado"


def test_la_base_valida_el_salteo_por_no_discable(cur, esc):
    _e, casos, a = _con_caso(esc)
    b = esc.usuario()
    caso = estacion.siguiente_caso(cur, a)
    libre = next(c for c in casos if c["id"] != caso["id"])
    cur.execute("SAVEPOINT a")
    for kw in ({"caso_id": caso["id"], "participante_id": b.participante_id},            # caso ajeno
               {"caso_id": libre["id"], "participante_id": a.participante_id},          # caso no asignado
               {"caso_id": caso["id"], "participante_id": a.participante_id,
                "llamada_id": "00000000-0000-0000-0000-000000000001"}):                 # con llamada
        with pytest.raises(psycopg.errors.RaiseException):
            db.evento(cur, "caso_liberado", datos={"motivo": "telefono_no_discable"}, **kw)
        cur.execute("ROLLBACK TO SAVEPOINT a")


def test_rutas_de_la_lista_por_rol(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e, _casos, a = _con_caso(esc)
    sup = esc.usuario("Sup", roles=("supervisor",))

    def pedir(uid, metodo, ruta, cuerpo=None):
        r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                                   {"X-Dev-Uid": uid}))
        return r.estado, json.loads(r.cuerpo)

    caso = estacion.siguiente_caso(esc.cur, a)
    st, _ = pedir(a.uid, "POST", f"/api/estacion/casos/{caso['id']}/saltar", {"motivo": "telefono_no_discable", "detalle": "x"})
    assert st == 200
    assert pedir(a.uid, "GET", f"/api/supervision/estudios/{e['id']}/no-discables")[0] == 403
    st, filas = pedir(sup.uid, "GET", f"/api/supervision/estudios/{e['id']}/no-discables")
    assert st == 200 and [f["caso_id"] for f in filas] == [caso["id"]]
    assert pedir(a.uid, "POST", f"/api/supervision/casos/{caso['id']}/telefono", {"numero": "099765432"})[0] == 403
    assert pedir(sup.uid, "POST", f"/api/supervision/casos/{caso['id']}/telefono", {"numero": "099765432"})[0] == 200
