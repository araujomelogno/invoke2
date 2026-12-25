"""C101: las respuestas que quedan fuera del recorrido (specs/INVOKE 2 — C101 respuestas que quedan fuera del recorrido.md).

Paso del motor (R101.1 y R101.2 en los dos motores): la batería compartida tests/compartidos/fuera_de_recorrido.json
corre acá contra cuestionario.py y en tests/js/c101.test.mjs contra motor.js, con la misma salida.

Paso del servidor (R101.1 en _validar_fin, R101.3 y R101.4): validación, cuotas y descarte en cualquier final
(invoke/dominio/fuera_de_recorrido.py e invoke/servicios/fuera_de_recorrido.py), con Postgres.
"""
import copy
import json
import pathlib
import re
import statistics
import time

import pytest

from invoke.dominio.cuestionario import CORREGIDA, Motor, validar_definicion

RAIZ = pathlib.Path(__file__).resolve().parent.parent
C101 = json.loads((RAIZ / "tests/compartidos/fuera_de_recorrido.json").read_text())
DEFS = {**json.loads((RAIZ / C101["definiciones"]).read_text()), **C101["derivadas"]}


def _motor(caso):
    return Motor(DEFS[caso["def"]], {}, caso["semilla"])


def _recorrer_c52(m, respuestas):
    """El recorrido de antes de C101: cada pantalla decidía con todas las respuestas guardadas."""
    r = dict(respuestas)
    visitadas, paso = [], m._desde(m.secuencia_de(r), 0, r)
    while paso.pantalla is not None and paso.pantalla not in visitadas:
        pid = paso.pantalla
        visitadas.append(pid)
        r = m.calcular_formulas(pid, r)
        e = m.validar_pantalla(pid, r)
        if e:
            return {"visitadas": visitadas, "errores": {pid: e}, "pantallas": [m.describir_pantalla(x, r) for x in visitadas]}
        paso = m.siguiente(pid, r)
    return {"visitadas": visitadas, "fin": paso.fin, "respuestas": r, "pantallas": [m.describir_pantalla(x, r) for x in visitadas],
            "avisos": {x: m.avisos(x, r) for x in visitadas}}


def _lo_de_c101(m, respuestas):
    res = m.recorrer(respuestas)
    ef = {pid: m.en_recorrido(pid, respuestas) for pid in res["visitadas"]}
    out = {"visitadas": res["visitadas"], "pantallas": [m.describir_pantalla(pid, ef[pid]) for pid in res["visitadas"]]}
    if res["errores"]:
        out["errores"] = res["errores"]
    else:
        out.update(fin=res["fin"], respuestas=res["respuestas"], avisos={pid: m.avisos(pid, ef[pid]) for pid in res["visitadas"]})
    return out


def test_definiciones_de_la_bateria_c101_validas():
    for d in DEFS.values():
        assert validar_definicion(d) == []


@pytest.mark.parametrize("caso", C101["casos"], ids=lambda c: c["nombre"])
def test_r101_1_fuera_de_recorrido(caso):
    """R101.1: saltos, condiciones, listas, vueltas, textos, fórmulas, validaciones, avisos y precargas leen solo el
    recorrido actual. Cada caso `viejo` guarda un valor de una pantalla salteada que, leído como antes, cambiaría la
    salida. La misma batería corre en tests/js/c101.test.mjs."""
    m = _motor(caso)
    r = caso["respuestas"]
    esp = caso["esperado"]
    res = m.recorrer(r)
    assert (res["visitadas"], res["fin"], res["errores"], res["respuestas"]) == (
        esp["visitadas"], esp["fin"], esp["errores"], esp["respuestas"])
    sin = m.recorrer(r, validar=False)
    assert {k: sin[k] for k in ("visitadas", "fin", "errores")} == esp["sin_validar"]
    assert m.fuera_de_recorrido(r, res["visitadas"]) == esp["fuera_de_recorrido"]
    ef = {pid: m.en_recorrido(pid, r) for pid in res["visitadas"]}
    assert ef == esp["en_recorrido"]
    assert [m.describir_pantalla(pid, ef[pid]) for pid in res["visitadas"]] == esp["pantallas"]
    assert {pid: m.avisos(pid, ef[pid]) for pid in res["visitadas"] if m.avisos(pid, ef[pid])} == esp["avisos"]
    assert {k: m.pantalla_de(k) for k in r} == esp["pantalla_de"]
    assert m.primera(r).pantalla == esp["primera"]
    if caso["viejo"]:
        assert _recorrer_c52(m, r) != _lo_de_c101(m, r)
    # Lo que quedó fuera no está en las respuestas del recorrido.
    assert not set(esp["fuera_de_recorrido"]) & set(res["respuestas"])


def test_r101_1_la_prueba_del_pedido_s_grilla():
    """La prueba del hueco 2: con P_APP = 1 guardada y P_WEB = 3, no se visita S_GRILLA y quedan fuera P_APP, G.a y G.b."""
    caso = {c["nombre"]: c for c in C101["casos"]}
    sin_grilla = caso["S_GRILLA: P_APP = 1 guardada y P_WEB = 3, sin la grilla"]["esperado"]
    con_grilla = caso["S_GRILLA: P_APP = 1 guardada y P_WEB = 3, con la grilla"]["esperado"]
    control = caso["S_GRILLA: control con P_WEB = 1, visita S_APP y S_GRILLA"]["esperado"]
    for e in (sin_grilla, con_grilla):
        assert e["visitadas"] == ["S_FILTRO", "S_SUC", "S_WEB", "S_CANALES", "S_CIERRE"] and e["fin"] == 3
    assert sin_grilla["fuera_de_recorrido"] == ["P_APP"]
    assert con_grilla["fuera_de_recorrido"] == ["G.a", "G.b", "P_APP"]
    assert {"S_APP", "S_GRILLA"} <= set(control["visitadas"]) and control["fuera_de_recorrido"] == []


