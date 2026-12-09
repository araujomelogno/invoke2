"""C12: catálogo de propiedades de guía y carga con mapeo de columnas
(specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C12).

Una propiedad de guía se define una vez, en un catálogo que comparten todos los estudios, y cada
carga dice a qué propiedad va cada columna y a qué categoría cada valor. Las reglas del catálogo
son de la base (migración 0018); los tests las ejercitan con el rol de la aplicación.
"""
import json

import psycopg
import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import muestra, propiedades

pytestmark = pytest.mark.usefixtures("dsn_base")

CSV = ("telefono;Departamento;Edad;Nombre;Notas;Codigo interno\n"
       "099 123 401;Montevideo;34;Ana;llamar de tarde;X1\n"
       "099 123 402;Canelones;29,5;Beto;;X2\n"
       "099 123 403;montevideo ;treinta;Carla;;X3\n"
       "0991234040;Salto;51;Dani;;X4\n"           # nueve dígitos después de normalizar
       "099 123 405;NS/NC;40;Eva;;X5\n")


def _admin(esc):
    return esc.usuario("Admin", roles=("administrador",))


def _catalogo(cur, u):
    depto = propiedades.crear(cur, u, {"etiqueta": "Departamento", "tipo": "categorica", "categorias": [
        {"etiqueta": "Montevideo"}, {"etiqueta": "Canelones"}, {"etiqueta": "Salto"}]})
    edad = propiedades.crear(cur, u, {"etiqueta": "Edad", "tipo": "numerica"})
    nombre = propiedades.crear(cur, u, {"clave": "nombre", "etiqueta": "Nombre del cliente", "tipo": "texto"})
    return depto, edad, nombre


def _mapeo(an, **cambios):
    """El mapeo que confirmaría quien carga: lo propuesto, con los valores propuestos."""
    m = {}
    for col in an["columnas"]:
        s = dict(col["sugerido"])
        if s["destino"] == "propiedad":
            s["valores"] = col["categorias_sugeridas"].get(s["propiedad"], {})
        m[col["columna"]] = s
    m.update(cambios)
    return m


# ───────────────────────────── la base ─────────────────────────────

def test_la_clave_es_un_identificador(cur, esc):
    u = _admin(esc)
    cur.execute("SAVEPOINT a")
    for mala in ("Departamento", "género", "nivel educativo", "1tramo", "edad-ok"):
        with pytest.raises(psycopg.errors.CheckViolation):
            propiedades.crear(cur, u, {"clave": mala, "etiqueta": "X", "tipo": "texto"})
        cur.execute("ROLLBACK TO SAVEPOINT a")
    p = propiedades.crear(cur, u, {"etiqueta": "Nivel educativo", "tipo": "texto"})
    assert p["clave"] == "nivel_educativo", "sin clave, se propone una válida desde la etiqueta"
    with pytest.raises(psycopg.errors.UniqueViolation):
        propiedades.crear(cur, u, {"clave": "nivel_educativo", "etiqueta": "Otra", "tipo": "texto"})


def test_sin_autor_la_base_no_acepta_el_cambio(cur, esc):
    with pytest.raises(psycopg.errors.RaiseException, match="necesita autor"):
        cur.execute("INSERT INTO invoke.propiedad_guia (clave, etiqueta, tipo) VALUES ('x', 'X', 'texto')")


