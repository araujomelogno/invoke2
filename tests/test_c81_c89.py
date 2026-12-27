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


def test_r81_2_un_pie_con_caracteres_de_control_se_rechaza_y_el_docx_sigue_saliendo(conn, esc, monkeypatch):
    """El pie termina en el XML del Word, que no admite caracteres de control: si la base lo aceptara, ningún
    .docx de ningún cuestionario saldría (500) hasta que alguien cambiara el pie. Se rechaza con un 400 y la
    plantilla vigente sigue siendo la anterior, con la que el .docx sale."""
    from invoke.servicios import documento, plantilla_documento

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    adm, publicada, _ = _cuestionarios(esc)
    st, _r = _pedir("PUT", "/api/plantilla-documento", adm.uid, {"logo": _b64(LOGO), "pie": "Equipos Consultores"})
    assert st == 200
    for pie in ("Equipos\u000cConsultores", "Equipos\u0001Consultores", "Equipos\tConsultores", "Equipos\u0085Consultores",
                "Equipos\x1fConsultores", "Equipos\uffffConsultores"):
        st, r = _pedir("PUT", "/api/plantilla-documento", adm.uid, {"pie": pie})
        assert st == 400 and "sin caracteres de control" in r["error"], repr(pie)
    with conn.cursor() as cur:
        assert plantilla_documento.vigente(cur)["pie"] == "Equipos Consultores"
        w, _zipm = _docx(documento.documento(cur, publicada, "docx")[0])
    assert _pies(w) == ["Equipos Consultores"] * len(w.sections)
    # Los que sí sirven: tildes, eñes, el punto medio y el NBSP.
    st, r = _pedir("PUT", "/api/plantilla-documento", adm.uid, {"pie": "Equipos Consultores · Montevideo\u00a0— Año"})
    assert st == 200 and r["pie"] == "Equipos Consultores · Montevideo\u00a0— Año"
    with conn.cursor() as cur:
        w, _zipm = _docx(documento.documento(cur, publicada, "docx")[0])
    assert _pies(w) == ["Equipos Consultores · Montevideo\u00a0— Año"] * len(w.sections)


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
    malos = [dict(pie=""), dict(pie="   "), dict(pie="a\nb"), dict(pie="a\rb"), dict(pie="a\x0cb"),
             dict(pie="a\x7fb"), dict(pie="a\ufffeb"), dict(pie="x" * 201), dict(color="red"),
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


# ─────────────── C84: rotar órdenes y exportar el orden mostrado (R42.5, R42.6 → R84.1 a R84.5) ───────────────
# «Aleatorizar» (true) es el modo de siempre; «Rotar» ("rotar") es el nuevo (P-C84). El ordinal de rotación del
# caso lo fija la base en su primer encuesta_iniciada (0041). Los dos motores se prueban además con la batería
# compartida: definición `rotar` de definiciones_c34_c53.json, casos «C84: …» de motor_c34_c53.json, la lista
# `rotar` de cuestionario.json y la corrida «C84: …» de simulacion.json.

from invoke.dominio import cuestionario as cq_c84  # noqa: E402

DEF_ROTAR = DEFS_C34["rotar"]
_ROTAR_COMPLETA = {"N": 2, "P1": "1", "P2": "1", "G.a": "1", "G.b": "2", "G.c": "1", "G.z": "2", "V[1]": 1, "V[2]": 2}


def _cuatro_opciones(modo):
    return {"formato": 1, "id": "c84", "nombre": "C84", "bloques": [{"id": "B1", "pantallas": [{"id": "S1", "preguntas": [
        {"id": "P1", "tipo": "simple", "texto": "¿Cuál prefiere?", "aleatorizar_opciones": modo,
         "opciones": [{"codigo": c, "texto": f"Opción {c}"} for c in "1234"] + [{"codigo": "99", "texto": "Ns/Nc", "fija": True}]}]}]}]}


def test_r84_1_criterio_cien_simuladas_cada_opcion_sale_primera_25_veces():
    """Criterio 1: con «Rotar» y cien casos simulados, el reparto de la primera opción es parejo por
    construcción (25 y 25 y 25 y 25), y la fija sigue última."""
    from invoke.dominio.simulador import simular
    from invoke.servicios import simulacion

    d = _cuatro_opciones("rotar")
    assert cq_c84.validar_definicion(d) == []
    res = simular(d, 100, 2026)
    primeras, ultimas = {}, set()
    for e in res["entrevistas"]:
        ops = [o["codigo"] for o in cq_c84.Motor(d, {}, e["semilla"], rotacion=e["rotacion"]).opciones(d["bloques"][0]["pantallas"][0]["preguntas"][0], {})]
        primeras[ops[0]] = primeras.get(ops[0], 0) + 1
        ultimas.add(ops[-1])
    assert primeras == {"1": 25, "2": 25, "3": 25, "4": 25} and ultimas == {"99"}
    # Lo mismo leído de la exportación simulada (R84.4): la columna del orden mostrado.
    columnas, filas, _ = simulacion.tabla(d, 1, res)
    assert "_ORDEN_OPCIONES_P1" in columnas
    conteo = {}
    for f in filas:
        primera = f["_ORDEN_OPCIONES_P1"].split(",")[0]
        conteo[primera] = conteo.get(primera, 0) + 1
        assert f["_ORDEN_OPCIONES_P1"].endswith(",99")
    assert conteo == {"1": 25, "2": 25, "3": 25, "4": 25}
    # «Aleatorizar» no lo garantiza: con la misma corrida, el reparto queda desparejo.
    al_azar = _cuatro_opciones(True)
    cuenta = {}
    for e in simular(al_azar, 100, 2026)["entrevistas"]:
        p = cq_c84.Motor(al_azar, {}, e["semilla"], rotacion=e["rotacion"]).opciones(al_azar["bloques"][0]["pantallas"][0]["preguntas"][0], {})[0]["codigo"]
        cuenta[p] = cuenta.get(p, 0) + 1
    assert sorted(cuenta.values()) != [25, 25, 25, 25]


def test_r84_1_rotar_es_un_corrimiento_ciclico_con_las_fijas_quietas():
    fija = lambda x: x in ("F", "G")  # noqa: E731
    items = ["a", "F", "b", "c", "G"]
    assert [cq_c84.rotar(items, k, fija) for k in range(4)] == [
        ["a", "F", "b", "c", "G"], ["b", "F", "c", "a", "G"], ["c", "F", "a", "b", "G"], ["a", "F", "b", "c", "G"]]
    assert cq_c84.rotar(["x"], 5) == ["x"] and cq_c84.rotar([], 3) == []
    assert cq_c84.rotar(list("abc"), -1) == list("cab") == cq_c84.rotar(list("abc"), 2)


def test_r84_1_cada_elemento_rota_parejo_en_n_casos_seguidos():
    """Bloques, pantallas, vueltas, preguntas, opciones y filas: con n ítems, n casos seguidos ven n
    órdenes distintos y cada ítem sale primero exactamente una vez."""
    r = {"N": 3}
    vistos = {k: [] for k in ("bloques", "pantallas", "vueltas", "preguntas", "opciones", "filas")}
    for k in range(3):
        m = cq_c84.Motor(DEF_ROTAR, {}, 99, rotacion=k)
        vistos["bloques"].append([b for b in m.orden_bloques if b in ("R1", "R2", "R3")])
        vistos["pantallas"].append(m.pantallas_de("R1"))
        vistos["vueltas"].append([v["codigo"] for v in m.vueltas(DEF_ROTAR["bloques"][4], r)])
        vistos["preguntas"].append([q["id"] for q in m.preguntas("T4", r)])
        vistos["filas"].append([f["codigo"] for f in m.filas(m.preguntas("T5", r)[0], r)])
    for k in range(4):
        m = cq_c84.Motor(DEF_ROTAR, {}, 99, rotacion=k)
        vistos["opciones"].append([o["codigo"] for o in m.opciones(m.preguntas("T0", r)[1], r)])
    for que, ordenes in vistos.items():
        assert len({tuple(o) for o in ordenes}) == len(ordenes), que           # n órdenes distintos
        movibles = [x for x in ordenes[0] if x not in ("99", "z")]
        assert sorted(o[0] for o in ordenes) == sorted(movibles), que          # cada uno, primero una vez
    assert {tuple(o[-1:]) for o in vistos["opciones"]} == {("99",)} and {o[-1] for o in vistos["filas"]} == {"z"}


def test_r84_2_el_modo_se_elige_por_elemento():
    """Las opciones de P1 rotan y las de P2 siguen al azar con la semilla del caso, igual que antes de C84."""
    for k, semilla in ((0, 7), (1, 7), (2, 12345)):
        m = cq_c84.Motor(DEF_ROTAR, {}, semilla, rotacion=k)
        p1, p2 = m.preguntas("T0", {})[1:3]
        assert [o["codigo"] for o in m.opciones(p1, {})] == cq_c84.rotar(["1", "2", "3", "4", "99"], k, lambda c: c == "99")
        assert [o["codigo"] for o in m.opciones(p2, {})] == cq_c84.barajar(["1", "2", "3", "4"], semilla, "P2:opciones")
    # Sin ordinal (el link de prueba, la previa del editor) la semilla hace de índice.
    m = cq_c84.Motor(DEF_ROTAR, {}, 6)
    assert [o["codigo"] for o in m.opciones(m.preguntas("T0", {})[1], {})] == ["3", "4", "1", "2", "99"]


def _aceptar_c84(esc, a, e, caso=None):
    from tests.test_c24_c33 import CONTESTA, _caso_en_mano, _d, _llamada

    c = caso or _caso_en_mano(esc, a, e)
    if caso is not None:
        db.evento(esc.cur, "caso_asignado", caso_id=c["id"], participante_id=a.participante_id)
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(esc.cur, a, _d(c, ll, codigo=CONTESTA))
    r = estacion.calificar_encuesta(esc.cur, a, _d(c, ll, salida="acepta"))
    return c, ll, r["intento"]


def _rotaciones(cur, caso_id):
    return [x["datos"].get("rotacion") for x in db.todos(
        cur, "SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'encuesta_iniciada' ORDER BY id", (caso_id,))]


def test_r84_3_la_rotacion_la_asigna_la_base(cur, esc):
    e = esc.estudio(cuestionario=DEF_ROTAR, modo_discado="preview")
    otro = esc.estudio(cuestionario=DEF_ROTAR, modo_discado="preview")
    a, b = esc.usuario("Ana"), esc.usuario("Beto")
    ordinales = [_aceptar_c84(esc, x, e)[2]["rotacion"] for x in (a, b, esc.usuario("Caro"))]
    assert ordinales == [0, 1, 2]
    assert _aceptar_c84(esc, esc.usuario("Dani"), otro)[2]["rotacion"] == 0        # cada estudio cuenta desde 0
    # Lo que mande la aplicación no cuenta: la base pisa datos.rotacion.
    from tests.test_c24_c33 import CONTESTA, _caso_en_mano, _llamada

    u = esc.usuario("Eva")
    c = _caso_en_mano(esc, u, e)
    ll = _llamada(esc, u, c)
    estacion.calificar_llamada(cur, u, {"caso_id": c["id"], "llamada_id": ll, "codigo": CONTESTA})
    db.evento(cur, "encuesta_iniciada", caso_id=c["id"], participante_id=u.participante_id, llamada_id=ll, datos={"rotacion": 99})
    assert _rotaciones(cur, c["id"]) == [3]


def test_r84_3_criterio_el_mismo_caso_ve_el_mismo_orden_al_reabrirlo(cur, esc):
    """Criterio 2: se acepta, se agenda, se vuelve a entregar y se acepta en otra llamada: el ordinal es el
    mismo, estado_intento lo devuelve igual y el motor arma las mismas pantallas."""
    from tests.test_c24_c33 import _d, _t

    e = esc.estudio(cuestionario=DEF_ROTAR, modo_discado="preview")
    _aceptar_c84(esc, esc.usuario("Primera"), e)                                  # otro caso toma el 0
    a = esc.usuario("Ana")
    c, ll, it1 = _aceptar_c84(esc, a, e)
    assert it1["rotacion"] == 1
    m1 = cq_c84.Motor(DEF_ROTAR, {}, c["id"], rotacion=it1["rotacion"])
    pantallas1 = [m1.describir_pantalla(pid, _ROTAR_COMPLETA) for pid in m1.recorrer(_ROTAR_COMPLETA)["visitadas"]]
    estacion.agendar(cur, a, _d(c, ll, agenda={"desde": _t(cur, 60).isoformat(), "hasta": _t(cur, 120).isoformat(),
                                                 "preservar_encuestador": True, "clase": "soft"}))
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll, participante_id=a.participante_id, datos={"causa": 16})
    _aceptar_c84(esc, esc.usuario("Otra"), e)                                     # mientras tanto, otro caso toma el 2
    c2, ll2, it2 = _aceptar_c84(esc, a, e, caso=c)
    assert ll2 != ll and it2["rotacion"] == 1 and _rotaciones(cur, c["id"]) == [1, 1]
    assert estacion.estado_intento(cur, a.participante_id, c["id"], ll2)["rotacion"] == 1
    m2 = cq_c84.Motor(DEF_ROTAR, {}, c2["id"], rotacion=it2["rotacion"])
    assert m2.secuencia == m1.secuencia and m2.orden_bloques == ["R0", "R2", "R3", "R1", "R4"]
    assert [m2.describir_pantalla(pid, _ROTAR_COMPLETA) for pid in m2.recorrer(_ROTAR_COMPLETA)["visitadas"]] == pantallas1