def test_r101_1_vuelta_desmarcada_queda_fuera():
    """Caso borde C38: la vuelta de una marca desmarcada no cuenta para una condición, un texto ni una fórmula
    posteriores, y está fuera del recorrido."""
    m = Motor(DEFS["vueltas"], {}, 1)
    r = {"MM": ["1"], "RV[1]": "2", "RV[3]": "1", "OK": "1"}
    res = m.recorrer(r)
    assert res["visitadas"] == ["S_M", "S_R[1]", "S_CUENTA"] and res["fin"] == 3
    assert res["respuestas"]["GUSTA_C"] is False and "RV[3]" not in res["respuestas"]
    assert m.describir_pantalla("S_CUENTA", m.en_recorrido("S_CUENTA", r))["texto"] == "A la C: "
    assert m.fuera_de_recorrido(r, res["visitadas"]) == ["RV[3]"]
    # Si se vuelve a marcar la C, su vuelta reaparece con lo contestado (R101.2).
    otra = {**r, "MM": ["1", "3"], "PC": "porque sí"}
    assert m.recorrer(otra)["visitadas"] == ["S_M", "S_R[1]", "S_R[3]", "S_POST", "S_CUENTA"]
    assert m.en_recorrido("S_R[3]", otra)["RV[3]"] == "1"


def test_r101_1_oculta_salteada_se_conserva():
    """Caso borde C98: una oculta de una pantalla salteada no cuenta para el flujo, pero tampoco queda fuera del
    recorrido: lo contestado antes de ocultarla se conserva."""
    m = Motor(DEFS["lee"], {}, 1)
    r = {"F": "2", "A": "1", "H": "viejo"}
    res = m.recorrer(r)
    assert "S_A" not in res["visitadas"] and "H" not in res["respuestas"]
    assert m.fuera_de_recorrido(r, res["visitadas"]) == ["A"]


def test_r101_1_primera_no_lee_respuestas_guardadas():
    """La primera pantalla no la decide una respuesta guardada: S_0 se ve con A = 3, pero A se pregunta después."""
    m = Motor(DEFS["lee"], {}, 1)
    assert m.primera({"F": "1", "A": "3"}).pantalla == m.primera({}).pantalla == "S_F"
    # Lo que no es del cuestionario sí cuenta.
    d = copy.deepcopy(DEFS["lee"])
    d["bloques"][0]["pantallas"][0]["mostrar_si"] = {"op": "==", "args": [{"guia": "vuelve"}, "1"]}
    assert Motor(d, {"vuelve": "1"}, 1).primera({"A": "3"}).pantalla == "S_0"


def test_r101_1_precargada_fuera_del_recorrido_no_se_vio():
    """Caso borde C85: una precargada cuya pantalla quedó fuera no se vio; una vista cuyo origen quedó fuera es
    «sin dato» (None), no Corregida."""
    m = Motor(DEFS["lee"], {}, 1)
    r = {"F": "2", "PR": "hola", "PRQ": "otra"}
    assert m.precargas_vistas(r) == {"PRQ": None}
    assert m.precargas_vistas({**r, "F": "1"}) == {"PRQ": CORREGIDA}
    d = copy.deepcopy(DEFS["lee"])
    d["bloques"][0]["pantallas"][2]["preguntas"].append(
        {"id": "PG", "tipo": "texto", "texto": "¿Nombre?", "obligatoria": False, "precargar": {"guia": "nombre"}})
    con_guia = Motor(d, {"nombre": "Ana"}, 1)
    assert "PG" not in con_guia.precargas_vistas({"F": "2", "PG": "Ana María"})
    assert con_guia.precargas_vistas({"F": "1", "PG": "Ana María"})["PG"] == CORREGIDA


def test_r101_1_recorrer_sin_validar_no_corta():
    """El camino sin corte (cuotas y descarte): no se detiene en una pantalla con errores y sigue el flujo por omisión."""
    m = Motor(DEFS["satisfaccion_grilla"], {}, 11)
    r = {"F1": "1", "P_WEB": "3", "P_APP": "1"}
    con = m.recorrer(r)
    assert con["visitadas"] == ["S_FILTRO"] and con["errores"] and con["fin"] is None
    assert "F1" in con["respuestas"] and "P_WEB" not in con["respuestas"]
    sin = m.recorrer(r, validar=False)
    assert sin["visitadas"] == ["S_FILTRO", "S_SUC", "S_WEB", "S_CANALES", "S_CIERRE"] and sin["fin"] == 3 and not sin["errores"]
    assert m.fuera_de_recorrido(r, sin["visitadas"]) == ["P_APP"]


def test_r101_1_en_recorrido_y_de_pantalla():
    m = Motor(DEFS["satisfaccion_grilla"], {}, 11)
    r = {"F1": "1", "EDAD": 40, "P_SUC": "2", "P_WEB": "3", "P_APP": "1", "__nota": "libre", "CANALES": ["2"]}
    assert m.en_recorrido(None, r) == {"__nota": "libre"}
    # Estando en S_WEB cuenta lo anterior y lo propio; P_APP (salteada) y CANALES (posterior) no.
    assert m.en_recorrido("S_WEB", r) == {"__nota": "libre", "F1": "1", "EDAD": 40, "P_SUC": "2", "P_WEB": "3"}
    # Una pantalla a la que el camino no llega: lo caminado más lo suyo.
    assert m.en_recorrido("S_APP", r)["P_APP"] == "1"
    assert m.de_pantalla("S_GRILLA", {"G.a": "1", "G.b": "2", "P_APP": "1"}) == {"G.a": "1", "G.b": "2"}
    assert m.pantalla_de("__nota") is None and m.pantalla_de("CANALES.otro") == "S_CANALES"


