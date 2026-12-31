"""Mide la pantalla «Liquidación» de C104 con 100 encuestadores y más de 30.000 completas en el mes (R104.3).

Uso:
    python scripts/medir_liquidacion.py --dsn postgresql://postgres@localhost:5432/postgres

Crea una base descartable (`tmp_c104_medir`) en el servidor del DSN, le aplica las migraciones y carga una historia
de campo: 100 encuestadores en 10 estudios, de lunes a sábado, desde cuatro meses antes del mes pasado hasta ayer.
Cada jornada es una sesión de 09:00 a 15:00 en su estudio (y de 15:00 a 17:00 en otro, tres de cada diez días) con
60 intentos cada 6 minutos: 13 completas, 20 rechazos y 27 no contesta, con sus eventos de caso, de llamada y tres
tramos inactivos. C107: cada jornada tiene además una pausa de Almuerzo (no cuenta como horas trabajadas) y una de
Capacitación (cuenta), con su tipo y su versión como las sella la base; terminan en el intento siguiente. Son unos 6
millones de eventos. Hay 300 completas promovidas y 1.000 corregidas a rechazo en el mes medido. Las vigencias (valor de los estudios, condición de cada encuestador y parámetros) rigen desde antes.

La carga va por SQL con los disparadores de usuario de `invoke.evento` y `invoke.caso` apagados (el cálculo lee solo
eventos y vigencias: regla 2) y en orden cronológico; después ANALYZE. Mide con JIT encendido en la sesión, como
Cloud SQL con PostgreSQL 16 (las funciones de la pantalla lo apagan):

  * el resumen del mes pasado (`invoke.liquidacion_resumen`, lo que carga la pantalla), siete veces en la misma
    conexión (como una del pool: plpgsql podía pasar al plan genérico desde la sexta): menos de 5 s cada una;
  * el detalle de un encuestador (`invoke.liquidacion_mes` con su participante), seis veces;
  * como referencia, el cálculo sin el envoltorio con JIT encendido y apagado.

Al terminar borra la base, aunque algo falle. Nunca toca la base del DSN. Sale con 1 si el resumen no cumple.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pathlib
import sys
import time
from zoneinfo import ZoneInfo

import psycopg

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))

from migrar import aplicar  # noqa: E402

BASE = "tmp_c104_medir"
PANTALLA_MAX_S = 5.0
ZONA = "America/Montevideo"

CARGA = """
ALTER TABLE invoke.evento DISABLE TRIGGER USER;
ALTER TABLE invoke.caso DISABLE TRIGGER USER;
INSERT INTO invoke.usuario (uid, email, nombre, roles) VALUES ('medir-sup', 'medir-sup@equipos.test', 'Supervisión', ARRAY['supervisor']);
INSERT INTO invoke.usuario (uid, email, nombre, roles)
  SELECT 'medir-' || i, 'medir-' || i || '@equipos.test', 'Encuestador ' || lpad(i::text, 3, '0'), ARRAY['encuestador']
  FROM generate_series(1, %(n)s) i;
INSERT INTO invoke.participante (id, tipo, usuario_uid, nombre)
  SELECT 100000 + i, 'encuestador_webrtc', 'medir-' || i, 'Encuestador ' || i FROM generate_series(1, %(n)s) i;
INSERT INTO invoke.estudio (id, codigo, nombre, estado, zona_horaria)
  SELECT 1000 + i, 'M' || i, 'Medición ' || i, 'activo', 'America/Montevideo' FROM generate_series(1, 10) i;
INSERT INTO invoke.guia (id, estudio_id, nombre, semilla) SELECT 1000 + i, 1000 + i, 'base', 7 FROM generate_series(1, 10) i;
INSERT INTO invoke.liquidacion_valor_estudio (estudio_id, desde, valor_caso, calificado, creado_por)
  SELECT 1000 + i, %(desde)s::date, 150 + 10 * i, i <= 2, 'medir-sup' FROM generate_series(1, 10) i;
