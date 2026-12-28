"""Cuotas: un nombre, un objetivo y una condición (C14). El avance es una consulta, nunca un contador.

La condición está en el lenguaje de expresiones del cuestionario, con los operadores que produce el
armador (SUBCONJUNTO_CUOTAS). La base la valida al guardar y la evalúa en los tres momentos en que
importa: el conteo de logradas, la exclusión del pool y el control durante la entrevista (0019).
"""
from __future__ import annotations

import decimal

from .. import db
from ..dominio import expresiones as ex
from ..dominio.cuestionario import RESERVADAS_GUIA
from ..enrutador import ErrorHttp
from . import recalculo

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


# C100, DI-244: lo que queda de una cuota en `estudio_modificado` (antes y después).
_RASTRO = ("nombre", "condicion", "objetivo", "porcentaje", "activa", "momento")


def _rastro(q: dict | None) -> dict | None:
    if q is None:
        return None
    return {k: float(q[k]) if isinstance(q[k], decimal.Decimal) else q[k] for k in _RASTRO}


def _fila(cur, cuota_id: int) -> dict:
    q = db.uno(cur, "SELECT * FROM invoke.cuota WHERE id = %s", (cuota_id,))
    if not q:
        raise ErrorHttp(404, "cuota inexistente")
    return q


def _registrar(cur, estudio_id: int, autor: str, accion: str, cuota_id: int, antes: dict | None, despues: dict | None) -> dict:
    """DI-244: toda cuota deja rastro (también las de pool) y, si es de entrevista y cambia lo que usa el recálculo,
    la base deja un recálculo pendiente (R100.1); la ruta lanza el trabajo después del commit."""
    db.evento(cur, "estudio_modificado", estudio_id=estudio_id, autor=autor,
              datos={"accion": accion, "cuota_id": cuota_id, "antes": _rastro(antes), "despues": _rastro(despues)})
    iniciados = recalculo.confirmar(cur)
    return {"recalculo_iniciado": iniciados[0] if iniciados else None}


def _autor(cur, autor: str) -> None:
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (autor,))


def crear(cur, estudio_id: int, datos: dict, autor: str = "sistema") -> dict:
    _autor(cur, autor)
    d = _datos(cur, datos, todos=True)
    cols = ", ".join(["estudio_id", *d])
    q = db.uno(cur, f"INSERT INTO invoke.cuota ({cols}) VALUES (%s{', %s' * len(d)}) RETURNING *",
               (estudio_id, *d.values()))
    return {**q, **_registrar(cur, estudio_id, autor, "cuota_creada", q["id"], None, q)}


def actualizar(cur, cuota_id: int, datos: dict, autor: str = "sistema") -> dict:
    _autor(cur, autor)
    d = _datos(cur, datos, todos=False)
    if not d:
        raise ErrorHttp(400, "nada para actualizar")
    antes = _fila(cur, cuota_id)
    sets = ", ".join(f"{k} = %s" for k in d)
    q = db.uno(cur, f"UPDATE invoke.cuota SET {sets} WHERE id = %s RETURNING *", (*d.values(), cuota_id))
    if _rastro(antes) == _rastro(q):
        return {**q, "recalculo_iniciado": None}
    return {**q, **_registrar(cur, q["estudio_id"], autor, "cuota_modificada", cuota_id, antes, q)}


def borrar(cur, cuota_id: int, autor: str = "sistema") -> dict:
    _autor(cur, autor)
    antes = _fila(cur, cuota_id)
    cur.execute("DELETE FROM invoke.cuota WHERE id = %s", (cuota_id,))
    return {"ok": True, **_registrar(cur, antes["estudio_id"], autor, "cuota_borrada", cuota_id, antes, None)}


def consecuencias(cur, estudio_id: int, cuota_id: int | None, datos: dict | None, borrar: bool = False) -> dict:
    """C100, R100.2: lo que haría el recálculo si se guardara (o se borrara) la cuota, sin escribir nada. Una cuota de
    pool antes y después no recalcula (R100.1: se evalúa en cada entrega); la base lo ve porque no cambia la foto."""
    if not db.uno(cur, "SELECT 1 FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    q = None
    if cuota_id is not None:
        q = _fila(cur, int(cuota_id))
        if q["estudio_id"] != estudio_id:
            raise ErrorHttp(404, "cuota inexistente")
    d = {k: (datos or {})[k] for k in CAMPOS if k in (datos or {})}
    if not borrar and (q is None or "condicion" in d):
        _validar_condicion(cur, d.get("condicion"))
    condicion = None if borrar else d.get("condicion", q and q["condicion"])
    despues = None if condicion is None else db.uno(
        cur, """SELECT CASE WHEN cardinality(invoke.condicion_variables(%s)) > 0 THEN 'entrevista' ELSE 'pool' END AS m""",
        (db.Jsonb(condicion),))["m"]
    propuesta = {"cuota": {"id": q and q["id"], "borrar": bool(borrar), "datos": d}}
    a = recalculo.consecuencias_de(cur, estudio_id, propuesta)
    if not a["dispara"] and a["no_dispara"] == "sin_cambios" and {q and q["momento"], despues} <= {None, "pool"}:
        a["texto"] = "Es una cuota de pool: no recalcula casos, porque se evalúa en cada entrega."
    return a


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