def test_r101_2_navegacion():
    """R101.2: P_WEB = 1, P_APP = 1, Atrás, Atrás, P_WEB = 3, Atrás, P_WEB = 1: la pantalla de P_APP vuelve con 1.
    Lo de afuera se guarda (el almacén lo conserva) y no cuenta. Gemelo en tests/js/c101.test.mjs."""
    nav = C101["navegacion"]
    m = _motor(nav)
    almacen, pid, pila, pantallas = dict(nav["inicio"]), nav["pantalla"], [], []
    for paso in nav["pasos"]:
        if paso.get("atras"):
            pid = pila.pop()
        else:
            almacen.update(paso["responder"])
            ef = m.calcular_formulas(pid, m.en_recorrido(pid, almacen))
            assert set(m.fuera_de_recorrido(ef, m.recorrer(ef, validar=False)["visitadas"])) <= {"P_APP"}
            almacen.update(m.de_pantalla(pid, ef))
            pila.append(pid)
            pid = m.siguiente(pid, ef).pantalla
        pantallas.append(pid)
    esp = nav["esperado"]
    assert pantallas == esp["pantallas"] == ["S_APP", "S_CANALES", "S_APP", "S_WEB", "S_CANALES", "S_WEB", "S_APP"]
    assert almacen == esp["almacen"]
    assert m.en_recorrido(pid, almacen) == esp["en_recorrido"]
    assert esp["en_recorrido"]["P_APP"] == "1"


# ───────────────────────── R101.1: menos de 100 ms ─────────────────────────

def _definicion_150():
    """Unas 150 preguntas: un bloque con saltos, condiciones y textos que citan la anterior, una múltiple de 8 marcas
    que arma las vueltas de un bloque de 6 pantallas (48 instancias), grillas, fórmulas y condiciones sobre las marcas."""
    def ops(n):
        return [{"codigo": str(i), "texto": f"Opción {i}"} for i in range(1, n + 1)]
    b1 = [{"id": "S0", "preguntas": [{"id": "P0", "tipo": "simple", "texto": "P0", "opciones": ops(5)}]}]
    for i in range(1, 80):
        q = {"id": f"P{i}", "tipo": "simple", "texto": f"Pregunta {i} {{P{i - 1}.texto}}", "opciones": ops(5)}
        p = {"id": f"S{i}", "preguntas": [q]}
        if i % 5 == 0:
            p["mostrar_si"] = {"op": "!=", "args": [{"var": f"P{i - 1}"}, "5"]}
        if i % 7 == 0:
            q["opciones"][4]["ir_a"] = f"S{min(i + 3, 79)}"
        b1.append(p)
    b1.append({"id": "SM", "preguntas": [
        {"id": "MARCAS", "tipo": "multiple", "texto": "Marcas", "opciones": ops(8)},
        {"id": "NM", "tipo": "formula", "expresion": {"op": "cantidad", "args": [{"var": "MARCAS"}]}}]})
    vueltas = [{"id": f"V{j}", "preguntas": [{"id": f"VQ{j}", "tipo": "simple", "texto": f"{{iter.texto}} {j}", "opciones": ops(4)}]}
               for j in range(6)]
    b3 = []
    for i in range(80, 141):
        grilla = i % 10 == 0
        q = {"id": f"P{i}", "tipo": "grilla" if grilla else "simple", "texto": f"P{i}", "opciones": ops(5)}
        if grilla:
            q["filas"] = [{"codigo": c, "texto": c} for c in "abcdef"]
        p = {"id": f"S{i}", "preguntas": [q]}
        if i % 4 == 0:
            p["mostrar_si"] = {"op": "contiene", "args": [{"var": "MARCAS"}, str(i % 8 + 1)]}
        b3.append(p)
    b3.append({"id": "SF", "preguntas": [{"id": "TOT", "tipo": "formula", "expresion": {"op": "+", "args": [{"var": "NM"}, 1]}}]})
    d = {"formato": 1, "id": "perf", "nombre": "150 preguntas", "bloques": [
        {"id": "B1", "pantallas": b1}, {"id": "BV", "repetir": {"por": "MARCAS"}, "pantallas": vueltas}, {"id": "B3", "pantallas": b3}]}
    r = {f"P{i}": "1" for i in range(80)}
    r["MARCAS"] = [str(i) for i in range(1, 9)]
    r.update({f"VQ{j}[{c}]": "1" for c in range(1, 9) for j in range(6)})
    for i in range(80, 141):
        if i % 10 == 0:
            r.update({f"P{i}.{x}": "1" for x in "abcdef"})
        else:
            r[f"P{i}"] = "1"
    # Una rama abandonada: lo de una marca desmarcada y respuestas viejas sueltas.
    r.update({"VQ0[9]": "2", "P200": "x"})
    return d, r


def test_r101_1_recorrido_de_150_preguntas_con_vueltas_en_menos_de_100_ms():
    """R101.1: el cálculo del recorrido en el servidor tarda menos de 100 ms para un cuestionario de 150 preguntas con
    vueltas. Mediana de 7 corridas de recorrer y de en_recorrido hasta la última pantalla (lo que hace el puesto)."""
    d, r = _definicion_150()
    assert validar_definicion(d) == []
    preguntas = sum(len(p["preguntas"]) for b in d["bloques"] for p in b["pantallas"])
    assert preguntas >= 150
    m = Motor(d, {}, 1)
    res = m.recorrer(r)
    assert res["fin"] == 3 and not res["errores"] and len(res["visitadas"]) >= 150
    ultima = res["visitadas"][-1]

    def mediana(fn):
        tiempos = []
        for _ in range(7):
            t = time.perf_counter()
            fn()
            tiempos.append(time.perf_counter() - t)
        return statistics.median(tiempos)

    tiempos = {"recorrer": mediana(lambda: m.recorrer(r)), "en_recorrido": mediana(lambda: m.en_recorrido(ultima, r)),
               "recorrer sin validar": mediana(lambda: m.recorrer(r, validar=False))}
    print("tiempos del recorrido (s):", {k: round(v, 4) for k, v in tiempos.items()},
          "preguntas:", preguntas, "pantallas visitadas:", len(res["visitadas"]))
    assert max(tiempos.values()) < 0.100, tiempos


