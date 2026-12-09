"""C18a: reservas de casos, vencimiento y prioridad del asignador (R18.1 a R18.3 de
specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).

Una reserva es un caso guardado para un encuestador: nace de su agenda personal («Que la retome
yo») o de una asignación del supervisor (C18b), es exclusiva hasta el cierre del día de operación
en que vence la ventana, y le llega antes que cualquier agenda general.
"""
import datetime as dt
import os
import uuid

import psycopg
import pytest

from invoke import db
from invoke.servicios import estacion

pytestmark = pytest.mark.usefixtures("dsn_base")

NO_CONTESTA, CONTESTA, NO_VOLVER = 6, 4, 5
AGENDADA = 5


# ─────────────────────────── ayudas ───────────────────────────

def _estudio_al_mediodia(esc, **params):
    """Un estudio cuya hora local es cerca del mediodía, sea la hora que sea al correr el test: las
    ventanas de unas horas atrás o adelante caen en el mismo día de operación."""
    off = 12 - dt.datetime.now(dt.timezone.utc).hour
    tz = "Etc/GMT" if off == 0 else f"Etc/GMT{'-' if off > 0 else '+'}{abs(off)}"
    return esc.estudio(zona_horaria=tz, **params)


def _t(cur, minutos: float):
    return db.uno(cur, "SELECT clock_timestamp() + make_interval(secs => %s) AS t", (minutos * 60,))["t"]


def _en_sesion(esc, u, e):
    pe = esc.estado(u)
    if pe["estado"] == "desconectado" or pe.get("estudio_id") != e["id"]:
        esc.sesion(u, e)


def _agendar(esc, u, e, desde_min: float, hasta_min: float, preservar=True, caso=None) -> dict:
    """El encuestador atiende el caso y lo agenda (para sí, o para cualquiera)."""
    caso = caso or esc.caso(e)
    _en_sesion(esc, u, e)
    if esc.caso_estado(caso["id"])["asignado_a"] != u.participante_id:
        db.evento(esc.cur, "caso_asignado", caso_id=caso["id"], participante_id=u.participante_id)
    esc.intento(u, caso, CONTESTA, AGENDADA, agenda={"desde": _t(esc.cur, desde_min).isoformat(),
                                                     "hasta": _t(esc.cur, hasta_min).isoformat(),
                                                     "preservar_encuestador": preservar})
    return caso


def _pedir(esc, u, e):
    _en_sesion(esc, u, e)
    return estacion.siguiente_caso(esc.cur, u)


def _paso(cur, caso_id):
    return db.uno(cur, """SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_asignado'
                          ORDER BY id DESC LIMIT 1""", (caso_id,))["datos"]["paso"]


def _eventos(cur, tipo, caso_id):
    return db.todos(cur, "SELECT * FROM invoke.evento WHERE tipo = %s AND caso_id = %s ORDER BY id", (tipo, caso_id))


def _cierre(cur, e, t):
    return db.uno(cur, "SELECT invoke.cierre_de_operacion(%s, %s) AS c", (e["id"], t))["c"]


def _cerrar(esc, u, caso):
    """El encuestador termina el caso (5, no volver a llamar: final)."""
    esc.intento(u, caso, NO_VOLVER)


def _falla(cur, patron, fn):
    with pytest.raises(psycopg.Error, match=patron):
        with cur.connection.transaction():
            fn()


# ─────────────────────────── R18.1: la reserva es un hecho ───────────────────────────

def test_r18_1_agendar_para_mi_es_una_reserva_con_origen_y_autor(cur, esc):
    e, a = _estudio_al_mediodia(esc), esc.usuario("Ana")
    caso = _agendar(esc, a, e, -5, 25)
    ce = esc.caso_estado(caso["id"])
    assert (ce["reservado_para"], ce["reserva_origen"]) == (a.participante_id, "agenda_propia")
    assert ce["reserva_hasta"] == _cierre(cur, e, ce["agenda_hasta"])
    assert ce["agenda_participante"] is None, "la agenda personal vieja ya no se usa"
    (r,) = _eventos(cur, "caso_reservado", caso["id"])
    assert r["participante_id"] == a.participante_id and r["datos"]["origen"] == "agenda_propia"
    assert dt.datetime.fromisoformat(r["datos"]["hasta"]) == ce["reserva_hasta"]