def test_clave_y_tipo_fijos_con_valores_y_no_se_borra(cur, esc):
    u = _admin(esc)
    depto, edad, _ = _catalogo(cur, u)
    # Sin valores todavía: se puede cambiar todo, y borrar.
    propiedades.actualizar(cur, u, edad["id"], {"clave": "edad_anios", "tipo": "texto"})
    propiedades.actualizar(cur, u, edad["id"], {"clave": "edad", "tipo": "numerica"})
    e = esc.estudio()
    caso = esc.caso(e)
    cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_crudo)
                   VALUES (%s, %s, %s, 'Montevideo')""", (caso["id"], depto["id"], depto["categorias"][0]["id"]))
    cur.execute("SAVEPOINT a")
    for cambio in ({"clave": "depto"}, {"tipo": "texto"}):
        with pytest.raises(psycopg.errors.RaiseException, match="su clave y su tipo ya no cambian"):
            propiedades.actualizar(cur, u, depto["id"], cambio)
        cur.execute("ROLLBACK TO SAVEPOINT a")
    with pytest.raises(psycopg.errors.RaiseException, match="no se borra, se desactiva"):
        propiedades.borrar(cur, u, depto["id"])
    cur.execute("ROLLBACK TO SAVEPOINT a")
    with pytest.raises(psycopg.errors.RaiseException, match="no se borra, se desactiva"):
        propiedades.borrar_categoria(cur, u, depto["categorias"][0]["id"])
    cur.execute("ROLLBACK TO SAVEPOINT a")
    with pytest.raises(psycopg.errors.RaiseException, match="su clave ya no cambia"):
        propiedades.actualizar_categoria(cur, u, depto["categorias"][0]["id"], {"clave": "mvd"})
    cur.execute("ROLLBACK TO SAVEPOINT a")
    # La etiqueta y la descripción sí cambian; una propiedad sin valores se borra.
    propiedades.actualizar(cur, u, depto["id"], {"etiqueta": "Depto.", "descripcion": "Donde vive"})
    propiedades.borrar(cur, u, edad["id"])
    assert [p["clave"] for p in propiedades.listar(cur) if p["clave"] in ("departamento", "edad")] == ["departamento"]


def test_desactivada_deja_de_ofrecerse_y_conserva_lo_cargado(cur, esc):
    u = _admin(esc)
    depto, _, _ = _catalogo(cur, u)
    e = esc.estudio()
    an = muestra.analizar_guia(cur, CSV)
    r = muestra.cargar_guia(cur, e["id"], "g", CSV, u.uid, semilla=1, mapeo=_mapeo(an))
    antes = db.uno(cur, "SELECT count(*) AS n FROM invoke.caso_propiedad WHERE propiedad_id = %s", (depto["id"],))["n"]
    assert antes == 4 and r["casos"] == 4
    propiedades.actualizar(cur, u, depto["id"], {"activa": False})
    assert "departamento" not in [p["clave"] for p in propiedades.listar(cur, solo_activas=True)]
    an2 = muestra.analizar_guia(cur, CSV)
    assert next(c for c in an2["columnas"] if c["columna"] == "Departamento")["sugerido"] == {"destino": "ficha"}
    with pytest.raises(ErrorHttp, match="desactivada"):
        muestra.analizar_guia(cur, CSV, _mapeo(an))
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.caso_propiedad WHERE propiedad_id = %s", (depto["id"],))["n"] == antes
    otro = esc.caso(e)
    with pytest.raises(psycopg.errors.RaiseException, match="desactivada"):
        cur.execute("INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_crudo) VALUES (%s, %s, 'x')",
                    (otro["id"], depto["id"]))


def test_el_valor_respeta_el_tipo(cur, esc):
    u = _admin(esc)
    depto, edad, nombre = _catalogo(cur, u)
    caso = esc.caso(esc.estudio())
    otra = propiedades.crear(cur, u, {"etiqueta": "Sexo", "tipo": "categorica", "categorias": [{"etiqueta": "Mujer"}]})
    cur.execute("SAVEPOINT a")
    malos = [
        (depto["id"], None, None, "Montevideo", "Montevideo"),              # texto libre en una categórica
        (depto["id"], otra["categorias"][0]["id"], None, None, "Mujer"),    # categoría de otra propiedad
        (edad["id"], None, None, "34", "34"),                               # texto en una numérica
        (nombre["id"], None, 3, None, "3"),                                 # número en una de texto
    ]
    for prop, cat, num, texto, crudo in malos:
        with pytest.raises((psycopg.errors.RaiseException, psycopg.errors.ForeignKeyViolation)):
            cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_num, valor_texto, valor_crudo)
                           VALUES (%s, %s, %s, %s, %s, %s)""", (caso["id"], prop, cat, num, texto, crudo))
        cur.execute("ROLLBACK TO SAVEPOINT a")
    with pytest.raises(psycopg.errors.RaiseException, match="solo una propiedad categórica"):
        propiedades.crear_categoria(cur, u, edad["id"], {"etiqueta": "Joven"})
    cur.execute("ROLLBACK TO SAVEPOINT a")
    cur.execute("INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_num, valor_crudo) VALUES (%s, %s, 34, '34')",
                (caso["id"], edad["id"]))
    with pytest.raises(psycopg.errors.UniqueViolation):
        cur.execute("INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, valor_num, valor_crudo) VALUES (%s, %s, 35, '35')",
                    (caso["id"], edad["id"]))


