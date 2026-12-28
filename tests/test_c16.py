"""C16: la sesión del encuestador
(specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C16).

El navegador manda un latido cada 30 s con cuántos segundos pasaron desde la última interacción;
la sala lo guarda en invoke.latido (no es un hecho). El pacer, un único proceso, cierra las sesiones
sin latido (90 s) o sin uso (20 min) a la hora real, y pasa a pausa al puesto que no atiende una
llamada que le entregó el discador. La supervisión cierra un puesto desde la sala.

El tiempo se simula fechando los eventos hacia atrás (`ocurrido_en`), que la base permite, y moviendo
el latido, que es una tabla operativa.
"""
import datetime as dt
import json
import uuid

import pytest

from invoke import api, db
from invoke.config import config
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion, sesiones, supervision
from services.pacer import main as pacer

pytestmark = pytest.mark.usefixtures("dsn_base")

SIN_LATIDO, INACTIVIDAD = 90, 1200


def _ahora(cur) -> dt.datetime:
    return db.uno(cur, "SELECT clock_timestamp() AS t")["t"]


def _hace(cur, segundos: float) -> dt.datetime:
    return _ahora(cur) - dt.timedelta(seconds=segundos)


def _sesion(cur, u, e, hace_s: float, estado="disponible", escucha=False) -> None:
    """Una sesión abierta hace `hace_s` segundos, con audio y en `estado` desde entonces."""
    t = _hace(cur, hace_s)
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=t,
              datos={"sesion_id": str(uuid.uuid4()), **({"escucha": True} if escucha else {})})
    db.evento(cur, "audio_conectado", participante_id=u.participante_id, ocurrido_en=t, datos={"canal": f"canal-{u.participante_id}"})
    if estado != "pausa":
        db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=t,
                  datos={"estado": estado})


def _iniciar(cur, u, e, **kw) -> dict:
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (e["id"], u.uid))
    return estacion.iniciar_sesion(cur, u, e["id"], **kw)


def _latido(cur, u, visto_hace: float, interaccion_hace: float) -> None:
    cur.execute("""UPDATE invoke.latido SET visto_en = clock_timestamp() - make_interval(secs => %s),
                                            interaccion_en = clock_timestamp() - make_interval(secs => %s)
                   WHERE participante_id = %s""", (visto_hace, interaccion_hace, u.participante_id))


def _latido_de(cur, u) -> dict:
    return db.uno(cur, "SELECT * FROM invoke.latido WHERE participante_id = %s", (u.participante_id,))


def _cierre(cur, u) -> dict | None:
    return db.uno(cur, """SELECT * FROM invoke.evento WHERE participante_id = %s AND tipo = 'sesion_finalizada'
                          ORDER BY id DESC LIMIT 1""", (u.participante_id,))


def _llamada_conectada(cur, u, e, caso, hace_s: float, del_discador=True) -> str:
    """Una llamada atendida hace `hace_s` segundos: originada por el discador (sin participante) o por el puesto."""
    ll = str(uuid.uuid4())
    t = _hace(cur, hace_s)
    db.evento(cur, "llamada_originada", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll, ocurrido_en=t,
              participante_id=None if del_discador else u.participante_id,
              datos={"numero": "099123456", "modo": e["modo_discado"], "tipo": "encuesta"})
    db.evento(cur, "llamada_conectada", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll, ocurrido_en=t,
              participante_id=u.participante_id)
    return ll


# ─────────────────────────── el latido ───────────────────────────

