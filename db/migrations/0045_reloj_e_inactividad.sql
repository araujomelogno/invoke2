-- C94 y C99: el reloj compartido y la inactividad
-- (specs/INVOKE 2 — C91 a C99 editor, exportación, suplentes e inactividad.md, «El reloj compartido»).
--
-- Duración neta (C94) e inactividad (C99) son la misma medición vista de los dos lados, así que se define
-- una sola vez, acá:
--
-- * La señal ya existe: cada 30 s el puesto manda `sin_interaccion_s` (C16). La sala ahora la pasa por
--   invoke.registrar_latido, que además de guardar el latido detecta el tramo inactivo y lo escribe como
--   hecho: dos eventos por tramo (`inactividad_iniciada`, fechada en la última interacción, e
--   `inactividad_terminada`), no uno por latido.
-- * Las invariantes viven en la base (regla 3): un tramo abierto por participante, solo con un caso
--   asignado y sin llamada activa (evento_validar_inactividad). Lo que cierra el tramo sin que vuelva la
--   interacción —el caso se suelta, entra una llamada, termina la sesión— lo cierra un disparador
--   (evento_inactividad_cierre): ningún camino de Python se lo puede olvidar.
-- * R99.4 a R99.6: la pausa automática (estado_participante con motivo «inactividad» y el estado al que se
--   vuelve) y su vuelta atrás con la primera interacción, solo la automática (_deshacer_pausa_automatica).
-- * El reloj: invoke.reloj_tramos (sesión, asignado e inactivo, en pedazos) e invoke.reloj_caso (por caso y
--   encuestador: asignado = neta + inactivo, en enteros y por construcción). Son consultas sobre eventos
--   (regla 2): no leen participante_estado ni caso_estado.
-- * sesiones_vencidas (C16): una sesión que vence por inactividad con un tramo abierto se cierra a la hora
--   del último latido, no a la de la última interacción (decisión del coordinador, opción B de la revisión).
-- * Lo que ve la supervisión (R99.7 a R99.10): la inactividad de hoy en la card de la sala
--   (inactividad_del_dia), y por día, encuestador y estudio para los tableros y el informe
--   (inactividad_por_dia, informe_inactividad), sobre el mismo reloj.
--
-- `lock_timeout`: CREATE TRIGGER sobre invoke.evento toma SHARE ROW EXCLUSIVE, que frena los INSERT de la
-- sala hasta el commit. Si no lo consigue en 5 s la migración falla entera y se vuelve a correr.

SET LOCAL lock_timeout = '5s';

-- ─────────────────────────── la proyección del tramo abierto ───────────────────────────

