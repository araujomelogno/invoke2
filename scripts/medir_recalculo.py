"""Mide el recálculo de casos de C100 sobre un estudio de 20.000 casos (R100.2 y R100.3).

Uso:
    python scripts/medir_recalculo.py --dsn postgresql://postgres@localhost:5432/postgres

Crea una base descartable (`tmp_c100_medir`) en el servidor del DSN, le aplica las migraciones, carga un estudio
con 20.000 casos y entre 0 y 7 disposiciones de teléfono por caso (como un estudio a mitad de campo: 3% agendados con
agenda hard, 1% en llamada, cerrados por tope), y mide con el tope por caso de 8 a 5 y la espera de «6 No contesta»
de 120 a 240:

  * el aviso (`invoke.consecuencias_recalculo`): tiene que tardar menos de 10 s;
  * la corrida completa, en tandas de 500 confirmadas una por una (como el trabajo): menos de 5 minutos.

Al terminar borra la base, aunque algo falle. Nunca toca la base del DSN. Sale con 1 si no cumple los dos tiempos.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
import time

import psycopg

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))

from migrar import aplicar  # noqa: E402

BASE = "tmp_c100_medir"
AVISO_MAX_S = 10.0
CORRIDA_MAX_S = 300.0

SEMILLA = """
INSERT INTO invoke.estudio (codigo, nombre, zona_horaria) VALUES ('MEDIR', 'medición C100', 'America/Montevideo')
RETURNING id;
"""

CARGA = """
UPDATE invoke.estudio SET estado = 'activo' WHERE id = %(e)s;
INSERT INTO invoke.guia (estudio_id, nombre, semilla) VALUES (%(e)s, 'base', 7);
INSERT INTO invoke.caso (estudio_id, guia_id, propiedades)
SELECT %(e)s, (SELECT id FROM invoke.guia WHERE estudio_id = %(e)s), '{}' FROM generate_series(1, %(n)s);
SELECT setseed(0.42);
CREATE TEMP TABLE plan AS
SELECT c.id AS caso_id,
       ((now() AT TIME ZONE 'America/Montevideo')::date - 12 + floor(random() * 10)::int
          + make_interval(hours => 9 + floor(random() * 12)::int, mins => floor(random() * 60)::int))
         AT TIME ZONE 'America/Montevideo' AS t,
       (ARRAY[6, 6, 6, 6, 6, 6, 6, 3, 3, 9, 9, 7, 8, 30])[1 + floor(random() * 14)::int] AS cod
FROM invoke.caso c
CROSS JOIN LATERAL generate_series(1, floor(random() * 8)::int + (c.id * 0)) g(n)
WHERE c.estudio_id = %(e)s;
DO $$ DECLARE r record; BEGIN
FOR r IN SELECT * FROM plan ORDER BY t, caso_id LOOP
  CONTINUE WHEN (SELECT estado FROM invoke.caso_estado WHERE caso_id = r.caso_id) = 'cerrado';
  INSERT INTO invoke.evento (tipo, ocurrido_en, caso_id, llamada_id, datos)
  VALUES ('disposicion_telefono', r.t, r.caso_id, gen_random_uuid(), jsonb_build_object('codigo', r.cod));
END LOOP; END $$;
CREATE TEMP TABLE ag AS SELECT ce.caso_id, gen_random_uuid() AS l FROM invoke.caso_estado ce
WHERE ce.estudio_id = %(e)s AND ce.estado = 'pendiente' AND ce.intentos BETWEEN 1 AND 5 AND random() < 0.03;
INSERT INTO invoke.evento (tipo, ocurrido_en, caso_id, llamada_id, datos)
SELECT 'disposicion_telefono', now() - interval '1 day', caso_id, l, '{"codigo": 4}' FROM ag;
INSERT INTO invoke.evento (tipo, ocurrido_en, caso_id, llamada_id, datos)
SELECT 'disposicion_encuesta', now() - interval '1 day' + interval '5 minutes', caso_id, l,
       jsonb_build_object('codigo', 5, 'clase', 'hard', 'agenda_desde', now() + interval '3 days') FROM ag;
