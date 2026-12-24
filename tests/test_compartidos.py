"""Baterías compartidas con el navegador (tests/js/compartidos.test.mjs)."""
import json
import pathlib

import pytest

from invoke.dominio import expresiones as ex
from invoke.dominio.cuestionario import Motor, barajar, rotar, validar_definicion

RAIZ = pathlib.Path(__file__).resolve().parent.parent
EXPR = json.loads((RAIZ / "tests/compartidos/expresiones.json").read_text())
CQ = json.loads((RAIZ / "tests/compartidos/cuestionario.json").read_text())
DEF = json.loads((RAIZ / CQ["definicion"]).read_text())


@pytest.mark.parametrize("caso", EXPR["casos"], ids=lambda c: c.get("nota") or json.dumps(c["expr"])[:50])
def test_expresiones(caso):
    ctx = EXPR["contexto"]
    # Un caso puede traer sus propias respuestas y el contexto del motor (C38: la vuelta; C42: la rama).
    resp = {**ctx["respuestas"], **caso.get("respuestas", {})}
    if caso.get("error"):
        with pytest.raises(ex.ErrorExpresion):
            ex.evaluar(caso["expr"], resp, ctx["guia"], caso.get("contexto"))
    else:
        assert ex.evaluar(caso["expr"], resp, ctx["guia"], caso.get("contexto")) == caso["esperado"]


def test_definicion_de_ejemplo_valida():
    assert validar_definicion(DEF) == []


@pytest.mark.parametrize("caso", CQ["casos"], ids=lambda c: c["nombre"])
def test_motor(caso):
    m = Motor(DEF, CQ["guia"], caso["semilla"], CQ["guia_textos"])
    res = m.recorrer(caso["respuestas"])
    esp = caso["esperado"]
    assert res["visitadas"] == esp["visitadas"]
    assert res["fin"] == esp["fin"]
    assert res["errores"] == esp["errores"]
    assert m.secuencia == esp["secuencia"]


@pytest.mark.parametrize("b", CQ["barajar"], ids=lambda b: f"{b['semilla']}-{b['clave']}")
def test_barajar(b):
    assert barajar(list(range(10)), b["semilla"], b["clave"]) == b["orden"]


@pytest.mark.parametrize("r", CQ["rotar"], ids=lambda r: str(r["indice"]))
def test_rotar(r):
    """C84, R84.5: el corrimiento cíclico es el mismo en tests/js/compartidos.test.mjs."""
    assert rotar(list(range(10)), r["indice"], lambda x: x in (0, 9)) == r["orden"]


def test_semantica_motor():
    m = Motor(DEF, CQ["guia"], 7, CQ["guia_textos"])
    assert m.recorrer({"F1": "2"})["fin"] == 20  # no titular → Filtrada
    assert "1998" not in json.dumps(DEF)


def test_validar_definicion_detecta_saltos_y_duplicados():
    mala = json.loads(json.dumps(DEF))
    mala["bloques"][0]["pantallas"][0]["siguiente"] = [{"ir_a": "NO_EXISTE"}]
    mala["bloques"][2]["pantallas"][0]["preguntas"].append(dict(mala["bloques"][2]["pantallas"][0]["preguntas"][0]))
    errores = validar_definicion(mala)
    assert any("NO_EXISTE" in e for e in errores)
    assert any("duplicada" in e for e in errores)


def test_codigo_reservado_rechazado():
    mala = json.loads(json.dumps(DEF))
    mala["bloques"][0]["pantallas"][0]["preguntas"][0]["opciones"][0]["codigo"] = "1998"
    assert validar_definicion(mala)


def test_definicion_anidada_de_mas_da_error_y_no_revienta():
    """M1: una expresión o un documento anidado de más se rechaza con mensaje, no con un 500."""
    profunda = True
    for _ in range(80):
        profunda = {"op": "not", "args": [profunda]}
    d = json.loads(json.dumps(DEF))
    d["bloques"][0]["pantallas"][0]["mostrar_si"] = profunda
    assert any("anidada" in e for e in validar_definicion(d))
    patologica = {}
    for _ in range(5000):
        patologica = {"op": "not", "args": [patologica]}
    d["bloques"][0]["pantallas"][0]["mostrar_si"] = patologica
    assert validar_definicion(d) == ["el documento está anidado de más (máximo 200 niveles)"]


