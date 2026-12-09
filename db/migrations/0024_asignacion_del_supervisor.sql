-- 0024: C18b, el supervisor asigna casos y administra las agendas (R18.4 y R18.5 de
-- specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).
--
-- La reserva (0023) ya es un hecho con origen `supervisor`; esto agrega lo que la sala necesita:
--   * `reservar_caso`: reservar o reasignar en una transacción (si estaba reservado para otro,
--     primero la liberación con motivo `supervisor`, después la reserva), con una nota corta;
--   * `liberar_reserva`: la liberación del supervisor, una sola vez aunque dos la pidan a la vez;
--   * la base no deja reservar un caso sin un teléfono que se pueda llamar (lista de no volver a
--     llamar o números que no se discan), y la nota tiene un largo máximo;
--   * en el asignador, una reserva del supervisor no espera el reintento pero sí la ventana de su
--     agenda: si el respondente dijo «a las 18», no se lo llama antes.

-- ─────────────────────────── validación de la reserva ───────────────────────────
CREATE OR REPLACE FUNCTION invoke.tg_evento_validar_reservado() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  ce invoke.caso_estado;
  v_origen text := NEW.datos ->> 'origen';
  v_uid text;
BEGIN
  IF NEW.caso_id IS NULL OR NEW.participante_id IS NULL THEN
    RAISE EXCEPTION 'una reserva lleva caso y participante';
  END IF;
  IF v_origen IS NULL OR v_origen NOT IN ('agenda_propia', 'supervisor') THEN
    RAISE EXCEPTION 'origen de reserva desconocido: %', v_origen;
  END IF;
  IF (NEW.datos ->> 'hasta') IS NULL THEN
    RAISE EXCEPTION 'una reserva lleva el fin de su exclusividad';
  END IF;
  PERFORM (NEW.datos ->> 'hasta')::timestamptz;
  IF length(COALESCE(NEW.datos ->> 'nota', '')) > 200 THEN
    RAISE EXCEPTION 'la nota para el encuestador es de hasta 200 caracteres';
  END IF;
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = NEW.caso_id FOR UPDATE;
  IF ce.estado = 'cerrado' THEN
    RAISE EXCEPTION 'el caso % está cerrado', NEW.caso_id;
  END IF;
  IF ce.reservado_para IS NOT NULL AND ce.reservado_para <> NEW.participante_id THEN
    RAISE EXCEPTION 'el caso % ya está reservado para %: hay que liberarlo antes', NEW.caso_id,
      (SELECT nombre FROM invoke.participante WHERE id = ce.reservado_para);
  END IF;
  IF v_origen = 'supervisor' THEN
    IF NEW.autor IS NULL THEN
      RAISE EXCEPTION 'la reserva del supervisor lleva autor';
    END IF;
    SELECT usuario_uid INTO v_uid FROM invoke.participante WHERE id = NEW.participante_id;
    IF NOT EXISTS (SELECT 1 FROM invoke.usuario u JOIN invoke.estudio_usuario eu ON eu.usuario_uid = u.uid
                   WHERE u.uid = v_uid AND u.activo AND eu.estudio_id = ce.estudio_id) THEN
      RAISE EXCEPTION 'solo se reserva para un encuestador activo asignado al estudio';
    END IF;
    IF ce.asignado_a IS NOT NULL AND ce.asignado_a <> NEW.participante_id THEN
      RAISE EXCEPTION 'el caso % lo tiene abierto %', NEW.caso_id,
        (SELECT nombre FROM invoke.participante WHERE id = ce.asignado_a);
    END IF;
    IF NOT invoke.caso_tiene_telefono(NEW.caso_id, false) THEN
      RAISE EXCEPTION 'el caso % no tiene un teléfono que se pueda llamar: está en la lista de no volver a llamar o no se disca', NEW.caso_id;
    END IF;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_reservado() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── reservar y reasignar ───────────────────────────
