"""C60 a C62 (specs/INVOKE 2 — C60 a C62 reclasificar, duplicados y el atajo de la sala.md).

C60: corregir la disposición de encuesta de un intento es un hecho nuevo; la proyección, las cuotas y
la ficha técnica lo leen sin que nadie recalcule nada, y un intento que no es el último del caso no
pisa al que lo es. C61: un estudio puede prohibir teléfonos repetidos, y la base lo hace cumplir en la
carga y en el número agregado a mano. C62: el supervisor ve lo mismo que el encuestador ve de sí
mismo, desde la tarjeta de la sala.
"""
import json

import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion, mis_numeros, reportes

pytestmark = pytest.mark.usefixtures("dsn_base")


# ─────────────────────────── ayudas ───────────────────────────

def _pedir(uid, metodo, ruta, cuerpo=None, query=None):
    r = api.despachar(Peticion(metodo, ruta, query or {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, (json.loads(r.cuerpo or b"null") if r.tipo.startswith("application/json") else r.cuerpo)


def _hoy(cur, e) -> str:
    return db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date AS d", (e["zona_horaria"],))["d"].isoformat()


def _intento(esc, u, e, disp_tel=4, disp_enc=3, caso=None, motivo=None) -> tuple[dict, str]:
    """Un intento del encuestador `u` sobre un caso nuevo (o `caso`): devuelve el caso y la llamada."""
    caso = caso or esc.caso(e)
    if esc.estado(u).get("estudio_id") != e["id"]:
        esc.sesion(u, e)
    db.evento(esc.cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    if disp_enc == 3:
        estacion.guardar_respuestas(esc.cur, u, caso["id"], {"SEXO": "2", "NOTA": 8}, None)
    if disp_enc in (7, 8, 20, 50) and not motivo:
        motivo = "cortó"
    llamada = esc.intento(u, caso, disp_tel, disp_enc, motivo=motivo)
    return caso, llamada


# ═══════════════════════════ C62 ═══════════════════════════

def test_r62_1_lo_mismo_que_el_encuestador_ve_de_si(cur, esc):
    e = esc.estudio()
    a, b = esc.usuario("Ana"), esc.usuario("Bruno")
    _intento(esc, a, e)
    _intento(esc, a, e)
    _intento(esc, a, e, disp_enc=4)
    _intento(esc, b, e)
    hoy = _hoy(cur, e)
    propio = mis_numeros.calcular(cur, a.participante_id, hoy, hoy, e["id"])
    d = mis_numeros.de_puesto(cur, e["id"], a.participante_id)
    for k in ("estudios", "total", "telefono", "encuesta", "administrativas", "desde", "hasta"):
        assert d[k] == propio[k], k
    assert d["desde"] == d["hasta"] == hoy, "el turno de hoy, en la zona del estudio"
    assert d["total"]["completas"] == 2
    assert {f["codigo"]: f["total"] for f in d["encuesta"]} == {3: 2, 4: 1}
    assert d["encuestador"]["participante_id"] == a.participante_id


def test_r62_1_acotado_al_estudio_que_se_mira(cur, esc):
    e1, e2 = esc.estudio(), esc.estudio()
    a = esc.usuario("Ana")
    _intento(esc, a, e1)
    _intento(esc, a, e2)
    _intento(esc, a, e2)
    d = mis_numeros.de_puesto(cur, e2["id"], a.participante_id)
    assert [f["estudio_id"] for f in d["estudios"]] == [e2["id"]] and d["total"]["completas"] == 2


def test_r62_4_el_promedio_de_la_sala_en_el_turno(cur, esc):
    e = esc.estudio()
    a, b = esc.usuario("Ana"), esc.usuario("Bruno")
    for _ in range(3):
        _intento(esc, a, e)
    _intento(esc, b, e)
    d = mis_numeros.de_puesto(cur, e["id"], a.participante_id)
    hoy = _hoy(cur, e)
    t0 = db.uno(cur, "SELECT (%s::date::timestamp AT TIME ZONE %s) AS t", (hoy, e["zona_horaria"]))["t"]
    prod = reportes.productividad(cur, e["id"], t0.isoformat(), None)
    assert d["sala"]["encuestadores"] == len(prod) == 2
    assert d["sala"]["completas"] == 2.0
    horas = sum(float(f["horas_sesion"]) for f in prod)
    assert d["sala"]["completas_por_hora"] == (None if horas <= 0 else round(4 / horas, 2)), "sobre las sumas"
    assert mis_numeros.promedio_sala([]) == {"encuestadores": 0, "completas": None, "horas_sesion": None,
                                             "completas_por_hora": None}


def test_r62_3_solo_supervision_y_administracion(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    a, b = esc.usuario("Ana"), esc.usuario("Bruno")
    sup, admin = esc.usuario("Sup", roles=("supervisor",)), esc.usuario("Admin", roles=("administrador",))
    inv = esc.usuario("Inv", roles=("investigador",))
    _intento(esc, a, e)
    ruta = f"/api/supervision/estudios/{e['id']}/puestos/{a.participante_id}/numeros"
    assert _pedir(b.uid, "GET", ruta)[0] == 403, "un encuestador no ve los números de otro"
    assert _pedir(inv.uid, "GET", ruta)[0] == 403
    for u in (sup, admin):
        estado, d = _pedir(u.uid, "GET", ruta)
        assert estado == 200 and d["total"]["completas"] == 1
    assert _pedir(sup.uid, "GET", f"/api/supervision/estudios/{e['id']}/puestos/999999999/numeros")[0] == 404
    with pytest.raises(ErrorHttp):
        mis_numeros.de_puesto(cur, 999999999, a.participante_id)