# ───────────────── servidor: validación, cuotas y descarte en cualquier final (R101.1, R101.3, R101.4) ─────────────────
# Lo que sigue necesita Postgres (INVOKE_TEST_DSN); sin él, pytest lo saltea como al resto.

def _diez():
    """Diez pantallas lineales, todas obligatorias. P3 = 9 salta a S7; S8 solo se muestra con P3 = 9 y S10 solo sin
    él. Es el ejemplo de la interrumpida de R101.4: se llega a S10 con P3 = 1 (S8 no aparece), se vuelve a S3, se
    elige 9 (salta a S7) y se corta en S8, que no se llegó a contestar."""
    pantallas = []
    for i in range(1, 11):
        ops = [{"codigo": "1", "texto": "Uno"}, {"codigo": "2", "texto": "Dos"}]
        if i == 3:
            ops.append({"codigo": "9", "texto": "Nueve", "ir_a": "S7"})
        p = {"id": f"S{i}", "preguntas": [{"id": f"P{i}", "tipo": "simple", "texto": f"¿P{i}?", "opciones": ops}]}
        if i == 8:
            p["mostrar_si"] = {"op": "==", "args": [{"var": "P3"}, "9"]}
        if i == 10:
            p["mostrar_si"] = {"op": "!=", "args": [{"var": "P3"}, "9"]}
        pantallas.append(p)
    return {"formato": 1, "id": "diez", "nombre": "Diez pantallas", "bloques": [{"id": "B", "pantallas": pantallas}]}


# Lo guardado en el ejemplo: la primera pasada hasta S10 (sin S8) y después P3 = 9.
EJEMPLO = {**{f"P{i}": "1" for i in (1, 2, 4, 5, 6, 7, 9, 10)}, "P3": "9"}
SATISFACCION = DEFS["satisfaccion_grilla"]
# P_WEB = 1, P_APP = 1 y después P_WEB = 3: P_APP queda de la rama abandonada (lo que manda paraGuardar).
SALTEADA = {"F1": "1", "EDAD": 30, "P_SUC": "1", "P_WEB": "3", "P_APP": "1"}
CON_APP = {**SALTEADA, "P_WEB": "1", "P_APP": "1"}
USA_LA_APP = {"op": "==", "args": [{"var": "P_APP"}, "1"]}


def test_r101_4_reglas_de_cada_disposicion():
    from invoke.dominio.fuera_de_recorrido import CIERRE, TRAMO, regla_de

    assert [regla_de(c, e) for c, e in ((7, "cerrar"), (5, "agendar"), (None, None), (16, "reabrir"), (15, "reabrir"))] == [TRAMO] * 5
    assert [regla_de(c, e) for c, e in ((3, "cerrar"), (4, "cerrar"), (6, "cerrar"), (20, "cerrar"), (8, "cerrar"))] == [CIERRE] * 5


def test_r101_4_tramo_y_cierre_en_el_dominio():
    """El ejemplo de la especificación con la lógica pura: la regla de tramo descarta S4 a S6 y conserva lo posterior al
    corte (S8), también S10, que hoy está fuera del camino; la de cierre lo descarta. Si el recorrido que valida llega
    al fin, no hay corte y las dos dan lo mismo."""
    from invoke.dominio.fuera_de_recorrido import CIERRE, TRAMO, descartables

    m = Motor(_diez(), {}, 1)
    assert m.recorrer(EJEMPLO)["visitadas"][-1] == "S8"
    assert descartables(m, EJEMPLO, regla=TRAMO) == ["P4", "P5", "P6"]
    assert descartables(m, EJEMPLO, regla=CIERRE) == ["P10", "P4", "P5", "P6"]
    completo = {**EJEMPLO, "P8": "1"}
    assert descartables(m, completo, regla=TRAMO) == descartables(m, completo, regla=CIERRE) == ["P10", "P4", "P5", "P6"]
    # Una vuelta que dejó de existir va en su lugar: antes del corte se descarta, después se conserva.
    v = Motor(DEFS["vueltas"], {}, 1)
    assert descartables(v, {"MM": ["1"], "RV[1]": "2", "RV[3]": "1"}, regla=TRAMO) == ["RV[3]"]


def test_r101_1_descarte_del_servidor_150_preguntas_en_menos_de_100_ms():
    """R101.1: lo que el servidor calcula al cerrar (el descarte con cada regla y el filtro de las cuotas) sobre el
    cuestionario de 150 preguntas con vueltas, mediana de 7 corridas, menos de 100 ms cada uno."""
    from invoke.dominio.fuera_de_recorrido import CIERRE, TRAMO, descartables, fuera

    d, r = _definicion_150()
    m = Motor(d, {}, 1)
    cortado = {k: v for k, v in r.items() if k != "P120"}

    def mediana(fn):
        tiempos = []
        for _ in range(7):
            t = time.perf_counter()
            fn()
            tiempos.append(time.perf_counter() - t)
        return statistics.median(tiempos)

    assert descartables(m, r, regla=CIERRE) == ["VQ0[9]"]       # P200 no es del cuestionario: no se toca
    tiempos = {"cierre": mediana(lambda: descartables(m, r, regla=CIERRE)),
               "tramo cortado": mediana(lambda: descartables(m, cortado, regla=TRAMO)),
               "cuotas": mediana(lambda: fuera(m, r))}
    print("tiempos del descarte en el servidor (s):", {k: round(v, 4) for k, v in tiempos.items()})
    assert max(tiempos.values()) < 0.100, tiempos


