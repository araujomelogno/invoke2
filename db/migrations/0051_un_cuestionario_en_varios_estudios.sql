-- C106: un cuestionario en varios estudios (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md).
--
-- R106.1, el cuestionario independiente del estudio (DI-265):
--
-- * `invoke.cuestionario_base`: el cuestionario, con nombre propio (único sin distinguir mayúsculas). Sus versiones
--   siguen en `invoke.cuestionario`, ahora numeradas por cuestionario (UNIQUE (base_id, version)). Una versión
--   publicada sigue sin poder tocarse (`tg_cuestionario_publicado`, que ahora nombra el cuestionario) y cada respuesta
--   sigue atada a su versión (`respuesta.cuestionario_id`, sin cambios).
-- * `invoke.estudio_cuestionario`: qué cuestionario usa cada estudio, como historial que solo se agrega (inmutable,
--   también para TRUNCATE). La última fila manda (`estudio_cuestionario_vigente`); NULL es «sin cuestionario», que
--   solo puede quedar en un estudio en borrador o cerrado. No va una columna en `invoke.estudio`: el pacer y la sala la
--   leen con SELECT * preparado (DI-211).
-- * `cuestionario.estudio_id` queda como el estudio de origen (no decide nada), sin NOT NULL y con ON DELETE SET NULL.
-- * `invoke.cuestionario_vigente` conserva sus siete columnas: `estudio_id` es el estudio que lo usa y la versión es la
--   última publicada de su cuestionario. El login del puesto, la exportación y las imágenes viejas no notan nada.
-- * Migración: cada estudio con versiones pasa a tener su cuestionario (mismo id que el estudio, con el código del
--   estudio como nombre), usado solo por él. No cambia ninguna respuesta ni ningún conteo: se toma una foto antes y el
--   último bloque compara y aborta la migración entera si algo difiere.
-- * Compatibilidad (`tg_cuestionario_base_compat`): un INSERT con estudio_id y sin base_id (los scripts, la semilla, los
--   tests y la imagen vieja de Functions) va al cuestionario que usa ese estudio, o crea uno y se lo asigna.
-- * Comentarios y links de prueba pasan a ser del cuestionario (`base_id`, lo pone un disparador); la presencia en el
--   editor también (`presencia_cuestionario`, espejo de la 0035).
--
-- R106.2 y R106.3, con qué versión sigue una entrevista (DI-266):
--
-- * `invoke.cuestionario_de_entrevista(caso)`: la versión del último `encuesta_iniciada` del caso, salvo que haya una
--   reapertura después (DI-241, empieza de cero); para los casos de antes de C106, la de su última respuesta; si no, la
--   vigente del estudio. Lo escribe la base en `encuesta_iniciada.datos.cuestionario_id` (`evento_cuestionario`, pisa
--   lo que mande la aplicación, como la rotación de la 0041): una entrevista empezada, también una parcial que se
--   retoma, sigue con su versión aunque el estudio cambie de cuestionario o se publique otra.
-- * `invoke.cuestionarios_de_entrevista(estudio)`: lo mismo para todos los casos de un estudio de una vez.
--
-- R106.2 y R106.3, avisos y confirmación (DI-267):
--
-- * `invoke.cuotas_sin_variable(estudio, definicion)`: las cuotas de entrevista del estudio cuya variable no está, es un
--   enunciado o está oculta en esa definición. Avisan; no bloquean.
-- * `invoke.aviso_usar_cuestionario` / `invoke.usar_cuestionario`: cambiar el cuestionario de un estudio, solo
--   administración, con la huella del aviso que se confirmó; deja `estudio_modificado` (accion `cuestionario`).
-- * `invoke.aviso_publicar` / `invoke.publicar_cuestionario`: publicar, con los estudios que lo usan; deja un
--   `estudio_modificado` (accion `cuestionario_publicado`) en cada uno.
-- * `tg_cuota_tipos_permitidos` lee la última versión del cuestionario que usa el estudio.
--
-- Candados como en la 0048 y la 0049: evento primero (SHARE ROW EXCLUSIVE, para el disparador nuevo), esperándolo sin
-- tener nada; después las tablas que cambian (cuestionario, link_prueba, comentario_cuestionario) con NOWAIT, y estudio y
-- usuario (las claves foráneas nuevas) también con NOWAIT. Cinco segundos en total; si no, falla entera y se vuelve a
-- correr. No suma tipos de evento ni toca el CHECK de los tipos.

SET LOCAL lock_timeout = '5s';
DO $$
DECLARE
  v_limite timestamptz := clock_timestamp() + interval '5 seconds';
BEGIN
  LOOP
    BEGIN
      PERFORM set_config('lock_timeout',
        GREATEST(1, ceil(EXTRACT(epoch FROM v_limite - clock_timestamp()) * 1000))::bigint || 'ms', true);
      LOCK TABLE invoke.evento IN SHARE ROW EXCLUSIVE MODE;
      LOCK TABLE invoke.cuestionario IN ACCESS EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.link_prueba IN ACCESS EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.comentario_cuestionario IN ACCESS EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.estudio IN SHARE ROW EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.usuario IN SHARE ROW EXCLUSIVE MODE NOWAIT;
      EXIT;
    EXCEPTION WHEN lock_not_available THEN
      IF clock_timestamp() >= v_limite THEN
        RAISE EXCEPTION 'la migración no consiguió sus candados en 5 s: la sala los tiene tomados; se vuelve a correr'
          USING ERRCODE = 'lock_not_available';
      END IF;
      PERFORM pg_sleep(0.05);
    END;
  END LOOP;
  PERFORM set_config('lock_timeout', '5s', true);
END $$;

