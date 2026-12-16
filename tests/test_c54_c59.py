"""C54 a C59
(specs/INVOKE 2 — C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md).

Cada sección prueba lo que dice su requisito: mis números salen de la misma función que el tablero
(C54), el detalle de todo el sistema es el de cada estudio más las administrativas y solo lo pide
administración (C55), quitar encuestadores avisa con las cuentas de la base y los saca del estudio
(C56), la salud del sistema y lo que ve Observabilidad (C57), y el link de prueba del cuestionario
guarda aparte de los hechos del estudio (C59). La tabla de la guía de C58 es lógica de los motores
gemelos y se prueba en tests/compartidos.
"""
import json
import uuid

import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion, estudios

pytestmark = pytest.mark.usefixtures("dsn_base")


# ─────────────────────────── ayudas ───────────────────────────

def _admin(esc):
    return esc.usuario("Admin", roles=("administrador",))


def _asignar(cur, u, e) -> None:
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (e["id"], u.uid))


def _reserva(esc, u, e, en_horas: float = 2.0) -> dict:
    """Un caso que el encuestador agendó para sí (la reserva)."""
    caso = esc.caso(e)
    desde = db.uno(esc.cur, "SELECT clock_timestamp() + make_interval(secs => %s) AS t", (en_horas * 3600,))["t"]
    esc.sesion(u, e)
    db.evento(esc.cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    esc.intento(u, caso, 4, 5, agenda={"desde": desde.isoformat(), "preservar_encuestador": True})
    assert esc.caso_estado(caso["id"])["reservado_para"] == u.participante_id
    return caso


def _cierre(cur, u) -> dict | None:
    return db.uno(cur, """SELECT * FROM invoke.evento WHERE participante_id = %s AND tipo = 'sesion_finalizada'
                          ORDER BY id DESC LIMIT 1""", (u.participante_id,))


def _pedir(uid, metodo, ruta, cuerpo=None, query=None):
    r = api.despachar(Peticion(metodo, ruta, query or {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, (json.loads(r.cuerpo or b"null") if r.tipo.startswith("application/json") else r.cuerpo)


# ═══════════════════════════ C56 ═══════════════════════════

def test_r56_3_las_consecuencias_anuncian_lo_que_despues_pasa(cur, esc):
    e = esc.estudio()
    a, b, c, admin = esc.usuario("Ana"), esc.usuario("Bruno"), esc.usuario("Carla"), _admin(esc)
    for u in (a, b, c):
        _asignar(cur, u, e)
    r1, r2 = _reserva(esc, a, e), _reserva(esc, a, e)
    _reserva(esc, b, e)
    esc.sesion(a, e)
    estacion.cerrar_sesion(cur, b)
    esc.sesion(c, e)
    con = estudios.consecuencias_quitar(cur, e["id"], [a.uid, b.uid, "uid-que-no-esta"])
    assert con["reservas"] == 3 and con["en_sesion"] == 1
    por_uid = {q["uid"]: q for q in con["quitados"]}
    assert set(por_uid) == {a.uid, b.uid}, "el que no está asignado no cuenta"
    assert por_uid[a.uid]["en_sesion"] and por_uid[a.uid]["reservas"] == 2
    assert not por_uid[b.uid]["en_sesion"] and por_uid[b.uid]["reservas"] == 1

    antes = db.uno(cur, "SELECT max(id) AS m FROM invoke.evento")["m"]
    salida = estudios.asignar_encuestadores(cur, e["id"], [c.uid], admin.uid)
    liberadas = db.todos(cur, "SELECT caso_id FROM invoke.evento WHERE tipo = 'reserva_liberada' AND id > %s", (antes,))
    assert len(liberadas) == con["reservas"]
    assert {r1["id"], r2["id"]} <= {x["caso_id"] for x in liberadas}
    assert salida["cerradas"] == [a.participante_id], "los que estaban en sesión son los que salen"
    assert esc.estado(c)["estado"] != "desconectado", "al que se queda no se lo toca"


def test_r56_4_quitar_saca_del_estudio_y_el_asignador_lo_rechaza(cur, esc):
    e = esc.estudio()
    a, b, admin = esc.usuario("Ana"), esc.usuario("Bruno"), _admin(esc)
    esc.caso(e)
    esc.sesion(a, e)
    esc.sesion(b, e)
    caso = estacion.siguiente_caso(cur, a)
    assert caso is not None
    estudios.asignar_encuestadores(cur, e["id"], [b.uid], admin.uid)
    assert esc.estado(a)["estado"] == "desconectado"
    cierre = _cierre(cur, a)
    assert cierre["datos"]["motivo"] == "quitado_del_estudio" and cierre["autor"] == admin.uid
    # El caso que tenía en pantalla sin llamar vuelve a la cola sin contar intento.
    ce = esc.caso_estado(caso["caso_id"] if "caso_id" in caso else caso["id"])
    assert ce["asignado_a"] is None and ce["intentos"] == 0
    # Aunque se salte el puesto, la base no le da casos.
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=a.participante_id,
              datos={"sesion_id": str(uuid.uuid4())})
    with pytest.raises(Exception, match="no está asignado"):
        db.uno(cur, "SELECT invoke.asignar_caso(%s, %s)", (a.participante_id, e["id"]))


def test_r56_4_con_una_llamada_se_cierra_al_clasificar(cur, esc):
    e = esc.estudio()
    a, admin = esc.usuario("Ana"), _admin(esc)
    caso = esc.caso(e)
    esc.sesion(a, e)
    estacion.siguiente_caso(cur, a)
    r = estacion.llamar(cur, a, {"caso_id": caso["id"], "telefono_id": caso["telefono_id"]})
    db.evento(cur, "llamada_conectada", caso_id=caso["id"], llamada_id=r["llamada_id"], participante_id=a.participante_id)
    salida = estudios.asignar_encuestadores(cur, e["id"], [], admin.uid)
    assert salida == {"cerradas": [], "en_llamada": [a.participante_id]}
    assert esc.estado(a)["estado"] != "desconectado", "la llamada en curso no se corta"
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=r["llamada_id"],
              participante_id=a.participante_id, datos={"causa": 16})
    estacion.finalizar(cur, a, {"caso_id": caso["id"], "llamada_id": r["llamada_id"],
                                "disposicion_telefono": 4, "disposicion_encuesta": 4})
    cierre = estacion.cerrar_si_no_activo(cur, a)
    assert cierre and cierre["motivo"] == "quitado_del_estudio"
    assert esc.estado(a)["estado"] == "desconectado"


def test_r56_4_escucha_y_supervision_no_se_tocan(cur, esc):
    e = esc.estudio()
    sup, admin = esc.usuario("Sup", roles=("supervisor",)), _admin(esc)
    esc.caso(e)
    esc.sesion(sup, e)
    cur.execute("DELETE FROM invoke.estudio_usuario WHERE usuario_uid = %s", (sup.uid,))
    estudios.asignar_encuestadores(cur, e["id"], [], admin.uid)
    assert esc.estado(sup)["estado"] != "desconectado"
    assert db.uno(cur, "SELECT invoke.participante_habilitado(%s, %s) AS h", (sup.participante_id, e["id"]))["h"]
    assert estacion.siguiente_caso(cur, sup) is not None, "el supervisor no necesita estar asignado"
    con = estudios.consecuencias_quitar(cur, e["id"], [sup.uid])
    assert con == {"quitados": [], "en_sesion": 0, "reservas": 0}


def test_r56_3_la_ruta_es_de_administracion(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    a, sup, admin = esc.usuario("Ana"), esc.usuario("Sup", roles=("supervisor",)), _admin(esc)
    _asignar(cur, a, e)
    ruta = f"/api/estudios/{e['id']}/encuestadores/consecuencias"
    assert _pedir(sup.uid, "POST", ruta, {"uids": [a.uid]})[0] == 403
    estado, cuerpo = _pedir(admin.uid, "POST", ruta, {"uids": [a.uid]})
    assert estado == 200 and cuerpo["quitados"][0]["nombre"] == a.nombre
    estado, cuerpo = _pedir(admin.uid, "POST", "/api/estudios/999999999/encuestadores/consecuencias", {"uids": []})
    assert estado == 404


# ═══════════════════════════ C54 ═══════════════════════════

from invoke.servicios import mis_numeros, reportes  # noqa: E402


def _hoy(cur, e) -> str:
    return db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date AS d", (e["zona_horaria"],))["d"].isoformat()


def _completa(esc, u, e) -> dict:
    caso = esc.caso(e)
    esc.sesion(u, e) if esc.estado(u).get("estudio_id") != e["id"] else None
    db.evento(esc.cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    estacion.guardar_respuestas(esc.cur, u, caso["id"], {"SEXO": "2", "NOTA": 8}, None)
    esc.intento(u, caso, 4, 3)
    return caso


def test_r54_3_cada_estudio_es_identico_a_productividad(cur, esc):
    e1, e2 = esc.estudio(), esc.estudio()
    a, b = esc.usuario("Ana"), esc.usuario("Bruno")
    for _ in range(2):
        _completa(esc, a, e1)
    _completa(esc, a, e2)
    _completa(esc, b, e1)
    hoy = _hoy(cur, e1)
    d = mis_numeros.calcular(cur, a.participante_id, hoy, hoy)
    assert {f["estudio_id"] for f in d["estudios"]} == {e1["id"], e2["id"]}
    for f in d["estudios"]:
        b0 = db.uno(cur, "SELECT t0, t1 FROM invoke.mis_estudios(%s, %s, %s, %s)", (a.participante_id, hoy, hoy, f["estudio_id"]))
        prod = [x for x in reportes.productividad(cur, f["estudio_id"], b0["t0"].isoformat(), b0["t1"].isoformat())
                if x["participante_id"] == a.participante_id]
        assert len(prod) == 1
        for k in ("completas", "horas_sesion", "horas_en_llamada", "completas_por_hora"):
            assert f[k] == prod[0][k], k
    assert d["total"]["completas"] == 3
    # El total calcula la tasa sobre las sumas, no promedia.
    hs = sum(float(f["horas_sesion"]) for f in d["estudios"])
    assert d["total"]["completas_por_hora"] == (None if hs <= 0 else round(3 / hs, 2))


def test_r54_3_sin_horas_la_tasa_es_nula(cur, esc):
    t = mis_numeros._con_tasa({"completas": 0, "horas_sesion": 0, "horas_en_llamada": 0})
    assert t["completas_por_hora"] is None


def test_r54_2_cada_estudio_cuenta_sus_dias_en_su_zona(cur, esc):
    # Kiritimati está en UTC+14 y Pago Pago en UTC−11: el mismo instante cae en días distintos.
    este, oeste = esc.estudio(zona_horaria="Pacific/Kiritimati"), esc.estudio(zona_horaria="Pacific/Pago_Pago")
    a = esc.usuario("Ana")
    _completa(esc, a, este)
    _completa(esc, a, oeste)
    dia_este, dia_oeste = _hoy(cur, este), _hoy(cur, oeste)
    assert dia_este != dia_oeste
    d = mis_numeros.calcular(cur, a.participante_id, dia_este, dia_este)
    assert [f["estudio_id"] for f in d["estudios"]] == [este["id"]]
    d = mis_numeros.calcular(cur, a.participante_id, dia_oeste, dia_oeste)
    assert [f["estudio_id"] for f in d["estudios"]] == [oeste["id"]]


def test_r54_2_el_rango_tiene_tope(cur, esc):
    with pytest.raises(ErrorHttp, match="92"):
        mis_numeros.rango("2027-01-01", "2027-04-30")
    with pytest.raises(ErrorHttp, match="anterior"):
        mis_numeros.rango("2027-01-02", "2027-01-01")


def test_r54_4_llamadas_por_mi_disposicion_y_administrativas_aparte(cur, esc):
    e = esc.estudio(modo_discado="manual")
    a = esc.usuario("Ana")
    _completa(esc, a, e)
    caso = esc.caso(e)
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=a.participante_id)
    esc.intento(a, caso, 6)  # no contesta
    r = estacion.llamar(cur, a, {"administrativa": True, "numero": "099123456"})
    db.evento(cur, "llamada_finalizada", llamada_id=r["llamada_id"], participante_id=a.participante_id, datos={"causa": 16})
    hoy = _hoy(cur, e)
    d = mis_numeros.calcular(cur, a.participante_id, hoy, hoy)
    tel = {f["codigo"]: f for f in d["telefono"]}
    assert set(tel) == {4, 6} and tel[4]["encuestador"] == 1 and tel[6]["total"] == 1
    assert not ({1, 2} & set(tel)), "1 y 2 son estados, no disposiciones"
    assert [(f["codigo"], f["total"]) for f in d["encuesta"]] == [(3, 1)]
    assert d["administrativas"] == 1


def test_r54_4_etiqueta_de_la_version_mas_nueva():
    ll = [{"tipo": "encuesta", "disp_tel": 6, "disp_tel_etiqueta": "Vieja", "disp_tel_automatica": False,
           "version_diccionario": 1, "disp_enc": None, "disp_enc_etiqueta": None},
          {"tipo": "encuesta", "disp_tel": 6, "disp_tel_etiqueta": "Nueva", "disp_tel_automatica": True,
           "version_diccionario": 2, "disp_enc": None, "disp_enc_etiqueta": None},
          {"tipo": "encuesta", "disp_tel": 2, "disp_tel_etiqueta": "En curso", "disp_tel_automatica": False,
           "version_diccionario": 2, "disp_enc": None, "disp_enc_etiqueta": None}]
    g = mis_numeros.agrupar(ll)
    assert g["telefono"] == [{"codigo": 6, "etiqueta": "Nueva", "encuestador": 1, "sistema": 1, "total": 2}]


def test_r54_5_solo_lo_propio_aunque_se_mande_otro_uid(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    a, b = esc.usuario("Ana"), esc.usuario("Bruno")
    _completa(esc, a, e)
    _completa(esc, b, e)
    _completa(esc, b, e)
    hoy = _hoy(cur, e)
    estado, d = _pedir(a.uid, "GET", "/api/estacion/mis-numeros",
                       query={"desde": hoy, "hasta": hoy, "uid": b.uid, "participante": str(b.participante_id)})
    assert estado == 200
    assert d["total"]["completas"] == 1 and [f["completas"] for f in d["estudios"]] == [1]
    estado, x = _pedir(a.uid, "GET", "/api/estacion/mis-numeros", query={"desde": hoy, "hasta": hoy, "formato": "xlsx"})
    assert estado == 200 and x[:2] == b"PK"
    admin = _admin(esc)
    assert _pedir(admin.uid, "GET", "/api/estacion/mis-numeros", query={"desde": hoy, "hasta": hoy})[0] == 403
