"""C57: observabilidad del sistema (R57.2, R57.4, R57.7 y R57.8).

Todo sale de la base (ADR-001): los latidos que escriben los servicios (`invoke.latido_servicio`), lo
que la base dice de sí misma (`invoke.estado_base`), los eventos de telefonía (`invoke.llamada`, regla 2)
y las mediciones de calidad de los dos tramos (`invoke.calidad_red` del puesto y `invoke.calidad_tronco`
que guarda ari). La aplicación no le pregunta nada a Asterisk (regla 6).

Los semáforos son funciones puras (`semaforo_*`), con la regla escrita en `REGLAS`, que la pantalla
muestra al lado de cada bloque.

C108 (R108.5): el aviso de caída del tronco. Lo evalúa ari cada 30 s (`invoke.evaluar_alerta_red`) y queda como dos
hechos, el de inicio y el de fin; acá solo se lee: el aviso abierto, la medición de ahora y los últimos episodios.
"""
from __future__ import annotations

import os

from .. import db
from ..dominio import telefonia
from . import supervision

VERDE, AMARILLO, ROJO, GRIS = "verde", "amarillo", "rojo", "gris"
_ORDEN = {GRIS: 0, VERDE: 1, AMARILLO: 2, ROJO: 3}

# Los servicios que tienen que latir siempre. `descargas` corre a pedido (R57.1): se muestra, pero que
# no lata no es una falla.
SIEMPRE = ("ari", "pacer", "sala")
SERVICIOS = SIEMPRE + ("descargas",)

# Q.850 de congestión o no disponible del lado del tronco (R57.4, bloque Telefonía). Los textos son los de la tabla
# única de causas (C108, R108.6: `telefonia.TEXTOS_CAUSA`, gemela de `invoke.causa_q850`).
CAUSAS_TRONCO = frozenset({34, 38, 41, 42, 44, 47})

UMBRAL_PERDIDA = supervision.UMBRAL_PERDIDA   # los del tablero y la consola: pérdida > 3 %
UMBRAL_JITTER = supervision.UMBRAL_JITTER     # jitter > 30 ms

REGLAS = {
    "servicios": "Verde: último latido hace menos de 60 s. Amarillo: hasta 3 min. Rojo: más de 3 min o nunca, "
                 "o ari sin Asterisk, o el tronco fuera de línea. Una instancia vieja que ya tiene reemplazo "
                 "no cuenta. descargas corre a pedido (arma descargas y recalcula casos): amarillo si su última "
                 "ejecución falló.",
    "base": "Rojo: conexiones en uso ≥ 90 % del máximo, o disco ≥ 80 %. Amarillo: conexiones ≥ 75 %, alguna "
            "consulta de más de 30 s, o menos de 30 días para llegar al 80 % del disco.",
    "telefonia": "De la última hora, con al menos 10 llamadas originadas. Rojo: fallas del tronco ≥ 20 % de las "
                 "originadas, o el aviso de caída del tronco abierto. Amarillo: ≥ 5 %, o abandono del predictivo de "
                 "hoy > 3 %, o alguna llamada sin terminar hace más que el umbral de huérfanas (el tope las ignora: "
                 "algo se rompió).",
    "recalculos": "C100: los recálculos de casos de las últimas 24 h y los que siguen vivos o fallidos. Amarillo: "
                  "uno fallido sin reintentar, o uno trabado (pendiente sin tomar hace más de 1 min, o corriendo sin "
                  "avanzar hace más de 2 min: al mirarlo se vuelve a lanzar el trabajo descargas). Sin recálculos, gris.",
    "calidad": f"Muestra degradada: pérdida > {UMBRAL_PERDIDA:g} % o jitter > {UMBRAL_JITTER:g} ms. De la última "
               "hora, en cualquiera de los dos tramos: rojo con ≥ 15 % de muestras degradadas, amarillo con ≥ 5 %. "
               "Sin muestras, gris.",
}


def peor(*colores: str) -> str:
    return max(colores, key=lambda c: _ORDEN[c]) if colores else GRIS


# ───────────────────────────── R57.2 ─────────────────────────────

def salud(cur) -> bool:
    return bool(db.uno(cur, "SELECT invoke.salud_sistema() AS ok")["ok"])


# ───────────────────────────── semáforos (puros) ─────────────────────────────

def semaforo_latido(segundos: float | None) -> str:
    if segundos is None or segundos > 180:
        return ROJO
    return VERDE if segundos < 60 else AMARILLO


