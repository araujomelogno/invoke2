-- 0023: C18a, reservas de casos para un encuestador: la reserva como hecho, su vencimiento y la
-- prioridad del asignador (R18.1 a R18.3 de
-- specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).
--
-- Hasta acá la «reserva» era la agenda personal: `caso_estado.agenda_participante`, que el
-- trigger llenaba al agendar con «Que la retome yo» y que se perdía al terminar la ventana.
-- Desde acá:
--   * reservar es el hecho `caso_reservado` (origen `agenda_propia` o `supervisor`), y liberar,
--     `reserva_liberada` (0022), con su motivo;
--   * la proyección guarda para quién (`reservado_para`), hasta cuándo es exclusiva
--     (`reserva_hasta`, el cierre del día de operación en que vence la ventana) y el origen;
--   * la exclusividad la hace cumplir la base: un caso reservado para Ana no se le asigna ni se
--     le disca a nadie más, por ningún camino (asignador, pacer, llamada a mano);
--   * `asignar_caso` da primero las reservas propias y después las agendas generales;
--   * una reserva vencida se libera con motivo `vencida` (lo hace el asignador antes de elegir y
--     el pacer cada 30 s) y el caso queda en el pool como agenda general vencida.
-- `agenda_participante` deja de usarse: queda siempre vacía (la 0004 la sigue escribiendo y el
-- envoltorio de abajo la borra). Las agendas personales que ya existían pasan a ser reservas.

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
  'caso_reservado'));

-- Un motivo más que los de R18.1: el encuestador que tenía el caso reservado lo vuelve a agendar
-- para cualquiera (sin «Que la retome yo»). Hoy eso ya dejaba la agenda como general.
CREATE OR REPLACE FUNCTION invoke.motivos_liberacion() RETURNS text[]
LANGUAGE sql IMMUTABLE AS $$
  SELECT ARRAY['vencida', 'encuestador_desactivado', 'encuestador_fuera_del_estudio', 'supervisor', 'caso_cerrado',
               'agenda_general']
$$;

-- ─────────────────────────── proyección ───────────────────────────
ALTER TABLE invoke.caso_estado
  ADD COLUMN reservado_para bigint REFERENCES invoke.participante,
  ADD COLUMN reserva_hasta  timestamptz,
  ADD COLUMN reserva_origen text CHECK (reserva_origen IN ('agenda_propia', 'supervisor')),
  ADD CONSTRAINT caso_estado_reserva_completa
    CHECK ((reservado_para IS NULL) = (reserva_hasta IS NULL) AND (reservado_para IS NULL) = (reserva_origen IS NULL));
CREATE INDEX caso_estado_reservado_idx ON invoke.caso_estado (reservado_para) WHERE reservado_para IS NOT NULL;
CREATE INDEX caso_estado_reserva_hasta_idx ON invoke.caso_estado (reserva_hasta) WHERE reservado_para IS NOT NULL;
COMMENT ON COLUMN invoke.caso_estado.agenda_participante IS
  'Sin uso desde la 0023: la reserva para un encuestador está en reservado_para. Queda siempre vacía.';

-- ─────────────────────────── el fin del día de operación ───────────────────────────
-- R18.2 y P-C18: la exclusividad termina al cierre del día de operación, que es el horario de
-- cierre del estudio: el final de su última franja, en su zona horaria (un estudio sin franjas
-- cierra a la medianoche). Devuelve el primer cierre que llega en `p_t` o después: si la ventana
-- vence pasado el cierre de ese día (o el supervisor reserva de noche), vale hasta el cierre
-- del día siguiente.
CREATE FUNCTION invoke.cierre_de_operacion(p_estudio bigint, p_t timestamptz) RETURNS timestamptz
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_tz     text;
  v_hora   time;
  v_dia    date;
  v_cierre timestamptz;
BEGIN
  SELECT zona_horaria INTO v_tz FROM invoke.estudio WHERE id = p_estudio;
  SELECT max(hasta) INTO v_hora FROM invoke.franja WHERE estudio_id = p_estudio;
  v_dia := (p_t AT TIME ZONE v_tz)::date;
  FOR i IN 1..2 LOOP
    v_cierre := CASE WHEN v_hora IS NULL THEN (v_dia + 1)::timestamp AT TIME ZONE v_tz
                     ELSE (v_dia + v_hora) AT TIME ZONE v_tz END;
    IF v_cierre >= p_t THEN RETURN v_cierre; END IF;
    v_dia := v_dia + 1;
  END LOOP;
  RETURN v_cierre;
