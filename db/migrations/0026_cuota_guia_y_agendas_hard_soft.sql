-- 0026: C21 a C23 de
-- specs/INVOKE 2 — C21 y C22 cuota llena y guía desactivada en casos reservados y agenda.md.
--
--   * C21: lo que saca a un caso del pool lo saca también de las reservas y las agendas. El
--     asignador mira las cuotas de pool llenas en todos sus pasos (no solo en el pool), y el
--     supervisor no puede reservar un caso fuera de cuota. Es un filtro, no una liberación: si la
--     cuota se desocupa, el caso vuelve a entregarse con su reserva intacta.
--   * C22: activar y desactivar una guía son hechos (`guia_activada`, `guia_desactivada`) con quién
--     y cuántos casos agendados o reservados había; la administración puede liberar las reservas
--     de una guía (motivo `guia_desactivada`). Desactivar sigue frenando las entregas y no libera
--     nada por sí solo: si se reactiva en el día, las reservas siguen siendo de quien las tenía.
--   * C23: cada agenda es hard (la persona se comprometió a esa hora) o soft (una preferencia), y
--     toda hard va antes que toda soft. Una reserva del supervisor cuenta como hard. Las agendas y
--     reservas que ya existían son soft (las del supervisor, hard).
-- `asignar_caso` se reemplaza con CREATE OR REPLACE: la 0024 no se edita (regla 4).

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
  'guia_activada', 'guia_desactivada'));

-- R22.5: la administración libera las reservas de una guía que no va a volver.
CREATE OR REPLACE FUNCTION invoke.motivos_liberacion() RETURNS text[]
LANGUAGE sql IMMUTABLE AS $$
  SELECT ARRAY['vencida', 'encuestador_desactivado', 'encuestador_fuera_del_estudio', 'supervisor', 'caso_cerrado',
               'agenda_general', 'guia_desactivada']
$$;

-- ─────────────────────────── C23: la clase de la agenda ───────────────────────────
-- Dos columnas, porque son dos cosas: la clase de la agenda (mientras el caso tenga agenda) y la de
-- la reserva (mientras esté reservado). Una reserva del supervisor es hard aunque el caso tenga una
-- agenda soft; si se libera, vuelve a contar la de la agenda. Una reserva propia lleva la clase de la
-- agenda que la creó, y la conserva aunque la agenda se borre (un «no contesta» después de la
-- ventana): sigue siendo hard o soft hasta que la reserva termina.
ALTER TABLE invoke.caso_estado
  ADD COLUMN agenda_clase  text CHECK (agenda_clase IN ('hard', 'soft')),
  ADD COLUMN reserva_clase text CHECK (reserva_clase IN ('hard', 'soft'));
COMMENT ON COLUMN invoke.caso_estado.agenda_clase IS
  'C23: hard (compromiso de hora) o soft (preferencia), mientras el caso tenga agenda. Sin clase en el hecho (antes de la 0026), soft.';
COMMENT ON COLUMN invoke.caso_estado.reserva_clase IS
  'C23: la clase de la reserva: la de la agenda que la creó, o hard si la hizo el supervisor.';

-- R23.1: una agenda sin clase se rechaza. Solo los hechos nuevos: los anteriores a la 0026 no la
-- tienen y valen como soft (R23.5).
CREATE FUNCTION invoke.tg_evento_validar_clase_agenda() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_efecto text;
BEGIN
  SELECT de.efecto_caso INTO v_efecto
  FROM invoke.caso c
  JOIN invoke.estudio e ON e.id = c.estudio_id
  JOIN invoke.disposicion_encuesta de ON de.version_diccionario = e.version_diccionario
   AND de.codigo = (NEW.datos ->> 'codigo')::smallint
  WHERE c.id = NEW.caso_id;
  IF v_efecto = 'agendar' AND COALESCE(NEW.datos ->> 'clase', '') NOT IN ('hard', 'soft') THEN
    RAISE EXCEPTION 'una agenda lleva su clase: hard (la persona se comprometió a esa hora) o soft (es una preferencia)';
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_clase_agenda() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_clase_agenda BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'disposicion_encuesta' AND NEW.caso_id IS NOT NULL)
  EXECUTE FUNCTION invoke.tg_evento_validar_clase_agenda();

-- La proyección: igual que en 0017, 0022 y 0023, se envuelve la función anterior.
ALTER FUNCTION invoke.aplicar_evento_caso(invoke.evento) RENAME TO aplicar_evento_caso_0025;

CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  v_efecto text;
BEGIN
  PERFORM invoke.aplicar_evento_caso_0025(e);
  IF e.tipo = 'disposicion_encuesta' THEN
    SELECT de.efecto_caso INTO v_efecto
    FROM invoke.estudio est
    JOIN invoke.disposicion_encuesta de ON de.version_diccionario = est.version_diccionario
     AND de.codigo = (e.datos ->> 'codigo')::smallint
    WHERE est.id = e.estudio_id;
    IF v_efecto = 'agendar' THEN
      UPDATE invoke.caso_estado SET agenda_clase = COALESCE(e.datos ->> 'clase', 'soft') WHERE caso_id = e.caso_id;
    END IF;
  ELSIF e.tipo = 'caso_reservado' THEN
    UPDATE invoke.caso_estado
    SET reserva_clase = COALESCE(e.datos ->> 'clase', CASE WHEN e.datos ->> 'origen' = 'supervisor' THEN 'hard' ELSE 'soft' END)
    WHERE caso_id = e.caso_id;
  ELSIF e.tipo = 'reserva_liberada' THEN
    UPDATE invoke.caso_estado SET reserva_clase = NULL WHERE caso_id = e.caso_id AND reservado_para IS NULL;
  END IF;
  -- Sin agenda no hay clase de agenda (la 0004 borra la ventana al cerrar o al pasar la ventana).
  UPDATE invoke.caso_estado SET agenda_clase = NULL
  WHERE caso_id = e.caso_id AND agenda_desde IS NULL AND agenda_clase IS NOT NULL;
END $$;

-- La reserva propia lleva la clase de la agenda que la crea. Igual que en 0023, con `clase`.
CREATE OR REPLACE FUNCTION invoke.tg_evento_reserva_consecuencias() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  ce  invoke.caso_estado;
  est invoke.estudio;
  v_efecto text;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = NEW.caso_id;
  IF ce.estado = 'cerrado' THEN
    IF ce.reservado_para IS NOT NULL THEN
      INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
      VALUES ('reserva_liberada', ce.estudio_id, ce.caso_id, ce.reservado_para, 'sistema',
              jsonb_build_object('motivo', 'caso_cerrado'));
    END IF;
    RETURN NULL;
  END IF;
  IF NEW.tipo <> 'disposicion_encuesta' THEN RETURN NULL; END IF;
  SELECT * INTO est FROM invoke.estudio WHERE id = ce.estudio_id;
  SELECT de.efecto_caso INTO v_efecto FROM invoke.disposicion_encuesta de
  WHERE de.version_diccionario = est.version_diccionario AND de.codigo = (NEW.datos ->> 'codigo')::smallint;
  IF v_efecto IS DISTINCT FROM 'agendar' THEN RETURN NULL; END IF;
  IF NEW.participante_id IS NOT NULL
     AND COALESCE((NEW.datos ->> 'preservar_encuestador')::boolean, est.preservar_encuestador) THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('caso_reservado', ce.estudio_id, ce.caso_id, NEW.participante_id, NEW.autor,
            jsonb_strip_nulls(jsonb_build_object('origen', 'agenda_propia',
                               'hasta', invoke.cierre_de_operacion(ce.estudio_id, ce.agenda_hasta),
                               'agenda_desde', ce.agenda_desde, 'agenda_hasta', ce.agenda_hasta,
                               'clase', NEW.datos ->> 'clase', 'evento', NEW.id)));
  ELSIF ce.reservado_para IS NOT NULL THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('reserva_liberada', ce.estudio_id, ce.caso_id, ce.reservado_para, NEW.autor,
            jsonb_build_object('motivo', 'agenda_general', 'evento', NEW.id));
  END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_reserva_consecuencias() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R23.5: lo que ya existe, como lo dejaría la reconstrucción (los hechos viejos no traen clase).
UPDATE invoke.caso_estado SET agenda_clase = 'soft' WHERE agenda_desde IS NOT NULL;
UPDATE invoke.caso_estado
SET reserva_clase = CASE WHEN reserva_origen = 'supervisor' THEN 'hard' ELSE 'soft' END
WHERE reservado_para IS NOT NULL;

