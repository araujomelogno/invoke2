"""C57, R57.5: el resumen de la calidad del tronco que guarda ari (lógica pura, sin Asterisk)."""
from services.ari import tronco

CON_RTCP = "ssrc=1;themssrc=2;lp=2;rxjitter=0.010;rxcount=98;txjitter=0.020;txcount=100;rlp=0;rtt=0.050"
SIN_RTCP = "ssrc=1;themssrc=2;lp=0;rxjitter=0.004;rxcount=200;txjitter=0;txcount=200;rlp=0;rtt=0"


def test_leer_rtcp_toma_solo_numeros_no_negativos():
    m = tronco.leer_rtcp("lp=3;rxjitter=0.01;raro=x;neg=-1;;sin")
    assert m == {"lp": 3.0, "rxjitter": 0.01}
    assert tronco.leer_rtcp(None) == {}


def test_resumen_en_ms_y_perdida_de_los_acumulados():
    a = tronco.Acumulador()
    a.agregar(CON_RTCP.replace("lp=2", "lp=0").replace("rxcount=98", "rxcount=50"))
    a.agregar(CON_RTCP)
    r = a.resumen()
    assert r["muestras"] == 2
    assert r["rx_jitter_ms"] == 10.0
    assert r["rx_perdida_pct"] == 2.0          # la última muestra: 2 perdidos de 100
    assert r["rtt_ms"] == 50.0
    assert r["tx_jitter_ms"] == 20.0 and r["tx_perdida_pct"] == 0.0


def test_sin_rtcp_del_proveedor_transmision_y_rtt_sin_dato():
    """R57.5: si Asterisk no devuelve un campo (o el proveedor no manda RTCP), queda nulo, no 0."""
    a = tronco.Acumulador()
    a.agregar(SIN_RTCP)
    r = a.resumen()
    assert r["rx_perdida_pct"] == 0.0 and r["rx_jitter_ms"] == 4.0
    assert r["rtt_ms"] is None and r["tx_jitter_ms"] is None and r["tx_perdida_pct"] is None
    b = tronco.Acumulador()
    b.agregar("rxjitter=0.002")
    assert b.resumen()["rx_perdida_pct"] is None


def test_llamada_cortada_por_el_encuestado_guarda_lo_que_habia():
    """R57.5: el canal desaparece entre dos lecturas: el resumen sale igual con las muestras tomadas."""
    canales = {"L1": CON_RTCP, "L2": SIN_RTCP}
    m = tronco.Medidor()
    assert m.tomar({"L1", "L2"}, canales.get) == {}
    assert m.tomar({"L1", "L2"}, canales.get) == {}
    del canales["L1"]                           # cortó el encuestado: la variable ya no se puede leer
    out = m.tomar({"L1", "L2"}, canales.get)
    assert set(out) == {"L1"} and out["L1"]["muestras"] == 2
    assert m.tomar({"L1", "L2"}, canales.get) == {}   # no se guarda dos veces
    out = m.tomar(set(), canales.get)           # L2 terminó normalmente
    assert set(out) == {"L2"} and out["L2"]["muestras"] == 4


def test_r57_3_monitoreo_coherente_con_el_codigo():
    """Las definiciones de infra/monitoreo son JSON válido, usan solo las marcas que la guía reemplaza y
    la métrica de logs busca el texto que ari escribe de verdad."""
    import json
    import pathlib
    import re
    raiz = pathlib.Path(__file__).resolve().parent.parent
    mon = raiz / "infra" / "monitoreo"
    for f in mon.glob("*.json"):
        json.loads(f.read_text())
    marcas = set()
    for f in list(mon.glob("*.json")) + list(mon.glob("*.yaml")):
        marcas |= set(re.findall(r"__[A-Z_]+__", f.read_text()))
    assert marcas == {"__PROYECTO__", "__CHECK_ID__", "__URL_OBS__"}
    assert "WebSocket ARI caído" in (mon / "metrica-ari-caido.yaml").read_text()
    assert "WebSocket ARI caído" in (raiz / "services" / "ari" / "main.py").read_text()
    assert "user/ari_websocket_caido" in (mon / "alerta-ari-desconectado.json").read_text()