def test_r18_1_un_caso_reservado_para_ana_no_le_llega_a_bruno(cur, esc):
    e, a, b = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno")
    caso = _agendar(esc, a, e, -5, 25)
    assert _pedir(esc, b, e) is None, "es el único caso y es de Ana"
    assert _pedir(esc, a, e)["id"] == caso["id"]
    assert _paso(cur, caso["id"]) == 4, "soft (C23): reservada para mí, en su ventana"


def test_r18_1_tampoco_en_power(cur, esc):
    e, a, b = _estudio_al_mediodia(esc, modo_discado="power"), esc.usuario("Ana"), esc.usuario("Bruno")
    caso = _agendar(esc, a, e, -5, 25)
    otro = esc.caso(e)
    llamadas = db.todos(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 5)", (e["id"],))
    assert [x["caso_id"] for x in llamadas] == [otro["id"]], "el pacer no disca el reservado"
    assert _pedir(esc, b, e) is None
    assert _pedir(esc, a, e)["id"] == caso["id"], "a Ana le llega en preview, como las agendas"


def test_r18_1_ni_a_mano(cur, esc):
    e, a, b = _estudio_al_mediodia(esc, modo_discado="manual"), esc.usuario("Ana"), esc.usuario("Bruno")
    caso = _agendar(esc, a, e, -5, 25)
    _en_sesion(esc, b, e)
    _falla(cur, "reservado para otro", lambda: db.evento(cur, "caso_asignado", caso_id=caso["id"],
                                                         participante_id=b.participante_id))
    for pid in (b.participante_id, None):
        _falla(cur, "reservado para otro", lambda: db.evento(
            cur, "llamada_originada", caso_id=caso["id"], llamada_id=str(uuid.uuid4()), participante_id=pid,
            datos={"numero": caso["numero"], "modo": "manual", "tipo": "encuesta"}))
    with pytest.raises(Exception, match="no está asignado a vos"):
        with cur.connection.transaction():
            estacion.llamar(cur, b, {"caso_id": caso["id"], "telefono_id": caso["telefono_id"]})


def test_r18_1_reasignar_es_liberar_y_volver_a_reservar(cur, esc):
    e, a, b, sup = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno"), esc.usuario("Sup", ("supervisor",))
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s)", (e["id"], b.uid))
    caso = _agendar(esc, a, e, -5, 25)
    hasta = _cierre(cur, e, _t(cur, 0))

    def reservar_para_bruno():
        db.evento(cur, "caso_reservado", caso_id=caso["id"], participante_id=b.participante_id, autor=sup.uid,
                  datos={"origen": "supervisor", "hasta": hasta.isoformat()})

    _falla(cur, "ya está reservado para Ana", reservar_para_bruno)
    db.evento(cur, "reserva_liberada", caso_id=caso["id"], participante_id=a.participante_id, autor=sup.uid,
              datos={"motivo": "supervisor"})
    reservar_para_bruno()
    ce = esc.caso_estado(caso["id"])
    assert (ce["reservado_para"], ce["reserva_origen"], ce["reserva_hasta"]) == (b.participante_id, "supervisor", hasta)
    assert _pedir(esc, a, e) is None and _pedir(esc, b, e)["id"] == caso["id"]


def test_r18_1_la_base_valida_la_reserva(cur, esc):
    e, a, b, c = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno"), esc.usuario("Carla")
    sup = esc.usuario("Sup", ("supervisor",))
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s), (%s, %s)", (e["id"], a.uid, e["id"], c.uid))
    caso = esc.caso(e)
    hasta = _cierre(cur, e, _t(cur, 0)).isoformat()

    def reservar(pid, autor=sup.uid, **datos):
        return lambda: db.evento(cur, "caso_reservado", caso_id=caso["id"], participante_id=pid, autor=autor,
                                 datos={"origen": "supervisor", "hasta": hasta, **datos})

    _falla(cur, "origen de reserva desconocido", reservar(a.participante_id, origen="porque sí"))
    _falla(cur, "lleva autor", reservar(a.participante_id, autor=None))
    _falla(cur, "activo asignado al estudio", reservar(b.participante_id))
    _en_sesion(esc, c, e)
    db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=c.participante_id)
    _falla(cur, "lo tiene abierto Carla", reservar(a.participante_id))


