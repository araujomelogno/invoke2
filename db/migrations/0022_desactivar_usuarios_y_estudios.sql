-- 0022: C19, desactivar usuarios y estudios
-- (specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).
--
-- Desactivar un usuario o cerrar un estudio ya existía; lo que faltaban eran las consecuencias.
-- Esta migración pone en la base las que son invariantes:
--   * la reserva de un caso para un encuestador (hoy, la agenda personal: caso_estado.agenda_participante)
--     se libera con un hecho, `reserva_liberada`, con su motivo (los nombres son los de R18.1, que
--     C18 amplía con `caso_reservado`);
--   * desactivar un usuario deja el hecho `usuario_desactivado` (reactivarlo, `usuario_reactivado`)
--     con quién y cuándo, y libera todas sus reservas en la misma transacción (R19.1, R18.6);
--   * sacar a un encuestador de un estudio libera sus reservas en ese estudio (R18.6), y a un
--     usuario desactivado no se lo puede asignar a un estudio (R19.2);
--   * cerrar un estudio libera sus reservas con motivo `caso_cerrado`; pausarlo no (R19.3);
--   * el pacer toma el estudio con FOR SHARE al reservar casos, así que después de que la pausa
--     confirma no sale ninguna llamada nueva de ese estudio (R19.3).
-- Cerrar la sesión del encuestador (colgar, devolver el caso, avisarle al puesto) es el mecanismo
-- de C16, que está en Python (invoke/servicios/sesiones.py) y corre en la misma transacción.

-- ─────────────────────────── hechos nuevos ───────────────────────────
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
  'reserva_liberada', 'usuario_desactivado', 'usuario_reactivado'));

-- Los motivos de una liberación (R18.1). `supervisor` lo usa C18.
CREATE FUNCTION invoke.motivos_liberacion() RETURNS text[]
LANGUAGE sql IMMUTABLE AS $$
  SELECT ARRAY['vencida', 'encuestador_desactivado', 'encuestador_fuera_del_estudio', 'supervisor', 'caso_cerrado']
$$;

-- Una liberación es de un caso reservado para ese participante, con un motivo conocido.
CREATE FUNCTION invoke.tg_evento_validar_reserva() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.caso_id IS NULL OR NEW.participante_id IS NULL THEN
    RAISE EXCEPTION 'una liberación de reserva lleva caso y participante';
  END IF;
  IF NOT (NEW.datos ->> 'motivo' = ANY (invoke.motivos_liberacion())) THEN
    RAISE EXCEPTION 'motivo de liberación desconocido: %', NEW.datos ->> 'motivo';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM invoke.caso_estado
                 WHERE caso_id = NEW.caso_id AND agenda_participante = NEW.participante_id) THEN
    RAISE EXCEPTION 'el caso % no está reservado para ese participante', NEW.caso_id;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_reserva() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_reserva BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'reserva_liberada') EXECUTE FUNCTION invoke.tg_evento_validar_reserva();

-- La proyección: liberar quita al participante y deja la agenda como general (sigue agendada,
-- con su ventana). Igual que en 0017, se envuelve la función anterior.
ALTER FUNCTION invoke.aplicar_evento_caso(invoke.evento) RENAME TO aplicar_evento_caso_0017;

CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.aplicar_evento_caso_0017(e);
  IF e.tipo = 'reserva_liberada' THEN
    UPDATE invoke.caso_estado SET agenda_participante = NULL
    WHERE caso_id = e.caso_id AND agenda_participante = e.participante_id;
  END IF;
END $$;

-- El disparador de proyección (0004) aplica una lista fija de tipos; en vez de copiarlo entero,
-- uno más que aplica la liberación. Corre después (los disparadores van por nombre).
CREATE FUNCTION invoke.tg_evento_aplicar_reserva() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.aplicar_evento_caso(NEW);
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_aplicar_reserva() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_aplicar_reserva AFTER INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'reserva_liberada') EXECUTE FUNCTION invoke.tg_evento_aplicar_reserva();

-- La reconstrucción (regla 2) también la reproduce: igual que en 0004, con el tipo nuevo.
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
      'disposicion_telefono', 'disposicion_encuesta', 'reclasificacion_amd', 'reserva_liberada') ORDER BY id LOOP
    PERFORM invoke.aplicar_evento_caso(e);
  END LOOP;
