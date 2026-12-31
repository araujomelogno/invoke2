"""C47: armar un borrador de cuestionario desde un Word con la API de Claude.

Es la única parte del editor con costo por uso y la única que manda el contenido de un cliente a un
tercero, así que está apagada hasta que el despliegue configure el modelo (`INVOKE_CLAUDE_MODELO`) y la
clave (`ANTHROPIC_API_KEY`, desde Secret Manager: regla 11).

R47.1 El texto del .docx se extrae acá (párrafos y tablas, en orden) y se pide un cuestionario con salida
      estructurada contra `schemas/cuestionario.schema.json`. El esquema se adapta a lo que la salida
      estructurada acepta (`esquema_de_salida`); lo que se pierde en la adaptación (rangos, patrones,
      condicionales del esquema) lo vuelve a controlar `validar_definicion`.
R47.2 El resultado entra siempre como borrador, pasa por `validar_definicion` y por las referencias de C13
      como cualquier guardado, y nunca se publica solo. Si no valida, se le devuelven los errores al
      modelo una vez. Lo que el modelo no pudo interpretar vuelve en `no_interpretado`.
R47.3 Cada importación deja el hecho `cuestionario_importado`: quién, el estudio, el tamaño del documento
      y los tokens, aunque el resultado no haya servido (el costo existió igual).
"""
from __future__ import annotations

import base64
import copy
import io
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .. import db
from ..config import config
from ..dominio.cuestionario import validar_definicion
from ..enrutador import ErrorHttp
from . import cuestionarios

MAX_BYTES = 10 * 1024 * 1024
MAX_CARACTERES = 400_000
MAX_TOKENS = 64_000
INTENTOS = 2
BETA_FALLBACK = "server-side-fallback-2026-07-01"

_ESQUEMA = Path(__file__).resolve().parents[2] / "schemas" / "cuestionario.schema.json"
_EJEMPLO = Path(__file__).resolve().parents[2] / "schemas" / "ejemplos" / "satisfaccion_clientes.json"

# Palabras del esquema que la salida estructurada no acepta o que no hacen falta para guiar al modelo.
# Los controles que se pierden (rangos, patrones, if/then, not) los repite validar_definicion.
_FUERA = {"$schema", "$id", "title", "default", "if", "then", "else", "not", "minimum", "maximum",
          "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength", "pattern", "format", "maxItems"}

_NO_INTERPRETADO = {
    "type": "array",
    "description": "Lo que el Word dice y no se pudo pasar al cuestionario, o se pasó con una suposición.",
    "items": {
        "type": "object",
        "additionalProperties": False,
        "required": ["donde", "texto", "motivo"],
        "properties": {
            "donde": {"type": "string", "description": "El id de la pregunta o pantalla, o la sección del Word."},
            "texto": {"type": "string", "description": "El texto del Word tal como está."},
            "motivo": {"type": "string", "description": "Por qué no se pudo interpretar o qué se supuso."},
        },
    },
}