def _entrevista(esc, e, nombre="Ana", u=None, caso=None):
    """Un caso en mano con la llamada conectada, calificada como Contesta y la encuesta aceptada."""
    from invoke.servicios import estacion
    from tests.test_c24_c33 import CONTESTA, _caso_en_mano, _d, _llamada

    a = u or esc.usuario(nombre)
    if caso is None:
        c = _caso_en_mano(esc, a, e)
    else:
        from invoke import db
        c = caso
        db.evento(esc.cur, "caso_asignado", caso_id=c["id"], participante_id=a.participante_id)
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(esc.cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(esc.cur, a, _d(c, ll, salida="acepta"))
    return a, c, ll


def _guardar(esc, a, c, ll, *pasos):
    """Cada paso es un avance del puesto: lo que guarda (el almacén entero, como paraGuardar)."""
    from invoke.servicios import estacion

    almacen = {}
    for p in pasos:
        almacen.update(p)
        estacion.guardar_respuestas(esc.cur, a, c["id"], dict(almacen), ll)


def _descartes(cur, caso_id):
    from invoke import db

    return db.todos(cur, """SELECT datos, participante_id, autor FROM invoke.evento WHERE tipo = 'respuesta_descartada'
                            AND caso_id = %s ORDER BY id""", (caso_id,))


def _vigentes(cur, caso_id):
    from invoke.servicios import estacion

    return estacion.respuestas_vigentes(cur, caso_id)


def _ultima(cur, caso_id):
    from invoke import db

    return db.uno(cur, "SELECT codigo FROM invoke.caso_ultima_disp_enc WHERE caso_id = %s", (caso_id,))["codigo"]


def _error(fn, estado):
    from invoke.enrutador import ErrorHttp

    with pytest.raises(ErrorHttp) as e:
        fn()
    assert e.value.estado == estado, e.value.mensaje
    return e.value.mensaje


def _interrumpida_del_ejemplo(esc, e, a=None):
    """El ejemplo de R101.4 en el puesto: se llega a S10, se vuelve a S3, se elige 9 y se corta en S8."""
    from invoke import db
    from invoke.servicios import estacion
    from tests.test_c24_c33 import _d

    a, c, ll = _entrevista(esc, e, u=a)
    primera = [{f"P{i}": "1"} for i in (1, 2, 3, 4, 5, 6, 7, 9, 10)]
    _guardar(esc, a, c, ll, *primera, {"P3": "9"}, {})
    estacion.interrumpir(esc.cur, a, _d(c, ll, motivo_frecuente="corto"))
    db.evento(esc.cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll, participante_id=a.participante_id,
              datos={"causa": 16})
    return a, c, ll


@pytest.mark.usefixtures("dsn_base")
def test_r101_1_validar_fin_no_rechaza_por_respuesta_fuera_del_recorrido(cur, esc):
    """Con P_WEB = 3, P_APP = 1 vieja y la grilla sin contestar, antes el servidor visitaba S_GRILLA y rechazaba la
    completa con un 422. Ahora la acepta y descarta P_APP."""
    from invoke.servicios import estacion
    from tests.test_c24_c33 import COMPLETA, _d

    e = esc.estudio(cuestionario=SATISFACCION, modo_discado="preview")
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP, {"P_WEB": "3"}, {"CANALES": ["1"]})
    estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=COMPLETA))
    assert _ultima(cur, c["id"]) == COMPLETA
    assert _vigentes(cur, c["id"])["P_APP"] is None
    assert [(x["datos"]["variable"], x["datos"]["valor_anterior"], x["datos"]["regla"]) for x in _descartes(cur, c["id"])] == [
        ("P_APP", "1", "cierre")]


@pytest.mark.usefixtures("dsn_base")
def test_r101_1_validar_fin_no_acepta_por_respuesta_fuera_del_recorrido(cur, esc):
    """Un final (8) que solo se alcanza leyendo una respuesta salteada (P_APP) no se acepta: el flujo del recorrido
    actual termina en Completa."""
    from invoke.servicios import estacion
    from tests.test_c24_c33 import COMPLETA, _d

    d = copy.deepcopy(SATISFACCION)
    canales = next(p for b in d["bloques"] for p in b["pantallas"] if p["id"] == "S_CANALES")
    canales["siguiente"] = [{"si": USA_LA_APP, "fin": 8}]
    e = esc.estudio(cuestionario=d, modo_discado="preview")
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP, {"P_WEB": "3"}, {"CANALES": ["1"]})
    msj = _error(lambda: estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=8, motivo="no cumple")), 422)
    assert "termina con la disposición 3, no con 8" in msj
    estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=COMPLETA))
    assert _ultima(cur, c["id"]) == COMPLETA


def _con_cuota(esc, cuestionario=SATISFACCION, objetivo=0, condicion=USA_LA_APP):
    from invoke.servicios import cuotas

    e = esc.estudio(cuestionario=cuestionario, modo_discado="preview")
    q = cuotas.crear(esc.cur, e["id"], {"nombre": "usa la app", "objetivo": objetivo, "condicion": condicion})
    return e, q


@pytest.mark.usefixtures("dsn_base")
def test_r101_3_cuota_llena_con_respuesta_salteada_no_saca_fuera_de_cuota(cur, esc):
    """Cuota llena «usa la app = 1»; P_APP = 1 guardada y después salteada por P_WEB = 3: ni el control en vivo (con el
    cuerpo entero que manda el puesto) ni Fuera de Cuota la ven."""
    from invoke.servicios import estacion
    from tests.test_c24_c33 import _d

    e, _ = _con_cuota(esc)
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP, {"P_WEB": "3"})
    assert estacion.evaluar_cuotas(cur, a, c["id"], SALTEADA) == []
    assert estacion.evaluar_cuotas(cur, a, c["id"], {}) == []
    assert "ninguna cuota del caso está completa" in _error(
        lambda: estacion.terminar_encuesta(cur, a, _d(c, ll, fuera_de_cuota=True)), 409)


@pytest.mark.usefixtures("dsn_base")
def test_r101_3_cuota_con_respuesta_del_recorrido_si_saca(cur, esc):
    from invoke.servicios import estacion
    from tests.test_c24_c33 import _d

    e, _ = _con_cuota(esc)
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP)
    assert [x["nombre"] for x in estacion.evaluar_cuotas(cur, a, c["id"], CON_APP)] == ["usa la app"]
    estacion.terminar_encuesta(cur, a, _d(c, ll, fuera_de_cuota=True))
    assert _ultima(cur, c["id"]) == 6
    # La respuesta que llenó la cuota no se descarta: está en el camino de las cuotas y del descarte.
    assert _vigentes(cur, c["id"])["P_APP"] == "1" and not _descartes(cur, c["id"])