def test_abrir_sesion_cuenta_como_latido_y_el_latido_no_retrocede(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    _iniciar(cur, a, e)
    l0 = _latido_de(cur, a)
    assert l0 and l0["visto_en"] == l0["interaccion_en"] and not l0["escucha"]
    sesiones.latir(cur, a.participante_id, 0)
    l1 = _latido_de(cur, a)
    assert l1["visto_en"] > l0["visto_en"] and l1["interaccion_en"] > l0["interaccion_en"]
    # Otra pestaña quieta (una hora sin tocar nada) no borra la interacción de esta.
    sesiones.latir(cur, a.participante_id, 3600)
    l2 = _latido_de(cur, a)
    assert l2["visto_en"] > l1["visto_en"] and l2["interaccion_en"] == l1["interaccion_en"]
    # Un valor absurdo no rompe nada.
    sesiones.latir(cur, a.participante_id, -5)
    sesiones.latir(cur, a.participante_id, None)


def test_el_latido_no_es_un_hecho_y_ningun_reporte_lo_lee(cur):
    privs = {r["p"]: r["ok"] for r in db.todos(cur, """
        SELECT p, has_table_privilege(r, 'invoke.latido', p) AS ok
        FROM unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE']) p, unnest(ARRAY['invoke_app']) r""")}
    assert privs == {"SELECT": True, "INSERT": True, "UPDATE": True, "DELETE": False}
    assert not db.uno(cur, "SELECT has_table_privilege('invoke_lectura', 'invoke.latido', 'SELECT') AS ok")["ok"]
    vistas = db.todos(cur, """SELECT c.relname FROM pg_depend d JOIN pg_rewrite w ON w.oid = d.objid
                              JOIN pg_class c ON c.oid = w.ev_class
                              WHERE d.refobjid = 'invoke.latido'::regclass AND c.relname <> 'latido'""")
    assert vistas == [], "ninguna vista (ningún reporte) lee el latido"


# ─────────────────────────── los cierres automáticos ───────────────────────────

def test_sin_latido_se_cierra_a_la_hora_del_ultimo_latido(cur, esc):
    e = esc.estudio()
    a, b = esc.usuario(), esc.usuario()
    _sesion(cur, a, e, 600)
    _sesion(cur, b, e, 600)
    _latido(cur, a, visto_hace=100, interaccion_hace=100)   # cerró la pestaña hace 100 s
    _latido(cur, b, visto_hace=60, interaccion_hace=60)     # todavía no venció
    ultimo = _latido_de(cur, a)["visto_en"]
    cerrados = sesiones.cerrar_vencidas(SIN_LATIDO, INACTIVIDAD)
    # (filtrado, como en test_c91_c99: la base de la sesión de pruebas tiene puestos confirmados por otras pruebas
    # (test_base) que vencen si la corrida pasa del minuto y medio)
    propios = (a.participante_id, b.participante_id)
    assert [(c["participante_id"], c["motivo"]) for c in cerrados if c["participante_id"] in propios] == [
        (a.participante_id, "sin_latido")]
    assert esc.estado(a)["estado"] == "desconectado" and esc.estado(b)["estado"] == "disponible"
    f = _cierre(cur, a)
    assert f["datos"]["motivo"] == "sin_latido" and f["autor"] == "pacer"
    assert f["ocurrido_en"] == ultimo, "la hora del cierre es la del último latido, no la de la detección"
    s = db.uno(cur, "SELECT * FROM invoke.sesion WHERE participante_id = %s", (a.participante_id,))
    assert s["fin"] == ultimo and not s["sin_cierre"], "las horas de sesión terminan en el último latido"
    # Un segundo pase no vuelve a cerrar nada.
    assert sesiones.cerrar_vencidas(SIN_LATIDO, INACTIVIDAD) == []


def test_un_puesto_que_se_fue_sale_de_disponible_en_menos_de_2_minutos():
    """90 s sin latido más, como mucho, un ciclo de 30 s del pacer."""
    c = config()
    assert c.sesion_sin_latido_s + c.cierres_intervalo_s <= 120
    assert (c.sesion_sin_latido_s, c.sesion_inactividad_s, c.no_atendio_s) == (90, 1200, 15)


def test_inactividad_20_min_se_cierra_y_25_min_en_llamada_no(cur, esc):
    e = esc.estudio()
    quieto, hablando = esc.usuario(), esc.usuario()
    caso = esc.caso(e, telefono="099111222")
    _sesion(cur, quieto, e, 1600)
    _sesion(cur, hablando, e, 1600)
    _llamada_conectada(cur, hablando, e, caso, 25 * 60, del_discador=False)
    _latido(cur, quieto, visto_hace=10, interaccion_hace=21 * 60)
    _latido(cur, hablando, visto_hace=10, interaccion_hace=26 * 60)
    ultima = _latido_de(cur, quieto)["interaccion_en"]
    cerrados = sesiones.cerrar_vencidas(SIN_LATIDO, INACTIVIDAD)
    propios = (quieto.participante_id, hablando.participante_id)
    assert [(c["participante_id"], c["motivo"]) for c in cerrados if c["participante_id"] in propios] == [
        (quieto.participante_id, "inactividad")]
    assert _cierre(cur, quieto)["ocurrido_en"] == ultima, "se cierra a la hora de la última interacción"
    assert esc.estado(hablando)["estado"] == "en_llamada", "25 minutos en llamada sin tocar nada no cierra el puesto"
    # Cuando la llamada termina, el reloj arranca de nuevo: no se cierra apenas cuelga.
    ll = esc.estado(hablando)["llamada_id"]
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=ll, participante_id=hablando.participante_id,
              datos={"causa": 16})
    assert sesiones.cerrar_vencidas(SIN_LATIDO, INACTIVIDAD) == []