-- ═════════════════════════════ A. La foto de antes ═════════════════════════════
-- Por estudio: la versión vigente, cuántas versiones tiene, sus respuestas, los casos con respuestas y las completas.
-- Hasta el último id de respuesta y de evento de este momento: lo que entre mientras corre no cuenta como diferencia.
-- Las completas de un estudio hasta un evento: la última disposición de encuesta de cada caso (con el orden de la
-- 0031) es 3. Solo para esta comparación: se borra al final.
CREATE FUNCTION invoke.c106_completas(p_estudio bigint, p_hasta bigint) RETURNS bigint
LANGUAGE sql STABLE AS $$
  SELECT count(*) FROM (
    SELECT DISTINCT ON (e.caso_id) (e.datos ->> 'codigo')::smallint AS codigo
    FROM invoke.evento e JOIN invoke.caso c ON c.id = e.caso_id
    WHERE c.estudio_id = p_estudio AND e.tipo = 'disposicion_encuesta' AND e.id <= p_hasta
    ORDER BY e.caso_id, invoke.posicion_disp_enc(e.id, e.datos) DESC, e.id DESC) u
  WHERE u.codigo = 3
$$;

CREATE TEMP TABLE c106_antes ON COMMIT DROP AS
  SELECT e.id AS estudio_id, v.id AS vigente_id, v.version AS vigente_version,
         (SELECT count(*) FROM invoke.cuestionario q WHERE q.estudio_id = e.id) AS versiones,
         (SELECT count(*) FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id WHERE c.estudio_id = e.id) AS respuestas,
         (SELECT count(DISTINCT r.caso_id) FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id
           WHERE c.estudio_id = e.id) AS entrevistas,
         invoke.c106_completas(e.id, (SELECT COALESCE(max(id), 0) FROM invoke.evento)) AS completas,
         (SELECT COALESCE(max(id), 0) FROM invoke.respuesta) AS hasta_respuesta,
         (SELECT COALESCE(max(id), 0) FROM invoke.evento) AS hasta_evento
  FROM invoke.estudio e
  LEFT JOIN invoke.cuestionario_vigente v ON v.estudio_id = e.id;

-- ═════════════════════════════ B. El cuestionario y qué estudios lo usan (R106.1, DI-265) ═════════════════════════════

