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


# ─────────────────────────── C93 suplentes ───────────────────────────


# ─────────────────────────── C94 duración neta ───────────────────────────


# ─────────────────────────── C95 avance automático ───────────────────────────


# ─────────────────────────── C96 intervenciones ───────────────────────────


# ─────────────────────────── C97 Guardar ───────────────────────────


# ─────────────────────────── C98 oculta ───────────────────────────


# ─────────────────────────── C99 inactividad ───────────────────────────
