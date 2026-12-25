"""C101 (R101.4 y R101.5): qué respuestas se descartan al terminar una entrevista y el diagnóstico de los casos ya
tomados. Lógica pura, sin SQL.

Dos reglas, según la disposición con que termina:

- **cierre** (Completa y los finales que cierran el cuestionario: terminación por el flujo, Fuera de Cuota,
  rechazo, filtro…): se descarta todo lo que quedó fuera del camino de las respuestas actuales.
- **tramo** (la entrevista no terminó: Interrumpida, Agendada, las que reabren el caso y un caso sin disposición):
  se descarta solo lo salteado antes del punto de corte. Lo posterior se conserva para cuando se retome.

Las dos se calculan sobre el mismo camino que las cuotas (`Motor.recorrer(r, validar=False)`): así nunca se descarta
la respuesta con que se llenó la cuota de un Fuera de Cuota. El punto de corte es la primera pantalla del recorrido que
valida (`Motor.recorrer(r)`) que da error o que no tiene ninguna respuesta (punto_de_corte); si ese recorrido llega a un
fin con todo contestado, no hay corte y vale lo mismo que en cierre.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .cuestionario import ENUNCIADO, Motor, _vacio, partir

CIERRE, TRAMO = "cierre", "tramo"
# Agendada e Interrumpida (estacion.AGENDADA, estacion.INTERRUMPIDA). La 7 tiene efecto `cerrar` en el diccionario,
# pero la entrevista no llegó al final: por eso no se usa `final` ni el efecto solo.
CODIGOS_TRAMO = (5, 7)
EFECTOS_TRAMO = ("reabrir", "agendar")


def regla_de(codigo: int | None, efecto_caso: str | None = None) -> str:
    """La regla de descarte de una disposición de encuesta: tramo para la 5, la 7, las de efecto reabrir o agendar
    (Recall, Retomar, Corregir) y un caso sin disposición; cierre para las demás."""
    if codigo is None or int(codigo) in CODIGOS_TRAMO or efecto_caso in EFECTOS_TRAMO:
        return TRAMO
    return CIERRE


def camino(m: Motor, r: Mapping[str, Any]) -> list[str]:
    """Las pantallas del recorrido actual sin corte por validación: el camino de las cuotas y del descarte."""
    return m.recorrer(r, validar=False)["visitadas"]


def fuera(m: Motor, r: Mapping[str, Any]) -> list[str]:
    """Las variables contestadas que quedaron fuera del recorrido actual (sin las ocultas de C98 ni lo que no es
    del cuestionario: lo decide `Motor.fuera_de_recorrido`)."""
    return m.fuera_de_recorrido(r, camino(m, r))


def descartables(m: Motor, r: Mapping[str, Any], *, regla: str) -> list[str]:
    """Las variables que se descartan al terminar con la regla dada (R101.4), en orden alfabético."""
    return descarte(m, r, regla=regla)[0]


def _mismo_valor(a: Any, b: Any) -> bool:
    """Si una fórmula guardada vale lo mismo que la recalculada (1 y 1.0 sí; 1 y «1», 1 y True no)."""
    if a is None or b is None:
        return a is b
    if isinstance(a, bool) != isinstance(b, bool) or isinstance(a, str) != isinstance(b, str):
        return False
    return a == b


def formulas_desactualizadas(m: Motor, r: Mapping[str, Any], rec: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Las fórmulas del camino actual cuyo valor guardado no es el que da el recorrido: {variable: valor recalculado}.
    Pasa cuando la fórmula se calculó con una respuesta que después quedó fuera del recorrido (se cambió una respuesta
    anterior y no se volvió a pasar por la pantalla de la fórmula). Solo las que tienen un valor guardado: una que no
    se llegó a calcular no se inventa."""
    rec = rec if rec is not None else m.recorrer(r, validar=False)
    nuevas = rec["respuestas"]
    out: dict[str, Any] = {}
    for pid in rec["visitadas"]:
        formulas = [q["id"] for q in m.pantalla(pid)["preguntas"] if q["tipo"] == "formula"]
        if not formulas:
            continue
        cod = partir(pid)[1]
        for qid in formulas:
            var = qid if cod is None else f"{qid}[{cod}]"
            if r.get(var) is not None and not _mismo_valor(r[var], nuevas.get(var)):
                out[var] = nuevas.get(var)
    return out