def test_la_escucha_no_se_cierra_por_inactividad_pero_si_sin_latido(cur, esc):
    e = esc.estudio()
    sup = esc.usuario("Sup", roles=("supervisor",))
    _iniciar(cur, sup, e, escucha=True)
    assert _latido_de(cur, sup)["escucha"]
    _latido(cur, sup, visto_hace=5, interaccion_hace=3600)
    # (filtrado: la base de la sesión de pruebas tiene puestos confirmados por otras pruebas que también vencen)
    def propias():
        return [v["motivo"] for v in sesiones.vencidas(cur, SIN_LATIDO, INACTIVIDAD) if v["participante_id"] == sup.participante_id]
    assert propias() == []
    _latido(cur, sup, visto_hace=95, interaccion_hace=3600)
    assert propias() == ["sin_latido"]
    # Un encuestador no se puede declarar «escucha».
    a = esc.usuario()
    _iniciar(cur, a, e, escucha=True)
    assert not _latido_de(cur, a)["escucha"]


def test_un_caso_de_una_sesion_cerrada_sola_vuelve_sin_intento(cur, esc):
    e = esc.estudio()
    con_caso, en_llamada = esc.usuario(), esc.usuario()
    esc.sesion(con_caso, e)
    esc.sesion(en_llamada, e)
    caso1 = estacion.siguiente_caso(cur, con_caso) if esc.caso(e, telefono="099111201") else None
    caso2 = esc.caso(e, telefono="099111202")
    ll = _llamada_conectada(cur, en_llamada, e, caso2, 30, del_discador=False)
    for u in (con_caso, en_llamada):
        _latido(cur, u, visto_hace=120, interaccion_hace=120)
    sesiones.cerrar_vencidas(SIN_LATIDO, INACTIVIDAD)
    for c in (caso1["id"], caso2["id"]):
        ce = esc.caso_estado(c)
        assert ce["asignado_a"] is None and ce["estado"] == "pendiente" and ce["intentos"] == 0
    motivos = [r["m"] for r in db.todos(cur, """SELECT datos ->> 'motivo' AS m FROM invoke.evento
                                                 WHERE tipo = 'caso_liberado' AND caso_id IN (%s, %s) ORDER BY id""",
                                        (caso1["id"], caso2["id"]))]
    assert motivos == ["sin_latido", "sin_latido"]
    colgar = db.uno(cur, "SELECT * FROM invoke.comando_telefonia WHERE tipo = 'colgar' AND llamada_id = %s", (ll,))
    assert colgar, "la llamada en curso de un puesto que se fue se cuelga"
    # El caso vuelve a salir para otro encuestador.
    otro = esc.usuario()
    esc.sesion(otro, e)
    assert estacion.siguiente_caso(cur, otro)["id"] in (caso1["id"], caso2["id"])


def test_el_cierre_del_encuestador_no_cambia(cur, esc):
    """«Salir» sigue igual: un caso con una llamada sin clasificar sigue siendo suyo."""
    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    caso = esc.caso(e, telefono="099111203")
    ll = _llamada_conectada(cur, a, e, caso, 5, del_discador=False)
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=ll, participante_id=a.participante_id, datos={"causa": 16})
    estacion.cerrar_sesion(cur, a)
    assert _cierre(cur, a)["datos"]["motivo"] == "cierre"
    assert esc.caso_estado(caso["id"])["asignado_a"] == a.participante_id
    assert estacion.ultimo_cierre(cur, a) == {"cierre": None}, "un cierre propio no se le explica"


# ─────────────────────────── el pacer ───────────────────────────

