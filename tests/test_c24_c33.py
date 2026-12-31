"""C24 a C33: la pantalla del encuestador, la descarga del CDR y la documentación del asignador
(specs/INVOKE 2 — C24 el cuestionario queda en pantalla cuando no hay más casos.md).

Acá lo que vive en la base y en la API: el disparo automático (C25), devolver a la cola y la
liberación automática del no discable (C26), Interrumpir y Agendar (C27, C28), la clasificación por
momento (C29), la muestra en la ficha (C30), las notas (C31) y el detalle de llamadas (C32). La
pantalla (C24 y la fila de acciones) se prueba en tests/js/c24_c33.test.mjs.
"""
import csv
import io
import uuid

import psycopg
import pytest

from invoke import db
from invoke.enrutador import ErrorHttp
from invoke.servicios import agendas, detalle_llamadas, estacion, estudios, muestra, notas, supervision, telefonia
from tests.test_c18a import AGENDADA, CONTESTA, _eventos, _falla, _t
from tests.test_c18b import _asignar, _equipo, _http

pytestmark = pytest.mark.usefixtures("dsn_base")

RECHAZADA, NO_CUMPLE, NO_ES_HOGAR, INTERRUMPIDA, COMPLETA, FILTRADA = 4, 8, 22, 7, 3, 20


# ─────────────────────────── ayudas ───────────────────────────

def _llamada(esc, u, caso, conectar=True):
    """Una llamada en curso de preview: originada desde el puesto y, si se pide, conectada."""
    r = estacion.llamar(esc.cur, u, {"caso_id": caso["id"], "telefono_id": caso.get("telefono_id") or caso["telefonos"][0]["id"]})
    if conectar:
        db.evento(esc.cur, "llamada_conectada", caso_id=caso["id"], llamada_id=r["llamada_id"],
                  participante_id=u.participante_id)
    return r["llamada_id"]