-- El cuerpo de 0004 más las dos ramas de inactividad. sesion_iniciada y sesion_finalizada no tocan el tramo:
-- lo cierra evento_inactividad_cierre, que necesita verlo después de la sesion_finalizada.
CREATE OR REPLACE FUNCTION invoke.aplicar_evento_participante(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  v_estado text;
BEGIN
  INSERT INTO invoke.participante_estado (participante_id) VALUES (e.participante_id)
  ON CONFLICT DO NOTHING;

  CASE e.tipo
  WHEN 'sesion_iniciada' THEN
    UPDATE invoke.participante_estado
    SET estado = 'pausa', estudio_id = e.estudio_id, sesion_id = (e.datos ->> 'sesion_id')::uuid,
        desde = e.ocurrido_en, caso_id = NULL, llamada_id = NULL
    WHERE participante_id = e.participante_id;
  WHEN 'sesion_finalizada' THEN
    UPDATE invoke.participante_estado
    SET estado = 'desconectado', estudio_id = NULL, sesion_id = NULL, desde = e.ocurrido_en,
        caso_id = NULL, llamada_id = NULL, canal_audio = NULL
    WHERE participante_id = e.participante_id;
  WHEN 'estado_participante' THEN
    v_estado := e.datos ->> 'estado';
    UPDATE invoke.participante_estado
    SET estado = v_estado, desde = e.ocurrido_en
    WHERE participante_id = e.participante_id AND estado IS DISTINCT FROM v_estado;
  WHEN 'audio_conectado' THEN
    UPDATE invoke.participante_estado SET canal_audio = e.datos ->> 'canal'
    WHERE participante_id = e.participante_id;
  WHEN 'audio_desconectado' THEN
    UPDATE invoke.participante_estado SET canal_audio = NULL
    WHERE participante_id = e.participante_id;
  WHEN 'caso_asignado' THEN
    UPDATE invoke.participante_estado
    SET caso_id = e.caso_id, estado = 'preview', desde = e.ocurrido_en
    WHERE participante_id = e.participante_id;
  WHEN 'llamada_conectada' THEN
    UPDATE invoke.participante_estado
    SET caso_id = COALESCE(e.caso_id, caso_id), llamada_id = e.llamada_id,
        estado = 'en_llamada', desde = e.ocurrido_en
    WHERE participante_id = e.participante_id;
  WHEN 'llamada_originada' THEN
    UPDATE invoke.participante_estado SET llamada_id = e.llamada_id
    WHERE participante_id = e.participante_id;
  WHEN 'llamada_finalizada' THEN
    UPDATE invoke.participante_estado
    SET llamada_id = NULL,
        estado = CASE WHEN estado IN ('en_llamada', 'preview') THEN 'clasificando' ELSE estado END,
        desde = CASE WHEN estado IN ('en_llamada', 'preview') THEN e.ocurrido_en ELSE desde END
    WHERE participante_id = e.participante_id AND llamada_id = e.llamada_id;
  WHEN 'caso_liberado' THEN
    UPDATE invoke.participante_estado SET caso_id = NULL
    WHERE participante_id = e.participante_id AND caso_id = e.caso_id;
  -- C99: el tramo inactivo abierto. No cambia el estado: la pausa automática es su propio evento.
  WHEN 'inactividad_iniciada' THEN
    UPDATE invoke.participante_estado SET inactivo_desde = e.ocurrido_en, inactivo_caso = e.caso_id
    WHERE participante_id = e.participante_id;
  WHEN 'inactividad_terminada' THEN
    UPDATE invoke.participante_estado SET inactivo_desde = NULL, inactivo_caso = NULL
    WHERE participante_id = e.participante_id;
  ELSE NULL;
  END CASE;

  UPDATE invoke.participante_estado SET ultimo_evento = e.id WHERE participante_id = e.participante_id;
END $$;

-- El cuerpo de 0036 (lista negra, aviso a la sala, SECURITY DEFINER) más los dos tipos de inactividad en la
-- lista de participante.
CREATE OR REPLACE FUNCTION invoke.tg_evento_aplicar() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.caso_id IS NOT NULL AND NEW.tipo IN (
       'caso_asignado', 'caso_liberado', 'llamada_originada', 'llamada_conectada', 'llamada_descartada',
       'disposicion_telefono', 'disposicion_encuesta', 'reclasificacion_amd') THEN
    PERFORM invoke.aplicar_evento_caso(NEW);
  END IF;

  IF NEW.participante_id IS NOT NULL AND NEW.tipo IN (
       'sesion_iniciada', 'sesion_finalizada', 'estado_participante', 'audio_conectado',
       'audio_desconectado', 'caso_asignado', 'llamada_conectada', 'llamada_originada',
       'llamada_finalizada', 'caso_liberado', 'inactividad_iniciada', 'inactividad_terminada') THEN
    PERFORM invoke.aplicar_evento_participante(NEW);
  END IF;

  -- Si la disposición de encuesta cierra el caso, el participante queda libre de él.
  IF NEW.tipo IN ('disposicion_encuesta', 'disposicion_telefono') AND NEW.caso_id IS NOT NULL THEN
    UPDATE invoke.participante_estado pe SET caso_id = NULL
    FROM invoke.caso_estado ce
    WHERE ce.caso_id = NEW.caso_id AND pe.caso_id = NEW.caso_id AND ce.asignado_a IS NULL;
  END IF;

  -- Lista negra transversal: la 5 «No volver a llamar», la validación y la baja (C77).
  IF NEW.tipo IN ('disposicion_telefono', 'lista_negra_validada', 'lista_negra_baja') THEN
    PERFORM invoke.aplicar_lista_negra(NEW);
  END IF;

  PERFORM pg_notify('invoke_eventos', json_build_object(
    'id', NEW.id, 'tipo', NEW.tipo, 'estudio_id', NEW.estudio_id, 'caso_id', NEW.caso_id,
    'participante_id', NEW.participante_id, 'llamada_id', NEW.llamada_id)::text);
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_aplicar() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── las invariantes del tramo (regla 3) ───────────────────────────

-- Corre después de evento_validar (los BEFORE van por nombre): estudio_id ya viene del caso y el caso ya está
-- tomado FOR UPDATE. Acá se toma el participante, en el mismo orden que la API (caso → participante).
CREATE FUNCTION invoke.tg_evento_validar_inactividad() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  pe invoke.participante_estado;
BEGIN
  IF NEW.caso_id IS NULL OR NEW.participante_id IS NULL THEN
    RAISE EXCEPTION '% requiere caso y participante', NEW.tipo;
  END IF;
  SELECT * INTO pe FROM invoke.participante_estado WHERE participante_id = NEW.participante_id FOR UPDATE;
  IF NEW.tipo = 'inactividad_iniciada' THEN
    IF pe.inactivo_desde IS NOT NULL THEN
      RAISE EXCEPTION 'el participante % ya tiene un tramo inactivo abierto: son dos eventos por tramo', NEW.participante_id;
    END IF;
    IF pe.estado IS NULL OR pe.estado = 'desconectado' OR pe.caso_id IS DISTINCT FROM NEW.caso_id THEN
      RAISE EXCEPTION 'sin caso asignado no hay inactividad';
    END IF;
    IF pe.llamada_id IS NOT NULL OR pe.estado = 'en_llamada' THEN
      RAISE EXCEPTION 'en llamada no hay inactividad';
    END IF;
  ELSE
    IF pe.inactivo_desde IS NULL OR pe.inactivo_caso IS DISTINCT FROM NEW.caso_id THEN
      RAISE EXCEPTION 'inactividad_terminada sin un tramo abierto de ese caso';
    END IF;
    IF NEW.ocurrido_en < pe.inactivo_desde THEN
      RAISE EXCEPTION 'el tramo no puede terminar antes de empezar';
    END IF;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_inactividad() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_inactividad BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('inactividad_iniciada', 'inactividad_terminada'))
  EXECUTE FUNCTION invoke.tg_evento_validar_inactividad();

-- ─────────────────────────── la pausa automática y su vuelta (R99.4 a R99.6) ───────────────────────────