def _corta(modo="rotar"):
    """Dos pantallas que rotan y terminan la entrevista: el caso con ordinal par contesta QA, el impar QB."""
    return {"formato": 1, "id": "c84corta", "nombre": "C84", "bloques": [{"id": "B1", "aleatorizar": modo, "pantallas": [
        {"id": "SA", "preguntas": [{"id": "QA", "tipo": "texto", "texto": "A"}], "siguiente": [{"fin": 3}]},
        {"id": "SB", "preguntas": [{"id": "QB", "tipo": "texto", "texto": "B"}], "siguiente": [{"fin": 3}]}]}]}


def test_r84_5_el_servidor_acepta_la_completa_con_pantallas_rotadas(cur, esc):
    """R84.5: el servidor rehace el recorrido con el mismo ordinal que el puesto. Con otro ordinal pediría
    QA, que este caso nunca vio, y rechazaría una completa válida."""
    from tests.test_c24_c33 import COMPLETA, _d

    d = _corta()
    e = esc.estudio(cuestionario=d, modo_discado="preview")
    a = esc.usuario("Ana")
    c0, ll0, it0 = _aceptar_c84(esc, a, e)
    estacion.guardar_respuestas(cur, a, c0["id"], {"QA": "a"}, ll0)
    estacion.terminar_encuesta(cur, a, _d(c0, ll0, codigo=COMPLETA))
    b = esc.usuario("Beto")
    c1, ll1, it1 = _aceptar_c84(esc, b, e)
    assert (it0["rotacion"], it1["rotacion"]) == (0, 1)
    puesto = cq_c84.Motor(d, {}, c1["id"], rotacion=it1["rotacion"])
    assert puesto.primera({}).pantalla == "SB"
    assert cq_c84.Motor(d, {}, c1["id"], rotacion=0).recorrer({"QB": "b"})["errores"]     # otro ordinal: incompleta
    estacion.guardar_respuestas(cur, b, c1["id"], {"QB": "b"}, ll1)
    estacion.terminar_encuesta(cur, b, _d(c1, ll1, codigo=COMPLETA))
    assert db.uno(cur, "SELECT datos FROM invoke.evento WHERE caso_id = %s AND tipo = 'disposicion_encuesta'",
                  (c1["id"],))["datos"]["codigo"] == COMPLETA


def test_r84_4_criterio_la_exportacion_trae_el_orden_mostrado(cur, esc):
    """Criterio 3: una variable por elemento aleatorizado, en los dos modos, con el orden que vio el caso
    (el del motor con el ordinal de su encuesta_iniciada). CSV, Excel y SPSS."""
    import io
    import os
    import tempfile

    import pyreadstat
    from openpyxl import load_workbook

    from invoke.servicios import exportacion
    from tests.test_c24_c33 import COMPLETA, _d

    e = esc.estudio(cuestionario=DEF_ROTAR, modo_discado="preview")
    casos = []
    for nombre in ("Ana", "Beto", "Caro"):
        u = esc.usuario(nombre)
        c, ll, it = _aceptar_c84(esc, u, e)
        estacion.guardar_respuestas(cur, u, c["id"], _ROTAR_COMPLETA, ll)
        estacion.terminar_encuesta(cur, u, _d(c, ll, codigo=COMPLETA))
        casos.append((c, it["rotacion"]))
    columnas, filas, meta = exportacion.datos(cur, e["id"])
    orden = [v for v in columnas if v.startswith("_ORDEN_")]
    assert orden == ["_ORDEN_BLOQUES_R1", "_ORDEN_OPCIONES_P1", "_ORDEN_OPCIONES_P2", "_ORDEN_PANTALLAS_R1",
                     "_ORDEN_PREGUNTAS_T4", "_ORDEN_FILAS_G", "_ORDEN_PANTALLAS_R4", "_ORDEN_VUELTAS_R4"]
    assert "rotar" in meta["_ORDEN_OPCIONES_P1"]["texto"] and "aleatorizar" in meta["_ORDEN_OPCIONES_P2"]["texto"]
    por_caso = {f["caso_id"]: f for f in filas}
    for c, k in casos:
        m = cq_c84.Motor(DEF_ROTAR, {}, c["id"], rotacion=k)
        q = {x["id"]: x for x in m.preguntas("T0", _ROTAR_COMPLETA)}
        f = por_caso[c["id"]]
        assert f["_ORDEN_OPCIONES_P1"] == ",".join(o["codigo"] for o in m.opciones(q["P1"], _ROTAR_COMPLETA))
        assert f["_ORDEN_OPCIONES_P2"] == ",".join(o["codigo"] for o in m.opciones(q["P2"], _ROTAR_COMPLETA))
        assert f["_ORDEN_BLOQUES_R1"] == ",".join(b for b in m.orden_bloques if b in ("R1", "R2", "R3"))
        assert f["_ORDEN_PANTALLAS_R1"] == ",".join(m.pantallas_de("R1"))
        assert f["_ORDEN_PREGUNTAS_T4"] == ",".join(x["id"] for x in m.preguntas("T4", _ROTAR_COMPLETA))
        assert f["_ORDEN_FILAS_G"] == ",".join(x["codigo"] for x in m.filas(m.preguntas("T5", _ROTAR_COMPLETA)[0], _ROTAR_COMPLETA))
        assert f["_ORDEN_VUELTAS_R4"] == ",".join(v["codigo"] for v in m.vueltas(DEF_ROTAR["bloques"][4], _ROTAR_COMPLETA))
    assert [por_caso[c["id"]]["_ORDEN_OPCIONES_P1"] for c, _ in casos] == ["1,2,3,4,99", "2,3,4,1,99", "3,4,1,2,99"]
    assert [por_caso[c["id"]]["_ORDEN_VUELTAS_R4"] for c, _ in casos] == ["1,2", "2,1", "1,2"]
    # CSV: el orden como texto, igual que una múltiple.
    assert "_ORDEN_OPCIONES_P1" in exportacion.exportar(cur, e["id"], "csv")[0].decode("utf-8-sig").splitlines()[0]
    # Excel: en el diccionario, con su texto.
    libro = load_workbook(io.BytesIO(exportacion.exportar(cur, e["id"], "xlsx")[0]))
    assert any(r[0] == "_ORDEN_FILAS_G" and "filas de G" in r[1] for r in libro["diccionario"].iter_rows(values_only=True))
    # SPSS: V_ORDEN_…, de texto.
    with tempfile.TemporaryDirectory() as dd:
        ruta = os.path.join(dd, "x.sav")
        with open(ruta, "wb") as fh:
            fh.write(exportacion.exportar(cur, e["id"], "sav")[0])
        df, m = pyreadstat.read_sav(ruta)
    assert "V_ORDEN_OPCIONES_P1" in df.columns and sorted(df["V_ORDEN_OPCIONES_P1"]) == ["1,2,3,4,99", "2,3,4,1,99", "3,4,1,2,99"]