@pytest.mark.usefixtures("dsn_base")
def test_r101_3_ruta_cuotas_filtra_en_el_servidor(cur, esc, monkeypatch):
    from tests.test_api import pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e, _ = _con_cuota(esc)
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP, {"P_WEB": "3"})
    st, r = pedir("POST", f"/api/estacion/casos/{c['id']}/cuotas", a.uid, {"respuestas": SALTEADA})
    assert (st, r) == (200, [])
    st, r = pedir("POST", f"/api/estacion/casos/{c['id']}/cuotas", a.uid, {"respuestas": CON_APP})
    assert st == 200 and [x["nombre"] for x in r] == ["usa la app"]


@pytest.mark.usefixtures("dsn_base")
def test_r101_3_conservar_tampoco_cuenta_para_cuotas(cur, esc):
    from invoke.servicios import estacion
    from tests.test_c24_c33 import _d

    d = copy.deepcopy(SATISFACCION)
    d["fuera_de_recorrido"] = "conservar"
    e, _ = _con_cuota(esc, d)
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP, {"P_WEB": "3"})
    assert estacion.evaluar_cuotas(cur, a, c["id"], SALTEADA) == []
    _error(lambda: estacion.terminar_encuesta(cur, a, _d(c, ll, fuera_de_cuota=True)), 409)
    assert _vigentes(cur, c["id"])["P_APP"] == "1"


@pytest.mark.usefixtures("dsn_base")
def test_r101_3_cuota_avance_no_cambia(cur, esc):
    """cuota_avance cuenta completas, que quedan limpias: una Completa con P_APP salteada no suma a «usa la app»; una
    con P_APP en el recorrido sí."""
    from invoke import db
    from invoke.servicios import estacion
    from tests.test_c24_c33 import COMPLETA, _d

    e, q = _con_cuota(esc, objetivo=10)

    def logradas():
        return db.uno(cur, "SELECT logradas FROM invoke.cuota_avance WHERE cuota_id = %s", (q["id"],))["logradas"]

    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP, {"P_WEB": "3"}, {"CANALES": ["1"]})
    estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=COMPLETA))
    assert logradas() == 0
    b, c2, ll2 = _entrevista(esc, e, "Beto")
    _guardar(esc, b, c2, ll2, CON_APP, {"CANALES": ["1"], "G.a": "1", "G.b": "2"})
    estacion.terminar_encuesta(cur, b, _d(c2, ll2, codigo=COMPLETA))
    assert logradas() == 1


@pytest.mark.usefixtures("dsn_base")
@pytest.mark.parametrize("final", ["fuera_de_cuota", "rechazo", "filtro"])
def test_r101_4_fuera_de_cuota_rechazo_y_filtro_no_exportan_ramas_abandonadas(cur, esc, final):
    from invoke.servicios import estacion, exportacion
    from tests.test_c24_c33 import CONTESTA, _d

    e, _ = _con_cuota(esc, condicion={"op": "==", "args": [{"var": "P_SUC"}, "1"]})
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP, {"P_WEB": "3"})
    if final == "fuera_de_cuota":
        estacion.terminar_encuesta(cur, a, _d(c, ll, fuera_de_cuota=True))
        codigo, fuera = 6, {"P_APP": "1"}
    elif final == "rechazo":
        # Rechazada a mitad de la entrevista, por la ruta general de clasificación (/api/estacion/finalizar).
        estacion.finalizar(cur, a, _d(c, ll, disposicion_telefono=CONTESTA, disposicion_encuesta=4))
        codigo, fuera = 4, {"P_APP": "1"}
    else:
        _guardar(esc, a, c, ll, {**CON_APP, "P_WEB": "3", "F1": "2"})
        estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=20, motivo="no usa el servicio"))
        codigo, fuera = 20, {"P_SUC": "1", "P_WEB": "3", "P_APP": "1"}
    assert _ultima(cur, c["id"]) == codigo
    v = _vigentes(cur, c["id"])
    assert all(v[k] is None for k in fuera) and v["F1"] is not None
    assert {x["datos"]["variable"]: x["datos"]["valor_anterior"] for x in _descartes(cur, c["id"])} == fuera
    assert {x["datos"]["regla"] for x in _descartes(cur, c["id"])} == {"cierre"}
    _, filas, _ = exportacion.datos(cur, e["id"], solo_completas=False)
    fila = next(f for f in filas if f["caso_id"] == c["id"])
    assert all(fila[k] is None for k in fuera)


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_interrumpida_descarta_lo_salteado_del_tramo_y_conserva_lo_posterior(cur, esc):
    """El ejemplo de la especificación: se descartan las respuestas de S4 a S6; las de S9 y S10 se conservan."""
    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    a, c, ll = _interrumpida_del_ejemplo(esc, e)
    assert _ultima(cur, c["id"]) == 7
    v = _vigentes(cur, c["id"])
    assert [v[f"P{i}"] for i in (4, 5, 6)] == [None] * 3
    assert v["P9"] == v["P10"] == "1" and v["P3"] == "9" and v["P7"] == "1"
    ev = _descartes(cur, c["id"])
    assert [(x["datos"]["variable"], x["datos"]["valor_anterior"], x["datos"]["regla"]) for x in ev] == [
        ("P4", "1", "tramo"), ("P5", "1", "tramo"), ("P6", "1", "tramo")]
    assert {x["participante_id"] for x in ev} == {a.participante_id}


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_agendada_usa_la_regla_de_tramo(cur, esc):
    from invoke import db
    from invoke.servicios import estacion
    from tests.test_c24_c33 import _d

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, *[{f"P{i}": "1"} for i in (1, 2, 3, 4, 5, 6, 7, 9, 10)], {"P3": "9"})
    t = db.uno(cur, "SELECT now() + interval '1 hour' AS d, now() + interval '2 hours' AS h")
    estacion.agendar(cur, a, _d(c, ll, agenda={"desde": t["d"].isoformat(), "hasta": t["h"].isoformat(), "clase": "soft"}))
    assert _ultima(cur, c["id"]) == 5
    assert [x["datos"]["variable"] for x in _descartes(cur, c["id"])] == ["P4", "P5", "P6"]
    assert _vigentes(cur, c["id"])["P10"] == "1"


