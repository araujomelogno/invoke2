-- 0025: C20, descarga de grabaciones desde la sala (R20.1 a R20.7 de
-- specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).
--
-- Un pedido de descarga es un trabajo en una cola (`invoke.descarga`, como `comando_telefonia`):
-- la API lo encola, el trabajo `services/descargas` (Cloud Run Job) lo arma en un bucket propio y
-- la consola ofrece el enlace. La cola es estado operativo; lo que hay que poder auditar (R20.5:
-- quién pidió qué, cuántas grabaciones, cada enlace generado) son hechos en `invoke.evento`.
-- La aplicación no escribe la cola: lo hacen estas funciones, que son las que validan.

-- ─────────────────────────── hechos ───────────────────────────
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
  'descarga_pedida', 'descarga_reintentada', 'descarga_lista', 'descarga_fallida', 'descarga_enlace'));

-- ─────────────────────────── qué llamadas entran ───────────────────────────
-- R20.1: las llamadas de encuesta conectadas del estudio (las únicas que se graban: se graba el
-- puente) que cumplen el filtro, con su grabación si está en el bucket. El filtro es un objeto:
--   desde, hasta   fechas AAAA-MM-DD en la zona del estudio, inclusive (obligatorias)
--   disp_tel       [códigos] de la disposición de teléfono de esa llamada
--   disp_enc       [códigos] de la disposición de encuesta del intento
--   encuestadores  [uid], incluidos los inactivos (R19.2)
--   numero_llamado el número que se discó en esa llamada, escrito como sea
--   numero_original uno de los números con que vino el caso en la guía, escrito como sea
--   caso           id de un caso (R20.8: el atajo desde la ficha)
CREATE FUNCTION invoke.llamadas_para_descarga(p_estudio bigint, p_filtro jsonb)
RETURNS TABLE (llamada_id uuid, caso_id bigint, identificador text, encuestador text, encuestador_uid text,
               originada_en timestamptz, local timestamp, disp_tel smallint, disp_enc smallint,
               numero_llamado text, numero_original text, uri text, bytes bigint, pendiente boolean)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_tz    text;
  v_desde date;
  v_hasta date;
  v_ll    text := nullif(invoke.normalizar_telefono(COALESCE(p_filtro ->> 'numero_llamado', '')), '');
  v_or    text := nullif(invoke.normalizar_telefono(COALESCE(p_filtro ->> 'numero_original', '')), '');