INSERT INTO invoke.liquidacion_condicion (usuario_uid, desde, condicion, pct_antiguedad, pct_idiomas, creado_por)
  SELECT 'medir-' || i, %(desde)s::date, CASE WHEN i %% 3 = 0 THEN 'variable' ELSE 'fijo' END, i %% 11, i %% 4 * 2.5, 'medir-sup'
  FROM generate_series(1, %(n)s) i;
INSERT INTO invoke.liquidacion_parametros (desde, jornal_minimo, jornal_calificado, minimo_semana_min, minimo_finde_min, creado_por)
  VALUES (%(desde)s::date, 1200, 1500, 240, 180, 'medir-sup');
SELECT setseed(0.42);
CREATE TEMP TABLE jornada AS
  SELECT row_number() OVER () AS j, p, d::date AS dia, 1001 + (p %% 10) AS est1, 1001 + ((p + 3) %% 10) AS est2,
         random() < 0.3 AS doble, (d::date + time '09:00') AT TIME ZONE 'America/Montevideo' AS t0
  FROM generate_series(1, %(n)s) p, generate_series(%(desde)s::date, %(hasta)s::date, interval '1 day') d
  WHERE EXTRACT(isodow FROM d) <> 7;
CREATE TEMP TABLE intento AS
  SELECT row_number() OVER () AS caso_id, j.*, k, j.t0 + make_interval(mins => 6 * k) AS t,
         CASE WHEN k %% 5 = 0 OR k = 59 THEN 3 WHEN k %% 5 IN (1, 2) AND k < 50 THEN 4 ELSE 0 END AS enc, gen_random_uuid() AS ll
  FROM jornada j, generate_series(0, 59) k;
INSERT INTO invoke.caso (id, estudio_id, guia_id, creado_en, orden_aleatorio)
  SELECT 1000000 + caso_id, est1, est1, t0 - interval '1 day', random() FROM intento;
INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, participante_id, datos)
  SELECT x.tipo, x.t, x.t, x.est, 100000 + j.p, jsonb_build_object('sesion_id', x.s || j.j)
  FROM jornada j
  CROSS JOIN LATERAL (VALUES ('sesion_iniciada', j.t0, j.est1, 's1-', true),
                             ('sesion_finalizada', j.t0 + interval '6 hours', j.est1, 's1-', true),
                             ('sesion_iniciada', j.t0 + interval '6 hours', j.est2, 's2-', j.doble),
                             ('sesion_finalizada', j.t0 + interval '8 hours', j.est2, 's2-', j.doble)) x(tipo, t, est, s, va)
  WHERE x.va
  ORDER BY x.t;
INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, caso_id, llamada_id, participante_id, datos)
  SELECT x.tipo, x.t, x.t, i.est1, 1000000 + i.caso_id, x.ll, 100000 + i.p, x.datos
  FROM intento i
  CROSS JOIN LATERAL (VALUES
    ('caso_asignado', i.t, NULL::uuid, '{}'::jsonb, true),
    ('llamada_originada', i.t + interval '5 s', i.ll, '{"modo": "preview"}'::jsonb, true),
    ('llamada_conectada', i.t + interval '20 s', i.ll, '{}'::jsonb, i.enc > 0),
    ('llamada_finalizada', i.t + interval '4 min', i.ll, '{"causa": 16}'::jsonb, true),
    ('disposicion_telefono', i.t + interval '4 min 10 s', i.ll, jsonb_build_object('codigo', CASE WHEN i.enc > 0 THEN 4 ELSE 6 END), true),
    ('disposicion_encuesta', i.t + interval '4 min 20 s', i.ll, jsonb_build_object('codigo', i.enc, 'origen', 'encuestador'), i.enc > 0),
    ('caso_liberado', i.t + interval '4 min 30 s', NULL::uuid, '{}'::jsonb, true),
    ('inactividad_iniciada', i.t + interval '1 min', NULL::uuid, '{}'::jsonb, i.k IN (7, 23, 41)),
    ('inactividad_terminada', i.t + interval '2 min', NULL::uuid, '{"motivo": "interaccion"}'::jsonb, i.k IN (7, 23, 41))
  ) x(tipo, t, ll, datos, va)
  WHERE x.va
  ORDER BY x.t;
