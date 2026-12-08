"""Cuotas: un nombre, un objetivo y una condición (C14). El avance es una consulta, nunca un contador.

La condición está en el lenguaje de expresiones del cuestionario, con los operadores que produce el
armador (SUBCONJUNTO_CUOTAS). La base la valida al guardar y la evalúa en los tres momentos en que
importa: el conteo de logradas, la exclusión del pool y el control durante la entrevista (0019).
"""
from __future__ import annotations

from .. import db
from ..dominio import expresiones as ex
from ..dominio.cuestionario import RESERVADAS_GUIA
from ..enrutador import ErrorHttp

CAMPOS = ("nombre", "condicion", "objetivo", "porcentaje", "activa")


def avance(cur, estudio_id: int) -> list[dict]:
    return db.todos(cur, "SELECT * FROM invoke.cuota_avance WHERE estudio_id = %s ORDER BY nombre", (estudio_id,))


def _validar_condicion(cur, condicion) -> None:
    """Lo que la base rechazaría, dicho en castellano, y además que cada propiedad exista."""
    if not isinstance(condicion, dict) or "op" not in condicion:
        raise ErrorHttp(422, "la cuota necesita una condición armada")
    error = db.uno(cur, "SELECT invoke.condicion_error(%s) AS e", (db.Jsonb(condicion),))["e"]
    if error:
        raise ErrorHttp(422, f"la condición no se puede guardar: {error}")
    claves = sorted(ex.propiedades(condicion) - set(RESERVADAS_GUIA))
    if claves:
        catalogo = {r["clave"]: r["activa"] for r in db.todos(
            cur, "SELECT clave, activa FROM invoke.propiedad_guia WHERE clave = ANY (%s)", (claves,))}
        for c in claves:
            if c not in catalogo:
                raise ErrorHttp(422, f"la propiedad de guía «{c}» no existe en el catálogo")
            if not catalogo[c]:
                raise ErrorHttp(422, f"la propiedad de guía «{c}» está desactivada")


def _datos(cur, datos: dict, todos: bool) -> dict:
    d = {k: datos[k] for k in CAMPOS if k in datos}
    if todos or "condicion" in d:
        _validar_condicion(cur, d.get("condicion"))
    if "condicion" in d:
        d["condicion"] = db.Jsonb(d["condicion"])
    return d


def crear(cur, estudio_id: int, datos: dict) -> dict:
    d = _datos(cur, datos, todos=True)
    cols = ", ".join(["estudio_id", *d])
    return db.uno(cur, f"INSERT INTO invoke.cuota ({cols}) VALUES (%s{', %s' * len(d)}) RETURNING *",
                  (estudio_id, *d.values()))


def actualizar(cur, cuota_id: int, datos: dict) -> dict:
    d = _datos(cur, datos, todos=False)
    if not d:
        raise ErrorHttp(400, "nada para actualizar")
    sets = ", ".join(f"{k} = %s" for k in d)
    q = db.uno(cur, f"UPDATE invoke.cuota SET {sets} WHERE id = %s RETURNING *", (*d.values(), cuota_id))
    if not q:
        raise ErrorHttp(404, "cuota inexistente")
    return q


def borrar(cur, cuota_id: int) -> None:
    cur.execute("DELETE FROM invoke.cuota WHERE id = %s", (cuota_id,))


def evaluar(cur, caso_id: int, respuestas: dict) -> list[dict]:
    """Cuotas llenas en las que el caso cae con sus respuestas vigentes más las en curso."""
    return db.todos(cur, "SELECT * FROM invoke.evaluar_cuotas(%s, %s)", (caso_id, db.Jsonb(respuestas)))


def vista_previa(cur, estudio_id: int, datos: dict) -> dict:
    """P1: dónde se controla la cuota y, si es de pool, cuántos casos de la muestra cargada caen en ella."""
    condicion = datos.get("condicion")
    _validar_condicion(cur, condicion)
    momento = db.uno(cur, """SELECT CASE WHEN cardinality(invoke.condicion_variables(%s)) > 0
                                     THEN 'entrevista' ELSE 'pool' END AS m""", (db.Jsonb(condicion),))["m"]
    est = db.uno(cur, "SELECT objetivo_completas FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not est:
        raise ErrorHttp(404, "estudio inexistente")
    objetivo = datos.get("objetivo")
    if objetivo in (None, "") and datos.get("porcentaje") not in (None, "") and est["objetivo_completas"]:
        objetivo = round(est["objetivo_completas"] * float(datos["porcentaje"]) / 100)
    r = {"momento": momento, "casos": None, "muestra": None, "objetivo": objetivo, "aviso": None}
    if momento == "pool":
        r["casos"] = db.uno(cur, "SELECT invoke.cuota_vista_previa(%s, %s) AS n", (estudio_id, db.Jsonb(condicion)))["n"]
        r["muestra"] = db.uno(cur, "SELECT count(*)::int AS n FROM invoke.caso WHERE estudio_id = %s AND origen = 'marco'",
                              (estudio_id,))["n"]
        if objetivo is not None and r["casos"] < int(objetivo):
            r["aviso"] = (f"Cuota imposible con la muestra cargada: el objetivo es {objetivo} y solo "
                          f"{r['casos']} caso{'s' if r['casos'] != 1 else ''} de la muestra cae{'n' if r['casos'] != 1 else ''} en ella.")
    return r
