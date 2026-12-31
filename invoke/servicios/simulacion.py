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
    # C106: el código del estudio de origen; un cuestionario creado sin estudio, su nombre.
    c = db.uno(cur, """SELECT c.definicion, c.version, COALESCE(e.codigo, b.nombre) AS codigo, b.nombre AS cuestionario
                       FROM invoke.cuestionario c JOIN invoke.cuestionario_base b ON b.id = c.base_id
                       LEFT JOIN invoke.estudio e ON e.id = c.estudio_id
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
    columnas, filas, meta = tabla(definicion, c["version"], res, cuestionario=c["cuestionario"])
    contenido = {"csv": lambda: exportacion.a_csv(columnas, filas), "xlsx": lambda: exportacion.a_xlsx(columnas, filas, meta),
                 "sav": lambda: exportacion.a_sav(columnas, filas, meta)}[formato]()
    tipo, ext = exportacion.TIPOS[formato]
    return contenido, tipo, f"{c['codigo']}-v{c['version']}-SIMULADO-{n}x{semilla}.{ext}"


def tabla(definicion: dict, version: int, res: dict, *, cuestionario: str | None = None) -> tuple[list[str], list[dict], dict]:
    """Las columnas, las filas y el diccionario de una simulación, como los de exportacion.datos (C106, R106.4: con el
    nombre del cuestionario en la columna `cuestionario`)."""
    respuestas = [e["respuestas"] for e in res["entrevistas"]]
    variables, meta = exportacion._variables(definicion, respuestas)
    meta["simulado"] = {"texto": "Entrevista simulada (C40): no es un dato de campo", "etiquetas": {}}
    filas = []
    for e in res["entrevistas"]:
        fila = {k: None for k in exportacion.COLUMNAS_FIJAS}
        fila.update({"caso_id": e["numero"], "identificador": f"SIMULADO-{e['numero']}", "origen": "simulado",
                     "grupo_calculo": "C" if e["fin"] == COMPLETA else None, "disposicion_encuesta": e["fin"],
                     "cuestionario": cuestionario, "version_cuestionario": version, "ponderable": 0, "simulado": 1})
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
    # C106: los casos de los estudios que usan el cuestionario (o, si ninguno, los de su estudio de origen).
    c = db.uno(cur, """SELECT q.definicion, COALESCE(
                              (SELECT array_agg(ec.estudio_id) FROM invoke.estudio_cuestionario_vigente ec WHERE ec.base_id = q.base_id),
                              ARRAY[q.estudio_id]) AS estudios
                       FROM invoke.cuestionario q WHERE q.id = %s""", (cuestionario_id,))
    if not c:
        raise ErrorHttp(404, "cuestionario inexistente")
    c["estudio_id"] = c["estudios"]
    claves = claves_guia(c["definicion"])
    total = db.uno(cur, "SELECT count(*) AS n FROM invoke.caso WHERE estudio_id = ANY(%s)", (c["estudio_id"],))["n"]
    con_guia = db.uno(cur, """SELECT count(*) AS n FROM invoke.caso_propiedad v JOIN invoke.caso k ON k.id = v.caso_id
                              WHERE k.estudio_id = ANY(%s)""", (c["estudio_id"],))["n"]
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
                                   WHERE k.estudio_id = ANY(%s) AND v.propiedad_id = %s""", (c["estudio_id"], p["id"]))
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