END $$;

-- ─────────────────────────── validaciones ───────────────────────────
-- Reservar: un caso abierto, para un participante, con origen y fin de exclusividad. No se pisa
-- la reserva de otro: reasignar es liberar y volver a reservar (dos hechos). El supervisor solo
-- reserva para un usuario activo asignado al estudio, y no un caso que tiene abierto otro.
CREATE FUNCTION invoke.tg_evento_validar_reservado() RETURNS trigger LANGUAGE plpgsql AS $$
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
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_reservado() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_reservado BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'caso_reservado') EXECUTE FUNCTION invoke.tg_evento_validar_reservado();

-- Liberar: igual que en 0022, sobre la reserva nueva.
CREATE OR REPLACE FUNCTION invoke.tg_evento_validar_reserva() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.caso_id IS NULL OR NEW.participante_id IS NULL THEN
    RAISE EXCEPTION 'una liberación de reserva lleva caso y participante';
  END IF;
  IF NOT (NEW.datos ->> 'motivo' = ANY (invoke.motivos_liberacion())) THEN
    RAISE EXCEPTION 'motivo de liberación desconocido: %', NEW.datos ->> 'motivo';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM invoke.caso_estado
                 WHERE caso_id = NEW.caso_id AND reservado_para = NEW.participante_id) THEN
    RAISE EXCEPTION 'el caso % no está reservado para ese participante', NEW.caso_id;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_reserva() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- La exclusividad (R18.1, regla 3): un caso reservado no se le asigna, ni se le disca, ni se le
-- conecta a nadie que no sea para quien está reservado. Una llamada del pacer (sin participante)
-- tampoco: el pool ya no los toma, y esto lo asegura.
CREATE FUNCTION invoke.tg_evento_validar_exclusividad() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_para bigint;
BEGIN
  SELECT reservado_para INTO v_para FROM invoke.caso_estado WHERE caso_id = NEW.caso_id;
  IF v_para IS NOT NULL AND NEW.participante_id IS DISTINCT FROM v_para THEN
    RAISE EXCEPTION 'el caso % está reservado para otro encuestador', NEW.caso_id;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_exclusividad() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_exclusividad BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.caso_id IS NOT NULL AND NEW.tipo IN ('caso_asignado', 'llamada_originada', 'llamada_conectada'))
  EXECUTE FUNCTION invoke.tg_evento_validar_exclusividad();

-- ─────────────────────────── aplicar ───────────────────────────
ALTER FUNCTION invoke.aplicar_evento_caso(invoke.evento) RENAME TO aplicar_evento_caso_0022;

CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.aplicar_evento_caso_0022(e);
  IF e.tipo = 'caso_reservado' THEN
    UPDATE invoke.caso_estado
    SET reservado_para = e.participante_id, reserva_hasta = (e.datos ->> 'hasta')::timestamptz,
        reserva_origen = e.datos ->> 'origen'
    WHERE caso_id = e.caso_id;
  ELSIF e.tipo = 'reserva_liberada' THEN
    UPDATE invoke.caso_estado SET reservado_para = NULL, reserva_hasta = NULL, reserva_origen = NULL
    WHERE caso_id = e.caso_id AND reservado_para = e.participante_id;
  END IF;
  -- La 0004 sigue escribiendo la agenda personal; la reserva la reemplaza.
  UPDATE invoke.caso_estado SET agenda_participante = NULL
  WHERE caso_id = e.caso_id AND agenda_participante IS NOT NULL;
END $$;

DROP TRIGGER evento_aplicar_reserva ON invoke.evento;
CREATE TRIGGER evento_aplicar_reserva AFTER INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('reserva_liberada', 'caso_reservado'))
  EXECUTE FUNCTION invoke.tg_evento_aplicar_reserva();

