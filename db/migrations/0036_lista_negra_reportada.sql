-- 0036: C77 de specs/INVOKE 2 — C70 a C80 editor de cuestionarios, lista negra y diccionario.md
-- La lista negra reportada por el encuestador y validada por la supervisión, y la baja.
--
--   * Cuatro hechos nuevos en `invoke.evento` (R77.6): `lista_negra_reporte` (el encuestador, desde el
--     puesto, sobre un número del caso que tiene, con un motivo del catálogo), `lista_negra_validada` y
--     `lista_negra_descartada` (la supervisión resuelve los reportes pendientes de un número) y
--     `lista_negra_baja` (la supervisión saca un número de la lista, también uno que bloqueó la
--     disposición 5 «No volver a llamar», R77.7). Los valida `invoke.tg_evento_lista_negra`, que además
--     completa el número normalizado, el nombre del motivo y qué reportes resuelve cada validación.
--   * Reportar no bloquea (R77.2): el número sigue saliendo hasta que se valida. Un reporte está
--     pendiente mientras no haya una validación o un descarte de ese número posterior a él
--     (`invoke.lista_negra_pendientes`).
--   * `invoke.lista_negra` sigue siendo la proyección que miran el pool, el teléfono a discar y la
--     clasificación del número marcado a mano: esas funciones no cambian. La escribe solo el
--     disparador, ahora por `invoke.aplicar_lista_negra` (la 5, la validación y la baja), que es la
--     misma que usa `invoke.reconstruir_lista_negra()` para rehacerla desde los eventos (R77.6).
--     Nueva columna `origen`: «disposicion» (la 5) o «reporte» (validado).
--   * El catálogo de motivos (R77.10): `invoke.motivo_lista_negra`. Se dan de alta y de baja desde
--     administración; dar de baja uno no toca los reportes hechos con él, que guardan su nombre.
--   * La trazabilidad de un número (R77.8) sale de los eventos: `invoke.lista_negra_historial`.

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
  'guia_activada', 'guia_desactivada',
  'caso_nota', 'detalle_llamadas_descargado',
  'aviso_confirmado', 'respuesta_descartada', 'cuestionario_importado',
  'lista_negra_reporte', 'lista_negra_validada', 'lista_negra_descartada', 'lista_negra_baja'));

CREATE INDEX evento_lista_negra_idx ON invoke.evento ((datos ->> 'numero_normalizado'), id)
  WHERE tipo IN ('lista_negra_reporte', 'lista_negra_validada', 'lista_negra_descartada', 'lista_negra_baja');

-- ─────────────────────────── el catálogo de motivos (R77.10) ───────────────────────────
CREATE TABLE invoke.motivo_lista_negra (
  id          bigserial   PRIMARY KEY,
  nombre      text        NOT NULL CHECK (length(btrim(nombre)) > 0),
  activo      boolean     NOT NULL DEFAULT true,
  creado_por  text        NOT NULL,
  creado_en   timestamptz NOT NULL DEFAULT now(),
  baja_por    text,
  baja_en     timestamptz,
  CHECK (activo = (baja_en IS NULL)),
  CHECK (activo OR baja_por IS NOT NULL)
);
-- Dos motivos activos no se llaman igual; uno dado de baja se puede volver a dar de alta con su nombre.
CREATE UNIQUE INDEX motivo_lista_negra_nombre_idx ON invoke.motivo_lista_negra (lower(btrim(nombre))) WHERE activo;
COMMENT ON TABLE invoke.motivo_lista_negra IS
  'C77: los motivos con que un encuestador reporta un número para la lista negra. Se dan de baja, no se borran ni se renombran.';

-- Un motivo no se renombra ni se reactiva: los reportes guardan su nombre. Lo único que cambia es la baja.
CREATE FUNCTION invoke.tg_motivo_lista_negra() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.nombre IS DISTINCT FROM OLD.nombre OR NEW.creado_por IS DISTINCT FROM OLD.creado_por
     OR NEW.creado_en IS DISTINCT FROM OLD.creado_en OR (NEW.activo AND NOT OLD.activo) THEN
    RAISE EXCEPTION 'un motivo de lista negra no se renombra ni se reactiva: se da de baja y se carga otro';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER motivo_lista_negra_solo_baja BEFORE UPDATE ON invoke.motivo_lista_negra
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_motivo_lista_negra();

INSERT INTO invoke.motivo_lista_negra (nombre, creado_por) VALUES
  ('Número equivocado', 'migracion_0036'),
  ('Trato agresivo', 'migracion_0036'),
  ('Fuera del marco del estudio', 'migracion_0036');

-- ─────────────────────────── la proyección ───────────────────────────
ALTER TABLE invoke.lista_negra
  ADD COLUMN origen text NOT NULL DEFAULT 'disposicion' CHECK (origen IN ('disposicion', 'reporte'));