-- C107: una pausa de Almuerzo y una de Capacitación por jornada, después del intento 30 y del 40 (las corta el siguiente).
INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, participante_id, datos)
  SELECT 'estado_participante', x.t, x.t, j.est1, 100000 + j.p,
         jsonb_build_object('estado', 'pausa', 'motivo', v.nombre, 'tipo_pausa_id', v.tipo_pausa_id,
                            'tipo_pausa_version', v.version_id, 'sesion_id', 's1-' || j.j)
  FROM jornada j
  CROSS JOIN LATERAL (VALUES ('Almuerzo', j.t0 + interval '3 hours 4 min 40 s'),
                             ('Capacitación', j.t0 + interval '4 hours 4 min 40 s')) x(nombre, t)
  JOIN invoke.tipos_pausa_vigentes() v ON v.nombre = x.nombre
  ORDER BY x.t;
-- En el mes medido: 1.000 completas corregidas a rechazo y 300 interrumpidas promovidas (C60), hoy.
INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, caso_id, llamada_id, autor, datos)
  SELECT 'disposicion_encuesta', now(), now(), x.est1, 1000000 + x.caso_id, x.ll, 'medir-sup',
         jsonb_build_object('codigo', 4, 'origen', 'reclasificacion', 'desde', 3, 'motivo', 'medición',
                            'posicion', (SELECT e.id FROM invoke.evento e WHERE e.llamada_id = x.ll AND e.tipo = 'disposicion_encuesta'))
  FROM (SELECT * FROM intento WHERE enc = 3 AND dia >= %(mes)s::date AND dia < (%(mes)s::date + interval '1 month') ORDER BY caso_id LIMIT 1000) x;
INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, caso_id, llamada_id, participante_id, datos)
  SELECT 'disposicion_encuesta', x.t + interval '5 min', x.t + interval '5 min', x.est1, 1000000 + x.caso_id, x.ll, 100000 + x.p,
         '{"codigo": 7, "origen": "encuestador", "motivo": "se cortó"}'
  FROM (SELECT * FROM intento WHERE enc = 4 AND dia >= %(mes)s::date AND dia < (%(mes)s::date + interval '1 month') ORDER BY caso_id LIMIT 300) x;
INSERT INTO invoke.evento (tipo, ocurrido_en, registrado_en, estudio_id, caso_id, autor, datos)
  SELECT 'disposicion_encuesta', now(), now(), x.est1, 1000000 + x.caso_id, 'medir-sup',
         '{"codigo": 3, "origen": "promocion", "desde": 7, "motivo": "medición"}'
  FROM (SELECT * FROM intento WHERE enc = 4 AND dia >= %(mes)s::date AND dia < (%(mes)s::date + interval '1 month') ORDER BY caso_id LIMIT 300) x;
