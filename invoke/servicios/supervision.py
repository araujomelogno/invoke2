"""Consola de supervisión en vivo (Fase 1, ampliada en Fase 2).

Con sala 100% remota es el único mecanismo de control: estado y caso en curso
por encuestador, tiempo en el estado, calidad de red del puesto, escucha de
llamadas, y desde la Fase 2 los indicadores del discador.
"""
from __future__ import annotations

import datetime as dt

from .. import db
from ..dominio import formulas
from ..dominio.fuera_de_recorrido import CIERRE
from ..enrutador import ErrorHttp, Usuario
from . import fuera_de_recorrido as fdr

UMBRAL_PERDIDA = 3.0    # % de pérdida de paquetes que marca un puesto degradado
UMBRAL_JITTER = 30.0    # ms


def sala(cur, estudio_id: int | None = None) -> list[dict]:
    filas = db.todos(cur, """
        SELECT p.id AS participante_id, p.nombre, p.tipo, p.opus_habilitado, pe.estado, pe.estudio_id, e.codigo AS estudio,
               pe.desde, EXTRACT(epoch FROM (clock_timestamp() - pe.desde))::int AS segundos_en_estado,
               pe.caso_id, pe.llamada_id, pe.canal_audio IS NOT NULL AS audio_conectado,
               c.identificador AS caso_identificador, c.origen AS caso_origen,
               q.perdida_pct, q.jitter_ms, q.rtt_ms, q.relay, q.codec, q.tomada_en AS calidad_en,
               EXTRACT(epoch FROM (clock_timestamp() - l.visto_en))::int AS segundos_sin_latido,
               -- C16: el discador le entregó una llamada y no respondió: quedó en pausa.
               pe.estado = 'pausa' AND ult.datos ->> 'motivo' = 'no_atendio' AS no_atendio,
               -- C107, R107.3: la pausa con su tipo y cuánto lleva (desde su evento: después de una pausa automática, la
               -- proyección no mueve `desde`) y los minutos máximos de su versión. La pausa con que arranca la sesión
               -- no tiene tipo.
               CASE WHEN pe.estado = 'pausa' THEN tpv.nombre END AS pausa_tipo,
               CASE WHEN pe.estado = 'pausa' AND tpv.id IS NOT NULL
                    THEN EXTRACT(epoch FROM (clock_timestamp() - ult.ocurrido_en))::int END AS pausa_s,
               CASE WHEN pe.estado = 'pausa' THEN tpv.minutos_maximos END AS pausa_max_min,
               pe.estado = 'pausa' AND tp.codigo_sistema IS NOT NULL AS pausa_sistema,
               -- C26, R26.4: cuántos casos devolvió a la cola en el turno (desde que abrió la sesión).
               -- Solo el salteo común: la salida por teléfono no discable y lo que libera el sistema, no.
               e.permite_devolver,
               (SELECT count(*) FROM invoke.evento x
                WHERE x.participante_id = p.id AND x.tipo = 'caso_liberado' AND x.datos ->> 'salteo' = 'true'
                  AND x.datos ->> 'motivo' <> 'telefono_no_discable'
                  AND x.id > COALESCE((SELECT max(y.id) FROM invoke.evento y WHERE y.participante_id = p.id
                                         AND y.tipo = 'sesion_iniciada'), 0))::int AS salteos_turno,
               -- C99, R99.7: lo inactivo de hoy (zona del estudio) en el estudio en que trabaja, de los hechos.
               -- R99.8: quién está inactivo ahora y desde cuándo (la última interacción), del tramo abierto.
               ina.inactivo_hoy_s, ina.tramos_hoy, pe.inactivo_desde,
               EXTRACT(epoch FROM (clock_timestamp() - pe.inactivo_desde))::int AS inactivo_hace_s
        FROM invoke.participante p
        JOIN invoke.participante_estado pe ON pe.participante_id = p.id
        LEFT JOIN invoke.latido l ON l.participante_id = p.id
        LEFT JOIN invoke.estudio e ON e.id = pe.estudio_id
        LEFT JOIN invoke.caso c ON c.id = pe.caso_id
        LEFT JOIN LATERAL (SELECT * FROM invoke.calidad_red q WHERE q.participante_id = p.id
                           AND q.tomada_en > clock_timestamp() - interval '2 minutes'
                           ORDER BY q.tomada_en DESC LIMIT 1) q ON true
        LEFT JOIN LATERAL invoke.inactividad_del_dia(p.id, pe.estudio_id) ina ON true
        LEFT JOIN LATERAL (SELECT x.ocurrido_en, x.datos FROM invoke.evento x
                           WHERE x.participante_id = p.id AND x.tipo = 'estado_participante'
                           ORDER BY x.ocurrido_en DESC, x.id DESC LIMIT 1) ult
               ON pe.sesion_id IS NULL OR NOT (ult.datos ? 'sesion_id') OR ult.datos ->> 'sesion_id' = pe.sesion_id::text
        LEFT JOIN invoke.tipo_pausa_version tpv ON tpv.id = (ult.datos ->> 'tipo_pausa_version')::bigint
                                                AND ult.datos ->> 'sesion_id' = pe.sesion_id::text
        LEFT JOIN invoke.tipo_pausa tp ON tp.id = tpv.tipo_pausa_id
        WHERE pe.estado <> 'desconectado' AND (%s::bigint IS NULL OR pe.estudio_id = %s)
        ORDER BY e.codigo, p.nombre""", (estudio_id, estudio_id))
    for f in filas:
        # H4: un puesto que habla Opus obliga a Asterisk a transcodificar contra el trunk G.711.
        f["transcodifica"] = bool(f["codec"] and f["codec"].lower().startswith("opus"))
        f["red_degradada"] = bool(
            (f["perdida_pct"] is not None and float(f["perdida_pct"]) > UMBRAL_PERDIDA)
            or (f["jitter_ms"] is not None and float(f["jitter_ms"]) > UMBRAL_JITTER))
    return filas


