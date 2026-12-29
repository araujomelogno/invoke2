"""Verifica que las migraciones no abran accesos de más.

Falla (código 1) si:
  * algún privilegio de tabla o de función en los esquemas invoke/asterisk no
    figura en db/accesos_esperados.txt (o figura y ya no existe),
  * PUBLIC tiene cualquier privilegio en esos esquemas,
  * algún rol puede modificar una tabla de hechos (evento, respuesta, calidad_red, calidad_tronco,
    propiedad_guia_cambio, telefonia_cambio, estudio_tipo_numero_cambio, parametro_global_cambio,
    rechazo_por_tope, discado_rechazado, las vigencias y los cierres de la liquidación) o escribir una proyección
    (caso_estado, participante_estado, lista_negra, tablero_dia, tablero_marca),
  * algún rol puede escribir directo una tabla de solo lectura (parametro_global: se cambia solo por
    invoke.fijar_parametro_global, que deja el autor y el historial; evento_franja_previa: la escribe solo la
    migración 0048; recalculo: la escriben solo las funciones del recálculo de casos; liquidacion_valor_estudio,
    liquidacion_condicion y liquidacion_parametros: las escriben solo las configurar_* de la 0049, con el autor
    y el hecho liquidacion_configurada; liquidacion_cierre, liquidacion_linea y liquidacion_completa: las escribe
    solo cerrar_liquidacion, con el hecho liquidacion_cerrada).

Uso:
    python scripts/verificar_accesos.py --dsn postgresql://...
    python scripts/verificar_accesos.py --dsn ... --regenerar   # reescribe el archivo esperado
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys

import psycopg

RAIZ = pathlib.Path(__file__).resolve().parent.parent
ESPERADOS = RAIZ / "db" / "accesos_esperados.txt"
ROLES = ("invoke_app", "invoke_lectura", "asterisk_rt")
ESQUEMAS = ("invoke", "asterisk")

HECHOS = {"evento", "respuesta", "calidad_red", "calidad_tronco", "propiedad_guia_cambio", "telefonia_cambio",
          "estudio_tipo_numero_cambio", "parametro_global_cambio", "rechazo_por_tope",
          "discado_rechazado",   # C100, R100.6: los discados que rechazó la base; los deja registrar_discado_rechazado
          # C104, R104.1: las vigencias de la liquidación; solo se agregan, por las configurar_* (DI-248)
          "liquidacion_valor_estudio", "liquidacion_condicion", "liquidacion_parametros",
          # C104, R104.4: lo que se guardó al cerrar un mes; nunca cambia (DI-251)
          "liquidacion_cierre", "liquidacion_linea", "liquidacion_completa"}
PROYECCIONES = {"caso_estado", "participante_estado", "lista_negra", "tablero_dia", "tablero_marca"}
SOLO_LECTURA = {"parametro_global",   # C90, R90.1: la aplicación la lee; la cambia una función con autor
                "evento_franja_previa",   # C100, R100.5: la franja de lo anterior a la 0048; la escribe solo la migración
                "recalculo",   # C100, R100.3: la cola de recálculos; la escriben pedir_recalculo y recalcular_tanda
                # C104, R104.1: ni siquiera INSERT directo; las escriben configurar_valor_estudio, configurar_condicion
                # y configurar_parametros (SECURITY DEFINER), con el autor y el hecho (DI-248)
                "liquidacion_valor_estudio", "liquidacion_condicion", "liquidacion_parametros",
                # C104, R104.4: las escribe solo cerrar_liquidacion (SECURITY DEFINER), con el hecho liquidacion_cerrada;
                # se leen por las funciones de la pantalla, que miran el rol (DI-251)
                "liquidacion_cierre", "liquidacion_linea", "liquidacion_completa"}
ESCRITURA = {"INSERT", "UPDATE", "DELETE", "TRUNCATE"}

SQL_TABLAS = """
SELECT grantee, table_schema, table_name, privilege_type
FROM information_schema.role_table_grants
WHERE table_schema = ANY(%s) AND (grantee = ANY(%s) OR grantee = 'PUBLIC')
"""

SQL_SECUENCIAS = """
SELECT r.rolname, n.nspname, c.relname, p.privilege_type
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
CROSS JOIN LATERAL aclexplode(c.relacl) p
JOIN pg_roles r ON r.oid = p.grantee
WHERE c.relkind = 'S' AND n.nspname = ANY(%s) AND r.rolname = ANY(%s)
"""

SQL_FUNCIONES = """
SELECT CASE WHEN p.grantee = 0 THEN 'PUBLIC' ELSE r.rolname END, n.nspname,
       f.oid::regprocedure::text, p.privilege_type