-- R99.6: la primera interacción saca de la pausa automática y devuelve al estado que tenía. Solo la
-- automática: el último estado_participante del participante tiene que ser esa pausa (motivo
-- «inactividad»), escrita en la sesión actual, y el puesto tiene que seguir en pausa. Una pausa que pidió
-- él, la de «no_atendio» o la de una sesión nueva no se tocan. Si el caso ya no está (se soltó mientras
-- tanto), vuelve a «disponible»: dejarlo en pausa sin que lo sepa es lo que R99.6 quiere evitar. Devuelve
-- el estado al que volvió, o NULL.
CREATE FUNCTION invoke._deshacer_pausa_automatica(p_participante bigint, p_en timestamptz) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  pe      invoke.participante_estado;
  ult     invoke.evento;
  v_vuelta text;
BEGIN
  SELECT * INTO pe FROM invoke.participante_estado WHERE participante_id = p_participante;
  IF pe.estado IS DISTINCT FROM 'pausa' THEN
    RETURN NULL;
  END IF;
  SELECT * INTO ult FROM invoke.evento
   WHERE participante_id = p_participante AND tipo = 'estado_participante' ORDER BY id DESC LIMIT 1;
  IF ult.datos ->> 'motivo' IS DISTINCT FROM 'inactividad' THEN
    RETURN NULL;
  END IF;
  -- Solo la de esta sesión: la pausa con que arranca una sesión nueva (sesion_iniciada) no es automática,
  -- aunque la anterior haya terminado en la automática.
  IF EXISTS (SELECT 1 FROM invoke.evento s WHERE s.participante_id = p_participante
               AND s.tipo = 'sesion_iniciada' AND s.id > ult.id) THEN
    RETURN NULL;
  END IF;
  v_vuelta := COALESCE(ult.datos ->> 'estado_previo', 'disponible');
  IF v_vuelta NOT IN ('disponible', 'preview', 'clasificando')
     OR (v_vuelta IN ('preview', 'clasificando') AND pe.caso_id IS NULL) THEN
    v_vuelta := 'disponible';
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, participante_id, autor, ocurrido_en, datos)
  VALUES ('estado_participante', pe.estudio_id, p_participante, 'sistema', GREATEST(p_en, ult.ocurrido_en),
          jsonb_build_object('estado', v_vuelta, 'motivo', 'fin_inactividad'));
  RETURN v_vuelta;
END $$;
ALTER FUNCTION invoke._deshacer_pausa_automatica(bigint, timestamptz) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── el latido detecta el tramo ───────────────────────────

-- La sala llama esto con cada latido del puesto ({tipo:'latido', sin_interaccion_s}). Hace lo de C16 (guardar
-- el latido; la última interacción no retrocede) y además:
--   * con un tramo abierto, si hubo una interacción nueva: inactividad_terminada en esa interacción, y la
--     pausa automática se deshace (R99.6);
--   * sin tramo, con un caso asignado, sin llamada activa, en una sesión que no es de escucha: si la última
--     actividad quedó más atrás que la tolerancia del estudio, inactividad_iniciada fechada en esa
--     actividad (la tolerancia decide cuándo se avisa, no desde cuándo se cuenta) y la pausa automática con
--     motivo «inactividad» y el estado al que se vuelve (R99.3, R99.4). El caso no se toca (R99.5).
-- La actividad es GREATEST(última interacción, último cambio de estado del puesto, fin de su última llamada),
-- como en el cierre de C16 (DI-71): el tramo no empieza antes de que el caso fuera suyo o de que terminara la
-- llamada (en llamada no hay inactividad, criterio 3).
-- «Interacción nueva» pide 5 s más que la anterior: el navegador manda segundos redondeados y la sala resta
-- de su propio reloj, así que un puesto quieto corre la última interacción unos milisegundos por latido.
-- Candados en el orden de la API: caso_estado → participante_estado → latido (al final, como el
-- tg_evento_latido de iniciar_sesion). Devuelve el evento que escribió, o NULL.
CREATE FUNCTION invoke.registrar_latido(p_participante bigint, p_sin_interaccion_s double precision) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  v_ahora  timestamptz := clock_timestamp();
  v_s      double precision := GREATEST(0, LEAST(COALESCE(p_sin_interaccion_s, 0), 86400));
  l        invoke.latido;
  pe       invoke.participante_estado;
  v_int    timestamptz;
  v_nueva  boolean;
  v_caso   bigint;
  v_tol    integer;
  v_inicio timestamptz;
  v_res    text;