def reparto_del_dia(cur, estudio_id: int) -> dict:
    """Encargo de cierre H1: frescos y reintentos entregados hoy (hora del estudio),
    junto a la proporción configurada. Puede diferir: se sortea en cada pedido."""
    return db.uno(cur, """
        SELECT r.* FROM invoke.estudio e,
             invoke.reparto_frescos(e.id, date_trunc('day', clock_timestamp() AT TIME ZONE e.zona_horaria) AT TIME ZONE e.zona_horaria) r
        WHERE e.id = %s""", (estudio_id,))


def indicadores_discador(cur, estudio_id: int) -> dict:
    est = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not est:
        raise ErrorHttp(404, "estudio inexistente")
    ahora = dt.datetime.now(dt.timezone.utc)
    desde = ahora - dt.timedelta(minutes=est["ventana_abandono_min"])
    ab = db.uno(cur, "SELECT * FROM invoke.tasa_abandono(%s, %s, %s)", (estudio_id, desde, ahora))
    descartadas = db.uno(cur, """SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s AND tipo = 'llamada_descartada'
                                 AND ocurrido_en >= %s""", (estudio_id, desde))["n"]
    en_curso = db.uno(cur, """SELECT count(*) AS n FROM invoke.llamada WHERE estudio_id = %s AND finalizada_en IS NULL
                              AND NOT descartada AND originada_en > clock_timestamp() - interval '10 minutes'""",
                      (estudio_id,))["n"]
    ultimo_ajuste = db.uno(cur, """SELECT ocurrido_en, datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'pacer_ajuste'
                                   ORDER BY id DESC LIMIT 1""", (estudio_id,))
    tasas = formulas.tasas_abandono(ab["abandonadas"], ab["conectadas"], ab["fp_amd"])
    return {
        "modo": est["modo_discado"],
        "n_vigente": float(est["n_vigente"] or est["n_inicial"]),
        "n_maximo": float(est["n_maximo"]),
        "abandono_objetivo": float(est["abandono_objetivo"]),
        "ventana_min": est["ventana_abandono_min"],
        "abandono": {k: v.como_dict() for k, v in tasas.items()},
        "sobre_umbral": (tasas["abandono_real"].valor or 0) > float(est["abandono_objetivo"]),
        "descartadas_ventana": descartadas,
        "llamadas_en_curso": en_curso,
        "ultimo_ajuste": ultimo_ajuste,
    }