def test_r18_1_un_no_contesta_no_pierde_la_reserva(cur, esc):
    e, a, b = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno")
    caso = _agendar(esc, a, e, -5, 25)
    assert _pedir(esc, a, e)["id"] == caso["id"]
    esc.intento(a, caso, NO_CONTESTA)
    assert esc.caso_estado(caso["id"])["reservado_para"] == a.participante_id
    assert _pedir(esc, b, e) is None


def test_r18_1_cerrar_el_caso_libera_la_reserva(cur, esc):
    e, a = _estudio_al_mediodia(esc), esc.usuario("Ana")
    caso = _agendar(esc, a, e, -5, 25)
    assert _pedir(esc, a, e)["id"] == caso["id"]
    _cerrar(esc, a, caso)
    ce = esc.caso_estado(caso["id"])
    assert ce["estado"] == "cerrado" and ce["reservado_para"] is None
    (r,) = _eventos(cur, "reserva_liberada", caso["id"])
    assert r["datos"]["motivo"] == "caso_cerrado"


def test_r18_1_reagendar_para_cualquiera_libera_la_reserva(cur, esc):
    e, a, b = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno")
    caso = _agendar(esc, a, e, -5, 25)
    assert _pedir(esc, a, e)["id"] == caso["id"]
    _agendar(esc, a, e, -5, 25, preservar=False, caso=caso)
    ce = esc.caso_estado(caso["id"])
    assert ce["estado"] == "agendado" and ce["reservado_para"] is None
    assert [r["datos"]["motivo"] for r in _eventos(cur, "reserva_liberada", caso["id"])] == ["agenda_general"]
    assert _pedir(esc, b, e)["id"] == caso["id"], "ahora es una agenda general"


def test_r18_1_la_reconstruccion_reproduce_las_reservas(cur, esc):
    e, a, b = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno")
    reservado = _agendar(esc, a, e, -5, 25)
    _pedir(esc, a, e)
    esc.intento(a, reservado, NO_CONTESTA)
    liberado = _agendar(esc, a, e, -5, 25)
    _pedir(esc, a, e)
    _agendar(esc, a, e, -5, 25, preservar=False, caso=liberado)
    cerrado = _agendar(esc, a, e, -5, 25)
    _pedir(esc, a, e)
    _cerrar(esc, a, cerrado)
    claves = ("estado", "reservado_para", "reserva_hasta", "reserva_origen", "agenda_desde", "agenda_hasta",
              "agenda_participante", "asignado_a", "intentos", "disponible_desde")
    for caso in (reservado, liberado, cerrado):
        antes = esc.caso_estado(caso["id"])
        cur.execute("SET ROLE postgres")
        try:
            cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (caso["id"],))
        finally:
            cur.execute("SET ROLE invoke_app")
        despues = esc.caso_estado(caso["id"])
        assert {k: despues[k] for k in claves} == {k: antes[k] for k in claves}