INSTRUCCIONES = """Sos un asistente que pasa cuestionarios de encuestas telefónicas escritos en Word al formato \
JSON de INVOKE (CATI de Equipos Consultores, Uruguay). Respondés solo con el JSON pedido.

Reglas:
- Respetá el orden del Word: cada pregunta en el orden en que aparece. No inventes preguntas, opciones ni \
textos; copiá los textos tal como están (sin numeración ni instrucciones al encuestador mezcladas).
- Los ids de las preguntas son los del Word (P1, P2, P3a…) si los tiene; si no, P1, P2… Los ids no llevan \
espacios ni corchetes. Cada pantalla tiene un id propio (S_ más el id de su primera pregunta) y, salvo que \
el Word agrupe preguntas, lleva una sola pregunta. Los bloques siguen las secciones del Word.
- Tipos: una sola respuesta → "simple"; varias → "multiple"; varias afirmaciones con la misma escala → \
"grilla" (filas y opciones); número → "numero"; texto abierto → "texto". Los códigos de opción son los del \
Word; si no los tiene, 1, 2, 3… y 99 para "No sabe / No contesta" (con "fija": true). "Otro (especificar)" \
lleva "otro": true.
- Un filtro ("si contestó 1 en P3, pasar a P7"; "solo a los que…") se arma con "mostrar_si" en la pregunta \
o con "siguiente" en la pantalla, usando expresiones como {"op": "==", "args": [{"var": "P3"}, "1"]}. Los \
códigos se comparan como texto. Un filtro que termina la entrevista va con "fin": 20 (Filtrada).
- Las instrucciones al encuestador ("leer opciones", "no leer", "espontánea") van en "ayuda".
- Un texto que se le lee al entrevistado y no pregunta nada (la presentación de una sección, una aclaración \
antes de un bloque) es un "enunciado", con id E1, E2… y solo "texto", "ayuda" o "mostrar_si": no lleva \
opciones ni "obligatoria", y nada puede nombrarlo en un filtro. Las instrucciones al encuestador siguen yendo \
en "ayuda" de la pregunta.
- "Rotar opciones", "opciones rotadas" o "ROTAR" en un Word quieren decir que el orden cambia de un caso a \
otro: "aleatorizar_opciones": true (lo mismo con filas, preguntas de una pantalla y pantallas de un bloque, con \
"aleatorizar": true). El valor "rotar" (reparto cíclico entre los casos) va solo si el Word pide explícitamente \
rotación cíclica o balanceada.
- Si algo del Word no se puede representar o es ambiguo (un filtro mal escrito, una pregunta sin opciones, \
un salto a una pregunta que no existe, una rotación que no se entiende), no lo adivines: dejá la pregunta \
lo más simple posible y anotalo en "no_interpretado" con dónde está, el texto del Word y el motivo.
- No uses {guia.x} salvo que el Word nombre un dato de la muestra entre llaves.

Este es un cuestionario de ejemplo en el formato:
"""


# ───────────────────────────── esquema ─────────────────────────────

def _adaptar(nodo: Any) -> Any:
    if isinstance(nodo, list):
        return [_adaptar(x) for x in nodo]
    if not isinstance(nodo, dict):
        return nodo
    out: dict[str, Any] = {}
    for k, v in nodo.items():
        if k in _FUERA:
            continue
        if k == "properties":
            out[k] = {nombre: _adaptar(sub) for nombre, sub in v.items()}
        elif k == "oneOf":
            out["anyOf"] = _adaptar(v)
        elif k == "allOf":
            for parte in v:  # un allOf de restricciones: se mezclan las propiedades, el resto lo valida Python
                for kk, vv in _adaptar(parte).items():
                    if kk == "properties":
                        out.setdefault("properties", {}).update(vv)
                    elif kk not in out and kk != "anyOf":
                        out[kk] = vv
        elif k == "type" and isinstance(v, list):
            out["anyOf"] = [{"type": t} for t in v]
        elif k == "minItems":
            if v <= 1:
                out[k] = v
        else:
            out[k] = _adaptar(v)
    # una alternativa que solo exige campos (oneOf de "required") no describe un tipo: se descarta
    if "anyOf" in out and all(set(a) <= {"required"} for a in out["anyOf"] if isinstance(a, dict)):
        del out["anyOf"]
    if out.get("type") == "object" and "properties" in out:
        out["additionalProperties"] = False
    return out


@lru_cache(maxsize=1)
def esquema_cuestionario() -> dict:
    return json.loads(_ESQUEMA.read_text(encoding="utf-8"))