def _caso_en_mano(esc, u, e, **campos):
    """Un caso asignado al encuestador, sin llamada."""
    caso = esc.caso(e, **campos)
    if esc.estado(u)["estado"] == "desconectado":
        esc.sesion(u, e)
    db.evento(esc.cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    return caso


def _d(caso, ll, **k):
    return {"caso_id": caso["id"], "llamada_id": ll, **k}


def _409(fn, patron=""):
    with pytest.raises(ErrorHttp) as e:
        fn()
    assert e.value.estado == 409, e.value.mensaje
    assert patron in e.value.mensaje
    return e.value


def _400(fn, patron=""):
    with pytest.raises(ErrorHttp) as e:
        fn()
    assert e.value.estado == 400, e.value.mensaje
    assert patron in e.value.mensaje


# ─────────────────────────── C25: disparo automático ───────────────────────────

def test_r25_1_el_disparo_solo_vive_en_preview(cur, esc):
    with pytest.raises(psycopg.errors.CheckViolation):
        with cur.connection.transaction():
            esc.estudio(modo_discado="power", disparo_automatico=True)
    e = esc.estudio(modo_discado="preview", disparo_automatico=True)
    adm = esc.usuario("Admin", ("administrador",))
    # La pantalla: encender con otro modo se rechaza con palabras.
    _400(lambda: estudios.actualizar(cur, e["id"], {"modo_discado": "power", "disparo_automatico": True}, adm.uid),
         "solo para preview")
    # Cambiar el modo apaga el disparo en la misma operación.
    r = estudios.actualizar(cur, e["id"], {"modo_discado": "power"}, adm.uid)
    assert r["modo_discado"] == "power" and r["disparo_automatico"] is False


def test_r25_1_los_estudios_existentes_quedan_como_hoy(cur, esc):
    e = esc.estudio()
    assert e["disparo_automatico"] is False and e["permite_devolver"] is True


def test_r25_3_la_llamada_sale_sola_al_asignar(cur, esc):
    e = esc.estudio(modo_discado="preview", disparo_automatico=True)
    a = esc.usuario("Ana")
    esc.sesion(a, e)
    c = esc.caso(e)
    r = estacion.siguiente(cur, a)
    assert r["caso"]["id"] == c["id"] and r["caso"]["disparo"]["ok"] is True
    ll = db.uno(cur, "SELECT * FROM invoke.evento WHERE caso_id = %s AND tipo = 'llamada_originada'", (c["id"],))
    # El mismo hecho que una llamada a mano, con el dato de que salió sola, al teléfono que elige la base.
    assert ll["datos"]["disparo"] == "automatico" and ll["datos"]["telefono_id"] == c["telefono_id"]
    assert ll["datos"]["modo"] == "preview" and ll["participante_id"] == a.participante_id
    assert db.uno(cur, "SELECT 1 FROM invoke.comando_telefonia WHERE llamada_id = %s AND tipo = 'originar'", (ll["llamada_id"],))
    assert esc.caso_estado(c["id"])["estado"] == "en_llamada"
    # Pedir de nuevo con el caso en la mano no vuelve a discar.
    r2 = estacion.siguiente(cur, a)
    assert r2["caso"]["id"] == c["id"] and "disparo" not in r2["caso"]
    assert len(_eventos(cur, "llamada_originada", c["id"])) == 1


def test_r25_3_sin_disparo_no_sale_nada(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    esc.sesion(a, e)
    c = esc.caso(e)
    r = estacion.siguiente(cur, a)
    assert r["caso"]["id"] == c["id"] and "disparo" not in r["caso"]
    assert not _eventos(cur, "llamada_originada", c["id"])


def test_r25_3_vale_tambien_para_la_reserva_del_supervisor(cur, esc):
    e, a, b, sup = _equipo(esc, modo_discado="preview", disparo_automatico=True)
    c = esc.caso(e)
    esc.caso(e)
    _asignar(esc, sup, e, [c], a, "Pedí por la señora Marta")
    esc.sesion(a, e)
    r = estacion.siguiente(cur, a)
    assert r["caso"]["id"] == c["id"] and r["caso"]["disparo"]["ok"]
    # R25.5: la nota del supervisor viaja con la ficha, a la vista mientras suena.
    assert r["caso"]["nota_supervisor"]["nota"] == "Pedí por la señora Marta"


def test_r25_4_sin_audio_no_sale_y_se_puede_reintentar(cur, esc):
    e = esc.estudio(modo_discado="preview", disparo_automatico=True)
    a = esc.usuario("Ana")
    esc.sesion(a, e, audio=False)
    c = esc.caso(e)
    r = estacion.siguiente(cur, a)
    assert r["caso"]["id"] == c["id"]
    assert r["caso"]["disparo"] == {"ok": False, "motivo": "el audio del puesto no está conectado", "reintentar": True}
    assert esc.caso_estado(c["id"])["estado"] == "asignado"
    _409(lambda: estacion.disparar(cur, a, c["id"]), "audio")
    db.evento(cur, "audio_conectado", participante_id=a.participante_id, datos={"canal": "canal-x"})
    assert estacion.disparar(cur, a, c["id"])["ok"]
    _409(lambda: estacion.disparar(cur, a, c["id"]), "ya tiene una llamada")


def test_r25_4_reintentar_no_vale_sin_disparo(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    _409(lambda: estacion.disparar(cur, a, c["id"]), "no sale sola")
    _409(lambda: estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"], "disparo": "automatico"}),
         "no sale sola")


# ─────────────────────────── C26: devolver a la cola ───────────────────────────

def test_r26_2_apagado_el_salteo_comun_no_pasa(cur, esc):
    e = esc.estudio(modo_discado="preview", permite_devolver=False)
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    _409(lambda: estacion.saltar_caso(cur, a, c["id"], "no me gusta"), "no se devuelven")
    # La base también, aunque alguien escriba el hecho a mano.
    _falla(cur, "no devuelve casos", lambda: db.evento(cur, "caso_liberado", caso_id=c["id"], participante_id=a.participante_id,
                                                         datos={"motivo": "saltado", "salteo": True}))
    # La salida por teléfono no discable sigue (no es un salteo común) y las liberaciones del sistema también.
    estacion.saltar_caso(cur, a, c["id"], estacion.NO_DISCABLE, "es un fax")
    assert esc.caso_estado(c["id"])["asignado_a"] is None


def test_r26_2_encendido_funciona_como_hoy_y_queda_marcado(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    estacion.saltar_caso(cur, a, c["id"], "")
    ev = _eventos(cur, "caso_liberado", c["id"])[-1]
    assert ev["datos"] == {"motivo": "saltado", "salteo": True}


def test_r26_3_el_caso_no_discable_sale_solo(cur, esc):
    """Una agenda general cuyo único número pasó a la lista de los que nunca se discan."""
    e, a, b, sup = _equipo(esc, modo_discado="preview")
    adm = esc.usuario("Admin", ("administrador",))
    malo = esc.caso(e)
    esc.sesion(b, e)
    db.evento(cur, "caso_asignado", caso_id=malo["id"], participante_id=b.participante_id)
    esc.intento(b, malo, CONTESTA, AGENDADA, agenda={"desde": _t(cur, -5).isoformat(), "hasta": _t(cur, 60).isoformat(),
                                                    "preservar_encuestador": False})
    telefonia.agregar_prohibido(cur, adm, {"numero": malo["numero"], "motivo": "pidió la baja por carta"})
    bueno = esc.caso(e)
    esc.sesion(a, e)
    r = estacion.siguiente(cur, a)
    assert r["caso"]["id"] == bueno["id"]
    assert r["liberados"] == [{"caso_id": malo["id"], "identificador": None, "por": "prohibido",
                               "texto": "su número está en la lista de números que nunca se discan"}]
    lib = _eventos(cur, "caso_liberado", malo["id"])[-1]
    # Nadie lo decidió: autor sistema. No es un intento: sin llamada y sin sumar intentos.
    assert lib["autor"] == "sistema" and lib["llamada_id"] is None
    assert lib["datos"]["motivo"] == estacion.NO_DISCABLE and lib["datos"]["automatica"] is True
    ce = esc.caso_estado(malo["id"])
    assert ce["intentos"] == 1 and ce["estado"] == "agendado"
    # Agendado y todo, no vuelve a salir por unas horas, y queda en la lista de la coordinación.
    assert ce["disponible_desde"] > _t(cur, 200)
    assert db.uno(cur, "SELECT 1 FROM invoke.casos_no_discables WHERE caso_id = %s", (malo["id"],))


def test_r26_3_vale_con_el_parametro_apagado_y_libera_la_reserva(cur, esc):
    e, a, b, sup = _equipo(esc, modo_discado="preview", permite_devolver=False)
    malo = esc.caso(e, telefono="099 765 432")
    _asignar(esc, sup, e, [malo], a, "")
    # El mismo número, en otro caso, pidió no ser llamado nunca más (5): lista negra.
    otro = esc.caso(e, telefono="099 765 432")
    esc.sesion(b, e)
    db.evento(cur, "caso_asignado", caso_id=otro["id"], participante_id=b.participante_id)
    esc.intento(b, otro, 5, conectar=True)
    esc.sesion(a, e)
    r = estacion.siguiente(cur, a)
    assert r["caso"] is None and r["liberados"][0]["por"] == "lista_negra"
    assert _eventos(cur, "reserva_liberada", malo["id"])[-1]["datos"]["motivo"] == estacion.NO_DISCABLE
    assert esc.caso_estado(malo["id"])["reservado_para"] is None


def test_r26_3_un_caso_discable_no_se_toca(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    assert db.uno(cur, "SELECT invoke.liberar_no_discable(%s, %s) AS r", (c["id"], a.participante_id))["r"] is None
    assert esc.caso_estado(c["id"])["asignado_a"] == a.participante_id


def test_r26_4_la_sala_cuenta_los_salteos_del_turno(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    for _ in range(2):
        c = _caso_en_mano(esc, a, e)
        estacion.saltar_caso(cur, a, c["id"], "")
    c = _caso_en_mano(esc, a, e)
    estacion.saltar_caso(cur, a, c["id"], estacion.NO_DISCABLE)
    fila = next(p for p in supervision.sala(cur, e["id"]) if p["participante_id"] == a.participante_id)
    assert fila["salteos_turno"] == 2 and fila["permite_devolver"] is True


# ─────────────────────────── C27 a C29: la fila de acciones ───────────────────────────

def test_r27_interrumpir_solo_con_llamada_en_curso(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    _409(lambda: estacion.interrumpir(cur, a, _d(c, None, motivo_frecuente="corto")), "Solo se puede interrumpir")
    ll = _llamada(esc, a, c, conectar=False)
    _409(lambda: estacion.interrumpir(cur, a, _d(c, ll, motivo_frecuente="corto")), "llamada en curso")
    db.evento(cur, "llamada_conectada", caso_id=c["id"], llamada_id=ll, participante_id=a.participante_id)
    _400(lambda: estacion.interrumpir(cur, a, _d(c, ll, motivo_frecuente="otro")), "observaciones")
    _400(lambda: estacion.interrumpir(cur, a, _d(c, ll)), "motivo")
    estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(cur, a, _d(c, ll, salida="acepta"))
    estacion.guardar_respuestas(cur, a, c["id"], {"SEXO": "1"}, ll)
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll, datos={"causa": 16})
    # La persona cortó: la línea ya no está, pero la entrevista sigue en curso y se interrumpe.
    r = estacion.interrumpir(cur, a, _d(c, ll, motivo_frecuente="corto", observaciones="dijo que estaba manejando"))
    de = _eventos(cur, "disposicion_encuesta", c["id"])[-1]["datos"]
    assert de["codigo"] == INTERRUMPIDA and de["motivo_frecuente"] == "corto"
    assert de["motivo"] == "Cortó: dijo que estaba manejando" and de["observaciones"] == "dijo que estaba manejando"
    # R27.3: sale de circulación, con sus respuestas (es una parcial). R27.4: la lista de parciales lo muestra.
    assert esc.caso_estado(c["id"])["estado"] == "cerrado" and r["caso"]["id"] == c["id"]
    assert estacion.respuestas_vigentes(cur, c["id"]) == {"SEXO": "1"}
    p = next(x for x in supervision.parciales(cur, e["id"]) if x["caso_id"] == c["id"])
    assert p["motivo_frecuente"] == "Cortó" and p["observaciones"] == "dijo que estaba manejando"


def test_r27_la_base_rechaza_un_motivo_que_no_esta_en_la_lista(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    db.evento(cur, "disposicion_telefono", caso_id=c["id"], llamada_id=ll, datos={"codigo": CONTESTA})
    _falla(cur, "motivo de interrupción desconocido", lambda: db.evento(
        cur, "disposicion_encuesta", caso_id=c["id"], llamada_id=ll,
        datos={"codigo": INTERRUMPIDA, "motivo": "x", "motivo_frecuente": "se_aburrio"}))


def test_r28_agendar_con_llamada_en_curso_y_nota(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    agenda = {"desde": _t(cur, 60).isoformat(), "hasta": _t(cur, 120).isoformat(), "preservar_encuestador": True,
              "clase": "hard"}
    _409(lambda: estacion.agendar(cur, a, _d(c, None, agenda=agenda)), "Solo se puede agendar")
    ll = _llamada(esc, a, c)
    _400(lambda: estacion.agendar(cur, a, _d(c, ll, agenda={**agenda, "clase": None})), "compromiso")
    estacion.agendar(cur, a, _d(c, ll, agenda=agenda, nota="Llamar al celular, el fijo da ocupado"))
    ce = esc.caso_estado(c["id"])
    assert ce["estado"] == "agendado" and ce["agenda_clase"] == "hard" and ce["reservado_para"] == a.participante_id
    # El intento: 4 y 5, como por el camino largo. La nota queda como hecho, con la llamada.
    assert _eventos(cur, "disposicion_telefono", c["id"])[-1]["datos"]["codigo"] == CONTESTA
    nota = _eventos(cur, "caso_nota", c["id"])[-1]
    assert nota["datos"] == {"texto": "Llamar al celular, el fijo da ocupado", "origen": "agenda"}
    assert nota["llamada_id"] is not None and nota["autor"] == a.uid


def test_r29_1_calificar_llamada(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    _400(lambda: estacion.calificar_llamada(cur, a, _d(c, ll, codigo=6)), "registra el sistema")
    r = estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
    assert r["intento"]["disp_tel"] == CONTESTA and r["intento"]["en_curso"]
    _409(lambda: estacion.calificar_llamada(cur, a, _d(c, ll, codigo=9)), "ya está calificada")
    assert esc.caso_estado(c["id"])["estado"] == "en_llamada"


def test_r29_1_otra_que_4_cierra_el_intento(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    # C107: la pausa al terminar lleva su tipo (1 es «Almuerzo», de arranque).
    r = estacion.calificar_llamada(cur, a, _d(c, ll, codigo=9, siguiente_estado="pausa", tipo_pausa_id=1))
    assert r["caso"]["id"] == c["id"]
    assert esc.caso_estado(c["id"])["asignado_a"] is None
    # «Pausa al terminar» sigue funcionando con las salidas nuevas (R29.4).
    assert esc.estado(a)["estado"] == "pausa"
    assert not estacion.estado_intento(cur, a.participante_id, c["id"], ll)["en_curso"]


def test_r29_1_sin_llamada_conectada_no(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c, conectar=False)
    _409(lambda: estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA)), "calificar la llamada")


def test_p_c29_con_el_detector_diciendo_persona_la_linea_ya_esta(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    db.evento(cur, "amd_resultado", caso_id=c["id"], llamada_id=ll, datos={"resultado": "HUMAN"})
    it = estacion.estado_intento(cur, a.participante_id, c["id"], ll)
    assert it["disp_tel"] == CONTESTA and it["disp_tel_sistema"]
    _409(lambda: estacion.calificar_llamada(cur, a, _d(c, ll, codigo=9)), "detector")
    estacion.calificar_encuesta(cur, a, _d(c, ll, salida="acepta"))
    dt_ = _eventos(cur, "disposicion_telefono", c["id"])[-1]["datos"]
    assert dt_ == {"codigo": CONTESTA, "automatica": True, "por": "amd"}


def test_r29_2_calificar_encuesta(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    _409(lambda: estacion.calificar_encuesta(cur, a, _d(c, ll, salida="acepta")), "primero calificá la llamada")
    estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
    _400(lambda: estacion.calificar_encuesta(cur, a, _d(c, ll, salida=FILTRADA)), "salida inválida")
    _400(lambda: estacion.calificar_encuesta(cur, a, _d(c, ll, salida=NO_CUMPLE)), "pide un motivo")
    r = estacion.calificar_encuesta(cur, a, _d(c, ll, salida="acepta"))
    assert r["intento"]["encuesta_iniciada"] and not _eventos(cur, "disposicion_encuesta", c["id"])
    _409(lambda: estacion.calificar_encuesta(cur, a, _d(c, ll, salida=RECHAZADA)), "ya empezó")


@pytest.mark.parametrize("salida", [NO_ES_HOGAR, RECHAZADA, NO_CUMPLE])
def test_r29_2_las_salidas_que_cierran(cur, esc, salida):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(cur, a, _d(c, ll, salida=salida, motivo="tiene 15 años"))
    assert _eventos(cur, "disposicion_encuesta", c["id"])[-1]["datos"]["codigo"] == salida
    assert esc.caso_estado(c["id"])["estado"] == "cerrado"


def test_r29_3_terminar_con_lo_que_decidio_el_cuestionario(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
    _409(lambda: estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=COMPLETA)), "no empezó")
    estacion.calificar_encuesta(cur, a, _d(c, ll, salida="acepta"))
    estacion.guardar_respuestas(cur, a, c["id"], {"SEXO": "2", "NOTA": "7"}, ll)
    # El cuestionario termina como Completa: no se puede cerrar como Filtrada.
    with pytest.raises(ErrorHttp, match="termina con la disposición 3"):
        estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=FILTRADA))
    estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=COMPLETA))
    assert _eventos(cur, "disposicion_encuesta", c["id"])[-1]["datos"]["codigo"] == COMPLETA


def test_r29_3_una_pregunta_de_filtro_cierra_como_filtrada(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e, estrato="excluir")
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(cur, a, _d(c, ll, salida="acepta"))
    estacion.guardar_respuestas(cur, a, c["id"], {"SEXO": "1"}, ll)
    with pytest.raises(ErrorHttp, match="termina con la disposición 20"):
        estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=COMPLETA))
    # Filtrada es de comportamiento 21: pide motivo, ahora en el modal y no con prompt().
    _400(lambda: estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=FILTRADA)), "pide un motivo")
    estacion.terminar_encuesta(cur, a, _d(c, ll, codigo=FILTRADA, motivo="no es del estrato"))
    assert esc.caso_estado(c["id"])["ultima_disp_enc"] == FILTRADA


def test_r29_las_rutas_de_la_api(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    assert _http(a.uid, "POST", "/api/estacion/interrumpir", _d(c, None, motivo_frecuente="corto"))[0] == 409
    ll = _llamada(esc, a, c)
    st, r = _http(a.uid, "GET", f"/api/estacion/intento?caso={c['id']}&llamada={ll}")
    assert st == 200 and r["en_curso"] and r["disp_tel"] is None
    st, r = _http(a.uid, "POST", "/api/estacion/calificar-llamada", _d(c, ll, codigo=CONTESTA))
    assert st == 200 and r["intento"]["disp_tel"] == CONTESTA and r["sesion_cerrada"] is None
    st, r = _http(a.uid, "POST", "/api/estacion/calificar-encuesta", _d(c, ll, salida=RECHAZADA))
    assert st == 200 and r["caso"]["id"] == c["id"]


# ─────────────────────────── C30: la muestra en la ficha ───────────────────────────

def test_r30_la_ficha_dice_la_muestra(cur, esc):
    e = esc.estudio()
    c = esc.caso(e)
    assert muestra.ficha_caso(cur, c["id"])["muestra"] == "base"


# ─────────────────────────── C31: notas del caso ───────────────────────────

def test_r31_notas(cur, esc):
    e, a, b, sup = _equipo(esc, modo_discado="preview")
    c = esc.caso(e)
    _asignar(esc, sup, e, [c], a, "Es la dueña del local")
    esc.sesion(a, e)
    estacion.siguiente(cur, a)
    _400(lambda: estacion.escribir_nota(cur, a, c["id"], "   "), "vacía")
    _400(lambda: estacion.escribir_nota(cur, a, c["id"], "x" * 501), "501")
    _409(lambda: estacion.escribir_nota(cur, b, c["id"], "no es mío"))
    r = estacion.escribir_nota(cur, a, c["id"], "  Atiende la hija; la señora vuelve a las 18  ")
    assert r["notas"][0]["texto"] == "Atiende la hija; la señora vuelve a las 18" and r["notas"][0]["tipo"] == "nota"
    # La base también: vacía, larga o sin autor no pasan.
    _falla(cur, "vacía", lambda: db.evento(cur, "caso_nota", caso_id=c["id"], autor=a.uid, datos={"texto": " "}))
    _falla(cur, "máximo es 500", lambda: db.evento(cur, "caso_nota", caso_id=c["id"], autor=a.uid, datos={"texto": "y" * 501}))
    _falla(cur, "quién", lambda: db.evento(cur, "caso_nota", caso_id=c["id"], datos={"texto": "sin autor"}))
    # El panel mezcla las notas, los motivos de clasificación y la nota del supervisor, lo último primero.
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(cur, a, _d(c, ll, salida=NO_CUMPLE, motivo="no vive en Montevideo"))
    tipos = [(n["tipo"], n["texto"]) for n in notas.del_caso(cur, c["id"])]
    assert tipos == [("motivo", "no vive en Montevideo"), ("nota", "Atiende la hija; la señora vuelve a las 18"),
                     ("supervisor", "Es la dueña del local")]
    assert muestra.ficha_caso(cur, c["id"])["notas"][0]["autor"] == a.nombre


def test_r31_la_ultima_nota_en_los_listados(cur, esc):
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    estacion.escribir_nota(cur, a, c["id"], "primera")
    estacion.escribir_nota(cur, a, c["id"], "segunda")
    u = notas.ultima_por_caso(cur, [c["id"]])[c["id"]]
    assert u["texto"] == "segunda" and u["cuantas"] == 2


def test_r31_6_las_notas_salen_en_la_exportacion(cur, esc):
    from invoke.servicios import exportacion

    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    estacion.escribir_nota(cur, a, c["id"], "una; con punto y coma")
    columnas, filas, _ = exportacion.datos(cur, e["id"], solo_completas=False)
    assert "notas" in columnas
    fila = next(f for f in filas if f["caso_id"] == c["id"])
    assert "una; con punto y coma" in fila["notas"] and a.nombre in fila["notas"]


# ─────────────────────────── C32: detalle de llamadas ───────────────────────────

def _con_llamadas(cur, esc):
    e, a, b, sup = _equipo(esc, modo_discado="preview")
    c1, c2 = esc.caso(e), esc.caso(e)
    for u, c, disp in ((a, c1, 6), (b, c2, 9)):
        esc.sesion(u, e)
        db.evento(cur, "caso_asignado", caso_id=c["id"], participante_id=u.participante_id)
        esc.intento(u, c, disp, conectar=disp == 9)
    hoy = db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date::text AS d", (e["zona_horaria"],))["d"]
    return e, a, b, sup, c1, c2, hoy


def test_r32_el_detalle_sale_del_log(cur, esc):
    e, a, b, sup, c1, c2, hoy = _con_llamadas(cur, esc)
    filas = db.todos(cur, "SELECT * FROM invoke.detalle_llamadas(%s, %s)", (e["id"], db.Jsonb({"desde": hoy, "hasta": hoy})))
    assert [f["caso_id"] for f in filas] == [c1["id"], c2["id"]]
    assert filas[0]["disp_tel"] == 6 and filas[0]["disp_tel_etiqueta"] and filas[0]["encuestador"] == a.nombre
    assert filas[0]["muestra"] == "base" and filas[0]["disparo"] == "encuestador"
    solo_b = db.todos(cur, "SELECT * FROM invoke.detalle_llamadas(%s, %s)",
                      (e["id"], db.Jsonb({"desde": hoy, "hasta": hoy, "encuestadores": [b.uid]})))
    assert [f["caso_id"] for f in solo_b] == [c2["id"]]
    por_disp = db.todos(cur, "SELECT * FROM invoke.detalle_llamadas(%s, %s)",
                        (e["id"], db.Jsonb({"desde": hoy, "hasta": hoy, "disp_tel": [9]})))
    assert [f["caso_id"] for f in por_disp] == [c2["id"]]
    assert not db.todos(cur, "SELECT * FROM invoke.detalle_llamadas(%s, %s)",
                        (e["id"], db.Jsonb({"desde": hoy, "hasta": hoy, "modos": ["power"]})))


def test_r32_1_resumen_antes_de_confirmar(cur, esc):
    e, a, b, sup, c1, c2, hoy = _con_llamadas(cur, esc)
    r = detalle_llamadas.resumen(cur, sup, e["id"], {"desde": hoy, "hasta": hoy})
    assert r["llamadas"] == 2 and r["bytes"] > 0 and r["directa"] is True and len(r["primeras"]) == 2
    with pytest.raises(ErrorHttp, match="no tiene llamadas"):
        detalle_llamadas.descargar(cur, sup, e["id"], {"desde": "2001-01-01", "hasta": "2001-01-02"})
    with pytest.raises(ErrorHttp, match="obligatorio"):
        detalle_llamadas.resumen(cur, sup, e["id"], {"desde": hoy})


def test_r32_2_el_archivo(cur, esc):
    e, a, b, sup, c1, c2, hoy = _con_llamadas(cur, esc)
    contenido, tipo, nombre = detalle_llamadas.descargar(cur, sup, e["id"], {"desde": hoy, "hasta": hoy})
    assert contenido.startswith(b"\xef\xbb\xbf") and tipo.startswith("text/csv")
    assert nombre == f"{e['codigo']}_llamadas_{hoy}_a_{hoy}.csv"
    filas = list(csv.reader(io.StringIO(contenido.decode("utf-8-sig")), delimiter=";"))
    assert filas[0][:3] == ["llamada", "fecha", "hora"] and len(filas) == 3
    # R32.5: queda quién descargó, qué y con qué filtro.
    ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'detalle_llamadas_descargado' ORDER BY id DESC LIMIT 1")
    assert ev["autor"] == sup.uid and ev["datos"]["llamadas"] == 2 and ev["datos"]["filtro"]["desde"] == hoy


def test_r32_7_el_formato_compatible(cur, esc):
    e, a, b, sup, c1, c2, hoy = _con_llamadas(cur, esc)
    contenido, _, nombre = detalle_llamadas.descargar(cur, sup, e["id"], {"desde": hoy, "hasta": hoy, "formato": "cdr"})
    filas = list(csv.reader(io.StringIO(contenido.decode("utf-8-sig")), delimiter=";"))
    assert filas[0][:4] == ["calldate", "campana", "es_estudio", "agente"] and len(filas) == 3
    assert nombre.endswith("_cdr.csv")


def test_r32_4_quien_puede(monkeypatch, cur, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e, a, b, sup, c1, c2, hoy = _con_llamadas(cur, esc)
    inv = esc.usuario("Inv", ("investigador",))
    assert detalle_llamadas.resumen(cur, inv, e["id"], {"desde": hoy, "hasta": hoy})["llamadas"] == 2
    st, _ = _http(a.uid, "POST", f"/api/detalle-llamadas/{e['id']}/resumen", {"desde": hoy, "hasta": hoy})
    assert st == 403


def test_r32_3_un_pedido_grande_va_a_la_cola(cur, esc, monkeypatch):
    e, a, b, sup, c1, c2, hoy = _con_llamadas(cur, esc)
    monkeypatch.setattr(detalle_llamadas, "UMBRAL_DIRECTA", 1)
    r = detalle_llamadas.resumen(cur, sup, e["id"], {"desde": hoy, "hasta": hoy})
    assert r["directa"] is False
    with pytest.raises(ErrorHttp, match="Pedilo"):
        detalle_llamadas.descargar(cur, sup, e["id"], {"desde": hoy, "hasta": hoy})
    d = detalle_llamadas.pedir(cur, sup, e["id"], {"desde": hoy, "hasta": hoy})
    fila = db.uno(cur, "SELECT * FROM invoke.descarga WHERE id = %s", (d["id"],))
    assert fila["tipo"] == "detalle_llamadas" and fila["formato"] == "invoke" and fila["grabaciones"] == 2
    ev = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'descarga_pedida' ORDER BY id DESC LIMIT 1")
    assert ev["datos"]["tipo"] == "detalle_llamadas"


def test_r32_3_el_trabajo_arma_el_csv(cur, esc, monkeypatch, tmp_path):
    """El trabajo de C20 toma el pedido y deja un CSV en lugar de un ZIP."""
    from services.descargas import main as trabajo

    e, a, b, sup, c1, c2, hoy = _con_llamadas(cur, esc)
    did = db.uno(cur, "SELECT invoke.pedir_detalle_llamadas(%s, %s, %s, 'invoke', 100) AS id",
                 (e["id"], sup.uid, db.Jsonb({"desde": hoy, "hasta": hoy})))["id"]

    class Destino:
        bucket = "b"
        guardado: dict = {}

        def escribir(self, objeto, tipo="application/zip"):
            import contextlib

            @contextlib.contextmanager
            def _w():
                buf = io.BytesIO()
                yield buf
                Destino.guardado[objeto] = (buf.getvalue(), tipo)
            return _w()

        def borrar(self, objeto):
            Destino.guardado.pop(objeto, None)

    d = trabajo.tomar()
    assert d["id"] == did
    trabajo.procesar(d, lector=None, destino=Destino())
    fila = db.uno(cur, "SELECT * FROM invoke.descarga WHERE id = %s", (did,))
    assert fila["estado"] == "lista", fila["error"]
    (objeto, (contenido, tipo)), = Destino.guardado.items()
    assert objeto.endswith(".csv") and tipo.startswith("text/csv") and contenido.startswith(b"\xef\xbb\xbf")
    assert fila["partes"][0]["nombre"] == f"{e['codigo']}_llamadas_{hoy}_a_{hoy}.csv"


# ─────────────────────────── el tablero: lo que pasa en el puesto (R25.7, R26.5, R27.5) ───────────────────────────

def _puesto(cur, e):
    from invoke.servicios import tablero
    ahora = db.uno(cur, "SELECT now() AS t")["t"]
    import datetime as dt
    return tablero.puesto(cur, e["id"], ahora - dt.timedelta(days=1), ahora + dt.timedelta(days=1))


def test_r25_7_el_hueco_se_separa_por_quien_origino(cur, esc):
    import datetime as dt
    e = esc.estudio(modo_discado="preview", disparo_automatico=True)
    a, b = esc.usuario("Ana"), esc.usuario("Beto")
    esc.sesion(a, e)
    esc.caso(e)
    assert estacion.siguiente(cur, a)["caso"]["disparo"]["ok"] is True
    # Beto disca a mano, 40 segundos después de recibir el caso.
    c = esc.caso(e)
    esc.sesion(b, e)
    ahora = db.uno(cur, "SELECT now() AS t")["t"]
    db.evento(cur, "caso_asignado", caso_id=c["id"], participante_id=b.participante_id,
              ocurrido_en=ahora - dt.timedelta(seconds=40))
    ll = _llamada(esc, b, c, conectar=False)
    # Una segunda llamada al mismo caso no es hueco.
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll, datos={"causa": 16})
    pu = _puesto(cur, e)
    h = {x["disparo"]: x for x in pu["hueco"]}
    assert h["automatico"]["llamadas"] == 1 and h["automatico"]["mediana_s"] < 1
    assert h["encuestador"]["llamadas"] == 1 and round(h["encuestador"]["mediana_s"]) == 40


def test_r26_5_r27_5_salteos_e_interrumpidas_en_el_tablero(cur, esc):
    from invoke.servicios import tablero, tablero_excel
    from tests.test_tablero import _filas, _libro
    e = esc.estudio(modo_discado="preview")
    a = esc.usuario("Ana")
    for _ in range(2):
        c = _caso_en_mano(esc, a, e)
        estacion.saltar_caso(cur, a, c["id"], "")
    # La salida por número no discable la decide el encuestador, pero no es un salteo.
    c = _caso_en_mano(esc, a, e)
    estacion.saltar_caso(cur, a, c["id"], estacion.NO_DISCABLE)
    for motivo in ("corto", "corto", "otro"):
        c = _caso_en_mano(esc, a, e)
        ll = _llamada(esc, a, c)
        estacion.calificar_llamada(cur, a, _d(c, ll, codigo=CONTESTA))
        estacion.calificar_encuesta(cur, a, _d(c, ll, salida="acepta"))
        db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll, participante_id=a.participante_id,
                  datos={"causa": 16})
        estacion.interrumpir(cur, a, _d(c, ll, motivo_frecuente=motivo, observaciones="x"))
    pu = _puesto(cur, e)
    assert pu["salteos"] == [{"nombre": "Ana", "salteos": 2}] and pu["salteos_total"] == 2
    assert pu["liberados_por_sistema"] == 0
    i = {f["motivo"]: f for f in pu["interrumpidas"]}
    assert i["Cortó"]["casos"] == 2 and sum(f["casos"] for f in pu["interrumpidas"]) == 3
    assert i["Cortó"]["proporcion"]["numerador"] == 2 and i["Cortó"]["proporcion"]["denominador"] == 3
    # La sala del tablero lo trae y el Excel lo baja en tres hojas.
    hoy = db.uno(cur, "SELECT (now() AT TIME ZONE %s)::date AS d", (e["zona_horaria"],))["d"]
    import datetime as dt
    d = tablero.sala(cur, e["id"], hoy.isoformat(), hoy.isoformat())
    assert d["puesto"]["salteos_total"] == 2
    wb = _libro(tablero_excel.sala(d, dt.datetime.now(dt.timezone.utc))[0])
    assert [r["Llamadas"] for r in _filas(wb["Del caso a la llamada"])] == [h["llamadas"] for h in d["puesto"]["hueco"]]
    dev = _filas(wb["Devueltos a la cola"])
    assert dev[0] == {"Encuestador": "Ana", "Casos devueltos": 2} and dev[1]["Casos devueltos"] == 2
    assert sum(r["Casos"] for r in _filas(wb["Interrumpidas por motivo"])) == 3
