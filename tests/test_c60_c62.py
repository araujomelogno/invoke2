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


# ═══════════════════════════ C60 ═══════════════════════════

from invoke.servicios import reclasificar  # noqa: E402


def _completas(cur, e) -> int:
    return reportes.ficha_tecnica(cur, e["id"], "parcial")["completas_entregadas"]


def _foto(cur, caso_id) -> dict:
    f = db.uno(cur, "SELECT * FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))
    f.pop("ultimo_evento")
    return f


def _reconstruye_igual(cur, caso_id):
    antes = _foto(cur, caso_id)
    cur.execute("RESET ROLE")
    cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso_id,))
    cur.execute("SET ROLE invoke_app")
    assert _foto(cur, caso_id) == antes


def _sup(esc):
    return esc.usuario("Sup", roles=("supervisor",))


def _vigente(cur, caso_id) -> int:
    return db.uno(cur, "SELECT codigo FROM invoke.caso_ultima_disp_enc WHERE caso_id = %s", (caso_id,))["codigo"]


def test_r60_1_la_correccion_es_un_hecho_nuevo_y_la_ficha_tecnica_la_lee(cur, esc):
    e = esc.estudio()
    a, sup = esc.usuario("Ana"), _sup(esc)
    caso, llamada = _intento(esc, a, e, disp_enc=4)
    original = db.uno(cur, "SELECT * FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_encuesta'", (llamada,))
    intentos = esc.caso_estado(caso["id"])["intentos"]
    assert _completas(cur, e) == 0

    r = reclasificar.corregir(cur, sup, llamada, 3, "  la grabación muestra la encuesta completa  ")
    assert (r["desde"], r["codigo"], r["caso_id"], r["estudio_cerrado"]) == (4, 3, caso["id"], False)
    ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE id = %s", (r["evento_id"],))
    assert ev["tipo"] == "disposicion_encuesta" and ev["autor"] == sup.uid and ev["llamada_id"] == original["llamada_id"]
    assert ev["datos"]["origen"] == "reclasificacion" and ev["datos"]["motivo"] == "la grabación muestra la encuesta completa"
    assert ev["datos"]["posicion"] == ev["datos"]["corrige"] == original["id"]
    assert ev["participante_id"] == a.participante_id, "sigue siendo el intento del encuestador"
    # El intento original queda tal cual.
    assert db.uno(cur, "SELECT * FROM invoke.evento WHERE id = %s", (original["id"],)) == original
    # No cuenta como intento nuevo, y la proyección, la vista y la ficha técnica la leen solas.
    ce = esc.caso_estado(caso["id"])
    assert ce["intentos"] == intentos and ce["ultima_disp_enc"] == 3 and ce["estado"] == "cerrado"
    assert db.uno(cur, "SELECT intentos FROM invoke.clasificar_casos(%s, 'parcial') WHERE caso_id = %s",
                  (e["id"], caso["id"]))["intentos"] == intentos
    assert _vigente(cur, caso["id"]) == 3 and _completas(cur, e) == 1
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.caso_completo WHERE id = %s", (caso["id"],))["n"] == 1
    _reconstruye_igual(cur, caso["id"])


def test_r60_1_se_corrige_una_correccion_y_queda_la_cadena(cur, esc):
    e = esc.estudio()
    a, sup = esc.usuario("Ana"), _sup(esc)
    caso, llamada = _intento(esc, a, e, disp_enc=4)
    r1 = reclasificar.corregir(cur, sup, llamada, 3, "era completa")
    r2 = reclasificar.corregir(cur, sup, llamada, 7, "en realidad cortó en la P8", desde=3)
    assert r2["desde"] == 3
    cadena = db.todos(cur, """SELECT (datos ->> 'codigo')::int AS c, (datos ->> 'corrige')::bigint AS corrige
                              FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_encuesta' ORDER BY id""", (llamada,))
    assert [x["c"] for x in cadena] == [4, 3, 7] and cadena[2]["corrige"] == r1["evento_id"]
    assert _vigente(cur, caso["id"]) == 7 and _completas(cur, e) == 0
    assert [c["codigo"] for c in reclasificar.del_caso(cur, caso["id"])] == [7, 3]
    _reconstruye_igual(cur, caso["id"])
    # Dos supervisores sobre el mismo intento: el segundo corrige lo que vio, no lo que hay.
    with pytest.raises(Exception, match="cambió mientras lo corregías"):
        with cur.connection.transaction():
            reclasificar.corregir(cur, sup, llamada, 4, "otro", desde=3)


