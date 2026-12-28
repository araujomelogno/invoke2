-- C100: recálculo de casos al cambiar reintentos, franjas, topes y cuota
-- (specs/INVOKE 2 — C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md).
--
-- Sección A, franjas (R100.5 y R100.8):
--
-- * R100.5: las franjas dejan de quedar fijas con la primera llamada (se va `franja_congelada`; queda
--   `estudio_primera_llamada`, que usa el modo de suplentes). Para que los reportes no se muevan, cada evento que el
--   tablero ubica en una franja (DI-49: `llamada_originada`, `llamada_descartada`, `caso_asignado`,
--   `disposicion_encuesta`) guarda la suya en `datos.franja` al insertarse (disparador `evento_franja`, en la base:
--   cubre el puesto y el pacer). Lo anterior a esta migración no se reescribe (el log es inmutable, ADR-002): su franja
--   va a `invoke.evento_franja_previa`, escrita una sola vez acá con `franja_de` de hoy, que es la correcta porque
--   hasta acá las franjas no podían cambiar. Los reportes (`llamada`, `cdr_compat`, `tasa_contacto_observada`,
--   `tablero_calcular` y por él `tablero_actualizar`, `reconstruir_tablero` y `tablero_dia`) leen la franja guardada.
--   La franja solo se calcula en vivo para programar reintentos: `intentos_por_franja` se recuenta en cada
--   disposición de teléfono por la hora de cada disposición con las franjas vigentes (DI-239), así renombrar o mover
--   una franja no deja intentos huérfanos.
-- * R100.8: el interruptor `estudio.control_franjas` (prendido por defecto, también en los estudios existentes).
--   Apagado, el próximo intento es la hora de la disposición más la espera: sin ventana y sin tope por franja. El
--   cierre del día (`cierre_de_operacion`) no lo mira (DI-240).
-- * `config_recalculo` es la foto de lo que usa la programación de reintentos, y `proximo_intento_cfg` el algoritmo
--   de la 0034 sobre esa foto: `calcular_proximo_intento` queda como envoltorio (una sola semántica; DI-234).
--
-- Candados como en la 0046 y la 0047: evento primero, esperándolo sin tener nada; después estudio, franja,
-- regla_reintento y cuota con NOWAIT. Cinco segundos en total; si no, falla entera y se vuelve a correr. Mientras dura
-- (el relleno de la franja previa: unos 5 s por millón de eventos de esos cuatro tipos) se frenan los INSERT de
-- eventos y las lecturas del estudio: no corta llamadas, pero se aplica fuera del horario de campo.
--
-- Reemplaza funciones y vistas que el pacer consulta en cada vuelta y agrega una columna a `estudio`, que la sala y
-- el pacer leen con SELECT *: las conexiones abiertas pueden tirar «cached plan must not change result type» hasta
-- que se reinician (la guía los reinicia enseguida).

SET LOCAL lock_timeout = '5s';
DO $$
DECLARE
  v_limite timestamptz := clock_timestamp() + interval '5 seconds';
BEGIN
  LOOP
    BEGIN
      PERFORM set_config('lock_timeout',
        GREATEST(1, ceil(EXTRACT(epoch FROM v_limite - clock_timestamp()) * 1000))::bigint || 'ms', true);
      LOCK TABLE invoke.evento IN ACCESS EXCLUSIVE MODE;
      LOCK TABLE invoke.estudio IN ACCESS EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.franja IN ACCESS EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.regla_reintento IN SHARE ROW EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.cuota IN SHARE ROW EXCLUSIVE MODE NOWAIT;
      EXIT;
    EXCEPTION WHEN lock_not_available THEN
      IF clock_timestamp() >= v_limite THEN
        RAISE EXCEPTION 'la migración no consiguió sus candados en 5 s: la sala los tiene tomados; se vuelve a correr'
          USING ERRCODE = 'lock_not_available';
      END IF;
      PERFORM pg_sleep(0.05);
    END;
  END LOOP;
  PERFORM set_config('lock_timeout', '5s', true);
END $$;

-- ═════════════════════════════ A. Franjas (R100.5 y R100.8) ═════════════════════════════

-- ─────────────────────────── A1. R100.5: las franjas se pueden cambiar en campo ───────────────────────────
-- `estudio_primera_llamada` queda: la usan el modo de suplentes (0044) y la pantalla de suplentes.
DROP TRIGGER franja_congelada ON invoke.franja;
DROP FUNCTION invoke.tg_franja_congelada();

