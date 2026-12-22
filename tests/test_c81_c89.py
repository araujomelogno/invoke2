"""C81 a C89 (specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md).

Un test por criterio de aceptación, con el número del requisito, en una sección por pedido. C87 tiene su
propio archivo (tests/test_c87_zip_gcs.py). Lo que es de pantalla va en tests/js/c81_c89.test.mjs.
"""
import json
import pathlib
import re

import pytest

from invoke import api, db
from invoke.enrutador import ErrorHttp, Peticion
from invoke.servicios import estacion

RAIZ = pathlib.Path(__file__).resolve().parent.parent


def _pedir(metodo, ruta, uid, cuerpo=None, query=None):
    r = api.despachar(Peticion(metodo, ruta, query or {}, json.dumps(cuerpo).encode() if cuerpo is not None else b"",
                               {"X-Dev-Uid": uid}))
    return r.estado, json.loads(r.cuerpo)


# ─────────────── Transferir: la estación deja de aceptarlo (sección «Descartado», P-07) ───────────────

def _en_llamada(esc):
    """Una encuestadora con un caso y una llamada en curso."""
    e = esc.estudio()
    a = esc.usuario("Ana")
    esc.sesion(a, e)
    c = esc.caso(e)
    estacion.siguiente_caso(esc.cur, a)
    ll = estacion.llamar(esc.cur, a, {"caso_id": c["id"], "telefono_id": c["telefono_id"]})["llamada_id"]
    return a, ll


def _comandos(cur, llamada_id, tipo):
    return db.todos(cur, "SELECT * FROM invoke.comando_telefonia WHERE llamada_id = %s AND tipo = %s",
                    (llamada_id, tipo))


def test_transferir_la_estacion_lo_rechaza_con_llamada_en_curso(cur, esc):
    a, ll = _en_llamada(esc)
    with pytest.raises(ErrorHttp) as e:
        estacion.comando(cur, a, "transferir", {})
    assert e.value.estado == 400 and e.value.mensaje == "comando inválido"
    assert _comandos(cur, ll, "transferir") == []


def test_transferir_es_400_tambien_sin_llamada(cur, esc):
    """El tipo se mira antes que la llamada: transferir nunca es «no hay llamada en curso» (409)."""
    e = esc.estudio()
    a = esc.usuario("Ana")
    esc.sesion(a, e)
    with pytest.raises(ErrorHttp) as err:
        estacion.comando(cur, a, "transferir", {})
    assert err.value.estado == 400


