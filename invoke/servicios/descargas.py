"""C20: descarga de grabaciones desde la sala (R20.1 a R20.8 de
specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).

La API arma y valida el pedido (las reglas viven en la base, `0025`), lo encola y le avisa al
trabajo `services/descargas` (Cloud Run Job) que hay algo para armar. El trabajo deja los ZIP en un
bucket propio, que los borra a las 24 horas por su regla de ciclo de vida; la consola pide el
enlace firmado, que nunca dura más que el pedido.
"""
from __future__ import annotations

import datetime as dt
import logging
import os

from .. import db
from ..enrutador import ErrorHttp, Usuario

log = logging.getLogger("invoke.descargas")

FORMATOS = ("wav", "mp3")
CLAVES_LISTA = {"disp_tel": int, "disp_enc": int, "encuestadores": str}
CLAVES_TEXTO = ("numero_llamado", "numero_original")


def filtro_de(d: dict) -> dict:
    """El filtro tal como se guarda: solo las claves conocidas y sin vacíos (R20.1)."""
    f: dict = {}
    for k in ("desde", "hasta"):
        v = str(d.get(k) or "").strip()
        if not v:
            raise ErrorHttp(400, "el rango de fechas es obligatorio")
        try:
            dt.date.fromisoformat(v)
        except ValueError:
            raise ErrorHttp(400, f"la fecha «{v}» no es válida (AAAA-MM-DD)") from None
        f[k] = v
    for k, tipo in CLAVES_LISTA.items():
        vals = d.get(k) or []
        if not isinstance(vals, list):
            vals = [vals]
        try:
            vals = sorted({tipo(v) for v in vals if str(v).strip() != ""})
        except (TypeError, ValueError):
            raise ErrorHttp(400, f"valor inválido en {k}") from None
        if vals:
            f[k] = vals
    for k in CLAVES_TEXTO:
        v = str(d.get(k) or "").strip()
        if v:
            f[k] = v
    if d.get("caso") not in (None, ""):
        try:
            f["caso"] = int(d["caso"])
        except (TypeError, ValueError):
            raise ErrorHttp(400, "el caso del filtro no es un número") from None
    return f


def _formato(formato: str | None) -> str:
    formato = (formato or "wav").lower()
    if formato not in FORMATOS:
        raise ErrorHttp(400, "el formato es wav o mp3")
    return formato


def _estudio(cur, estudio_id: int) -> dict:
    e = db.uno(cur, """SELECT id, codigo, nombre, modo_discado, muestreo_grabacion, version_diccionario
                       FROM invoke.estudio WHERE id = %s""", (estudio_id,))
    if not e:
        raise ErrorHttp(404, "estudio inexistente")
    return e


def opciones(cur, estudio_id: int, caso: int | None = None) -> dict:
    """Lo que se puede elegir en el pedido: las disposiciones del diccionario del estudio y los
    encuestadores que llamaron en él o están asignados, incluidos los inactivos (R19.2).

    Con `caso` (R20.8, el atajo desde la ficha), también el rango de fechas de sus llamadas
    conectadas, para que el pedido salga armado con todas las de ese caso."""
    e = _estudio(cur, estudio_id)
    ver = e["version_diccionario"]
    rango = None
    if caso is not None:
        rango = db.uno(cur, """
            SELECT min((o.ocurrido_en AT TIME ZONE es.zona_horaria)::date)::text AS desde,
                   max((o.ocurrido_en AT TIME ZONE es.zona_horaria)::date)::text AS hasta, count(*)::int AS llamadas
            FROM invoke.evento o JOIN invoke.estudio es ON es.id = o.estudio_id
            WHERE o.tipo = 'llamada_originada' AND o.caso_id = %s AND o.estudio_id = %s
              AND EXISTS (SELECT 1 FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_conectada')""",
                       (caso, estudio_id))
        c = db.uno(cur, "SELECT id, identificador FROM invoke.caso WHERE id = %s AND estudio_id = %s", (caso, estudio_id))
        if not c:
            raise ErrorHttp(404, "ese caso no es de este estudio")
        rango = {**rango, "caso": c["id"], "identificador": c["identificador"]}
    return {
        "caso": rango,
        "estudio": {k: e[k] for k in ("id", "codigo", "nombre", "modo_discado")} | {"muestreo_grabacion": float(e["muestreo_grabacion"])},
        "telefono": db.todos(cur, "SELECT codigo, etiqueta FROM invoke.disposicion_telefono WHERE version_diccionario = %s ORDER BY codigo", (ver,)),
        "encuesta": db.todos(cur, "SELECT codigo, etiqueta FROM invoke.disposicion_encuesta WHERE version_diccionario = %s ORDER BY codigo", (ver,)),
        "encuestadores": db.todos(cur, """
            SELECT u.uid, u.nombre, u.activo FROM invoke.usuario u
            WHERE u.uid IN (SELECT eu.usuario_uid FROM invoke.estudio_usuario eu WHERE eu.estudio_id = %s
                            UNION
                            SELECT p.usuario_uid FROM invoke.evento o JOIN invoke.participante p ON p.id = o.participante_id
                            WHERE o.tipo = 'llamada_originada' AND o.estudio_id = %s AND p.usuario_uid IS NOT NULL)
            ORDER BY u.activo DESC, u.nombre""", (estudio_id, estudio_id)),
    }


