"""C40: entrevistas simuladas. Gemelo de web/js/simulador.js (regla 9): con la misma semilla, las dos
dan el mismo informe y las mismas respuestas (batería tests/compartidos/simulacion.json).

Cada entrevista k usa la semilla de caso fnv1a(«semilla:k») y su propio generador de respuestas,
mulberry32(fnv1a(«semilla:k:respuestas»)). C84: la entrevista k es el k-ésimo caso de la rotación
(ordinal k), así que con n opciones que rotan cada una sale primera en n entrevistas seguidas. Las respuestas son válidas para cada tipo. Si una pantalla
no valida después de tres intentos, la entrevista se corta y la validación cuenta como bloqueo. No
escribe nada en ningún lado: el servidor la usa para la exportación simulada (R40.3).

C83 (R40.5): cada entrevista lleva `duracion` = {palabras que lee el encuestador, respuestas}, y el informe
`lectura` (lo mismo sumado por pantalla) y `fatiga` (grillas de más de 10 filas y más de 3 abiertas
seguidas, con dónde y en cuántas entrevistas). Los segundos (palabras a 150 por minuto más 5 s por
respuesta, ajustables) y el aviso de más de 20 minutos los calcula el navegador (web/js/duracion-simulada.js)
sin volver a simular.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Mapping

from .cuestionario import Motor, fnv1a, mulberry32, partir
from .formato import contar_palabras, sin_marcas

MIN_ENTREVISTAS = 10
MAX_ENTREVISTAS = 5000
INTENTOS = 3
MAX_PANTALLAS = 2000
TEXTOS = ["respuesta simulada", "simulado@ejemplo.com", "099123456", "12345678", "ABC123", "S"]
# C83, R83.4: los umbrales de fatiga del requisito (estrictos: «más de»).
MAX_FILAS_GRILLA = 10
MAX_ABIERTAS_SEGUIDAS = 3
# C48, R48.1: una simple con más opciones que esto (o con buscar: true) usa el buscador: las opciones no se leen.
LISTA_LARGA = 30


def repartir_guia(cuadro: Mapping[str, Any], n: int, semilla: int) -> list[tuple[dict, dict, dict]]:
    """C58, R58.3: la guía de cada entrevista, a partir del cuadro.

    `cuadro` es clave → {"tipo", "filas"}; cada fila es {"valor", "texto"?, "n"} (categórica o texto),
    {"desde", "hasta", "n"} (numérica) o {"sin_valor": true, "n"}. Por propiedad (en orden de clave), la
    lista de N filas (cada una repetida según su cantidad, en el orden del cuadro) se baraja con
    mulberry32(fnv1a(«semilla:guia:clave»)) (Fisher–Yates, de atrás para adelante) y la entrevista k
    toma la k-ésima; después, en orden de k, cada tramo numérico sortea su entero con el mismo generador.
    Devuelve, por entrevista, (valores para el motor, textos para {guia.clave}, índice de fila por clave).
    """
    salida: list[tuple[dict, dict, dict]] = [({}, {}, {}) for _ in range(n)]
    for clave in sorted(cuadro):
        prop = cuadro[clave]
        filas = list(prop.get("filas") or [])
        lista = [i for i, f in enumerate(filas) for _ in range(int(f.get("n") or 0))]
        if len(lista) != n:
            raise ValueError(f"las cantidades de «{clave}» suman {len(lista)} y no {n}")
        azar = mulberry32(fnv1a(f"{semilla}:guia:{clave}"))
        for i in range(n - 1, 0, -1):
            j = _entero(azar, i + 1)
            lista[i], lista[j] = lista[j], lista[i]
        for k, i in enumerate(lista):
            f = filas[i]
            valores, textos, filas_k = salida[k]
            filas_k[clave] = i
            if f.get("sin_valor"):
                continue
            if prop.get("tipo") == "numerica":
                lo, hi = int(f["desde"]), int(f["hasta"])
                v = lo + _entero(azar, hi - lo + 1) if hi >= lo else lo
                valores[clave], textos[clave] = v, str(v)
            else:
                valores[clave] = f["valor"]
                textos[clave] = str(f.get("texto") or f["valor"])
    return salida


def etiqueta_fila(prop: Mapping[str, Any], f: Mapping[str, Any]) -> str:
    """Cómo se nombra una fila del cuadro en el informe."""
    if f.get("sin_valor"):
        return "(sin valor)"
    if prop.get("tipo") == "numerica":
        return f"{int(f['desde'])}–{int(f['hasta'])}"
    return str(f.get("texto") or f["valor"])


def simular(definicion: Mapping[str, Any], n: int, semilla: int, fijadas: Mapping[str, Any] | None = None,
            guia: Mapping[str, Any] | None = None) -> dict:
    n = max(MIN_ENTREVISTAS, min(MAX_ENTREVISTAS, int(n)))
    semilla = int(semilla) & 0xFFFFFFFF
    fijadas = dict(fijadas or {})
    # C58: sin cuadro, la guía queda vacía, como en C40.
    guias = repartir_guia(guia, n, semilla) if guia else None
    por_valor: dict[str, list[dict]] = {
        clave: [{"valor": etiqueta_fila(guia[clave], f), "entrevistas": 0, "con_fin": 0} for f in guia[clave].get("filas") or []]
        for clave in sorted(guia or {})}
    alcanzadas: dict[str, int] = {}
    fines: dict[str, int] = {}
    ramas: dict[str, int] = {}
    bloqueos: dict[tuple, dict] = {}
    avisos: dict[tuple, dict] = {}
    errores: list[dict] = []
    largos: list[int] = []
    lectura: dict[str, dict] = {}
    grillas: dict[tuple, dict] = {}
    abiertas: dict[tuple, dict] = {}
    entrevistas = []
    sin_fin = 0
    for k in range(n):
        semilla_caso = fnv1a(f"{semilla}:{k}")
        valores, textos_guia, filas_guia = guias[k] if guias else ({}, {}, {})
        m = Motor(definicion, valores, semilla_caso, textos_guia, rotacion=k)
        azar = mulberry32(fnv1a(f"{semilla}:{k}:respuestas"))
        if m.rama is not None:
            ramas[m.rama] = ramas.get(m.rama, 0) + 1
        r: dict[str, Any] = dict(fijadas)
        visitadas: list[str] = []
        largo = 0
        palabras = respuestas = 0
        # C83: lo que esta entrevista ya contó (una vez por entrevista) y la racha de abiertas en curso.
        vistas: set[tuple] = set()
        racha: list[tuple[str, str]] = []

        def cerrar_racha() -> None:
            if len(racha) > MAX_ABIERTAS_SEGUIDAS:
                clave = ("abiertas",) + tuple(q for _, q in racha)
                x = abiertas.setdefault(clave[1:], {"pantalla": racha[0][0], "desde": racha[0][1], "hasta": racha[-1][1],
                                                    "preguntas": len(racha), "veces": 0})
                if clave not in vistas:
                    vistas.add(clave)
                    x["veces"] += 1
            racha.clear()

        fin = None
        try:
            paso = m.primera(r)
            while paso.pantalla is not None:
                pid = paso.pantalla
                if pid in visitadas or len(visitadas) >= MAX_PANTALLAS:
                    raise ValueError(f"el flujo vuelve a la pantalla {pid} (ciclo)")
                visitadas.append(pid)
                base = partir(pid)[0]
                alcanzadas[base] = alcanzadas.get(base, 0) + 1
                e: dict[str, str] = {}
                for _ in range(INTENTOS):
                    for q in m.preguntas(pid, r):
                        # C74: una pregunta marcada no se responde; si traba el flujo, queda trabado.
                        if q["tipo"] not in ("formula", "enunciado") and q["id"] not in fijadas and not q.get("no_simular"):
                            _generar(m, q, r, azar)
                    r = m.calcular_formulas(pid, r)
                    e = m.validar_pantalla(pid, r)
                    if not e:
                        break
                if e:
                    for variable, mensaje in e.items():
                        x = bloqueos.setdefault((base, variable, mensaje), {
                            "pantalla": base, "variable": "" if variable == "*" else partir(variable)[0], "mensaje": mensaje, "veces": 0})
                        x["veces"] += 1
                    break
                for a in m.avisos(pid, r):
                    x = avisos.setdefault((base, a["indice"]), {"pantalla": base, "mensaje": a["error"], "veces": 0})
                    x["veces"] += 1
                # C91: un enunciado se lee (está en qs, sus palabras cuentan) pero no es una pregunta del largo.
                qs = [q for q in m.preguntas(pid, r) if q["tipo"] != "formula"]
                largo += sum(q["tipo"] != "enunciado" for q in qs)
                # C83: lo que se lee y lo que se contesta en esta pantalla.
                w, n_r = _lectura(m, pid, qs, r)
                palabras += w
                respuestas += n_r
                lp = lectura.setdefault(base, {"visitas": 0, "palabras": 0, "respuestas": 0})
                lp["visitas"] += 1
                lp["palabras"] += w
                lp["respuestas"] += n_r
                for q in qs:
                    qbase = partir(q["id"])[0]
                    if q["tipo"] == "texto":
                        racha.append((base, qbase))
                        continue
                    if q["tipo"] == "enunciado":
                        continue              # C91: como la fórmula, no corta la racha de abiertas
                    cerrar_racha()
                    nf = len(m.filas(q, r)) if q["tipo"] == "grilla" else 0
                    if nf > MAX_FILAS_GRILLA:
                        g = grillas.setdefault((base, qbase), {"pantalla": base, "pregunta": qbase, "filas": nf, "veces": 0})
                        g["filas"] = max(g["filas"], nf)
                        if ("grilla", base, qbase) not in vistas:
                            vistas.add(("grilla", base, qbase))
                            g["veces"] += 1
                paso = m.siguiente(pid, r)
            if paso.pantalla is None and paso.fin is not None:
                fin = int(paso.fin)
        except Exception as x:  # noqa: BLE001 — un error del motor es un resultado de la simulación
            if len(errores) < 20:
                errores.append({"entrevista": k + 1, "mensaje": str(x)})
        cerrar_racha()   # también la de una entrevista que cortó un bloqueo o un error
        if fin is None:
            sin_fin += 1
        else:
            fines[str(fin)] = fines.get(str(fin), 0) + 1
        largos.append(largo)
        e_k = {"numero": k + 1, "semilla": semilla_caso, "rotacion": k, "rama": m.rama, "fin": fin, "visitadas": visitadas,
               "respuestas": r, "duracion": {"palabras": palabras, "respuestas": respuestas}}
        if guias:
            e_k["guia"] = {clave: valores.get(clave) for clave in sorted(guia)}
            for clave, i in filas_guia.items():
                por_valor[clave][i]["entrevistas"] += 1
                if fin is not None:
                    por_valor[clave][i]["con_fin"] += 1
        entrevistas.append(e_k)
    todas = [p["id"] for b in definicion["bloques"] for p in b["pantallas"]]
    orden = lambda x: (-x["veces"], x["pantalla"], x["mensaje"])  # noqa: E731
    informe = {
        "n": n, "semilla": semilla,
        "fines": dict(sorted(fines.items())), "sin_fin": sin_fin,
        "alcanzadas": {p: alcanzadas.get(p, 0) for p in todas},
        "nunca": [p for p in todas if not alcanzadas.get(p)],
        "bloqueos": sorted(bloqueos.values(), key=orden),
        "avisos": sorted(avisos.values(), key=orden),
        "largo": {"media": math.floor((sum(largos) / n) * 100 + 0.5) / 100, "minimo": min(largos), "maximo": max(largos)},
        "ramas": dict(sorted(ramas.items())),
        "errores": errores,
        "lectura": {p: lectura.get(p, {"visitas": 0, "palabras": 0, "respuestas": 0}) for p in todas},
        "fatiga": {
            "grillas": sorted(grillas.values(), key=lambda x: (-x["veces"], x["pantalla"], x["pregunta"])),
            "abiertas": sorted(abiertas.values(), key=lambda x: (-x["veces"], x["pantalla"], x["desde"], x["hasta"], x["preguntas"])),
        },
        "entrevistas": entrevistas,
    }
    if guias:
        informe["guia"] = por_valor
    return informe


def _lectura(m: Motor, pid: str, qs: list[dict], r: Mapping[str, Any]) -> tuple[int, int]:
    """C83, R83.2: (palabras que lee el encuestador, respuestas) en una visita a la pantalla.

    Lee el texto de la pantalla (el speech) y el de cada pregunta; las opciones de simple, múltiple y
    ranking, salvo en una simple con buscador (C48); en grilla, las filas y la escala una vez; en suma, las
    filas; en tabla, las filas y el texto de cada columna una vez. No lee la ayuda (es instrucción para el
    encuestador) ni la presentación. Con las referencias reemplazadas y sin las marcas de formato.
    Respuestas: una por pregunta; en grilla y suma, una por fila; en tabla, una por celda. Un enunciado
    (C91, R91.4) suma las palabras de su texto y ninguna respuesta; su ayuda tampoco se cuenta."""
    it = m.iteracion(pid, r)

    def w(t: Any) -> int:
        return contar_palabras(sin_marcas(m.texto(t, r, False, it)))

    def ws(items: list[dict]) -> int:   # opciones, filas y columnas ya traen el texto reemplazado
        return sum(contar_palabras(sin_marcas(x.get("texto"))) for x in items)

    palabras = w(m.pantalla(pid).get("texto"))
    respuestas = 0
    for q in qs:
        t = q["tipo"]
        palabras += w(q.get("texto"))
        if t == "enunciado":
            continue
        if t in ("simple", "multiple", "ranking"):
            ops = m.opciones(q, r)
            if not (t == "simple" and (q.get("buscar") is True or (q.get("buscar") is not False and len(ops) > LISTA_LARGA))):
                palabras += ws(ops)
            respuestas += 1
        elif t == "grilla":
            filas = m.filas(q, r)
            palabras += ws(filas) + ws(m.opciones(q, r))
            respuestas += len(filas)
        elif t == "suma":
            filas = m.filas(q, r)
            palabras += ws(filas)
            respuestas += len(filas)
        elif t == "tabla":
            filas, cols = m.filas(q, r), m.columnas(q, r)
            palabras += ws(filas) + ws(cols)
            respuestas += len(filas) * len(cols)
        else:
            respuestas += 1
    return palabras, respuestas


def _entero(azar: Callable[[], float], n: int) -> int:
    return math.floor(azar() * n)


def _elegir(azar: Callable[[], float], n: int, k: int) -> list[int]:
    idx = list(range(n))
    for i in range(k):
        j = i + _entero(azar, n - i)
        idx[i], idx[j] = idx[j], idx[i]
    return idx[:k]


def _numero(q: Mapping[str, Any], azar) -> str:
    lo = math.ceil(q.get("minimo", 0))
    hi = math.floor(q.get("maximo", lo + 100))
    if hi < lo:
        return str(lo)
    return str(lo + _entero(azar, hi - lo + 1))


def _fecha(azar) -> str:
    a, m, d = 2000 + _entero(azar, 25), 1 + _entero(azar, 12), 1 + _entero(azar, 28)
    return f"{a}-{m:02d}-{d:02d}"


def _hora(azar) -> str:
    h, m = _entero(azar, 24), _entero(azar, 60)
    return f"{h:02d}:{m:02d}"


def _texto(m: Motor, q: Mapping[str, Any], r: Mapping[str, Any]) -> str:
    for t in TEXTOS:
        if m._validar_pregunta({**q, "obligatoria": True}, {**r, q["id"]: t}) is None:
            return t
    return TEXTOS[0]


def _elegidas(ops: list[dict], q: Mapping[str, Any], azar) -> list[str]:
    n = len(ops)
    minimo = min(n, max(1, q.get("min_respuestas", 1)))
    maximo = max(minimo, min(n, q.get("max_respuestas", n)))
    k = minimo + _entero(azar, maximo - minimo + 1)
    xs = [ops[i] for i in sorted(_elegir(azar, n, k))]
    if any(o.get("exclusiva") for o in xs) and len(xs) > 1:
        xs = [o for o in xs if not o.get("exclusiva")]
    return [o["codigo"] for o in xs]


def _parte(spec: Mapping[str, Any], resto: int, ultima: bool, azar) -> int:
    """Lo que le toca a un ítem al repartir un total (la suma de C43 y la columna con total de C86):
    la última fila se lleva lo que falta; las demás, al azar entre 0 y lo que queda (tope `maximo`)."""
    if ultima:
        return resto
    tope = min(resto, math.floor(spec["maximo"])) if "maximo" in spec else resto
    return _entero(azar, max(tope, 0) + 1)


def _generar(m: Motor, q: Mapping[str, Any], r: dict[str, Any], azar) -> None:
    t = q["tipo"]
    if t == "simple":
        ops = m.opciones(q, r)
        if not ops:
            return
        o = ops[_entero(azar, len(ops))]
        r[q["id"]] = o["codigo"]
        if o.get("otro"):
            r[q["id"] + ".otro"] = "otro simulado"
    elif t == "multiple":
        ops = m.opciones(q, r)
        if not ops:
            return
        xs = _elegidas(ops, q, azar)
        r[q["id"]] = xs
        if any(o.get("otro") and o["codigo"] in xs for o in ops):
            r[q["id"] + ".otro"] = "otro simulado"
    elif t == "grilla":
        ops = m.opciones(q, r)
        celda = q.get("tipo_celda", "simple")
        for f in m.filas(q, r):
            v = f"{q['id']}.{f['codigo']}"
            if celda == "simple":
                if ops:
                    r[v] = ops[_entero(azar, len(ops))]["codigo"]
            elif celda == "multiple":
                if ops:
                    r[v] = _elegidas(ops, {}, azar)
            elif celda == "numero":
                r[v] = _numero(q, azar)
            else:
                r[v] = "respuesta simulada"
    elif t == "ranking":
        ops = m.opciones(q, r)
        k = min(q.get("posiciones", len(ops)), len(ops))
        if k:
            r[q["id"]] = [ops[i]["codigo"] for i in _elegir(azar, len(ops), k)]
    elif t == "suma":
        filas = m.filas(q, r)
        resto = math.floor(q.get("total", 100))
        for i, f in enumerate(filas):
            v = _parte(q, resto, i == len(filas) - 1, azar)
            resto -= v
            r[f"{q['id']}.{f['codigo']}"] = str(v)
    elif t == "tabla":
        cols = m.columnas(q, r)
        filas = m.filas(q, r)
        # C86: una columna con total se reparte como la suma; lo que falta va a la última fila visible.
        restos = {c["id"]: math.floor(c["total"]) for c in cols if c["tipo"] == "numero" and "total" in c}
        for i, f in enumerate(filas):
            for c in cols:
                v = f"{q['id']}.{f['codigo']}.{c['id']}"
                ops = c.get("opciones") or []
                if c["tipo"] == "simple":
                    if ops:
                        r[v] = ops[_entero(azar, len(ops))]["codigo"]
                elif c["tipo"] == "multiple":
                    if ops:
                        r[v] = _elegidas(ops, c, azar)
                elif c["tipo"] == "numero" and c["id"] in restos:
                    x = _parte(c, restos[c["id"]], i == len(filas) - 1, azar)
                    restos[c["id"]] -= x
                    r[v] = str(x)
                elif c["tipo"] == "numero":
                    r[v] = _numero(c, azar)
                elif c["tipo"] == "fecha":
                    r[v] = _fecha(azar)
                else:
                    r[v] = _texto(m, {**c, "id": v, "tipo": "texto"}, r)
    elif t in ("numero", "codigo"):
        r[q["id"]] = _numero(q, azar)
    elif t == "fecha":
        r[q["id"]] = _fecha(azar)
    elif t == "hora":
        r[q["id"]] = _hora(azar)
    elif t == "texto":
        r[q["id"]] = _texto(m, q, r)