CREATE TABLE invoke.cuestionario_base (
  id          bigserial PRIMARY KEY,
  nombre      text NOT NULL CHECK (btrim(nombre) <> '' AND length(nombre) <= 120),
  creado_por  text REFERENCES invoke.usuario,
  creado_en   timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX cuestionario_base_nombre_idx ON invoke.cuestionario_base (lower(btrim(nombre)));
COMMENT ON TABLE invoke.cuestionario_base IS
  'C106: el cuestionario, con nombre propio; sus versiones están en invoke.cuestionario (base_id). Lo usan los estudios de invoke.estudio_cuestionario.';

CREATE TABLE invoke.estudio_cuestionario (
  id          bigserial PRIMARY KEY,
  estudio_id  bigint NOT NULL REFERENCES invoke.estudio,
  base_id     bigint REFERENCES invoke.cuestionario_base,
  desde       timestamptz NOT NULL DEFAULT clock_timestamp(),
  autor       text NOT NULL
);
CREATE INDEX estudio_cuestionario_estudio_idx ON invoke.estudio_cuestionario (estudio_id, id DESC);
CREATE INDEX estudio_cuestionario_base_idx ON invoke.estudio_cuestionario (base_id);
CREATE TRIGGER estudio_cuestionario_inmutable BEFORE UPDATE OR DELETE ON invoke.estudio_cuestionario
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();
CREATE TRIGGER estudio_cuestionario_inmutable_truncate BEFORE TRUNCATE ON invoke.estudio_cuestionario
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_inmutable();
COMMENT ON TABLE invoke.estudio_cuestionario IS
  'C106: qué cuestionario usa cada estudio, desde cuándo y quién lo eligió. Solo se agrega; la última fila manda. base_id NULL: sin cuestionario (borrador o cerrado).';

CREATE VIEW invoke.estudio_cuestionario_vigente AS
  SELECT DISTINCT ON (estudio_id) estudio_id, base_id, desde, autor, id
  FROM invoke.estudio_cuestionario
  ORDER BY estudio_id, id DESC;

ALTER TABLE invoke.cuestionario ADD COLUMN base_id bigint REFERENCES invoke.cuestionario_base;
COMMENT ON COLUMN invoke.cuestionario.base_id IS 'C106: el cuestionario del que esta fila es una versión';
COMMENT ON COLUMN invoke.cuestionario.estudio_id IS
  'C106: el estudio de origen (desde el que se guardó la primera versión). No decide nada: lo que usa cada estudio está en invoke.estudio_cuestionario';

-- La carga: un cuestionario por estudio con versiones, con el id del estudio y su código como nombre. El código es
-- único distinguiendo mayúsculas y sin largo máximo; el nombre, sin distinguirlas, sin los espacios de los bordes y de
-- hasta 120 caracteres. Por eso, como el disparador de compatibilidad (abajo): el código sin los espacios de los
-- bordes y cortado a 110 (deja lugar para « (n)»), «Estudio <id>» si queda vacío, y « (2)», « (3)»... si ya está.
DO $$
DECLARE
  e        record;
  v_raiz   text;
  v_nombre text;
  v_n      integer;
BEGIN
  FOR e IN SELECT x.id, x.codigo FROM invoke.estudio x
           WHERE EXISTS (SELECT 1 FROM invoke.cuestionario q WHERE q.estudio_id = x.id) ORDER BY x.id LOOP
    v_raiz := COALESCE(NULLIF(left(btrim(e.codigo), 110), ''), 'Estudio ' || e.id);
    v_nombre := v_raiz;
    v_n := 1;
    WHILE EXISTS (SELECT 1 FROM invoke.cuestionario_base WHERE lower(btrim(nombre)) = lower(btrim(v_nombre))) LOOP
      v_n := v_n + 1;
      v_nombre := v_raiz || ' (' || v_n || ')';
    END LOOP;
    INSERT INTO invoke.cuestionario_base (id, nombre, creado_por, creado_en)
    VALUES (e.id, v_nombre,
            (SELECT q.creado_por FROM invoke.cuestionario q WHERE q.estudio_id = e.id ORDER BY q.version LIMIT 1),
            (SELECT min(q.creado_en) FROM invoke.cuestionario q WHERE q.estudio_id = e.id));
  END LOOP;
END $$;
SELECT setval('invoke.cuestionario_base_id_seq', GREATEST((SELECT max(id) FROM invoke.cuestionario_base), 1),
              (SELECT max(id) IS NOT NULL FROM invoke.cuestionario_base));

-- Las publicadas no se dejan tocar: el disparador sale para cargar base_id y vuelve en la misma transacción.
ALTER TABLE invoke.cuestionario DISABLE TRIGGER cuestionario_publicado;
UPDATE invoke.cuestionario SET base_id = estudio_id;
ALTER TABLE invoke.cuestionario ENABLE TRIGGER cuestionario_publicado;

ALTER TABLE invoke.cuestionario
  ALTER COLUMN base_id SET NOT NULL,
  ALTER COLUMN estudio_id DROP NOT NULL,
  DROP CONSTRAINT cuestionario_estudio_id_version_key,
  ADD CONSTRAINT cuestionario_base_id_version_key UNIQUE (base_id, version),
  DROP CONSTRAINT cuestionario_estudio_id_fkey,
  ADD CONSTRAINT cuestionario_estudio_id_fkey FOREIGN KEY (estudio_id) REFERENCES invoke.estudio ON DELETE SET NULL;

INSERT INTO invoke.estudio_cuestionario (estudio_id, base_id, desde, autor)
  SELECT b.id, b.id, now(), 'migracion' FROM invoke.cuestionario_base b ORDER BY b.id;

-- La vigente del estudio: la última publicada del cuestionario que usa. Las mismas siete columnas que la 0005.
CREATE OR REPLACE VIEW invoke.cuestionario_vigente AS
  SELECT DISTINCT ON (ec.estudio_id) q.id, ec.estudio_id, q.version, q.definicion, q.creado_por, q.creado_en, q.publicado_en
  FROM invoke.estudio_cuestionario_vigente ec
  JOIN invoke.cuestionario q ON q.base_id = ec.base_id AND q.publicado_en IS NOT NULL
  ORDER BY ec.estudio_id, q.version DESC;

-- Una versión publicada no se toca. El mensaje nombra el cuestionario y conserva «ya está publicado».
CREATE OR REPLACE FUNCTION invoke.tg_cuestionario_publicado() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.publicado_en IS NOT NULL THEN
    RAISE EXCEPTION 'el cuestionario «%» versión % ya está publicado: creá una versión nueva',
      COALESCE((SELECT nombre FROM invoke.cuestionario_base WHERE id = OLD.base_id), OLD.base_id::text), OLD.version;
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

-- Compatibilidad: un INSERT de una versión con estudio_id y sin base_id va al cuestionario que usa el estudio. Si el
-- estudio no tiene, se crea uno con su código (o el código y un número, si ese nombre ya está tomado) y se le asigna,
-- con su estudio_modificado. Si el número de versión ya existe en ese cuestionario (lo calculó por estudio), va la
-- siguiente.
CREATE FUNCTION invoke.tg_cuestionario_base_compat() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_base   bigint;
  v_codigo text;
  v_nombre text;
  v_n      integer := 1;
BEGIN
  IF NEW.base_id IS NOT NULL THEN
    RETURN NEW;
  END IF;
  IF NEW.estudio_id IS NULL THEN
    RAISE EXCEPTION 'una versión nueva va en un cuestionario (base_id) o en un estudio (estudio_id)'
      USING ERRCODE = 'not_null_violation';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.estudio_cuestionario:' || NEW.estudio_id, 0));
  SELECT base_id INTO v_base FROM invoke.estudio_cuestionario_vigente WHERE estudio_id = NEW.estudio_id;
  IF v_base IS NULL THEN
    SELECT codigo INTO v_codigo FROM invoke.estudio WHERE id = NEW.estudio_id;
    IF v_codigo IS NULL THEN
      RAISE EXCEPTION 'estudio inexistente: %', NEW.estudio_id USING ERRCODE = 'foreign_key_violation';
    END IF;
    -- El nombre, como en la carga de la migración: sin los espacios de los bordes, de hasta 110 caracteres (con « (n)»
    -- no pasa de 120) y «Estudio <id>» si el código queda vacío.
    v_codigo := COALESCE(NULLIF(left(btrim(v_codigo), 110), ''), 'Estudio ' || NEW.estudio_id);
    v_nombre := v_codigo;
    WHILE EXISTS (SELECT 1 FROM invoke.cuestionario_base WHERE lower(btrim(nombre)) = lower(btrim(v_nombre))) LOOP
      v_n := v_n + 1;
      v_nombre := v_codigo || ' (' || v_n || ')';
    END LOOP;
    INSERT INTO invoke.cuestionario_base (nombre, creado_por) VALUES (v_nombre, NEW.creado_por) RETURNING id INTO v_base;
    INSERT INTO invoke.estudio_cuestionario (estudio_id, base_id, autor)
    VALUES (NEW.estudio_id, v_base, COALESCE(NEW.creado_por, 'sistema'));
    INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
    VALUES ('estudio_modificado', NEW.estudio_id, NEW.creado_por, jsonb_build_object(
      'accion', 'cuestionario', 'origen', 'primera_version', 'antes', NULL,
      'despues', jsonb_build_object('base_id', v_base, 'nombre', v_nombre)));
  END IF;
  NEW.base_id := v_base;
  IF EXISTS (SELECT 1 FROM invoke.cuestionario WHERE base_id = v_base AND version = NEW.version) THEN
    NEW.version := (SELECT max(version) + 1 FROM invoke.cuestionario WHERE base_id = v_base);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER cuestionario_base_compat BEFORE INSERT ON invoke.cuestionario
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_cuestionario_base_compat();

-- ═════════════════════════════ C. Comentarios, links de prueba y presencia, del cuestionario ═════════════════════════════

ALTER TABLE invoke.comentario_cuestionario ADD COLUMN base_id bigint REFERENCES invoke.cuestionario_base;
ALTER TABLE invoke.link_prueba ADD COLUMN base_id bigint REFERENCES invoke.cuestionario_base;
UPDATE invoke.link_prueba l SET base_id = COALESCE(
  (SELECT q.base_id FROM invoke.cuestionario q WHERE q.id = l.cuestionario_id),
  (SELECT ec.base_id FROM invoke.estudio_cuestionario_vigente ec WHERE ec.estudio_id = l.estudio_id));
UPDATE invoke.comentario_cuestionario k SET base_id = COALESCE(
  (SELECT q.base_id FROM invoke.cuestionario q WHERE q.id = k.cuestionario_id),
  (SELECT l.base_id FROM invoke.link_prueba l WHERE l.id = k.link_prueba_id),
  (SELECT ec.base_id FROM invoke.estudio_cuestionario_vigente ec WHERE ec.estudio_id = k.estudio_id));
ALTER TABLE invoke.comentario_cuestionario ALTER COLUMN estudio_id DROP NOT NULL;
ALTER TABLE invoke.link_prueba ALTER COLUMN estudio_id DROP NOT NULL;
CREATE INDEX comentario_cuestionario_base_idx ON invoke.comentario_cuestionario (base_id, resuelto);
CREATE INDEX link_prueba_base_idx ON invoke.link_prueba (base_id, creado_en DESC);
COMMENT ON COLUMN invoke.comentario_cuestionario.base_id IS 'C106: el cuestionario comentado (lo pone la base)';
COMMENT ON COLUMN invoke.link_prueba.base_id IS 'C106: el cuestionario del link (lo pone la base)';

-- El cuestionario sale de la versión (o del link, en un comentario hecho desde el link; o del estudio, si no hay
-- versión). El de los comentarios corre después de comentario_cuestionario_controlar (por nombre), que copia la versión
-- del link.
CREATE FUNCTION invoke.tg_link_prueba_de_base() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.base_id := COALESCE(NEW.base_id,
    (SELECT base_id FROM invoke.cuestionario WHERE id = NEW.cuestionario_id),
    (SELECT base_id FROM invoke.estudio_cuestionario_vigente WHERE estudio_id = NEW.estudio_id));
  RETURN NEW;
END $$;
CREATE TRIGGER link_prueba_de_base BEFORE INSERT ON invoke.link_prueba
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_link_prueba_de_base();

CREATE FUNCTION invoke.tg_comentario_de_base() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.link_prueba_id IS NOT NULL THEN
    NEW.base_id := (SELECT base_id FROM invoke.link_prueba WHERE id = NEW.link_prueba_id);
  END IF;
  NEW.base_id := COALESCE(NEW.base_id,
    (SELECT base_id FROM invoke.cuestionario WHERE id = NEW.cuestionario_id),
    (SELECT base_id FROM invoke.estudio_cuestionario_vigente WHERE estudio_id = NEW.estudio_id));
  RETURN NEW;
END $$;
CREATE TRIGGER comentario_cuestionario_de_base BEFORE INSERT ON invoke.comentario_cuestionario
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_comentario_de_base();

-- Quién tiene abierto un cuestionario en el editor (el espejo de presencia_editor, de la 0035, por cuestionario).
CREATE TABLE invoke.presencia_cuestionario (
  base_id      bigint      NOT NULL REFERENCES invoke.cuestionario_base,
  usuario_uid  text        NOT NULL REFERENCES invoke.usuario,
  desde        timestamptz NOT NULL DEFAULT now(),
  visto_en     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (base_id, usuario_uid)
);
COMMENT ON TABLE invoke.presencia_cuestionario IS
  'C106: quién tiene abierto un cuestionario en el editor (C72 por cuestionario). Efímera: no es un hecho, no la lee ningún reporte.';

CREATE FUNCTION invoke.presencia_cuestionario_latir(p_base bigint, p_uid text)
RETURNS TABLE (usuario_uid text, nombre text, desde timestamptz, visto_en timestamptz)
LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO invoke.presencia_cuestionario AS p (base_id, usuario_uid) VALUES (p_base, p_uid)
  ON CONFLICT ON CONSTRAINT presencia_cuestionario_pkey DO UPDATE
    SET visto_en = now(),
        desde = CASE WHEN p.visto_en < now() - invoke.vencimiento_presencia_editor() THEN now() ELSE p.desde END;
  RETURN QUERY
    SELECT x.usuario_uid, coalesce(u.nombre, x.usuario_uid), x.desde, x.visto_en
    FROM invoke.presencia_cuestionario x LEFT JOIN invoke.usuario u ON u.uid = x.usuario_uid
    WHERE x.base_id = p_base AND x.usuario_uid <> p_uid
      AND x.visto_en >= now() - invoke.vencimiento_presencia_editor()
    ORDER BY x.desde;
END $$;

-- ═════════════════════════════ D. Con qué versión sigue cada entrevista (R106.2, R106.3, DI-266) ═════════════════════════════

-- Para todos los casos de un estudio: la versión del último encuesta_iniciada que la dice, salvo una reapertura
-- posterior (DI-241: la entrevista empieza de cero, con la vigente); sin ninguno que la diga (casos de antes de C106), la
-- de la última respuesta no nula, si no hubo reapertura; si no, la vigente del estudio.
CREATE FUNCTION invoke.cuestionarios_de_entrevista(p_estudio bigint)
RETURNS TABLE (caso_id bigint, cuestionario_id bigint)
LANGUAGE sql STABLE AS $$
  WITH ini AS (
    SELECT DISTINCT ON (e.caso_id) e.caso_id, e.id, (e.datos ->> 'cuestionario_id')::bigint AS q
    FROM invoke.evento e
    WHERE e.estudio_id = p_estudio AND e.tipo = 'encuesta_iniciada' AND e.datos ? 'cuestionario_id'
    ORDER BY e.caso_id, e.id DESC
  ), reab AS (
    SELECT e.caso_id, max(e.id) AS id FROM invoke.evento e
    WHERE e.estudio_id = p_estudio AND e.tipo = 'respuesta_descartada' AND e.datos ->> 'regla' = 'reapertura'
    GROUP BY e.caso_id
  ), legado AS (
    SELECT DISTINCT ON (r.caso_id) r.caso_id, r.cuestionario_id AS q
    FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id
    WHERE c.estudio_id = p_estudio AND r.valor IS NOT NULL AND r.valor <> 'null'::jsonb
    ORDER BY r.caso_id, r.id DESC
  )
  SELECT c.id, COALESCE(
    CASE WHEN ini.caso_id IS NOT NULL AND (reab.id IS NULL OR reab.id < ini.id) THEN ini.q END,
    CASE WHEN ini.caso_id IS NULL AND reab.id IS NULL THEN legado.q END,
    (SELECT v.id FROM invoke.cuestionario_vigente v WHERE v.estudio_id = p_estudio))
  FROM invoke.caso c
  LEFT JOIN ini ON ini.caso_id = c.id
  LEFT JOIN reab ON reab.caso_id = c.id
  LEFT JOIN legado ON legado.caso_id = c.id
  WHERE c.estudio_id = p_estudio
$$;

-- La misma regla para un caso.
CREATE FUNCTION invoke.cuestionario_de_entrevista(p_caso bigint) RETURNS bigint
LANGUAGE sql STABLE AS $$
  WITH ini AS (
    SELECT e.id, (e.datos ->> 'cuestionario_id')::bigint AS q FROM invoke.evento e
    WHERE e.caso_id = p_caso AND e.tipo = 'encuesta_iniciada' AND e.datos ? 'cuestionario_id'
    ORDER BY e.id DESC LIMIT 1
  ), reab AS (
    SELECT max(e.id) AS id FROM invoke.evento e
    WHERE e.caso_id = p_caso AND e.tipo = 'respuesta_descartada' AND e.datos ->> 'regla' = 'reapertura'
  ), legado AS (
    SELECT r.cuestionario_id AS q FROM invoke.respuesta r
    WHERE r.caso_id = p_caso AND r.valor IS NOT NULL AND r.valor <> 'null'::jsonb
    ORDER BY r.id DESC LIMIT 1
  )
  SELECT COALESCE(
    (SELECT ini.q FROM ini, reab WHERE reab.id IS NULL OR reab.id < ini.id),
    (SELECT legado.q FROM legado, reab WHERE reab.id IS NULL AND NOT EXISTS (SELECT 1 FROM ini)),
    (SELECT v.id FROM invoke.caso c JOIN invoke.cuestionario_vigente v ON v.estudio_id = c.estudio_id WHERE c.id = p_caso))
$$;

-- La base escribe la versión en cada encuesta_iniciada con caso (regla 3): lo que mande la aplicación no cuenta.
CREATE FUNCTION invoke.tg_evento_cuestionario() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_q bigint := invoke.cuestionario_de_entrevista(NEW.caso_id);
BEGIN
  NEW.datos := COALESCE(NEW.datos, '{}'::jsonb) - 'cuestionario_id';
  IF v_q IS NOT NULL THEN
    NEW.datos := NEW.datos || jsonb_build_object('cuestionario_id', v_q);
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_cuestionario() SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_cuestionario BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'encuesta_iniciada' AND NEW.caso_id IS NOT NULL)
  EXECUTE FUNCTION invoke.tg_evento_cuestionario();

