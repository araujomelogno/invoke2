-- 0035: C72 y C73 de specs/INVOKE 2 — C70 a C80 editor de cuestionarios, lista negra y diccionario.md
--
--   * C72 (R46.3): `invoke.presencia_editor`, quién tiene abierto el cuestionario de un estudio en el
--     editor y desde cuándo. Es una tabla efímera con el criterio de `invoke.latido`: **no es un hecho**
--     (R72.4), no va al log de eventos y se borra sola de la vista cuando vence. El editor late cada
--     15 segundos; una fila sin latido en 45 segundos ya no cuenta. Avisa, no reserva (R72.3): el
--     control optimista de C46 (`cuestionario.revision`) sigue siendo lo que evita pisarse.
--   * C73 (R48.4): la librería acepta listas de opciones (`tipo = 'opciones'`). Se guardan los
--     códigos, los textos y la marca de fija; las condiciones de cada opción no viajan (R73.4, lo
--     hace el servidor al guardar).

-- ─────────────────────────── C72: presencia ───────────────────────────
CREATE TABLE invoke.presencia_editor (
  estudio_id   bigint      NOT NULL REFERENCES invoke.estudio ON DELETE CASCADE,
  usuario_uid  text        NOT NULL REFERENCES invoke.usuario,
  desde        timestamptz NOT NULL DEFAULT now(),   -- cuándo lo abrió (se renueva si había vencido)
  visto_en     timestamptz NOT NULL DEFAULT now(),   -- último latido
  PRIMARY KEY (estudio_id, usuario_uid)
);
COMMENT ON TABLE invoke.presencia_editor IS
  'C72: quién tiene abierto el editor de un estudio. Efímera como invoke.latido: no es un hecho, no la lee ningún reporte.';

-- Cuánto dura un latido del editor sin renovarse.
CREATE FUNCTION invoke.vencimiento_presencia_editor() RETURNS interval LANGUAGE sql IMMUTABLE AS $$
  SELECT interval '45 seconds'
$$;

-- Late y devuelve a los demás que lo tienen abierto. Si la fila propia había vencido, la presencia
-- empieza de nuevo (desde = ahora).
CREATE FUNCTION invoke.presencia_editor_latir(p_estudio bigint, p_uid text)
RETURNS TABLE (usuario_uid text, nombre text, desde timestamptz, visto_en timestamptz)
LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO invoke.presencia_editor AS p (estudio_id, usuario_uid) VALUES (p_estudio, p_uid)
  ON CONFLICT ON CONSTRAINT presencia_editor_pkey DO UPDATE
    SET visto_en = now(),
        desde = CASE WHEN p.visto_en < now() - invoke.vencimiento_presencia_editor() THEN now() ELSE p.desde END;
  RETURN QUERY
    SELECT x.usuario_uid, coalesce(u.nombre, x.usuario_uid), x.desde, x.visto_en
    FROM invoke.presencia_editor x LEFT JOIN invoke.usuario u ON u.uid = x.usuario_uid
    WHERE x.estudio_id = p_estudio AND x.usuario_uid <> p_uid
      AND x.visto_en >= now() - invoke.vencimiento_presencia_editor()
    ORDER BY x.desde;
END $$;

GRANT SELECT, INSERT, UPDATE, DELETE ON invoke.presencia_editor TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.vencimiento_presencia_editor(), invoke.presencia_editor_latir(bigint, text) TO invoke_app;

-- ─────────────────────────── C73: listas de opciones en la librería ───────────────────────────
ALTER TABLE invoke.libreria_elemento DROP CONSTRAINT libreria_elemento_tipo_check;
ALTER TABLE invoke.libreria_elemento ADD CONSTRAINT libreria_elemento_tipo_check
  CHECK (tipo IN ('pregunta', 'pantalla', 'bloque', 'opciones'));
COMMENT ON TABLE invoke.libreria_elemento IS
  'C41: preguntas, pantallas y bloques para reusar; C73: listas de opciones (códigos, textos y fijas, sin condiciones). Las guardan investigadores y administradores; las insertan todos los que editan. Las de autor sistema son las piezas de fábrica (R41.5).';