def test_r84_4_una_columna_por_vuelta_y_vacia_si_no_se_mostro():
    from invoke.servicios import exportacion

    d = {"formato": 1, "id": "c84v", "nombre": "C84", "bloques": [
        {"id": "B1", "pantallas": [{"id": "S1", "preguntas": [
            {"id": "F", "tipo": "simple", "texto": "¿Sigue?", "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}],
            "siguiente": [{"si": {"op": "==", "args": [{"var": "F"}, "2"]}, "fin": 3}]}]},
        {"id": "B2", "repetir": {"veces": 2}, "pantallas": [{"id": "S2", "preguntas": [
            {"id": "P", "tipo": "simple", "texto": "Elija", "aleatorizar_opciones": "rotar",
             "opciones": [{"codigo": c, "texto": c} for c in "abc"]}]}]}]}
    assert cq_c84.validar_definicion(d) == []
    variables, meta = exportacion._variables(d)
    assert [v for v in variables if v.startswith("_ORDEN")] == ["_ORDEN_OPCIONES_P[1]", "_ORDEN_OPCIONES_P[2]"]
    assert exportacion._nombre_spss("_ORDEN_OPCIONES_P[2]", set()) == "V_ORDEN_OPCIONES_P_2"
    sigue = exportacion.valores(variables, meta, {"F": "1", "P[1]": "a", "P[2]": "b"}, d, 1, rotacion=1)
    assert (sigue["_ORDEN_OPCIONES_P[1]"], sigue["_ORDEN_OPCIONES_P[2]"]) == ("b,c,a", "b,c,a")
    corta = exportacion.valores(variables, meta, {"F": "2"}, d, 1, rotacion=1)
    assert (corta["_ORDEN_OPCIONES_P[1]"], corta["_ORDEN_OPCIONES_P[2]"]) == (None, None)


def test_r84_4_el_orden_de_preguntas_no_cuenta_las_formulas():
    """R84.4: la variable trae el orden que vio el encuestador. El puesto no muestra una fórmula, así que no
    ocupa un lugar: con A, F (fórmula), B2 y C al azar, la posición de A es la de la pantalla sin F."""
    from invoke.servicios import exportacion

    d = {"formato": 1, "id": "c84f", "nombre": "C84", "bloques": [{"id": "B1", "pantallas": [
        {"id": "S1", "aleatorizar": True, "preguntas": [
            {"id": "A", "tipo": "texto", "texto": "A"},
            {"id": "F", "tipo": "formula", "expresion": {"op": "+", "args": [1, 1]}},
            {"id": "B2", "tipo": "texto", "texto": "B"},
            {"id": "C", "tipo": "texto", "texto": "C"}]}]}]}
    assert cq_c84.validar_definicion(d) == []
    variables, meta = exportacion._variables(d)
    assert "_ORDEN_PREGUNTAS_S1" in variables
    r = {"A": "a", "B2": "b", "C": "c"}
    vistos = set()
    for semilla in range(1, 9):
        orden = exportacion.valores(variables, meta, r, d, semilla)["_ORDEN_PREGUNTAS_S1"]
        motor = [q["id"] for q in cq_c84.Motor(d, {}, semilla).preguntas("S1", r)]
        assert orden == ",".join(x for x in motor if x != "F")
        vistos.add(orden)
    assert len(vistos) > 1


def test_r84_4_sin_aleatorizados_no_hay_columnas_de_orden():
    from invoke.servicios import exportacion

    variables, _ = exportacion._variables(DEFS_C34["total_columna"])
    assert not [v for v in variables if v.startswith("_ORDEN")]
    # Un k de n también es un orden mostrado (cuáles y en qué orden), aunque no se aleatorice.
    variables, meta = exportacion._variables(DEFS_C34["azar"])
    assert "_ORDEN_OPCIONES_Q" in variables and "2 al azar" not in meta["_ORDEN_OPCIONES_Q"]["texto"]
    assert "_ORDEN_PANTALLAS_X3" in variables and "1 al azar" in meta["_ORDEN_PANTALLAS_X3"]["texto"]


def test_r84_4_la_simulacion_exporta_el_orden_de_cada_entrevista():
    from invoke.dominio.simulador import simular
    from invoke.servicios import simulacion

    res = simular(DEF_ROTAR, 12, 3)
    assert [e["rotacion"] for e in res["entrevistas"]] == list(range(12))
    columnas, filas, _ = simulacion.tabla(DEF_ROTAR, 1, res)
    assert [f["_ORDEN_PREGUNTAS_T4"] for f in filas] == ["Q1,Q2,Q3", "Q2,Q3,Q1", "Q3,Q1,Q2"] * 4


def test_r84_validar_rotar_bloques():
    import copy

    d = copy.deepcopy(DEF_ROTAR)
    d["rotar_bloques"] = [["R1", "R9"]]
    assert "rotar_bloques: el bloque R9 no existe" in cq_c84.validar_definicion(d)
    d["rotar_bloques"] = [["R1", "R2"]]
    d["aleatorizar_bloques"] = [["R2", "R3"]]
    assert "rotar_bloques: el bloque R2 está en más de un grupo" in cq_c84.validar_definicion(d)
    d["aleatorizar_bloques"] = [["R3", "R4"]]
    assert cq_c84.validar_definicion(d) == []


def test_r84_esquema_acepta_rotar_y_rechaza_otro_texto():
    import copy

    from invoke.servicios import desde_word

    d = copy.deepcopy(DEF_ROTAR)
    assert cq_c84.validar_definicion(d) == []
    d["bloques"][0]["pantallas"][0]["preguntas"][1]["aleatorizar_opciones"] = "ciclico"
    assert any("aleatorizar_opciones" in x for x in cq_c84.validar_definicion(d))
    # El importador de Word sigue armando su esquema, con el modo nuevo, y sabe que «ROTAR» viejo es aleatorizar.
    assert "rotar" in json.dumps(desde_word.esquema_de_salida())
    assert "aleatorizar_opciones\": true" in desde_word.INSTRUCCIONES


def test_r84_documento_dice_que_rotan():
    from invoke.servicios import documento

    texto = documento.a_html(documento.armar_definicion(DEF_ROTAR, []),
                             {"codigo": "X", "estudio": "X", "version": 1, "definicion": DEF_ROTAR}).decode()
    assert "Los bloques R1, R2, R3 rotan entre sí de un caso al siguiente." in texto
    assert "Sus pantallas rotan de un caso al siguiente." in texto
    assert "Sus preguntas rotan de un caso al siguiente." in texto
    assert "Las opciones rotan de un caso al siguiente (las fijas quedan en su lugar)." in texto
    assert "Las opciones se muestran en orden al azar (las fijas quedan en su lugar)." in texto   # P2 sigue al azar
    assert "Las filas rotan de un caso al siguiente" in texto


def test_r84_avisa_si_rota_una_lista_que_cambia_segun_el_caso():
    import copy

    d = copy.deepcopy(DEFS_C34["avanzado"])
    for b in d["bloques"]:
        for p in b["pantallas"]:
            for q in p["preguntas"]:
                if "opciones_desde" in q:
                    q["aleatorizar_opciones"] = "rotar"
                    qid = q["id"]
    assert any(a.startswith(f"{qid}: rota una lista que cambia según el caso (opciones_desde") for a in cq_c84.avisos_definicion(d))
    assert not any("rota una lista" in a for a in cq_c84.avisos_definicion(DEF_ROTAR))


# ─────────────── C83: duración estimada y avisos de fatiga (R40.5 → R83.1 a R83.5) ───────────────
# El cálculo de los segundos, el ajuste sin volver a simular y el aviso de más de 20 minutos están en
# web/js/duracion-simulada.js (tests/js/c81_c89.test.mjs). Acá: lo que el simulador gemelo cuenta por
# recorrido (la batería compartida, corrida «C83: duración y fatiga» de tests/compartidos/simulacion.json,
# definición `duracion` de tests/compartidos/definiciones_c58.json, prueba que JS cuenta lo mismo) y la
# duración real de la versión publicada, que sale de eventos.
from invoke.dominio import simulador as sim_c83  # noqa: E402

DEFS_C58 = json.loads((RAIZ / "tests" / "compartidos" / "definiciones_c58.json").read_text())
DEF_DURACION = DEFS_C58["duracion"]


def test_r83_la_definicion_de_la_bateria_es_valida():
    from invoke.dominio.cuestionario import validar_definicion

    assert validar_definicion(DEF_DURACION) == []


def test_r83_1_cada_recorrido_lleva_palabras_y_respuestas():
    res = sim_c83.simular(DEF_DURACION, 40, 11)
    for e in res["entrevistas"]:
        d = e["duracion"]
        assert d["palabras"] > 0 and d["respuestas"] >= 1
    # lectura suma, por pantalla, lo mismo que las entrevistas
    assert sum(x["palabras"] for x in res["lectura"].values()) == sum(e["duracion"]["palabras"] for e in res["entrevistas"])
    assert sum(x["respuestas"] for x in res["lectura"].values()) == sum(e["duracion"]["respuestas"] for e in res["entrevistas"])
    assert res["lectura"]["S1"]["visitas"] == 40


def _una_pantalla(*preguntas, texto=None, ayuda=None):
    p = {"id": "S1", "preguntas": list(preguntas), "siguiente": [{"fin": 3}]}
    if texto is not None:
        p["texto"] = texto
    if ayuda is not None:
        p["ayuda"] = ayuda
    return {"formato": 1, "id": "c83", "nombre": "C83", "bloques": [{"id": "B1", "pantallas": [p]}]}


def _lectura(d, r=None, guia_textos=None):
    m = sim_c83.Motor(d, {}, 1, guia_textos or {})
    qs = [q for q in m.preguntas("S1", r or {}) if q["tipo"] != "formula"]
    return sim_c83._lectura(m, "S1", qs, r or {})


def test_r83_2_cuenta_speech_pregunta_y_opciones_y_no_la_ayuda():
    """R83.2: «las palabras que lee el encuestador». El speech cuenta sin las marcas y con {guia.x} reemplazado;
    la ayuda (de la pantalla y de la pregunta) no se lee; las opciones de una simple con buscador tampoco."""
    sino = [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]
    d = _una_pantalla({"id": "P", "tipo": "simple", "texto": "¿Le **gusta**?", "ayuda": "NO LEER: siete palabras de ayuda acá",
                       "opciones": sino},
                      texto="**Hola** {guia.nombre}, buenas tardes.", ayuda="Instrucción que no se lee")
    assert _lectura(d, guia_textos={"nombre": "Ana María"}) == (5 + 2 + 2, 1)     # Hola Ana María, buenas tardes. + ¿Le gusta? + Sí No
    # La simple de 35 opciones usa el buscador (C48): las opciones no se leen. Con buscar: false, sí.
    muchas = [{"codigo": str(i), "texto": f"Lugar {i}"} for i in range(35)]
    assert _lectura(_una_pantalla({"id": "L", "tipo": "simple", "texto": "¿Dónde?", "opciones": muchas})) == (1, 1)
    assert _lectura(_una_pantalla({"id": "L", "tipo": "simple", "texto": "¿Dónde?", "buscar": False, "opciones": muchas})) == (1 + 70, 1)
    assert _lectura(_una_pantalla({"id": "L", "tipo": "simple", "texto": "¿Dónde?", "buscar": True, "opciones": sino})) == (1, 1)
    # La múltiple y el ranking leen sus opciones.
    assert _lectura(_una_pantalla({"id": "M", "tipo": "multiple", "texto": "¿Cuáles?", "opciones": muchas[:3]})) == (1 + 6, 1)


def test_r83_2_grilla_suma_y_tabla_cuentan_respuestas_por_fila_y_celda():
    filas = [{"codigo": c, "texto": f"Fila {c}"} for c in "abc"]
    g = {"id": "G", "tipo": "grilla", "texto": "Para cada fila", "tipo_celda": "simple", "filas": filas,
         "opciones": [{"codigo": "1", "texto": "Muy bien"}, {"codigo": "2", "texto": "Mal"}]}
    assert _lectura(_una_pantalla(g)) == (3 + 6 + 3, 3)                          # filas + escala una vez; una respuesta por fila
    s = {"id": "SU", "tipo": "suma", "texto": "Reparta cien", "total": 100, "filas": filas}
    assert _lectura(_una_pantalla(s)) == (2 + 6, 3)
    t = {"id": "T", "tipo": "tabla", "texto": "Integrantes", "filas": filas[:2],
         "columnas": [{"id": "edad", "texto": "Edad", "tipo": "numero", "minimo": 0, "maximo": 99},
                      {"id": "nom", "texto": "Nombre de pila", "tipo": "texto"}]}
    assert _lectura(_una_pantalla(t)) == (1 + 4 + 4, 4)                          # filas por columnas
    f = {"id": "F", "tipo": "formula", "expresion": {"op": "+", "args": [1, 1]}}
    assert _lectura(_una_pantalla(f, {"id": "N", "tipo": "numero", "texto": "¿Cuántos años tiene?"})) == (3, 1)


def test_r83_4_grilla_de_doce_filas_avisa_y_la_nombra():
    """Criterio 3: la grilla de doce filas aparece en fatiga con su nombre y su pantalla; la de diez no."""
    res = sim_c83.simular(DEF_DURACION, 20, 3)
    grillas = res["fatiga"]["grillas"]
    assert [(g["pregunta"], g["pantalla"], g["filas"], g["veces"]) for g in grillas] == [("G12", "S2", 12, 20)]
    assert not any(g["pregunta"] == "G10" for g in grillas)


def test_r83_4_mas_de_tres_abiertas_seguidas():
    """A1 a A4 están en dos pantallas, con una fórmula en el medio: avisan, desde A1 hasta A4, solo en las
    entrevistas que pasan por ellas (P2 = 1). Tres abiertas después de una numero no avisan."""
    res = sim_c83.simular(DEF_DURACION, 30, 5)
    (a,) = res["fatiga"]["abiertas"]
    trabajan = sum(1 for e in res["entrevistas"] if e["respuestas"].get("P2") == "1")
    assert (a["pantalla"], a["desde"], a["hasta"], a["preguntas"], a["veces"]) == ("S4", "A1", "A4", 4, trabajan)
    assert 0 < trabajan < 30


def test_r83_4_una_racha_que_corta_un_bloqueo_tambien_avisa():
    texto = [{"id": f"T{i}", "tipo": "texto", "texto": f"Abierta {i}"} for i in range(4)]
    d = {"formato": 1, "id": "c83b", "nombre": "C83", "bloques": [{"id": "B1", "pantallas": [
        {"id": "S1", "preguntas": texto},
        {"id": "S2", "preguntas": [{"id": "X", "tipo": "texto", "texto": "Traba", "no_simular": True}], "siguiente": [{"fin": 3}]}]}]}
    res = sim_c83.simular(d, 10, 1)
    assert res["sin_fin"] == 10 and res["bloqueos"]
    assert [(a["desde"], a["hasta"], a["veces"]) for a in res["fatiga"]["abiertas"]] == [("T0", "T3", 10)]


# ── R83.5: la duración real, de eventos ──
DEF_C83_REAL = {"formato": 1, "id": "c83real", "nombre": "C83", "bloques": [{"id": "B1", "pantallas": [
    {"id": "S1", "preguntas": [{"id": "Q", "tipo": "texto", "texto": "¿Q?"}], "siguiente": [{"fin": 3}]}]}]}


def _completa_de(esc, e, minutos, nombre):
    """Una completa desde el puesto que empezó (encuesta_iniciada) hace `minutos` minutos, en la misma llamada."""
    from tests.test_c24_c33 import COMPLETA, CONTESTA, _caso_en_mano, _d, _llamada

    a = esc.usuario(nombre)
    c = _caso_en_mano(esc, a, e)
    ll = _llamada(esc, a, c)
    estacion.calificar_llamada(esc.cur, a, _d(c, ll, codigo=CONTESTA))
    inicio = db.uno(esc.cur, "SELECT clock_timestamp() - make_interval(mins => %s) AS t", (minutos,))["t"]
    db.evento(esc.cur, "encuesta_iniciada", caso_id=c["id"], participante_id=a.participante_id, llamada_id=ll, ocurrido_en=inicio)
    estacion.guardar_respuestas(esc.cur, a, c["id"], {"Q": "ok"}, ll)
    estacion.terminar_encuesta(esc.cur, a, _d(c, ll, codigo=COMPLETA))
    return a, c, ll


def _eventos(cur):
    return db.uno(cur, "SELECT count(*) AS n, max(id) AS m FROM invoke.evento")


def test_r83_5_duracion_real_de_las_completas_de_la_version_publicada(conn, cur, esc, monkeypatch):
    """Criterio 4: tres completas de la versión publicada, de 10, 12 y 20 minutos: mediana 12 min y percentil
    90 lineal (percentile_cont) 18:24. No cuentan: una de la versión anterior, una promovida, una retomada en
    otra llamada y una completa sin encuesta_iniciada."""
    from invoke.servicios import cuestionarios, simulacion, supervision
    from tests.test_c24_c33 import COMPLETA, CONTESTA, _caso_en_mano, _d, _t

    e = esc.estudio(cuestionario=DEF_C83_REAL, modo_discado="preview")
    _completa_de(esc, e, 5, "Vieja")                                          # v1: queda afuera al publicar la v2
    adm = esc.usuario("Admin", ("administrador",))
    v2 = cuestionarios.guardar(cur, e["id"], {**DEF_C83_REAL, "nombre": "C83 v2"}, adm.uid)
    cuestionarios.publicar(cur, v2["id"])
    for i, minutos in enumerate((10, 12, 20)):
        _completa_de(esc, e, minutos, f"Enc{i}")
    # Promovida: interrumpida y pasada a completa por supervisión (sin llamada).
    a = esc.usuario("Promo")
    c, ll, _ = _aceptar_c84(esc, a, e)
    estacion.interrumpir(cur, a, _d(c, ll, motivo_frecuente="corto"))
    supervision.promover_parcial(cur, adm, c["id"], "estaba completa")
    # Retomada: empezó en una llamada, se agendó y se terminó en otra.
    b = esc.usuario("Retoma")
    c, ll, _ = _aceptar_c84(esc, b, e)
    estacion.agendar(cur, b, _d(c, ll, agenda={"desde": _t(cur, 60).isoformat(), "hasta": _t(cur, 120).isoformat(),
                                                "preservar_encuestador": True, "clase": "soft"}))
    db.evento(cur, "llamada_finalizada", caso_id=c["id"], llamada_id=ll, participante_id=b.participante_id, datos={"causa": 16})
    c, ll2, _ = _aceptar_c84(esc, b, e, caso=c)
    estacion.guardar_respuestas(cur, b, c["id"], {"Q": "ok"}, ll2)
    estacion.terminar_encuesta(cur, b, _d(c, ll2, codigo=COMPLETA))
    # Sin encuesta_iniciada (cierres viejos): no hay desde dónde medir.
    u = esc.usuario("Vieja2")
    c = _caso_en_mano(esc, u, e)
    estacion.guardar_respuestas(cur, u, c["id"], {"Q": "ok"}, None)
    esc.intento(u, c, CONTESTA, 3)

    completas = [x for x in db.todos(cur, "SELECT simbolo FROM invoke.clasificar_casos(%s, 'parcial')", (e["id"],)) if x["simbolo"] == "C"]
    assert len(completas) == 7
    antes = _eventos(cur)
    r = simulacion.duracion_real(cur, v2["id"])
    assert r == {"disponible": True, "version": 2, "completas": 3, "mediana_s": 720, "p90_s": 1104}
    v1 = db.uno(cur, "SELECT id FROM invoke.cuestionario WHERE estudio_id = %s AND version = 1", (e["id"],))["id"]
    assert simulacion.duracion_real(cur, v1) == r                             # mide siempre la versión publicada del estudio
    assert _eventos(cur) == antes                                             # solo lee: ningún hecho nuevo
    # Por la ruta: investigación sí, el encuestador no.
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    inv = esc.usuario("Inv", ("investigador",))
    st, cuerpo = _pedir("GET", f"/api/cuestionarios/{v2['id']}/duracion-real", inv.uid)
    assert st == 200 and cuerpo == r
    assert _pedir("GET", f"/api/cuestionarios/{v2['id']}/duracion-real", esc.usuario("Enc9").uid)[0] == 403
    assert _pedir("GET", "/api/cuestionarios/999999999/duracion-real", inv.uid)[0] == 404


def test_r83_5_sin_completas_no_hay_duracion_real(cur, esc):
    """Criterio 5: sin completas, o sin versión publicada, no hay duración real: un motivo y ninguna excepción."""
    from invoke.servicios import cuestionarios, simulacion
    from tests.test_c24_c33 import CONTESTA, _caso_en_mano

    e = esc.estudio(cuestionario=DEF_C83_REAL, modo_discado="preview")
    cid = db.uno(cur, "SELECT id FROM invoke.cuestionario WHERE estudio_id = %s", (e["id"],))["id"]
    u = esc.usuario("Rechazo")
    esc.intento(u, _caso_en_mano(esc, u, e), CONTESTA, 4, motivo="no quiere")   # una rechazada no es completa
    r = simulacion.duracion_real(cur, cid)
    assert r["disponible"] is False and "v1" in r["motivo"] and "completas" in r["motivo"]
    # Un estudio sin versión publicada: solo el borrador.
    otro = db.uno(cur, "INSERT INTO invoke.estudio (codigo, nombre) VALUES ('C83SINV', 'Sin versión') RETURNING id")
    adm = esc.usuario("Admin", ("administrador",))
    b = cuestionarios.guardar(cur, otro["id"], DEF_C83_REAL, adm.uid)
    r = simulacion.duracion_real(cur, b["id"])
    assert r == {"disponible": False, "motivo": "El estudio todavía no tiene una versión publicada."}
    with pytest.raises(ErrorHttp) as x:
        simulacion.duracion_real(cur, 999999999)
    assert x.value.estado == 404


# ─────────────── C88: guardar el cuadro de la simulación (R58.6 → R88.1 a R88.3) ───────────────

def _cuadro_c88(mvd=300, interior=200, n=500):
    return {"n": n, "propiedades": {
        "zona": {"tipo": "categorica", "filas": [{"valor": "mvd", "texto": "Montevideo", "n": mvd},
                                                 {"valor": "int", "texto": "Interior", "n": interior}, {"sin_valor": True, "n": 0}]},
        "edad": {"tipo": "numerica", "filas": [{"desde": 18, "hasta": 40, "n": n // 2}, {"desde": 41, "hasta": 90.5, "n": n - n // 2}]},
        "nombre": {"tipo": "texto", "filas": [{"sin_valor": True, "n": n}]},
    }}


def _borrador_c88(esc, **kw):
    from invoke.servicios import cuestionarios
    from tests.datos import CUESTIONARIO_MINIMO

    adm = esc.usuario("Admin", ("administrador",))
    e = esc.estudio()
    b = cuestionarios.guardar(esc.cur, e["id"], CUESTIONARIO_MINIMO, adm.uid, **kw)
    return adm, e, b


def test_r88_1_el_cuadro_se_guarda_con_el_borrador(cur, esc):
    """Criterio 1, lado servidor: lo que se guarda con el borrador vuelve al abrirlo, desde cualquier computadora."""
    from invoke.servicios import cuestionarios

    adm, e, b = _borrador_c88(esc, cuadro_guia=_cuadro_c88())
    assert b["cuadro_guia"] == _cuadro_c88()
    assert cuestionarios.obtener(cur, b["id"])["cuadro_guia"] == _cuadro_c88()


def test_r88_1_por_la_ruta_con_el_sobre_y_la_definicion_sola_sigue_andando(conn, esc, monkeypatch):
    from tests.datos import CUESTIONARIO_MINIMO

    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    inv = esc.usuario("Inv", ("investigador",))
    e = esc.estudio()
    st, r = _pedir("PUT", f"/api/estudios/{e['id']}/cuestionario", inv.uid,
                   {"definicion": CUESTIONARIO_MINIMO, "cuadro_guia": _cuadro_c88()}, {"revision": "0"})
    assert st == 200 and r["cuadro_guia"] == _cuadro_c88() and r["definicion"] == CUESTIONARIO_MINIMO
    st, g = _pedir("GET", f"/api/cuestionarios/{r['id']}", inv.uid)
    assert st == 200 and g["cuadro_guia"] == _cuadro_c88()
    # El cuerpo de siempre (la definición sola: test_api, scripts) se sigue aceptando y no toca el cuadro.
    st, r2 = _pedir("PUT", f"/api/estudios/{e['id']}/cuestionario", inv.uid, CUESTIONARIO_MINIMO, {"revision": str(r["revision"])})
    assert st == 200 and r2["id"] == r["id"] and r2["cuadro_guia"] == _cuadro_c88()
    # El sobre no acepta otras claves, y el encuestador no guarda.
    st, x = _pedir("PUT", f"/api/estudios/{e['id']}/cuestionario", inv.uid, {"definicion": CUESTIONARIO_MINIMO, "cuadro": {}})
    assert st == 422 and "cuadro" in x["error"]
    assert _pedir("PUT", f"/api/estudios/{e['id']}/cuestionario", esc.usuario("Enc").uid,
                  {"definicion": CUESTIONARIO_MINIMO, "cuadro_guia": None})[0] == 403


def test_r88_1_un_guardado_sin_cuadro_lo_conserva(cur, esc):
    """Un guardado que no trae cuadro (la definición sola, un script, armar desde Word) no lo borra."""
    from invoke.servicios import cuestionarios
    from tests.datos import CUESTIONARIO_MINIMO

    adm, e, b = _borrador_c88(esc, cuadro_guia=_cuadro_c88())
    otra = {**CUESTIONARIO_MINIMO, "nombre": "Otro nombre"}
    c = cuestionarios.guardar(cur, e["id"], otra, adm.uid, b["revision"])
    assert c["id"] == b["id"] and c["revision"] == b["revision"] + 1
    assert c["cuadro_guia"] == _cuadro_c88() and c["definicion"]["nombre"] == "Otro nombre"


def test_r88_2_otro_cuadro_reemplaza_y_null_lo_borra(cur, esc):
    """Criterio 2: cargar otro reemplaza al anterior. Y se puede borrar (R88.2)."""
    from invoke.servicios import cuestionarios
    from tests.datos import CUESTIONARIO_MINIMO

    adm, e, b = _borrador_c88(esc, cuadro_guia=_cuadro_c88())
    c = cuestionarios.guardar(cur, e["id"], CUESTIONARIO_MINIMO, adm.uid, b["revision"], cuadro_guia=_cuadro_c88(100, 400))
    assert cuestionarios.obtener(cur, b["id"])["cuadro_guia"] == _cuadro_c88(100, 400)
    c = cuestionarios.guardar(cur, e["id"], CUESTIONARIO_MINIMO, adm.uid, c["revision"], cuadro_guia=None)
    assert c["cuadro_guia"] is None and cuestionarios.obtener(cur, b["id"])["cuadro_guia"] is None


def test_r88_3_el_409_frena_tambien_el_cuadro(cur, esc):
    """R88.3: el cuadro viaja en el mismo guardado; si otro guardó en el medio, no se guarda ni el documento ni el cuadro."""
    from invoke.servicios import cuestionarios
    from tests.datos import CUESTIONARIO_MINIMO

    adm, e, b = _borrador_c88(esc, cuadro_guia=_cuadro_c88())
    otro = esc.usuario("Otra", ("investigador",))
    c = cuestionarios.guardar(cur, e["id"], CUESTIONARIO_MINIMO, otro.uid, b["revision"])
    with pytest.raises(ErrorHttp) as x:
        cuestionarios.guardar(cur, e["id"], {**CUESTIONARIO_MINIMO, "nombre": "Mío"}, adm.uid, b["revision"], cuadro_guia=_cuadro_c88(0, 500))
    assert x.value.estado == 409
    ahora = cuestionarios.obtener(cur, b["id"])
    assert ahora["revision"] == c["revision"] and ahora["cuadro_guia"] == _cuadro_c88() and ahora["definicion"]["nombre"] == "Mínimo"


def test_r88_la_version_nueva_hereda_el_cuadro_y_la_publicada_lo_congela(cur, esc):
    from invoke.servicios import cuestionarios
    from tests.datos import CUESTIONARIO_MINIMO

    adm, e, b = _borrador_c88(esc, cuadro_guia=_cuadro_c88())
    v = cuestionarios.publicar(cur, b["id"])
    assert v["cuadro_guia"] == _cuadro_c88()
    with pytest.raises(Exception, match="ya está publicado"):
        with cur.connection.transaction():
            cur.execute("UPDATE invoke.cuestionario SET cuadro_guia = NULL WHERE id = %s", (b["id"],))
    # Un guardado sin cuadro (desde Word, un script) abre la versión nueva con el cuadro de la publicada.
    n = cuestionarios.guardar(cur, e["id"], CUESTIONARIO_MINIMO, adm.uid)
    assert n["version"] == v["version"] + 1 and n["cuadro_guia"] == _cuadro_c88()
    # El editor, que manda el cuadro, lo puede cambiar en la versión nueva; la publicada queda igual.
    n2 = cuestionarios.guardar(cur, e["id"], CUESTIONARIO_MINIMO, adm.uid, n["revision"], cuadro_guia=_cuadro_c88(250, 250))
    assert n2["id"] == n["id"] and n2["cuadro_guia"] == _cuadro_c88(250, 250)
    assert cuestionarios.obtener(cur, b["id"])["cuadro_guia"] == _cuadro_c88()
    # Un estudio sin cuadro en ninguna versión: la nueva sale sin cuadro, como antes de C88.
    e2 = esc.estudio()
    assert cuestionarios.guardar(cur, e2["id"], CUESTIONARIO_MINIMO, adm.uid)["cuadro_guia"] is None


@pytest.mark.parametrize("cuadro, motivo", [
    ([], "{n, propiedades}"),
    ({"n": 500}, "{n, propiedades}"),
    ({"n": 9, "propiedades": {}}, "de 10 a 5000"),
    ({"n": 5001, "propiedades": {}}, "de 10 a 5000"),
    ({"n": True, "propiedades": {}}, "de 10 a 5000"),
    ({"n": 500, "propiedades": []}, "objeto"),
    ({"n": 500, "propiedades": {"zona": {"tipo": "fecha", "filas": []}}}, "tipo"),
    ({"n": 500, "propiedades": {"zona": {"tipo": "texto", "filas": {}}}}, "lista"),
    ({"n": 500, "propiedades": {"zona": {"tipo": "texto", "filas": [{"n": -1, "sin_valor": True}]}}}, "enteros desde 0"),
    ({"n": 500, "propiedades": {"zona": {"tipo": "texto", "filas": [{"n": 1.5, "valor": "a"}]}}}, "enteros desde 0"),
    ({"n": 500, "propiedades": {"zona": {"tipo": "texto", "filas": [{"valor": "a"}]}}}, "lleva n"),
    ({"n": 500, "propiedades": {"zona": {"tipo": "texto", "filas": [{"n": 1, "script": "x"}]}}}, "lleva n"),
    ({"n": 500, "propiedades": {"edad": {"tipo": "numerica", "filas": [{"n": 1, "desde": "0", "hasta": 9}]}}}, "otro tipo"),
    ({"n": 500, "propiedades": {"edad": {"tipo": "numerica", "filas": [{"n": 1, "desde": float("nan"), "hasta": 9}]}}}, "otro tipo"),
    ({"n": 500, "propiedades": {f"p{i}": {"tipo": "texto", "filas": []} for i in range(201)}}, "hasta 200"),
    ({"n": 500, "propiedades": {"t": {"tipo": "texto", "filas": [{"n": 1, "valor": "x" * 400}] * 500},
                                "u": {"tipo": "texto", "filas": [{"n": 1, "valor": "x" * 400}] * 500}}}, "KB"),
])
def test_r88_un_cuadro_invalido_no_se_guarda(cur, esc, cuadro, motivo):
    from invoke.servicios import cuestionarios
    from tests.datos import CUESTIONARIO_MINIMO

    adm, e, b = _borrador_c88(esc, cuadro_guia=_cuadro_c88())
    with pytest.raises(ErrorHttp) as x:
        cuestionarios.guardar(cur, e["id"], {**CUESTIONARIO_MINIMO, "nombre": "Otro"}, adm.uid, b["revision"], cuadro_guia=cuadro)
    assert x.value.estado == 422 and "cuadro de la guía simulada inválido" in x.value.mensaje and motivo in x.value.mensaje
    ahora = cuestionarios.obtener(cur, b["id"])
    assert ahora["revision"] == b["revision"] and ahora["cuadro_guia"] == _cuadro_c88() and ahora["definicion"]["nombre"] == "Mínimo"


def test_r88_el_editor_usa_los_mismos_topes_que_el_servidor():
    """El editor no guarda con el borrador un cuadro que el servidor rechazaría (bloquearía el Guardar del
    cuestionario, R88.3): sus topes en web/js/guia-simulada.js son los de _problema_cuadro, y mide el tamaño
    como json.dumps (tests/js/c81_c89.test.mjs prueba el borde en 204.800 bytes; acá, que es el mismo)."""
    from invoke.servicios import cuestionarios

    js = (RAIZ / "web/js/guia-simulada.js").read_text()
    topes = dict(re.findall(r"^export const (MAX_\w+_CUADRO) = ([^;]+);$", js, re.M))
    assert {k: eval(v, {}) for k, v in topes.items()} == {  # noqa: S307 — literales del propio repo
        "MAX_PROPIEDADES_CUADRO": cuestionarios.MAX_PROPIEDADES_CUADRO, "MAX_FILAS_CUADRO": cuestionarios.MAX_FILAS_CUADRO,
        "MAX_BYTES_CUADRO": cuestionarios.MAX_BYTES_CUADRO}

    def justo(largo):
        return {"n": 10, "propiedades": {"x": {"tipo": "texto", "filas": [{"valor": "a" * largo, "n": 10}]}}}

    base = len('{"n": 10, "propiedades": {"x": {"tipo": "texto", "filas": [{"valor": "", "n": 10}]}}}')
    assert cuestionarios._problema_cuadro(justo(cuestionarios.MAX_BYTES_CUADRO - base)) is None
    assert "KB" in cuestionarios._problema_cuadro(justo(cuestionarios.MAX_BYTES_CUADRO - base + 1))
    # 600 categorías guardadas, como las guardaba el editor antes (todas, también en cero): el servidor las rechaza.
    filas = [{"valor": f"l{i}", "texto": f"Localidad {i}", "n": 0} for i in range(600)] + [{"sin_valor": True, "n": 500}]
    assert "hasta 500" in cuestionarios._problema_cuadro({"n": 500, "propiedades": {"localidad": {"tipo": "categorica", "filas": filas}}})


def test_r88_la_base_solo_acepta_un_objeto_acotado(cur, esc):
    """La base no confía en Python: el cuadro es NULL o un objeto de hasta 256 KB (0039)."""
    adm, e, b = _borrador_c88(esc)
    for malo in ([1, 2], {"x": "y" * 270000}):
        with pytest.raises(Exception, match="cuestionario_cuadro_guia_forma"):
            with cur.connection.transaction():
                cur.execute("UPDATE invoke.cuestionario SET cuadro_guia = %s WHERE id = %s", (db.Jsonb(malo), b["id"]))


def test_r88_el_cuadro_no_entra_a_la_definicion(cur, esc):
    """El cuadro es un dato de trabajo del editor: no cambia el esquema, ni lo que se publica, ni lo que ejecuta el puesto."""
    from invoke.dominio.cuestionario import validar_definicion
    from invoke.servicios import cuestionarios
    from tests.datos import CUESTIONARIO_MINIMO

    adm, e, b = _borrador_c88(esc, cuadro_guia=_cuadro_c88())
    assert "cuadro_guia" not in cuestionarios.obtener(cur, b["id"])["definicion"]
    assert validar_definicion({**CUESTIONARIO_MINIMO, "cuadro_guia": _cuadro_c88()})   # el esquema no lo admite adentro
    cuestionarios.publicar(cur, b["id"])
    assert "cuadro_guia" not in cuestionarios.vigente(cur, e["id"])                   # la vista del puesto no lo trae


def test_r88_desde_word_no_borra_el_cuadro():
    """armar desde Word guarda sin cuadro (SIN_CAMBIO): no lo pisa."""
    fuente = (RAIZ / "invoke/servicios/desde_word.py").read_text()
    assert "cuestionarios.guardar(cur, estudio_id, r[\"definicion\"], autor)" in fuente


# ─────────────── C89: comentar desde el link de prueba (R59.8 → R89.1 a R89.5) ───────────────
# Dos columnas en invoke.comentario_cuestionario (0040): el link de origen y la revisión. La base pone
# los límites en un disparador: link vigente, pregunta del link, autor y revisión de la foto, y el tope
# de 20 comentarios por entrevista que el link permite. Lo que se ve en el editor y en la página del
# link está en tests/js/c81_c89.test.mjs.

from tests.test_c54_c59 import _crear_link, _estudio_prueba, _publico  # noqa: E402


def _link_en_curso(cur, esc, monkeypatch, **datos):
    """Un link del borrador de _estudio_prueba y una entrevista empezada (en P1, la pregunta EDAD)."""
    monkeypatch.setenv("INVOKE_AUTH_DEV", "1")
    u, e, b, z, ed = _estudio_prueba(cur, esc)
    r = _crear_link(u, b["id"], **datos)
    estado, s = _publico("/api/prueba/empezar", {"token": r["token"], "guia": {}})
    assert estado == 200 and s["pantalla"] == "P1", s
    return u, e, b, r, s


def _comentar(r, s, elemento="EDAD", texto="No se entiende si es edad cumplida"):
    return _publico("/api/prueba/comentar", {"token": r["token"], "entrevista": s["entrevista"], "elemento": elemento, "texto": texto})


def _del_link(cur, link_id):
    return db.todos(cur, "SELECT * FROM invoke.comentario_cuestionario WHERE link_prueba_id = %s ORDER BY id", (link_id,))


def test_r89_1_y_r89_2_comentar_desde_el_link_aparece_en_el_editor(cur, esc, monkeypatch):
    u, e, b, r, s = _link_en_curso(cur, esc, monkeypatch)
    estado, k = _comentar(r, s)
    assert estado == 200 and set(k) == {"elemento", "creado_en"}, "la respuesta no trae nada que no sea del comentario"
    assert k["elemento"] == "EDAD"
    # Criterio 1: aparece en los comentarios del borrador, sobre esa pregunta, donde se leen los de C45.
    estado, cs = _pedir("GET", f"/api/cuestionarios/{b['id']}/comentarios", u.uid)
    assert estado == 200
    assert [(c["elemento"], c["texto"], c["resuelto"]) for c in cs] == [("EDAD", "No se entiende si es edad cumplida", False)]
    # Y se resuelve como cualquier otro.
    estado, x = _pedir("POST", f"/api/comentarios/{cs[0]['id']}/resolver", u.uid, {"resuelto": True})
    assert estado == 200 and x["resuelto"]


def test_r89_3_el_autor_es_el_nombre_del_link(cur, esc, monkeypatch):
    u, e, b, r, s = _link_en_curso(cur, esc, monkeypatch)
    assert _comentar(r, s)[0] == 200
    cs = _pedir("GET", f"/api/cuestionarios/{b['id']}/comentarios", u.uid)[1]
    # Criterio 2: el autor dice el nombre del link (sin marca aparte, P-C89).
    assert cs[0]["autor"] == "Cliente: revisión 1" and cs[0]["link_prueba_id"] == r["link"]["id"]
    # Un nombre de link igual al uid de un usuario no se cruza con ese usuario.
    cur.execute("UPDATE invoke.link_prueba SET nombre = %s WHERE id = %s", (u.uid, r["link"]["id"]))
    assert _comentar(r, s, texto="otro")[0] == 200
    cs = _pedir("GET", f"/api/cuestionarios/{b['id']}/comentarios", u.uid)[1]
    assert sorted(c["autor"] for c in cs) == sorted(["Cliente: revisión 1", u.uid])
    # Lo que mande la aplicación no cuenta: el disparador pone autor, revisión, estudio y cuestionario del link.
    otro = esc.estudio()
    k = db.uno(cur, """INSERT INTO invoke.comentario_cuestionario (estudio_id, cuestionario_id, elemento, autor, texto, link_prueba_id,
                                                                  revision, resuelto)
                       VALUES (%s, NULL, 'EDAD', 'Ana Falsa', 'x', %s, 999, true) RETURNING *""", (otro["id"], r["link"]["id"]))
    assert (k["autor"], k["revision"], k["estudio_id"], k["cuestionario_id"], k["resuelto"]) == (u.uid, b["revision"], e["id"], b["id"], False)


def test_r89_4_un_comentario_de_una_revision_anterior_se_distingue(cur, esc, monkeypatch):
    from invoke.servicios import cuestionarios, libreria
    u, e, b, r, s = _link_en_curso(cur, esc, monkeypatch)
    rev = b["revision"]
    assert _comentar(r, s)[0] == 200
    # Se guarda el borrador: pasa a la revisión siguiente; el comentario conserva la suya.
    b2 = cuestionarios.guardar(cur, e["id"], {**b["definicion"], "nombre": "Otra"}, u.uid)
    assert b2["id"] == b["id"] and b2["revision"] == rev + 1
    interno = libreria.comentar(cur, b["id"], {"elemento": "BARRIO", "texto": "revisar"}, u.uid)
    assert interno["revision"] == rev + 1, "un comentario interno también queda con su revisión"
    cs = {c["elemento"]: c for c in libreria.comentarios(cur, b["id"])}
    # Criterio 3 (la parte del servidor): cada comentario trae su revisión, y la del link es la anterior.
    assert (cs["EDAD"]["revision"], cs["EDAD"]["cuestionario_id"]) == (rev, b["id"])
    assert (cs["BARRIO"]["revision"], cs["BARRIO"]["cuestionario_id"]) == (rev + 1, b["id"])
    # Se publica y se abre un borrador nuevo: los comentarios del link siguen en el borrador, con su versión.
    cuestionarios.publicar(cur, b["id"])
    b3 = cuestionarios.guardar(cur, e["id"], b2["definicion"], u.uid)
    assert b3["id"] != b["id"]
    cs3 = {c["elemento"]: c for c in libreria.comentarios(cur, b3["id"])}
    assert cs3["EDAD"]["version"] == b["version"] and cs3["EDAD"]["revision"] == rev
    # Y un link sigue aceptando comentarios después de publicar: van a la versión de su foto.
    assert _comentar(r, s, texto="después de publicar")[0] == 200
    assert [k["cuestionario_id"] for k in _del_link(cur, r["link"]["id"])] == [b["id"], b["id"]]


@pytest.mark.parametrize("caso", ["invalido", "vencido", "revocado"])
def test_r89_5_token_invalido_vencido_o_revocado_mismo_mensaje(cur, esc, monkeypatch, caso):
    u, e, b, r, s = _link_en_curso(cur, esc, monkeypatch)
    token = r["token"]
    if caso == "invalido":
        token = "x" * 43
    elif caso == "vencido":
        cur.execute("UPDATE invoke.link_prueba SET creado_en = now() - interval '20 days', vence_en = now() - interval '1 day' WHERE id = %s",
                    (r["link"]["id"],))
    else:
        assert _pedir("POST", f"/api/links-prueba/{r['link']['id']}/revocar", u.uid)[0] == 200
    cuerpo = {"token": token, "entrevista": s["entrevista"]}
    comentar = _publico("/api/prueba/comentar", {**cuerpo, "elemento": "EDAD", "texto": "hola"})
    # Criterio 4: el mismo estado y el mismo cuerpo que las otras rutas del link.
    assert comentar == _publico("/api/prueba/retomar", cuerpo)
    assert comentar[0] == (404 if caso == "invalido" else 410) and comentar[1]["detalle"]["motivo"] == caso
    assert _del_link(cur, r["link"]["id"]) == []
    # Sin token, o con uno que no es texto, tampoco.
    assert _publico("/api/prueba/comentar", {"entrevista": s["entrevista"], "elemento": "EDAD", "texto": "hola"})[1]["detalle"]["motivo"] == "invalido"
    # La base lo hace cumplir aunque la aplicación inserte sin pasar por la ruta.
    if caso != "invalido":
        import psycopg
        cur.execute("SAVEPOINT c89")
        with pytest.raises(psycopg.errors.RaiseException, match=caso):
            cur.execute("""INSERT INTO invoke.comentario_cuestionario (estudio_id, elemento, autor, texto, link_prueba_id)
                           VALUES (%s, 'EDAD', 'x', 'y', %s)""", (e["id"], r["link"]["id"]))
        cur.execute("ROLLBACK TO SAVEPOINT c89")


def test_r89_5_comentar_no_toca_nada_fuera_de_la_tabla(cur, esc, monkeypatch):
    u, e, b, r, s = _link_en_curso(cur, esc, monkeypatch)

    def foto():
        return (db.todos(cur, "SELECT * FROM invoke.entrevista_prueba WHERE link_id = %s ORDER BY id", (r["link"]["id"],)),
                db.uno(cur, "SELECT * FROM invoke.link_prueba WHERE id = %s", (r["link"]["id"],)),
                db.uno(cur, "SELECT * FROM invoke.cuestionario WHERE id = %s", (b["id"],)),
                db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s", (e["id"],))["n"],
                db.uno(cur, "SELECT count(*) AS n FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id WHERE c.estudio_id = %s",
                       (e["id"],))["n"])
    antes = foto()
    for i in range(3):
        assert _comentar(r, s, texto=f"comentario {i}")[0] == 200
    assert foto() == antes
    assert len(_del_link(cur, r["link"]["id"])) == 3
    # Una entrevista sin actividad por más de 24 horas ya terminó: se rechaza y no se la pasa a abandonada.
    cur.execute("UPDATE invoke.entrevista_prueba SET actividad_en = now() - interval '25 hours' WHERE clave = %s", (s["entrevista"],))
    antes = foto()
    estado, err = _comentar(r, s)
    assert estado == 409 and "terminó" in err["error"]
    assert foto() == antes and antes[0][0]["estado"] == "en_curso"


def test_r89_5_tope_de_comentarios_ligado_al_tope_del_link(cur, esc, monkeypatch):
    u, e, b, r, s = _link_en_curso(cur, esc, monkeypatch, tope=1)
    for i in range(20):
        assert _comentar(r, s, texto=f"c{i}")[0] == 200, i
    estado, err = _comentar(r, s, texto="uno más")
    assert estado == 409 and err["error"] == "El link ya llegó a su tope de comentarios."
    assert "detalle" not in err or not (err.get("detalle") or {}).get("motivo"), "la página no se borra: el link sigue abriendo"
    assert len(_del_link(cur, r["link"]["id"])) == 20
    # Como invoke_app, un INSERT directo tampoco pasa: lo frena la base.
    import psycopg
    assert db.uno(cur, "SELECT current_user AS u")["u"] == "invoke_app"
    cur.execute("SAVEPOINT c89")
    with pytest.raises(psycopg.errors.RaiseException, match="tope de comentarios"):
        cur.execute("""INSERT INTO invoke.comentario_cuestionario (estudio_id, elemento, autor, texto, link_prueba_id)
                       VALUES (%s, 'EDAD', 'x', 'y', %s)""", (e["id"], r["link"]["id"]))
    cur.execute("ROLLBACK TO SAVEPOINT c89")


def test_r89_5_solo_preguntas_de_la_pantalla_y_de_la_entrevista_del_link(cur, esc, monkeypatch):
    u, e, b, r, s = _link_en_curso(cur, esc, monkeypatch)
    assert _comentar(r, s, elemento="CIUDAD")[0] == 400, "otra pantalla"
    assert _comentar(r, s, elemento="NO_EXISTE")[0] == 400
    assert _comentar(r, s, texto="   ")[0] == 400
    assert _comentar(r, s, texto="x" * 2001)[0] == 400
    assert _comentar(r, s, texto="x" * 2000)[0] == 200
    assert _comentar(r, s, elemento="EDAD[2]")[1]["elemento"] == "EDAD", "la vuelta se saca: el editor ubica la pregunta"
    # Una entrevista de otro link, o una clave que no es de ninguna.
    r2 = _crear_link(u, b["id"])
    s2 = _publico("/api/prueba/empezar", {"token": r2["token"], "guia": {}})[1]
    assert _publico("/api/prueba/comentar", {"token": r["token"], "entrevista": s2["entrevista"], "elemento": "EDAD", "texto": "x"})[0] == 404
    assert _publico("/api/prueba/comentar", {"token": r["token"], "entrevista": "nada", "elemento": "EDAD", "texto": "x"})[0] == 404
    # Una entrevista completa ya no comenta.
    s3 = _publico("/api/prueba/pantalla", {"token": r["token"], "entrevista": s["entrevista"], "pantalla": "P1", "respuestas": {"EDAD": 40}})[1]
    s3 = _publico("/api/prueba/pantalla", {"token": r["token"], "entrevista": s["entrevista"], "pantalla": s3["pantalla"],
                                           "respuestas": {"BARRIO": "1"} if s3["pantalla"] == "P2" else {"CIUDAD": "1"}})[1]
    assert s3["estado"] == "completa"
    assert _comentar(r, s)[0] == 409
    # La base tampoco acepta una pregunta que no es del cuestionario del link, ni un texto de más de 2000.
    import psycopg
    for elemento, texto, error in (("OTRA", "x", psycopg.errors.RaiseException), ("EDAD", "x" * 2001, psycopg.errors.CheckViolation)):
        cur.execute("SAVEPOINT c89")
        with pytest.raises(error):
            cur.execute("""INSERT INTO invoke.comentario_cuestionario (estudio_id, elemento, autor, texto, link_prueba_id)
                           VALUES (%s, %s, 'x', %s, %s)""", (e["id"], elemento, texto, r2["link"]["id"]))
        cur.execute("ROLLBACK TO SAVEPOINT c89")


def test_r89_4_un_comentario_no_se_edita_solo_se_resuelve(cur, esc, monkeypatch):
    from invoke.servicios import libreria
    u, e, b, r, s = _link_en_curso(cur, esc, monkeypatch)
    assert _comentar(r, s)[0] == 200
    k = _del_link(cur, r["link"]["id"])[0]
    import psycopg
    for cambio in ("texto = 'otro'", "revision = revision + 1", "autor = 'Ana'", "link_prueba_id = NULL"):
        cur.execute("SAVEPOINT c89")
        with pytest.raises(psycopg.errors.RaiseException, match="no se edita"):
            cur.execute(f"UPDATE invoke.comentario_cuestionario SET {cambio} WHERE id = %s", (k["id"],))
        cur.execute("ROLLBACK TO SAVEPOINT c89")
    assert libreria.resolver(cur, k["id"], u.uid)["resuelto"]
    assert not libreria.resolver(cur, k["id"], u.uid, False)["resuelto"]


def test_r89_la_pagina_del_link_y_el_editor_usan_la_ruta_y_el_rotulo():
    prueba = (RAIZ / "web/js/prueba.js").read_text(encoding="utf-8")
    assert "pedir('comentar', { entrevista: S.e.entrevista" in prueba
    # C101: la lista lee lo que cuenta en la pantalla (ef()), no el almacén entero.
    assert "preguntasComentables(S.m.preguntas(S.e.pantalla, ef()))" in prueba
    for f in ("web/js/editor.js", "web/js/editor_herramientas.js"):
        assert "cabeceraComentario(k, actual, esc, fechaHora)" in (RAIZ / f).read_text(encoding="utf-8"), f
    sql = (RAIZ / "db/migrations/0040_comentar_desde_el_link.sql").read_text(encoding="utf-8")
    assert "GRANT" not in sql.upper().replace("SIN GRANT", ""), "sin privilegios nuevos"
