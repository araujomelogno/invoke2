"""C101: las respuestas que quedan fuera del recorrido, del lado del servidor (casos de uso sobre SQL).

- `descartar` aplica el descarte de R101.4 a un caso: por cada variable que corresponde según la regla (cierre o
  tramo, invoke/dominio/fuera_de_recorrido.py) deja un nulo en invoke.respuesta y el hecho `respuesta_descartada`
  con el valor anterior. Lo usan el puesto al cerrar cualquier entrevista (estacion.finalizar) y la promoción de una
  parcial (supervision.promover_parcial).
- `cuotas_llenas` evalúa las cuotas de entrevista con las respuestas del recorrido actual (R101.3): lo que quedó fuera
  se manda como null y la base (invoke.evaluar_cuotas, 0019) lo saca con jsonb_strip_nulls, sin migración.
"""
from __future__ import annotations

import logging
from typing import Any, NamedTuple

from .. import db
from ..dominio import fuera_de_recorrido as dominio
from ..dominio.cuestionario import Motor
from ..dominio.expresiones import ErrorExpresion
from . import muestra

log = logging.getLogger("invoke.fuera_de_recorrido")


class Contexto(NamedTuple):
    """Lo que hace falta para recorrer un caso con el motor Python: el cuestionario vigente del estudio, el motor
    armado con la guía y la rotación del caso (las mismas que el puesto) y las respuestas vigentes."""
    cuestionario_id: int
    definicion: dict
    motor: Motor
    vigentes: dict[str, Any]

    @property
    def conservar(self) -> bool:
        """C52, R52.3: el cuestionario pide no descartar nunca (y marcarlo en la exportación)."""
        return self.definicion.get("fuera_de_recorrido", "descartar") == "conservar"


def vigentes(cur, caso_id: int) -> dict[str, Any]:
    """Las respuestas vigentes del caso, con los nulos de descartes anteriores."""
    return {r["variable"]: r["valor"] for r in db.todos(
        cur, "SELECT variable, valor FROM invoke.respuesta_vigente WHERE caso_id = %s", (caso_id,))}


def rotacion(cur, caso_id: int) -> int | None:
    """C84: el ordinal de rotación del caso (0041); None si nunca empezó una entrevista."""
    f = db.uno(cur, """SELECT (datos ->> 'rotacion')::int AS r FROM invoke.evento
                       WHERE caso_id = %s AND tipo = 'encuesta_iniciada' AND datos ? 'rotacion'
                       ORDER BY id LIMIT 1""", (caso_id,))
    return f["r"] if f else None


def contexto(cur, caso_id: int, respuestas: dict[str, Any] | None = None) -> Contexto | None:
    """El contexto del caso; None si el estudio no tiene cuestionario publicado. `respuestas` reemplaza a las
    vigentes (las cuotas en vivo suman las en curso). Armar el motor puede tirar ErrorExpresion: lo decide quien llama."""
    c = db.uno(cur, """SELECT c.id, c.estrato, c.area, q.id AS cuestionario_id, q.definicion FROM invoke.caso c
                       JOIN invoke.cuestionario_vigente q ON q.estudio_id = c.estudio_id WHERE c.id = %s""", (caso_id,))
    if not c:
        return None
    guia, guia_textos = muestra.guia_del_caso(muestra.propiedades_del_caso(cur, caso_id), c)
    m = Motor(c["definicion"], guia, caso_id, guia_textos, rotacion=rotacion(cur, caso_id))
    return Contexto(c["cuestionario_id"], c["definicion"], m, vigentes(cur, caso_id) if respuestas is None else respuestas)


def efecto(cur, caso_id: int, codigo: int | None) -> str | None:
    """El efecto en el caso de una disposición de encuesta, en el diccionario del estudio."""
    if codigo is None:
        return None
    f = db.uno(cur, """SELECT d.efecto_caso FROM invoke.caso c JOIN invoke.estudio e ON e.id = c.estudio_id
                       JOIN invoke.disposicion_encuesta d ON d.version_diccionario = e.version_diccionario AND d.codigo = %s
                       WHERE c.id = %s""", (int(codigo), caso_id))
    return f["efecto_caso"] if f else None


def descartar(cur, caso_id: int, *, regla: str, participante_id: int | None = None, llamada_id: str | None = None,
              autor: str | None = None, datos_extra: dict | None = None, ctx: Contexto | None = None) -> list[str]:
    """R101.4: descarta lo que corresponde según la regla y devuelve las variables descartadas. Con `conservar`, o si
    el caso no tiene respuestas, no escribe nada. Es idempotente: un nulo ya descartado no vuelve a salir."""
    if ctx is None:
        actuales = vigentes(cur, caso_id)
        if all(v is None for v in actuales.values()):
            return []
        ctx = contexto(cur, caso_id, actuales)
        if ctx is None:
            return []
    elif all(v is None for v in ctx.vigentes.values()):
        return []
    if ctx.conservar:
        return []
    variables = dominio.descartables(ctx.motor, ctx.vigentes, regla=regla)
    for var in variables:
        cur.execute("""INSERT INTO invoke.respuesta (caso_id, cuestionario_id, participante_id, llamada_id, variable, valor)
                       VALUES (%s, %s, %s, %s, %s, NULL)""", (caso_id, ctx.cuestionario_id, participante_id, llamada_id, var))
        db.evento(cur, "respuesta_descartada", caso_id=caso_id, participante_id=participante_id, llamada_id=llamada_id,
                  autor=autor, datos={"variable": var, "valor_anterior": ctx.vigentes[var], "regla": regla,
                                      **(datos_extra or {})})
    return variables


def descartar_sin_frenar(cur, caso_id: int, *, regla: str, **kw) -> list[str]:
    """`descartar` para los finales que no son Completa: una expresión inválida del cuestionario no frena el cierre
    (interrumpir una llamada tiene que poder hacerse siempre). Queda en el log y el caso lo levanta el informe de
    R101.5."""
    try:
        return descartar(cur, caso_id, regla=regla, **kw)
    except ErrorExpresion as e:
        log.warning("caso %s: no se descartó lo que quedó fuera del recorrido (regla %s): %s", caso_id, regla, e)
        return []


def cuotas_llenas(cur, caso_id: int, extra: dict[str, Any] | None = None) -> list[dict]:
    """R101.3: las cuotas llenas en las que cae el caso con las respuestas del recorrido actual (las vigentes más las
    en curso `extra`, que el puesto manda enteras). Primero se evalúa sin filtrar: si no hay ninguna, no hace falta
    armar el motor, porque filtrar solo saca respuestas y una cuota que no se cumple con todas tampoco se cumple con
    menos. Vale también con `conservar`: lo conservado no cuenta para las cuotas (R101.4)."""
    from . import cuotas

    extra = dict(extra or {})
    llenas = cuotas.evaluar(cur, caso_id, extra)
    if not llenas:
        return []
    actuales = vigentes(cur, caso_id)
    try:
        ctx = contexto(cur, caso_id, {**actuales, **extra})
        if ctx is None:
            return llenas
        afuera = dominio.fuera(ctx.motor, ctx.vigentes)
    except ErrorExpresion as e:
        log.warning("caso %s: las cuotas se evalúan con todas las respuestas (expresión inválida): %s", caso_id, e)
        return llenas
    if not afuera:
        return llenas
    return cuotas.evaluar(cur, caso_id, {**extra, **{k: None for k in afuera}})
