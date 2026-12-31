"""C91 a C99: editor, exportación, suplentes e inactividad
(specs/INVOKE 2 — C91 a C99 editor, exportación, suplentes e inactividad.md).

Un test por criterio de aceptación, con el nombre que prescribe la spec, en la sección de su pedido. Lo
que comparten los pedidos (la migración 0043: columnas, el control de las cuotas y los tres tipos de
evento nuevos) tiene su propia sección al principio.
"""
import copy
import pathlib
import re

import psycopg
import pytest

from invoke import db
from invoke.enrutador import ErrorHttp
from invoke.servicios import cuotas
from tests.datos import CUESTIONARIO_MINIMO

RAIZ = pathlib.Path(__file__).resolve().parent.parent
MIGRACION_0043 = RAIZ / "db" / "migrations" / "0043_columnas_y_tipos_de_evento.sql"
TIPOS_NUEVOS = {"inactividad_iniciada", "inactividad_terminada", "suplente_activado"}


# ─────────────────────────── la base compartida (0043) ───────────────────────────

def _rechaza(cur, sql, params=(), error=psycopg.errors.CheckViolation):
    with pytest.raises(error):
        with cur.connection.transaction():
            cur.execute(sql, params)


def _publicar(cur, estudio_id, definicion):
    """Una versión nueva del cuestionario, tal cual (la base no valida la definición: lo hace la API)."""
    cur.execute("""INSERT INTO invoke.cuestionario (estudio_id, version, definicion, publicado_en)
                   SELECT %s, max(version) + 1, %s, now() FROM invoke.cuestionario WHERE estudio_id = %s""",
                (estudio_id, db.Jsonb(definicion), estudio_id))


def _con_pregunta(**pregunta):
    d = copy.deepcopy(CUESTIONARIO_MINIMO)
    d["bloques"][0]["pantallas"][1]["preguntas"].append({"texto": "x", **pregunta})
    return d


def _cond(var, valor="1"):
    return {"op": "==", "args": [{"var": var}, valor]}


@pytest.mark.usefixtures("dsn_base")
def test_base_columnas_nuevas_con_sus_valores_por_omision(cur, esc):
    e = esc.estudio()
    est = db.uno(cur, "SELECT modo_suplentes, tolerancia_inactividad_min FROM invoke.estudio WHERE id = %s", (e["id"],))
    assert est == {"modo_suplentes": "uno_a_uno", "tolerancia_inactividad_min": 5}      # R93.1, R99.1
    assert db.uno(cur, "SELECT de_suplentes FROM invoke.guia WHERE id = %s", (e["guia_id"],))["de_suplentes"] is False
    u = esc.usuario()
    esc.sesion(u, e)
    pe = esc.estado(u)
    assert pe["inactivo_desde"] is None and pe["inactivo_caso"] is None


@pytest.mark.usefixtures("dsn_base")
def test_base_el_modo_y_la_tolerancia_tienen_su_rango(cur, esc):
    e = esc.estudio()
    for modo in ("cuota", "libre", "uno_a_uno"):
        cur.execute("UPDATE invoke.estudio SET modo_suplentes = %s WHERE id = %s", (modo, e["id"]))
    _rechaza(cur, "UPDATE invoke.estudio SET modo_suplentes = 'por_cuota' WHERE id = %s", (e["id"],))
    _rechaza(cur, "UPDATE invoke.estudio SET modo_suplentes = NULL WHERE id = %s", (e["id"],),
             psycopg.errors.NotNullViolation)
    for minutos in (1, 60):
        cur.execute("UPDATE invoke.estudio SET tolerancia_inactividad_min = %s WHERE id = %s", (minutos, e["id"]))
    for minutos in (0, 61):
        _rechaza(cur, "UPDATE invoke.estudio SET tolerancia_inactividad_min = %s WHERE id = %s", (minutos, e["id"]))
    cur.execute("UPDATE invoke.guia SET de_suplentes = true WHERE id = %s", (e["guia_id"],))


@pytest.mark.usefixtures("dsn_base")
def test_base_el_tramo_inactivo_es_proyeccion(cur, esc):
    """La aplicación no lo escribe (regla 5), y desde y caso van juntos."""
    e = esc.estudio()
    u = esc.usuario()
    esc.sesion(u, e)
    c = esc.caso(e)
    _rechaza(cur, "UPDATE invoke.participante_estado SET inactivo_desde = now(), inactivo_caso = %s WHERE participante_id = %s",
             (c["id"], u.participante_id), psycopg.errors.InsufficientPrivilege)
    cur.execute("RESET ROLE")
    try:
        _rechaza(cur, "UPDATE invoke.participante_estado SET inactivo_desde = now() WHERE participante_id = %s",
                 (u.participante_id,))
        _rechaza(cur, "UPDATE invoke.participante_estado SET inactivo_caso = %s WHERE participante_id = %s",
                 (c["id"], u.participante_id))
        _rechaza(cur, "UPDATE invoke.participante_estado SET inactivo_desde = now(), inactivo_caso = -1 WHERE participante_id = %s",
                 (u.participante_id,), psycopg.errors.ForeignKeyViolation)
        cur.execute("UPDATE invoke.participante_estado SET inactivo_desde = now(), inactivo_caso = %s WHERE participante_id = %s",
                    (c["id"], u.participante_id))
    finally:
        cur.execute("SET ROLE invoke_app")


def _tipos_del_check(cur) -> tuple[set[str], bool]:
    r = db.uno(cur, """SELECT pg_get_constraintdef(oid) AS d, convalidated FROM pg_constraint
                        WHERE conrelid = 'invoke.evento'::regclass AND conname = 'evento_tipo_check'""")
    return set(re.findall(r"'([a-z_]+)'::text", r["d"])), r["convalidated"]


@pytest.mark.usefixtures("dsn_base")
def test_base_tres_tipos_de_evento_nuevos_sin_perder_ninguno(cur, esc):
    tipos, validada = _tipos_del_check(cur)
    previa = (RAIZ / "db" / "migrations" / "0036_lista_negra_reportada.sql").read_text()
    lista_0036 = re.search(r"ADD CONSTRAINT evento_tipo_check CHECK \(tipo IN \((.*?)\)\);", previa, re.S).group(1)
    # Inclusión, no igualdad: una migración posterior (0046, C101) suma tipos sin sacar ninguno.
    assert tipos >= set(re.findall(r"'([a-z_]+)'", lista_0036)) | TIPOS_NUEVOS
    assert validada is False, "NOT VALID: el VALIDATE CONSTRAINT es un paso aparte de la guía"
    e = esc.estudio()
    _rechaza(cur, "INSERT INTO invoke.evento (tipo, estudio_id, autor) VALUES ('inactividad_inventada', %s, 'sistema')", (e["id"],))


@pytest.mark.usefixtures("dsn_base")
def test_base_validar_el_check_no_encuentra_nada_viejo(cur):
    """El paso de la guía (VALIDATE CONSTRAINT) pasa sobre lo que ya hay: ningún evento viejo queda afuera."""
    cur.execute("RESET ROLE")
    try:
        with cur.connection.transaction():
            cur.execute("ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check")
            assert _tipos_del_check(cur)[1] is True
            raise psycopg.Rollback()
    finally:
        cur.execute("SET ROLE invoke_app")
    assert _tipos_del_check(cur)[1] is False


def _sentencias(ruta):
    """Las sentencias de una migración, con el bloque DO de los candados como una sola."""
    sql = re.sub(r"--[^\n]*", "", ruta.read_text())
    bloques = re.findall(r"DO \$\$.*?\$\$", sql, flags=re.S)
    sql = re.sub(r"DO \$\$.*?\$\$", "DO_CANDADOS", sql, flags=re.S)
    return [x.strip() for x in sql.split(";") if x.strip()], bloques


def test_base_la_migracion_no_espera_el_lock_y_el_check_va_al_final():
    sentencias, bloques = _sentencias(MIGRACION_0043)
    assert sentencias[0] == "SET LOCAL lock_timeout = '5s'"
    # Los candados, antes que cualquier otra cosa y evento primero (DI-211): el orden de la sala.
    assert sentencias[1] == "DO_CANDADOS" and len(bloques) == 1
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks[0] == ("invoke.evento", "ACCESS EXCLUSIVE", "")
    assert all(nowait for _, _, nowait in locks[1:]), "solo evento espera: el resto con NOWAIT"
    assert "EXCEPTION WHEN lock_not_available" in bloques[0]
    assert sentencias[-2] == "ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check"
    assert sentencias[-1].startswith("ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check")
    assert sentencias[-1].endswith("NOT VALID")
    assert sum("invoke.evento" in x for x in sentencias) == 2, "la única que toca invoke.evento es el CHECK"
    assert not re.search(r"\bVALIDATE\b|\bGRANT\b", "\n".join(sentencias))


def test_base_las_migraciones_no_le_abortan_una_escritura_a_la_sala():
    """0043 y 0044 con la sala escribiendo: una escritura que espera detrás de la migración entra cuando
    la migración termina (o la migración falla por lock_timeout y se vuelve a correr), nunca la aborta el
    detector de deadlocks. El escenario de la revisión: otra transacción tiene una tabla que la migración
    necesita (participante_estado para la 0043, estudio para la 0044), la migración queda esperándola y, un
    momento antes de que se suelte, la sala inserta un evento de un caso. Con los candados en el orden de
    antes, la sala esperaba la tabla que la migración ya tenía y la migración pedía evento al final: deadlock,
    y la víctima era la sala."""
    import os
    import threading
    import time
    import uuid

    from migrar import migraciones

    from tests.conftest import Escenario

    admin = os.environ.get("INVOKE_TEST_DSN")
    if not admin:
        pytest.skip("INVOKE_TEST_DSN no definido")
    nombre = f"invoke_c9x_lock_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{nombre}"')
    dsn = admin.rsplit("/", 1)[0] + "/" + nombre
    try:
        todas = migraciones()
        with psycopg.connect(dsn, autocommit=True) as c:
            for r in todas:
                if r.name[:4] < "0043":
                    c.execute(r.read_text(encoding="utf-8"))
        from psycopg.rows import dict_row
        with psycopg.connect(dsn, row_factory=dict_row) as c:
            with c.cursor() as cur:
                esc = Escenario(cur)
                e, u = esc.estudio(), esc.usuario()
                caso = esc.caso(e)
                db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=u.participante_id,
                          datos={"sesion_id": str(uuid.uuid4())})
            c.commit()

        def una(prefijo, otra):
            sql = next(r for r in todas if r.name.startswith(prefijo)).read_text(encoding="utf-8")
            res = {}

            def migrar():
                try:
                    with psycopg.connect(dsn, autocommit=True) as c:
                        c.execute(sql)
                    res["migracion"] = "ok"
                except psycopg.errors.LockNotAvailable:
                    res["migracion"] = "lock_timeout"

            def sala():
                try:
                    with psycopg.connect(dsn) as c:
                        c.execute("INSERT INTO invoke.evento (tipo, caso_id, estudio_id, autor, datos) "
                                  "VALUES ('caso_nota', %s, %s, 'sup', '{\"texto\": \"x\"}')", (caso["id"], e["id"]))
                    res["sala"] = "ok"
                except psycopg.Error as ex:
                    res["sala"] = f"{type(ex).__name__}: {ex}"

            with psycopg.connect(dsn) as bloqueo:
                bloqueo.execute(otra)
                hilos = [threading.Thread(target=migrar)]
                hilos[0].start()
                time.sleep(1.0)                       # la migración ya espera la tabla de «otra»
                hilos.append(threading.Thread(target=sala))
                hilos[1].start()
                time.sleep(0.3)                       # la sala ya espera detrás de la migración
                bloqueo.commit()
                for h in hilos:
                    h.join(30)
            assert res.get("sala") == "ok", (prefijo, res)
            if res.get("migracion") == "lock_timeout":
                with psycopg.connect(dsn, autocommit=True) as c:
                    c.execute(sql)
            else:
                assert res.get("migracion") == "ok", (prefijo, res)

        una("0043", f"UPDATE invoke.participante_estado SET desde = desde WHERE participante_id = {u.participante_id}")
        una("0044", f"UPDATE invoke.estudio SET nombre = nombre WHERE id = {e['id']}")
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)')


@pytest.mark.usefixtures("dsn_base")
def test_c91_una_cuota_no_usa_un_enunciado(cur, esc):
    e = esc.estudio()
    _publicar(cur, e["id"], _con_pregunta(id="AVISO", tipo="enunciado"))
    with pytest.raises(psycopg.errors.CheckViolation, match="enunciado"):
        with cur.connection.transaction():
            cuotas.crear(cur, e["id"], {"nombre": "q", "objetivo": 1, "condicion": _cond("AVISO")})
    # Ni inactiva: un enunciado no tiene valor nunca.
    with pytest.raises(psycopg.errors.CheckViolation):
        with cur.connection.transaction():
            cuotas.crear(cur, e["id"], {"nombre": "q", "objetivo": 1, "activa": False, "condicion": _cond("AVISO")})
    assert cuotas.crear(cur, e["id"], {"nombre": "q", "objetivo": 1, "condicion": _cond("SEXO")})


@pytest.mark.usefixtures("dsn_base")
def test_c98_una_cuota_activa_no_usa_una_oculta(cur, esc):
    e = esc.estudio()
    _publicar(cur, e["id"], _con_pregunta(id="ZONA", tipo="simple", oculta=True,
                                          opciones=[{"codigo": "1", "texto": "Norte"}]))
    with pytest.raises(psycopg.errors.CheckViolation, match="oculta"):
        with cur.connection.transaction():
            cuotas.crear(cur, e["id"], {"nombre": "zona", "objetivo": 1, "condicion": _cond("ZONA")})
    # Inactiva se puede guardar; reactivarla también se controla (el disparador mira `activa`).
    q = cuotas.crear(cur, e["id"], {"nombre": "zona", "objetivo": 1, "activa": False, "condicion": _cond("ZONA")})
    with pytest.raises(psycopg.errors.CheckViolation, match="oculta"):
        with cur.connection.transaction():
            cuotas.actualizar(cur, q["id"], {"activa": True})
    # Con la pregunta visible de nuevo, se activa.
    _publicar(cur, e["id"], _con_pregunta(id="ZONA", tipo="simple", opciones=[{"codigo": "1", "texto": "Norte"}]))
    assert cuotas.actualizar(cur, q["id"], {"activa": True})["activa"] is True


@pytest.mark.usefixtures("dsn_base")
def test_base_una_cuota_se_apaga_aunque_el_cuestionario_haya_cambiado(cur, esc):
    """Desactivar sin cambiar la condición no se controla: si no, una cuota que el cuestionario dejó inválida
    no se podría apagar. Volver a prenderla sí se controla, y los rechazos de 0028 siguen."""
    e = esc.estudio()
    _publicar(cur, e["id"], _con_pregunta(id="ZONA", tipo="simple", opciones=[{"codigo": "1", "texto": "Norte"}]))
    q = cuotas.crear(cur, e["id"], {"nombre": "zona", "objetivo": 1, "condicion": _cond("ZONA")})
    _publicar(cur, e["id"], _con_pregunta(id="ZONA", tipo="ranking", oculta=True,
                                          opciones=[{"codigo": "1", "texto": "Norte"}]))
    assert cuotas.actualizar(cur, q["id"], {"activa": False, "condicion": _cond("ZONA"), "objetivo": 2})["activa"] is False
    with pytest.raises(psycopg.errors.CheckViolation, match="ranking"):
        with cur.connection.transaction():
            cuotas.actualizar(cur, q["id"], {"activa": True})
    with pytest.raises((psycopg.errors.CheckViolation, ErrorHttp)):
        with cur.connection.transaction():
            cuotas.actualizar(cur, q["id"], {"condicion": _cond("ZONA", "2")})


# ─────────────────────────── el reloj (C94 y C99) ───────────────────────────

# Los tiempos se simulan fechando los eventos hacia atrás (`ocurrido_en`, que la base permite) y moviendo el latido,
# que es una tabla operativa (como tests/test_c16.py). T0 es «hace dos horas» y cada evento va en T0 + segundos, en
# orden cronológico.

def _ahora(cur):
    return db.uno(cur, "SELECT clock_timestamp() AS t")["t"]


def _t(t0, s):
    import datetime as dt

    return t0 + dt.timedelta(seconds=s)


def _en_sesion(cur, e, u, t, estado="disponible", escucha=False):
    """Una sesión abierta en `t`, con audio, en `estado` desde entonces. La sesion_iniciada siembra el latido en `t`."""
    import uuid

    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (e["id"], u.uid))
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=t,
              datos={"sesion_id": str(uuid.uuid4()), **({"escucha": True} if escucha else {})})
    db.evento(cur, "audio_conectado", participante_id=u.participante_id, ocurrido_en=t, datos={"canal": f"c-{u.participante_id}"})
    if estado != "pausa":
        db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=t,
                  datos={"estado": estado})


def _ev(cur, tipo, caso, u, t, **kw):
    return db.evento(cur, tipo, caso_id=caso["id"], participante_id=u.participante_id if u else None, ocurrido_en=t, **kw)


def _latido_en(cur, u, *, visto_hace, interaccion_hace):
    cur.execute("""UPDATE invoke.latido SET visto_en = clock_timestamp() - make_interval(secs => %s),
                                            interaccion_en = clock_timestamp() - make_interval(secs => %s)
                   WHERE participante_id = %s""", (visto_hace, interaccion_hace, u.participante_id))


def _reloj(cur, e):
    filas = db.todos(cur, "SELECT * FROM invoke.reloj_caso(%s) ORDER BY caso_id, participante_id", (e["id"],))
    return {(f["caso_id"], f["participante_id"]): f for f in filas}


def _inactividad(cur, u):
    return db.todos(cur, """SELECT * FROM invoke.evento WHERE participante_id = %s
                            AND tipo IN ('inactividad_iniciada', 'inactividad_terminada') ORDER BY id""", (u.participante_id,))


def _ultimo_estado(cur, u):
    return db.uno(cur, """SELECT * FROM invoke.evento WHERE participante_id = %s AND tipo = 'estado_participante'
                          ORDER BY id DESC LIMIT 1""", (u.participante_id,))


def _con_caso(cur, esc, *, tolerancia=5, caso_hace=900, interaccion_hace=600, modo="preview"):
    """Un encuestador en sesión desde antes de todo, con un caso asignado hace `caso_hace` s y la última interacción
    hace `interaccion_hace` s (el latido, visto ahora)."""
    e = esc.estudio(tolerancia_inactividad_min=tolerancia, modo_discado=modo)
    a = esc.usuario()
    caso = esc.caso(e)
    ahora = _ahora(cur)
    _en_sesion(cur, e, a, _t(ahora, -max(caso_hace, interaccion_hace) - 300))
    _ev(cur, "caso_asignado", caso, a, _t(ahora, -caso_hace))
    _latido_en(cur, a, visto_hace=0, interaccion_hace=interaccion_hace)
    return e, a, caso


def _rechaza_evento(cur, texto, tipo, **kw):
    with pytest.raises(psycopg.errors.RaiseException, match=texto):
        with cur.connection.transaction():
            db.evento(cur, tipo, **kw)


@pytest.mark.usefixtures("dsn_base")
def test_el_reloj_cierra(cur, esc):
    """Criterio 1: tiempo asignado = duración neta + inactividad, para todo caso y todo encuestador. Los valores son
    explícitos para que la igualdad no sea una tautología: dos encuestadores, dos casos, una vuelta al mismo caso,
    un tramo inactivo cerrado por la interacción y otro cerrado al soltar el caso."""
    e = esc.estudio()
    a, b = esc.usuario(), esc.usuario()
    c1, c2 = esc.caso(e), esc.caso(e)
    t0 = _t(_ahora(cur), -7200)
    _en_sesion(cur, e, a, t0)
    _en_sesion(cur, e, b, t0)
    _latido_en(cur, a, visto_hace=0, interaccion_hace=0)      # A sigue con la pestaña abierta
    _ev(cur, "caso_asignado", c1, a, _t(t0, 0))
    _ev(cur, "inactividad_iniciada", c1, a, _t(t0, 100))
    _ev(cur, "inactividad_terminada", c1, a, _t(t0, 400))
    _ev(cur, "inactividad_iniciada", c1, a, _t(t0, 500))
    _ev(cur, "caso_liberado", c1, a, _t(t0, 600))               # el disparador cierra el tramo en 600
    _ev(cur, "caso_asignado", c1, b, _t(t0, 700))
    _ev(cur, "caso_liberado", c1, b, _t(t0, 1000))
    _ev(cur, "caso_asignado", c2, a, _t(t0, 1100))
    _ev(cur, "caso_liberado", c2, a, _t(t0, 1300))
    _ev(cur, "caso_asignado", c1, a, _t(t0, 1400))              # vuelve al mismo caso: otro tramo
    _ev(cur, "caso_liberado", c1, a, _t(t0, 1500))
    ter = _inactividad(cur, a)[-1]
    assert ter["tipo"] == "inactividad_terminada" and ter["ocurrido_en"] == _t(t0, 600)
    assert ter["datos"]["motivo"] == "caso_liberado"
    r = _reloj(cur, e)
    for f in r.values():
        assert f["asignado_s"] == f["neta_s"] + f["inactivo_s"]
    vistos = {k: (f["tramos"], f["asignado_s"], f["inactivo_s"], f["neta_s"]) for k, f in r.items()}
    assert vistos == {(c1["id"], a.participante_id): (2, 700, 400, 300),
                      (c1["id"], b.participante_id): (1, 300, 0, 300),
                      (c2["id"], a.participante_id): (1, 200, 0, 200)}
    # Sumando por caso también cierra, y lo inactivo está contenido en lo asignado (neta ≥ 0).
    tramos = db.todos(cur, "SELECT * FROM invoke.reloj_tramos(ARRAY[%s]::bigint[], '-infinity', clock_timestamp())", (e["id"],))
    asig = [x for x in tramos if x["clase"] == "asignado"]
    for x in tramos:
        if x["clase"] == "inactivo":
            assert any(y["caso_id"] == x["caso_id"] and y["participante_id"] == x["participante_id"]
                       and y["desde"] <= x["desde"] and x["hasta"] <= y["hasta"] for y in asig)
    # La sesión contiene a lo asignado (logueado ≥ asignado ≥ inactivo, por construcción).
    ses = [x for x in tramos if x["clase"] == "sesion" and x["participante_id"] == a.participante_id]
    assert len(ses) == 1 and ses[0]["abierto"] and ses[0]["desde"] == t0


@pytest.mark.usefixtures("dsn_base")
def test_la_inactividad_se_cuenta_entera(cur, esc):
    """Criterio 2: con tolerancia de 3 minutos y una parada de 10, el tramo son 600 s, no 420: la tolerancia decide
    cuándo se avisa, no desde cuándo se cuenta."""
    from invoke.servicios import sesiones

    e, a, caso = _con_caso(cur, esc, tolerancia=3, caso_hace=900, interaccion_hace=600)
    assert sesiones.latir(cur, a.participante_id, 600) == "inactividad_iniciada"
    assert sesiones.latir(cur, a.participante_id, 0) == "inactividad_terminada"
    ini, ter = _inactividad(cur, a)
    assert round((ter["ocurrido_en"] - ini["ocurrido_en"]).total_seconds()) == 600
    assert ini["datos"]["tolerancia_min"] == 3
    r = _reloj(cur, e)[(caso["id"], a.participante_id)]
    assert r["inactivo_s"] == 600 and r["asignado_s"] == r["neta_s"] + 600


@pytest.mark.usefixtures("dsn_base")
def test_en_llamada_no_hay_inactividad(cur, esc):
    """Criterio 3: quieto con una llamada activa no acumula inactividad, y la base rechaza el tramo."""
    import uuid

    from invoke.servicios import sesiones

    e, a, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=900)
    ll = str(uuid.uuid4())
    t = _t(_ahora(cur), -850)
    _ev(cur, "llamada_originada", caso, a, t, llamada_id=ll, datos={"numero": caso["numero"], "modo": "preview", "tipo": "encuesta"})
    _ev(cur, "llamada_conectada", caso, a, t, llamada_id=ll)
    assert sesiones.latir(cur, a.participante_id, 900) is None
    assert _inactividad(cur, a) == [] and esc.estado(a)["estado"] == "en_llamada"
    _rechaza_evento(cur, "en llamada no hay inactividad", "inactividad_iniciada", caso_id=caso["id"],
                    participante_id=a.participante_id, ocurrido_en=_t(_ahora(cur), -600))


