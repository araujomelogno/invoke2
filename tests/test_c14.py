"""C14: un solo armador de condiciones; las cuotas pasan a ser una condición
(specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C14).

El armador (web/js/condiciones.js) se prueba en tests/js/condiciones.test.mjs. Acá, lo que vive en la
base: el evaluador SQL —la tercera implementación del lenguaje— corre la batería compartida, las
tres implementaciones tienen los mismos operadores, y las cuotas cuentan, filtran el pool y cortan
la entrevista con la condición. La migración 0019 se prueba sobre una base recién creada.
"""
import copy
import json
import os
import pathlib
import re
import uuid

import psycopg
import pytest

from invoke import api, db
from invoke.dominio import expresiones as ex
from invoke.dominio.cuestionario import validar_definicion
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import cuestionarios, cuotas, estacion, muestra, propiedades
from tests.datos import CUESTIONARIO_MINIMO

pytestmark = pytest.mark.usefixtures("dsn_base")

RAIZ = pathlib.Path(__file__).resolve().parent.parent
BATERIA = json.loads((RAIZ / "tests/compartidos/expresiones.json").read_text())
FUERA = set(ex.OPERADORES) - set(ex.SUBCONJUNTO_CUOTAS)
# Los casos que la base tiene que evaluar igual: los que no usan operadores fuera del subconjunto
# (los de error con un operador desconocido también: la base tiene que rechazarlos).
# Los operandos del motor (C38 {"iter"}, C42 {"rama"}) no existen en una cuota: la base los rechaza
# (test_c34_c53.py) y sus casos quedan fuera.
CASOS_SQL = [c for c in BATERIA["casos"] if not (ex.operadores(c["expr"]) & FUERA)
             and '"iter"' not in json.dumps(c["expr"]) and '"rama"' not in json.dumps(c["expr"])]

V = lambda k: {"var": k}
G = lambda k: {"guia": k}


def _eval_sql(cur, expr, respuestas, guia):
    return db.uno(cur, "SELECT invoke.condicion_eval(%s, %s, %s) AS r",
                  (db.Jsonb(expr), db.Jsonb(respuestas), db.Jsonb(guia)))["r"]


# ───────────────────────── la tercera implementación ─────────────────────────

@pytest.mark.parametrize("caso", CASOS_SQL, ids=lambda c: c.get("nota") or json.dumps(c["expr"])[:50])
def test_el_evaluador_sql_pasa_la_bateria_compartida(cur, caso):
    ctx = {**BATERIA["contexto"], "respuestas": {**BATERIA["contexto"]["respuestas"], **caso.get("respuestas", {})}}
    error = db.uno(cur, "SELECT invoke.condicion_error(%s) AS e", (db.Jsonb(caso["expr"]),))["e"]
    if caso.get("error"):
        if error is None:
            with pytest.raises(psycopg.errors.RaiseException), cur.connection.transaction():
                _eval_sql(cur, caso["expr"], ctx["respuestas"], ctx["guia"])
    else:
        assert error is None
        assert _eval_sql(cur, caso["expr"], ctx["respuestas"], ctx["guia"]) == caso["esperado"]


def _operadores_js() -> set[str]:
    fuente = (RAIZ / "web/js/expresiones.js").read_text()
    cuerpo = fuente[fuente.index("switch (op) {"):fuente.index("default: throw new ErrorExpresion(`operador desconocido")]
    return set(re.findall(r"case '([^']+)':", cuerpo))


def test_las_tres_implementaciones_tienen_los_mismos_operadores(cur):
    # Python y JS: el lenguaje completo, idéntico. Si una implementación agrega un operador, esto falla.
    assert set(ex.OPERADORES) == _operadores_js()
    # La base: exactamente el subconjunto del armador, declarado igual en los tres lados.
    sql = db.uno(cur, "SELECT invoke.condicion_operadores() AS o")["o"]
    assert sorted(sql) == sorted(ex.SUBCONJUNTO_CUOTAS)
    js = re.search(r"OPERADORES_ARMADOR = \[([^\]]*)\]", (RAIZ / "web/js/condiciones.js").read_text()).group(1)
    assert sorted(re.findall(r"'([^']+)'", js)) == sorted(ex.SUBCONJUNTO_CUOTAS)
    assert set(ex.SUBCONJUNTO_CUOTAS) <= set(ex.OPERADORES)
    # Y la batería ejercita cada operador del subconjunto en la base.
    usados = set().union(*(ex.operadores(c["expr"]) for c in CASOS_SQL if not c.get("error")))
    assert set(ex.SUBCONJUNTO_CUOTAS) <= usados


