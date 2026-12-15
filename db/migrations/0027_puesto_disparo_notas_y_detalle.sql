-- 0027: C25 a C32 de
-- specs/INVOKE 2 — C24 el cuestionario queda en pantalla cuando no hay más casos.md
-- (H1: «C24 a C33: la pantalla del encuestador, la descarga del CDR y la documentación del asignador»).
--
--   * C25: `estudio.disparo_automatico`. Solo con modo preview (CHECK); pasar a otro modo lo apaga en
--     la misma operación. No hay un quinto valor de `modo_discado`.
--   * C26: `estudio.permite_devolver` (encendido en los estudios que ya existen). Apagado, la base
--     rechaza el salteo común (`caso_liberado` con `salteo`); la salida por teléfono no discable no.
--     `invoke.liberar_no_discable` saca de circulación, con autor `sistema`, un caso asignado del que
--     no se puede discar nada (R26.3): mismo efecto que el motivo `telefono_no_discable` de la 0017, y
--     además empuja también al agendado, que si no volvería a entregarse enseguida.
--   * C27: `invoke.motivo_interrupcion`, la lista corta de motivos frecuentes de una interrumpida (7).
--   * C31: el hecho `caso_nota` (texto, autor, fecha y la llamada si la hay). Inmutable como todo hecho.
--   * C32: `invoke.detalle_llamadas`, el detalle de llamadas en el vocabulario del sistema, sacado del
--     log y no de `cdr_compat` (que se retira con el tablero viejo). Los pedidos grandes usan la cola
--     de C20 (`invoke.descarga` con `tipo`); cada descarga directa es un hecho
--     (`detalle_llamadas_descargado`).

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
  'descarga_pedida', 'descarga_reintentada', 'descarga_lista', 'descarga_fallida', 'descarga_enlace',
  'guia_activada', 'guia_desactivada',
  'caso_nota', 'detalle_llamadas_descargado'));

-- R26.3: la reserva de un caso que no tiene nada discable no sirve para nada: se libera con el caso.
CREATE OR REPLACE FUNCTION invoke.motivos_liberacion() RETURNS text[]
LANGUAGE sql IMMUTABLE AS $$
  SELECT ARRAY['vencida', 'encuestador_desactivado', 'encuestador_fuera_del_estudio', 'supervisor', 'caso_cerrado',
               'agenda_general', 'guia_desactivada', 'telefono_no_discable']
$$;

-- ─────────────────────────── C25 y C26: parámetros del estudio ───────────────────────────
ALTER TABLE invoke.estudio
  ADD COLUMN disparo_automatico boolean NOT NULL DEFAULT false,
  ADD COLUMN permite_devolver   boolean NOT NULL DEFAULT true,
  ADD CONSTRAINT estudio_disparo_solo_preview CHECK (NOT disparo_automatico OR modo_discado = 'preview');
COMMENT ON COLUMN invoke.estudio.disparo_automatico IS
  'C25: en preview, la llamada sale sola en cuanto el caso se asigna. Solo con modo_discado = preview.';
COMMENT ON COLUMN invoke.estudio.permite_devolver IS
  'C26: el encuestador puede devolver casos a la cola (salteo común). Apagado, solo sale el no discable, y lo saca el sistema.';

-- R25.1: cambiar el modo a power, predictivo o manual apaga el disparo en la misma operación. Si en la
-- misma operación se pide encenderlo con otro modo, el CHECK lo rechaza: no se apaga en silencio.
CREATE FUNCTION invoke.tg_estudio_disparo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.modo_discado <> 'preview' AND OLD.modo_discado = 'preview'
     AND NEW.disparo_automatico AND OLD.disparo_automatico THEN
    NEW.disparo_automatico := false;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER estudio_disparo BEFORE UPDATE OF modo_discado ON invoke.estudio
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_estudio_disparo();

-- R26.2: con el parámetro apagado, el salteo común no pasa, aunque venga de una pantalla vieja. El
-- salteo lo marca quien lo escribe (`salteo`: lo pidió el encuestador); la salida por teléfono no
-- discable y las liberaciones del sistema (clasificado, cierre de sesión) no son salteos.
CREATE FUNCTION invoke.tg_evento_validar_salteo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF COALESCE(NEW.datos ->> 'salteo', 'false') = 'true'
     AND COALESCE(NEW.datos ->> 'motivo', '') <> 'telefono_no_discable'
     AND EXISTS (SELECT 1 FROM invoke.caso c JOIN invoke.estudio e ON e.id = c.estudio_id
                 WHERE c.id = NEW.caso_id AND NOT e.permite_devolver) THEN
    RAISE EXCEPTION 'en este estudio el encuestador no devuelve casos a la cola';
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_salteo() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_salteo BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'caso_liberado') EXECUTE FUNCTION invoke.tg_evento_validar_salteo();

