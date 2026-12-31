"""Tablero propio de operativos (specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md).

Se mira en diferido, por operativo. Cuatro vistas:

  operativo  ¿el estudio rinde? completas contra objetivo, abandono, N vigente,
             descartadas, contactabilidad por franja, reparto de frescos (administrador)
  sala       productividad por encuestador (con la duración neta de C94 y la inactividad de C99),
             calidad de audio, parciales y casos fuera de marco (supervisor, administrador)
  muestra    cuotas, disposiciones finales, tasas parciales, composición derivada
             y agotamiento del pool (investigador, administrador)
  resumen    una fila por operativo abierto, sin nombres de encuestadores (administrador)

Ningún número se calcula de otra forma que la que ya usa el sistema para mostrarlo:
las series salen del rollup invoke.tablero_dia (migración 0015), que replica las
cuentas de tasa_abandono, tasa_contacto_observada, reparto_frescos y clasificar_casos;
lo demás llama a las mismas funciones que los reportes y la consola.
"""
from __future__ import annotations

import datetime as dt
from collections import OrderedDict

from .. import db
from ..dominio import formulas
from ..dominio import tablero as calc
from ..enrutador import ErrorHttp
from . import cuotas, inactividad, reportes, supervision

FUERA_DE_FRANJA = "fuera_de_franja"


# ───────────────────────────── piezas comunes ─────────────────────────────

def _estudio(cur, estudio_id: int) -> dict:
    est = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not est:
        raise ErrorHttp(404, "estudio inexistente")
    return est


def _cabecera(est: dict) -> dict:
    return {"id": est["id"], "codigo": est["codigo"], "nombre": est["nombre"], "estado": est["estado"],
            "modo_discado": est["modo_discado"], "objetivo_completas": est["objetivo_completas"],
            "es_estudio": est["es_estudio"], "zona_horaria": est["zona_horaria"],
            "discador_automatico": est["modo_discado"] in ("power", "predictivo")}


def _actualizar(cur, estudio_id: int) -> None:
    """Pone al día el rollup: recalcula hoy y lo que tocaron los eventos nuevos."""
    cur.execute("SELECT invoke.tablero_actualizar(%s)", (estudio_id,))


def _fecha(valor: str | None, nombre: str) -> dt.date | None:
    if not valor:
        return None
    try:
        return dt.date.fromisoformat(valor)
    except ValueError as e:
        raise ErrorHttp(400, f"{nombre}: fecha inválida, se espera AAAA-MM-DD") from e


def _periodo(cur, est: dict, desde: str | None, hasta: str | None) -> dict:
    """Período en días del estudio (su zona horaria), con los dos extremos incluidos.

    Sin `desde`, el operativo completo: desde el primer día con actividad. Sin
    `hasta`, hoy. Devuelve también los instantes [t0, t1) que usan las funciones de
    reporte, para pedirles exactamente el mismo período.
    """
    hoy = db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date AS d", (est["zona_horaria"],))["d"]
    d1 = _fecha(hasta, "hasta") or hoy
    d0 = _fecha(desde, "desde")
    if d0 is None:
        primero = db.uno(cur, "SELECT min(dia) AS d FROM invoke.tablero_dia WHERE estudio_id = %s", (est["id"],))["d"]
        d0 = min(primero or hoy, d1)
    if d0 > d1:
        raise ErrorHttp(400, "el período termina antes de empezar")
    t = db.uno(cur, """SELECT (%s::date::timestamp AT TIME ZONE %s) AS t0, ((%s::date + 1)::timestamp AT TIME ZONE %s) AS t1""",
               (d0, est["zona_horaria"], d1, est["zona_horaria"]))
    return {"desde": d0, "hasta": d1, "hoy": hoy, "t0": t["t0"], "t1": t["t1"]}


