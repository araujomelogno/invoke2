-- 0016: clasificar_casos sin el bucle anidado sobre las reclasificaciones.
--
-- El tablero (specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md) pide que cada vista cargue
-- en menos de 3 s con 1.500 casos y 30 días de campo. La vista Muestra y la ficha técnica pasan por
-- clasificar_casos, que con ese volumen tardaba ~2,4 s: el planificador estimaba vacía la CTE de
-- reclasificaciones (un filtro sobre la CTE `ev`) y la recorría entera una vez por cada disposición
-- de teléfono (4.220 × 14.340 filas). Materializarla la calcula una sola vez.
--
-- Misma consulta, mismo resultado: solo cambia `rec AS (` por `rec AS MATERIALIZED (`. Ninguna
-- definición de disposición ni fórmula cambia (CLAUDE.md, regla 12), así que no hay versión nueva.
-- CREATE OR REPLACE conserva los privilegios.

CREATE OR REPLACE FUNCTION invoke.clasificar_casos(p_estudio bigint, p_corte text, p_hasta timestamptz DEFAULT clock_timestamp())
RETURNS TABLE (caso_id bigint, origen text, estrato text, simbolo text, ultima_disp_enc smallint,
               ultima_disp_tel smallint, intentos integer, participante_cierre bigint)
LANGUAGE sql STABLE AS $$
  WITH est AS (
    SELECT * FROM invoke.estudio WHERE id = p_estudio
  ),
  ev AS (
    SELECT e.* FROM invoke.evento e WHERE e.estudio_id = p_estudio AND e.ocurrido_en <= p_hasta
  ),
  enc AS (
    SELECT DISTINCT ON (ev.caso_id) ev.caso_id, (ev.datos ->> 'codigo')::smallint AS codigo, ev.participante_id
    FROM ev WHERE ev.tipo = 'disposicion_encuesta' ORDER BY ev.caso_id, ev.id DESC
  ),
  tel AS (
    SELECT ev.caso_id, ev.llamada_id, (ev.datos ->> 'codigo')::smallint AS codigo, ev.id
    FROM ev WHERE ev.tipo = 'disposicion_telefono' AND ev.caso_id IS NOT NULL
  ),
  rec AS MATERIALIZED (
    -- Reclasificación de AMD: el código al que pasó la llamada (32 en v1).
    SELECT ev.llamada_id, (ev.datos ->> 'a')::smallint AS a FROM ev WHERE ev.tipo = 'reclasificacion_amd'
  ),
  tel_resumen AS (
    SELECT t.caso_id,
           (array_agg(t.codigo ORDER BY t.id DESC))[1] AS ultima,
           (array_agg(dt.estado ORDER BY t.id DESC))[1] AS ultima_estado,
           (array_agg(dt.simbolo ORDER BY t.id DESC))[1] AS ultima_simbolo,
           count(*) FILTER (WHERE dt.cuenta_intento)::int AS intentos,
           bool_or(dt.simbolo = 'AB' OR dr.simbolo = 'AB') AS abandonada,
           bool_or(dt.estado = 'habilita_encuesta') AS contesto
    FROM tel t
    CROSS JOIN est
    JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = est.version_diccionario AND dt.codigo = t.codigo
    LEFT JOIN rec ON rec.llamada_id = t.llamada_id
    LEFT JOIN invoke.disposicion_telefono dr ON dr.version_diccionario = est.version_diccionario AND dr.codigo = rec.a
    GROUP BY t.caso_id
  ),
  cerrado AS (
    SELECT DISTINCT ev.caso_id FROM ev WHERE ev.tipo = 'caso_cerrado'
  )
  SELECT c.id, c.origen, c.estrato,
    CASE
      WHEN de.simbolo IS NOT NULL AND de.efecto_caso <> 'agendar' THEN de.simbolo            -- disposición final clasificada
      WHEN de.codigo IS NOT NULL AND de.simbolo IS NULL AND de.efecto_caso = 'cerrar' THEN 'SC'  -- extendido sin clasificar
      WHEN de.codigo IS NOT NULL AND de.efecto_caso = 'reabrir' AND p_corte = 'parcial' THEN 'EP'
      WHEN de.efecto_caso = 'agendar' THEN                                                  -- agendada sin cierre
        CASE WHEN p_corte = 'cierre' OR ce.caso_id IS NOT NULL THEN de.simbolo ELSE 'EP' END
      WHEN tr.abandonada THEN
        CASE WHEN p_corte = 'cierre' OR ce.caso_id IS NOT NULL THEN 'AB' ELSE 'EP' END
      WHEN tr.ultima_estado = 'final' THEN tr.ultima_simbolo                               -- ej. No volver a llamar
      WHEN tr.contesto THEN
        CASE WHEN p_corte = 'cierre' OR ce.caso_id IS NOT NULL THEN 'NC' ELSE 'EP' END
      WHEN ce.caso_id IS NOT NULL THEN COALESCE(tr.ultima_simbolo, 'UD')                    -- tope alcanzado
      WHEN p_corte = 'cierre' THEN 'UD'                                                     -- nunca se supo (fórmulas)
      ELSE 'EP'
    END,
    enc.codigo, tr.ultima, COALESCE(tr.intentos, 0), enc.participante_id
  FROM invoke.caso c
  CROSS JOIN est
  LEFT JOIN enc ON enc.caso_id = c.id
  LEFT JOIN invoke.disposicion_encuesta de ON de.version_diccionario = est.version_diccionario AND de.codigo = enc.codigo
  LEFT JOIN tel_resumen tr ON tr.caso_id = c.id
  LEFT JOIN cerrado ce ON ce.caso_id = c.id
  WHERE c.estudio_id = p_estudio AND c.creado_en <= p_hasta
$$;
