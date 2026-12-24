"""C19: desactivar usuarios y estudios
(specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md, sección C19).

Desactivar un usuario o pausar y cerrar un estudio ya existían; esto prueba las consecuencias: la
sesión se cierra con el mecanismo de C16, las reservas (hoy, las agendas personales) se liberan con
un hecho, nadie elige a un usuario desactivado y la historia no cambia.
"""
import json
import uuid

import pytest

from invoke import api, auth, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion, estudios, reportes, sesiones, usuarios

pytestmark = pytest.mark.usefixtures("dsn_base")


# ─────────────────────────── ayudas ───────────────────────────

def _admin(esc):
    return esc.usuario("Admin", roles=("administrador",))


def _datos(cur, u, **cambios) -> dict:
    f = db.uno(cur, "SELECT uid, email, nombre, roles, activo FROM invoke.usuario WHERE uid = %s", (u.uid,))
    return {**f, "roles": list(f["roles"]), **cambios}


def _desactivar(cur, u, admin) -> dict:
    return usuarios.guardar(cur, _datos(cur, u, activo=False), admin.uid)


def _reactivar(cur, u, admin) -> dict:
    return usuarios.guardar(cur, _datos(cur, u, activo=True), admin.uid)


def _asignar(cur, u, e) -> None:
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (e["id"], u.uid))


def _agenda_personal(esc, u, e, en_horas: float = 2.0) -> dict:
    """Un caso que el encuestador agendó para sí (la reserva: reservado_para)."""
    caso = esc.caso(e)
    desde = db.uno(esc.cur, "SELECT clock_timestamp() + make_interval(secs => %s) AS t", (en_horas * 3600,))["t"]
    esc.sesion(u, e)
    db.evento(esc.cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    esc.intento(u, caso, 4, 5, agenda={"desde": desde.isoformat(), "preservar_encuestador": True})
    assert esc.caso_estado(caso["id"])["reservado_para"] == u.participante_id
    return caso


def _llamada_conectada(cur, u, e, caso) -> str:
    """Una llamada del puesto, atendida y en curso."""
    ll = str(uuid.uuid4())
    db.evento(cur, "llamada_originada", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll,
              participante_id=u.participante_id, datos={"numero": caso["numero"], "modo": e["modo_discado"], "tipo": "encuesta"})
    db.evento(cur, "llamada_conectada", estudio_id=e["id"], caso_id=caso["id"], llamada_id=ll, participante_id=u.participante_id)
    return ll


def _eventos(cur, tipo: str, **donde) -> list[dict]:
    cond = "".join(f" AND {k} = %s" for k in donde)
    return db.todos(cur, f"SELECT * FROM invoke.evento WHERE tipo = %s{cond} ORDER BY id", (tipo, *donde.values()))


def _cierre(cur, u) -> dict | None:
    return db.uno(cur, """SELECT * FROM invoke.evento WHERE participante_id = %s AND tipo = 'sesion_finalizada'
                          ORDER BY id DESC LIMIT 1""", (u.participante_id,))


def _pedir(uid, metodo, ruta, cuerpo=None):
    r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo or b"null")


# ─────────────────────────── R19.1: desactivar cierra todo lo suyo ───────────────────────────

def test_r19_1_desactivar_en_llamada_corta_la_llamada_como_un_cierre_de_la_supervision(cur, esc):
    e, a, admin = esc.estudio(), esc.usuario("Ana"), _admin(esc)
    _asignar(cur, a, e)
    esc.sesion(a, e)
    caso = esc.caso(e)
    ll = _llamada_conectada(cur, a, e, caso)
    _desactivar(cur, a, admin)
    # La llamada se corta, el caso vuelve a la cola y el intento queda como el de una llamada cortada
    # por la supervisión (C16): sin clasificar, sin contar.
    assert db.uno(cur, "SELECT 1 AS x FROM invoke.comando_telefonia WHERE tipo = 'colgar' AND llamada_id = %s", (ll,))
    ce = esc.caso_estado(caso["id"])
    assert ce["asignado_a"] is None and ce["estado"] == "pendiente" and ce["intentos"] == 0
    lib = _eventos(cur, "caso_liberado", caso_id=caso["id"])[-1]
    assert lib["datos"]["motivo"] == "usuario_desactivado" and lib["autor"] == admin.uid
    f = _cierre(cur, a)
    assert f["datos"]["motivo"] == "desactivado" and f["autor"] == admin.uid
    assert f["datos"]["llamada_colgada"] == ll and f["datos"]["caso_devuelto"] == caso["id"]
    assert esc.estado(a)["estado"] == "desconectado"
    # El puesto canta: canal de audio colgado.
    assert db.uno(cur, """SELECT 1 AS x FROM invoke.comando_telefonia WHERE tipo = 'colgar' AND participante_id = %s
                          AND datos ->> 'canal' = %s""", (a.participante_id, f"canal-{a.participante_id}"))
    # Y ya no entra.
    with pytest.raises(ErrorHttp) as ex:
        auth.usuario_por_uid(a.uid)
    assert ex.value.estado == 403