def semaforo_servicio(servicio: str, instancias: list[dict]) -> tuple[str, str | None]:
    """El color del servicio y, si no es verde, por qué. `instancias` viene ordenada de la más reciente
    a la más vieja, cada una con `segundos` y `datos`."""
    if servicio == "descargas":
        if not instancias:
            return GRIS, "sin ejecuciones"
        d = instancias[0]["datos"] or {}
        if d.get("resultado") == "error":
            return AMARILLO, "la última ejecución falló"
        return VERDE, None
    if not instancias:
        return ROJO, "nunca latió"
    ultima = instancias[0]
    color = semaforo_latido(ultima["segundos"])
    motivo = None if color == VERDE else f"último latido hace {_duracion(ultima['segundos'])}"
    if servicio == "ari" and color != ROJO:
        d = ultima["datos"] or {}
        if not d.get("asterisk"):
            return ROJO, "sin conexión con Asterisk"
        if d.get("tronco") == "offline":
            return ROJO, "el tronco está fuera de línea"
    return color, motivo


def semaforo_base(base: dict) -> tuple[str, list[str]]:
    motivos_rojo, motivos_amarillo = [], []
    uso = base.get("uso_conexiones")
    if uso is not None:
        if uso >= 0.9:
            motivos_rojo.append(f"conexiones al {uso:.0%} del máximo")
        elif uso >= 0.75:
            motivos_amarillo.append(f"conexiones al {uso:.0%} del máximo")
    disco = base.get("uso_disco")
    if disco is not None and disco >= 0.8:
        motivos_rojo.append(f"disco al {disco:.0%}")
    if base.get("largas"):
        motivos_amarillo.append(f"{len(base['largas'])} consulta(s) de más de 30 s")
    dias = base.get("dias_al_80")
    if dias is not None and 0 < dias < 30:
        motivos_amarillo.append(f"{dias} días para el 80 % del disco")
    if motivos_rojo:
        return ROJO, motivos_rojo + motivos_amarillo
    return (AMARILLO, motivos_amarillo) if motivos_amarillo else (VERDE, [])


def texto_alerta_red(a: dict) -> str:
    """R108.5, el texto del aviso con los parámetros con que se abrió. Gemelo de `textoAlertaRed` (observabilidad.js):
    con 20 y 10 es el del pedido."""
    return (f"Más del {a['umbral_pct']} % de las llamadas de los últimos {a['ventana_min']} minutos fallan por la red "
            "del operador. Revisá el tronco antes de seguir.")


def semaforo_telefonia(hora: dict, hoy: dict, huerfanas: int = 0, umbral_min: int | None = None,
                       alerta: dict | None = None) -> tuple[str, list[str]]:
    motivos_rojo, motivos_amarillo = [], []
    if alerta:
        # C108, R108.5: mientras el aviso de caída del tronco está abierto, rojo con su texto.
        motivos_rojo.append(texto_alerta_red(alerta))
    n = hora["originadas"]
    if n >= 10:
        fallas = hora["fallas_tronco"] / n
        if fallas >= 0.2:
            motivos_rojo.append(f"fallas del tronco: {fallas:.0%} de la última hora")
        elif fallas >= 0.05:
            motivos_amarillo.append(f"fallas del tronco: {fallas:.0%} de la última hora")
    ab = hoy.get("abandono")
    if ab is not None and ab > 0.03:
        motivos_amarillo.append(f"abandono del predictivo hoy: {ab:.1%}")
    if huerfanas:
        # C90, R90.10: la válvula tapa el síntoma; la causa sigue ahí.
        motivos_amarillo.append(f"{huerfanas} llamada(s) sin terminar hace más de {umbral_min} min: el tope las ignora")
    if motivos_rojo:
        return ROJO, motivos_rojo + motivos_amarillo
    return (AMARILLO, motivos_amarillo) if motivos_amarillo else (VERDE, [])


def semaforo_calidad(tramos: dict) -> tuple[str, list[str]]:
    colores, motivos = [], []
    for nombre, t in tramos.items():
        h = t["hora"]
        if not h["muestras"]:
            continue
        p = h["degradadas"] / h["muestras"]
        color = ROJO if p >= 0.15 else AMARILLO if p >= 0.05 else VERDE
        colores.append(color)
        if color != VERDE:
            motivos.append(f"{nombre}: {p:.0%} de muestras degradadas en la última hora")
    return (peor(*colores) if colores else GRIS), motivos