-- ═════════════════════════════ E. Avisos y confirmación (R106.2, R106.3, DI-267) ═════════════════════════════

-- Las cuotas de entrevista del estudio que quedan sin su variable en esa definición: no está (borrada o renombrada), es
-- un enunciado (no tiene valor) o está oculta (una cuota activa no se llenaría nunca).
CREATE FUNCTION invoke.cuotas_sin_variable(p_estudio bigint, p_definicion jsonb)
RETURNS TABLE (cuota_id bigint, nombre text, variable text, motivo text)
LANGUAGE sql STABLE AS $$
  WITH preguntas AS (
    SELECT x ->> 'id' AS id, x ->> 'tipo' AS tipo, COALESCE((x ->> 'oculta')::boolean, false) AS oculta
    FROM jsonb_path_query(COALESCE(p_definicion, '{}'::jsonb), 'lax $.bloques[*].pantallas[*].preguntas[*]') x
  )
  SELECT q.id, q.nombre, v,
         CASE WHEN p.id IS NULL THEN 'no_esta' WHEN p.tipo = 'enunciado' THEN 'enunciado' ELSE 'oculta' END
  FROM invoke.cuota q
  CROSS JOIN LATERAL unnest(invoke.condicion_variables(q.condicion)) v
  LEFT JOIN LATERAL (SELECT * FROM preguntas p WHERE p.id = invoke.pregunta_de_variable(v) LIMIT 1) p ON true
  WHERE q.estudio_id = p_estudio AND q.momento = 'entrevista'
    AND (p.id IS NULL OR p.tipo = 'enunciado' OR (p.oculta AND q.activa))
  ORDER BY q.nombre, q.id, v