BEGIN
  SELECT e.zona_horaria INTO v_tz FROM invoke.estudio e WHERE e.id = p_estudio;
  IF v_tz IS NULL THEN
    RAISE EXCEPTION 'estudio inexistente: %', p_estudio;
  END IF;
  BEGIN
    v_desde := (p_filtro ->> 'desde')::date;
    v_hasta := (p_filtro ->> 'hasta')::date;
  EXCEPTION WHEN others THEN
    RAISE EXCEPTION 'las fechas del pedido no son válidas';
  END;
  IF v_desde IS NULL OR v_hasta IS NULL THEN
    RAISE EXCEPTION 'el rango de fechas es obligatorio';
  END IF;
  IF v_hasta < v_desde THEN
    RAISE EXCEPTION 'la fecha final es anterior a la inicial';
  END IF;
  IF (p_filtro ->> 'numero_llamado') IS NOT NULL AND btrim(p_filtro ->> 'numero_llamado') <> '' AND v_ll IS NULL
     OR (p_filtro ->> 'numero_original') IS NOT NULL AND btrim(p_filtro ->> 'numero_original') <> '' AND v_or IS NULL THEN
    RAISE EXCEPTION 'un número del filtro no tiene dígitos';
  END IF;
  RETURN QUERY
  SELECT o.llamada_id, o.caso_id, c.identificador,
         COALESCE(u.nombre, p.nombre), p.usuario_uid,
         o.ocurrido_en, (o.ocurrido_en AT TIME ZONE v_tz),
         CASE WHEN rc.id IS NOT NULL THEN 32::smallint ELSE (dt.datos ->> 'codigo')::smallint END,
         (de.datos ->> 'codigo')::smallint,
         o.datos ->> 'numero',
         (SELECT t.numero FROM invoke.telefono t WHERE t.caso_id = o.caso_id AND t.agregado_por IS NULL
          ORDER BY t.orden, t.id LIMIT 1),
         s.datos ->> 'uri', (s.datos ->> 'bytes')::bigint,
         s.id IS NULL AND g.id IS NOT NULL
  FROM invoke.evento o
  JOIN invoke.caso c ON c.id = o.caso_id
  JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_conectada'
                ORDER BY x.id LIMIT 1) con ON true
  LEFT JOIN invoke.participante p ON p.id = COALESCE(con.participante_id, o.participante_id)
  LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid
  LEFT JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'disposicion_telefono' LIMIT 1) dt ON true
  LEFT JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'reclasificacion_amd' LIMIT 1) rc ON true
  LEFT JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'disposicion_encuesta'
                     ORDER BY x.id DESC LIMIT 1) de ON true
  LEFT JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'grabacion'
                     ORDER BY x.id DESC LIMIT 1) g ON true
  LEFT JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'grabacion_subida'
                     ORDER BY x.id DESC LIMIT 1) s ON true
  WHERE o.tipo = 'llamada_originada' AND o.estudio_id = p_estudio
    AND COALESCE(o.datos ->> 'tipo', 'encuesta') = 'encuesta'
    AND o.ocurrido_en >= (v_desde::timestamp AT TIME ZONE v_tz)
    AND o.ocurrido_en <  ((v_hasta + 1)::timestamp AT TIME ZONE v_tz)
    AND (p_filtro -> 'caso' IS NULL OR jsonb_typeof(p_filtro -> 'caso') = 'null' OR o.caso_id = (p_filtro ->> 'caso')::bigint)
    AND (jsonb_array_length(COALESCE(p_filtro -> 'disp_tel', '[]')) = 0
         OR (CASE WHEN rc.id IS NOT NULL THEN 32 ELSE (dt.datos ->> 'codigo')::int END)
            IN (SELECT jsonb_array_elements_text(p_filtro -> 'disp_tel')::int))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'disp_enc', '[]')) = 0
         OR (de.datos ->> 'codigo')::int IN (SELECT jsonb_array_elements_text(p_filtro -> 'disp_enc')::int))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'encuestadores', '[]')) = 0
         OR p.usuario_uid IN (SELECT jsonb_array_elements_text(p_filtro -> 'encuestadores')))
    AND (v_ll IS NULL OR invoke.normalizar_telefono(o.datos ->> 'numero') = v_ll)
    AND (v_or IS NULL OR EXISTS (SELECT 1 FROM invoke.telefono t WHERE t.caso_id = o.caso_id
                                 AND t.agregado_por IS NULL AND t.numero_normalizado = v_or))
  ORDER BY o.ocurrido_en, o.id;
END $$;

-- El resumen que se muestra antes de confirmar (R20.1). WAV de Asterisk: PCM de 16 bits a 8 kHz,
-- 16 000 bytes por segundo; MP3 a 32 kbps, 4 000.
CREATE FUNCTION invoke.resumen_descarga(p_estudio bigint, p_filtro jsonb, p_formato text DEFAULT 'wav')
RETURNS TABLE (grabaciones integer, segundos bigint, bytes bigint, sin_grabar integer, por_subir integer)
LANGUAGE sql STABLE AS $$
  SELECT count(*) FILTER (WHERE l.uri IS NOT NULL)::int,
         COALESCE(sum(l.bytes) FILTER (WHERE l.uri IS NOT NULL), 0) / 16000,
         CASE WHEN p_formato = 'mp3' THEN COALESCE(sum(l.bytes) FILTER (WHERE l.uri IS NOT NULL), 0) / 4
              ELSE COALESCE(sum(l.bytes) FILTER (WHERE l.uri IS NOT NULL), 0) END,
         count(*) FILTER (WHERE l.uri IS NULL AND NOT l.pendiente)::int,
         count(*) FILTER (WHERE l.pendiente)::int
  FROM invoke.llamadas_para_descarga(p_estudio, p_filtro) l
$$;