def _franjas(cur, estudio_id: int) -> list[str]:
    # C67: la misma franja (por nombre) puede estar en varios tipos de día; va una vez, por su primer horario.
    return [f["nombre"] for f in db.todos(cur, """SELECT nombre FROM invoke.franja WHERE estudio_id = %s
                                                 GROUP BY nombre ORDER BY min(desde), nombre""", (estudio_id,))]


def _sumar(filas, *campos) -> dict:
    return {c: sum(f[c] for f in filas) for c in campos}


def _abandono(f: dict) -> dict:
    t = formulas.tasas_abandono(f["abandonadas"], f["conectadas"], f["fp_amd"])
    return {"reportada": t["abandono_reportada"].como_dict(), "real": t["abandono_real"].como_dict()}


# C108 (P1): `fallas_red`, las llamadas no atendidas que terminaron por una causa de red (34, 38, 41, 42).
CUENTAS = ("llamadas", "conectadas", "abandonadas", "fp_amd", "amd_maquina", "intentos", "contactos",
           "contactos_humanos", "descartadas", "completas", "completas_fuera_marco", "frescos", "reintentos", "fallas_red")


def _por_dia(cur, estudio_id: int) -> list[dict]:
    """Todo el operativo, un registro por día: base de la proyección y de los días de campo."""
    return db.todos(cur, """SELECT dia, sum(llamadas)::int AS llamadas, sum(completas)::int AS completas
                            FROM invoke.tablero_dia WHERE estudio_id = %s GROUP BY dia ORDER BY dia""", (estudio_id,))


# ───────────────────────────── vista Operativo ─────────────────────────────