def test_r60_2_lo_que_la_base_no_deja(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    a, sup = esc.usuario("Ana"), _sup(esc)
    _, sin_contacto = _intento(esc, a, e, disp_tel=6, disp_enc=None)
    caso, llamada = _intento(esc, a, e, disp_enc=4)
    ruta = f"/api/supervision/llamadas/{llamada}/corregir"
    # Sin disposición de teléfono 4: 409, y lo dice.
    estado, d = _pedir(sup.uid, "POST", f"/api/supervision/llamadas/{sin_contacto}/corregir", {"codigo": 3, "motivo": "x"})
    assert estado == 409 and "4 (Contesta)" in d["error"]
    casos = [({"codigo": 99, "motivo": "x"}, "no está en la versión 2 del diccionario"),
             ({"codigo": 1, "motivo": "x"}, "no sirve para corregir"),            # estado interno
             ({"codigo": 5, "motivo": "x"}, "no agenda"),                          # lleva ventana
             ({"codigo": 4, "motivo": "x"}, "ya dice «Rechazada»"),
             ({"codigo": 3, "motivo": "   "}, "exige un motivo")]
    for cuerpo, texto in casos:
        estado, d = _pedir(sup.uid, "POST", ruta, cuerpo)
        assert estado == 409 and texto in d["error"], (cuerpo, d)
    assert _pedir(sup.uid, "POST", "/api/supervision/llamadas/no-es-una-llamada/corregir", {"codigo": 3, "motivo": "x"})[0] == 404
    # Un estado extendido (habilitado para supervisión) sí: Corregir reabre el caso. (Era Recall, 15,
    # hasta que la versión 2 del diccionario dio de baja los extendidos 13 a 17, C80.)
    estado, d = _pedir(sup.uid, "POST", ruta, {"codigo": 18, "motivo": "pidió que lo llamen de nuevo"})
    assert estado == 200
    ce = esc.caso_estado(caso["id"])
    assert ce["estado"] == "pendiente" and ce["cerrado_en"] is None and ce["ultima_disp_enc"] == 18
    _reconstruye_igual(cur, caso["id"])
    # Con el caso en uso, no: se corrige cuando lo suelten.
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=a.participante_id)
    estado, d = _pedir(sup.uid, "POST", ruta, {"codigo": 3, "motivo": "x"})
    assert estado == 409 and "está en uso" in d["error"]
    # Nada de esto se escribe a mano saltando la validación.
    with pytest.raises(Exception, match="una corrección es de un intento"):
        with cur.connection.transaction():
            db.evento(cur, "disposicion_encuesta", caso_id=caso["id"], autor=sup.uid,
                      datos={"codigo": 3, "origen": "reclasificacion", "motivo": "x"})


def test_r60_5_quien_puede(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    a = esc.usuario("Ana")
    inv = esc.usuario("Inv", roles=("investigador",))
    _, llamada = _intento(esc, a, e, disp_enc=4)
    for u in (a, inv):
        assert _pedir(u.uid, "POST", f"/api/supervision/llamadas/{llamada}/corregir", {"codigo": 3, "motivo": "x"})[0] == 403
        assert _pedir(u.uid, "POST", f"/api/supervision/estudios/{e['id']}/intentos", {})[0] == 403
    admin = esc.usuario("Admin", roles=("administrador",))
    assert _pedir(admin.uid, "POST", f"/api/supervision/llamadas/{llamada}/corregir", {"codigo": 3, "motivo": "x"})[0] == 200


def test_un_intento_viejo_no_pisa_el_resultado_del_caso(cur, esc):
    """La corrección ocupa el lugar del intento: corregir uno que no decidió el caso no lo cambia."""
    import datetime as dt

    e = esc.estudio()
    a, sup = esc.usuario("Ana"), _sup(esc)
    caso = esc.caso(e)
    esc.sesion(a, e)
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=a.participante_id)
    ahora = dt.datetime.now(dt.timezone.utc)
    agendado = esc.intento(a, caso, 4, 5, agenda={"desde": (ahora - dt.timedelta(minutes=5)).isoformat(),
                                                    "hasta": (ahora + dt.timedelta(hours=1)).isoformat()})
    _, completo = _intento(esc, a, e, disp_enc=3, caso=caso)
    assert _vigente(cur, caso["id"]) == 3 and _completas(cur, e) == 1
    reclasificar.corregir(cur, sup, agendado, 4, "no agendó: rechazó")
    assert _vigente(cur, caso["id"]) == 3 and _completas(cur, e) == 1, "el intento viejo no pisa al que decidió"
    assert esc.caso_estado(caso["id"])["ultima_disp_enc"] == 3
    _reconstruye_igual(cur, caso["id"])
    intentos = reclasificar.buscar(cur, e["id"], {})["intentos"]
    decide = {str(i["llamada_id"]): i["decide_caso"] for i in intentos}
    assert decide == {str(agendado): False, str(completo): True}
    reclasificar.corregir(cur, sup, completo, 4, "la completa era de otra persona")
    assert _vigente(cur, caso["id"]) == 4 and _completas(cur, e) == 0
    _reconstruye_igual(cur, caso["id"])


