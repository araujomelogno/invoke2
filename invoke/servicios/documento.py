"""C39: el cuestionario en Word y en una página lista para imprimir (PDF), con su lógica en castellano.

El documento se arma una vez, como una lista de piezas neutras, y se pinta en HTML o en .docx. La
lógica se lee con invoke/dominio/lectura.py, el port de la lectura del armador (R39.2): lo que aprueba
el cliente es lo que ejecuta el puesto. Las referencias {guia.x} se muestran como la etiqueta de la
propiedad entre corchetes, igual que en la vista previa del editor.

C82 (R82.1 a R82.4): con `desde=<versión>`, al final, en página nueva, un anexo con lo que cambió desde esa
versión del mismo estudio. Es la comparación de C45 (invoke/dominio/comparar.py, el gemelo de la del editor,
atado por tests/compartidos/comparar.json): el anexo dice lo mismo que «Comparar con…». Sin `desde`, nada cambia.

C81 (R81.1 a R81.3): si Administración cargó una plantilla (invoke/servicios/plantilla_documento.py), las dos
salidas llevan su logo, su tipografía, su color y su pie. Sin plantilla, el documento es el de C39 byte a byte
(los golden de tests/golden): el camino sin plantilla no se toca, la plantilla solo agrega ramas.
"""
from __future__ import annotations

import base64
import io
import re
from typing import Any

from .. import db
from ..dominio import comparar, formato, lectura
from ..dominio.cuestionario import ROTAR, filas_estaticas, opciones_estaticas
from ..enrutador import ErrorHttp
from . import plantilla_documento, propiedades

TIPOS = {"simple": "una respuesta", "multiple": "varias respuestas", "ranking": "ranking", "grilla": "grilla", "suma": "suma constante",
         "tabla": "tabla", "texto": "abierta", "numero": "número", "fecha": "fecha", "hora": "hora", "codigo": "código", "formula": "fórmula",
         "enunciado": "enunciado"}
TOMAR = {"elegidas": "las elegidas", "no_elegidas": "las no elegidas", "todas": "todas"}


def _origen(desde: Any) -> str:
    xs = desde if isinstance(desde, list) else [desde]
    return "; ".join(f"{TOMAR.get(x.get('tomar', 'elegidas'), x.get('tomar'))} en {x['pregunta']}" for x in xs)


class _Doc:
    """Las piezas del documento: (tipo, nivel o None, texto con marcas de C51, estilo)."""

    def __init__(self, etiquetas: dict[str, str]):
        self.piezas: list[tuple] = []
        self.etiquetas = etiquetas

    def guia(self, t: str | None) -> str:
        """{guia.x} → [Etiqueta]; lo demás queda como está escrito."""
        return re.sub(r"\{guia\.([A-Za-z0-9_]+)\s*\}", lambda m: f"[{self.etiquetas.get(m.group(1), m.group(1))}]", t or "")

    def titulo(self, nivel: int, t: str) -> None:
        self.piezas.append(("titulo", nivel, t))

    def texto(self, t: str | None, clase: str = "") -> None:
        if t:
            self.piezas.append(("texto", clase, self.guia(t)))

    def logica(self, t: str) -> None:
        self.piezas.append(("logica", "", t))

    def tabla(self, cabecera: list[str], filas: list[list[str]]) -> None:
        if filas:
            self.piezas.append(("tabla", cabecera, [[self.guia(c) for c in f] for f in filas]))

    def salto(self) -> None:
        """C82: lo que sigue empieza en una página nueva."""
        self.piezas.append(("salto", None, ""))

    def tabla_literal(self, cabecera: list[str], filas: list[list[str]]) -> None:
        """C82: una tabla escrita tal cual, sin {guia.x} → [Etiqueta] ni las marcas de C51: el antes y el después
        del anexo se muestran como en «Comparar con…»."""
        if filas:
            self.piezas.append(("tabla_literal", cabecera, filas))


