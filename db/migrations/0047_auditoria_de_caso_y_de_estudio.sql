-- C102 y C103: auditoría de caso y de estudio (specs/INVOKE 2 — C102 y C103 auditoría de caso y de estudio.md).
--
-- La traducción de cada evento a palabras (R102.1, R102.2) vive en Python, en un solo lugar
-- (invoke/dominio/auditoria.py, DI-227). Esta migración suma lo que es de la base:
--
-- * R102.3: dos hechos nuevos, `auditoria_consultada` y `auditoria_descargada`. Son hechos del estudio, sin caso, y
--   un disparador exige que su autor sea supervisión o administración activa (regla 3), además de la ruta.
-- * R102.4: `invoke.puede_auditar`, el acceso (supervisión y administración, a todos los estudios; investigación no).
-- * R102.5: la búsqueda de los casos de un número, por la muestra y por las llamadas, con un índice parcial sobre el
--   número de `llamada_originada` (la misma expresión en el índice y en la función: si no, el planner no lo toma).
-- * R102.6: la historia de un caso (sus eventos, los sin caso de sus llamadas, la carga de su muestra, el suplente
--   que lo trajo y la lista negra de sus números).
-- * R103.1: la única definición del filtro de la auditoría de estudio, inlinable, con un índice cubriente.
-- * R103.2: el tipo `auditoria` en la cola de C20 (CSV), su pedido y su enlace (solo quien pidió).
--
-- Los dos índices sobre invoke.evento se arman antes, con CREATE INDEX CONCURRENTLY, en el paso de la guía (DI-233):
-- acá van con IF NOT EXISTS (bases nuevas y tests) y una guarda que falla sin cambiar nada si quedaron inválidos,
-- distintos o si faltan en una base grande. Los candados como en la 0046: evento primero, esperándolo sin tener
-- nada; descarga con NOWAIT. Cinco segundos en total; si no, falla entera y se vuelve a correr. El CHECK de los tipos
-- va al final, NOT VALID: el VALIDATE es un paso aparte de la guía.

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
      LOCK TABLE invoke.descarga IN ACCESS EXCLUSIVE MODE NOWAIT;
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

-- ─────────────────────────── los índices: la guarda (DI-233) ───────────────────────────

-- Un CREATE INDEX CONCURRENTLY que falla deja el índice inválido, y IF NOT EXISTS lo saltearía: se mira indisvalid.
-- La definición se compara con search_path vacío, así sale calificada igual en cualquier sesión.
DO $$
DECLARE
  v_camino   text := current_setting('search_path');
  v_esperado text;
  v_nombre   text;
  v_oid      oid;
  v_valido   boolean;
  v_def      text;
BEGIN
  PERFORM set_config('search_path', 'pg_catalog', true);
  FOR v_nombre, v_esperado IN VALUES
    ('evento_auditoria_idx',
     'CREATE INDEX evento_auditoria_idx ON invoke.evento USING btree (estudio_id, ocurrido_en, id) '
     'INCLUDE (tipo, participante_id, llamada_id)'),
    ('evento_auditoria_numero_idx',
     'CREATE INDEX evento_auditoria_numero_idx ON invoke.evento USING btree (estudio_id, '
     'COALESCE((datos ->> ''numero_normalizado''::text), invoke.normalizar_telefono((datos ->> ''numero''::text)))) '
     'WHERE ((tipo = ''llamada_originada''::text) AND (caso_id IS NOT NULL))')
  LOOP
    SELECT i.indexrelid, i.indisvalid, pg_get_indexdef(i.indexrelid) INTO v_oid, v_valido, v_def
    FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'invoke' AND c.relname = v_nombre;
    IF v_oid IS NOT NULL AND NOT v_valido THEN
      RAISE EXCEPTION 'el índice invoke.% quedó inválido: DROP INDEX CONCURRENTLY invoke.% y repetí el paso B2 de la guía',
        v_nombre, v_nombre USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;
    IF v_oid IS NOT NULL AND v_def <> v_esperado THEN
      RAISE EXCEPTION 'el índice invoke.% no es el esperado: %', v_nombre, v_def
        USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;
    IF v_oid IS NULL AND (SELECT reltuples FROM pg_class WHERE oid = 'invoke.evento'::regclass) > 1e6 THEN
      RAISE EXCEPTION 'falta el índice invoke.%: con más de un millón de eventos se arma antes con CREATE INDEX CONCURRENTLY (paso B2 de la guía)',
        v_nombre USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;
    v_oid := NULL;
  END LOOP;
  PERFORM set_config('search_path', v_camino, true);