def test_r60_3_la_busqueda_por_telefono_escrito_como_sea(cur, esc):
    e = esc.estudio()
    a, b, sup = esc.usuario("Ana"), esc.usuario("Bruno"), _sup(esc)
    caso, llamada = _intento(esc, a, e, caso=esc.caso(e, telefono="099123456"), disp_enc=4)
    _intento(esc, b, e)
    r = reclasificar.buscar(cur, e["id"], {"telefono": "+598 99 123 456"})
    assert [str(i["llamada_id"]) for i in r["intentos"]] == [str(llamada)]
    reclasificar.corregir(cur, sup, llamada, 3, "era completa")
    i = reclasificar.buscar(cur, e["id"], {"telefono": "099-123-456"})["intentos"][0]
    assert (i["caso_id"], i["encuestador_uid"], i["disp_tel"], i["original"], i["disp_enc"]) == (caso["id"], a.uid, 4, 4, 3)
    assert i["original_etiqueta"] == "Rechazada" and i["disp_enc_etiqueta"] == "Completa"
    assert i["correcciones"] == 1 and i["corregida_por"] == sup.nombre and i["decide_caso"] and not i["caso_en_uso"]
    assert len(reclasificar.buscar(cur, e["id"], {})["intentos"]) == 2
    assert len(reclasificar.buscar(cur, e["id"], {"encuestadores": [b.uid]})["intentos"]) == 1
    assert len(reclasificar.buscar(cur, e["id"], {"solo_corregidos": True})["intentos"]) == 1
    hoy = _hoy(cur, e)
    assert reclasificar.buscar(cur, e["id"], {"desde": "2001-01-01", "hasta": "2001-01-02"})["intentos"] == []
    assert len(reclasificar.buscar(cur, e["id"], {"desde": hoy, "hasta": hoy})["intentos"]) == 2
    # Lo que se avisa antes de confirmar.
    c = reclasificar.consecuencias(cur, str(llamada), 18)
    assert (c["desde"], c["a"], c["desde_efecto"], c["a_efecto"], c["decide_caso"], c["caso_estado"]) == \
        (3, 18, "cerrar", "reabrir", True, "cerrado")
    assert [o["codigo"] for o in reclasificar.opciones(cur, e["id"])][:3] == [3, 4, 6]
    assert 5 not in [o["codigo"] for o in reclasificar.opciones(cur, e["id"])]


def test_r60_6_en_la_ficha_del_caso_junto_a_los_intentos(cur, esc):
    e = esc.estudio()
    a, sup = esc.usuario("Ana"), _sup(esc)
    caso, llamada = _intento(esc, a, e, disp_enc=7, motivo="cortó en la P3")
    reclasificar.corregir(cur, sup, llamada, 3, "llegó al final, la grabación lo muestra")
    f = muestra.ficha_caso(cur, caso["id"])
    h = f["historial"][0]
    assert h["disp_enc"] == 3 and h["disp_enc_etiqueta"] == "Completa" and h["nota"] == "cortó en la P3"
    c = h["correcciones"][0]
    assert (c["desde_etiqueta"], c["etiqueta"], c["autor"], c["motivo"]) == \
        ("Interrumpida", "Completa", sup.nombre, "llegó al final, la grabación lo muestra")
    assert f["correcciones"] == h["correcciones"]
    nota = next(n for n in f["notas"] if n["tipo"] == "correccion")
    assert nota["detalle"] == "Interrumpida → Completa" and nota["autor"] == sup.nombre