def fijar_n(cur, u: Usuario, estudio_id: int, n: float, ajuste_automatico: bool | None = None) -> dict:
    """El supervisor baja (o sube) N desde la consola, sin intervención técnica."""
    est = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (estudio_id,))
    n = round(float(n), 2)
    if not 1 <= n <= float(est["n_maximo"]):
        raise ErrorHttp(400, f"N tiene que estar entre 1 y {est['n_maximo']}")
    sets, params = ["n_vigente = %s"], [n]
    if ajuste_automatico is not None:
        sets.append("ajuste_automatico = %s")
        params.append(ajuste_automatico)
    cur.execute(f"UPDATE invoke.estudio SET {', '.join(sets)} WHERE id = %s", (*params, estudio_id))
    db.evento(cur, "pacer_ajuste", estudio_id=estudio_id, autor=u.uid,
              datos={"n_anterior": float(est["n_vigente"] or est["n_inicial"]), "n_nuevo": n, "origen": "supervisor",
                     "ajuste_automatico": ajuste_automatico, "motivo": "ajuste manual desde la consola"})
    return indicadores_discador(cur, estudio_id)


def escuchar(cur, u: Usuario, participante_id: int, susurro: bool = False) -> dict:
    pe = db.uno(cur, "SELECT * FROM invoke.participante_estado WHERE participante_id = %s", (participante_id,))
    if not pe or not pe["llamada_id"]:
        raise ErrorHttp(409, "ese encuestador no está en llamada")
    if not u.participante_id:
        raise ErrorHttp(409, "el supervisor necesita su puesto de audio conectado para escuchar")
    sup = db.uno(cur, "SELECT canal_audio FROM invoke.participante_estado WHERE participante_id = %s", (u.participante_id,))
    if not sup or not sup["canal_audio"]:
        raise ErrorHttp(409, "conectá el audio de la consola antes de escuchar")
    cur.execute("""INSERT INTO invoke.comando_telefonia (tipo, participante_id, llamada_id, autor, datos)
                   VALUES ('escuchar', %s, %s, %s, %s)""",
                (participante_id, pe["llamada_id"], u.uid,
                 db.Jsonb({"supervisor_participante": u.participante_id, "susurro": susurro})))
    db.evento(cur, "escucha_iniciada", estudio_id=pe["estudio_id"], participante_id=participante_id,
              llamada_id=pe["llamada_id"], autor=u.uid, datos={"susurro": susurro})
    return {"ok": True}


