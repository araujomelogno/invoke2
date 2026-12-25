"""Genera tests/compartidos/oculta.json: la pregunta oculta de C98 en los dos motores (criterio 38).

Dos secciones:

* `motor`: una definición con preguntas ocultas en cada situación (con un salto en una opción, obligatoria,
  con validación de tipo, una fórmula, sola en una pantalla con y sin texto, dinámica, en una pantalla que se
  aleatoriza y en un bloque que se repite). Cada caso lleva su recorrido y lo que el puesto muestra de cada
  pantalla visitada, igual que motor_c34_c53.json. `fuera_de_recorrido` lo comparan los dos motores (desde
  C101 el navegador también lo calcula: fueraDeRecorrido).
* `referencias`: una definición por cada lugar que puede usar una pregunta (R98.4) con una de ellas oculta,
  y los usos que tienen que salir, normalizados ({pregunta, fuente, desde}). Corren contra
  ocultas_referenciadas (cuestionario.py) y ocultasReferenciadas (web/js/editor_modelo.js).

La salida la calcula Python. Si cambia la semántica a propósito, se regenera con
    python tests/compartidos/generar_oculta.py
y el diff del JSON se revisa en el PR.
"""
import copy
import json
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from invoke.dominio.cuestionario import Motor, ocultas_referenciadas, validar_definicion  # noqa: E402

SI_NO = [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]


def _cond(var, valor="1"):
    return {"op": "==", "args": [{"var": var}, valor]}


# B1/S1: A visible y P5 oculta, con un salto en su opción 1 (una respuesta vieja lo elegiría).
# B1/S2: N visible, OB oculta y obligatoria, OV oculta con mínimo (una respuesta vieja fuera de rango).
# B1/S3: X visible y F, una fórmula oculta.
# B1/S4: solo H oculta, sin texto, con una regla que termina siempre: no se visita y la regla no corre (C75).
# B1/S5: speech y solo H2 oculta: se muestra, sin preguntas, y su regla corre (A = 2 termina con 21).
# B1/S6: texto y D, una dinámica oculta (opciones de A): se ve.
# B1/S7: se aleatoriza; Q2 oculta. Las demás quedan en el mismo orden relativo que sin ocultar.
# B2: se repite dos veces; RH oculta en cada vuelta.
MOTOR = {
    "formato": 1, "id": "oculta", "nombre": "C98 pregunta oculta",
    "bloques": [
        {"id": "B1", "pantallas": [
            {"id": "S1", "preguntas": [
                {"id": "A", "tipo": "simple", "texto": "¿A?", "opciones": SI_NO},
                {"id": "P5", "tipo": "simple", "texto": "¿P5?", "oculta": True,
                 "opciones": [{"codigo": "1", "texto": "Salta", "ir_a": "S6"}, {"codigo": "2", "texto": "Sigue"}]}]},
            {"id": "S2", "preguntas": [
                {"id": "N", "tipo": "numero", "texto": "¿Cuántos?", "minimo": 0, "maximo": 10},
                {"id": "OB", "tipo": "texto", "texto": "Obligatoria y oculta", "oculta": True},
                {"id": "OV", "tipo": "numero", "texto": "Con mínimo y oculta", "minimo": 5, "oculta": True}]},
            {"id": "S3", "preguntas": [
                {"id": "X", "tipo": "texto", "texto": "¿X?", "obligatoria": False},
                {"id": "F", "tipo": "formula", "oculta": True, "expresion": {"op": "+", "args": [{"var": "N"}, 1]}}]},
            {"id": "S4", "preguntas": [{"id": "H", "tipo": "texto", "texto": "Sola y oculta", "oculta": True}],
             "siguiente": [{"fin": 20}]},
            {"id": "S5", "texto": "Le leo esto.", "preguntas": [{"id": "H2", "tipo": "texto", "texto": "Oculta con speech", "oculta": True}],
             "siguiente": [{"si": _cond("A", "2"), "fin": 21}]},
            {"id": "S6", "texto": "Ahora, de lo que eligió.", "preguntas": [
                {"id": "D", "tipo": "simple", "texto": "¿Cuál?", "oculta": True, "opciones_desde": {"pregunta": "A"}}]},
            {"id": "S7", "aleatorizar": True, "preguntas": [
                {"id": f"Q{i}", "tipo": "simple", "texto": f"¿Q{i}?", "opciones": SI_NO, **({"oculta": True} if i == 2 else {})}
                for i in range(1, 6)]},
        ]},
        {"id": "B2", "repetir": {"veces": 2}, "pantallas": [
            {"id": "R1", "preguntas": [
                {"id": "RV", "tipo": "texto", "texto": "Vuelta {iter.texto}"},
                {"id": "RH", "tipo": "texto", "texto": "Oculta en cada vuelta", "oculta": True}]}]},
    ],
}