@pytest.mark.usefixtures("dsn_base")
def test_sin_caso_no_hay_inactividad(cur, esc):
    """Criterio 4: esperar a que el discador entregue no es estar inactivo. Ni el latido abre un tramo ni la base lo
    acepta sin el caso del participante."""
    from invoke.servicios import sesiones

    e = esc.estudio(tolerancia_inactividad_min=1)
    a, b = esc.usuario(), esc.usuario()
    _en_sesion(cur, e, a, _t(_ahora(cur), -3600))
    _latido_en(cur, a, visto_hace=0, interaccion_hace=3600)
    assert sesiones.latir(cur, a.participante_id, 3600) is None
    assert _inactividad(cur, a) == [] and esc.estado(a)["estado"] == "disponible"
    otro = esc.caso(e)
    _en_sesion(cur, e, b, _t(_ahora(cur), -3600))
    _ev(cur, "caso_asignado", otro, b, _t(_ahora(cur), -3000))
    _rechaza_evento(cur, "sin caso asignado no hay inactividad", "inactividad_iniciada", caso_id=otro["id"],
                    participante_id=a.participante_id)
    _rechaza_evento(cur, "requiere caso y participante", "inactividad_iniciada", estudio_id=e["id"],
                    participante_id=a.participante_id)


@pytest.mark.usefixtures("dsn_base")
def test_tipear_cuenta_como_actividad(cur, esc):
    """Criterio 5: ocho minutos tipeando una abierta sin cambiar de pantalla no disparan nada: cada latido informa
    la interacción (keydown), aunque no haya ningún evento del caso. La prueba del lado del navegador (los eventos
    que cuentan y el latido) está en tests/js/c90_c99.test.mjs."""
    from invoke.servicios import sesiones

    e, a, caso = _con_caso(cur, esc, tolerancia=5, caso_hace=480, interaccion_hace=480)
    # Sin el tipeo, el mismo puesto se habría marcado (para que la prueba no pase por vacía).
    with cur.connection.transaction(force_rollback=True):
        assert sesiones.latir(cur, a.participante_id, 480) == "inactividad_iniciada"
    for _ in range(16):                     # un latido cada 30 s durante 8 minutos, tipeando
        assert sesiones.latir(cur, a.participante_id, 12) is None
    assert _inactividad(cur, a) == [] and esc.estado(a)["estado"] == "preview"
    assert _ultimo_estado(cur, a)["datos"].get("motivo") is None


@pytest.mark.usefixtures("dsn_base")
def test_dos_eventos_por_tramo(cur, esc):
    """Criterio 6: un tramo, dos filas, por más latidos que lleguen; un segundo comienzo con el tramo abierto se
    rechaza."""
    from invoke.servicios import sesiones

    e, a, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    assert [sesiones.latir(cur, a.participante_id, s) for s in (600, 630, 660, 690)] == ["inactividad_iniciada", None, None, None]
    _rechaza_evento(cur, "ya tiene un tramo inactivo abierto", "inactividad_iniciada", caso_id=caso["id"],
                    participante_id=a.participante_id)
    assert sesiones.latir(cur, a.participante_id, 0) == "inactividad_terminada"
    assert sesiones.latir(cur, a.participante_id, 0) is None
    assert [x["tipo"] for x in _inactividad(cur, a)] == ["inactividad_iniciada", "inactividad_terminada"]
    _rechaza_evento(cur, "sin un tramo abierto", "inactividad_terminada", caso_id=caso["id"], participante_id=a.participante_id)


@pytest.mark.usefixtures("dsn_base")
def test_el_tramo_arranca_en_la_interaccion(cur, esc):
    """Criterio 7: `inactividad_iniciada` va en la última interacción que informó el latido, no en el latido que lo
    detectó. Y si el caso llegó después de esa interacción, en la llegada del caso (DI-71): el tramo no empieza
    antes de que el caso fuera suyo."""
    from invoke.servicios import sesiones

    e, a, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    antes = db.uno(cur, "SELECT interaccion_en FROM invoke.latido WHERE participante_id = %s", (a.participante_id,))["interaccion_en"]
    sesiones.latir(cur, a.participante_id, 1000)        # otra pestaña más quieta no corre la interacción hacia atrás
    ini = _inactividad(cur, a)[0]
    assert ini["ocurrido_en"] == antes
    assert ini["ocurrido_en"] < ini["registrado_en"] - __import__("datetime").timedelta(seconds=590)
    e2, b, caso2 = _con_caso(cur, esc, caso_hace=700, interaccion_hace=1100)
    sesiones.latir(cur, b.participante_id, 1100)
    asignado = db.uno(cur, "SELECT ocurrido_en FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_asignado'", (caso2["id"],))
    assert _inactividad(cur, b)[0]["ocurrido_en"] == asignado["ocurrido_en"]


@pytest.mark.usefixtures("dsn_base")
def test_la_sesion_vencida_cierra_el_tramo(cur, esc):
    """Criterio 8: si la pestaña se cierra, nunca llega el latido que cerraría el tramo. El cierre por vencimiento lo
    cierra con la hora del último latido. Y el cierre por inactividad de C16 con un tramo abierto también (decisión
    del coordinador): la sesión termina en el último latido, no en la última interacción, para que el tramo largo
    del que se fue con un caso quede en el informe."""
    from invoke.servicios import sesiones

    e, a, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    sesiones.latir(cur, a.participante_id, 600)
    _latido_en(cur, a, visto_hace=120, interaccion_hace=600)
    visto = db.uno(cur, "SELECT visto_en FROM invoke.latido WHERE participante_id = %s", (a.participante_id,))["visto_en"]
    cerrados = sesiones.cerrar_vencidas(90, 1200)
    # (filtrado: la base de la sesión de pruebas puede tener puestos de otras pruebas que también vencen)
    assert [(c["participante_id"], c["motivo"]) for c in cerrados if c["participante_id"] == a.participante_id] == [
        (a.participante_id, "sin_latido")]
    ini, ter = _inactividad(cur, a)
    assert ter["ocurrido_en"] == visto and ter["datos"]["motivo"] == "caso_liberado"
    assert esc.estado(a)["inactivo_desde"] is None
    r = _reloj(cur, e)[(caso["id"], a.participante_id)]
    assert r["asignado_s"] == r["neta_s"] + r["inactivo_s"] and r["inactivo_s"] == round((visto - ini["ocurrido_en"]).total_seconds())

    # El cierre de C16 a los 20 minutos sin actividad, con un tramo abierto: a la hora del último latido.
    e2, b, caso2 = _con_caso(cur, esc, caso_hace=1500, interaccion_hace=1400)
    sesiones.latir(cur, b.participante_id, 1400)
    _latido_en(cur, b, visto_hace=20, interaccion_hace=1400)
    visto = db.uno(cur, "SELECT visto_en FROM invoke.latido WHERE participante_id = %s", (b.participante_id,))["visto_en"]
    cerrados = sesiones.cerrar_vencidas(90, 1200)
    assert [(c["participante_id"], c["motivo"], c["cerrada_en"]) for c in cerrados if c["participante_id"] == b.participante_id] == [
        (b.participante_id, "inactividad", visto)]
    fin = db.uno(cur, "SELECT * FROM invoke.evento WHERE participante_id = %s AND tipo = 'sesion_finalizada'", (b.participante_id,))
    assert fin["ocurrido_en"] == visto
    assert _inactividad(cur, b)[-1]["ocurrido_en"] == visto
    r = _reloj(cur, e2)[(caso2["id"], b.participante_id)]
    assert r["inactivo_s"] >= 1370 and r["asignado_s"] == r["neta_s"] + r["inactivo_s"]
    # Sin tramo abierto, C16 queda igual: se cierra en la última actividad.
    e3 = esc.estudio()
    c = esc.usuario()
    _en_sesion(cur, e3, c, _t(_ahora(cur), -3000))
    _latido_en(cur, c, visto_hace=10, interaccion_hace=1500)
    inter = db.uno(cur, "SELECT interaccion_en FROM invoke.latido WHERE participante_id = %s", (c.participante_id,))["interaccion_en"]
    cerrados = sesiones.cerrar_vencidas(90, 1200)
    assert [(x["motivo"], x["cerrada_en"]) for x in cerrados if x["participante_id"] == c.participante_id] == [("inactividad", inter)]


@pytest.mark.usefixtures("dsn_base")
def test_el_reloj_lee_solo_eventos(cur):
    """Regla 2: el reloj es una consulta sobre eventos; no lee ninguna proyección."""
    for f in ("reloj_tramos", "reloj_caso"):
        cuerpo = db.uno(cur, "SELECT prosrc FROM pg_proc WHERE proname = %s", (f,))["prosrc"]
        assert "caso_estado" not in cuerpo and "participante_estado" not in cuerpo and "invoke.latido" not in cuerpo
    privs = db.uno(cur, """SELECT has_function_privilege('invoke_lectura', 'invoke.reloj_caso(bigint, timestamptz, timestamptz)', 'EXECUTE') AS l,
                                  has_function_privilege('invoke_lectura', 'invoke.registrar_latido(bigint, double precision)', 'EXECUTE') AS r""")
    assert privs == {"l": True, "r": False}


# ─────────────────────────── C91 enunciados ───────────────────────────

# La definición «enunciados» de la batería compartida: E1 al principio de una pantalla que se aleatoriza, E2 con
# condición (F = 1) solo en su pantalla, E3 junto a una pregunta con lista heredada de M y E4 entre dos abiertas
# de una pantalla que rota.
def _def_enunciados():
    import json

    defs = json.loads((RAIZ / "tests" / "compartidos" / "definiciones_c34_c53.json").read_text(encoding="utf-8"))
    return copy.deepcopy(defs["enunciados"])


def _pantalla(d, pid):
    return next(p for b in d["bloques"] for p in b["pantallas"] if p["id"] == pid)


def _cuestionario_con_enunciado():
    """El mínimo de siempre, con un enunciado al principio de la pantalla de NOTA."""
    d = copy.deepcopy(CUESTIONARIO_MINIMO)
    d["bloques"][0]["pantallas"][1]["preguntas"].insert(0, {"id": "E1", "tipo": "enunciado", "texto": "Ahora, la nota."})
    return d


@pytest.mark.usefixtures("dsn_base")
def test_c91_no_ocupa_variable(cur, esc):
    """Criterio 9: ni columna en la exportación ni fila en invoke.respuesta (R91.2), ni entrada en el diccionario."""
    import io

    import openpyxl

    from invoke.dominio.cuestionario import Motor
    from invoke.servicios import estacion, exportacion

    d = _def_enunciados()
    orden, meta = exportacion._variables(d)
    assert not {"E1", "E2", "E3", "E4"} & {exportacion.cq.partir(v)[0].split(".")[0] for v in orden}
    assert not {"E1", "E2", "E3", "E4"} & set(meta)
    assert {"F", "A", "B", "C", "G", "H", "I"} <= {v.split("_")[0].split(".")[0] for v in orden}
    libro = openpyxl.load_workbook(io.BytesIO(exportacion.a_xlsx(orden, [], meta)))
    nombrados = {str(c.value) for h in libro.worksheets for fila in h.iter_rows() for c in fila if c.value is not None}
    assert "A" in nombrados and not {"E1", "E2", "E3", "E4"} & nombrados
    m = Motor(d)
    assert m.variables_de("N_S2", {}) == ["A", "B", "C"]
    # El motor no le pide respuesta (obligatoria es true por omisión en las preguntas).
    assert m._validar_pregunta(_pantalla(d, "N_S2")["preguntas"][0], {}) is None
    assert m.validar_pantalla("N_S3", {"F": "1"}) == {}

    # Un puesto que no recargó lo lee como pregunta y manda E1: null; no queda ninguna fila suya.
    e = esc.estudio(_cuestionario_con_enunciado())
    a = esc.usuario()
    esc.sesion(a, e)
    c = esc.caso(e)
    estacion.siguiente_caso(cur, a)
    r = estacion.guardar_respuestas(cur, a, c["id"], {"E1": None, "E1.otro": "x", "NOTA": 4, "SEXO": "1"}, None)
    assert r == {"guardadas": 2}
    cur.execute("SELECT variable FROM invoke.respuesta WHERE caso_id = %s ORDER BY variable", (c["id"],))
    assert [x["variable"] for x in cur.fetchall()] == ["NOTA", "SEXO"]
    esc.intento(a, c, 4, 3)
    assert esc.caso_estado(c["id"])["estado"] == "cerrado"
    _, filas, meta_e = exportacion.datos(cur, e["id"])
    assert "E1" not in meta_e and all("E1" not in f for f in filas)


def test_c91_se_muestra_condicional():
    """Criterio 10: admite mostrar_si (R91.3) y se ve solo si se cumple; sus casos «C91: …» están en la batería
    compartida motor_c34_c53.json, que corre en los dos motores."""
    import json

    from invoke.dominio.cuestionario import Motor, validar_definicion

    d = _def_enunciados()
    assert validar_definicion(d) == []
    m = Motor(d, {"nombre": "Pepe"}, 1)
    assert m.pantalla_visible("N_S3", {"F": "1"}) is True
    assert m.pantalla_visible("N_S3", {"F": "2"}) is False
    base = {"M": ["1"], "A": 40, "C": "1", "G": "1"}
    assert "N_S3" in m.recorrer({**base, "F": "1"})["visitadas"]
    assert "N_S3" not in m.recorrer({**base, "F": "2"})["visitadas"]
    casos = json.loads((RAIZ / "tests" / "compartidos" / "motor_c34_c53.json").read_text(encoding="utf-8"))["casos"]
    assert sum(c["nombre"].startswith("C91: ") for c in casos) >= 4


def _cond_e1():
    return {"op": "==", "args": [{"var": "E1"}, "1"]}


def _mutar(fuente):
    """La definición de la batería con una referencia a E1 en `fuente`."""
    d = _def_enunciados()
    s4 = _pantalla(d, "N_S4")
    g = s4["preguntas"][1]
    nueva = s4["preguntas"].append
    if fuente == "condicion":
        g["mostrar_si"] = _cond_e1()
    elif fuente == "flujo":
        _pantalla(d, "N_S3")["siguiente"] = [{"si": _cond_e1(), "ir_a": "N_S5"}]
    elif fuente == "validacion":
        s4["validaciones"] = [{"si": _cond_e1(), "error": "no"}]
    elif fuente == "formula":
        nueva({"id": "FX", "tipo": "formula", "expresion": {"var": "E1"}})
    elif fuente == "filas_veces":
        nueva({"id": "T", "tipo": "tabla", "texto": "t", "filas_veces": {"var": "E1"}, "columnas": [{"id": "c", "tipo": "texto"}]})
    elif fuente == "repetir.veces":
        d["bloques"].append({"id": "N2", "repetir": {"veces": {"var": "E1"}},
                             "pantallas": [{"id": "R1", "preguntas": [{"id": "RV", "tipo": "texto", "texto": "x"}]}]})
    elif fuente == "repetir.por":
        d["bloques"].append({"id": "N2", "repetir": {"por": "E1"},
                             "pantallas": [{"id": "R1", "preguntas": [{"id": "RV", "tipo": "texto", "texto": "x"}]}]})
    elif fuente == "opciones_desde":
        g["opciones_desde"] = {"pregunta": "E1"}
    elif fuente == "filas_desde":
        nueva({"id": "GR", "tipo": "grilla", "texto": "g", "opciones": [{"codigo": "1", "texto": "Sí"}], "filas_desde": {"pregunta": "E1"}})
    elif fuente == "cascada_de":
        nueva({"id": "CA", "tipo": "simple", "texto": "c", "cascada_de": "E1", "opciones": [{"codigo": "1", "texto": "x", "padre": "1"}]})
    elif fuente == "precargar":
        nueva({"id": "PT", "tipo": "texto", "texto": "p", "precargar": {"pregunta": "E1"}})
    return d


@pytest.mark.parametrize("fuente", ["condicion", "flujo", "validacion", "formula", "filas_veces", "repetir.veces", "repetir.por",
                                    "opciones_desde", "filas_desde", "cascada_de", "precargar", "texto", "armador"])
def test_c91_no_es_referenciable(fuente):
    """Criterio 10 (R91.3): nada puede nombrar un enunciado. El servidor lo rechaza en cada lugar (un JSON editado a
    mano o venido de desde-Word también pasa por acá) y el armador no lo ofrece. Las cuotas, con la base, abajo."""
    from invoke.dominio import lectura
    from invoke.dominio.cuestionario import referencias_a_preguntas, validar_definicion, validar_referencias

    if fuente == "texto":
        d = _def_enunciados()
        _pantalla(d, "N_S4")["preguntas"][1]["texto"] = "Dijo {E1}: ¿cuál prefiere?"
        assert validar_definicion(d) == []
        errores = validar_referencias(d, {"nombre": True})
        assert [x["error"] for x in errores] == ["«E1» es un enunciado: no tiene valor que mostrar"]
        assert errores[0]["ubicacion"].endswith("Pregunta G")
        return
    if fuente == "armador":
        d = _def_enunciados()
        ops = {o["ref"].get("var") for o in lectura.operandos(d)}
        assert {"F", "M", "A", "C", "G"} <= ops and not {"E1", "E2", "E3", "E4"} & ops
        # El recorrido de referencias sí lo ve: es el que usan C91 y C98 para rechazar.
        assert not [r for r in referencias_a_preguntas(d) if r["pregunta"].startswith("E")]
        return
    errores = [e for e in validar_definicion(_mutar(fuente)) if "E1" in e]
    assert errores, fuente
    assert any("E1 es un enunciado: no tiene valor y no se puede usar" in e for e in errores), errores
    # Un solo mensaje por referencia: el de origen (tiene que ser simple, anterior…) no se suma al de enunciado.
    assert len(errores) == 1, errores


def test_c91_el_recorrido_de_referencias_dice_dónde():
    """referencias_a_preguntas es el único recorrido (lo reutiliza C98): cada fuente con su ubicación y la pregunta
    que contiene la referencia."""
    from invoke.dominio.cuestionario import referencias_a_preguntas

    d = _mutar("condicion")
    _pantalla(d, "N_S3")["siguiente"] = [{"si": {"op": "==", "args": [{"var": "F"}, "1"]}, "ir_a": "N_S5"}]
    _pantalla(d, "N_S4")["validaciones"] = [{"si": {"op": ">", "args": [{"var": "A"}, 1]}, "error": "Tiene {A} años"}]
    refs = list(referencias_a_preguntas(d))
    por = {(r["pregunta"], r["fuente"]) for r in refs}
    assert {("E1", "condicion"), ("F", "condicion"), ("F", "flujo"), ("A", "validacion"), ("A", "texto"),
            ("M", "opciones_desde")} <= por
    g = next(r for r in refs if r["pregunta"] == "E1")
    assert g["desde"] == "G" and g["ubicacion"] == "Bloque N1 › Pantalla N_S4 › Pregunta G" and g["campo"] == "mostrar solo si"
    flujo = next(r for r in refs if r["fuente"] == "flujo")
    assert flujo["desde"] is None and flujo["ubicacion"] == "Bloque N1 › Pantalla N_S3"
    # Las llaves de guía y de vuelta no son preguntas.
    assert not [r for r in refs if r["pregunta"] in ("guia", "iter")]


@pytest.mark.usefixtures("dsn_base")
def test_c91_no_es_referenciable_por_una_cuota(cur, esc):
    """La cuota vive en el estudio: si la pregunta pasa a enunciado en el borrador, el guardado lo avisa; la base no
    deja crear ni activar una cuota sobre un enunciado (0043, test_c91_una_cuota_no_usa_un_enunciado)."""
    from invoke.servicios import cuestionarios

    e = esc.estudio()
    cuotas.crear(cur, e["id"], {"nombre": "mujeres", "objetivo": 1, "condicion": _cond("SEXO", "2")})
    d = copy.deepcopy(CUESTIONARIO_MINIMO)
    d["bloques"][0]["pantallas"][0]["preguntas"][0] = {"id": "SEXO", "tipo": "enunciado", "texto": "Ahora unas preguntas."}
    avisos = cuestionarios.avisos(cur, e["id"], d)
    assert any("«mujeres»" in a and "SEXO" in a and "enunciado" in a for a in avisos), avisos
    with pytest.raises(psycopg.errors.CheckViolation, match="enunciado"):
        with cur.connection.transaction():
            _publicar(cur, e["id"], d)
            cuotas.crear(cur, e["id"], {"nombre": "otra", "objetivo": 1, "condicion": _cond("SEXO", "1")})


def test_c91_cuenta_en_la_duracion():
    """Criterio 11 (R91.4): sus palabras suman en la duración de C83; no suma respuesta, ni largo, y su ayuda no
    cuenta. La corrida «C91: enunciados» de simulacion.json lo repite en los dos simuladores."""
    from invoke.dominio.cuestionario import Motor
    from invoke.dominio.formato import contar_palabras, sin_marcas
    from invoke.dominio.simulador import _lectura, simular

    d = {"formato": 1, "id": "d", "nombre": "d", "bloques": [{"id": "B", "pantallas": [{"id": "S", "preguntas": [
        {"id": "E1", "tipo": "enunciado", "texto": "Hola señora, le leo esto.", "ayuda": "Esto no se lee en voz alta."},
        {"id": "A", "tipo": "numero", "texto": "¿Cuántos años tiene?"}]}]}]}
    m = Motor(d)
    assert _lectura(m, "S", m.preguntas("S", {}), {}) == (5 + 3, 1)

    # La misma simulación sin los enunciados: las respuestas y el largo no cambian (no se generan y quedan fijos al
    # aleatorizar), las palabras bajan exactamente lo que dicen los enunciados vistos.
    con = _def_enunciados()
    sin = copy.deepcopy(con)
    for b in sin["bloques"]:
        for p in b["pantallas"]:
            p["preguntas"] = [q for q in p["preguntas"] if q["tipo"] != "enunciado"]
    a, b = simular(con, 20, 3), simular(sin, 20, 3)
    assert a["largo"] == b["largo"]
    for x, y in zip(a["entrevistas"], b["entrevistas"]):
        assert x["respuestas"] == y["respuestas"] and x["duracion"]["respuestas"] == y["duracion"]["respuestas"]
        m = Motor(con, {}, x["semilla"], rotacion=x["rotacion"])
        extra = sum(contar_palabras(sin_marcas(m.texto(q["texto"], x["respuestas"])))
                    for p in x["visitadas"] for q in m.preguntas(p, x["respuestas"]) if q["tipo"] == "enunciado")
        assert extra and x["duracion"]["palabras"] - y["duracion"]["palabras"] == extra
    assert a["lectura"]["N_S3"]["respuestas"] == 0 and a["lectura"]["N_S3"]["palabras"] == 5 * a["lectura"]["N_S3"]["visitas"] > 0


def test_c91_sale_en_el_documento_sin_numero():
    """R91.5: en el PDF y el Word, con el estilo del texto que se lee y sin título numerado; su condición, como lógica."""
    from invoke.servicios import documento

    doc = documento.armar_definicion(_def_enunciados(), [])
    assert ("texto", "speech enunciado", "Aclaración para quien lo usa.") in doc.piezas
    titulos = [p[2] for p in doc.piezas if p[0] == "titulo"]
    assert not [t for t in titulos if re.match(r"E\d", t)] and any(t.startswith("G · ") for t in titulos)
    i = doc.piezas.index(("texto", "speech enunciado", "Aclaración para quien lo usa."))
    assert doc.piezas[i + 1][0] == "logica" and doc.piezas[i + 1][2].startswith("Mostrar solo si")
    c = {"codigo": "X", "estudio": "Prueba", "version": 1, "publicado_en": None, "definicion": _def_enunciados()}
    assert b"speech enunciado" in documento.a_html(doc, c)
    assert documento.a_docx(doc, c)[:2] == b"PK"


