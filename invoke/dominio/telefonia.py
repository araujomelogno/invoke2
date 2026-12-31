"""Traducción de hechos de telefonía a disposiciones de teléfono, y la tabla de causas Q.850.

El escucha de ARI llama a disposicion_por_fin() cuando termina un intento que
nadie clasificó: no atendido, ocupado, fuera de servicio, falla de la red,
contestador detectado o abandonada. Si la llamada se conectó a un encuestador,
la disposición la pone el encuestador al clasificar (4 Contesta, 9 Contestador
verificado, 5 No volver a llamar, ...), no este módulo.

Los códigos son los de todas las versiones del diccionario, salvo la 33 «Falla de
red telefónica», que existe desde la versión 3 (C108). Si la versión del estudio la
tiene lo decide la base (`invoke.disposicion_falla_de_red`), no este módulo: el
llamador lo pasa en `con_falla_de_red`.

Causas Q.850 que reporta Asterisk en ChannelDestroyed / ChannelHangupRequest.
`TEXTOS_CAUSA` y `CAUSAS_DE_RED` son el gemelo de la tabla `invoke.causa_q850`
(C108, R108.6): un test compara las dos.
"""
from __future__ import annotations

OCUPADO = 3
CONTESTA = 4
NO_VOLVER_A_LLAMAR = 5
NO_CONTESTA = 6
FUERA_DE_SERVICIO = 7
DESCONECTADO = 8
CONTESTADOR_VERIFICADO = 9
ABANDONADA = 30
CONTESTADOR_DETECTADO = 31
FALSO_POSITIVO_AMD = 32
FALLA_DE_RED = 33

# Q.850: las causas que no son de la red del operador.
_CAUSAS = {
    1: FUERA_DE_SERVICIO,     # unallocated number
    2: FUERA_DE_SERVICIO,     # no route to network
    3: FUERA_DE_SERVICIO,     # no route to destination
    17: OCUPADO,              # user busy
    18: NO_CONTESTA,          # no user responding
    19: NO_CONTESTA,          # no answer
    20: DESCONECTADO,         # subscriber absent
    21: NO_CONTESTA,          # call rejected
    22: FUERA_DE_SERVICIO,    # number changed
    27: DESCONECTADO,         # destination out of order
    28: FUERA_DE_SERVICIO,    # invalid number format
}

# C108, R108.2: las fallas de la red o del tránsito (no dicen nada del número). Con la 33 en la versión del estudio
# dan 33 Falla de red telefónica; sin ella, 6 No contesta. Son las de `invoke.causa_q850` con `de_red`.
CAUSAS_DE_RED = frozenset({34, 38, 41, 42})

# C108, R108.6: la tabla única de textos (gemela de `invoke.causa_q850`).
TEXTOS_CAUSA: dict[int, str] = {
    1: "Número no asignado",
    2: "Sin ruta a la red",
    3: "Sin ruta al destino",
    16: "Liberación normal",
    17: "Usuario ocupado",
    18: "El usuario no responde",
    19: "No atiende (timbró)",
    20: "Abonado ausente",
    21: "Llamada rechazada",
    22: "Número cambiado",
    27: "Destino fuera de servicio",
    28: "Formato de número inválido",
    31: "Normal, sin especificar",
    34: "Sin circuito disponible",
    38: "Red fuera de servicio",
    41: "Falla temporaria",
    42: "Congestión del equipo de conmutación",
    44: "Canal pedido no disponible",
    47: "Recurso no disponible",
}
SIN_DESCRIPCION = "causa no descripta"


def _entero(causa) -> int | None:
    try:
        return int(causa)
    except (TypeError, ValueError):
        return None


def texto_causa(causa) -> str | None:
    """El texto de una causa Q.850: None sin causa, «causa no descripta» si no está en la tabla."""
    if causa is None or causa == "":
        return None
    n = _entero(causa)
    return TEXTOS_CAUSA.get(n, SIN_DESCRIPCION) if n is not None else SIN_DESCRIPCION


def describir_causa(causa, texto: str | None = None) -> str | None:
    """«causa 41, Falla temporaria»: con el texto guardado en el hecho si viene; si no, el de la tabla."""
    t = texto or texto_causa(causa)
    if t is None:
        return None
    return f"causa {causa}, {t}"


def disposicion_por_fin(
    *,
    atendida: bool,
    conectada: bool,
    amd: str | None,
    causa: int | None,
    abandonada: bool,
    con_falla_de_red: bool,
) -> int | None:
    """Disposición automática de un intento. None = la pone el encuestador.

    `con_falla_de_red`: si la versión del diccionario del estudio tiene la 33 (lo dice la base). Es obligatorio, sin
    valor por defecto, para que ningún llamador se olvide de decidirlo.
    """
    if conectada:
        return None
    if abandonada:
        return ABANDONADA
    if atendida:
        if (amd or "").upper() == "MACHINE":
            return CONTESTADOR_DETECTADO
        # Atendió y cortó antes de llegar al encuestador (pacer sin agentes ya cubierto arriba)
        return ABANDONADA
    if causa is None:
        return NO_CONTESTA
    n = int(causa)
    if n in CAUSAS_DE_RED:
        return FALLA_DE_RED if con_falla_de_red else NO_CONTESTA
    return _CAUSAS.get(n, NO_CONTESTA)
