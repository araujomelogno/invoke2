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
    assert tipos == set(re.findall(r"'([a-z_]+)'", lista_0036)) | TIPOS_NUEVOS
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


def test_base_la_migracion_no_espera_el_lock_y_el_check_va_al_final():
    sentencias = [s.strip() for s in re.sub(r"--[^\n]*", "", MIGRACION_0043.read_text()).split(";") if s.strip()]
    assert sentencias[0] == "SET LOCAL lock_timeout = '5s'"
    assert sentencias[-2] == "ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check"
    assert sentencias[-1].startswith("ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check")
    assert sentencias[-1].endswith("NOT VALID")
    assert sum("invoke.evento" in s for s in sentencias) == 2, "la única que toca invoke.evento es el CHECK"
    assert not re.search(r"\bVALIDATE\b|\bGRANT\b", "\n".join(sentencias))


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


# ─────────────────────────── C91 enunciados ───────────────────────────


# ─────────────────────────── C92 mayúsculas ───────────────────────────


# ─────────────────────────── C93 suplentes ───────────────────────────


# ─────────────────────────── C94 duración neta ───────────────────────────


# ─────────────────────────── C95 avance automático ───────────────────────────


# ─────────────────────────── C96 intervenciones ───────────────────────────


# ─────────────────────────── C97 Guardar ───────────────────────────


# ─────────────────────────── C98 oculta ───────────────────────────


# ─────────────────────────── C99 inactividad ───────────────────────────
