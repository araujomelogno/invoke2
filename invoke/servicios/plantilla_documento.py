"""C81 (R39.5 → R81.1 a R81.3): la plantilla institucional del documento del cuestionario.

Logo, tipografía, color y pie del Word y del PDF de C39 (invoke/servicios/documento.py). Se cargan desde
Administración → Plantilla del documento y viven en invoke.plantilla_documento, una tabla de solo agregar:
cada cambio es una fila nueva y la vigente es la última. No hay caché: cada exportación lee la vigente, así
que un cambio del pie o del logo se ve en la próxima exportación sin desplegar (R81.2).

Sin plantilla (la tabla vacía, o la última fila con activa = false) el documento sale con el formato de C39
(R81.3). «Plantilla» a secas es la del discado (telefonia.py): esta es la del documento.

Las invariantes (tipos y tamaño del logo, firma del archivo, tipografía, color, pie de una línea y sin
caracteres de control) las comprueba la base; acá solo se lee la imagen para saber su tamaño en píxeles y se
traducen los rechazos de la base a un 400 legible.
"""
from __future__ import annotations

import base64
import binascii
from typing import Any

import psycopg

from .. import db
from ..enrutador import ErrorHttp

TIPOGRAFIAS = ("Montserrat", "Arial")
PIE_DEFECTO = "Equipos Consultores"
COLOR_DEFECTO = "#E96436"
TIPOGRAFIA_DEFECTO = "Montserrat"
MAX_LOGO_BYTES = 1024 * 1024
TIPOS_LOGO = ("image/png", "image/jpeg")

# Los CHECK de 0038, por nombre, en castellano.
_RECHAZOS = {
    "plantilla_documento_pie_check": "el pie tiene que tener entre 1 y 200 caracteres, en una sola línea y sin caracteres de control",
    "plantilla_documento_tipografia_check": f"la tipografía tiene que ser una de {', '.join(TIPOGRAFIAS)}",
    "plantilla_documento_color_check": "el color tiene que ser #RRGGBB",
    "plantilla_documento_logo_check": "el logo pesa más de 1 MB",
    "plantilla_documento_logo_tipo_check": "el logo tiene que ser PNG o JPEG",
    "plantilla_documento_logo_firma": "el archivo no es la imagen que dice ser: el logo tiene que ser PNG o JPEG",
    "plantilla_documento_logo_completo": "al logo le falta el tipo o el tamaño",
}

_COLUMNAS = "id, activa, logo, logo_tipo, logo_ancho_px, logo_alto_px, tipografia, color, pie, creado_por, creado_en"


def _ultima(cur) -> dict | None:
    return db.uno(cur, f"SELECT {_COLUMNAS} FROM invoke.plantilla_documento_vigente")


def vigente(cur) -> dict | None:
    """La plantilla que se aplica a la próxima exportación, o None si no hay (R81.3)."""
    p = _ultima(cur)
    if not p or not p["activa"]:
        return None
    if p["logo"] is not None:
        p["logo"] = bytes(p["logo"])
    return p


def ver(cur) -> dict:
    """Lo que muestra Administración: la última fila (activa o no) con el logo como data URI, o los valores
    por defecto si nunca se cargó una."""
    p = db.uno(cur, f"""SELECT {', '.join('p.' + c for c in _COLUMNAS.split(', '))}, u.nombre AS creado_por_nombre
                        FROM invoke.plantilla_documento_vigente p LEFT JOIN invoke.usuario u ON u.uid = p.creado_por""")
    if not p:
        return {"activa": False, "pie": PIE_DEFECTO, "tipografia": TIPOGRAFIA_DEFECTO, "color": COLOR_DEFECTO, "logo": None,
                "logo_tipo": None, "logo_ancho_px": None, "logo_alto_px": None, "logo_bytes": None,
                "creado_por": None, "creado_en": None, "tipografias": list(TIPOGRAFIAS)}
    logo = bytes(p["logo"]) if p["logo"] is not None else None
    return {"activa": p["activa"], "pie": p["pie"], "tipografia": p["tipografia"], "color": p["color"],
            "logo": f"data:{p['logo_tipo']};base64,{base64.b64encode(logo).decode()}" if logo else None,
            "logo_tipo": p["logo_tipo"], "logo_ancho_px": p["logo_ancho_px"], "logo_alto_px": p["logo_alto_px"],
            "logo_bytes": len(logo) if logo else None, "creado_por": p["creado_por_nombre"] or p["creado_por"],
            "creado_en": p["creado_en"], "tipografias": list(TIPOGRAFIAS)}