BEGIN
  SELECT * INTO l FROM invoke.latido WHERE participante_id = p_participante;
  v_int := GREATEST(l.interaccion_en, v_ahora - make_interval(secs => v_s));
  v_nueva := l.interaccion_en IS NULL OR v_int > l.interaccion_en + interval '5 seconds';
  SELECT * INTO pe FROM invoke.participante_estado WHERE participante_id = p_participante;
  IF FOUND AND pe.estado <> 'desconectado' AND NOT COALESCE(l.escucha, false) THEN
    v_caso := COALESCE(pe.inactivo_caso, pe.caso_id);
    IF v_caso IS NOT NULL THEN
      PERFORM 1 FROM invoke.caso_estado WHERE caso_id = v_caso FOR UPDATE;
    END IF;
    SELECT * INTO pe FROM invoke.participante_estado WHERE participante_id = p_participante FOR UPDATE;
    IF pe.inactivo_desde IS NOT NULL THEN
      IF v_nueva AND v_int > pe.inactivo_desde THEN
        INSERT INTO invoke.evento (tipo, caso_id, participante_id, autor, ocurrido_en, datos)
        VALUES ('inactividad_terminada', pe.inactivo_caso, p_participante, 'sistema', v_int,
                jsonb_build_object('motivo', 'interaccion'));
        v_res := 'inactividad_terminada';
      END IF;
    ELSIF pe.caso_id IS NOT NULL AND pe.llamada_id IS NULL AND pe.estado <> 'en_llamada'
          AND EXISTS (SELECT 1 FROM invoke.caso_estado ce WHERE ce.caso_id = pe.caso_id AND ce.asignado_a = p_participante) THEN
      SELECT tolerancia_inactividad_min INTO v_tol FROM invoke.estudio
       WHERE id = (SELECT estudio_id FROM invoke.caso WHERE id = pe.caso_id);
      -- Ni antes del fin de su última llamada: en la pausa «no_atendio» del pacer (C16) la llamada sigue y
      -- su llamada_finalizada no mueve pe.desde (la pausa no cambia de estado).
      v_inicio := GREATEST(v_int, pe.desde,
                           (SELECT f.ocurrido_en FROM invoke.evento f
                            WHERE f.participante_id = p_participante AND f.tipo = 'llamada_finalizada'
                            ORDER BY f.ocurrido_en DESC LIMIT 1));
      IF v_inicio < v_ahora - make_interval(mins => v_tol) THEN
        INSERT INTO invoke.evento (tipo, caso_id, participante_id, autor, ocurrido_en, datos)
        VALUES ('inactividad_iniciada', pe.caso_id, p_participante, 'sistema', v_inicio,
                jsonb_build_object('tolerancia_min', v_tol, 'detectado_en', v_ahora, 'estado_previo', pe.estado));
        v_res := 'inactividad_iniciada';
        -- R99.4: a pausa, con motivo. Fechada en el inicio del tramo, para que el cierre de C16 por
        -- inactividad siga contando desde la última actividad. Si ya estaba en pausa (la pidió él, o la de
        -- no_atendio) no se escribe otra: esa no es automática y no se deshace sola.
        IF pe.estado <> 'pausa' THEN
          INSERT INTO invoke.evento (tipo, estudio_id, participante_id, autor, ocurrido_en, datos)
          VALUES ('estado_participante', pe.estudio_id, p_participante, 'sistema', v_inicio,
                  jsonb_build_object('estado', 'pausa', 'motivo', 'inactividad', 'estado_previo', pe.estado,
                                     'tolerancia_min', v_tol, 'caso_id', pe.caso_id));
        END IF;
      END IF;
    END IF;
    -- R99.6: la primera interacción después de la pausa automática la deshace, haya o no un tramo abierto
    -- (el tramo pudo cerrarse antes, por ejemplo con una llamada).
    IF v_nueva AND v_res IS DISTINCT FROM 'inactividad_iniciada' THEN
      PERFORM invoke._deshacer_pausa_automatica(p_participante, v_int);
    END IF;
  END IF;
  INSERT INTO invoke.latido (participante_id, visto_en, interaccion_en)
  VALUES (p_participante, v_ahora, v_ahora - make_interval(secs => v_s))
  ON CONFLICT (participante_id) DO UPDATE
    SET visto_en = EXCLUDED.visto_en,
        interaccion_en = GREATEST(invoke.latido.interaccion_en, EXCLUDED.interaccion_en);
  RETURN v_res;
END $$;
ALTER FUNCTION invoke.registrar_latido(bigint, double precision) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── lo que cierra el tramo sin interacción ───────────────────────────

-- Después de evento_aplicar (los AFTER van por nombre): la proyección ya está al día. Si el participante ya no
-- tiene el caso del tramo (se soltó, se cerró, se lo llevó otro), si entró una llamada o si terminó la sesión,
-- el tramo se cierra a la hora del evento. Si el puesto dejó de latir (el último latido tiene más de un minuto,
-- dos latidos perdidos), a la del último latido: el puesto que se fue dejó de estar inactivo cuando dejó de
-- latir (criterio 8). Un puesto vivo late cada 30 s; usar su último latido le restaría hasta 30 s de
-- inactividad real a cada tramo. El cierre por vencimiento ya fecha sus eventos en la hora del cierre
-- (sesiones.cerrar con ocurrido_en).
-- La pausa automática se deshace acá solo si el evento lo escribió el propio encuestador (Llamar, Devolver,
-- Clasificar: su participante y sin autor): su acción le ganó al latido y no tiene que quedar en pausa. Un
-- evento ajeno (el supervisor, el sistema, el pacer) cierra el tramo pero no lo saca de la pausa: lo saca su
-- primera interacción (R99.6), que el latido detecta aunque el tramo ya esté cerrado. Si no, un puesto quieto
-- pasaría a «disponible» para el pacer y correría el cierre de C16.
CREATE FUNCTION invoke.tg_evento_inactividad_cierre() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  pe     invoke.participante_estado;
  v_fin  timestamptz;
