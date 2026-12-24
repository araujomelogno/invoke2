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


# ─────────────────────────── C94 duración neta ───────────────────────────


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
