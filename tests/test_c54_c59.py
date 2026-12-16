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


# ═══════════════════════════ C55 ═══════════════════════════

import io  # noqa: E402

from invoke.servicios import detalle_llamadas  # noqa: E402


def _sistema(cur, esc):
    """Dos estudios con llamadas y una administrativa."""
    e1, e2 = esc.estudio(modo_discado="manual"), esc.estudio()
    a, b = esc.usuario("Ana"), esc.usuario("Bruno")
    _completa(esc, a, e1)
    c = esc.caso(e2)
    esc.sesion(b, e2)
    db.evento(cur, "caso_asignado", caso_id=c["id"], participante_id=b.participante_id)
    esc.intento(b, c, 6)
    esc.sesion(a, e1)
    r = estacion.llamar(cur, a, {"administrativa": True, "numero": "099123456"})
    db.evento(cur, "llamada_finalizada", llamada_id=r["llamada_id"], participante_id=a.participante_id, datos={"causa": 16})
    return e1, e2, a, b


def test_r55_3_las_filas_de_un_estudio_son_las_de_su_detalle(cur, esc):
    e1, e2, a, b = _sistema(cur, esc)
    admin = _admin(esc)
    hoy = _hoy(cur, e1)
    f = detalle_llamadas.filtro_sistema({"desde": hoy, "hasta": hoy})
    todas = db.todos(cur, detalle_llamadas.CONSULTA_SISTEMA, (admin.uid, db.Jsonb(f)))
    for e in (e1, e2):
        propias = db.todos(cur, "SELECT * FROM invoke.detalle_llamadas(%s, %s)", (e["id"], db.Jsonb({"desde": hoy, "hasta": hoy})))
        del_sistema = [x for x in todas if x["estudio"] == e["codigo"]]
        assert propias and len(propias) == len(del_sistema)
        for x, y in zip(propias, del_sistema):
            assert {k: v for k, v in x.items() if k not in ("fecha", "hora")} == \
                   {k: v for k, v in y.items() if k not in ("fecha", "hora")}
    assert {x["tipo"] for x in todas} == {"encuesta", "administrativa"}
    solo_adm = db.todos(cur, detalle_llamadas.CONSULTA_SISTEMA,
                        (admin.uid, db.Jsonb({**f, "tipos": ["administrativa"]})))
    assert len(solo_adm) == 1 and solo_adm[0]["caso_id"] is None and solo_adm[0]["disp_enc"] is None
    uno = db.todos(cur, detalle_llamadas.CONSULTA_SISTEMA, (admin.uid, db.Jsonb({**f, "estudios": [e2["id"]]})))
    assert {x["estudio"] for x in uno} == {e2["codigo"]}