# C83, R83.5: la duración real de las completas de la versión publicada, para calibrar la estimada.
# Solo lee hechos: invoke.evento (con la clasificación de los reportes, invoke.clasificar_casos) y
# invoke.respuesta. Nunca caso_estado (regla 2).
_DURACION_REAL = """
WITH q AS (                      -- C106: la última publicada del cuestionario que se edita
  SELECT v.id, v.version
  FROM invoke.cuestionario c JOIN invoke.cuestionario v ON v.base_id = c.base_id AND v.publicado_en IS NOT NULL
  WHERE c.id = %(cq)s ORDER BY v.version DESC LIMIT 1
),
estudios AS (                    -- los estudios que lo usan
  SELECT ec.estudio_id FROM invoke.cuestionario c
  JOIN invoke.estudio_cuestionario_vigente ec ON ec.base_id = c.base_id WHERE c.id = %(cq)s
),
completas AS (                   -- la misma clasificación que los reportes (símbolo C de las fórmulas)
  SELECT k.caso_id FROM estudios s, invoke.clasificar_casos(s.estudio_id, 'parcial', clock_timestamp()) k
  WHERE k.simbolo = 'C'
),
cierre AS (                      -- el evento del puesto que la cerró como completa
  SELECT DISTINCT ON (d.caso_id) d.caso_id, d.llamada_id, d.ocurrido_en
  FROM estudios s
  JOIN invoke.evento d ON d.estudio_id = s.estudio_id AND d.tipo = 'disposicion_encuesta'
  JOIN invoke.estudio es ON es.id = d.estudio_id
  JOIN invoke.disposicion_encuesta de ON de.version_diccionario = es.version_diccionario
                                     AND de.codigo = (d.datos ->> 'codigo')::smallint
  WHERE de.simbolo = 'C' AND d.llamada_id IS NOT NULL
    AND COALESCE(d.datos ->> 'origen', '') NOT IN ('promocion', 'reclasificacion')
  ORDER BY d.caso_id, d.id DESC
),
duraciones AS (
  SELECT extract(epoch FROM ci.ocurrido_en - (
           SELECT min(i.ocurrido_en) FROM invoke.evento i
           WHERE i.llamada_id = ci.llamada_id AND i.caso_id = ci.caso_id AND i.tipo = 'encuesta_iniciada'))::float8 AS segundos
  FROM cierre ci
  JOIN completas USING (caso_id)
  CROSS JOIN q
  WHERE NOT EXISTS (             -- de una sola vez: no se retomó en otra llamada
          SELECT 1 FROM invoke.evento x
          WHERE x.caso_id = ci.caso_id AND x.tipo = 'encuesta_iniciada'
            AND x.llamada_id IS DISTINCT FROM ci.llamada_id)
    AND invoke.cuestionario_de_entrevista(ci.caso_id) = q.id   -- con la versión publicada (C106: la de su entrevista)
)
SELECT count(*) AS completas,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY segundos) AS mediana_s,
       percentile_cont(0.9) WITHIN GROUP (ORDER BY segundos) AS p90_s
FROM duraciones WHERE segundos > 0
"""


def duracion_real(cur, cuestionario_id: int) -> dict:
    """C83, R83.5: mediana y percentil 90 (interpolación lineal, percentile_cont) de lo que duraron las
    completas de la versión publicada del estudio: desde «encuesta_iniciada» hasta la disposición que la
    cerró como completa, en la misma llamada. Quedan afuera las promovidas y las reclasificadas (no tienen
    entrevista que medir), las que se retomaron en otra llamada, las que no tienen «encuesta_iniciada» y las
    que se respondieron con otra versión. Sin completas, {disponible: False, motivo}. Solo lee."""
    c = db.uno(cur, "SELECT base_id FROM invoke.cuestionario WHERE id = %s", (cuestionario_id,))
    if not c:
        raise ErrorHttp(404, "cuestionario inexistente")
    v = db.uno(cur, """SELECT version FROM invoke.cuestionario WHERE base_id = %s AND publicado_en IS NOT NULL
                       ORDER BY version DESC LIMIT 1""", (c["base_id"],))
    if not v:
        return {"disponible": False, "motivo": "El estudio todavía no tiene una versión publicada."}
    x = db.uno(cur, _DURACION_REAL, {"cq": cuestionario_id})
    if not x or not x["completas"]:
        return {"disponible": False, "version": v["version"],
                "motivo": f"Todavía no hay completas de la versión publicada (v{v['version']}) que se puedan medir."}
    return {"disponible": True, "version": v["version"], "completas": x["completas"],
            "mediana_s": round(float(x["mediana_s"])), "p90_s": round(float(x["p90_s"]))}