_Q = {"Q1": "1", "Q3": "2", "Q4": "1", "Q5": "2", "RV[1]": "uno", "RV[2]": "dos"}
_BASE = {"A": "1", "N": 3, "X": "x", **_Q}
ENTRADAS = [
    {"nombre": "C98: la oculta no aparece en la pantalla", "semilla": 1, "respuestas": _BASE},
    {"nombre": "C98: el salto de una oculta no corre aunque tenga una respuesta vieja", "semilla": 1,
     "respuestas": {**_BASE, "P5": "1"}},
    {"nombre": "C98: una oculta obligatoria sin respuesta no frena y termina completa", "semilla": 2,
     "respuestas": {**_BASE, "OV": 1}},
    {"nombre": "C98: una fórmula oculta no se calcula", "semilla": 3, "respuestas": {**_BASE, "N": 7}},
    {"nombre": "C98: sola en una pantalla sin texto, la pantalla no se visita y su regla no corre", "semilla": 4,
     "respuestas": {**_BASE, "H": "viejo"}},
    {"nombre": "C98: sola con speech, la pantalla se muestra y su regla corre", "semilla": 1,
     "respuestas": {**_BASE, "A": "2"}},
    {"nombre": "C98: una dinámica oculta en una pantalla con texto: se ve", "semilla": 5,
     "respuestas": {**_BASE, "D": "1"}},
] + [
    {"nombre": f"C98: al aleatorizar, las demás quedan en el mismo orden (semilla {k})", "semilla": k, "respuestas": _BASE}
    for k in (7, 19, 42)
] + [
    {"nombre": "C98: oculta en todas las vueltas de un bloque que se repite", "semilla": 1,
     "respuestas": {**_BASE, "RH[1]": "viejo", "RH[2]": "viejo"}},
    {"nombre": "C98: lo contestado antes de ocultarla no queda fuera del recorrido", "semilla": 1,
     "respuestas": {**_BASE, "P5": "2", "H": "viejo", "H2": "viejo", "OB": "viejo", "D": "1", "Q2": "1", "RH[1]": "x"}},
]


def _caso(e):
    m = Motor(MOTOR, {}, e["semilla"])
    res = m.recorrer(e["respuestas"])
    # C101: `respuestas` del recorrido viene siempre y no trae lo que quedó fuera; lo de afuera se calcula
    # sobre las respuestas guardadas.
    r = res["respuestas"]
    pantallas = [m.describir_pantalla(pid, r) for pid in res["visitadas"]]
    avisos = {pid: m.avisos(pid, r) for pid in res["visitadas"] if m.avisos(pid, r)}
    return {**e, "esperado": {**res, "secuencia": m.secuencia, "secuencia_de": m.secuencia_de(r), "pantallas": pantallas,
                              "avisos": avisos, "rama": m.rama,
                              "fuera_de_recorrido": m.fuera_de_recorrido(e["respuestas"], res["visitadas"])}}


# ───────────────────────── referencias (R98.4) ─────────────────────────

# La base: P5 (simple) se pregunta en S1; lo que la usa va en S2, S3 o en un bloque nuevo.
BASE_REF = {
    "formato": 1, "id": "ref", "nombre": "C98 referencias",
    "bloques": [{"id": "B1", "pantallas": [
        {"id": "S1", "preguntas": [
            {"id": "P5", "tipo": "simple", "texto": "¿P5?", "oculta": True, "opciones": SI_NO},
            {"id": "P50", "tipo": "simple", "texto": "¿P50?", "opciones": SI_NO}]},
        {"id": "S2", "preguntas": [{"id": "P12", "tipo": "texto", "texto": "¿P12?"}]},
        {"id": "S3", "preguntas": [{"id": "P13", "tipo": "texto", "texto": "¿P13?"}]},
    ]}],
}