-- R18.4 y R18.5: reserva el caso para el participante. Si estaba reservado para otro, deja antes la
-- liberación (motivo `supervisor`): reasignar son dos hechos. La exclusividad dura hasta el cierre
-- del día de operación de hoy, o el de la ventana de su agenda si es más tarde.
CREATE FUNCTION invoke.reservar_caso(p_caso bigint, p_participante bigint, p_autor text, p_nota text)
RETURNS timestamptz LANGUAGE plpgsql AS $$
DECLARE
  ce      invoke.caso_estado;
  v_hasta timestamptz;
  v_nota  text := nullif(btrim(COALESCE(p_nota, '')), '');
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = p_caso FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'caso inexistente: %', p_caso;
  END IF;
  IF ce.reservado_para IS NOT NULL AND ce.reservado_para <> p_participante THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('reserva_liberada', ce.estudio_id, p_caso, ce.reservado_para, p_autor,
            jsonb_build_object('motivo', CASE WHEN ce.reserva_hasta <= clock_timestamp() THEN 'vencida' ELSE 'supervisor' END));
  END IF;
  v_hasta := GREATEST(invoke.cierre_de_operacion(ce.estudio_id, clock_timestamp()),
                      CASE WHEN ce.estado = 'agendado' AND ce.agenda_hasta > clock_timestamp()
                           THEN invoke.cierre_de_operacion(ce.estudio_id, ce.agenda_hasta) END);
  INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
  VALUES ('caso_reservado', ce.estudio_id, p_caso, p_participante, p_autor,
          jsonb_strip_nulls(jsonb_build_object('origen', 'supervisor', 'hasta', v_hasta, 'nota', v_nota)));
  RETURN v_hasta;
END $$;
ALTER FUNCTION invoke.reservar_caso(bigint, bigint, text, text) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R18.5: el supervisor libera la reserva; el caso queda como agenda general (o en el pool, si no
-- tenía agenda). Devuelve si había algo que liberar: dos supervisores a la vez dejan un solo hecho.
CREATE FUNCTION invoke.liberar_reserva(p_caso bigint, p_autor text)
RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE
  ce invoke.caso_estado;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = p_caso FOR UPDATE;
  IF NOT FOUND OR ce.reservado_para IS NULL THEN
    RETURN false;
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
  VALUES ('reserva_liberada', ce.estudio_id, p_caso, ce.reservado_para, p_autor,
          jsonb_build_object('motivo', 'supervisor'));
  RETURN true;
END $$;
ALTER FUNCTION invoke.liberar_reserva(bigint, text) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── el asignador ───────────────────────────
-- Igual que la 0023, salvo el paso 2: una reserva del supervisor no espera el reintento, pero
-- no llega antes de la ventana de su agenda, si tiene.
CREATE OR REPLACE FUNCTION invoke.asignar_caso(p_participante bigint, p_estudio bigint)
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
  est      invoke.estudio;
  pe       invoke.participante_estado;
  v_ahora  timestamptz;
  v_caso   bigint;
  v_paso   integer;
  v_pedido record;
