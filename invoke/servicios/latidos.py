"""C57, R57.1: el latido de cada servicio (ari, pacer, sala, descargas).

Una fila por instancia en `invoke.latido_servicio`, que se pisa. La instancia es el nombre del
contenedor y la revisión, `K_REVISION` de Cloud Run (o la ejecución, en un trabajo): identifica la
versión desplegada sin configurar nada. Un latido que falla no tira el servicio: se registra y sigue.
"""
from __future__ import annotations

import logging
import os
import socket

from .. import db

log = logging.getLogger("invoke.latidos")


def instancia() -> str:
    return os.environ.get("CLOUD_RUN_EXECUTION_TASK") or socket.gethostname() or "local"


def revision() -> str | None:
    return os.environ.get("K_REVISION") or os.environ.get("CLOUD_RUN_EXECUTION")


def latir(servicio: str, datos: dict | None = None) -> bool:
    try:
        with db.transaccion() as cur:
            cur.execute("SELECT invoke.latir_servicio(%s, %s, %s, %s)", (servicio, instancia(), revision(), db.Jsonb(datos or {})))
        return True
    except Exception:  # noqa: BLE001
        log.exception("no se pudo registrar el latido de %s", servicio)
        return False