# ───────────────────────── C34 a C53: lo nuevo del motor ─────────────────────────

C2 = json.loads((RAIZ / "tests/compartidos/motor_c34_c53.json").read_text())
DEFS2 = json.loads((RAIZ / C2["definiciones"]).read_text())
FORMATO = json.loads((RAIZ / "tests/compartidos/formato.json").read_text())


@pytest.mark.parametrize("caso", C2["casos"], ids=lambda c: c["nombre"])
def test_motor_c34_c53(caso):
    """La batería que corre también en tests/js/compartidos.test.mjs: si Python cambia sin regenerarla, falla."""
    m = Motor(DEFS2[caso["def"]], C2["guia"], caso["semilla"], C2["guia_textos"], rotacion=caso.get("rotacion"))
    res = m.recorrer(caso["respuestas"])
    r = res.get("respuestas", caso["respuestas"])
    esp = caso["esperado"]
    assert (res["visitadas"], res["fin"], res["errores"]) == (esp["visitadas"], esp["fin"], esp["errores"])
    assert [m.describir_pantalla(pid, r) for pid in res["visitadas"]] == esp["pantallas"]
    assert m.secuencia_de(r) == esp["secuencia_de"] and m.rama == esp["rama"]
    assert m.fuera_de_recorrido(r, res["visitadas"]) == esp["fuera_de_recorrido"]


def test_definiciones_de_la_bateria_c34_c53_validas():
    for d in DEFS2.values():
        assert validar_definicion(d) == []


def test_r42_4_ramas_50_50_en_mil_casos():
    """C42: con pesos 50 y 50 y 1.000 casos, cada rama recibe entre 45 % y 55 %; el mismo caso, siempre la misma."""
    ramas = [Motor(DEFS2["avanzado"], {}, s).rama for s in range(1000)]
    assert 450 <= ramas.count("A") <= 550 and ramas.count("A") + ramas.count("B") == 1000
    assert all(Motor(DEFS2["avanzado"], {}, s).rama == ramas[s] for s in range(0, 1000, 97))
    # Con pesos 80/20 la proporción sigue a los pesos.
    d = {**DEFS2["avanzado"], "ramas": [{"id": "A", "peso": 80}, {"id": "B", "peso": 20}]}
    assert 750 <= [Motor(d, {}, s).rama for s in range(1000)].count("A") <= 850


def test_r38_vueltas_iguales_a_las_del_origen_y_atras_no_pierde():
    m = Motor(DEFS2["avanzado"], {}, 1)
    r = {"P4": ["2", "5"]}
    assert [x["codigo"] for x in m.vueltas(DEFS2["avanzado"]["bloques"][1], {"P4": ["3", "1"]})] == ["1", "3"]
    assert m.secuencia_de(r)[5:8] == ["S6[2]", "S7[2]", "S8[2]"]
    assert m.iteracion("S6[2]", r)["n"] == 1 and m.iteracion("S7[3]", r)["n"] == 0
    assert not m.pantalla_visible("S6[3]", r), "una vuelta que no corresponde no se muestra"


@pytest.mark.parametrize("caso", FORMATO["casos"], ids=lambda c: c["texto"][:30])
def test_r51_formato(caso):
    from invoke.dominio.formato import contar_palabras, marcar, sin_marcas
    assert marcar(caso["texto"]) == caso["html"] and sin_marcas(caso["texto"]) == caso["plano"]
    if "palabras" in caso:   # C83, R83.2: lo que cuenta la duración estimada
        assert contar_palabras(sin_marcas(caso["texto"])) == caso["palabras"]


