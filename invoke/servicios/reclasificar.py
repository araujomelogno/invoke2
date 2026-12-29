"""C60: corregir la disposición de encuesta de un intento (specs/INVOKE 2 — C60 a C62 reclasificar,
duplicados y el atajo de la sala.md).

La corrección es un hecho nuevo (`disposicion_encuesta` con `origen: 'reclasificacion'`). Qué cambios
se permiten, en qué lugar queda y qué le hace al caso lo decide la base (0031, regla 3): acá solo se
arma el pedido y se leen las consultas.
"""
from __future__ import annotations

import datetime as dt
import uuid

from .. import db
from ..enrutador import ErrorHttp, Usuario
from . import fuera_de_recorrido, recalculo

LIMITE = 500


def _estudio(cur, estudio_id: int) -> dict:
    e = db.uno(cur, """SELECT id, codigo, nombre, estado, version_diccionario, zona_horaria, creado_en,
                              (clock_timestamp() AT TIME ZONE zona_horaria)::date AS hoy
                       FROM invoke.estudio WHERE id = %s""", (estudio_id,))
    if not e:
        raise ErrorHttp(404, "estudio inexistente")
    return e


def opciones(cur, estudio_id: int) -> list[dict]:
    """Los códigos a los que se puede corregir (R60.2): de la versión del estudio, visibles para el
    encuestador o habilitados para supervisión (los extendidos), sin estados internos ni agendas."""
    e = _estudio(cur, estudio_id)
    return db.todos(cur, """
        SELECT codigo, etiqueta, simbolo, efecto_caso, extendido
        FROM invoke.disposicion_encuesta
        WHERE version_diccionario = %s AND NOT es_estado_interno AND (visible_encuestador OR extendido)
          AND efecto_caso <> 'agendar'
        ORDER BY extendido, codigo""", (e["version_diccionario"],))


def buscar(cur, estudio_id: int, filtro: dict) -> dict:
    """R60.3: los intentos con disposición de encuesta, combinando teléfono, fechas y encuestador.
    Sin fechas, desde que se creó el estudio hasta hoy."""
    e = _estudio(cur, estudio_id)
    desde = filtro.get("desde") or (e["creado_en"].astimezone(dt.timezone.utc).date() - dt.timedelta(days=1)).isoformat()
    hasta = filtro.get("hasta") or e["hoy"].isoformat()
    f = {"desde": desde, "hasta": hasta, "limite": LIMITE,
         "encuestadores": [x for x in (filtro.get("encuestadores") or []) if x],
         "disp_enc": [int(x) for x in (filtro.get("disp_enc") or [])]}
    for k in ("telefono", "caso"):
        if str(filtro.get(k) or "").strip():
            f[k] = str(filtro[k]).strip()
    if filtro.get("solo_corregidos"):
        f["solo_corregidos"] = True
    filas = db.todos(cur, "SELECT * FROM invoke.buscar_intentos(%s, %s)", (estudio_id, db.Jsonb(f)))
    return {"intentos": filas, "desde": desde, "hasta": hasta, "limite": LIMITE, "truncado": len(filas) >= LIMITE,
            "estudio": {k: e[k] for k in ("id", "codigo", "nombre", "estado")}}


def consecuencias(cur, llamada_id: str, codigo: int) -> dict:
    """Qué le pasa al caso con la corrección, para avisar antes de confirmar (R60.2, R60.4)."""
    _llamada(cur, llamada_id)
    cur.execute("SELECT invoke.consecuencias_reclasificar(%s, %s) AS c", (llamada_id, int(codigo)))
    return cur.fetchone()["c"]


def _llamada(cur, llamada_id: str) -> dict:
    try:
        uuid.UUID(str(llamada_id))
    except ValueError:
        raise ErrorHttp(404, "llamada inexistente") from None
    l = db.uno(cur, """SELECT llamada_id, caso_id, estudio_id FROM invoke.evento
                       WHERE llamada_id = %s AND tipo = 'llamada_originada' LIMIT 1""", (llamada_id,))
    if not l:
        raise ErrorHttp(404, "llamada inexistente")
    return l