-- ─────────────────────────── C26: el caso no discable sale solo ───────────────────────────
-- Por qué no se puede discar nada: el puesto lo dice con estas palabras (R25.4).
CREATE FUNCTION invoke.por_que_no_discable(p_caso bigint) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM invoke.telefono t WHERE t.caso_id = p_caso) THEN 'sin_telefono'
    WHEN bool_and(EXISTS (SELECT 1 FROM invoke.lista_negra l WHERE l.numero_normalizado = t.numero_normalizado)) THEN 'lista_negra'
    WHEN bool_and(invoke.numero_es_prohibido(t.numero_normalizado)
                  OR EXISTS (SELECT 1 FROM invoke.lista_negra l WHERE l.numero_normalizado = t.numero_normalizado)) THEN 'prohibido'
    ELSE 'sin_tipo' END
  FROM invoke.telefono t WHERE t.caso_id = p_caso
$$;

-- Libera el caso asignado a ese participante si no tiene ningún teléfono que el puesto pueda discar
-- (`invoke.telefono_a_discar` no devuelve nada). Devuelve por qué, o NULL si había algo para discar.
-- No es un intento: no lleva llamada ni disposición.
CREATE FUNCTION invoke.liberar_no_discable(p_caso bigint, p_participante bigint) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  ce    invoke.caso_estado;
  v_por text;
  v_det text;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = p_caso FOR UPDATE;
  IF NOT FOUND OR ce.asignado_a IS DISTINCT FROM p_participante OR ce.estado <> 'asignado' THEN
    RAISE EXCEPTION 'el caso % no está asignado a ese participante sin llamada', p_caso;
  END IF;
  -- `.id`: un registro compuesto es NOT NULL solo si todos sus campos lo son.
  IF (invoke.telefono_a_discar(p_caso)).id IS NOT NULL THEN
    RETURN NULL;
  END IF;
  v_por := invoke.por_que_no_discable(p_caso);
  v_det := CASE v_por
    WHEN 'sin_telefono' THEN 'el caso no tiene teléfonos'
    WHEN 'lista_negra'  THEN 'todos sus números pidieron no ser llamados'
    WHEN 'prohibido'    THEN 'sus números están en la lista de números que nunca se discan'
    ELSE 'ninguno de sus números es de un tipo que se pueda discar' END;
  IF ce.reservado_para = p_participante THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('reserva_liberada', ce.estudio_id, p_caso, p_participante, 'sistema',
            jsonb_build_object('motivo', 'telefono_no_discable'));
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
  VALUES ('caso_liberado', ce.estudio_id, p_caso, p_participante, 'sistema',
          jsonb_build_object('motivo', 'telefono_no_discable', 'automatica', true, 'por', v_por,
                             'detalle', 'Liberado por el sistema: ' || v_det));
  RETURN v_por;
END $$;

-- La proyección: igual que en 0017 a 0026, se envuelve la función anterior. La liberación automática
-- empuja también al caso agendado: sin teléfono discable, su ventana no sirve, y el asignador lo
-- volvería a entregar en el próximo pedido.
ALTER FUNCTION invoke.aplicar_evento_caso(invoke.evento) RENAME TO aplicar_evento_caso_0026;

CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.aplicar_evento_caso_0026(e);
  IF e.tipo = 'caso_liberado' AND e.datos ->> 'motivo' = 'telefono_no_discable'
     AND COALESCE(e.datos ->> 'automatica', 'false') = 'true' THEN
    UPDATE invoke.caso_estado
    SET disponible_desde = GREATEST(disponible_desde, e.ocurrido_en + invoke.espera_no_discable())
    WHERE caso_id = e.caso_id AND estado = 'agendado';
  END IF;
END $$;