def test_r55_3_solo_administracion_y_la_base_lo_mira(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e1, *_ = _sistema(cur, esc)
    hoy = _hoy(cur, e1)
    sup, inv = esc.usuario("Sup", roles=("supervisor",)), esc.usuario("Inv", roles=("investigador",))
    for u in (sup, inv):
        assert _pedir(u.uid, "POST", "/api/detalle-llamadas-sistema/resumen", {"desde": hoy, "hasta": hoy})[0] == 403
    cur.execute("SAVEPOINT s")
    with pytest.raises(Exception, match="solo la administración"):
        db.todos(cur, "SELECT * FROM invoke.detalle_llamadas_sistema(%s, %s)", (sup.uid, db.Jsonb({"desde": hoy, "hasta": hoy})))
    cur.execute("ROLLBACK TO SAVEPOINT s")
    with pytest.raises(Exception, match="solo la administración"):
        db.uno(cur, "SELECT invoke.pedir_detalle_sistema(%s, %s, 1)", (inv.uid, db.Jsonb({"desde": hoy, "hasta": hoy})))
    cur.execute("ROLLBACK TO SAVEPOINT s")


def test_r55_1_resumen_descarga_y_hecho(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e1, *_ = _sistema(cur, esc)
    admin = _admin(esc)
    hoy = _hoy(cur, e1)
    estado, r = _pedir(admin.uid, "POST", "/api/detalle-llamadas-sistema/resumen", {"desde": hoy, "hasta": hoy})
    assert estado == 200 and r["llamadas"] == 3 and r["directa"] and len(r["primeras"]) == 3
    assert r["columnas"][10] == "tipo" and r["zona"] == "America/Montevideo"
    d = hoy.replace("-", "")
    assert r["nombre"] == f"detalle-sistema-{d}-{d}-America_Montevideo.csv"
    contenido, tipo, nombre = detalle_llamadas.descargar_sistema(cur, admin, {"desde": hoy, "hasta": hoy})
    assert contenido.startswith(b"\xef\xbb\xbf") and contenido.decode("utf-8-sig").count("\r\n") == 4
    ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'detalle_llamadas_descargado' ORDER BY id DESC LIMIT 1")
    assert ev["estudio_id"] is None and ev["autor"] == admin.uid and ev["datos"]["llamadas"] == 3
    assert ev["datos"]["alcance"] == "sistema"
    estado, o = _pedir(admin.uid, "GET", "/api/detalle-llamadas-sistema/opciones")
    assert estado == 200 and {"encuesta", "administrativa"} == set(o["tipos"])
    assert not ({1, 2} & {x["codigo"] for x in o["telefono"]})


def test_r55_4_grande_va_por_la_cola_y_el_trabajo_lo_arma(cur, esc, monkeypatch):
    from services.descargas import main as trabajo

    e1, *_ = _sistema(cur, esc)
    admin = _admin(esc)
    hoy = _hoy(cur, e1)
    monkeypatch.setattr(detalle_llamadas, "UMBRAL_DIRECTA", 1)
    with pytest.raises(ErrorHttp, match="Pedilo"):
        detalle_llamadas.descargar_sistema(cur, admin, {"desde": hoy, "hasta": hoy})
    d = detalle_llamadas.pedir_sistema(cur, admin, {"desde": hoy, "hasta": hoy})
    assert d["estudio"] == "sistema"
    fila = db.uno(cur, "SELECT * FROM invoke.descarga WHERE id = %s", (d["id"],))
    assert fila["estudio_id"] is None and fila["grabaciones"] == 3

    class Destino:
        bucket = "b"
        guardado: dict = {}

        def escribir(self, objeto, tipo="application/zip"):
            import contextlib

            @contextlib.contextmanager
            def _w():
                buf = io.BytesIO()
                yield buf
                Destino.guardado[objeto] = (buf.getvalue(), tipo)
            return _w()

        def borrar(self, objeto):
            Destino.guardado.pop(objeto, None)

    t = trabajo.tomar()
    assert t["id"] == d["id"]
    trabajo.procesar(t, lector=None, destino=Destino())
    fila = db.uno(cur, "SELECT * FROM invoke.descarga WHERE id = %s", (d["id"],))
    assert fila["estado"] == "lista", fila["error"]
    (objeto, (contenido, _)), = Destino.guardado.items()
    assert objeto.startswith("sistema/") and contenido.decode("utf-8-sig").count("\r\n") == 4
    assert fila["partes"][0]["nombre"].startswith("detalle-sistema-")
    vence = db.uno(cur, "SELECT invoke.enlace_descarga(%s, %s, 1) AS v", (d["id"], admin.uid))["v"]
    assert vence is not None


# ═══════════════════════════ C58 ═══════════════════════════

def test_r58_2_copiar_la_guia_real(monkeypatch, cur, esc):
    from invoke.servicios import propiedades, simulacion
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    u = _admin(esc)
    sufijo = uuid.uuid4().hex[:5]
    zona = propiedades.crear(cur, u, {"clave": f"zona_{sufijo}", "etiqueta": "Zona", "tipo": "categorica", "categorias": [
        {"clave": "mvd", "etiqueta": "Montevideo"}, {"clave": "int", "etiqueta": "Interior"}]})
    edad = propiedades.crear(cur, u, {"clave": f"edad_{sufijo}", "etiqueta": "Edad", "tipo": "numerica"})
    nombre = propiedades.crear(cur, u, {"clave": f"nombre_{sufijo}", "etiqueta": "Nombre", "tipo": "texto"})
    definicion = {"formato": 1, "id": "g", "nombre": "g", "bloques": [{"id": "B", "pantallas": [
        {"id": "P1", "texto": f"Hola {{guia.{nombre['clave']}}}", "preguntas": [{"id": "X", "tipo": "numero", "texto": "x"}],
         "siguiente": [{"si": {"op": "and", "args": [{"op": "==", "args": [{"guia": zona["clave"]}, "int"]},
                                                     {"op": ">", "args": [{"guia": edad["clave"]}, 60]}]}, "fin": 3}]}]}]}
    e = esc.estudio(cuestionario=definicion)
    cq = db.uno(cur, "SELECT id FROM invoke.cuestionario WHERE estudio_id = %s", (e["id"],))["id"]
    # Sin guía cargada, el botón se apaga con su motivo.
    vacio = simulacion.guia_real(cur, cq)
    assert vacio["disponible"] is False and "no tiene guía" in vacio["motivo"]

    cat = {c["clave"]: c["id"] for c in zona["categorias"]}
    datos = [("mvd", 20, "Ana"), ("mvd", 30, "Ana"), ("int", 40, "Beto"), ("int", 70, None), (None, 80, "Ana"), ("mvd", None, None)]
    for z, ed, nom in datos:
        caso = esc.caso(e)
        if z:
            cur.execute("INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_crudo) VALUES (%s,%s,%s,%s)",
                        (caso["id"], zona["id"], cat[z], z))
        if ed is not None:
            cur.execute("INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_num, valor_crudo) VALUES (%s,%s,%s,%s)",
                        (caso["id"], edad["id"], ed, str(ed)))
        if nom:
            cur.execute("INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_texto, valor_crudo) VALUES (%s,%s,%s,%s)",
                        (caso["id"], nombre["id"], nom, nom))
    estado, r = _pedir(u.uid, "GET", f"/api/cuestionarios/{cq}/guia-real")
    assert estado == 200 and r["disponible"] and r["casos"] == 6
    pz, pe, pn = (r["propiedades"][p["clave"]] for p in (zona, edad, nombre))
    assert pz["filas"] == [{"valor": "mvd", "texto": "Montevideo", "n": 3}, {"valor": "int", "texto": "Interior", "n": 2},
                           {"sin_valor": True, "n": 1}]
    assert pn["filas"] == [{"valor": "Ana", "n": 3}, {"valor": "Beto", "n": 1}, {"sin_valor": True, "n": 2}]
    # Numérica: tramos por cuartiles, contiguos, del mínimo al máximo, que cubren todos los valores.
    tramos = [f for f in pe["filas"] if not f.get("sin_valor")]
    assert tramos[0]["desde"] == 20 and tramos[-1]["hasta"] == 80
    assert all(a["hasta"] + 1 == b["desde"] for a, b in zip(tramos, tramos[1:]))
    assert sum(f["n"] for f in tramos) == 5 and pe["filas"][-1] == {"sin_valor": True, "n": 1}


# ═══════════════════════════ C59 ═══════════════════════════

def _publico(ruta, cuerpo):
    r = api.despachar(Peticion("POST", ruta, {}, json.dumps(cuerpo).encode(), {}))
    return r.estado, json.loads(r.cuerpo or b"null")


def _estudio_prueba(cur, esc):
    """Un estudio cuyo borrador usa dos propiedades de guía: zona (categórica) y edad (numérica)."""
    from invoke.servicios import propiedades
    u = esc.usuario("Inv", roles=("investigador",))
    sufijo = uuid.uuid4().hex[:5]
    zona = propiedades.crear(cur, _admin(esc), {"clave": f"zona_{sufijo}", "etiqueta": "Zona", "tipo": "categorica", "categorias": [
        {"clave": "mvd", "etiqueta": "Montevideo"}, {"clave": "int", "etiqueta": "Interior"}]})
    edad = propiedades.crear(cur, _admin(esc), {"clave": f"edad_{sufijo}", "etiqueta": "Edad", "tipo": "numerica"})
    z, ed = zona["clave"], edad["clave"]
    definicion = {"formato": 1, "id": "p", "nombre": "Prueba", "bloques": [{"id": "B", "pantallas": [
        {"id": "P1", "texto": f"Hola de {{guia.{z}}}", "preguntas": [
            {"id": "EDAD", "tipo": "numero", "texto": "Edad", "minimo": 18, "maximo": 99, "precargar": {"guia": ed}}],
         "siguiente": [{"si": {"op": "==", "args": [{"guia": z}, "int"]}, "ir_a": "P3"}]},
        {"id": "P2", "texto": "Montevideo", "preguntas": [{"id": "BARRIO", "tipo": "simple", "texto": "Barrio", "opciones": [
            {"codigo": "1", "texto": "Centro"}, {"codigo": "2", "texto": "Otro"}]}], "siguiente": [{"fin": 3}]},
        {"id": "P3", "texto": "Interior", "preguntas": [{"id": "CIUDAD", "tipo": "simple", "texto": "Ciudad", "opciones": [
            {"codigo": "1", "texto": "Salto"}, {"codigo": "2", "texto": "Otra"}]}], "siguiente": [{"fin": 3}]}]}]}
    e = esc.estudio()
    from invoke.servicios import cuestionarios
    borrador = cuestionarios.guardar(cur, e["id"], definicion, u.uid)
    return u, e, borrador, z, ed


def _crear_link(u, cq, **datos):
    estado, r = _pedir(u.uid, "POST", f"/api/cuestionarios/{cq}/links-prueba", {"nombre": "Cliente: revisión 1", **datos})
    assert estado == 200, r
    return r


def test_r59_1_crear_link_foto_del_borrador_y_token_una_vez(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    u, e, b, z, _ = _estudio_prueba(cur, esc)
    r = _crear_link(u, b["id"], guia_fija={z: "int"})
    link, token = r["link"], r["token"]
    assert r["ruta"] == f"/prueba.html#{token}" and len(token) >= 40
    fila = db.uno(cur, "SELECT * FROM invoke.link_prueba WHERE id = %s", (link["id"],))
    assert fila["token_hash"] == pruebas_hash(token) and token.encode() not in bytes(fila["token_hash"])
    assert fila["revision"] == b["revision"] and fila["definicion"] == b["definicion"] and fila["tope"] == 200
    assert 13.9 <= (fila["vence_en"] - fila["creado_en"]).total_seconds() / 86400 <= 14.1
    assert link["estado"] == "activo" and link["entrevistas"] == 0
    # Un cambio posterior del borrador no cambia la foto.
    from invoke.servicios import cuestionarios
    otra = {**b["definicion"], "nombre": "Otra"}
    cuestionarios.guardar(cur, e["id"], otra, u.uid)
    assert db.uno(cur, "SELECT definicion ->> 'nombre' AS n FROM invoke.link_prueba WHERE id = %s", (link["id"],))["n"] == "Prueba"
    # Límites y validación.
    assert _pedir(u.uid, "POST", f"/api/cuestionarios/{b['id']}/links-prueba", {"nombre": "x", "dias": 91})[0] == 400
    assert _pedir(u.uid, "POST", f"/api/cuestionarios/{b['id']}/links-prueba", {"nombre": "x", "tope": 1001})[0] == 400
    assert _pedir(u.uid, "POST", f"/api/cuestionarios/{b['id']}/links-prueba", {"nombre": ""})[0] == 400
    assert _pedir(u.uid, "POST", f"/api/cuestionarios/{b['id']}/links-prueba", {"nombre": "x", "guia_fija": {z: "nada"}})[0] == 400
    # Un borrador con una referencia rota no se comparte, y dice qué falla.
    rota = {**b["definicion"], "bloques": [{**b["definicion"]["bloques"][0], "pantallas": [
        {**b["definicion"]["bloques"][0]["pantallas"][0], "texto": "Hola {guia.no_existe}"}, *b["definicion"]["bloques"][0]["pantallas"][1:]]}]}
    b2 = cuestionarios.guardar(cur, e["id"], rota, u.uid)
    estado, err = _pedir(u.uid, "POST", f"/api/cuestionarios/{b2['id']}/links-prueba", {"nombre": "x"})
    assert estado == 422 and "referencias rotas" in err["error"]
    # Solo investigación y administración.
    enc = esc.usuario("Enc")
    assert _pedir(enc.uid, "POST", f"/api/cuestionarios/{b['id']}/links-prueba", {"nombre": "x"})[0] == 403


def pruebas_hash(token):
    from invoke.servicios import pruebas
    return pruebas.hash_token(token)


def test_r59_3_y_r59_4_recorrer_por_el_link_sin_sesion(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    u, e, b, z, ed = _estudio_prueba(cur, esc)
    token = _crear_link(u, b["id"], guia_fija={z: "int"})["token"]
    estado, a = _publico("/api/prueba/abrir", {"token": token})
    assert estado == 200 and a["revision"] == b["revision"] and a["estudio"] == e["nombre"]
    assert [x["clave"] for x in a["elegir"]] == [ed], "la fijada no se muestra"
    assert set(a) == {"estudio", "borrador_en", "revision", "version", "nombre_cuestionario", "elegir"}, "nada que no sea del link"
    # Empezar: la guía elegida más la fijada; con zona = Interior, el recorrido va a P3.
    estado, s = _publico("/api/prueba/empezar", {"token": token, "guia": {ed: "70"}})
    assert estado == 200 and s["guia"] == {z: "int", ed: 70} and s["textos"][z] == "Interior" and s["pantalla"] == "P1"
    assert _publico("/api/prueba/empezar", {"token": token, "guia": {z: "mvd"}})[0] == 400, "la fijada no se elige"
    clave = s["entrevista"]
    # Una respuesta que el motor no aceptaría se rechaza en el servidor.
    estado, err = _publico("/api/prueba/pantalla", {"token": token, "entrevista": clave, "pantalla": "P1", "respuestas": {"EDAD": 150}})
    assert estado == 422 and "EDAD" in err["detalle"]["errores"]
    # Otra pantalla que la actual, o variables de otra pantalla, no entran.
    assert _publico("/api/prueba/pantalla", {"token": token, "entrevista": clave, "pantalla": "P3", "respuestas": {}})[0] == 409
    estado, s = _publico("/api/prueba/pantalla", {"token": token, "entrevista": clave, "pantalla": "P1",
                                                  "respuestas": {"EDAD": 70, "CIUDAD": "1"}})
    assert estado == 200 and s["pantalla"] == "P3" and s["respuestas"] == {"EDAD": 70}
    # Recargar la retoma; atrás vuelve.
    assert _publico("/api/prueba/retomar", {"token": token, "entrevista": clave})[1]["pantalla"] == "P3"
    assert _publico("/api/prueba/atras", {"token": token, "entrevista": clave})[1]["pantalla"] == "P1"
    _publico("/api/prueba/pantalla", {"token": token, "entrevista": clave, "pantalla": "P1", "respuestas": {"EDAD": 70}})
    estado, s = _publico("/api/prueba/pantalla", {"token": token, "entrevista": clave, "pantalla": "P3", "respuestas": {"CIUDAD": "1"}})
    assert estado == 200 and s["estado"] == "completa" and s["fin"] == 3 and s["pantalla"] is None
    assert _publico("/api/prueba/pantalla", {"token": token, "entrevista": clave, "pantalla": "P3", "respuestas": {}})[0] == 409


def test_r59_4_token_invalido_revocado_vencido_y_de_otro_link(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    u, e, b, z, ed = _estudio_prueba(cur, esc)
    r1, r2 = _crear_link(u, b["id"]), _crear_link(u, b["id"])
    assert _publico("/api/prueba/abrir", {"token": "x" * 43}) == (404, {"error": "El link no es válido.", "detalle": {"motivo": "invalido"}})
    s = _publico("/api/prueba/empezar", {"token": r1["token"], "guia": {}})[1]
    # El token de otro link no lee ni escribe la entrevista.
    assert _publico("/api/prueba/retomar", {"token": r2["token"], "entrevista": s["entrevista"]})[0] == 404
    assert _publico("/api/prueba/pantalla", {"token": r2["token"], "entrevista": s["entrevista"], "pantalla": "P1",
                                             "respuestas": {"EDAD": 30}})[0] == 404
    # Revocado: deja de abrir enseguida, ni lee ni escribe.
    assert _pedir(u.uid, "POST", f"/api/links-prueba/{r1['link']['id']}/revocar")[1]["estado"] == "revocado"
    for ruta, cuerpo in (("abrir", {}), ("empezar", {"guia": {}}), ("retomar", {"entrevista": s["entrevista"]}),
                         ("pantalla", {"entrevista": s["entrevista"], "pantalla": "P1", "respuestas": {"EDAD": 30}})):
        estado, x = _publico(f"/api/prueba/{ruta}", {"token": r1["token"], **cuerpo})
        assert (estado, x["detalle"]["motivo"]) == (410, "revocado"), ruta
    # La base tampoco deja escribir la entrevista de un link revocado.
    import psycopg
    cur.execute("SAVEPOINT a")
    with pytest.raises(psycopg.errors.RaiseException, match="revocado"):
        cur.execute("UPDATE invoke.entrevista_prueba SET respuestas = '{\"EDAD\": 1}' WHERE clave = %s", (s["entrevista"],))
    cur.execute("ROLLBACK TO SAVEPOINT a")
    # Vencido.
    cur.execute("UPDATE invoke.link_prueba SET creado_en = now() - interval '20 days', vence_en = now() - interval '1 day' WHERE id = %s",
                (r2["link"]["id"],))
    assert _publico("/api/prueba/abrir", {"token": r2["token"]})[1]["detalle"]["motivo"] == "vencido"
    cur.execute("SAVEPOINT b")
    with pytest.raises(psycopg.errors.RaiseException, match="vencido"):
        cur.execute("SELECT invoke.crear_entrevista_prueba(%s, '{}', 1, NULL)", (pruebas_hash(r2["token"]),))
    cur.execute("ROLLBACK TO SAVEPOINT b")


def test_r59_4_el_tope_cuenta_las_creadas(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    u, e, b, z, ed = _estudio_prueba(cur, esc)
    r = _crear_link(u, b["id"], tope=2)
    for _ in range(2):
        assert _publico("/api/prueba/empezar", {"token": r["token"], "guia": {}})[0] == 200
    # Ninguna terminó: igual la tercera se rechaza, y abrir ya lo dice.
    assert _publico("/api/prueba/empezar", {"token": r["token"], "guia": {}})[1]["detalle"]["motivo"] == "tope"
    assert _publico("/api/prueba/abrir", {"token": r["token"]})[1]["detalle"]["motivo"] == "tope"
    assert _pedir(u.uid, "GET", f"/api/estudios/{e['id']}/links-prueba")[1][0]["estado"] == "tope"
    import psycopg
    with pytest.raises(psycopg.errors.RaiseException, match="tope"):
        cur.execute("SELECT invoke.crear_entrevista_prueba(%s, '{}', 1, NULL)", (pruebas_hash(r["token"]),))


def test_r59_2_las_pruebas_no_tocan_hechos_cuotas_ni_exportacion(monkeypatch, cur, esc):
    from invoke.servicios import exportacion
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    u, e, b, z, ed = _estudio_prueba(cur, esc)
    cur.execute("INSERT INTO invoke.cuota (estudio_id, nombre, objetivo, condicion) VALUES (%s, 'mvd', 10, %s)",
                (e["id"], db.Jsonb({"op": "==", "args": [{"var": "BARRIO"}, "1"]})))

    def foto():
        return (db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s", (e["id"],))["n"],
                db.uno(cur, "SELECT count(*) AS n FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id WHERE c.estudio_id = %s",
                       (e["id"],))["n"],
                db.todos(cur, "SELECT * FROM invoke.cuota_avance WHERE estudio_id = %s ORDER BY 1", (e["id"],)),
                exportacion.datos(cur, e["id"], solo_completas=False)[1])
    antes = foto()
    token = _crear_link(u, b["id"])["token"]
    for zona in ("mvd", "mvd", "int"):
        s = _publico("/api/prueba/empezar", {"token": token, "guia": {z: zona}})[1]
        s = _publico("/api/prueba/pantalla", {"token": token, "entrevista": s["entrevista"], "pantalla": "P1", "respuestas": {"EDAD": 40}})[1]
        resp = {"BARRIO": "1"} if s["pantalla"] == "P2" else {"CIUDAD": "2"}
        assert _publico("/api/prueba/pantalla", {"token": token, "entrevista": s["entrevista"], "pantalla": s["pantalla"],
                                                 "respuestas": resp})[1]["estado"] == "completa"
    assert foto() == antes


def test_r59_5_listar_exportar_abandonar_borrar_y_duplicar(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    u, e, b, z, ed = _estudio_prueba(cur, esc)
    r = _crear_link(u, b["id"], guia_fija={z: "mvd"})
    lid, token = r["link"]["id"], r["token"]
    s1 = _publico("/api/prueba/empezar", {"token": token, "guia": {ed: 33}})[1]
    s1 = _publico("/api/prueba/pantalla", {"token": token, "entrevista": s1["entrevista"], "pantalla": "P1", "respuestas": {"EDAD": 33}})[1]
    _publico("/api/prueba/pantalla", {"token": token, "entrevista": s1["entrevista"], "pantalla": "P2", "respuestas": {"BARRIO": "2"}})
    s2 = _publico("/api/prueba/empezar", {"token": token, "guia": {}})[1]
    # 24 horas sin actividad: abandonada.
    cur.execute("UPDATE invoke.entrevista_prueba SET actividad_en = now() - interval '25 hours' WHERE clave = %s", (s2["entrevista"],))
    lista = _pedir(u.uid, "GET", f"/api/estudios/{e['id']}/links-prueba")[1]
    assert [(x["entrevistas"], x["completas"], x["abandonadas"], x["en_curso"]) for x in lista] == [(2, 1, 1, 0)]
    vistas = _pedir(u.uid, "GET", f"/api/links-prueba/{lid}/entrevistas")[1]["entrevistas"]
    assert [x["estado"] for x in vistas] == ["completa", "abandonada"] and vistas[0]["respuestas"] == {"EDAD": 33, "BARRIO": "2"}
    assert vistas[0]["guia"] == {z: "mvd", ed: 33}
    # La exportación: las columnas de la real, más link, estado y guia.clave; origen = prueba.
    from invoke.servicios import pruebas
    link = db.uno(cur, "SELECT * FROM invoke.link_prueba WHERE id = %s", (lid,))
    columnas, filas, meta = pruebas.tabla(link, db.todos(cur, "SELECT * FROM invoke.entrevista_prueba WHERE link_id = %s ORDER BY id", (lid,)))
    from invoke.servicios import exportacion
    assert columnas[:len(exportacion.COLUMNAS_FIJAS)] == exportacion.COLUMNAS_FIJAS
    assert {"EDAD", "BARRIO", "CIUDAD", "link", "estado", f"guia.{z}", f"guia.{ed}"} <= set(columnas)
    assert [f["origen"] for f in filas] == ["prueba", "prueba"] and filas[0][f"guia.{z}"] == "mvd" and filas[0]["estado"] == "completa"
    for formato in ("csv", "xlsx", "sav"):
        estado, contenido = _pedir(u.uid, "GET", f"/api/links-prueba/{lid}/exportar", query={"formato": formato})
        assert estado == 200 and contenido
    # Duplicar: la misma foto, otra guía fijada y otro token.
    d = _pedir(u.uid, "POST", f"/api/links-prueba/{lid}/duplicar", {"nombre": "Interior", "guia_fija": {z: "int"}})[1]
    assert d["token"] != token and d["link"]["revision"] == r["link"]["revision"] and d["link"]["duplicado_de"] == lid
    assert _publico("/api/prueba/empezar", {"token": d["token"], "guia": {}})[1]["guia"] == {z: "int"}
    # Borrar las entrevistas: no son hechos.
    assert _pedir(u.uid, "DELETE", f"/api/links-prueba/{lid}/entrevistas")[1] == {"borradas": 2}


# ═══════════════════════════ C57 ═══════════════════════════

from invoke.servicios import latidos, observabilidad  # noqa: E402


def _latir(cur, servicio, datos=None, hace_s=0, instancia="i1"):
    """Un latido escrito por la función (como lo hace cada servicio) y, si hace falta, envejecido a
    mano: la aplicación no puede tocar la tabla, así que se cambia de rol solo para eso."""
    cur.execute("SELECT invoke.latir_servicio(%s, %s, 'rev-1', %s::jsonb)", (servicio, instancia, json.dumps(datos or {})))
    if hace_s:
        cur.execute("RESET ROLE")
        cur.execute("""UPDATE invoke.latido_servicio SET visto_en = clock_timestamp() - make_interval(secs => %s)
                       WHERE servicio = %s AND instancia = %s""", (hace_s, servicio, instancia))
        cur.execute("SET ROLE invoke_app")


def _sistema_sano(cur):
    _latir(cur, "ari", {"asterisk": True, "tronco": "online"})
    _latir(cur, "pacer", {"estudios": 0})
    _latir(cur, "sala", {"puestos": 0})


def test_r57_1_el_latido_se_pisa_y_la_aplicacion_no_escribe(cur):
    _latir(cur, "pacer", {"estudios": 1})
    _latir(cur, "pacer", {"estudios": 2})
    filas = db.todos(cur, "SELECT * FROM invoke.latido_servicio WHERE servicio = 'pacer'")
    assert len(filas) == 1 and filas[0]["datos"] == {"estudios": 2}
    with pytest.raises(Exception, match="permission denied"):
        with cur.connection.transaction():
            cur.execute("UPDATE invoke.latido_servicio SET datos = '{}'")
    with pytest.raises(Exception, match="servicio_check"):
        with cur.connection.transaction():
            cur.execute("SELECT invoke.latir_servicio('otro', 'x', NULL, '{}')")


def test_r57_1_latir_no_rompe_al_servicio(monkeypatch):
    """Si la base no responde, el latido se pierde pero el servicio sigue."""
    def falla():
        raise RuntimeError("sin base")
    monkeypatch.setattr(db, "transaccion", falla)
    latidos.latir("pacer", {"estudios": 0})


def test_r57_2_salud_200_y_503_sin_nombrar_nada(monkeypatch, cur):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    _sistema_sano(cur)
    r = api.despachar(Peticion("GET", "/api/salud/sistema", {}, b"", {}))
    assert (r.estado, r.cuerpo) == (200, b"ok")
    # El pacer latió hace 4 minutos: degradado.
    _latir(cur, "pacer", {"estudios": 0}, hace_s=240)
    r = api.despachar(Peticion("GET", "/api/salud/sistema", {}, b"", {}))
    assert (r.estado, r.cuerpo) == (503, b"degradado")
    assert r.tipo.startswith("text/plain")
    # Sin sesión, la respuesta no nombra servicios, versiones ni IP.
    assert all(x not in r.cuerpo for x in (b"pacer", b"ari", b"rev-1", b"i1"))


def test_r57_2_ari_sin_asterisk_es_degradado_y_descargas_no_cuenta(cur):
    _sistema_sano(cur)
    assert observabilidad.salud(cur)
    _latir(cur, "descargas", {"fase": "termino", "resultado": "error"}, hace_s=86400)
    assert observabilidad.salud(cur)
    _latir(cur, "ari", {"asterisk": False})
    assert not observabilidad.salud(cur)


def test_r57_4_solo_administrador(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    sup = esc.usuario("Sup", roles=("supervisor",))
    estado, _ = _pedir(sup.uid, "GET", "/api/observabilidad")
    assert estado == 403
    estado, cuerpo = _pedir(_admin(esc).uid, "GET", "/api/observabilidad")
    assert estado == 200
    assert set(cuerpo) >= {"general", "servicios", "base", "telefonia", "calidad"}


def test_r57_4_un_servicio_en_rojo_pinta_la_pantalla_y_dice_cual(cur):
    _sistema_sano(cur)
    _latir(cur, "sala", {"puestos": 3}, hace_s=600)
    e = observabilidad.estado(cur)
    assert e["servicios"]["semaforo"] == "rojo"
    assert e["general"]["semaforo"] == "rojo"
    assert any("sala" in m for m in e["general"]["motivos"])
    # Una instancia vieja con reemplazo no pinta: Cloud Run la apagó.
    _latir(cur, "sala", {"puestos": 3}, instancia="i2")
    e = observabilidad.estado(cur)
    sala = next(s for s in e["servicios"]["servicios"] if s["servicio"] == "sala")
    assert sala["semaforo"] == "verde"
    assert [i["reemplazada"] for i in sala["instancias"]] == [False, True]


def test_r57_4_semaforos():
    o = observabilidad
    assert [o.semaforo_latido(s) for s in (5, 59.9, 60, 180, 181, None)] == \
        ["verde", "verde", "amarillo", "amarillo", "rojo", "rojo"]
    ari = [{"segundos": 10, "datos": {"asterisk": True, "tronco": "offline"}}]
    assert o.semaforo_servicio("ari", ari)[0] == "rojo"
    ari[0]["datos"]["tronco"] = None           # el endpoint sin estado: no pinta
    assert o.semaforo_servicio("ari", ari) == ("verde", None)
    assert o.semaforo_servicio("pacer", []) == ("rojo", "nunca latió")
    assert o.semaforo_servicio("descargas", [])[0] == "gris"
    assert o.semaforo_base({"uso_conexiones": 0.95})[0] == "rojo"
    assert o.semaforo_base({"uso_conexiones": 0.5, "largas": [{"servicio": "invoke-api"}]})[0] == "amarillo"
    assert o.semaforo_telefonia({"originadas": 9, "fallas_tronco": 9}, {})[0] == "verde"   # poca muestra
    assert o.semaforo_telefonia({"originadas": 20, "fallas_tronco": 4}, {})[0] == "rojo"
    assert o.semaforo_telefonia({"originadas": 20, "fallas_tronco": 0}, {"abandono": 0.05})[0] == "amarillo"
    vacio = {"hora": {"muestras": 0, "degradadas": 0}}
    assert o.semaforo_calidad({"Puesto": vacio, "Tronco": vacio})[0] == "gris"
    assert o.semaforo_calidad({"Puesto": {"hora": {"muestras": 10, "degradadas": 2}}, "Tronco": vacio})[0] == "rojo"
    assert o.general({"a": {"semaforo": "verde", "motivos": []}, "b": {"semaforo": "gris", "motivos": []}}) == \
        {"semaforo": "verde", "motivos": []}


def test_r57_7_dias_al_80():
    import datetime as dt
    h = [{"dia": dt.date(2026, 1, 1), "tamano": 10 * 1024 ** 3}, {"dia": dt.date(2026, 1, 11), "tamano": 11 * 1024 ** 3}]
    assert observabilidad.dias_al_80(h, 20 * 1024 ** 3) == 50     # faltan 5 GB a 0,1 GB por día
    assert observabilidad.dias_al_80(h, None) is None
    assert observabilidad.dias_al_80(h[:1], 20 * 1024 ** 3) is None


def test_r57_4_base_la_ve_la_aplicacion(cur):
    """P-C57c: invoke_app ve tamaño, tablas y las conexiones de todos los servicios por la función."""
    cur.execute("SELECT current_user AS u")
    assert cur.fetchone()["u"] == "invoke_app"
    b = db.uno(cur, "SELECT invoke.estado_base() AS b")["b"]
    assert b["tamano"] > 0 and b["maximo"] > 0 and len(b["tablas"]) == 10
    assert sum(c["n"] for c in b["conexiones"]) >= 1
    cur.execute("SELECT invoke.medir_base()")
    cur.execute("SELECT invoke.medir_base()")                      # una por día
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.medicion_base")["n"] == 1


def test_r57_4_telefonia_de_todo_el_sistema(cur, esc):
    antes = observabilidad.estado(cur)["telefonia"]["hoy"]
    e1, e2 = esc.estudio(), esc.estudio()
    u = esc.usuario("Ana")
    for e in (e1, e2):
        _asignar(cur, u, e)
    esc.sesion(u, e1)
    c = esc.caso(e1)
    db.evento(cur, "caso_asignado", caso_id=c["id"], participante_id=u.participante_id)
    lid = esc.intento(u, c, 4, 7, motivo="cortó")                  # conectada, causa 16
    db.evento(cur, "llamada_atendida", caso_id=c["id"], llamada_id=lid, participante_id=u.participante_id)
    # Una que el tronco rechaza por congestión (34), en el otro estudio.
    esc.sesion(u, e2)
    c2 = esc.caso(e2)
    db.evento(cur, "caso_asignado", caso_id=c2["id"], participante_id=u.participante_id)
    r = estacion.llamar(cur, u, {"caso_id": c2["id"], "telefono_id": c2.get("telefono_id") or c2["telefonos"][0]["id"]})
    db.evento(cur, "llamada_finalizada", caso_id=c2["id"], llamada_id=r["llamada_id"],
              participante_id=u.participante_id, datos={"causa": 34})
    t = observabilidad.estado(cur)["telefonia"]
    hoy = t["hoy"]
    assert hoy["originadas"] - antes["originadas"] == 2
    assert hoy["atendidas"] - antes["atendidas"] == 1
    assert hoy["fallas_tronco"] - antes["fallas_tronco"] == 1
    assert {"causa": 34, "etiqueta": "Sin circuito disponible", "n": 1} in hoy["fallas_por_causa"]
    assert t["hora"]["originadas"] >= 2


def test_r57_5_calidad_del_tronco_inmutable_y_sin_dato(cur):
    lid = str(uuid.uuid4())
    cur.execute("""INSERT INTO invoke.calidad_tronco (llamada_id, muestras, rx_jitter_ms, rx_perdida_pct)
                   VALUES (%s, 3, 45, 0.5)""", (lid,))
    with pytest.raises(Exception):
        with cur.connection.transaction():
            cur.execute("UPDATE invoke.calidad_tronco SET muestras = 4 WHERE llamada_id = %s", (lid,))
    q = observabilidad.estado(cur)["calidad"]
    tr = q["tronco"]["hora"]
    assert tr["muestras"] >= 1 and tr["degradadas"] >= 1          # jitter 45 > 30
    # Sin RTCP no hay RTT ni transmisión: «sin dato» (None), no 0.
    if tr["muestras"] == 1:
        assert tr["rtt_p50"] is None and q["tronco"]["hoy"]["tx_jitter_p50"] is None
