"""Cálculos puros del tablero de operativos (specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md).

Sin E/S: reciben lo que el servicio leyó del rollup o de los reportes y devuelven
números con su base al lado. Las tasas usan formulas.Tasa, así la regla de los 30
casos («x de y» en lugar de porcentaje) se aplica igual que en la ficha técnica.
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Iterable, Mapping

from .formulas import Tasa

# Decisión abierta del encargo: sobre cuántos días de campo se calcula el ritmo.
DIAS_RITMO = 5


def proyeccion_cierre(dias: Iterable[Mapping], acumuladas: int, objetivo: int | None, hoy: dt.date,
                      dias_ritmo: int = DIAS_RITMO) -> dict:
    """Fecha estimada en que se llega al objetivo de completas.

    `dias` trae, por día del estudio, `dia`, `llamadas` y `completas` (cambio neto).
    Un día de campo es un día con al menos una llamada. El ritmo sale de los últimos
    `dias_ritmo` días de campo ya cerrados (hoy no cuenta: está a medias), y la fecha
    supone que los días de campo siguen con la misma frecuencia que esos.
    """
    campo = sorted((d for d in dias if d["llamadas"] > 0 and d["dia"] < hoy), key=lambda d: d["dia"])
    base = campo[-dias_ritmo:]
    res: dict = {"objetivo": objetivo, "acumuladas": acumuladas, "dias_ritmo": len(base),
                 "dias_ritmo_pedidos": dias_ritmo, "ritmo": None, "faltan": None,
                 "dias_campo_restantes": None, "fecha_estimada": None,
                 "advertencia": f"Supone que se mantiene el ritmo de los últimos {dias_ritmo} días de campo."}
    if not objetivo:
        res["estado"] = "sin_objetivo"
        return res
    res["faltan"] = max(0, objetivo - acumuladas)
    if res["faltan"] == 0:
        res["estado"] = "alcanzado"
        return res
    if not base:
        res["estado"] = "sin_ritmo"
        return res
    ritmo = sum(d["completas"] for d in base) / len(base)
    res["ritmo"] = round(ritmo, 2)
    if ritmo <= 0:
        res["estado"] = "sin_ritmo"
        return res
    restantes = math.ceil(res["faltan"] / ritmo)
    cadencia = 1.0 if len(base) < 2 else (base[-1]["dia"] - base[0]["dia"]).days / (len(base) - 1)
    res["dias_campo_restantes"] = restantes
    res["fecha_estimada"] = max(hoy, base[-1]["dia"] + dt.timedelta(days=math.ceil(restantes * cadencia)))
    res["estado"] = "estimada"
    return res


def agotamiento_pool(conteo: Mapping[str, int], objetivo: int | None) -> dict:
    """¿Alcanza la muestra que queda para llegar al objetivo?

    `conteo` trae, sobre todos los casos del estudio (marco y fuera de marco):
    `en_proceso` (sin resolver), `sin_intentos` (sin resolver y nunca discados),
    `resueltos` y `completas`. Las completas esperadas del pool suponen que los casos
    en proceso rinden lo mismo que los ya resueltos.
    """
    en_proceso, completas, resueltos = conteo["en_proceso"], conteo["completas"], conteo["resueltos"]
    rinde = Tasa("Completas por caso resuelto", completas, resueltos)
    esperadas = None if rinde.valor is None else math.floor(en_proceso * rinde.valor)
    faltan = None if not objetivo else max(0, objetivo - completas)
    alcanza = None if faltan is None or esperadas is None else esperadas >= faltan
    return {
        "en_proceso": en_proceso,
        "sin_intentos": conteo["sin_intentos"],
        "resueltos": resueltos,
        "completas": completas,
        "rendimiento": rinde.como_dict(),
        "completas_esperadas": esperadas,
        "faltan": faltan,
        "alcanza": alcanza,
    }


def cumplimiento_agendas(conteo: Mapping[str, int]) -> dict:
    """C23, R23.7: de las agendas cuya ventana ya terminó, qué parte se marcó hard y qué parte de las
    hard se llamó dentro de su ventana. Si la parte de hard sube y el cumplimiento baja, la etiqueta
    se está usando como atajo (el riesgo del pedido): se habla con la sala, no se cambia el código."""
    return {
        "agendas": conteo["agendas"],
        "hard": conteo["hard"],
        "hard_en_ventana": conteo["hard_en_ventana"],
        "parte_hard": Tasa("Agendas marcadas hard", conteo["hard"], conteo["agendas"]).como_dict(),
        "cumplimiento_hard": Tasa("Hard llamadas dentro de su ventana", conteo["hard_en_ventana"], conteo["hard"]).como_dict(),
    }