def fuera_y_formulas(m: Motor, r: Mapping[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """Lo que no cuenta para las cuotas (R101.3), con un solo recorrido: las variables fuera del camino y las fórmulas
    del camino con su valor recalculado (formulas_desactualizadas)."""
    rec = m.recorrer(r, validar=False)
    return m.fuera_de_recorrido(r, rec["visitadas"]), formulas_desactualizadas(m, r, rec)


def descarte(m: Motor, r: Mapping[str, Any], *, regla: str) -> tuple[list[str], dict[str, Any]]:
    """(variables, fórmulas): lo que se descarta al terminar con la regla dada (R101.4), en orden alfabético, y las
    fórmulas del camino que se calcularon con una respuesta que quedó afuera, con su valor recalculado. Con la regla
    de tramo, las dos cosas solo antes del punto de corte."""
    if regla not in (CIERRE, TRAMO):
        raise ValueError(f"regla desconocida: {regla}")
    sin_corte = m.recorrer(r, validar=False)
    afuera = m.fuera_de_recorrido(r, sin_corte["visitadas"])
    formulas = formulas_desactualizadas(m, r, sin_corte)
    if regla == CIERRE or not (afuera or formulas):
        return afuera, formulas
    v = m.recorrer(r)
    if not v["visitadas"]:
        return [], {}
    corte_pid = punto_de_corte(m, r, v)
    if corte_pid is None:
        return afuera, formulas
    seq = m.secuencia_de(sin_corte["respuestas"])
    indice = {pid: i for i, pid in enumerate(seq)}

    def posicion(pid: str) -> float:
        # Una vuelta que ya no existe (se desmarcó la marca) va entre lo que la rodeaba.
        return indice[pid] if pid in indice else m._despues(seq, pid) - 0.5

    corte = posicion(corte_pid)

    def antes(x: str) -> bool:
        p = m.pantalla_de(x)
        return p is not None and posicion(p) < corte

    return [x for x in afuera if antes(x)], {k: v for k, v in formulas.items() if antes(k)}


def _sin_contestar(m: Motor, pid: str, propias: Mapping[str, Any], camino_r: Mapping[str, Any]) -> bool:
    """Una pantalla con alguna pregunta para contestar (no una fórmula ni un enunciado) y ninguna respuesta suya
    (`propias`: las respuestas guardadas de la pantalla)."""
    if not all(_vacio(x) for x in propias.values()):
        return False
    return any(q["tipo"] not in ("formula", ENUNCIADO) for q in m.preguntas(pid, camino_r))


def punto_de_corte(m: Motor, r: Mapping[str, Any], v: Mapping[str, Any] | None = None) -> str | None:
    """Dónde se cortó una entrevista que no terminó (regla de tramo): la primera pantalla del recorrido que valida
    (`Motor.recorrer(r)`) que dio error o que no tiene ninguna respuesta. Lo segundo cubre una pantalla de preguntas
    opcionales sin contestar: no da error y el recorrido seguiría hasta el fin como si la entrevista hubiera
    terminado. None si todo el recorrido está contestado y llega a un fin: no hay corte."""
    v = v if v is not None else m.recorrer(r)
    por = m._repartir(r)[1]
    for pid in v["visitadas"]:
        if pid in v["errores"] or _sin_contestar(m, pid, por.get(pid, {}), v["respuestas"]):
            return pid
    return None


# ── R101.5: el diagnóstico de los casos ya tomados ──

def recorrido_historico(m: Motor, r: Mapping[str, Any]) -> dict[str, Any]:
    """El recorrido de antes de C101 (C52): cada pantalla decidía con todas las respuestas guardadas. Solo para el
    diagnóstico de R101.5 (qué completas visitaron una pantalla por una respuesta salteada); no es la semántica de
    ningún motor y no va en motor.js ni en la batería compartida. Sin corte por validación, como el camino de las
    cuotas y del descarte: se comparan dos caminos sobre los mismos datos."""
    r = dict(r)
    visitadas: list[str] = []
    paso = m._desde(m.secuencia_de(r), 0, r)
    while paso.pantalla is not None and paso.pantalla not in visitadas:
        pid = paso.pantalla
        visitadas.append(pid)
        r = m.calcular_formulas(pid, r)
        paso = m.siguiente(pid, r)
    return {"visitadas": visitadas, "fin": paso.fin}


def completas_inconsistentes(m: Motor, viejas: Mapping[str, Any], vigentes: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """R101.5: las pantallas que una completa visitó solo porque una respuesta salteada las habilitó, cada una con
    las respuestas que la habilitaron.

    `viejas` son las respuestas con que se tomó: las vigentes más el valor anterior de lo que C52 descartó al
    aceptarla. Se comparan el recorrido de entonces (`recorrido_historico`) y el actual (`Motor.recorrer` sin corte)
    sobre esos mismos datos: lo que el de entonces visita y el actual no es «de más». La respuesta que habilitó cada
    pantalla se busca por ablación entre las que quedan fuera del recorrido actual (sin las de las propias pantallas
    de más): sin ella, el recorrido de entonces ya no visita la pantalla. Si ninguna sola alcanza (la habilitaron
    entre varias), se nombran todas.

    Con `vigentes` (las respuestas como quedaron), una pantalla de más cuenta solo si tiene alguna respuesta vigente:
    es la prueba de que el encuestador la vio. Una completa tomada después de C101 que dejó una respuesta habilitadora
    fuera del recorrido no visitó esa pantalla (R101.4 la descartó al cerrar) y no se señala."""
    viejo = recorrido_historico(m, viejas)["visitadas"]
    actual = set(m.recorrer(viejas, validar=False)["visitadas"])
    de_mas = [p for p in viejo if p not in actual]
    if vigentes is not None:
        def contestada(pid: str) -> bool:
            propias = m.variables_de(pid, viejas)
            return any(v is not None and any(k == x or k.startswith(x + ".") for x in propias) for k, v in vigentes.items())
        de_mas = [p for p in de_mas if contestada(p)]
    if not de_mas:
        return []
    sobrantes = set(de_mas)
    candidatas = [x for x in m.fuera_de_recorrido(viejas, list(actual)) if m.pantalla_de(x) not in sobrantes]
    sin = {x: set(recorrido_historico(m, {k: v for k, v in viejas.items() if k != x})["visitadas"]) for x in candidatas}
    out = []
    for p in de_mas:
        habilitada = [x for x in candidatas if p not in sin[x]] or candidatas
        out.append({"pantalla": p, "habilitada_por": [{"variable": x, "valor": viejas[x]} for x in habilitada]})
    return out