COMMENT ON TABLE invoke.lista_negra IS
  'Proyección (0003, C77): los números que no se discan en ningún estudio. La escribe solo el disparador de eventos (invoke.aplicar_lista_negra) y se rehace con invoke.reconstruir_lista_negra().';

-- Los reportes pendientes: sin una validación ni un descarte de ese número después de ellos (R77.2).
CREATE VIEW invoke.lista_negra_pendientes AS
SELECT r.id AS reporte_id, r.datos ->> 'numero_normalizado' AS numero_normalizado, r.datos ->> 'numero' AS numero,
       (r.datos ->> 'motivo_id')::bigint AS motivo_id, r.datos ->> 'motivo' AS motivo,
       r.estudio_id, r.caso_id, r.participante_id, r.autor, r.ocurrido_en
FROM invoke.evento r
WHERE r.tipo = 'lista_negra_reporte'
  AND NOT EXISTS (
    SELECT 1 FROM invoke.evento x
    WHERE x.tipo IN ('lista_negra_validada', 'lista_negra_descartada')
      AND x.datos ->> 'numero_normalizado' = r.datos ->> 'numero_normalizado' AND x.id > r.id);

-- Aplica un hecho a la proyección. La usan el disparador y la reconstrucción: dan lo mismo.
CREATE FUNCTION invoke.aplicar_lista_negra(e invoke.evento) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  v_numero text;
  r        invoke.evento;
BEGIN
  IF e.tipo = 'disposicion_telefono' AND (e.datos ->> 'codigo')::int = 5 THEN
    -- 5 «No volver a llamar» bloquea en el acto, como desde la 0004.
    SELECT datos ->> 'numero' INTO v_numero FROM invoke.evento
    WHERE llamada_id = e.llamada_id AND tipo = 'llamada_originada' LIMIT 1;
    IF v_numero IS NOT NULL THEN
      INSERT INTO invoke.lista_negra (numero_normalizado, desde, estudio_id, caso_id, evento_id, origen)
      VALUES (invoke.normalizar_telefono(v_numero), e.ocurrido_en, e.estudio_id, e.caso_id, e.id, 'disposicion')
      ON CONFLICT DO NOTHING;
    END IF;
  ELSIF e.tipo = 'lista_negra_validada' THEN
    -- El estudio y el caso son los del primer reporte que resuelve.
    SELECT * INTO r FROM invoke.evento WHERE id = (e.datos -> 'reportes' ->> 0)::bigint;
    INSERT INTO invoke.lista_negra (numero_normalizado, desde, estudio_id, caso_id, evento_id, origen)
    VALUES (e.datos ->> 'numero_normalizado', e.ocurrido_en, r.estudio_id, r.caso_id, e.id, 'reporte')
    ON CONFLICT DO NOTHING;
  ELSIF e.tipo = 'lista_negra_baja' THEN
    DELETE FROM invoke.lista_negra WHERE numero_normalizado = e.datos ->> 'numero_normalizado';
  END IF;
END $$;
ALTER FUNCTION invoke.aplicar_lista_negra(invoke.evento) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R77.6: la tabla se rehace entera desde los eventos, en el orden en que pasaron.
CREATE FUNCTION invoke.reconstruir_lista_negra() RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  e invoke.evento;
BEGIN
  DELETE FROM invoke.lista_negra;
  FOR e IN SELECT * FROM invoke.evento
           WHERE (tipo = 'disposicion_telefono' AND (datos ->> 'codigo')::int = 5)
              OR tipo IN ('lista_negra_validada', 'lista_negra_baja')
           ORDER BY id LOOP
    PERFORM invoke.aplicar_lista_negra(e);
  END LOOP;
END $$;
ALTER FUNCTION invoke.reconstruir_lista_negra() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- El disparador de la 0004, igual salvo que la lista negra pasa por invoke.aplicar_lista_negra.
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
       'llamada_finalizada', 'caso_liberado') THEN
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

-- ─────────────────────────── la validación ───────────────────────────
-- Corre antes que `evento_validar` (los disparadores BEFORE van por nombre): completa el número
-- normalizado y lo que cada hecho necesita para leerse solo.
CREATE FUNCTION invoke.tg_evento_lista_negra() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_norm     text;
  v_motivo   invoke.motivo_lista_negra;
  v_reportes jsonb;