def test_c91_queda_en_su_lugar_al_aleatorizar():
    """Decisión: al aleatorizar o rotar las preguntas de la pantalla, el enunciado no se mueve; sin enunciados, el
    orden es el de antes (ningún cuestionario publicado cambia)."""
    from invoke.dominio.cuestionario import Motor, barajar

    d = _def_enunciados()
    s2 = _pantalla(d, "N_S2")["preguntas"]
    ordenes = set()
    for semilla in range(30):
        ids = [q["id"] for q in Motor(d, {}, semilla).preguntas("N_S2", {})]
        assert ids[0] == "E1"
        ordenes.add(tuple(ids))
        # Lo mismo que barajar las tres preguntas solas.
        assert ids[1:] == [q["id"] for q in barajar(s2[1:], semilla, "N_S2:preguntas")]
    assert len(ordenes) > 1
    for k in range(4):
        ids = [q["id"] for q in Motor(d, {}, 1, rotacion=k).preguntas("N_S5", {})]
        assert ids[1] == "E4"


def test_c91_solo_texto_ayuda_y_condicion():
    """Decisión: un enunciado lleva texto, ayuda y mostrar_si (y oculta, de C98); lo demás se rechaza nombrando el campo.
    Sin texto, el esquema lo rechaza; vacío, solo avisa (el editor lo crea así)."""
    from invoke.dominio.cuestionario import avisos_definicion, validar_definicion

    for extra in ({"opciones": [{"codigo": "1", "texto": "x"}]}, {"obligatoria": True}, {"precargar": {"guia": "nombre"}},
                  {"error": "x"}, {"no_simular": True}):
        d = _def_enunciados()
        _pantalla(d, "N_S5")["preguntas"][1].update(extra)
        errores = validar_definicion(d)
        assert any("E4: un enunciado solo lleva texto, ayuda y condición" in e and next(iter(extra)) in e for e in errores), errores
    d = _def_enunciados()
    del _pantalla(d, "N_S5")["preguntas"][1]["texto"]
    assert validar_definicion(d)
    _pantalla(d, "N_S5")["preguntas"][1]["texto"] = "  "
    assert validar_definicion(d) == []
    assert "E4: enunciado sin texto" in avisos_definicion(d)


def test_c91_lista_dinamica_vacia_no_la_sostiene():
    """Decisión (C75): el enunciado vale como el texto de la pantalla. Muestra una pantalla que no tiene otra cosa, pero
    no sostiene una cuya lista heredada quedó vacía: con M vacía, N_S4 se saltea aunque E3 se vea."""
    from invoke.dominio.cuestionario import Motor

    m = Motor(_def_enunciados(), {}, 1)
    assert m.pantalla_visible("N_S4", {"M": ["1"]}) is True
    assert m.pantalla_visible("N_S4", {"M": []}) is False
    assert [q["id"] for q in m.preguntas("N_S4", {"M": []})] == ["E3"]
    assert m.pantalla_visible("N_S5", {}) is True


def test_c91_el_aviso_de_c75_sigue_la_regla_del_enunciado():
    """R75.6 con la regla de arriba: el aviso estático lista la pantalla que el motor puede saltear. N_S4 (E3 sin
    condición y G con lista heredada de M) se saltea con M vacía, así que aparece; si tiene reglas, con_reglas.
    Un enunciado solo, sin lista en la pantalla, la sigue sosteniendo; una lista oculta no cuenta (C98)."""
    from invoke.dominio.cuestionario import pantallas_que_pueden_quedar_vacias

    d = _def_enunciados()
    assert [v["pantalla"] for v in pantallas_que_pueden_quedar_vacias(d)] == ["N_S3", "N_S4"]
    _pantalla(d, "N_S4")["siguiente"] = [{"ir_a": "N_S5"}]
    assert {"bloque": "N1", "pantalla": "N_S4", "con_reglas": True} in pantallas_que_pueden_quedar_vacias(d)
    _pantalla(d, "N_S4")["preguntas"][1]["oculta"] = True
    assert [v["pantalla"] for v in pantallas_que_pueden_quedar_vacias(d)] == ["N_S3"]


def test_c91_la_racha_de_abiertas_no_se_corta():
    """Decisión (C83, DI-207): como la fórmula, un enunciado entre abiertas no corta la racha del aviso de fatiga."""
    from invoke.dominio.simulador import simular

    def con(enunciado):
        qs = [{"id": f"A{i}", "tipo": "texto", "texto": f"Abierta {i}"} for i in range(1, 5)]
        if enunciado:
            qs.insert(2, {"id": "E1", "tipo": "enunciado", "texto": "Ahora otras."})
        return {"formato": 1, "id": "d", "nombre": "d", "bloques": [{"id": "B", "pantallas": [{"id": "S", "preguntas": qs}]}]}

    a, b = simular(con(True), 5, 1), simular(con(False), 5, 1)
    assert a["fatiga"]["abiertas"] == b["fatiga"]["abiertas"] != []
    assert a["fatiga"]["abiertas"][0]["preguntas"] == 4


def test_c91_desde_word_conoce_el_tipo():
    import json

    from invoke.servicios import desde_word

    assert "enunciado" in json.dumps(desde_word.esquema_de_salida())
    assert '"enunciado"' in desde_word.INSTRUCCIONES


def test_c91_la_bateria_suma_sin_cambiar_lo_anterior():
    """Las corridas de C91 están en las tres baterías que se regeneran (motor, simulación, lectura)."""
    import json

    sim = json.loads((RAIZ / "tests" / "compartidos" / "simulacion.json").read_text(encoding="utf-8"))
    assert any(c.get("nombre") == "C91: enunciados" for c in sim["casos"])
    lect = (RAIZ / "tests" / "compartidos" / "lectura.json").read_text(encoding="utf-8")
    assert "enunciados" in lect



# ─────────────────────────── C92 mayúsculas ───────────────────────────

def test_c92_mayuscula_sin_tildes_con_enie():
    """Criterio 12 (R92.4): sin tildes ni diéresis, pero la Ñ queda, también si llega descompuesta."""
    from invoke.servicios.exportacion import mayuscula_sin_tildes as m

    assert m("José") == "JOSE" and m("María") == "MARIA"
    assert m("Muñoz") == "MUÑOZ" and m("muñoz") == "MUÑOZ" and m("MUÑOZ") == "MUÑOZ"
    assert m("Mun\u0303oz") == "MUÑOZ"                 # n + tilde combinante (NFD, teclado Mac)
    assert m("pingüino") == "PINGUINO"                  # la diéresis también se va
    # No se pierde nada que no sea una marca: ni lo que no es ASCII ni lo que no se descompone.
    assert m("Façade") == "FACADE" and m("São") == "SAO" and m("ÿ") == "Y"
    assert m("«¿qué? € 😀»") == "«¿QUE? € 😀»"
    assert m("Øresund") == "ØRESUND"                    # no se translitera
    assert m("") == "" and m("ABC 123") == "ABC 123"


def _def_c92():
    """Todas las clases de abierta (pregunta texto, celda de grilla texto, columna de tabla texto, los «otro»
    especificados y una pregunta texto en un bloque que se repite) junto a lo que no es abierta."""
    return {"formato": 1, "id": "c92", "nombre": "C92", "bloques": [
        {"id": "B1", "pantallas": [
            {"id": "S1", "preguntas": [
                {"id": "NOM", "tipo": "texto", "texto": "Nombre"},
                {"id": "S", "tipo": "simple", "texto": "¿Conoce a José?",
                 "opciones": [{"codigo": "1", "texto": "Sí, José"}, {"codigo": "2", "texto": "Otro (Muñoz)", "otro": True}]},
                {"id": "F", "tipo": "fecha", "texto": "Fecha"},
            ]},
            {"id": "S2", "preguntas": [
                {"id": "G", "tipo": "grilla", "texto": "Grilla", "tipo_celda": "texto", "opciones": [],
                 "filas": [{"codigo": "f", "texto": "Fila"}]},
                {"id": "T", "tipo": "tabla", "texto": "Tabla", "filas": [{"codigo": "f", "texto": "Fila"}],
                 "columnas": [{"id": "c", "tipo": "texto", "texto": "Comentario"}, {"id": "d", "tipo": "fecha", "texto": "Día"},
                              {"id": "e", "tipo": "simple", "texto": "Elección",
                               "opciones": [{"codigo": "1", "texto": "Uno"}, {"codigo": "9", "texto": "Otra", "otro": True}]}]},
            ]},
        ]},
        {"id": "B2", "repetir": {"veces": 2}, "pantallas": [
            {"id": "S3", "preguntas": [{"id": "P6", "tipo": "texto", "texto": "Marca"}]},
        ]},
    ]}


ABIERTAS_C92 = {"NOM", "S.otro", "G.f", "T.f.c", "T.f.e.otro", "P6[1]", "P6[2]"}
RESPUESTAS_C92 = {"NOM": "José Muñoz", "S": "2", "S.otro": "la señora María", "F": "2026-12-23", "G.f": "pingüino",
                  "T.f.c": "Güemes", "T.f.d": "2026-12-01", "T.f.e": "9", "T.f.e.otro": "ñandú", "P6[1]": "Peñarol",
                  "P6[2]": "Nacional"}


def _leer_sav(contenido):
    import os
    import tempfile

    import pyreadstat

    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "x.sav")
        with open(ruta, "wb") as fh:
            fh.write(contenido)
        return pyreadstat.read_sav(ruta)


def _hojas(contenido):
    import io

    import openpyxl

    libro = openpyxl.load_workbook(io.BytesIO(contenido))
    return {h.title: [list(f) for f in h.iter_rows(values_only=True)] for h in libro.worksheets}


def test_c92_solo_las_abiertas():
    """Criterio 13 (R92.3): solo cambian las abiertas; las etiquetas de opciones, los nombres de variable, los
    códigos y las propiedades del caso quedan como están, en los tres formatos."""
    from invoke.dominio import cuestionario as cq
    from invoke.servicios import exportacion as x

    d = _def_c92()
    assert cq.validar_definicion(d) == []
    orden, meta = x._variables(d, [RESPUESTAS_C92])
    assert {v for v in orden if meta[v].get("abierta")} == ABIERTAS_C92
    fijas = {"caso_id": 1, "identificador": "José-1", "origen": "marco", "area": "Peñarol", "guia": "Guía ñ",
             "encuestador_cierre": "María Núñez", "notas": "[2026-12-23 10:00 Ana] llamar a José", "ponderable": 1}
    fila = {**fijas, **x.valores(orden, meta, RESPUESTAS_C92, d, 1)}
    columnas = list(fijas) + orden
    original = copy.deepcopy(fila)
    filas = [fila]
    x.abiertas_en_mayuscula(filas, meta)
    assert {v: fila[v] for v in ABIERTAS_C92} == {
        "NOM": "JOSE MUÑOZ", "S.otro": "LA SEÑORA MARIA", "G.f": "PINGUINO", "T.f.c": "GUEMES", "T.f.e.otro": "ÑANDU",
        "P6[1]": "PEÑAROL", "P6[2]": "NACIONAL"}
    assert {k: v for k, v in fila.items() if k not in ABIERTAS_C92} == {k: v for k, v in original.items() if k not in ABIERTAS_C92}
    assert fila["S"] == "2" and fila["F"] == "2026-12-23" and fila["T.f.d"] == "2026-12-01" and fila["T.f.e"] == "9"
    # Un vacío o un número en una abierta quedan como están.
    otra = [{"NOM": None, "G.f": 7, "T.f.c": ""}]
    x.abiertas_en_mayuscula(otra, meta)
    assert otra == [{"NOM": None, "G.f": 7, "T.f.c": ""}]

    # CSV: los encabezados (nombres de variable) iguales; cambia solo el texto de las abiertas.
    sin, con = x.a_csv(columnas, [original]).decode("utf-8-sig"), x.a_csv(columnas, filas).decode("utf-8-sig")
    assert sin.splitlines()[0] == con.splitlines()[0]
    assert "JOSE MUÑOZ" in con and "José-1" in con and "llamar a José" in con and "María Núñez" in con
    # XLSX: la hoja diccionario (rótulos y etiquetas de opciones) es la misma con y sin la opción.
    h_sin, h_con = _hojas(x.a_xlsx(columnas, [original], meta)), _hojas(x.a_xlsx(columnas, filas, meta))
    assert h_sin["diccionario"] == h_con["diccionario"]
    assert ["S", "¿Conoce a José?", "1", "Sí, José"] in h_con["diccionario"]
    assert h_sin["datos"][0] == h_con["datos"][0] == columnas
    assert h_con["datos"][1][columnas.index("NOM")] == "JOSE MUÑOZ"
    # SAV: mismas etiquetas de variable y de valores; el string sale con Ñ.
    (df_sin, m_sin), (df_con, m_con) = _leer_sav(x.a_sav(columnas, [original], meta)), _leer_sav(x.a_sav(columnas, filas, meta))
    assert m_sin.column_names == m_con.column_names
    assert m_sin.column_labels == m_con.column_labels and m_sin.variable_value_labels == m_con.variable_value_labels
    assert m_con.variable_value_labels["S"] == {1.0: "Sí, José", 2.0: "Otro (Muñoz)"}
    assert df_con["NOM"].tolist() == ["JOSE MUÑOZ"] and df_con["P6_1"].tolist() == ["PEÑAROL"]
    assert df_con["identificador"].tolist() == ["José-1"]