END $$;

-- R103.1: la auditoría de estudio lee solo el índice (Index Only Scan) para el total y la vista previa.
CREATE INDEX IF NOT EXISTS evento_auditoria_idx ON invoke.evento (estudio_id, ocurrido_en, id)
  INCLUDE (tipo, participante_id, llamada_id);
-- R102.5: el número de cada llamada de caso. Las anteriores a la 0013 no traen el normalizado: se normaliza acá.
-- Si una migración futura cambia invoke.normalizar_telefono, hay que hacer REINDEX (como telefono, 0021).
CREATE INDEX IF NOT EXISTS evento_auditoria_numero_idx ON invoke.evento
  (estudio_id, (COALESCE(datos ->> 'numero_normalizado', invoke.normalizar_telefono(datos ->> 'numero'))))
  WHERE tipo = 'llamada_originada' AND caso_id IS NOT NULL;

-- ─────────────────────────── la cola de C20: el tipo auditoria (R103.2) ───────────────────────────

ALTER TABLE invoke.descarga DROP CONSTRAINT descarga_tipo_check;
ALTER TABLE invoke.descarga ADD CONSTRAINT descarga_tipo_check
  CHECK (tipo IN ('grabaciones', 'detalle_llamadas', 'fuera_de_recorrido', 'auditoria'));
ALTER TABLE invoke.descarga DROP CONSTRAINT descarga_formato_check;
ALTER TABLE invoke.descarga ADD CONSTRAINT descarga_formato_check CHECK (
  (tipo = 'grabaciones' AND formato IN ('wav', 'mp3'))
  OR (tipo = 'detalle_llamadas' AND formato IN ('invoke', 'cdr'))
  OR (tipo = 'fuera_de_recorrido' AND formato = 'xlsx')
  OR (tipo = 'auditoria' AND formato = 'csv'));

-- ─────────────────────────── el acceso (R102.4) ───────────────────────────

-- Supervisión y administración activas, a todos los estudios (como puede_descargar, 0025); investigación no. Tiene
-- nombre propio para poder cambiar sin tocar las grabaciones.
CREATE FUNCTION invoke.puede_auditar(p_uid text, p_estudio bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM invoke.usuario u WHERE u.uid = p_uid AND u.activo
                   AND u.roles && ARRAY['supervisor', 'administrador'])
     AND EXISTS (SELECT 1 FROM invoke.estudio e WHERE e.id = p_estudio)
$$;

-- ─────────────────────────── las fuentes (sin SECURITY DEFINER ni SET: el planner las inlina) ───────────────────────────