-- ─────────────────────────── la cola ───────────────────────────
CREATE TABLE invoke.descarga (
  id               bigserial PRIMARY KEY,
  estudio_id       bigint NOT NULL REFERENCES invoke.estudio,
  pedido_por       text   NOT NULL REFERENCES invoke.usuario,
  pedido_en        timestamptz NOT NULL DEFAULT clock_timestamp(),
  filtro           jsonb  NOT NULL,
  formato          text   NOT NULL CHECK (formato IN ('wav', 'mp3')),
  grabaciones      integer NOT NULL,
  bytes_estimados  bigint NOT NULL,
  estado           text   NOT NULL DEFAULT 'en_cola' CHECK (estado IN ('en_cola', 'armando', 'lista', 'fallo')),
  progreso         smallint NOT NULL DEFAULT 0 CHECK (progreso BETWEEN 0 AND 100),
  tomado_en        timestamptz,
  avanzado_en      timestamptz,
  lista_en         timestamptz,
  vence_en         timestamptz,
  partes           jsonb NOT NULL DEFAULT '[]',
  error            text,
  intentos         smallint NOT NULL DEFAULT 0
);
CREATE INDEX descarga_cola_idx ON invoke.descarga (id) WHERE estado IN ('en_cola', 'armando');
CREATE INDEX descarga_pedido_por_idx ON invoke.descarga (pedido_por, id DESC);

-- R20.6: supervisores y administradores activos. Todos los estudios: no hay hoy un acceso de la
-- supervisión por estudio (la consola los lista todos); si se agrega, se agrega acá.
CREATE FUNCTION invoke.puede_descargar(p_uid text, p_estudio bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM invoke.usuario u WHERE u.uid = p_uid AND u.activo
                   AND u.roles && ARRAY['supervisor', 'administrador'])
     AND EXISTS (SELECT 1 FROM invoke.estudio e WHERE e.id = p_estudio)
$$;

-- R20.1 y R20.5: encola el pedido y deja el hecho. Un pedido sin grabaciones no se confirma.
CREATE FUNCTION invoke.pedir_descarga(p_estudio bigint, p_uid text, p_filtro jsonb, p_formato text)
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
  r    record;
  v_id bigint;
BEGIN
  IF NOT invoke.puede_descargar(p_uid, p_estudio) THEN
    RAISE EXCEPTION 'solo la supervisión y la administración descargan grabaciones';
  END IF;
  IF p_formato NOT IN ('wav', 'mp3') THEN
    RAISE EXCEPTION 'formato desconocido: %', p_formato;
  END IF;
  SELECT * INTO r FROM invoke.resumen_descarga(p_estudio, p_filtro, p_formato);
  IF r.grabaciones = 0 THEN
    RAISE EXCEPTION 'el pedido no tiene grabaciones: no hay nada que descargar';
  END IF;
  INSERT INTO invoke.descarga (estudio_id, pedido_por, filtro, formato, grabaciones, bytes_estimados)
  VALUES (p_estudio, p_uid, p_filtro, p_formato, r.grabaciones, r.bytes)
  RETURNING id INTO v_id;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('descarga_pedida', p_estudio, p_uid,
          jsonb_build_object('descarga_id', v_id, 'filtro', p_filtro, 'formato', p_formato,
                             'grabaciones', r.grabaciones, 'segundos', r.segundos, 'bytes_estimados', r.bytes,
                             'sin_grabar', r.sin_grabar, 'por_subir', r.por_subir));
  RETURN v_id;
END $$;