def test_en_power_un_puesto_sin_latido_no_cuenta_ni_recibe_la_llamada(cur, esc):
    e = esc.estudio(modo_discado="power")
    a = esc.usuario()
    esc.sesion(a, e)
    assert pacer.observar(cur, e).agentes_disponibles == 1
    _latido(cur, a, visto_hace=100, interaccion_hace=100)
    assert pacer.observar(cur, e).agentes_disponibles == 0, "sin latido no es un agente disponible"
    caso = esc.caso(e, telefono="099111204")
    ll = str(uuid.uuid4())
    db.evento(cur, "llamada_originada", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll,
              datos={"numero": "099111204", "modo": "power", "tipo": "encuesta"})
    p = db.uno(cur, "SELECT invoke.tomar_participante_para(%s, make_interval(secs => 90)) AS p", (ll,))["p"]
    assert p is None, "una llamada atendida no se le entrega a un puesto sin latido"
    sesiones.latir(cur, a.participante_id, 0)
    assert pacer.observar(cur, e).agentes_disponibles == 1
    assert db.uno(cur, "SELECT invoke.tomar_participante_para(%s) AS p", (ll,))["p"] == a.participante_id


def test_una_llamada_entregada_a_nadie_pasa_el_puesto_a_pausa(cur, esc):
    e = esc.estudio(modo_discado="power")
    ausente, presente, manual = esc.usuario(), esc.usuario(), esc.usuario()
    casos = [esc.caso(e, telefono=f"09911130{i}") for i in range(3)]
    for u in (ausente, presente, manual):
        esc.sesion(u, e)
    _latido(cur, ausente, visto_hace=1, interaccion_hace=60)
    _latido(cur, presente, visto_hace=1, interaccion_hace=60)
    _latido(cur, manual, visto_hace=1, interaccion_hace=60)
    ll = _llamada_conectada(cur, ausente, e, casos[0], 20)
    _llamada_conectada(cur, presente, e, casos[1], 20)
    _llamada_conectada(cur, manual, e, casos[2], 20, del_discador=False)
    sesiones.latir(cur, presente.participante_id, 3)   # tocó algo después de que le llegó
    # Antes de los 15 s no pasa nada.
    assert sesiones.marcar_no_atendidas(cur, e["id"], 30) == []
    assert sesiones.marcar_no_atendidas(cur, e["id"], 15) == [ausente.participante_id]
    assert esc.estado(ausente)["estado"] == "pausa" and str(esc.estado(ausente)["llamada_id"]) == ll, "la llamada sigue en el puesto"
    assert esc.estado(presente)["estado"] == "en_llamada" and esc.estado(manual)["estado"] == "en_llamada"
    assert sesiones.marcar_no_atendidas(cur, e["id"], 15) == [], "no se marca dos veces"
    fila = next(p for p in supervision.sala(cur, e["id"]) if p["participante_id"] == ausente.participante_id)
    assert fila["no_atendio"] and fila["segundos_sin_latido"] is not None, "la tarjeta se marca en la sala"
    # Vuelve, termina la llamada y la clasifica: queda disponible otra vez.
    db.evento(cur, "llamada_finalizada", caso_id=casos[0]["id"], llamada_id=ll, participante_id=ausente.participante_id,
              datos={"causa": 16})
    assert esc.estado(ausente)["estado"] == "pausa"
    estacion.finalizar(cur, ausente, {"caso_id": casos[0]["id"], "llamada_id": ll, "disposicion_telefono": 4,
                                      "disposicion_encuesta": 4, "motivo": "no quiere"})
    assert esc.estado(ausente)["estado"] == "disponible"
    assert not next(p for p in supervision.sala(cur, e["id"]) if p["participante_id"] == ausente.participante_id)["no_atendio"]


def test_el_ciclo_del_pacer_marca_la_pausa(cur, esc):
    e = esc.estudio(modo_discado="power")
    a = esc.usuario()
    esc.sesion(a, e)
    _latido(cur, a, visto_hace=1, interaccion_hace=60)
    _llamada_conectada(cur, a, e, esc.caso(e, telefono="099111310"), 20)
    pacer.ciclo_estudio(db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (e["id"],)))
    assert esc.estado(a)["estado"] == "pausa"


# ─────────────────────────── desde la sala ───────────────────────────