-- ─────────────────────────── C27: motivos frecuentes de una interrupción ───────────────────────────
-- R27.2: la lista corta (P-C27, la de la especificación). Cambiarla parte las series del tablero:
-- se agrega una fila nueva, no se reescribe una etiqueta.
CREATE TABLE invoke.motivo_interrupcion (
  clave               text PRIMARY KEY CHECK (clave ~ '^[a-z_]+$'),
  etiqueta            text NOT NULL,
  orden               smallint NOT NULL,
  exige_observaciones boolean NOT NULL DEFAULT false
);
INSERT INTO invoke.motivo_interrupcion (clave, etiqueta, orden, exige_observaciones) VALUES
  ('corto', 'Cortó', 1, false),
  ('llamar_despues', 'Pidió que lo llamen después', 2, false),
  ('no_seleccionado', 'No era el seleccionado', 3, false),
  ('audio', 'Problema de audio', 4, false),
  ('otro', 'Otro', 5, true);

-- La interrumpida que llega con motivo frecuente: que sea de la lista y, si es «otro», con observaciones.
CREATE FUNCTION invoke.tg_evento_validar_interrupcion() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  m invoke.motivo_interrupcion;
BEGIN
  IF NEW.datos ? 'motivo_frecuente' THEN
    SELECT * INTO m FROM invoke.motivo_interrupcion WHERE clave = NEW.datos ->> 'motivo_frecuente';
    IF NOT FOUND THEN
      RAISE EXCEPTION 'motivo de interrupción desconocido: %', NEW.datos ->> 'motivo_frecuente';
    END IF;
    IF m.exige_observaciones AND COALESCE(btrim(NEW.datos ->> 'observaciones'), '') = '' THEN
      RAISE EXCEPTION 'con «%» hay que escribir las observaciones', m.etiqueta;
    END IF;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_interrupcion() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_interrupcion BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'disposicion_encuesta') EXECUTE FUNCTION invoke.tg_evento_validar_interrupcion();

-- ─────────────────────────── C31: notas del caso ───────────────────────────
CREATE FUNCTION invoke.nota_largo_maximo() RETURNS integer LANGUAGE sql IMMUTABLE AS $$ SELECT 500 $$;

CREATE FUNCTION invoke.tg_evento_validar_nota() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_texto text := btrim(COALESCE(NEW.datos ->> 'texto', ''));
BEGIN
  IF NEW.caso_id IS NULL THEN
    RAISE EXCEPTION 'una nota es de un caso';
  END IF;
  IF COALESCE(NEW.autor, '') = '' THEN
    RAISE EXCEPTION 'una nota lleva quién la escribió';
  END IF;
  IF v_texto = '' THEN
    RAISE EXCEPTION 'la nota está vacía';
  END IF;
  IF char_length(v_texto) > invoke.nota_largo_maximo() THEN
    RAISE EXCEPTION 'la nota tiene % caracteres: el máximo es %', char_length(v_texto), invoke.nota_largo_maximo();
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_nota() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_nota BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'caso_nota') EXECUTE FUNCTION invoke.tg_evento_validar_nota();

-- ─────────────────────────── C32: detalle de llamadas ───────────────────────────
-- Una fila por llamada del estudio, con el vocabulario del sistema: las dos disposiciones en columnas
-- separadas, con código y etiqueta, y las horas en la zona del estudio. Del log de eventos (vista
-- `invoke.llamada` de la 0007), no de `cdr_compat`, así que le sobrevive.
-- Filtro: desde y hasta (obligatorios, fechas locales), encuestadores (uid), disp_tel, disp_enc y
-- modos (listas; vacía = todas).
CREATE FUNCTION invoke.detalle_llamadas(p_estudio bigint, p_filtro jsonb)
RETURNS TABLE (llamada_id uuid, originada_en timestamptz, fecha date, hora time, estudio text, caso_id bigint,
               identificador text, muestra text, encuestador text, encuestador_uid text, modo text, disparo text,
               tipo text, numero text, atendida boolean, conectada boolean, segundos_total integer,
               segundos_conectada integer, amd text, causa_fin text, disp_tel smallint, disp_tel_etiqueta text,
               disp_tel_automatica boolean, disp_enc smallint, disp_enc_etiqueta text, motivo text)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  est     invoke.estudio;
  v_desde date;
  v_hasta date;