def armar(cur, cuestionario_id: int) -> tuple[_Doc, dict]:
    # C106: el estudio de origen da el código y el nombre del encabezado; un cuestionario creado sin estudio, su nombre.
    c = db.uno(cur, """SELECT c.*, COALESCE(e.codigo, b.nombre) AS codigo, COALESCE(e.nombre, b.nombre) AS estudio,
                              b.nombre AS nombre_cuestionario
                       FROM invoke.cuestionario c JOIN invoke.cuestionario_base b ON b.id = c.base_id
                       LEFT JOIN invoke.estudio e ON e.id = c.estudio_id
                       WHERE c.id = %s""", (cuestionario_id,))
    if not c:
        raise ErrorHttp(404, "cuestionario inexistente")
    catalogo = propiedades.listar(cur, solo_activas=False)
    return armar_definicion(c["definicion"], catalogo), c


def armar_definicion(d: dict, catalogo: list[dict]) -> _Doc:
    ops = lectura.operandos(d, [p for p in catalogo if p.get("activa", True)])
    leer = lambda e: lectura.leer(e, ops)  # noqa: E731
    doc = _Doc({p["clave"]: p["etiqueta"] for p in catalogo})
    if d.get("presentacion"):
        doc.titulo(2, "Presentación")
        doc.texto(d["presentacion"].get("texto"), "speech")
        doc.texto(d["presentacion"].get("ayuda"), "ayuda")
    if d.get("ramas"):
        total = sum(r["peso"] for r in d["ramas"])
        doc.logica("Versiones A/B: cada caso cae en una rama según su semilla — "
                   + ", ".join(f"{r['id']} ({round(100 * r['peso'] / total)} %)" for r in d["ramas"]) + ". Se exporta como _RAMA.")
    for g in d.get("aleatorizar_bloques", []):
        doc.logica(f"Los bloques {', '.join(g)} se muestran en orden al azar entre sí.")
    for g in d.get("rotar_bloques", []):                # C84
        doc.logica(f"Los bloques {', '.join(g)} rotan entre sí de un caso al siguiente.")
    if d.get("fuera_de_recorrido") == "conservar":
        doc.logica("Las respuestas que quedan fuera del recorrido se conservan y se marcan en la exportación.")
    for b in d["bloques"]:
        doc.titulo(2, f"Bloque {b['id']}")
        if b.get("mostrar_si") is not None:
            doc.logica(f"Mostrar solo si {leer(b['mostrar_si'])}.")
        rep = b.get("repetir")
        if rep:
            if "por" in rep:
                doc.logica(f"Se repite por cada una de {_origen({'pregunta': rep['por'], 'tomar': rep.get('tomar', 'elegidas')})}; "
                           "en cada vuelta, {iter.texto} es la opción en curso y cada variable lleva el código de la vuelta entre corchetes (P6[3]).")
            else:
                v = rep["veces"]
                doc.logica(f"Se repite {v if isinstance(v, int) else leer(v)} veces.")
        if b.get("aleatorizar"):
            doc.logica("Sus pantallas rotan de un caso al siguiente." if b["aleatorizar"] == ROTAR
                       else "Sus pantallas se muestran en orden al azar.")
        if b.get("mostrar_al_azar"):
            doc.logica(f"Se muestran {b['mostrar_al_azar']} de sus pantallas, elegidas al azar.")
        for p in b["pantallas"]:
            doc.titulo(3, f"Pantalla {p['id']}")
            if p.get("mostrar_si") is not None:
                doc.logica(f"Mostrar solo si {leer(p['mostrar_si'])}.")
            if p.get("aleatorizar"):
                doc.logica("Sus preguntas rotan de un caso al siguiente." if p["aleatorizar"] == ROTAR
                           else "Sus preguntas se muestran en orden al azar.")
            doc.texto(p.get("texto"), "speech")
            doc.texto(p.get("ayuda"), "ayuda")
            for q in p["preguntas"]:
                _pregunta(doc, d, q, leer)
            for i, r in enumerate(p.get("siguiente", []), 1):
                cond = f"si {leer(r['si'])}" if "si" in r else "siempre"
                destino = f"termina con la disposición {r['fin']}" if "fin" in r else f"pasa a {r['ir_a']}"
                doc.logica(f"Flujo {i}: {cond}, {destino}.")
            for i, v in enumerate(p.get("validaciones", []), 1):
                que = "Aviso (se confirma y sigue)" if v.get("tipo") == "aviso" else "Validación (bloquea)"
                doc.logica(f"{que} {i}: si {leer(v['si'])} — «{v['error']}».")
    return doc