def leer_logo(b64: Any) -> tuple[bytes, str, int, int]:
    """El logo que sube Administración (base64): (bytes, tipo, ancho px, alto px). Solo PNG o JPEG de hasta
    1 MB; el tamaño en píxeles lo lee python-docx, que es quien lo va a poner en el Word."""
    if not isinstance(b64, str) or not b64:
        raise ErrorHttp(400, "el logo tiene que venir en base64")
    try:
        crudo = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise ErrorHttp(400, "el logo no es base64") from e
    if not crudo:
        raise ErrorHttp(400, "el logo está vacío")
    if len(crudo) > MAX_LOGO_BYTES:
        raise ErrorHttp(400, "el logo pesa más de 1 MB")
    from docx.image.image import Image

    try:
        img = Image.from_blob(crudo)
    except Exception as e:  # noqa: BLE001 — python-docx lanza distintos errores según cómo esté rota la imagen
        raise ErrorHttp(400, "el logo no es una imagen PNG o JPEG") from e
    if img.content_type not in TIPOS_LOGO:
        raise ErrorHttp(400, "el logo tiene que ser PNG o JPEG")
    if img.px_width <= 0 or img.px_height <= 0:
        raise ErrorHttp(400, "el logo no tiene tamaño")
    return crudo, img.content_type, img.px_width, img.px_height


def _insertar(cur, fila: dict) -> None:
    try:
        with cur.connection.transaction():
            cur.execute("""INSERT INTO invoke.plantilla_documento
                             (activa, logo, logo_tipo, logo_ancho_px, logo_alto_px, tipografia, color, pie, creado_por)
                           VALUES (%(activa)s, %(logo)s, %(logo_tipo)s, %(logo_ancho_px)s, %(logo_alto_px)s, %(tipografia)s,
                                   %(color)s, %(pie)s, %(creado_por)s)""", fila)
    except psycopg.errors.CheckViolation as e:
        raise ErrorHttp(400, _RECHAZOS.get(e.diag.constraint_name or "", "la plantilla no es válida")) from e
    except psycopg.errors.NotNullViolation as e:
        raise ErrorHttp(400, f"falta {e.diag.column_name}") from e


def guardar(cur, datos: Any, uid: str) -> dict:
    """R81.2: una plantilla nueva, activa. Lo que no viene se conserva de la última; con «logo»: null se quita
    el logo y con «logo»: «<base64>» se reemplaza."""
    if not isinstance(datos, dict):
        raise ErrorHttp(400, "se espera un objeto")
    previa = _ultima(cur) or {"logo": None, "logo_tipo": None, "logo_ancho_px": None, "logo_alto_px": None,
                              "tipografia": TIPOGRAFIA_DEFECTO, "color": COLOR_DEFECTO, "pie": PIE_DEFECTO}
    fila = {k: previa[k] for k in ("logo", "logo_tipo", "logo_ancho_px", "logo_alto_px", "tipografia", "color", "pie")}
    for k in ("pie", "tipografia", "color"):
        if k in datos:
            if not isinstance(datos[k], str):
                raise ErrorHttp(400, f"{k}: se espera un texto")
            fila[k] = datos[k].strip()
    if "logo" in datos:
        if datos["logo"] is None:
            fila.update(logo=None, logo_tipo=None, logo_ancho_px=None, logo_alto_px=None)
        else:
            crudo, tipo, ancho, alto = leer_logo(datos["logo"])
            fila.update(logo=crudo, logo_tipo=tipo, logo_ancho_px=ancho, logo_alto_px=alto)
    _insertar(cur, dict(fila, activa=True, creado_por=uid))
    return ver(cur)


def quitar(cur, uid: str) -> dict:
    """R81.3: sin plantilla, el documento vuelve al formato de C39. La fila nueva conserva el logo y el pie de
    la anterior, así que volver a guardar los restaura."""
    previa = _ultima(cur)
    if previa is None or not previa["activa"]:
        return ver(cur)
    fila = {k: previa[k] for k in ("logo", "logo_tipo", "logo_ancho_px", "logo_alto_px", "tipografia", "color", "pie")}
    _insertar(cur, dict(fila, activa=False, creado_por=uid))
    return ver(cur)