-- ─────────────────────────── A2. R100.8: el interruptor ───────────────────────────
-- Con un valor por omisión constante no reescribe la tabla: los estudios existentes y los nuevos, prendidos.
ALTER TABLE invoke.estudio ADD COLUMN control_franjas boolean NOT NULL DEFAULT true;

-- ─────────────────────────── A3. R100.5: cada evento guarda su franja ───────────────────────────
-- Los cuatro tipos que el tablero ubica en una franja (DI-49). Fuera de toda franja guarda JSON null (como
-- `franja_de`). La franja la calcula siempre la base, aunque el evento traiga una: es un hecho del momento, no un dato
-- de quien inserta. Corre antes de `evento_validar` (orden alfabético), que todavía no completó el estudio: lo busca
-- por el caso o por la llamada.
CREATE FUNCTION invoke.tg_evento_franja() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_estudio bigint := NEW.estudio_id;
BEGIN
  IF v_estudio IS NULL AND NEW.caso_id IS NOT NULL THEN
    SELECT estudio_id INTO v_estudio FROM invoke.caso WHERE id = NEW.caso_id;
  END IF;
  IF v_estudio IS NULL AND NEW.llamada_id IS NOT NULL THEN
    SELECT estudio_id INTO v_estudio FROM invoke.evento
    WHERE llamada_id = NEW.llamada_id AND tipo = 'llamada_originada' ORDER BY id LIMIT 1;
  END IF;
  IF v_estudio IS NOT NULL THEN
    NEW.datos := NEW.datos || jsonb_build_object('franja', invoke.franja_de(v_estudio, NEW.ocurrido_en));
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_franja() SET search_path = invoke, pg_temp;
-- Con el candado de evento tomado arriba, ningún INSERT entra entre el disparador y el relleno.
CREATE TRIGGER evento_franja BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('llamada_originada', 'llamada_descartada', 'caso_asignado', 'disposicion_encuesta'))
  EXECUTE FUNCTION invoke.tg_evento_franja();

-- ─────────────────────────── A4. R100.5: la franja de lo anterior ───────────────────────────
-- El log no se reescribe (ADR-002, DI-232): la franja de cada evento previo va a una tabla aparte, escrita una sola vez
-- e inmutable. IF NOT EXISTS: en una base grande la guía la crea y la prellena por tandas antes (franjas todavía
-- congeladas); acá se completa lo que falte. Sin el prellenado, con más de un millón de eventos falla sin cambiar nada.
DO $$
BEGIN
  IF to_regclass('invoke.evento_franja_previa') IS NULL
     AND (SELECT reltuples FROM pg_class WHERE oid = 'invoke.evento'::regclass) > 1e6 THEN
    RAISE EXCEPTION 'falta invoke.evento_franja_previa: con más de un millón de eventos se crea y se prellena antes, por tandas (paso B2 de la guía)'
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS invoke.evento_franja_previa (
  evento_id bigint PRIMARY KEY,
  franja    text
);
COMMENT ON TABLE invoke.evento_franja_previa IS
  'C100 (R100.5): franja de los eventos anteriores a la 0048 que el tablero ubica en una franja; los posteriores la guardan en datos.franja';
-- La misma lógica que franja_de, en conjunto (fila por fila tarda cuatro veces más).
INSERT INTO invoke.evento_franja_previa (evento_id, franja)
SELECT ev.id,
       (SELECT f.nombre FROM invoke.franja f
         WHERE f.estudio_id = ev.estudio_id AND f.tipo_dia = invoke.tipo_dia(x.l::date)
           AND x.l::time >= f.desde AND x.l::time < f.hasta ORDER BY f.desde LIMIT 1)
FROM invoke.evento ev
JOIN invoke.estudio e ON e.id = ev.estudio_id
CROSS JOIN LATERAL (SELECT ev.ocurrido_en AT TIME ZONE e.zona_horaria AS l) x
WHERE ev.tipo IN ('llamada_originada', 'llamada_descartada', 'caso_asignado', 'disposicion_encuesta')
  AND NOT (ev.datos ? 'franja')
  AND NOT EXISTS (SELECT 1 FROM invoke.evento_franja_previa p WHERE p.evento_id = ev.id)
