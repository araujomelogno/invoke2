"""C40, R40.3: la exportación de una simulación, con las mismas columnas que la exportación real.

Corre invoke/dominio/simulador.py (el gemelo del simulador del navegador, misma semilla, mismas
respuestas) y arma el archivo con las funciones de exportacion.py. No escribe en invoke.evento ni en
las respuestas: solo lee la versión del cuestionario. El archivo lleva SIMULADO en el nombre y en una
columna.
"""
from __future__ import annotations

import math

from .. import db
from ..dominio.cuestionario import COMPLETA, claves_guia
from ..dominio.simulador import MAX_ENTREVISTAS, MIN_ENTREVISTAS, simular
from ..enrutador import ErrorHttp
from . import exportacion


def exportar(cur, cuestionario_id: int, datos: dict) -> tuple[bytes, str, str]:
    c = db.uno(cur, """SELECT c.definicion, c.version, e.codigo FROM invoke.cuestionario c JOIN invoke.estudio e ON e.id = c.estudio_id
                       WHERE c.id = %s""", (cuestionario_id,))
    if not c:
        raise ErrorHttp(404, "cuestionario inexistente")
    formato = datos.get("formato", "xlsx")
    if formato not in exportacion.TIPOS:
        raise ErrorHttp(400, "formato: csv, xlsx o sav")
    try:
        n, semilla = int(datos.get("n", 100)), int(datos.get("semilla", 1))
    except (TypeError, ValueError) as e:
        raise ErrorHttp(400, "n y semilla son números enteros") from e
    if not MIN_ENTREVISTAS <= n <= MAX_ENTREVISTAS:
        raise ErrorHttp(400, f"se simulan entre {MIN_ENTREVISTAS} y {MAX_ENTREVISTAS} entrevistas")
    fijadas = datos.get("fijadas") or {}
    if not isinstance(fijadas, dict):
        raise ErrorHttp(400, "fijadas: un objeto variable → valor")
    guia = datos.get("guia") or None
    if guia is not None and not isinstance(guia, dict):
        raise ErrorHttp(400, "guia: un objeto clave → {tipo, filas}")
    definicion = c["definicion"]
    try:
        # C58: con el cuadro de la guía, cada entrevista tiene la suya (las cantidades suman N).
        res = simular(definicion, n, semilla, fijadas, guia)
    except ValueError as e:
        raise ErrorHttp(400, str(e)) from e
    columnas, filas, meta = tabla(definicion, c["version"], res)
    contenido = {"csv": lambda: exportacion.a_csv(columnas, filas), "xlsx": lambda: exportacion.a_xlsx(columnas, filas, meta),
                 "sav": lambda: exportacion.a_sav(columnas, filas, meta)}[formato]()
    tipo, ext = exportacion.TIPOS[formato]
    return contenido, tipo, f"{c['codigo']}-v{c['version']}-SIMULADO-{n}x{semilla}.{ext}"


def tabla(definicion: dict, version: int, res: dict) -> tuple[list[str], list[dict], dict]:
    """Las columnas, las filas y el diccionario de una simulación, como los de exportacion.datos."""
    respuestas = [e["respuestas"] for e in res["entrevistas"]]
    variables, meta = exportacion._variables(definicion, respuestas)
    meta["simulado"] = {"texto": "Entrevista simulada (C40): no es un dato de campo", "etiquetas": {}}
    filas = []
    for e in res["entrevistas"]:
        fila = {k: None for k in exportacion.COLUMNAS_FIJAS}
        fila.update({"caso_id": e["numero"], "identificador": f"SIMULADO-{e['numero']}", "origen": "simulado",
                     "grupo_calculo": "C" if e["fin"] == COMPLETA else None, "disposicion_encuesta": e["fin"],
                     "version_cuestionario": version, "ponderable": 0, "simulado": 1})
        # La semilla de la entrevista es la del caso: la rama (_RAMA) sale igual que en la simulación.
        # C85: con la guía de la entrevista, la marca de precarga compara contra lo mismo que vio el simulador.
        fila.update(exportacion.valores(variables, meta, e["respuestas"], definicion, e["semilla"], guia=e.get("guia"),
                                        rotacion=e.get("rotacion")))
        # C58, R58.4: una columna guia.clave por propiedad, con el valor de la entrevista.
        fila.update({f"guia.{k}": v for k, v in (e.get("guia") or {}).items()})
        filas.append(fila)
    claves = sorted(res.get("guia") or {})
    for k in claves:
        meta[f"guia.{k}"] = {"texto": f"Propiedad de guía simulada «{k}» (C58)", "etiquetas": {}}
    return exportacion.COLUMNAS_FIJAS + variables + [f"guia.{k}" for k in claves] + ["simulado"], filas, meta


