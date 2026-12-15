"""C9 (Correcciones del despliegue, segunda tanda): de la muestra al string de discado.

El número se carga como lo escribe un cliente —espacios, signos, prefijos— y tiene que
llegar al trunk normalizado por la base, con el prefijo que pone la plantilla (INVOKE_TRUNK hasta
C17; desde la 0021, la plantilla del tipo de número, que para fijos y celulares es la misma).
El recorrido es el real: muestra.cargar_guia → estacion.llamar (o el pacer) →
invoke.comando_telefonia → services/ari ejecutar_comando, con un ARI doble que solo
anota lo que se le pide.
"""
import pytest

from invoke import db
from invoke.enrutador import ErrorHttp
from invoke.servicios import estacion, muestra
from services.ari.main import ejecutar_comando

pytestmark = pytest.mark.usefixtures("dsn_base")

PLANTILLA = "PJSIP/+598{numero}@trunk"

# Tres formas del mismo móvil (los criterios de C9) y un fijo con puntos y paréntesis.
CSV = (
    "telefono;identificador\n"
    "099 123 456;A\n"
    "+598 99 123 456;B\n"
    "0059899123456;C\n"
    "(02) 413.25.43;D\n"
)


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
    """Solo lo que usa ejecutar_comando para originar."""

    def __init__(self):
        self.http = _Http()


def _discar(cur, llamada_id) -> str:
    cmd = db.uno(cur, "SELECT * FROM invoke.comando_telefonia WHERE llamada_id = %s AND tipo = 'originar'", (llamada_id,))
    ari = _Ari()
    assert ejecutar_comando(ari, cmd) == "originada"
    ruta, params, _ = ari.http.pedidos[-1]
    assert ruta == "/channels"
    return params["endpoint"]


@pytest.fixture(autouse=True)
def _plantilla(monkeypatch):
    monkeypatch.setenv("INVOKE_TRUNK", PLANTILLA)


def test_manual_de_la_muestra_al_trunk(cur, esc):
    e = esc.estudio()
    r = muestra.cargar_guia(cur, e["id"], "clientes", CSV, "admin", semilla=1)
    assert r["casos"] == 4 and r["total_rechazadas"] == 0 and r["total_telefonos_invalidos"] == 0
    a = esc.usuario()
    esc.sesion(a, e)
    destinos = {}
    for c in db.todos(cur, """SELECT c.id, c.identificador, t.id AS telefono_id, t.numero FROM invoke.caso c
                              JOIN invoke.telefono t ON t.caso_id = c.id WHERE c.guia_id = %s""", (r["guia_id"],)):
        db.evento(cur, "caso_asignado", estudio_id=e["id"], caso_id=c["id"], participante_id=a.participante_id,
                  datos={"paso": "prueba"})
        ll = estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})
        assert ll["numero"] == c["numero"], "en pantalla se sigue mostrando el número como vino"
        ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'",
                    (ll["llamada_id"],))["datos"]
        assert ev["numero"] == c["numero"]
        destinos[c["identificador"]] = ev["numero_normalizado"], _discar(cur, ll["llamada_id"])
        db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll["llamada_id"],
                  participante_id=a.participante_id, datos={"causa": 16})
        estacion.finalizar(cur, a, {"caso_id": c["id"], "llamada_id": ll["llamada_id"], "disposicion_telefono": 6})
    assert destinos["A"] == destinos["B"] == destinos["C"] == ("99123456", "PJSIP/+59899123456@trunk")
    assert destinos["D"] == ("24132543", "PJSIP/+59824132543@trunk")
    for _, destino in destinos.values():
        assert " " not in destino and "(" not in destino and "." not in destino


def test_pacer_disca_el_normalizado(cur, esc):
    from services.pacer import main as pacer

    e = esc.estudio(modo_discado="power", n_inicial=1, ajuste_automatico=False)
    a = esc.usuario()
    esc.sesion(a, e)
    muestra.cargar_guia(cur, e["id"], "clientes", "telefono\n+598 99 123 456\n", "admin", semilla=1)
    est = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (e["id"],))
    assert pacer.ciclo_estudio(est).a_originar >= 1
    cmd = db.uno(cur, "SELECT * FROM invoke.comando_telefonia WHERE autor = 'pacer' AND tipo = 'originar' ORDER BY id DESC LIMIT 1")
    ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'",
                (cmd["llamada_id"],))["datos"]
    assert ev["numero"] == "+598 99 123 456" and ev["numero_normalizado"] == "99123456"
    assert _discar(cur, cmd["llamada_id"]) == "PJSIP/+59899123456@trunk"