def test_r51_lo_que_trae_una_respuesta_no_se_vuelve_marca():
    from invoke.dominio.formato import marcar
    d = {"formato": 1, "id": "x", "nombre": "x", "bloques": [{"id": "B", "pantallas": [{"id": "S", "texto": "**Dijo:** {A}", "preguntas": [
        {"id": "A", "tipo": "texto"}]}]}]}
    m = Motor(d)
    assert m.texto(marcar("**Dijo:** {A}"), {"A": "*muy* <b>caro</b>"}, escapar=True) == \
        "<b>Dijo:</b> *muy* &lt;b&gt;caro&lt;/b&gt;"


def _def(*bloques, **extra):
    return {"formato": 1, "id": "x", "nombre": "x", "bloques": list(bloques), **extra}


def _b(bid, *pantallas, **extra):
    return {"id": bid, "pantallas": list(pantallas), **extra}


def _p(pid, *preguntas, **extra):
    return {"id": pid, "preguntas": list(preguntas), **extra}


P4 = {"id": "P4", "tipo": "multiple", "opciones": [{"codigo": "1", "texto": "A"}, {"codigo": "2", "texto": "B"}]}


@pytest.mark.parametrize("definicion,error", [
    (_def(_b("B", _p("S1", P4), _p("S2", {"id": "P5", "tipo": "simple", "opciones_desde": {"pregunta": "PX"}}))), "PX, que no existe"),
    (_def(_b("B", _p("S1", {"id": "P5", "tipo": "simple", "opciones_desde": {"pregunta": "P4"}}), _p("S2", P4))), "tiene que ser una pregunta anterior"),
    (_def(_b("B", _p("S1", P4, {"id": "P5", "tipo": "simple", "opciones_desde": {"pregunta": "P4"}}))), "tiene que ser una pregunta anterior"),
    (_def(_b("B", _p("S1", P4), _p("S2", {"id": "P5", "tipo": "simple", "opciones_desde": {"pregunta": "P4"},
                                          "opciones": [{"codigo": "2", "texto": "otra"}]}))), "choca con uno heredado"),
    (_def(_b("B", _p("S1", {"id": "T", "tipo": "texto"}), _p("S2", {"id": "P5", "tipo": "simple", "opciones_desde": {"pregunta": "T"}}))),
     "tiene que ser una pregunta simple o multiple"),
    (_def(_b("B", _p("S1", {"id": "D", "tipo": "simple", "opciones": [{"codigo": "1", "texto": "x"}]},
                     {"id": "L", "tipo": "simple", "cascada_de": "D", "opciones": [{"codigo": "9", "texto": "y", "padre": "7"}]}))),
     "el padre 7 de la opción 9 no es un código de D"),
    (_def(_b("B", _p("S1", P4)), _b("R", _p("S2", {"id": "P6", "tipo": "texto"}, siguiente=[{"ir_a": "S1"}]), repetir={"por": "P4"})),
     "solo puede ir a una pantalla del mismo bloque"),
    (_def(_b("B", _p("S1", {"id": "N", "tipo": "numero"}), _p("S2", {"id": "F", "tipo": "fecha", "precargar": {"pregunta": "N"}}))),
     "no se puede precargar con N"),
    (_def(_b("B1", _p("S1")), _b("B2", _p("S2")), _b("B3", _p("S3")), aleatorizar_bloques=[["B1", "B2"], ["B2", "B3"]]), "en más de un grupo"),
    (_def(_b("B", _p("S1", P4)), _b("R", _p("S2", {"id": "P6", "tipo": "texto"}), repetir={"por": "P9"})), "P9, que no existe"),
    (_def(_b("B", _p("S1", {"id": "iter", "tipo": "texto"}))), "referencia reservada"),
])
def test_validar_definicion_c34_c53(definicion, error):
    errores = validar_definicion(definicion)
    assert any(error in e for e in errores), errores


def test_r37_7_dos_origenes_con_textos_distintos_avisa():
    from invoke.dominio.cuestionario import avisos_definicion
    d = _def(_b("B", _p("S1", P4, {"id": "P3", "tipo": "multiple", "opciones": [{"codigo": "2", "texto": "Be"}, {"codigo": "3", "texto": "C"}]}),
                _p("S2", {"id": "P5", "tipo": "simple", "opciones_desde": [{"pregunta": "P4"}, {"pregunta": "P3", "tomar": "todas"}]})))
    assert validar_definicion(d) == []
    (aviso,) = avisos_definicion(d)
    assert "código 2 es «B» en P4 y «Be» en P3" in aviso
    m = Motor(d)
    assert [o["texto"] for o in m.opciones(d["bloques"][0]["pantallas"][1]["preguntas"][0], {"P4": ["2"]})] == ["B", "Be", "C"][0:1] + ["C"]