END $$;
ALTER FUNCTION invoke.reconstruir_caso_estado(bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── liberar reservas ───────────────────────────
-- Libera las reservas de un participante (de un estudio, o de todos con NULL) y devuelve cuántas.
-- Un caso cerrado no tiene reserva que liberar.
CREATE FUNCTION invoke.liberar_reservas(p_participante bigint, p_estudio bigint, p_motivo text, p_autor text)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
  n integer := 0;
  c record;
BEGIN
  FOR c IN SELECT ce.caso_id, ce.estudio_id FROM invoke.caso_estado ce
           WHERE ce.agenda_participante = p_participante
             AND (p_estudio IS NULL OR ce.estudio_id = p_estudio)
             AND ce.estado <> 'cerrado'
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

-- Quién hizo el cambio: lo pone la aplicación con set_config('invoke.autor', uid, true). Un cambio
-- hecho a mano en la base (sin autor) queda como «sistema».
CREATE FUNCTION invoke.autor_o_sistema() RETURNS text LANGUAGE sql STABLE AS $$
  SELECT COALESCE(nullif(btrim(current_setting('invoke.autor', true)), ''), 'sistema')
$$;

-- ─────────────────────────── usuarios ───────────────────────────
CREATE FUNCTION invoke.tg_usuario_activo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_pid   bigint;
  v_autor text := invoke.autor_o_sistema();
  v_n     integer := 0;
BEGIN
  SELECT id INTO v_pid FROM invoke.participante WHERE usuario_uid = NEW.uid;
  IF OLD.activo AND NOT NEW.activo THEN
    IF v_pid IS NOT NULL THEN
      v_n := invoke.liberar_reservas(v_pid, NULL, 'encuestador_desactivado', v_autor);
    END IF;
    INSERT INTO invoke.evento (tipo, participante_id, autor, datos)
    VALUES ('usuario_desactivado', v_pid, v_autor,
            jsonb_build_object('uid', NEW.uid, 'nombre', NEW.nombre, 'reservas_liberadas', v_n));
  ELSIF NOT OLD.activo AND NEW.activo THEN
    -- Reactivar no devuelve nada: las reservas liberadas quedaron como agendas generales.
    INSERT INTO invoke.evento (tipo, participante_id, autor, datos)
    VALUES ('usuario_reactivado', v_pid, v_autor, jsonb_build_object('uid', NEW.uid, 'nombre', NEW.nombre));
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_usuario_activo() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER usuario_activo AFTER UPDATE OF activo ON invoke.usuario
  FOR EACH ROW WHEN (OLD.activo IS DISTINCT FROM NEW.activo) EXECUTE FUNCTION invoke.tg_usuario_activo();

-- ─────────────────────────── asignación a estudios ───────────────────────────
CREATE FUNCTION invoke.tg_estudio_usuario_alta() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM invoke.usuario WHERE uid = NEW.usuario_uid AND activo) THEN
    RAISE EXCEPTION 'un usuario desactivado no se puede asignar a un estudio (%)',
      (SELECT nombre FROM invoke.usuario WHERE uid = NEW.usuario_uid);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER estudio_usuario_alta BEFORE INSERT ON invoke.estudio_usuario
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_estudio_usuario_alta();

CREATE FUNCTION invoke.tg_estudio_usuario_baja() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_pid bigint;
BEGIN
  SELECT id INTO v_pid FROM invoke.participante WHERE usuario_uid = OLD.usuario_uid;
  IF v_pid IS NOT NULL THEN
    PERFORM invoke.liberar_reservas(v_pid, OLD.estudio_id, 'encuestador_fuera_del_estudio', invoke.autor_o_sistema());
  END IF;
  RETURN OLD;
END $$;
ALTER FUNCTION invoke.tg_estudio_usuario_baja() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER estudio_usuario_baja AFTER DELETE ON invoke.estudio_usuario
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_estudio_usuario_baja();