def test_r60_4_el_estudio_cerrado_queda_marcado_hasta_que_alguien_lo_revisa(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio()
    a, sup = esc.usuario("Ana"), _sup(esc)
    inv = esc.usuario("Inv", roles=("investigador",))
    _, l1 = _intento(esc, a, e, disp_enc=4)
    _, l2 = _intento(esc, a, e, disp_enc=4)
    reclasificar.corregir(cur, sup, l1, 6, "antes del cierre no marca")
    assert not reclasificar.marca(cur, e["id"])["pendiente"]
    estudios.cambiar_estado(cur, e["id"], "cerrado", sup.uid)
    antes = reportes.ficha_tecnica(cur, e["id"], "cierre")
    r = reclasificar.corregir(cur, sup, l2, 3, "era completa")
    assert r["estudio_cerrado"] is True
    ficha = reportes.ficha_tecnica(cur, e["id"], "cierre")
    assert ficha["completas_entregadas"] == antes["completas_entregadas"] + 1, "la ficha técnica cambia"
    m = ficha["correcciones"]
    assert m["pendiente"] and m["tras_cierre"] == 1 and m["correcciones"] == 2 and m["ultima_tras_cierre"]
    fila = next(x for x in estudios.listar(cur) if x["id"] == e["id"])
    assert fila["corregido_tras_cierre"] == 1 and fila["ultima_correccion_tras_cierre"] == m["ultima_tras_cierre"]
    # La marca no se borra sola: la da por revisada investigación (P-C60b), y queda quién.
    ruta = f"/api/estudios/{e['id']}/correcciones/revisadas"
    assert _pedir(sup.uid, "POST", ruta)[0] == 403
    estado, d = _pedir(inv.uid, "POST", ruta)
    assert estado == 200 and not d["pendiente"] and d["revisadas_por"] == inv.uid and d["revisadas_por_nombre"] == inv.nombre
    assert _pedir(inv.uid, "POST", ruta)[0] == 409, "nada pendiente que revisar"
    # Lo que se corrija después vuelve a marcarlo.
    reclasificar.corregir(cur, sup, l2, 4, "no, era rechazo")
    m = reclasificar.marca(cur, e["id"])
    assert m["pendiente"] and m["tras_cierre"] == 1


def test_r60_7_varios_a_la_vez_con_un_solo_motivo(cur, esc):
    e = esc.estudio()
    a, sup = esc.usuario("Ana"), _sup(esc)
    _, l1 = _intento(esc, a, e, disp_enc=4)
    _, l2 = _intento(esc, a, e, disp_enc=4)
    _, ya = _intento(esc, a, e, disp_enc=3)
    _, sin_contacto = _intento(esc, a, e, disp_tel=6, disp_enc=None)
    r = reclasificar.corregir_varios(cur, sup, [str(l1), str(l2), str(ya), str(sin_contacto), "basura"], 3,
                                     "Ana clasificó mal toda la tarde")
    assert {str(x["llamada_id"]) for x in r["corregidos"]} == {str(l1), str(l2)}
    assert [x["llamada_id"] for x in r["sin_cambio"]] == [str(ya)]
    assert {x["llamada_id"] for x in r["rechazados"]} == {str(sin_contacto), "basura"}
    assert "4 (Contesta)" in next(x["motivo"] for x in r["rechazados"] if x["llamada_id"] == str(sin_contacto))
    lotes = db.todos(cur, """SELECT DISTINCT datos ->> 'lote' AS lote, datos ->> 'motivo' AS motivo FROM invoke.evento
                             WHERE estudio_id = %s AND datos ->> 'origen' = 'reclasificacion'""", (e["id"],))
    assert lotes == [{"lote": r["lote"], "motivo": "Ana clasificó mal toda la tarde"}]
    assert _completas(cur, e) == 3


def test_r60_8_las_correcciones_contadas_y_los_numeros_que_las_leen(cur, esc):
    e = esc.estudio()
    a, b, sup = esc.usuario("Ana"), esc.usuario("Bruno"), _sup(esc)
    _, la1 = _intento(esc, a, e, disp_enc=4)
    _, la2 = _intento(esc, a, e, disp_enc=3)
    _, lb = _intento(esc, b, e, disp_enc=4)
    reclasificar.corregir(cur, sup, la1, 3, "era completa")
    reclasificar.corregir(cur, sup, la2, 7, "cortó")
    reclasificar.corregir(cur, sup, lb, 6, "fuera de cuota")
    r = reclasificar.resumen(cur, e["id"])
    por = {f["participante_id"]: f for f in r["encuestadores"]}
    assert (por[a.participante_id]["correcciones"], por[a.participante_id]["a_completa"], por[a.participante_id]["de_completa"]) == (2, 1, 1)
    assert por[b.participante_id]["correcciones"] == 1 and r["total"]["correcciones"] == 3
    # La productividad cuenta el intento con lo que dice hoy, para su encuestador.
    hoy = _hoy(cur, e)
    assert mis_numeros.calcular(cur, a.participante_id, hoy, hoy, e["id"])["total"]["completas"] == 1
    # El tablero (cambio neto del día) da lo mismo que la ficha técnica.
    neto = db.uno(cur, "SELECT COALESCE(sum(completas), 0) AS n FROM invoke.tablero_calcular(%s, %s::date - 1, %s)",
                  (e["id"], hoy, hoy))["n"]
    assert neto == _completas(cur, e) == 1
    # En el tablero: por encuestador en la Sala (y su Excel) y por estudio en el resumen.
    from invoke.servicios import tablero, tablero_excel

    sala = tablero.sala(cur, e["id"], hoy, hoy)
    assert {f["participante_id"]: f["correcciones"] for f in sala["correcciones"]} == {a.participante_id: 2, b.participante_id: 1}
    contenido, _ = tablero_excel.sala(sala, db.uno(cur, "SELECT clock_timestamp() AS t")["t"])
    assert contenido[:2] == b"PK"
    fila = next(f for f in tablero.resumen(cur) if f["id"] == e["id"])
    assert fila["correcciones"] == 3