def corregir(cur, u: Usuario, llamada_id: str, codigo, motivo: str, desde=None, lote: str | None = None,
             confirmar: bool = True) -> dict:
    """R60.1: escribe la corrección. La base valida (R60.2) y responde 409 con el porqué. `confirmar=False` deja
    la confirmación del recálculo a quien la llama (`corregir_varios`: una sola por lote, DI-237)."""
    _llamada(cur, llamada_id)
    try:
        codigo = int(codigo)
    except (TypeError, ValueError):
        raise ErrorHttp(400, "falta el código nuevo") from None
    datos = {"codigo": codigo, "origen": "reclasificacion", "motivo": (motivo or "").strip()}
    if desde is not None and str(desde) != "":
        datos["desde"] = int(desde)
    if lote:
        datos["lote"] = lote
    eid = db.evento(cur, "disposicion_encuesta", llamada_id=llamada_id, autor=u.uid, datos=datos)
    # C101 (R101.4): si la corrección queda como disposición vigente y cierra (una Interrumpida corregida a Completa),
    # se descarta como en un cierre lo que la regla de tramo había conservado. Después del hecho: la base ya validó.
    fuera_de_recorrido.descartar_al_corregir(cur, _llamada(cur, llamada_id)["caso_id"], eid, codigo, autor=u.uid)
    # C100, R100.1: una corrección que baja las logradas de una cuota de entrevista llena puede dejar un recálculo
    # (lo decide la base); la ruta lanza el trabajo después del commit.
    if confirmar:
        recalculo.confirmar(cur)
    return db.uno(cur, """SELECT id AS evento_id, caso_id, (datos ->> 'desde')::int AS desde, (datos ->> 'codigo')::int AS codigo,
                                 (datos ->> 'estudio_cerrado')::boolean AS estudio_cerrado
                          FROM invoke.evento WHERE id = %s""", (eid,))


def corregir_varios(cur, u: Usuario, llamadas: list[str], codigo, motivo: str) -> dict:
    """R60.7: la misma corrección, con un solo motivo, a varios intentos. Cada uno se valida solo:
    el que la base rechaza queda con su porqué y los demás se corrigen. Los que ya dicen eso no
    cambian. Todos llevan el mismo `lote`, para verlos juntos en el log."""
    import psycopg

    if not llamadas:
        raise ErrorHttp(400, "elegí al menos un intento")
    if len(llamadas) > LIMITE:
        raise ErrorHttp(400, f"a lo sumo {LIMITE} intentos por vez")
    lote = str(uuid.uuid4())
    corregidos, sin_cambio, rechazados = [], [], []
    for llamada_id in dict.fromkeys(llamadas):
        actual = db.uno(cur, """SELECT (datos ->> 'codigo')::int AS codigo FROM invoke.evento
                                WHERE llamada_id = %s AND tipo = 'disposicion_encuesta' ORDER BY id DESC LIMIT 1""",
                        (llamada_id,)) if _uuid(llamada_id) else None
        if actual and actual["codigo"] == int(codigo):
            sin_cambio.append({"llamada_id": llamada_id})
            continue
        try:
            with cur.connection.transaction():
                r = corregir(cur, u, llamada_id, codigo, motivo, lote=lote, confirmar=False)
            corregidos.append({"llamada_id": llamada_id, **r})
        except ErrorHttp as e:
            rechazados.append({"llamada_id": llamada_id, "motivo": e.mensaje})
        except psycopg.Error as e:
            rechazados.append({"llamada_id": llamada_id, "motivo": e.diag.message_primary or str(e)})
    # C100 (DI-237): un solo recálculo por guardado. Confirmar en cada vuelta dejaba un `recalculo_iniciado` por
    # completa corregida y abandonaba los anteriores; lo anotado por las vueltas aceptadas sigue vivo acá (la de una
    # vuelta rechazada se deshizo con su savepoint).
    recalculo.confirmar(cur)
    return {"lote": lote, "corregidos": corregidos, "sin_cambio": sin_cambio, "rechazados": rechazados}


