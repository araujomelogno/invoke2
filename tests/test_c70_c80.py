"""C70 a C80 (specs/INVOKE 2 — C70 a C80 editor de cuestionarios, lista negra y diccionario.md).

Un test por criterio de aceptación, con el número del requisito. Lo que es regla vive en la base
(migraciones 0035 a 0037); los servicios le preguntan. Lo que es de pantalla (C70, C71, C76, C79 y la
parte web del resto) está en tests/js/c70_c80.test.mjs. C74 y C75 cambian los motores gemelos: su
batería compartida está en tests/compartidos/ y acá van los casos del lado Python.
"""
import json

import psycopg
import pytest

from invoke import api, db
from invoke.dominio.cuestionario import Motor, pantallas_que_pueden_quedar_vacias
from invoke.dominio.simulador import simular
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion, lista_negra


@pytest.fixture
def auth_dev(monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")


def _pedir(metodo, ruta, uid, cuerpo=None, query=None):
    r = api.despachar(Peticion(metodo, ruta, query or {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo)


def _falla(cur, excepcion, match):
    """Un error esperado, en un savepoint: la transacción del test sigue viva."""
    class _Ctx:
        def __enter__(self):
            self.sp = cur.connection.transaction()
            self.sp.__enter__()
            self.r = pytest.raises(excepcion, match=match)
            self.r.__enter__()
            return self

        def __exit__(self, *exc):
            ok = self.r.__exit__(*exc)
            self.sp.__exit__(psycopg.Rollback, psycopg.Rollback(), None)
            return ok
    return _Ctx()


def _sup(esc):
    return esc.usuario("Sup", roles=("supervisor",))


def _admin(esc):
    return esc.usuario("Adm", roles=("administrador",))


# ───────────────────────────── C75 ─────────────────────────────

def _def_vacias():
    return {"id": "v", "bloques": [{"id": "B", "pantallas": [
        {"id": "P1", "preguntas": [{"id": "F", "tipo": "simple", "texto": "F", "opciones": [{"codigo": "1", "texto": "uno"},
                                                                                              {"codigo": "2", "texto": "dos"}]}]},
        {"id": "P2", "preguntas": [{"id": "X", "tipo": "texto", "texto": "X", "obligatoria": False,
                                    "mostrar_si": {"op": "==", "args": [{"var": "F"}, "1"]}}],
         "siguiente": [{"ir_a": "P4"}]},
        {"id": "P3", "texto": "Solo texto", "preguntas": []},
        {"id": "P4", "preguntas": [{"id": "Y", "tipo": "texto", "texto": "Y", "obligatoria": False}]},
    ]}]}


def test_r75_1_una_pantalla_sin_preguntas_visibles_no_se_muestra_ni_corre_sus_reglas():
    m = Motor(_def_vacias())
    vis = [p for p in ("P1", "P2", "P3", "P4") if m.pantalla_visible(p, {"F": "2"})]
    assert vis == ["P1", "P3", "P4"], "R75.1 y R75.2: P2 queda vacía; P3, de solo texto, se muestra"
    assert m.pantalla_visible("P2", {"F": "1"})


def test_r75_6_el_aviso_lista_las_pantallas_que_pueden_quedar_vacias():
    r = pantallas_que_pueden_quedar_vacias(_def_vacias())
    assert r == [{"bloque": "B", "pantalla": "P2", "con_reglas": True}]


# ───────────────────────────── C74 ─────────────────────────────

def test_r74_el_simulador_no_responde_las_marcadas():
    d = {"id": "s", "bloques": [{"id": "B", "pantallas": [{"id": "P", "preguntas": [
        {"id": "A", "tipo": "texto", "texto": "A", "obligatoria": False, "no_simular": True},
        {"id": "B1", "tipo": "numero", "texto": "B", "minimo": 0, "maximo": 9}]}]}],
        "fin": {"disposicion": 3}}
    r = simular(d, 8, semilla=3)
    assert all("A" not in e["respuestas"] for e in r["entrevistas"])
    assert all("B1" in e["respuestas"] for e in r["entrevistas"])


# ───────────────────────────── C77 ─────────────────────────────

def _con_caso(cur, esc, numero="099 777 001"):
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    c = esc.caso(e, telefono=numero)
    caso = estacion.siguiente_caso(cur, a)
    assert caso["id"] == c["id"]
    return e, a, c


def _motivo(cur):
    return db.uno(cur, "SELECT id, nombre FROM invoke.motivo_lista_negra WHERE activo ORDER BY id LIMIT 1")


def _en_lista(cur, numero):
    return db.uno(cur, "SELECT * FROM invoke.lista_negra WHERE numero_normalizado = invoke.normalizar_telefono(%s)", (numero,))


def test_r77_1_y_r77_2_reportar_no_bloquea_y_el_numero_puede_salir(cur, esc):
    e, a, c = _con_caso(cur, esc)
    r = lista_negra.reportar(cur, a, c["id"], {"telefono_id": c["telefono_id"], "motivo_id": _motivo(cur)["id"]})
    assert r["ok"]
    assert _en_lista(cur, c["numero"]) is None
    p = lista_negra.pendientes(cur)
    assert p["numeros"] == 1 and p["grupos"][0]["motivo"] == _motivo(cur)["nombre"]
    # El mismo número en otro caso y otro estudio sigue saliendo.
    e2 = esc.estudio()
    b = esc.usuario()
    esc.sesion(b, e2)
    c2 = esc.caso(e2, telefono="+598 99777001")
    assert estacion.siguiente_caso(cur, b)["id"] == c2["id"]


def test_r77_1_el_reporte_lo_valida_la_base(cur, esc):
    e, a, c = _con_caso(cur, esc)
    m = _motivo(cur)
    # Un número que no es del caso.
    with _falla(cur, psycopg.errors.RaiseException, "no es de este caso"):
        db.evento(cur, "lista_negra_reporte", estudio_id=e["id"], caso_id=c["id"], participante_id=a.participante_id,
                  autor=a.uid, datos={"numero": "099 000 111", "motivo_id": m["id"]})
    # Un motivo dado de baja, o que no existe: no hay texto libre.
    otro = lista_negra.crear_motivo(cur, "Motivo de prueba", "sistema")
    lista_negra.baja_motivo(cur, otro["id"], "sistema")
    for mid in (otro["id"], 999999):
        with _falla(cur, psycopg.errors.RaiseException, "motivo"):
            db.evento(cur, "lista_negra_reporte", estudio_id=e["id"], caso_id=c["id"], participante_id=a.participante_id,
                      autor=a.uid, datos={"numero": c["numero"], "motivo_id": mid})
    # Desde el puesto: solo el caso propio.
    b = esc.usuario()
    with _falla(cur, ErrorHttp, "no está asignado"):
        lista_negra.reportar(cur, b, c["id"], {"telefono_id": c["telefono_id"], "motivo_id": m["id"]})


def test_r77_3_y_r77_4_diez_validados_juntos_quedan_bloqueados_con_su_evento(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    sup = _sup(esc)
    m = _motivo(cur)
    numeros = []
    for i in range(10):
        c = esc.caso(e, telefono=f"099 55{i:04d}")
        db.evento(cur, "lista_negra_reporte", estudio_id=e["id"], caso_id=c["id"], participante_id=a.participante_id,
                  autor=a.uid, datos={"numero": c["numero"], "motivo_id": m["id"]})
        numeros.append(db.uno(cur, "SELECT numero_normalizado FROM invoke.telefono WHERE id = %s", (c["telefono_id"],))["numero_normalizado"])
    assert lista_negra.resolver(cur, sup, "validar", numeros)["numeros"] == 10
    for n in numeros:
        assert _en_lista(cur, n)["origen"] == "reporte"
    ev = db.todos(cur, "SELECT * FROM invoke.evento WHERE tipo = 'lista_negra_validada' AND autor = %s", (sup.uid,))
    assert len(ev) == 10 and all(len(x["datos"]["reportes"]) == 1 for x in ev)
    assert lista_negra.pendientes(cur)["numeros"] == 0
    # Nadie disca esos casos, en ningún estudio.
    assert estacion.siguiente_caso(cur, a) is None


def test_r77_4_validado_no_se_disca_y_la_clasificacion_manual_dice_lista_negra(cur, esc):
    e, a, c = _con_caso(cur, esc)
    sup = _sup(esc)
    lista_negra.reportar(cur, a, c["id"], {"telefono_id": c["telefono_id"], "motivo_id": _motivo(cur)["id"]})
    lista_negra.resolver(cur, sup, "validar", [c["numero"]])
    e2 = esc.estudio()
    b = esc.usuario()
    esc.sesion(b, e2)
    esc.caso(e2, telefono="+598 99 777 001")
    assert estacion.siguiente_caso(cur, b) is None
    assert estacion.clasificar_numero(cur, b, "099777001", None)["situacion"] == "lista_negra"


def test_r77_3_descartar_deja_rastro_y_no_bloquea(cur, esc):
    e, a, c = _con_caso(cur, esc)
    sup = _sup(esc)
    lista_negra.reportar(cur, a, c["id"], {"telefono_id": c["telefono_id"], "motivo_id": _motivo(cur)["id"]})
    lista_negra.resolver(cur, sup, "descartar", [c["numero"]], nota="es el número correcto")
    assert _en_lista(cur, c["numero"]) is None
    h = lista_negra.historial(cur, c["numero"])
    assert [x["tipo"] for x in h] == ["lista_negra_reporte", "lista_negra_descartada"]
    assert h[1]["autor"] == sup.uid
    # Sin pendientes, no hay nada que validar.
    with _falla(cur, psycopg.errors.RaiseException, "reportes pendientes"):
        lista_negra.resolver(cur, sup, "validar", [c["numero"]])


def test_r77_5_la_baja_vuelve_a_discar_y_queda_el_evento_con_su_autor(cur, esc):
    e, a, c = _con_caso(cur, esc)
    sup = _sup(esc)
    lista_negra.reportar(cur, a, c["id"], {"telefono_id": c["telefono_id"], "motivo_id": _motivo(cur)["id"]})
    lista_negra.resolver(cur, sup, "validar", [c["numero"]])
    assert _en_lista(cur, c["numero"])
    lista_negra.baja(cur, sup, c["numero"], "lo pidió el cliente")
    assert _en_lista(cur, c["numero"]) is None
    b = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'lista_negra_baja' ORDER BY id DESC LIMIT 1")
    assert b["autor"] == sup.uid and b["datos"]["nota"] == "lo pidió el cliente"
    # La baja de un número que no está, no.
    with _falla(cur, psycopg.errors.RaiseException, "no está en la lista negra"):
        lista_negra.baja(cur, sup, c["numero"])
    # Y el número vuelve a salir.
    e2 = esc.estudio()
    x = esc.usuario()
    esc.sesion(x, e2)
    c2 = esc.caso(e2, telefono=c["numero"])
    assert estacion.siguiente_caso(cur, x)["id"] == c2["id"]


def test_r77_7_la_baja_alcanza_a_la_de_no_volver_a_llamar(cur, esc):
    e, a, c = _con_caso(cur, esc)
    esc.intento(a, c, 5)
    assert _en_lista(cur, c["numero"])["origen"] == "disposicion"
    sup = _sup(esc)
    lista_negra.baja(cur, sup, c["numero"])
    assert _en_lista(cur, c["numero"]) is None
    e2 = esc.estudio()
    b = esc.usuario()
    esc.sesion(b, e2)
    c2 = esc.caso(e2, telefono=c["numero"])
    assert estacion.siguiente_caso(cur, b)["id"] == c2["id"]
    assert [x["tipo"] for x in lista_negra.historial(cur, c["numero"])] == ["no_volver_a_llamar", "lista_negra_baja"]


def test_r77_6_la_tabla_se_reconstruye_igual_desde_los_eventos(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    sup = _sup(esc)
    m = _motivo(cur)
    casos = [esc.caso(e, telefono=f"099 66{i:04d}") for i in range(4)]
    for c in casos[:3]:
        db.evento(cur, "lista_negra_reporte", estudio_id=e["id"], caso_id=c["id"], participante_id=a.participante_id,
                  autor=a.uid, datos={"numero": c["numero"], "motivo_id": m["id"]})
    lista_negra.resolver(cur, sup, "validar", [casos[0]["numero"], casos[1]["numero"]])
    lista_negra.resolver(cur, sup, "descartar", [casos[2]["numero"]])
    lista_negra.baja(cur, sup, casos[1]["numero"])
    caso = estacion.siguiente_caso(cur, a)
    esc.intento(a, caso, 5)
    antes = db.todos(cur, "SELECT * FROM invoke.lista_negra ORDER BY numero_normalizado")
    assert len(antes) == 2
    cur.execute("RESET ROLE")
    cur.execute("SELECT invoke.reconstruir_lista_negra()")
    cur.execute("SET ROLE invoke_app")
    assert db.todos(cur, "SELECT * FROM invoke.lista_negra ORDER BY numero_normalizado") == antes


def test_r77_6_la_aplicacion_no_escribe_la_tabla(cur, esc):
    with _falla(cur, psycopg.errors.InsufficientPrivilege, None):
        cur.execute("INSERT INTO invoke.lista_negra (numero_normalizado) VALUES ('099123456')")


def test_r77_8_el_historial_dice_quien_cuando_y_por_que(cur, esc):
    e, a, c = _con_caso(cur, esc)
    sup = _sup(esc)
    m = _motivo(cur)
    lista_negra.reportar(cur, a, c["id"], {"telefono_id": c["telefono_id"], "motivo_id": m["id"]})
    lista_negra.resolver(cur, sup, "validar", [c["numero"]])
    lista_negra.baja(cur, sup, c["numero"])
    h = lista_negra.historial(cur, "+598 99 777 001")
    assert [x["tipo"] for x in h] == ["lista_negra_reporte", "lista_negra_validada", "lista_negra_baja"]
    assert h[0]["motivo"] == m["nombre"] and h[0]["autor"] == a.uid and h[0]["caso_id"] == c["id"]
    assert all(x["ocurrido_en"] for x in h)


def test_r77_10_el_catalogo_se_administra_y_la_baja_no_toca_los_reportes(cur, esc):
    e, a, c = _con_caso(cur, esc)
    adm = _admin(esc)
    nuevo = lista_negra.crear_motivo(cur, "  Insulta al encuestador ", adm.uid)
    assert nuevo["nombre"] == "Insulta al encuestador"
    with _falla(cur, ErrorHttp, "ya hay"):
        lista_negra.crear_motivo(cur, "insulta al encuestador", adm.uid)
    lista_negra.reportar(cur, a, c["id"], {"telefono_id": c["telefono_id"], "motivo_id": nuevo["id"]})
    lista_negra.baja_motivo(cur, nuevo["id"], adm.uid)
    assert nuevo["id"] not in {x["id"] for x in lista_negra.motivos(cur)}
    todos = {x["id"]: x for x in lista_negra.motivos(cur, todos=True)}
    assert todos[nuevo["id"]]["reportes"] == 1 and not todos[nuevo["id"]]["activo"]
    # El reporte sigue pendiente, con el nombre del motivo.
    assert lista_negra.pendientes(cur)["grupos"][0]["motivo"] == "Insulta al encuestador"
    # No se renombra ni se reactiva.
    with _falla(cur, psycopg.errors.RaiseException, "no se renombra"):
        cur.execute("UPDATE invoke.motivo_lista_negra SET nombre = 'otro' WHERE id = %s", (nuevo["id"],))


def test_r77_rutas_por_rol(cur, esc, auth_dev):
    e, a, c = _con_caso(cur, esc)
    sup, adm = _sup(esc), _admin(esc)
    m = _motivo(cur)
    assert _pedir("GET", "/api/lista-negra/motivos", a.uid)[0] == 200
    assert _pedir("POST", "/api/lista-negra/motivos", sup.uid, {"nombre": "x"})[0] == 403
    assert _pedir("POST", "/api/lista-negra/motivos", adm.uid, {"nombre": "Otro motivo"})[0] == 200
    s, r = _pedir("POST", f"/api/estacion/casos/{c['id']}/lista-negra", a.uid, {"telefono_id": c["telefono_id"], "motivo_id": m["id"]})
    assert s == 200 and r["ok"], r
    assert _pedir("GET", "/api/supervision/lista-negra/pendientes", a.uid)[0] == 403
    s, r = _pedir("GET", "/api/supervision/lista-negra/pendientes", sup.uid)
    assert s == 200 and r["numeros"] == 1
    s, r = _pedir("POST", "/api/supervision/lista-negra/resolver", sup.uid, {"accion": "validar", "numeros": [c["numero"]]})
    assert s == 200, r
    s, r = _pedir("GET", "/api/supervision/lista-negra", sup.uid, query={"buscar": "777"})
    assert s == 200 and len(r["filas"]) == 1 and r["filas"][0]["motivo"] == m["nombre"]
    assert _pedir("POST", "/api/supervision/lista-negra/baja", sup.uid, {"numero": c["numero"]})[0] == 200
    s, r = _pedir("GET", "/api/supervision/lista-negra/historial", sup.uid, query={"numero": c["numero"]})
    assert s == 200 and len(r) == 3


# ───────────────────────────── C80 ─────────────────────────────

from invoke.servicios import diccionario, estudios, reportes, supervision  # noqa: E402


def _ofrecidas(cur, e):
    return {d["codigo"] for d in estudios.catalogo(cur, e["id"])["encuesta"]}


def _cambiar(cur, adm, tabla, codigo, **cambios):
    return diccionario.editar(cur, adm, {"tabla": tabla, "codigo": codigo, "cambios": cambios})


def test_r80_10_la_version_2_no_tiene_los_extendidos_13_a_17_y_los_estudios_nuevos_la_usan(cur, esc):
    v = {x["version"]: x for x in diccionario.versiones(cur)}
    assert v[2]["basada_en"] == 1 and v[2]["publicada_por"] == "migracion_0037"
    # C108 (R108.1): la vigente es la 3, basada en la 2, y los estudios nuevos la usan; la 2 sigue sin 13 a 17.
    assert v[3]["vigente"] and v[3]["basada_en"] == 2 and v[3]["publicada_por"] == "migracion_0053"
    assert not db.todos(cur, """SELECT 1 FROM invoke.disposicion_encuesta
                                WHERE version_diccionario = 2 AND codigo BETWEEN 13 AND 17""")
    e = esc.estudio()
    assert e["version_diccionario"] == 3
    assert _ofrecidas(cur, e) & {13, 14, 15, 16, 17} == set() and 18 in _ofrecidas(cur, e)


def test_r80_1_y_r80_2_publicar_sin_una_disposicion_no_mueve_a_los_estudios_activos(cur, esc):
    adm = _admin(esc)
    viejo = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, viejo)
    esc.caso(viejo)
    caso = estacion.siguiente_caso(cur, a)
    esc.intento(a, caso, 4, 50, motivo="no aplica")
    antes = {k: v for k, v in reportes.ficha_tecnica(cur, viejo["id"]).items() if k != "hasta"}
    diccionario.clonar(cur, adm)
    _cambiar(cur, adm, "encuesta", 50, incluida=False)
    v = diccionario.publicar(cur, adm, "Baja de la 50 No aplica")["version"]
    assert v == 4   # la 3 es la de C108
    # El estudio activo conserva su versión, con la 50, y sus reportes dan lo mismo.
    assert db.uno(cur, "SELECT version_diccionario FROM invoke.estudio WHERE id = %s", (viejo["id"],))["version_diccionario"] == 3
    assert 50 in _ofrecidas(cur, viejo)
    assert {k: v for k, v in reportes.ficha_tecnica(cur, viejo["id"]).items() if k != "hasta"} == antes
    # Uno creado después usa la versión nueva y no la ofrece.
    nuevo = esc.estudio()
    assert nuevo["version_diccionario"] == 4 and 50 not in _ofrecidas(cur, nuevo)
    # R80.9: quién y cuándo.
    pub = next(x for x in diccionario.versiones(cur) if x["version"] == 4)
    assert pub["publicada_por"] == adm.nombre and pub["publicada_en"] and pub["motivo"] == "Baja de la 50 No aplica"
    assert diccionario.borrador(cur) is None


def test_r80_5_sin_la_4_no_se_publica_y_dice_cual_falta(cur, esc):
    adm = _admin(esc)
    diccionario.clonar(cur, adm)
    b = _cambiar(cur, adm, "telefono", 4, incluida=False)
    _cambiar(cur, adm, "encuesta", 7, incluida=False)
    b = diccionario.borrador(cur)
    assert any("teléfono 4 «Contesta»" in x for x in b["problemas"])
    assert any("encuesta 7 «Interrumpida»" in x for x in b["problemas"])
    with _falla(cur, psycopg.errors.RaiseException, "teléfono 4 «Contesta»: no se puede sacar porque es la única que habilita la encuesta"):
        diccionario.publicar(cur, adm, "x")


def test_r80_3_el_comportamiento_es_uno_de_los_cuatro(cur, esc):
    adm = _admin(esc)
    diccionario.clonar(cur, adm)
    _cambiar(cur, adm, "encuesta", 21, comportamiento=99)
    b = diccionario.borrador(cur)
    assert any("comportamiento que no existe (99)" in x for x in b["problemas"])
    assert [c["codigo"] for c in diccionario.comportamientos(cur)] == [10, 20, 21, 22]
    _cambiar(cur, adm, "encuesta", 21, comportamiento=21)
    _cambiar(cur, adm, "encuesta", 8, comportamiento=22)
    assert any("8 «No cumple condición» no puede ser 22" in x for x in diccionario.borrador(cur)["problemas"])
    _cambiar(cur, adm, "encuesta", 8, comportamiento=21)
    _cambiar(cur, adm, "telefono", 6, comportamiento=10)
    assert any("teléfono 6 «No contesta» no puede ser 10" in x for x in diccionario.borrador(cur)["problemas"])
    _cambiar(cur, adm, "telefono", 6, comportamiento=20)
    assert diccionario.borrador(cur)["problemas"] == []
    # Lo que el código interpreta no se cambia desde la pantalla.
    with _falla(cur, ErrorHttp, "no se cambia"):
        _cambiar(cur, adm, "encuesta", 3, efecto_caso="reabrir")


def test_r80_6_el_cambio_de_simbolo_se_avisa(cur, esc):
    adm = _admin(esc)
    diccionario.clonar(cur, adm)
    b = _cambiar(cur, adm, "encuesta", 21, simbolo="R")
    assert any("cambia de símbolo de cálculo (NE → R)" in x and "documento de fórmulas" in x for x in b["avisos"])
    assert b["problemas"] == []
    b = _cambiar(cur, adm, "encuesta", 21, simbolo="X")
    assert any("símbolo de cálculo que no existe (X)" in x for x in b["problemas"])


def test_r80_8_una_version_publicada_no_se_edita(cur, esc):
    cur.execute("RESET ROLE")
    with _falla(cur, psycopg.errors.RaiseException, "no se edita"):
        cur.execute("UPDATE invoke.disposicion_encuesta SET etiqueta = 'otra' WHERE version_diccionario = 2 AND codigo = 21")
    with _falla(cur, psycopg.errors.RaiseException, "no se edita"):
        cur.execute("DELETE FROM invoke.disposicion_telefono WHERE version_diccionario = 1 AND codigo = 9")
    cur.execute("SET ROLE invoke_app")
    with _falla(cur, psycopg.errors.InsufficientPrivilege, None):
        cur.execute("UPDATE invoke.disposicion_encuesta SET etiqueta = 'otra' WHERE version_diccionario = 2 AND codigo = 21")
    # Un borrador por vez; la corrección se hace clonando.
    adm = _admin(esc)
    diccionario.clonar(cur, adm)
    with _falla(cur, psycopg.errors.RaiseException, "ya hay un borrador"):
        diccionario.clonar(cur, adm)


def test_r80_10_el_caso_sin_telefono_discable_se_cierra_con_la_20(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    esc.caso(e)
    sup = _sup(esc)
    caso = estacion.siguiente_caso(cur, a)
    # Fuera de la lista, no.
    with _falla(cur, psycopg.errors.RaiseException, "no está en la lista"):
        supervision.cerrar_no_discable(cur, sup, caso["id"], "x")
    estacion.saltar_caso(cur, a, caso["id"], estacion.NO_DISCABLE)
    with _falla(cur, psycopg.errors.RaiseException, "se cierra con la 20"):
        db.evento(cur, "disposicion_encuesta", caso_id=caso["id"], autor=sup.uid, datos={"codigo": 8, "origen": "no_discable", "motivo": "x"})
    supervision.cerrar_no_discable(cur, sup, caso["id"], "el número no existe")
    assert esc.caso_estado(caso["id"])["estado"] == "cerrado"
    assert esc.caso_estado(caso["id"])["ultima_disp_enc"] == 20


def test_r80_7_supervision_mira_y_no_publica(cur, esc, auth_dev):
    sup, adm = _sup(esc), _admin(esc)
    inv = esc.usuario("Inv", roles=("investigador",))
    for u in (sup, inv, adm):
        s, r = _pedir("GET", "/api/diccionario", u.uid)
        assert s == 200 and r["vigente"]["version"] == 3   # C108: la 3
    for u in (sup, inv):
        assert _pedir("POST", "/api/diccionario/borrador", u.uid, {})[0] == 403
        assert _pedir("POST", "/api/diccionario/borrador/publicar", u.uid, {"motivo": "x"})[0] == 403
    s, r = _pedir("POST", "/api/diccionario/borrador", adm.uid, {})
    assert s == 200 and r["basada_en"] == 3
    s, r = _pedir("PATCH", "/api/diccionario/borrador", adm.uid, {"tabla": "telefono", "codigo": 4, "cambios": {"incluida": False},
                                                                  "revision": r["revision"]})
    assert s == 200
    s, r = _pedir("POST", "/api/diccionario/borrador/publicar", adm.uid, {"motivo": "sin la 4"})
    assert s == 409 and "Falta la disposición de teléfono 4" in r["error"], r
    assert _pedir("DELETE", "/api/diccionario/borrador", adm.uid)[0] == 200


# ───────────────────────────── C70 ─────────────────────────────

from invoke.servicios import cuestionarios, libreria, pruebas  # noqa: E402
from tests.datos import CUESTIONARIO_MINIMO  # noqa: E402


def _invest(esc):
    return esc.usuario("Inv", roles=("investigador",))


def test_r70_1_y_r70_2_buscar_por_codigo_nombre_o_cliente_con_tope(cur, esc):
    e = esc.estudio(codigo="ZQX901", cliente="Intendencia de Canelones")
    for _ in range(25):
        esc.estudio()
    assert [x["id"] for x in estudios.buscar(cur, "zqx9")["estudios"]] == [e["id"]]
    assert e["id"] in [x["id"] for x in estudios.buscar(cur, "intendencia de CANELONES")["estudios"]]
    db.uno(cur, "UPDATE invoke.estudio SET nombre = 'Satisfacción Montevideo' WHERE id = %s RETURNING id", (e["id"],))
    assert e["id"] in [x["id"] for x in estudios.buscar(cur, "satisfaccion")["estudios"]], "sin distinguir tildes"
    r = estudios.buscar(cur, "", limite=10)
    assert len(r["estudios"]) == 10 and r["hay_mas"]
    assert "casos" not in r["estudios"][0], "R70.2: sin conteos, para no esperar"


def test_r70_3_sin_texto_los_recientes_de_esa_persona(cur, esc, auth_dev):
    a, b = _invest(esc), _invest(esc)
    e1, e2, e3 = esc.estudio(), esc.estudio(), esc.estudio()
    estudios.presencia(cur, e1["id"], a.uid)
    # Todo pasa en la misma transacción (mismo now()): la apertura de e1 fue antes.
    cur.execute("UPDATE invoke.presencia_editor SET visto_en = now() - interval '1 hour' WHERE estudio_id = %s", (e1["id"],))
    cuestionarios.guardar(cur, e2["id"], CUESTIONARIO_MINIMO, a.uid)
    estudios.presencia(cur, e3["id"], b.uid)
    s, r = _pedir("GET", "/api/editor/estudios", a.uid)
    assert s == 200 and [x["id"] for x in r["recientes"]] == [e2["id"], e1["id"]]
    s, r = _pedir("GET", "/api/editor/estudios", a.uid, query={"q": e3["codigo"]})
    assert r["recientes"] == [] and [x["id"] for x in r["estudios"]] == [e3["id"]]
    assert _pedir("GET", "/api/editor/estudios", esc.usuario().uid)[0] == 403


# ───────────────────────────── C72 ─────────────────────────────

def test_r72_1_y_r72_2_cada_uno_ve_al_otro_y_el_que_se_va_desaparece(cur, esc):
    a, b = _invest(esc), _invest(esc)
    e = esc.estudio()
    assert estudios.presencia(cur, e["id"], a.uid) == []
    otros = estudios.presencia(cur, e["id"], b.uid)
    assert [x["usuario_uid"] for x in otros] == [a.uid] and otros[0]["nombre"] == a.nombre and otros[0]["desde"]
    assert [x["usuario_uid"] for x in estudios.presencia(cur, e["id"], a.uid)] == [b.uid]
    # Cierra la pestaña: deja de figurar.
    estudios.salir_del_editor(cur, e["id"], b.uid)
    assert estudios.presencia(cur, e["id"], a.uid) == []
    # Sin latido, vence solo.
    estudios.presencia(cur, e["id"], b.uid)
    cur.execute("UPDATE invoke.presencia_editor SET visto_en = now() - interval '1 minute' WHERE usuario_uid = %s", (b.uid,))
    assert estudios.presencia(cur, e["id"], a.uid) == []


def test_r72_4_la_presencia_no_escribe_eventos(cur, esc):
    a = _invest(esc)
    e = esc.estudio()
    antes = db.uno(cur, "SELECT max(id) AS m FROM invoke.evento")["m"]
    for _ in range(5):
        estudios.presencia(cur, e["id"], a.uid)
        estudios.salir_del_editor(cur, e["id"], a.uid)
    assert db.uno(cur, "SELECT max(id) AS m FROM invoke.evento")["m"] == antes


def test_r72_3_avisa_y_no_bloquea_el_guardado(cur, esc):
    a, b = _invest(esc), _invest(esc)
    e = esc.estudio()
    estudios.presencia(cur, e["id"], a.uid)
    estudios.presencia(cur, e["id"], b.uid)
    d = CUESTIONARIO_MINIMO
    r = cuestionarios.guardar(cur, e["id"], d, b.uid)
    assert cuestionarios.guardar(cur, e["id"], d, a.uid, revision=r["revision"])["revision"] == r["revision"] + 1
    with _falla(cur, ErrorHttp, "guardó este borrador"):
        cuestionarios.guardar(cur, e["id"], d, b.uid, revision=r["revision"])


# ───────────────────────────── C73 ─────────────────────────────

def test_r73_guardar_una_lista_con_sus_codigos_sin_condiciones(cur, esc):
    inv = _invest(esc)
    opciones = [{"codigo": "11", "texto": "Montevideo"}, {"codigo": "12", "texto": "Canelones", "mostrar_si": {"op": "==", "args": [{"var": "P1"}, "1"]}},
                {"codigo": "99", "texto": "Ns/Nc", "fija": True, "exclusiva": False, "ir_a": "FIN"}]
    e = libreria.guardar(cur, {"nombre": "Departamentos", "tipo": "opciones", "etiquetas": ["geo"],
                               "definicion": {"id": "DEPTO", "opciones": opciones}}, inv.uid)
    assert e["definicion"]["opciones"] == [{"codigo": "11", "texto": "Montevideo"}, {"codigo": "12", "texto": "Canelones"},
                                           {"codigo": "99", "texto": "Ns/Nc", "fija": True}]
    assert "2 opciones tenían condición" in e["aviso"]
    assert [x["id"] for x in libreria.listar(cur, tipo="opciones")] == [e["id"]]
    # R73.5: editar la lista en la librería no toca lo que ya se insertó (es una copia en el borrador).
    libreria.editar(cur, e["id"], {"definicion": {"id": "DEPTO", "opciones": [{"codigo": "1", "texto": "otra"}]}})
    assert libreria.listar(cur, tipo="opciones")[0]["definicion"]["opciones"] == [{"codigo": "1", "texto": "otra"}]
    with _falla(cur, ErrorHttp, "dos veces"):
        libreria.guardar(cur, {"nombre": "x", "tipo": "opciones", "definicion": {"id": "X", "opciones": [{"codigo": "1", "texto": "a"}, {"codigo": "1", "texto": "b"}]}}, inv.uid)


def test_r73_6_los_permisos_de_c41(cur, esc, auth_dev):
    enc, sup, inv = esc.usuario(), _sup(esc), _invest(esc)
    cuerpo = {"nombre": "Sí/No", "tipo": "opciones", "definicion": {"id": "SN", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}}
    assert _pedir("POST", "/api/libreria", sup.uid, cuerpo)[0] == 403
    assert _pedir("POST", "/api/libreria", enc.uid, cuerpo)[0] == 403
    s, r = _pedir("POST", "/api/libreria", inv.uid, cuerpo)
    assert s == 200 and r["tipo"] == "opciones"


# ───────────────────────────── C78 ─────────────────────────────

def test_r78_los_links_del_cuestionario_sin_token_y_uno_nuevo_no_revoca_el_anterior(cur, esc, auth_dev):
    inv = _invest(esc)
    e = esc.estudio()
    d = CUESTIONARIO_MINIMO
    c = cuestionarios.guardar(cur, e["id"], d, inv.uid)
    primero = pruebas.crear(cur, inv, c["id"], {"nombre": "Cliente"})
    s, lista = _pedir("GET", f"/api/cuestionarios/{c['id']}/links-prueba", inv.uid)
    assert s == 200 and [x["estado"] for x in lista] == ["activo"]
    assert "token" not in lista[0] and "token_hash" not in lista[0], "R78.4: el token no se lista"
    s, segundo = _pedir("POST", f"/api/cuestionarios/{c['id']}/links-prueba", inv.uid, {"nombre": "Otro"})
    assert s == 200 and segundo["token"] and segundo["ruta"].endswith(segundo["token"])
    lista = pruebas.listar_cuestionario(cur, c["id"])
    assert [x["estado"] for x in lista] == ["activo", "activo"], "R78.5: el anterior sigue andando"
    assert pruebas.abrir(cur, {"token": primero["token"]})
    pruebas.revocar(cur, inv, primero["link"]["id"])
    with _falla(cur, ErrorHttp, "revocad"):
        pruebas.abrir(cur, {"token": primero["token"]})
