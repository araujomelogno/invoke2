"""C13: referencias del cuestionario que no se pueden escribir mal
(specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C13).

`{guia.clave}` reemplaza a `{ficha.x}`. Toda llave de un texto se valida en el servidor contra la
gramática y contra lo que existe: guardar lista los errores y guarda igual; publicar no publica si
hay uno solo. El reemplazo llega a todos los textos en los dos motores (la batería compartida lo
cubre en tests/test_compartidos.py y tests/js/compartidos.test.mjs).
"""
import copy
import json

import pytest

from invoke import api, db
from invoke.dominio.cuestionario import (
    Motor,
    claves_guia,
    validar_definicion,
    validar_referencias,
)
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import cuestionarios, estudios, muestra, propiedades
from tests.datos import CUESTIONARIO_MINIMO

pytestmark = pytest.mark.usefixtures("dsn_base")


def _cuestionario(speech="Buenas, ¿hablo con {guia.nombre}?", **extra):
    d = copy.deepcopy(CUESTIONARIO_MINIMO)
    d["bloques"][0]["pantallas"][0]["texto"] = speech
    for k, v in extra.items():
        d[k] = v
    return d


def _catalogo(cur, esc):
    u = esc.usuario("Admin", roles=("administrador",))
    ciudad = propiedades.crear(cur, u, {"clave": "ciudad", "etiqueta": "Ciudad", "tipo": "categorica", "categorias": [
        {"clave": "mvd", "etiqueta": "Montevideo"}, {"clave": "can", "etiqueta": "Canelones"}]})
    nombre = propiedades.crear(cur, u, {"clave": "nombre", "etiqueta": "Nombre", "tipo": "texto"})
    edad = propiedades.crear(cur, u, {"clave": "edad", "etiqueta": "Edad", "tipo": "numerica"})
    return u, ciudad, nombre, edad


def _borrador(cur, esc, definicion):
    e = esc.estudio()
    autor = esc.usuario("Inv", roles=("investigador",)).uid
    return e, cuestionarios.guardar(cur, e["id"], definicion, autor)


# ───────────────────────── validación al guardar y al publicar ─────────────────────────

def test_un_espacio_antes_de_la_llave_no_se_publica_y_dice_donde(cur, esc):
    _catalogo(cur, esc)
    _, c = _borrador(cur, esc, _cuestionario("Buenas, ¿hablo con {guia.ciudad }?"))
    # Guardar no falla: lista el error con su ubicación.
    assert c["referencias"] == [{"ubicacion": "Bloque B › Pantalla S1", "campo": "speech", "referencia": "{guia.ciudad }",
                                 "error": "no es una referencia válida: se escribe {guia.clave}, {VARIABLE} o {VARIABLE.texto}, sin espacios ni tildes"}]
    assert db.uno(cur, "SELECT 1 FROM invoke.cuestionario WHERE id = %s", (c["id"],)), "el borrador se guardó"
    with pytest.raises(ErrorHttp) as e:
        cuestionarios.publicar(cur, c["id"])
    assert e.value.estado == 422
    assert "Bloque B › Pantalla S1 · speech: {guia.ciudad }" in e.value.mensaje
    assert e.value.detalle["referencias"] == c["referencias"]
    assert db.uno(cur, "SELECT publicado_en FROM invoke.cuestionario WHERE id = %s", (c["id"],))["publicado_en"] is None


def test_ficha_ya_no_existe(cur, esc):
    _catalogo(cur, esc)
    _, c = _borrador(cur, esc, _cuestionario("¿Hablo con {ficha.ciudad}?"))
    assert c["referencias"][0]["error"].startswith("{ficha.x} ya no existe: usá {guia.ciudad}")
    with pytest.raises(ErrorHttp):
        cuestionarios.publicar(cur, c["id"])


def test_guia_publica_si_la_propiedad_existe_y_esta_activa(cur, esc):
    u, ciudad, _, _ = _catalogo(cur, esc)
    _, c = _borrador(cur, esc, _cuestionario("Usted vive en {guia.ciudad}, ¿no?"))
    assert c["referencias"] == []
    cur.execute("SAVEPOINT antes")
    assert cuestionarios.publicar(cur, c["id"])["publicado_en"] is not None
    cur.execute("ROLLBACK TO SAVEPOINT antes")
    propiedades.actualizar(cur, u, ciudad["id"], {"activa": False})
    with pytest.raises(ErrorHttp) as e:
        cuestionarios.publicar(cur, c["id"])
    assert e.value.detalle["referencias"][0]["error"] == "la propiedad de guía «ciudad» está desactivada"