def test_r18_1_las_agendas_personales_que_ya_existian_se_migran():
    """Una base en 0022 con agendas personales (de un usuario activo y de uno ya desactivado) y una
    general: la 0023 convierte las personales en reservas sin perder ninguna."""
    from migrar import migraciones
    from psycopg.rows import dict_row

    from tests.conftest import Escenario

    admin = os.environ["INVOKE_TEST_DSN"]
    nombre = f"invoke_c18_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre
    try:
        todas = migraciones()
        m23 = next(r for r in todas if r.name.startswith("0023"))
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in todas:
                if r.name < m23.name:
                    c.execute(r.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            c.execute("SET ROLE invoke_app")
            db.usar_conexion(c)
            # El Python de hoy sobre una base en 0022: el aviso de cuota llena es de la 0026.
            aviso, estacion._aviso_cuota_llena = estacion._aviso_cuota_llena, lambda cur, caso_id: None
            try:
                with c.cursor() as cur:
                    esc = Escenario(cur)
                    e = _estudio_al_mediodia(esc)
                    a, inactivo, b = esc.usuario("Ana"), esc.usuario("Inés"), esc.usuario("Bruno")
                    planes = {}
                    for quien, preservar, desde, hasta in ((a, True, -5, 25), (a, True, 120, 150),
                                                          (inactivo, True, -5, 25), (b, False, -5, 25)):
                        caso = esc.caso(e)
                        esc.sesion(quien, e)
                        db.evento(cur, "caso_asignado", caso_id=caso["id"], participante_id=quien.participante_id)
                        esc.intento(quien, caso, CONTESTA, AGENDADA, agenda={
                            "desde": _t(cur, desde).isoformat(), "hasta": _t(cur, hasta).isoformat(),
                            "preservar_encuestador": preservar})
                        planes[caso["id"]] = (quien, preservar)
                    estacion.cerrar_sesion(cur, inactivo)
                    cur.execute("SET ROLE postgres")
                    # Desactivado antes de la 0022: su agenda personal quedó sin liberar.
                    cur.execute("ALTER TABLE invoke.usuario DISABLE TRIGGER usuario_activo")
                    cur.execute("UPDATE invoke.usuario SET activo = false WHERE uid = %s", (inactivo.uid,))
                    cur.execute("ALTER TABLE invoke.usuario ENABLE TRIGGER usuario_activo")
                    antes = {f["caso_id"]: f for f in cur.execute(
                        "SELECT * FROM invoke.caso_estado WHERE estudio_id = %s", (e["id"],)).fetchall()}
                c.commit()
            finally:
                db.usar_conexion(None)
                estacion._aviso_cuota_llena = aviso
        assert sum(1 for f in antes.values() if f["agenda_participante"]) == 3
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(m23.read_text(encoding="utf-8"))
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            despues = {f["caso_id"]: f for f in c.execute(
                "SELECT * FROM invoke.caso_estado WHERE estudio_id = %s", (e["id"],)).fetchall()}
            reservas = c.execute("SELECT * FROM invoke.evento WHERE tipo = 'caso_reservado' ORDER BY id").fetchall()
            liberadas = c.execute("SELECT * FROM invoke.evento WHERE tipo = 'reserva_liberada' ORDER BY id").fetchall()
            for caso_id, (quien, preservar) in planes.items():
                f = despues[caso_id]
                assert f["agenda_participante"] is None
                assert (f["agenda_desde"], f["agenda_hasta"], f["estado"]) == \
                    (antes[caso_id]["agenda_desde"], antes[caso_id]["agenda_hasta"], "agendado")
                if preservar and quien is a:
                    assert (f["reservado_para"], f["reserva_origen"]) == (a.participante_id, "agenda_propia")
                    assert f["reserva_hasta"] == c.execute("SELECT invoke.cierre_de_operacion(%s, %s) AS t",
                                                           (e["id"], f["agenda_hasta"])).fetchone()["t"]
                else:
                    assert f["reservado_para"] is None
        assert len(reservas) == 3 and all(r["datos"]["migrada"] and r["autor"] == "migracion-0023" for r in reservas)
        assert [(r["participante_id"], r["datos"]["motivo"]) for r in liberadas] == \
            [(inactivo.participante_id, "encuestador_desactivado")]
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')


# ─────────────────────────── R18.2: vencimiento ───────────────────────────

@pytest.mark.parametrize("local, cierre", [
    ("2026-03-10 15:30", "2026-03-10 21:00"),   # la agenda de 15:00 a 15:30 vale hasta el cierre de ese día
    ("2026-03-10 21:00", "2026-03-10 21:00"),
    ("2026-03-10 22:00", "2026-03-11 21:00"),   # pasado el cierre, el del día siguiente
    ("2026-03-10 08:00", "2026-03-10 21:00"),
])
def test_r18_2_el_cierre_es_el_fin_de_la_ultima_franja(cur, esc, local, cierre):
    e = esc.estudio(franjas=(("manana", "09:00", "16:30"), ("tarde", "16:30", "21:00")))
    r = db.uno(cur, """SELECT invoke.cierre_de_operacion(%s, (%s::timestamp AT TIME ZONE 'America/Montevideo'))
                              = (%s::timestamp AT TIME ZONE 'America/Montevideo') AS ok""", (e["id"], local, cierre))
    assert r["ok"]


def test_r18_2_sin_franjas_el_cierre_es_la_medianoche(cur, esc):
    e = esc.estudio(franjas=())
    r = db.uno(cur, """SELECT invoke.cierre_de_operacion(%s, ('2026-03-10 15:30'::timestamp AT TIME ZONE 'America/Montevideo'))
                              = ('2026-03-11 00:00'::timestamp AT TIME ZONE 'America/Montevideo') AS ok""", (e["id"],))
    assert r["ok"]


def test_r18_2_pasada_la_ventana_sigue_siendo_exclusiva_hasta_el_cierre(cur, esc):
    """La agenda de Ana era de hace tres horas: hasta el cierre del día sigue siendo de ella."""
    e, a, b = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno")
    caso = _agendar(esc, a, e, -180, -150)
    ce = esc.caso_estado(caso["id"])
    assert ce["reserva_hasta"] == _cierre(cur, e, ce["agenda_hasta"]) > _t(cur, 0)
    assert _pedir(esc, b, e) is None
    assert _pedir(esc, a, e)["id"] == caso["id"] and _paso(cur, caso["id"]) == 5


def test_r18_2_al_dia_siguiente_la_atiende_cualquiera(cur, esc):
    e, a, b = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno")
    caso = _agendar(esc, a, e, -27 * 60, -26.5 * 60)
    venc = esc.caso_estado(caso["id"])["reserva_hasta"]
    assert venc < _t(cur, 0)
    assert _pedir(esc, b, e)["id"] == caso["id"]
    assert _paso(cur, caso["id"]) == 7, "como agenda general vencida, en el pool"
    (r,) = _eventos(cur, "reserva_liberada", caso["id"])
    assert (r["participante_id"], r["autor"], r["datos"]["motivo"]) == (a.participante_id, "sistema", "vencida")
    assert dt.datetime.fromisoformat(r["datos"]["vencio_en"]) == venc


def test_r18_2_el_pacer_vence_las_reservas_de_todos_los_estudios(cur, esc):
    e1, e2, a = _estudio_al_mediodia(esc), _estudio_al_mediodia(esc), esc.usuario("Ana")
    vencida1 = _agendar(esc, a, e1, -27 * 60, -26.5 * 60)
    vencida2 = _agendar(esc, a, e2, -27 * 60, -26.5 * 60)
    vigente = _agendar(esc, a, e2, -5, 25)
    assert db.uno(cur, "SELECT invoke.vencer_reservas(NULL) AS n")["n"] == 2
    assert esc.caso_estado(vencida1["id"])["reservado_para"] is None
    assert esc.caso_estado(vencida2["id"])["reservado_para"] is None
    assert esc.caso_estado(vigente["id"])["reservado_para"] == a.participante_id
    assert db.uno(cur, "SELECT invoke.vencer_reservas(NULL) AS n")["n"] == 0


def test_r18_2_una_reserva_del_supervisor_sin_horario_dura_hasta_el_cierre(cur, esc):
    e, a, b, sup = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno"), esc.usuario("Sup", ("supervisor",))
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s)", (e["id"], a.uid))
    caso = esc.caso(e)
    hasta = _cierre(cur, e, _t(cur, 0))
    assert hasta.astimezone(dt.timezone.utc).date() in (dt.date.today(), dt.date.today() + dt.timedelta(days=1))
    db.evento(cur, "caso_reservado", caso_id=caso["id"], participante_id=a.participante_id, autor=sup.uid,
              datos={"origen": "supervisor", "hasta": hasta.isoformat()})
    assert _pedir(esc, b, e) is None
    assert _pedir(esc, a, e)["id"] == caso["id"] and _paso(cur, caso["id"]) == 2