BEGIN
  SELECT * INTO est FROM invoke.estudio e WHERE e.id = p_estudio;
  IF NOT FOUND THEN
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
  RETURN QUERY
  SELECT l.llamada_id, l.originada_en,
         (l.originada_en AT TIME ZONE est.zona_horaria)::date,
         date_trunc('second', (l.originada_en AT TIME ZONE est.zona_horaria))::time,
         est.codigo, l.caso_id, c.identificador, g.nombre,
         COALESCE(u.nombre, p.nombre), p.usuario_uid, l.modo,
         CASE WHEN o.datos ->> 'disparo' = 'automatico' THEN 'automatico'
              WHEN l.participante_id IS NULL OR l.modo IN ('power', 'predictivo') THEN 'discador'
              ELSE 'encuestador' END,
         l.tipo, l.numero, l.atendida_en IS NOT NULL, l.conectada_en IS NOT NULL,
         l.segundos_total, l.segundos_conectada, l.amd, l.causa_fin,
         l.disp_tel, dt.etiqueta, COALESCE((dte.datos ->> 'automatica')::boolean, false),
         (de.datos ->> 'codigo')::smallint, dd.etiqueta, de.datos ->> 'motivo'
  FROM invoke.llamada l
  JOIN invoke.evento o ON o.llamada_id = l.llamada_id AND o.tipo = 'llamada_originada'
  LEFT JOIN invoke.caso c ON c.id = l.caso_id
  LEFT JOIN invoke.guia g ON g.id = c.guia_id
  LEFT JOIN invoke.participante p ON p.id = l.participante_id
  LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid
  LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = est.version_diccionario AND dt.codigo = l.disp_tel
  LEFT JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = l.llamada_id AND x.tipo = 'disposicion_telefono'
                     ORDER BY x.id LIMIT 1) dte ON true
  LEFT JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = l.llamada_id AND x.tipo = 'disposicion_encuesta'
                     ORDER BY x.id DESC LIMIT 1) de ON true
  LEFT JOIN invoke.disposicion_encuesta dd ON dd.version_diccionario = est.version_diccionario
   AND dd.codigo = (de.datos ->> 'codigo')::smallint
  WHERE l.estudio_id = p_estudio AND NOT l.descartada
    AND l.originada_en >= (v_desde::timestamp AT TIME ZONE est.zona_horaria)
    AND l.originada_en <  ((v_hasta + 1)::timestamp AT TIME ZONE est.zona_horaria)
    AND (jsonb_array_length(COALESCE(p_filtro -> 'encuestadores', '[]')) = 0
         OR p.usuario_uid IN (SELECT jsonb_array_elements_text(p_filtro -> 'encuestadores')))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'disp_tel', '[]')) = 0
         OR l.disp_tel::int IN (SELECT jsonb_array_elements_text(p_filtro -> 'disp_tel')::int))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'disp_enc', '[]')) = 0
         OR (de.datos ->> 'codigo')::int IN (SELECT jsonb_array_elements_text(p_filtro -> 'disp_enc')::int))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'modos', '[]')) = 0
         OR l.modo IN (SELECT jsonb_array_elements_text(p_filtro -> 'modos')))
  ORDER BY l.originada_en, l.llamada_id;
END $$;

-- El formato compatible (R32.7): la forma exacta de `cdr_compat`, para las mismas llamadas del filtro.
-- Se retira con la vista (criterio de la 0008).
CREATE FUNCTION invoke.detalle_llamadas_cdr(p_estudio bigint, p_filtro jsonb)
RETURNS SETOF invoke.cdr_compat LANGUAGE sql STABLE AS $$
  WITH d AS (SELECT * FROM invoke.detalle_llamadas(p_estudio, p_filtro))
  SELECT c.* FROM invoke.cdr_compat c
  WHERE c.campana = (SELECT codigo FROM invoke.estudio WHERE id = p_estudio)
    AND c.calldate >= (SELECT min(originada_en) FROM d) AND c.calldate <= (SELECT max(originada_en) FROM d)
    AND c.uniqueid IN (SELECT llamada_id::text FROM d)
  ORDER BY c.calldate
$$;

-- R32.4: supervisión, administración e investigación, activos. Todos los estudios, como en C20.
CREATE FUNCTION invoke.puede_descargar_detalle(p_uid text, p_estudio bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM invoke.usuario u WHERE u.uid = p_uid AND u.activo
                   AND u.roles && ARRAY['supervisor', 'administrador', 'investigador'])
     AND EXISTS (SELECT 1 FROM invoke.estudio e WHERE e.id = p_estudio)