def operativo(cur, estudio_id: int, desde: str | None = None, hasta: str | None = None) -> dict:
    est = _estudio(cur, estudio_id)
    _actualizar(cur, estudio_id)
    p = _periodo(cur, est, desde, hasta)
    filas = db.todos(cur, """SELECT * FROM invoke.tablero_dia WHERE estudio_id = %s AND dia BETWEEN %s AND %s
                             ORDER BY dia, franja""", (estudio_id, p["desde"], p["hasta"]))
    previas = db.uno(cur, "SELECT COALESCE(sum(completas), 0)::int AS n FROM invoke.tablero_dia WHERE estudio_id = %s AND dia < %s",
                     (estudio_id, p["desde"]))["n"]

    # Una fila por día del período, también los días sin actividad (la serie no salta).
    dias: OrderedDict[dt.date, list] = OrderedDict()
    d = p["desde"]
    while d <= p["hasta"]:
        dias[d] = []
        d += dt.timedelta(days=1)
    for f in filas:
        dias[f["dia"]].append(f)
    serie, acumuladas = [], previas
    for dia, fs in dias.items():
        s = _sumar(fs, *CUENTAS)
        acumuladas += s["completas"]
        serie.append({"dia": dia, **s, "acumuladas": acumuladas, "abandono": _abandono(s),
                      "contactabilidad": formulas.Tasa("Contactabilidad", s["contactos_humanos"], s["intentos"]).como_dict()})

    # C100, R100.5: cada llamada conserva la franja en que se hizo. Una franja renombrada o borrada después sigue en
    # la tabla con su nombre de entonces, después de las actuales; si no, sus llamadas desaparecerían en silencio.
    actuales = _franjas(cur, estudio_id)
    historicas = list(dict.fromkeys(f["franja"] for f in filas if f["franja"] not in actuales and f["franja"] != FUERA_DE_FRANJA))
    orden = actuales + historicas + [FUERA_DE_FRANJA]
    por_franja = []
    for nombre in orden:
        fs = [f for f in filas if f["franja"] == nombre]
        if not fs and nombre == FUERA_DE_FRANJA:
            continue
        s = _sumar(fs, *CUENTAS)
        por_franja.append({"franja": nombre, **s, "abandono": _abandono(s),
                           "contactabilidad": formulas.Tasa("Contactabilidad", s["contactos_humanos"], s["intentos"]).como_dict()})
    # Abandono por día y por franja a la vez: la grilla que muestra cuándo se abandona.
    grilla = [{"dia": f["dia"], "franja": f["franja"], "abandono": _abandono(f)} for f in filas if f["llamadas"]]

    tot = _sumar(filas, *CUENTAS)
    todos_los_dias = _por_dia(cur, estudio_id)
    total_completas = sum(x["completas"] for x in todos_los_dias)
    return {
        "estudio": _cabecera(est),
        "periodo": {k: p[k] for k in ("desde", "hasta", "hoy", "t0", "t1")},
        "dias_campo": sum(1 for x in todos_los_dias if x["llamadas"] > 0),
        "completas": {
            "objetivo": est["objetivo_completas"],
            "en_periodo": tot["completas"],
            "acumuladas": acumuladas,
            "fuera_marco_en_periodo": tot["completas_fuera_marco"],
            "proyeccion": calc.proyeccion_cierre(todos_los_dias, total_completas, est["objetivo_completas"], p["hoy"]),
        },
        "serie": serie,
        "por_franja": por_franja,
        "abandono": {"total": _abandono(tot), "objetivo": float(est["abandono_objetivo"]), "grilla": grilla,
                     "nota": "El real suma los falsos positivos del detector de contestador (32); el reportado no."},
        "descartadas": tot["descartadas"],
        "fallas_red": tot["fallas_red"],
        "contactabilidad": formulas.Tasa("Contactabilidad", tot["contactos_humanos"], tot["intentos"]).como_dict(),
        "amd": {"detectadas": tot["amd_maquina"], "falsos_positivos": tot["fp_amd"],
                "tasa_falsos_positivos": formulas.Tasa("Falsos positivos del AMD", tot["fp_amd"], tot["amd_maquina"]).como_dict()},
        "reparto": {"frescos": tot["frescos"], "reintentos": tot["reintentos"],
                    "efectivo": formulas.Tasa("Frescos entregados", tot["frescos"], tot["frescos"] + tot["reintentos"]).como_dict(),
                    "configurada": float(est["proporcion_frescos"])},
        "n": serie_n(cur, est, p["t0"], min(p["t1"], db.uno(cur, "SELECT clock_timestamp() AS t")["t"])),
        # C99, R99.9: el tiempo asignado y lo inactivo del estudio en el período (tiempo y tramos, no una tasa).
        "inactividad": inactividad.del_estudio(cur, est, p["desde"], p["hasta"]),
    }


def serie_n(cur, est: dict, t0, t1) -> dict:
    """N vigente en el tiempo, escalonado: cada escalón es un evento pacer_ajuste con su motivo."""
    ajustes = db.todos(cur, """SELECT ocurrido_en, datos FROM invoke.evento
                               WHERE estudio_id = %s AND tipo = 'pacer_ajuste' AND ocurrido_en >= %s AND ocurrido_en < %s
                               ORDER BY ocurrido_en, id""", (est["id"], t0, t1))
    previo = db.uno(cur, """SELECT datos FROM invoke.evento WHERE estudio_id = %s AND tipo = 'pacer_ajuste' AND ocurrido_en < %s
                            ORDER BY ocurrido_en DESC, id DESC LIMIT 1""", (est["id"], t0))
    if previo:
        inicial = float(previo["datos"]["n_nuevo"])
    elif ajustes:
        inicial = float(ajustes[0]["datos"].get("n_anterior", est["n_inicial"]))
    else:
        inicial = float(est["n_vigente"] or est["n_inicial"])
    return {
        "desde": t0, "hasta": t1, "inicial": inicial,
        "escalones": [{"t": a["ocurrido_en"], "n": float(a["datos"]["n_nuevo"]),
                       "n_anterior": a["datos"].get("n_anterior"), "motivo": a["datos"].get("motivo") or "",
                       "origen": a["datos"].get("origen") or ""} for a in ajustes],
    }