def resumen(cur, estudio_id: int, d: dict) -> dict:
    """R20.1: antes de confirmar, cuántas grabaciones, cuántos minutos, cuánto pesa y cuántas
    llamadas del filtro no tienen grabación (por el muestreo o porque todavía no se subieron)."""
    e = _estudio(cur, estudio_id)
    f, formato = filtro_de(d), _formato(d.get("formato"))
    r = db.uno(cur, "SELECT * FROM invoke.resumen_descarga(%s, %s, %s)", (estudio_id, db.Jsonb(f), formato))
    return {**r, "minutos": round(r["segundos"] / 60, 1), "formato": formato, "filtro": f,
            "muestreo_grabacion": float(e["muestreo_grabacion"]), "modo_discado": e["modo_discado"]}


def pedir(cur, u: Usuario, estudio_id: int, d: dict) -> dict:
    _estudio(cur, estudio_id)
    f, formato = filtro_de(d), _formato(d.get("formato"))
    did = db.uno(cur, "SELECT invoke.pedir_descarga(%s, %s, %s, %s) AS id", (estudio_id, u.uid, db.Jsonb(f), formato))["id"]
    return de(cur, u, did)


def _fila(f: dict) -> dict:
    ahora = dt.datetime.now(dt.timezone.utc)
    vencida = f["estado"] == "lista" and f["vence_en"] is not None and f["vence_en"] <= ahora
    partes = [{"numero": i + 1, "bytes": p.get("bytes"), "grabaciones": p.get("grabaciones"), "nombre": p.get("nombre")}
              for i, p in enumerate(f.pop("partes") or [])]
    return {**f, "partes": partes, "vencida": vencida}


# C55: un detalle de todo el sistema no tiene estudio («sistema» en la lista).
_SELECT = """SELECT d.id, d.estudio_id, COALESCE(e.codigo, 'sistema') AS estudio, d.tipo, d.pedido_por, d.pedido_en, d.filtro, d.formato, d.grabaciones,
                    d.bytes_estimados, d.estado, d.progreso, d.lista_en, d.vence_en, d.partes, d.error, d.intentos,
                    d.tomado_en, d.avanzado_en
             FROM invoke.descarga d LEFT JOIN invoke.estudio e ON e.id = d.estudio_id"""


def de(cur, u: Usuario, did: int) -> dict:
    f = db.uno(cur, _SELECT + " WHERE d.id = %s", (did,))
    if not f or (f["pedido_por"] != u.uid and not u.tiene("administrador")):
        raise ErrorHttp(404, "pedido de descarga inexistente")
    return _fila(f)


def mias(cur, u: Usuario, limite: int = 50) -> list[dict]:
    """R20.2: «Mis descargas», lo último primero."""
    return [_fila(f) for f in db.todos(cur, _SELECT + " WHERE d.pedido_por = %s ORDER BY d.id DESC LIMIT %s", (u.uid, limite))]


def hay_trabado(filas: list[dict]) -> bool:
    """Un pedido en cola hace más de 2 minutos, o armando sin avanzar hace más de 15: el trabajo no
    arrancó o se cayó. Mirar la lista lo vuelve a lanzar (DI-107)."""
    ahora = dt.datetime.now(dt.timezone.utc)
    for f in filas:
        if f["estado"] == "en_cola" and ahora - f["pedido_en"] > dt.timedelta(minutes=2):
            return True
        if f["estado"] == "armando" and ahora - (f["avanzado_en"] or f["tomado_en"] or ahora) > dt.timedelta(minutes=15):
            return True
    return False


def reintentar(cur, u: Usuario, did: int) -> dict:
    de(cur, u, did)
    cur.execute("SELECT invoke.reintentar_descarga(%s, %s)", (did, u.uid))
    return de(cur, u, did)


def enlace(cur, u: Usuario, did: int, parte: int = 1) -> dict:
    """R20.4 y R20.5: la URL firmada de una parte. Cada enlace es un hecho; vale hasta que vence el
    pedido (24 horas después de quedar listo), nunca más."""
    d = de(cur, u, did)
    vence = db.uno(cur, "SELECT invoke.enlace_descarga(%s, %s, %s) AS v", (did, u.uid, parte))["v"]
    obj = db.uno(cur, "SELECT partes -> (%s - 1) AS p FROM invoke.descarga WHERE id = %s", (parte, did))["p"]
    segundos = int((vence - dt.datetime.now(dt.timezone.utc)).total_seconds())
    if segundos <= 0:
        raise ErrorHttp(409, "vencido, pedilo de nuevo")
    from .grabaciones import url_firmada

    url = url_firmada(f"gs://{obj['bucket']}/{obj['objeto']}", segundos=segundos, descargar_como=obj["nombre"])
    return {"url": url, "vence_en": vence, "parte": parte, "nombre": obj["nombre"], "estudio": d["estudio"]}


def lanzar_trabajo() -> bool:
    """Le avisa al Cloud Run Job que hay algo en la cola. Si no se puede, el pedido espera: mirar
    «Mis descargas» lo vuelve a intentar. Sin `DESCARGAS_JOB` (desarrollo, tests) no hace nada."""
    nombre = os.environ.get("DESCARGAS_JOB", "").strip()
    if not nombre:
        return False
    try:
        import google.auth
        from google.auth.transport.requests import AuthorizedSession

        credenciales, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        r = AuthorizedSession(credenciales).post(f"https://run.googleapis.com/v2/{nombre}:run", json={}, timeout=10)
        if r.status_code >= 300:
            log.warning("no se pudo lanzar %s: %s %s", nombre, r.status_code, r.text[:300])
            return False
        return True
    except Exception:  # noqa: BLE001 - el pedido ya quedó en la cola
        log.exception("no se pudo lanzar %s", nombre)
        return False