BEGIN
  IF NEW.autor IS NULL THEN
    RAISE EXCEPTION 'la lista negra exige autor';
  END IF;
  v_norm := invoke.normalizar_telefono(COALESCE(NEW.datos ->> 'numero', NEW.datos ->> 'numero_normalizado', ''));
  IF v_norm IS NULL OR v_norm = '' THEN
    RAISE EXCEPTION 'falta el número';
  END IF;
  NEW.datos := NEW.datos || jsonb_build_object('numero_normalizado', v_norm);

  CASE NEW.tipo
  WHEN 'lista_negra_reporte' THEN
    -- R77.1: el encuestador, sobre un número del caso que está viendo, con un motivo del catálogo.
    IF NEW.caso_id IS NULL OR NEW.participante_id IS NULL THEN
      RAISE EXCEPTION 'un reporte es de un encuestador, sobre un caso';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM invoke.telefono WHERE caso_id = NEW.caso_id AND numero_normalizado = v_norm) THEN
      RAISE EXCEPTION 'ese número no es de este caso';
    END IF;
    SELECT * INTO v_motivo FROM invoke.motivo_lista_negra WHERE id = (NEW.datos ->> 'motivo_id')::bigint;
    IF NOT FOUND OR NOT v_motivo.activo THEN
      RAISE EXCEPTION 'elegí un motivo de la lista';
    END IF;
    IF EXISTS (SELECT 1 FROM invoke.lista_negra WHERE numero_normalizado = v_norm) THEN
      RAISE EXCEPTION 'ese número ya está en la lista negra';
    END IF;
    NEW.datos := NEW.datos || jsonb_build_object('motivo', v_motivo.nombre);

  WHEN 'lista_negra_validada', 'lista_negra_descartada' THEN
    -- R77.3: resuelve todos los reportes pendientes de ese número, y dice cuáles.
    SELECT jsonb_agg(reporte_id ORDER BY reporte_id) INTO v_reportes
    FROM invoke.lista_negra_pendientes WHERE numero_normalizado = v_norm;
    IF v_reportes IS NULL THEN
      RAISE EXCEPTION 'el número % no tiene reportes pendientes', v_norm;
    END IF;
    NEW.datos := NEW.datos || jsonb_build_object('reportes', v_reportes);

  WHEN 'lista_negra_baja' THEN
    -- R77.5 y R77.7: cualquier número de la lista, también uno que bloqueó la 5.
    IF NOT EXISTS (SELECT 1 FROM invoke.lista_negra WHERE numero_normalizado = v_norm) THEN
      RAISE EXCEPTION 'el número % no está en la lista negra', v_norm;
    END IF;
  END CASE;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_lista_negra() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_lista_negra BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('lista_negra_reporte', 'lista_negra_validada', 'lista_negra_descartada', 'lista_negra_baja'))
  EXECUTE FUNCTION invoke.tg_evento_lista_negra();

-- ─────────────────────────── lecturas ───────────────────────────
-- R77.8: todo lo que pasó con un número, en orden. Sale de los eventos.
CREATE FUNCTION invoke.lista_negra_historial(p_numero text)
RETURNS TABLE (id bigint, tipo text, ocurrido_en timestamptz, autor text, autor_nombre text, estudio_id bigint,
               estudio text, caso_id bigint, motivo text, codigo smallint)
LANGUAGE sql STABLE AS $$
  WITH n AS (SELECT invoke.normalizar_telefono(p_numero) AS v)
  SELECT e.id, e.tipo, e.ocurrido_en, e.autor, coalesce(u.nombre, p.nombre, e.autor), e.estudio_id, es.codigo, e.caso_id,
         e.datos ->> 'motivo', NULL::smallint
  FROM invoke.evento e CROSS JOIN n
  LEFT JOIN invoke.usuario u ON u.uid = e.autor
  LEFT JOIN invoke.participante p ON p.id = e.participante_id
  LEFT JOIN invoke.estudio es ON es.id = e.estudio_id
  WHERE e.tipo IN ('lista_negra_reporte', 'lista_negra_validada', 'lista_negra_descartada', 'lista_negra_baja')
    AND e.datos ->> 'numero_normalizado' = n.v
  UNION ALL
  -- La 5 «No volver a llamar»: el número es el de la llamada.
  SELECT d.id, 'no_volver_a_llamar', d.ocurrido_en, d.autor, coalesce(p.nombre, u.nombre, d.autor), d.estudio_id, es.codigo,
         d.caso_id, NULL, 5::smallint
  FROM invoke.evento o CROSS JOIN n
  JOIN invoke.evento d ON d.llamada_id = o.llamada_id AND d.tipo = 'disposicion_telefono' AND (d.datos ->> 'codigo')::int = 5
  LEFT JOIN invoke.usuario u ON u.uid = d.autor
  LEFT JOIN invoke.participante p ON p.id = d.participante_id
  LEFT JOIN invoke.estudio es ON es.id = d.estudio_id
  WHERE o.tipo = 'llamada_originada' AND invoke.normalizar_telefono(o.datos ->> 'numero') = n.v
  ORDER BY 1
$$;

-- ─────────────────────────── accesos ───────────────────────────
-- La aplicación escribe los hechos (con sus validaciones) y el catálogo; la proyección, nunca.
GRANT SELECT, INSERT, UPDATE ON invoke.motivo_lista_negra TO invoke_app;
GRANT USAGE ON SEQUENCE invoke.motivo_lista_negra_id_seq TO invoke_app;
GRANT SELECT ON invoke.lista_negra_pendientes TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.lista_negra_historial(text) TO invoke_app;