def test_cada_cambio_queda_con_autor_y_fecha(cur, esc):
    u = _admin(esc)
    otro = _admin(esc)
    depto, _, _ = _catalogo(cur, u)
    propiedades.actualizar(cur, otro, depto["id"], {"etiqueta": "Depto"})
    propiedades.actualizar(cur, otro, depto["id"], {"activa": False})
    propiedades.actualizar_categoria(cur, otro, depto["categorias"][1]["id"], {"activa": False})
    h = propiedades.historial(cur, depto["id"])
    assert [(x["accion"], x["autor"], x["categoria_id"] is not None) for x in h][:3] == [
        ("desactivacion", otro.uid, True), ("desactivacion", otro.uid, False), ("cambio", otro.uid, False)]
    assert h[2]["antes"]["etiqueta"] == "Departamento" and h[2]["despues"]["etiqueta"] == "Depto"
    assert {x["accion"] for x in h if x["autor"] == u.uid} == {"alta"} and all(x["en"] for x in h)
    assert depto["creada_por"] == u.uid
    # La aplicación lee el historial y no lo escribe.
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        cur.execute("DELETE FROM invoke.propiedad_guia_cambio")


# ───────────────────────────── la carga ─────────────────────────────

def test_propone_y_no_aplica_hasta_que_se_confirma(cur, esc):
    u = _admin(esc)
    _catalogo(cur, u)
    an = muestra.analizar_guia(cur, CSV)
    sug = {c["columna"]: c["sugerido"] for c in an["columnas"]}
    assert sug["Departamento"] == {"destino": "propiedad", "propiedad": "departamento"}
    assert sug["Edad"] == {"destino": "propiedad", "propiedad": "edad"}
    assert sug["Nombre"] == {"destino": "propiedad", "propiedad": "nombre"}, "coincide con la clave aunque la etiqueta sea otra"
    assert sug["telefono"] == {"destino": "telefono"} and sug["Notas"] == {"destino": "ficha"}
    dep = next(c for c in an["columnas"] if c["columna"] == "Departamento")
    assert dep["categorias_sugeridas"]["departamento"] == {"Montevideo": "montevideo", "montevideo": "montevideo",
                                                         "Canelones": "canelones", "Salto": "salto"}
    assert "revision" not in an, "sin mapeo confirmado no hay revisión"
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.guia WHERE nombre = 'propuesta'")["n"] == 0

    # Sin mapeo, la carga no aplica la sugerencia: todo va a la ficha, como antes.
    e = esc.estudio()
    r = muestra.cargar_guia(cur, e["id"], "sin mapeo", CSV, u.uid, semilla=1)
    assert r["valores_de_propiedades"] == 0
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.caso_propiedad v JOIN invoke.caso c ON c.id = v.caso_id "
                       "WHERE c.guia_id = %s", (r["guia_id"],))["n"] == 0
    ficha = db.uno(cur, "SELECT propiedades FROM invoke.caso WHERE guia_id = %s AND posicion = 2", (r["guia_id"],))["propiedades"]
    assert ficha["departamento"] == "Montevideo" and ficha["notas"] == "llamar de tarde"

    # Confirmado, entra al catálogo.
    r = muestra.cargar_guia(cur, e["id"], "con mapeo", CSV, u.uid, semilla=1, mapeo=_mapeo(an))
    assert r["casos"] == 4 and r["valores_de_propiedades"] == 12
    ficha = db.uno(cur, "SELECT id, propiedades FROM invoke.caso WHERE guia_id = %s AND posicion = 2", (r["guia_id"],))
    assert ficha["propiedades"] == {"notas": "llamar de tarde", "codigo interno": "X1"}, "a la ficha va solo lo de la ficha"
    pg = {x["clave"]: x for x in muestra.ficha_caso(cur, ficha["id"])["propiedades_guia"]}
    assert pg["departamento"]["valor"] == "Montevideo" and pg["departamento"]["categoria"] == "montevideo"
    assert pg["edad"]["valor_num"] == 34 and pg["nombre"]["valor"] == "Ana"