def test_lo_que_se_valida(cur, esc):
    catalogo = {"ciudad": True, "vieja": False}
    d = _cuestionario("{guia.ciudad} {guia.vieja} {guia.nada} {guia.Ciudad} {SEXO} {SEXO.texto} {NOTA.texto} {XX} {SEXO.foo} {ñandú} { SEXO}",
                      presentacion={"texto": "Hola {guia.ciudad", "ayuda": "ok {NOTA}"})
    q = d["bloques"][0]["pantallas"][0]["preguntas"][0]
    q["ayuda"] = "Leer: {SEXO.texto}"
    q["opciones"][0]["texto"] = "Hombre de {guia.ciudad}"
    q["opciones"][1]["texto"] = "Mujer {guia.x y}"
    errores = validar_referencias(d, catalogo)
    por_ref = {(e["referencia"], e["campo"]): e["error"] for e in errores}
    assert por_ref == {
        ("{guia.vieja}", "speech"): "la propiedad de guía «vieja» está desactivada",
        ("{guia.nada}", "speech"): "la propiedad de guía «nada» no existe en el catálogo",
        ("{guia.Ciudad}", "speech"): "no es una referencia válida: se escribe {guia.clave}, {VARIABLE} o {VARIABLE.texto}, sin espacios ni tildes",
        ("{NOTA.texto}", "speech"): "«NOTA» no es una pregunta simple o múltiple: {NOTA.texto} no tiene etiqueta que mostrar",
        ("{XX}", "speech"): "la variable «XX» no está definida en el cuestionario",
        ("{SEXO.foo}", "speech"): "la variable «SEXO.foo» no está definida en el cuestionario",
        ("{ñandú}", "speech"): "no es una referencia válida: se escribe {guia.clave}, {VARIABLE} o {VARIABLE.texto}, sin espacios ni tildes",
        ("{ SEXO}", "speech"): "no es una referencia válida: se escribe {guia.clave}, {VARIABLE} o {VARIABLE.texto}, sin espacios ni tildes",
        ("{", "speech"): "hay una llave sin cerrar o sin abrir",
        ("{guia.x y}", "opción 2"): "no es una referencia válida: se escribe {guia.clave}, {VARIABLE} o {VARIABLE.texto}, sin espacios ni tildes",
    }
    assert {e["ubicacion"] for e in errores} == {"Presentación", "Bloque B › Pantalla S1", "Bloque B › Pantalla S1 › Pregunta SEXO"}
    assert claves_guia(d) == ["ciudad", "vieja", "nada"]


def test_grilla_y_otro_son_variables():
    d = _cuestionario("{G.a} {G.texto} {P.otro} {P.texto} {G.z}")
    d["bloques"][0]["pantallas"][0]["preguntas"] += [
        {"id": "G", "tipo": "grilla", "texto": "x", "opciones": [{"codigo": "1", "texto": "Sí"}], "filas": [{"codigo": "a", "texto": "Fila {guia.ciudad}"}]},
        {"id": "P", "tipo": "simple", "texto": "x", "opciones": [{"codigo": "9", "texto": "Otro", "otro": True}]},
    ]
    errores = validar_referencias(d, {"ciudad": True})
    assert [(e["referencia"], e["campo"]) for e in errores] == [("{G.texto}", "speech"), ("{G.z}", "speech")]
    d["bloques"][0]["pantallas"][0]["preguntas"][1]["filas"][0]["texto"] = "Fila {guia.pueblo}"
    assert validar_referencias(d, {"ciudad": True})[-1]["campo"] == "fila a"


def test_una_pregunta_no_se_llama_guia():
    d = _cuestionario()
    d["bloques"][0]["pantallas"][0]["preguntas"][0]["id"] = "guia"
    assert any("guia" in e for e in validar_definicion(d))


def test_una_version_publicada_no_se_vuelve_a_publicar(cur, esc):
    _catalogo(cur, esc)
    _, c = _borrador(cur, esc, _cuestionario())
    cuestionarios.publicar(cur, c["id"])
    with pytest.raises(ErrorHttp) as e:
        cuestionarios.publicar(cur, c["id"])
    assert e.value.estado == 409


# ───────────────────────── los valores que recibe el motor ─────────────────────────