CREATE OR REPLACE FUNCTION invoke.reconstruir_caso_estado(p_caso bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  e invoke.evento;
  c invoke.caso;
  v_activo boolean;
BEGIN
  SELECT * INTO c FROM invoke.caso WHERE id = p_caso;
  SELECT activo INTO v_activo FROM invoke.caso_estado WHERE caso_id = p_caso;
  DELETE FROM invoke.caso_estado WHERE caso_id = p_caso;
  INSERT INTO invoke.caso_estado (caso_id, estudio_id, guia_id, activo)
  VALUES (c.id, c.estudio_id, c.guia_id, COALESCE(v_activo, true));
  FOR e IN SELECT * FROM invoke.evento WHERE caso_id = p_caso AND tipo IN (
      'caso_asignado', 'caso_liberado', 'llamada_originada', 'llamada_conectada', 'llamada_descartada',
      'disposicion_telefono', 'disposicion_encuesta', 'reclasificacion_amd', 'reserva_liberada',
      'caso_reservado') ORDER BY id LOOP
    PERFORM invoke.aplicar_evento_caso(e);
  END LOOP;
END $$;
ALTER FUNCTION invoke.reconstruir_caso_estado(bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── consecuencias de una disposición ───────────────────────────
-- Después de aplicar una disposición (los disparadores AFTER van por nombre: este corre después
-- de `evento_aplicar`):
--   * agendar con «Que la retome yo» reserva el caso para quien lo agendó, hasta el cierre del
--     día de operación en que vence la ventana (R18.1, R18.2);
--   * agendar para cualquiera libera la reserva que tuviera (motivo `agenda_general`);
--   * un caso que se cierra no conserva la reserva (motivo `caso_cerrado`).
-- Un intento sin resultado (no contesta) no toca la reserva: sigue siendo de quien la tiene
-- hasta que vence.
CREATE FUNCTION invoke.tg_evento_reserva_consecuencias() RETURNS trigger LANGUAGE plpgsql AS $$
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
            jsonb_build_object('origen', 'agenda_propia',
                               'hasta', invoke.cierre_de_operacion(ce.estudio_id, ce.agenda_hasta),
                               'agenda_desde', ce.agenda_desde, 'agenda_hasta', ce.agenda_hasta,
                               'evento', NEW.id));
  ELSIF ce.reservado_para IS NOT NULL THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('reserva_liberada', ce.estudio_id, ce.caso_id, ce.reservado_para, NEW.autor,
            jsonb_build_object('motivo', 'agenda_general', 'evento', NEW.id));
  END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_reserva_consecuencias() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_reserva_consecuencias AFTER INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.caso_id IS NOT NULL AND NEW.tipo IN ('disposicion_telefono', 'disposicion_encuesta'))
  EXECUTE FUNCTION invoke.tg_evento_reserva_consecuencias();

-- ─────────────────────────── vencimiento ───────────────────────────
-- R18.2: libera las reservas cuya exclusividad ya terminó (de un estudio, o de todos con NULL) y
-- devuelve cuántas. Toma cada caso con SKIP LOCKED: dos que vencen a la vez no se pisan, y un
-- caso que otra transacción está tocando se libera en la vuelta siguiente.
CREATE FUNCTION invoke.vencer_reservas(p_estudio bigint) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
  n integer := 0;
  c record;
BEGIN
  FOR c IN SELECT ce.caso_id, ce.estudio_id, ce.reservado_para, ce.reserva_hasta
           FROM invoke.caso_estado ce
           WHERE ce.reservado_para IS NOT NULL AND ce.reserva_hasta <= clock_timestamp()
             AND (p_estudio IS NULL OR ce.estudio_id = p_estudio)
           ORDER BY ce.caso_id
           FOR UPDATE OF ce SKIP LOCKED
  LOOP
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('reserva_liberada', c.estudio_id, c.caso_id, c.reservado_para, 'sistema',
            jsonb_build_object('motivo', 'vencida', 'vencio_en', c.reserva_hasta));
    n := n + 1;
  END LOOP;
  RETURN n;