def dejar_de_escuchar(cur, u: Usuario, participante_id: int) -> None:
    cur.execute("""INSERT INTO invoke.comando_telefonia (tipo, participante_id, autor) VALUES ('dejar_escuchar', %s, %s)""",
                (participante_id, u.uid))
    # C102 y C103 (DI-232): lleva el estudio y la llamada del puesto escuchado (participante_estado), como su
    # escucha_iniciada; así entra en la auditoría de estudio. Si el encuestador ya no está en llamada y este supervisor
    # tiene una escucha abierta (sin escucha_finalizada posterior suya), la de esa escucha: se cierra con su propia
    # llamada. Nunca la de una escucha vieja ya cerrada («Dejar» aparece en toda card en llamada). Las viejas no cambian.
    de = db.uno(cur, """
        WITH ultima AS (
          SELECT ei.id, ei.ocurrido_en, ei.estudio_id, ei.llamada_id FROM invoke.evento ei
          WHERE ei.tipo = 'escucha_iniciada' AND ei.participante_id = %(p)s AND ei.autor = %(a)s
          ORDER BY ei.ocurrido_en DESC, ei.id DESC LIMIT 1),
        abierta AS (
          SELECT ul.estudio_id, ul.llamada_id FROM ultima ul
          WHERE NOT EXISTS (SELECT 1 FROM invoke.evento ef
                            WHERE ef.tipo = 'escucha_finalizada' AND ef.participante_id = %(p)s AND ef.autor = %(a)s
                              AND ef.ocurrido_en >= ul.ocurrido_en AND (ef.ocurrido_en, ef.id) > (ul.ocurrido_en, ul.id)))
        SELECT CASE WHEN pe.llamada_id IS NOT NULL OR ab.llamada_id IS NULL THEN pe.estudio_id ELSE ab.estudio_id END
                 AS estudio_id,
               COALESCE(pe.llamada_id, ab.llamada_id) AS llamada_id
        FROM (SELECT 1) uno
        LEFT JOIN invoke.participante_estado pe ON pe.participante_id = %(p)s
        LEFT JOIN abierta ab ON true""", {"p": participante_id, "a": u.uid})
    db.evento(cur, "escucha_finalizada", estudio_id=de["estudio_id"], llamada_id=de["llamada_id"],
              participante_id=participante_id, autor=u.uid)


def promover_parcial(cur, u: Usuario, caso_id: int, motivo: str) -> dict:
    """Decisión 6 del diccionario: una Interrumpida solo pasa a Completa si la promueve un supervisor.

    C101, R101.4: la interrumpida conservó lo posterior a su punto de corte; al volverse Completa se aplica la regla
    de cierre (con el supervisor como autor y sin participante), para que lo que quedó fuera del recorrido no llegue
    a la exportación ni a cuota_avance."""
    fdr.descartar_sin_frenar(cur, caso_id, regla=CIERRE, autor=u.uid, datos_extra={"origen": "promocion"})
    db.evento(cur, "disposicion_encuesta", caso_id=caso_id, autor=u.uid,
              datos={"codigo": 3, "origen": "promocion", "desde": 7, "motivo": (motivo or "").strip()})
    return {"ok": True}


def aplicar_estado_extendido(cur, u: Usuario, caso_id: int, codigo: int, motivo: str) -> dict:
    eid = db.evento(cur, "disposicion_encuesta", caso_id=caso_id, autor=u.uid,
                    datos={"codigo": int(codigo), "origen": "supervisor", "motivo": motivo})
    # C101 (R101.4): un estado extendido que cierra el caso descarta como un cierre lo que la regla de tramo había
    # conservado. Después del hecho: la base ya validó.
    fdr.descartar_al_corregir(cur, caso_id, eid, int(codigo), autor=u.uid, origen="supervisor")
    _confirmar_recalculo(cur)
    return {"ok": True}


def _confirmar_recalculo(cur) -> None:
    """C100, R100.1: un estado extendido o un cierre que baja las logradas de una cuota de entrevista llena puede dejar
    un recálculo (lo decide la base); la ruta lanza el trabajo después del commit. Import tardío: la sala importa este
    módulo y no usa el recálculo."""
    from . import recalculo

    recalculo.confirmar(cur)


FILTRADA = 20


def cerrar_no_discable(cur, u: Usuario, caso_id: int, motivo: str) -> dict:
    """C11 con C80 (R80.10): un caso de la lista de teléfonos no discables se cierra con la 20
    «Filtrada». La base valida que esté en la lista, con autor y motivo (origen `no_discable`)."""
    if not str(motivo or "").strip():
        raise ErrorHttp(400, "contá por qué se cierra el caso")
    eid = db.evento(cur, "disposicion_encuesta", caso_id=caso_id, autor=u.uid,
                    datos={"codigo": FILTRADA, "origen": "no_discable", "motivo": str(motivo).strip()})
    # C101 (R101.4): la 20 cierra; si el caso traía respuestas de una entrevista anterior, se descarta como un cierre.
    fdr.descartar_al_corregir(cur, caso_id, eid, FILTRADA, autor=u.uid, origen="no_discable")
    _confirmar_recalculo(cur)
    return {"ok": True}