def _retomar(esc, c):
    """La supervisión reabre el caso con una disposición de efecto `reabrir` (18; la 15 y la 16 no están en el
    diccionario vigente): vuelve a la cola para una nueva llamada."""
    from invoke.servicios import supervision

    sup = esc.usuario("Sup", ("supervisor",))
    supervision.aplicar_estado_extendido(esc.cur, sup, c["id"], 18, "retomar la entrevista")
    return sup


@pytest.mark.usefixtures("dsn_base")
def test_r101_2_retomar_recupera_lo_conservado(cur, esc):
    """R101.2: al retomar una interrumpida, lo conservado (posterior al corte) vuelve con su valor; lo salteado del
    tramo, nulo."""
    from invoke.servicios import estacion

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    a, c, _ = _interrumpida_del_ejemplo(esc, e)
    _retomar(esc, c)
    a2, _, _ = _entrevista(esc, e, u=a, caso=c)
    r = estacion.respuestas_del_caso(cur, a2, c["id"])
    assert r["P9"] == r["P10"] == "1" and [r[f"P{i}"] for i in (4, 5, 6)] == [None] * 3
    # Si vuelve a la rama original, S10 reaparece con lo que había contestado.
    m = Motor(_diez(), {}, c["id"])
    assert m.en_recorrido("S10", {**r, "P3": "1", "P4": "1", "P5": "1", "P6": "1"})["P10"] == "1"


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_descarte_idempotente_al_reinterrumpir(cur, esc):
    from invoke.servicios import estacion
    from tests.test_c24_c33 import _d

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    a, c, _ = _interrumpida_del_ejemplo(esc, e)
    antes = len(_descartes(cur, c["id"]))
    _retomar(esc, c)
    a, _, ll = _entrevista(esc, e, u=a, caso=c)
    estacion.interrumpir(cur, a, _d(c, ll, motivo_frecuente="corto"))
    assert _ultima(cur, c["id"]) == 7 and len(_descartes(cur, c["id"])) == antes == 3


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_calificar_encuesta_en_recall_cierra_y_descarta(cur, esc):
    """Una interrumpida que conservó lo posterior al corte, retomada y rechazada en la nueva llamada («Calificar
    encuesta», 4): se cierra con la regla de cierre y se descarta lo que seguía fuera del recorrido (S10)."""
    from invoke.servicios import estacion
    from tests.test_c24_c33 import CONTESTA, _d, _llamada

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    a, c, _ = _interrumpida_del_ejemplo(esc, e)
    _retomar(esc, c)
    from invoke import db
    db.evento(cur, "caso_asignado", caso_id=c["id"], participante_id=a.participante_id)
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(cur, a, _d(c, ll, salida="4"))
    assert _ultima(cur, c["id"]) == 4
    ev = _descartes(cur, c["id"])
    assert [(x["datos"]["variable"], x["datos"]["regla"]) for x in ev[3:]] == [("P10", "cierre")]
    assert _vigentes(cur, c["id"])["P10"] is None and _vigentes(cur, c["id"])["P9"] == "1"


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_sin_respuestas_no_escribe_nada(cur, esc):
    from invoke.servicios import estacion
    from tests.test_c24_c33 import CONTESTA, _caso_en_mano, _d, _llamada

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(cur, a, _d(c, ll, salida="4"))
    assert _ultima(cur, c["id"]) == 4 and not _descartes(cur, c["id"]) and _vigentes(cur, c["id"]) == {}


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_error_de_expresion_no_bloquea_interrumpir(cur, esc):
    """Una expresión inválida en el cuestionario no impide cerrar una interrumpida: se cierra sin descarte."""
    from invoke.servicios import estacion
    from tests.test_c24_c33 import _d

    d = _diez()
    d["bloques"][0]["pantallas"][1]["mostrar_si"] = {"op": "no_existe", "args": []}
    e = esc.estudio(cuestionario=d, modo_discado="preview")
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, {"P1": "1", "P2": "1", "P3": "1"})
    estacion.interrumpir(cur, a, _d(c, ll, motivo_frecuente="corto"))
    assert _ultima(cur, c["id"]) == 7 and not _descartes(cur, c["id"])


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_conservar_marca_en_la_exportacion_los_no_completos(cur, esc):
    """Con conservar no se descarta en ningún final, y la columna fuera_de_recorrido de la exportación lista las
    variables con la misma regla que el descarte: en la interrumpida, S4 a S6 pero no S10 (posterior al corte)."""
    from invoke.servicios import estacion, exportacion
    from tests.test_c24_c33 import _d

    d = _diez()
    d["fuera_de_recorrido"] = "conservar"
    e = esc.estudio(cuestionario=d, modo_discado="preview")
    _, c, _ = _interrumpida_del_ejemplo(esc, e)
    # Un caso del mismo estudio que termina como Rechazada con la regla de cierre: S10 sí cuenta como fuera.
    b, c2, ll2 = _entrevista(esc, e, "Beto")
    _guardar(esc, b, c2, ll2, *[{f"P{i}": "1"} for i in (1, 2, 3, 4, 5, 6, 7, 9, 10)], {"P3": "9"})
    estacion.finalizar(cur, b, _d(c2, ll2, disposicion_telefono=4, disposicion_encuesta=4))
    assert not _descartes(cur, c["id"]) and not _descartes(cur, c2["id"])
    assert _vigentes(cur, c["id"])["P4"] == "1"
    columnas, filas, _ = exportacion.datos(cur, e["id"], solo_completas=False)
    por_caso = {f["caso_id"]: f for f in filas}
    assert "fuera_de_recorrido" in columnas
    assert por_caso[c["id"]]["fuera_de_recorrido"] == "P4 P5 P6"
    assert por_caso[c2["id"]]["fuera_de_recorrido"] == "P10 P4 P5 P6"
    assert por_caso[c["id"]]["P4"] == "1"


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_promover_parcial_limpia_lo_que_quedo_fuera(cur, esc):
    """La promoción 7 → 3 aplica la regla de cierre: lo conservado fuera del recorrido (S10) no llega a la Completa ni
    a cuota_avance. El hecho lleva al supervisor como autor y no lleva participante."""
    from invoke import db
    from invoke.servicios import supervision

    e, q = _con_cuota(esc, _diez(), objetivo=10, condicion={"op": "==", "args": [{"var": "P10"}, "1"]})
    _, c, _ = _interrumpida_del_ejemplo(esc, e)
    sup = esc.usuario("Sup", ("supervisor",))
    supervision.promover_parcial(cur, sup, c["id"], "la terminó por teléfono")
    assert _ultima(cur, c["id"]) == 3
    ev = _descartes(cur, c["id"])[3:]
    assert [(x["datos"]["variable"], x["datos"]["regla"], x["datos"]["origen"]) for x in ev] == [("P10", "cierre", "promocion")]
    assert ev[0]["autor"] == sup.uid and ev[0]["participante_id"] is None
    assert db.uno(cur, "SELECT logradas FROM invoke.cuota_avance WHERE cuota_id = %s", (q["id"],))["logradas"] == 0


