"""C101: las respuestas que quedan fuera del recorrido (specs/INVOKE 2 — C101 respuestas que quedan fuera del recorrido.md).

Paso del motor (R101.1 y R101.2 en los dos motores): la batería compartida tests/compartidos/fuera_de_recorrido.json
corre acá contra cuestionario.py y en tests/js/c101.test.mjs contra motor.js, con la misma salida.

Paso del servidor (R101.1 en _validar_fin, R101.3 y R101.4): validación, cuotas y descarte en cualquier final
(invoke/dominio/fuera_de_recorrido.py e invoke/servicios/fuera_de_recorrido.py), con Postgres.

Paso del informe (R101.5): el informe de los casos ya tomados, su Excel, el segundo plano, la limpieza y la 0046.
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

# Las formas del cuestionario de 150 preguntas: (marcas, pantallas por vuelta, texto de cada marca). La de 8 × 6 es la
# liviana; 20 × 10 da 200 instancias de vuelta y la de 12 × 10 cita otra respuesta en el texto de cada marca, que es lo
# que nombra cada vuelta (lo más caro de recalcular en cada pantalla antes de memorizar las vueltas).
FORMAS_150 = [(8, 6, "Opción {i}"), (20, 10, "Opción {i}"), (12, 10, "Marca {i} ({{P1.texto}})"),
              (20, 10, "Marca {i} ({{P1.texto}})")]


def _definicion_150(marcas=8, por_vuelta=6, texto_marca="Opción {i}"):
    """Unas 150 preguntas: un bloque con saltos, condiciones y textos que citan la anterior, una múltiple de `marcas`
    marcas que arma las vueltas de un bloque de `por_vuelta` pantallas, grillas, fórmulas y condiciones sobre las
    marcas."""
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
        {"id": "MARCAS", "tipo": "multiple", "texto": "Marcas",
         "opciones": [{"codigo": str(i), "texto": texto_marca.format(i=i)} for i in range(1, marcas + 1)]},
        {"id": "NM", "tipo": "formula", "expresion": {"op": "cantidad", "args": [{"var": "MARCAS"}]}}]})
    vueltas = [{"id": f"V{j}", "texto": "Sobre {iter.texto}",
                "preguntas": [{"id": f"VQ{j}", "tipo": "simple", "texto": f"{{iter.texto}} {j}", "opciones": ops(4)}]}
               for j in range(por_vuelta)]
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
    r["MARCAS"] = [str(i) for i in range(1, marcas + 1)]
    r.update({f"VQ{j}[{c}]": "1" for c in range(1, marcas + 1) for j in range(por_vuelta)})
    for i in range(80, 141):
        if i % 10 == 0:
            r.update({f"P{i}.{x}": "1" for x in "abcdef"})
        else:
            r[f"P{i}"] = "1"
    # Una rama abandonada: lo de una marca desmarcada y respuestas viejas sueltas.
    r.update({f"VQ0[{marcas + 1}]": "2", "P200": "x"})
    return d, r


def _mediana(fn, n=7):
    tiempos = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        tiempos.append(time.perf_counter() - t)
    return statistics.median(tiempos)


@pytest.mark.parametrize("forma", FORMAS_150, ids=lambda f: f"{f[0]}x{f[1]}" + (" con texto" if "P1.texto" in f[2] else ""))
def test_r101_1_recorrido_de_150_preguntas_con_vueltas_en_menos_de_100_ms(forma):
    """R101.1: el cálculo del recorrido en el servidor tarda menos de 100 ms para un cuestionario de 150 preguntas con
    vueltas. Mediana de 7 corridas de recorrer (validando y sin validar) y de en_recorrido hasta la última pantalla (lo
    que hace el puesto), cada una con un motor nuevo, como en el servidor (las vueltas memorizadas no pasan de una
    corrida a otra)."""
    d, r = _definicion_150(*forma)
    assert validar_definicion(d) == []
    preguntas = sum(len(p["preguntas"]) for b in d["bloques"] for p in b["pantallas"])
    assert preguntas >= 150
    res = Motor(d, {}, 1).recorrer(r)
    assert res["fin"] == 3 and not res["errores"] and len(res["visitadas"]) >= 150
    ultima = res["visitadas"][-1]
    tiempos = {"recorrer": _mediana(lambda: Motor(d, {}, 1).recorrer(r)),
               "en_recorrido": _mediana(lambda: Motor(d, {}, 1).en_recorrido(ultima, r)),
               "recorrer sin validar": _mediana(lambda: Motor(d, {}, 1).recorrer(r, validar=False))}
    print("tiempos del recorrido (s):", {k: round(v, 4) for k, v in tiempos.items()},
          "preguntas:", preguntas, "pantallas visitadas:", len(res["visitadas"]))
    assert max(tiempos.values()) < 0.100, tiempos


def test_r101_1_vueltas_memorizadas_no_cambian_el_resultado():
    """C101: las vueltas se memorizan por bloque con las respuestas que se leyeron (sin cambio de semántica). Un mismo
    motor da lo mismo que uno nuevo con otras marcas, con otro texto de la respuesta que nombra cada vuelta y con un
    valor del mismo texto pero de otro tipo (1 y «1» no son lo mismo)."""
    d, r = _definicion_150(4, 3, "Marca {i} ({{P1.texto}})")
    m = Motor(d, {}, 1)
    for x in ({}, {"MARCAS": ["2", "4"]}, {"P1": "3"}, {"MARCAS": ["2", "4"], "P1": "3"}, {"P1": 3}, {"MARCAS": []}, {}):
        rr = {**r, **x}
        assert m.recorrer(rr) == Motor(d, {}, 1).recorrer(rr), x
        assert m.iteracion("V0[2]", rr) == Motor(d, {}, 1).iteracion("V0[2]", rr), x
    assert m.iteracion("V0[2]", {**r, "P1": "3"})["texto"] == "Marca 2 (Opción 3)"
    # Una vuelta que lee la propia vuelta: la vista de la vuelta no copia r y sigue leyendo P6 como P6[codigo].
    v = Motor(DEFS["vueltas"], {}, 1)
    it = v.iteracion("S_R[3]", {"MM": ["3"]})
    assert v.texto("{RV} {RV.texto} {iter.texto}", {"MM": ["3"], "RV[3]": "1", "RV": "x"}, it=it) == "1 Sí Marca C"
    assert v.texto("{RV}", {"MM": ["3"], "RV": "x"}, it=it) == "x"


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


@pytest.mark.parametrize("forma", FORMAS_150, ids=lambda f: f"{f[0]}x{f[1]}" + (" con texto" if "P1.texto" in f[2] else ""))
def test_r101_1_descarte_del_servidor_150_preguntas_en_menos_de_100_ms(forma):
    """R101.1: lo que el servidor calcula al cerrar (el descarte con cada regla y el filtro de las cuotas) sobre el
    cuestionario de 150 preguntas con vueltas, mediana de 7 corridas con un motor nuevo, menos de 100 ms cada uno. Al
    cerrar una Completa el servidor valida (recorrer) y descarta: también se mide esa suma."""
    from invoke.dominio.fuera_de_recorrido import CIERRE, TRAMO, descartables, fuera

    d, r = _definicion_150(*forma)
    cortado = {k: v for k, v in r.items() if k != "P120"}
    marcas = forma[0]
    assert descartables(Motor(d, {}, 1), r, regla=CIERRE) == [f"VQ0[{marcas + 1}]"]   # P200 no es del cuestionario

    def completa():
        m = Motor(d, {}, 1)
        m.recorrer(r)
        descartables(m, r, regla=CIERRE)

    tiempos = {"cierre": _mediana(lambda: descartables(Motor(d, {}, 1), r, regla=CIERRE)),
               "tramo cortado": _mediana(lambda: descartables(Motor(d, {}, 1), cortado, regla=TRAMO)),
               "cuotas": _mediana(lambda: fuera(Motor(d, {}, 1), r)),
               "validar y descartar una completa": _mediana(completa)}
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


# ───────────────── R101.5: el informe de los casos ya tomados y la limpieza (paso del informe) ─────────────────

def test_r101_5_completa_inconsistente_en_el_dominio():
    """La prueba del pedido: una completa tomada con C52 visitó S_GRILLA porque P_APP = 1 (salteada) la habilitaba.
    C52 dejó P_APP en nulo; con su valor anterior, el recorrido de entonces visita S_GRILLA y el actual no."""
    from invoke.dominio.fuera_de_recorrido import completas_inconsistentes, recorrido_historico

    m = Motor(SATISFACCION, {}, 1)
    viejas = {**SALTEADA, "CANALES": ["1"], "G.a": "1", "G.b": "2"}
    assert "S_GRILLA" in recorrido_historico(m, viejas)["visitadas"]
    assert completas_inconsistentes(m, viejas) == [{"pantalla": "S_GRILLA", "habilitada_por": [{"variable": "P_APP", "valor": "1"}]}]
    assert completas_inconsistentes(m, {**viejas, "P_WEB": "1"}) == [], "con P_WEB = 1, S_APP está en el camino"
    vigentes = {**viejas, "P_APP": None}
    assert completas_inconsistentes(m, viejas, vigentes)[0]["pantalla"] == "S_GRILLA", "la grilla quedó contestada"
    # Una completa tomada con C101: S_GRILLA no se mostró (no hay grilla) y R101.4 descartó P_APP al cerrar.
    despues = {k: v for k, v in vigentes.items() if not k.startswith("G.")}
    assert completas_inconsistentes(m, {**despues, "P_APP": "1"}, despues) == []


def test_r101_5_el_prefiltro_no_pierde_casos():
    """El prefiltro de SQL deja afuera los casos en que ninguna variable cambió. Se apoya en esto: una entrevista que
    contestó cada pantalla una sola vez, siguiendo el flujo, no tiene nada fuera del recorrido. Con entrevistas al
    azar sobre la batería C101 (sin volver atrás) nunca hay nada fuera; las que cambian una respuesta con salto, sí,
    y además tienen dos filas en esa variable."""
    import random

    from invoke.dominio.fuera_de_recorrido import fuera

    azar = random.Random(101)
    for nombre in ("satisfaccion_grilla", "vueltas"):
        d = DEFS[nombre]
        for semilla in range(40):
            m = Motor(d, {}, semilla)
            r: dict = {}
            paso, vistas = m.primera(r), set()
            while paso.pantalla is not None and paso.pantalla not in vistas:
                pid = paso.pantalla
                vistas.add(pid)
                for q in m.preguntas(pid, m.en_recorrido(pid, r)):
                    if q["tipo"] in ("simple", "multiple") and q.get("opciones"):
                        cod = azar.choice(q["opciones"])["codigo"]
                        r[q["id"]] = [cod] if q["tipo"] == "multiple" else cod
                    elif q["tipo"] == "numero":
                        r[q["id"]] = azar.randint(18, 80)
                paso = m.siguiente(pid, m.calcular_formulas(pid, m.en_recorrido(pid, r)))
            assert fuera(m, r) == [], (nombre, semilla, r)
    m = Motor(SATISFACCION, {}, 1)
    assert fuera(m, SALTEADA) == ["P_APP"]      # P_WEB pasó de 1 a 3: dos filas, entra al prefiltro


def _sin_descarte(monkeypatch):
    """Los casos de antes de C101: al cerrar no se descartaba nada salvo en Completa (lo emula quien llama)."""
    from invoke.servicios import fuera_de_recorrido as fdr

    monkeypatch.setattr(fdr, "descartar", lambda *a, **k: [])
    monkeypatch.setattr(fdr, "descartar_sin_frenar", lambda *a, **k: [])
    # Antes de C101 el puesto no marcaba sus disposiciones con el recorrido actual (R101.5).
    monkeypatch.setattr(fdr, "MARCA_RECORRIDO", {})


def _tomados_antes(esc, monkeypatch, e):
    """Tres casos de _diez cerrados antes de C101, con la vuelta atrás del ejemplo: una Interrumpida (7), una
    Rechazada (4) y una Completa que dejó S10 fuera del recorrido pero no visitó nada de más (S10 no es una pantalla
    de más: con P3 = 9 tampoco se mostraba antes). Devuelve (interrumpida, rechazada, completa)."""
    from invoke.servicios import estacion
    from tests.test_c24_c33 import COMPLETA, _d

    primera = [{f"P{i}": "1"} for i in (1, 2, 3, 4, 5, 6, 7, 9, 10)]
    with monkeypatch.context() as mp:
        _sin_descarte(mp)
        _, c7, _ = _interrumpida_del_ejemplo(esc, e)
        b, c4, ll4 = _entrevista(esc, e, "Beto")
        _guardar(esc, b, c4, ll4, *primera, {"P3": "9"})
        estacion.finalizar(esc.cur, b, _d(c4, ll4, disposicion_telefono=4, disposicion_encuesta=4))
        k, c3, ll3 = _entrevista(esc, e, "Caro")
        _guardar(esc, k, c3, ll3, *primera, {"P3": "9"}, {"P8": "1"})
        estacion.terminar_encuesta(esc.cur, k, _d(c3, ll3, codigo=COMPLETA))
    return c7, c4, c3


def _admin(esc):
    return esc.usuario("Adm", ("administrador",))


def _esperado(d):
    return {"huella": d["huella"], "casos": d["totales"]["casos"], "variables": d["totales"]["variables"],
            "caso_ids": [f["caso_id"] for f in d["no_completos"] if f["limpiable"]]}


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_informe_lista_no_completas_con_disposicion_variables_y_valores(cur, esc, monkeypatch):
    """Casos tomados antes del cambio (se guarda dos veces para reproducir la vuelta atrás): la Interrumpida lista lo
    salteado del tramo (S4 a S6, regla de tramo) y la Rechazada todo lo de fuera (S10 también, regla de cierre). La
    Completa con todas sus pantallas en el camino no aparece."""
    from invoke.servicios import fuera_de_recorrido as fdr

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    c7, c4, _ = _tomados_antes(esc, monkeypatch, e)
    d = fdr.informe(cur, e["id"])
    filas = {f["caso_id"]: f for f in d["no_completos"]}
    assert set(filas) == {c7["id"], c4["id"]}
    assert (filas[c7["id"]]["disposicion"], filas[c7["id"]]["regla"]) == (7, "tramo")
    assert filas[c7["id"]]["variables"] == [{"variable": f"P{i}", "valor": "1"} for i in (4, 5, 6)]
    assert (filas[c4["id"]]["disposicion"], filas[c4["id"]]["regla"]) == (4, "cierre")
    assert [v["variable"] for v in filas[c4["id"]]["variables"]] == ["P10", "P4", "P5", "P6"]
    assert filas[c4["id"]]["etiqueta"] and all(f["limpiable"] and f["nota"] is None for f in filas.values())
    assert d["completas_inconsistentes"] == [] and d["revisados"] == 3
    assert d["totales"] == {"casos": 2, "variables": 7} and d["puede_limpiar"] and not d["conservar"]


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_completa_inconsistente_muestra_la_pantalla_de_mas_y_la_respuesta_que_la_habilito(cur, esc, monkeypatch):
    """La prueba del pedido en la base: la completa se tomó con el motor viejo (mostró S_GRILLA por P_APP = 1, que
    quedó salteada) y C52 dejó P_APP en nulo. El informe la señala con S_GRILLA y P_APP = 1, y no la ofrece limpiar."""
    from invoke import db
    from invoke.servicios import estacion
    from invoke.servicios import fuera_de_recorrido as fdr
    from tests.test_c24_c33 import COMPLETA, _d

    e = esc.estudio(cuestionario=SATISFACCION, modo_discado="preview")
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP, {"P_WEB": "3"}, {"CANALES": ["1"]}, {"G.a": "1", "G.b": "2"})
    with monkeypatch.context() as mp:
        _sin_descarte(mp)
        estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=COMPLETA))
    # Lo que hacía C52 al aceptarla con el motor viejo: P_APP fuera de su recorrido, en nulo con su evento.
    q = db.uno(cur, "SELECT id FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (e["id"],))["id"]
    cur.execute("INSERT INTO invoke.respuesta (caso_id, cuestionario_id, participante_id, llamada_id, variable, valor) "
                "VALUES (%s, %s, %s, %s, 'P_APP', NULL)", (c["id"], q, a.participante_id, ll))
    db.evento(cur, "respuesta_descartada", caso_id=c["id"], participante_id=a.participante_id, llamada_id=ll,
              datos={"variable": "P_APP", "valor_anterior": "1"})
    d = fdr.informe(cur, e["id"])
    assert d["no_completos"] == [] and d["totales"] == {"casos": 0, "variables": 0} and not d["puede_limpiar"]
    assert d["completas_inconsistentes"] == [{"caso_id": c["id"], "identificador": c["identificador"], "pantalla": "S_GRILLA",
                                              "habilitada_por": [{"variable": "P_APP", "valor": "1"}]}]


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_solo_un_administrador_puede_limpiar(cur, esc, monkeypatch):
    """Por la ruta, el investigador y el supervisor reciben 403 (el investigador sí ve el informe). En la base, un
    INSERT directo del hecho con un autor que no es administrador lo rechaza el disparador de 0046, igual que uno
    sin estudio o con caso."""
    import psycopg

    from invoke import db
    from tests.test_api import pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    _tomados_antes(esc, monkeypatch, e)
    inv, sup, adm = esc.usuario("Inv", ("investigador",)), esc.usuario("Sup", ("supervisor",)), _admin(esc)
    st, d = pedir("GET", f"/api/estudios/{e['id']}/fuera-de-recorrido", inv.uid)
    assert st == 200 and d["totales"]["casos"] == 2
    assert pedir("GET", f"/api/estudios/{e['id']}/fuera-de-recorrido", sup.uid)[0] == 403
    for u in (inv, sup):
        assert pedir("POST", f"/api/estudios/{e['id']}/fuera-de-recorrido/limpiar", u.uid, _esperado(d))[0] == 403
    for autor, estudio, caso in ((inv.uid, e["id"], None), (adm.uid, None, None), (adm.uid, e["id"], d["no_completos"][0]["caso_id"])):
        with pytest.raises(psycopg.Error), cur.connection.transaction():
            db.evento(cur, "limpieza_fuera_de_recorrido", estudio_id=estudio, caso_id=caso, autor=autor, datos={})
    db.evento(cur, "limpieza_fuera_de_recorrido", estudio_id=e["id"], autor=adm.uid, datos={})


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_la_limpieza_se_confirma_con_el_total_de_casos_y_variables(cur, esc, monkeypatch):
    """Lo que se limpia es lo que se confirmó: con otra huella, otros totales o un caso que cambió desde el informe,
    409 y no se escribe nada."""
    from invoke.servicios import fuera_de_recorrido as fdr

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    c7, _, _ = _tomados_antes(esc, monkeypatch, e)
    adm = _admin(esc)
    d = fdr.informe(cur, e["id"])
    for cambio in ({"huella": "0" * 16}, {"casos": 1}, {"variables": 6}):
        _error(lambda: fdr.limpiar(cur, adm, e["id"], {**_esperado(d), **cambio}), 409)
    _error(lambda: fdr.limpiar(cur, adm, e["id"], {**_esperado(d), "caso_ids": []}), 400)
    # Un caso que se retomó después del informe está en curso: ya no se limpia.
    _retomar(esc, c7)
    dani = esc.usuario("Dani")
    esc.sesion(dani, e)
    _entrevista(esc, e, u=dani, caso=c7)
    assert "cambiaron" in _error(lambda: fdr.limpiar(cur, adm, e["id"], _esperado(d)), 409)
    assert not [x for x in _descartes(cur, c7["id"])]


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_limpiar_deja_nulo_respuesta_descartada_y_el_evento_de_estudio_con_quien_la_hizo(cur, esc, monkeypatch):
    from invoke import db
    from tests.test_api import pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    c7, c4, _ = _tomados_antes(esc, monkeypatch, e)
    adm = _admin(esc)
    st, d = pedir("GET", f"/api/estudios/{e['id']}/fuera-de-recorrido", adm.uid)
    st, r = pedir("POST", f"/api/estudios/{e['id']}/fuera-de-recorrido/limpiar", adm.uid, _esperado(d))
    assert st == 200, r
    assert (r["casos"], r["variables"]) == (2, 7)
    ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE id = %s", (r["evento"],))
    assert (ev["tipo"], ev["estudio_id"], ev["caso_id"], ev["autor"]) == ("limpieza_fuera_de_recorrido", e["id"], None, adm.uid)
    assert ev["datos"]["casos"] == 2 and ev["datos"]["variables"] == 7 and sorted(ev["datos"]["caso_ids"]) == sorted([c7["id"], c4["id"]])
    assert ev["datos"]["huella"] == d["huella"]
    for c, vars_ in ((c7, ["P4", "P5", "P6"]), (c4, ["P10", "P4", "P5", "P6"])):
        des = _descartes(cur, c["id"])
        assert [x["datos"]["variable"] for x in des] == vars_
        assert all(x["autor"] == adm.uid and x["participante_id"] is None and x["datos"]["origen"] == "limpieza"
                   and x["datos"]["limpieza_evento"] == r["evento"] and x["datos"]["valor_anterior"] == "1" for x in des)
        assert all(_vigentes(cur, c["id"])[v] is None for v in vars_)


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_limpiar_una_interrumpida_conserva_lo_posterior_al_corte(cur, esc, monkeypatch):
    """El ejemplo de R101.4 en un caso ya tomado: la limpieza descarta S4 a S6 y conserva S9 y S10 para cuando se
    retome."""
    from invoke.servicios import fuera_de_recorrido as fdr

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    c7, c4, _ = _tomados_antes(esc, monkeypatch, e)
    d = fdr.informe(cur, e["id"])
    fdr.limpiar(cur, _admin(esc), e["id"], _esperado(d))
    v = _vigentes(cur, c7["id"])
    assert [v[f"P{i}"] for i in (4, 5, 6)] == [None] * 3 and v["P9"] == v["P10"] == "1"
    assert {x["datos"]["regla"] for x in _descartes(cur, c7["id"])} == {"tramo"}
    assert _vigentes(cur, c4["id"])["P10"] is None


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_limpiar_no_toca_completas_ni_casos_en_curso_ni_otra_version(cur, esc, monkeypatch):
    """Las completas no se limpian (solo se señalan); una entrevista en curso, tampoco (la limpia R101.4 al
    terminar); y un caso con respuestas de otra versión del cuestionario se informa sin ofrecerlo."""
    from invoke import db
    from invoke.servicios import fuera_de_recorrido as fdr

    d0 = _diez()
    e = esc.estudio(cuestionario=d0, modo_discado="preview")
    c7, c4, c3 = _tomados_antes(esc, monkeypatch, e)
    # En curso: se guardó la vuelta atrás y la entrevista sigue.
    a, cc, ll = _entrevista(esc, e, "Eva")
    _guardar(esc, a, cc, ll, *[{f"P{i}": "1"} for i in (1, 2, 3, 4, 5, 6, 7, 9, 10)], {"P3": "9"})
    # Otra versión: se publica la 2; los casos de antes quedan con respuestas de la 1.
    q2 = db.uno(cur, """INSERT INTO invoke.cuestionario (estudio_id, version, definicion, publicado_en)
                        VALUES (%s, 2, %s, now()) RETURNING id""", (e["id"], db.Jsonb(d0)))["id"]
    assert db.uno(cur, "SELECT id FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (e["id"],))["id"] == q2
    d = fdr.informe(cur, e["id"])
    filas = {f["caso_id"]: f for f in d["no_completos"]}
    assert c3["id"] not in filas
    assert filas[cc["id"]]["limpiable"] is False and filas[cc["id"]]["nota"] == fdr.NOTA_EN_CURSO
    assert filas[c7["id"]]["nota"] == filas[c4["id"]]["nota"] == fdr.NOTA_OTRA_VERSION
    assert d["totales"] == {"casos": 0, "variables": 0} and not d["puede_limpiar"]
    _error(lambda: fdr.limpiar(cur, _admin(esc), e["id"], {**_esperado(d), "caso_ids": [cc["id"]]}), 409)
    assert not _descartes(cur, cc["id"]) and not _descartes(cur, c3["id"])


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_limpiar_dos_veces_no_encuentra_nada(cur, esc, monkeypatch):
    """Después de limpiar, el informe ya no lista esos casos y la exportación con los no completos no trae la rama
    abandonada."""
    from invoke.servicios import exportacion
    from invoke.servicios import fuera_de_recorrido as fdr

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    _, c4, _ = _tomados_antes(esc, monkeypatch, e)
    adm = _admin(esc)
    fdr.limpiar(cur, adm, e["id"], _esperado(fdr.informe(cur, e["id"])))
    d = fdr.informe(cur, e["id"])
    assert d["no_completos"] == [] and d["totales"] == {"casos": 0, "variables": 0}
    _error(lambda: fdr.limpiar(cur, adm, e["id"], {**_esperado(d), "caso_ids": [c4["id"]]}), 409)
    _, filas, _ = exportacion.datos(cur, e["id"], solo_completas=False)
    fila = next(f for f in filas if f["caso_id"] == c4["id"])
    assert fila["P4"] is None and fila["P10"] is None and fila["P3"] == "9"


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_el_informe_se_descarga_en_excel(cur, esc, monkeypatch):
    import io

    from openpyxl import load_workbook

    from invoke.servicios import fuera_de_recorrido as fdr
    from tests.test_api import pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    _tomados_antes(esc, monkeypatch, e)
    inv = esc.usuario("Inv", ("investigador",))
    from invoke import api
    from invoke.enrutador import Peticion
    r = api.despachar(Peticion("GET", f"/api/estudios/{e['id']}/fuera-de-recorrido", {"formato": "xlsx"}, b"", {"X-Dev-Uid": inv.uid}))
    assert r.estado == 200 and r.tipo == fdr.TIPO_XLSX
    assert f'filename="{e["codigo"]}-fuera-de-recorrido.xlsx"' in r.cabeceras["Content-Disposition"]
    libro = load_workbook(io.BytesIO(r.cuerpo))
    assert libro.sheetnames == ["Ficha", "No completas", "Completas inconsistentes"]
    filas = list(libro["No completas"].iter_rows(values_only=True))
    assert filas[0] == ("Caso", "Identificador", "Disposición", "Variable", "Valor", "Se limpia", "Nota")
    d = fdr.informe(cur, e["id"])
    assert len(filas) - 1 == sum(len(f["variables"]) for f in d["no_completos"]) == 7
    assert {(f[0], f[3]) for f in filas[1:]} == {(x["caso_id"], v["variable"]) for x in d["no_completos"] for v in x["variables"]}
    assert all(f[5] == "sí" for f in filas[1:]) and str(filas[1][2]).startswith(("4", "7"))
    assert pedir("GET", f"/api/estudios/{e['id']}/fuera-de-recorrido", inv.uid, query={"formato": "csv"})[0] == 400


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_conservar_muestra_el_informe_y_no_ofrece_limpiar(cur, esc, monkeypatch):
    """Con conservar, R101.4 no descarta: el informe lista los no completos (lo que la exportación marca) pero no
    ofrece limpiar, y la limpieza da 409."""
    from invoke.servicios import fuera_de_recorrido as fdr

    d0 = _diez()
    d0["fuera_de_recorrido"] = "conservar"
    e = esc.estudio(cuestionario=d0, modo_discado="preview")
    _, c, _ = _interrumpida_del_ejemplo(esc, e)
    d = fdr.informe(cur, e["id"])
    assert d["conservar"] and not d["puede_limpiar"] and d["totales"] == {"casos": 0, "variables": 0}
    (fila,) = d["no_completos"]
    assert fila["caso_id"] == c["id"] and [v["variable"] for v in fila["variables"]] == ["P4", "P5", "P6"]
    assert fila["limpiable"] is False
    assert "conserva" in _error(lambda: fdr.limpiar(cur, _admin(esc), e["id"], {**_esperado(d), "caso_ids": [c["id"]]}), 409)


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_si_pasa_el_presupuesto_se_arma_en_segundo_plano_y_avisa(cur, esc, monkeypatch):
    """Con un reloj que pasa el presupuesto, la API responde 202; el pedido va a la cola de descargas (lanza el
    trabajo), aparece en «Mis descargas» y el trabajo deja el Excel, sin presupuesto. Quien lo pidió lo baja."""
    import io
    import itertools

    from openpyxl import load_workbook

    from invoke import db
    from invoke.servicios import descargas
    from invoke.servicios import fuera_de_recorrido as fdr
    from services.descargas import main as trabajo
    from tests.test_api import pedir

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    _tomados_antes(esc, monkeypatch, e)
    inv = esc.usuario("Inv", ("investigador",))
    reloj = itertools.count(0, 30)          # cada lectura, 30 s más: el segundo caso ya pasa los 40
    original = fdr.informe
    monkeypatch.setattr(fdr, "informe", lambda cur, eid, **kw: original(cur, eid, reloj=lambda: next(reloj), **kw))
    lanzados = []
    monkeypatch.setattr(descargas, "lanzar_trabajo", lambda: lanzados.append(1) or True)
    st, r = pedir("GET", f"/api/estudios/{e['id']}/fuera-de-recorrido", inv.uid)
    assert st == 202 and r["segundo_plano"] is True and "segundo plano" in r["mensaje"]
    st, p = pedir("POST", f"/api/estudios/{e['id']}/fuera-de-recorrido/pedido", inv.uid)
    assert st == 200 and (p["tipo"], p["formato"], p["estado"]) == ("fuera_de_recorrido", "xlsx", "en_cola") and lanzados
    ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'descarga_pedida' ORDER BY id DESC LIMIT 1")
    assert (ev["autor"], ev["estudio_id"], ev["datos"]["tipo"]) == (inv.uid, e["id"], "fuera_de_recorrido")
    st, mias = pedir("GET", "/api/supervision/descargas", inv.uid)
    assert [x["id"] for x in mias] == [p["id"]]
    # Un supervisor no puede pedirlo (la ruta y la base).
    sup = esc.usuario("Sup", ("supervisor",))
    assert pedir("POST", f"/api/estudios/{e['id']}/fuera-de-recorrido/pedido", sup.uid)[0] == 403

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

    d = trabajo.tomar()
    assert d["id"] == p["id"]
    trabajo.procesar(d, lector=None, destino=Destino())
    fila = db.uno(cur, "SELECT * FROM invoke.descarga WHERE id = %s", (p["id"],))
    assert fila["estado"] == "lista", fila["error"]
    assert fila["partes"][0]["grabaciones"] == 2 and fila["partes"][0]["nombre"] == f"{e['codigo']}-fuera-de-recorrido.xlsx"
    (objeto, (contenido, tipo)), = Destino.guardado.items()
    assert objeto.endswith(".xlsx") and tipo == fdr.TIPO_XLSX
    assert load_workbook(io.BytesIO(contenido)).sheetnames == ["Ficha", "No completas", "Completas inconsistentes"]
    assert db.uno(cur, "SELECT invoke.enlace_descarga(%s, %s, 1) AS v", (p["id"], inv.uid))["v"] is not None


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_cinco_mil_casos_en_menos_de_un_minuto(cur, esc):
    """R101.5: 5.000 casos en la base, 500 con una respuesta cambiada (P3 de 1 a 9, como el ejemplo), con el
    cuestionario de diez pantallas: el informe entero (prefiltro y motor) tarda menos de un minuto, y lo deja en el
    presupuesto de la API. Aparte, el costo por caso con el cuestionario de 150 preguntas y vueltas, por los 500 casos
    que pasan el prefiltro, también entra en el presupuesto."""
    from invoke import db
    from invoke.dominio.fuera_de_recorrido import CIERRE, descartables
    from invoke.servicios import fuera_de_recorrido as fdr

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    q = db.uno(cur, "SELECT id FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (e["id"],))["id"]
    cur.execute("""INSERT INTO invoke.caso (estudio_id, guia_id, propiedades)
                   SELECT %s, %s, '{}'::jsonb FROM generate_series(1, 5000)""", (e["id"], e["guia_id"]))
    ids = [f["id"] for f in db.todos(cur, "SELECT id FROM invoke.caso WHERE estudio_id = %s ORDER BY id", (e["id"],))]
    cur.execute("""INSERT INTO invoke.respuesta (caso_id, cuestionario_id, variable, valor)
                   SELECT c, %s, 'P' || i, '"1"'::jsonb FROM unnest(%s::bigint[]) c, generate_series(1, 10) i
                   WHERE i <> 8""", (q, ids))
    cur.execute("""INSERT INTO invoke.respuesta (caso_id, cuestionario_id, variable, valor)
                   SELECT c, %s, 'P3', '"9"'::jsonb FROM unnest(%s::bigint[]) c""", (q, ids[::10]))
    t = time.perf_counter()
    d = fdr.informe(cur, e["id"])
    s = time.perf_counter() - t
    print(f"informe de 5.000 casos (500 cambiados): {s:.2f} s")
    assert d["revisados"] == 500 and len(d["no_completos"]) == 500 and d["totales"]["variables"] == 500 * 3
    assert s < 60 and s < fdr.PRESUPUESTO_S
    d150, r150 = _definicion_150()
    m = Motor(d150, {}, 1)
    t = time.perf_counter()
    for _ in range(20):
        descartables(m, r150, regla=CIERRE)
    por_caso = (time.perf_counter() - t) / 20
    print(f"150 preguntas con vueltas: {por_caso * 1000:.1f} ms por caso, {por_caso * 500:.1f} s para 500 casos")
    assert por_caso * 500 < fdr.PRESUPUESTO_S


def test_0046_un_tipo_de_evento_nuevo_sin_perder_ninguno_y_es_corta():
    """La 0046: los candados primero (evento esperando, descarga con NOWAIT), sin VALIDATE, un solo GRANT (el del
    pedido en segundo plano) y el CHECK de los tipos al final, NOT VALID, con la lista de 0043 más el tipo nuevo."""
    from tests.test_c91_c99 import _sentencias

    ruta = RAIZ / "db" / "migrations" / "0046_limpieza_fuera_de_recorrido.sql"
    sentencias, bloques = _sentencias(ruta)
    assert sentencias[0] == "SET LOCAL lock_timeout = '5s'" and sentencias[1] == "DO_CANDADOS" and len(bloques) == 1
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks == [("invoke.evento", "ACCESS EXCLUSIVE", ""), ("invoke.descarga", "ACCESS EXCLUSIVE", " NOWAIT")]
    assert sentencias[-2] == "ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check"
    assert sentencias[-1].startswith("ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check") and sentencias[-1].endswith("NOT VALID")
    texto = "\n".join(sentencias)
    assert not re.search(r"\bVALIDATE\b", texto)
    assert re.findall(r"GRANT [^\n]*", texto) == ["GRANT EXECUTE ON FUNCTION invoke.pedir_informe_fuera_de_recorrido(bigint, text) TO invoke_app"]
    tipos = lambda sql: set(re.findall(r"'([a-z_]+)'", re.search(r"ADD CONSTRAINT evento_tipo_check CHECK \(tipo IN \((.*?)\)\) NOT VALID", sql, re.S).group(1)))
    previa = tipos((RAIZ / "db" / "migrations" / "0043_columnas_y_tipos_de_evento.sql").read_text())
    assert tipos(ruta.read_text()) == previa | {"limpieza_fuera_de_recorrido"}


@pytest.mark.usefixtures("dsn_base")
def test_0046_el_check_queda_not_valid_y_validarlo_no_encuentra_nada_viejo(cur, esc):
    """En la base: el tipo nuevo está, el CHECK queda NOT VALID (el VALIDATE es un paso aparte de la guía) y validarlo
    pasa sobre lo que ya hay. Un tipo inventado sigue rechazado."""
    import psycopg

    from invoke import db
    from tests.test_c91_c99 import _tipos_del_check

    tipos, validada = _tipos_del_check(cur)
    assert "limpieza_fuera_de_recorrido" in tipos and validada is False
    e = esc.estudio()
    with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
        db.evento(cur, "limpieza_inventada", estudio_id=e["id"], autor="sistema")
    cur.execute("RESET ROLE")
    try:
        with cur.connection.transaction():
            cur.execute("ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check")
            assert _tipos_del_check(cur)[1] is True
            raise psycopg.Rollback()
    finally:
        cur.execute("SET ROLE invoke_app")


# ───────────────────────── revisión: lo que encontró la revisión adversarial ─────────────────────────

def _con_aviso(condicion):
    """SATISFACCION con un aviso en S_CANALES (C36) que lee la condición dada."""
    d = copy.deepcopy(SATISFACCION)
    canales = next(p for b in d["bloques"] for p in b["pantallas"] if p["id"] == "S_CANALES")
    canales["validaciones"] = [{"si": condicion, "error": "Revisá", "tipo": "aviso"}]
    return d


@pytest.mark.usefixtures("dsn_base")
def test_r101_1_aviso_confirmado_no_registra_una_respuesta_fuera_del_recorrido(cur, esc):
    """C36 con R101.1: el puesto evalúa el aviso con lo que cuenta en la pantalla. Si el cuerpo trae el almacén entero
    (un puesto viejo), el servidor igual registra las variables de la condición con su valor en el recorrido: P_APP,
    de la rama abandonada, queda en nulo y no con el 1 que no disparó el aviso. EDAD sí cuenta."""
    from invoke import db
    from invoke.servicios import estacion

    d = _con_aviso({"op": "or", "args": [{"op": "==", "args": [{"var": "P_APP"}, "1"]}, {"op": ">", "args": [{"var": "EDAD"}, 25]}]})
    e = esc.estudio(cuestionario=d, modo_discado="preview")
    a, c, ll = _entrevista(esc, e)
    almacen = {**CON_APP, "P_WEB": "3", "CANALES": ["1"]}
    _guardar(esc, a, c, ll, CON_APP, {"P_WEB": "3"})
    m = Motor(d, {}, c["id"])
    assert "P_APP" not in m.en_recorrido("S_CANALES", almacen) and m.avisos("S_CANALES", m.en_recorrido("S_CANALES", almacen))
    estacion.confirmar_aviso(cur, a, c["id"], {"pantalla": "S_CANALES", "indice": 0, "respuestas": almacen, "llamada_id": ll})
    # El puesto nuevo manda lo que cuenta: sin P_APP en el cuerpo, P_APP vigente (de la rama abandonada) tampoco entra.
    estacion.confirmar_aviso(cur, a, c["id"], {"pantalla": "S_CANALES", "indice": 0, "llamada_id": ll,
                                               "respuestas": m.en_recorrido("S_CANALES", almacen)})
    filas = db.todos(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'aviso_confirmado' AND caso_id = %s ORDER BY id", (c["id"],))
    assert [f["datos"]["respuestas"] for f in filas] == [{"EDAD": 30, "P_APP": None}] * 2


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_reclasificar_una_interrumpida_a_completa_descarta_como_un_cierre(cur, esc):
    """C60 con R101.4: la Interrumpida del ejemplo conservó P10 (posterior al corte, fuera del camino porque P3 = 9).
    Corregida a Completa, se descarta con la regla de cierre: P10 queda en nulo con su respuesta_descartada (origen
    reclasificación), no se exporta y no suma a la cuota que la lee."""
    from invoke import db
    from invoke.servicios import exportacion, reclasificar

    e, q = _con_cuota(esc, _diez(), objetivo=10, condicion={"op": "==", "args": [{"var": "P10"}, "1"]})
    a, c, ll = _interrumpida_del_ejemplo(esc, e)
    assert _vigentes(cur, c["id"])["P10"] == "1"
    sup = esc.usuario("Sup", ("supervisor",))
    r = reclasificar.corregir(cur, sup, ll, 3, "la terminó")
    assert _ultima(cur, c["id"]) == 3
    assert _vigentes(cur, c["id"])["P10"] is None
    ultimo = _descartes(cur, c["id"])[-1]
    assert ultimo["datos"] == {"variable": "P10", "valor_anterior": "1", "regla": "cierre", "origen": "reclasificacion",
                               "disposicion_evento": r["evento_id"]} and ultimo["autor"] == sup.uid
    assert db.uno(cur, "SELECT logradas FROM invoke.cuota_avance WHERE cuota_id = %s", (q["id"],))["logradas"] == 0
    _, filas, _ = exportacion.datos(cur, e["id"], solo_completas=True)
    assert next(f for f in filas if f["caso_id"] == c["id"]).get("P10") in (None, "")


@pytest.mark.usefixtures("dsn_base")
def test_r101_4_reclasificar_un_intento_viejo_no_descarta(cur, esc):
    """Una corrección que no queda como disposición vigente (corrige un intento viejo de un caso que siguió) no toca
    las respuestas: el caso lo cierra su disposición vigente."""
    from invoke import db
    from invoke.servicios import estacion, reclasificar
    from tests.test_c24_c33 import _d

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    a, c, ll1 = _interrumpida_del_ejemplo(esc, e)
    _retomar(esc, c)
    a2, _, ll2 = _entrevista(esc, e, u=a, caso=c)
    estacion.interrumpir(cur, a2, _d(c, ll2, motivo_frecuente="corto"))
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll2, participante_id=a.participante_id, datos={"causa": 16})
    antes = len(_descartes(cur, c["id"]))
    reclasificar.corregir(cur, esc.usuario("Sup2", ("supervisor",)), ll1, 4, "rechazó")
    assert _ultima(cur, c["id"]) == 7
    assert len(_descartes(cur, c["id"])) == antes and _vigentes(cur, c["id"])["P10"] == "1"


def _diez_con_s8_opcional():
    d = _diez()
    d["bloques"][0]["pantallas"][7]["preguntas"][0]["obligatoria"] = False
    return d


def test_r101_4_tramo_con_la_pantalla_del_corte_opcional():
    """El ejemplo de R101.4 con P8 opcional: S8 sin contestar no da error y el recorrido que valida llegaría al fin,
    pero la entrevista se cortó ahí (punto_de_corte: la primera pantalla sin ninguna respuesta). Se conserva P10."""
    from invoke.dominio.fuera_de_recorrido import CIERRE, TRAMO, descartables, punto_de_corte

    m = Motor(_diez_con_s8_opcional(), {}, 1)
    assert m.recorrer(EJEMPLO)["fin"] == 3
    assert punto_de_corte(m, EJEMPLO) == "S8"
    assert descartables(m, EJEMPLO, regla=TRAMO) == ["P4", "P5", "P6"]
    assert descartables(m, EJEMPLO, regla=CIERRE) == ["P10", "P4", "P5", "P6"]
    # Contestada (también con un valor vacío guardado y otra respuesta): no hay corte, como en cierre.
    assert punto_de_corte(m, {**EJEMPLO, "P8": "2"}) is None
    assert descartables(m, {**EJEMPLO, "P8": "2"}, regla=TRAMO) == ["P10", "P4", "P5", "P6"]


@pytest.mark.usefixtures("dsn_base")
def test_r101_2_interrumpida_con_la_pantalla_del_corte_opcional_recupera_lo_posterior(cur, esc):
    """La misma variante en el puesto: interrumpir conserva P10 y, al retomar y volver a P3 = 1, P10 vuelve."""
    from invoke.servicios import estacion

    e = esc.estudio(cuestionario=_diez_con_s8_opcional(), modo_discado="preview")
    a, c, _ = _interrumpida_del_ejemplo(esc, e)
    assert [x["datos"]["variable"] for x in _descartes(cur, c["id"])] == ["P4", "P5", "P6"]
    _retomar(esc, c)
    a2, _, _ = _entrevista(esc, e, u=a, caso=c)
    assert estacion.respuestas_del_caso(cur, a2, c["id"])["P10"] == "1"


def _con_formula():
    """S1: P1 (2 salta a S3); S2: P2; S3: la fórmula F = P2 y P3. Si se cambia P1 a 2 después de pasar por S3, F
    guardada vale lo que valía P2, que quedó fuera del recorrido."""
    ops = [{"codigo": "1", "texto": "Uno"}, {"codigo": "2", "texto": "Dos"}]
    return {"formato": 1, "id": "f", "nombre": "F", "bloques": [{"id": "B", "pantallas": [
        {"id": "S1", "preguntas": [{"id": "P1", "tipo": "simple", "texto": "?", "opciones": [
            {"codigo": "1", "texto": "Uno"}, {"codigo": "2", "texto": "Dos", "ir_a": "S3"}]}]},
        {"id": "S2", "preguntas": [{"id": "P2", "tipo": "simple", "texto": "?", "opciones": ops}]},
        {"id": "S3", "preguntas": [{"id": "F", "tipo": "formula", "expresion": {"var": "P2"}},
                                   {"id": "P3", "tipo": "simple", "texto": "?", "opciones": ops}]}]}]}


def test_r101_3_formula_calculada_con_una_respuesta_salteada_en_el_dominio():
    from invoke.dominio.fuera_de_recorrido import CIERRE, TRAMO, descarte, formulas_desactualizadas, fuera_y_formulas

    m = Motor(_con_formula(), {}, 1)
    r = {"P1": "2", "P2": "1", "F": "1", "P3": "1"}
    assert formulas_desactualizadas(m, r) == {"F": None}
    assert fuera_y_formulas(m, r) == (["P2"], {"F": None})
    assert descarte(m, r, regla=CIERRE) == (["P2"], {"F": None})
    # Sin cambio: la fórmula vale lo que da el camino (1 y 1.0 son lo mismo; 1 y «1», no).
    assert formulas_desactualizadas(m, {"P1": "1", "P2": "1", "F": "1"}) == {}
    assert formulas_desactualizadas(m, {"P1": "1", "P2": "1", "F": 1}) == {"F": "1"}
    # Una que no se llegó a calcular no se inventa; con tramo, solo antes del corte (S3 es el corte: no se toca).
    assert formulas_desactualizadas(m, {"P1": "1", "P2": "1"}) == {}
    assert descarte(m, {"P1": "2", "P2": "1", "F": "1"}, regla=TRAMO) == (["P2"], {})


@pytest.mark.usefixtures("dsn_base")
def test_r101_3_formula_vieja_no_saca_fuera_de_cuota_ni_queda_en_un_rechazo(cur, esc):
    """La cuota «F = 1» se llenó con F calculada con P2, que después quedó salteada (P1 = 2): no saca Fuera de Cuota
    (ni en vivo ni al terminar) y, en un rechazo, F no queda en la base ni en la exportación con 1."""
    from invoke.servicios import estacion, exportacion
    from tests.test_c24_c33 import _d

    e, _ = _con_cuota(esc, _con_formula(), condicion={"op": "==", "args": [{"var": "F"}, "1"]})
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, {"P1": "1"}, {"P2": "1"}, {"F": "1", "P3": "1"}, {"P1": "2"})
    assert estacion.evaluar_cuotas(cur, a, c["id"], {}) == []
    assert estacion.evaluar_cuotas(cur, a, c["id"], {"P1": "2", "P2": "1", "F": "1", "P3": "1"}) == []
    _error(lambda: estacion.terminar_encuesta(cur, a, _d(c, ll, fuera_de_cuota=True)), 409)
    estacion.finalizar(cur, a, _d(c, ll, disposicion_telefono=4, disposicion_encuesta=4))
    v = _vigentes(cur, c["id"])
    assert v["F"] is None and v["P2"] is None and v["P3"] == "1"
    f = next(x for x in _descartes(cur, c["id"]) if x["datos"]["variable"] == "F")
    assert f["datos"] == {"variable": "F", "valor_anterior": "1", "valor_recalculado": None, "regla": "cierre"}
    _, filas, _ = exportacion.datos(cur, e["id"], solo_completas=False)
    assert next(x for x in filas if x["caso_id"] == c["id"]).get("F") in (None, "")


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_una_correccion_de_un_intento_viejo_no_cambia_la_disposicion_del_informe(cur, esc, monkeypatch):
    """El informe toma la disposición vigente del caso como 0031 (caso_ultima_disp_enc): una corrección de un intento
    viejo queda en su lugar. Interrumpida, retomar, Completa con el motor viejo y después se corrige el intento 1 a 4:
    el caso sigue siendo una completa inconsistente y no aparece como no completo limpiable."""
    from invoke import db
    from invoke.servicios import estacion, reclasificar
    from invoke.servicios import fuera_de_recorrido as fdr
    from tests.test_c24_c33 import COMPLETA, _d

    e = esc.estudio(cuestionario=SATISFACCION, modo_discado="preview")
    with monkeypatch.context() as mp:
        _sin_descarte(mp)
        a, c, ll1 = _entrevista(esc, e)
        _guardar(esc, a, c, ll1, CON_APP)
        estacion.interrumpir(cur, a, _d(c, ll1, motivo_frecuente="corto"))
        db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll1, participante_id=a.participante_id, datos={"causa": 16})
        _retomar(esc, c)
        a2, _, ll2 = _entrevista(esc, e, u=a, caso=c)
        _guardar(esc, a2, c, ll2, CON_APP, {"P_WEB": "3"}, {"CANALES": ["1"]}, {"G.a": "1", "G.b": "2"})
        estacion.terminar_encuesta(cur, a2, _d(c, ll2, codigo=COMPLETA))
        db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll2, participante_id=a.participante_id, datos={"causa": 16})
    antes = fdr.informe(cur, e["id"])
    assert antes["no_completos"] == [] and [x["pantalla"] for x in antes["completas_inconsistentes"]] == ["S_GRILLA"]
    reclasificar.corregir(cur, esc.usuario("Sup2", ("supervisor",)), ll1, 4, "en realidad rechazó")
    assert _ultima(cur, c["id"]) == 3
    d = fdr.informe(cur, e["id"])
    assert d["no_completos"] == [] and d["completas_inconsistentes"] == antes["completas_inconsistentes"]


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_una_correccion_con_una_entrevista_abierta_sigue_en_curso(cur, esc, monkeypatch):
    """Corregir un intento viejo mientras hay una entrevista abierta no la cierra: el caso sigue con la nota de en
    curso y no se ofrece limpiar. (La base no corrige un caso asignado: la entrevista quedó abierta y el caso se
    liberó, como cuando se cae el puesto.)"""
    from invoke import db
    from invoke.servicios import reclasificar
    from invoke.servicios import fuera_de_recorrido as fdr

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview")
    with monkeypatch.context() as mp:
        _sin_descarte(mp)
        a, c, ll1 = _interrumpida_del_ejemplo(esc, e)
    _retomar(esc, c)
    a2, _, _ = _entrevista(esc, e, u=a, caso=c)
    db.evento(cur, "caso_liberado", caso_id=c["id"], participante_id=a2.participante_id, datos={"motivo": "sesion"})
    reclasificar.corregir(cur, esc.usuario("Sup2", ("supervisor",)), ll1, 4, "rechazó")
    [fila] = fdr.informe(cur, e["id"])["no_completos"]
    assert fila["caso_id"] == c["id"] and fila["nota"] == fdr.NOTA_EN_CURSO and not fila["limpiable"]
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE tipo = 'respuesta_descartada' AND caso_id = %s",
                  (c["id"],))["n"] == 0


@pytest.mark.usefixtures("dsn_base")
def test_r101_5_conservar_una_completa_tomada_con_c101_no_es_inconsistente(cur, esc):
    """Con `conservar`, R101.4 no descarta al cerrar: una rama visitada y abandonada con Atrás deja sus respuestas
    vigentes. La completa se tomó con el recorrido actual (la disposición del puesto lleva la marca): no se señala.
    La misma completa sin la marca (tomada antes de C101) sí."""
    from invoke import db
    from invoke.servicios import estacion
    from invoke.servicios import fuera_de_recorrido as fdr
    from tests.test_c24_c33 import COMPLETA, _d

    d0 = copy.deepcopy(SATISFACCION)
    d0["fuera_de_recorrido"] = "conservar"
    e = esc.estudio(cuestionario=d0, modo_discado="preview")
    a, c, ll = _entrevista(esc, e)
    _guardar(esc, a, c, ll, CON_APP, {"CANALES": ["1"]}, {"G.a": "1", "G.b": "2"}, {"P_WEB": "3"}, {"COMENT": "x"})
    estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=COMPLETA))
    disp = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'disposicion_encuesta' AND caso_id = %s", (c["id"],))
    assert disp["datos"]["recorrido"] == fdr.MARCA_RECORRIDO["recorrido"] == "actual"
    assert fdr.informe(cur, e["id"])["completas_inconsistentes"] == []
    b, c2, ll2 = _entrevista(esc, e, "Beto")
    _guardar(esc, b, c2, ll2, CON_APP, {"CANALES": ["1"]}, {"G.a": "1", "G.b": "2"}, {"P_WEB": "3"}, {"COMENT": "x"})
    import pytest as _pt
    with _pt.MonkeyPatch.context() as mp:
        _sin_descarte(mp)
        estacion.terminar_encuesta(cur, b, _d(c2, ll2, codigo=COMPLETA))
    assert [(x["caso_id"], x["pantalla"]) for x in fdr.informe(cur, e["id"])["completas_inconsistentes"]] == [(c2["id"], "S_GRILLA")]



@pytest.mark.usefixtures("dsn_base")
def test_r101_4_estado_extendido_que_cierra_descarta_como_un_cierre(cur, esc):
    """R101.4 con la supervisión: en un estudio con el diccionario v1, la 14 «Descargada para presencial» (extendido
    que cierra) aplicada a la Interrumpida del ejemplo descarta lo que la regla de tramo había conservado (P10), con
    origen «supervisor». La 18 «Corregir» reabre y no descarta nada más."""
    from invoke.servicios import supervision

    e = esc.estudio(cuestionario=_diez(), modo_discado="preview", version_formulas=1, version_diccionario=1)
    a, c, _ = _interrumpida_del_ejemplo(esc, e)
    antes = len(_descartes(cur, c["id"]))
    sup = esc.usuario("Sup", ("supervisor",))
    supervision.aplicar_estado_extendido(cur, sup, c["id"], 18, "corregir")
    assert len(_descartes(cur, c["id"])) == antes and _vigentes(cur, c["id"])["P10"] == "1"
    supervision.aplicar_estado_extendido(cur, sup, c["id"], 14, "va a presencial")
    assert _ultima(cur, c["id"]) == 14 and _vigentes(cur, c["id"])["P10"] is None
    ultimo = _descartes(cur, c["id"])[-1]
    assert (ultimo["datos"]["variable"], ultimo["datos"]["regla"], ultimo["datos"]["origen"]) == ("P10", "cierre", "supervisor")
    assert ultimo["autor"] == sup.uid