FROM pg_proc f
JOIN pg_namespace n ON n.oid = f.pronamespace
CROSS JOIN LATERAL aclexplode(COALESCE(f.proacl, acldefault('f', f.proowner))) p
LEFT JOIN pg_roles r ON r.oid = p.grantee
WHERE n.nspname = ANY(%s) AND (p.grantee = 0 OR r.rolname = ANY(%s))
"""


def privilegios(dsn: str) -> set[str]:
    filas: set[str] = set()
    with psycopg.connect(dsn) as conn:
        for sql, clase in ((SQL_TABLAS, "tabla"), (SQL_SECUENCIAS, "secuencia"), (SQL_FUNCIONES, "funcion")):
            for rol, esquema, objeto, priv in conn.execute(sql, (list(ESQUEMAS), list(ROLES))):
                filas.add(f"{clase} {rol} {priv} {esquema}.{objeto}".replace(f"{esquema}.{esquema}.", f"{esquema}."))
    return filas


def verificar(dsn: str) -> list[str]:
    reales = privilegios(dsn)
    problemas: list[str] = []
    for fila in sorted(reales):
        _, rol, priv, objeto = fila.split(" ", 3)
        nombre = objeto.split(".", 1)[1].split("(")[0]
        if rol == "PUBLIC":
            problemas.append(f"PROHIBIDO privilegio a PUBLIC: {fila}")
        if nombre in HECHOS and priv in ESCRITURA - {"INSERT"}:
            problemas.append(f"PROHIBIDO modificar un hecho: {fila}")
        if nombre in PROYECCIONES and priv in ESCRITURA:
            problemas.append(f"PROHIBIDO escribir una proyección: {fila}")
        if nombre in SOLO_LECTURA and priv in ESCRITURA:
            problemas.append(f"PROHIBIDO escribir directo una tabla de solo lectura: {fila}")
    esperados = set()
    if ESPERADOS.exists():
        esperados = {l.strip() for l in ESPERADOS.read_text().splitlines() if l.strip() and not l.startswith("#")}
    for fila in sorted(reales - esperados):
        problemas.append(f"privilegio NO esperado (agregalo a db/accesos_esperados.txt si es intencional): {fila}")
    for fila in sorted(esperados - reales):
        problemas.append(f"privilegio esperado que no existe: {fila}")
    return problemas


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", default=os.environ.get("DATABASE_URL"))
    parser.add_argument("--regenerar", action="store_true")
    args = parser.parse_args()
    if args.regenerar:
        filas = sorted(privilegios(args.dsn))
        ESPERADOS.write_text(
            "# Privilegios esperados. Generado por scripts/verificar_accesos.py --regenerar\n"
            "# y revisado a mano. Un privilegio nuevo se agrega acá en el mismo PR que la migración.\n"
            + "\n".join(filas) + "\n"
        )
        print(f"{len(filas)} privilegios escritos en {ESPERADOS.relative_to(RAIZ)}")
        return
    problemas = verificar(args.dsn)
    if problemas:
        print("\n".join(problemas))
        sys.exit(1)
    print("accesos verificados")


if __name__ == "__main__":
    main()