def parciales(cur, estudio_id: int) -> list[dict]:
    from .notas import ultima_por_caso

    filas = db.todos(cur, """
        SELECT c.id AS caso_id, c.identificador, g.nombre AS muestra, u.ocurrido_en, p.nombre AS encuestador,
               x.datos ->> 'motivo' AS motivo, mi.etiqueta AS motivo_frecuente, x.datos ->> 'observaciones' AS observaciones,
               -- C101: los nulos del descarte (R101.4) no son respuestas.
               (SELECT count(*) FROM invoke.respuesta_vigente r
                WHERE r.caso_id = c.id AND r.valor IS NOT NULL AND r.valor <> 'null'::jsonb) AS respuestas
        FROM invoke.caso_ultima_disp_enc u JOIN invoke.caso c ON c.id = u.caso_id
        JOIN invoke.guia g ON g.id = c.guia_id
        LEFT JOIN invoke.evento x ON x.id = u.evento_id
        -- C27, R27.4: el motivo frecuente y las observaciones, a la vista sin abrir el caso.
        LEFT JOIN invoke.motivo_interrupcion mi ON mi.clave = x.datos ->> 'motivo_frecuente'
        LEFT JOIN invoke.participante p ON p.id = u.participante_id
        WHERE c.estudio_id = %s AND u.codigo = 7 ORDER BY u.ocurrido_en DESC""", (estudio_id,))
    # C31, R31.8: la última nota de cada caso.
    ultimas = ultima_por_caso(cur, [f["caso_id"] for f in filas])
    for f in filas:
        f["nota"] = ultimas.get(f["caso_id"])
    return filas


def revision_amd(cur, estudio_id: int, limite: int = 50) -> list[dict]:
    """Muestra de llamadas clasificadas como máquina (31) con grabación, para escuchar."""
    return db.todos(cur, """
        SELECT l.llamada_id, l.caso_id, c.identificador, l.numero, l.originada_en, l.grabacion, l.reclasificada,
               b.uri IS NOT NULL AS en_bucket
        FROM invoke.llamada l LEFT JOIN invoke.grabacion_en_bucket b ON b.llamada_id = l.llamada_id
        LEFT JOIN invoke.caso c ON c.id = l.caso_id
        WHERE l.estudio_id = %s AND l.disp_tel_original = 31 AND l.grabacion IS NOT NULL
        ORDER BY l.reclasificada, random() LIMIT %s""", (estudio_id, limite))


def revision_fuera_de_marco(cur, estudio_id: int) -> list[dict]:
    """Completas de origen fuera de marco, marcadas para revisión prioritaria de su
    grabación (política de casos fuera de marco, control 3; encargo de cierre H2).
    Ya no es un muestreo: todas las llamadas se graban; estas se escuchan primero."""
    return db.todos(cur, """
        SELECT c.id AS caso_id, c.identificador, c.origen, c.caso_origen, u.nombre AS creado_por,
               d.ocurrido_en AS completada_en, l.llamada_id, b.uri IS NOT NULL AS en_bucket,
               l.grabacion IS NOT NULL AS grabada
        FROM invoke.caso c
        JOIN invoke.caso_ultima_disp_enc d ON d.caso_id = c.id AND d.codigo = 3
        LEFT JOIN invoke.usuario u ON u.uid = c.usuario_creador
        LEFT JOIN LATERAL (SELECT * FROM invoke.llamada x WHERE x.caso_id = c.id AND x.conectada_en IS NOT NULL
                           ORDER BY x.originada_en DESC LIMIT 1) l ON true
        LEFT JOIN invoke.grabacion_en_bucket b ON b.llamada_id = l.llamada_id
        WHERE c.estudio_id = %s AND c.origen <> 'marco'
        ORDER BY d.ocurrido_en DESC""", (estudio_id,))