def test_transferir_por_la_api_da_400(conn, esc, monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    a, ll = _en_llamada(esc)
    st, r = _pedir("POST", "/api/estacion/llamada/transferir", a.uid, {})
    assert st == 400 and r["error"] == "comando inválido"
    assert _comandos(esc.cur, ll, "transferir") == []
    # La misma ruta sigue colgando.
    assert _pedir("POST", "/api/estacion/llamada/colgar", a.uid, {})[0] == 200
    assert len(_comandos(esc.cur, ll, "colgar")) == 1


def test_transferir_los_comandos_del_puesto_siguen(cur, esc):
    a, ll = _en_llamada(esc)
    for tipo, datos in (("colgar", {}), ("mudo", {"activar": True}), ("dtmf", {"digitos": "1"})):
        estacion.comando(cur, a, tipo, datos)
        (fila,) = _comandos(cur, ll, tipo)
        assert fila["estado"] == "pendiente" and fila["datos"] == datos, tipo
    assert estacion.COMANDOS_DE_LLAMADA == ("colgar", "mudo", "dtmf")


def test_transferir_la_estacion_solo_encola_lo_que_ari_ejecuta():
    """Cada comando del puesto tiene su rama en services/ari ejecutar_comando, y transferir no tiene ninguna:
    las dos listas no se pueden volver a separar sin que esto falle."""
    fuente = (RAIZ / "services" / "ari" / "main.py").read_text(encoding="utf-8")
    cuerpo = fuente.split("def ejecutar_comando", 1)[1].split("\ndef ", 1)[0]
    ejecutados = set(re.findall(r'if tipo == "(\w+)"', cuerpo))
    assert set(estacion.COMANDOS_DE_LLAMADA) <= ejecutados
    assert "transferir" not in ejecutados
    assert 'raise ValueError(f"comando no soportado: {tipo}")' in cuerpo


def test_transferir_ari_lo_sigue_rechazando(monkeypatch):
    """Lo que hacía ari con un transferir encolado: «comando no soportado». Por eso el puesto no lo encola."""
    from services.ari.main import ejecutar_comando

    monkeypatch.setenv("INVOKE_TRUNK", "PJSIP/{numero}@trunk")
    with pytest.raises(ValueError, match="comando no soportado: transferir"):
        ejecutar_comando(object(), {"tipo": "transferir", "datos": {}, "llamada_id": 1, "participante_id": 1})


def test_transferir_el_puesto_no_tiene_boton():
    """La web nunca pide transferir: solo colgar, mudo y dtmf sobre /api/estacion/llamada/."""
    js = (RAIZ / "web" / "js" / "estacion.js").read_text(encoding="utf-8")
    pedidos = set(re.findall(r"/api/estacion/llamada/(\w+)", js))
    assert pedidos and pedidos <= set(estacion.COMANDOS_DE_LLAMADA)
    assert "transferir" not in js


# ─────────────── C81: la plantilla institucional en la exportación (R39.5 → R81.1 a R81.3) ───────────────

def _golden():
    from tests import generar_golden_documento as g

    return g


def test_r81_3_sin_plantilla_sale_el_documento_de_hoy():
    """Criterio 2, puro: sin plantilla, el HTML es byte a byte el de antes de C81 y el .docx tiene los mismos
    miembros con el mismo contenido (tests/golden, fijados con el documento.py de antes de tocarlo)."""
    g = _golden()
    hashes = json.loads((g.GOLDEN / "documento_sin_plantilla_docx.json").read_text(encoding="utf-8"))
    for estado, (html, zipm) in g.salidas().items():
        assert html == (g.GOLDEN / f"documento_sin_plantilla_{estado}.html").read_bytes(), estado
        for m in g.XML_PROPIOS:
            assert zipm[m] == (g.GOLDEN / f"documento_sin_plantilla_{estado}_{m.split('/')[-1]}").read_bytes(), (estado, m)
        assert {m: g.sha(b) for m, b in zipm.items()} == hashes[estado], estado
        assert not any(m.startswith("word/media/") for m in zipm)


LOGO = (RAIZ / "infra" / "plantilla" / "logo-equipos.png").read_bytes()   # el que entregó Equipos, 450 × 149
JPEG_3X2 = ("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABALDA4MChAODQ4SERATGCgaGBYWGDEjJR0oOjM9PDkzODdASFxOQERXRTc4UG1RV19iZ2hnPk1xeXBkeFxl"
            "Z2P/2wBDARESEhgVGC8aGi9jQjhCY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2P/wAARCAACAAMDASIAAhEB"
            "AxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS"
            "0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKz"
            "tLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgEC"
            "BAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpj"
            "ZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6"
            "/9oADAMBAAIRAxEAPwCSiiivKPoT/9k=")
GIF_1X1 = b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"
MARCA = "BORRADOR — no es la versión que se aplica"


def _b64(b):
    import base64

    return base64.b64encode(b).decode()


def _cuestionarios(esc):
    """Un estudio con su versión publicada y otro con un borrador, de la definición de los golden."""
    from invoke.servicios import cuestionarios

    d = _golden().entrada()[0]
    adm = esc.usuario("Admin", ("administrador",))
    publicada = cuestionarios.vigente(esc.cur, esc.estudio(cuestionario=d)["id"])
    borrador = cuestionarios.guardar(esc.cur, esc.estudio()["id"], d, adm.uid)
    return adm, publicada["id"], borrador["id"]


def _docx(b):
    import io
    import zipfile

    from docx import Document

    with zipfile.ZipFile(io.BytesIO(b)) as z:
        zipm = {n: z.read(n) for n in z.namelist()}
    return Document(io.BytesIO(b)), zipm


def _pies(w):
    return ["\n".join(p.text for p in s.footer.paragraphs) for s in w.sections]


def _sin_plantilla(cur, cid):
    from invoke.servicios import documento

    doc, c = documento.armar(cur, cid)
    return documento.a_html(doc, c), documento.a_docx(doc, c)


def test_r81_1_el_logo_de_equipos_se_lee_como_png_de_450_por_149():
    from invoke.servicios import plantilla_documento

    crudo, tipo, ancho, alto = plantilla_documento.leer_logo(_b64(LOGO))
    assert (crudo, tipo, ancho, alto) == (LOGO, "image/png", 450, 149)
    assert plantilla_documento.leer_logo(JPEG_3X2)[1:] == ("image/jpeg", 3, 2)


def test_r81_1_con_plantilla_el_documento_lleva_logo_tipografia_y_pie(cur, esc):
    """Criterio 1: con la plantilla cargada, el documento sale con el logo, la tipografía y el pie de Equipos."""
    from docx.oxml.ns import qn

    from invoke.servicios import documento, plantilla_documento

    adm, publicada, _ = _cuestionarios(esc)
    v = plantilla_documento.guardar(cur, {"logo": _b64(LOGO), "tipografia": "Montserrat", "color": "#E96436",
                                          "pie": "Equipos Consultores"}, adm.uid)
    assert v["activa"] and v["logo"] == "data:image/png;base64," + _b64(LOGO) and (v["logo_ancho_px"], v["logo_alto_px"]) == (450, 149)
    assert v["creado_por"] == adm.nombre and v["pie"] == "Equipos Consultores"

    html, tipo, _ = documento.documento(cur, publicada, "html")
    h = html.decode()
    assert f"<img class='logo' src='data:image/png;base64,{_b64(LOGO)}'" in h
    assert "body{font-family:'Montserrat',Arial,sans-serif" in h and "fonts.googleapis.com/css2?family=Montserrat" in h
    assert "h1{color:#E96436}" in h
    assert re.findall(r"<div class='pie'>(.*?)</div>", h) == ["Equipos Consultores"]      # «y nada más»
    assert h.index("class='logo'") < h.index("<h1>")

    w, zipm = _docx(documento.documento(cur, publicada, "docx")[0])
    assert [m for m in zipm if m.startswith("word/media/")] == ["word/media/image1.png"]
    assert zipm["word/media/image1.png"] == LOGO
    assert _pies(w) == ["Equipos Consultores"] * len(w.sections)
    for nombre in ("Normal", "Title", "Heading 1", "Heading 2", "Heading 3", "Heading 4"):
        rf = w.styles[nombre].element.rPr.rFonts
        assert rf.get(qn("w:ascii")) == "Montserrat" and rf.get(qn("w:hAnsi")) == "Montserrat", nombre
        assert rf.get(qn("w:asciiTheme")) is None and rf.get(qn("w:hAnsiTheme")) is None, nombre
    for nombre in ("Title", "Heading 1", "Heading 2"):
        assert str(w.styles[nombre].font.color.rgb) == "E96436", nombre
    assert str(w.styles["Normal"].font.color.rgb) == "3A3838"
    # El logo va primero, en la portada, y entra en 6 × 2,5 cm.
    primero = w.paragraphs[0]._p
    (forma,) = w.inline_shapes
    assert primero.xpath(".//pic:pic") and forma.width <= 6 * 360000 and forma.height <= 2.5 * 360000


def test_r81_1_un_borrador_con_plantilla_conserva_la_marca_borrador_en_el_pie(cur, esc):
    from invoke.servicios import documento, plantilla_documento

    adm, _, borrador = _cuestionarios(esc)
    plantilla_documento.guardar(cur, {"logo": _b64(LOGO), "pie": "Equipos Consultores"}, adm.uid)
    h = documento.documento(cur, borrador, "html")[0].decode()
    assert re.findall(r"<div class='pie'>(.*?)</div>", h) == [f"Equipos Consultores<br><span class='marca-borrador'>{MARCA}</span>"]
    w, _ = _docx(documento.documento(cur, borrador, "docx")[0])
    assert _pies(w) == [f"Equipos Consultores\n{MARCA}"] * len(w.sections)
    run = w.sections[0].footer.paragraphs[0].runs[-1]
    assert run.text == MARCA and run.bold and str(run.font.color.rgb) == "C0392B"


def test_r81_1_arial_y_otro_color_tambien_se_aplican(cur, esc):
    from invoke.servicios import documento, plantilla_documento

    adm, publicada, _ = _cuestionarios(esc)
    plantilla_documento.guardar(cur, {"tipografia": "Arial", "color": "#3a3838", "logo": JPEG_3X2}, adm.uid)
    h = documento.documento(cur, publicada, "html")[0].decode()
    assert "body{font-family:Arial,sans-serif" in h and "fonts.googleapis.com" not in h and "h1{color:#3a3838}" in h
    assert "data:image/jpeg;base64," in h
    w, zipm = _docx(documento.documento(cur, publicada, "docx")[0])
    assert [m for m in zipm if m.startswith("word/media/")] == ["word/media/image1.jpg"]
    assert w.styles["Heading 1"].font.name == "Arial" and str(w.styles["Heading 1"].font.color.rgb) == "3A3838"


def test_r81_2_cambiar_el_pie_desde_administracion_cambia_el_proximo_documento(cur, esc):
    """Criterio 3: cambiar el pie desde administración se ve en la próxima exportación, sin desplegar nada
    (no hay caché: se lee en cada exportación)."""
    from invoke.servicios import documento, plantilla_documento

    adm, publicada, _ = _cuestionarios(esc)
    plantilla_documento.guardar(cur, {"logo": _b64(LOGO), "pie": "Pie A"}, adm.uid)
    assert "<div class='pie'>Pie A</div>" in documento.documento(cur, publicada, "html")[0].decode()
    assert _pies(_docx(documento.documento(cur, publicada, "docx")[0])[0]) == ["Pie A"]
    # Sin la clave «logo», el logo se conserva.
    v = plantilla_documento.guardar(cur, {"pie": "  Pie B  "}, adm.uid)
    assert v["pie"] == "Pie B" and v["logo"] == "data:image/png;base64," + _b64(LOGO)
    h = documento.documento(cur, publicada, "html")[0].decode()
    assert "<div class='pie'>Pie B</div>" in h and "Pie A" not in h and _b64(LOGO) in h
    w, zipm = _docx(documento.documento(cur, publicada, "docx")[0])
    assert _pies(w) == ["Pie B"] and zipm["word/media/image1.png"] == LOGO
    # Reemplazar el logo y después sacarlo (logo: null) también se ve en la próxima exportación.
    plantilla_documento.guardar(cur, {"logo": JPEG_3X2}, adm.uid)
    assert "data:image/jpeg;base64," in documento.documento(cur, publicada, "html")[0].decode()
    v = plantilla_documento.guardar(cur, {"logo": None}, adm.uid)
    assert v["logo"] is None and v["pie"] == "Pie B"
    h = documento.documento(cur, publicada, "html")[0].decode()
    assert "class='logo'" not in h and "<div class='pie'>Pie B</div>" in h
    assert not [m for m in _docx(documento.documento(cur, publicada, "docx")[0])[1] if m.startswith("word/media/")]
    # Cada cambio quedó como una fila, con quién lo hizo.
    filas = db.todos(cur, "SELECT pie, creado_por, logo IS NOT NULL AS con_logo FROM invoke.plantilla_documento ORDER BY id")
    assert [(f["pie"], f["con_logo"]) for f in filas] == [("Pie A", True), ("Pie B", True), ("Pie B", True), ("Pie B", False)]
    assert {f["creado_por"] for f in filas} == {adm.uid}


def test_r81_2_solo_administracion_edita_la_plantilla(conn, esc, monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    adm = esc.usuario("Admin", ("administrador",))
    inv = esc.usuario("Inv", ("investigador",))
    enc = esc.usuario("Enc", ("encuestador",))
    st, r = _pedir("GET", "/api/plantilla-documento", inv.uid)
    assert st == 200 and r["activa"] is False and r["pie"] == "Equipos Consultores" and r["tipografias"] == ["Montserrat", "Arial"]
    assert _pedir("GET", "/api/plantilla-documento", enc.uid)[0] == 403
    assert _pedir("PUT", "/api/plantilla-documento", inv.uid, {"pie": "X"})[0] == 403
    assert _pedir("DELETE", "/api/plantilla-documento", inv.uid)[0] == 403
    st, r = _pedir("PUT", "/api/plantilla-documento", adm.uid, {"logo": _b64(LOGO), "pie": "Equipos Consultores"})
    assert st == 200 and r["activa"] and r["logo"].startswith("data:image/png;base64,")
    st, r = _pedir("GET", "/api/plantilla-documento", inv.uid)
    assert st == 200 and r["activa"] and r["logo_ancho_px"] == 450
    st, r = _pedir("PUT", "/api/plantilla-documento", adm.uid, {"logo": _b64(GIF_1X1)})
    assert st == 400 and "PNG o JPEG" in r["error"]
    st, r = _pedir("DELETE", "/api/plantilla-documento", adm.uid)
    assert st == 200 and r["activa"] is False and r["logo"]          # el logo queda guardado para volver a aplicarlo


def test_r81_2_guardar_rechaza_lo_que_no_sirve_con_un_400_legible(cur, esc):
    from invoke.servicios import plantilla_documento

    adm = esc.usuario("Admin", ("administrador",))
    casos = [({"logo": _b64(GIF_1X1)}, "PNG o JPEG"), ({"logo": _b64(b"hola")}, "PNG o JPEG"), ({"logo": "no es base64!"}, "base64"),
             ({"logo": _b64(LOGO + b"\0" * (1024 * 1024))}, "1 MB"), ({"logo": ""}, "base64"),
             ({"pie": "   "}, "pie"), ({"pie": "dos\nlíneas"}, "pie"), ({"pie": "x" * 201}, "pie"),
             ({"tipografia": "Comic Sans"}, "tipografía"), ({"color": "red"}, "#RRGGBB"), ({"pie": 3}, "pie"), ([], "objeto")]
    for datos, mensaje in casos:
        with pytest.raises(ErrorHttp) as e:
            plantilla_documento.guardar(cur, datos, adm.uid)
        assert e.value.estado == 400 and mensaje in e.value.mensaje, datos
    # Los rechazos no dejaron nada a medias: la transacción sigue sana y no hay plantilla.
    assert plantilla_documento.vigente(cur) is None
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.plantilla_documento")["n"] == 0


def test_r81_2_la_base_valida_la_plantilla(cur, esc):
    """Regla 3: las invariantes viven en la base. Como invoke_app, sin pasar por Python."""
    import psycopg

    def insertar(**cols):
        fila = dict(activa=True, logo=None, logo_tipo=None, logo_ancho_px=None, logo_alto_px=None, tipografia="Montserrat",
                    color="#E96436", pie="Equipos Consultores", creado_por="uid-x") | cols
        cur.execute(f"INSERT INTO invoke.plantilla_documento ({', '.join(fila)}) VALUES ({', '.join(['%s'] * len(fila))})",
                    list(fila.values()))

    insertar(logo=LOGO, logo_tipo="image/png", logo_ancho_px=450, logo_alto_px=149)
    malos = [dict(pie=""), dict(pie="   "), dict(pie="a\nb"), dict(pie="a\rb"), dict(pie="x" * 201), dict(color="red"),
             dict(color="#E9643"), dict(tipografia="Arial; } body{display:none"), dict(tipografia="Comic Sans"),
             dict(logo=GIF_1X1, logo_tipo="image/png", logo_ancho_px=1, logo_alto_px=1),
             dict(logo=LOGO, logo_tipo="image/jpeg", logo_ancho_px=450, logo_alto_px=149),
             dict(logo=GIF_1X1, logo_tipo="image/gif", logo_ancho_px=1, logo_alto_px=1),
             dict(logo=LOGO + b"\0" * (1024 * 1024), logo_tipo="image/png", logo_ancho_px=450, logo_alto_px=149),
             dict(logo=LOGO, logo_tipo="image/png"), dict(logo=LOGO, logo_tipo="image/png", logo_ancho_px=0, logo_alto_px=149)]
    for cols in malos:
        cur.execute("SAVEPOINT m")
        with pytest.raises(psycopg.errors.CheckViolation):
            insertar(**cols)
        cur.execute("ROLLBACK TO SAVEPOINT m")
    # Solo se agrega: ni UPDATE ni DELETE para la aplicación.
    for sql in ("UPDATE invoke.plantilla_documento SET pie = 'x'", "DELETE FROM invoke.plantilla_documento"):
        cur.execute("SAVEPOINT m")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(sql)
        cur.execute("ROLLBACK TO SAVEPOINT m")


def test_r81_3_un_despliegue_sin_plantilla_exporta_sin_error(cur, esc):
    """Criterio 2, con la base: la tabla vacía (como queda al migrar) exporta el documento de hoy."""
    from invoke.servicios import documento, plantilla_documento

    _, publicada, borrador = _cuestionarios(esc)
    assert plantilla_documento.vigente(cur) is None
    for cid in (publicada, borrador):
        html, docx_ = _sin_plantilla(cur, cid)
        assert documento.documento(cur, cid, "html")[0] == html
        _, zipm = _docx(documento.documento(cur, cid, "docx")[0])
        assert zipm == _docx(docx_)[1]
        assert not any(m.startswith("word/media/") for m in zipm)


def test_r81_3_quitar_la_plantilla_vuelve_al_formato_de_hoy(cur, esc):
    from invoke.servicios import documento, plantilla_documento

    adm, publicada, borrador = _cuestionarios(esc)
    plantilla_documento.guardar(cur, {"logo": _b64(LOGO)}, adm.uid)
    assert documento.documento(cur, publicada, "html")[0] != _sin_plantilla(cur, publicada)[0]
    v = plantilla_documento.quitar(cur, adm.uid)
    assert v["activa"] is False and v["logo"] and plantilla_documento.vigente(cur) is None
    for cid in (publicada, borrador):
        assert documento.documento(cur, cid, "html")[0] == _sin_plantilla(cur, cid)[0]
        assert not any(m.startswith("word/media/") for m in _docx(documento.documento(cur, cid, "docx")[0])[1])
    # Quitar dos veces no agrega filas; guardar después vuelve a aplicar el mismo logo.
    n = db.uno(cur, "SELECT count(*) AS n FROM invoke.plantilla_documento")["n"]
    plantilla_documento.quitar(cur, adm.uid)
    assert db.uno(cur, "SELECT count(*) AS n FROM invoke.plantilla_documento")["n"] == n
    assert plantilla_documento.guardar(cur, {}, adm.uid)["logo"] == "data:image/png;base64," + _b64(LOGO)
    assert _b64(LOGO) in documento.documento(cur, publicada, "html")[0].decode()


# ─────────────── C82: el anexo de cambios en la exportación (R39.6 → R82.1 a R82.4) ───────────────

def _dos_versiones(esc):
    """Un estudio con la v1 publicada (avanzado) y la v2 publicada con cambios: una opción con otro texto, una
    condición nueva leída en castellano, una pregunta quitada, otra agregada y un texto con marcas y {guia.x}."""
    import copy

    from invoke.servicios import cuestionarios
    from tests.compartidos.generar_lectura import definiciones

    from invoke.servicios import propiedades

    d1 = definiciones()["avanzado"]
    e = esc.estudio(cuestionario=d1)
    adm = esc.usuario("Admin", ("administrador",))
    propiedades.crear(esc.cur, adm, {"clave": "segmento", "etiqueta": "Segmento", "tipo": "categorica",
                                     "categorias": [{"clave": "publico", "etiqueta": "Público"}, {"clave": "privado", "etiqueta": "Privado"}]})
    propiedades.crear(esc.cur, adm, {"clave": "ciudad", "etiqueta": "Ciudad", "tipo": "categorica",
                                     "categorias": [{"clave": "mvd", "etiqueta": "Montevideo"}]})
    propiedades.crear(esc.cur, adm, {"clave": "nombre", "etiqueta": "Nombre", "tipo": "texto"})
    d2 = copy.deepcopy(d1)
    s1 = d2["bloques"][0]["pantallas"][0]
    s1["preguntas"][0]["opciones"][0]["texto"] = "Montevideo (capital)"
    s1["preguntas"][0]["texto"] = "¿En qué **ciudad** vive {guia.segmento}?"
    s1["mostrar_si"] = {"op": "==", "args": [{"var": "CIUDAD"}, "mvd"]}
    d2["bloques"][0]["pantallas"][2]["preguntas"][0]["mostrar_si"] = {"op": "==", "args": [{"guia": "segmento"}, "publico"]}
    d2["bloques"][0]["pantallas"][1]["preguntas"].append({"id": "NUEVA", "tipo": "texto", "texto": "Una pregunta nueva"})
    d2["bloques"][0]["pantallas"][4]["preguntas"] = [{"id": "PB2", "tipo": "texto", "texto": "Reemplazo"}]   # PB se quita
    v2 = cuestionarios.guardar(esc.cur, e["id"], d2, adm.uid)
    cuestionarios.publicar(esc.cur, v2["id"])
    return e, adm, cuestionarios.vigente(esc.cur, e["id"])


def _textos_docx(b):
    import io

    from docx import Document

    return Document(io.BytesIO(b))


def _comparacion_de_la_base(cur, e, version_a, version_b):
    """El par tal como lo leen el anexo y la pantalla: las dos definiciones desde la base (orden de jsonb)."""
    from invoke.dominio import comparar, lectura
    from invoke.servicios import propiedades

    a, b = (db.uno(cur, "SELECT definicion FROM invoke.cuestionario WHERE estudio_id = %s AND version = %s", (e["id"], v))["definicion"]
            for v in (version_a, version_b))
    catalogo = propiedades.listar(cur, solo_activas=True)
    return a, b, catalogo, comparar.comparar(a, b, comparar.lector(lectura.operandos(b, catalogo)))


def test_r82_1_sin_desde_no_hay_anexo_y_el_documento_es_el_de_hoy(cur, esc):
    """Criterio 3: sin `desde`, el documento es el mismo que antes de C82 (y los golden de C81 siguen iguales)."""
    from invoke.servicios import documento

    _, _, c = _dos_versiones(esc)
    html = documento.documento(cur, c["id"], "html")
    assert html == documento.documento(cur, c["id"], "html", desde=None)
    doc, cc = documento.armar(cur, c["id"])
    assert html[0] == documento.a_html(doc, cc, None)            # lo mismo que pintar lo armado, sin nada más
    assert "Anexo" not in html[0].decode() and "page-break" not in html[0].decode()
    assert not html[2].count("cambios-desde")
    w = _textos_docx(documento.documento(cur, c["id"], "docx")[0])
    assert not any("Anexo" in p.text for p in w.paragraphs)
    assert [p.text for p in w.paragraphs] == [p.text for p in _textos_docx(documento.a_docx(doc, cc, None)).paragraphs]
    assert not any('w:br w:type="page"' in p._p.xml for p in w.paragraphs)


def test_r82_1_y_r82_3_con_desde_el_anexo_va_al_final_en_pagina_nueva(cur, esc):
    """Criterio 1: dada una versión publicada anterior, el documento trae el cuestionario y, al final, el anexo."""
    from invoke.servicios import documento

    e, _, c = _dos_versiones(esc)
    html, tipo, nombre = documento.documento(cur, c["id"], "html", desde="1")
    t = html.decode()
    assert tipo.startswith("text/html")
    assert nombre == f"{e['codigo']}-cuestionario-v2-cambios-desde-v1.html"
    anexo = t.index("<h2>Anexo · Cambios desde la versión 1</h2>")
    ultima = max(t.index(f">{q} ·") for q in ("CIUDAD", "P5", "T", "SUMA", "NUEVA"))
    assert ultima < anexo                                                  # R82.3: después de todo el cuestionario
    assert t.rfind("page-break-before:always", 0, anexo) > ultima         # en una página nueva
    assert t.count("<h2>", anexo + 1) == 0                                 # nada del cuestionario después del anexo
    # Lo de antes del anexo es el documento sin `desde`, sin tocar.
    sin = documento.documento(cur, c["id"], "html")[0].decode()
    assert t[:t.rfind("<div class='salto'", 0, anexo)] == sin[:-len("</body></html>")]
    docx_, _, nombre = documento.documento(cur, c["id"], "docx", desde="1")
    assert nombre.endswith("-cuestionario-v2-cambios-desde-v1.docx")
    w = _textos_docx(docx_)
    h1 = [p for p in w.paragraphs if p.style.name == "Heading 1"]
    assert h1[-1].text == "Anexo · Cambios desde la versión 1"
    ps = list(w.paragraphs)
    i = next(k for k, p in enumerate(ps) if p._p is h1[-1]._p)
    assert any('w:br w:type="page"' in p._p.xml for p in ps[i - 1:i])    # salto de página justo antes


def test_r82_2_el_anexo_dice_lo_mismo_que_la_comparacion_de_c45(cur, esc):
    """Criterio 2: el mismo par, en pantalla (comparar de C45) y en el anexo, dice lo mismo: cada cambio en el
    mismo orden, con las mismas palabras, y el campo, el antes y el después de cada fila."""
    from invoke.dominio import comparar, formato
    from invoke.servicios import documento

    e, _, c = _dos_versiones(esc)
    _, _, _, cambios = _comparacion_de_la_base(cur, e, 1, 2)
    assert {x["tipo"] for x in cambios} >= {"cambiado", "agregado"}
    assert any(y["campo"] == "mostrar_si" and y["despues"] == "CIUDAD es Montevideo (capital)"
               for x in cambios for y in x.get("cambios", []))           # la condición, leída en castellano
    assert any(y["campo"] == "mostrar_si" and y["despues"] == "Segmento es Público" for x in cambios for y in x.get("cambios", []))
    t = documento.documento(cur, c["id"], "html", desde="1")[0].decode()
    anexo = t[t.index("Anexo · Cambios desde la versión 1"):]
    assert f"De v1 a v2: {len(cambios)} diferencias." in anexo
    pos = 0
    for x in cambios:
        enc = comparar.encabezado(x)
        h = formato.escapar(f"{enc['elemento']} {enc['id']} · {enc['detalle']}")
        pos = anexo.index(f"<h4>{h}</h4>", pos)
        for y in x.get("cambios", []):
            fila = "".join(f"<td>{formato.escapar(comparar.str_js(v))}</td>" for v in (y["campo"], y["antes"], y["despues"]))
            pos = anexo.index(f"<tr>{fila}</tr>", pos)
    # En Word, las mismas filas en el mismo orden.
    w = _textos_docx(documento.documento(cur, c["id"], "docx", desde="1")[0])
    filas = [[cel.text for cel in r.cells] for tb in w.tables if tb.rows[0].cells[0].text == "Campo" for r in tb.rows[1:]]
    assert filas == [[comparar.str_js(y[k]) for k in ("campo", "antes", "despues")] for x in cambios for y in x.get("cambios", [])]


def test_r82_2_la_pantalla_da_lo_mismo_sobre_el_par_guardado(cur, esc):
    """Criterio 2 de punta a punta: el `comparar` de web/js (el de «Comparar con…») corrido con node sobre las dos
    versiones leídas de la base da exactamente los cambios y las palabras del anexo."""
    import shutil
    import subprocess

    from invoke.dominio import comparar

    if not shutil.which("node"):
        pytest.skip("sin node")
    e, _, _ = _dos_versiones(esc)
    a, b, catalogo, cambios = _comparacion_de_la_base(cur, e, 1, 2)
    web = (RAIZ / "web" / "js").as_uri()
    js = (f"import {{ lectorCondiciones, operandos }} from '{web}/condiciones.js';"
          f"import {{ comparar, encabezadoCambio }} from '{web}/editor_modelo.js';"
          "let s = ''; process.stdin.on('data', (d) => { s += d; }); process.stdin.on('end', () => {"
          " const { a, b, catalogo } = JSON.parse(s);"
          " const r = comparar(a, b, lectorCondiciones(operandos(b, catalogo)));"
          " process.stdout.write(JSON.stringify({ r, e: r.map(encabezadoCambio) })); });")
    par = json.dumps({"a": a, "b": b, "catalogo": catalogo}, default=str, ensure_ascii=False)
    out = subprocess.run(["node", "--input-type=module", "-e", js], input=par.encode(), capture_output=True, check=True)
    pantalla = json.loads(out.stdout)
    assert pantalla["r"] == cambios and cambios
    assert pantalla["e"] == [comparar.encabezado(x) for x in cambios]


def test_r82_el_anexo_muestra_los_valores_sin_transformar(cur, esc):
    """Como en pantalla (esc), el antes y el después van literales: ni {guia.x} → [Etiqueta] ni las marcas de C51."""
    from invoke.servicios import documento

    _, _, c = _dos_versiones(esc)
    t = documento.documento(cur, c["id"], "html", desde="1")[0].decode()
    anexo = t[t.index("Anexo · Cambios desde la versión 1"):]
    assert "<td>¿En qué **ciudad** vive {guia.segmento}?</td>" in anexo
    assert "<b>ciudad</b>" in t[:t.index("Anexo · Cambios")]                # en el cuestionario, con formato
    w = _textos_docx(documento.documento(cur, c["id"], "docx", desde="1")[0])
    assert "¿En qué **ciudad** vive {guia.segmento}?" in [cel.text for tb in w.tables for r in tb.rows for cel in r.cells]


def test_r82_4_una_version_que_no_existe_se_rechaza_explicando_el_problema(cur, esc):
    """Criterio 4: un `desde` que no corresponde a ninguna versión se rechaza, con un mensaje que nombra la versión
    pedida, el estudio y las versiones que tiene; no sale un anexo vacío."""
    from invoke.servicios import documento

    e, _, c = _dos_versiones(esc)
    with pytest.raises(ErrorHttp) as err:
        documento.documento(cur, c["id"], "html", desde="9")
    assert err.value.estado == 422
    assert err.value.mensaje == f"desde: el estudio {e['codigo']} no tiene la versión 9; sus versiones son 1 y 2"
    assert err.value.detalle == {"desde": 9, "versiones": [1, 2]}
    for malo in ("abc", "", "0", "-1", "1.5", "v"):
        with pytest.raises(ErrorHttp) as err:
            documento.documento(cur, c["id"], "docx", desde=malo)
        assert err.value.estado == 400 and "no es un número de versión" in err.value.mensaje and "desde=3" in err.value.mensaje
    # Una versión que solo existe en otro estudio tampoco sirve: se busca en el estudio del cuestionario.
    otro = esc.estudio(cuestionario={**c["definicion"], "id": "otro"})
    from invoke.servicios import cuestionarios
    for _ in range(2):
        cuestionarios.publicar(cur, cuestionarios.guardar(cur, otro["id"], c["definicion"], esc.usuario("X", ("administrador",)).uid)["id"])
    with pytest.raises(ErrorHttp) as err:
        documento.documento(cur, c["id"], "html", desde="3")
    assert err.value.estado == 422 and "no tiene la versión 3" in err.value.mensaje
    # El formato se sigue validando primero.
    with pytest.raises(ErrorHttp) as err:
        documento.documento(cur, c["id"], "pdf", desde="1")
    assert err.value.mensaje == "formato: docx o html"


def test_r82_4_por_la_api_el_rechazo_llega_como_error_legible(conn, esc, monkeypatch):
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    e, adm, c = _dos_versiones(esc)
    inv = esc.usuario("Inv", ("investigador",))
    ruta = f"/api/cuestionarios/{c['id']}/documento"
    st, r = _pedir("GET", ruta, inv.uid, query={"formato": "html", "desde": "9"})
    assert st == 422 and r["error"].startswith(f"desde: el estudio {e['codigo']} no tiene la versión 9") and r["detalle"]["versiones"] == [1, 2]
    st, r = _pedir("GET", ruta, inv.uid, query={"formato": "docx", "desde": "x"})
    assert st == 400 and "desde" in r["error"]
    ok = api.despachar(Peticion("GET", ruta, {"formato": "docx", "desde": "v1"}, b"", {"X-Dev-Uid": inv.uid}))
    assert ok.estado == 200 and "cambios-desde-v1.docx" in ok.cabeceras["Content-Disposition"]
    sin = api.despachar(Peticion("GET", ruta, {"formato": "html"}, b"", {"X-Dev-Uid": inv.uid}))
    assert sin.estado == 200 and "Anexo" not in sin.cuerpo.decode() and "cambios-desde" not in sin.cabeceras["Content-Disposition"]
    enc = esc.usuario("Enc", ("encuestador",))
    assert api.despachar(Peticion("GET", ruta, {"formato": "html", "desde": "1"}, b"", {"X-Dev-Uid": enc.uid})).estado == 403


def test_r82_desde_acepta_v_y_la_misma_version_no_tiene_diferencias(cur, esc):
    from invoke.servicios import documento

    _, _, c = _dos_versiones(esc)
    assert documento.documento(cur, c["id"], "html", desde="v1") == documento.documento(cur, c["id"], "html", desde=" 1 ")
    t = documento.documento(cur, c["id"], "html", desde="2")[0].decode()
    anexo = t[t.index("Anexo · Cambios desde la versión 2"):]
    assert "No hay diferencias." in anexo and "<table" not in anexo
    # Desde una versión posterior también se puede (como en pantalla): el anexo va de la 2 a la 1.
    v1 = db.uno(cur, "SELECT id FROM invoke.cuestionario WHERE estudio_id = %s AND version = 1", (c["estudio_id"],))["id"]
    t = documento.documento(cur, v1, "html", desde="2")[0].decode()
    assert "De v2 a v1:" in t


# ─────────────── C86: total por columna en una tabla (R49.6 → R86.1 a R86.4) ───────────────
# La «grilla» del pedido es la `tabla` de C49: es la única con `columnas`. Los dos motores se prueban
# además con la batería compartida (definición `total_columna` de tests/compartidos/definiciones_c34_c53.json,
# casos «C86: …» de motor_c34_c53.json y la corrida «C86: …» de simulacion.json).

DEFS_C34 = json.loads((RAIZ / "tests" / "compartidos" / "definiciones_c34_c53.json").read_text())


def _gasto(**cambios):
    """La tabla GASTO de `total_columna`, con cambios en la columna pct."""
    import copy

    d = copy.deepcopy(DEFS_C34["total_columna"])
    q = d["bloques"][0]["pantallas"][1]["preguntas"][0]
    q["columnas"][0].update(cambios)
    return d, q


def _error_k2(d, r):
    from invoke.dominio.cuestionario import Motor

    return Motor(d, {}, 1).recorrer(r)["errores"].get("K2", {}).get("GASTO")


def test_r86_1_total_solo_en_una_columna_numerica():
    from invoke.dominio.cuestionario import validar_definicion

    d, _ = _gasto()
    assert validar_definicion(d) == []
    d, _ = _gasto(tipo="texto")
    assert "GASTO: la columna pct tiene total y no es numérica" in validar_definicion(d)
    # El esquema lo acepta solo en la columna: un total que no es número se rechaza.
    d, _ = _gasto(total="cien")
    assert validar_definicion(d)


def test_r86_1_sin_total_la_tabla_valida_igual():
    from invoke.dominio.cuestionario import Motor

    d, q = _gasto()
    del q["columnas"][0]["total"]
    # 50 + 40 no suma nada en particular: sin total no hay nada que exigir.
    res = Motor(d, {}, 1).recorrer({"AUTO": "2", "GASTO.a.pct": "50", "GASTO.b.pct": "40"})
    assert res["errores"] == {} and res["fin"] == 3
    # Y sin total un negativo sigue valiendo, como antes: el mínimo 0 es de la suma constante.
    res = Motor(d, {}, 1).recorrer({"AUTO": "2", "GASTO.a.pct": "-5", "GASTO.b.pct": "40"})
    assert res["errores"] == {}
    # La tabla T de «avanzado» (sin total) da el mismo mensaje de celda que antes.
    av = DEFS_C34["avanzado"]
    base = {"DEPTO": "1", "LOC": "11", "CIUDAD": "mvd", "EDAD": 40, "RK": ["2", "1"], "SUMA.a": 60, "SUMA.b": 40, "P4": []}
    res = Motor(av, {"ciudad": "mvd"}, 1).recorrer({**base, "NPERS": 1, "T.1.edad": 140, "T.1.sexo": "1"})
    assert any(v.startswith("Fila «1», Edad: ") for errs in res["errores"].values() for v in errs.values())


def test_r86_2_r86_criterio_90_no_avanza_y_100_avanza():
    d, _ = _gasto()
    assert _error_k2(d, {"AUTO": "2", "GASTO.a.pct": "50", "GASTO.b.pct": "40"}) == "Columna «Porcentaje»: La suma tiene que dar 100 (da 90)"
    assert _error_k2(d, {"AUTO": "2", "GASTO.a.pct": "60", "GASTO.b.pct": "40"}) is None


def test_r86_3_la_columna_usa_la_validacion_de_la_suma(monkeypatch):
    from invoke.dominio.cuestionario import Motor

    d, _ = _gasto()
    suma = {"formato": 1, "id": "s", "nombre": "s", "bloques": [{"id": "B", "pantallas": [{"id": "S", "preguntas": [
        {"id": "SU", "tipo": "suma", "texto": "Reparta", "total": 100,
         "filas": [{"codigo": "a", "texto": "Comida"}, {"codigo": "b", "texto": "Vivienda"}]}]}]}]}
    for a, b in (("50", "40"), ("-10", "110"), ("60", "40"), ("12", "88")):
        de_suma = Motor(suma, {}, 1).recorrer({"SU.a": a, "SU.b": b})["errores"].get("S", {}).get("SU")
        de_columna = _error_k2(d, {"AUTO": "2", "GASTO.a.pct": a, "GASTO.b.pct": b})
        assert (de_columna or "").removeprefix("Columna «Porcentaje»: ") == (de_suma or ""), (a, b)
    # Una sola función: las dos ramas la llaman.
    llamadas = []
    original = Motor._suma_constante

    def espia(self, spec, items, msg):
        llamadas.append((spec.get("id"), [t for t, _ in items]))
        return original(self, spec, items, msg)

    monkeypatch.setattr(Motor, "_suma_constante", espia)
    Motor(suma, {}, 1).recorrer({"SU.a": "50", "SU.b": "50"})
    Motor(d, {}, 1).recorrer({"AUTO": "2", "GASTO.a.pct": "50", "GASTO.b.pct": "50"})
    assert ("SU", ["Comida", "Vivienda"]) in llamadas and ("pct", ["Comida", "Vivienda"]) in llamadas
    # Una sola implementación en cada gemelo: motor.js tampoco tiene una segunda.
    js = (RAIZ / "web" / "js" / "motor.js").read_text()
    assert js.count("La suma tiene que dar") == 1 and js.count("Motor.sumaConstante(") == 2
    py = (RAIZ / "invoke" / "dominio" / "cuestionario.py").read_text()
    assert py.count("La suma tiene que dar") == 1 and py.count("self._suma_constante(") == 2


def test_r86_4_la_fila_oculta_no_cuenta_aunque_tenga_un_valor_viejo():
    d, _ = _gasto()
    # «Auto» se ve solo con AUTO = 1: con 2 su 30 viejo no entra en la cuenta.
    assert _error_k2(d, {"AUTO": "2", "GASTO.a.pct": "60", "GASTO.b.pct": "40", "GASTO.c.pct": "30"}) is None
    assert _error_k2(d, {"AUTO": "1", "GASTO.a.pct": "60", "GASTO.b.pct": "40", "GASTO.c.pct": "30"}).endswith("(da 130)")
    assert _error_k2(d, {"AUTO": "1", "GASTO.a.pct": "50", "GASTO.b.pct": "30", "GASTO.c.pct": "20"}) is None


def test_r86_4_una_columna_oculta_no_exige_su_total():
    d, _ = _gasto(mostrar_si={"op": "==", "args": [{"var": "AUTO"}, "1"]})
    assert _error_k2(d, {"AUTO": "2", "GASTO.a.veces": "1", "GASTO.b.veces": "2"}) is None
    assert _error_k2(d, {"AUTO": "1", "GASTO.a.pct": "10", "GASTO.b.pct": "10", "GASTO.c.pct": "10"}).endswith("(da 30)")


def test_r86_el_error_de_celda_va_antes_que_el_del_total():
    d, _ = _gasto(maximo=80)
    # 90 en una fila: la celda está fuera de rango y eso se dice primero, no «da 130».
    assert _error_k2(d, {"AUTO": "2", "GASTO.a.pct": "90", "GASTO.b.pct": "40"}).startswith("Fila «Comida», Porcentaje: ")
    # El `error` propio de la columna es de la celda; el del total sigue siendo el de la suma.
    d, _ = _gasto(error="Poné un porcentaje")
    assert _error_k2(d, {"AUTO": "2", "GASTO.a.pct": "50", "GASTO.b.pct": "40"}) == "Columna «Porcentaje»: La suma tiene que dar 100 (da 90)"


def test_r86_el_simulador_completa_tablas_con_total():
    from invoke.dominio.simulador import simular

    for semilla in (1, 2, 3):
        res = simular(DEFS_C34["total_columna"], 20, semilla)
        assert res["sin_fin"] == 0 and res["bloqueos"] == [] and res["fines"] == {"3": 20}
        for e in res["entrevistas"]:
            r = e["respuestas"]
            filas = ["a", "b"] + (["c"] if r["AUTO"] == "1" else [])
            assert sum(int(r[f"GASTO.{f}.pct"]) for f in filas) == 100
            if r["AUTO"] == "2":
                assert "GASTO.c.pct" not in r


def test_r86_el_documento_dice_cuanto_suma_la_columna():
    from invoke.servicios import documento

    d, _ = _gasto()
    doc = documento.armar_definicion(d, [])
    html = documento.a_html(doc, {"codigo": "X", "estudio": "X", "version": 1, "definicion": d}).decode()
    assert "numero, suman 100" in html
    assert "suman" not in html.split("veces", 1)[1].split("</tr>", 1)[0]


def _encuesta_c86(esc, respuestas):
    from tests.test_c24_c33 import COMPLETA, CONTESTA, _caso_en_mano, _d, _llamada

    e = esc.estudio(cuestionario=DEFS_C34["total_columna"], modo_discado="preview")
    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(esc.cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(esc.cur, a, _d(c, ll, salida="acepta"))
    estacion.guardar_respuestas(esc.cur, a, c["id"], respuestas, ll)
    return a, c, ll, lambda: estacion.terminar_encuesta(esc.cur, a, _d(c, ll, codigo=COMPLETA))


def test_r86_terminar_rechaza_una_tabla_que_no_suma(cur, esc):
    _, c, _, terminar = _encuesta_c86(esc, {"AUTO": "2", "GASTO.a.pct": "50", "GASTO.b.pct": "40"})
    with pytest.raises(ErrorHttp) as x:
        terminar()
    assert x.value.estado == 422 and "K2: GASTO: Columna «Porcentaje»: La suma tiene que dar 100 (da 90)" in x.value.mensaje
    _, c, _, terminar = _encuesta_c86(esc, {"AUTO": "2", "GASTO.a.pct": "60", "GASTO.b.pct": "40", "GASTO.c.pct": "30"})
    antes = db.uno(cur, "SELECT max(id) AS id FROM invoke.evento WHERE caso_id = %s", (c["id"],))["id"]
    terminar()   # la fila oculta no cuenta (R86.4): con 60 + 40 termina
    assert db.todos(cur, "SELECT tipo FROM invoke.evento WHERE caso_id = %s AND id > %s", (c["id"], antes))


# ─────────────── C85: saber si se corrigió una precarga (R44.3 → R85.1 a R85.3) ───────────────
# La marca la calcula solo el servidor, al exportar (como fuera_de_recorrido de C52): el navegador no la
# necesita, así que no hay gemelo en motor.js ni casos nuevos en la batería compartida.

GUIA_C85 = {"ciudad": "mvd", "nombre": "Pepe"}
# Una entrevista entera de `avanzado` (CIUDAD precarga la guía «ciudad»; APODO, la guía «nombre»).
ENTERA_C85 = {"DEPTO": "1", "LOC": "11", "CIUDAD": "mvd", "EDAD": 40, "NPERS": 0, "APODO": "Pepe", "PB": None,
              "RK": ["2", "1"], "SUMA.a": 60, "SUMA.b": 40, "P4": ["1"], "P5": "1", "P6[1]": "4", "P8[1]": None, "G.1": ["1"]}


def _marcas_c85(respuestas, definicion=None, guia=GUIA_C85, semilla=1):
    from invoke.servicios import exportacion

    d = definicion or DEFS_C34["avanzado"]
    variables, meta = exportacion._variables(d, [respuestas])
    fila = exportacion.valores(variables, meta, respuestas, d, semilla, guia=guia)
    return {k[: -len(".corregida")]: v for k, v in fila.items() if k.endswith(".corregida")}


def _apodo_con_condicion():
    import copy

    d = copy.deepcopy(DEFS_C34["avanzado"])
    s4 = d["bloques"][0]["pantallas"][3]
    next(q for q in s4["preguntas"] if q["id"] == "APODO")["mostrar_si"] = {"op": ">", "args": [{"var": "EDAD"}, 50]}
    return d


def test_r85_2_la_comparacion_es_sobre_el_valor():
    from invoke.dominio.cuestionario import misma_respuesta as igual

    assert igual("numero", "35", 35) and igual("numero", "35.0", 35) and igual("codigo", " 7 ", 7.0)
    assert not igual("numero", "36", 35)
    assert igual("multiple", ["2", "1"], ["1", "2"]) and igual("multiple", ["mvd"], "mvd")
    assert not igual("multiple", ["1"], ["1", "2"])
    assert igual("texto", " Pepe ", "Pepe") and not igual("texto", "pepe", "Pepe")
    assert igual("simple", "1", 1) and not igual("simple", "2", "1")
    assert igual("fecha", "2026-12-22", "2026-12-22") and igual("hora", "09:30", " 09:30")
    for vacio in (None, "", []):                    # borrar lo precargado es cambiarlo
        assert not igual("simple", vacio, "mvd") and igual("texto", vacio, None)


def test_r85_1_la_precarga_cambiada_sale_corregida():
    assert _marcas_c85({**ENTERA_C85, "CIUDAD": "can", "APODO": "Pepito"}) == {"CIUDAD": 1, "APODO": 1}
    assert _marcas_c85({**ENTERA_C85, "APODO": None})["APODO"] == 1, "borrarla también es corregirla"


def test_r85_1_la_precarga_confirmada_sale_no_corregida():
    assert _marcas_c85(ENTERA_C85) == {"CIUDAD": 0, "APODO": 0}
    # R85.2: reescribirla igual no es corregirla (el puesto recorta los blancos de los bordes).
    assert _marcas_c85({**ENTERA_C85, "APODO": " Pepe "}) == {"CIUDAD": 0, "APODO": 0}


def test_r85_2_un_numero_reescrito_igual_no_es_una_correccion():
    d = {"formato": 1, "bloques": [{"id": "B", "pantallas": [{"id": "S1", "preguntas": [
        {"id": "HIJOS", "tipo": "numero", "texto": "Hijos", "precargar": {"guia": "hijos"}},
        {"id": "MARCAS", "tipo": "multiple", "texto": "Marcas", "precargar": {"guia": "marca"},
         "opciones": [{"codigo": "1", "texto": "A"}, {"codigo": "2", "texto": "B"}]}]}]}]}
    # La guía numérica llega como número; el puesto guarda lo tecleado como texto.
    assert _marcas_c85({"HIJOS": "2", "MARCAS": ["1"]}, d, {"hijos": 2, "marca": "1"}) == {"HIJOS": 0, "MARCAS": 0}
    assert _marcas_c85({"HIJOS": "2.0", "MARCAS": ["1", "2"]}, d, {"hijos": 2, "marca": "1"}) == {"HIJOS": 0, "MARCAS": 1}
    assert _marcas_c85({"HIJOS": "3", "MARCAS": ["2"]}, d, {"hijos": 2, "marca": "1"}) == {"HIJOS": 1, "MARCAS": 1}


def test_r85_3_la_precarga_oculta_por_una_condicion_se_distingue():
    d = _apodo_con_condicion()
    # Oculta: ni corregida (1) ni dejada igual (0), aunque haya quedado un valor de antes.
    assert _marcas_c85({k: v for k, v in ENTERA_C85.items() if k != "APODO"}, d)["APODO"] == 2
    assert _marcas_c85({**ENTERA_C85, "APODO": "Pepe"}, d)["APODO"] == 2
    assert _marcas_c85({**ENTERA_C85, "APODO": "Otro"}, d)["APODO"] == 2
    # La misma pregunta, visible, vuelve a ser 0 o 1.
    assert _marcas_c85({**ENTERA_C85, "EDAD": 60, "APODO": "Pepe"}, d)["APODO"] == 0
    assert _marcas_c85({**ENTERA_C85, "EDAD": 60, "APODO": "Otro"}, d)["APODO"] == 1


def test_r85_3_fuera_del_recorrido_o_sin_llegar_tampoco_se_vio():
    import copy

    from invoke.dominio.cuestionario import Motor

    # Una pantalla que no está en el recorrido: S5 es solo de la rama B.
    d = copy.deepcopy(DEFS_C34["avanzado"])
    d["bloques"][0]["pantallas"][4]["preguntas"][0]["precargar"] = {"guia": "nombre"}
    a, b = (next(s for s in range(1, 50) if Motor(d, {}, s).rama == x) for x in "AB")
    assert _marcas_c85({**ENTERA_C85, "PB": "Pepe"}, d, semilla=a)["PB"] == 2
    assert _marcas_c85({**ENTERA_C85, "PB": "Pepe"}, d, semilla=b)["PB"] == 0
    # Una parcial que no llegó a la pantalla de APODO (S4): no se vio, aunque CIUDAD sí.
    assert _marcas_c85({"CIUDAD": "can", "DEPTO": "1", "LOC": "11"}) == {"CIUDAD": 1, "APODO": 2}
    # Una pantalla que el recorrido atraviesa pero que nunca se guardó (la entrevista no la mostró).
    assert _marcas_c85({k: v for k, v in ENTERA_C85.items() if k != "APODO"})["APODO"] == 2


def test_r85_sin_el_dato_en_la_guia_no_hubo_precarga_y_la_marca_queda_vacia():
    assert _marcas_c85(ENTERA_C85, guia={}) == {"CIUDAD": None, "APODO": None}
    # Pero si no se vio, sigue siendo «no se vio».
    assert _marcas_c85({"CIUDAD": "mvd", "DEPTO": "1", "LOC": "11"}, guia={}) == {"CIUDAD": None, "APODO": 2}


def test_r85_1_la_columna_va_al_lado_de_la_pregunta_con_sus_etiquetas():
    import copy

    from invoke.servicios import exportacion

    variables, meta = exportacion._variables(DEFS_C34["avanzado"])
    assert variables[variables.index("CIUDAD") + 1] == "CIUDAD.corregida"
    assert variables[variables.index("APODO") + 1] == "APODO.corregida"
    assert [v for v in variables if v.endswith(".corregida")] == ["CIUDAD.corregida", "APODO.corregida"]
    m = meta["CIUDAD.corregida"]
    assert m["etiquetas"] == {"0": "No corregida", "1": "Corregida", "2": "No se vio"}
    assert m["texto"] == "Ciudad — ¿se corrigió la precarga? (C85)" and m["faltantes"] == [2]
    # En un bloque que se repite, una marca por vuelta, que apunta a la variable de la vuelta.
    d = copy.deepcopy(DEFS_C34["avanzado"])
    p8 = d["bloques"][1]["pantallas"][2]["preguntas"][0]
    p8["precargar"] = {"guia": "nombre"}
    variables, meta = exportacion._variables(d)
    assert variables[variables.index("P8[3]") + 1] == "P8[3].corregida"
    assert meta["P8[3].corregida"]["precarga_de"] == "P8[3]" and meta["P8[3].corregida"]["texto"].endswith("— Marca C")
    assert _marcas_c85({**ENTERA_C85, "P8[1]": "Pepito"}, d)["P8[1]"] == 1
    assert _marcas_c85({**ENTERA_C85, "P8[1]": "Pepito"}, d)["P8[3]"] == 2, "la vuelta 3 no se hizo"
    usados: set[str] = set()
    assert [exportacion._nombre_spss(x, usados) for x in ("CIUDAD.corregida", "P8[3].corregida")] == ["CIUDAD_corregida", "P8_3_corregida"]
    # Lo que no se precarga no tiene marca (una tabla no se precarga ni aunque lo diga).
    tabla = {"id": "T", "tipo": "tabla", "precargar": {"guia": "x"}, "filas": [{"codigo": "1", "texto": "1"}],
             "columnas": [{"id": "a", "tipo": "numero"}]}
    assert not [v for v, _ in exportacion._columnas_pregunta({"bloques": []}, tabla, {}) if v.endswith(".corregida")]


def test_r85_una_expresion_rota_deja_la_marca_vacia_y_no_la_exportacion():
    import copy

    d = _apodo_con_condicion()
    s4 = d["bloques"][0]["pantallas"][3]
    next(q for q in s4["preguntas"] if q["id"] == "APODO")["mostrar_si"] = {"op": "no_existe", "args": []}
    marcas = _marcas_c85(copy.deepcopy(ENTERA_C85), d)
    assert marcas == {"CIUDAD": None, "APODO": None}


def test_r85_la_simulacion_exporta_la_marca_con_la_guia_de_la_entrevista():
    from invoke.servicios import simulacion

    res = {"entrevistas": [{"numero": 1, "fin": 3, "semilla": 1, "respuestas": {**ENTERA_C85, "CIUDAD": "can"}, "guia": GUIA_C85}],
           "guia": {}}
    columnas, filas, _ = simulacion.tabla(DEFS_C34["avanzado"], 1, res)
    assert "CIUDAD.corregida" in columnas and (filas[0]["CIUDAD.corregida"], filas[0]["APODO.corregida"]) == (1, 0)


def _completa_c85(esc, e, respuestas, guia_ids=()):
    """Una completa más del mismo estudio (cada una con su encuestador), con la guía del caso cargada antes."""
    from tests.test_c24_c33 import COMPLETA, CONTESTA, _caso_en_mano, _d, _llamada

    a = esc.usuario("Ana")
    c = _caso_en_mano(esc, a, e)
    for prop_id, cat_id, texto in guia_ids:
        esc.cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_texto, valor_crudo)
                           VALUES (%s, %s, %s, %s, %s)""", (c["id"], prop_id, cat_id, texto, texto or "x"))
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(esc.cur, a, _d(c, ll, codigo=CONTESTA))
    estacion.calificar_encuesta(esc.cur, a, _d(c, ll, salida="acepta"))
    estacion.guardar_respuestas(esc.cur, a, c["id"], respuestas, ll)
    estacion.terminar_encuesta(esc.cur, a, _d(c, ll, codigo=COMPLETA))
    return c


def test_r85_la_exportacion_real_usa_la_guia_de_cada_caso(cur, esc):
    import io

    from openpyxl import load_workbook

    from invoke.servicios import exportacion, propiedades

    adm = esc.usuario("Admin", roles=("administrador",))
    ciudad = propiedades.crear(cur, adm, {"clave": "ciudad", "etiqueta": "Ciudad", "tipo": "categorica", "categorias": [
        {"clave": "mvd", "etiqueta": "Montevideo"}, {"clave": "can", "etiqueta": "Canelones"}]})
    nombre = propiedades.crear(cur, adm, {"clave": "nombre", "etiqueta": "Nombre", "tipo": "texto"})
    mvd = next(x["id"] for x in ciudad["categorias"] if x["clave"] == "mvd")
    guia = ((ciudad["id"], mvd, None), (nombre["id"], None, "Pepe"))
    e = esc.estudio(cuestionario=_apodo_con_condicion(), modo_discado="preview")
    cambiada = _completa_c85(esc, e, {**ENTERA_C85, "CIUDAD": "can", "EDAD": 60, "APODO": "Pepe"}, guia)
    oculta = _completa_c85(esc, e, {**ENTERA_C85, "APODO": "Juan"}, guia)
    sin_guia = _completa_c85(esc, e, {**ENTERA_C85, "EDAD": 60})
    columnas, filas, meta = exportacion.datos(cur, e["id"])
    marca = {f["caso_id"]: (f["CIUDAD.corregida"], f["APODO.corregida"]) for f in filas}
    assert marca[cambiada["id"]] == (1, 0)          # cambió la ciudad, confirmó el apodo
    assert marca[oculta["id"]] == (0, 2)            # dejó la ciudad; el apodo quedó oculto (EDAD 40)
    assert marca[sin_guia["id"]] == (None, None)    # sin dato en la guía no hubo precarga
    assert columnas.index("CIUDAD.corregida") == columnas.index("CIUDAD") + 1
    # Excel: la hoja diccionario explica los tres estados.
    libro = load_workbook(io.BytesIO(exportacion.exportar(cur, e["id"], "xlsx")[0]))
    dic = [r for r in libro["diccionario"].iter_rows(values_only=True) if r[0] == "CIUDAD.corregida"]
    assert [(r[2], r[3]) for r in dic] == [("0", "No corregida"), ("1", "Corregida"), ("2", "No se vio")]
    # SPSS: numérica, con etiquetas, y el 2 declarado perdido (la media es la tasa de corrección).
    import os
    import tempfile

    import pyreadstat

    sav = exportacion.exportar(cur, e["id"], "sav")[0]
    with tempfile.TemporaryDirectory() as dd:
        ruta = os.path.join(dd, "x.sav")
        with open(ruta, "wb") as fh:
            fh.write(sav)
        df, m = pyreadstat.read_sav(ruta, user_missing=True)
    assert m.variable_value_labels["APODO_corregida"] == {0.0: "No corregida", 1.0: "Corregida", 2.0: "No se vio"}
    assert m.missing_ranges["APODO_corregida"] == [{"lo": 2.0, "hi": 2.0}]
    assert sorted(df["APODO_corregida"].dropna().tolist()) == [0.0, 2.0]


def test_r85_conservar_recorre_con_la_guia_del_caso(cur, esc):
    """De paso (C52): la columna fuera_de_recorrido rehace el recorrido con la guía del caso, como el
    puesto; antes la ignoraba y marcaba como fuera lo que una condición de guía había mostrado."""
    import copy

    from invoke.servicios import exportacion, propiedades

    adm = esc.usuario("Admin", roles=("administrador",))
    nombre = propiedades.crear(cur, adm, {"clave": "nombre", "etiqueta": "Nombre", "tipo": "texto"})
    d = copy.deepcopy(DEFS_C34["avanzado"])
    d["fuera_de_recorrido"] = "conservar"
    d["bloques"][0]["pantallas"][4]["mostrar_si"] = {"op": "==", "args": [{"guia": "nombre"}, "Pepe"]}
    e = esc.estudio(cuestionario=d, modo_discado="preview")
    c = _completa_c85(esc, e, {**ENTERA_C85, "PB": "comentario"}, ((nombre["id"], None, "Pepe"),))
    fila = next(f for f in exportacion.datos(cur, e["id"])[1] if f["caso_id"] == c["id"])
    assert fila["PB"] == "comentario" and fila["fuera_de_recorrido"] is None
