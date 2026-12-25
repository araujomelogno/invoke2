"""Genera tests/compartidos/cuestionario.json: casos del motor con su salida esperada.

La salida la calcula la implementación Python; el test JS (tests/js/motor.test.mjs)
exige la misma salida exacta. Si cambia la semántica a propósito, se regenera con
    python tests/compartidos/generar_motor.py
y el diff del JSON se revisa en el PR.
"""
import json
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from invoke.dominio.cuestionario import Motor, barajar, rotar  # noqa: E402

DEF = json.loads((RAIZ / "schemas/ejemplos/satisfaccion_clientes.json").read_text())
# La guía del caso en sus dos formas (C13): valores para las expresiones (la clave de la
# categoría) y textos para {guia.clave} (su etiqueta). «edad» no tiene texto: muestra el valor.
GUIA = {"nombre": "Ana Pérez", "saludo": "tarde", "empresa": "Banco Ejemplo", "segmento": "privado", "edad": 42}
GUIA_TEXTOS = {"nombre": "Ana Pérez", "saludo": "tardes", "empresa": "Banco Ejemplo", "segmento": "Privado"}
TEXTO = "Sucursal: {P_SUC.texto}; canales {CANALES} ({CANALES.texto}); {guia.nombre}"
# Lo que el reemplazo deja tal cual: el validador impide publicarlo (no se vuelve tolerante).
TEXTO_RARO = "{guia.edad} años · {guia.saludo} · [{guia.ciudad}] · {guia.ciudad } · {ficha.nombre} · {CANALES.otro}"

ENTRADAS = [
    {"nombre": "filtrado por no titular", "semilla": 7, "respuestas": {"F1": "2"}},
    {"nombre": "falta edad", "semilla": 7, "respuestas": {"F1": "1"}},
    {"nombre": "edad fuera de rango", "semilla": 7, "respuestas": {"F1": "1", "EDAD": "15"}},
    {"nombre": "no usa web salta a canales", "semilla": 11,
     "respuestas": {"F1": "1", "EDAD": 40, "P_SUC": "2", "P_WEB": "3", "P_APP": "1", "CANALES": ["2"]}},
    {"nombre": "completa con grilla", "semilla": 12345,
     "respuestas": {"F1": "1", "EDAD": "30", "P_SUC": "1", "P_WEB": "1", "P_APP": "2",
                    "CANALES": ["1", "3"], "G.a": "1", "G.b": "2", "COMENT": "ok", "FNAC": "1994-02-28"}},
    {"nombre": "exclusiva combinada", "semilla": 3,
     "respuestas": {"F1": "1", "EDAD": 50, "P_SUC": "1", "P_WEB": "1", "P_APP": "1", "CANALES": ["1", "9"]}},
    {"nombre": "otro sin especificar", "semilla": 3,
     "respuestas": {"F1": "1", "EDAD": 50, "P_SUC": "1", "P_WEB": "1", "P_APP": "1", "CANALES": ["4"]}},
    {"nombre": "validación de pantalla", "semilla": 99,
     "respuestas": {"F1": "1", "EDAD": 20, "P_SUC": "3", "P_WEB": "1", "P_APP": "1", "CANALES": ["1", "2"], "G.a": "1", "G.b": "1"}},
    {"nombre": "fecha imposible", "semilla": 99,
     "respuestas": {"F1": "1", "EDAD": 60, "P_SUC": "3", "P_WEB": "1", "P_APP": "1", "CANALES": ["2"], "FNAC": "2023-02-30"}},
    {"nombre": "patrón de cédula", "semilla": 99,
     "respuestas": {"F1": "1", "EDAD": 60, "P_SUC": "3", "P_WEB": "1", "P_APP": "1", "CANALES": ["2"], "CI": "12ab"}},
    {"nombre": "decimales no admitidos", "semilla": 1, "respuestas": {"F1": "1", "EDAD": "30.5"}},
]


