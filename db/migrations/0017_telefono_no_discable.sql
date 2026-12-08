-- 0017: «teléfono no discable», la salida del encuestador cuando no se puede clasificar
-- (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md).
--
-- Desde C11 no se clasifica un intento que no tuvo llamada: una disposición de teléfono es el
-- resultado de una llamada. Para el caso cuyo número no se puede discar (mal cargado, fuera de lo
-- que C9 normaliza, o uno que el encuestador sabe que está mal) la única salida es devolverlo a
-- la cola. Con el salteo común volvería al pool para el próximo encuestador: el problema rota.
--
-- El salteo con motivo `telefono_no_discable` hace dos cosas más:
--   1. Empuja `disponible_desde` del caso unas horas (invoke.espera_no_discable()), para que no
--      vuelva a aparecer en el mismo turno. No es un intento: no cuenta ni toca disposiciones.
--   2. Deja el caso en la lista de la coordinación (invoke.casos_no_discables), que es quien
--      corrige el número en la muestra o cierra el caso.
--
-- La proyección la escribe solo el disparador de eventos (regla 2). Para no copiar entera la
-- función de 0004, se la renombra y la nueva la llama y agrega el empuje. El empuje sale de
-- `ocurrido_en` del evento, no del reloj: invoke.reconstruir_caso_estado da lo mismo.

CREATE FUNCTION invoke.espera_no_discable() RETURNS interval
LANGUAGE sql IMMUTABLE AS $$ SELECT interval '4 hours' $$;

ALTER FUNCTION invoke.aplicar_evento_caso(invoke.evento) RENAME TO aplicar_evento_caso_0004;

CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.aplicar_evento_caso_0004(e);
  IF e.tipo = 'caso_liberado' AND e.datos ->> 'motivo' = 'telefono_no_discable' THEN
    -- Solo un caso que quedó pendiente: un agendado conserva su ventana.
    UPDATE invoke.caso_estado
    SET disponible_desde = GREATEST(disponible_desde, e.ocurrido_en + invoke.espera_no_discable())
    WHERE caso_id = e.caso_id AND estado = 'pendiente';
  END IF;
END $$;

-- El motivo se valida en la base: el salteo por teléfono no discable lo hace quien tiene el caso,
-- y no es un intento (no lleva llamada).
CREATE FUNCTION invoke.tg_evento_validar_liberado() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.tipo = 'caso_liberado' AND NEW.datos ->> 'motivo' = 'telefono_no_discable' THEN
    IF NEW.caso_id IS NULL OR NEW.participante_id IS NULL THEN
      RAISE EXCEPTION 'el salteo por teléfono no discable requiere caso y participante';
    END IF;
    IF NEW.llamada_id IS NOT NULL THEN
      RAISE EXCEPTION 'el salteo por teléfono no discable no es un intento: no lleva llamada';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM invoke.caso_estado WHERE caso_id = NEW.caso_id
                     AND asignado_a = NEW.participante_id AND estado = 'asignado') THEN
      RAISE EXCEPTION 'el caso % no está asignado a ese participante sin llamada', NEW.caso_id;
    END IF;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_liberado() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_liberado BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'caso_liberado') EXECUTE FUNCTION invoke.tg_evento_validar_liberado();

-- La lista de la coordinación, sobre el log y no sobre la proyección: un caso entra con su último
-- salteo por teléfono no discable y sale cuando algo lo resolvió después (un teléfono agregado, un
-- intento clasificado, una disposición de encuesta o un cierre).
CREATE VIEW invoke.casos_no_discables AS
WITH r AS (
  SELECT DISTINCT ON (e.caso_id) e.id, e.caso_id, e.estudio_id, e.ocurrido_en, e.participante_id,
         NULLIF(btrim(e.datos ->> 'detalle'), '') AS detalle
  FROM invoke.evento e
  WHERE e.tipo = 'caso_liberado' AND e.datos ->> 'motivo' = 'telefono_no_discable'
  ORDER BY e.caso_id, e.id DESC
)
SELECT r.caso_id, r.estudio_id, r.ocurrido_en AS reportado_en, r.participante_id, r.detalle,
       (SELECT count(*) FROM invoke.evento x
        WHERE x.caso_id = r.caso_id AND x.tipo = 'caso_liberado'
          AND x.datos ->> 'motivo' = 'telefono_no_discable') AS reportes
FROM r
WHERE NOT EXISTS (
  SELECT 1 FROM invoke.evento x
  WHERE x.caso_id = r.caso_id AND x.id > r.id
    AND x.tipo IN ('telefono_agregado', 'disposicion_telefono', 'disposicion_encuesta', 'caso_cerrado'));

GRANT SELECT ON invoke.casos_no_discables TO invoke_app;