INSERT INTO invoke.evento (tipo, ocurrido_en, caso_id, llamada_id, datos)
SELECT 'llamada_originada', now(), ce.caso_id, gen_random_uuid(), '{}' FROM invoke.caso_estado ce
WHERE ce.estudio_id = %(e)s AND ce.estado = 'pendiente' AND random() < 0.01;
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


def medir(dsn: str, casos: int, salida=print) -> dict:
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {BASE}")
        c.execute(f"CREATE DATABASE {BASE}")
    try:
        dsn_m = _servidor(dsn, BASE)
        aplicar(dsn_m, salida=lambda *_: None)
        with psycopg.connect(dsn_m) as c:
            e = c.execute(SEMILLA).fetchone()[0]
            t0 = time.monotonic()
            c.execute(CARGA.replace("%(e)s", str(int(e))).replace("%(n)s", str(int(casos))))
            c.commit()
            salida(f"carga: {casos} casos en {time.monotonic() - t0:.0f} s")
            for estado, motivo, n in c.execute("""SELECT estado, motivo_cierre, count(*) FROM invoke.caso_estado
                                                 WHERE estudio_id = %s GROUP BY 1, 2 ORDER BY 1, 2""", (e,)):
                salida(f"  {estado:<10} {motivo or '':<18} {n}")
            c.execute("ANALYZE")
            c.execute("UPDATE invoke.estudio SET tope_intentos_caso = 5 WHERE id = %s", (e,))
            c.execute("UPDATE invoke.regla_reintento SET espera_min = 240 WHERE estudio_id = %s AND codigo_telefono = 6", (e,))
            c.commit()
            rol = "invoke_app" if _como_la_aplicacion(c) else c.execute("SELECT current_user").fetchone()[0]
            salida(f"mide como {rol}")
            t0 = time.monotonic()
            aviso = c.execute("SELECT invoke.consecuencias_recalculo(%s, invoke.config_recalculo(%s))", (e, e)).fetchone()[0]
            t_aviso = time.monotonic() - t0
            c.rollback()
            salida(f"aviso: {t_aviso:.2f} s -> {aviso}")
            _como_la_aplicacion(c)
            rid = c.execute("SELECT invoke.pedir_recalculo(%s, 'medicion')", (e,)).fetchone()[0]
            c.commit()
            t0 = time.monotonic()
            tandas = 0
            while True:
                r = c.execute("SELECT invoke.recalcular_tanda(%s, 500)", (rid,)).fetchone()[0]
                c.commit()
                tandas += 1
                if r["estado"] in ("terminado", "abandonado") or tandas > 10_000:
                    break
            t_corrida = time.monotonic() - t0
            fin = c.execute("""SELECT datos FROM invoke.evento WHERE tipo = 'recalculo_terminado'
                               AND datos ->> 'recalculo' = %s""", (str(rid),)).fetchone()[0]
            salida(f"corrida: {t_corrida:.1f} s en {tandas} tandas -> {fin['totales']}")
            return {"aviso_s": t_aviso, "corrida_s": t_corrida, "tandas": tandas, "aviso": aviso, "fin": fin}
    finally:
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {BASE} WITH (FORCE)")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dsn", default=os.environ.get("INVOKE_TEST_DSN") or os.environ.get("DATABASE_URL"))
    p.add_argument("--casos", type=int, default=20_000)
    a = p.parse_args()
    if not a.dsn:
        sys.exit("Falta --dsn (un servidor donde se pueda crear una base descartable)")
    r = medir(a.dsn, a.casos)
    ok = r["aviso_s"] < AVISO_MAX_S and r["corrida_s"] < CORRIDA_MAX_S
    print(f"{'OK' if ok else 'NO CUMPLE'}: aviso {r['aviso_s']:.2f} s (< {AVISO_MAX_S:.0f}), "
          f"corrida {r['corrida_s']:.1f} s (< {CORRIDA_MAX_S:.0f})")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