ALTER TABLE invoke.evento ENABLE TRIGGER USER;
ALTER TABLE invoke.caso ENABLE TRIGGER USER;
"""


def _servidor(dsn: str, base: str) -> str:
    return psycopg.conninfo.make_conninfo(dsn, dbname=base)


def _como_la_aplicacion(c) -> bool:
    """Mide como `invoke_app`, si se puede. En Cloud SQL con PostgreSQL 16, `postgres` no es superusuario y no puede
    hacer SET ROLE a un rol que solo administra: mide como el usuario de la conexión, dueño de las mismas funciones."""
    c.execute("SAVEPOINT rol")
    try:
        c.execute("SET ROLE invoke_app")
    except psycopg.errors.InsufficientPrivilege:
        c.execute("ROLLBACK TO SAVEPOINT rol")
        return False
    c.execute("RELEASE SAVEPOINT rol")
    return True


def _tiempo(c, sql: str, params: tuple) -> tuple[float, list]:
    t0 = time.monotonic()
    filas = c.execute(sql, params).fetchall()
    return time.monotonic() - t0, filas


def medir(dsn: str, encuestadores: int, meses_antes: int, salida=print) -> dict:
    hoy = dt.datetime.now(ZoneInfo(ZONA)).date()
    mes = (hoy.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
    desde = mes
    for _ in range(meses_antes):
        desde = (desde - dt.timedelta(days=1)).replace(day=1)
    hasta = hoy - dt.timedelta(days=1)
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {BASE}")
        c.execute(f"CREATE DATABASE {BASE}")
    try:
        dsn_m = _servidor(dsn, BASE)
        aplicar(dsn_m, salida=lambda *_: None)
        with psycopg.connect(dsn_m) as c:
            t0 = time.monotonic()
            params = {"n": int(encuestadores), "desde": desde.isoformat(), "hasta": hasta.isoformat(), "mes": mes.isoformat()}
            sql = CARGA
            for k, v in params.items():
                sql = sql.replace(f"%({k})s", str(v) if k == "n" else f"'{v}'")
            c.execute(sql.replace("%%", "%"))
            c.commit()
            eventos = c.execute("SELECT count(*) FROM invoke.evento").fetchone()[0]
            pausas = c.execute("""SELECT count(*) FROM invoke.evento WHERE tipo = 'estado_participante'
                                  AND datos ? 'tipo_pausa_version'""").fetchone()[0]
            salida(f"carga: {eventos} eventos ({pausas} pausas con tipo), {encuestadores} encuestadores, {desde} a {hasta}, "
                   f"en {time.monotonic() - t0:.0f} s")
            c.execute("ANALYZE")
            c.commit()
            c.execute("SET jit = on")
            rol = "invoke_app" if _como_la_aplicacion(c) else c.execute("SELECT current_user").fetchone()[0]
            salida(f"mide como {rol}, con jit = {c.execute('SHOW jit').fetchone()[0]} en la sesión; mes medido {mes:%Y-%m}")
            tiempos = []
            for _ in range(7):
                t, filas = _tiempo(c, "SELECT invoke.liquidacion_resumen('medir-sup', %s, %s)", (mes, ZONA))
                tiempos.append(t)
            r = filas[0][0]
            salida(f"resumen: {', '.join(f'{x:.2f} s' for x in tiempos)} -> {r['totales']['encuestadores']} encuestadores, "
                   f"{r['totales']['completas']} completas, total {r['totales']['total']}")
            t_dets = []
            for _ in range(6):
                t, det = _tiempo(c, "SELECT * FROM invoke.liquidacion_mes('medir-sup', %s, %s, 100001)", (mes, ZONA))
                t_dets.append(t)
            t_det = max(t_dets)
            salida(f"detalle de un encuestador: {', '.join(f'{x:.2f} s' for x in t_dets)} ({len(det)} líneas)")
            c.rollback()
            # Referencia: el cálculo sin el envoltorio (como el dueño), con JIT encendido y apagado.
            ref = {}
            for jit in ("on", "off"):
                c.execute(f"SET jit = {jit}")
                ref[jit], _ = _tiempo(c, """SELECT count(*) FROM invoke.liquidacion_calculo(%s, (%s::date + interval '1 month' - interval '1 day')::date, %s)""",
                                      (mes, mes, ZONA))
            salida(f"referencia, liquidacion_calculo sin envoltorio: jit on {ref['on']:.2f} s, jit off {ref['off']:.2f} s")
            return {"resumen_s": max(tiempos), "detalle_s": t_det, "completas": r["totales"]["completas"],
                    "encuestadores": r["totales"]["encuestadores"], "eventos": eventos, "referencia": ref}
    finally:
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {BASE} WITH (FORCE)")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dsn", default=os.environ.get("INVOKE_TEST_DSN") or os.environ.get("DATABASE_URL"))
    p.add_argument("--encuestadores", type=int, default=100)
    p.add_argument("--meses-antes", type=int, default=4, help="meses de historia antes del mes medido")
    a = p.parse_args()
    if not a.dsn:
        sys.exit("Falta --dsn (un servidor donde se pueda crear una base descartable)")
    r = medir(a.dsn, a.encuestadores, a.meses_antes)
    ok = r["resumen_s"] < PANTALLA_MAX_S
    print(f"{'OK' if ok else 'NO CUMPLE'}: la pantalla del mes en {r['resumen_s']:.2f} s (< {PANTALLA_MAX_S:.0f}), "
          f"{r['encuestadores']} encuestadores y {r['completas']} completas, {r['eventos']} eventos")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
