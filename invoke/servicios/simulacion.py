"""C40, R40.3: la exportación de una simulación, con las mismas columnas que la exportación real.

Corre invoke/dominio/simulador.py (el gemelo del simulador del navegador, misma semilla, mismas
respuestas) y arma el archivo con las funciones de exportacion.py. No escribe en invoke.evento ni en
las respuestas: solo lee la versión del cuestionario. El archivo lleva SIMULADO en el nombre y en una
columna.
"""
from __future__ import annotations

from .. import db
from ..dominio.cuestionario import COMPLETA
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
    definicion = c["definicion"]
    res = simular(definicion, n, semilla, fijadas)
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
        fila.update(exportacion.valores(variables, meta, e["respuestas"], definicion, e["semilla"]))
        filas.append(fila)
    return exportacion.COLUMNAS_FIJAS + variables + ["simulado"], filas, meta
