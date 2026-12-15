"""Exportación de respuestas: .sav (SPSS), CSV y Excel, con el origen del caso en
cada registro (para poder excluir los fuera de marco del análisis ponderado)."""
from __future__ import annotations

import csv
import io
import os
import re
import tempfile
from typing import Any

from .. import db
from ..dominio import cuestionario as cq
from ..enrutador import ErrorHttp

COLUMNAS_FIJAS = ["caso_id", "identificador", "origen", "caso_origen", "estrato", "area", "guia",
                  "grupo_calculo", "disposicion_encuesta", "disposicion_telefono", "intentos",
                  "encuestador_cierre", "version_cuestionario", "ponderable", "notas"]

# C31, R31.6: las notas del caso salen en la exportación, una debajo de la otra, con fecha y autor. Son
# texto libre que escribe el encuestador: la pantalla de exportación lo advierte.
AVISO_NOTAS = ("La exportación incluye las notas del caso (columna «notas»): son texto libre de los encuestadores "
               "y pueden tener datos personales. Revisalas antes de compartir el archivo.")


def _columnas_pregunta(definicion: dict, q: dict, filas_vistas: dict[str, list[str]]) -> list[tuple[str, dict]]:
    qid, rotulo = q["id"], q.get("texto") or q["id"]
    opciones = cq.opciones_estaticas(definicion, qid)
    etiquetas = {o["codigo"]: o["texto"] for o in opciones}
    out: list[tuple[str, dict]] = []
    tipo = q["tipo"]
    if tipo in ("grilla", "suma", "tabla"):
        filas = cq.filas_estaticas(definicion, q)
        if filas is None:                          # filas_veces con una expresión: las que aparecen en los datos
            filas = [{"codigo": c, "texto": c} for c in filas_vistas.get(qid, [])]
    if tipo == "grilla":
        for f in filas:
            v = f"{qid}.{f['codigo']}"
            if q.get("tipo_celda") == "multiple":   # C43, R43.1: G.a_k, 0 o 1
                for o in q.get("opciones", []):
                    out.append((f"{v}_{o['codigo']}", {"texto": f"{rotulo} — {f['texto']} — {o['texto']}", "etiquetas": {"0": "No", "1": "Sí"},
                                                       "multiple_de": v, "codigo": o["codigo"]}))
            else:
                out.append((v, {"texto": f"{rotulo} — {f['texto']}", "etiquetas": etiquetas if q.get("tipo_celda", "simple") == "simple" else {}}))
    elif tipo == "suma":
        out += [(f"{qid}.{f['codigo']}", {"texto": f"{rotulo} — {f['texto']}", "etiquetas": {}}) for f in filas]
    elif tipo == "tabla":                           # C49, R49.2: T.3.edad, y T.3.columna_k si es múltiple
        for f in filas:
            for c in q.get("columnas", []):
                v = f"{qid}.{f['codigo']}.{c['id']}"
                texto = f"{rotulo} — Fila {f['texto']} — {c.get('texto') or c['id']}"
                if c["tipo"] == "multiple":
                    for o in c.get("opciones", []):
                        out.append((f"{v}_{o['codigo']}", {"texto": f"{texto} — {o['texto']}", "etiquetas": {"0": "No", "1": "Sí"},
                                                           "multiple_de": v, "codigo": o["codigo"]}))
                else:
                    out.append((v, {"texto": texto, "etiquetas": {o["codigo"]: o["texto"] for o in c.get("opciones", [])}}))
                if any(o.get("otro") for o in c.get("opciones", [])):
                    out.append((f"{v}.otro", {"texto": f"{texto} — otro (especificar)", "etiquetas": {}}))
    elif tipo == "multiple":
        for o in opciones:
            out.append((f"{qid}_{o['codigo']}", {"texto": f"{rotulo} — {o['texto']}", "etiquetas": {"0": "No", "1": "Sí"},
                                                  "multiple_de": qid, "codigo": o["codigo"]}))
    elif tipo == "ranking":                         # C43, R43.2: R_1 a R_k, el código en cada posición
        k = min(q.get("posiciones", len(opciones)), len(opciones))
        out += [(f"{qid}_{i}", {"texto": f"{rotulo} — posición {i}", "etiquetas": etiquetas, "posicion_de": qid, "posicion": i})
                for i in range(1, k + 1)]
    else:
        out.append((qid, {"texto": rotulo, "etiquetas": etiquetas}))
    if tipo != "tabla" and any(o.get("otro") for o in opciones):
        out.append((f"{qid}.otro", {"texto": f"{rotulo} — otro (especificar)", "etiquetas": {}}))
    return out