BEGIN
  FOR pe IN SELECT * FROM invoke.participante_estado x
            WHERE x.inactivo_desde IS NOT NULL
              AND (x.participante_id = NEW.participante_id OR x.inactivo_caso = NEW.caso_id)
            ORDER BY x.participante_id FOR UPDATE LOOP
    IF pe.estado = 'desconectado' OR pe.caso_id IS DISTINCT FROM pe.inactivo_caso
       OR pe.llamada_id IS NOT NULL OR pe.estado = 'en_llamada'
       OR NOT EXISTS (SELECT 1 FROM invoke.caso_estado ce WHERE ce.caso_id = pe.inactivo_caso
                        AND ce.asignado_a = pe.participante_id) THEN
      SELECT GREATEST(pe.inactivo_desde,
                      CASE WHEN l.visto_en < NEW.ocurrido_en - interval '60 seconds' THEN l.visto_en
                           ELSE NEW.ocurrido_en END) INTO v_fin
      FROM (SELECT 1) x LEFT JOIN invoke.latido l ON l.participante_id = pe.participante_id;
      INSERT INTO invoke.evento (tipo, caso_id, participante_id, autor, ocurrido_en, datos)
      VALUES ('inactividad_terminada', pe.inactivo_caso, pe.participante_id, 'sistema', v_fin,
              jsonb_build_object('motivo', NEW.tipo, 'evento_id', NEW.id));
      IF pe.estado <> 'desconectado' AND NEW.participante_id = pe.participante_id AND NEW.autor IS NULL THEN
        PERFORM invoke._deshacer_pausa_automatica(pe.participante_id, v_fin);
      END IF;
    END IF;
  END LOOP;
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_inactividad_cierre() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_inactividad_cierre AFTER INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('caso_asignado', 'caso_liberado', 'caso_cerrado', 'llamada_originada',
                                  'llamada_conectada', 'llamada_descartada', 'disposicion_telefono',
                                  'disposicion_encuesta', 'sesion_finalizada'))
  EXECUTE FUNCTION invoke.tg_evento_inactividad_cierre();

-- ─────────────────────────── C16 con un tramo abierto ───────────────────────────