ON CONFLICT (evento_id) DO NOTHING;
CREATE OR REPLACE TRIGGER evento_franja_previa_inmutable BEFORE UPDATE OR DELETE ON invoke.evento_franja_previa
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_evento_inmutable();
CREATE OR REPLACE TRIGGER evento_franja_previa_inmutable_truncate BEFORE TRUNCATE ON invoke.evento_franja_previa
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_evento_inmutable();

-- ─────────────────────────── A5. R100.5: los reportes leen la franja guardada ───────────────────────────

-- La franja de un evento: la guardada si la trae (también null, fuera de franja); si no, la previa.
CREATE FUNCTION invoke.franja_del_evento(p_id bigint, p_datos jsonb) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN p_datos ? 'franja' THEN p_datos ->> 'franja'
              ELSE (SELECT franja FROM invoke.evento_franja_previa WHERE evento_id = p_id) END
$$;

-- 0007: la vista de llamadas suma la franja guardada, al final (CREATE OR REPLACE VIEW solo agrega columnas al final).
CREATE OR REPLACE VIEW invoke.llamada AS
  SELECT o.llamada_id,
         o.estudio_id,
         o.caso_id,
         COALESCE(con.participante_id, o.participante_id) AS participante_id,
         (o.datos ->> 'telefono_id')::bigint AS telefono_id,
         o.datos ->> 'numero'               AS numero,
         o.datos ->> 'modo'                 AS modo,
         COALESCE(o.datos ->> 'tipo', 'encuesta') AS tipo,
         o.ocurrido_en                      AS originada_en,
         ate.ocurrido_en                    AS atendida_en,
         con.ocurrido_en                    AS conectada_en,
         fin.ocurrido_en                    AS finalizada_en,
         (fin.datos ->> 'causa')            AS causa_fin,
         amd.datos ->> 'resultado'          AS amd,
         (dt.datos ->> 'codigo')::smallint  AS disp_tel_original,
         CASE WHEN rc.id IS NOT NULL THEN 32::smallint ELSE (dt.datos ->> 'codigo')::smallint END AS disp_tel,
         rc.id IS NOT NULL                  AS reclasificada,
         des.id IS NOT NULL                 AS descartada,
         gra.datos ->> 'archivo'            AS grabacion,
         EXTRACT(epoch FROM (fin.ocurrido_en - con.ocurrido_en))::integer AS segundos_conectada,
         EXTRACT(epoch FROM (fin.ocurrido_en - o.ocurrido_en))::integer   AS segundos_total,
         CASE WHEN o.datos ? 'franja' THEN o.datos ->> 'franja' ELSE fp.franja END AS franja
  FROM invoke.evento o
  LEFT JOIN invoke.evento_franja_previa fp ON fp.evento_id = o.id
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_atendida'   ORDER BY id LIMIT 1) ate ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_conectada'  ORDER BY id LIMIT 1) con ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_finalizada' ORDER BY id LIMIT 1) fin ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'amd_resultado'      ORDER BY id LIMIT 1) amd ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'disposicion_telefono' LIMIT 1) dt ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'reclasificacion_amd' LIMIT 1) rc ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_descartada' LIMIT 1) des ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'grabacion' ORDER BY id DESC LIMIT 1) gra ON true
  WHERE o.tipo = 'llamada_originada';