# ── C40: el simulador gemelo (la batería la genera tests/compartidos/generar_simulacion.py) ──
SIM = json.loads((RAIZ / "tests/compartidos/simulacion.json").read_text())


@pytest.mark.parametrize("caso", SIM["casos"], ids=lambda c: c["nombre"])
def test_simulacion(caso):
    from invoke.dominio.simulador import simular
    from tests.compartidos.generar_simulacion import definicion
    r = simular(definicion(caso["definicion"]), caso["n"], caso["semilla"], caso.get("fijadas"), caso.get("guia"))
    assert json.loads(json.dumps(r)) == caso["esperado"]


def test_r42_4_ramas_50_50_en_mil_casos_simulados():
    from invoke.dominio.simulador import simular
    from tests.compartidos.generar_simulacion import definicion
    r = simular(definicion("avanzado"), 1000, 2026)
    assert set(r["ramas"]) == {"A", "B"}
    for x in r["ramas"].values():
        assert 450 <= x <= 550


# ── R39.2: la lectura en castellano (la batería la genera tests/compartidos/generar_lectura.py) ──
LECTURA = json.loads((RAIZ / "tests/compartidos/lectura.json").read_text())


@pytest.mark.parametrize("caso", LECTURA["casos"], ids=lambda c: f"{c['definicion']}: {c['esperado'][:40]}")
def test_lectura(caso):
    from invoke.dominio.lectura import leer, operandos
    from tests.compartidos.generar_lectura import definiciones
    assert leer(caso["expr"], operandos(definiciones()[caso["definicion"]], LECTURA["catalogo"])) == caso["esperado"]


# ── C82 (R82.2): la comparación de C45, la misma en el anexo y en pantalla (tests/compartidos/generar_comparar.py) ──
COMPARAR = json.loads((RAIZ / "tests/compartidos/comparar.json").read_text())


@pytest.mark.parametrize("caso", COMPARAR["casos"], ids=lambda c: c["nombre"])
def test_comparar(caso):
    from invoke.dominio import comparar as cmp
    from invoke.dominio.lectura import operandos
    from tests.compartidos.generar_lectura import definiciones
    r = cmp.comparar(definiciones()[caso["a"]], caso["b"], cmp.lector(operandos(caso["b"], COMPARAR["catalogo"])))
    assert r == caso["esperado"]
    assert [cmp.encabezado(c) for c in r] == caso["encabezados"]
    assert cmp.texto_diferencias(len(r)) == caso["resumen"]


# ── C58: las propiedades de guía que usa un cuestionario (gemelo de clavesGuia en web/js) ──
CLAVES = json.loads((RAIZ / "tests/compartidos/claves_guia.json").read_text())


@pytest.mark.parametrize("caso", CLAVES["casos"], ids=lambda c: c["definicion"])
def test_claves_guia(caso):
    from invoke.dominio.cuestionario import claves_guia
    from tests.compartidos.generar_simulacion import definicion
    assert claves_guia(definicion(caso["definicion"])) == caso["esperado"]


def test_c58_el_cuadro_tiene_que_sumar_n():
    from invoke.dominio.simulador import simular
    from tests.compartidos.generar_simulacion import definicion
    with pytest.raises(ValueError, match="suman 9 y no 10"):
        simular(definicion("guia"), 10, 1, None, {"zona": {"tipo": "categorica", "filas": [{"valor": "int", "n": 9}]}})