# ─────────────────────────── R18.3: prioridad ───────────────────────────

def test_r18_3_mi_reserva_le_gana_a_una_agenda_general_para_ahora(cur, esc):
    """Una reserva mía cuya ventana fue hace dos horas (fuera de la ventana, del mismo día) gana
    sobre una agenda general para ahora: toda reserva personal va antes que toda agenda general."""
    e, a, b = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno")
    mia = _agendar(esc, a, e, -120, -90)
    general = _agendar(esc, b, e, -5, 10, preservar=False)
    assert _pedir(esc, a, e)["id"] == mia["id"]
    assert _paso(cur, mia["id"]) == 5
    assert _pedir(esc, b, e)["id"] == general["id"] and _paso(cur, general["id"]) == 6


def test_r18_3_una_reserva_que_todavia_no_empezo_no_llega_antes_de_tiempo(cur, esc):
    e, a = _estudio_al_mediodia(esc), esc.usuario("Ana")
    futura = _agendar(esc, a, e, 120, 150)
    assert _pedir(esc, a, e) is None, "aunque no haya nada antes que ella"
    general = _agendar(esc, a, e, -5, 10, preservar=False)
    assert _pedir(esc, a, e)["id"] == general["id"]
    assert esc.caso_estado(futura["id"])["asignado_a"] is None