-- El cuerpo de 0020 con un cambio: una sesión que vence por inactividad con un tramo inactivo abierto se cierra
-- a la hora del último latido, no a la de la última actividad. Con la regla de C16 tal cual, el encuestador que
-- se fue con un caso quedaría con logueado = asignado = inactivo ≈ 0, que es justo el tramo largo que R99.10
-- quiere mostrar. Sin tramo abierto (sin caso, o en pausa sin caso), C16 queda igual.
CREATE OR REPLACE FUNCTION invoke.sesiones_vencidas(p_sin_latido interval, p_inactividad interval)
RETURNS TABLE (participante_id bigint, motivo text, cerrada_en timestamptz)
LANGUAGE sql STABLE AS $$
  SELECT x.participante_id,
         CASE WHEN x.visto < clock_timestamp() - p_sin_latido THEN 'sin_latido' ELSE 'inactividad' END,
         CASE WHEN x.visto < clock_timestamp() - p_sin_latido THEN x.visto
              WHEN x.inactivo_desde IS NOT NULL THEN GREATEST(x.visto, x.actividad)
              ELSE x.actividad END
  FROM (
    SELECT pe.participante_id, pe.estado, pe.llamada_id, pe.inactivo_desde, COALESCE(l.escucha, false) AS escucha,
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

-- ─────────────────────────── el reloj compartido ───────────────────────────

-- Los pedazos de tiempo de cada encuestador en [p_desde, p_hasta), de tres clases:
--   * 'sesion': [sesion_iniciada, su sesion_finalizada, o la sesión siguiente del participante, o p_hasta).
--     Las sesiones de escucha de la consola no cuentan.
--   * 'asignado': el caso es suyo. Empieza con una toma (caso_asignado, o llamada_conectada con participante:
--     power y predictivo no escriben caso_asignado) y termina con lo que suelta el caso en la proyección
--     (caso_liberado, caso_cerrado, llamada_descartada, una disposicion_telefono que no habilita la encuesta,
--     una disposicion_encuesta que cierra, agenda o reabre, en la versión del diccionario del estudio) o con
--     la toma de otro. Se interseca con sus sesiones en el estudio del caso: el fin de la sesión también lo
--     suelta, y la vuelta con el caso en llamada empieza otro pedazo. La escucha no es toma ni suelta
--     (R94.5): sus eventos no tienen caso.
--   * 'inactivo': inactividad_iniciada con la primera inactividad_terminada siguiente del participante (o
--     p_hasta), recortada a los pedazos asignados del mismo caso y participante.
-- tramo_id: el id de la sesion_iniciada, del primer evento de la toma o de la inactividad_iniciada; un tramo
-- partido (por la sesión, por el período o por la medianoche de un informe) se cuenta una vez con él.
-- abierto: el tramo no tiene evento de cierre antes de p_hasta.
-- p_hasta no pasa de ahora (lim): lo abierto corre hasta ahora aunque el período termine en el futuro (el
-- tablero de «hoy» pide hasta las 00:00 de mañana), si no un caso tomado contaría como trabajado hasta el
-- fin del período.
CREATE FUNCTION invoke.reloj_tramos(p_estudios bigint[], p_desde timestamptz, p_hasta timestamptz,
                                    p_participante bigint DEFAULT NULL)
RETURNS TABLE (clase text, tramo_id bigint, estudio_id bigint, caso_id bigint, participante_id bigint,
               desde timestamptz, hasta timestamptz, abierto boolean)
LANGUAGE sql STABLE AS $$
  WITH lim AS (SELECT LEAST(p_hasta, clock_timestamp()) AS h),
  m AS (             -- toma (dueño = participante) o suelta (dueño NULL), por caso
    SELECT e.id, e.caso_id, e.estudio_id, e.ocurrido_en,
           CASE WHEN e.tipo IN ('caso_asignado', 'llamada_conectada') THEN e.participante_id END AS dueno
    FROM invoke.evento e
    JOIN invoke.estudio est ON est.id = e.estudio_id
    LEFT JOIN invoke.disposicion_telefono dt ON e.tipo = 'disposicion_telefono'
         AND dt.version_diccionario = est.version_diccionario AND dt.codigo = (e.datos ->> 'codigo')::smallint
    LEFT JOIN invoke.disposicion_encuesta de ON e.tipo = 'disposicion_encuesta'
         AND de.version_diccionario = est.version_diccionario AND de.codigo = (e.datos ->> 'codigo')::smallint
    WHERE e.caso_id IS NOT NULL AND e.ocurrido_en < (SELECT h FROM lim)
      AND (p_estudios IS NULL OR e.estudio_id = ANY (p_estudios))
      -- Con un participante, solo los casos que tomó alguna vez (evento_participante_idx); de esos hacen falta
      -- todos los eventos, porque el tramo termina también cuando lo toma otro.
      AND (p_participante IS NULL OR e.caso_id IN (
            SELECT x.caso_id FROM invoke.evento x
            WHERE x.participante_id = p_participante AND x.caso_id IS NOT NULL
              AND x.tipo IN ('caso_asignado', 'llamada_conectada') AND x.ocurrido_en < (SELECT h FROM lim)))
      AND ((e.tipo IN ('caso_asignado', 'llamada_conectada') AND e.participante_id IS NOT NULL)
        OR e.tipo IN ('caso_liberado', 'caso_cerrado', 'llamada_descartada')
        OR (e.tipo = 'disposicion_telefono' AND dt.estado IS DISTINCT FROM 'habilita_encuesta')
        OR (e.tipo = 'disposicion_encuesta' AND de.efecto_caso IN ('cerrar', 'agendar', 'reabrir')))
  ), c AS (
    SELECT m.*, (m.dueno IS DISTINCT FROM lag(m.dueno) OVER (PARTITION BY m.caso_id ORDER BY m.id))::int AS cambia
    FROM m
  ), i AS (
    SELECT c.*, sum(c.cambia) OVER (PARTITION BY c.caso_id ORDER BY c.id) AS isla FROM c
  ), islas AS (
    SELECT i.caso_id, i.isla, min(i.estudio_id) AS estudio_id, min(i.dueno) AS dueno, min(i.id) AS primero,
           (array_agg(i.ocurrido_en ORDER BY i.id))[1] AS desde
    FROM i GROUP BY i.caso_id, i.isla
  ), tramos AS (
    SELECT x.estudio_id, x.caso_id, x.dueno, x.primero, x.desde,
           lead(x.desde) OVER (PARTITION BY x.caso_id ORDER BY x.isla) AS fin
    FROM islas x
  ), ses AS (
    SELECT s.id, s.participante_id, s.estudio_id, s.ocurrido_en AS inicio, COALESCE(f.ocurrido_en, n.ocurrido_en) AS fin
    FROM invoke.evento s
    LEFT JOIN LATERAL (SELECT f.ocurrido_en FROM invoke.evento f
                       WHERE f.participante_id = s.participante_id AND f.tipo = 'sesion_finalizada'
                         AND f.id > s.id AND f.datos ->> 'sesion_id' = s.datos ->> 'sesion_id'
                       ORDER BY f.id LIMIT 1) f ON true
    LEFT JOIN LATERAL (SELECT n.ocurrido_en FROM invoke.evento n
                       WHERE n.participante_id = s.participante_id AND n.tipo = 'sesion_iniciada' AND n.id > s.id
                       ORDER BY n.id LIMIT 1) n ON true
    WHERE s.tipo = 'sesion_iniciada' AND s.participante_id IS NOT NULL AND s.ocurrido_en < (SELECT h FROM lim)
      AND (p_estudios IS NULL OR s.estudio_id = ANY (p_estudios))
      AND (p_participante IS NULL OR s.participante_id = p_participante)
      AND NOT COALESCE((s.datos ->> 'escucha')::boolean, false)
  ), asig AS (            -- tramo ∩ sesión ∩ período
    SELECT t.primero AS tramo_id, t.estudio_id, t.caso_id, t.dueno AS participante_id,
           GREATEST(t.desde, s.inicio, p_desde) AS desde,
           LEAST(COALESCE(t.fin, (SELECT h FROM lim)), COALESCE(s.fin, (SELECT h FROM lim)),
                 (SELECT h FROM lim)) AS hasta,
           (t.fin IS NULL OR t.fin >= (SELECT h FROM lim)) AS abierto
    FROM tramos t
    JOIN ses s ON s.participante_id = t.dueno AND s.estudio_id = t.estudio_id
    WHERE t.dueno IS NOT NULL
      AND GREATEST(t.desde, s.inicio, p_desde)
          <= LEAST(COALESCE(t.fin, (SELECT h FROM lim)), COALESCE(s.fin, (SELECT h FROM lim)), (SELECT h FROM lim))
  ), ina_ev AS (
    SELECT e.id, e.tipo, e.caso_id, e.participante_id, e.ocurrido_en,
           lag(e.tipo) OVER (PARTITION BY e.participante_id ORDER BY e.id) AS previo
    FROM invoke.evento e
    WHERE e.tipo IN ('inactividad_iniciada', 'inactividad_terminada') AND e.ocurrido_en < (SELECT h FROM lim)
      AND (p_estudios IS NULL OR e.estudio_id = ANY (p_estudios))
      AND (p_participante IS NULL OR e.participante_id = p_participante)
  ), ina AS (             -- [última interacción, vuelta): entera
    SELECT a.id, a.caso_id, a.participante_id, a.ocurrido_en AS desde, t.fin
    FROM ina_ev a
    LEFT JOIN LATERAL (SELECT min(b.ocurrido_en) AS fin FROM ina_ev b
                       WHERE b.participante_id = a.participante_id AND b.tipo = 'inactividad_terminada'
                         AND b.id > a.id) t ON true
    WHERE a.tipo = 'inactividad_iniciada' AND a.previo IS DISTINCT FROM 'inactividad_iniciada'
  )
  SELECT 'sesion', s.id, s.estudio_id, NULL::bigint, s.participante_id,
         GREATEST(s.inicio, p_desde), LEAST(COALESCE(s.fin, (SELECT h FROM lim)), (SELECT h FROM lim)),
         (s.fin IS NULL OR s.fin >= (SELECT h FROM lim))
  FROM ses s
  WHERE GREATEST(s.inicio, p_desde) <= LEAST(COALESCE(s.fin, (SELECT h FROM lim)), (SELECT h FROM lim))
  UNION ALL
  SELECT 'asignado', a.tramo_id, a.estudio_id, a.caso_id, a.participante_id, a.desde, a.hasta, a.abierto
  FROM asig a
  UNION ALL
  SELECT 'inactivo', n.id, a.estudio_id, a.caso_id, a.participante_id,
         GREATEST(a.desde, n.desde), LEAST(a.hasta, COALESCE(n.fin, (SELECT h FROM lim))),
         (n.fin IS NULL OR n.fin >= (SELECT h FROM lim))
  FROM asig a
  JOIN ina n ON n.participante_id = a.participante_id AND n.caso_id = a.caso_id
  WHERE GREATEST(a.desde, n.desde) < LEAST(a.hasta, COALESCE(n.fin, (SELECT h FROM lim)))
$$;

-- Por caso y encuestador: asignado = neta + inactivo, en segundos enteros y por construcción (se redondean
-- asignado e inactivo, y la neta es la resta; lo inactivo está contenido en lo asignado, así que neta ≥ 0).
-- Un caso que nadie trabajó no tiene fila (R94.4: la duración neta queda vacía, no en cero).
CREATE FUNCTION invoke.reloj_caso(p_estudio bigint, p_desde timestamptz DEFAULT '-infinity',
                                  p_hasta timestamptz DEFAULT clock_timestamp())
RETURNS TABLE (caso_id bigint, participante_id bigint, tramos integer, tramos_inactivos integer,
               asignado_s bigint, inactivo_s bigint, neta_s bigint)
LANGUAGE sql STABLE AS $$
  WITH t AS (
    SELECT * FROM invoke.reloj_tramos(ARRAY[p_estudio], p_desde, p_hasta) WHERE clase <> 'sesion'
  ), g AS (
    SELECT t.caso_id, t.participante_id,
           count(DISTINCT t.tramo_id) FILTER (WHERE t.clase = 'asignado')::int AS tramos,
           count(DISTINCT t.tramo_id) FILTER (WHERE t.clase = 'inactivo')::int AS tramos_inactivos,
           round(COALESCE(sum(EXTRACT(epoch FROM t.hasta - t.desde)) FILTER (WHERE t.clase = 'asignado'), 0))::bigint AS a,
           round(COALESCE(sum(EXTRACT(epoch FROM t.hasta - t.desde)) FILTER (WHERE t.clase = 'inactivo'), 0))::bigint AS i
    FROM t GROUP BY t.caso_id, t.participante_id
  )
  SELECT g.caso_id, g.participante_id, g.tramos, g.tramos_inactivos, g.a, g.i, g.a - g.i FROM g
$$;

-- ─────────────────────────── lo que ve la supervisión (R99.7 a R99.10) ───────────────────────────

-- R99.7: la card de la sala, una vez por segundo por estudio y por puesto. Por eso no corre el reloj del
-- estudio entero: aparea los inactividad_* de ese participante (evento_participante_idx) desde las 00:00 de
-- hoy en la zona del estudio. Solo los tramos de ese estudio (la card mira el estudio en que trabaja).
-- Un tramo que cruzó la medianoche suma desde las 00:00 y no se cuenta hoy: los tramos van al día en que
-- empiezan, como en el informe. El abierto corre hasta ahora. Se mira un día hacia atrás para encontrar el
-- inicio de un tramo que cruzó la medianoche: un tramo no sobrevive a su sesión, y C16 la cierra a los
-- 20 minutos sin actividad o a los 90 segundos sin latido.
-- R99.8 (quién está inactivo ahora y desde cuándo) no pasa por acá: es participante_estado.inactivo_desde,
-- el estado vivo que la card ya lee.
CREATE FUNCTION invoke.inactividad_del_dia(p_participante bigint, p_estudio bigint)
RETURNS TABLE (inactivo_hoy_s integer, tramos_hoy integer)
LANGUAGE sql STABLE AS $$
  WITH d AS (
    SELECT date_trunc('day', clock_timestamp() AT TIME ZONE e.zona_horaria) AT TIME ZONE e.zona_horaria AS t0
    FROM invoke.estudio e WHERE e.id = p_estudio
  ), ev AS (
    SELECT x.id, x.tipo, x.estudio_id, x.ocurrido_en,
           lag(x.tipo) OVER w AS previo, lead(x.tipo) OVER w AS sig_tipo, lead(x.ocurrido_en) OVER w AS sig_en
    FROM d, invoke.evento x
    WHERE x.participante_id = p_participante AND x.ocurrido_en >= d.t0 - interval '1 day'
      AND x.tipo IN ('inactividad_iniciada', 'inactividad_terminada')
    WINDOW w AS (ORDER BY x.id)
  ), tramos AS (
    SELECT ev.ocurrido_en AS desde,
           CASE WHEN ev.sig_tipo = 'inactividad_terminada' THEN ev.sig_en ELSE clock_timestamp() END AS hasta
    FROM ev
    WHERE ev.tipo = 'inactividad_iniciada' AND ev.previo IS DISTINCT FROM 'inactividad_iniciada'
      AND ev.estudio_id = p_estudio
  )
  SELECT COALESCE(round(sum(GREATEST(0, EXTRACT(epoch FROM t.hasta - GREATEST(t.desde, d.t0))))), 0)::int,
         count(*) FILTER (WHERE t.desde >= d.t0)::int
  FROM d JOIN tramos t ON t.hasta > d.t0
$$;

-- R99.9 y R99.10: la base de los tableros y del informe. Una fila por día × encuestador × estudio, con los
-- días en la zona que se pide (la del estudio en los tableros, la del sistema en el informe), todo del reloj
-- compartido (regla 2: ni proyecciones ni invoke.latido):
--   * logueado: los pedazos 'sesion' (sin las sesiones de escucha); asignado e inactivo, los suyos. Como cada
--     uno contiene al siguiente, logueado ≥ asignado ≥ inactivo vale también después de redondear.
--   * los segundos se parten en la medianoche; un tramo inactivo cuenta en «tramos» una vez, el día en que
--     empieza (su inactividad_iniciada), aunque esté partido: el total de la columna es la cantidad de tramos.
--     Uno que empezó antes del período suma sus segundos pero no se cuenta.
--   * lo abierto corre hasta ahora, no hasta el fin del día.
CREATE FUNCTION invoke.inactividad_por_dia(p_desde date, p_hasta date, p_zona text, p_estudios bigint[] DEFAULT NULL)
RETURNS TABLE (dia date, participante_id bigint, estudio_id bigint,
               logueado_s integer, asignado_s integer, inactivo_s integer, tramos integer)
LANGUAGE sql STABLE AS $$
  WITH dias AS (
    SELECT d::date AS dia, d AT TIME ZONE p_zona AS t0, (d + interval '1 day') AT TIME ZONE p_zona AS t1
    FROM generate_series(p_desde::timestamp, p_hasta::timestamp, interval '1 day') d
  ), lim AS (
    SELECT min(t0) AS t0, LEAST(max(t1), clock_timestamp()) AS t1 FROM dias
  ), t AS (
    SELECT r.* FROM lim, invoke.reloj_tramos(p_estudios, lim.t0, lim.t1) r WHERE lim.t0 < lim.t1
  ), piezas AS (
    SELECT d.dia, t.participante_id, t.estudio_id, t.clase, t.tramo_id,
           EXTRACT(epoch FROM LEAST(t.hasta, d.t1) - GREATEST(t.desde, d.t0)) AS s,
           (t.clase = 'inactivo' AND ini.ocurrido_en >= d.t0 AND ini.ocurrido_en < d.t1) AS empieza
    FROM dias d
    JOIN t ON t.hasta > d.t0 AND t.desde < d.t1
    LEFT JOIN invoke.evento ini ON t.clase = 'inactivo' AND ini.id = t.tramo_id
  )
  SELECT p.dia, p.participante_id, p.estudio_id,
         round(COALESCE(sum(p.s) FILTER (WHERE p.clase = 'sesion'), 0))::int,
         round(COALESCE(sum(p.s) FILTER (WHERE p.clase = 'asignado'), 0))::int,
         round(COALESCE(sum(p.s) FILTER (WHERE p.clase = 'inactivo'), 0))::int,
         count(DISTINCT p.tramo_id) FILTER (WHERE p.empieza)::int
  FROM piezas p
  GROUP BY p.dia, p.participante_id, p.estudio_id
$$;

-- R99.10: el informe. Una fila por encuestador y día, sumando los estudios elegidos (NULL: todos), con los
-- códigos de los que trabajó ese día. Un participante tiene una sola sesión a la vez, así que las sumas no
-- se pisan.
CREATE FUNCTION invoke.informe_inactividad(p_desde date, p_hasta date, p_zona text, p_estudios bigint[] DEFAULT NULL)
RETURNS TABLE (dia date, participante_id bigint, encuestador text, estudios text,
               logueado_s integer, asignado_s integer, inactivo_s integer, tramos integer)
LANGUAGE sql STABLE AS $$
  SELECT r.dia, r.participante_id, p.nombre, string_agg(DISTINCT e.codigo, ', ' ORDER BY e.codigo),
         sum(r.logueado_s)::int, sum(r.asignado_s)::int, sum(r.inactivo_s)::int, sum(r.tramos)::int
  FROM invoke.inactividad_por_dia(p_desde, p_hasta, p_zona, p_estudios) r
  JOIN invoke.participante p ON p.id = r.participante_id
  JOIN invoke.estudio e ON e.id = r.estudio_id
  GROUP BY r.dia, r.participante_id, p.nombre
  ORDER BY r.dia, p.nombre, r.participante_id
$$;

-- ─────────────────────────── accesos ───────────────────────────
-- La sala late por la función (que escribe los hechos con los permisos del dueño); los reportes leen el reloj.
-- _deshacer_pausa_automatica y las funciones de disparador no llevan EXECUTE: las llaman funciones del dueño.
GRANT EXECUTE ON FUNCTION invoke.registrar_latido(bigint, double precision) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.reloj_tramos(bigint[], timestamptz, timestamptz, bigint),
                          invoke.reloj_caso(bigint, timestamptz, timestamptz) TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.inactividad_del_dia(bigint, bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.inactividad_por_dia(date, date, text, bigint[]),
                          invoke.informe_inactividad(date, date, text, bigint[]) TO invoke_app, invoke_lectura;