-- R102.5: los casos del estudio con ese número, en la muestra (telefono_estudio_numero_idx) o en una llamada
-- (evento_auditoria_numero_idx, con su misma expresión). Las administrativas no tienen caso: quedan afuera.
CREATE FUNCTION invoke.auditoria_casos_por_numero(p_estudio bigint, p_numero text)
RETURNS TABLE (caso_id bigint, por_muestra boolean, por_llamada boolean)
LANGUAGE sql STABLE AS $$
  SELECT x.caso_id, bool_or(x.por_muestra), bool_or(NOT x.por_muestra)
  FROM (
    SELECT t.caso_id, true AS por_muestra
    FROM invoke.telefono t
    WHERE t.estudio_id = p_estudio AND t.numero_normalizado = invoke.normalizar_telefono(p_numero)
    UNION ALL
    SELECT o.caso_id, false
    FROM invoke.evento o
    WHERE o.tipo = 'llamada_originada' AND o.caso_id IS NOT NULL AND o.estudio_id = p_estudio
      AND COALESCE(o.datos ->> 'numero_normalizado', invoke.normalizar_telefono(o.datos ->> 'numero'))
          = invoke.normalizar_telefono(p_numero)
  ) x
  WHERE invoke.normalizar_telefono(p_numero) <> ''
  GROUP BY x.caso_id
  ORDER BY x.caso_id
$$;

-- R102.6: la historia completa de un caso, sin límite. Cinco fuentes que no se pisan:
--   (a) sus eventos;
--   (b) los eventos sin caso de sus llamadas (llamada_timbrando, grabacion_subida);
--   (c) la carga de su muestra: la primera muestra_cargada de su guía desde que se creó (un caso de muestra no tiene
--       caso_creado; el caso y la carga van en la misma transacción). Los fuera de marco empiezan en caso_creado;
--   (d) el suplente_activado que lo trajo (está en el caso caído, con este en datos.entrante);
--   (e) la lista negra global de sus números (validada, descartada, baja), por evento_lista_negra_idx.
-- El orden lo pone quien la lee: (ocurrido_en, id).
CREATE FUNCTION invoke.auditoria_eventos_caso(p_caso bigint) RETURNS SETOF invoke.evento
LANGUAGE sql STABLE AS $$
  SELECT e.* FROM invoke.evento e WHERE e.caso_id = p_caso
  UNION ALL
  SELECT e.* FROM invoke.evento e
  WHERE e.caso_id IS NULL
    AND e.llamada_id IN (SELECT o.llamada_id FROM invoke.evento o
                         WHERE o.caso_id = p_caso AND o.tipo = 'llamada_originada' AND o.llamada_id IS NOT NULL)
  UNION ALL
  SELECT m.* FROM invoke.caso c
  CROSS JOIN LATERAL (
    SELECT x.* FROM invoke.evento x
    WHERE x.tipo = 'muestra_cargada' AND x.estudio_id = c.estudio_id AND x.datos ->> 'guia_id' = c.guia_id::text
      AND x.ocurrido_en >= c.creado_en AND x.ocurrido_en < c.creado_en + interval '1 day'
    ORDER BY x.ocurrido_en, x.id
    LIMIT 1) m
  WHERE c.id = p_caso AND c.origen IN ('marco', 'lista_externa')
  UNION ALL
  SELECT e.* FROM invoke.caso c
  JOIN invoke.evento e ON e.tipo = 'suplente_activado' AND e.estudio_id = c.estudio_id AND e.ocurrido_en >= c.creado_en
                      AND e.datos ->> 'entrante' = c.id::text
  WHERE c.id = p_caso
  UNION ALL
  SELECT e.* FROM invoke.evento e
  WHERE e.tipo IN ('lista_negra_validada', 'lista_negra_descartada', 'lista_negra_baja')
    AND e.datos ->> 'numero_normalizado' IN (SELECT t.numero_normalizado FROM invoke.telefono t WHERE t.caso_id = p_caso)
$$;