def test_ari_no_disca_texto_crudo():
    cmd = {"tipo": "originar", "llamada_id": "00000000-0000-0000-0000-0000000000c9", "datos": {"numero": "099 123 456"}}
    with pytest.raises(ValueError, match="numero_normalizado"):
        ejecutar_comando(_Ari(), cmd)


def test_muestra_informa_los_no_discables(cur, esc):
    e = esc.estudio()
    csv = ("telefono;telefono2;identificador\n"
           "099 123 456;12345;A\n"        # el segundo no sirve, el caso entra con el primero
           "598 99 980 5351;;B\n"         # nueve dígitos después del 598: no entra
           "1930;abc;C\n"                 # ninguno se carga (un corto se disca a mano, C17): la línea se rechaza
           "099123456;099 123 456;D\n")   # el mismo número escrito dos veces: uno solo
    r = muestra.cargar_guia(cur, e["id"], "clientes", csv, "admin", semilla=1)
    assert r["casos"] == 2 and r["telefonos"] == 2
    assert {x["linea"] for x in r["rechazadas"]} == {3, 4}
    assert "ningún teléfono discable" in r["rechazadas"][0]["motivo"]
    assert "9 dígitos" in r["rechazadas"][0]["motivo"]
    assert r["total_telefonos_invalidos"] == 1
    assert r["telefonos_invalidos"][0] == {"linea": 2, "numero": "12345", "motivo": "queda en 5 dígitos (12345); un número de la guía tiene 7 o 8"}
    ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'muestra_cargada' AND estudio_id = %s", (e["id"],))["datos"]
    assert ev["total_telefonos_invalidos"] == 1 and "telefonos_invalidos" not in ev


def test_la_base_no_acepta_un_telefono_no_discable(cur, esc):
    import psycopg

    e = esc.estudio()
    with pytest.raises(psycopg.errors.CheckViolation):
        esc.caso(e, telefono="598 99 980 5351")


def test_numero_no_discable_desde_el_puesto(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    # C17: 0800 y los cortos ya son tipos que se discan a mano; 5123 4567 no es de ningún tipo.
    assert estacion.clasificar_numero(cur, a, "5123 4567", None)["situacion"] == "no_discable"
    with pytest.raises(ErrorHttp) as err:
        estacion.resolver_numero(cur, a, {"opcion": "administrativa", "numero": "12 345"})
    assert err.value.estado == 400 and "no es un número que se pueda discar" in err.value.mensaje
    assert "Corto (3 o 4 dígitos) (ej. 1930)" in err.value.mensaje


def test_el_pacer_guarda_la_subida_del_predictivo(cur, esc, monkeypatch):
    """DI-135: con `n_vigente` en 1,10 (numeric), la subida a 1,15 se escribe y deja su hecho."""
    from invoke.dominio import pacer as pc
    from services.pacer import main as pacer

    e = esc.estudio(modo_discado="predictivo", ajuste_automatico=True)
    cur.execute("UPDATE invoke.estudio SET n_vigente = 1.10, n_maximo = 3 WHERE id = %s", (e["id"],))
    monkeypatch.setattr(pacer, "_ultimo_ajuste", {})
    monkeypatch.setattr(pacer.pc, "decidir", lambda p, o, n: pc.Decision("predictivo", round(n + pc.SUBIDA, 2), 0, "sube R"))
    est = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (e["id"],))
    assert pacer.ciclo_estudio(est).n == 1.15
    est = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (e["id"],))
    assert float(est["n_vigente"]) == 1.15
    ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'pacer_ajuste' ORDER BY id DESC LIMIT 1",
                (e["id"],))["datos"]
    assert ev["n_anterior"] == 1.1 and ev["n_nuevo"] == 1.15