def test_la_revision_antes_de_confirmar(cur, esc):
    u = _admin(esc)
    _catalogo(cur, u)
    an = muestra.analizar_guia(cur, CSV)
    rev = muestra.analizar_guia(cur, CSV, _mapeo(an, **{"Codigo interno": {"destino": "ignorar"}}))["revision"]
    # El teléfono de nueve dígitos aparece con su línea antes de confirmar.
    assert rev["telefonos_no_discables"]["total"] == 1
    assert rev["telefonos_no_discables"]["ejemplos"][0] == {
        "linea": 5, "numero": "0991234040", "motivo": "queda en 9 dígitos (991234040); un número de la guía tiene 7 o 8"}
    assert rev["lineas_que_no_entran"]["ejemplos"] == [{"linea": 5, "motivo": "ningún teléfono discable"}]
    # NS/NC no está en el catálogo: cantidad de filas y líneas.
    assert rev["categoricas_sin_mapear"] == [{"columna": "Departamento", "propiedad": "departamento", "etiqueta": "Departamento",
                                              "filas": 1, "valores": [{"valor": "NS/NC", "filas": 1, "lineas": [6]}]}]
    assert rev["numericas_ilegibles"] == [{"columna": "Edad", "propiedad": "edad", "etiqueta": "Edad", "filas": 1,
                                           "ejemplos": [{"linea": 4, "valor": "treinta"}]}]
    assert rev["columnas_ignoradas"] == ["Codigo interno"]


def test_sin_mapear_queda_sin_valor_y_el_crudo_se_guarda_siempre(cur, esc):
    u = _admin(esc)
    depto, _, _ = _catalogo(cur, u)
    e = esc.estudio()
    an = muestra.analizar_guia(cur, CSV)
    # Quien carga decide explícitamente no mapear «Salto», aunque coincida.
    m = _mapeo(an)
    m["Departamento"]["valores"]["Salto"] = None
    r = muestra.cargar_guia(cur, e["id"], "g", CSV, u.uid, semilla=1, mapeo=m)
    vals = db.todos(cur, """SELECT c.posicion, p.clave, v.categoria_id, v.valor_num, v.valor_texto, v.valor_crudo
                            FROM invoke.caso_propiedad v JOIN invoke.caso c ON c.id = v.caso_id
                            JOIN invoke.propiedad_guia p ON p.id = v.propiedad_id
                            WHERE c.guia_id = %s ORDER BY c.posicion, p.clave""", (r["guia_id"],))
    por = {(v["posicion"], v["clave"]): v for v in vals}
    assert por[(6, "departamento")]["categoria_id"] is None and por[(6, "departamento")]["valor_crudo"] == "NS/NC"
    assert por[(4, "departamento")]["categoria_id"] == depto["categorias"][0]["id"], "«montevideo » va a Montevideo"
    assert por[(4, "departamento")]["valor_crudo"] == "montevideo"
    assert por[(4, "edad")]["valor_num"] is None and por[(4, "edad")]["valor_crudo"] == "treinta"
    assert por[(3, "edad")]["valor_num"] == pytest.approx(29.5), "coma decimal"
    assert all(v["valor_crudo"] for v in vals) and len(vals) == 12
    # El resumen repite las cuentas de la revisión.
    assert r["revision"]["categoricas_sin_mapear"] == {"departamento": 1}
    assert r["revision"]["numericas_ilegibles"] == {"edad": 1}
    assert r["revision"]["telefonos_no_discables"] == 1 and r["total_rechazadas"] == 1
    ev = db.uno(cur, "SELECT datos FROM invoke.evento WHERE tipo = 'muestra_cargada' AND estudio_id = %s", (e["id"],))["datos"]
    assert ev["revision"] == r["revision"] and ev["mapeo"]["Departamento"] == {"destino": "propiedad", "propiedad": "departamento"}