# ───────────────────────────── bloques ─────────────────────────────

def _duracion(segundos: float | None) -> str:
    if segundos is None:
        return "nunca"
    s = int(segundos)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86400:
        return f"{s // 3600} h {s % 3600 // 60} min"
    return f"{s // 86400} d"


def _servicios(cur) -> dict:
    filas = db.todos(cur, """
        SELECT servicio, instancia, revision, visto_en, datos,
               EXTRACT(epoch FROM clock_timestamp() - visto_en)::float AS segundos
        FROM invoke.latido_servicio ORDER BY servicio, visto_en DESC""")
    salida, problemas = [], []
    for s in SERVICIOS:
        inst = [f for f in filas if f["servicio"] == s]
        color, motivo = semaforo_servicio(s, inst)
        fresca = inst[0]["segundos"] if inst else None
        instancias = []
        for i, f in enumerate(inst):
            # Una instancia que ya no late y tiene una más nueva al lado fue reemplazada (Cloud Run la
            # apagó o se desplegó otra revisión): se muestra gris y no cuenta para el semáforo.
            reemplazada = i > 0 and f["segundos"] > 180 and fresca is not None and fresca <= 180
            c = (GRIS if reemplazada else semaforo_latido(f["segundos"])) if s != "descargas" else None
            instancias.append({"instancia": f["instancia"], "revision": f["revision"], "visto_en": f["visto_en"],
                               "hace": _duracion(f["segundos"]), "segundos": round(f["segundos"]),
                               "datos": f["datos"], "semaforo": c, "reemplazada": reemplazada})
        salida.append({"servicio": s, "semaforo": color, "motivo": motivo, "instancias": instancias})
        if color == ROJO or (color == AMARILLO and motivo):
            problemas.append(f"{s}: {motivo}")
    return {"semaforo": peor(*(x["semaforo"] for x in salida)), "regla": REGLAS["servicios"],
            "servicios": salida, "motivos": problemas}


def _disco_bytes() -> int | None:
    """El disco de Cloud SQL no se ve desde la base: si `INVOKE_DISCO_DB_GB` dice cuánto es, se calcula
    el uso y los días para el 80 %."""
    v = os.environ.get("INVOKE_DISCO_DB_GB", "").strip()
    try:
        return int(float(v) * 1024 ** 3) if v else None
    except ValueError:
        return None


def dias_al_80(historia: list[dict], disco: int | None) -> int | None:
    """Al ritmo de los últimos 30 días (primera y última medición), cuántos días faltan para el 80 % del
    disco. None si no hay disco declarado, menos de dos mediciones o la base no crece."""
    if not disco or len(historia) < 2:
        return None
    a, b = historia[0], historia[-1]
    dias = (b["dia"] - a["dia"]).days
    crece = (b["tamano"] - a["tamano"]) / dias if dias else 0
    if crece <= 0:
        return None
    falta = 0.8 * disco - b["tamano"]
    return max(0, int(falta / crece + 1e-9))


def _base(cur) -> dict:
    b = db.uno(cur, "SELECT invoke.estado_base() AS b")["b"]
    historia = db.todos(cur, """SELECT dia, tamano FROM invoke.medicion_base
                                WHERE dia >= (clock_timestamp() AT TIME ZONE 'UTC')::date - 30 ORDER BY dia""")
    en_uso = sum(c["n"] for c in b["conexiones"])
    disco = _disco_bytes()
    base = {"tamano": b["tamano"], "tablas": b["tablas"], "conexiones": b["conexiones"], "en_uso": en_uso,
            "maximo": b["maximo"], "uso_conexiones": round(en_uso / b["maximo"], 4) if b["maximo"] else None,
            "largas": b["largas"], "disco": disco,
            "uso_disco": round(b["tamano"] / disco, 4) if disco else None,
            "historia": [{"dia": h["dia"].isoformat(), "tamano": h["tamano"]} for h in historia],
            "dias_al_80": dias_al_80(historia, disco)}
    color, motivos = semaforo_base(base)
    return {**base, "semaforo": color, "motivos": motivos, "regla": REGLAS["base"]}