# C98: la pregunta sigue en el documento (es parte de la versión), con la marca de que no se muestra.
OCULTA_DOC = "Oculta (C98): no se le muestra al encuestador y no corre su lógica; lo ya respondido queda en la base."


def _pregunta(doc: _Doc, d: dict, q: dict, leer) -> None:
    t = q["tipo"]
    if t == "enunciado":
        # C91, R91.5: sale sin número de pregunta, con el estilo del texto que se lee, para que se lea como lo que es.
        doc.texto(q.get("texto"), "speech enunciado")
        doc.texto(q.get("ayuda"), "ayuda")
        if q.get("oculta"):
            doc.logica(OCULTA_DOC)
        if q.get("mostrar_si") is not None:
            doc.logica(f"Mostrar solo si {leer(q['mostrar_si'])}.")
        return
    detalles = [TIPOS.get(t, t)]
    if q.get("oculta"):
        detalles.append("oculta")
    if q.get("obligatoria") is False:
        detalles.append("no obligatoria")
    for k, etq in (("minimo", "mínimo"), ("maximo", "máximo"), ("decimales", "decimales"), ("largo_maximo", "largo máximo"),
                   ("min_respuestas", "mínimo de respuestas"), ("max_respuestas", "máximo de respuestas"), ("posiciones", "posiciones"), ("total", "suman")):
        if k in q:
            detalles.append(f"{etq} {q[k]}")
    if q.get("patron"):
        detalles.append(f"patrón {q['patron']}")
    if t == "grilla":
        detalles.append(f"celdas {q.get('tipo_celda', 'simple')}")
    doc.titulo(4, f"{q['id']} · {', '.join(detalles)}")
    doc.texto(q.get("texto"))
    doc.texto(q.get("ayuda"), "ayuda")
    if q.get("oculta"):
        doc.logica(OCULTA_DOC)
    if q.get("mostrar_si") is not None:
        doc.logica(f"Mostrar solo si {leer(q['mostrar_si'])}.")
    if q.get("opciones_desde"):
        doc.logica(f"Opciones: {_origen(q['opciones_desde'])}; las propias van al final.")
    if q.get("cascada_de"):
        doc.logica(f"En cascada de {q['cascada_de']}: se muestran las opciones cuyo padre es la respuesta.")
    if q.get("aleatorizar_opciones"):
        doc.logica("Las opciones rotan de un caso al siguiente (las fijas quedan en su lugar)." if q["aleatorizar_opciones"] == ROTAR
                   else "Las opciones se muestran en orden al azar (las fijas quedan en su lugar).")
    if q.get("opciones_al_azar"):
        doc.logica(f"Se muestran {q['opciones_al_azar']} opciones al azar, más las fijas.")
    if q.get("buscar") is True or (q.get("buscar") is None and t == "simple" and len(opciones_estaticas(d, q["id"])) > 30):
        doc.logica("En el puesto se elige con un buscador.")
    if "precargar" in q:
        pre = q["precargar"]
        doc.logica(f"Precargada con {'la propiedad ' + doc.etiquetas.get(pre['guia'], pre['guia']) if 'guia' in pre else 'la respuesta a ' + pre['pregunta']}; "
                   "el encuestador la confirma o la cambia.")
    if t == "formula":
        doc.logica(f"Se calcula: {leer(q.get('expresion'))}.")
    if t in ("simple", "multiple", "ranking", "grilla"):
        doc.tabla(["Código", "Opción", "Marcas y lógica"], [[str(o["codigo"]), o.get("texto", ""), _marcas(o, leer)] for o in q.get("opciones", [])])
    if t in ("grilla", "suma", "tabla"):
        if q.get("filas_desde"):
            doc.logica(f"Filas: {_origen(q['filas_desde'])}.")
        if "filas_veces" in q:
            v = q["filas_veces"]
            doc.logica(f"Filas: {v if isinstance(v, int) else leer(v)}, numeradas desde 1.")
        if q.get("aleatorizar_filas"):
            doc.logica("Las filas rotan de un caso al siguiente (las fijas quedan en su lugar)." if q["aleatorizar_filas"] == ROTAR
                       else "Las filas se muestran en orden al azar.")
        filas = q.get("filas", []) if q.get("filas_desde") or "filas_veces" in q else (filas_estaticas(d, q) or [])
        doc.tabla(["Código", "Fila", "Marcas y lógica"], [[str(f["codigo"]), f.get("texto", ""), _marcas(f, leer)] for f in filas])
    if t == "tabla":
        cols = []
        for c in q.get("columnas", []):
            det = [c["tipo"]] + [f"{k} {c[k]}" for k in ("minimo", "maximo", "decimales", "largo_maximo") if k in c]
            if "total" in c:
                det.append(f"suman {c['total']}")  # C86: la misma etiqueta que la pregunta suma
            if c.get("opciones"):
                det.append("; ".join(f"{o['codigo']} {o.get('texto', '')}" for o in c["opciones"]))
            if c.get("mostrar_si") is not None:
                det.append(f"solo si {leer(c['mostrar_si'])}")
            cols.append([c["id"], c.get("texto", ""), ", ".join(det)])
        doc.tabla(["Columna", "Encabezado", "Tipo y lógica"], cols)
    if q.get("error"):
        doc.logica(f"Mensaje de error: «{q['error']}».")