def test_r19_1_todo_queda_como_eventos_con_quien_y_cuando(cur, esc):
    e, a, admin = esc.estudio(), esc.usuario("Ana"), _admin(esc)
    _asignar(cur, a, e)
    caso = _agenda_personal(esc, a, e)
    _desactivar(cur, a, admin)
    d = _eventos(cur, "usuario_desactivado", participante_id=a.participante_id)
    assert len(d) == 1 and d[0]["autor"] == admin.uid and d[0]["ocurrido_en"]
    assert d[0]["datos"]["uid"] == a.uid and d[0]["datos"]["reservas_liberadas"] == 1
    r = _eventos(cur, "reserva_liberada", caso_id=caso["id"])
    assert len(r) == 1 and r[0]["datos"]["motivo"] == "encuestador_desactivado"
    assert r[0]["participante_id"] == a.participante_id and r[0]["autor"] == admin.uid
    # Guardar sin cambiar el estado no deja otro hecho.
    usuarios.guardar(cur, _datos(cur, a, nombre="Ana María"), admin.uid)
    assert len(_eventos(cur, "usuario_desactivado", participante_id=a.participante_id)) == 1
    assert _eventos(cur, "usuario_reactivado", participante_id=a.participante_id) == []


def test_r19_1_se_liberan_las_reservas_y_reactivarlo_no_las_devuelve(cur, esc):
    e, otro_e = esc.estudio(), esc.estudio()
    a, admin = esc.usuario("Ana"), _admin(esc)
    _asignar(cur, a, e)
    _asignar(cur, a, otro_e)
    c1, c2 = _agenda_personal(esc, a, e), _agenda_personal(esc, a, otro_e)
    _desactivar(cur, a, admin)
    for c in (c1, c2):
        ce = esc.caso_estado(c["id"])
        # Queda como agenda general: con su ventana, para cualquiera.
        assert ce["reservado_para"] is None and ce["estado"] == "agendado" and ce["agenda_desde"] is not None
    _reactivar(cur, a, admin)
    assert _eventos(cur, "usuario_reactivado", participante_id=a.participante_id)[0]["autor"] == admin.uid
    assert all(esc.caso_estado(c["id"])["reservado_para"] is None for c in (c1, c2))
    # No se lo saca de sus estudios: reactivado, vuelve a ellos.
    assert {f["estudio_id"] for f in db.todos(cur, "SELECT estudio_id FROM invoke.estudio_usuario WHERE usuario_uid = %s",
                                              (a.uid,))} == {e["id"], otro_e["id"]}
    assert {x["id"] for x in estacion.estudios_disponibles(cur, a)} == {e["id"], otro_e["id"]}


def test_r19_1_la_reconstruccion_reproduce_las_liberaciones(cur, esc):
    e, a, admin = esc.estudio(), esc.usuario("Ana"), _admin(esc)
    _asignar(cur, a, e)
    caso = _agenda_personal(esc, a, e)
    _desactivar(cur, a, admin)
    antes = esc.caso_estado(caso["id"])
    cur.execute("SET ROLE postgres")
    try:
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso["id"],))
    finally:
        cur.execute("SET ROLE invoke_app")
    despues = esc.caso_estado(caso["id"])
    for k in ("estado", "reservado_para", "reserva_hasta", "reserva_origen", "agenda_desde", "agenda_hasta", "asignado_a", "intentos"):
        assert despues[k] == antes[k], k