def _telefonia_periodo(cur, t0) -> dict:
    f = db.uno(cur, """
        WITH l AS (
          SELECT l.*, dt.simbolo, dt.estado AS estado_disp
          FROM invoke.llamada l
          LEFT JOIN invoke.estudio e ON e.id = l.estudio_id
          LEFT JOIN invoke.disposicion_telefono dt
                 ON dt.version_diccionario = e.version_diccionario AND dt.codigo = l.disp_tel_original
          WHERE l.originada_en >= %(t0)s)
        SELECT count(*)::int AS originadas,
               count(*) FILTER (WHERE atendida_en IS NOT NULL)::int AS atendidas,
               count(*) FILTER (WHERE upper(amd) = 'MACHINE')::int AS contestador,
               count(*) FILTER (WHERE causa_fin ~ '^[0-9]+$' AND causa_fin::int = ANY (%(causas)s))::int AS fallas_tronco,
               count(*) FILTER (WHERE tipo = 'administrativa')::int AS administrativas,
               count(*) FILTER (WHERE tipo = 'encuesta' AND modo = 'predictivo'
                                AND simbolo = 'AB' AND estado_disp <> 'revision')::int AS abandonadas,
               count(*) FILTER (WHERE tipo = 'encuesta' AND modo = 'predictivo' AND conectada_en IS NOT NULL)::int
                 AS conectadas_predictivo
        FROM l""", {"t0": t0, "causas": sorted(CAUSAS_TRONCO)})
    por_causa = db.todos(cur, """
        SELECT COALESCE(causa_fin, '(sin causa)') AS causa, count(*)::int AS n FROM invoke.llamada
        WHERE originada_en >= %s AND finalizada_en IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 5""", (t0,))
    fallas = db.todos(cur, """
        SELECT causa_fin::int AS causa, count(*)::int AS n FROM invoke.llamada
        WHERE originada_en >= %s AND causa_fin ~ '^[0-9]+$' AND causa_fin::int = ANY (%s)
        GROUP BY 1 ORDER BY 2 DESC""", (t0, sorted(CAUSAS_TRONCO)))
    ab, con = f["abandonadas"], f["conectadas_predictivo"]
    return {**f,
            "atendidas_pct": round(f["atendidas"] / f["originadas"], 4) if f["originadas"] else None,
            "abandono": round(ab / (ab + con), 4) if ab + con else None,
            "causas": [{"causa": c["causa"], "etiqueta": _etiqueta_causa(c["causa"]), "n": c["n"]} for c in por_causa],
            "fallas_por_causa": [{"causa": c["causa"], "etiqueta": telefonia.texto_causa(c["causa"]), "n": c["n"]}
                                 for c in fallas]}


def _etiqueta_causa(causa: str) -> str | None:
    """El texto de la tabla única; «(sin causa)» no lleva texto."""
    return telefonia.texto_causa(causa) if str(causa).isdigit() else None


def _telefonia(cur, t_hora, t_hoy, alerta: dict | None = None) -> dict:
    hora = _telefonia_periodo(cur, t_hora)
    hoy = _telefonia_periodo(cur, t_hoy)
    # C90 (R90.4, R90.8, R90.10, R90.11): en curso es el mismo conteo que corta el tope
    # (invoke.llamadas_en_curso: sin fin y originadas dentro del umbral de huérfanas), contra el tope
    # vigente; aparte, las que el umbral ignora y los rechazos del tope de la última hora por origen.
    u = db.uno(cur, "SELECT * FROM invoke.uso_del_tronco()")
    color, motivos = semaforo_telefonia(hora, hoy, u["huerfanas"], u["umbral_min"], alerta)
    return {"hora": hora, "hoy": hoy, "en_curso": u["en_curso"], "tope": u["tope"], "umbral_min": u["umbral_min"],
            "huerfanas": u["huerfanas"], "rechazos_hora": {"pacer": u["rechazos_pacer"], "manual": u["rechazos_manual"]},
            "semaforo": color, "motivos": motivos, "regla": REGLAS["telefonia"]}


def _calidad_periodo(cur, tabla: str, perdida: str, jitter: str, t0) -> dict:
    f = db.uno(cur, f"""
        SELECT count(*)::int AS muestras,
               count(*) FILTER (WHERE {perdida} > %(p)s OR {jitter} > %(j)s)::int AS degradadas,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY {jitter}) AS jitter_p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY {jitter}) AS jitter_p95,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY {perdida}) AS perdida_p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY {perdida}) AS perdida_p95,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY rtt_ms) AS rtt_p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY rtt_ms) AS rtt_p95
        FROM {tabla} WHERE tomada_en >= %(t0)s""", {"p": UMBRAL_PERDIDA, "j": UMBRAL_JITTER, "t0": t0})
    # percentile_cont ignora los nulos: una columna sin ningún dato queda None («sin dato», no 0).
    salida = {k: (round(float(v), 2) if v is not None and k not in ("muestras", "degradadas") else v)
              for k, v in f.items()}
    salida["degradadas_pct"] = round(f["degradadas"] / f["muestras"], 4) if f["muestras"] else None
    return salida