# C58, R58.2: cuántos valores distintos de una propiedad de texto se copian (los más frecuentes).
MAX_TEXTOS = 10


def _cuartiles(valores: list[float]) -> list[tuple[int, int]]:
    """Tramos enteros desde el mínimo hasta el máximo cortados en los cuartiles, sin repetir ni vacíos."""
    xs = sorted(valores)
    if not xs:
        return []

    def q(f: float) -> float:
        i = f * (len(xs) - 1)
        a = int(i)
        return xs[a] + (xs[min(a + 1, len(xs) - 1)] - xs[a]) * (i - a)

    cortes = [math.floor(xs[0]), math.floor(q(0.25)), math.floor(q(0.5)), math.floor(q(0.75)), math.ceil(xs[-1])]
    tramos: list[tuple[int, int]] = []
    desde = cortes[0]
    for c in cortes[1:4]:
        if c >= desde and (not tramos or c > tramos[-1][1]) and c < cortes[4]:
            tramos.append((desde, c))
            desde = c + 1
    tramos.append((desde, max(desde, cortes[4])))
    return tramos


def guia_real(cur, cuestionario_id: int) -> dict:
    """R58.2: la distribución real de cada propiedad que el cuestionario usa, en los casos del estudio.

    Categórica: cuántos casos por categoría activa; numérica: tramos por cuartiles; texto: los valores
    más frecuentes. En todas, «sin valor» son los casos sin esa propiedad. Las cantidades son reales: el
    navegador las escala a N. Solo lee.
    """
    c = db.uno(cur, "SELECT definicion, estudio_id FROM invoke.cuestionario WHERE id = %s", (cuestionario_id,))
    if not c:
        raise ErrorHttp(404, "cuestionario inexistente")
    claves = claves_guia(c["definicion"])
    total = db.uno(cur, "SELECT count(*) AS n FROM invoke.caso WHERE estudio_id = %s", (c["estudio_id"],))["n"]
    con_guia = db.uno(cur, """SELECT count(*) AS n FROM invoke.caso_propiedad v JOIN invoke.caso k ON k.id = v.caso_id
                              WHERE k.estudio_id = %s""", (c["estudio_id"],))["n"]
    if not total or not con_guia:
        return {"disponible": False, "motivo": "El estudio no tiene guía cargada: no hay de dónde copiar.", "casos": total,
                "propiedades": {}}
    salida: dict[str, dict] = {}
    for clave in claves:
        p = db.uno(cur, "SELECT id, tipo FROM invoke.propiedad_guia WHERE clave = %s", (clave,))
        if not p:
            continue
        valores = db.todos(cur, """SELECT v.categoria_id, v.valor_num, v.valor_texto FROM invoke.caso_propiedad v
                                   JOIN invoke.caso k ON k.id = v.caso_id
                                   WHERE k.estudio_id = %s AND v.propiedad_id = %s""", (c["estudio_id"], p["id"]))
        filas: list[dict] = []
        if p["tipo"] == "categorica":
            cats = db.todos(cur, """SELECT id, clave, etiqueta FROM invoke.propiedad_categoria
                                    WHERE propiedad_id = %s AND activa ORDER BY orden, etiqueta, id""", (p["id"],))
            por_cat: dict[int, int] = {}
            for v in valores:
                por_cat[v["categoria_id"]] = por_cat.get(v["categoria_id"], 0) + 1
            filas = [{"valor": x["clave"], "texto": x["etiqueta"], "n": por_cat.get(x["id"], 0)} for x in cats]
        elif p["tipo"] == "numerica":
            nums = [float(v["valor_num"]) for v in valores if v["valor_num"] is not None]
            for desde, hasta in _cuartiles(nums):
                filas.append({"desde": desde, "hasta": hasta, "n": sum(1 for x in nums if desde <= x < hasta + 1)})
        else:
            cuenta: dict[str, int] = {}
            for v in valores:
                t = v["valor_texto"]
                if t is not None and t.strip():
                    cuenta[t] = cuenta.get(t, 0) + 1
            for t, n in sorted(cuenta.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_TEXTOS]:
                filas.append({"valor": t, "n": n})
        con_valor = sum(f["n"] for f in filas)
        filas.append({"sin_valor": True, "n": total - len(valores)})
        salida[clave] = {"tipo": p["tipo"], "filas": filas, "otros": len(valores) - con_valor}
    return {"disponible": True, "casos": total, "propiedades": salida}