def test_r19_1_la_base_valida_la_liberacion(cur, esc):
    e, a, b = esc.estudio(), esc.usuario("Ana"), esc.usuario("Bruno")
    _asignar(cur, a, e)
    caso = _agenda_personal(esc, a, e)
    with pytest.raises(Exception, match="no está reservado para ese participante"):
        with cur.connection.transaction():
            db.evento(cur, "reserva_liberada", caso_id=caso["id"], participante_id=b.participante_id, datos={"motivo": "supervisor"})
    with pytest.raises(Exception, match="motivo de liberación desconocido"):
        with cur.connection.transaction():
            db.evento(cur, "reserva_liberada", caso_id=caso["id"], participante_id=a.participante_id, datos={"motivo": "porque sí"})


def test_r19_1_desactivar_a_quien_no_esta_conectado_no_cierra_nada(cur, esc):
    a, admin = esc.usuario("Ana"), _admin(esc)
    _desactivar(cur, a, admin)
    assert _cierre(cur, a) is None
    assert len(_eventos(cur, "usuario_desactivado", participante_id=a.participante_id)) == 1
    # Un usuario sin puesto (un investigador) también deja el hecho.
    cur.execute("""INSERT INTO invoke.usuario (uid, email, nombre, roles)
                   VALUES ('uid-inv-c19', 'inv@equipos.test', 'Inv', ARRAY['investigador'])""")
    usuarios.guardar(cur, {"uid": "uid-inv-c19", "email": "inv@equipos.test", "nombre": "Inv",
                           "roles": ["investigador"], "activo": False}, admin.uid)
    f = db.uno(cur, "SELECT * FROM invoke.evento WHERE tipo = 'usuario_desactivado' AND datos ->> 'uid' = 'uid-inv-c19'")
    assert f["participante_id"] is None and f["autor"] == admin.uid


def test_r19_1_el_puesto_se_entera_y_no_vuelve_a_elegir_estudio(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    cur = esc.cur
    e, a, admin = esc.estudio(), esc.usuario("Ana"), _admin(esc)
    _asignar(cur, a, e)
    esc.sesion(a, e)
    st, _ = _pedir(admin.uid, "POST", "/api/usuarios", _datos(cur, a, activo=False))
    assert st == 200
    assert _cierre(cur, a)["datos"]["motivo"] == "desactivado"
    assert _pedir(a.uid, "GET", "/api/estacion/estudios")[0] == 403


# ─────────────────────────── R19.2: un desactivado no se elige ───────────────────────────

def test_r19_2_un_desactivado_no_se_asigna_a_un_estudio(cur, esc):
    e, a, b, admin = esc.estudio(), esc.usuario("Ana"), esc.usuario("Bruno"), _admin(esc)
    _asignar(cur, a, e)
    _desactivar(cur, a, admin)
    _desactivar(cur, b, admin)
    with pytest.raises(Exception, match="un usuario desactivado no se puede asignar a un estudio"):
        with cur.connection.transaction():
            _asignar(cur, b, e)
    with pytest.raises(ErrorHttp) as ex:
        estudios.asignar_encuestadores(cur, e["id"], [a.uid, b.uid], admin.uid)
    assert ex.value.estado == 409 and b.nombre in str(ex.value)
    # El que ya estaba asignado se queda (para cuando lo reactiven) aunque esté desactivado.
    c = esc.usuario("Carla")
    estudios.asignar_encuestadores(cur, e["id"], [a.uid, c.uid], admin.uid)
    asignados = {u["uid"]: u["activo"] for u in estudios.obtener(cur, e["id"])["encuestadores"]}
    assert asignados == {a.uid: False, c.uid: True}


def test_r19_2_sacar_a_alguien_del_estudio_libera_sus_reservas_de_ese_estudio(cur, esc):
    e, otro_e = esc.estudio(), esc.estudio()
    a, b, admin = esc.usuario("Ana"), esc.usuario("Bruno"), _admin(esc)
    for x in (e, otro_e):
        _asignar(cur, a, x)
    _asignar(cur, b, e)
    c1, c2 = _agenda_personal(esc, a, e), _agenda_personal(esc, a, otro_e)
    estudios.asignar_encuestadores(cur, e["id"], [b.uid], admin.uid)
    assert esc.caso_estado(c1["id"])["reservado_para"] is None
    r = _eventos(cur, "reserva_liberada", caso_id=c1["id"])
    assert r[0]["datos"]["motivo"] == "encuestador_fuera_del_estudio" and r[0]["autor"] == admin.uid
    assert esc.caso_estado(c2["id"])["reservado_para"] == a.participante_id, "la del otro estudio sigue"
    # Volver a guardar la misma asignación no toca a nadie.
    estudios.asignar_encuestadores(cur, e["id"], [b.uid], admin.uid)
    assert len(_eventos(cur, "reserva_liberada")) == 1


def test_r19_2_reportes_y_tablero_lo_siguen_mostrando(cur, esc):
    e, a, admin = esc.estudio(), esc.usuario("Ana"), _admin(esc)
    _asignar(cur, a, e)
    esc.sesion(a, e)
    caso = esc.caso(e)
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=a.participante_id)
    esc.intento(a, caso, 6)
    _desactivar(cur, a, admin)
    hasta = (db.uno(cur, "SELECT clock_timestamp() + interval '1 minute' AS t")["t"]).isoformat()
    filas = reportes.productividad(cur, e["id"], None, hasta)
    assert any(f["participante_id"] == a.participante_id and f["intentos"] == 1 for f in filas), filas
    assert any(u["uid"] == a.uid and not u["activo"] for u in usuarios.listar(cur)), "la lista los trae a todos; la pantalla filtra"