def _calidad(cur, t_hora, t_hoy) -> dict:
    puesto = {"hora": _calidad_periodo(cur, "invoke.calidad_red", "perdida_pct", "jitter_ms", t_hora),
              "hoy": _calidad_periodo(cur, "invoke.calidad_red", "perdida_pct", "jitter_ms", t_hoy)}
    puesto["peores"] = db.todos(cur, """
        SELECT q.participante_id, p.nombre, count(*)::int AS muestras,
               count(*) FILTER (WHERE q.perdida_pct > %(p)s OR q.jitter_ms > %(j)s)::int AS degradadas,
               round(avg(q.perdida_pct), 2) AS perdida_media, round(avg(q.jitter_ms), 2) AS jitter_medio,
               bool_or(q.relay) AS por_turn
        FROM invoke.calidad_red q JOIN invoke.participante p ON p.id = q.participante_id
        WHERE q.tomada_en >= %(t0)s
        GROUP BY q.participante_id, p.nombre
        ORDER BY count(*) FILTER (WHERE q.perdida_pct > %(p)s OR q.jitter_ms > %(j)s)::numeric / count(*) DESC,
                 avg(q.perdida_pct) DESC NULLS LAST, p.nombre
        LIMIT 5""", {"p": UMBRAL_PERDIDA, "j": UMBRAL_JITTER, "t0": t_hoy})
    puesto["por_turn"] = db.uno(cur, """
        SELECT count(DISTINCT participante_id)::int AS n FROM invoke.calidad_red
        WHERE tomada_en >= %s AND relay""", (t_hora,))["n"]
    tronco = {"hora": _calidad_periodo(cur, "invoke.calidad_tronco", "rx_perdida_pct", "rx_jitter_ms", t_hora),
              "hoy": _calidad_periodo(cur, "invoke.calidad_tronco", "rx_perdida_pct", "rx_jitter_ms", t_hoy)}
    # Lo que el proveedor dice que recibe de nosotros (RTCP, R57.5a/P-C57d): sin RTCP queda sin dato.
    tx = db.uno(cur, """SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY tx_jitter_ms) AS tx_jitter_p50,
                               percentile_cont(0.5) WITHIN GROUP (ORDER BY tx_perdida_pct) AS tx_perdida_p50
                        FROM invoke.calidad_tronco WHERE tomada_en >= %s""", (t_hoy,))
    tronco["hoy"].update({k: (round(float(v), 2) if v is not None else None) for k, v in tx.items()})
    color, motivos = semaforo_calidad({"Puesto": puesto, "Tronco": tronco})
    return {"puesto": puesto, "tronco": tronco, "semaforo": color, "motivos": motivos,
            "umbral_perdida_pct": UMBRAL_PERDIDA, "umbral_jitter_ms": UMBRAL_JITTER, "regla": REGLAS["calidad"]}


# ───────────────────────────── C108, R108.5: el aviso de caída del tronco ─────────────────────────────

_DATOS_ALERTA = ("llamadas", "fallas", "porcentaje", "por_causa", "ventana_min", "minimo", "umbral_pct", "desde", "hasta")


def alerta_red(cur) -> dict | None:
    """El aviso abierto, con la medición con que se abrió (la foto de sus parámetros), o None. Lo lee la sala para su
    cartel y Observabilidad. Una consulta sobre eventos (regla 2)."""
    e = db.uno(cur, "SELECT id, ocurrido_en, datos FROM invoke.alerta_red_vigente() WHERE id IS NOT NULL")
    if not e:
        return None
    d = e["datos"] or {}
    return {"evento_id": e["id"], "iniciada_en": e["ocurrido_en"], **{k: d.get(k) for k in _DATOS_ALERTA}}


def medicion_red(cur) -> dict:
    """La medición de ahora, con los parámetros vigentes (la misma que evalúa ari)."""
    return db.uno(cur, "SELECT * FROM invoke.medicion_red_telefonica()")