def esquema_de_salida(estricto: bool = True) -> dict:
    """El esquema que se pide a la salida estructurada: el cuestionario y lo no interpretado.

    Con `estricto=False`, el cuestionario va como texto JSON: es la red si la API rechaza el esquema
    adaptado (lo que acepta la salida estructurada cambia con el tiempo).
    """
    base = _adaptar(copy.deepcopy(esquema_cuestionario()))
    defs = base.pop("$defs", {})
    cuestionario = base if estricto else {"type": "string", "description": "El cuestionario como texto JSON."}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["definicion" if estricto else "definicion_json", "no_interpretado"],
        "properties": {("definicion" if estricto else "definicion_json"): cuestionario, "no_interpretado": _NO_INTERPRETADO},
        **({"$defs": defs} if estricto else {}),
    }


# ───────────────────────────── el Word ─────────────────────────────

def extraer_texto(contenido: bytes) -> str:
    """Párrafos y tablas del .docx en el orden del documento. Los títulos llevan #, las listas un guion."""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        doc = Document(io.BytesIO(contenido))
    except Exception as e:  # noqa: BLE001 — python-docx lanza varias clases según cómo esté roto el zip
        raise ErrorHttp(422, f"no se pudo leer el Word: {e.__class__.__name__}") from e
    lineas: list[str] = []
    for hijo in doc.element.body.iterchildren():
        etiqueta = hijo.tag.rsplit("}", 1)[-1]
        if etiqueta == "p":
            p = Paragraph(hijo, doc)
            texto = p.text.strip()
            if not texto:
                continue
            estilo = (p.style.name if p.style is not None else "") or ""
            if estilo.lower().startswith(("heading", "título", "titulo", "title")):
                lineas.append(f"\n# {texto}")
            elif "list" in estilo.lower() or "lista" in estilo.lower() or p._p.pPr is not None and p._p.pPr.numPr is not None:
                lineas.append(f"- {texto}")
            else:
                lineas.append(texto)
        elif etiqueta == "tbl":
            for fila in Table(hijo, doc).rows:
                celdas, previa = [], None
                for c in fila.cells:
                    if c._tc is previa:  # celdas combinadas: python-docx repite la misma
                        continue
                    previa = c._tc
                    celdas.append(" ".join(c.text.split()))
                lineas.append("| " + " | ".join(celdas) + " |")
    return "\n".join(lineas).strip()


# ───────────────────────────── la API ─────────────────────────────

def _cliente():
    import anthropic

    return anthropic.Anthropic()


def _pedir(cliente, modelo: str, esfuerzo: str, mensajes: list, estricto: bool):
    sistema = [{"type": "text", "text": INSTRUCCIONES + _EJEMPLO.read_text(encoding="utf-8"),
                "cache_control": {"type": "ephemeral"}}]
    with cliente.beta.messages.stream(
        model=modelo,
        max_tokens=MAX_TOKENS,
        system=sistema,
        messages=mensajes,
        thinking={"type": "adaptive"},
        output_config={"effort": esfuerzo, "format": {"type": "json_schema", "schema": esquema_de_salida(estricto)}},
        betas=[BETA_FALLBACK],
        fallbacks="default",
    ) as stream:
        return stream.get_final_message()


def _leer(respuesta, estricto: bool) -> tuple[dict | None, list[dict], str | None]:
    """(definición, no interpretado, error)."""
    if respuesta.stop_reason == "refusal":
        return None, [], "la API no quiso procesar este documento"
    if respuesta.stop_reason == "max_tokens":
        return None, [], "el cuestionario es demasiado largo para armarlo de una vez: partí el Word en secciones"
    texto = next((b.text for b in respuesta.content if getattr(b, "type", None) == "text"), None)
    if texto is None:
        return None, [], "la API no devolvió un cuestionario"
    try:
        datos = json.loads(texto)
        definicion = datos["definicion"] if estricto else json.loads(datos["definicion_json"])
    except (ValueError, KeyError, TypeError):
        return None, [], "la API devolvió un JSON que no se pudo leer"
    if not isinstance(definicion, dict):
        return None, [], "la API devolvió un cuestionario que no es un objeto"
    return definicion, list(datos.get("no_interpretado") or []), None


