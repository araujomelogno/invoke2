"""C63: códec alaw de punta a punta (specs/INVOKE 2 — C63 códec alaw de punta a punta.md).

El pedido se verifica en el cable. Lo que se puede sin Asterisk se prueba acá: la configuración del
tronco, lo que `ari` le pide a ARI al originar y la columna de los puestos. El cable lo mide
`scripts/laboratorio_codecs.py` contra un Asterisk real; los dos últimos tests lo corren si el paquete
`asterisk` está instalado (en CI no está: se saltean).
"""
from __future__ import annotations

import pathlib
import re
import shutil

import pytest

from services.ari.main import ejecutar_comando

RAIZ = pathlib.Path(__file__).resolve().parent.parent
PJSIP = RAIZ / "infra" / "asterisk" / "pjsip.conf"
VALOR_PUESTO = "prefer: configured, operation: intersect, keep: all, transcode: allow"
VALOR_TRONCO = "prefer: configured, operation: union, keep: all, transcode: allow"


def _opciones_del_tronco() -> dict[str, str]:
    texto = PJSIP.read_text()
    bloque = re.search(r"^\[trunk\]\ntype=endpoint\n(.*?)(?=^\[)", texto, re.M | re.S).group(1)
    return dict(l.split("=", 1) for l in bloque.splitlines() if l and not l.startswith(";") and "=" in l)


# ───────────────────────────── R63.1 y R63.4: el tronco ─────────────────────────────

def test_r63_1_el_tronco_impone_el_orden_de_su_allow():
    op = _opciones_del_tronco()
    assert op["codec_prefs_outgoing_offer"] == VALOR_TRONCO
    # Fuera de alcance: el conjunto no cambia, ni las ofertas entrantes del tronco (P2).
    assert (op["disallow"], op["allow"]) == ("all", "alaw,ulaw")
    assert "codec_prefs_incoming_offer" not in op and "codec_prefs_outgoing_answer" not in op


def test_r63_4_nunca_keep_first():
    # Solo lo que se aplica: los comentarios lo nombran para prohibirlo.
    for f, comentario in [*((f, ";") for f in (RAIZ / "infra" / "asterisk").glob("*.conf")),
                          *((f, "--") for f in (RAIZ / "db" / "migrations").glob("*.sql"))]:
        activas = [l for l in f.read_text().splitlines() if not l.lstrip().startswith(comentario)]
        assert not any(re.search(r"keep:\s*first", l) for l in activas), f.name


# ───────────────────── DI-171: ari fija el orden de la oferta al originar ─────────────────────

class _Respuesta:
    def raise_for_status(self):
        return None


class _Http:
    def __init__(self):
        self.pedidos = []

    def post(self, ruta, params=None, json=None):
        self.pedidos.append((ruta, params, json))
        return _Respuesta()


class _Ari:
    def __init__(self):
        self.http = _Http()


def _originar(**datos):
    ari = _Ari()
    cmd = {"tipo": "originar", "llamada_id": 123,
           "datos": {"numero_normalizado": "99123456", "cadena": "PJSIP/+59899123456@trunk", **datos}}
    assert ejecutar_comando(ari, cmd) == "originada"
    return ari.http.pedidos[-1][1]


def test_ari_origina_con_alaw_primero_tambien_en_power():
    for datos in ({}, {"amd": True}):
        assert _originar(**datos)["formats"] == "alaw,ulaw"


def test_la_prueba_de_discado_pide_lo_mismo_que_una_llamada():
    ari = _Ari()
    cmd = {"tipo": "probar", "llamada_id": None, "datos": {"cadena": "PJSIP/1930@trunk", "prueba": "abc"}}
    ejecutar_comando(ari, cmd)
    assert ari.http.pedidos[-1][1]["formats"] == "alaw,ulaw"


def test_los_formatos_estan_dentro_del_allow_del_tronco():
    # Asterisk ofrece los que están en los dos, en el orden de `formats`: uno que no esté en el allow no
    # se ofrece, y si ninguno está, la llamada no sale.
    from invoke.config import config

    allow = _opciones_del_tronco()["allow"].split(",")
    formatos = config().trunk_formatos.split(",")
    assert formatos[0] == "alaw" and set(formatos) <= set(allow)


def test_los_formatos_se_ajustan_sin_reconstruir(monkeypatch):
    # Contra el SBC de Isbel puede hacer falta otro orden: es una variable de ari, no un secreto (R63.5).
    monkeypatch.setenv("INVOKE_TRUNK_FORMATOS", " ulaw, alaw ")
    assert _originar()["formats"] == "ulaw,alaw"
    monkeypatch.setenv("INVOKE_TRUNK_FORMATOS", "")
    assert _originar()["formats"] == "alaw,ulaw"


# ───────────────────────────── R63.2 y R63.3: los puestos ─────────────────────────────

@pytest.mark.usefixtures("dsn_base")
def test_r63_2_cada_puesto_contesta_en_el_orden_de_su_allow(cur, esc):
    from invoke import db
    from invoke.servicios import credenciales

    a, b = esc.usuario("SinOpus"), esc.usuario("ConOpus")
    cur.execute("UPDATE invoke.participante SET opus_habilitado = true WHERE id = %s", (b.participante_id,))
    for u in (a, b):
        credenciales.rotar_sip(cur, u.participante_id, u.nombre)
        credenciales.rotar_sip(cur, u.participante_id, u.nombre)   # la rotación (ON CONFLICT) no lo pisa
    filas = {r["id"]: r for r in db.todos(cur, "SELECT id, allow, codec_prefs_incoming_offer FROM asterisk.ps_endpoints WHERE id = ANY(%s)",
                                          ([f"p{a.participante_id}", f"p{b.participante_id}"],))}
    # R63.3: el orden lo da el allow de cada puesto; Opus primero solo donde está habilitado.
    assert filas[f"p{a.participante_id}"]["allow"] == "alaw,ulaw"
    assert filas[f"p{b.participante_id}"]["allow"] == "opus,alaw,ulaw"
    assert {f["codec_prefs_incoming_offer"] for f in filas.values()} == {VALOR_PUESTO}
    assert db.uno(cur, "SELECT count(*) AS n FROM asterisk.ps_endpoints WHERE codec_prefs_incoming_offer IS NULL")["n"] == 0


# ───────────────────────────── en el cable (laboratorio) ─────────────────────────────

requiere_asterisk = pytest.mark.skipif(not shutil.which("asterisk"), reason="sin el paquete asterisk")


@requiere_asterisk
def test_en_el_cable_con_los_puestos_en_pjsip_conf(capsys):
    import laboratorio_codecs

    assert laboratorio_codecs.main([]) == 0, capsys.readouterr().out


@requiere_asterisk
def test_en_el_cable_con_los_puestos_por_realtime(dsn_base, capsys):
    import laboratorio_codecs

    assert laboratorio_codecs.main(["--dsn", dsn_base]) == 0, capsys.readouterr().out