# C34 a C53: definiciones chicas que usan lo nuevo (validación blanda, listas desde otra pregunta,
# vueltas, aleatorización, ranking, suma, tabla, precarga y cascada). Cada caso compara, además del
# recorrido, lo que el puesto muestra de cada pantalla visitada (describir_pantalla).
DEFS = json.loads((RAIZ / "tests/compartidos/definiciones_c34_c53.json").read_text())
GUIA2 = {"ciudad": "mvd", "nombre": "Pepe"}
_BASE = {"DEPTO": "1", "LOC": "11", "CIUDAD": "mvd", "EDAD": 40, "NPERS": 0, "RK": ["2", "1"], "SUMA.a": 60, "SUMA.b": 40}
ENTRADAS2 = [
    {"nombre": "vueltas por las marcas elegidas", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": ["1", "3"], "P5": "3", "P6[1]": "4", "P6[3]": "1", "P7[3]": "caro",
                    "G.1": ["1"], "G.3": ["1", "2"]}},
    {"nombre": "vuelta con ir_a que queda dentro de la vuelta", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": ["1", "2"], "P5": "98", "P6[1]": "1", "P7[1]": "no", "P8[1]": "ok", "P6[2]": "3",
                    "G.1": ["2"], "G.2": ["1"]}},
    {"nombre": "origen vacío: sin lista heredada ni vueltas", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": []}},
    {"nombre": "otro heredado con lo especificado", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": ["4"], "P4.otro": "Marca Z", "P5": "4", "P6[4]": "3", "G.4": ["1"]}},
    {"nombre": "el origen cambió a mitad: la vuelta vieja queda fuera", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": ["1"], "P5": "1", "P6[1]": "4", "P6[3]": "2", "P7[3]": "viejo", "G.1": ["1"], "G.3": ["2"]}},
    {"nombre": "atrás entre vueltas: cambiar la primera no pierde la segunda", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": ["1", "3"], "P5": "1", "P6[1]": "2", "P7[1]": "volví y cambié", "P6[3]": "4",
                    "G.1": ["1"], "G.3": ["2"]}},
    {"nombre": "aviso que no bloquea", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": [], "EDAD": 97}},
    {"nombre": "validación que bloquea", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": [], "EDAD": 15}},
    {"nombre": "cascada: localidad que no es del departamento", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "DEPTO": "2", "LOC": "11", "P4": []}},
    {"nombre": "cascada sin opciones: la pregunta se saltea", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "DEPTO": "3", "LOC": None, "P4": []}},
    {"nombre": "ranking con una opción repetida", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": [], "RK": ["1", "1"]}},
    {"nombre": "ranking corto", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": [], "RK": ["3"]}},
    {"nombre": "grilla múltiple con un código que no es columna", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": ["2"], "P5": "2", "P6[2]": "4", "G.2": ["1", "7"]}},
    {"nombre": "suma que no da el total", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": [], "SUMA.a": 70, "SUMA.b": 40}},
    {"nombre": "tabla con filas de una expresión y celdas válidas", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": [], "NPERS": 2, "T.1.edad": 40, "T.1.sexo": "2", "T.1.trab": ["1"], "T.2.edad": 8, "T.2.sexo": "1"}},
    {"nombre": "tabla con una celda fuera de rango", "def": "avanzado", "semilla": 1,
     "respuestas": {**_BASE, "P4": [], "NPERS": 1, "T.1.edad": 140, "T.1.sexo": "1"}},
    {"nombre": "rama B", "def": "avanzado", "semilla": 2,
     "respuestas": {**_BASE, "P4": [], "PB": "hola"}},
    {"nombre": "rama de otra semilla", "def": "avanzado", "semilla": 3,
     "respuestas": {**_BASE, "P4": []}},
    {"nombre": "precarga desde la guía, sin respuesta todavía", "def": "avanzado", "semilla": 5,
     "respuestas": {"DEPTO": "1"}},
    {"nombre": "bloques barajados, k de n y vueltas barajadas", "def": "azar", "semilla": 7,
     "respuestas": {"N": 3, "Q": "99", "V[1]": 1, "V[2]": 2}},
    {"nombre": "otra semilla", "def": "azar", "semilla": 12,
     "respuestas": {"N": 2, "Q": "99"}},
    {"nombre": "cero vueltas", "def": "azar", "semilla": 12,
     "respuestas": {"N": 0, "Q": "99"}},
    # C75: una pantalla sin preguntas visibles ni texto no se muestra y no corre sus reglas (V2 termina
    # con 20 y V7 salta a V9 solo si se ven); una de solo texto o solo ayuda sí; una fórmula cuenta.
    {"nombre": "C75: sin seguir, las vacías no se ven ni deciden el flujo", "def": "vacias", "semilla": 1,
     "respuestas": {"F": "2", "UNA": "a"}},
    {"nombre": "C75: siguiendo, se ven y sus reglas corren", "def": "vacias", "semilla": 1,
     "respuestas": {"F": "1", "OC1": "x", "OC2": 3}},
    {"nombre": "C75: la que salta, vista", "def": "vacias", "semilla": 1,
     "respuestas": {"F": "2", "G": "1", "UNA": "a", "OC4": "d"}},
    # C86 (R49.6): una columna numérica con total 100 se valida como la suma de R43.3 y solo sobre
    # las filas visibles; «Auto» se ve solo con AUTO = 1.
    {"nombre": "C86: la columna suma 90 y no avanza", "def": "total_columna", "semilla": 1,
     "respuestas": {"AUTO": "2", "GASTO.a.pct": "50", "GASTO.b.pct": "40"}},
    {"nombre": "C86: la columna suma 100 y avanza", "def": "total_columna", "semilla": 1,
     "respuestas": {"AUTO": "2", "GASTO.a.pct": "60", "GASTO.b.pct": "40", "GASTO.a.veces": "7", "GASTO.b.veces": "9"}},
    {"nombre": "C86: la fila oculta no cuenta", "def": "total_columna", "semilla": 1,
     "respuestas": {"AUTO": "2", "GASTO.a.pct": "60", "GASTO.b.pct": "40", "GASTO.c.pct": "30"}},
    {"nombre": "C86: la fila visible sí cuenta", "def": "total_columna", "semilla": 1,
     "respuestas": {"AUTO": "1", "GASTO.a.pct": "60", "GASTO.b.pct": "40", "GASTO.c.pct": "30"}},
    {"nombre": "C86: con la fila visible da 100", "def": "total_columna", "semilla": 1,
     "respuestas": {"AUTO": "1", "GASTO.a.pct": "50", "GASTO.b.pct": "30", "GASTO.c.pct": "20"}},
    {"nombre": "C86: negativo en una columna con total", "def": "total_columna", "semilla": 1,
     "respuestas": {"AUTO": "2", "GASTO.a.pct": "-10", "GASTO.b.pct": "110"}},
    {"nombre": "C86: una celda fuera de rango va antes que el total", "def": "total_columna", "semilla": 1,
     "respuestas": {"AUTO": "2", "GASTO.a.pct": "50", "GASTO.b.pct": "40", "GASTO.a.veces": "99"}},
]

# C84 (R84.1, R84.2 y R84.5): bloques, pantallas, vueltas, preguntas, opciones y filas que rotan, al lado
# de opciones al azar. `rotacion` es el ordinal del caso en su estudio; sin él, el motor usa la semilla.
_ROTAR = {"N": 2, "P1": "1", "P2": "1", "G.a": "1", "G.b": "2", "G.c": "1", "G.z": "2", "V[1]": 1, "V[2]": 2}
ENTRADAS2 += [
    {"nombre": f"C84: rotación {k}", "def": "rotar", "semilla": 31, "rotacion": k, "respuestas": _ROTAR}
    for k in (0, 1, 2, 7)
] + [
    {"nombre": "C84: sin rotación, la semilla hace de índice", "def": "rotar", "semilla": 31, "respuestas": _ROTAR},
]


# C91: un enunciado se muestra (con condición, si la tiene), no exige respuesta, queda en su lugar al aleatorizar
# o rotar, no sostiene una pantalla cuya lista dinámica quedó vacía y no guarda variable (un valor viejo que diga
# ser suyo no cuenta como fuera del recorrido).
_ENUN = {"F": "1", "M": ["1", "2"], "A": 40, "C": "1", "G": "1"}
ENTRADAS2 += [
    {"nombre": "C91: con condición, el enunciado se ve y no exige respuesta", "def": "enunciados", "semilla": 1,
     "respuestas": _ENUN},
    {"nombre": "C91: sin condición la pantalla de solo enunciado se saltea", "def": "enunciados", "semilla": 1,
     "respuestas": {"F": "2", "A": 30, "C": "2"}},
] + [
    {"nombre": f"C91: el enunciado queda en su lugar al aleatorizar (semilla {k})", "def": "enunciados", "semilla": k,
     "respuestas": _ENUN}
    for k in (2, 7, 19)
] + [
    {"nombre": f"C91: el enunciado queda en su lugar al rotar ({k})", "def": "enunciados", "semilla": 1, "rotacion": k,
     "respuestas": _ENUN}
    for k in (0, 1)
] + [
    {"nombre": "C91: un valor viejo en E1 no cuenta como fuera de recorrido", "def": "enunciados", "semilla": 1,
     "respuestas": {**_ENUN, "E1": "x", "E2": None}},
]


def _caso2(e):
    d = DEFS[e["def"]]
    m = Motor(d, GUIA2, e["semilla"], {"ciudad": "Montevideo"}, rotacion=e.get("rotacion"))
    res = m.recorrer(e["respuestas"])
    r = res.get("respuestas", e["respuestas"])
    pantallas = [m.describir_pantalla(pid, r) for pid in res["visitadas"]]
    avisos = {pid: m.avisos(pid, r) for pid in res["visitadas"] if m.avisos(pid, r)}
    return {**e, "esperado": {**res, "secuencia": m.secuencia, "secuencia_de": m.secuencia_de(r), "pantallas": pantallas,
                              "avisos": avisos, "rama": m.rama,
                              "fuera_de_recorrido": m.fuera_de_recorrido(r, res["visitadas"])}}


def _pregunta(qid):
    return next(q for b in DEF["bloques"] for p in b["pantallas"] for q in p["preguntas"] if q["id"] == qid)


def main():
    casos = []
    for e in ENTRADAS:
        m = Motor(DEF, GUIA, e["semilla"], GUIA_TEXTOS)
        sin_textos = Motor(DEF, GUIA, e["semilla"])
        res = m.recorrer(e["respuestas"])
        res.pop("respuestas", None)
        primera = m.primera(e["respuestas"]).pantalla
        casos.append({**e, "esperado": {
            **res,
            "secuencia": m.secuencia,
            "opciones_P_SUC": [o["codigo"] for o in m.opciones(DEF["bloques"][1]["pantallas"][0]["preguntas"][0], {})],
            "texto_canales": m.texto(TEXTO, e["respuestas"]),
            # C13: el reemplazo llega a la presentación, la ayuda, las opciones y las filas.
            "presentacion": m.texto(DEF["presentacion"]["texto"], e["respuestas"]),
            "ayuda": m.texto(DEF["presentacion"]["ayuda"], e["respuestas"]),
            "opciones_CANALES": [o["texto"] for o in m.opciones(_pregunta("CANALES"), e["respuestas"])],
            "filas_G": [f["texto"] for f in m.filas(_pregunta("G"), e["respuestas"])],
            "texto_raro": m.texto(TEXTO_RARO, e["respuestas"]),
            "texto_raro_sin_textos": sin_textos.texto(TEXTO_RARO, e["respuestas"]),
            "primera": primera,
        }})
    barajados = [{"semilla": s, "clave": k, "orden": barajar(list(range(10)), s, k)}
                 for s in (0, 1, 42, 2**31 + 5) for k in ("B1", "P1:opciones", "ñandú")]
    # C84: el corrimiento cíclico, con dos fijos que no se mueven y con índices grandes o negativos.
    rotados = [{"indice": i, "orden": rotar(list(range(10)), i, lambda x: x in (0, 9))}
               for i in (0, 1, 3, 7, 8, 9, -1, 2**31 + 5)]
    salida = {"guia": GUIA, "guia_textos": GUIA_TEXTOS, "texto": TEXTO, "texto_raro": TEXTO_RARO, "definicion": "schemas/ejemplos/satisfaccion_clientes.json",
              "casos": casos, "barajar": barajados, "rotar": rotados}
    ramas = [Motor(DEFS["avanzado"], {}, s).rama for s in range(60)]
    salida2 = {"definiciones": "tests/compartidos/definiciones_c34_c53.json", "guia": GUIA2, "guia_textos": {"ciudad": "Montevideo"},
               "casos": [_caso2(e) for e in ENTRADAS2], "ramas": ramas}
    (RAIZ / "tests/compartidos/motor_c34_c53.json").write_text(json.dumps(salida2, ensure_ascii=False, indent=1) + "\n")
    (RAIZ / "tests/compartidos/cuestionario.json").write_text(json.dumps(salida, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(casos)} casos y {len(salida2['casos'])} de C34 a C53")


if __name__ == "__main__":
    main()
