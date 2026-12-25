"""C101 (R101.4 y R101.5): qué respuestas se descartan al terminar una entrevista y el diagnóstico de los casos ya
tomados. Lógica pura, sin SQL.

Dos reglas, según la disposición con que termina:

- **cierre** (Completa y los finales que cierran el cuestionario: terminación por el flujo, Fuera de Cuota,
  rechazo, filtro…): se descarta todo lo que quedó fuera del camino de las respuestas actuales.
- **tramo** (la entrevista no terminó: Interrumpida, Agendada, las que reabren el caso y un caso sin disposición):
  se descarta solo lo salteado antes del punto de corte. Lo posterior se conserva para cuando se retome.

Las dos se calculan sobre el mismo camino que las cuotas (`Motor.recorrer(r, validar=False)`): así nunca se descarta
la respuesta con que se llenó la cuota de un Fuera de Cuota. El punto de corte es la pantalla donde se detiene el
recorrido que valida (`Motor.recorrer(r)`); si ese recorrido llega a un fin, no hay corte y vale lo mismo que en cierre.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .cuestionario import Motor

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
    if regla not in (CIERRE, TRAMO):
        raise ValueError(f"regla desconocida: {regla}")
    sin_corte = m.recorrer(r, validar=False)
    afuera = m.fuera_de_recorrido(r, sin_corte["visitadas"])
    if regla == CIERRE or not afuera:
        return afuera
    v = m.recorrer(r)
    if v["fin"] is not None and not v["errores"]:
        return afuera
    if not v["visitadas"]:
        return []
    seq = m.secuencia_de(sin_corte["respuestas"])
    indice = {pid: i for i, pid in enumerate(seq)}

    def posicion(pid: str) -> float:
        # Una vuelta que ya no existe (se desmarcó la marca) va entre lo que la rodeaba.
        return indice[pid] if pid in indice else m._despues(seq, pid) - 0.5

    corte = posicion(v["visitadas"][-1])
    return [x for x in afuera if (p := m.pantalla_de(x)) is not None and posicion(p) < corte]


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
