"""C57, R57.5: la calidad del tramo PBX ↔ proveedor (el tronco) de cada llamada.

`ari` lee cada 10 s, mientras la llamada está conectada, las estadísticas RTCP del canal del tronco
que Asterisk expone por ARI (`CHANNEL(rtcp,all)`), y al terminar guarda un resumen en
`invoke.calidad_tronco`. Lo hace `ari` porque es el único consumidor de ARI (regla 6).

`CHANNEL(rtcp,all)` devuelve la cadena de calidad de Asterisk:
`ssrc=…;themssrc=…;lp=…;rxjitter=…;rxcount=…;txjitter=…;txcount=…;rlp=…;rtt=…`, con los contadores
acumulados desde el principio de la llamada y el jitter y el RTT en segundos. Qué campos llegan con un
proveedor real, y si manda RTCP (sin él no hay transmisión ni RTT), lo valida R57.5a en laboratorio:
un campo que no llega queda nulo («sin dato»), nunca 0.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field

VARIABLE = "CHANNEL(rtcp,all)"


def leer_rtcp(texto: str | None) -> dict[str, float]:
    """La cadena de calidad de Asterisk, como números. Lo que no es un número (o es negativo) no entra."""
    out: dict[str, float] = {}
    for parte in (texto or "").split(";"):
        clave, _, valor = parte.partition("=")
        try:
            v = float(valor)
        except ValueError:
            continue
        if v >= 0 and v == v:
            out[clave.strip()] = v
    return out


def _pct(perdidos: float | None, total: float | None) -> float | None:
    if perdidos is None or total is None or perdidos + total <= 0:
        return None
    return round(min(100.0, 100.0 * perdidos / (perdidos + total)), 2)


def _ms(segundos: list[float]) -> float | None:
    return round(statistics.mean(segundos) * 1000, 2) if segundos else None


@dataclass
class Acumulador:
    """Las muestras de una llamada. El resumen: jitter y RTT medios (en ms) y la pérdida de toda la
    llamada, de los contadores acumulados de la última muestra que los trae."""

    muestras: list[dict[str, float]] = field(default_factory=list)

    def agregar(self, texto: str | None) -> None:
        m = leer_rtcp(texto)
        if m:
            self.muestras.append(m)

    def resumen(self) -> dict:
        def serie(k: str) -> list[float]:
            return [m[k] for m in self.muestras if k in m]

        def ultimo(*ks: str) -> dict[str, float] | None:
            return next((m for m in reversed(self.muestras) if all(k in m for k in ks)), None)

        rx = ultimo("lp", "rxcount")
        tx = ultimo("rlp", "txcount")
        return {
            "muestras": len(self.muestras),
            "rx_jitter_ms": _ms(serie("rxjitter")),
            "rx_perdida_pct": _pct(rx["lp"], rx["rxcount"]) if rx else None,
            # Con RTT 0 Asterisk no recibió reportes RTCP del otro lado: es «sin dato».
            "rtt_ms": _ms([x for x in serie("rtt") if x > 0]),
            "tx_jitter_ms": _ms(serie("txjitter")) if any(x > 0 for x in serie("rtt")) else None,
            "tx_perdida_pct": _pct(tx["rlp"], tx["txcount"]) if tx and any(x > 0 for x in serie("rtt")) else None,
        }


@dataclass
class Medidor:
    """Lleva un acumulador por llamada conectada. `tomar` se llama cada 10 s con las llamadas
    conectadas y la función que lee la variable; devuelve los resúmenes de las que terminaron."""

    llamadas: dict[str, Acumulador] = field(default_factory=dict)

    def tomar(self, conectadas: set[str], leer) -> dict[str, dict]:
        terminadas = {lid: self.llamadas.pop(lid).resumen() for lid in list(self.llamadas) if lid not in conectadas}
        for lid in conectadas:
            texto = leer(lid)
            if texto is None:
                # El canal ya no está (cortó el encuestado entre dos lecturas): se guarda lo que había.
                if lid in self.llamadas:
                    terminadas[lid] = self.llamadas.pop(lid).resumen()
                continue
            self.llamadas.setdefault(lid, Acumulador()).agregar(texto)
        return terminadas