def test_r18_3_el_orden_completo(cur, esc):
    e, a, b = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno")
    pool = esc.caso(e)
    # Todas soft: el orden de C18, con los números de paso de C23 y sin el margen de ±30 minutos
    # (P-C23): entre dos generales en su ventana, la que empezó antes.
    ancha = _agendar(esc, b, e, -120, 120, preservar=False)      # 6: general, en su ventana, la más temprana
    cercana = _agendar(esc, b, e, -10, 10, preservar=False)      # 6: general, en su ventana
    pasada = _agendar(esc, a, e, -120, -90)                      # 5: mía, fuera de la ventana
    ahora = _agendar(esc, a, e, -5, 120)                         # 4: mía, en la ventana
    _agendar(esc, b, e, -5, 120)                                 # de Bruno: a Ana no le llega
    vistos = []
    for _ in range(5):
        caso = _pedir(esc, a, e)
        vistos.append((caso["id"], _paso(cur, caso["id"])))
        _cerrar(esc, a, {"id": caso["id"], "telefono_id": caso["telefonos"][0]["id"]})
    assert vistos == [(ahora["id"], 4), (pasada["id"], 5), (ancha["id"], 6), (cercana["id"], 6), (pool["id"], 7)]
    assert _pedir(esc, a, e) is None


def test_r18_3_ignorar_agendados_no_ignora_las_reservas(cur, esc):
    e, a, b = _estudio_al_mediodia(esc), esc.usuario("Ana"), esc.usuario("Bruno")
    mia = _agendar(esc, a, e, -5, 25)
    _agendar(esc, b, e, -5, 25, preservar=False)
    cur.execute("SET ROLE postgres")
    cur.execute("UPDATE invoke.estudio SET ignorar_agendados = true WHERE id = %s", (e["id"],))
    cur.execute("SET ROLE invoke_app")
    assert _pedir(esc, a, e)["id"] == mia["id"]
    _cerrar(esc, a, mia)
    assert _pedir(esc, a, e) is None, "la agenda general se ignora, como antes"


def test_r18_3_la_funcion_es_de_una_migracion_nueva():
    from migrar import migraciones

    nombres = [r.name for r in migraciones() if "FUNCTION invoke.asignar_caso" in r.read_text(encoding="utf-8")]
    assert {n[:4] for n in nombres} >= {"0023", "0024"}, "0023 la reescribe (reservas) y 0024 la ajusta (C18b)"
    assert not any(n < "0023" for n in nombres[-2:])


def test_r18_2_el_pacer_las_vence_en_su_vuelta_de_cierres(monkeypatch, conn, esc):
    from services.pacer import main as pacer
    from invoke.servicios import sesiones

    e, a = _estudio_al_mediodia(esc), esc.usuario("Ana")
    vencida = _agendar(esc, a, e, -27 * 60, -26.5 * 60)
    monkeypatch.setattr(sesiones, "cerrar_vencidas", lambda *_: [])
    pacer.cierres(pacer.config())
    assert esc.caso_estado(vencida["id"])["reservado_para"] is None
    assert [r["datos"]["motivo"] for r in _eventos(esc.cur, "reserva_liberada", vencida["id"])] == ["vencida"]