def _ref(nombre, mutar):
    d = copy.deepcopy(BASE_REF)
    s1, s2, s3 = d["bloques"][0]["pantallas"]
    mutar(d, s1, s2, s3)
    return nombre, d


def _agregar(p, q):
    p["preguntas"].append(q)


REFERENCIAS = [
    _ref("condición de una pregunta", lambda d, s1, s2, s3: s2["preguntas"][0].update(mostrar_si=_cond("P5"))),
    _ref("condición de una pantalla", lambda d, s1, s2, s3: s2.update(mostrar_si=_cond("P5"))),
    _ref("condición de un bloque", lambda d, s1, s2, s3: d["bloques"].append(
        {"id": "B2", "mostrar_si": _cond("P5"), "pantallas": [{"id": "S9", "preguntas": [{"id": "P90", "tipo": "texto", "texto": "x"}]}]})),
    _ref("condición de una opción", lambda d, s1, s2, s3: _agregar(s3, {
        "id": "P14", "tipo": "simple", "texto": "¿P14?",
        "opciones": [{"codigo": "1", "texto": "a", "mostrar_si": _cond("P5")}, {"codigo": "2", "texto": "b"}]})),
    _ref("regla de flujo", lambda d, s1, s2, s3: s2.update(siguiente=[{"si": _cond("P5"), "ir_a": "S3"}])),
    _ref("validación de pantalla", lambda d, s1, s2, s3: s2.update(validaciones=[{"si": _cond("P5"), "error": "no"}])),
    _ref("opciones_desde", lambda d, s1, s2, s3: _agregar(s3, {"id": "P14", "tipo": "simple", "texto": "¿P14?",
                                                                "opciones_desde": {"pregunta": "P5"}})),
    _ref("filas_desde", lambda d, s1, s2, s3: _agregar(s3, {"id": "G", "tipo": "grilla", "texto": "g", "opciones": SI_NO,
                                                             "filas_desde": {"pregunta": "P5"}})),
    _ref("cascada_de", lambda d, s1, s2, s3: _agregar(s1, {"id": "P6", "tipo": "simple", "texto": "¿P6?", "cascada_de": "P5",
                                                            "opciones": [{"codigo": "1", "texto": "x", "padre": "1"}]})),
    _ref("precargar", lambda d, s1, s2, s3: _agregar(s3, {"id": "P14", "tipo": "simple", "texto": "¿P14?", "opciones": SI_NO,
                                                           "precargar": {"pregunta": "P5"}})),
    _ref("fórmula", lambda d, s1, s2, s3: _agregar(s3, {"id": "FX", "tipo": "formula",
                                                         "expresion": {"op": "+", "args": [{"var": "P5"}, 1]}})),
    _ref("cantidad de filas", lambda d, s1, s2, s3: _agregar(s3, {"id": "T", "tipo": "tabla", "texto": "t",
                                                                   "filas_veces": {"var": "P5"},
                                                                   "columnas": [{"id": "c", "tipo": "texto"}]})),
    _ref("repetir.por", lambda d, s1, s2, s3: d["bloques"].append(
        {"id": "B2", "repetir": {"por": "P5"}, "pantallas": [{"id": "S9", "preguntas": [{"id": "P90", "tipo": "texto", "texto": "x"}]}]})),
    _ref("repetir.veces", lambda d, s1, s2, s3: d["bloques"].append(
        {"id": "B2", "repetir": {"veces": {"var": "P5"}}, "pantallas": [{"id": "S9", "preguntas": [{"id": "P90", "tipo": "texto", "texto": "x"}]}]})),
    _ref("llave en un texto", lambda d, s1, s2, s3: s2["preguntas"][0].update(texto="Dijo {P5.texto}: ¿por qué?")),
    _ref("llave en el mensaje de una validación", lambda d, s1, s2, s3: s2.update(
        validaciones=[{"si": _cond("P50"), "error": "Dijo {P5}"}])),
    # La celda de una tabla se valida contra las opciones visibles de su columna: esa condición corre.
    _ref("condición de una opción de una columna", lambda d, s1, s2, s3: _agregar(s3, {
        "id": "T", "tipo": "tabla", "texto": "t", "filas": [{"codigo": "1", "texto": "f"}],
        "columnas": [{"id": "c", "tipo": "simple", "opciones": [{"codigo": "1", "texto": "a", "mostrar_si": _cond("P5")},
                                                                {"codigo": "2", "texto": "b"}]}]})),
    _ref("llave en el speech de una pantalla", lambda d, s1, s2, s3: s2.update(texto="Dijo {P5}.")),
    _ref("llave en la presentación", lambda d, s1, s2, s3: d.update(presentacion={"texto": "Hola", "ayuda": "Dijo {P5}"})),
    _ref("llave en una opción", lambda d, s1, s2, s3: _agregar(s3, {
        "id": "P14", "tipo": "simple", "texto": "¿P14?", "opciones": [{"codigo": "1", "texto": "Como {P5.texto}"},
                                                                   {"codigo": "2", "texto": "b"}]})),
    _ref("llave en una fila y una columna", lambda d, s1, s2, s3: _agregar(s3, {
        "id": "G", "tipo": "grilla", "texto": "g", "opciones": [{"codigo": "1", "texto": "Igual que {P5}"}],
        "filas": [{"codigo": "a", "texto": "Fila {P5}"}]})),
    _ref("llave en una opción de una columna", lambda d, s1, s2, s3: _agregar(s3, {
        "id": "T", "tipo": "tabla", "texto": "t", "filas": [{"codigo": "1", "texto": "f"}],
        "columnas": [{"id": "c", "tipo": "simple", "texto": "Col", "opciones": [{"codigo": "1", "texto": "{P5}"}]}]})),
    # Lo que no bloquea: lo que está dentro de una oculta, P50 (no es P5) y una pregunta que nadie usa.
    _ref("una llave con espacios no es una referencia", lambda d, s1, s2, s3: s2["preguntas"][0].update(
        texto="Dijo { P5 } y {P5 .texto}")),
    _ref("el mensaje de error de una pregunta no reemplaza llaves", lambda d, s1, s2, s3: s2["preguntas"][0].update(
        error="Dijo {P5}")),
    _ref("desde adentro de otra oculta no cuenta", lambda d, s1, s2, s3: s2["preguntas"][0].update(
        oculta=True, mostrar_si=_cond("P5"), texto="{P5}")),
    _ref("P50 no es P5", lambda d, s1, s2, s3: s2["preguntas"][0].update(mostrar_si=_cond("P50"), texto="Dijo {P50}")),
    _ref("nadie la usa", lambda d, s1, s2, s3: None),
]
# Las cuotas: una activa sobre P5 cuenta; una inactiva no; una sobre P50 tampoco.
CUOTAS = [{"nombre": "Jóvenes", "activa": True, "variables": ["P5"]},
          {"nombre": "Apagada", "activa": False, "variables": ["P5"]},
          {"nombre": "Otra", "activa": True, "variables": ["P50"]}]


def normalizar(usos):
    return sorted({(u["pregunta"], u["fuente"], u["desde"] or "") for u in usos})


def main():
    assert validar_definicion(MOTOR) == [], validar_definicion(MOTOR)
    refs = []
    for nombre, d in REFERENCIAS:
        refs.append({"nombre": nombre, "definicion": d,
                     "esperado": [list(x) for x in normalizar(ocultas_referenciadas(d))]})
    cuota = {"definicion": BASE_REF, "cuotas": CUOTAS,
             "esperado": [list(x) for x in normalizar(ocultas_referenciadas(BASE_REF, CUOTAS))]}
    salida = {"definicion": MOTOR, "casos": [_caso(e) for e in ENTRADAS], "referencias": refs, "cuotas": cuota}
    (RAIZ / "tests/compartidos/oculta.json").write_text(json.dumps(salida, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(salida['casos'])} casos del motor y {len(refs)} de referencias")


if __name__ == "__main__":
    main()