def no_discables(cur, estudio_id: int) -> list[dict]:
    """Casos que un encuestador devolvió por «teléfono no discable» y nadie resolvió
    todavía (C11; la lista la arma la vista invoke.casos_no_discables, sobre el log)."""
    return db.todos(cur, """
        SELECT n.caso_id, c.identificador, n.reportado_en, n.reportes, n.detalle, p.nombre AS encuestador,
               -- C105, R105.1: el principal primero, con su rótulo y quién agregó cada secundario.
               coalesce((SELECT jsonb_agg(jsonb_build_object('numero', t.numero, 'principal', t.principal,
                                 'agregado_por', t.agregado_por, 'agregado_por_nombre', u.nombre,
                                 'discable', invoke.telefono_discable(t.numero_normalizado) IS NOT NULL)
                                 ORDER BY t.principal DESC, t.orden, t.id)
                         FROM invoke.telefono t LEFT JOIN invoke.usuario u ON u.uid = t.agregado_por
                         WHERE t.caso_id = c.id), '[]') AS telefonos
        FROM invoke.casos_no_discables n JOIN invoke.caso c ON c.id = n.caso_id
        LEFT JOIN invoke.participante p ON p.id = n.participante_id
        WHERE n.estudio_id = %s ORDER BY n.reportado_en DESC""", (estudio_id,))


def corregir_telefono(cur, u: Usuario, caso_id: int, numero: str) -> dict:
    """La coordinación agrega el número correcto a un caso de la lista de no discables.
    El número viejo queda (la muestra no se reescribe) y el discado ya no lo elige."""
    from .estacion import _discable

    caso = db.uno(cur, "SELECT estudio_id FROM invoke.caso WHERE id = %s", (caso_id,))
    if not caso:
        raise ErrorHttp(404, "caso inexistente")
    numero = (numero or "").strip()
    # C64: el número correcto tiene que ser de un tipo que el estudio disca.
    _discable(cur, numero, caso["estudio_id"])
    cur.execute("SELECT invoke.agregar_telefono(%s, %s, %s) AS id", (caso_id, numero, u.uid))
    return {"telefono_id": cur.fetchone()["id"]}


def reclasificar_amd(cur, u: Usuario, llamada_id: str) -> dict:
    l = db.uno(cur, "SELECT caso_id, estudio_id FROM invoke.llamada WHERE llamada_id = %s", (llamada_id,))
    if not l:
        raise ErrorHttp(404, "llamada inexistente")
    db.evento(cur, "reclasificacion_amd", estudio_id=l["estudio_id"], caso_id=l["caso_id"], llamada_id=llamada_id,
              autor=u.uid, datos={"de": 31, "a": 32})
    return {"ok": True}


def fuera_de_marco_por_encuestador(cur, estudio_id: int) -> list[dict]:
    """Control 2 de la política: cuántos creó cada uno, marcando al que se desvía de la sala."""
    filas = db.todos(cur, """
        SELECT u.nombre, c.usuario_creador, count(*) AS creados,
               count(*) FILTER (WHERE d.codigo = 3) AS completas
        FROM invoke.caso c JOIN invoke.usuario u ON u.uid = c.usuario_creador
        LEFT JOIN invoke.caso_ultima_disp_enc d ON d.caso_id = c.id
        WHERE c.estudio_id = %s AND c.origen IN ('derivado', 'reemplazo_manual')
        GROUP BY u.nombre, c.usuario_creador ORDER BY creados DESC""", (estudio_id,))
    if len(filas) >= 2:
        valores = [f["creados"] for f in filas]
        media = sum(valores) / len(valores)
        desvio = (sum((v - media) ** 2 for v in valores) / len(valores)) ** 0.5
        for f in filas:
            f["desviado"] = desvio > 0 and f["creados"] > media + 2 * desvio
    return filas