# ───────────────────────────── vista Sala ─────────────────────────────

def sala(cur, estudio_id: int, desde: str | None = None, hasta: str | None = None) -> dict:
    est = _estudio(cur, estudio_id)
    _actualizar(cur, estudio_id)
    p = _periodo(cur, est, desde, hasta)
    # La misma función y los mismos instantes que GET /api/estudios/{id}/reportes/productividad.
    productividad = reportes.productividad(cur, estudio_id, p["t0"].isoformat(), p["t1"].isoformat())
    for f in productividad:
        f["completas_por_hora_texto"] = (
            "—" if f["completas_por_hora"] is None else f"{f['completas_por_hora']:.2f}".replace(".", ","))
    fuera = supervision.fuera_de_marco_por_encuestador(cur, estudio_id)
    for f in fuera:
        f["conversion"] = formulas.Tasa("Conversión a completa", f["completas"], f["creados"]).como_dict()
    return {
        "estudio": _cabecera(est),
        "periodo": {k: p[k] for k in ("desde", "hasta", "hoy", "t0", "t1")},
        "productividad": productividad,
        "calidad": calidad_audio(cur, estudio_id, p["t0"], p["t1"]),
        "parciales": supervision.parciales(cur, estudio_id),
        "fuera_de_marco": fuera,
        "puesto": puesto(cur, estudio_id, p["t0"], p["t1"]),
        # C94, R94.6: la duración neta media por caso del estudio; la de cada encuestador va en `productividad`.
        "duracion_neta": reportes.duracion_neta_estudio(cur, estudio_id, p["t0"], p["t1"]),
        # C99, R99.9: logueado, asignado, inactivo y tramos por encuestador, y el total del estudio.
        "inactividad": inactividad.por_encuestador(cur, est, p["desde"], p["hasta"]),
        # C60, R60.8: las correcciones del período, por encuestador (el del intento corregido).
        "correcciones": db.todos(cur, "SELECT * FROM invoke.correcciones_resumen(%s, %s, %s)",
                                 (estudio_id, p["t0"], p["t1"])),
    }