-- R103.1: la única definición del filtro de la auditoría de estudio. p_filtro:
--   desde, hasta  fechas (YYYY-MM-DD) en la zona del estudio, las dos incluidas;
--   corte         id máximo (opcional): el archivo trae exactamente los eventos de la vista previa;
--   tipos         lista de tipos (opcional; sin la clave o null, todos);
--   encuestadores lista de uids (opcional; sin la clave o null, todos): el participante del evento o el de su llamada
--                 (originada o conectada), así entran la disposición automática y lo de ARI sin participante. La
--                 llamada también se mira hasta el corte: una llamada_conectada posterior (el pacer origina sin
--                 participante) no suma al archivo eventos que la vista previa no contó.
-- Los límites van como subconsultas escalares y no en un CTE: con un CTE el LIMIT de la vista previa no baja.
CREATE FUNCTION invoke.auditoria_estudio_eventos(p_estudio bigint, p_filtro jsonb) RETURNS SETOF invoke.evento
LANGUAGE sql STABLE AS $$
  SELECT ev.* FROM invoke.evento ev
  WHERE ev.estudio_id = p_estudio
    AND ev.ocurrido_en >= (SELECT (p_filtro ->> 'desde')::date::timestamp AT TIME ZONE e.zona_horaria
                           FROM invoke.estudio e WHERE e.id = p_estudio)
    AND ev.ocurrido_en < (SELECT ((p_filtro ->> 'hasta')::date + 1)::timestamp AT TIME ZONE e.zona_horaria
                          FROM invoke.estudio e WHERE e.id = p_estudio)
    AND (p_filtro ->> 'corte' IS NULL OR ev.id <= (p_filtro ->> 'corte')::bigint)
    AND (NULLIF(p_filtro -> 'tipos', 'null'::jsonb) IS NULL
         OR ev.tipo IN (SELECT jsonb_array_elements_text(p_filtro -> 'tipos')))
    AND (NULLIF(p_filtro -> 'encuestadores', 'null'::jsonb) IS NULL
         OR ev.participante_id IN (SELECT p.id FROM invoke.participante p
                                   WHERE p.usuario_uid IN (SELECT jsonb_array_elements_text(p_filtro -> 'encuestadores')))
         OR ev.llamada_id IN (
              SELECT x.llamada_id FROM invoke.evento x
              WHERE x.participante_id IN (SELECT p.id FROM invoke.participante p
                                          WHERE p.usuario_uid IN (SELECT jsonb_array_elements_text(p_filtro -> 'encuestadores')))
                AND x.tipo IN ('llamada_originada', 'llamada_conectada') AND x.estudio_id = p_estudio
                AND (p_filtro ->> 'corte' IS NULL OR x.id <= (p_filtro ->> 'corte')::bigint)
                AND x.ocurrido_en >= (SELECT ((p_filtro ->> 'desde')::date - 1)::timestamp AT TIME ZONE e.zona_horaria
                                      FROM invoke.estudio e WHERE e.id = p_estudio)
                AND x.ocurrido_en < (SELECT ((p_filtro ->> 'hasta')::date + 1)::timestamp AT TIME ZONE e.zona_horaria
                                     FROM invoke.estudio e WHERE e.id = p_estudio)))
$$;

-- ─────────────────────────── el registro de uso (R102.3) ───────────────────────────

-- Un hecho del estudio, sin caso (no traba caso_estado ni ensucia la historia del caso: los casos van en datos), con
-- su autor validado. La aplicación lo escribe con db.evento: la invariante vive acá, no en Python (regla 3).
CREATE FUNCTION invoke.tg_evento_auditoria() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.estudio_id IS NULL OR NEW.caso_id IS NOT NULL THEN
    RAISE EXCEPTION 'la auditoría es un hecho del estudio, sin caso (los casos van en datos)'
      USING ERRCODE = 'check_violation';
  END IF;
  IF NOT invoke.puede_auditar(NEW.autor, NEW.estudio_id) THEN
    RAISE EXCEPTION 'solo la supervisión y la administración consultan o descargan la auditoría'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF NEW.tipo = 'auditoria_consultada' AND NOT (NEW.datos ? 'casos') THEN
    RAISE EXCEPTION 'auditoria_consultada lleva cuántos casos encontró (datos.casos)'
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.tipo = 'auditoria_descargada'
     AND (COALESCE(NEW.datos ->> 'alcance', '') NOT IN ('caso', 'estudio') OR NOT (NEW.datos ? 'filas')) THEN
    RAISE EXCEPTION 'auditoria_descargada lleva el alcance (caso o estudio) y cuántas filas (datos.alcance, datos.filas)'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