def _uso(respuesta) -> tuple[int, int]:
    u = getattr(respuesta, "usage", None)
    if u is None:
        return 0, 0
    entrada = sum(int(getattr(u, k, 0) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return entrada, int(getattr(u, "output_tokens", 0) or 0)


def armar(texto: str, nombre: str, cliente=None, modelo: str | None = None, esfuerzo: str | None = None) -> dict:
    """Le pide el cuestionario a la API. Devuelve la definición (o None), lo no interpretado, los errores
    del último intento y el uso. No toca la base."""
    cfg = config()
    modelo = modelo or cfg.claude_modelo
    esfuerzo = esfuerzo or cfg.claude_esfuerzo
    cliente = cliente or _cliente()
    mensajes: list = [{"role": "user", "content":
                       f"Pasá este cuestionario al formato. El archivo se llama «{nombre}».\n\n<word>\n{texto}\n</word>"}]
    estricto = True
    uso = {"tokens_entrada": 0, "tokens_salida": 0, "intentos": 0, "modelo": modelo}
    definicion, no_interpretado, errores = None, [], []
    while uso["intentos"] < INTENTOS:
        try:
            respuesta = _pedir(cliente, modelo, esfuerzo, mensajes, estricto)
        except Exception as e:  # noqa: BLE001
            import anthropic

            if estricto and isinstance(e, anthropic.BadRequestError) and "schema" in str(e).lower():
                estricto = False  # la API no aceptó el esquema adaptado: se pide como texto y se valida acá
                continue
            if isinstance(e, anthropic.AuthenticationError):
                raise ErrorHttp(503, "la clave de la API de Claude no es válida: revisá el secreto") from e
            if isinstance(e, anthropic.APIError):
                raise ErrorHttp(502, f"la API de Claude no respondió: {e.__class__.__name__}") from e
            raise
        uso["intentos"] += 1
        entrada, salida = _uso(respuesta)
        uso["tokens_entrada"] += entrada
        uso["tokens_salida"] += salida
        uso["modelo"] = getattr(respuesta, "model", modelo) or modelo
        definicion, no_interpretado, error = _leer(respuesta, estricto)
        if error:
            errores = [error]
            break
        errores = validar_definicion(definicion)
        if not errores:
            break
        mensajes += [{"role": "assistant", "content": respuesta.content},
                     {"role": "user", "content": "El cuestionario no cumple el esquema. Corregí estos errores y devolvelo "
                                                  "completo otra vez:\n- " + "\n- ".join(errores[:40])}]
    return {"definicion": definicion if not errores else None, "no_interpretado": no_interpretado,
            "errores": errores, **uso}


def preparar(cur, estudio_id: int, datos: dict) -> dict:
    """Todo lo que se controla antes de llamar a la API: configuración, estudio, archivo y borrador.

    Es la primera de tres partes. `armar` va fuera de toda transacción (tarda minutos) y `registrar`
    guarda en otra transacción corta: así una importación no tiene una conexión de la base tomada
    mientras espera a la API (DI-145)."""
    cfg = config()
    if not cfg.claude_modelo:
        raise ErrorHttp(503, "armar desde Word no está configurado en este despliegue (falta INVOKE_CLAUDE_MODELO)")
    estudio = db.uno(cur, "SELECT id, codigo FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not estudio:
        raise ErrorHttp(404, "estudio inexistente")
    nombre = str(datos.get("nombre") or "cuestionario.docx")[:200]
    if not nombre.lower().endswith(".docx"):
        raise ErrorHttp(422, "tiene que ser un .docx (Word 2007 o posterior); un .doc se guarda como .docx desde Word")
    try:
        contenido = base64.b64decode(datos.get("contenido") or "", validate=True)
    except ValueError as e:
        raise ErrorHttp(400, "el contenido no es base64") from e
    if not contenido:
        raise ErrorHttp(422, "el Word está vacío")
    if len(contenido) > MAX_BYTES:
        raise ErrorHttp(413, f"el Word pesa más de {MAX_BYTES // (1024 * 1024)} MB")
    _sin_borrador_que_pisar(cur, estudio_id, datos)
    texto = extraer_texto(contenido)
    if not texto:
        raise ErrorHttp(422, "el Word no tiene texto")
    if len(texto) > MAX_CARACTERES:
        raise ErrorHttp(413, "el Word es demasiado largo para armarlo de una vez: partí el cuestionario en secciones")
    return {"nombre": nombre, "bytes": len(contenido), "texto": texto, "reemplazar": bool(datos.get("reemplazar"))}


def _sin_borrador_que_pisar(cur, estudio_id: int, datos: dict) -> None:
    # C106: el borrador del cuestionario que usa el estudio (las versiones son del cuestionario).
    borrador = db.uno(cur, """SELECT q.version FROM invoke.cuestionario q
                              JOIN invoke.estudio_cuestionario_vigente ec ON ec.base_id = q.base_id
                              WHERE ec.estudio_id = %s AND q.publicado_en IS NULL
                              ORDER BY q.version DESC LIMIT 1""", (estudio_id,))
    if borrador and not datos.get("reemplazar"):
        raise ErrorHttp(409, f"el estudio ya tiene un borrador (versión {borrador['version']}): el Word lo reemplazaría",
                        {"borrador": borrador["version"]})


def registrar(cur, estudio_id: int, preparado: dict, r: dict, autor: str) -> dict:
    """Guarda el borrador, si salió uno válido, y deja el hecho con lo que costó (R47.3).

    Si mientras se esperaba a la API alguien abrió un borrador y no se pidió reemplazarlo, no se pisa:
    el hecho queda igual, sin cuestionario, porque los tokens se gastaron."""
    guardado, errores = None, list(r["errores"])
    if r["definicion"] is not None:
        try:
            _sin_borrador_que_pisar(cur, estudio_id, preparado)
            guardado = cuestionarios.guardar(cur, estudio_id, r["definicion"], autor)
        except ErrorHttp as e:
            errores = [e.mensaje]
    db.evento(cur, "cuestionario_importado", estudio_id=estudio_id, autor=autor, datos={
        "archivo": preparado["nombre"], "bytes": preparado["bytes"], "caracteres": len(preparado["texto"]),
        "tokens_entrada": r["tokens_entrada"], "tokens_salida": r["tokens_salida"], "intentos": r["intentos"],
        "modelo": r["modelo"], "cuestionario_id": guardado["id"] if guardado else None,
        "version": guardado["version"] if guardado else None, "no_interpretado": len(r["no_interpretado"]),
        "errores": errores[:20],
    })
    return {
        "cuestionario": guardado,
        "no_interpretado": r["no_interpretado"],
        "errores": errores,
        "tokens": {"entrada": r["tokens_entrada"], "salida": r["tokens_salida"]},
        "intentos": r["intentos"],
    }


def importar(cur, estudio_id: int, datos: dict, autor: str, cliente=None) -> dict:
    """R47.1–R47.3 en una sola transacción. `datos`: {nombre, contenido (base64 del .docx), reemplazar}.
    La API usa `importar_en_tres_pasos`, que no tiene la base tomada mientras espera."""
    preparado = preparar(cur, estudio_id, datos)
    return registrar(cur, estudio_id, preparado, armar(preparado["texto"], preparado["nombre"], cliente=cliente), autor)


def importar_en_tres_pasos(transaccion, estudio_id: int, datos: dict, autor: str, cliente=None) -> dict:
    """Lo mismo que `importar`, con una transacción corta antes y otra después de la llamada a la API."""
    with transaccion() as cur:
        preparado = preparar(cur, estudio_id, datos)
    r = armar(preparado["texto"], preparado["nombre"], cliente=cliente)
    with transaccion() as cur:
        return registrar(cur, estudio_id, preparado, r, autor)
