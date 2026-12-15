"""C40: entrevistas simuladas. Gemelo de web/js/simulador.js (regla 9): con la misma semilla, las dos
dan el mismo informe y las mismas respuestas (batería tests/compartidos/simulacion.json).

Cada entrevista k usa la semilla de caso fnv1a(«semilla:k») y su propio generador de respuestas,
mulberry32(fnv1a(«semilla:k:respuestas»)). Las respuestas son válidas para cada tipo. Si una pantalla
no valida después de tres intentos, la entrevista se corta y la validación cuenta como bloqueo. No
escribe nada en ningún lado: el servidor la usa para la exportación simulada (R40.3).
"""
from __future__ import annotations

import math
from typing import Any, Callable, Mapping

from .cuestionario import Motor, fnv1a, mulberry32, partir

MIN_ENTREVISTAS = 10
MAX_ENTREVISTAS = 5000
INTENTOS = 3
MAX_PANTALLAS = 2000
TEXTOS = ["respuesta simulada", "simulado@ejemplo.com", "099123456", "12345678", "ABC123", "S"]


def simular(definicion: Mapping[str, Any], n: int, semilla: int, fijadas: Mapping[str, Any] | None = None) -> dict:
    n = max(MIN_ENTREVISTAS, min(MAX_ENTREVISTAS, int(n)))
    semilla = int(semilla) & 0xFFFFFFFF
    fijadas = dict(fijadas or {})
    alcanzadas: dict[str, int] = {}
    fines: dict[str, int] = {}
    ramas: dict[str, int] = {}
    bloqueos: dict[tuple, dict] = {}
    avisos: dict[tuple, dict] = {}
    errores: list[dict] = []
    largos: list[int] = []
    entrevistas = []
    sin_fin = 0
    for k in range(n):
        semilla_caso = fnv1a(f"{semilla}:{k}")
        m = Motor(definicion, {}, semilla_caso)
        azar = mulberry32(fnv1a(f"{semilla}:{k}:respuestas"))
        if m.rama is not None:
            ramas[m.rama] = ramas.get(m.rama, 0) + 1
        r: dict[str, Any] = dict(fijadas)
        visitadas: list[str] = []
        largo = 0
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
                        if q["tipo"] != "formula" and q["id"] not in fijadas:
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
                largo += sum(1 for q in m.preguntas(pid, r) if q["tipo"] != "formula")
                paso = m.siguiente(pid, r)
            if paso.pantalla is None and paso.fin is not None:
                fin = int(paso.fin)
        except Exception as x:  # noqa: BLE001 — un error del motor es un resultado de la simulación
            if len(errores) < 20:
                errores.append({"entrevista": k + 1, "mensaje": str(x)})
        if fin is None:
            sin_fin += 1
        else:
            fines[str(fin)] = fines.get(str(fin), 0) + 1
        largos.append(largo)
        entrevistas.append({"numero": k + 1, "semilla": semilla_caso, "rama": m.rama, "fin": fin, "visitadas": visitadas, "respuestas": r})
    todas = [p["id"] for b in definicion["bloques"] for p in b["pantallas"]]
    orden = lambda x: (-x["veces"], x["pantalla"], x["mensaje"])  # noqa: E731
    return {
        "n": n, "semilla": semilla,
        "fines": dict(sorted(fines.items())), "sin_fin": sin_fin,
        "alcanzadas": {p: alcanzadas.get(p, 0) for p in todas},
        "nunca": [p for p in todas if not alcanzadas.get(p)],
        "bloqueos": sorted(bloqueos.values(), key=orden),
        "avisos": sorted(avisos.values(), key=orden),
        "largo": {"media": math.floor((sum(largos) / n) * 100 + 0.5) / 100, "minimo": min(largos), "maximo": max(largos)},
        "ramas": dict(sorted(ramas.items())),
        "errores": errores,
        "entrevistas": entrevistas,
    }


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
            if i == len(filas) - 1:
                v = resto
            else:
                tope = min(resto, math.floor(q["maximo"])) if "maximo" in q else resto
                v = _entero(azar, max(tope, 0) + 1)
            resto -= v
            r[f"{q['id']}.{f['codigo']}"] = str(v)
    elif t == "tabla":
        cols = m.columnas(q, r)
        for f in m.filas(q, r):
            for c in cols:
                v = f"{q['id']}.{f['codigo']}.{c['id']}"
                ops = c.get("opciones") or []
                if c["tipo"] == "simple":
                    if ops:
                        r[v] = ops[_entero(azar, len(ops))]["codigo"]
                elif c["tipo"] == "multiple":
                    if ops:
                        r[v] = _elegidas(ops, c, azar)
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