def test_la_base_no_evalua_un_operador_fuera_del_subconjunto(cur):
    for op in sorted(FUERA):
        e = db.uno(cur, "SELECT invoke.condicion_error(%s) AS e", (db.Jsonb({"op": op, "args": [1, 2]}),))["e"]
        assert e and "no está entre los que evalúa la base" in e, op


# ───────────────────────── la guía del caso ─────────────────────────

def _catalogo(cur, esc):
    u = esc.usuario("Admin", roles=("administrador",))
    segmento = propiedades.crear(cur, u, {"clave": "segmento", "etiqueta": "Segmento", "tipo": "categorica", "categorias": [
        {"clave": "premium", "etiqueta": "Premium"}, {"clave": "privado", "etiqueta": "Privado"}]})
    edad = propiedades.crear(cur, u, {"clave": "edad", "etiqueta": "Edad", "tipo": "numerica"})
    nombre = propiedades.crear(cur, u, {"clave": "nombre", "etiqueta": "Nombre", "tipo": "texto"})
    return u, {c["clave"]: c["id"] for c in segmento["categorias"]}, segmento, edad, nombre


def _guia(cur, caso_id, props, segmento=None, edad=None, nombre=None, crudo_edad=None):
    cats, seg, ed, nom = props
    if segmento is not None:
        cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_crudo)
                       VALUES (%s, %s, %s, %s)""", (caso_id, seg["id"], cats.get(segmento), segmento))
    if edad is not None or crudo_edad is not None:
        cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_num, valor_crudo)
                       VALUES (%s, %s, %s, %s)""", (caso_id, ed["id"], edad, crudo_edad or str(edad)))
    if nombre is not None:
        cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_texto, valor_crudo)
                       VALUES (%s, %s, %s, %s)""", (caso_id, nom["id"], nombre, nombre))


def test_la_guia_del_caso_es_la_misma_en_python_y_en_la_base(cur, esc):
    _, cats, seg, ed, nom = _catalogo(cur, esc)
    e = esc.estudio()
    casos = [
        (esc.caso(e, area="norte", estrato="A"), {"segmento": "premium", "edad": 34, "nombre": "Ana"}),
        (esc.caso(e), {"edad": 34.5}),
        (esc.caso(e), {"segmento": "rivera"}),  # categoría sin mapear: sin valor
        (esc.caso(e, area=""), {}),
    ]
    for c, valores in casos:
        _guia(cur, c["id"], (cats, seg, ed, nom), **valores)
        py = muestra.ficha_caso(cur, c["id"])["guia"]
        sql = db.uno(cur, "SELECT invoke.caso_guia(%s) AS g", (c["id"],))["g"]
        assert py == sql, valores
    assert db.uno(cur, "SELECT invoke.caso_guia(%s) AS g", (casos[0][0]["id"],))["g"] == {
        "segmento": "premium", "edad": 34, "nombre": "Ana", "area": "norte", "estrato": "A"}


# ───────────────────────── cuotas ─────────────────────────

def _tomar_sin_0027(cur, a):
    """El siguiente caso en una base anterior a la 0027 (sin disparo ni autoliberación):
    lo mismo que hacía `estacion.siguiente_caso` entonces."""
    pid = estacion._participante(cur, a)
    pe = estacion._estado(cur, pid)
    caso_id = db.uno(cur, "SELECT invoke.asignar_caso(%s, %s) AS caso", (pid, pe["estudio_id"]))["caso"]
    return None if caso_id is None else muestra.ficha_caso(cur, caso_id)

def _completar(cur, esc, a, respuestas_por_caso, esperar=None, tomar=None):
    """Toma casos del pool y los completa con las respuestas que les tocan. Devuelve el orden.
    `tomar` reemplaza a `estacion.siguiente_caso` en una base vieja, que no tiene lo de la 0027."""
    hechos = []
    while True:
        caso = (tomar or estacion.siguiente_caso)(cur, a)
        if not caso or (esperar is not None and len(hechos) == esperar):
            return hechos, caso
        estacion.guardar_respuestas(cur, a, caso["id"], respuestas_por_caso.get(caso["id"], {"SEXO": "1", "NOTA": 5}), None)
        esc.intento(a, caso, 4, 3)
        hechos.append(caso["id"])


def test_una_cuota_entre_18_y_29_cuenta_los_dos_extremos(cur, esc):
    _, cats, seg, ed, nom = _catalogo(cur, esc)
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    q = cuotas.crear(cur, e["id"], {"nombre": "18 a 29", "objetivo": 100, "condicion": {"op": "entre", "args": [G("edad"), 18, 29]}})
    assert q["momento"] == "pool"
    for edad in (17, 18, 29, 30):
        _guia(cur, esc.caso(e)["id"], (cats, seg, ed, nom), edad=edad)
    hechos, _ = _completar(cur, esc, a, {})
    assert len(hechos) == 4
    av = next(x for x in cuotas.avance(cur, e["id"]) if x["cuota_id"] == q["id"])
    assert av["logradas"] == 2, "cuenta a quien tiene 18 y a quien tiene 29, no a 17 ni a 30"


def test_una_cuota_de_pool_llena_saca_del_pool_a_los_que_la_cumplen(cur, esc):
    _, cats, seg, ed, nom = _catalogo(cur, esc)
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    q = cuotas.crear(cur, e["id"], {"nombre": "premium", "objetivo": 1, "condicion": {"op": "==", "args": [G("segmento"), "premium"]}})
    primero = esc.caso(e)
    _guia(cur, primero["id"], (cats, seg, ed, nom), segmento="premium")
    hechos, _ = _completar(cur, esc, a, {}, esperar=1)
    assert hechos == [primero["id"]]
    assert next(x for x in cuotas.avance(cur, e["id"]) if x["cuota_id"] == q["id"])["logradas"] == 1
    premium = [esc.caso(e) for _ in range(3)]
    privado = [esc.caso(e) for _ in range(2)]
    for c in premium:
        _guia(cur, c["id"], (cats, seg, ed, nom), segmento="premium")
    for c in privado:
        _guia(cur, c["id"], (cats, seg, ed, nom), segmento="privado")
    pool = {r["caso_id"] for r in db.todos(cur, "SELECT caso_id FROM invoke.pool_elegible(%s, now())", (e["id"],))}
    assert pool == {c["id"] for c in privado}
    entregados = []
    for _ in range(3):
        c = estacion.siguiente_caso(cur, a)
        if not c:
            break
        entregados.append(c["id"])
        esc.intento(a, c, 6)  # no contesta: el caso vuelve más tarde, no ahora
    assert set(entregados) <= {c["id"] for c in privado}, "el próximo pedido no entrega ningún premium"
    assert entregados, "los privados sí salen"


def test_una_cuota_mixta_no_saca_a_nadie_del_pool_y_corta_en_la_entrevista(cur, esc):
    _, cats, seg, ed, nom = _catalogo(cur, esc)
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    cond = {"op": "and", "args": [{"op": "==", "args": [G("segmento"), "premium"]}, {"op": "==", "args": [V("SEXO"), "2"]}]}
    q = cuotas.crear(cur, e["id"], {"nombre": "mujeres premium", "objetivo": 1, "condicion": cond})
    assert q["momento"] == "entrevista"
    primero = esc.caso(e)
    _guia(cur, primero["id"], (cats, seg, ed, nom), segmento="premium")
    _completar(cur, esc, a, {primero["id"]: {"SEXO": "2", "NOTA": 7}}, esperar=1)
    assert next(x for x in cuotas.avance(cur, e["id"]) if x["cuota_id"] == q["id"])["logradas"] == 1
    otro = esc.caso(e)
    _guia(cur, otro["id"], (cats, seg, ed, nom), segmento="premium")
    pool = {r["caso_id"] for r in db.todos(cur, "SELECT caso_id FROM invoke.pool_elegible(%s, now())", (e["id"],))}
    assert otro["id"] in pool, "una cuota mixta no filtra el pool: no sabe qué va a responder la persona"
    c = estacion.siguiente_caso(cur, a)
    assert c["id"] == otro["id"]
    assert estacion.evaluar_cuotas(cur, a, c["id"], {}) == [], "sin SEXO respondido, todavía no se mira"
    assert estacion.evaluar_cuotas(cur, a, c["id"], {"SEXO": "1"}) == []
    assert [x["nombre"] for x in estacion.evaluar_cuotas(cur, a, c["id"], {"SEXO": "2"})] == ["mujeres premium"]


def test_una_negacion_espera_a_que_la_pregunta_tenga_respuesta(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    cuotas.crear(cur, e["id"], {"nombre": "no varones", "objetivo": 0, "condicion": {"op": "!=", "args": [V("SEXO"), "1"]}})
    esc.caso(e)
    c = estacion.siguiente_caso(cur, a)
    assert estacion.evaluar_cuotas(cur, a, c["id"], {"NOTA": 3}) == []
    assert [x["nombre"] for x in estacion.evaluar_cuotas(cur, a, c["id"], {"SEXO": "2"})] == ["no varones"]
    estacion.guardar_respuestas(cur, a, c["id"], {"SEXO": "2"}, None)
    assert [x["nombre"] for x in estacion.evaluar_cuotas(cur, a, c["id"], {})] == ["no varones"], "suma las vigentes"


def test_la_base_rechaza_una_cuota_que_no_sabe_evaluar(cur, esc):
    e = esc.estudio()
    for cond, msg in (({"op": "+", "args": [V("NOTA"), 1]}, "no está entre los que evalúa la base"),
                      ({"op": "si", "args": [True, 1, 2]}, "no está entre los que evalúa la base"),
                      ({"op": "entre", "args": [V("NOTA"), 1]}, "entre no lleva 2 argumentos"),
                      ({"op": "==", "args": [{"ficha": "x"}, 1]}, "ficha"),
                      ("NOTA", "necesita una condición armada")):
        with pytest.raises(ErrorHttp, match=msg) as err:
            cuotas.crear(cur, e["id"], {"nombre": f"q{uuid.uuid4().hex[:4]}", "objetivo": 1, "condicion": cond})
        assert err.value.estado == 422
    with pytest.raises(psycopg.errors.CheckViolation, match="cuota_condicion_valida"), cur.connection.transaction():
        cur.execute("INSERT INTO invoke.cuota (estudio_id, nombre, objetivo, condicion) VALUES (%s, 'x', 1, %s)",
                    (e["id"], db.Jsonb({"op": "max", "args": [1, 2]})))
    with pytest.raises(ErrorHttp, match="«nope» no existe en el catálogo"):
        cuotas.crear(cur, e["id"], {"nombre": "x", "objetivo": 1, "condicion": {"op": "==", "args": [G("nope"), 1]}})


def test_un_grupo_o_negado_se_guarda_y_vuelve_identico(cur, esc):
    _catalogo(cur, esc)
    e = esc.estudio()
    cond = {"op": "and", "args": [
        {"op": "==", "args": [V("SEXO"), "2"]},
        {"op": "entre", "args": [G("edad"), 18, 29]},
        {"op": "not", "args": [{"op": "or", "args": [
            {"op": "in", "args": [G("segmento"), "premium", "privado"]},
            {"op": "in", "args": [G("area"), "norte"]}]}]}]}
    q = cuotas.crear(cur, e["id"], {"nombre": "cruzada", "porcentaje": 10, "condicion": cond})
    assert q["condicion"] == cond
    assert next(x for x in cuotas.avance(cur, e["id"]) if x["cuota_id"] == q["id"])["condicion"] == cond
    q2 = cuotas.actualizar(cur, q["id"], {"condicion": {"op": "==", "args": [G("segmento"), "premium"]}})
    assert q2["momento"] == "pool"


def test_vista_previa_avisa_de_una_cuota_imposible(cur, esc):
    _, cats, seg, ed, nom = _catalogo(cur, esc)
    e = esc.estudio(objetivo_completas=400)
    for s in ("premium", "premium", "privado"):
        _guia(cur, esc.caso(e)["id"], (cats, seg, ed, nom), segmento=s)
    cond = {"op": "==", "args": [G("segmento"), "premium"]}
    r = cuotas.vista_previa(cur, e["id"], {"condicion": cond, "objetivo": 200})
    assert (r["momento"], r["casos"], r["muestra"]) == ("pool", 2, 3)
    assert "objetivo es 200 y solo 2 casos" in r["aviso"]
    assert cuotas.vista_previa(cur, e["id"], {"condicion": cond, "porcentaje": 0.5})["aviso"] is None  # 2 de 400 × 0,5 %
    mixta = cuotas.vista_previa(cur, e["id"], {"condicion": {"op": "and", "args": [cond, {"op": "==", "args": [V("SEXO"), "2"]}]}})
    assert mixta["momento"] == "entrevista" and mixta["casos"] is None


# ───────────────────────── cuestionario ─────────────────────────

def test_una_condicion_por_propiedad_de_guia_se_valida_y_funciona(cur, esc):
    _, cats, seg, ed, nom = _catalogo(cur, esc)
    d = copy.deepcopy(CUESTIONARIO_MINIMO)
    d["bloques"][0]["pantallas"][1]["preguntas"][0]["mostrar_si"] = {"op": "==", "args": [G("segmento"), "privado"]}
    assert validar_definicion(d) == []
    e = esc.estudio()
    autor = esc.usuario("Inv", roles=("investigador",)).uid
    roto = copy.deepcopy(d)
    roto["bloques"][0]["pantallas"][0]["siguiente"][0]["si"] = {"op": "==", "args": [G("segmentos"), "x"]}
    r = cuestionarios.guardar(cur, e["id"], roto, autor)
    assert r["referencias"] == [{"ubicacion": "Bloque B › Pantalla S1", "campo": "flujo, regla 1", "referencia": '{"guia": "segmentos"}',
                                 "error": "la propiedad de guía «segmentos» no existe en el catálogo"}]
    with pytest.raises(ErrorHttp, match="referencia rota"):
        cuestionarios.publicar(cur, r["id"])
    ok = cuestionarios.guardar(cur, e["id"], d, autor)
    assert ok["referencias"] == []
    cuestionarios.publicar(cur, ok["id"])
    # En el puesto: la pregunta aparece solo para los privados.
    from invoke.dominio.cuestionario import Motor

    for segmento, ve in (("privado", True), ("premium", False)):
        c = esc.caso(e)
        _guia(cur, c["id"], (cats, seg, ed, nom), segmento=segmento)
        f = muestra.ficha_caso(cur, c["id"])
        m = Motor(d, f["guia"], c["id"], f["guia_textos"])
        assert bool(m.preguntas("S2", {"SEXO": "1"})) is ve, segmento


def test_ficha_ya_no_es_un_operando():
    d = copy.deepcopy(CUESTIONARIO_MINIMO)
    d["bloques"][0]["pantallas"][0]["siguiente"][0]["si"] = {"op": "==", "args": [{"ficha": "x"}, 1]}
    assert any("ficha" in e for e in validar_definicion(d))
    assert any("ya no existe" in e for e in ex.validar({"op": "==", "args": [{"ficha": "x"}, 1]}))


def test_el_catalogo_no_acepta_una_clave_reservada(cur, esc):
    u = esc.usuario("Admin", roles=("administrador",))
    with pytest.raises(ErrorHttp, match="columna reservada"):
        propiedades.crear(cur, u, {"clave": "area", "etiqueta": "Área", "tipo": "texto"})
    with pytest.raises(psycopg.errors.CheckViolation, match="propiedad_guia_clave_no_reservada"), cur.connection.transaction():
        cur.execute("SELECT set_config('invoke.autor', 'x', true)")
        cur.execute("INSERT INTO invoke.propiedad_guia (clave, etiqueta, tipo) VALUES ('estrato', 'E', 'texto')")


def test_api_de_cuotas(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    adm = esc.usuario("Adm", roles=("administrador",))
    inv = esc.usuario("Inv", roles=("investigador",))
    e = esc.estudio()

    def pedir(metodo, ruta, uid, cuerpo=None):
        r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"", {"X-Dev-Uid": uid}))
        return r.estado, json.loads(r.cuerpo or b"null")

    st, r = pedir("POST", f"/api/estudios/{e['id']}/cuotas", adm.uid, {"nombre": "viejo", "tipo": "pregunta", "pregunta": "SEXO", "valores": ["2"], "objetivo": 1})
    assert st == 422 and "condición" in r["error"]
    cond = {"op": "==", "args": [V("SEXO"), "2"]}
    st, q = pedir("POST", f"/api/estudios/{e['id']}/cuotas", adm.uid, {"nombre": "Mujeres", "objetivo": 3, "condicion": cond})
    assert st == 200 and q["condicion"] == cond and q["momento"] == "entrevista"
    assert pedir("POST", f"/api/estudios/{e['id']}/cuotas", inv.uid, {"nombre": "x", "objetivo": 1, "condicion": cond})[0] == 403
    st, v = pedir("POST", f"/api/estudios/{e['id']}/cuotas/vista-previa", adm.uid, {"condicion": {"op": "in", "args": [G("area"), "norte"]}, "objetivo": 5})
    assert st == 200 and v["momento"] == "pool" and v["casos"] == 0 and "objetivo es 5" in v["aviso"]
    st, lista = pedir("GET", f"/api/estudios/{e['id']}/cuotas", inv.uid)
    assert st == 200 and lista[0]["condicion"] == cond and lista[0]["momento"] == "entrevista"


# ───────────────────────── migración ─────────────────────────

def test_las_cuotas_migradas_dan_las_mismas_logradas():
    """Una base en 0018 con cuotas de los tres tipos viejos: 0019 las convierte y las logradas no cambian."""
    from migrar import migraciones
    from psycopg.rows import dict_row

    from tests.conftest import Escenario

    admin = os.environ["INVOKE_TEST_DSN"]
    nombre = f"invoke_c14_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre
    try:
        todas = migraciones()
        m19 = next(r for r in todas if r.name.startswith("0019"))
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in todas:
                if r.name < m19.name:
                    c.execute(r.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            c.execute("SET ROLE invoke_app")
            db.usar_conexion(c)
            try:
                with c.cursor() as cur:
                    esc = Escenario(cur)
                    u = esc.usuario("Admin", roles=("administrador",))
                    seg = propiedades.crear(cur, u, {"clave": "segmento", "etiqueta": "Segmento", "tipo": "categorica",
                                                     "categorias": [{"clave": "premium", "etiqueta": "Premium"}, {"clave": "privado", "etiqueta": "Privado"}]})
                    cats = {x["clave"]: x["id"] for x in seg["categorias"]}
                    e = esc.estudio()
                    a = esc.usuario()
                    esc.sesion(a, e)
                    for nom, tipo, campo, valores in (("norte", "area", None, "{norte}"), ("premium", "propiedad", "segmento", "{Premium}"),
                                                      ("mujeres", "pregunta", "SEXO", "{2}"), ("nota alta", "pregunta", "NOTA", "{9,10}")):
                        cur.execute(f"""INSERT INTO invoke.cuota (estudio_id, nombre, tipo, {'pregunta' if tipo == 'pregunta' else 'propiedad'}, valores, objetivo)
                                        VALUES (%s, %s, %s, %s, %s, 100)""", (e["id"], nom, tipo, campo, valores))
                    plan = [("norte", "premium", {"SEXO": "2", "NOTA": 10}), ("sur", "privado", {"SEXO": "2", "NOTA": 5}),
                            ("norte", "privado", {"SEXO": "1", "NOTA": 9}), (None, "premium", {"SEXO": "1", "NOTA": 3}),
                            ("sur", None, {"SEXO": "2", "NOTA": 9})]
                    resp = {}
                    for area, s, r in plan:
                        # Antes de C12 la propiedad estaba en caso.propiedades; desde C12, en el catálogo.
                        caso = esc.caso(e, area=area, propiedades={"segmento": s.capitalize()} if s else {})
                        if s:
                            cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_crudo)
                                           VALUES (%s, %s, %s, %s)""", (caso["id"], seg["id"], cats[s], s.capitalize()))
                        resp[caso["id"]] = r
                    hechos, _ = _completar(cur, esc, a, resp, tomar=_tomar_sin_0027)
                    assert len(hechos) == len(plan)
                    antes = {q["nombre"]: (q["logradas"], q["logradas_fuera_marco"]) for q in cuotas.avance(cur, e["id"])}
                c.commit()
            finally:
                db.usar_conexion(None)
        assert antes == {"norte": (2, 0), "premium": (2, 0), "mujeres": (3, 0), "nota alta": (3, 0)}
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(m19.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            c.execute("SET ROLE invoke_app")
            filas = c.execute("SELECT nombre, logradas, logradas_fuera_marco, condicion, momento, tipo FROM invoke.cuota_avance").fetchall()
        despues = {q["nombre"]: (q["logradas"], q["logradas_fuera_marco"]) for q in filas}
        assert despues == antes
        cond = {q["nombre"]: (q["condicion"], q["momento"]) for q in filas}
        assert cond == {
            "norte": ({"op": "in", "args": [G("area"), "norte"]}, "pool"),
            "premium": ({"op": "in", "args": [G("segmento"), "premium"]}, "pool"),  # «Premium» era la etiqueta: pasa a la clave
            "mujeres": ({"op": "contiene", "args": [V("SEXO"), "2"]}, "entrevista"),
            "nota alta": ({"op": "or", "args": [{"op": "contiene", "args": [V("NOTA"), "9"]},
                                                {"op": "contiene", "args": [V("NOTA"), "10"]}]}, "entrevista"),
        }
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')