def _marcas(o: dict, leer) -> str:
    m = [x for x, k in (("otro (especificar)", "otro"), ("exclusiva", "exclusiva"), ("fija", "fija")) if o.get(k)]
    if o.get("padre") is not None:
        m.append(f"padre {o['padre']}")
    if o.get("ir_a"):
        m.append(f"salta a {o['ir_a']}")
    if o.get("mostrar_si") is not None:
        m.append(f"solo si {leer(o['mostrar_si'])}")
    return "; ".join(m)


# ───────────────────────────── salidas ─────────────────────────────

def _portada(c: dict) -> tuple[str, str]:
    estado = f"Versión {c['version']} · publicada el {c['publicado_en']:%d/%m/%Y}" if c.get("publicado_en") else f"Versión {c['version']} · BORRADOR"
    return f"{c['codigo']} · {c['estudio']}", estado


CSS = """body{font-family:Montserrat,Arial,sans-serif;color:#2b2b2b;max-width:820px;margin:2rem auto;padding:0 1rem;font-size:11pt}
h1{color:#e96436;margin-bottom:.2rem}h2{border-bottom:2px solid #e96436;padding-bottom:.2rem;margin-top:2rem}h3{color:#555;margin-top:1.3rem}
h4{margin:1rem 0 .3rem;font-size:10.5pt}.speech{background:#f6f6f6;border-left:3px solid #e96436;padding:.5rem .8rem}
.ayuda{color:#666;font-style:italic}.logica{color:#1d5c8f;font-size:9.5pt;margin:.2rem 0}
table{border-collapse:collapse;width:100%;margin:.4rem 0;font-size:9.5pt}td,th{border:1px solid #ddd;padding:.25rem .4rem;text-align:left;vertical-align:top}
th{background:#f0f0f0}.borrador{color:#c0392b;font-weight:800;letter-spacing:.2em}
.pie{position:fixed;bottom:0;left:0;right:0;text-align:center;font-size:8pt;color:#c0392b}
@media print{.no-imprimir{display:none}body{margin:0}}"""


MARCA_BORRADOR = "BORRADOR — no es la versión que se aplica"
# C81: la fuente de la plantilla, la misma que carga la administración. Sin red, el navegador cae a Arial.
FUENTES = {"Montserrat": "<link rel='stylesheet' href='https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700;800&display=swap'>"}
OSCURO = "#3A3838"   # --dark de web/css/equipos.css: el texto con plantilla