-- 0008: el CDR compatible cuenta mañana y tarde por la franja guardada de cada llamada (sigue contando por nombre:
-- una franja renombrada deja de sumar en esas dos columnas, que son del formato heredado que se retira).
CREATE OR REPLACE VIEW invoke.cdr_compat AS
  SELECT
    l.originada_en                                     AS calldate,
    e.codigo                                           AS campana,
    e.es_estudio                                       AS es_estudio,
    split_part(u.email, '@', 1)                        AS agente,
    l.numero                                           AS dst,
    l.llamada_id::text                                 AS uniqueid,
    COALESCE(l.segundos_total, 0)                      AS duration,
    COALESCE(l.segundos_conectada, 0)                  AS billsec,
    CASE WHEN l.atendida_en IS NOT NULL THEN 'ANSWERED'
         WHEN l.disp_tel = 3 THEN 'BUSY'
         WHEN l.disp_tel IN (7, 8) THEN 'FAILED'
         ELSE 'NO ANSWER' END                          AS disposition,
    invoke.etiqueta_cdr(dt.equivalente_cdr, dt.sin_equivalente, l.disp_tel, dt.etiqueta)
      || '|' ||
    invoke.etiqueta_cdr(de.equivalente_cdr, de.sin_equivalente, enc.codigo, de.etiqueta)
                                                       AS disposicion,
    (SELECT count(*) FROM invoke.llamada x WHERE x.caso_id = l.caso_id AND x.disp_tel IS NOT NULL
       AND x.originada_en <= l.originada_en AND x.franja = 'manana')::int AS intentos_manana,
    (SELECT count(*) FROM invoke.llamada x WHERE x.caso_id = l.caso_id AND x.disp_tel IS NOT NULL
       AND x.originada_en <= l.originada_en AND x.franja = 'tarde')::int AS intentos_tarde,
    c.estrato                                          AS estrato,
    c.origen                                           AS origen_caso,
    l.modo                                             AS tipo_marcador,
    l.tipo                                             AS tipo_llamada
  FROM invoke.llamada l
  JOIN invoke.estudio e ON e.id = l.estudio_id
  LEFT JOIN invoke.caso c ON c.id = l.caso_id
  LEFT JOIN invoke.participante p ON p.id = l.participante_id
  LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid
  LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = e.version_diccionario AND dt.codigo = l.disp_tel
  LEFT JOIN LATERAL (
    SELECT (x.datos ->> 'codigo')::smallint AS codigo FROM invoke.evento x
    WHERE x.llamada_id = l.llamada_id AND x.tipo = 'disposicion_encuesta' ORDER BY x.id DESC LIMIT 1) enc ON true
  LEFT JOIN invoke.disposicion_encuesta de ON de.version_diccionario = e.version_diccionario AND de.codigo = enc.codigo
  WHERE NOT l.descartada;

-- 0011: la tasa de contacto por franja (la usa el pacer) filtra por la franja guardada de cada llamada.
CREATE OR REPLACE FUNCTION invoke.tasa_contacto_observada(p_estudio bigint, p_franja text, p_desde timestamptz)
RETURNS TABLE (intentos integer, contactos_humanos integer, tasa numeric)
LANGUAGE sql STABLE AS $$
  WITH l AS (
    SELECT l.*, dt.estado, dt.simbolo
    FROM invoke.llamada l
    JOIN invoke.estudio e ON e.id = l.estudio_id
    LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = e.version_diccionario AND dt.codigo = l.disp_tel
    WHERE l.estudio_id = p_estudio AND l.tipo = 'encuesta' AND l.originada_en >= p_desde
      AND NOT l.descartada AND l.disp_tel IS NOT NULL
      AND (p_franja IS NULL OR l.franja = p_franja)
  )
  -- Contacto humano: contestó o fue un abandono (alguien atendió del otro lado).
  SELECT count(*)::int,
         count(*) FILTER (WHERE estado = 'habilita_encuesta' OR simbolo = 'AB')::int,
         CASE WHEN count(*) > 0
              THEN round(count(*) FILTER (WHERE estado = 'habilita_encuesta' OR simbolo = 'AB')::numeric / count(*), 4) END
  FROM l
$$;

