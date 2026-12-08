-- 0020: C16, la sesión del encuestador
-- (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C16).
--
-- Hasta acá una sesión solo se cerraba cuando el encuestador tocaba «Salir». Un puesto que cerró la
-- pestaña o perdió la conexión quedaba como estaba, y en power el pacer seguía originando para él.
--
--   * invoke.latido: el último latido de cada participante (cada 30 s, por el WebSocket de la sala) y
--     su última interacción. NO es un hecho: se sobrescribe, ningún reporte la lee y no entra al log.
--     Es una tabla aparte porque participante_estado es una proyección que solo escribe el disparador
--     (regla 2) y la sala corre en hasta tres instancias.
--   * invoke.sesiones_vencidas: qué sesiones cerrar, por qué y a qué hora. La consulta la hace un
--     único proceso, el bucle del pacer.
--   * Un puesto sin latido no recibe una llamada atendida (tomar_participante_para).

-- ─────────────────────────── el latido ───────────────────────────

CREATE TABLE invoke.latido (
  participante_id  bigint PRIMARY KEY REFERENCES invoke.participante,
  visto_en         timestamptz NOT NULL,   -- último latido (o el inicio de la sesión)
  interaccion_en   timestamptz NOT NULL,   -- última vez que el encuestador tocó mouse, teclado o pantalla
  escucha          boolean NOT NULL DEFAULT false   -- sesión de escucha de un supervisor: no se cierra por inactividad
);
COMMENT ON TABLE invoke.latido IS
  'C16: último latido de cada participante. Operativa, no es un hecho: se sobrescribe y ningún reporte la lee.';

-- Abrir una sesión cuenta como un latido: el navegador acaba de autenticarse. Así una sesión recién
-- abierta no se cierra antes del primer latido, y un latido de la sesión anterior no la hace vencer.
CREATE FUNCTION invoke.tg_evento_latido() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO invoke.latido (participante_id, visto_en, interaccion_en, escucha)
  VALUES (NEW.participante_id, NEW.ocurrido_en, NEW.ocurrido_en, COALESCE((NEW.datos ->> 'escucha')::boolean, false))
  ON CONFLICT (participante_id) DO UPDATE
    SET visto_en = EXCLUDED.visto_en, interaccion_en = EXCLUDED.interaccion_en, escucha = EXCLUDED.escucha;
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_latido() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_latido AFTER INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'sesion_iniciada' AND NEW.participante_id IS NOT NULL)
  EXECUTE FUNCTION invoke.tg_evento_latido();

-- ─────────────────────────── qué sesiones cerrar ───────────────────────────

-- Dos cierres automáticos, y la hora real de cada uno (no la de la detección):
--   * sin_latido: ningún latido en p_sin_latido; se cierra a la hora del último latido;
--   * inactividad: sin interacción en p_inactividad y sin llamada en curso; se cierra a la hora de la
--     última actividad. Cuenta como actividad la interacción en la pestaña y también el último cambio
--     de estado del puesto (una llamada que terminó, un caso que llegó): así una llamada larga sin
--     tocar nada no cierra el puesto apenas cuelga. Una sesión de escucha no se cierra por inactividad.
-- Una sesión sin fila de latido (abierta antes de esta migración) se mide desde su último cambio de
-- estado.
CREATE FUNCTION invoke.sesiones_vencidas(p_sin_latido interval, p_inactividad interval)
RETURNS TABLE (participante_id bigint, motivo text, cerrada_en timestamptz)
LANGUAGE sql STABLE AS $$
  SELECT x.participante_id,
         CASE WHEN x.visto < clock_timestamp() - p_sin_latido THEN 'sin_latido' ELSE 'inactividad' END,
         CASE WHEN x.visto < clock_timestamp() - p_sin_latido THEN x.visto ELSE x.actividad END
  FROM (
    SELECT pe.participante_id, pe.estado, pe.llamada_id, COALESCE(l.escucha, false) AS escucha,
           COALESCE(l.visto_en, pe.desde) AS visto,
           GREATEST(COALESCE(l.interaccion_en, pe.desde), pe.desde) AS actividad
    FROM invoke.participante_estado pe
    LEFT JOIN invoke.latido l ON l.participante_id = pe.participante_id
    WHERE pe.estado <> 'desconectado'
  ) x
  WHERE x.visto < clock_timestamp() - p_sin_latido
     OR (NOT x.escucha AND x.llamada_id IS NULL AND x.estado <> 'en_llamada'
         AND x.actividad < clock_timestamp() - p_inactividad)
$$;

-- ¿Está vivo el puesto? Un latido en la ventana.
CREATE FUNCTION invoke.participante_vivo(p_participante bigint, p_sin_latido interval) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM invoke.latido l
                 WHERE l.participante_id = p_participante AND l.visto_en >= clock_timestamp() - p_sin_latido)
$$;

-- Cuando atiende un humano en power/predictivo: igual que en 0006, pero un puesto sin latido no
-- recibe la llamada. El umbral lo pasa services/ari desde su configuración; sin él, 90 s.
DROP FUNCTION invoke.tomar_participante_para(uuid);
CREATE FUNCTION invoke.tomar_participante_para(p_llamada uuid, p_sin_latido interval DEFAULT interval '90 seconds')
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
  o       invoke.evento;
  v_part  bigint;
BEGIN
  SELECT * INTO o FROM invoke.evento WHERE llamada_id = p_llamada AND tipo = 'llamada_originada' ORDER BY id LIMIT 1;
  SELECT pe.participante_id INTO v_part
  FROM invoke.participante_estado pe
  WHERE pe.estudio_id = o.estudio_id AND pe.estado = 'disponible' AND pe.canal_audio IS NOT NULL
    AND pe.caso_id IS NULL
    AND invoke.participante_vivo(pe.participante_id, p_sin_latido)
  ORDER BY pe.desde
  LIMIT 1
  FOR UPDATE SKIP LOCKED;
  IF v_part IS NULL THEN RETURN NULL; END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, caso_id, llamada_id, participante_id, datos)
  VALUES ('llamada_conectada', o.estudio_id, o.caso_id, p_llamada, v_part, '{}');
  RETURN v_part;
END $$;
ALTER FUNCTION invoke.tomar_participante_para(uuid, interval) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── accesos ───────────────────────────
-- La sala escribe el latido (upsert); el pacer lo lee. Nadie más: invoke_lectura no la ve.
GRANT SELECT, INSERT, UPDATE ON invoke.latido TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.sesiones_vencidas(interval, interval), invoke.participante_vivo(bigint, interval),
  invoke.tomar_participante_para(uuid, interval) TO invoke_app;