def test_c58_misma_semilla_mismo_informe():
    from invoke.dominio.simulador import simular
    from tests.compartidos.generar_simulacion import CORRIDAS, definicion
    c = next(x for x in CORRIDAS if x.get("guia"))
    a = simular(definicion(c["definicion"]), c["n"], c["semilla"], None, c["guia"])
    b = simular(definicion(c["definicion"]), c["n"], c["semilla"], None, c["guia"])
    assert a == b
    # La rama del Interior se recorre con la guía (con la guía vacía, nunca).
    assert a["alcanzadas"]["P3"] == 10 and a["alcanzadas"]["P4"] > 0
    assert simular(definicion(c["definicion"]), c["n"], c["semilla"])["alcanzadas"]["P3"] == 0


def test_r58_4_la_exportacion_lleva_una_columna_por_propiedad():
    from invoke.dominio.simulador import simular
    from invoke.servicios.simulacion import tabla
    from tests.compartidos.generar_simulacion import CORRIDAS, definicion
    c = next(x for x in CORRIDAS if x.get("guia"))
    res = simular(definicion(c["definicion"]), c["n"], c["semilla"], None, c["guia"])
    columnas, filas, meta = tabla(definicion(c["definicion"]), 1, res)
    guia = [k for k in columnas if k.startswith("guia.")]
    assert guia == [f"guia.{k}" for k in sorted(c["guia"])] and columnas[-1] == "simulado"
    assert [f["guia.zona"] for f in filas] == [e["guia"]["zona"] for e in res["entrevistas"]]
    assert all(k in meta for k in guia)


# ───────────────────────── C98: la pregunta oculta (criterio 38) ─────────────────────────

OCULTA = json.loads((RAIZ / "tests/compartidos/oculta.json").read_text())


@pytest.mark.parametrize("caso", OCULTA["casos"], ids=lambda c: c["nombre"])
def test_oculta(caso):
    """La misma batería corre en tests/js/compartidos.test.mjs: no se muestra y no corre nada suyo."""
    m = Motor(OCULTA["definicion"], {}, caso["semilla"])
    res = m.recorrer(caso["respuestas"])
    r = res.get("respuestas", caso["respuestas"])
    esp = caso["esperado"]
    assert (res["visitadas"], res["fin"], res["errores"]) == (esp["visitadas"], esp["fin"], esp["errores"])
    assert res.get("respuestas") == esp.get("respuestas")
    assert [m.describir_pantalla(pid, r) for pid in res["visitadas"]] == esp["pantallas"]
    assert m.secuencia_de(r) == esp["secuencia_de"]
    assert m.fuera_de_recorrido(r, res["visitadas"]) == esp["fuera_de_recorrido"]


@pytest.mark.parametrize("caso", OCULTA["referencias"], ids=lambda c: c["nombre"])
def test_oculta_referencias(caso):
    """R98.4: los usos de una oculta, igual que ocultasReferenciadas (web/js/editor_modelo.js)."""
    from invoke.dominio.cuestionario import ocultas_referenciadas
    from tests.compartidos.generar_oculta import normalizar

    assert [list(x) for x in normalizar(ocultas_referenciadas(caso["definicion"]))] == caso["esperado"]


def test_oculta_cuotas():
    from invoke.dominio.cuestionario import ocultas_referenciadas
    from tests.compartidos.generar_oculta import normalizar

    c = OCULTA["cuotas"]
    assert [list(x) for x in normalizar(ocultas_referenciadas(c["definicion"], c["cuotas"]))] == c["esperado"]


def test_oculta_definicion_valida():
    assert validar_definicion(OCULTA["definicion"]) == []


# ───────────────────────── C95: avance automático (criterios 30 y 31) ─────────────────────────

AVANCE = json.loads((RAIZ / "tests/compartidos/avance.json").read_text())


@pytest.mark.parametrize("caso", AVANCE["casos"], ids=lambda c: c["nombre"])
def test_avance(caso):
    """La misma batería corre en tests/js/compartidos.test.mjs contra motivoSinAvance (web/js/avance.js)."""
    from invoke.dominio.cuestionario import motivo_sin_avance

    assert motivo_sin_avance(caso["pantalla"]) == caso["motivo"]


def test_avance_motivos():
    from invoke.dominio.cuestionario import MOTIVOS_SIN_AVANCE

    assert MOTIVOS_SIN_AVANCE == AVANCE["motivos"]