def episodios_red(cur, n: int = 10) -> list[dict]:
    """Los últimos `n` avisos, del más nuevo al más viejo: cuándo empezó y terminó cada uno (sin fin, sigue abierto) y
    el porcentaje al empezar y al terminar."""
    return db.todos(cur, """
        SELECT i.id, i.ocurrido_en AS inicio, (i.datos ->> 'porcentaje')::numeric AS porcentaje_inicio,
               (i.datos ->> 'llamadas')::int AS llamadas_inicio, t.ocurrido_en AS fin,
               (t.datos ->> 'porcentaje')::numeric AS porcentaje_fin, (t.datos ->> 'llamadas')::int AS llamadas_fin
        FROM (SELECT * FROM invoke.evento WHERE tipo = 'alerta_red_iniciada'
              ORDER BY ocurrido_en DESC, id DESC LIMIT %s) i
        LEFT JOIN invoke.evento t ON t.tipo = 'alerta_red_terminada' AND t.datos ->> 'inicio' = i.id::text
        ORDER BY i.ocurrido_en DESC, i.id DESC""", (n,))


def regla_alerta_red(m: dict) -> str:
    causas = ", ".join(str(c) for c in sorted(telefonia.CAUSAS_DE_RED))
    return (f"Aparece cuando en los últimos {m['ventana_min']} minutos hay al menos {m['minimo']} llamadas originadas "
            f"(todos los estudios) y más del {m['umbral_pct']} % terminó por una causa de red ({causas}). Se va cuando "
            "el porcentaje baja del umbral; con menos llamadas que el mínimo no aparece ni se va. Lo evalúa ari cada "
            "30 s. No pausa el discador: lo decide la supervisión. Los tres valores se cambian en Administración → "
            "Telefonía.")


def _alerta_red(cur) -> dict:
    m = medicion_red(cur)
    return {"vigente": alerta_red(cur), "medicion": m, "episodios": episodios_red(cur), "regla": regla_alerta_red(m)}


def semaforo_recalculos(filas: list[dict]) -> tuple[str, list[str]]:
    """P1: amarillo con un fallido o un trabado; verde si los hay y andan; gris si no hubo ninguno."""
    if not filas:
        return GRIS, []
    motivos = [f"{f['estudio']}: el recálculo {f['id']} falló" for f in filas if f["estado"] == "fallido"]
    motivos += [f"{f['estudio']}: el recálculo {f['id']} está trabado" for f in filas if f["trabado"]]
    return (AMARILLO if motivos else VERDE), motivos


def _recalculos(cur) -> dict:
    from . import recalculo

    filas = recalculo.lista(cur)
    color, motivos = semaforo_recalculos(filas)
    return {"semaforo": color, "motivos": motivos, "regla": REGLAS["recalculos"], "recalculos": filas}


def _zona() -> str:
    from ..config import config
    return config().zona_horaria


def general(bloques: dict) -> dict:
    """El semáforo de la pantalla: el peor de los bloques, y qué lo pinta."""
    nombres = {"servicios": "Servicios", "base": "Base", "telefonia": "Telefonía", "calidad": "Calidad del audio",
               "recalculos": "Recálculos"}
    color = peor(*(b["semaforo"] for b in bloques.values()))
    motivos = [f"{nombres[k]}: {m}" for k, b in bloques.items() if b["semaforo"] == color and color != VERDE
               for m in (b["motivos"] or [])]
    return {"semaforo": color, "motivos": motivos}


def estado(cur) -> dict:
    """R57.4: los bloques de la pantalla de Observabilidad (C100, P1: más el de recálculos; C108, R108.5: más el aviso
    de caída del tronco, que también pinta rojo el bloque Telefonía)."""
    zona = _zona()
    t = db.uno(cur, """SELECT clock_timestamp() AS ahora, clock_timestamp() - interval '1 hour' AS hora,
                              date_trunc('day', clock_timestamp() AT TIME ZONE %(z)s) AT TIME ZONE %(z)s AS hoy""",
               {"z": zona})
    aviso = _alerta_red(cur)
    bloques = {"servicios": _servicios(cur), "base": _base(cur),
               "telefonia": _telefonia(cur, t["hora"], t["hoy"], aviso["vigente"]),
               "calidad": _calidad(cur, t["hora"], t["hoy"]), "recalculos": _recalculos(cur)}
    return {"ahora": t["ahora"], "zona": zona, "general": general(bloques), **bloques, "alerta_red": aviso,
            "panel_infra": os.environ.get("INVOKE_PANEL_MONITOREO_URL") or None}
