"""C101: las respuestas que quedan fuera del recorrido (specs/INVOKE 2 — C101 respuestas que quedan fuera del recorrido.md).

Paso del motor (R101.1 y R101.2 en los dos motores): la batería compartida tests/compartidos/fuera_de_recorrido.json
corre acá contra cuestionario.py y en tests/js/c101.test.mjs contra motor.js, con la misma salida.
"""
import copy
import json
import pathlib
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