@pytest.mark.usefixtures("dsn_base")
def test_parciales_no_cuenta_nulos_de_descarte(cur, esc):
    from invoke.servicios import supervision

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    _, c, _ = _interrumpida_del_ejemplo(esc, e)
    fila = next(f for f in supervision.parciales(cur, e["id"]) if f["caso_id"] == c["id"])
    # P1, P2, P3, P7, P9 y P10: los tres nulos del descarte (P4 a P6) no cuentan.
    assert fila["respuestas"] == 6


# ───────────────────────── R101.2: el link de prueba (paso del puesto) ─────────────────────────

@pytest.mark.usefixtures("dsn_base")
def test_r101_2_link_de_prueba_vuelve_a_la_rama(cur, esc, monkeypatch):
    """R101.1 y R101.2 en el link de prueba (pruebas.pantalla): P_WEB = 1, P_APP = 1, Atrás, Atrás, P_WEB = 3,
    Atrás, P_WEB = 1. Lo de la rama abandonada se guarda en la entrevista, no cuenta para el salto (S_GRILLA pide
    «P_APP = 1» y no se visita) y la pantalla de P_APP vuelve con 1. El navegador manda su almacén entero, como
    prueba.js: el servidor toma solo lo de la pantalla."""
    from invoke.servicios import cuestionarios
    from tests.test_c54_c59 import _crear_link, _publico

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    u = esc.usuario("Inv", roles=("investigador",))
    e = esc.estudio()
    # Sin propiedades de guía: el link no se crea si el catálogo no tiene las que el cuestionario cita.
    sin_guia = re.sub(r"\{guia\.\w+\}", "X", json.dumps(SATISFACCION, ensure_ascii=False))
    b = cuestionarios.guardar(cur, e["id"], json.loads(sin_guia), u.uid)
    token = _crear_link(u, b["id"])["token"]
    estado, s = _publico("/api/prueba/empezar", {"token": token, "guia": {}})
    assert estado == 200 and s["pantalla"] == "S_FILTRO", s
    almacen = {}

    def responder(pantalla, r):
        almacen.update(r)
        estado, x = _publico("/api/prueba/pantalla", {"token": token, "entrevista": s["entrevista"], "pantalla": pantalla,
                                                      "respuestas": dict(almacen)})
        assert estado == 200, x
        return x

    def atras():
        estado, x = _publico("/api/prueba/atras", {"token": token, "entrevista": s["entrevista"]})
        assert estado == 200, x
        return x

    assert responder("S_FILTRO", {"F1": "1", "EDAD": 40})["pantalla"] == "S_SUC"
    assert responder("S_SUC", {"P_SUC": "2"})["pantalla"] == "S_WEB"
    assert responder("S_WEB", {"P_WEB": "1"})["pantalla"] == "S_APP"
    assert responder("S_APP", {"P_APP": "1"})["pantalla"] == "S_CANALES"
    assert atras()["pantalla"] == "S_APP"
    assert atras()["pantalla"] == "S_WEB"
    x = responder("S_WEB", {"P_WEB": "3"})
    assert x["pantalla"] == "S_CANALES" and x["respuestas"]["P_APP"] == "1", "se guarda y no cuenta"
    # S_GRILLA («P_APP = 1») no se visita: P_APP quedó fuera del recorrido.
    assert responder("S_CANALES", {"CANALES": ["2"]})["pantalla"] == "S_CIERRE"
    assert atras()["pantalla"] == "S_CANALES"
    assert atras()["pantalla"] == "S_WEB"
    x = responder("S_WEB", {"P_WEB": "1"})
    assert x["pantalla"] == "S_APP" and x["respuestas"]["P_APP"] == "1"
    m = Motor(x["definicion"], x["guia"], x["semilla"], x["textos"])
    assert m.en_recorrido("S_APP", x["respuestas"])["P_APP"] == "1"
    # Lo que el navegador manda de otra pantalla no pisa el almacén.
    estado, _ = _publico("/api/prueba/pantalla", {"token": token, "entrevista": s["entrevista"], "pantalla": "S_APP",
                                                 "respuestas": {"P_APP": "2", "P_SUC": "1"}})
    assert estado == 200
    assert db_respuestas(cur, s["entrevista"]) == {**x["respuestas"], "P_APP": "2"}


def db_respuestas(cur, clave):
    from invoke import db
    return db.uno(cur, "SELECT respuestas FROM invoke.entrevista_prueba WHERE clave = %s::uuid", (clave,))["respuestas"]