def _codigos_vistos(respuestas: list[dict[str, Any]]) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Las vueltas (P6[k]) y las filas (T.k.…) que aparecen en los datos: para los bloques y tablas cuya
    cantidad sale de una expresión, que no se pueden enumerar desde la definición."""
    vueltas: dict[str, set[str]] = {}
    filas: dict[str, set[str]] = {}
    for r in respuestas:
        for k in r:
            base, cod = cq.partir(k)
            if cod is not None:
                vueltas.setdefault(base, set()).add(cod)
            partes = k.split(".")
            if len(partes) >= 2 and partes[1] != "otro":
                filas.setdefault(base.split(".")[0], set()).add(partes[1])
    orden = lambda xs: sorted(xs, key=lambda c: (0, int(c), "") if c.lstrip("-").isdigit() else (1, 0, c))  # noqa: E731
    return {k: orden(v) for k, v in vueltas.items()}, {k: orden(v) for k, v in filas.items()}


def _variables(definicion: dict, respuestas: list[dict[str, Any]] | None = None) -> tuple[list[str], dict[str, dict]]:
    """Variables en el orden del cuestionario, con su metadato para etiquetas SPSS.

    C38: una pregunta de un bloque que se repite exporta una columna por vuelta, P6[3] (P6_3 en SPSS),
    con la etiqueta de la pregunta y la de la vuelta («… — Marca C»)."""
    vueltas_vistas, filas_vistas = _codigos_vistos(respuestas or [])
    orden: list[str] = []
    meta: dict[str, dict] = {}
    for b in definicion["bloques"]:
        vueltas = cq.vueltas_estaticas(definicion, b) if b.get("repetir") else None
        for p in b["pantallas"]:
            for q in p["preguntas"]:
                cols = _columnas_pregunta(definicion, q, filas_vistas)
                if not b.get("repetir"):
                    for v, m in cols:
                        orden.append(v)
                        meta[v] = m
                    continue
                if vueltas is None:                 # `veces` es una expresión: las vueltas que aparecen en los datos
                    vistas = sorted({c for p2 in b["pantallas"] for q2 in p2["preguntas"] for c in vueltas_vistas.get(q2["id"], [])},
                                    key=lambda c: (0, int(c), "") if c.isdigit() else (1, 0, c))
                    lista = [{"codigo": c, "texto": c} for c in vistas]
                else:
                    lista = vueltas
                for x in lista:
                    for v, m in cols:
                        vv = f"{q['id']}[{x['codigo']}]{v[len(q['id']):]}"
                        m2 = {**m, "texto": f"{m['texto']} — {x['texto']}"}
                        for k in ("multiple_de", "posicion_de"):
                            if k in m2:
                                m2[k] = f"{q['id']}[{x['codigo']}]{m[k][len(q['id']):]}"
                        orden.append(vv)
                        meta[vv] = m2
    if definicion.get("ramas"):
        orden.append("_RAMA")
        meta["_RAMA"] = {"texto": "Rama del cuestionario (C42)", "etiquetas": {}}
    return orden, meta


def valores(variables: list[str], meta: dict[str, dict], r: dict[str, Any], definicion: dict, caso_id: int) -> dict[str, Any]:
    """Las columnas del cuestionario de un caso, con sus respuestas vigentes `r`."""
    fila: dict[str, Any] = {}
    for v in variables:
        m = meta[v]
        if v == "_RAMA":
            fila[v] = cq.Motor(definicion, {}, caso_id).rama
        elif "multiple_de" in m:
            elegidas = r.get(m["multiple_de"]) or []
            fila[v] = 1 if m["codigo"] in [str(x) for x in (elegidas if isinstance(elegidas, list) else [elegidas])] else 0
        elif "posicion_de" in m:
            orden = r.get(m["posicion_de"]) or []
            fila[v] = orden[m["posicion"] - 1] if isinstance(orden, list) and len(orden) >= m["posicion"] else None
        else:
            val = r.get(v)
            fila[v] = ",".join(map(str, val)) if isinstance(val, list) else val
    return fila


def datos(cur, estudio_id: int, solo_completas: bool = True, con_avisos: bool = False) -> tuple[list[str], list[dict], dict]:
    cq_ = db.uno(cur, "SELECT * FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (estudio_id,))
    if not cq_:
        raise ErrorHttp(409, "el estudio no tiene cuestionario publicado")
    definicion = cq_["definicion"]
    casos = db.todos(cur, """
        SELECT k.caso_id, c.identificador, c.origen, c.caso_origen, c.estrato, c.area, g.nombre AS guia,
               k.simbolo AS grupo_calculo, k.ultima_disp_enc AS disposicion_encuesta,
               k.ultima_disp_tel AS disposicion_telefono, k.intentos, p.nombre AS encuestador_cierre
        FROM invoke.clasificar_casos(%s, 'parcial', clock_timestamp()) k
        JOIN invoke.caso c ON c.id = k.caso_id
        JOIN invoke.guia g ON g.id = c.guia_id
        LEFT JOIN invoke.participante p ON p.id = k.participante_cierre
        WHERE (NOT %s OR k.simbolo = 'C')
        ORDER BY k.caso_id""", (estudio_id, solo_completas))
    ids = [c["caso_id"] for c in casos]
    respuestas: dict[int, dict[str, Any]] = {}
    if ids:
        for r in db.todos(cur, "SELECT caso_id, variable, valor FROM invoke.respuesta_vigente WHERE caso_id = ANY(%s)", (ids,)):
            respuestas.setdefault(r["caso_id"], {})[r["variable"]] = r["valor"]
    variables, meta = _variables(definicion, list(respuestas.values()))
    notas: dict[int, list[str]] = {}
    if ids:
        for n in db.todos(cur, """
                SELECT e.caso_id, e.ocurrido_en, COALESCE(u.nombre, e.autor) AS autor, e.datos ->> 'texto' AS texto
                FROM invoke.evento e JOIN invoke.estudio es ON es.id = e.estudio_id
                LEFT JOIN invoke.usuario u ON u.uid = e.autor
                WHERE e.tipo = 'caso_nota' AND e.caso_id = ANY(%s) ORDER BY e.caso_id, e.id""", (ids,)):
            notas.setdefault(n["caso_id"], []).append(f"[{n['ocurrido_en']:%Y-%m-%d %H:%M} {n['autor']}] {n['texto']}")
    extra: list[str] = []
    avisos: dict[int, list[dict]] = {}
    if con_avisos:                                   # C36, R36.4
        extra.append("avisos_confirmados")
        meta["avisos_confirmados"] = {"texto": "Avisos confirmados por el encuestador (C36)", "etiquetas": {}}
        if ids:
            for a in db.todos(cur, """SELECT e.caso_id, e.ocurrido_en, COALESCE(u.nombre, e.autor) AS encuestador, e.datos
                                      FROM invoke.evento e
                                      LEFT JOIN invoke.usuario u ON u.uid = e.autor
                                      WHERE e.tipo = 'aviso_confirmado' AND e.caso_id = ANY(%s) ORDER BY e.caso_id, e.id""", (ids,)):
                avisos.setdefault(a["caso_id"], []).append(a)
    conservar = definicion.get("fuera_de_recorrido") == "conservar"
    if conservar:                                    # C52, R52.3
        extra.append("fuera_de_recorrido")
        meta["fuera_de_recorrido"] = {"texto": "Variables respondidas que quedaron fuera del recorrido (C52)", "etiquetas": {}}
    filas = []
    for c in casos:
        r = respuestas.get(c["caso_id"], {})
        fila = dict(c)
        fila["notas"] = "\n".join(notas.get(c["caso_id"], [])) or None
        fila["version_cuestionario"] = cq_["version"]
        # Política: un caso fuera de marco no tiene peso de diseño y queda fuera del análisis ponderado.
        fila["ponderable"] = 1 if c["origen"] == "marco" else 0
        fila.update(valores(variables, meta, r, definicion, c["caso_id"]))
        if con_avisos:
            fila["avisos_confirmados"] = len(avisos.get(c["caso_id"], []))
            fila["_avisos"] = avisos.get(c["caso_id"], [])
        if conservar:
            m = cq.Motor(definicion, {}, c["caso_id"])
            fila["fuera_de_recorrido"] = " ".join(m.fuera_de_recorrido(r, m.recorrer(r)["visitadas"])) or None
        filas.append(fila)
    return COLUMNAS_FIJAS + variables + extra, filas, meta


def a_csv(columnas: list[str], filas: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columnas, extrasaction="ignore")
    w.writeheader()
    w.writerows(filas)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def a_xlsx(columnas: list[str], filas: list[dict], meta: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "datos"
    ws.append(columnas)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="E96436")
    for f in filas:
        ws.append([f.get(c) for c in columnas])
    ws.freeze_panes = "B2"
    if "avisos_confirmados" in columnas:              # C36, R36.4: el detalle, para control de calidad
        av = wb.create_sheet("avisos")
        av.append(["caso_id", "fecha", "encuestador", "pantalla", "aviso", "respuestas"])
        for f in filas:
            for a in f.get("_avisos", []):
                d = a["datos"]
                av.append([f["caso_id"], a["ocurrido_en"].replace(tzinfo=None), a["encuestador"], d.get("pantalla"), d.get("error"),
                           ", ".join(f"{k}={v}" for k, v in (d.get("respuestas") or {}).items())])
    dic = wb.create_sheet("diccionario")
    dic.append(["variable", "texto", "código", "etiqueta"])
    for v in columnas:
        m = meta.get(v)
        if not m:
            continue
        if m["etiquetas"]:
            for cod, et in m["etiquetas"].items():
                dic.append([v, m["texto"], cod, et])
        else:
            dic.append([v, m["texto"], None, None])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _nombre_spss(v: str, usados: set[str]) -> str:
    # C38 y C49: P6[3] → P6_3, T.3.edad → T_3_edad, P6[3]_1 → P6_3_1.
    v = re.sub(r"\[([^\]]*)\]", r"_\1", v)
    base = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in v)
    if not base[0].isalpha():
        base = "V" + base
    base = base[:60]
    nombre, i = base, 1
    while nombre.lower() in usados:
        i += 1
        nombre = f"{base[:56]}_{i}"
    usados.add(nombre.lower())
    return nombre


def a_sav(columnas: list[str], filas: list[dict], meta: dict) -> bytes:
    import pandas as pd
    import pyreadstat

    usados: set[str] = set()
    nombres = {c: _nombre_spss(c, usados) for c in columnas}
    df = pd.DataFrame([{nombres[c]: f.get(c) for c in columnas} for f in filas], columns=list(nombres.values()))
    etiquetas_var = {nombres[c]: (meta.get(c, {}).get("texto") or c)[:255] for c in columnas}
    etiquetas_val = {}
    for c in columnas:
        m = meta.get(c)
        if m and m["etiquetas"] and all(str(k).lstrip("-").isdigit() for k in m["etiquetas"]):
            col = nombres[c]
            df[col] = pd.to_numeric(df[col], errors="coerce")
            etiquetas_val[col] = {int(k): v[:120] for k, v in m["etiquetas"].items()}
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "datos.sav")
        pyreadstat.write_sav(df, ruta, column_labels=etiquetas_var, variable_value_labels=etiquetas_val)
        with open(ruta, "rb") as fh:
            return fh.read()


TIPOS = {
    "csv": ("text/csv; charset=utf-8", "csv"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "sav": ("application/x-spss-sav", "sav"),
}


def exportar(cur, estudio_id: int, formato: str, solo_completas: bool = True, con_avisos: bool = False) -> tuple[bytes, str, str]:
    if formato not in TIPOS:
        raise ErrorHttp(400, "formato: csv, xlsx o sav")
    columnas, filas, meta = datos(cur, estudio_id, solo_completas, con_avisos)
    codigo = db.uno(cur, "SELECT codigo FROM invoke.estudio WHERE id = %s", (estudio_id,))["codigo"]
    contenido = {"csv": lambda: a_csv(columnas, filas), "xlsx": lambda: a_xlsx(columnas, filas, meta),
                 "sav": lambda: a_sav(columnas, filas, meta)}[formato]()
    tipo, ext = TIPOS[formato]
    return contenido, tipo, f"{codigo}.{ext}"
