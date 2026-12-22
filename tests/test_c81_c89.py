"""C81 a C89 (specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md).

Un test por criterio de aceptación, con el número del requisito, en una sección por pedido. C87 tiene su
propio archivo (tests/test_c87_zip_gcs.py). Lo que es de pantalla va en tests/js/c81_c89.test.mjs.
"""
import json
import pathlib
import re

import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion

RAIZ = pathlib.Path(__file__).resolve().parent.parent


def _pedir(metodo, ruta, uid, cuerpo=None, query=None):
    r = api.despachar(Peticion(metodo, ruta, query or {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo)


# ─────────────── Transferir: la estación deja de aceptarlo (sección «Descartado», P-07) ───────────────

def _en_llamada(esc):
    """Una encuestadora con un caso y una llamada en curso."""
    e = esc.estudio()
    a = esc.usuario("Ana")
    esc.sesion(a, e)
    c = esc.caso(e)
    estacion.siguiente_caso(esc.cur, a)
    ll = estacion.llamar(esc.cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})["llamada_id"]
    return a, ll


def _comandos(cur, llamada_id, tipo):
    return db.todos(cur, "SELECT * FROM invoke.comando_telefonia WHERE llamada_id = %s AND tipo = %s",
                    (llamada_id, tipo))


def test_transferir_la_estacion_lo_rechaza_con_llamada_en_curso(cur, esc):
    a, ll = _en_llamada(esc)
    with pytest.raises(ErrorHttp) as e:
        estacion.comando(cur, a, "transferir", {})
    assert e.value.estado == 400 and e.value.mensaje == "comando inválido"
    assert _comandos(cur, ll, "transferir") == []


def test_transferir_es_400_tambien_sin_llamada(cur, esc):
    """El tipo se mira antes que la llamada: transferir nunca es «no hay llamada en curso» (409)."""
    e = esc.estudio()
    a = esc.usuario("Ana")
    esc.sesion(a, e)
    with pytest.raises(ErrorHttp) as err:
        estacion.comando(cur, a, "transferir", {})
    assert err.value.estado == 400


def test_transferir_por_la_api_da_400(conn, esc, monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    a, ll = _en_llamada(esc)
    st, r = _pedir("POST", "/api/estacion/llamada/transferir", a.uid, {})
    assert st == 400 and r["error"] == "comando inválido"
    assert _comandos(esc.cur, ll, "transferir") == []
    # La misma ruta sigue colgando.
    assert _pedir("POST", "/api/estacion/llamada/colgar", a.uid, {})[0] == 200
    assert len(_comandos(esc.cur, ll, "colgar")) == 1


def test_transferir_los_comandos_del_puesto_siguen(cur, esc):
    a, ll = _en_llamada(esc)
    for tipo, datos in (("colgar", {}), ("mudo", {"activar": True}), ("dtmf", {"digitos": "1"})):
        estacion.comando(cur, a, tipo, datos)
        (fila,) = _comandos(cur, ll, tipo)
        assert fila["estado"] == "pendiente" and fila["datos"] == datos, tipo
    assert estacion.COMANDOS_DE_LLAMADA == ("colgar", "mudo", "dtmf")


def test_transferir_la_estacion_solo_encola_lo_que_ari_ejecuta():
    """Cada comando del puesto tiene su rama en services/ari ejecutar_comando, y transferir no tiene ninguna:
    las dos listas no se pueden volver a separar sin que esto falle."""
    fuente = (RAIZ / "services" / "ari" / "main.py").read_text(encoding="utf-8")
    cuerpo = fuente.split("def ejecutar_comando", 1)[1].split("\ndef ", 1)[0]
    ejecutados = set(re.findall(r'if tipo == "(\w+)"', cuerpo))
    assert set(estacion.COMANDOS_DE_LLAMADA) <= ejecutados
    assert "transferir" not in ejecutados
    assert 'raise ValueError(f"comando no soportado: {tipo}")' in cuerpo


def test_transferir_ari_lo_sigue_rechazando(monkeypatch):
    """Lo que hacía ari con un transferir encolado: «comando no soportado». Por eso el puesto no lo encola."""
    from services.ari.main import ejecutar_comando

    monkeypatch.setenv("INVOKE_TRUNK", "PJSIP/{numero}@trunk")
    with pytest.raises(ValueError, match="comando no soportado: transferir"):
        ejecutar_comando(object(), {"tipo": "transferir", "datos": {}, "llamada_id": 1, "participante_id": 1})


def test_transferir_el_puesto_no_tiene_boton():
    """La web nunca pide transferir: solo colgar, mudo y dtmf sobre /api/estacion/llamada/."""
    js = (RAIZ / "web" / "js" / "estacion.js").read_text(encoding="utf-8")
    pedidos = set(re.findall(r"/api/estacion/llamada/(\w+)", js))
    assert pedidos and pedidos <= set(estacion.COMANDOS_DE_LLAMADA)
    assert "transferir" not in js


# ─────────────── C81: la plantilla institucional en la exportación (R39.5 → R81.1 a R81.3) ───────────────

def _golden():
    from tests import generar_golden_documento as g

    return g


def test_r81_3_sin_plantilla_sale_el_documento_de_hoy():
    """Criterio 2, puro: sin plantilla, el HTML es byte a byte el de antes de C81 y el .docx tiene los mismos
    miembros con el mismo contenido (tests/golden, fijados con el documento.py de antes de tocarlo)."""
    g = _golden()
    hashes = json.loads((g.GOLDEN / "documento_sin_plantilla_docx.json").read_text(encoding="utf-8"))
    for estado, (html, zipm) in g.salidas().items():
        assert html == (g.GOLDEN / f"documento_sin_plantilla_{estado}.html").read_bytes(), estado
        for m in g.XML_PROPIOS:
            assert zipm[m] == (g.GOLDEN / f"documento_sin_plantilla_{estado}_{m.split('/')[-1]}").read_bytes(), (estado, m)
        assert {m: g.sha(b) for m, b in zipm.items()} == hashes[estado], estado
        assert not any(m.startswith("word/media/") for m in zipm)