-- ─────────────────────────── estudios ───────────────────────────
-- Cerrar libera las reservas; pausar no, así vuelven a valer si se reactiva el mismo día.
CREATE FUNCTION invoke.tg_estudio_cerrado() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p bigint;
BEGIN
  FOR p IN SELECT DISTINCT agenda_participante FROM invoke.caso_estado
           WHERE estudio_id = NEW.id AND agenda_participante IS NOT NULL AND estado <> 'cerrado'
  LOOP
    PERFORM invoke.liberar_reservas(p, NEW.id, 'caso_cerrado', invoke.autor_o_sistema());
  END LOOP;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_estudio_cerrado() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER estudio_cerrado AFTER UPDATE OF estado ON invoke.estudio
  FOR EACH ROW WHEN (NEW.estado = 'cerrado' AND OLD.estado <> 'cerrado') EXECUTE FUNCTION invoke.tg_estudio_cerrado();

-- El pacer: igual que en 0021, salvo que toma el estudio con FOR SHARE. Una pausa que llega en
-- medio espera a que el pacer termine, y el ciclo siguiente ya ve el estudio pausado: después de
-- confirmada la pausa no sale ninguna llamada nueva.
CREATE OR REPLACE FUNCTION invoke.reservar_casos_pacer(p_estudio bigint, p_cantidad integer)
RETURNS TABLE (llamada_id uuid, caso_id bigint, telefono_id bigint, numero text, numero_normalizado text)
LANGUAGE plpgsql AS $$
DECLARE
  est      invoke.estudio;
  t        invoke.telefono;
  v_llam   uuid;
  v_pedido record;
BEGIN
  SELECT * INTO est FROM invoke.estudio WHERE id = p_estudio FOR SHARE;
  IF est.estado <> 'activo' OR est.modo_discado NOT IN ('power', 'predictivo') OR p_cantidad <= 0 THEN
    RETURN;
  END IF;
  IF invoke.estudio_completo(p_estudio) THEN RETURN; END IF;
  FOR i IN 1..p_cantidad LOOP
    SELECT * INTO v_pedido FROM invoke.pedir_al_pool(p_estudio, clock_timestamp(), p_excluir_abandonadas => true,
                                                     p_pacer => true);
    EXIT WHEN v_pedido.caso_id IS NULL;
    t := invoke.telefono_a_discar(v_pedido.caso_id, true);
    CONTINUE WHEN t.id IS NULL;
    v_llam := gen_random_uuid();
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, llamada_id, datos)
    VALUES ('llamada_originada', p_estudio, v_pedido.caso_id, v_llam,
            jsonb_build_object('telefono_id', t.id, 'numero', t.numero,
                               'numero_normalizado', t.numero_normalizado, 'modo', est.modo_discado,
                               'tipo', 'encuesta', 'grabar', true,
                               'poblacion', CASE WHEN v_pedido.fresco THEN 'fresco' ELSE 'reintento' END,
                               'sorteo', CASE WHEN v_pedido.sorteo_fresco THEN 'fresco' ELSE 'reintento' END));
    llamada_id := v_llam; caso_id := v_pedido.caso_id; telefono_id := t.id;
    numero := t.numero; numero_normalizado := t.numero_normalizado;
    RETURN NEXT;
  END LOOP;
END $$;
ALTER FUNCTION invoke.reservar_casos_pacer(bigint, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R19.4: lo que se va a cerrar si se desactiva a este usuario, para la advertencia.
CREATE FUNCTION invoke.consecuencias_desactivar(p_uid text)
RETURNS TABLE (estado text, estudio_id bigint, estudio text, caso_id bigint, reservas integer, reservas_hoy integer)
LANGUAGE sql STABLE AS $$
  SELECT pe.estado, pe.estudio_id, e.nombre, pe.caso_id,
         (SELECT count(*)::int FROM invoke.caso_estado ce
          WHERE ce.agenda_participante = p.id AND ce.estado <> 'cerrado'),
         (SELECT count(*)::int FROM invoke.caso_estado ce JOIN invoke.estudio es ON es.id = ce.estudio_id
          WHERE ce.agenda_participante = p.id AND ce.estado <> 'cerrado'
            AND (ce.agenda_desde AT TIME ZONE es.zona_horaria)::date = (clock_timestamp() AT TIME ZONE es.zona_horaria)::date)
  FROM invoke.usuario u
  LEFT JOIN invoke.participante p ON p.usuario_uid = u.uid
  LEFT JOIN invoke.participante_estado pe ON pe.participante_id = p.id
  LEFT JOIN invoke.estudio e ON e.id = pe.estudio_id
  WHERE u.uid = p_uid
$$;

GRANT EXECUTE ON FUNCTION invoke.consecuencias_desactivar(text) TO invoke_app;