-- Sin GRANT: una función de disparador no lleva EXECUTE.
CREATE TRIGGER evento_validar_auditoria BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('auditoria_consultada', 'auditoria_descargada'))
  EXECUTE FUNCTION invoke.tg_evento_auditoria();

-- R103.2: más del umbral va a la cola. Cuenta con el mismo filtro, encola y deja los dos hechos en la misma
-- transacción: descarga_pedida (C20) y auditoria_descargada (R102.3, al pedir: las filas son exactas por el corte).
-- Sin corte, se fija el id máximo de ahora, para que el trabajo arme exactamente lo que se contó.
CREATE FUNCTION invoke.pedir_auditoria(p_estudio bigint, p_uid text, p_filtro jsonb, p_bytes bigint) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_filtro jsonb := COALESCE(p_filtro, '{}'::jsonb);
  v_n      integer;
  v_id     bigint;
BEGIN
  IF NOT invoke.puede_auditar(p_uid, p_estudio) THEN
    RAISE EXCEPTION 'solo la supervisión y la administración descargan la auditoría'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF v_filtro ->> 'corte' IS NULL THEN
    v_filtro := v_filtro || jsonb_build_object('corte', (SELECT max(id) FROM invoke.evento));
  END IF;
  SELECT count(*) INTO v_n FROM invoke.auditoria_estudio_eventos(p_estudio, v_filtro);
  IF v_n = 0 THEN
    RAISE EXCEPTION 'el pedido no tiene eventos: no hay nada que descargar';
  END IF;
  INSERT INTO invoke.descarga (estudio_id, pedido_por, filtro, formato, grabaciones, bytes_estimados, tipo)
  VALUES (p_estudio, p_uid, v_filtro, 'csv', v_n, GREATEST(COALESCE(p_bytes, 0), 0), 'auditoria')
  RETURNING id INTO v_id;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('descarga_pedida', p_estudio, p_uid,
          jsonb_build_object('descarga_id', v_id, 'tipo', 'auditoria', 'formato', 'csv', 'filas', v_n));
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('auditoria_descargada', p_estudio, p_uid,
          jsonb_build_object('alcance', 'estudio', 'via', 'cola', 'descarga_id', v_id, 'filtro', v_filtro, 'filas', v_n));
  RETURN v_id;
END $$;

-- El enlace: lo de la 0046 más la auditoría, que vuelve a mirar el rol de quien la pidió.
CREATE OR REPLACE FUNCTION invoke.enlace_descarga(p_id bigint, p_uid text, p_parte integer) RETURNS timestamptz
LANGUAGE plpgsql AS $$
DECLARE
  d invoke.descarga;