$$;

CREATE FUNCTION invoke.cuotas_sin_variable_json(p_estudio bigint, p_definicion jsonb) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT COALESCE(jsonb_agg(jsonb_build_object('cuota_id', s.cuota_id, 'nombre', s.nombre, 'variable', s.variable,
                                               'motivo', s.motivo) ORDER BY s.nombre, s.cuota_id, s.variable), '[]'::jsonb)
  FROM invoke.cuotas_sin_variable(p_estudio, p_definicion) s
$$;

-- Un cuestionario y la versión que regiría: la última publicada o, si no tiene, la última (un borrador).
CREATE FUNCTION invoke.cuestionario_resumen(p_base bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object('base_id', b.id, 'nombre', b.nombre, 'cuestionario_id', v.id, 'version', v.version,
                            'publicada', v.publicado_en IS NOT NULL)
  FROM invoke.cuestionario_base b
  LEFT JOIN LATERAL (SELECT q.id, q.version, q.publicado_en FROM invoke.cuestionario q WHERE q.base_id = b.id
                     ORDER BY q.publicado_en IS NULL, q.version DESC LIMIT 1) v ON true
  WHERE b.id = p_base
$$;

-- R106.2: el aviso antes de cambiar el cuestionario de un estudio. Las entrevistas del estudio con el anterior (casos
-- con encuesta empezada o con respuestas cuya versión es del cuestionario de ahora), si la base va a mezclar dos
-- estructuras y las cuotas de entrevista que quedarían sin su variable. La huella no lleva el conteo de entrevistas
-- (en campo cambia a cada rato): cambia si cambia el cuestionario de antes o el de después, o las cuotas del aviso.
CREATE FUNCTION invoke.aviso_usar_cuestionario(p_estudio bigint, p_base bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_antes   bigint;
  v_def     jsonb;
  v_n       integer := 0;
  v_cuotas  jsonb := '[]'::jsonb;
  v_res     jsonb;
  v_ant     jsonb;
  v_des     jsonb;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM invoke.estudio WHERE id = p_estudio) THEN
    RAISE EXCEPTION 'estudio inexistente: %', p_estudio;
  END IF;
  IF p_base IS NOT NULL AND NOT EXISTS (SELECT 1 FROM invoke.cuestionario_base WHERE id = p_base) THEN
    RAISE EXCEPTION 'cuestionario inexistente: %', p_base;
  END IF;
  SELECT base_id INTO v_antes FROM invoke.estudio_cuestionario_vigente WHERE estudio_id = p_estudio;
  v_ant := CASE WHEN v_antes IS NULL THEN NULL ELSE invoke.cuestionario_resumen(v_antes) END;
  v_des := CASE WHEN p_base IS NULL THEN NULL ELSE invoke.cuestionario_resumen(p_base) END;
  IF v_antes IS NOT NULL THEN
    SELECT count(*) INTO v_n
    FROM invoke.cuestionarios_de_entrevista(p_estudio) x
    JOIN invoke.cuestionario q ON q.id = x.cuestionario_id AND q.base_id = v_antes
    WHERE EXISTS (SELECT 1 FROM invoke.evento e WHERE e.caso_id = x.caso_id AND e.tipo = 'encuesta_iniciada')
       OR EXISTS (SELECT 1 FROM invoke.respuesta r WHERE r.caso_id = x.caso_id);
  END IF;
  IF p_base IS NOT NULL THEN
    SELECT q.definicion INTO v_def FROM invoke.cuestionario q WHERE q.id = (v_des ->> 'cuestionario_id')::bigint;
    v_cuotas := invoke.cuotas_sin_variable_json(p_estudio, v_def);
  END IF;
  v_res := jsonb_build_object('estudio_id', p_estudio, 'antes', v_ant, 'despues', v_des, 'entrevistas_con_anterior', v_n,
                              'mezcla', v_n > 0 AND v_antes IS DISTINCT FROM p_base AND p_base IS NOT NULL,
                              'cuotas_sin_variable', v_cuotas);
  RETURN v_res || jsonb_build_object('huella', md5(jsonb_build_array(v_ant, v_des, v_cuotas)::text));
END $$;

-- R106.2: cambiar el cuestionario de un estudio. Solo administración; con la huella del aviso que se confirmó (si algo
-- cambió en el medio, se rechaza y se vuelve a mirar el aviso). Un estudio activo o pausado no queda sin cuestionario
-- ni con uno sin versión publicada. Deja estudio_modificado con lo que dijo el aviso.
CREATE FUNCTION invoke.usar_cuestionario(p_uid text, p_estudio bigint, p_base bigint, p_huella text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v_estado text;
  v_antes  bigint;
  v_aviso  jsonb;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración elige el cuestionario de un estudio' USING ERRCODE = 'insufficient_privilege';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.estudio_cuestionario:' || p_estudio, 0));
  SELECT estado INTO v_estado FROM invoke.estudio WHERE id = p_estudio;
  IF v_estado IS NULL THEN
    RAISE EXCEPTION 'estudio inexistente: %', p_estudio;
  END IF;
  SELECT base_id INTO v_antes FROM invoke.estudio_cuestionario_vigente WHERE estudio_id = p_estudio;
  IF v_antes IS NOT DISTINCT FROM p_base THEN
    RAISE EXCEPTION 'el estudio ya usa ese cuestionario';
  END IF;
  IF p_base IS NULL AND v_estado IN ('activo', 'pausado') THEN
    RAISE EXCEPTION 'un estudio % no puede quedar sin cuestionario: elegí el que pasa a usar', v_estado;
  END IF;
  IF p_base IS NOT NULL AND v_estado IN ('activo', 'pausado')
     AND NOT EXISTS (SELECT 1 FROM invoke.cuestionario WHERE base_id = p_base AND publicado_en IS NOT NULL) THEN
    RAISE EXCEPTION 'el cuestionario «%» no tiene ninguna versión publicada: un estudio % no puede usarlo',
      (SELECT nombre FROM invoke.cuestionario_base WHERE id = p_base), v_estado;
  END IF;
  v_aviso := invoke.aviso_usar_cuestionario(p_estudio, p_base);
  IF p_huella IS DISTINCT FROM v_aviso ->> 'huella' THEN
    RAISE EXCEPTION 'el aviso cambió desde que lo viste: volvé a mirarlo antes de confirmar';
  END IF;
  INSERT INTO invoke.estudio_cuestionario (estudio_id, base_id, autor) VALUES (p_estudio, p_base, p_uid);
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('estudio_modificado', p_estudio, p_uid, jsonb_build_object(
    'accion', 'cuestionario', 'antes', v_aviso -> 'antes', 'despues', v_aviso -> 'despues',
    'entrevistas_con_anterior', v_aviso -> 'entrevistas_con_anterior', 'mezcla', v_aviso -> 'mezcla',
    'cuotas_sin_variable', v_aviso -> 'cuotas_sin_variable'));
  RETURN v_aviso;
