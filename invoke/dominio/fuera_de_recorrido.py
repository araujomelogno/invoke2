"""C101 (R101.4): qué respuestas se descartan al terminar una entrevista. Lógica pura, sin SQL.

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