def test_una_categorica_muestra_la_etiqueta_y_la_condicion_ve_la_clave(cur, esc):
    _, ciudad, nombre, edad = _catalogo(cur, esc)
    mvd = next(x for x in ciudad["categorias"] if x["clave"] == "mvd")
    d = _cuestionario("Hola {guia.nombre}, de {guia.ciudad}, {guia.edad} años.")
    # Hasta C14 el operando de una expresión se sigue llamando «ficha»; ya lee los valores de guía.
    d["bloques"][0]["pantallas"][0]["siguiente"] = [{"si": {"op": "==", "args": [{"ficha": "ciudad"}, "mvd"]}, "fin": 20}]
    e = esc.estudio(cuestionario=d)
    caso = esc.caso(e)
    for prop, cat, num, texto, crudo in ((ciudad, mvd["id"], None, None, "montevideo"), (nombre, None, None, "Ana", "Ana"),
                                          (edad, None, 29, None, "29")):
        cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_num, valor_texto, valor_crudo)
                       VALUES (%s, %s, %s, %s, %s, %s)""", (caso["id"], prop["id"], cat, num, texto, crudo))
    f = muestra.ficha_caso(cur, caso["id"])
    assert f["guia"] == {"ciudad": "mvd", "nombre": "Ana", "edad": 29}
    assert f["guia_textos"] == {"ciudad": "Montevideo", "nombre": "Ana", "edad": "29"}
    m = Motor(d, f["guia"], caso["id"], f["guia_textos"])
    assert m.texto(d["bloques"][0]["pantallas"][0]["texto"], {}) == "Hola Ana, de Montevideo, 29 años."
    assert m.siguiente("S1", {"SEXO": "1"}).fin == 20, "la condición compara con la clave de la categoría"
    # Sin valor en la propiedad, vacío; una categórica sin mapear tampoco tiene valor.
    otro = esc.caso(e)
    cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_crudo) VALUES (%s, %s, 'Rivera')""",
                (otro["id"], ciudad["id"]))
    g = muestra.ficha_caso(cur, otro["id"])
    assert g["guia"] == {} and g["guia_textos"] == {}
    assert Motor(d, g["guia"], 1, g["guia_textos"]).texto("[{guia.ciudad}] [{guia.nombre}]", {}) == "[] []"


# ───────────────────────── aviso al activar (P1) ─────────────────────────

def test_activar_avisa_si_ninguna_guia_carga_la_propiedad(cur, esc):
    _, ciudad, _, _ = _catalogo(cur, esc)
    adm = esc.usuario("Admin", roles=("administrador",))
    d = _cuestionario("Hola {guia.nombre}, de {guia.ciudad}.")
    e = esc.estudio(cuestionario=d)
    cur.execute("UPDATE invoke.estudio SET estado = 'pausado' WHERE id = %s", (e["id"],))
    r = estudios.actualizar(cur, e["id"], {"estado": "activo"}, adm.uid)
    assert r["estado"] == "activo", "avisa y no bloquea"
    assert [a.split(" y ")[0] for a in r["avisos"]] == ["El cuestionario usa {guia.nombre}", "El cuestionario usa {guia.ciudad}"]
    caso = esc.caso(e)
    cur.execute("INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_crudo) VALUES (%s, %s, 'x')", (caso["id"], ciudad["id"]))
    cur.execute("UPDATE invoke.estudio SET estado = 'pausado' WHERE id = %s", (e["id"],))
    r = estudios.actualizar(cur, e["id"], {"estado": "activo"}, adm.uid)
    assert len(r["avisos"]) == 1 and "{guia.nombre}" in r["avisos"][0]


# ───────────────────────── la API ─────────────────────────

def test_api_guardar_lista_y_publicar_devuelve_el_detalle(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    inv = esc.usuario("Inv", roles=("investigador",))
    e = esc.estudio()

    def pedir(metodo, ruta, cuerpo=None):
        r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                                   {"X-Dev-Uid": inv.uid}))
        return r.estado, json.loads(r.cuerpo)

    st, c = pedir("PUT", f"/api/estudios/{e['id']}/cuestionario", _cuestionario("Hola {guia.no_existe_c13}"))
    assert st == 200 and len(c["referencias"]) == 1
    st, err = pedir("POST", f"/api/cuestionarios/{c['id']}/publicar")
    assert st == 422 and "referencia rota" in err["error"]
    assert err["detalle"]["referencias"][0]["referencia"] == "{guia.no_existe_c13}"