-- ─────────────────────────── C21: en qué cuota llena cae un caso ───────────────────────────
-- Las cuotas de pool llenas del estudio, con su nombre, para decir cuál frena a un caso. El
-- asignador usa `cuotas_pool_llenas` (solo las condiciones), como el pool.
CREATE FUNCTION invoke.cuotas_pool_llenas_detalle(p_estudio bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT COALESCE(jsonb_agg(jsonb_build_object('cuota_id', l.cuota_id, 'nombre', l.nombre, 'condicion', l.condicion)
                            ORDER BY l.cuota_id), '[]')
  FROM invoke.cuota_llena l
  WHERE l.estudio_id = p_estudio AND l.momento = 'pool'
$$;

-- El nombre de la primera de esas cuotas en la que cae el caso, o NULL. Sin cuotas llenas no lee la
-- guía (igual que caso_excluido_por_cuota).
CREATE FUNCTION invoke.cuota_que_excluye(p_caso bigint, p_cuotas jsonb) RETURNS text
LANGUAGE plpgsql STABLE AS $$
DECLARE
  g jsonb;
  i integer;
BEGIN
  IF p_cuotas IS NULL OR jsonb_array_length(p_cuotas) = 0 THEN RETURN NULL; END IF;
  g := invoke.caso_guia(p_caso);
  FOR i IN 0 .. jsonb_array_length(p_cuotas) - 1 LOOP
    IF invoke.expr_verdadero(invoke.condicion_eval(p_cuotas -> i -> 'condicion', '{}', g)) THEN
      RETURN p_cuotas -> i ->> 'nombre';
    END IF;
  END LOOP;
  RETURN NULL;
END $$;

-- R21.3: la reserva del supervisor, igual que en 0024 más la cuota.
CREATE OR REPLACE FUNCTION invoke.tg_evento_validar_reservado() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  ce invoke.caso_estado;
  v_origen text := NEW.datos ->> 'origen';
  v_uid text;
  v_cuota text;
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
  IF COALESCE(NEW.datos ->> 'clase', 'hard') NOT IN ('hard', 'soft') THEN
    RAISE EXCEPTION 'clase de reserva desconocida: %', NEW.datos ->> 'clase';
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
    v_cuota := invoke.cuota_que_excluye(NEW.caso_id, invoke.cuotas_pool_llenas_detalle(ce.estudio_id));
    IF v_cuota IS NOT NULL THEN
      RAISE EXCEPTION 'este caso está fuera de cuota («%»): no se le va a entregar a nadie', v_cuota;
    END IF;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_reservado() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── C22: activar y desactivar una guía ───────────────────────────
-- R22.1: lo que se lleva puesto: los casos de la guía con una agenda vigente o una reserva viva, y
-- cuántos de ellos están reservados para un encuestador. Se calcula en el momento.
CREATE FUNCTION invoke.consecuencias_desactivar_guia(p_guia bigint)
RETURNS TABLE (agendados integer, reservados integer)
LANGUAGE sql STABLE AS $$
  SELECT count(*)::int,
         count(*) FILTER (WHERE ce.reservado_para IS NOT NULL AND ce.reserva_hasta > clock_timestamp())::int
  FROM invoke.caso_estado ce
  WHERE ce.guia_id = p_guia AND ce.estado <> 'cerrado'
    AND ((ce.estado = 'agendado' AND ce.agenda_hasta >= clock_timestamp())
         OR (ce.reservado_para IS NOT NULL AND ce.reserva_hasta > clock_timestamp()))
$$;

-- R22.2: el hecho, con quién (set_config('invoke.autor', …), como en 0022) y cuántos había.
CREATE FUNCTION invoke.tg_guia_activa() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  c record;
BEGIN
  SELECT * INTO c FROM invoke.consecuencias_desactivar_guia(NEW.id);
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES (CASE WHEN NEW.activa THEN 'guia_activada' ELSE 'guia_desactivada' END, NEW.estudio_id, invoke.autor_o_sistema(),
          jsonb_build_object('guia_id', NEW.id, 'nombre', NEW.nombre, 'agendados', c.agendados, 'reservados', c.reservados));
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_guia_activa() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER guia_activa AFTER UPDATE OF activa ON invoke.guia
  FOR EACH ROW WHEN (OLD.activa IS DISTINCT FROM NEW.activa) EXECUTE FUNCTION invoke.tg_guia_activa();

-- R22.5: liberar las reservas de una guía (desactivada), con su motivo. Devuelve cuántas.
CREATE FUNCTION invoke.liberar_reservas_guia(p_guia bigint, p_autor text) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
  n integer := 0;
  c record;
BEGIN
  IF EXISTS (SELECT 1 FROM invoke.guia WHERE id = p_guia AND activa) THEN
    RAISE EXCEPTION 'la guía está activa: sus reservas se liberan solo al desactivarla';
  END IF;
  FOR c IN SELECT ce.caso_id, ce.estudio_id, ce.reservado_para FROM invoke.caso_estado ce
           WHERE ce.guia_id = p_guia AND ce.reservado_para IS NOT NULL
           ORDER BY ce.caso_id
           FOR UPDATE OF ce
  LOOP
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('reserva_liberada', c.estudio_id, c.caso_id, c.reservado_para, p_autor,
            jsonb_build_object('motivo', 'guia_desactivada'));
    n := n + 1;
  END LOOP;
  RETURN n;
END $$;
ALTER FUNCTION invoke.liberar_reservas_guia(bigint, text) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── el asignador (C21 y C23) ───────────────────────────
-- Orden (R23.3): toda hard antes que toda soft, y adentro de cada clase la regla de C18 (las
-- reservas mías antes que las agendas generales):
--   1 hard reservada para mí, en su ventana       4 soft reservada para mí, en su ventana
--   2 hard reservada para mí, ventana pasada       5 soft reservada para mí, ventana pasada
--     (o sin agenda: una del supervisor)              (mientras viva la reserva)
--   3 hard general, en su ventana                  6 soft general, en su ventana
--   7 el pool, con las agendas generales vencidas.
-- Adentro de cada paso, la ventana más temprana. Ya no hay margen de ±30 minutos (P-C23): la clase
-- dice cuál es urgente. Una reserva mía cuya ventana no empezó no llega antes de tiempo; una del
-- supervisor no espera el reintento (0024). `ignorar_agendados` saltea las agendas generales.
-- C21: ninguna entrega de un caso que cae en una cuota de pool llena, en ningún paso. Las cuotas
-- de entrevista no frenan nada: se controlan pantalla por pantalla, como antes. Un caso que ya
-- está en manos del encuestador no se le saca: el control de entrevista decide.
CREATE OR REPLACE FUNCTION invoke.asignar_caso(p_participante bigint, p_estudio bigint)
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
  est      invoke.estudio;
  pe       invoke.participante_estado;
  v_ahora  timestamptz;
  v_caso   bigint;
  v_paso   integer;
  v_llenas jsonb;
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

  -- Una sola vez por pedido (R21.1); `[]` si no hay ninguna llena, y entonces no se lee ninguna guía.
  v_llenas := invoke.cuotas_pool_llenas(p_estudio);

  -- Pasos 1 a 6.
  SELECT ce.caso_id,
         CASE WHEN ce.reservado_para IS NOT NULL
              THEN CASE WHEN COALESCE(ce.reserva_clase, 'soft') = 'hard' THEN 0 ELSE 3 END
                   + CASE WHEN ce.agenda_desde <= v_ahora AND ce.agenda_hasta >= v_ahora THEN 1 ELSE 2 END
              ELSE CASE WHEN COALESCE(ce.agenda_clase, 'soft') = 'hard' THEN 3 ELSE 6 END END
    INTO v_caso, v_paso
  FROM invoke.caso_estado ce
  JOIN invoke.guia g ON g.id = ce.guia_id AND g.activa
  WHERE ce.estudio_id = p_estudio AND ce.activo AND ce.asignado_a IS NULL
    AND ((ce.reservado_para = p_participante AND ce.reserva_hasta > v_ahora
          AND ce.estado IN ('pendiente', 'agendado')
          AND (ce.agenda_desde IS NULL OR ce.agenda_desde <= v_ahora)
          AND (ce.reserva_origen = 'supervisor' OR ce.disponible_desde <= v_ahora))
      OR (NOT est.ignorar_agendados AND ce.reservado_para IS NULL AND ce.estado = 'agendado'
          AND ce.agenda_desde <= v_ahora AND ce.agenda_hasta >= v_ahora
          AND ce.disponible_desde <= v_ahora))
    AND NOT invoke.caso_excluido_por_cuota(ce.caso_id, v_llenas)
  ORDER BY 2, ce.agenda_desde NULLS LAST, ce.caso_id
  LIMIT 1
  FOR UPDATE OF ce SKIP LOCKED;
  IF v_caso IS NOT NULL THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, datos)
    VALUES ('caso_asignado', p_estudio, v_caso, p_participante,
            jsonb_build_object('paso', v_paso, 'modo', est.modo_discado,
                               'clase', CASE WHEN v_paso <= 3 THEN 'hard' ELSE 'soft' END)
            || CASE WHEN v_paso IN (1, 2, 4, 5) THEN '{"reserva": true}'::jsonb ELSE '{}'::jsonb END);
    RETURN v_caso;
  END IF;

  SELECT * INTO v_pedido FROM invoke.pedir_al_pool(p_estudio, v_ahora,
                                                   p_solo_abandonadas => est.modo_discado IN ('power', 'predictivo'));
  IF v_pedido.caso_id IS NULL THEN RETURN NULL; END IF;

  INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, datos)
  VALUES ('caso_asignado', p_estudio, v_pedido.caso_id, p_participante,
          jsonb_build_object('paso', 7, 'modo', est.modo_discado,
                             'poblacion', CASE WHEN v_pedido.fresco THEN 'fresco' ELSE 'reintento' END,
                             'sorteo', CASE WHEN v_pedido.sorteo_fresco THEN 'fresco' ELSE 'reintento' END));
  RETURN v_pedido.caso_id;
END $$;
ALTER FUNCTION invoke.asignar_caso(bigint, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── accesos ───────────────────────────
GRANT EXECUTE ON FUNCTION invoke.cuotas_pool_llenas_detalle(bigint), invoke.cuota_que_excluye(bigint, jsonb),
  invoke.consecuencias_desactivar_guia(bigint), invoke.liberar_reservas_guia(bigint, text) TO invoke_app;