def test_cerrar_sesion_desde_la_sala(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    cur = esc.cur
    e = esc.estudio()
    a = esc.usuario()
    sup = esc.usuario("Sup", roles=("supervisor",))
    esc.sesion(a, e)
    caso = esc.caso(e, telefono="099111401")
    ll = _llamada_conectada(cur, a, e, caso, 30, del_discador=False)

    def pedir(uid, metodo, ruta, cuerpo=None):
        r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                                   {"X-Dev-Uid": uid}))
        return r.estado, json.loads(r.cuerpo or b"null")

    assert pedir(a.uid, "POST", f"/api/supervision/puestos/{a.participante_id}/cerrar")[0] == 403
    st, r = pedir(sup.uid, "POST", f"/api/supervision/puestos/{a.participante_id}/cerrar")
    assert st == 200 and r["llamada_colgada"] == ll and r["caso_devuelto"] == caso["id"]
    assert db.uno(cur, "SELECT 1 AS x FROM invoke.comando_telefonia WHERE tipo = 'colgar' AND llamada_id = %s", (ll,))
    ce = esc.caso_estado(caso["id"])
    assert ce["asignado_a"] is None and ce["intentos"] == 0
    assert db.uno(cur, """SELECT datos ->> 'motivo' AS m FROM invoke.evento WHERE tipo = 'caso_liberado' AND caso_id = %s
                          ORDER BY id DESC LIMIT 1""", (caso["id"],))["m"] == "cierre_supervisor"
    f = _cierre(cur, a)
    assert f["datos"]["motivo"] == "supervisor" and f["autor"] == sup.uid, "queda registrado quién la cerró"
    assert esc.estado(a)["estado"] == "desconectado"
    assert pedir(sup.uid, "POST", f"/api/supervision/puestos/{a.participante_id}/cerrar")[0] == 409
    # El encuestador que vuelve ve el motivo, la hora y quién.
    st, r = pedir(a.uid, "GET", "/api/estacion/ultimo-cierre")
    assert st == 200 and r["cierre"]["motivo"] == "supervisor" and r["cierre"]["cerrada_por"] == sup.nombre
    assert r["cierre"]["cerrada_en"]
    assert r["cierre"]["inactividad_min"] == 20, "el texto del puesto usa el umbral configurado"
    # Hasta que abre otra sesión.
    _iniciar(cur, a, e)
    assert pedir(a.uid, "GET", "/api/estacion/ultimo-cierre")[1] == {"cierre": None}


def test_el_intento_sin_clasificar_queda_registrado_en_el_cierre(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    sup = esc.usuario("Sup", roles=("supervisor",))
    esc.sesion(a, e)
    caso = esc.caso(e, telefono="099111402")
    ll = _llamada_conectada(cur, a, e, caso, 30, del_discador=False)
    db.evento(cur, "llamada_finalizada", caso_id=caso["id"], llamada_id=ll, participante_id=a.participante_id, datos={"causa": 16})
    assert esc.estado(a)["estado"] == "clasificando"
    d = sesiones.cerrar_desde_sala(cur, sup, a.participante_id)
    assert d["intento_sin_clasificar"] and "llamada_colgada" not in d
    assert not db.uno(cur, "SELECT 1 AS x FROM invoke.evento WHERE tipo = 'disposicion_telefono' AND llamada_id = %s", (ll,)), \
        "el intento queda sin disposición (pregunta abierta, por defecto ninguna)"
    with pytest.raises(ErrorHttp) as err:
        sesiones.cerrar_desde_sala(cur, sup, a.participante_id)
    assert err.value.estado == 409


def test_el_encuestador_que_vuelve_ve_el_motivo_y_la_hora(cur, esc):
    e = esc.estudio()
    a = esc.usuario()
    _sesion(cur, a, e, 600)
    _latido(cur, a, visto_hace=200, interaccion_hace=200)
    sesiones.cerrar_vencidas(SIN_LATIDO, INACTIVIDAD)
    c = estacion.ultimo_cierre(cur, a)["cierre"]
    assert c["motivo"] == "sin_latido" and c["cerrada_en"] == _cierre(cur, a)["ocurrido_en"] and c["cerrada_por"] is None


def test_la_sala_le_pasa_al_puesto_el_motivo_del_cierre(cur, esc, monkeypatch):
    import asyncio

    from services.sala import main as sala_main

    e = esc.estudio()
    a = esc.usuario()
    esc.sesion(a, e)
    sesiones.cerrar(cur, a.participante_id, "inactividad", autor="pacer")
    f = _cierre(cur, a)

    class WS:
        def __init__(self):
            self.enviados = []

        async def send_text(self, t):
            self.enviados.append(json.loads(t))

    s = sala_main.Sala()
    ws = WS()
    s.encuestadores[a.participante_id].add(ws)
    asyncio.run(s.al_evento({"id": f["id"], "tipo": "sesion_finalizada", "participante_id": a.participante_id,
                             "estudio_id": e["id"]}))
    assert ws.enviados and ws.enviados[0]["datos"]["motivo"] == "inactividad" and ws.enviados[0]["ocurrido_en"]