def test_el_mapeo_se_valida(cur, esc):
    u = _admin(esc)
    _catalogo(cur, u)
    an = muestra.analizar_guia(cur, CSV)
    base = _mapeo(an)
    casos = [
        ({k: v for k, v in base.items() if k != "Notas"}, "faltan: Notas"),
        ({**base, "Otra": {"destino": "ficha"}}, "no tiene"),
        ({**base, "Notas": {"destino": "propiedad", "propiedad": "inventada"}}, "no está en el catálogo"),
        ({**base, "Notas": {"destino": "propiedad", "propiedad": "edad"}}, "dos columnas van a la propiedad"),
        ({**base, "Departamento": {**base["Departamento"], "valores": {"NS/NC": "rivera"}}}, "no tiene o está desactivada"),
        ({**base, "telefono": {"destino": "ignorar"}}, "al menos una columna de teléfono"),
        ({**base, "Notas": {"destino": "reservada", "reservada": "estrato"},
          "Codigo interno": {"destino": "reservada", "reservada": "estrato"}}, "dos columnas van a «estrato»"),
    ]
    for mapeo, msj in casos:
        with pytest.raises(ErrorHttp, match=msj):
            muestra.analizar_guia(cur, CSV, mapeo)
    # Una columna se puede mandar a una reservada aunque no se llame así.
    e = esc.estudio()
    r = muestra.cargar_guia(cur, e["id"], "g", CSV, u.uid, semilla=1,
                            mapeo={**base, "Codigo interno": {"destino": "reservada", "reservada": "identificador"}})
    assert db.uno(cur, "SELECT identificador FROM invoke.caso WHERE guia_id = %s AND posicion = 2", (r["guia_id"],))["identificador"] == "X1"


def test_la_regla_del_telefono_sale_de_la_base(cur):
    r = muestra.regla_telefono(cur)
    # C17, R17.7: la regla son los tipos que se cargan en la guía, en palabras sacadas de la tabla.
    assert r["largos"] == [7, 8] and [t["clave"] for t in r["tipos"]] == ["fijo", "celular", "gratuito", "tarifado"]
    assert "Fijo: 8 dígitos que empiezan con 2 o 4 (ej. 2400 1234)" in r["texto"]
    assert "Tarifado (0900 a 0908): 7 dígitos que empiezan con 900 a 908 (ej. 0900 1234)" in r["texto"]
    assert "Corto (3 o 4 dígitos) no se carga en la guía" in r["texto"]
    assert {"099 123 456", "+598 99 123 456", "0059899123456", "2400 1234"} <= {x["numero"] for x in r["acepta"]}
    assert all(not x["discable"] for x in r["rechaza"]) and len(r["rechaza"]) >= 3


def test_fuera_de_marco_hereda_las_propiedades(cur, esc):
    u = _admin(esc)
    depto, _, _ = _catalogo(cur, u)
    e = esc.estudio(fuera_marco_habilitado=True)
    an = muestra.analizar_guia(cur, CSV)
    r = muestra.cargar_guia(cur, e["id"], "g", CSV, u.uid, semilla=1, mapeo=_mapeo(an))
    origen = db.uno(cur, "SELECT id FROM invoke.caso WHERE guia_id = %s AND posicion = 2", (r["guia_id"],))["id"]
    # Aunque la propiedad se haya desactivado después, el derivado hereda lo del origen.
    propiedades.actualizar(cur, u, depto["id"], {"activa": False})
    nuevo = db.uno(cur, "SELECT invoke.crear_caso_fuera_de_marco(%s, '099 765 432', 'derivado', %s, 'hija') AS id",
                   (origen, u.uid))["id"]
    assert {x["clave"]: x["valor"] for x in muestra.ficha_caso(cur, nuevo)["propiedades_guia"]} == {
        "departamento": "Montevideo", "edad": "34", "nombre": "Ana"}