# ─────────────────────────── R19.3: pausar y cerrar estudios ───────────────────────────

def test_r19_3_pausar_saca_a_los_que_no_estan_en_llamada_y_no_corta_las_llamadas(cur, esc):
    e, admin = esc.estudio(), _admin(esc)
    libre, en_preview, en_llamada = esc.usuario("Libre"), esc.usuario("Preview"), esc.usuario("Llamada")
    for u in (libre, en_preview, en_llamada):
        _asignar(cur, u, e)
        esc.sesion(u, e)
    c_prev, c_llam = esc.caso(e), esc.caso(e)
    db.evento(cur, "caso_asignado", caso_id=c_prev["id"], participante_id=en_preview.participante_id)
    ll = _llamada_conectada(cur, en_llamada, e, c_llam)
    r = estudios.actualizar(cur, e["id"], {"estado": "pausado"}, admin.uid)
    assert r["estado"] == "pausado"
    assert any("1 encuestador en llamada" in a for a in r["avisos"])
    for u in (libre, en_preview):
        f = _cierre(cur, u)
        assert f["datos"]["motivo"] == "estudio_pausado" and f["autor"] == admin.uid
        assert esc.estado(u)["estado"] == "desconectado"
    # El caso en preview vuelve a la cola, sin intento.
    ce = esc.caso_estado(c_prev["id"])
    assert ce["asignado_a"] is None and ce["intentos"] == 0
    # La llamada en curso no se corta.
    assert esc.estado(en_llamada)["estado"] == "en_llamada"
    assert not db.uno(cur, "SELECT 1 AS x FROM invoke.comando_telefonia WHERE tipo = 'colgar' AND llamada_id = %s", (ll,))
    # Termina y se clasifica; recién ahí sale del estudio.
    db.evento(cur, "llamada_finalizada", caso_id=c_llam["id"], llamada_id=ll, participante_id=en_llamada.participante_id)
    assert estacion.cerrar_si_no_activo(cur, en_llamada) is None, "sin clasificar todavía no sale"
    estacion.finalizar(cur, en_llamada, {"caso_id": c_llam["id"], "llamada_id": ll, "disposicion_telefono": 6})
    assert esc.caso_estado(c_llam["id"])["intentos"] == 1, "el intento se clasificó como siempre"
    cierre = estacion.cerrar_si_no_activo(cur, en_llamada)
    assert cierre["motivo"] == "estudio_pausado" and cierre["sesion_id"]
    assert esc.estado(en_llamada)["estado"] == "desconectado"