END $$;
ALTER FUNCTION invoke.vencer_reservas(bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── liberaciones de C19, sobre la reserva nueva ───────────────────────────
CREATE OR REPLACE FUNCTION invoke.liberar_reservas(p_participante bigint, p_estudio bigint, p_motivo text, p_autor text)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
  n integer := 0;
  c record;
BEGIN
  FOR c IN SELECT ce.caso_id, ce.estudio_id FROM invoke.caso_estado ce
           WHERE ce.reservado_para = p_participante
             AND (p_estudio IS NULL OR ce.estudio_id = p_estudio)
           ORDER BY ce.caso_id
  LOOP
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('reserva_liberada', c.estudio_id, c.caso_id, p_participante, p_autor,
            jsonb_build_object('motivo', p_motivo));
    n := n + 1;
  END LOOP;
  RETURN n;
END $$;
ALTER FUNCTION invoke.liberar_reservas(bigint, bigint, text, text) SECURITY DEFINER SET search_path = invoke, pg_temp;

CREATE OR REPLACE FUNCTION invoke.tg_estudio_cerrado() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p bigint;
BEGIN
  FOR p IN SELECT DISTINCT reservado_para FROM invoke.caso_estado
           WHERE estudio_id = NEW.id AND reservado_para IS NOT NULL
  LOOP
    PERFORM invoke.liberar_reservas(p, NEW.id, 'caso_cerrado', invoke.autor_o_sistema());
  END LOOP;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_estudio_cerrado() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R19.4: «para hoy» es una reserva cuya exclusividad termina, a más tardar, en el cierre de hoy.
CREATE OR REPLACE FUNCTION invoke.consecuencias_desactivar(p_uid text)
RETURNS TABLE (estado text, estudio_id bigint, estudio text, caso_id bigint, reservas integer, reservas_hoy integer)
LANGUAGE sql STABLE AS $$
  SELECT pe.estado, pe.estudio_id, e.nombre, pe.caso_id,
         (SELECT count(*)::int FROM invoke.caso_estado ce WHERE ce.reservado_para = p.id),
         (SELECT count(*)::int FROM invoke.caso_estado ce
          WHERE ce.reservado_para = p.id
            AND ce.reserva_hasta <= invoke.cierre_de_operacion(ce.estudio_id, clock_timestamp()))
  FROM invoke.usuario u
  LEFT JOIN invoke.participante p ON p.usuario_uid = u.uid
  LEFT JOIN invoke.participante_estado pe ON pe.participante_id = p.id
  LEFT JOIN invoke.estudio e ON e.id = pe.estudio_id
  WHERE u.uid = p_uid
$$;

-- ─────────────────────────── el pool no toma casos reservados ───────────────────────────
CREATE OR REPLACE FUNCTION invoke.pool_elegible(p_estudio bigint, p_ahora timestamptz)
RETURNS TABLE (caso_id bigint, guia_id bigint, prioridad integer, orden double precision,
               abandonada_previa boolean, fresco boolean)
LANGUAGE sql STABLE AS $$
  SELECT ce.caso_id, c.guia_id, g.prioridad, c.orden_aleatorio, ce.abandonada_previa, ce.intentos = 0
  FROM invoke.caso_estado ce
  JOIN invoke.caso c ON c.id = ce.caso_id
  JOIN invoke.guia g ON g.id = ce.guia_id AND g.activa
  WHERE ce.estudio_id = p_estudio
    AND ce.activo
    AND ce.asignado_a IS NULL
    AND ce.reservado_para IS NULL
    AND (ce.estado = 'pendiente' OR (ce.estado = 'agendado' AND ce.agenda_hasta < p_ahora))
    AND ce.disponible_desde <= p_ahora
    AND invoke.caso_tiene_telefono(c.id, false)
    AND NOT invoke.caso_excluido_por_cuota(ce.caso_id, (SELECT invoke.cuotas_pool_llenas(p_estudio)))
$$;

CREATE OR REPLACE FUNCTION invoke.tomar_del_pool(
  p_estudio bigint, p_ahora timestamptz, p_fresco boolean, p_cantidad integer,
  p_solo_abandonadas boolean DEFAULT false, p_excluir_abandonadas boolean DEFAULT false,
  p_pacer boolean DEFAULT false
) RETURNS SETOF bigint LANGUAGE plpgsql AS $$
DECLARE
  v_llenas jsonb   := invoke.cuotas_pool_llenas(p_estudio);
  v_n      integer := 0;
  g        record;
  r        record;
BEGIN
  FOR g IN SELECT id FROM invoke.guia WHERE estudio_id = p_estudio AND activa ORDER BY prioridad DESC, id LOOP
    FOR r IN
      SELECT ce.caso_id
      FROM invoke.caso c
      JOIN invoke.caso_estado ce ON ce.caso_id = c.id
      WHERE c.estudio_id = p_estudio AND c.guia_id = g.id
        AND ce.activo AND ce.asignado_a IS NULL AND ce.reservado_para IS NULL
        AND (ce.estado = 'pendiente' OR (ce.estado = 'agendado' AND ce.agenda_hasta < p_ahora))
        AND ce.disponible_desde <= p_ahora
        AND (ce.intentos = 0) = p_fresco
        AND (NOT p_solo_abandonadas OR ce.abandonada_previa)
        AND (NOT p_excluir_abandonadas OR NOT ce.abandonada_previa)
        AND invoke.caso_tiene_telefono(c.id, p_pacer)
        AND NOT invoke.caso_excluido_por_cuota(ce.caso_id, v_llenas)
      ORDER BY c.orden_aleatorio
      LIMIT p_cantidad - v_n
      FOR UPDATE OF ce SKIP LOCKED
    LOOP
      RETURN NEXT r.caso_id;
      v_n := v_n + 1;
    END LOOP;
    EXIT WHEN v_n >= p_cantidad;
  END LOOP;
END $$;
ALTER FUNCTION invoke.tomar_del_pool(bigint, timestamptz, boolean, integer, boolean, boolean, boolean)
  SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── el asignador (R18.3) ───────────────────────────
-- Orden: (1) reservas mías dentro de la ventana; (2) reservas mías fuera de la ventana, mientras
-- dure la exclusividad (una ventana que ya pasó, o una reserva del supervisor, que no espera
-- ventana ni reintento); (3) agendas generales dentro de ±30 minutos; (4) agendas generales
-- dentro de su ventana; (5) pool, donde están también las agendas generales vencidas.
-- Una reserva mía cuya ventana todavía no empezó no llega antes de tiempo (como hasta acá: no
-- hay forma de adelantar agendas). `ignorar_agendados` saltea las agendas generales, no las
-- reservas. Igual que la 0012 en lo demás; la 0010 y la 0012 no se editan.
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

  -- Las reservas vencidas de este estudio se liberan antes de elegir (R18.2).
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
    AND (ce.reserva_origen = 'supervisor'
         OR (ce.disponible_desde <= v_ahora AND (ce.agenda_desde IS NULL OR ce.agenda_desde <= v_ahora)))
  ORDER BY 2, ce.agenda_desde NULLS LAST, ce.caso_id
  LIMIT 1
  FOR UPDATE OF ce SKIP LOCKED;
  IF v_caso IS NOT NULL THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, datos)
    VALUES ('caso_asignado', p_estudio, v_caso, p_participante,
            jsonb_build_object('paso', v_paso, 'modo', est.modo_discado, 'reserva', true));
    RETURN v_caso;
  END IF;

  -- Pasos 3 y 4: las agendas generales.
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

  -- Paso 5, el pool, como en la 0012.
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