def _cuantil(valores: list[float], q: float) -> float | None:
    """Cuantil por el método del rango más cercano: un valor que existe, no uno interpolado."""
    if not valores:
        return None
    v = sorted(valores)
    return v[max(0, min(len(v) - 1, int(-(-q * len(v) // 1)) - 1))]


def puesto(cur, estudio_id: int, t0, t1) -> dict:
    """C25 a C27, sobre el log (regla 2): lo que pasa en el puesto entre que llega el caso y se cierra.

      hueco         R25.7: segundos entre `caso_asignado` y la `llamada_originada` de preview que le sigue
                    (mismo caso, mismo encuestador), separado por quién la originó. Es lo que el disparo
                    automático tiene que llevar a cero.
      salteos       R26.5: casos que cada encuestador devolvió a la cola (`caso_liberado` con `salteo`,
                    desde la 0027). La liberación automática por número no discable no cuenta: nadie la
                    decidió.
      interrumpidas R27.5: disposición 7 por motivo frecuente («sin motivo» = antes de C27 o desde otro camino).
    """
    rango = {"e": estudio_id, "t0": t0, "t1": t1}
    huecos = db.todos(cur, """
        SELECT COALESCE(o.datos ->> 'disparo', 'encuestador') AS disparo,
               EXTRACT(EPOCH FROM o.ocurrido_en - a.ocurrido_en)::float AS segundos
        FROM invoke.evento o
        JOIN LATERAL (SELECT x.ocurrido_en FROM invoke.evento x
                      WHERE x.caso_id = o.caso_id AND x.tipo = 'caso_asignado' AND x.participante_id = o.participante_id
                        AND x.id < o.id ORDER BY x.id DESC LIMIT 1) a ON true
        WHERE o.estudio_id = %(e)s AND o.tipo = 'llamada_originada' AND o.datos ->> 'modo' = 'preview'
          AND o.ocurrido_en >= %(t0)s AND o.ocurrido_en < %(t1)s
          -- Solo el primer intento después de la asignación: una segunda llamada al mismo caso no es hueco.
          AND NOT EXISTS (SELECT 1 FROM invoke.evento y WHERE y.caso_id = o.caso_id AND y.tipo = 'llamada_originada'
                            AND y.participante_id = o.participante_id AND y.id < o.id AND y.ocurrido_en >= a.ocurrido_en)""",
                     rango)
    hueco = []
    for quien in ("automatico", "encuestador"):
        v = [h["segundos"] for h in huecos if h["disparo"] == quien]
        hueco.append({"disparo": quien, "llamadas": len(v), "mediana_s": _cuantil(v, 0.5), "p90_s": _cuantil(v, 0.9)})
    salteos = db.todos(cur, """
        SELECT p.nombre, count(*)::int AS salteos
        FROM invoke.evento e JOIN invoke.participante p ON p.id = e.participante_id
        WHERE e.estudio_id = %(e)s AND e.tipo = 'caso_liberado' AND (e.datos ->> 'salteo')::boolean
          AND e.datos ->> 'motivo' IS DISTINCT FROM 'telefono_no_discable'
          AND e.ocurrido_en >= %(t0)s AND e.ocurrido_en < %(t1)s
        GROUP BY p.nombre ORDER BY salteos DESC, p.nombre""", rango)
    automaticos = db.uno(cur, """
        SELECT count(*)::int AS n FROM invoke.evento e
        WHERE e.estudio_id = %(e)s AND e.tipo = 'caso_liberado' AND e.autor = 'sistema'
          AND e.datos ->> 'motivo' = 'telefono_no_discable' AND e.ocurrido_en >= %(t0)s AND e.ocurrido_en < %(t1)s""", rango)["n"]
    interrumpidas = db.todos(cur, """
        SELECT COALESCE(m.etiqueta, 'Sin motivo de la lista') AS motivo, count(*)::int AS casos
        FROM invoke.evento e LEFT JOIN invoke.motivo_interrupcion m ON m.clave = e.datos ->> 'motivo_frecuente'
        WHERE e.estudio_id = %(e)s AND e.tipo = 'disposicion_encuesta' AND (e.datos ->> 'codigo')::int = 7
          AND e.ocurrido_en >= %(t0)s AND e.ocurrido_en < %(t1)s
        GROUP BY 1 ORDER BY casos DESC, 1""", rango)
    total7 = sum(f["casos"] for f in interrumpidas)
    return {
        "hueco": hueco,
        "salteos": salteos, "salteos_total": sum(f["salteos"] for f in salteos), "liberados_por_sistema": automaticos,
        "interrumpidas": [{**f, "proporcion": formulas.Tasa("Interrumpidas con este motivo", f["casos"], total7).como_dict()}
                          for f in interrumpidas],
    }


def calidad_audio(cur, estudio_id: int, t0, t1) -> dict:
    """Muestras de red tomadas durante las sesiones del estudio en el período.

    Los umbrales son los de la consola (supervision.UMBRAL_PERDIDA y UMBRAL_JITTER),
    y un puesto en Opus transcodifica contra el trunk G.711 (H4).
    """
    filas = db.todos(cur, """
        WITH s AS (SELECT participante_id, inicio, fin FROM invoke.sesion
                   WHERE estudio_id = %(e)s AND fin > %(t0)s AND inicio < %(t1)s)
        SELECT q.participante_id, p.nombre, count(*)::int AS muestras,
               count(*) FILTER (WHERE q.perdida_pct > %(perdida)s OR q.jitter_ms > %(jitter)s)::int AS degradadas,
               count(*) FILTER (WHERE q.relay)::int AS por_turn,
               count(*) FILTER (WHERE lower(q.codec) LIKE 'opus%%')::int AS transcodifica
        FROM invoke.calidad_red q
        JOIN invoke.participante p ON p.id = q.participante_id
        WHERE q.tomada_en >= %(t0)s AND q.tomada_en < %(t1)s
          AND EXISTS (SELECT 1 FROM s WHERE s.participante_id = q.participante_id
                      AND q.tomada_en >= s.inicio AND q.tomada_en <= s.fin)
        GROUP BY q.participante_id, p.nombre ORDER BY p.nombre""",
                     {"e": estudio_id, "t0": t0, "t1": t1, "perdida": supervision.UMBRAL_PERDIDA,
                      "jitter": supervision.UMBRAL_JITTER})

    def tasas(f: dict) -> dict:
        return {"degradadas": formulas.Tasa("Muestras con red degradada", f["degradadas"], f["muestras"]).como_dict(),
                "por_turn": formulas.Tasa("Muestras por TURN", f["por_turn"], f["muestras"]).como_dict(),
                "transcodifica": formulas.Tasa("Muestras transcodificando", f["transcodifica"], f["muestras"]).como_dict()}

    total = _sumar(filas, "muestras", "degradadas", "por_turn", "transcodifica")
    return {"umbral_perdida_pct": supervision.UMBRAL_PERDIDA, "umbral_jitter_ms": supervision.UMBRAL_JITTER,
            "total": {**total, **tasas(total)},
            "por_encuestador": [{**f, **tasas(f)} for f in filas]}


# ───────────────────────────── vista Muestra y cuotas ─────────────────────────────

def muestra(cur, estudio_id: int) -> dict:
    est = _estudio(cur, estudio_id)
    ahora = db.uno(cur, "SELECT clock_timestamp() AS t")["t"]
    # Lo mismo que la ficha técnica parcial: conteo_tasas sobre clasificar_casos y las fórmulas v1.
    conteo = db.uno(cur, "SELECT invoke.conteo_tasas(%s, 'parcial', %s) AS c", (estudio_id, ahora))["c"]
    ficha = formulas.ficha_tecnica(conteo, est)
    k = db.uno(cur, """SELECT count(*) FILTER (WHERE simbolo = 'EP')::int AS en_proceso,
                              count(*) FILTER (WHERE simbolo = 'EP' AND intentos = 0)::int AS sin_intentos,
                              count(*) FILTER (WHERE simbolo <> 'EP')::int AS resueltos,
                              count(*) FILTER (WHERE simbolo = 'C')::int AS completas
                       FROM invoke.clasificar_casos(%s, 'parcial', %s)""", (estudio_id, ahora))
    fuera = reportes.fuera_de_marco(cur, estudio_id)
    # C23, R23.7: sobre el log (regla 2), cada agenda cuya ventana ya terminó; una agenda sin clase
    # (antes de la 0026) es soft. Cumplida = alguna llamada al caso empezó dentro de la ventana.
    ag = db.uno(cur, """
        WITH a AS (
          SELECT e.caso_id, COALESCE(e.datos ->> 'clase', 'soft') AS clase,
                 (e.datos ->> 'agenda_desde')::timestamptz AS desde,
                 COALESCE((e.datos ->> 'agenda_hasta')::timestamptz,
                          (e.datos ->> 'agenda_desde')::timestamptz + interval '1 hour') AS hasta
          FROM invoke.evento e
          WHERE e.estudio_id = %s AND e.tipo = 'disposicion_encuesta' AND e.datos ? 'agenda_desde')
        SELECT count(*)::int AS agendas,
               count(*) FILTER (WHERE a.clase = 'hard')::int AS hard,
               count(*) FILTER (WHERE a.clase = 'hard' AND EXISTS (
                 SELECT 1 FROM invoke.evento l WHERE l.caso_id = a.caso_id AND l.tipo = 'llamada_originada'
                   AND l.ocurrido_en BETWEEN a.desde AND a.hasta))::int AS hard_en_ventana
        FROM a WHERE a.hasta < %s""", (estudio_id, ahora))
    return {
        "estudio": _cabecera(est),
        "hasta": ahora,
        "aviso_prueba": None if est["es_estudio"] else
        "Este registro está marcado como prueba o capacitación: sus tasas no van a ningún informe.",
        "cuotas": cuotas.avance(cur, estudio_id),
        "disposiciones_finales": _etiquetar(cur, est, conteo["disposiciones_finales"]),
        "tasas": ficha["tasas"],
        "advertencia_comparabilidad": ficha["advertencia_comparabilidad"],
        "aviso_corte": ficha.get("aviso_corte"),
        "tamano_marco": ficha["tamano_marco"],
        "casos_trabajados": ficha["casos_trabajados"],
        "completas_entregadas": ficha["completas_entregadas"],
        "completas_fuera_de_marco": ficha["completas_fuera_de_marco"],
        "fuera_de_marco": {"por_origen": fuera["por_origen"], "alertas_por_estrato": fuera["alertas_por_estrato"],
                           "umbral": None if est["umbral_alerta_derivados"] is None else float(est["umbral_alerta_derivados"])},
        "agotamiento": calc.agotamiento_pool(k, est["objetivo_completas"]),
        "agendas": calc.cumplimiento_agendas(ag),
        "suplentes": suplentes(cur, est),
    }


def texto_sin_cubrir(n: int) -> str:
    """R93.12: quedarse sin suplentes es una decisión de supervisión, no un detalle técnico."""
    pedidos = "Se pidió un reemplazo que no se pudo cubrir" if n == 1 else f"Se pidieron {n} reemplazos que no se pudieron cubrir"
    return (f"{pedidos}: no quedaba un suplente que sirviera (la reserva se agotó o la ranura no tenía otro). "
            "Los casos quedaron cerrados; para seguir reemplazando hay que cargar otra guía de suplentes.")


def suplentes(cur, est: dict) -> dict | None:
    """C93, R93.12: los reemplazos pedidos, los cubiertos y los que no, y la reserva sin usar. Todo del
    registro (regla 2): un pedido es un `suplente_activado`, cubierto si tiene `entrante`; la reserva son
    los casos de las guías de suplentes y la sin usar, los que ningún hecho hizo entrar. None si el
    estudio no usa suplentes."""
    if not est["sustitutos_habilitados"]:
        return None
    r = db.uno(cur, """
        WITH h AS (SELECT (datos ->> 'entrante')::bigint AS entrante FROM invoke.evento
                   WHERE estudio_id = %(e)s AND tipo = 'suplente_activado')
        SELECT (SELECT count(*) FROM h)::int AS pedidos,
               (SELECT count(*) FROM h WHERE entrante IS NOT NULL)::int AS cubiertos,
               (SELECT count(*) FROM invoke.caso c JOIN invoke.guia g ON g.id = c.guia_id AND g.de_suplentes
                 WHERE c.estudio_id = %(e)s)::int AS reserva,
               (SELECT count(*) FROM invoke.caso c JOIN invoke.guia g ON g.id = c.guia_id AND g.de_suplentes
                 WHERE c.estudio_id = %(e)s AND c.id NOT IN (SELECT entrante FROM h WHERE entrante IS NOT NULL))::int AS reserva_sin_usar""",
               {"e": est["id"]})
    no_cubiertos = r["pedidos"] - r["cubiertos"]
    return {"modo": est["modo_suplentes"], **r, "no_cubiertos": no_cubiertos,
            "aviso": texto_sin_cubrir(no_cubiertos) if no_cubiertos else None}


def _etiquetar(cur, est: dict, distribucion: dict) -> list[dict]:
    """La distribución de la ficha, con la etiqueta del diccionario de la versión del estudio."""
    v = est["version_diccionario"]
    enc = {str(r["codigo"]): r["etiqueta"] for r in db.todos(
        cur, "SELECT codigo, etiqueta FROM invoke.disposicion_encuesta WHERE version_diccionario = %s", (v,))}
    tel = {f"tel_{r['codigo']}": r["etiqueta"] for r in db.todos(
        cur, "SELECT codigo, etiqueta FROM invoke.disposicion_telefono WHERE version_diccionario = %s", (v,))}
    filas = []
    for codigo, n in distribucion.items():
        etiqueta = enc.get(codigo) or tel.get(codigo) or ("Sin intentos" if codigo == "sin_intentos" else codigo)
        filas.append({"codigo": codigo, "etiqueta": etiqueta, "casos": n,
                      "de": "telefono" if codigo.startswith("tel_") else "encuesta" if codigo in enc else "otro"})
    return sorted(filas, key=lambda f: -f["casos"])


# ───────────────────────────── vista Resumen ─────────────────────────────

def resumen(cur) -> list[dict]:
    """Una fila por operativo abierto. Sin nombres de encuestadores, y sin comparar:
    cada estudio tiene su marco y sus tasas no son comparables sin cuidado metodológico."""
    filas = []
    ahora = db.uno(cur, "SELECT clock_timestamp() AS t")["t"]
    for est in db.todos(cur, """SELECT * FROM invoke.estudio WHERE estado IN ('activo', 'pausado') AND es_estudio
                                ORDER BY codigo"""):
        _actualizar(cur, est["id"])
        hoy = db.uno(cur, "SELECT (clock_timestamp() AT TIME ZONE %s)::date AS d", (est["zona_horaria"],))["d"]
        dias = _por_dia(cur, est["id"])
        completas = sum(d["completas"] for d in dias)
        conteo = db.uno(cur, "SELECT invoke.conteo_tasas(%s, 'parcial', %s) AS c", (est["id"], ahora))["c"]
        abandono = None
        if est["modo_discado"] in ("power", "predictivo"):
            ab = db.uno(cur, "SELECT * FROM invoke.tasa_abandono(%s, %s, %s)", (est["id"], est["creado_en"], ahora))
            abandono = formulas.tasas_abandono(ab["abandonadas"], ab["conectadas"], ab["fp_amd"])["abandono_real"].como_dict()
        proy = calc.proyeccion_cierre(dias, completas, est["objetivo_completas"], hoy)
        # C99, R99.9: lo inactivo de todo el operativo (desde el día en que se creó), sin nombres.
        creado = db.uno(cur, "SELECT (%s::timestamptz AT TIME ZONE %s)::date AS d", (est["creado_en"], est["zona_horaria"]))["d"]
        ina = inactividad.del_estudio(cur, est, min(creado, hoy), hoy)
        filas.append({
            "id": est["id"], "codigo": est["codigo"], "nombre": est["nombre"], "estado": est["estado"],
            "modo_discado": est["modo_discado"],
            "dias_campo": sum(1 for d in dias if d["llamadas"] > 0),
            "completas": completas, "objetivo": est["objetivo_completas"],
            "avance": None if not est["objetivo_completas"] else
            formulas.Tasa("Avance", completas, est["objetivo_completas"]).como_dict(),
            "tasa_respuesta": formulas.tasas_marco(conteo["marco"])["respuesta"].como_dict(),
            "abandono_real": abandono,
            "fecha_estimada": proy["fecha_estimada"], "proyeccion": proy["estado"],
            # C60, R60.8: cuántas correcciones tiene el estudio (sin nombres, como el resto del resumen).
            "correcciones": db.uno(cur, "SELECT correcciones FROM invoke.estudio_correcciones(%s)", (est["id"],))["correcciones"],
            "inactivo_s": ina["inactivo_s"], "tramos_inactivos": ina["tramos"],
        })
    return filas