def test_r19_3_al_clasificar_la_api_le_dice_al_puesto_que_salga(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    cur = esc.cur
    e, a, admin = esc.estudio(), esc.usuario("Ana"), _admin(esc)
    _asignar(cur, a, e)
    esc.sesion(a, e)
    caso = esc.caso(e)
    ll = _llamada_conectada(cur, a, e, caso)
    st, _ = _pedir(admin.uid, "PATCH", f"/api/estudios/{e['id']}", {"estado": "pausado"})
    assert st == 200 and esc.estado(a)["estado"] == "en_llamada"
    st, r = _pedir(a.uid, "POST", "/api/estacion/finalizar", {"caso_id": caso["id"], "llamada_id": ll, "disposicion_telefono": 6})
    assert st == 200 and r["sesion_cerrada"]["motivo"] == "estudio_pausado"
    # La elección de estudio dice por qué, y el estudio pausado no aparece.
    st, r = _pedir(a.uid, "GET", "/api/estacion/ultimo-cierre")
    assert r["cierre"]["motivo"] == "estudio_pausado"
    assert _pedir(a.uid, "GET", "/api/estacion/estudios")[1] == []


def test_r19_3_pedir_caso_en_un_estudio_pausado_saca_del_estudio(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    cur = esc.cur
    e, a = esc.estudio(), esc.usuario("Ana")
    _asignar(cur, a, e)
    esc.sesion(a, e)
    esc.caso(e)
    cur.execute("UPDATE invoke.estudio SET estado = 'cerrado', cerrado_en = now() WHERE id = %s", (e["id"],))  # sin pasar por la API
    st, r = _pedir(a.uid, "POST", "/api/estacion/siguiente")
    assert st == 200 and r["caso"] is None and r["sesion_cerrada"]["motivo"] == "estudio_cerrado"
    assert esc.estado(a)["estado"] == "desconectado"


def test_r19_3_la_escucha_de_la_consola_no_se_cierra(cur, esc):
    e, admin, sup = esc.estudio(), _admin(esc), esc.usuario("Sup", roles=("supervisor",))
    estacion.iniciar_sesion(cur, sup, e["id"], escucha=True)
    estudios.actualizar(cur, e["id"], {"estado": "pausado"}, admin.uid)
    assert esc.estado(sup)["estado"] != "desconectado"


def test_r19_3_pausar_conserva_las_reservas_y_cerrar_las_libera(cur, esc):
    e, a, admin = esc.estudio(), esc.usuario("Ana"), _admin(esc)
    _asignar(cur, a, e)
    caso = _agenda_personal(esc, a, e)
    estudios.actualizar(cur, e["id"], {"estado": "pausado"}, admin.uid)
    assert esc.caso_estado(caso["id"])["reservado_para"] == a.participante_id
    estudios.actualizar(cur, e["id"], {"estado": "activo"}, admin.uid)
    assert esc.caso_estado(caso["id"])["reservado_para"] == a.participante_id, "vuelve a valer"
    estudios.actualizar(cur, e["id"], {"estado": "cerrado"}, admin.uid)
    assert esc.caso_estado(caso["id"])["reservado_para"] is None
    r = _eventos(cur, "reserva_liberada", caso_id=caso["id"])
    assert len(r) == 1 and r[0]["datos"]["motivo"] == "caso_cerrado" and r[0]["autor"] == admin.uid


def test_r19_3_el_pacer_no_origina_en_un_estudio_pausado(cur, esc):
    e, admin = esc.estudio(modo_discado="power"), _admin(esc)
    for _ in range(3):
        esc.caso(e)
    estudios.actualizar(cur, e["id"], {"estado": "pausado"}, admin.uid)
    assert db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 3)", (e["id"],)) == []
    assert _eventos(cur, "llamada_originada", estudio_id=e["id"]) == []
    # Activo, sí: la diferencia es el estado.
    estudios.actualizar(cur, e["id"], {"estado": "activo"}, admin.uid)
    assert len(db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 3)", (e["id"],))) == 3


def test_r19_3_el_pacer_toma_el_estudio_antes_de_reservar(cur):
    """Una pausa que llega mientras el pacer reserva espera a que termine; el ciclo siguiente (cada
    PACER_INTERVALO_S, 2 s) ya ve el estudio pausado. Ninguna llamada sale después de la pausa."""
    d = db.uno(cur, """SELECT pg_get_functiondef('invoke.reservar_casos_pacer(bigint, integer)'::regprocedure) AS d,
                              prosecdef FROM pg_proc WHERE oid = 'invoke.reservar_casos_pacer(bigint, integer)'::regprocedure""")
    assert "FOR SHARE" in d["d"] and d["prosecdef"]


# ─────────────────────────── R19.4: la advertencia ───────────────────────────

def test_r19_4_la_advertencia_dice_que_se_cierra(cur, esc):
    e, admin = esc.estudio(nombre="Opinión Pública"), _admin(esc)
    a = esc.usuario("Ana")
    _asignar(cur, a, e)
    c1 = _agenda_personal(esc, a, e, en_horas=0.5)
    _agenda_personal(esc, a, e, en_horas=48)
    esc.sesion(a, e)
    _llamada_conectada(cur, a, e, esc.caso(e))
    c = usuarios.consecuencias(cur, a.uid)
    assert c["estado"] == "en_llamada" and c["reservas"] == 2
    assert c["texto"].startswith("Ana está en llamada en el estudio Opinión Pública")
    assert "van a quedar libres" in c["texto"]
    # «Para hoy» mira el fin de la exclusividad (reserva_hasta), no el inicio de la agenda: de noche, una agenda
    # en media hora puede terminar su reserva mañana.
    assert c["reservas_hoy"] == (1 if db.uno(cur, """SELECT (reserva_hasta AT TIME ZONE %s)::date
                                                       = (clock_timestamp() AT TIME ZONE %s)::date AS hoy
                                                     FROM invoke.caso_estado WHERE caso_id = %s""",
                                             (e["zona_horaria"], e["zona_horaria"], c1["id"]))["hoy"] else 0)
    # Nada que cerrar.
    b = esc.usuario("Bruno")
    assert usuarios.consecuencias(cur, b.uid)["texto"] == "Bruno no está conectado ni tiene agendas personales: no se cierra nada."


def test_texto_de_las_consecuencias():
    t = usuarios.texto_consecuencias
    assert t("Ana Pérez", {"estado": "en_llamada", "estudio": "X", "reservas": 4, "reservas_hoy": 4}) == (
        "Ana está en llamada en el estudio X: la llamada se corta y el caso vuelve a la cola y tiene 4 agendas "
        "personales para hoy que van a quedar libres para cualquier encuestador.")
    assert t("Ana", {"estado": "disponible", "estudio": "X", "caso_id": None, "reservas": 1, "reservas_hoy": 0}) == (
        "Ana está trabajando en el estudio X: se le cierra la sesión y tiene una agenda personal, "
        "que va a quedar libre para cualquier encuestador.")
    assert t("Ana", {"reservas": 3, "reservas_hoy": 1}) == (
        "Ana tiene 3 agendas personales, 1 para hoy, que van a quedar libres para cualquier encuestador.")
    assert t("Ana", {"estado": "preview", "estudio": "X", "caso_id": 7}) == (
        "Ana está trabajando en el estudio X: se le cierra la sesión y el caso que tiene abierto vuelve a la cola.")


def test_rutas_por_rol(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    a, admin, sup = esc.usuario("Ana"), _admin(esc), esc.usuario("Sup", roles=("supervisor",))
    assert _pedir(sup.uid, "GET", f"/api/usuarios/{a.uid}/consecuencias")[0] == 403
    st, r = _pedir(admin.uid, "GET", f"/api/usuarios/{a.uid}/consecuencias")
    assert st == 200 and r["texto"]
    assert _pedir(admin.uid, "GET", "/api/usuarios/nadie/consecuencias")[0] == 404


def test_cierre_ajeno_para_los_motivos_nuevos():
    for m in ("desactivado", "estudio_pausado", "estudio_cerrado"):
        assert m in sesiones.AJENOS
    assert sesiones.POR_ESTADO == {"pausado": "estudio_pausado", "cerrado": "estudio_cerrado"}
