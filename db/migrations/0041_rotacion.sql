-- 0041: C84 de specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md
-- El ordinal de rotación de cada caso dentro de su estudio (R84.1 y R84.3).
--
--   * «Rotar» reparte los órdenes en forma cíclica entre los casos: el caso con ordinal k ve las n
--     opciones corridas k mod n lugares. El id del caso no sirve de ordinal: el asignador recorre el
--     pool por orden_aleatorio, así que los casos entrevistados son un subconjunto al azar de los ids
--     y id mod n reparte tan desparejo como barajar.
--   * El ordinal lo pone la base (regla 3) en el `encuesta_iniciada` del caso, en datos.rotacion: 0 para
--     la primera entrevista del estudio, 1 para la segunda… Queda en el hecho, que es inmutable
--     (ADR-002), así que el caso ve siempre el mismo orden. Si el caso vuelve a empezar (otra llamada
--     después de agendar o interrumpir), recibe el mismo ordinal que la primera vez (R84.3).
--   * Lo que mande la aplicación en datos.rotacion no cuenta: siempre lo escribe este disparador.
--   * Concurrencia: un candado de transacción por estudio y max + 1 sobre el índice parcial. Dos
--     «Acepta» simultáneos del mismo estudio salen con ordinales distintos.
--   * Corre antes que evento_validar (los BEFORE van por nombre), así que el estudio sale del caso:
--     NEW.estudio_id todavía puede venir vacío. Si el caso no existe, evento_validar lo rechaza.
--   * Sin GRANT nuevo: la función de disparador corre con los privilegios de quien inserta, y la
--     aplicación ya tiene SELECT sobre invoke.caso e invoke.evento. db/accesos_esperados.txt no cambia.
--   * Los `encuesta_iniciada` anteriores no tienen ordinal. Un caso viejo recibe el suyo la próxima vez
--     que empiece, y antes de C84 no existía ningún elemento «rotar».

CREATE FUNCTION invoke.tg_evento_rotacion() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_est bigint;
  v_rot integer;
BEGIN
  SELECT estudio_id INTO v_est FROM invoke.caso WHERE id = NEW.caso_id;
  IF v_est IS NULL THEN
    RETURN NEW;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.rotacion:' || v_est, 0));
  SELECT (datos ->> 'rotacion')::integer INTO v_rot FROM invoke.evento
   WHERE caso_id = NEW.caso_id AND tipo = 'encuesta_iniciada' AND datos ? 'rotacion'
   ORDER BY id LIMIT 1;
  IF v_rot IS NULL THEN
    SELECT COALESCE(max((datos ->> 'rotacion')::integer) + 1, 0) INTO v_rot FROM invoke.evento
     WHERE estudio_id = v_est AND tipo = 'encuesta_iniciada' AND datos ? 'rotacion';
  END IF;
  NEW.datos := NEW.datos || jsonb_build_object('rotacion', v_rot);
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_rotacion() SET search_path = invoke, pg_temp;

CREATE TRIGGER evento_rotacion BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'encuesta_iniciada' AND NEW.caso_id IS NOT NULL)
  EXECUTE FUNCTION invoke.tg_evento_rotacion();

-- El máximo por estudio sin recorrer todos sus eventos.
CREATE INDEX evento_rotacion_idx ON invoke.evento (estudio_id, ((datos ->> 'rotacion')::integer))
  WHERE tipo = 'encuesta_iniciada' AND datos ? 'rotacion';
