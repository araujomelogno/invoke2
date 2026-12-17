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


# ═══════════════════════════ C61 ═══════════════════════════

from invoke.servicios import estudios, muestra  # noqa: E402


def _csv(*filas: str) -> str:
    return "identificador;telefono;telefono2\n" + "\n".join(filas) + "\n"


def _impedir(cur, e, valor=True):
    cur.execute("UPDATE invoke.estudio SET impedir_telefonos_repetidos = %s WHERE id = %s", (valor, e["id"]))


def test_r61_1_apagado_por_defecto_y_nada_cambia(cur, esc):
    e = esc.estudio()
    assert db.uno(cur, "SELECT impedir_telefonos_repetidos FROM invoke.estudio WHERE id = %s", (e["id"],))[
        "impedir_telefonos_repetidos"] is False
    esc.caso(e, telefono="099123456")
    r = muestra.cargar_guia(cur, e["id"], "g", _csv("A;099 123 456;", "B;+598 99 123 456;"), "sistema")
    assert r["casos"] == 2 and r["total_rechazadas"] == 0, "con el parámetro apagado los repetidos se cargan, como hoy"


def test_r61_2_la_carga_rechaza_la_fila_y_dice_con_que_caso_choca(cur, esc):
    e = esc.estudio()
    viejo = esc.caso(e, telefono="099123456", identificador="VIEJO-1")
    _impedir(cur, e)
    r = muestra.cargar_guia(cur, e["id"], "enero", _csv(
        "A;+598 99 123 456;",          # choca con un caso que ya estaba (normalizado)
        "B;098765432;",
        "C;098 765 432;",              # choca con la línea 3 del mismo archivo
        "D;097000111;099123456",       # varios teléfonos: alguno choca, se rechaza la fila
        "E;097000222;"), "sistema")
    assert r["casos"] == 2 and r["rechazadas_por_repetido"] == 3, "una fila rechazada no voltea el archivo"
    motivos = {x["linea"]: x["motivo"] for x in r["rechazadas"]}
    assert set(motivos) == {2, 4, 5}
    assert f"caso {viejo['id']}" in motivos[2] and "VIEJO-1" in motivos[2] and "99123456" in motivos[2]
    assert "línea 3 de la guía «enero»" in motivos[4], motivos[4]
    assert "99123456" in motivos[5], "dice cuál de los teléfonos choca"
    n = db.uno(cur, "SELECT count(*) AS n FROM invoke.telefono WHERE estudio_id = %s AND numero_normalizado = '97000111'",
               (e["id"],))["n"]
    assert n == 0, "de la fila rechazada no queda ningún teléfono"


def test_r61_2_alcance_el_estudio_entero_y_no_otros(cur, esc):
    e, otro = esc.estudio(), esc.estudio()
    _impedir(cur, e)
    _impedir(cur, otro)
    muestra.cargar_guia(cur, e["id"], "primera", _csv("A;099123456;"), "sistema")
    r = muestra.cargar_guia(cur, e["id"], "segunda", _csv("B;099123456;"), "sistema")
    assert r["casos"] == 0 and "guía «primera»" in r["rechazadas"][0]["motivo"], "una guía anterior del mismo estudio cuenta"
    r = muestra.cargar_guia(cur, otro["id"], "otra", _csv("C;099123456;"), "sistema")
    assert r["casos"] == 1, "entre estudios no hay control (P2)"


def test_r61_3_el_resumen_previo_cuenta_las_que_se_van_a_rechazar(cur, esc):
    e = esc.estudio()
    esc.caso(e, telefono="099123456")
    csv = _csv("A;+598 99 123 456;", "B;098765432;", "C;098 765 432;", "D;097000111;099123456", "E;097000222;",
               "F;12;",                  # no entra por otra razón: no se cuenta como repetida
               "G;097000111;")           # la D no entra, así que la G no choca con ella
    mapeo = {c: muestra._sugerir(c, []) for c in ("identificador", "telefono", "telefono2")}
    rev = muestra.analizar_guia(cur, csv, mapeo, estudio_id=e["id"])["revision"]["telefonos_repetidos"]
    assert rev["impedidos"] is False and rev["filas"] == 3, "apagado, es un dato"
    _impedir(cur, e)
    rev = muestra.analizar_guia(cur, csv, mapeo, estudio_id=e["id"])["revision"]["telefonos_repetidos"]
    assert rev["impedidos"] is True and [x["linea"] for x in rev["ejemplos"]] == [2, 4, 5]
    assert rev["ejemplos"][1]["linea_previa"] == 3
    # Y la carga hace exactamente eso.
    r = muestra.cargar_guia(cur, e["id"], "g", csv, "sistema", mapeo=mapeo)
    assert r["rechazadas_por_repetido"] == rev["filas"] and r["revision"]["telefonos_repetidos"] == 3
    assert {x["linea"] for x in r["rechazadas"]} == {2, 4, 5, 7}


def test_r61_4_el_numero_agregado_a_mano_tambien(cur, esc):
    e = esc.estudio()
    a, b = esc.caso(e, telefono="099123456"), esc.caso(e, telefono="098000000")
    _impedir(cur, e)
    with pytest.raises(Exception, match="teléfonos repetidos"), cur.connection.transaction():
        db.uno(cur, "SELECT invoke.agregar_telefono(%s, %s, %s)", (b["id"], "+598 99 123 456", None))
    # Un número nuevo, o el mismo del propio caso, siguen como siempre.
    db.uno(cur, "SELECT invoke.agregar_telefono(%s, %s, %s)", (b["id"], "097777777", None))
    assert a["id"] != b["id"]


def test_r61_4_por_la_api_con_el_mismo_mensaje(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    esc.caso(e, telefono="099123456", identificador="X-1")
    b = esc.caso(e, telefono="098000000")
    _impedir(cur, e)
    sup = esc.usuario("Sup", roles=("supervisor",))
    estado, r = _pedir(sup.uid, "POST", f"/api/supervision/casos/{b['id']}/telefono", {"numero": "099 123 456"})
    assert estado == 422 and "X-1" in r["error"] and "teléfonos repetidos" in r["error"]


def test_r61_5_y_r61_6_ver_los_repetidos_y_avisar_al_prender(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    admin = esc.usuario("Admin", roles=("administrador",))
    x, y = esc.caso(e, telefono="099123456"), esc.caso(e, telefono="+598 99 123 456")
    esc.caso(e, telefono="098000000")
    estado, lista = _pedir(admin.uid, "GET", f"/api/estudios/{e['id']}/telefonos-repetidos")
    assert estado == 200 and [(f["normalizado"], f["casos"]) for f in lista] == [("99123456", 2)]
    assert {d["caso_id"] for d in lista[0]["detalle"]} == {x["id"], y["id"]}
    r = estudios.actualizar(cur, e["id"], {"impedir_telefonos_repetidos": True}, admin.uid)
    assert r["impedir_telefonos_repetidos"] is True
    assert r["avisos"] == [estudios.aviso_repetidos(1)] and "no borra ni fusiona" in r["avisos"][0]
    assert len(estudios.telefonos_repetidos(cur, e["id"])) == 1, "lo que ya estaba no se toca"
    ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado' ORDER BY id DESC LIMIT 1",
                (e["id"],))
    assert ev["datos"]["cambios"] == {"impedir_telefonos_repetidos": True}, "el cambio queda registrado"