-- R20.2: el que falló vuelve a la cola. Lo reintenta quien lo pidió o la administración.
CREATE FUNCTION invoke.reintentar_descarga(p_id bigint, p_uid text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  d invoke.descarga;
BEGIN
  SELECT * INTO d FROM invoke.descarga WHERE id = p_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'pedido de descarga inexistente: %', p_id;
  END IF;
  IF d.pedido_por <> p_uid AND NOT EXISTS (SELECT 1 FROM invoke.usuario u WHERE u.uid = p_uid AND u.activo
                                           AND 'administrador' = ANY (u.roles)) THEN
    RAISE EXCEPTION 'solo quien lo pidió puede reintentarlo';
  END IF;
  IF d.estado <> 'fallo' THEN
    RAISE EXCEPTION 'solo se reintenta un pedido que falló';
  END IF;
  UPDATE invoke.descarga SET estado = 'en_cola', progreso = 0, error = NULL, tomado_en = NULL, avanzado_en = NULL,
                             partes = '[]', intentos = 0
  WHERE id = p_id;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('descarga_reintentada', d.estudio_id, p_uid, jsonb_build_object('descarga_id', p_id, 'error', d.error));
END $$;

-- El trabajo toma el próximo pedido. Uno que quedó «armando» sin avanzar 15 minutos (el trabajo se
-- cayó) se vuelve a tomar; a la tercera vez, falla.
CREATE FUNCTION invoke.tomar_descarga() RETURNS SETOF invoke.descarga
LANGUAGE plpgsql AS $$
DECLARE
  d invoke.descarga;
BEGIN
  FOR d IN SELECT * FROM invoke.descarga
           WHERE estado = 'armando' AND COALESCE(avanzado_en, tomado_en) < clock_timestamp() - interval '15 minutes'
             AND intentos >= 3
           FOR UPDATE SKIP LOCKED LOOP
    PERFORM invoke.descarga_fallida(d.id, 'el armado se interrumpió tres veces');
  END LOOP;
  SELECT * INTO d FROM invoke.descarga
  WHERE estado = 'en_cola'
     OR (estado = 'armando' AND COALESCE(avanzado_en, tomado_en) < clock_timestamp() - interval '15 minutes')
  ORDER BY id LIMIT 1
  FOR UPDATE SKIP LOCKED;
  IF NOT FOUND THEN
    RETURN;
  END IF;
  UPDATE invoke.descarga SET estado = 'armando', progreso = 0, tomado_en = clock_timestamp(), avanzado_en = NULL,
                             intentos = intentos + 1, partes = '[]'
  WHERE id = d.id RETURNING * INTO d;
  RETURN NEXT d;
END $$;

CREATE FUNCTION invoke.avance_descarga(p_id bigint, p_progreso integer) RETURNS void
LANGUAGE sql AS $$
  UPDATE invoke.descarga SET progreso = LEAST(GREATEST(p_progreso, 0), 99), avanzado_en = clock_timestamp()
  WHERE id = p_id AND estado = 'armando'
$$;

-- R20.4: lista, con sus partes (objeto y tamaño de cada ZIP). Vence a las 24 horas.
CREATE FUNCTION invoke.descarga_lista(p_id bigint, p_partes jsonb, p_grabaciones integer) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  d invoke.descarga;
BEGIN
  UPDATE invoke.descarga SET estado = 'lista', progreso = 100, partes = p_partes, lista_en = clock_timestamp(),
                             vence_en = clock_timestamp() + interval '24 hours', avanzado_en = clock_timestamp()
  WHERE id = p_id AND estado = 'armando' RETURNING * INTO d;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'el pedido % no se estaba armando', p_id;
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('descarga_lista', d.estudio_id, 'sistema',
          jsonb_build_object('descarga_id', p_id, 'partes', p_partes, 'grabaciones', p_grabaciones,
                             'bytes', (SELECT COALESCE(sum((x ->> 'bytes')::bigint), 0) FROM jsonb_array_elements(p_partes) x)));
END $$;

CREATE FUNCTION invoke.descarga_fallida(p_id bigint, p_error text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  d invoke.descarga;
BEGIN
  UPDATE invoke.descarga SET estado = 'fallo', error = left(p_error, 500), avanzado_en = clock_timestamp()
  WHERE id = p_id AND estado IN ('en_cola', 'armando') RETURNING * INTO d;
  IF FOUND THEN
    INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
    VALUES ('descarga_fallida', d.estudio_id, 'sistema', jsonb_build_object('descarga_id', p_id, 'error', d.error));
  END IF;
END $$;

-- R20.4 y R20.5: cada enlace generado es un hecho. Devuelve hasta cuándo vale: el enlace nunca dura
-- más que el pedido.
CREATE FUNCTION invoke.enlace_descarga(p_id bigint, p_uid text, p_parte integer) RETURNS timestamptz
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
  IF NOT invoke.puede_descargar(p_uid, d.estudio_id) THEN
    RAISE EXCEPTION 'solo la supervisión y la administración descargan grabaciones';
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

ALTER FUNCTION invoke.pedir_descarga(bigint, text, jsonb, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.reintentar_descarga(bigint, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.tomar_descarga() SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.avance_descarga(bigint, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.descarga_lista(bigint, jsonb, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.descarga_fallida(bigint, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.enlace_descarga(bigint, text, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;

GRANT SELECT ON invoke.descarga TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.llamadas_para_descarga(bigint, jsonb), invoke.resumen_descarga(bigint, jsonb, text),
  invoke.puede_descargar(text, bigint), invoke.pedir_descarga(bigint, text, jsonb, text),
  invoke.reintentar_descarga(bigint, text), invoke.tomar_descarga(), invoke.avance_descarga(bigint, integer),
  invoke.descarga_lista(bigint, jsonb, integer), invoke.descarga_fallida(bigint, text),
  invoke.enlace_descarga(bigint, text, integer) TO invoke_app;