def _familia(pl: dict) -> str:
    return f"'{pl['tipografia']}',Arial,sans-serif" if pl["tipografia"] != "Arial" else "Arial,sans-serif"


def _css_plantilla(pl: dict) -> str:
    """Lo que la plantilla cambia del CSS de C39. Tipografía y color ya los validó la base (0038)."""
    col = pl["color"]
    return (f"\nbody{{font-family:{_familia(pl)};color:{OSCURO.lower()};padding-bottom:2.5rem}}h1{{color:{col}}}"
            f"h2{{border-bottom-color:{col}}}.speech{{border-left-color:{col}}}"
            ".logo{display:block;max-width:6cm;max-height:2.5cm;margin:0 0 1rem}"
            f".pie{{color:{OSCURO.lower()};background:#fff;padding:.2rem 0}}.pie .marca-borrador{{color:#c0392b;font-weight:700}}")


def a_html(doc: _Doc, c: dict, pl: dict | None = None) -> bytes:
    titulo, estado = _portada(c)
    borrador = not c.get("publicado_en")
    e = formato.escapar
    cabeza = f"{FUENTES.get(pl['tipografia'], '')}<style>{CSS}{_css_plantilla(pl)}</style>" if pl else f"<style>{CSS}</style>"
    partes = [f"<!doctype html><html lang='es'><head><meta charset='utf-8'><title>{e(titulo)}</title>{cabeza}</head><body>",
              "<p class='no-imprimir'><button onclick='print()'>Imprimir o guardar como PDF</button></p>"]
    if pl and pl.get("logo"):
        datos = base64.b64encode(pl["logo"]).decode()
        partes.append(f"<img class='logo' src='data:{pl['logo_tipo']};base64,{datos}' alt='{e(pl['pie'])}'>")
    partes += [f"<h1>{e(c['definicion'].get('nombre', ''))}</h1><p>{e(titulo)}</p>",
               f"<p class='{'borrador' if borrador else ''}'>{e(estado)}</p>"]
    if pl:
        # R81.1: el pie dice «Equipos Consultores»; en un borrador, además, la marca de R39.1.
        marca = f"<br><span class='marca-borrador'>{MARCA_BORRADOR}</span>" if borrador else ""
        partes.append(f"<div class='pie'>{e(pl['pie'])}{marca}</div>")
    elif borrador:
        partes.append("<div class='pie'>BORRADOR — no es la versión que se aplica</div>")
    for p in doc.piezas:
        if p[0] == "titulo":
            partes.append(f"<h{p[1]}>{e(p[2])}</h{p[1]}>")
        elif p[0] == "texto":
            partes.append(f"<p class='{p[1]}'>{formato.marcar(p[2])}</p>")
        elif p[0] == "logica":
            partes.append(f"<p class='logica'>↳ {e(p[2])}</p>")
        elif p[0] == "salto":
            partes.append("<div class='salto' style='page-break-before:always'></div>")
        elif p[0] == "tabla_literal":
            partes.append("<table class='anexo'><tr>" + "".join(f"<th>{e(h)}</th>" for h in p[1]) + "</tr>"
                          + "".join("<tr>" + "".join(f"<td>{e(x)}</td>" for x in f) + "</tr>" for f in p[2]) + "</table>")
        else:
            partes.append("<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in p[1]) + "</tr>"
                          + "".join("<tr>" + "".join(f"<td>{formato.marcar(x)}</td>" for x in f) + "</tr>" for f in p[2]) + "</table>")
    partes.append("</body></html>")
    return "".join(partes).encode("utf-8")