def _completa_c92(esc, e, respuestas, nombre="José Pérez"):
    """Una completa del estudio, con su encuestador y una nota del caso."""
    from invoke.servicios import estacion
    from tests.test_c24_c33 import COMPLETA, CONTESTA, _caso_en_mano, _d, _llamada

    a = esc.usuario(nombre)
    c = _caso_en_mano(esc, a, e, identificador="Muñoz-1")
    ll = _llamada(esc, a, c)
    db.evento(esc.cur, "caso_nota", caso_id=c["id"], autor=a.uid, datos={"texto": "volver a llamar a José"})
    estacion.calificar_llamada(esc.cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(esc.cur, a, _d(c, ll, salida="acepta"))
    estacion.guardar_respuestas(esc.cur, a, c["id"], respuestas, ll)
    estacion.terminar_encuesta(esc.cur, a, _d(c, ll, codigo=COMPLETA))
    return c


def _cuestionario_c92():
    """El mínimo de siempre, con una abierta y un «otro» en SEXO."""
    d = _con_pregunta(id="NOM", tipo="texto", texto="Nombre")
    d["bloques"][0]["pantallas"][0]["preguntas"][0]["opciones"].append({"codigo": "3", "texto": "Otro, José", "otro": True})
    return d


def _filas_respuesta(cur, caso_id):
    cur.execute("SELECT id, variable, valor, registrada_en FROM invoke.respuesta WHERE caso_id = %s ORDER BY id", (caso_id,))
    hechos = cur.fetchall()
    cur.execute("SELECT * FROM invoke.respuesta_vigente WHERE caso_id = %s ORDER BY variable", (caso_id,))
    return hechos, cur.fetchall()


@pytest.mark.usefixtures("dsn_base")
def test_c92_no_toca_el_dato(cur, esc):
    """Criterio 14 (R92.2): exportar en mayúscula no cambia lo guardado en invoke.respuesta, en ningún formato."""
    from invoke.servicios import exportacion

    e = esc.estudio(_cuestionario_c92(), modo_discado="preview")
    c = _completa_c92(esc, e, {"SEXO": "3", "SEXO.otro": "señora", "NOTA": 4, "NOM": "José Muñoz"})
    antes = _filas_respuesta(cur, c["id"])
    assert {f["variable"]: f["valor"] for f in antes[0]}["NOM"] == "José Muñoz"
    sav = exportacion.exportar(cur, e["id"], "sav", mayusculas=True)
    df, _ = _leer_sav(sav[0])
    assert df["NOM"].tolist() == ["JOSE MUÑOZ"] and df["SEXO_otro"].tolist() == ["SEÑORA"]
    hojas = _hojas(exportacion.exportar(cur, e["id"], "xlsx", mayusculas=True)[0])
    assert "JOSE MUÑOZ" in hojas["datos"][1]
    csv_ = exportacion.exportar(cur, e["id"], "csv", mayusculas=True)
    assert "JOSE MUÑOZ" in csv_[0].decode("utf-8-sig") and csv_[2] == f"{e['codigo']}.csv"
    despues = _filas_respuesta(cur, c["id"])
    assert despues == antes                          # mismas filas, mismos ids, mismos valores
    assert {f["variable"]: f["valor"] for f in despues[1]}["NOM"] == "José Muñoz"


@pytest.mark.usefixtures("dsn_base")
def test_c92_la_exportacion_del_estudio(cur, esc, monkeypatch):
    """R92.1 y R92.3 por la ruta: con ?mayusculas=1 cambian solo las abiertas; las etiquetas, el identificador,
    la nota y el encuestador quedan; sin el parámetro el archivo es el de siempre; el encuestador sigue sin entrar."""
    import csv
    import io

    from invoke import api
    from invoke.enrutador import Peticion
    from invoke.servicios import exportacion

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    adm = esc.usuario("Adm", roles=("administrador",))
    enc = esc.usuario("Enc", roles=("encuestador",))
    e = esc.estudio(_cuestionario_c92(), modo_discado="preview")
    _completa_c92(esc, e, {"SEXO": "3", "SEXO.otro": "señora", "NOTA": 4, "NOM": "José Muñoz"})

    def pedir(u, query):
        r = api.despachar(Peticion("GET", f"/api/estudios/{e['id']}/exportar", query, b"", {"X-Dev-Uid": u.uid}))
        return r.estado, r.cuerpo

    st, cuerpo = pedir(adm, {"formato": "csv", "mayusculas": "1"})
    assert st == 200
    fila = next(csv.DictReader(io.StringIO(cuerpo.decode("utf-8-sig"))))
    assert (fila["NOM"], fila["SEXO.otro"], fila["SEXO"]) == ("JOSE MUÑOZ", "SEÑORA", "3")
    assert (fila["identificador"], fila["encuestador_cierre"]) == ("Muñoz-1", "José Pérez")
    assert fila["notas"].endswith("volver a llamar a José")
    st, sin = pedir(adm, {"formato": "csv"})
    assert st == 200 and sin == exportacion.exportar(cur, e["id"], "csv")[0]
    assert next(csv.DictReader(io.StringIO(sin.decode("utf-8-sig"))))["NOM"] == "José Muñoz"
    hojas = _hojas(pedir(adm, {"formato": "xlsx", "mayusculas": "1"})[1])
    assert hojas["diccionario"] == _hojas(pedir(adm, {"formato": "xlsx"})[1])["diccionario"]
    assert ["SEXO", "Sexo", "3", "Otro, José"] in hojas["diccionario"]
    assert pedir(enc, {"formato": "csv", "mayusculas": "1"})[0] == 403


# ─────────────────────────── C93 suplentes ───────────────────────────

# Lo que ya estaba (0003/0004) es el modo uno a uno; la 0044 empareja la reserva por estudio + ranura, agrega la guía de
# suplentes, los modos por cuota y libre, la anulación por estudio y el hecho suplente_activado.

def _guia_suplentes(cur, e, nombre="reserva", semilla=11):
    return db.uno(cur, """INSERT INTO invoke.guia (estudio_id, nombre, semilla, de_suplentes)
                          VALUES (%s, %s, %s, true) RETURNING id""", (e["id"], nombre, semilla))["id"]


def _activo(esc, caso):
    return esc.caso_estado(caso["id"])["activo"]


def _hechos(cur, e):
    return db.todos(cur, """SELECT * FROM invoke.evento WHERE estudio_id = %s AND tipo = 'suplente_activado'
                            ORDER BY id""", (e["id"],))


def _apartar(cur, caso):
    """El suplente que entró podría salir primero en la cola: se lo corre un día para que el test elija."""
    cur.execute("RESET ROLE")
    cur.execute("UPDATE invoke.caso_estado SET disponible_desde = now() + interval '1 day' WHERE caso_id = %s", (caso["id"],))
    cur.execute("SET ROLE invoke_app")


def _cae(cur, esc, a, caso, enc=4, tel=4):
    """El encuestador recibe ese caso y lo cierra (por omisión, Rechazada: activa_sustituto en el diccionario)."""
    from invoke.servicios import estacion

    assert estacion.siguiente_caso(cur, a)["id"] == caso["id"]
    esc.intento(a, caso, tel, enc, motivo="prueba" if enc in (7, 8) else None)
    assert esc.caso_estado(caso["id"])["estado"] == "cerrado"


@pytest.mark.usefixtures("dsn_base")
def test_c93_empareja_por_estudio(cur, esc):
    # Criterio 15: titular y suplente en guías distintas del mismo estudio (R93.4).
    from invoke.servicios import estacion

    e = esc.estudio(sustitutos_habilitados=True)
    a = esc.usuario()
    esc.sesion(a, e)
    t = esc.caso(e, identificador="T1")
    s = esc.caso(e, guia_id=_guia_suplentes(cur, e), sustituto="T1", grupo_sustituto=1)
    assert _activo(esc, t) and not _activo(esc, s), "la reserva nace inactiva"
    _cae(cur, esc, a, t)
    assert _activo(esc, s)
    assert estacion.siguiente_caso(cur, a)["id"] == s["id"]


@pytest.mark.usefixtures("dsn_base")
def test_c93_no_rompe_lo_anterior(cur, esc):
    # Criterio 16: los dos en la misma guía, como test_base::test_sustitutos (que no se tocó).
    from invoke.servicios import estacion

    e = esc.estudio(sustitutos_habilitados=True)
    a = esc.usuario()
    esc.sesion(a, e)
    t = esc.caso(e, sustituto="R1", grupo_sustituto=1)
    s = esc.caso(e, sustituto="R1", grupo_sustituto=2)
    assert _activo(esc, t) and not _activo(esc, s)
    _cae(cur, esc, a, t)
    assert _activo(esc, s)
    assert estacion.siguiente_caso(cur, a)["id"] == s["id"]
    [h] = _hechos(cur, e)
    assert h["caso_id"] == t["id"] and h["datos"]["entrante"] == s["id"]
    assert h["datos"]["modo"] == "uno_a_uno" and h["datos"]["ranura"] == "R1"


@pytest.mark.usefixtures("dsn_base")
def test_c93_cadena_ordenada(cur, esc):
    # Criterio 17: una ranura con dos suplentes los activa en orden (R93.5).
    e = esc.estudio(sustitutos_habilitados=True)
    a = esc.usuario()
    esc.sesion(a, e)
    t = esc.caso(e, identificador="T1")
    g = _guia_suplentes(cur, e)
    s2 = esc.caso(e, guia_id=g, sustituto="T1", grupo_sustituto=2)   # cargado antes, pero va segundo
    s1 = esc.caso(e, guia_id=g, sustituto="T1", grupo_sustituto=1)
    _cae(cur, esc, a, t)
    assert _activo(esc, s1) and not _activo(esc, s2)
    _cae(cur, esc, a, s1, enc=7)   # Interrumpida: también levanta en el diccionario
    assert _activo(esc, s2)
    h1, h2 = _hechos(cur, e)
    assert (h1["caso_id"], h1["datos"]["entrante"]) == (t["id"], s1["id"])
    assert (h2["caso_id"], h2["datos"]["entrante"]) == (s1["id"], s2["id"])
    assert h2["datos"]["disparo"] == {"tabla": "encuesta", "codigo": 7, "segun": "diccionario"}


@pytest.mark.usefixtures("dsn_base")
def test_c93_valida_el_titular(cur, esc):
    # Criterio 18 (R93.6): la ranura que no es de ningún titular se rechaza en la carga, con el motivo.
    from invoke.servicios import muestra

    adm = esc.usuario("Adm", roles=("administrador",))
    e = esc.estudio(sustitutos_habilitados=True)
    esc.caso(e, identificador="T1")
    esc.caso(e, sustituto="R9", grupo_sustituto=1)          # un titular de antes, con su ranura
    csv_ = ("telefono,sustituto,grupo_sustituto\n"
            "099000101,T1,1\n099000102,NOEXISTE,1\n099000103,,\n099000104,R9,2\n099000106,R9,1\n")
    r = muestra.cargar_guia(cur, e["id"], "reserva", csv_, adm.uid, de_suplentes=True)
    assert r["casos"] == 2
    motivos = {x["linea"]: x["motivo"] for x in r["rechazadas"]}
    # La 6: el titular R9 tiene orden 1 y elegir_suplente solo toma un orden mayor: no entraría nunca.
    assert motivos == {3: "la ranura «NOEXISTE» no corresponde a ningún titular del estudio",
                       4: "un suplente uno a uno necesita la ranura del titular (sustituto) y su orden (grupo_sustituto)",
                       6: "el orden 1 no sirve en la ranura «R9»: tiene que ser mayor que 1, el del titular o del último "
                          "suplente que entró; si no, no entraría nunca"}
    g = db.uno(cur, "SELECT de_suplentes FROM invoke.guia WHERE id = %s", (r["guia_id"],))
    assert g["de_suplentes"] is True
    cargada = db.uno(cur, "SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'muestra_cargada'", (e["id"],))
    assert cargada["datos"]["de_suplentes"] is True
    # Un identificador repetido entre titulares tampoco es una ranura.
    esc.caso(e, identificador="T2")
    esc.caso(e, identificador="T2")
    r = muestra.cargar_guia(cur, e["id"], "reserva 2", "telefono,sustituto,grupo_sustituto\n099000105,T2,1\n",
                            adm.uid, de_suplentes=True)
    assert r["casos"] == 0 and "corresponde a 2 titulares" in r["rechazadas"][0]["motivo"]
    # Sin suplentes en el estudio, o como lista externa, no se carga una reserva.
    otro = esc.estudio()
    with pytest.raises(ErrorHttp) as x:
        muestra.cargar_guia(cur, otro["id"], "reserva", csv_, adm.uid, de_suplentes=True)
    assert x.value.estado == 400 and "no usa suplentes" in x.value.mensaje
    with pytest.raises(ErrorHttp):
        muestra.cargar_guia(cur, e["id"], "externa", csv_, adm.uid, de_suplentes=True, origen="lista_externa")
    # La marca no cambia con casos cargados.
    _rechaza(cur, "UPDATE invoke.guia SET de_suplentes = false WHERE de_suplentes AND estudio_id = %s", (e["id"],))


def _reserva_ordenada(cur, esc, e, g, semilla, perfiles):
    """Un caso de la reserva por perfil, en orden_aleatorio creciente: el primer perfil queda primero
    en el orden. Cada perfil es (area, estrato, region)."""
    orden = db.todos(cur, """SELECT p AS posicion FROM generate_series(1, %s) p
                             ORDER BY invoke.orden_determinista(%s, p)""", (len(perfiles), semilla))
    casos = []
    for (area, estrato, region), o in zip(perfiles, orden):
        casos.append(_con_region(cur, esc.caso(e, guia_id=g, area=area, estrato=estrato, posicion=o["posicion"]), region))
    ordenes = [db.uno(cur, "SELECT orden_aleatorio FROM invoke.caso WHERE id = %s", (c["id"],))["orden_aleatorio"] for c in casos]
    assert ordenes == sorted(ordenes)
    return casos


def _con_region(cur, caso, region):
    p = db.uno(cur, "SELECT id FROM invoke.propiedad_guia WHERE clave = 'region'")
    cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_texto, valor_crudo)
                   VALUES (%s, %s, %s, %s)""", (caso["id"], p["id"], region, region))
    return caso


def _estudio_por_cuota(cur, esc):
    from invoke.servicios import propiedades

    adm = esc.usuario("Adm", roles=("administrador",))
    if not db.uno(cur, "SELECT 1 AS x FROM invoke.propiedad_guia WHERE clave = 'region'"):
        propiedades.crear(cur, adm, {"clave": "region", "etiqueta": "Región", "tipo": "texto"})
    e = esc.estudio(sustitutos_habilitados=True, modo_suplentes="cuota")
    a = esc.usuario()
    esc.sesion(a, e)
    return e, a


@pytest.mark.usefixtures("dsn_base")
def test_c93_cuota_coincide(cur, esc):
    # Criterio 19 (R93.7, R93.8): el elegido cae en las mismas celdas que el titular en todas las cuotas
    # activas de área y propiedad; entre los que coinciden, el de menor orden_aleatorio.
    e, a = _estudio_por_cuota(cur, esc)
    cuotas.crear(cur, e["id"], {"nombre": "norte", "objetivo": 9, "condicion": {"op": "==", "args": [{"guia": "region"}, "norte"]}})
    cuotas.crear(cur, e["id"], {"nombre": "centro", "objetivo": 9, "condicion": {"op": "==", "args": [{"guia": "area"}, "centro"]}})
    q = cuotas.crear(cur, e["id"], {"nombre": "estrato A", "objetivo": 9, "condicion": {"op": "==", "args": [{"guia": "estrato"}, "A"]}})
    cuotas.actualizar(cur, q["id"], {"activa": False})   # inactiva: no pesa
    t = _con_region(cur, esc.caso(e, area="centro", estrato="A"), "norte")
    otra_region, otra_area, elegido, despues = _reserva_ordenada(cur, esc, e, _guia_suplentes(cur, e, semilla=29), 29, [
        ("centro", "A", "sur"), ("norte", "A", "norte"), ("centro", "B", "norte"), ("centro", "A", "norte")])
    _cae(cur, esc, a, t)
    [h] = _hechos(cur, e)
    assert h["datos"]["entrante"] == elegido["id"]
    assert h["datos"]["modo"] == "cuota" and h["datos"]["como_libre"] is False
    assert _activo(esc, elegido) and not any(_activo(esc, c) for c in (otra_region, otra_area, despues))


@pytest.mark.usefixtures("dsn_base")
def test_c93_cuota_por_pregunta_se_ignora(cur, esc):
    # Criterio 20 (R93.7): una cuota por pregunta no participa; si solo hay de esas, elige como el libre.
    from invoke.servicios import estudios

    e, a = _estudio_por_cuota(cur, esc)
    cuotas.crear(cur, e["id"], {"nombre": "mujeres", "objetivo": 9, "condicion": _cond("SEXO", "2")})
    sup = estudios.obtener(cur, e["id"])["suplentes"]
    assert sup["solo_cuotas_por_pregunta"] is True and sup["cuotas_de_pool"] == 0
    t = esc.caso(e, area="centro")
    primero, _ = _reserva_ordenada(cur, esc, e, _guia_suplentes(cur, e, semilla=31), 31, [("sur", None, "x"), ("centro", None, "x")])
    _cae(cur, esc, a, t)
    [h] = _hechos(cur, e)
    assert h["datos"]["entrante"] == primero["id"] and h["datos"]["como_libre"] is True
    # Con una cuota de pool además, la de pregunta sigue sin pesar: entra el primero que coincide en el área.
    e, a = _estudio_por_cuota(cur, esc)
    cuotas.crear(cur, e["id"], {"nombre": "mujeres", "objetivo": 9, "condicion": _cond("SEXO", "2")})
    cuotas.crear(cur, e["id"], {"nombre": "centro", "objetivo": 9, "condicion": {"op": "==", "args": [{"guia": "area"}, "centro"]}})
    assert estudios.obtener(cur, e["id"])["suplentes"]["solo_cuotas_por_pregunta"] is False
    t = esc.caso(e, area="centro")
    _, elegido = _reserva_ordenada(cur, esc, e, _guia_suplentes(cur, e, semilla=31), 31, [("sur", None, "x"), ("centro", None, "x")])
    _cae(cur, esc, a, t)
    [h] = _hechos(cur, e)
    assert h["datos"]["entrante"] == elegido["id"] and h["datos"]["como_libre"] is False


@pytest.mark.usefixtures("dsn_base")
def test_c93_anulacion_por_estudio(cur, esc):
    # Criterio 21 (R93.10): la anulación del estudio manda sobre activa_sustituto del diccionario.
    from invoke.servicios import estudios

    adm = esc.usuario("Adm", roles=("administrador",))
    e = esc.estudio(sustitutos_habilitados=True, tope_intentos_caso=1)
    a = esc.usuario()
    esc.sesion(a, e)
    r = estudios.actualizar(cur, e["id"], {"condiciones_suplente": [
        {"tabla": "encuesta", "codigo": 4, "levanta": False},     # Rechazada: el diccionario dice sí
        {"tabla": "encuesta", "codigo": 8, "levanta": True},      # No cumple condición: el diccionario dice no
        {"tabla": "telefono", "codigo": 7, "levanta": True}]}, adm.uid)   # Fuera de servicio, al agotar intentos
    vale = {(c["tabla"], c["codigo"]): (c["diccionario"], c["anulacion"], c["vale"]) for c in r["suplentes"]["condiciones"]}
    assert vale[("encuesta", 4)] == (True, False, False) and vale[("encuesta", 8)] == (False, True, True)
    assert vale[("encuesta", 7)] == (True, None, True) and vale[("telefono", 7)] == (False, True, True)
    assert ("encuesta", 5) not in vale and ("telefono", 4) not in vale, "solo las disposiciones que cierran"
    mod = db.uno(cur, """SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado'
                         ORDER BY id DESC LIMIT 1""", (e["id"],))
    assert len(mod["datos"]["cambios"]["condiciones_suplente"]) == 3
    g = _guia_suplentes(cur, e)

    def par(n):   # de a uno, para que la cola entregue ese titular
        return esc.caso(e, identificador=f"T{n}"), esc.caso(e, guia_id=g, sustituto=f"T{n}", grupo_sustituto=1)

    t1, s1 = par(1)
    _cae(cur, esc, a, t1, enc=4)
    assert not _activo(esc, s1) and _hechos(cur, e) == []
    t2, s2 = par(2)
    _cae(cur, esc, a, t2, enc=8)
    assert _activo(esc, s2)
    _apartar(cur, s2)
    t3, s3 = par(3)
    _cae(cur, esc, a, t3, tel=7, enc=None)   # tope de intentos = 1: se cierra con la 7
    assert esc.caso_estado(t3["id"])["motivo_cierre"] == "tope_intentos" and _activo(esc, s3)
    disparos = [(h["caso_id"], h["datos"]["disparo"]) for h in _hechos(cur, e)]
    assert disparos == [(t2["id"], {"tabla": "encuesta", "codigo": 8, "segun": "estudio"}),
                        (t3["id"], {"tabla": "telefono", "codigo": 7, "segun": "estudio"})]
    # null vuelve al diccionario; una disposición que no cierra no se anula.
    estudios.actualizar(cur, e["id"], {"condiciones_suplente": [{"tabla": "encuesta", "codigo": 4, "levanta": None}]}, adm.uid)
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.estudio_condicion_suplente WHERE estudio_id = %s", (e["id"],))["n"] == 2
    with pytest.raises(ErrorHttp) as x:
        estudios.actualizar(cur, e["id"], {"condiciones_suplente": [{"tabla": "encuesta", "codigo": 5, "levanta": True}]}, adm.uid)
    assert x.value.estado == 400
    _rechaza(cur, "INSERT INTO invoke.estudio_condicion_suplente VALUES (%s, 'telefono', 4, true)", (e["id"],))


@pytest.mark.usefixtures("dsn_base")
def test_c93_desconectado_espera_al_cierre(cur, esc):
    # Decisión de C93: el relevo se evalúa al cerrarse el caso. La 8 «Desconectado» (reintentable, levanta
    # en el diccionario) ya no trae al suplente con el titular todavía en la cola; sí cuando con ella se
    # agotan los intentos.
    from invoke.servicios import estacion

    e = esc.estudio(sustitutos_habilitados=True, tope_intentos_caso=2)
    a = esc.usuario()
    esc.sesion(a, e)
    t = esc.caso(e, identificador="T1")
    s = esc.caso(e, guia_id=_guia_suplentes(cur, e), sustituto="T1", grupo_sustituto=1)
    assert estacion.siguiente_caso(cur, a)["id"] == t["id"]
    esc.intento(a, t, 8)
    assert esc.caso_estado(t["id"])["estado"] != "cerrado" and not _activo(esc, s) and _hechos(cur, e) == []
    cur.execute("UPDATE invoke.regla_reintento SET espera_min = 0 WHERE estudio_id = %s", (e["id"],))
    cur.execute("RESET ROLE")
    cur.execute("UPDATE invoke.caso_estado SET disponible_desde = now() - interval '1 day' WHERE caso_id = %s", (t["id"],))
    cur.execute("SET ROLE invoke_app")
    _cae(cur, esc, a, t, tel=8, enc=None)
    assert _activo(esc, s) and _hechos(cur, e)[0]["datos"]["motivo_cierre"] == "tope_intentos"


@pytest.mark.usefixtures("dsn_base")
def test_c93_el_modo_se_congela(cur, esc):
    # Criterio 22 (R93.2): con el estudio empezado (la primera llamada), el modo no cambia.
    from invoke.servicios import estacion, estudios

    adm = esc.usuario("Adm", roles=("administrador",))
    e = esc.estudio(sustitutos_habilitados=True)
    assert estudios.obtener(cur, e["id"])["suplentes"]["modo_fijo_desde"] is None
    assert estudios.actualizar(cur, e["id"], {"modo_suplentes": "libre"}, adm.uid)["modo_suplentes"] == "libre"
    with pytest.raises(ErrorHttp) as x:
        estudios.actualizar(cur, e["id"], {"modo_suplentes": "mezcla"}, adm.uid)
    assert x.value.estado == 400
    a = esc.usuario()
    esc.sesion(a, e)
    c = esc.caso(e)
    assert estacion.siguiente_caso(cur, a)["id"] == c["id"]
    estacion.llamar(cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})
    assert estudios.obtener(cur, e["id"])["suplentes"]["modo_fijo_desde"] is not None
    with pytest.raises(ErrorHttp) as x:
        estudios.actualizar(cur, e["id"], {"modo_suplentes": "cuota"}, adm.uid)
    assert x.value.estado == 409 and "quedó fijo con la primera llamada" in x.value.mensaje
    # Mandar el mismo modo (la pantalla manda todo con «Guardar») no es un cambio.
    estudios.actualizar(cur, e["id"], {"modo_suplentes": "libre", "nombre": "otro nombre"}, adm.uid)
    _rechaza(cur, "UPDATE invoke.estudio SET modo_suplentes = 'uno_a_uno' WHERE id = %s", (e["id"],))


@pytest.mark.usefixtures("dsn_base")
def test_c93_queda_el_hecho(cur, esc):
    # Criterio 23 (R93.11): cada relevo es un suplente_activado con el caído, el que entra y el modo.
    e = esc.estudio(sustitutos_habilitados=True)
    a = esc.usuario()
    esc.sesion(a, e)
    t = esc.caso(e, identificador="T1")
    g = _guia_suplentes(cur, e)
    s = esc.caso(e, guia_id=g, sustituto="T1", grupo_sustituto=1)
    sin_usar = esc.caso(e, guia_id=g, sustituto="T1", grupo_sustituto=2)
    _cae(cur, esc, a, t)
    [h] = _hechos(cur, e)
    disp = db.uno(cur, """SELECT * FROM invoke.evento WHERE caso_id = %s AND tipo = 'disposicion_encuesta'""", (t["id"],))
    assert h["caso_id"] == t["id"] and h["autor"] == "sistema" and h["ocurrido_en"] == disp["ocurrido_en"]
    d = h["datos"]
    assert d["caso_caido"] == t["id"] and d["entrante"] == s["id"] and d["modo"] == "uno_a_uno"
    assert d["disparo"] == {"tabla": "encuesta", "codigo": 4, "segun": "diccionario"} and d["evento"] == disp["id"]
    assert d["motivo_cierre"] == "disposicion_final"
    # La proyección se reconstruye desde los hechos: el que entró sigue activo, la reserva sin usar no.
    cur.execute("RESET ROLE")
    for c in (s, sin_usar, t):
        cur.execute("SELECT invoke.reconstruir_caso_estado(%s)", (c["id"],))
    cur.execute("SET ROLE invoke_app")
    assert _activo(esc, s) and not _activo(esc, sin_usar)
    # Un solo relevo por caído, y el hecho lo escribe la base, no la aplicación.
    _rechaza(cur, "INSERT INTO invoke.evento (tipo, caso_id, autor, datos) VALUES ('suplente_activado', %s, 'sistema', %s)",
             (t["id"], db.Jsonb({"entrante": sin_usar["id"]})), psycopg.errors.UniqueViolation)
    otro = esc.caso(e)
    _apartar(cur, s)
    _cae(cur, esc, a, otro, enc=8)   # No cumple condición: no levanta
    with pytest.raises(psycopg.errors.RaiseException, match="lo escribe la base"):
        with cur.connection.transaction():
            cur.execute("INSERT INTO invoke.evento (tipo, caso_id, autor, datos) VALUES ('suplente_activado', %s, 'sistema', '{}')",
                        (otro["id"],))
    # La aplicación no escribe la proyección: activar a mano no se puede.
    _rechaza(cur, "UPDATE invoke.caso_estado SET activo = true WHERE caso_id = %s", (sin_usar["id"],),
             psycopg.errors.InsufficientPrivilege)


@pytest.mark.usefixtures("dsn_base")
def test_c93_sin_suplentes(cur, esc):
    # Criterio 24 (R93.12): sin candidato el caso queda cerrado y el tablero cuenta el no cubierto.
    import io

    from openpyxl import load_workbook

    from invoke.servicios import tablero, tablero_excel

    e = esc.estudio(sustitutos_habilitados=True, modo_suplentes="libre")
    a = esc.usuario()
    esc.sesion(a, e)
    t = esc.caso(e)
    _guia_suplentes(cur, e)   # la reserva existe pero está vacía
    _cae(cur, esc, a, t)
    [h] = _hechos(cur, e)
    assert h["caso_id"] == t["id"] and h["datos"]["entrante"] is None and h["datos"]["modo"] == "libre"
    sup = tablero.muestra(cur, e["id"])["suplentes"]
    assert (sup["pedidos"], sup["cubiertos"], sup["no_cubiertos"], sup["reserva"], sup["reserva_sin_usar"]) == (1, 0, 1, 0, 0)
    assert sup["aviso"].startswith("Se pidió un reemplazo que no se pudo cubrir")
    libro = load_workbook(io.BytesIO(tablero_excel.muestra(tablero.muestra(cur, e["id"]))[0]))
    filas = {r[0]: r[1] for r in libro["Suplentes"].iter_rows(values_only=True)}
    assert filas["Reemplazos pedidos"] == 1 and filas["No cubiertos"] == 1
    # Con reserva, el pedido se cubre y la reserva sin usar baja; un estudio sin suplentes no trae el bloque.
    g = _guia_suplentes(cur, e, nombre="reserva 2")
    s1, s2 = esc.caso(e, guia_id=g), esc.caso(e, guia_id=g)
    t2 = esc.caso(e)
    _cae(cur, esc, a, t2)
    sup = tablero.muestra(cur, e["id"])["suplentes"]
    assert (sup["pedidos"], sup["cubiertos"], sup["no_cubiertos"], sup["reserva"], sup["reserva_sin_usar"]) == (2, 1, 1, 2, 1)
    from invoke.servicios import estudios

    guias = {x["id"]: x for x in estudios.obtener(cur, e["id"])["guias"]}
    assert guias[g]["sin_usar"] == 1 and guias[e["guia_id"]]["sin_usar"] is None
    assert s1 and s2
    assert tablero.muestra(cur, esc.estudio()["id"])["suplentes"] is None


@pytest.mark.usefixtures("dsn_base")
def test_c93_ranuras_repetidas_entre_guias(cur, esc):
    """Un estudio de antes con dos guías titulares que numeran sus ranuras cada una (A y B, las dos con la
    ranura 5 y su cadena): cuando cae el titular de B entra el suplente de B, no el de A (que tiene id menor),
    y cargar la guía B no le desactiva a A el suplente que ya había entrado antes de la 0044 (sin hecho).
    Entre guías titulares la clave sigue siendo guía + ranura; estudio + ranura es para la reserva (R93.4)."""
    e = esc.estudio(sustitutos_habilitados=True)
    a = esc.usuario()
    esc.sesion(a, e)
    gb = db.uno(cur, "INSERT INTO invoke.guia (estudio_id, nombre, semilla) VALUES (%s, 'B', 5) RETURNING id",
                (e["id"],))["id"]
    ta = esc.caso(e, sustituto="5", grupo_sustituto=1)
    sa = esc.caso(e, sustituto="5", grupo_sustituto=2)
    # sA entró por un relevo de antes de la 0044: la proyección, sin hecho.
    cur.execute("RESET ROLE")
    cur.execute("UPDATE invoke.caso_estado SET activo = true WHERE caso_id = %s", (sa["id"],))
    cur.execute("SET ROLE invoke_app")
    tb = esc.caso(e, guia_id=gb, sustituto="5", grupo_sustituto=1)
    sb = esc.caso(e, guia_id=gb, sustituto="5", grupo_sustituto=2)
    assert _activo(esc, ta) and _activo(esc, sa), "cargar B no toca la cadena de A"
    assert _activo(esc, tb) and not _activo(esc, sb)
    _apartar(cur, ta)
    _apartar(cur, sa)
    _cae(cur, esc, a, tb)
    [h] = _hechos(cur, e)
    assert (h["caso_id"], h["datos"]["entrante"]) == (tb["id"], sb["id"])
    assert _activo(esc, sb)
    # Una reserva que nombra la ranura 5 no sabe a qué guía va: se rechaza en la carga.
    from invoke.servicios import muestra

    adm = esc.usuario("Adm", roles=("administrador",))
    r = muestra.cargar_guia(cur, e["id"], "reserva", "telefono,sustituto,grupo_sustituto\n099000301,5,3\n",
                            adm.uid, de_suplentes=True)
    assert r["casos"] == 0
    assert r["rechazadas"][0]["motivo"] == "la ranura «5» está en 2 guías titulares del estudio: no se sabe a qué titular reemplaza"


@pytest.mark.usefixtures("dsn_base")
def test_c93_la_carga_rechaza_al_suplente_que_no_entraria(cur, esc):
    """R93.6 («si no, queda un suplente que no va a entrar nunca y nadie se entera»): además de la ranura
    que no existe, la carga rechaza el suplente cuyo titular ya cerró sin nadie de su cadena en campo (no
    hubo pedido: todavía no había reserva) y el que repite el orden de otro de la cadena."""
    from invoke.servicios import muestra, tablero

    adm = esc.usuario("Adm", roles=("administrador",))
    e = esc.estudio(sustitutos_habilitados=True)
    a = esc.usuario()
    esc.sesion(a, e)
    t1 = esc.caso(e, identificador="T1")
    _apartar(cur, esc.caso(e, identificador="T2"))
    _cae(cur, esc, a, t1)              # cae sin reserva cargada: no hay ranura que lo nombre, no hay pedido
    assert _hechos(cur, e) == []
    r = muestra.cargar_guia(cur, e["id"], "reserva",
                            "telefono,sustituto,grupo_sustituto\n099000401,T1,1\n099000402,T2,1\n099000403,T2,1\n",
                            adm.uid, de_suplentes=True)
    assert r["casos"] == 1
    motivos = {x["linea"]: x["motivo"] for x in r["rechazadas"]}
    assert motivos == {
        2: "el titular de la ranura «T1» ya cerró y no queda nadie de su cadena en campo: el suplente no entraría nunca",
        4: "la ranura «T2» ya tiene un caso con orden 1: con el mismo orden, el segundo no entraría nunca"}
    sup = tablero.muestra(cur, e["id"])["suplentes"]
    assert (sup["pedidos"], sup["reserva"], sup["reserva_sin_usar"]) == (0, 1, 1)


def test_c93_dos_caidas_y_la_primera_se_deshace(dsn_base):
    """Dos titulares caen a la vez y hay un solo suplente. La primera caída lo toma y se deshace (corte de
    conexión, un error después): la segunda tiene que esperarla y llevárselo, no escribir un «no cubierto»
    (un hecho inmutable) mientras el suplente sigue en la reserva. Con commit de la primera, la segunda no
    lo vuelve a tomar: queda (T1, s) y (T2, sin cubrir)."""
    import threading

    from psycopg.rows import dict_row

    from invoke.servicios import estacion
    from tests.conftest import Escenario

    def nueva():
        c = psycopg.connect(dsn_base, row_factory=dict_row)
        c.execute("SET ROLE invoke_app")
        return c

    for fin in ("rollback", "commit"):
        c0 = nueva()
        cur0 = c0.cursor()
        db.usar_conexion(c0)
        try:
            esc = Escenario(cur0)
            e = esc.estudio(sustitutos_habilitados=True, modo_suplentes="libre")
            a1, a2 = esc.usuario(), esc.usuario()
            esc.sesion(a1, e)
            esc.sesion(a2, e)
            t1, t2 = esc.caso(e), esc.caso(e)
            s = esc.caso(e, guia_id=_guia_suplentes(cur0, e))
            llamadas = {}
            for u in (a1, a2):
                x = estacion.siguiente_caso(cur0, u)
                tel = db.uno(cur0, "SELECT id FROM invoke.telefono WHERE caso_id = %s", (x["id"],))["id"]
                r = estacion.llamar(cur0, u, {"caso_id": x["id"], "telefono_id": tel})
                db.evento(cur0, "llamada_conectada", caso_id=x["id"], llamada_id=r["llamada_id"], participante_id=u.participante_id)
                db.evento(cur0, "llamada_finalizada", caso_id=x["id"], llamada_id=r["llamada_id"],
                          participante_id=u.participante_id, datos={"causa": 16})
                llamadas[u.uid] = (x["id"], r["llamada_id"])
            c0.commit()
        finally:
            db.usar_conexion(None)

        def caer(conn, u):
            caso_id, llamada_id = llamadas[u.uid]
            estacion.finalizar(conn.cursor(), u, {"caso_id": caso_id, "llamada_id": llamada_id,
                                                  "disposicion_telefono": 4, "disposicion_encuesta": 4})

        ca, cb = nueva(), nueva()
        caer(ca, a1)                                 # la primera tomó al suplente y no confirmó
        error = []

        def segunda():
            try:
                caer(cb, a2)
                cb.commit()
            except Exception as ex:                  # noqa: BLE001 - el test lo muestra abajo
                error.append(ex)

        h = threading.Thread(target=segunda)
        h.start()
        h.join(1.5)
        assert h.is_alive(), "la segunda caída espera a la primera en lugar de saltear al suplente"
        ca.rollback() if fin == "rollback" else ca.commit()
        h.join(30)
        assert not error, error
        hechos = [(x["caso_id"], x["datos"]["entrante"]) for x in db.todos(cur0, """
            SELECT * FROM invoke.evento WHERE estudio_id = %s AND tipo = 'suplente_activado' ORDER BY id""", (e["id"],))]
        caido1, caido2 = llamadas[a1.uid][0], llamadas[a2.uid][0]
        if fin == "rollback":
            assert hechos == [(caido2, s["id"])]
        else:
            assert hechos == [(caido1, s["id"]), (caido2, None)]
        assert db.uno(cur0, "SELECT activo FROM invoke.caso_estado WHERE caso_id = %s", (s["id"],))["activo"] is True
        assert {t1["id"], t2["id"]} == {caido1, caido2}
        for c in (ca, cb, c0):
            c.close()


# ─────────────────────────── C94 duración neta ───────────────────────────

def _intento_en(cur, caso, u, t, segundos, *, tel=4, enc=None, del_discador=False):
    """Un intento entre t y t + segundos: originada, conectada (con participante), finalizada y sus disposiciones."""
    import uuid

    ll = str(uuid.uuid4())
    _ev(cur, "llamada_originada", caso, None if del_discador else u, t, llamada_id=ll,
        datos={"numero": caso["numero"], "modo": "preview", "tipo": "encuesta"})
    _ev(cur, "llamada_conectada", caso, u, t, llamada_id=ll)
    _ev(cur, "llamada_finalizada", caso, u, _t(t, segundos - 1), llamada_id=ll, datos={"causa": 16})
    if tel is not None:
        _ev(cur, "disposicion_telefono", caso, u, _t(t, segundos if enc is None else segundos - 1), llamada_id=ll, datos={"codigo": tel})
    if enc is not None:
        _ev(cur, "disposicion_encuesta", caso, u, _t(t, segundos), llamada_id=ll, datos={"codigo": enc})
    return ll


@pytest.mark.usefixtures("dsn_base")
def test_c94_suma_los_tramos(cur, esc):
    """Criterio 25: un caso que pasa por tres encuestadores suma los tres tramos: A lo suelta a los 60 s, B a los 120 y
    C lo cierra con una completa (la disposición de encuesta que cierra es el fin; no hay caso_cerrado) a los 100. La
    exportación lo trae en segundos enteros (R94.3). Y si A vuelve al caso, son dos tramos de A, sumados."""
    from invoke.servicios import exportacion

    e = esc.estudio()
    a, b, c = esc.usuario(), esc.usuario(), esc.usuario()
    caso, otro = esc.caso(e), esc.caso(e)
    t0 = _t(_ahora(cur), -7200)
    for u in (a, b, c):
        _en_sesion(cur, e, u, t0)
    _ev(cur, "caso_asignado", caso, a, _t(t0, 0))
    _ev(cur, "caso_liberado", caso, a, _t(t0, 60))
    _ev(cur, "caso_asignado", caso, b, _t(t0, 100))
    _ev(cur, "caso_liberado", caso, b, _t(t0, 220))
    _ev(cur, "caso_asignado", caso, c, _t(t0, 300))
    _intento_en(cur, caso, c, _t(t0, 320), 80, tel=4, enc=3)
    r = _reloj(cur, e)
    assert [(k[1], f["neta_s"]) for k, f in r.items() if k[0] == caso["id"]] == [
        (a.participante_id, 60), (b.participante_id, 120), (c.participante_id, 100)]
    _, filas, meta = exportacion.datos(cur, e["id"], solo_completas=False)
    netas = {f["caso_id"]: f["duracion_neta_s"] for f in filas}
    assert netas[caso["id"]] == 280 and isinstance(netas[caso["id"]], int)
    assert meta["duracion_neta_s"]["numerica"]
    # A vuelve: dos tramos de A en el mismo caso.
    _ev(cur, "caso_asignado", otro, a, _t(t0, 1000))
    _ev(cur, "caso_liberado", otro, a, _t(t0, 1030))
    _ev(cur, "caso_asignado", otro, a, _t(t0, 1100))
    _intento_en(cur, otro, a, _t(t0, 1110), 40, tel=6)          # 6 «No contesta», reintentable: lo suelta
    f = _reloj(cur, e)[(otro["id"], a.participante_id)]
    assert (f["tramos"], f["neta_s"]) == (2, 30 + 50)
    _, filas, _ = exportacion.datos(cur, e["id"], solo_completas=False)
    assert {x["caso_id"]: x["duracion_neta_s"] for x in filas}[otro["id"]] == 80


@pytest.mark.usefixtures("dsn_base")
def test_c94_sin_trabajo_es_nulo(cur, esc):
    """Criterio 26: un caso que nadie trabajó exporta vacío, no cero (en el CSV la celda vacía, en el .sav un valor
    perdido de una variable numérica); uno asignado y soltado en el mismo instante sí es 0."""
    import pandas as pd
    import pyreadstat

    from invoke.servicios import exportacion

    e = esc.estudio()
    a = esc.usuario()
    nadie, cero = esc.caso(e), esc.caso(e)
    t0 = _t(_ahora(cur), -3600)
    _en_sesion(cur, e, a, t0)
    _ev(cur, "caso_asignado", cero, a, _t(t0, 10))
    _ev(cur, "caso_liberado", cero, a, _t(t0, 10))
    columnas, filas, meta = exportacion.datos(cur, e["id"], solo_completas=False)
    netas = {f["caso_id"]: f["duracion_neta_s"] for f in filas}
    assert netas[nadie["id"]] is None and netas[cero["id"]] == 0
    texto = exportacion.a_csv(columnas, filas).decode("utf-8-sig").splitlines()
    i = texto[0].split(",").index("duracion_neta_s")
    por_caso = {int(x.split(",")[0]): x.split(",")[i] for x in texto[1:]}
    assert por_caso[nadie["id"]] == "" and por_caso[cero["id"]] == "0"
    # Un estudio sin ningún caso trabajado: la columna sigue siendo numérica en el .sav, toda perdida.
    solo = [f for f in filas if f["caso_id"] == nadie["id"]]
    import os
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "x.sav")
        with open(ruta, "wb") as fh:
            fh.write(exportacion.a_sav(columnas, solo, meta))
        df, m = pyreadstat.read_sav(ruta)
    col = [k for k, v in m.column_names_to_labels.items() if v and v.startswith("Duración neta")][0]
    assert m.readstat_variable_types[col] == "double" and pd.isna(df[col][0])


@pytest.mark.usefixtures("dsn_base")
def test_c94_la_escucha_no_suma(cur, esc):
    """Criterio 27: escuchar una llamada no es trabajar el caso. Los eventos de escucha (con el participante del
    encuestador, la llamada y sin caso, como los escribe supervision.escuchar) y la sesión de escucha del supervisor
    no cambian nada, y el supervisor no tiene fila."""
    e = esc.estudio()
    a = esc.usuario()
    sup = esc.usuario("Sup", roles=("supervisor",))
    caso = esc.caso(e)
    t0 = _t(_ahora(cur), -3600)
    _en_sesion(cur, e, a, t0)
    _ev(cur, "caso_asignado", caso, a, _t(t0, 10))
    ll = _intento_en(cur, caso, a, _t(t0, 20), 200, tel=4, enc=3)
    antes = _reloj(cur, e)
    _en_sesion(cur, e, sup, _t(t0, 30), estado="pausa", escucha=True)
    db.evento(cur, "escucha_iniciada", estudio_id=e["id"], participante_id=a.participante_id, llamada_id=ll,
              autor=sup.uid, ocurrido_en=_t(t0, 40), datos={"supervisor": sup.uid})
    db.evento(cur, "escucha_finalizada", estudio_id=e["id"], participante_id=a.participante_id, llamada_id=ll,
              autor=sup.uid, ocurrido_en=_t(t0, 150), datos={"supervisor": sup.uid})
    despues = _reloj(cur, e)
    assert despues == antes and list(antes) == [(caso["id"], a.participante_id)]
    assert antes[(caso["id"], a.participante_id)]["neta_s"] == 210
    sesiones_sup = db.todos(cur, """SELECT * FROM invoke.reloj_tramos(ARRAY[%s]::bigint[], '-infinity', clock_timestamp())
                                    WHERE participante_id = %s""", (e["id"], sup.participante_id))
    assert sesiones_sup == []


@pytest.mark.usefixtures("dsn_base")
def test_c94_predictivo_arranca_en_la_conexion(cur, esc):
    """Power y predictivo no escriben caso_asignado: el caso pasa al encuestador con la llamada_conectada. Sin esto un
    estudio predictivo exportaría todo vacío."""
    e = esc.estudio(modo_discado="predictivo")
    a = esc.usuario()
    caso = esc.caso(e)
    t0 = _t(_ahora(cur), -3600)
    _en_sesion(cur, e, a, t0)
    _intento_en(cur, caso, a, _t(t0, 100), 90, tel=4, enc=3, del_discador=True)
    f = _reloj(cur, e)[(caso["id"], a.participante_id)]
    assert (f["tramos"], f["asignado_s"], f["neta_s"]) == (1, 90, 90)


@pytest.mark.usefixtures("dsn_base")
def test_c94_fin_de_sesion_corta_el_tramo(cur, esc):
    """«O el fin de su sesión»: el que cierra la sesión con el caso en llamada lo sigue teniendo y lo clasifica al
    volver; el hueco entre las dos sesiones no cuenta. Y un tramo todavía abierto cuenta hasta el corte."""
    import uuid

    e = esc.estudio()
    a = esc.usuario()
    caso = esc.caso(e)
    t0 = _t(_ahora(cur), -3600)
    _en_sesion(cur, e, a, t0)
    s1 = db.uno(cur, "SELECT sesion_id FROM invoke.participante_estado WHERE participante_id = %s", (a.participante_id,))["sesion_id"]
    _ev(cur, "caso_asignado", caso, a, _t(t0, 0))
    db.evento(cur, "sesion_finalizada", estudio_id=e["id"], participante_id=a.participante_id, ocurrido_en=_t(t0, 100),
              datos={"sesion_id": str(s1), "motivo": "cierre"})
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=a.participante_id, ocurrido_en=_t(t0, 400),
              datos={"sesion_id": str(uuid.uuid4())})
    _ev(cur, "caso_liberado", caso, a, _t(t0, 450))
    f = _reloj(cur, e)[(caso["id"], a.participante_id)]
    assert (f["tramos"], f["asignado_s"]) == (1, 150)
    piezas = db.todos(cur, """SELECT * FROM invoke.reloj_tramos(ARRAY[%s]::bigint[], '-infinity', clock_timestamp())
                              WHERE clase = 'asignado'""", (e["id"],))
    assert len(piezas) == 2 and len({p["tramo_id"] for p in piezas}) == 1
    otro = esc.caso(e)
    _ev(cur, "caso_asignado", otro, a, _t(t0, 500))
    corte = _t(t0, 800)
    f = db.uno(cur, "SELECT * FROM invoke.reloj_caso(%s, '-infinity', %s) WHERE caso_id = %s", (e["id"], corte, otro["id"]))
    assert f["asignado_s"] == 300
    abiertos = db.todos(cur, """SELECT abierto FROM invoke.reloj_tramos(ARRAY[%s]::bigint[], '-infinity', %s)
                                WHERE clase = 'asignado' AND caso_id = %s""", (e["id"], corte, otro["id"]))
    assert abiertos == [{"abierto": True}]


@pytest.mark.usefixtures("dsn_base")
def test_c94_tablero(cur, esc):
    """R94.6: el promedio por estudio y por encuestador, donde están los otros indicadores de productividad (el
    tablero de la sala, la misma función que el reporte de productividad, y su Excel)."""
    import io

    from openpyxl import load_workbook

    from invoke.servicios import reportes, tablero, tablero_excel

    e = esc.estudio()
    a, b = esc.usuario(), esc.usuario()
    c1, c2, c3 = esc.caso(e), esc.caso(e), esc.caso(e)
    t0 = _t(_ahora(cur), -3000)
    _en_sesion(cur, e, a, t0)
    _en_sesion(cur, e, b, t0)
    _ev(cur, "caso_asignado", c1, a, _t(t0, 0))
    _ev(cur, "caso_liberado", c1, a, _t(t0, 100))
    _ev(cur, "caso_asignado", c2, a, _t(t0, 200))
    _ev(cur, "caso_liberado", c2, a, _t(t0, 500))
    _ev(cur, "caso_asignado", c1, b, _t(t0, 600))
    _ev(cur, "caso_liberado", c1, b, _t(t0, 650))
    dias = db.uno(cur, """SELECT (now() AT TIME ZONE zona_horaria)::date::text AS hoy,
                                 (now() AT TIME ZONE zona_horaria)::date - 1 || '' AS ayer
                          FROM invoke.estudio WHERE id = %s""", (e["id"],))
    d = tablero.sala(cur, e["id"], dias["ayer"], dias["hoy"])
    # Por estudio: (100 + 50 de c1) + 300 de c2 = 450 en 2 casos → 225. No es el promedio de los promedios (200 y 50).
    assert d["duracion_neta"] == {"casos": 2, "media_s": 225}
    por = {f["participante_id"]: f for f in d["productividad"]}
    assert (por[a.participante_id]["casos_trabajados"], por[a.participante_id]["duracion_neta_media_s"]) == (2, 200)
    assert (por[b.participante_id]["casos_trabajados"], por[b.participante_id]["duracion_neta_media_s"]) == (1, 50)
    assert reportes.productividad(cur, e["id"], d["periodo"]["t0"].isoformat(), d["periodo"]["t1"].isoformat())[0].keys() >= {
        "casos_trabajados", "duracion_neta_media_s", "inactivo_s"}
    import datetime as dt

    contenido, _ = tablero_excel.sala(d, dt.datetime.now(dt.timezone.utc))
    libro = load_workbook(io.BytesIO(contenido))
    hoja = libro["Productividad"]
    cab = [c.value for c in next(hoja.iter_rows(max_row=1))]
    assert "Duración neta media (s)" in cab
    valores = [r[cab.index("Duración neta media (s)")] for r in hoja.iter_rows(min_row=2, values_only=True)]
    assert sorted(v for v in valores if v is not None) == [50, 200]
    assert any("Duración neta media por caso del estudio: 225 s" in str(c.value) for fila in libro["Ficha"].iter_rows() for c in fila)


# ─────────────────────────── C95 avance automático ───────────────────────────

# Una pantalla que califica (R95.2): S1 con una simple y la casilla prendida, y una S2 después para que Atrás exista.
def _def_avance(*preguntas, siguiente=None):
    s1 = {"id": "S1", "avance_automatico": True, "preguntas": list(preguntas) or [_simple("P1")]}
    if siguiente is not None:
        s1["siguiente"] = siguiente
    return {"formato": 1, "id": "c95", "nombre": "C95", "bloques": [{"id": "B1", "pantallas": [
        s1, {"id": "S2", "preguntas": [{"id": "P9", "tipo": "numero", "texto": "Edad"}]}]}]}


def _simple(qid, **x):
    return {"id": qid, "tipo": "simple", "texto": "¿?", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}], **x}


def _node_avance(js, entrada):
    """Corre `js` (que lee `x` y escribe con `salir`) con node sobre los módulos de web/js."""
    import json
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("sin node")
    web = (RAIZ / "web" / "js").as_uri()
    prog = (f"import {{ apagarAvances, motivoSinAvance }} from '{web}/avance.js';"
            f"import {{ camposDe }} from '{web}/editor_modelo.js';"
            "const salir = (v) => process.stdout.write(JSON.stringify(v));"
            "let s = ''; process.stdin.on('data', (d) => { s += d; }); process.stdin.on('end', () => { const x = JSON.parse(s);"
            f"{js} }});")
    out = subprocess.run(["node", "--input-type=module", "-e", prog], input=json.dumps(entrada).encode(),
                         capture_output=True, check=True)
    return json.loads(out.stdout)


def test_c95_se_apaga_sola():
    """Criterio 29 (R95.2, párrafo 2): agregar una segunda pregunta apaga la casilla y avisa. Lo mismo al cambiar la
    simple por una múltiple y al agregar una regla que termina. El editor lo hace en `cambiar` y `cambiarEnVivo`
    (web/js/editor.js) con `apagarAvances`; el servidor rechaza lo que no se normalizó."""
    from invoke.dominio.cuestionario import validar_definicion

    base = _def_avance()
    assert validar_definicion(base) == []
    dos = copy.deepcopy(base)
    dos["bloques"][0]["pantallas"][0]["preguntas"].append(_simple("P2"))
    multiple = copy.deepcopy(base)
    multiple["bloques"][0]["pantallas"][0]["preguntas"][0]["tipo"] = "multiple"
    movida = copy.deepcopy(base)  # mover una pregunta de S2 a S1
    movida["bloques"][0]["pantallas"][0]["preguntas"].append(movida["bloques"][0]["pantallas"][1]["preguntas"].pop())
    r = _node_avance("salir(x.map((d) => apagarAvances(d)));", [base, dos, multiple, movida])
    assert r[0]["avisos"] == [] and r[0]["def"] == base
    for (nombre, d), res in zip((("dos", dos), ("multiple", multiple), ("movida", movida)), r[1:]):
        assert "avance_automatico" not in res["def"]["bloques"][0]["pantallas"][0], nombre
        assert len(res["avisos"]) == 1 and res["avisos"][0].startswith("Pantalla S1: se apagó el avance automático"), (nombre, res)
        # Lo demás queda igual.
        sin = copy.deepcopy(d)
        del sin["bloques"][0]["pantallas"][0]["avance_automatico"]
        assert res["def"] == sin, nombre
        assert validar_definicion(res["def"]) == [], nombre
    assert "una sola pregunta" in r[1]["avisos"][0] and "simple" in r[2]["avisos"][0]
    # Sin normalizar, el servidor no la acepta (guardar, publicar, el link de prueba y desde Word validan así).
    assert validar_definicion(dos) == ["S1: avance automático: tiene que tener una sola pregunta (los enunciados no cuentan) (R95.2, R95.4)"]
    assert validar_definicion(multiple) == ["S1: avance automático: la pregunta tiene que ser simple (R95.2, R95.4)"]


def test_c95_el_enunciado_no_cuenta():
    """Criterio 30 (R95.2): un enunciado y una simple sí califican; dos simples con un enunciado, no. Tampoco cuentan
    una fórmula ni una oculta (C98). Python y JS dicen lo mismo (y la batería tests/compartidos/avance.json)."""
    from invoke.dominio.cuestionario import motivo_sin_avance, validar_definicion

    enunciado = {"id": "E1", "tipo": "enunciado", "texto": "Le voy a leer una lista."}
    con = _def_avance(enunciado, _simple("P1"))
    assert validar_definicion(con) == []
    formula = _def_avance(_simple("P1"), {"id": "F1", "tipo": "formula", "expresion": {"var": "P1"}})
    oculta = _def_avance(_simple("P1"), _simple("P2", oculta=True))
    assert validar_definicion(formula) == [] and validar_definicion(oculta) == []
    dos = _def_avance(enunciado, _simple("P1"), _simple("P2"))
    assert [e for e in validar_definicion(dos) if "avance" in e] == [
        "S1: avance automático: tiene que tener una sola pregunta (los enunciados no cuentan) (R95.2, R95.4)"]
    solo = _def_avance(enunciado)
    assert motivo_sin_avance(solo["bloques"][0]["pantallas"][0]) == "preguntas"
    pantallas = [d["bloques"][0]["pantallas"][0] for d in (con, formula, oculta, dos, solo)]
    assert _node_avance("salir(x.map(motivoSinAvance));", pantallas) == [None, None, None, "preguntas", "preguntas"]
    assert [motivo_sin_avance(p) for p in pantallas] == [None, None, None, "preguntas", "preguntas"]


def test_c95_exige_volver():
    """Criterio 31 (R95.4): después del fin no hay Volver (el link de prueba cierra la entrevista en el acto). Una
    pantalla con una regla de flujo que termina no ofrece la casilla: el editor la pinta apagada con el motivo, la
    apaga sola si se agrega la regla, y el servidor la rechaza. En ejecución, `debeAvanzar` no avanza si lo que
    sigue es el fin (tests/js/avance.test.mjs)."""
    from invoke.dominio.cuestionario import validar_definicion

    regla = [{"si": {"op": "==", "args": [{"var": "P1"}, "2"]}, "fin": 7}]
    d = _def_avance(siguiente=regla)
    assert validar_definicion(d) == [
        "S1: avance automático: una regla de flujo termina la entrevista y después del fin no hay Volver (R95.2, R95.4)"]
    # Un salto (ir_a) sí tiene Volver.
    assert validar_definicion(_def_avance(siguiente=[{"si": {"op": "==", "args": [{"var": "P1"}, "2"]}, "ir_a": "S2"}])) == []
    p = d["bloques"][0]["pantallas"][0]
    sin = {k: v for k, v in p.items() if k != "siguiente"}
    campos = _node_avance("salir(x.map((p) => camposDe('pantalla', p).find((c) => c.k === 'avance_automatico')));", [p, sin])
    assert campos[0]["tipo"] == "check" and "después del fin no hay Volver" in campos[0]["deshabilitado"]
    assert "deshabilitado" not in campos[1] and campos[1]["porDefecto"] is False
    r = _node_avance("salir(apagarAvances(x));", d)
    assert "avance_automatico" not in r["def"]["bloques"][0]["pantallas"][0]
    assert r["avisos"] == ["Pantalla S1: se apagó el avance automático: una regla de flujo termina la entrevista y "
                           "después del fin no hay Volver."]


def test_c95_el_servidor_acepta_el_campo():
    """R95.5: el campo es del esquema (booleano, por omisión apagado) y el motor no cambia: el recorrido es el mismo
    con la casilla o sin ella."""
    from invoke.dominio.cuestionario import Motor, validar_definicion

    assert validar_definicion(CUESTIONARIO_MINIMO) == []
    apagada = copy.deepcopy(CUESTIONARIO_MINIMO)
    for p in apagada["bloques"][0]["pantallas"]:
        p["avance_automatico"] = False
    assert validar_definicion(apagada) == []
    mal = _def_avance()
    mal["bloques"][0]["pantallas"][0]["avance_automatico"] = "si"
    assert any("avance_automatico" in e or "'si' is not of type 'boolean'" in e for e in validar_definicion(mal))
    con = _def_avance()
    sin = copy.deepcopy(con)
    del sin["bloques"][0]["pantallas"][0]["avance_automatico"]
    r = {"P1": "1", "P9": 30}
    assert Motor(con, {}, 1).recorrer(r) == Motor(sin, {}, 1).recorrer(r)


@pytest.mark.usefixtures("dsn_base")
def test_c95_la_api_rechaza_una_pantalla_que_no_califica(conn, esc, inv):
    """El 422 de guardar: el mismo camino que publicar y el link de prueba (validar_definicion)."""
    e = esc.estudio()
    assert _pedir(inv, "PUT", f"/api/estudios/{e['id']}/cuestionario", _def_avance())[0] == 200
    st, err = _pedir(inv, "PUT", f"/api/estudios/{e['id']}/cuestionario", _def_avance(_simple("P1"), _simple("P2")))
    assert st == 422 and "S1: avance automático: tiene que tener una sola pregunta" in err["error"], err



# ─────────────────────────── C96 intervenciones ───────────────────────────

# Las respuestas se escriben como las escribe el puesto (estacion.guardar_respuestas) o, para fijar la hora, directo en
# invoke.respuesta como invoke_app (que tiene INSERT: es un hecho que se agrega, nunca se cambia).

def _respuesta(cur, caso, u, variable, valor, t, *, sql_null=False):
    cur.execute("""INSERT INTO invoke.respuesta (caso_id, cuestionario_id, participante_id, variable, valor, registrada_en)
                   SELECT %s, q.id, %s, %s, %s, %s FROM invoke.cuestionario_vigente q WHERE q.estudio_id = %s""",
                (caso["id"], u.participante_id if u else None, variable, None if sql_null else db.Jsonb(valor), t,
                 caso["estudio_id"]))


def _intervenciones(cur, e, *casos):
    from invoke.servicios import exportacion

    return exportacion.intervenciones_de(cur, e["id"], [c["id"] for c in casos])


def _zip(contenido):
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(contenido)) as z:
        return {n: z.read(n) for n in z.namelist()}


def _csv(contenido):
    import csv
    import io

    return list(csv.DictReader(io.StringIO(contenido.decode("utf-8-sig"))))


@pytest.mark.usefixtures("dsn_base")
def test_c96_una_fila_por_encuestador(cur, esc, monkeypatch):
    """Criterio 32 (R96.1, R96.2, R96.5): A responde dos preguntas y suelta el caso; B lo toma y responde una. Son dos
    filas, A con 2 y B con 1, en el orden en que intervinieron, cada una con la neta de sus tramos (C94). Con la
    casilla, la exportación baja un .zip con el archivo de siempre y el de intervenciones; sin ella, lo de siempre."""
    from invoke import api
    from invoke.enrutador import Peticion
    from invoke.servicios import estacion, exportacion

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e = esc.estudio(_con_pregunta(id="P3", tipo="texto"))
    a, b = esc.usuario("Ana"), esc.usuario("Beto")
    caso = esc.caso(e, identificador="C-1")
    t0 = _t(_ahora(cur), -7200)
    for u in (a, b):
        _en_sesion(cur, e, u, t0)
    _ev(cur, "caso_asignado", caso, a, t0)
    estacion.guardar_respuestas(cur, a, caso["id"], {"SEXO": "1", "NOTA": 7}, None)
    _ev(cur, "caso_liberado", caso, a, _t(t0, 60))
    _ev(cur, "caso_asignado", caso, b, _t(t0, 100))
    estacion.guardar_respuestas(cur, b, caso["id"], {"SEXO": "1", "NOTA": 7, "P3": "de noche"}, None)   # solo P3 es nueva
    _ev(cur, "caso_liberado", caso, b, _t(t0, 220))

    filas = _intervenciones(cur, e, caso)
    assert [(f["participante_id"], f["encuestador"], f["preguntas_respondidas"], f["duracion_neta_s"]) for f in filas] == [
        (a.participante_id, "Ana", 2, 60), (b.participante_id, "Beto", 1, 120)]
    assert all(f["identificador"] == "C-1" and f["primera_respuesta"] <= f["ultima_respuesta"] for f in filas)
    assert filas[0]["primera_respuesta"].tzinfo is None
    assert list(filas[0]) == exportacion.COLUMNAS_INTERVENCIONES

    contenido, tipo, nombre = exportacion.exportar(cur, e["id"], "csv", solo_completas=False, intervenciones=True)
    assert (tipo, nombre) == ("application/zip", f"{e['codigo']}.zip")
    archivos = _zip(contenido)
    assert set(archivos) == {f"{e['codigo']}.csv", f"{e['codigo']}_intervenciones.csv"}
    assert archivos[f"{e['codigo']}.csv"] == exportacion.exportar(cur, e["id"], "csv", solo_completas=False)[0]
    adicional = archivos[f"{e['codigo']}_intervenciones.csv"].decode("utf-8-sig")
    assert adicional.splitlines()[0] == ",".join(exportacion.COLUMNAS_INTERVENCIONES)
    assert [(x["encuestador"], x["preguntas_respondidas"]) for x in _csv(archivos[f"{e['codigo']}_intervenciones.csv"])] == [
        ("Ana", "2"), ("Beto", "1")]

    # Por la ruta: ?intervenciones=1 con los mismos roles de siempre.
    adm = esc.usuario("Adm", roles=("administrador",))

    def pedir(u, query):
        return api.despachar(Peticion("GET", f"/api/estudios/{e['id']}/exportar", query, b"", {"X-Dev-Uid": u.uid}))

    r = pedir(adm, {"formato": "csv", "todas": "1", "intervenciones": "1"})
    assert (r.estado, r.tipo) == (200, "application/zip") and _zip(r.cuerpo) == archivos
    assert f'filename="{e["codigo"]}.zip"' in r.cabeceras["Content-Disposition"]
    sin = pedir(adm, {"formato": "csv", "todas": "1"})
    assert sin.estado == 200 and sin.cuerpo == archivos[f"{e['codigo']}.csv"]
    assert pedir(esc.usuario("Enc"), {"formato": "csv", "intervenciones": "1"}).estado == 403
    assert pedir(esc.usuario("Sup", roles=("supervisor",)), {"formato": "csv", "intervenciones": "1"}).estado == 403


@pytest.mark.usefixtures("dsn_base")
def test_c96_cuenta_variables_distintas(cur, esc):
    """Criterio 33 (R96.3): A contesta SEXO y después lo corrige. Son dos filas en invoke.respuesta (el hecho queda
    entero) y una pregunta respondida; la primera y la última respuesta son las de esas dos filas, en la hora del
    estudio."""
    import zoneinfo

    e = esc.estudio()
    a = esc.usuario("Ana")
    caso = esc.caso(e)
    t0 = _t(_ahora(cur), -3600)
    _respuesta(cur, caso, a, "SEXO", "1", _t(t0, 10))
    _respuesta(cur, caso, a, "SEXO", "2", _t(t0, 40))
    [f] = _intervenciones(cur, e, caso)
    assert f["preguntas_respondidas"] == 1
    zona = zoneinfo.ZoneInfo(e["zona_horaria"])
    hora = lambda s: _t(t0, s).astimezone(zona).replace(tzinfo=None, microsecond=0)   # noqa: E731
    assert (f["primera_respuesta"], f["ultima_respuesta"]) == (hora(10), hora(40))
    assert f["duracion_neta_s"] is None               # nadie le asignó el caso: sin tramo, vacío y no 0 (R94.4)
    filas = db.todos(cur, "SELECT valor FROM invoke.respuesta WHERE caso_id = %s AND variable = 'SEXO' ORDER BY id", (caso["id"],))
    assert [x["valor"] for x in filas] == ["1", "2"]


@pytest.mark.usefixtures("dsn_base")
def test_c96_lo_vacio_y_las_formulas_no_cuentan(cur, esc):
    """«Respondió» es un valor no vacío (como _vacio del motor): no cuenta el null que el puesto guarda al pasar una
    pantalla sin contestar (DI-205), ni la lista vacía que guarda una múltiple o una celda múltiple de grilla que se
    pasó sin marcar nada, ni el texto vacío, ni el descarte de C52 (valor SQL NULL), ni una fórmula (la calcula el
    puesto, también dentro de un bloque que se repite). Quien solo dejó vacíos no tiene fila. Las respuestas sin
    participante no son de nadie."""
    d = _con_pregunta(id="F", tipo="formula", expresion={"op": "+", "args": [{"var": "NOTA"}, 1]})
    d["bloques"][0]["pantallas"][1]["preguntas"] += [
        {"id": "M", "tipo": "multiple", "texto": "m", "obligatoria": False, "opciones": [{"codigo": "1", "texto": "a"}]},
        {"id": "GM", "tipo": "grilla", "texto": "g", "tipo_celda": "multiple", "obligatoria": False,
         "opciones": [{"codigo": "1", "texto": "a"}], "filas": [{"codigo": "a", "texto": "a"}]},
        {"id": "TX", "tipo": "texto", "texto": "t", "obligatoria": False}]
    d["bloques"].append({"id": "R", "repetir": {"veces": 2}, "pantallas": [{"id": "SR", "preguntas": [
        {"id": "G", "tipo": "formula", "texto": "g", "expresion": 1}, {"id": "Q", "tipo": "numero", "texto": "q"}]}]})
    e = esc.estudio(d)
    a, b = esc.usuario("Ana"), esc.usuario("Beto")
    caso = esc.caso(e)
    t0 = _t(_ahora(cur), -3600)
    _respuesta(cur, caso, a, "SEXO", "1", _t(t0, 1))
    _respuesta(cur, caso, a, "NOTA", None, _t(t0, 2))                  # 'null'::jsonb: vista sin contestar
    _respuesta(cur, caso, a, "F", 8, _t(t0, 3))
    _respuesta(cur, caso, a, "G[1]", 1, _t(t0, 4))
    _respuesta(cur, caso, a, "Q[1]", 3, _t(t0, 5))                     # una numérica del bloque sí cuenta
    _respuesta(cur, caso, b, "SEXO", None, _t(t0, 6), sql_null=True)   # el descarte de C52
    _respuesta(cur, caso, b, "NOTA", None, _t(t0, 7))
    _respuesta(cur, caso, None, "NOTA", 5, _t(t0, 8))
    for u, s in ((a, 9), (b, 12)):                                      # múltiple, celda de grilla y texto sin nada
        _respuesta(cur, caso, u, "M", [], _t(t0, s))
        _respuesta(cur, caso, u, "GM.a", [], _t(t0, s + 1))
        _respuesta(cur, caso, u, "TX", "", _t(t0, s + 2))
    assert [(f["participante_id"], f["preguntas_respondidas"]) for f in _intervenciones(cur, e, caso)] == [
        (a.participante_id, 2)]
    assert _intervenciones(cur, e) == []


@pytest.mark.usefixtures("dsn_base")
def test_c96_cuenta_a_los_dos(cur, esc):
    """Criterio 34 (R96.4 y R96.5): A y B contestan SEXO en el mismo caso; le cuenta a los dos, así que la suma (2)
    supera las variables respondidas del caso (1). B contestó primero: va primero, aunque su número sea mayor."""
    e = esc.estudio()
    a, b = esc.usuario("Ana"), esc.usuario("Beto")
    caso = esc.caso(e)
    t0 = _t(_ahora(cur), -3600)
    _respuesta(cur, caso, b, "SEXO", "1", _t(t0, 5))
    _respuesta(cur, caso, a, "SEXO", "2", _t(t0, 50))
    filas = _intervenciones(cur, e, caso)
    assert [(f["participante_id"], f["preguntas_respondidas"]) for f in filas] == [(b.participante_id, 1), (a.participante_id, 1)]
    vigentes = db.uno(cur, "SELECT count(*) AS n FROM invoke.respuesta_vigente WHERE caso_id = %s", (caso["id"],))["n"]
    assert sum(f["preguntas_respondidas"] for f in filas) == 2 > vigentes == 1


@pytest.mark.usefixtures("dsn_base")
def test_c96_los_mismos_casos_y_la_neta_de_c94(cur, esc):
    """El archivo adicional trae los mismos casos que el principal (solo completas, por omisión), en el mismo
    formato: en Excel su hoja se llama «intervenciones» y en SPSS las horas son fecha y hora y los conteos
    numéricos. La neta de cada fila es la de invoke.reloj_caso para ese caso y encuestador: con uno solo, la misma
    que la columna duracion_neta_s del archivo principal. Sin la casilla, el tipo no es zip."""
    from invoke.servicios import exportacion

    e = esc.estudio(modo_discado="preview")
    c = _completa_c92(esc, e, {"SEXO": "1", "NOTA": 4}, nombre="Ana")
    otro = esc.caso(e)
    _respuesta(cur, otro, esc.usuario("Beto"), "SEXO", "2", _ahora(cur))      # sin completar: no va
    principal = _csv(exportacion.exportar(cur, e["id"], "csv")[0])
    assert [int(f["caso_id"]) for f in principal] == [c["id"]]

    archivos = _zip(exportacion.exportar(cur, e["id"], "xlsx", intervenciones=True)[0])
    assert set(archivos) == {f"{e['codigo']}.xlsx", f"{e['codigo']}_intervenciones.xlsx"}
    hojas = _hojas(archivos[f"{e['codigo']}_intervenciones.xlsx"])
    assert list(hojas) == ["intervenciones", "diccionario"]
    assert hojas["intervenciones"][0] == exportacion.COLUMNAS_INTERVENCIONES
    [fila] = hojas["intervenciones"][1:]
    pid = fila[2]
    neta = db.uno(cur, "SELECT neta_s FROM invoke.reloj_caso(%s) WHERE caso_id = %s AND participante_id = %s",
                  (e["id"], c["id"], pid))["neta_s"]
    assert (fila[0], fila[3], fila[4], fila[7]) == (c["id"], "Ana", 2, neta)
    assert int(principal[0]["duracion_neta_s"]) == neta

    sav = _zip(exportacion.exportar(cur, e["id"], "sav", intervenciones=True)[0])[f"{e['codigo']}_intervenciones.sav"]
    df, m = _leer_sav(sav)
    assert list(df.columns) == exportacion.COLUMNAS_INTERVENCIONES
    assert str(df["primera_respuesta"].dtype).startswith("datetime64")
    assert df["preguntas_respondidas"].tolist() == [2] and m.column_labels[4].startswith("Variables distintas")
    assert exportacion.exportar(cur, e["id"], "sav")[1] == "application/x-spss-sav"
    # Un estudio sin completas: los dos archivos salen vacíos, también en SPSS (pyreadstat no escribía un .sav sin filas).
    vacio = esc.estudio()
    archivos = _zip(exportacion.exportar(cur, vacio["id"], "sav", intervenciones=True)[0])
    assert [len(_leer_sav(b)[0]) for b in archivos.values()] == [0, 0]



# ─────────────────────────── C97 Guardar ───────────────────────────


# ─────────────────────────── C98 oculta ───────────────────────────

# La batería de referencias (tests/compartidos/generar_oculta.py): P5 oculta en S1 y, en cada definición, una sola
# cosa que la usa. Por fuente: qué definición y qué lugar tiene que nombrar el rechazo (R98.5).
FUENTES_C98 = {
    "condicion": ("condición de una pregunta", "Pantalla S2 › Pregunta P12", "mostrar solo si"),
    "condicion de pantalla": ("condición de una pantalla", "Pantalla S2", "mostrar solo si"),
    "condicion de bloque": ("condición de un bloque", "Bloque B2", "mostrar solo si"),
    "condicion de opcion": ("condición de una opción", "Pregunta P14", "mostrar solo si de 1"),
    "flujo": ("regla de flujo", "Pantalla S2", "flujo, regla 1"),
    "validacion": ("validación de pantalla", "Pantalla S2", "validación 1"),
    "opciones_desde": ("opciones_desde", "Pregunta P14", "opciones_desde"),
    "filas_desde": ("filas_desde", "Pregunta G", "filas_desde"),
    "cascada_de": ("cascada_de", "Pregunta P6", "cascada_de"),
    "precargar": ("precargar", "Pregunta P14", "precargar"),
    "formula": ("fórmula", "Pregunta FX", "fórmula"),
    "filas_veces": ("cantidad de filas", "Pregunta T", "cantidad de filas"),
    "repetir.por": ("repetir.por", "Bloque B2", "se repite por"),
    "repetir.veces": ("repetir.veces", "Bloque B2", "cantidad de vueltas"),
    "texto": ("llave en un texto", "Pregunta P12", "texto de la pregunta"),
    "mensaje": ("llave en el mensaje de una validación", "Pantalla S2", "mensaje de la validación 1"),
}


def _def_ref(nombre):
    from tests.compartidos.generar_oculta import REFERENCIAS

    return copy.deepcopy(dict(REFERENCIAS)[nombre])


def _visible(d, qid="P5"):
    d = copy.deepcopy(d)
    for b in d["bloques"]:
        for p in b["pantallas"]:
            for q in p["preguntas"]:
                if q["id"] == qid:
                    q.pop("oculta", None)
    return d


def _pedir(u, metodo, ruta, cuerpo=None):
    import json

    from invoke import api
    from invoke.enrutador import Peticion

    r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": u.uid}))
    return r.estado, json.loads(r.cuerpo)


@pytest.fixture
def inv(monkeypatch, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    return esc.usuario("Inv", roles=("investigador",))


@pytest.mark.usefixtures("dsn_base")
@pytest.mark.parametrize("fuente", [*FUENTES_C98, "cuota"])
def test_c98_bloquea_referenciadas(fuente, conn, esc, inv):
    """Criterio 39 (R98.4 y R98.5): no se guarda una pregunta oculta que algo usa, y el rechazo nombra quién la usa.
    Un caso por fuente, la cuota de tipo pregunta incluida (una cuota activa del estudio cuya condición lee P5)."""
    e = esc.estudio()
    if fuente == "cuota":
        d = _def_ref("nadie la usa")
        _publicar(esc.cur, e["id"], _visible(d))
        cuotas.crear(esc.cur, e["id"], {"nombre": "Jóvenes", "objetivo": 10, "condicion": _cond("P5")})
        lugar, campo = "Cuota «Jóvenes»", "condición"
    else:
        nombre, lugar, campo = FUENTES_C98[fuente]
        d = _def_ref(nombre)
        # Lo mismo sin ocultar se guarda: lo que se rechaza es la combinación.
        st, r = _pedir(inv, "PUT", f"/api/estudios/{e['id']}/cuestionario", _visible(d))
        assert st == 200, r
    st, err = _pedir(inv, "PUT", f"/api/estudios/{e['id']}/cuestionario", d)
    assert st == 422, err
    assert "P5 está oculta y la usan" in err["error"] and lugar in err["error"] and f"({campo})" in err["error"], err["error"]
    usos = err["detalle"]["ocultas"]
    assert [(u["pregunta"], u["campo"]) for u in usos if lugar in u["ubicacion"]] == [("P5", campo)], usos
    # El servicio dice lo mismo (desde-Word y los scripts guardan por acá).
    from invoke.servicios import cuestionarios
    with pytest.raises(ErrorHttp) as x:
        with esc.cur.connection.transaction():
            cuestionarios.guardar(esc.cur, e["id"], d, inv.uid)
    assert x.value.estado == 422 and lugar in x.value.mensaje


@pytest.mark.usefixtures("dsn_base")
def test_c98_referenciar_una_oculta_tambien_se_rechaza(conn, esc, inv):
    """La regla es sobre el documento: tampoco se puede usar algo oculto, ni volver a mostrar una pregunta que usa
    a una oculta."""
    e = esc.estudio()
    d = _def_ref("nadie la usa")
    assert _pedir(inv, "PUT", f"/api/estudios/{e['id']}/cuestionario", d)[0] == 200
    d2 = copy.deepcopy(d)
    _pantalla(d2, "S3")["preguntas"][0]["mostrar_si"] = _cond("P5")
    st, err = _pedir(inv, "PUT", f"/api/estudios/{e['id']}/cuestionario", d2)
    assert st == 422 and "Pregunta P13" in err["error"]
    # Una que usa a P5 desde adentro de otra oculta no frena; mostrarla de nuevo, sí.
    d3 = _def_ref("desde adentro de otra oculta no cuenta")
    assert _pedir(inv, "PUT", f"/api/estudios/{e['id']}/cuestionario", d3)[0] == 200
    _pantalla(d3, "S2")["preguntas"][0].pop("oculta")
    st, err = _pedir(inv, "PUT", f"/api/estudios/{e['id']}/cuestionario", d3)
    assert st == 422 and "Pregunta P12" in err["error"]


def test_c98_lo_citado_desde_otra_oculta_no_bloquea():
    """Decisión: lo que está dentro de una oculta (incluida ella misma) no corre, así que no cuenta. P50 no es P5."""
    from invoke.dominio.cuestionario import ocultas_referenciadas, validar_definicion

    for nombre in ("desde adentro de otra oculta no cuenta", "P50 no es P5", "nadie la usa"):
        d = _def_ref(nombre)
        assert ocultas_referenciadas(d) == [] and validar_definicion(d) == [], nombre
    d = _def_ref("nadie la usa")
    _pantalla(d, "S1")["preguntas"][0].update(texto="¿{P5}?", opciones=[{"codigo": "1", "texto": "x", "mostrar_si": _cond("P5")}])
    assert validar_definicion(d) == []


@pytest.mark.usefixtures("dsn_base")
def test_c98_una_cuota_inactiva_no_bloquea(conn, esc, inv):
    """Una cuota apagada no se llena igual, y la base no deja volver a prenderla sobre una oculta (0043)."""
    e = esc.estudio()
    d = _def_ref("nadie la usa")
    _publicar(esc.cur, e["id"], _visible(d))
    q = cuotas.crear(esc.cur, e["id"], {"nombre": "Apagada", "objetivo": 10, "activa": False, "condicion": _cond("P5")})
    st, r = _pedir(inv, "PUT", f"/api/estudios/{e['id']}/cuestionario", d)
    assert st == 200, r
    with pytest.raises(psycopg.errors.CheckViolation, match="oculta"):
        with esc.cur.connection.transaction():
            cuotas.actualizar(esc.cur, q["id"], {"activa": True})


@pytest.mark.usefixtures("dsn_base")
def test_c98_publicar_revisa_las_cuotas(conn, esc, inv):
    """Un borrador que no pasó por el guardado (un script) tampoco se publica si una cuota usa una oculta."""
    from invoke.servicios import cuestionarios

    e = esc.estudio()
    d = _def_ref("nadie la usa")
    _publicar(esc.cur, e["id"], _visible(d))
    cuotas.crear(esc.cur, e["id"], {"nombre": "Jóvenes", "objetivo": 10, "condicion": _cond("P5")})
    borrador = db.uno(esc.cur, """INSERT INTO invoke.cuestionario (estudio_id, version, definicion)
                                  SELECT %s, max(version) + 1, %s FROM invoke.cuestionario WHERE estudio_id = %s RETURNING id""",
                      (e["id"], db.Jsonb(d), e["id"]))
    st, err = _pedir(inv, "POST", f"/api/cuestionarios/{borrador['id']}/publicar")
    assert st == 422 and "Cuota «Jóvenes»" in err["error"] and err["detalle"]["ocultas"][0]["fuente"] == "cuota", err
    with pytest.raises(ErrorHttp):
        with esc.cur.connection.transaction():
            cuestionarios.publicar(esc.cur, borrador["id"])


@pytest.mark.usefixtures("dsn_base")
def test_c98_las_cuotas_con_sus_preguntas(conn, esc, inv):
    """GET /api/estudios/{id}/cuotas/variables: lo que el editor necesita para avisar antes de guardar."""
    e = esc.estudio()
    d = _def_ref("nadie la usa")
    _publicar(esc.cur, e["id"], _visible(d))
    cuotas.crear(esc.cur, e["id"], {"nombre": "Jóvenes", "objetivo": 10,
                                    "condicion": {"op": "and", "args": [_cond("P5"), _cond("P50", "2")]}})
    cuotas.crear(esc.cur, e["id"], {"nombre": "Apagada", "objetivo": 1, "activa": False, "condicion": _cond("P50")})
    st, r = _pedir(inv, "GET", f"/api/estudios/{e['id']}/cuotas/variables")
    assert st == 200
    assert [(x["nombre"], x["activa"], x["variables"], x["momento"]) for x in r] == [
        ("Apagada", False, ["P50"], "entrevista"), ("Jóvenes", True, ["P5", "P50"], "entrevista")]
    enc = esc.usuario("Enc")
    assert _pedir(enc, "GET", f"/api/estudios/{e['id']}/cuotas/variables")[0] == 403


def _cuestionario_p5(oculta):
    """P5 sola en su pantalla, entre SEXO y NOTA."""
    d = copy.deepcopy(CUESTIONARIO_MINIMO)
    p5 = {"id": "P5", "tipo": "texto", "texto": "¿Por qué?", **({"oculta": True} if oculta else {})}
    d["bloques"][0]["pantallas"].insert(1, {"id": "SP5", "preguntas": [p5]})
    return d


@pytest.mark.usefixtures("dsn_base")
def test_c98_no_borra_nada(cur, esc):
    """Criterio 40 (R98.6 y R98.7): lo respondido antes de ocultar sigue en la exportación (CSV y Excel) y la
    variable sigue en el diccionario. Un caso que contestó P5 con la versión anterior y se completa con la nueva
    no la pierde: el descarte de C52 no la toca."""
    import csv
    import io

    import openpyxl

    from invoke.servicios import exportacion
    from tests.test_c24_c33 import COMPLETA, CONTESTA, _caso_en_mano, _d, _llamada

    e = esc.estudio(cuestionario=_cuestionario_p5(False), modo_discado="preview")

    def empezar(nombre, respuestas):
        u = esc.usuario(nombre)
        c = _caso_en_mano(esc, u, e)
        ll = _llamada(esc, u, c)
        estacion.calificar_llamada(cur, u, _d(c, ll, codigo=CONTESTA))
        estacion.calificar_encuesta(cur, u, _d(c, ll, salida="acepta"))
        estacion.guardar_respuestas(cur, u, c["id"], respuestas, ll)
        return u, c, ll

    def terminar(u, c, ll):
        estacion.terminar_encuesta(cur, u, _d(c, ll, codigo=COMPLETA))

    from invoke.servicios import estacion

    terminar(*empezar("Ana", {"SEXO": "1", "P5": "porque sí", "NOTA": 7}))
    en_curso = empezar("Caro", {"SEXO": "2", "P5": "antes de ocultarla"})
    _publicar(cur, e["id"], _cuestionario_p5(True))
    sin_p5 = empezar("Beto", {"SEXO": "1", "NOTA": 5})
    terminar(*sin_p5)
    u3, c3, ll3 = en_curso
    estacion.guardar_respuestas(cur, u3, c3["id"], {"NOTA": 9}, ll3)
    terminar(*en_curso)

    assert not db.todos(cur, "SELECT 1 FROM invoke.evento WHERE tipo = 'respuesta_descartada' AND caso_id = %s", (c3["id"],))
    assert [r["valor"] for r in db.todos(cur, "SELECT valor FROM invoke.respuesta WHERE caso_id = %s AND variable = 'P5'",
                                         (c3["id"],))] == ["antes de ocultarla"]
    columnas, filas, meta = exportacion.datos(cur, e["id"])
    assert "P5" in columnas and "P5" in meta
    p5 = {f["caso_id"]: f["P5"] for f in filas}
    assert p5[c3["id"]] == "antes de ocultarla" and p5[sin_p5[1]["id"]] is None
    assert sorted(v for v in p5.values() if v) == ["antes de ocultarla", "porque sí"]
    texto, _, _ = exportacion.exportar(cur, e["id"], "csv")
    lector = list(csv.DictReader(io.StringIO(texto.decode("utf-8-sig"))))
    assert sorted(f["P5"] for f in lector) == ["", "antes de ocultarla", "porque sí"]
    libro = openpyxl.load_workbook(io.BytesIO(exportacion.exportar(cur, e["id"], "xlsx")[0]))
    assert "P5" in [c.value for c in libro.worksheets[0][1]]
    dic = libro["diccionario"]
    assert any(fila[0].value == "P5" for fila in dic.iter_rows()), "la variable sigue explicada en el diccionario"


def _cuestionario_multiples(oculta):
    """Una múltiple M y una grilla de celdas múltiples GM solas en su pantalla, entre SEXO y NOTA."""
    d = copy.deepcopy(CUESTIONARIO_MINIMO)
    extra = {"oculta": True} if oculta else {}
    dos = [{"codigo": "1", "texto": "a"}, {"codigo": "2", "texto": "b"}]
    d["bloques"][0]["pantallas"].insert(1, {"id": "SM", "preguntas": [
        {"id": "M", "tipo": "multiple", "texto": "¿Cuáles?", "obligatoria": False, "opciones": dos, **extra},
        {"id": "GM", "tipo": "grilla", "texto": "¿Y en cada una?", "tipo_celda": "multiple", "obligatoria": False,
         "opciones": dos, "filas": [{"codigo": "x", "texto": "x"}], **extra}]})
    return d


@pytest.mark.usefixtures("dsn_base")
def test_c98_una_multiple_oculta_queda_vacia_en_los_posteriores(cur, esc):
    """R98.6 (DI-221): las columnas 0/1 de una múltiple oculta, y las de una grilla de celdas múltiples, quedan vacías en
    los casos posteriores, no en 0 («No»). Quien la vio y no marcó nada (el puesto guarda []) sigue con 0. En el .sav
    vacío es el valor perdido del sistema."""
    import csv
    import io

    from invoke.servicios import estacion, exportacion
    from tests.test_c24_c33 import COMPLETA, CONTESTA, _caso_en_mano, _d, _llamada

    e = esc.estudio(cuestionario=_cuestionario_multiples(False), modo_discado="preview")

    def completa(nombre, respuestas):
        u = esc.usuario(nombre)
        c = _caso_en_mano(esc, u, e)
        ll = _llamada(esc, u, c)
        estacion.calificar_llamada(cur, u, _d(c, ll, codigo=CONTESTA))
        estacion.calificar_encuesta(cur, u, _d(c, ll, salida="acepta"))
        estacion.guardar_respuestas(cur, u, c["id"], respuestas, ll)
        estacion.terminar_encuesta(cur, u, _d(c, ll, codigo=COMPLETA))
        return c["id"]

    ana = completa("Ana", {"SEXO": "1", "M": ["1"], "GM.x": ["2"], "NOTA": 7})
    caro = completa("Caro", {"SEXO": "2", "M": [], "GM.x": [], "NOTA": 6})
    _publicar(cur, e["id"], _cuestionario_multiples(True))
    beto = completa("Beto", {"SEXO": "1", "NOTA": 5})

    cols = ["M_1", "M_2", "GM.x_1", "GM.x_2"]
    _, filas, _ = exportacion.datos(cur, e["id"])
    por = {f["caso_id"]: [f[k] for k in cols] for f in filas}
    assert por == {ana: [1, 0, 0, 1], caro: [0, 0, 0, 0], beto: [None, None, None, None]}
    texto, _, _ = exportacion.exportar(cur, e["id"], "csv")
    beto_csv = next(f for f in csv.DictReader(io.StringIO(texto.decode("utf-8-sig"))) if f["caso_id"] == str(beto))
    assert [beto_csv[k] for k in cols] == ["", "", "", ""]
    df, _ = _leer_sav(exportacion.exportar(cur, e["id"], "sav")[0])
    fila = df[df["caso_id"] == beto].iloc[0]
    assert all(fila[k] != fila[k] for k in ("M_1", "M_2", "GM_x_1", "GM_x_2")), "NaN: perdido del sistema, no 0"


def test_c98_no_cuenta_en_la_duracion():
    """R98.8: una oculta no se lee, así que no suma palabras ni respuestas a la duración de C83, ni entra en la
    racha de abiertas del aviso de fatiga. La simulación da lo mismo que sin la pregunta."""
    from invoke.dominio.simulador import simular

    def con(oculta):
        qs = [{"id": f"A{i}", "tipo": "texto", "texto": f"Abierta número {i}"} for i in range(1, 6)]
        extra = [{"id": "H", "tipo": "texto", "texto": "Una pregunta larga que nadie lee en voz alta", "oculta": True},
                 {"id": "HG", "tipo": "grilla", "texto": "Grilla oculta", "oculta": True, "opciones": [{"codigo": "1", "texto": "Sí"}],
                  "filas": [{"codigo": "a", "texto": "Fila a"}]}] if oculta else []
        return {"formato": 1, "id": "d", "nombre": "d", "bloques": [{"id": "B", "pantallas": [
            {"id": "S", "preguntas": qs[:2] + extra + qs[2:]}, {"id": "T", "preguntas": [{"id": "N", "tipo": "numero", "texto": "¿Cuántos?"}]}]}]}

    a, b = simular(con(True), 15, 4), simular(con(False), 15, 4)
    assert a["fatiga"] == b["fatiga"] and a["fatiga"]["abiertas"]
    assert a["largo"] == b["largo"]
    for x, y in zip(a["entrevistas"], b["entrevistas"]):
        assert x["duracion"] == y["duracion"] and x["respuestas"] == y["respuestas"]
    assert "H" not in a["entrevistas"][0]["respuestas"]


def test_c98_al_aleatorizar_las_demas_no_cambian_de_orden():
    """Decisión: la oculta se saca después de ordenar, así que ocultar no corre la semilla (oculta.json lo repite
    en los dos motores)."""
    import json

    from invoke.dominio.cuestionario import Motor

    d = json.loads((RAIZ / "tests" / "compartidos" / "oculta.json").read_text(encoding="utf-8"))["definicion"]
    sin = _visible(d, "Q2")
    for semilla in range(20):
        con_ids = [q["id"] for q in Motor(d, {}, semilla).preguntas("S7", {})]
        sin_ids = [q["id"] for q in Motor(sin, {}, semilla).preguntas("S7", {})]
        assert con_ids == [x for x in sin_ids if x != "Q2"]


def test_c98_sale_en_el_documento_marcada():
    """La versión la sigue teniendo: el documento la lista con la marca de oculta (no la esconde)."""
    from invoke.servicios import documento

    d = _cuestionario_p5(True)
    doc = documento.armar_definicion(d, [])
    assert any(p[0] == "titulo" and p[2].startswith("P5 · ") and "oculta" in p[2] for p in doc.piezas)
    assert sum(p[0] == "logica" and p[2] == documento.OCULTA_DOC for p in doc.piezas) == 1
    assert not any(p[0] == "titulo" and p[2].startswith("NOTA · ") and "oculta" in p[2] for p in doc.piezas)



# ─────────────────────────── C99 inactividad ───────────────────────────

@pytest.mark.usefixtures("dsn_base")
def test_c99_avisa_y_pausa(cur, esc):
    """Criterio 41: al cruzar la tolerancia el participante queda en pausa con motivo «inactividad» (y el estado al
    que vuelve), y la sala le lleva al puesto ese estado con sus datos, que es lo que pinta la advertencia (el texto,
    en tests/js/c90_c99.test.mjs)."""
    import asyncio
    import json

    from invoke.servicios import sesiones
    from services.sala import main as sala_main

    e, a, caso = _con_caso(cur, esc, tolerancia=5, caso_hace=900, interaccion_hace=600)
    assert sesiones.latir(cur, a.participante_id, 600) == "inactividad_iniciada"
    pe = esc.estado(a)
    assert pe["estado"] == "pausa" and pe["inactivo_caso"] == caso["id"]
    pausa = _ultimo_estado(cur, a)
    assert pausa["datos"]["motivo"] == "inactividad" and pausa["datos"]["estado_previo"] == "preview"
    assert pausa["datos"]["tolerancia_min"] == 5 and pausa["autor"] == "sistema"
    assert pausa["ocurrido_en"] == _inactividad(cur, a)[0]["ocurrido_en"], "la pausa no corre el reloj de C16"

    class WS:
        def __init__(self):
            self.enviados = []

        async def send_text(self, t):
            self.enviados.append(json.loads(t))

    s = sala_main.Sala()
    ws = WS()
    s.encuestadores[a.participante_id].add(ws)
    asyncio.run(s.al_evento({"id": pausa["id"], "tipo": "estado_participante", "participante_id": a.participante_id,
                             "estudio_id": e["id"]}))
    assert ws.enviados[0]["datos"]["motivo"] == "inactividad" and ws.enviados[0]["datos"]["tolerancia_min"] == 5


@pytest.mark.usefixtures("dsn_base")
def test_c99_conserva_el_caso(cur, esc):
    """Criterio 42: el caso sigue asignado al mismo encuestador, en el mismo estado (R99.5)."""
    from invoke.servicios import sesiones

    e, a, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    antes = esc.caso_estado(caso["id"])
    sesiones.latir(cur, a.participante_id, 600)
    despues = esc.caso_estado(caso["id"])
    assert despues["asignado_a"] == a.participante_id and despues["estado"] == antes["estado"] == "asignado"
    assert esc.estado(a)["caso_id"] == caso["id"]
    assert not db.todos(cur, "SELECT 1 FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado'", (caso["id"],))


@pytest.mark.usefixtures("dsn_base")
def test_c99_solo_la_automatica_se_deshace(cur, esc):
    """Criterio 43: la primera interacción saca de la pausa automática y devuelve el estado que tenía; una pausa que
    pidió él no se deshace sola, ni la que pidió en medio de la automática."""
    from invoke.servicios import estacion, sesiones

    # (a) la automática: vuelve a «preview», con motivo fin_inactividad, en la interacción.
    e, a, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    sesiones.latir(cur, a.participante_id, 600)
    assert sesiones.latir(cur, a.participante_id, 0) == "inactividad_terminada"
    vuelta = _ultimo_estado(cur, a)
    assert esc.estado(a)["estado"] == "preview" and vuelta["datos"] == {"estado": "preview", "motivo": "fin_inactividad"}
    assert vuelta["ocurrido_en"] == _inactividad(cur, a)[-1]["ocurrido_en"]
    # (b) pidió pausa en medio de la automática: la interacción cierra el tramo pero no lo saca de la pausa.
    e, b, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    sesiones.latir(cur, b.participante_id, 600)
    # C107: la pausa pedida lleva su tipo (1 es «Almuerzo», de arranque) y la base le agrega el nombre y la versión.
    estacion.cambiar_estado(cur, b, "pausa", 1)
    sesiones.latir(cur, b.participante_id, 0)
    assert esc.estado(b)["estado"] == "pausa" and esc.estado(b)["inactivo_desde"] is None
    ult = _ultimo_estado(cur, b)["datos"]
    assert ult["estado"] == "pausa" and ult["tipo_pausa_id"] == 1 and ult["motivo"] == "Almuerzo"
    # (c) ya estaba en pausa pedida, con el caso: el tramo se cuenta, pero no hay pausa automática que deshacer.
    e, c, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=1000)
    db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=c.participante_id,
              ocurrido_en=_t(_ahora(cur), -800), datos={"estado": "pausa", "tipo_pausa_id": 1})
    assert sesiones.latir(cur, c.participante_id, 1000) == "inactividad_iniciada"
    assert _ultimo_estado(cur, c)["datos"]["tipo_pausa_id"] == 1
    assert sesiones.latir(cur, c.participante_id, 0) == "inactividad_terminada"
    assert esc.estado(c)["estado"] == "pausa"


@pytest.mark.usefixtures("dsn_base")
def test_c99_la_pausa_se_deshace_aunque_el_tramo_lo_cierre_otro(cur, esc):
    """Si el tramo lo cierra una acción del propio encuestador antes que el latido con la interacción (Devolver,
    Llamar), la pausa automática igual se deshace: si no, quedaría en pausa sin saberlo (R99.6). Sin el caso vuelve
    a «disponible». Un evento ajeno no la deshace: test_c99_un_evento_ajeno_no_saca_de_la_pausa."""
    import uuid

    from invoke.servicios import sesiones

    e, a, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    sesiones.latir(cur, a.participante_id, 600)
    _ev(cur, "caso_liberado", caso, a, None, datos={"motivo": "salteo"})
    assert esc.estado(a)["estado"] == "disponible" and esc.estado(a)["inactivo_desde"] is None
    assert _ultimo_estado(cur, a)["datos"] == {"estado": "disponible", "motivo": "fin_inactividad"}
    # Una llamada que sale gana la carrera al latido: vuelve a «preview» y la llamada sigue su curso.
    e, b, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    sesiones.latir(cur, b.participante_id, 600)
    ll = str(uuid.uuid4())
    _ev(cur, "llamada_originada", caso, b, None, llamada_id=ll, datos={"numero": caso["numero"], "modo": "preview", "tipo": "encuesta"})
    assert _inactividad(cur, b)[-1]["datos"]["motivo"] == "llamada_originada"
    assert esc.estado(b)["estado"] == "preview" and esc.estado(b)["llamada_id"] is not None
    # El latido que llega después no escribe nada más.
    assert sesiones.latir(cur, b.participante_id, 0) is None
    assert [x["datos"].get("motivo") for x in db.todos(cur, """SELECT datos FROM invoke.evento WHERE participante_id = %s
            AND tipo = 'estado_participante' ORDER BY id""", (b.participante_id,))][-2:] == ["inactividad", "fin_inactividad"]


@pytest.mark.usefixtures("dsn_base")
def test_c99_un_evento_ajeno_no_saca_de_la_pausa(cur, esc):
    """R99.6 («la primera interacción») y R99.4: un supervisor que cierra o suelta el caso de un encuestador
    ausente cierra el tramo, pero no lo saca de la pausa automática ni corre el cierre de C16; lo saca su
    primera interacción, que el latido ve aunque el tramo ya esté cerrado."""
    from invoke.servicios import sesiones, supervision

    sup = esc.usuario("Sup", roles=("supervisor",))
    e, a, caso = _con_caso(cur, esc, caso_hace=1500, interaccion_hace=1000)
    assert sesiones.latir(cur, a.participante_id, 1000) == "inactividad_iniciada"
    supervision.aplicar_estado_extendido(cur, sup, caso["id"], 18, "duplicado")      # reabrir, del supervisor
    assert _inactividad(cur, a)[-1]["tipo"] == "inactividad_terminada"
    assert esc.estado(a)["estado"] == "pausa" and _ultimo_estado(cur, a)["datos"]["motivo"] == "inactividad"
    # C16 sigue contando desde la última interacción (hace 1000 s), no desde el evento del supervisor: con un
    # umbral de 900 s ya vence.
    _latido_en(cur, a, visto_hace=5, interaccion_hace=1000)
    vencidas = db.todos(cur, """SELECT * FROM invoke.sesiones_vencidas(interval '90 seconds', interval '900 seconds')
                                WHERE participante_id = %s""", (a.participante_id,))
    assert [v["motivo"] for v in vencidas] == ["inactividad"]
    # Lo mismo con un caso_liberado del supervisor.
    e2, b, caso2 = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    sesiones.latir(cur, b.participante_id, 600)
    _ev(cur, "caso_liberado", caso2, b, None, autor=sup.uid, datos={"motivo": "supervisor"})
    assert esc.estado(b)["estado"] == "pausa" and esc.estado(b)["inactivo_desde"] is None
    # Su primera interacción lo saca: sin el caso, a «disponible».
    assert sesiones.latir(cur, b.participante_id, 0) is None
    assert esc.estado(b)["estado"] == "disponible"
    assert _ultimo_estado(cur, b)["datos"] == {"estado": "disponible", "motivo": "fin_inactividad"}


@pytest.mark.usefixtures("dsn_base")
def test_c99_la_pausa_de_otra_sesion_no_se_deshace(cur, esc):
    """R99.6 deshace solo la pausa automática. Si la sesión terminó con la automática puesta (cierre propio con
    el caso en llamada) y abre otra, esa arranca en la pausa de sesion_iniciada, que no es automática: la primera
    interacción no lo pasa a «disponible» sin que lo pida."""
    import uuid

    from invoke.servicios import sesiones

    e = esc.estudio(tolerancia_inactividad_min=5, modo_discado="predictivo")
    a = esc.usuario()
    caso = esc.caso(e)
    ahora = _ahora(cur)
    _en_sesion(cur, e, a, _t(ahora, -1500))
    ll = str(uuid.uuid4())
    tc = _t(ahora, -1200)
    _ev(cur, "llamada_originada", caso, None, tc, llamada_id=ll,
        datos={"numero": caso["numero"], "modo": "predictivo", "tipo": "encuesta"})
    _ev(cur, "llamada_conectada", caso, a, tc, llamada_id=ll)
    _ev(cur, "llamada_finalizada", caso, a, _t(tc, 60), llamada_id=ll, datos={"causa": 16})
    _latido_en(cur, a, visto_hace=0, interaccion_hace=1100)
    assert sesiones.latir(cur, a.participante_id, 1100) == "inactividad_iniciada"
    sesiones.cerrar(cur, a.participante_id, "nueva_sesion")      # el caso, en llamada, sigue siendo suyo
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=a.participante_id,
              datos={"sesion_id": str(uuid.uuid4())})
    assert esc.estado(a)["estado"] == "pausa"
    _latido_en(cur, a, visto_hace=0, interaccion_hace=60)
    sesiones.latir(cur, a.participante_id, 0)
    assert esc.estado(a)["estado"] == "pausa"
    assert _ultimo_estado(cur, a)["datos"]["motivo"] == "inactividad", "no escribió ninguna vuelta"


@pytest.mark.usefixtures("dsn_base")
def test_c99_en_la_pausa_no_atendio_la_llamada_no_es_inactividad(cur, esc):
    """Criterio 3: en llamada no hay inactividad. Power: la llamada entregada no se atendió y el pacer lo pausó
    (no_atendio, C16) a los 15 s, pero la llamada siguió 300 s; su fin no mueve pe.desde (la pausa no cambia de
    estado). El tramo empieza al terminar la llamada, no en la pausa."""
    import uuid

    from invoke.servicios import sesiones

    e = esc.estudio(tolerancia_inactividad_min=5, modo_discado="power")
    a = esc.usuario()
    caso = esc.caso(e)
    ahora = _ahora(cur)
    _en_sesion(cur, e, a, _t(ahora, -1200))
    ll = str(uuid.uuid4())
    tc = _t(ahora, -700)
    _ev(cur, "llamada_originada", caso, None, tc, llamada_id=ll, datos={"numero": caso["numero"], "modo": "power", "tipo": "encuesta"})
    _ev(cur, "llamada_conectada", caso, a, tc, llamada_id=ll)
    db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=a.participante_id, autor="pacer",
              ocurrido_en=_t(tc, 15), datos={"estado": "pausa", "motivo": "no_atendio"})
    tf = _t(ahora, -400)
    _ev(cur, "llamada_finalizada", caso, a, tf, llamada_id=ll, datos={"causa": 16})
    _latido_en(cur, a, visto_hace=0, interaccion_hace=1100)
    assert sesiones.latir(cur, a.participante_id, 1100) == "inactividad_iniciada"
    assert _inactividad(cur, a)[0]["ocurrido_en"] == tf
    r = _reloj(cur, e)[(caso["id"], a.participante_id)]
    assert r["neta_s"] >= 300 and r["asignado_s"] == r["neta_s"] + r["inactivo_s"]


@pytest.mark.usefixtures("dsn_base")
def test_c99_el_tramo_que_cierra_un_evento_termina_en_el_evento(cur, esc):
    """Con el puesto vivo (último latido hace 25 s), el tramo que cierra un evento termina a la hora del evento:
    la hora del último latido es solo para el puesto que dejó de latir (criterio 8)."""
    from invoke.servicios import sesiones

    e, a, caso = _con_caso(cur, esc, caso_hace=900, interaccion_hace=600)
    sesiones.latir(cur, a.participante_id, 600)
    _latido_en(cur, a, visto_hace=25, interaccion_hace=600)
    _ev(cur, "caso_liberado", caso, a, None, datos={"motivo": "salteo"})
    ini, ter = _inactividad(cur, a)
    lib = db.uno(cur, "SELECT ocurrido_en FROM invoke.evento WHERE caso_id = %s AND tipo = 'caso_liberado'", (caso["id"],))
    assert ter["ocurrido_en"] == lib["ocurrido_en"]
    r = _reloj(cur, e)[(caso["id"], a.participante_id)]
    assert r["inactivo_s"] == round((lib["ocurrido_en"] - ini["ocurrido_en"]).total_seconds())


@pytest.mark.usefixtures("dsn_base")
def test_c94_el_reloj_no_cuenta_el_futuro(cur, esc):
    """R94.6 y R99.9: un período que termina en el futuro (el «hoy» del tablero va hasta las 00:00 de mañana) no
    infla lo abierto: el caso tomado hace 600 s cuenta 600 s, no hasta medianoche, en el reloj y en el tablero."""
    import datetime as dt

    from invoke.servicios import tablero

    e = esc.estudio(zona_horaria="America/Montevideo")
    a = esc.usuario()
    caso = esc.caso(e)
    ahora = _ahora(cur)
    _en_sesion(cur, e, a, _t(ahora, -900))
    _ev(cur, "caso_asignado", caso, a, _t(ahora, -600))
    futuro = db.todos(cur, "SELECT * FROM invoke.reloj_caso(%s, '-infinity', %s)", (e["id"], ahora + dt.timedelta(hours=6)))
    assert [(f["asignado_s"], f["neta_s"]) for f in futuro] == [(600, 600)]
    sala = tablero.sala(cur, e["id"])
    assert sala["duracion_neta"] == {"casos": 1, "media_s": 600}


@pytest.mark.usefixtures("dsn_base")
def test_c99_tolerancia_por_estudio(cur, esc):
    """R99.1: minutos, por estudio, 5 por omisión, editable desde la administración (de 1 a 60)."""
    from invoke.servicios import estudios

    e = esc.estudio()
    assert e["tolerancia_inactividad_min"] == 5
    assert "tolerancia_inactividad_min" in estudios.EDITABLES
    r = estudios.actualizar(cur, e["id"], {"tolerancia_inactividad_min": 3}, "admin")
    assert r["tolerancia_inactividad_min"] == 3
    hecho = db.uno(cur, """SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'estudio_modificado'
                           ORDER BY id DESC LIMIT 1""", (e["id"],))
    assert hecho["datos"]["cambios"] == {"tolerancia_inactividad_min": 3}
    for malo in (0, 61, 2.5, "5", None, True):
        with pytest.raises(ErrorHttp) as x:
            estudios.actualizar(cur, e["id"], {"tolerancia_inactividad_min": malo}, "admin")
        assert x.value.estado == 400


@pytest.mark.usefixtures("dsn_base")
def test_c99_la_tolerancia_no_reescribe_el_pasado(cur, esc):
    """R99.2: cambiar la tolerancia no toca los tramos ya registrados (son hechos, con la tolerancia con que se
    abrieron); la nueva rige para los que empiezan después."""
    from invoke.servicios import estudios, sesiones

    e, a, caso = _con_caso(cur, esc, tolerancia=5, caso_hace=900, interaccion_hace=600)
    sesiones.latir(cur, a.participante_id, 600)
    sesiones.latir(cur, a.participante_id, 0)
    antes = _inactividad(cur, a)
    estudios.actualizar(cur, e["id"], {"tolerancia_inactividad_min": 30}, "admin")
    assert _inactividad(cur, a) == antes
    # Un tramo que empieza después usa la tolerancia nueva (otro encuestador del mismo estudio, quieto 15 minutos).
    b = esc.usuario()
    otro = esc.caso(e)
    _en_sesion(cur, e, b, _t(_ahora(cur), -1500))
    _ev(cur, "caso_asignado", otro, b, _t(_ahora(cur), -1200))
    _latido_en(cur, b, visto_hace=0, interaccion_hace=900)
    assert sesiones.latir(cur, b.participante_id, 900) is None, "15 min quieto no alcanza con 30 de tolerancia"
    estudios.actualizar(cur, e["id"], {"tolerancia_inactividad_min": 10}, "admin")
    assert sesiones.latir(cur, b.participante_id, 900) == "inactividad_iniciada"
    assert _inactividad(cur, b)[-1]["datos"]["tolerancia_min"] == 10 and antes[0]["datos"]["tolerancia_min"] == 5


@pytest.mark.usefixtures("dsn_base")
def test_c99_la_escucha_no_tiene_inactividad(cur, esc):
    """La consola de un supervisor que escucha late, pero no trabaja un caso: su latido no abre tramos."""
    from invoke.servicios import sesiones

    e = esc.estudio(tolerancia_inactividad_min=1)
    sup = esc.usuario("Sup", roles=("supervisor",))
    _en_sesion(cur, e, sup, _t(_ahora(cur), -3600), estado="pausa", escucha=True)
    assert sesiones.latir(cur, sup.participante_id, 3000) is None and _inactividad(cur, sup) == []



# ─────────────────────────── C99 lo que ve la supervisión y el informe (R99.7 a R99.10) ───────────────────────────

ZONA_C99 = "America/Montevideo"


def _hora_local(cur, dia, hhmm, zona=ZONA_C99):
    """El instante de `dia` a la hora `hhmm` en `zona` (los días del informe son días de esa zona)."""
    return db.uno(cur, "SELECT (%s::date + %s::time)::timestamp AT TIME ZONE %s AS t", (dia, hhmm, zona))["t"]


def _sesion_c99(cur, e, u, ini, *, escucha=False):
    """Abre una sesión de `u` en `e` en `ini` (disponible, salvo la de escucha). Devuelve con qué cerrarla."""
    import uuid

    sid = str(uuid.uuid4())
    cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s) ON CONFLICT DO NOTHING", (e["id"], u.uid))
    db.evento(cur, "sesion_iniciada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=ini,
              datos={"sesion_id": sid, **({"escucha": True} if escucha else {})})
    if not escucha:
        db.evento(cur, "estado_participante", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=ini,
                  datos={"estado": "disponible"})

    def cerrar(fin):
        db.evento(cur, "sesion_finalizada", estudio_id=e["id"], participante_id=u.participante_id, ocurrido_en=fin,
                  datos={"sesion_id": sid, "motivo": "salir"})
    return cerrar


def _tramo_c99(cur, caso, u, ini, fin=None):
    _ev(cur, "inactividad_iniciada", caso, u, ini)
    if fin is not None:
        _ev(cur, "inactividad_terminada", caso, u, fin, datos={"motivo": "interaccion"})


def _escenario_informe(cur, esc):
    """Dos estudios en la misma zona, dos encuestadores, los tres días anteriores a hoy (d1, d2, d3):
      d1, A, Uno: sesión 10:00–12:00; caso 10:10–11:00 con dos tramos inactivos, de 10 y de 2 minutos; después una
          sesión de escucha 12:30–13:00, que no suma.
      d2, B, Uno: sesión 09:00–10:00; caso 09:10–09:30 con un tramo de 5 minutos.
      d2 → d3, A, Dos: sesión 23:00–01:00; caso 23:30–00:30 con un tramo 23:50–00:10 que cruza la medianoche."""
    import datetime as dt

    hoy = db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date AS d", (ZONA_C99,))["d"]
    d1, d2, d3 = (hoy - dt.timedelta(days=n) for n in (3, 2, 1))
    a = esc.estudio(zona_horaria=ZONA_C99)
    b = esc.estudio(zona_horaria=ZONA_C99)
    # El resumen del tablero mira todo el operativo, desde que se creó el estudio.
    cur.execute("UPDATE invoke.estudio SET creado_en = %s WHERE id IN (%s, %s)", (_hora_local(cur, d1, "00:00"), a["id"], b["id"]))
    u1, u2 = esc.usuario("Uno"), esc.usuario("Dos")
    a1, a2, b1 = esc.caso(a), esc.caso(a), esc.caso(b)

    def h(d, x):
        return _hora_local(cur, d, x)

    cerrar = _sesion_c99(cur, a, u1, h(d1, "10:00"))
    _ev(cur, "caso_asignado", a1, u1, h(d1, "10:10"))
    _tramo_c99(cur, a1, u1, h(d1, "10:20"), h(d1, "10:30"))
    _tramo_c99(cur, a1, u1, h(d1, "10:40"), h(d1, "10:42"))
    _ev(cur, "caso_liberado", a1, u1, h(d1, "11:00"))
    cerrar(h(d1, "12:00"))
    _sesion_c99(cur, a, u1, h(d1, "12:30"), escucha=True)(h(d1, "13:00"))

    cerrar = _sesion_c99(cur, b, u1, h(d2, "09:00"))
    _ev(cur, "caso_asignado", b1, u1, h(d2, "09:10"))
    _tramo_c99(cur, b1, u1, h(d2, "09:15"), h(d2, "09:20"))
    _ev(cur, "caso_liberado", b1, u1, h(d2, "09:30"))
    cerrar(h(d2, "10:00"))

    cerrar = _sesion_c99(cur, a, u2, h(d2, "23:00"))
    _ev(cur, "caso_asignado", a2, u2, h(d2, "23:30"))
    _tramo_c99(cur, a2, u2, h(d2, "23:50"), h(d3, "00:10"))
    _ev(cur, "caso_liberado", a2, u2, h(d3, "00:30"))
    cerrar(h(d3, "01:00"))
    return {"d1": d1, "d2": d2, "d3": d3, "a": a, "b": b, "u1": u1, "u2": u2, "h": h}


def _informe(cur, x, desde, hasta, estudios=()):
    """Las filas del informe de los dos encuestadores del escenario (la base de tests es compartida), por (día, quién)."""
    from invoke.servicios import inactividad

    d = inactividad.informe(cur, {"desde": str(desde), "hasta": str(hasta), "estudios": ",".join(str(e["id"]) for e in estudios)})
    nuestros = {x["u1"].participante_id: "Uno", x["u2"].participante_id: "Dos"}
    return d, {(f["dia"], nuestros[f["participante_id"]]): f for f in d["filas"] if f["participante_id"] in nuestros}


def _get(u, ruta, query):
    from invoke import api
    from invoke.enrutador import Peticion

    return api.despachar(Peticion("GET", ruta, query, b"", {"X-Dev-Uid": u.uid}))


def _segundos(v):
    """Una duración leída del Excel ([h]:mm:ss): openpyxl la devuelve como timedelta, o como fracción de día."""
    import datetime as dt

    if isinstance(v, dt.timedelta):
        return round(v.total_seconds())
    if isinstance(v, dt.time):
        return v.hour * 3600 + v.minute * 60 + v.second
    return round(float(v) * 86400)


@pytest.mark.usefixtures("dsn_base")
def test_c99_informe(cur, esc, monkeypatch):
    """Criterio 44: el informe filtra por fecha y por un estudio, varios o todos, y trae tramos además del total. Una fila
    por encuestador y día con tiempo logueado, asignado e inactivo (R99.10)."""
    import csv
    import io
    import json

    from openpyxl import load_workbook

    monkeypatch.setenv("INVOKE_TZ", ZONA_C99)
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    x = _escenario_informe(cur, esc)
    d1, d2, d3, a, b = x["d1"], x["d2"], x["d3"], x["a"], x["b"]

    # (a) un día: solo las filas de ese día. (c) dos tramos, inactivo entero (600 + 120), la escucha no suma (e).
    d, filas = _informe(cur, x, d1, d1)
    assert set(filas) == {(d1, "Uno")}
    f = filas[(d1, "Uno")]
    assert (f["logueado_s"], f["asignado_s"], f["inactivo_s"], f["tramos"]) == (7200, 3000, 720, 2)
    assert f["estudios"] == a["codigo"] and d["zona"] == ZONA_C99

    # (b) un estudio, varios, todos.
    _, solo_a = _informe(cur, x, d1, d3, [a])
    assert set(solo_a) == {(d1, "Uno"), (d2, "Dos"), (d3, "Dos")}, "el día de Uno en B no está con solo A"
    _, a_y_b = _informe(cur, x, d1, d3, [a, b])
    _, todos = _informe(cur, x, d1, d3)
    assert a_y_b == todos and set(todos) == {(d1, "Uno"), (d2, "Uno"), (d2, "Dos"), (d3, "Dos")}
    assert (todos[(d2, "Uno")]["estudios"], todos[(d2, "Uno")]["inactivo_s"], todos[(d2, "Uno")]["tramos"]) == (b["codigo"], 300, 1)
    _, solo_b = _informe(cur, x, d1, d3, [b])
    assert set(solo_b) == {(d2, "Uno")}

    # (d) logueado ≥ asignado ≥ inactivo en cada fila.
    for f in todos.values():
        assert f["logueado_s"] >= f["asignado_s"] >= f["inactivo_s"] >= 0

    # (f) el tramo que cruza la medianoche parte los segundos y se cuenta una vez, el día en que empieza.
    assert (todos[(d2, "Dos")]["inactivo_s"], todos[(d2, "Dos")]["tramos"]) == (600, 1)
    assert (todos[(d3, "Dos")]["inactivo_s"], todos[(d3, "Dos")]["tramos"]) == (600, 0)
    assert (todos[(d2, "Dos")]["logueado_s"], todos[(d3, "Dos")]["logueado_s"]) == (3600, 3600)
    assert (todos[(d2, "Dos")]["asignado_s"], todos[(d3, "Dos")]["asignado_s"]) == (1800, 1800)

    # El reloj cierra: asignado − inactivo del día es la duración neta (C94) de sus tramos en ese día.
    neta = db.uno(cur, "SELECT sum(neta_s)::int AS n FROM invoke.reloj_caso(%s, %s, %s) WHERE participante_id = %s",
                  (a["id"], x["h"](d1, "00:00"), x["h"](d2, "00:00"), x["u1"].participante_id))["n"]
    assert neta == 3000 - 720

    # (g) el Excel y el CSV traen los mismos números que el json, por la ruta y con su nombre.
    sup = esc.usuario("Sup", roles=("supervisor",))
    q = {"desde": str(d1), "hasta": str(d3), "estudios": f"{a['id']},{b['id']}"}
    r = _get(sup, "/api/supervision/inactividad", q)
    assert r.estado == 200
    j = json.loads(r.cuerpo)
    nuestras = [f for f in j["filas"] if f["participante_id"] in (x["u1"].participante_id, x["u2"].participante_id)]
    assert len(nuestras) == 4 and j["totales"]["tramos"] == sum(f["tramos"] for f in j["filas"])
    base = f"inactividad-{d1:%Y%m%d}-{d3:%Y%m%d}-America_Montevideo"
    r = _get(sup, "/api/supervision/inactividad", {**q, "formato": "csv"})
    assert r.estado == 200 and r.tipo.startswith("text/csv") and f'filename="{base}.csv"' in r.cabeceras["Content-Disposition"]
    assert r.cuerpo.startswith("\ufeff".encode())
    texto = r.cuerpo.decode("utf-8-sig")
    lineas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    # C107: al final, las horas trabajadas (sin pausas con tipo, no hay columnas por tipo).
    assert lineas[0] == ["fecha", "encuestador", "estudios", "logueado_s", "asignado_s", "inactivo_s", "tramos", "trabajado_s"]
    por_csv = {(ln[0], ln[1]): [int(v) for v in ln[3:7]] for ln in lineas[1:]}
    for f in nuestras:
        assert por_csv[(f["dia"], f["encuestador"])] == [f["logueado_s"], f["asignado_s"], f["inactivo_s"], f["tramos"]]
    r = _get(sup, "/api/supervision/inactividad", {**q, "formato": "xlsx"})
    assert r.estado == 200 and f'filename="{base}.xlsx"' in r.cabeceras["Content-Disposition"]
    libro = load_workbook(io.BytesIO(r.cuerpo))
    assert libro.sheetnames == ["Ficha", "Inactividad por día"]
    ficha = {fila[0]: fila[1] for fila in libro["Ficha"].iter_rows(min_row=2, values_only=True)}
    assert ficha["Zona horaria"] == ZONA_C99 and ficha["Estudios"] == ", ".join(sorted([a["codigo"], b["codigo"]]))
    hoja = libro["Inactividad por día"]
    cab = [c.value for c in hoja[1]]
    assert cab == ["Fecha", "Encuestador", "Estudios", "Tiempo logueado", "Tiempo asignado", "Tiempo inactivo", "Tramos inactivos",
                   "Horas trabajadas"]
    assert hoja.cell(row=2, column=6).number_format == "[h]:mm:ss"
    por_xlsx = {}
    for fila in hoja.iter_rows(min_row=2, values_only=True):
        if fila[1] == "Total":
            assert [_segundos(v) for v in fila[3:6]] + [fila[6]] == [j["totales"][k] for k in ("logueado_s", "asignado_s", "inactivo_s", "tramos")]
            continue
        por_xlsx[(str(fila[0])[:10], fila[1])] = [_segundos(v) for v in fila[3:6]] + [fila[6]]
    for f in nuestras:
        assert por_xlsx[(f["dia"], f["encuestador"])] == [f["logueado_s"], f["asignado_s"], f["inactivo_s"], f["tramos"]]

    # (h) más de 92 días, el período al revés, sin fechas, un estudio que no es número o un formato que no existe: 400.
    import datetime as dt

    for malo in ({"desde": str(d3 - dt.timedelta(days=92)), "hasta": str(d3)}, {"desde": str(d3), "hasta": str(d1)},
                 {"hasta": str(d3)}, {"desde": "ayer", "hasta": str(d3)}, {**q, "estudios": "1,x"}, {**q, "formato": "pdf"}):
        assert _get(sup, "/api/supervision/inactividad", malo).estado == 400, malo
    assert _get(sup, "/api/supervision/inactividad", {"desde": str(d3 - dt.timedelta(days=91)), "hasta": str(d3)}).estado == 200


@pytest.mark.usefixtures("dsn_base")
def test_c99_informe_roles(cur, esc, monkeypatch):
    """El informe lleva nombres: supervisión y administración, como la vista Sala del tablero. El encuestador y la
    investigación, 403."""
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    q = {"desde": "2026-01-01", "hasta": "2026-01-02"}
    for rol, estado in (("encuestador", 403), ("investigador", 403), ("supervisor", 200), ("administrador", 200)):
        assert _get(esc.usuario(rol, roles=(rol,)), "/api/supervision/inactividad", q).estado == estado, rol


def _zona_de_dia():
    """Una zona en la que ahora es de día (entre las 3 y las 21): la card cuenta desde las 00:00 del estudio, y los
    eventos del test van hasta hora y media atrás."""
    import datetime as dt
    from zoneinfo import ZoneInfo

    for z in ("America/Montevideo", "Europe/Madrid", "Asia/Tokyo", "Pacific/Auckland"):
        if 3 <= dt.datetime.now(ZoneInfo(z)).hour < 21:
            return z
    raise AssertionError("ninguna zona de día")


@pytest.mark.usefixtures("dsn_base")
def test_c99_sala_muestra_inactividad(cur, esc):
    """R99.7 y R99.8: la card de la sala trae lo inactivo de hoy (los tramos cerrados más el abierto hasta ahora) y la
    cantidad de tramos, en el estudio en que trabaja; y quién está inactivo ahora, desde la última interacción. Ayer no
    cuenta, ni otro estudio."""
    from invoke.servicios import supervision

    zona = _zona_de_dia()
    e, otro = esc.estudio(zona_horaria=zona), esc.estudio(zona_horaria=zona)
    a, quieto = esc.usuario("Ana"), esc.usuario("Beto")
    ahora = _ahora(cur)
    ayer = _t(ahora, -86400)
    # Ayer, en el mismo estudio: un tramo que no es de hoy.
    cerrar = _sesion_c99(cur, e, a, _t(ayer, -600))
    c0 = esc.caso(e)
    _ev(cur, "caso_asignado", c0, a, _t(ayer, -500))
    _tramo_c99(cur, c0, a, _t(ayer, -400), _t(ayer, -100))
    _ev(cur, "caso_liberado", c0, a, _t(ayer, -50))
    cerrar(_t(ayer, 0))
    # Hoy, en otro estudio: un tramo que no es de esta card.
    cerrar = _sesion_c99(cur, otro, a, _t(ahora, -5000))
    c1 = esc.caso(otro)
    _ev(cur, "caso_asignado", c1, a, _t(ahora, -4900))
    _tramo_c99(cur, c1, a, _t(ahora, -4800), _t(ahora, -4500))
    _ev(cur, "caso_liberado", c1, a, _t(ahora, -4400))
    cerrar(_t(ahora, -4300))
    # Hoy, en este estudio: uno cerrado de 300 s y uno abierto desde hace 600.
    _sesion_c99(cur, e, a, _t(ahora, -3000))
    c2 = esc.caso(e)
    _ev(cur, "caso_asignado", c2, a, _t(ahora, -2800))
    _tramo_c99(cur, c2, a, _t(ahora, -2700), _t(ahora, -2400))
    _tramo_c99(cur, c2, a, _t(ahora, -600))
    _sesion_c99(cur, e, quieto, _t(ahora, -3000))
    puestos = {p["participante_id"]: p for p in supervision.sala(cur, e["id"])}
    p = puestos[a.participante_id]
    assert p["tramos_hoy"] == 2
    assert abs(p["inactivo_hoy_s"] - 900) <= 2
    abierto = _inactividad(cur, a)[-1]
    assert abierto["tipo"] == "inactividad_iniciada" and p["inactivo_desde"] == abierto["ocurrido_en"]
    assert abs(p["inactivo_hace_s"] - 600) <= 2
    q = puestos[quieto.participante_id]
    assert (q["inactivo_hoy_s"], q["tramos_hoy"], q["inactivo_desde"], q["inactivo_hace_s"]) == (0, 0, None, None)
    # La consola sin filtro trae a todos: la card de cada uno, en su estudio.
    assert supervision.sala(cur)[0].keys() >= {"inactivo_hoy_s", "tramos_hoy", "inactivo_desde", "inactivo_hace_s"}


def test_c99_sala_refresca_la_foto():
    """Un tramo que se abre o se cierra rehace la foto del supervisor aunque el estado del puesto no cambie."""
    import asyncio

    from services.sala import main as sala_main

    assert {"inactividad_iniciada", "inactividad_terminada"} <= sala_main.PARA_SUPERVISOR
    s = sala_main.Sala()
    s.supervisores[object()] = 7
    for tipo in ("inactividad_iniciada", "inactividad_terminada"):
        s._pendiente_foto.clear()
        asyncio.run(s.al_evento({"id": 1, "tipo": tipo, "participante_id": None, "estudio_id": 7}))
        assert s._pendiente_foto == {7}


@pytest.mark.usefixtures("dsn_base")
def test_c99_tablero_por_encuestador_y_estudio(cur, esc, monkeypatch):
    """R99.9: en los tableros, la inactividad por encuestador (Sala) y por estudio (Operativo y Resumen), con los mismos
    números que el informe del mismo estudio en su zona, y en el Excel de la sala."""
    import datetime as dt
    import io

    from openpyxl import load_workbook

    from invoke.servicios import tablero, tablero_excel

    monkeypatch.setenv("INVOKE_TZ", ZONA_C99)
    x = _escenario_informe(cur, esc)
    a, d1, d3 = x["a"], x["d1"], x["d3"]
    s = tablero.sala(cur, a["id"], str(d1), str(d3))["inactividad"]
    _, inf = _informe(cur, x, d1, d3, [a])
    for f in s["por_encuestador"]:
        nombre = "Uno" if f["participante_id"] == x["u1"].participante_id else "Dos"
        suyas = [r for (dia, quien), r in inf.items() if quien == nombre]
        for k in ("logueado_s", "asignado_s", "inactivo_s", "tramos"):
            assert f[k] == sum(r[k] for r in suyas), (nombre, k)
    por = {f["participante_id"]: f for f in s["por_encuestador"]}
    assert (por[x["u1"].participante_id]["inactivo_s"], por[x["u1"].participante_id]["tramos"]) == (720, 2)
    assert (por[x["u2"].participante_id]["inactivo_s"], por[x["u2"].participante_id]["tramos"]) == (1200, 1)
    assert s["total"] == {"logueado_s": 7200 + 7200, "asignado_s": 3000 + 3600, "inactivo_s": 1920, "tramos": 3}
    assert tablero.operativo(cur, a["id"], str(d1), str(d3))["inactividad"] == s["total"]
    # El resumen mira todo el operativo (hoy no hay nada más).
    fila = next(f for f in tablero.resumen(cur) if f["id"] == a["id"])
    assert (fila["inactivo_s"], fila["tramos_inactivos"]) == (1920, 3)
    # El Excel de la sala trae la hoja con los mismos números.
    d = tablero.sala(cur, a["id"], str(d1), str(d3))
    libro = load_workbook(io.BytesIO(tablero_excel.sala(d, dt.datetime.now(dt.timezone.utc))[0]))
    filas = list(libro["Inactividad"].iter_rows(values_only=True))
    assert filas[0] == ("Encuestador", "Tiempo logueado", "Tiempo asignado", "Tiempo inactivo", "Tramos inactivos")
    total = filas[-1]
    assert total[0] == "Total" and [_segundos(v) for v in total[1:4]] == [14400, 6600, 1920] and total[4] == 3