BEGIN
  SELECT * INTO est FROM invoke.estudio WHERE id = p_estudio;
  IF est.estado <> 'activo' THEN
    RAISE EXCEPTION 'el estudio % no está activo', est.codigo;
  END IF;
  SELECT * INTO pe FROM invoke.participante_estado WHERE participante_id = p_participante;
  IF pe.estudio_id IS DISTINCT FROM p_estudio OR pe.estado = 'desconectado' THEN
    RAISE EXCEPTION 'el participante % no tiene sesión en el estudio', p_participante;
  END IF;

  SELECT ce.caso_id, ce.estudio_id INTO v_caso, v_paso FROM invoke.caso_estado ce WHERE ce.asignado_a = p_participante;
  IF FOUND THEN
    IF v_paso <> p_estudio THEN
      RAISE EXCEPTION 'tenés el caso % sin clasificar en otro estudio: clasificalo antes de pedir uno nuevo', v_caso;
    END IF;
    RETURN v_caso;
  END IF;

  PERFORM invoke.vencer_reservas(p_estudio);
  v_ahora := clock_timestamp();

  IF invoke.estudio_completo(p_estudio) THEN RETURN NULL; END IF;

  -- Pasos 1 y 2: las reservas mías.
  SELECT ce.caso_id,
         CASE WHEN ce.agenda_desde <= v_ahora AND ce.agenda_hasta >= v_ahora THEN 1 ELSE 2 END
    INTO v_caso, v_paso
  FROM invoke.caso_estado ce
  JOIN invoke.guia g ON g.id = ce.guia_id AND g.activa
  WHERE ce.estudio_id = p_estudio AND ce.reservado_para = p_participante AND ce.reserva_hasta > v_ahora
    AND ce.estado IN ('pendiente', 'agendado') AND ce.activo AND ce.asignado_a IS NULL
    AND (ce.agenda_desde IS NULL OR ce.agenda_desde <= v_ahora)
    AND (ce.reserva_origen = 'supervisor' OR ce.disponible_desde <= v_ahora)
  ORDER BY 2, ce.agenda_desde NULLS LAST, ce.caso_id
  LIMIT 1
  FOR UPDATE OF ce SKIP LOCKED;
  IF v_caso IS NOT NULL THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, datos)
    VALUES ('caso_asignado', p_estudio, v_caso, p_participante,
            jsonb_build_object('paso', v_paso, 'modo', est.modo_discado, 'reserva', true));
    RETURN v_caso;
  END IF;

  IF NOT est.ignorar_agendados THEN
    SELECT ce.caso_id,
           CASE WHEN ce.agenda_desde BETWEEN v_ahora - interval '30 min' AND v_ahora
                 AND ce.agenda_hasta BETWEEN v_ahora AND v_ahora + interval '30 min' THEN 3
                ELSE 4 END
      INTO v_caso, v_paso
    FROM invoke.caso_estado ce
    JOIN invoke.guia g ON g.id = ce.guia_id AND g.activa
    WHERE ce.estudio_id = p_estudio AND ce.estado = 'agendado' AND ce.activo AND ce.asignado_a IS NULL
      AND ce.reservado_para IS NULL
      AND ce.agenda_desde <= v_ahora AND ce.agenda_hasta >= v_ahora
      AND ce.disponible_desde <= v_ahora
    ORDER BY 2, ce.agenda_desde
    LIMIT 1
    FOR UPDATE OF ce SKIP LOCKED;
    IF v_caso IS NOT NULL THEN
      INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, datos)
      VALUES ('caso_asignado', p_estudio, v_caso, p_participante,
              jsonb_build_object('paso', v_paso, 'modo', est.modo_discado));
      RETURN v_caso;
    END IF;
  END IF;

  SELECT * INTO v_pedido FROM invoke.pedir_al_pool(p_estudio, v_ahora,
                                                   p_solo_abandonadas => est.modo_discado IN ('power', 'predictivo'));
  IF v_pedido.caso_id IS NULL THEN RETURN NULL; END IF;

  INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, datos)
  VALUES ('caso_asignado', p_estudio, v_pedido.caso_id, p_participante,
          jsonb_build_object('paso', 5, 'modo', est.modo_discado,
                             'poblacion', CASE WHEN v_pedido.fresco THEN 'fresco' ELSE 'reintento' END,
                             'sorteo', CASE WHEN v_pedido.sorteo_fresco THEN 'fresco' ELSE 'reintento' END));
  RETURN v_pedido.caso_id;
END $$;
ALTER FUNCTION invoke.asignar_caso(bigint, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

GRANT EXECUTE ON FUNCTION invoke.reservar_caso(bigint, bigint, text, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liberar_reserva(bigint, text) TO invoke_app;