-- 0015/0031: el tablero, con la franja guardada de cada evento (la atribución de DI-49 no cambia: llamadas por su
-- origen, completas por su disposición de encuesta, descartadas, frescos y reintentos por su evento). Lo usan
-- `tablero_actualizar` (que rehace hoy y ayer) y `reconstruir_tablero`: cambiar franjas ya no mueve lo publicado.
CREATE OR REPLACE FUNCTION invoke.tablero_calcular(p_estudio bigint, p_desde date, p_hasta date)
RETURNS SETOF invoke.tablero_dia
LANGUAGE sql STABLE AS $$
  WITH lim AS (
    SELECT (p_desde::timestamp AT TIME ZONE e.zona_horaria) AS t0,
           ((p_hasta + 1)::timestamp AT TIME ZONE e.zona_horaria) AS t1,
           e.zona_horaria AS tz, e.version_diccionario AS v
    FROM invoke.estudio e WHERE e.id = p_estudio
  ),
  l AS (
    SELECT l.*, dto.simbolo AS simbolo_orig, dto.estado AS estado_orig, dtv.simbolo AS simbolo_vig, dtv.estado AS estado_vig,
           (l.originada_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(l.franja, 'fuera_de_franja') AS franja_r
    FROM invoke.llamada l
    CROSS JOIN lim
    LEFT JOIN invoke.disposicion_telefono dto ON dto.version_diccionario = lim.v AND dto.codigo = l.disp_tel_original
    LEFT JOIN invoke.disposicion_telefono dtv ON dtv.version_diccionario = lim.v AND dtv.codigo = l.disp_tel
    WHERE l.estudio_id = p_estudio AND l.tipo = 'encuesta' AND l.originada_en >= lim.t0 AND l.originada_en < lim.t1
  ),
  por_llamada AS (
    SELECT dia, franja_r AS franja,
           count(*)::int AS llamadas,
           count(*) FILTER (WHERE conectada_en IS NOT NULL)::int AS conectadas,
           count(*) FILTER (WHERE simbolo_orig = 'AB' AND estado_orig <> 'revision')::int AS abandonadas,
           count(*) FILTER (WHERE reclasificada)::int AS fp_amd,
           count(*) FILTER (WHERE disp_tel_original = 31)::int AS amd_maquina,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL)::int AS intentos,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL AND estado_vig = 'habilita_encuesta')::int AS contactos,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL
                              AND (estado_vig = 'habilita_encuesta' OR simbolo_vig = 'AB'))::int AS contactos_humanos
    FROM l GROUP BY dia, franja_r
  ),
  -- Disposiciones de encuesta de todo el estudio hasta el fin del rango: el cambio neto
  -- de un caso depende de su disposición anterior, aunque sea de otro día.
  -- C60 (0031): después de cada disposición, la vigente del caso es la de mayor posición
  -- (invoke.posicion_disp_enc), no la última escrita: corregir un intento viejo no cambia el caso.
  vig AS (
    SELECT e.id, e.caso_id, e.ocurrido_en, invoke.franja_del_evento(e.id, e.datos) AS franja,
           (max(ARRAY[invoke.posicion_disp_enc(e.id, e.datos), e.id, (e.datos ->> 'codigo')::bigint])
              OVER (PARTITION BY e.caso_id ORDER BY e.id))[3]::smallint AS codigo
    FROM invoke.evento e
    CROSS JOIN lim
    WHERE e.estudio_id = p_estudio AND e.tipo = 'disposicion_encuesta' AND e.ocurrido_en < lim.t1
  ),
  disp AS (
    SELECT e.ocurrido_en, e.franja, c.origen,
           COALESCE(d.simbolo = 'C' AND d.efecto_caso <> 'agendar', false) AS es_c,
           lag(COALESCE(d.simbolo = 'C' AND d.efecto_caso <> 'agendar', false))
             OVER (PARTITION BY e.caso_id ORDER BY e.id) AS era_c
    FROM vig e
    CROSS JOIN lim
    JOIN invoke.caso c ON c.id = e.caso_id
    LEFT JOIN invoke.disposicion_encuesta d ON d.version_diccionario = lim.v AND d.codigo = e.codigo
  ),
  por_completa AS (
    SELECT (ocurrido_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(franja, 'fuera_de_franja') AS franja,
           sum(es_c::int - COALESCE(era_c, false)::int)::int AS completas,
           COALESCE(sum(es_c::int - COALESCE(era_c, false)::int) FILTER (WHERE origen <> 'marco'), 0)::int AS completas_fuera_marco
    FROM disp CROSS JOIN lim
    WHERE ocurrido_en >= lim.t0
    GROUP BY 1, 2
  ),
  por_evento AS (
    SELECT (e.ocurrido_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(invoke.franja_del_evento(e.id, e.datos), 'fuera_de_franja') AS franja,
           count(*) FILTER (WHERE e.tipo = 'llamada_descartada')::int AS descartadas,
           count(*) FILTER (WHERE e.tipo <> 'llamada_descartada' AND e.datos ->> 'poblacion' = 'fresco')::int AS frescos,
           count(*) FILTER (WHERE e.tipo <> 'llamada_descartada' AND e.datos ->> 'poblacion' = 'reintento')::int AS reintentos
    FROM invoke.evento e CROSS JOIN lim
    WHERE e.estudio_id = p_estudio AND e.ocurrido_en >= lim.t0 AND e.ocurrido_en < lim.t1
      AND (e.tipo = 'llamada_descartada' OR (e.tipo IN ('caso_asignado', 'llamada_originada') AND e.datos ? 'poblacion'))
    GROUP BY 1, 2
  ),
  claves AS (
    SELECT dia, franja FROM por_llamada UNION SELECT dia, franja FROM por_completa UNION SELECT dia, franja FROM por_evento
  )
  SELECT p_estudio, k.dia, k.franja,
         COALESCE(a.llamadas, 0), COALESCE(a.conectadas, 0), COALESCE(a.abandonadas, 0), COALESCE(a.fp_amd, 0),
         COALESCE(a.amd_maquina, 0), COALESCE(a.intentos, 0), COALESCE(a.contactos, 0), COALESCE(a.contactos_humanos, 0),
         COALESCE(v.descartadas, 0), COALESCE(c.completas, 0), COALESCE(c.completas_fuera_marco, 0),
         COALESCE(v.frescos, 0), COALESCE(v.reintentos, 0)
  FROM claves k
  LEFT JOIN por_llamada a ON a.dia = k.dia AND a.franja = k.franja
  LEFT JOIN por_completa c ON c.dia = k.dia AND c.franja = k.franja
  LEFT JOIN por_evento v ON v.dia = k.dia AND v.franja = k.franja
$$;

-- ─────────────────────────── A6. La programación de reintentos sobre una foto de la configuración ───────────────────────────

-- La foto de lo que usa la programación de reintentos (DI-234). Barata: no cuenta nada.
CREATE FUNCTION invoke.config_recalculo(p_estudio bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object(
    'zona', e.zona_horaria,
    'tope_caso', e.tope_intentos_caso,
    'tope_franja', e.tope_intentos_franja,
    'control_franjas', e.control_franjas,
    'version_diccionario', e.version_diccionario,
    'franjas', COALESCE((SELECT jsonb_agg(jsonb_build_object('tipo_dia', f.tipo_dia, 'nombre', f.nombre,
                                                             'desde', f.desde, 'hasta', f.hasta)
                                          ORDER BY f.tipo_dia, f.desde, f.nombre)
                         FROM invoke.franja f WHERE f.estudio_id = e.id), '[]'::jsonb),
    'reglas', COALESCE((SELECT jsonb_object_agg(r.codigo_telefono::text,
                                                jsonb_build_object('espera', r.espera_min, 'tope', r.tope, 'ventana', r.ventana))
                        FROM invoke.regla_reintento r WHERE r.estudio_id = e.id), '{}'::jsonb))
  FROM invoke.estudio e WHERE e.id = p_estudio
$$;

-- A qué franja de la foto pertenece un instante: lo mismo que `franja_de` (0034), con las franjas de la foto.
CREATE FUNCTION invoke.franja_en(p_cfg jsonb, p_t timestamptz) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT f ->> 'nombre'
  FROM jsonb_array_elements(p_cfg -> 'franjas') f
  CROSS JOIN LATERAL (SELECT p_t AT TIME ZONE (p_cfg ->> 'zona') AS l) x
  WHERE f ->> 'tipo_dia' = invoke.tipo_dia(x.l::date)
    AND x.l::time >= (f ->> 'desde')::time
    AND x.l::time <  (f ->> 'hasta')::time
  ORDER BY (f ->> 'desde')::time LIMIT 1
$$;

-- El próximo intento: el algoritmo de la 0034 tal cual, con las franjas y el tope de la foto. R100.8: con el control de
-- franjas apagado, o sin franjas, es la base que recibe (la disposición más la espera): sin ventana y sin tope por
-- franja, nunca NULL.
CREATE FUNCTION invoke.proximo_intento_cfg(
  p_cfg jsonb, p_desde timestamptz, p_ventana text, p_franja_previa text, p_por_franja jsonb
) RETURNS timestamptz LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  v_tz     text := p_cfg ->> 'zona';
  v_tope   integer := (p_cfg ->> 'tope_franja')::int;
  v_dia    date;
  v_inicio timestamptz;
  v_fin    timestamptz;
  v_mejor  timestamptz;
  v_cualq  timestamptz;
  f        record;
BEGIN
  IF COALESCE(jsonb_array_length(p_cfg -> 'franjas'), 0) = 0
     OR NOT COALESCE((p_cfg ->> 'control_franjas')::boolean, true) THEN
    RETURN p_desde;
  END IF;
  FOR i IN 0..14 LOOP
    v_dia := (p_desde AT TIME ZONE v_tz)::date + i;
    FOR f IN SELECT x ->> 'nombre' AS nombre, (x ->> 'desde')::time AS desde, (x ->> 'hasta')::time AS hasta
             FROM jsonb_array_elements(p_cfg -> 'franjas') x
             WHERE x ->> 'tipo_dia' = invoke.tipo_dia(v_dia) ORDER BY 2 LOOP
      CONTINUE WHEN COALESCE((p_por_franja ->> f.nombre)::int, 0) >= v_tope;
      v_inicio := greatest(p_desde, (v_dia + f.desde) AT TIME ZONE v_tz);
      v_fin    := (v_dia + f.hasta) AT TIME ZONE v_tz;
      CONTINUE WHEN v_inicio >= v_fin;
      IF v_cualq IS NULL THEN v_cualq := v_inicio; END IF;
      IF p_ventana = 'cualquiera' OR p_franja_previa IS NULL
         OR (p_ventana = 'misma' AND f.nombre = p_franja_previa)
         OR (p_ventana = 'rotar' AND f.nombre <> p_franja_previa) THEN
        v_mejor := v_inicio;
        EXIT;
      END IF;
    END LOOP;
    EXIT WHEN v_mejor IS NOT NULL;
  END LOOP;
  RETURN COALESCE(v_mejor, v_cualq);
END $$;

-- Misma firma y mismo GRANT que en la 0004: ahora envuelve a proximo_intento_cfg con la foto vigente.
CREATE OR REPLACE FUNCTION invoke.calcular_proximo_intento(
  p_estudio bigint, p_desde timestamptz, p_ventana text, p_franja_previa text, p_por_franja jsonb
) RETURNS timestamptz LANGUAGE sql STABLE AS $$
  SELECT invoke.proximo_intento_cfg(invoke.config_recalculo(p_estudio), p_desde, p_ventana, p_franja_previa, p_por_franja)
$$;

-- R100.3 punto 1 y DI-239: los intentos por franja de un caso, recontados con las franjas de la foto por la hora de cada
-- disposición de teléfono que cuenta intento (exactamente lo que suma la 0004), las anteriores a `p_antes_de` (todas
-- si es NULL). Fuera de toda franja, 'fuera_de_franja'.
CREATE FUNCTION invoke.recuento_por_franja(p_caso bigint, p_cfg jsonb, p_antes_de bigint DEFAULT NULL) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT COALESCE(jsonb_object_agg(x.franja, x.n), '{}'::jsonb)
  FROM (SELECT COALESCE(invoke.franja_en(p_cfg, e.ocurrido_en), 'fuera_de_franja') AS franja, count(*) AS n
        FROM invoke.evento e
        JOIN invoke.disposicion_telefono d ON d.version_diccionario = (p_cfg ->> 'version_diccionario')::int
         AND d.codigo = (e.datos ->> 'codigo')::smallint
        WHERE e.caso_id = p_caso AND e.tipo = 'disposicion_telefono' AND d.cuenta_intento
          AND (p_antes_de IS NULL OR e.id < p_antes_de)
        GROUP BY 1) x
$$;

-- ─────────────────────────── A7. La proyección: recuento antes de cada disposición de teléfono ───────────────────────────
-- Igual que en 0017 a 0031, se envuelve la función anterior. Antes de aplicar una disposición de teléfono,
-- `intentos_por_franja` se recuenta con las franjas vigentes (las disposiciones anteriores a esta); después la 0004
-- suma la de esta como siempre. Así una franja renombrada o movida no deja intentos huérfanos y la reconstrucción
-- (que reaplica en orden) da lo mismo que en vivo.
ALTER FUNCTION invoke.aplicar_evento_caso(invoke.evento) RENAME TO aplicar_evento_caso_0047;

CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF e.tipo = 'disposicion_telefono' AND e.caso_id IS NOT NULL THEN
    UPDATE invoke.caso_estado ce
    SET intentos_por_franja = invoke.recuento_por_franja(e.caso_id, invoke.config_recalculo(ce.estudio_id), e.id)
    WHERE ce.caso_id = e.caso_id;
  END IF;
  PERFORM invoke.aplicar_evento_caso_0047(e);
END $$;

-- ═════════════════════════════ F. Accesos (también en db/accesos_esperados.txt) ═════════════════════════════
-- `evento_franja_previa` es de solo lectura para todos (la escribe esta migración); la leen los reportes que corren
-- con los permisos de quien los llama (tablero_calcular).
GRANT SELECT ON invoke.evento_franja_previa TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.franja_del_evento(bigint, jsonb) TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.config_recalculo(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.franja_en(jsonb, timestamptz) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.proximo_intento_cfg(jsonb, timestamptz, text, text, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.recuento_por_franja(bigint, jsonb, bigint) TO invoke_app;