-- ─────────────────────────── las agendas personales que ya existían ───────────────────────────
-- R18.1: cada agenda personal de un caso abierto pasa a ser una reserva `agenda_propia`, con el
-- fin de exclusividad de la regla nueva. Las de un usuario que ya estaba desactivado (antes de la
-- 0022 no se liberaban) se reservan y se liberan enseguida con su motivo: queda el hecho.
-- Después, ninguna proyección conserva `agenda_participante`.
DO $$
DECLARE
  c record;
  n integer := 0;
  v_lib integer := 0;
BEGIN
  FOR c IN SELECT ce.caso_id, ce.estudio_id, ce.agenda_participante, ce.agenda_desde, ce.agenda_hasta
           FROM invoke.caso_estado ce
           WHERE ce.agenda_participante IS NOT NULL AND ce.estado <> 'cerrado'
           ORDER BY ce.caso_id
  LOOP
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('caso_reservado', c.estudio_id, c.caso_id, c.agenda_participante, 'migracion-0023',
            jsonb_build_object('origen', 'agenda_propia',
                               'hasta', invoke.cierre_de_operacion(c.estudio_id, COALESCE(c.agenda_hasta, clock_timestamp())),
                               'agenda_desde', c.agenda_desde, 'agenda_hasta', c.agenda_hasta,
                               'migrada', true));
    n := n + 1;
  END LOOP;
  FOR c IN SELECT DISTINCT ce.reservado_para AS pid FROM invoke.caso_estado ce
           JOIN invoke.participante p ON p.id = ce.reservado_para
           JOIN invoke.usuario u ON u.uid = p.usuario_uid
           WHERE NOT u.activo
  LOOP
    v_lib := v_lib + invoke.liberar_reservas(c.pid, NULL, 'encuestador_desactivado', 'migracion-0023');
  END LOOP;
  UPDATE invoke.caso_estado SET agenda_participante = NULL WHERE agenda_participante IS NOT NULL;
  RAISE NOTICE '0023: % agendas personales pasaron a reservas; % eran de usuarios desactivados y se liberaron', n, v_lib;
END $$;

-- El pacer vence las reservas de todos los estudios cada 30 s (services/pacer).
GRANT EXECUTE ON FUNCTION invoke.vencer_reservas(bigint) TO invoke_app;
-- La advertencia de desactivar (R19.4) cuenta las reservas que vencen hoy.
GRANT EXECUTE ON FUNCTION invoke.cierre_de_operacion(bigint, timestamptz) TO invoke_app;
