"""El documento de selección de casos no nombra funciones que ya no existen (C33, R33.8 y R33.9).

`docs/Selección de casos y modos de discado — INVOKE 2.md` describe el asignador y el discador
citando funciones, tablas y migraciones. Si alguien renombra o reemplaza una función, el documento
queda hablando de algo que no está: este test lo atrapa. No prueba que lo que dice sea verdad
(si discrepan, manda el código), solo que lo que nombra exista. Sin base de datos: lee los SQL.
"""
from __future__ import annotations

import pathlib
import re

import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
DOC = RAIZ / "docs" / "Selección de casos y modos de discado — INVOKE 2.md"
MIGRACIONES = RAIZ / "db" / "migrations"

NOMBRE = r"[a-z_][a-z0-9_]*"
REF = re.compile(rf"\binvoke\.({NOMBRE})")
REF_LLAMADA = re.compile(rf"\binvoke\.({NOMBRE})\s*\(")
BACKTICKS = re.compile(r"`([^`\n]+)`")
MIGRACION_CITADA = re.compile(r"`(\d{4})`|\b(\d{4})_[\w-]+\.sql\b")


def _sin_comentarios(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _historia() -> tuple[dict[str, tuple[bool, str]], dict[str, tuple[bool, str]]]:
    """Para cada función y cada tabla o vista: si sigue viva después de la última migración que la
    toca, y cuál fue esa migración. Recorre las migraciones en orden y, dentro de cada una, los
    hechos en el orden del texto (un DROP seguido de un CREATE en la misma migración la deja viva)."""
    funciones: dict[str, tuple[bool, str]] = {}
    relaciones: dict[str, tuple[bool, str]] = {}
    patrones = [
        (re.compile(rf"\bCREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+invoke\.({NOMBRE})", re.I), funciones, True),
        (re.compile(rf"\bALTER\s+FUNCTION\s+invoke\.{NOMBRE}\s*\([^)]*\)\s*RENAME\s+TO\s+({NOMBRE})", re.I), funciones, True),
        (re.compile(rf"\bCREATE\s+(?:UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?invoke\.({NOMBRE})", re.I), relaciones, True),
        (re.compile(rf"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:MATERIALIZED\s+)?VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?invoke\.({NOMBRE})", re.I),
         relaciones, True),
        (re.compile(rf"\bALTER\s+(?:TABLE|VIEW|MATERIALIZED\s+VIEW)\s+(?:IF\s+EXISTS\s+)?invoke\.{NOMBRE}\s+RENAME\s+TO\s+({NOMBRE})", re.I),
         relaciones, True),
    ]
    # Lo que deja de existir: un DROP (puede nombrar varias, separadas por coma) o el nombre viejo de un RENAME.
    drop_funcion = re.compile(r"\bDROP\s+FUNCTION\s+(?:IF\s+EXISTS\s+)?([^;]+);", re.I)
    drop_relacion = re.compile(r"\bDROP\s+(?:TABLE|VIEW|MATERIALIZED\s+VIEW)\s+(?:IF\s+EXISTS\s+)?([^;]+);", re.I)
    renombre_funcion = re.compile(rf"\bALTER\s+FUNCTION\s+invoke\.({NOMBRE})\s*\([^)]*\)\s*RENAME\s+TO\b", re.I)
    renombre_relacion = re.compile(
        rf"\bALTER\s+(?:TABLE|VIEW|MATERIALIZED\s+VIEW)\s+(?:IF\s+EXISTS\s+)?invoke\.({NOMBRE})\s+RENAME\s+TO\b", re.I)

    for archivo in sorted(MIGRACIONES.glob("*.sql")):
        sql = _sin_comentarios(archivo.read_text())
        hechos: list[tuple[int, dict, str, bool]] = []
        for patron, destino, vive in patrones:
            hechos += [(m.start(), destino, m.group(1).lower(), vive) for m in patron.finditer(sql)]
        for patron, destino in ((drop_funcion, funciones), (drop_relacion, relaciones)):
            for m in patron.finditer(sql):
                hechos += [(m.start(), destino, n.lower(), False) for n in REF.findall(m.group(1))]
        for patron, destino in ((renombre_funcion, funciones), (renombre_relacion, relaciones)):
            hechos += [(m.start() - 1, destino, m.group(1).lower(), False) for m in patron.finditer(sql)]
        for _, destino, nombre, vive in sorted(hechos, key=lambda h: h[0]):
            destino[nombre] = (vive, archivo.name)
    return funciones, relaciones


FUNCIONES, RELACIONES = _historia()


def referencias(texto: str) -> set[str]:
    """`invoke.<nombre>` seguidas de `(` o dentro de backticks (una columna, `invoke.tabla.columna`,
    cuenta como la tabla)."""
    nombres = {m.lower() for m in REF_LLAMADA.findall(texto)}
    for span in BACKTICKS.findall(texto):
        nombres |= {m.lower() for m in REF.findall(span)}
    return nombres


def migraciones_citadas(texto: str) -> set[str]:
    return {a or b for a, b in MIGRACION_CITADA.findall(texto)}


TEXTO = DOC.read_text()
REFERENCIAS = sorted(referencias(TEXTO))


def test_el_documento_existe_y_dice_que_manda_el_codigo():
    primeras = "\n".join(TEXTO.splitlines()[:8])
    assert TEXTO.startswith("# Selección de casos y modos de discado — INVOKE 2")
    assert "manda el código" in primeras


def test_el_encabezado_tiene_commit_y_migracion():
    encabezado = "\n".join(TEXTO.split("\n## ", 1)[0].splitlines())
    commit = re.search(r"commit `([0-9a-f]{7,40})`", encabezado)
    migracion = re.search(r"migración `(\d{4})`", encabezado)
    assert commit, "el encabezado no dice contra qué commit se escribió"
    assert migracion, "el encabezado no dice contra qué migración se escribió"
    assert list(MIGRACIONES.glob(f"{migracion.group(1)}_*.sql")), (
        f"la migración del encabezado, {migracion.group(1)}, no existe en db/migrations/")


def test_encuentra_referencias():
    # Si la extracción se rompe, los demás tests pasarían sin mirar nada.
    assert {"asignar_caso", "pedir_al_pool", "telefono_a_discar", "estudio", "caso_estado"} <= set(REFERENCIAS)
    assert len(REFERENCIAS) >= 25


@pytest.mark.parametrize("nombre", REFERENCIAS)
def test_lo_que_nombra_existe(nombre):
    if nombre in FUNCIONES:
        vive, donde = FUNCIONES[nombre]
        assert vive, f"invoke.{nombre}: la última migración que la toca ({donde}) la borra o la renombra"
    elif nombre in RELACIONES:
        vive, donde = RELACIONES[nombre]
        assert vive, f"invoke.{nombre}: la última migración que la toca ({donde}) la borra o la renombra"
    else:
        raise AssertionError(
            f"invoke.{nombre} no está definida en db/migrations/*.sql (ni como función, ni como tabla o vista)")


@pytest.mark.parametrize("numero", sorted(migraciones_citadas(TEXTO)))
def test_cada_migracion_citada_existe(numero):
    assert list(MIGRACIONES.glob(f"{numero}_*.sql")), f"el documento cita la migración {numero}, que no existe"


def test_la_cadena_del_asignador_esta_completa():
    # Las migraciones que redefinen asignar_caso, pedir_al_pool y el pool: el documento las nombra todas.
    citadas = migraciones_citadas(TEXTO)
    for archivo in sorted(MIGRACIONES.glob("*.sql")):
        sql = _sin_comentarios(archivo.read_text())
        if re.search(r"FUNCTION\s+invoke\.(asignar_caso|pedir_al_pool|tomar_del_pool)\b", sql, re.I):
            assert archivo.name[:4] in citadas, f"{archivo.name} redefine el asignador o el pool y el documento no la cita"


# ─────────── el propio verificador: que detecte lo que tiene que detectar ───────────

def test_detecta_una_funcion_borrada_sin_recrear():
    assert FUNCIONES["areas_llenas"][0] is False          # 0010 la crea, 0019 la borra
    assert FUNCIONES["propiedades_llenas"][0] is False


def test_un_drop_seguido_de_create_la_deja_viva():
    assert FUNCIONES["pedir_al_pool"] == (True, "0021_tipos_de_numero.sql")
    assert FUNCIONES["telefono_a_discar"][0] is True


def test_un_rename_mata_el_nombre_viejo_y_crea_el_nuevo():
    assert "aplicar_evento_caso_0004" in FUNCIONES and FUNCIONES["aplicar_evento_caso_0004"][0]
    assert FUNCIONES["aplicar_evento_caso"][0] is True    # renombrada y recreada en la misma migración


def test_distingue_funciones_de_tablas_y_vistas():
    assert "asignar_caso" in FUNCIONES and "asignar_caso" not in RELACIONES
    assert {"estudio", "caso_estado", "caso_completo", "casos_no_discables"} <= set(RELACIONES)


def test_la_extraccion():
    texto = "Ver `invoke.estudio.disparo_automatico`, invoke.asignar_caso(p, e) e invoke.suelta sin nada."
    assert referencias(texto) == {"estudio", "asignar_caso"}
    assert migraciones_citadas("la `0026` y 0010_orden_y_frescos.sql, no 0800 1234") == {"0026", "0010"}