$$;

-- R32.3: los pedidos grandes van por la cola de C20. Mismo pedido, mismo trabajo, mismo bucket y
-- mismo enlace de 24 horas; el trabajo arma un CSV en lugar de un ZIP.
ALTER TABLE invoke.descarga
  ADD COLUMN tipo text NOT NULL DEFAULT 'grabaciones' CHECK (tipo IN ('grabaciones', 'detalle_llamadas'));
ALTER TABLE invoke.descarga DROP CONSTRAINT descarga_formato_check;
ALTER TABLE invoke.descarga ADD CONSTRAINT descarga_formato_check CHECK (
  (tipo = 'grabaciones' AND formato IN ('wav', 'mp3'))
  OR (tipo = 'detalle_llamadas' AND formato IN ('invoke', 'cdr')));

CREATE FUNCTION invoke.pedir_detalle_llamadas(p_estudio bigint, p_uid text, p_filtro jsonb, p_formato text,
                                              p_bytes bigint) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_filas integer;
  v_id    bigint;
BEGIN
  IF NOT invoke.puede_descargar_detalle(p_uid, p_estudio) THEN
    RAISE EXCEPTION 'solo la supervisión, la administración y la investigación descargan el detalle de llamadas';
  END IF;
  IF p_formato NOT IN ('invoke', 'cdr') THEN
    RAISE EXCEPTION 'formato desconocido: %', p_formato;
  END IF;
  SELECT count(*) INTO v_filas FROM invoke.detalle_llamadas(p_estudio, p_filtro);
  IF v_filas = 0 THEN
    RAISE EXCEPTION 'el pedido no tiene llamadas: no hay nada que descargar';
  END IF;
  INSERT INTO invoke.descarga (estudio_id, pedido_por, filtro, formato, grabaciones, bytes_estimados, tipo)
  VALUES (p_estudio, p_uid, p_filtro, p_formato, v_filas, COALESCE(p_bytes, 0), 'detalle_llamadas')
  RETURNING id INTO v_id;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('descarga_pedida', p_estudio, p_uid,
          jsonb_build_object('descarga_id', v_id, 'tipo', 'detalle_llamadas', 'filtro', p_filtro,
                             'formato', p_formato, 'llamadas', v_filas, 'bytes_estimados', p_bytes));
  RETURN v_id;
END $$;

-- El enlace de un detalle de llamadas lo puede pedir también la investigación (R32.4). Lo demás, igual
-- que en la 0025.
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
  IF d.tipo = 'detalle_llamadas' AND NOT invoke.puede_descargar_detalle(p_uid, d.estudio_id) THEN
    RAISE EXCEPTION 'solo la supervisión, la administración y la investigación descargan el detalle de llamadas';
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

-- R32.5: la descarga directa también queda: quién, qué estudio, qué filtro, qué formato y cuántas filas.
CREATE FUNCTION invoke.registrar_detalle_llamadas(p_estudio bigint, p_uid text, p_filtro jsonb, p_formato text,
                                                  p_filas integer) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF NOT invoke.puede_descargar_detalle(p_uid, p_estudio) THEN
    RAISE EXCEPTION 'solo la supervisión, la administración y la investigación descargan el detalle de llamadas';
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('detalle_llamadas_descargado', p_estudio, p_uid,
          jsonb_build_object('filtro', p_filtro, 'formato', p_formato, 'llamadas', p_filas));
END $$;

ALTER FUNCTION invoke.liberar_no_discable(bigint, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.pedir_detalle_llamadas(bigint, text, jsonb, text, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.enlace_descarga(bigint, text, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.registrar_detalle_llamadas(bigint, text, jsonb, text, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── accesos ───────────────────────────
GRANT SELECT ON invoke.motivo_interrupcion TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.por_que_no_discable(bigint), invoke.liberar_no_discable(bigint, bigint),
  invoke.nota_largo_maximo(), invoke.detalle_llamadas(bigint, jsonb), invoke.detalle_llamadas_cdr(bigint, jsonb),
  invoke.puede_descargar_detalle(text, bigint), invoke.pedir_detalle_llamadas(bigint, text, jsonb, text, bigint),
  invoke.registrar_detalle_llamadas(bigint, text, jsonb, text, integer) TO invoke_app;