BEGIN
  SELECT * INTO d FROM invoke.descarga WHERE id = p_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'pedido de descarga inexistente: %', p_id;
  END IF;
  IF d.pedido_por <> p_uid THEN
    RAISE EXCEPTION 'el enlace es para quien pidió la descarga';
  END IF;
  IF d.tipo = 'grabaciones' AND NOT invoke.puede_descargar(p_uid, d.estudio_id) THEN
    RAISE EXCEPTION 'solo la supervisión y la administración descargan grabaciones';
  END IF;
  IF d.tipo = 'detalle_llamadas' AND d.estudio_id IS NULL AND NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración descarga el detalle de llamadas de todo el sistema';
  END IF;
  IF d.tipo = 'detalle_llamadas' AND d.estudio_id IS NOT NULL AND NOT invoke.puede_descargar_detalle(p_uid, d.estudio_id) THEN
    RAISE EXCEPTION 'solo la supervisión, la administración y la investigación descargan el detalle de llamadas';
  END IF;
  IF d.tipo = 'fuera_de_recorrido' AND NOT invoke.puede_ver_fuera_de_recorrido(p_uid, d.estudio_id) THEN
    RAISE EXCEPTION 'solo la administración y la investigación bajan el informe de respuestas fuera del recorrido';
  END IF;
  IF d.tipo = 'auditoria' AND NOT invoke.puede_auditar(p_uid, d.estudio_id) THEN
    RAISE EXCEPTION 'solo la supervisión y la administración bajan la auditoría';
  END IF;
  IF d.estado <> 'lista' THEN
    RAISE EXCEPTION 'el pedido todavía no está listo';
  END IF;
  IF d.vence_en <= clock_timestamp() THEN
    RAISE EXCEPTION 'vencido, pedilo de nuevo';
  END IF;
  IF p_parte < 1 OR p_parte > jsonb_array_length(d.partes) THEN
    RAISE EXCEPTION 'el pedido no tiene la parte %', p_parte;
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('descarga_enlace', d.estudio_id, p_uid,
          jsonb_build_object('descarga_id', p_id, 'parte', p_parte, 'objeto', d.partes -> (p_parte - 1) ->> 'objeto',
                             'vence_en', d.vence_en));
  RETURN d.vence_en;
END $$;

ALTER FUNCTION invoke.puede_auditar(text, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.tg_evento_auditoria() SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.pedir_auditoria(bigint, text, jsonb, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
-- CREATE OR REPLACE conserva dueño y ACL, pero no SECURITY DEFINER ni search_path: se vuelven a poner, como en 0046.
ALTER FUNCTION invoke.enlace_descarga(bigint, text, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;

GRANT EXECUTE ON FUNCTION invoke.puede_auditar(text, bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.auditoria_casos_por_numero(bigint, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.auditoria_eventos_caso(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.auditoria_estudio_eventos(bigint, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.pedir_auditoria(bigint, text, jsonb, bigint) TO invoke_app;

-- ─────────────────────────── hechos: dos tipos nuevos (último, NOT VALID) ───────────────────────────

-- La lista de 0046 más auditoria_consultada y auditoria_descargada (R102.3).
ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check;
ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check CHECK (tipo IN (
  'muestra_cargada', 'caso_creado', 'telefono_agregado',
  'caso_asignado', 'caso_liberado',
  'llamada_originada', 'llamada_timbrando', 'llamada_atendida', 'amd_resultado',
  'llamada_conectada', 'llamada_abandonada', 'llamada_descartada', 'llamada_finalizada',
  'grabacion', 'grabacion_subida', 'disposicion_telefono', 'reclasificacion_amd',
  'encuesta_iniciada', 'pantalla', 'disposicion_encuesta', 'reagendada',
  'sesion_iniciada', 'estado_participante', 'sesion_finalizada',
  'audio_conectado', 'audio_desconectado', 'prueba_audio',
  'escucha_iniciada', 'escucha_finalizada',
  'caso_cerrado', 'pacer_ajuste', 'estudio_modificado', 'cuota_excedida',
  'discado_prohibido', 'prueba_discado', 'prueba_discado_resultado',
  'reserva_liberada', 'usuario_desactivado', 'usuario_reactivado',
  'caso_reservado',
  'descarga_pedida', 'descarga_reintentada', 'descarga_lista', 'descarga_fallida', 'descarga_enlace',
  'guia_activada', 'guia_desactivada',
  'caso_nota', 'detalle_llamadas_descargado',
  'aviso_confirmado', 'respuesta_descartada', 'cuestionario_importado',
  'lista_negra_reporte', 'lista_negra_validada', 'lista_negra_descartada', 'lista_negra_baja',
  'inactividad_iniciada', 'inactividad_terminada', 'suplente_activado',
  'limpieza_fuera_de_recorrido',
  'auditoria_consultada', 'auditoria_descargada')) NOT VALID;