def _estilos_plantilla(w, pl: dict) -> None:
    """C81: la tipografía y el color de la plantilla en los estilos del Word. Poner font.name no alcanza: en
    los títulos el atributo de tema (w:asciiTheme) le gana a w:ascii, así que se sacan los de tema."""
    from docx.oxml.ns import qn
    from docx.shared import RGBColor

    color = RGBColor.from_string(pl["color"][1:].upper())
    for nombre in ("Normal", "Title", "Heading 1", "Heading 2", "Heading 3", "Heading 4"):
        st = w.styles[nombre]
        st.font.name = pl["tipografia"]
        rfonts = st.element.get_or_add_rPr().get_or_add_rFonts()
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            rfonts.attrib.pop(qn(a), None)
        st.font.color.rgb = RGBColor.from_string(OSCURO[1:]) if nombre == "Normal" else color
    # La raya bajo el título también es del color de la plantilla (en el tema venía azul).
    ppr = w.styles["Title"].element.pPr
    for borde in (ppr.findall(qn("w:pBdr") + "/" + qn("w:bottom")) if ppr is not None else []):
        borde.set(qn("w:color"), pl["color"][1:].upper())
        borde.attrib.pop(qn("w:themeColor"), None)


def a_docx(doc: _Doc, c: dict, pl: dict | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Emu, Pt, RGBColor

    titulo, estado = _portada(c)
    borrador = not c.get("publicado_en")
    w = Document()
    w.styles["Normal"].font.name = "Arial"
    w.styles["Normal"].font.size = Pt(10.5)
    if pl:
        _estilos_plantilla(w, pl)

    def rico(par, t: str, estilo: frozenset = frozenset()) -> None:
        for trozo, est in formato.trozos(formato.marcar(t)):
            if trozo == "\n":
                par.add_run().add_break()
                continue
            r = par.add_run(trozo)
            r.bold = "b" in est or "b" in estilo or None
            r.italic = "i" in est or "i" in estilo or None
            r.underline = "u" in est or None

    if pl and pl.get("logo"):
        # El logo en la portada, encima del título: a lo sumo 6 cm de ancho y 2,5 cm de alto.
        ancho = min(Cm(6), Emu(int(Cm(2.5) * pl["logo_ancho_px"] / pl["logo_alto_px"])))
        w.add_picture(io.BytesIO(pl["logo"]), width=ancho)
    w.add_heading(c["definicion"].get("nombre", ""), 0)
    w.add_paragraph(titulo)
    p = w.add_paragraph()
    r = p.add_run(estado)
    if pl:
        if borrador:
            r.bold = True
            r.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)
        # R81.1: el pie dice «Equipos Consultores»; en un borrador, además, la marca de R39.1.
        for s in w.sections:
            pie = s.footer.paragraphs[0]
            pie.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pie.text = pl["pie"]
            if borrador:
                pie.add_run().add_break()
                marca = pie.add_run(MARCA_BORRADOR)
                marca.bold = True
                marca.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)
    elif borrador:
        r.bold = True
        r.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)
        for s in w.sections:
            pie = s.footer.paragraphs[0]
            pie.text = "BORRADOR — no es la versión que se aplica"
    else:
        for s in w.sections:
            s.footer.paragraphs[0].text = f"{titulo} · {estado}"
    for x in doc.piezas:
        if x[0] == "titulo":
            w.add_heading(x[2], min(x[1] - 1, 4))
        elif x[0] == "texto":
            par = w.add_paragraph()
            rico(par, x[2], frozenset({"i"}) if x[1] == "ayuda" else frozenset())
        elif x[0] == "logica":
            par = w.add_paragraph()
            run = par.add_run(f"↳ {x[2]}")
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0x1D, 0x5C, 0x8F)
        elif x[0] == "salto":
            w.add_page_break()
        elif x[0] == "tabla_literal":
            t = w.add_table(rows=1, cols=len(x[1]))
            t.style = "Table Grid"
            for i, h in enumerate(x[1]):
                t.rows[0].cells[i].text = h
            for f in x[2]:
                cells = t.add_row().cells
                for i, v in enumerate(f):
                    cells[i].text = v
        else:
            t = w.add_table(rows=1, cols=len(x[1]))
            t.style = "Table Grid"
            for i, h in enumerate(x[1]):
                t.rows[0].cells[i].text = h
            for f in x[2]:
                cells = t.add_row().cells
                for i, v in enumerate(f):
                    rico(cells[i].paragraphs[0], v)
    out = io.BytesIO()
    w.save(out)
    return out.getvalue()


