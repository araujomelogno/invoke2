-- 0040: C89 de specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md
-- Comentar desde el link de prueba (R59.8 → R89.1 a R89.5).
--
--   * Dos columnas en invoke.comentario_cuestionario, como dice R59.8: el link de origen y la revisión
--     del borrador sobre la que se comentó. Sin tabla nueva: el comentario del link es un comentario
--     más del borrador y se lee donde ya se leen los de C45 (R89.2).
--   * La base pone los límites (regla 3), en un disparador BEFORE INSERT: el link tiene que servir
--     (ni vencido ni revocado, el mismo invoke.problema_link_prueba de C59), la pregunta tiene que ser
--     del cuestionario de la foto del link, y el volumen queda acotado por el tope de entrevistas del
--     link: hasta 20 comentarios por entrevista permitida (20 × tope), contados con el link bloqueado.
--   * Lo que dice el link manda, no lo que mande la aplicación: estudio, cuestionario, revisión (la de
--     la foto, R59.1) y autor (el nombre del link, R89.3) los escribe el disparador.
--   * Un comentario interno queda con la revisión del borrador en el momento de comentar (R89.4). Los
--     anteriores a esta migración quedan con revision NULL: no hay cómo saberla y no se rellenan.
--   * Un comentario no se edita: solo se resuelve o se reabre (resuelto, resuelto_por, resuelto_en).
--     Así la revisión registrada no se puede reescribir.
--   * Sin GRANT nuevo: invoke_app ya tiene SELECT, INSERT y UPDATE a nivel de tabla (0028), que cubren
--     las columnas nuevas, y UPDATE sobre invoke.link_prueba (0029), que alcanza para el FOR UPDATE. La
--     función de disparador corre con los privilegios de quien inserta. db/accesos_esperados.txt no cambia.

ALTER TABLE invoke.comentario_cuestionario
  ADD COLUMN link_prueba_id bigint  REFERENCES invoke.link_prueba,   -- los links no se borran (invoke_app no tiene DELETE)
  ADD COLUMN revision       integer CHECK (revision > 0),
  ADD CONSTRAINT comentario_link_completo
      CHECK (link_prueba_id IS NULL OR (revision IS NOT NULL AND length(texto) <= 2000));
CREATE INDEX comentario_cuestionario_link_idx ON invoke.comentario_cuestionario (link_prueba_id)
  WHERE link_prueba_id IS NOT NULL;
COMMENT ON COLUMN invoke.comentario_cuestionario.link_prueba_id IS
  'C89: el link de prueba desde el que se comentó; el autor es su nombre. NULL: comentario interno (C45).';
COMMENT ON COLUMN invoke.comentario_cuestionario.revision IS
  'C89, R89.4: la revisión del borrador comentada (la de la foto del link, o la del borrador al comentar en el editor).';

CREATE FUNCTION invoke.comentario_cuestionario_controlar() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  l invoke.link_prueba;
  n integer;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF (NEW.estudio_id, NEW.cuestionario_id, NEW.elemento, NEW.autor, NEW.texto, NEW.creado_en, NEW.link_prueba_id, NEW.revision)
       IS DISTINCT FROM
       (OLD.estudio_id, OLD.cuestionario_id, OLD.elemento, OLD.autor, OLD.texto, OLD.creado_en, OLD.link_prueba_id, OLD.revision) THEN
      RAISE EXCEPTION 'un comentario no se edita: se resuelve o se reabre';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.link_prueba_id IS NULL THEN
    NEW.revision := (SELECT revision FROM invoke.cuestionario WHERE id = NEW.cuestionario_id);
    RETURN NEW;
  END IF;
  SELECT * INTO l FROM invoke.link_prueba WHERE id = NEW.link_prueba_id FOR UPDATE;   -- serializa el conteo
  IF invoke.problema_link_prueba(l) IS NOT NULL THEN
    RAISE EXCEPTION 'link de prueba %', invoke.problema_link_prueba(l);
  END IF;
  SELECT count(*) INTO n FROM invoke.comentario_cuestionario WHERE link_prueba_id = l.id;
  IF n >= 20 * l.tope THEN
    RAISE EXCEPTION 'el link de prueba llegó a su tope de comentarios';
  END IF;
  IF NOT jsonb_path_exists(l.definicion, '$.bloques[*].pantallas[*].preguntas[*] ? (@.id == $e)',
                           jsonb_build_object('e', NEW.elemento)) THEN
    RAISE EXCEPTION 'la pregunta % no está en el cuestionario del link', NEW.elemento;
  END IF;
  NEW.estudio_id := l.estudio_id;   NEW.cuestionario_id := l.cuestionario_id;
  NEW.revision := l.revision;       NEW.autor := l.nombre;      NEW.creado_en := now();
  NEW.resuelto := false;            NEW.resuelto_por := NULL;   NEW.resuelto_en := NULL;
  RETURN NEW;
END $$;
CREATE TRIGGER comentario_cuestionario_controlar BEFORE INSERT OR UPDATE ON invoke.comentario_cuestionario
  FOR EACH ROW EXECUTE FUNCTION invoke.comentario_cuestionario_controlar();