END $$;

-- R106.3: el aviso antes de publicar: los estudios que usan el cuestionario, cuáles están en campo (activo) y, por
-- estudio, las cuotas de entrevista que quedarían sin su variable con esta versión.
CREATE FUNCTION invoke.aviso_publicar(p_version bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  q        invoke.cuestionario;
  v_est    jsonb;
  v_nombre text;
BEGIN
  SELECT * INTO q FROM invoke.cuestionario WHERE id = p_version;
  IF q.id IS NULL THEN
    RAISE EXCEPTION 'cuestionario inexistente: %', p_version;
  END IF;
  SELECT nombre INTO v_nombre FROM invoke.cuestionario_base WHERE id = q.base_id;
  SELECT COALESCE(jsonb_agg(jsonb_build_object(
           'id', e.id, 'codigo', e.codigo, 'nombre', e.nombre, 'estado', e.estado, 'en_campo', e.estado = 'activo',
           'cuotas_sin_variable', invoke.cuotas_sin_variable_json(e.id, q.definicion)) ORDER BY e.codigo, e.id), '[]'::jsonb)
    INTO v_est
  FROM invoke.estudio_cuestionario_vigente ec JOIN invoke.estudio e ON e.id = ec.estudio_id
  WHERE ec.base_id = q.base_id;
  RETURN jsonb_build_object('cuestionario_id', q.id, 'base_id', q.base_id, 'nombre', v_nombre, 'version', q.version,
                            'estudios', v_est,
                            'huella', md5(jsonb_build_array(q.id, q.revision, v_est)::text));
END $$;

-- R106.3: publicar. Administración o investigación (los roles de la ruta). Con la huella del aviso confirmado; sin
-- usuario ni huella es una llamada interna (los scripts): la aplicación ya puede escribir publicado_en, así que esto no
-- es una barrera sino el camino que deja el rastro. Un estudio_modificado en cada estudio que lo usa.
CREATE FUNCTION invoke.publicar_cuestionario(p_uid text, p_version bigint, p_huella text) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  q       invoke.cuestionario;
  v_aviso jsonb;
  v_e     jsonb;
BEGIN
  IF p_uid IS NOT NULL AND NOT EXISTS (SELECT 1 FROM invoke.usuario u WHERE u.uid = p_uid AND u.activo
                                         AND u.roles && ARRAY['administrador', 'investigador']) THEN
    RAISE EXCEPTION 'solo administración o investigación publican un cuestionario' USING ERRCODE = 'insufficient_privilege';
  END IF;
  SELECT * INTO q FROM invoke.cuestionario WHERE id = p_version FOR UPDATE;
  IF q.id IS NULL THEN
    RAISE EXCEPTION 'cuestionario inexistente: %', p_version;
  END IF;
  IF q.publicado_en IS NOT NULL THEN
    RAISE EXCEPTION 'esa versión ya está publicada';
  END IF;
  v_aviso := invoke.aviso_publicar(p_version);
  IF p_huella IS NOT NULL AND p_huella <> v_aviso ->> 'huella' THEN
    RAISE EXCEPTION 'el aviso cambió desde que lo viste: volvé a mirarlo antes de confirmar';
  END IF;
  UPDATE invoke.cuestionario SET publicado_en = now() WHERE id = p_version;
  FOR v_e IN SELECT x FROM jsonb_array_elements(v_aviso -> 'estudios') x LOOP
    INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
    VALUES ('estudio_modificado', (v_e ->> 'id')::bigint, p_uid, jsonb_build_object(
      'accion', 'cuestionario_publicado', 'base_id', q.base_id, 'nombre', v_aviso ->> 'nombre',
      'cuestionario_id', q.id, 'version', q.version, 'cuotas_sin_variable', v_e -> 'cuotas_sin_variable'));
  END LOOP;
  RETURN v_aviso;
END $$;

-- Una cuota nueva se controla contra la última versión del cuestionario que usa el estudio (cuerpo de la 0043).
CREATE OR REPLACE FUNCTION invoke.tg_cuota_tipos_permitidos() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  def jsonb;
  v text;
  q jsonb;
BEGIN
  IF TG_OP = 'UPDATE' AND NOT NEW.activa AND NEW.condicion IS NOT DISTINCT FROM OLD.condicion THEN
    RETURN NEW;
  END IF;
  SELECT c.definicion INTO def FROM invoke.estudio_cuestionario_vigente ec
  JOIN invoke.cuestionario c ON c.base_id = ec.base_id
  WHERE ec.estudio_id = NEW.estudio_id ORDER BY c.version DESC LIMIT 1;
  IF def IS NULL THEN
    RETURN NEW;
  END IF;
  FOREACH v IN ARRAY invoke.condicion_variables(NEW.condicion) LOOP
    SELECT x INTO q FROM jsonb_path_query(def, 'strict $.bloques[*].pantallas[*].preguntas[*]') x
     WHERE x ->> 'id' = invoke.pregunta_de_variable(v) LIMIT 1;
    IF q ->> 'tipo' = 'enunciado' THEN
      RAISE EXCEPTION 'una cuota no puede usar %: es un enunciado, que no tiene valor', v
        USING ERRCODE = 'check_violation';
    END IF;
    IF q ->> 'tipo' IN ('ranking', 'suma', 'tabla') OR (q ->> 'tipo' = 'grilla' AND q ->> 'tipo_celda' = 'multiple') THEN
      RAISE EXCEPTION 'una cuota no puede usar % (%): las preguntas ranking, suma, tabla y las grillas múltiples no entran en cuotas',
        v, CASE WHEN q ->> 'tipo' = 'grilla' THEN 'grilla múltiple' ELSE q ->> 'tipo' END
        USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.activa AND COALESCE((q ->> 'oculta')::boolean, false) THEN
      RAISE EXCEPTION 'la cuota «%» no puede usar %: la pregunta % está oculta en el cuestionario y la cuota no se llenaría nunca',
        NEW.nombre, v, q ->> 'id'
        USING ERRCODE = 'check_violation';
    END IF;
  END LOOP;
  RETURN NEW;
END $$;

-- ═════════════════════════════ F. Quién ejecuta como el dueño ═════════════════════════════
-- El disparador de compatibilidad crea el cuestionario y escribe estudio_cuestionario, que la aplicación no puede
-- escribir; usar_cuestionario y publicar_cuestionario miran el rol antes. Las demás corren con los privilegios de quien
-- llama (la aplicación lee todo lo que leen).
ALTER FUNCTION invoke.tg_cuestionario_base_compat() SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.usar_cuestionario(text, bigint, bigint, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.publicar_cuestionario(text, bigint, text) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ═════════════════════════════ G. Accesos (también en db/accesos_esperados.txt) ═════════════════════════════
-- estudio_cuestionario: la aplicación solo la lee (la escriben usar_cuestionario y el disparador de compatibilidad).
GRANT SELECT, INSERT, UPDATE ON invoke.cuestionario_base TO invoke_app;
GRANT USAGE ON SEQUENCE invoke.cuestionario_base_id_seq TO invoke_app;
GRANT SELECT ON invoke.cuestionario_base, invoke.estudio_cuestionario, invoke.estudio_cuestionario_vigente TO invoke_app, invoke_lectura;
GRANT SELECT, INSERT, UPDATE, DELETE ON invoke.presencia_cuestionario TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.presencia_cuestionario_latir(bigint, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.cuestionarios_de_entrevista(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.cuestionario_de_entrevista(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.cuotas_sin_variable(bigint, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.cuotas_sin_variable_json(bigint, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.cuestionario_resumen(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.aviso_usar_cuestionario(bigint, bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.usar_cuestionario(text, bigint, bigint, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.aviso_publicar(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.publicar_cuestionario(text, bigint, text) TO invoke_app;

-- ═════════════════════════════ H. La comparación con la foto de antes ═════════════════════════════
-- Cada estudio sigue con la misma versión vigente (id y número), su cuestionario tiene las versiones que tenía el
-- estudio, y sus respuestas, casos con respuestas y completas son las mismas. Si no, la migración entera se deshace.
DO $$
DECLARE
  v_mal text;
BEGIN
  SELECT string_agg(format('%s (vigente %s v%s → %s v%s)', a.estudio_id, a.vigente_id, a.vigente_version, v.id, v.version),
                    ', ' ORDER BY a.estudio_id)
    INTO v_mal
  FROM c106_antes a
  LEFT JOIN invoke.cuestionario_vigente v ON v.estudio_id = a.estudio_id
  WHERE a.vigente_id IS DISTINCT FROM v.id OR a.vigente_version IS DISTINCT FROM v.version
     OR a.versiones <> (SELECT count(*) FROM invoke.cuestionario q JOIN invoke.estudio_cuestionario_vigente ec
                          ON ec.base_id = q.base_id WHERE ec.estudio_id = a.estudio_id)
     OR a.respuestas <> (SELECT count(*) FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id
                           WHERE c.estudio_id = a.estudio_id AND r.id <= a.hasta_respuesta)
     OR a.entrevistas <> (SELECT count(DISTINCT r.caso_id) FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id
                            WHERE c.estudio_id = a.estudio_id AND r.id <= a.hasta_respuesta)
     OR a.completas <> invoke.c106_completas(a.estudio_id, a.hasta_evento);
  IF v_mal IS NOT NULL THEN
    RAISE EXCEPTION 'C106: estos estudios cambiaron de cuestionario o de conteos al migrar: %', v_mal;
  END IF;
END $$;

DROP FUNCTION invoke.c106_completas(bigint, bigint);