# ───────────────────────────── C82: el anexo de cambios ─────────────────────────────

ANEXO = "Anexo · Cambios desde la versión {n}"
_VERSION = re.compile(r"[vV]?([1-9][0-9]{0,8})")


def _y(xs: list) -> str:
    """«1», «1 y 2», «1, 2 y 3»."""
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


def version_desde(cur, c: dict, desde: str) -> dict:
    """R82.4: la versión `desde` del mismo cuestionario que la versión `c`, o un rechazo que dice cuál es el problema."""
    m = _VERSION.fullmatch((desde or "").strip())
    if not m:
        raise ErrorHttp(400, f"desde: «{desde}» no es un número de versión; se pide así: desde=3", {"desde": desde})
    n = int(m.group(1))
    # C106: las versiones son del cuestionario (base_id), no del estudio.
    a = db.uno(cur, "SELECT id, version, publicado_en, definicion FROM invoke.cuestionario WHERE base_id = %s AND version = %s",
               (c["base_id"], n))
    if a:
        return a
    hay = [r["version"] for r in db.todos(cur, "SELECT version FROM invoke.cuestionario WHERE base_id = %s ORDER BY version",
                                          (c["base_id"],))]
    raise ErrorHttp(422, f"desde: el estudio {c['codigo']} no tiene la versión {n}; sus versiones son {_y(hay)}",
                    {"desde": n, "versiones": hay})


def anexar_cambios(doc: _Doc, a: dict, c: dict, catalogo: list[dict]) -> list[dict]:
    """R82.1 a R82.3: al final, en página nueva, lo que cambió de la versión `a` a la exportada `c`, con las palabras
    de «Comparar con…» (mostrarComparacion). Las condiciones se leen con los operandos de la versión exportada,
    como el editor (operandosEditor con la definición en pantalla)."""
    b = c["definicion"]
    ops = lectura.operandos(b, [p for p in catalogo if p.get("activa", True)])
    cambios = comparar.comparar(a["definicion"], b, comparar.lector(ops))
    doc.salto()
    doc.titulo(2, ANEXO.format(n=a["version"]))
    if not cambios:
        doc.piezas.append(("texto", "", "No hay diferencias."))
        return cambios
    doc.piezas.append(("texto", "", f"De v{a['version']} a v{c['version']}: {comparar.texto_diferencias(len(cambios))}."))
    for x in cambios:
        e = comparar.encabezado(x)
        doc.titulo(4, f"{e['elemento']} {e['id']} · {e['detalle']}")
        doc.tabla_literal(["Campo", "Antes", "Después"],
                          [[comparar.str_js(y["campo"]), comparar.str_js(y["antes"]), comparar.str_js(y["despues"])] for y in x.get("cambios", [])])
    return cambios


def documento(cur, cuestionario_id: int, formato_: str, desde: str | None = None) -> tuple[bytes, str, str]:
    if formato_ not in ("docx", "html"):
        raise ErrorHttp(400, "formato: docx o html")
    doc, c = armar(cur, cuestionario_id)
    # R81.2: la plantilla se lee en cada exportación, sin caché: un cambio desde Administración se ve ya.
    pl = plantilla_documento.vigente(cur)
    nombre = f"{c['codigo']}-cuestionario-v{c['version']}{'' if c.get('publicado_en') else '-BORRADOR'}"
    if desde is not None:
        # R82.1: el anexo va solo si se pide; sin `desde`, el documento es el de siempre.
        a = version_desde(cur, c, desde)
        anexar_cambios(doc, a, c, propiedades.listar(cur, solo_activas=False))
        nombre += f"-cambios-desde-v{a['version']}"
    if formato_ == "html":
        return a_html(doc, c, pl), "text/html; charset=utf-8", f"{nombre}.html"
    return a_docx(doc, c, pl), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", f"{nombre}.docx"
