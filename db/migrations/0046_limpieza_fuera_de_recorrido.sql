-- C101, R101.5: el informe de casos ya tomados con respuestas fuera del recorrido y su limpieza
-- (specs/INVOKE 2 — C101 respuestas que quedan fuera del recorrido.md).
--
-- R101.1 a R101.4 no tocan la base: el filtro de las cuotas usa invoke.evaluar_cuotas tal como está (0019) y el
-- descarte en cualquier final escribe lo mismo que C52. Esta migración suma solo lo de R101.5:
--
-- * El informe en segundo plano: si no entra en el presupuesto de la API, va a la cola de C20 con un tipo nuevo
--   (`fuera_de_recorrido`, un .xlsx) y lo arma el trabajo `descargas`. Quien lo pide, lo baja (enlace_descarga).
-- * La limpieza es un hecho de estudio (`limpieza_fuera_de_recorrido`, sin caso) que solo deja la administración:
--   lo exige un disparador (regla 3), además de la ruta.
-- * Los candados como en la 0043: evento primero, esperándolo sin tener nada; descarga con NOWAIT (pedir_* y
--   tomar_descarga toman descarga y después insertan en evento). Cinco segundos en total; si no, falla entera y se
--   vuelve a correr. El CHECK de los tipos va al final, NOT VALID: el VALIDATE es un paso aparte de la guía.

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

-- ─────────────────────────── el informe en segundo plano (cola de C20) ───────────────────────────

ALTER TABLE invoke.descarga DROP CONSTRAINT descarga_tipo_check;
ALTER TABLE invoke.descarga ADD CONSTRAINT descarga_tipo_check
  CHECK (tipo IN ('grabaciones', 'detalle_llamadas', 'fuera_de_recorrido'));
ALTER TABLE invoke.descarga DROP CONSTRAINT descarga_formato_check;
ALTER TABLE invoke.descarga ADD CONSTRAINT descarga_formato_check CHECK (
  (tipo = 'grabaciones' AND formato IN ('wav', 'mp3'))
  OR (tipo = 'detalle_llamadas' AND formato IN ('invoke', 'cdr'))
  OR (tipo = 'fuera_de_recorrido' AND formato = 'xlsx'));

-- Quién ve el informe: administración e investigación activas, como la exportación de respuestas.
CREATE FUNCTION invoke.puede_ver_fuera_de_recorrido(p_uid text, p_estudio bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM invoke.usuario u WHERE u.uid = p_uid AND u.activo
                   AND u.roles && ARRAY['administrador', 'investigador'])
     AND EXISTS (SELECT 1 FROM invoke.estudio e WHERE e.id = p_estudio)
$$;

-- Encola el informe y deja el hecho. `grabaciones` queda en 0 hasta que el trabajo lo arma (ahí, los casos).
CREATE FUNCTION invoke.pedir_informe_fuera_de_recorrido(p_estudio bigint, p_uid text) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_id bigint;
BEGIN
  IF NOT invoke.puede_ver_fuera_de_recorrido(p_uid, p_estudio) THEN
    RAISE EXCEPTION 'solo la administración y la investigación piden el informe de respuestas fuera del recorrido';
  END IF;
  INSERT INTO invoke.descarga (estudio_id, pedido_por, filtro, formato, grabaciones, bytes_estimados, tipo)
  VALUES (p_estudio, p_uid, '{}', 'xlsx', 0, 0, 'fuera_de_recorrido')
  RETURNING id INTO v_id;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('descarga_pedida', p_estudio, p_uid,
          jsonb_build_object('descarga_id', v_id, 'tipo', 'fuera_de_recorrido', 'formato', 'xlsx'));
  RETURN v_id;
END $$;

-- El enlace: lo de la 0029 más el informe, que vuelve a mirar el rol de quien lo pidió.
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

ALTER FUNCTION invoke.puede_ver_fuera_de_recorrido(text, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.pedir_informe_fuera_de_recorrido(bigint, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
-- CREATE OR REPLACE conserva dueño y ACL, pero no SECURITY DEFINER ni search_path: se vuelven a poner, como en 0029.
ALTER FUNCTION invoke.enlace_descarga(bigint, text, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;
GRANT EXECUTE ON FUNCTION invoke.pedir_informe_fuera_de_recorrido(bigint, text) TO invoke_app;

-- ─────────────────────────── la limpieza: un hecho de estudio, solo de la administración ───────────────────────────

-- R101.5: «solo un administrador puede limpiar». Es un hecho del estudio (no de un caso) con quién lo hizo.
CREATE FUNCTION invoke.tg_evento_limpieza() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.estudio_id IS NULL OR NEW.caso_id IS NOT NULL THEN
    RAISE EXCEPTION 'la limpieza de respuestas fuera del recorrido es un hecho del estudio, sin caso'
      USING ERRCODE = 'check_violation';
  END IF;
  IF NOT invoke.es_administrador(NEW.autor) THEN
    RAISE EXCEPTION 'solo la administración limpia las respuestas fuera del recorrido'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_limpieza() SECURITY DEFINER SET search_path = invoke, pg_temp;
-- Sin GRANT: una función de disparador no lleva EXECUTE.
CREATE TRIGGER evento_validar_limpieza BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'limpieza_fuera_de_recorrido') EXECUTE FUNCTION invoke.tg_evento_limpieza();

-- ─────────────────────────── hechos: un tipo nuevo (último, NOT VALID) ───────────────────────────

-- La lista de 0043 más limpieza_fuera_de_recorrido.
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
  'limpieza_fuera_de_recorrido')) NOT VALID;