def _uuid(x) -> bool:
    try:
        uuid.UUID(str(x))
        return True
    except ValueError:
        return False


def del_caso(cur, caso_id: int) -> list[dict]:
    """R60.6: las correcciones del caso, con el intento que corrigen: qué decía, qué dice, quién y por qué."""
    return db.todos(cur, """
        SELECT e.id, e.llamada_id, e.ocurrido_en, (e.datos ->> 'desde')::int AS desde, dd.etiqueta AS desde_etiqueta,
               (e.datos ->> 'codigo')::int AS codigo, da.etiqueta AS etiqueta, e.datos ->> 'motivo' AS motivo,
               COALESCE(u.nombre, e.autor) AS autor, COALESCE((e.datos ->> 'estudio_cerrado')::boolean, false) AS estudio_cerrado,
               o.ocurrido_en AS intento_en, p.nombre AS encuestador, e.datos ->> 'lote' AS lote
        FROM invoke.evento e
        JOIN invoke.estudio est ON est.id = e.estudio_id
        LEFT JOIN invoke.disposicion_encuesta dd ON dd.version_diccionario = est.version_diccionario
         AND dd.codigo = (e.datos ->> 'desde')::smallint
        LEFT JOIN invoke.disposicion_encuesta da ON da.version_diccionario = est.version_diccionario
         AND da.codigo = (e.datos ->> 'codigo')::smallint
        LEFT JOIN invoke.usuario u ON u.uid = e.autor
        LEFT JOIN invoke.participante p ON p.id = e.participante_id
        LEFT JOIN invoke.evento o ON o.llamada_id = e.llamada_id AND o.tipo = 'llamada_originada'
        WHERE e.caso_id = %s AND e.tipo = 'disposicion_encuesta' AND e.datos ->> 'origen' = 'reclasificacion'
        ORDER BY e.id DESC""", (caso_id,))


def marca(cur, estudio_id: int) -> dict:
    """R60.4: cuántas correcciones tiene el estudio y si sus números cambiaron después del cierre
    desde la última vez que alguien lo dio por revisado."""
    _estudio(cur, estudio_id)
    m = db.uno(cur, """SELECT k.*, u.nombre AS revisadas_por_nombre
                       FROM invoke.estudio_correcciones(%s) k LEFT JOIN invoke.usuario u ON u.uid = k.revisadas_por""",
               (estudio_id,))
    m["pendiente"] = m["tras_cierre"] > 0
    return m


def revisar_marca(cur, u: Usuario, estudio_id: int) -> dict:
    """R60.4: alguien da por revisada la marca (P-C60b: investigación), y queda registrado quién.
    Lo que se corrija después vuelve a marcar el estudio."""
    m = marca(cur, estudio_id)
    if not m["pendiente"]:
        raise ErrorHttp(409, "no hay correcciones posteriores al cierre sin revisar")
    db.evento(cur, "estudio_modificado", estudio_id=estudio_id, autor=u.uid,
              datos={"accion": "correcciones_revisadas", "hasta_evento": m["hasta_evento"],
                     "correcciones": m["tras_cierre"]})
    return marca(cur, estudio_id)


def resumen(cur, estudio_id: int, desde: str | None = None, hasta: str | None = None) -> dict:
    """R60.8: las correcciones por encuestador en el rango (días del estudio; sin rango, todo)."""
    e = _estudio(cur, estudio_id)
    desde = desde or "2000-01-01"
    hasta = hasta or e["hoy"].isoformat()
    filas = db.todos(cur, """
        SELECT * FROM invoke.correcciones_resumen(%(e)s, (%(d)s::date::timestamp AT TIME ZONE %(z)s),
                                                   ((%(h)s::date + 1)::timestamp AT TIME ZONE %(z)s))""",
                     {"e": estudio_id, "d": desde, "h": hasta, "z": e["zona_horaria"]})
    total = {k: sum(f[k] for f in filas) for k in ("correcciones", "a_completa", "de_completa")}
    return {"encuestadores": filas, "total": total, "marca": marca(cur, estudio_id)}