def test_rutas_por_rol(monkeypatch, conn, esc):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    adm = _admin(esc)
    inv = esc.usuario("Inv", roles=("investigador",))
    enc = esc.usuario()
    e = esc.estudio()

    def pedir(uid, metodo, ruta, cuerpo=None):
        r = api.despachar(Peticion(metodo, ruta, {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                                   {"X-Dev-Uid": uid}))
        return r.estado, json.loads(r.cuerpo)

    st, p = pedir(adm.uid, "POST", "/api/propiedades", {"etiqueta": "Segmento", "tipo": "categorica",
                                                         "categorias": [{"etiqueta": "Alto"}, {"etiqueta": "Bajo"}]})
    assert st == 200 and p["clave"] == "segmento" and len(p["categorias"]) == 2
    assert pedir(inv.uid, "GET", "/api/propiedades")[0] == 200, "el investigador lo ve"
    assert pedir(inv.uid, "POST", "/api/propiedades", {"etiqueta": "X", "tipo": "texto"})[0] == 403, "y no lo cambia"
    assert pedir(inv.uid, "PATCH", f"/api/propiedades/{p['id']}", {"etiqueta": "X"})[0] == 403
    assert pedir(enc.uid, "GET", "/api/propiedades")[0] == 403
    st, err = pedir(adm.uid, "POST", "/api/propiedades", {"clave": "Mal Clave", "etiqueta": "X", "tipo": "texto"})
    assert st == 422 and err["restriccion"] == "propiedad_guia_clave_identificador"
    st, h = pedir(inv.uid, "GET", f"/api/propiedades/{p['id']}/historial")
    assert st == 200 and len(h) == 3 and {x["autor"] for x in h} == {adm.uid}
    csv = "telefono,Segmento\n099123456,alto\n099123457,medio\n"
    st, an = pedir(adm.uid, "POST", f"/api/estudios/{e['id']}/guias/analizar", {"csv": csv})
    assert st == 200 and an["columnas"][1]["sugerido"] == {"destino": "propiedad", "propiedad": "segmento"}
    mapeo = {"telefono": {"destino": "telefono"}, "Segmento": {"destino": "propiedad", "propiedad": "segmento",
                                                              "valores": {"alto": "alto", "medio": None}}}
    st, an = pedir(adm.uid, "POST", f"/api/estudios/{e['id']}/guias/analizar", {"csv": csv, "mapeo": mapeo})
    assert st == 200 and an["revision"]["categoricas_sin_mapear"][0]["filas"] == 1
    assert pedir(inv.uid, "POST", f"/api/estudios/{e['id']}/guias/analizar", {"csv": csv})[0] == 403
    st, r = pedir(adm.uid, "POST", f"/api/estudios/{e['id']}/guias", {"nombre": "g", "csv": csv, "mapeo": mapeo, "semilla": 3})
    assert st == 200 and r["casos"] == 2 and r["revision"]["categoricas_sin_mapear"] == {"segmento": 1}
    assert pedir(adm.uid, "DELETE", f"/api/propiedades/{p['id']}")[0] == 409, "con valores no se borra"
    assert pedir(inv.uid, "GET", "/api/regla-telefono")[0] == 200


def test_clave_sugerida_igual_que_en_el_navegador():
    """Gemela de claveSugerida en web/js/guia-mapeo.js (tests/js/guia-mapeo.test.mjs)."""
    assert propiedades.clave_sugerida("Nivel educativo") == "nivel_educativo"
    assert propiedades.clave_sugerida(" Género / Sexo ") == "genero_sexo"
    assert propiedades.clave_sugerida("Año de nacimiento") == "ano_de_nacimiento"
    assert propiedades.clave_sugerida("18 a 29") == "p_18_a_29"
    assert propiedades.plano(" Departamento ") == propiedades.plano("departamento") == propiedades.plano("DEPARTAMENTO")
