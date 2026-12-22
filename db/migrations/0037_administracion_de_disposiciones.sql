-- 0037: C80 de specs/INVOKE 2 — C70 a C80 editor de cuestionarios, lista negra y diccionario.md
-- La administración de disposiciones: clonar la versión vigente, editar el borrador, publicar.
--
--   * Una versión publicada no se edita (R80.8): `invoke.tg_diccionario_inmutable` rechaza UPDATE y
--     DELETE sobre las tablas del diccionario. Una corrección es otra versión.
--   * El borrador (`invoke.diccionario_borrador`) es uno por vez y no es un hecho: un documento de
--     trabajo, como el borrador del cuestionario. Guarda las disposiciones de la versión de la que
--     partió, con lo que se puede cambiar (etiqueta, comportamiento, símbolo, visible para el
--     encuestador) y la marca `incluida` (R80.4). Códigos nuevos no: la pantalla no los crea.
--   * Antes de publicar, la base valida (R80.6): `invoke.problemas_diccionario` devuelve los problemas
--     en castellano, y `invoke.publicar_diccionario` se niega a publicar si hay alguno. Lo que el
--     código nombra por número no se saca (R80.5, `invoke.disposiciones_obligatorias`).
--   * Quién publicó y cuándo queda en `invoke.version_diccionario` (R80.9).
--   * Los estudios nuevos arrancan con la última versión publicada (R80.2): la columna
--     `estudio.version_diccionario` toma por defecto `invoke.ultima_version_diccionario()`. Los que
--     ya existen conservan la suya.
--   * La versión 2 (R80.10): la 1 sin los estados extendidos 13 a 17. La 18 «Corregir» queda.
--     Por eso el cierre de un caso sin teléfono discable (C11), que usaba un extendido que cierra,
--     pasa a la 20 «Filtrada» con un origen propio, `no_discable`, que valida el validador de eventos.

-- ─────────────────────────── versiones: quién y cuándo ───────────────────────────
ALTER TABLE invoke.version_diccionario
  ADD COLUMN basada_en    integer REFERENCES invoke.version_diccionario,
  ADD COLUMN publicada_por text,
  ADD COLUMN publicada_en  timestamptz;
UPDATE invoke.version_diccionario SET publicada_por = 'migracion_0002', publicada_en = '2026-11-18 00:00-03' WHERE version = 1;
ALTER TABLE invoke.version_diccionario
  ALTER COLUMN publicada_por SET NOT NULL,
  ALTER COLUMN publicada_en SET NOT NULL,
  ALTER COLUMN publicada_en SET DEFAULT now();

CREATE FUNCTION invoke.ultima_version_diccionario() RETURNS integer LANGUAGE sql STABLE AS $$
  SELECT max(version) FROM invoke.version_diccionario
$$;
ALTER TABLE invoke.estudio ALTER COLUMN version_diccionario SET DEFAULT invoke.ultima_version_diccionario();

-- ─────────────────────────── una versión publicada no se edita (R80.8) ───────────────────────────
CREATE FUNCTION invoke.tg_diccionario_inmutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'una versión publicada del diccionario no se edita: se clona y se publica otra';
END $$;
CREATE TRIGGER diccionario_inmutable BEFORE UPDATE OR DELETE ON invoke.disposicion_telefono
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_diccionario_inmutable();
CREATE TRIGGER diccionario_inmutable BEFORE UPDATE OR DELETE ON invoke.disposicion_encuesta
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_diccionario_inmutable();
CREATE TRIGGER diccionario_inmutable BEFORE UPDATE OR DELETE ON invoke.regla_reintento_defecto
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_diccionario_inmutable();
CREATE TRIGGER diccionario_inmutable BEFORE UPDATE OR DELETE ON invoke.version_diccionario
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_diccionario_inmutable();

-- ─────────────────────────── lo que no se saca (R80.5) ───────────────────────────
-- Lo que el código (Python, JS o SQL) nombra por número. Sin alguna, algo deja de funcionar.
CREATE FUNCTION invoke.disposiciones_obligatorias()
RETURNS TABLE (tabla text, codigo smallint, porque text) LANGUAGE sql IMMUTABLE AS $$
  VALUES
    ('telefono', 1::smallint, 'es el estado interno de un caso sin llamar'),
    ('telefono', 2::smallint, 'es el estado interno de una llamada en curso'),
    ('telefono', 3::smallint, 'la registra el sistema cuando da ocupado'),
    ('telefono', 4::smallint, 'es la única que habilita la encuesta'),
    ('telefono', 5::smallint, 'pone el número en la lista negra en el acto'),
    ('telefono', 6::smallint, 'la registra el sistema cuando no contestan'),
    ('telefono', 7::smallint, 'la registra el sistema cuando el número está fuera de servicio'),
    ('telefono', 8::smallint, 'la registra el sistema cuando la línea está desconectada'),
    ('telefono', 9::smallint, 'la elige el encuestador desde el puesto (contestador)'),
    ('telefono', 30::smallint, 'la registra el discador cuando abandona una llamada'),
    ('telefono', 31::smallint, 'la registra el discador cuando detecta un contestador'),
    ('telefono', 32::smallint, 'la produce la revisión de una 31'),
    ('encuesta', 1::smallint, 'es el estado interno de un caso disponible'),
    ('encuesta', 2::smallint, 'es el estado interno de una encuesta en curso'),
    ('encuesta', 3::smallint, 'es la completa: la cuentan las cuotas y los reportes'),
    ('encuesta', 4::smallint, 'es una de las salidas de «Calificar encuesta» en el puesto'),
    ('encuesta', 5::smallint, 'es la que agenda: la base le exige la ventana'),
    ('encuesta', 6::smallint, 'la pone el sistema cuando la cuota está llena'),
    ('encuesta', 7::smallint, 'es la parcial: la que la supervisión promueve a completa'),
    ('encuesta', 8::smallint, 'es una de las salidas de «Calificar encuesta» en el puesto'),
    ('encuesta', 20::smallint, 'cierra los casos sin teléfono discable (C11)'),
    ('encuesta', 22::smallint, 'es una de las salidas de «Calificar encuesta» en el puesto')
$$;

-- ─────────────────────────── el borrador ───────────────────────────
CREATE TABLE invoke.diccionario_borrador (
  id              bigserial   PRIMARY KEY,
  basada_en       integer     NOT NULL REFERENCES invoke.version_diccionario,
  -- Las filas de la versión base, con `incluida` y lo editado. Arrays de objetos con las mismas
  -- claves que las columnas de disposicion_telefono y disposicion_encuesta.
  telefono        jsonb       NOT NULL CHECK (jsonb_typeof(telefono) = 'array'),
  encuesta        jsonb       NOT NULL CHECK (jsonb_typeof(encuesta) = 'array'),
  creado_por      text        NOT NULL,
  creado_en       timestamptz NOT NULL DEFAULT now(),
  actualizado_por text        NOT NULL,
  actualizado_en  timestamptz NOT NULL DEFAULT now(),
  revision        integer     NOT NULL DEFAULT 1
);
-- Uno por vez: dos borradores publicados en paralelo se pisarían el número de versión.
CREATE UNIQUE INDEX diccionario_borrador_uno ON invoke.diccionario_borrador ((true));
COMMENT ON TABLE invoke.diccionario_borrador IS
  'C80: el borrador de la próxima versión del diccionario. No es un hecho: se edita, se descarta o se publica.';

-- Clona una versión publicada (la última, si no se dice).
CREATE FUNCTION invoke.clonar_diccionario(p_autor text, p_version integer DEFAULT NULL)
RETURNS invoke.diccionario_borrador LANGUAGE plpgsql AS $$
DECLARE
  v_base integer := COALESCE(p_version, invoke.ultima_version_diccionario());
  b      invoke.diccionario_borrador;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM invoke.version_diccionario WHERE version = v_base) THEN
    RAISE EXCEPTION 'la versión % del diccionario no existe', v_base;
  END IF;
  IF EXISTS (SELECT 1 FROM invoke.diccionario_borrador) THEN
    RAISE EXCEPTION 'ya hay un borrador del diccionario: publicalo o descartalo antes de clonar otra versión';
  END IF;
  INSERT INTO invoke.diccionario_borrador (basada_en, telefono, encuesta, creado_por, actualizado_por)
  SELECT v_base,
         (SELECT jsonb_agg(to_jsonb(t) - 'version_diccionario' || '{"incluida": true}' ORDER BY t.codigo)
            FROM invoke.disposicion_telefono t WHERE t.version_diccionario = v_base),
         (SELECT jsonb_agg(to_jsonb(d) - 'version_diccionario' || '{"incluida": true}' ORDER BY d.codigo)
            FROM invoke.disposicion_encuesta d WHERE d.version_diccionario = v_base),
         p_autor, p_autor
  RETURNING * INTO b;
  RETURN b;
END $$;

-- ─────────────────────────── la validación (R80.6) ───────────────────────────
-- Los problemas de un borrador, en castellano. Vacío: se puede publicar.
CREATE FUNCTION invoke.problemas_diccionario(p_borrador bigint)
RETURNS TABLE (problema text) LANGUAGE plpgsql STABLE AS $$
DECLARE
  b invoke.diccionario_borrador;
BEGIN
  SELECT * INTO b FROM invoke.diccionario_borrador WHERE id = p_borrador;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'no hay un borrador % del diccionario', p_borrador;
  END IF;
  RETURN QUERY
  WITH filas AS (
    SELECT 'telefono' AS tabla, x FROM jsonb_array_elements(b.telefono) x
    UNION ALL
    SELECT 'encuesta', x FROM jsonb_array_elements(b.encuesta) x
  ), f AS (
    SELECT tabla, (x ->> 'codigo')::smallint AS codigo, x ->> 'etiqueta' AS etiqueta,
           (x ->> 'comportamiento')::smallint AS comportamiento, x ->> 'simbolo' AS simbolo,
           COALESCE((x ->> 'incluida')::boolean, true) AS incluida,
           COALESCE((x ->> 'es_estado_interno')::boolean, false) AS interno,
           x ->> 'efecto_caso' AS efecto, x ->> 'estado' AS estado
    FROM filas
  ), base AS (
    SELECT 'telefono' AS tabla, codigo, etiqueta, comportamiento, es_estado_interno AS interno
      FROM invoke.disposicion_telefono WHERE version_diccionario = b.basada_en
    UNION ALL
    SELECT 'encuesta', codigo, etiqueta, comportamiento, es_estado_interno
      FROM invoke.disposicion_encuesta WHERE version_diccionario = b.basada_en
  ), nombre AS (
    SELECT f.*, CASE f.tabla WHEN 'telefono' THEN 'de teléfono' ELSE 'de encuesta' END AS de
    FROM f
  )
  -- R80.5: lo que el código nombra por número.
  SELECT format('Falta la disposición %s %s «%s»: no se puede sacar porque %s.',
                CASE o.tabla WHEN 'telefono' THEN 'de teléfono' ELSE 'de encuesta' END, o.codigo,
                COALESCE(ba.etiqueta, '?'), o.porque)
  FROM invoke.disposiciones_obligatorias() o
  LEFT JOIN f ON f.tabla = o.tabla AND f.codigo = o.codigo
  LEFT JOIN base ba ON ba.tabla = o.tabla AND ba.codigo = o.codigo
  WHERE f.codigo IS NULL OR NOT f.incluida
  UNION ALL
  -- Códigos que no estaban: esta pantalla no los agrega ni renumera.
  SELECT format('La disposición %s %s no está en la versión %s: esta pantalla no agrega ni renumera códigos.', n.de, n.codigo, b.basada_en)
  FROM nombre n WHERE NOT EXISTS (SELECT 1 FROM base ba WHERE ba.tabla = n.tabla AND ba.codigo = n.codigo)
  UNION ALL
  SELECT format('La disposición %s %s está dos veces.', n.de, n.codigo)
  FROM nombre n GROUP BY n.de, n.codigo HAVING count(*) > 1
  UNION ALL
  SELECT format('La disposición %s %s no tiene etiqueta.', n.de, n.codigo)
  FROM nombre n WHERE n.incluida AND COALESCE(btrim(n.etiqueta), '') = ''
  UNION ALL
  -- R80.3: los cuatro comportamientos que existen.
  SELECT format('La disposición %s %s «%s» tiene un comportamiento que no existe (%s): se elige entre 10 Continúa, 20 Termina, 21 Termina y explica y 22 Termina y agenda.',
                n.de, n.codigo, n.etiqueta, COALESCE(n.comportamiento::text, 'vacío'))
  FROM nombre n WHERE n.incluida AND (n.comportamiento IS NULL OR n.comportamiento NOT IN (SELECT codigo FROM invoke.comportamiento))
  UNION ALL
  SELECT format('La disposición %s %s «%s» tiene un símbolo de cálculo que no existe (%s): en teléfono se usa UD o AB, o ninguno.', n.de, n.codigo, n.etiqueta, n.simbolo)
  FROM nombre n WHERE n.incluida AND n.tabla = 'telefono' AND n.simbolo IS NOT NULL AND n.simbolo NOT IN ('UD', 'AB')
  UNION ALL
  SELECT format('La disposición %s %s «%s» tiene un símbolo de cálculo que no existe (%s): en encuesta se usa C, I, R, NC o NE, o ninguno.', n.de, n.codigo, n.etiqueta, n.simbolo)
  FROM nombre n WHERE n.incluida AND n.tabla = 'encuesta' AND n.simbolo IS NOT NULL AND n.simbolo NOT IN ('C', 'I', 'R', 'NC', 'NE')
  UNION ALL
  -- Los estados internos no se tocan.
  SELECT format('La disposición %s %s es un estado interno: no se le cambia el comportamiento.', n.de, n.codigo)
  FROM nombre n JOIN base ba ON ba.tabla = n.tabla AND ba.codigo = n.codigo
  WHERE ba.interno AND n.comportamiento IS DISTINCT FROM ba.comportamiento
  UNION ALL
  -- Solo la 4 «Contesta» habilita la encuesta: sigue siendo 10 Continúa, y ninguna otra de teléfono lo es.
  SELECT 'La disposición de teléfono 4 «Contesta» tiene que ser 10 Continúa: es la única que abre el cuestionario.'
  FROM nombre n WHERE n.tabla = 'telefono' AND n.codigo = 4 AND n.comportamiento IS DISTINCT FROM 10
  UNION ALL
  SELECT format('La disposición de teléfono %s «%s» no puede ser 10 Continúa: solo la 4 «Contesta» sigue a la encuesta.', n.codigo, n.etiqueta)
  FROM nombre n WHERE n.incluida AND n.tabla = 'telefono' AND n.codigo <> 4 AND NOT n.interno AND n.comportamiento = 10
  UNION ALL
  SELECT format('La disposición de teléfono %s «%s» no puede ser 22 Termina y agenda: se agenda desde la encuesta.', n.codigo, n.etiqueta)
  FROM nombre n WHERE n.incluida AND n.tabla = 'telefono' AND n.comportamiento = 22
  UNION ALL
  -- 22 Termina y agenda es la que agenda (la base le exige la ventana), y nada más.
  SELECT format('La disposición de encuesta %s «%s» no puede ser 22 Termina y agenda: no agenda el caso.', n.codigo, n.etiqueta)
  FROM nombre n WHERE n.incluida AND n.tabla = 'encuesta' AND n.comportamiento = 22 AND n.efecto IS DISTINCT FROM 'agendar'
  UNION ALL
  SELECT format('La disposición de encuesta %s «%s» agenda el caso: tiene que ser 22 Termina y agenda.', n.codigo, n.etiqueta)
  FROM nombre n WHERE n.incluida AND n.tabla = 'encuesta' AND n.efecto = 'agendar' AND n.comportamiento IS DISTINCT FROM 22;
END $$;

-- ─────────────────────────── publicar (R80.1, R80.9) ───────────────────────────
CREATE FUNCTION invoke.publicar_diccionario(p_borrador bigint, p_autor text, p_motivo text)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
  b          invoke.diccionario_borrador;
  v_version  integer;
  v_problemas text;
BEGIN
  IF COALESCE(btrim(p_autor), '') = '' THEN
    RAISE EXCEPTION 'publicar exige autor';
  END IF;
  IF COALESCE(btrim(p_motivo), '') = '' THEN
    RAISE EXCEPTION 'contá en una línea qué cambia en esta versión';
  END IF;
  SELECT * INTO b FROM invoke.diccionario_borrador WHERE id = p_borrador FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'no hay un borrador % del diccionario', p_borrador;
  END IF;
  SELECT string_agg('• ' || problema, E'\n') INTO v_problemas FROM invoke.problemas_diccionario(p_borrador);
  IF v_problemas IS NOT NULL THEN
    RAISE EXCEPTION E'La versión no se publica:\n%', v_problemas;
  END IF;

  -- La tabla se toma entera: dos publicaciones no comparten número.
  LOCK TABLE invoke.version_diccionario IN EXCLUSIVE MODE;
  v_version := invoke.ultima_version_diccionario() + 1;
  INSERT INTO invoke.version_documento (documento, version, fecha, motivo)
  VALUES ('diccionario', v_version, current_date, btrim(p_motivo));
  INSERT INTO invoke.version_diccionario (version, basada_en, publicada_por, publicada_en)
  VALUES (v_version, b.basada_en, p_autor, now());

  INSERT INTO invoke.disposicion_telefono
    (version_diccionario, codigo, etiqueta, comportamiento, estado, cuenta_intento, es_estado_interno, simbolo,
     activa_sustituto, equivalente_cdr, sin_equivalente)
  SELECT v_version, x.codigo, btrim(x.etiqueta), x.comportamiento, x.estado, x.cuenta_intento, x.es_estado_interno,
         NULLIF(x.simbolo, ''), x.activa_sustituto, x.equivalente_cdr, x.sin_equivalente
  FROM jsonb_to_recordset(b.telefono) AS x (codigo smallint, etiqueta text, comportamiento smallint, estado text,
       cuenta_intento boolean, es_estado_interno boolean, simbolo text, activa_sustituto boolean, equivalente_cdr text,
       sin_equivalente boolean, incluida boolean)
  WHERE COALESCE(x.incluida, true);

  INSERT INTO invoke.disposicion_encuesta
    (version_diccionario, codigo, etiqueta, comportamiento, final, es_estado_interno, extendido, simbolo, efecto_caso,
     activa_sustituto, visible_encuestador, equivalente_cdr, sin_equivalente)
  SELECT v_version, x.codigo, btrim(x.etiqueta), x.comportamiento, x.final, x.es_estado_interno, x.extendido,
         NULLIF(x.simbolo, ''), x.efecto_caso, x.activa_sustituto, x.visible_encuestador, x.equivalente_cdr, x.sin_equivalente
  FROM jsonb_to_recordset(b.encuesta) AS x (codigo smallint, etiqueta text, comportamiento smallint, final boolean,
       es_estado_interno boolean, extendido boolean, simbolo text, efecto_caso text, activa_sustituto boolean,
       visible_encuestador boolean, equivalente_cdr text, sin_equivalente boolean, incluida boolean)
  WHERE COALESCE(x.incluida, true);

  -- Las reglas de reintento por defecto siguen a las disposiciones de teléfono que quedaron.
  INSERT INTO invoke.regla_reintento_defecto (version_diccionario, codigo_telefono, espera_min, tope, ventana)
  SELECT v_version, r.codigo_telefono, r.espera_min, r.tope, r.ventana
  FROM invoke.regla_reintento_defecto r
  WHERE r.version_diccionario = b.basada_en
    AND EXISTS (SELECT 1 FROM invoke.disposicion_telefono t WHERE t.version_diccionario = v_version AND t.codigo = r.codigo_telefono);

  DELETE FROM invoke.diccionario_borrador WHERE id = p_borrador;
  RETURN v_version;
END $$;
ALTER FUNCTION invoke.publicar_diccionario(bigint, text, text) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── la versión 2 (R80.10) ───────────────────────────
-- La 1 sin los estados extendidos 13 a 17, que hoy sobran. La 18 «Corregir» queda.
DO $$
DECLARE
  b invoke.diccionario_borrador;
BEGIN
  b := invoke.clonar_diccionario('migracion_0037', 1);
  UPDATE invoke.diccionario_borrador
  SET encuesta = (SELECT jsonb_agg(CASE WHEN (x ->> 'codigo')::int BETWEEN 13 AND 17 THEN x || '{"incluida": false}' ELSE x END
                                   ORDER BY (x ->> 'codigo')::int)
                  FROM jsonb_array_elements(encuesta) x)
  WHERE id = b.id;
  PERFORM invoke.publicar_diccionario(b.id, 'migracion_0037', 'Versión 2: baja de los estados extendidos 13 a 17 (C80, R80.10)');
END $$;

-- ─────────────────────────── C11: cerrar un caso sin teléfono discable con la 20 ───────────────────────────
-- El validador de la 0031, igual salvo el origen `no_discable` y que un evento sin estudio usa la
-- última versión del diccionario (antes, la 1).
CREATE OR REPLACE FUNCTION invoke.tg_evento_validar() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  ce        invoke.caso_estado;
  v_cod     smallint;
  v_version integer;
  v_origen  text;
  v_disp    record;
BEGIN
  IF NEW.caso_id IS NOT NULL THEN
    SELECT estudio_id INTO v_version FROM invoke.caso WHERE id = NEW.caso_id;
    IF NEW.estudio_id IS NULL THEN
      NEW.estudio_id := v_version;
    ELSIF NEW.estudio_id <> v_version THEN
      RAISE EXCEPTION 'el caso % no pertenece al estudio %', NEW.caso_id, NEW.estudio_id;
    END IF;
    SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = NEW.caso_id FOR UPDATE;
  END IF;

  IF NEW.estudio_id IS NOT NULL THEN
    SELECT version_diccionario INTO v_version FROM invoke.estudio WHERE id = NEW.estudio_id;
  END IF;

  CASE NEW.tipo
  WHEN 'caso_asignado' THEN
    IF NEW.caso_id IS NULL OR NEW.participante_id IS NULL THEN
      RAISE EXCEPTION 'caso_asignado requiere caso y participante';
    END IF;
    IF ce.estado = 'cerrado' THEN
      RAISE EXCEPTION 'el caso % está cerrado', NEW.caso_id;
    END IF;
    IF ce.asignado_a IS NOT NULL AND ce.asignado_a <> NEW.participante_id THEN
      RAISE EXCEPTION 'el caso % ya está asignado a otro participante', NEW.caso_id;
    END IF;

  WHEN 'disposicion_telefono' THEN
    v_cod := (NEW.datos ->> 'codigo')::smallint;
    IF NEW.llamada_id IS NULL OR v_cod IS NULL THEN
      RAISE EXCEPTION 'disposicion_telefono requiere llamada y código';
    END IF;
    SELECT * INTO v_disp FROM invoke.disposicion_telefono
    WHERE version_diccionario = COALESCE(v_version, invoke.ultima_version_diccionario()) AND codigo = v_cod;
    IF NOT FOUND OR v_disp.es_estado_interno OR v_disp.estado = 'revision' THEN
      RAISE EXCEPTION 'código de teléfono % no es una disposición de intento', v_cod;
    END IF;
    IF NEW.caso_id IS NULL AND NOT EXISTS (
         SELECT 1 FROM invoke.evento WHERE llamada_id = NEW.llamada_id AND tipo = 'llamada_originada'
           AND datos ->> 'tipo' = 'administrativa') THEN
      RAISE EXCEPTION 'no hay llamadas huérfanas (ADR-008): la disposición necesita un caso';
    END IF;

  WHEN 'disposicion_encuesta' THEN
    v_cod := (NEW.datos ->> 'codigo')::smallint;
    v_origen := COALESCE(NEW.datos ->> 'origen', 'encuestador');
    IF NEW.caso_id IS NULL OR v_cod IS NULL THEN
      RAISE EXCEPTION 'disposicion_encuesta requiere caso y código';
    END IF;
    SELECT * INTO v_disp FROM invoke.disposicion_encuesta
    WHERE version_diccionario = COALESCE(v_version, invoke.ultima_version_diccionario()) AND codigo = v_cod;
    IF NOT FOUND OR v_disp.es_estado_interno THEN
      RAISE EXCEPTION 'código de encuesta % no es una disposición', v_cod;
    END IF;
    IF v_origen NOT IN ('encuestador', 'sistema', 'promocion', 'supervisor', 'reclasificacion', 'no_discable') THEN
      RAISE EXCEPTION 'origen de disposición desconocido: %', v_origen;
    END IF;
    IF v_disp.comportamiento = 21 AND v_origen IN ('encuestador', 'sistema')
       AND COALESCE(btrim(NEW.datos ->> 'motivo'), '') = '' THEN
      RAISE EXCEPTION 'la disposición % exige un texto de motivo', v_cod;
    END IF;
    IF v_origen = 'promocion' THEN
      -- Decisión 6 del diccionario: una parcial pasa a completa solo si la promueve
      -- un supervisor, con autor, motivo y marca de tiempo.
      IF v_cod <> 3 OR ce.ultima_disp_enc IS DISTINCT FROM 7 THEN
        RAISE EXCEPTION 'solo se promueve una Interrumpida (7) a Completa (3)';
      END IF;
      IF NEW.autor IS NULL OR COALESCE(btrim(NEW.datos ->> 'motivo'), '') = '' THEN
        RAISE EXCEPTION 'la promoción exige autor y motivo';
      END IF;
    ELSIF v_origen = 'supervisor' THEN
      IF NEW.autor IS NULL OR NOT v_disp.extendido THEN
        RAISE EXCEPTION 'un supervisor solo aplica estados extendidos, con autor';
      END IF;
    ELSIF v_origen = 'no_discable' THEN
      -- C80, R80.10: la coordinación cierra un caso de la lista de teléfonos no discables (C11) con
      -- la 20 «Filtrada», con autor y motivo. Antes usaba un estado extendido que cerraba.
      IF NEW.autor IS NULL OR COALESCE(btrim(NEW.datos ->> 'motivo'), '') = '' THEN
        RAISE EXCEPTION 'cerrar un caso sin teléfono discable exige autor y motivo';
      END IF;
      IF v_cod <> 20 THEN
        RAISE EXCEPTION 'un caso sin teléfono discable se cierra con la 20 (Filtrada)';
      END IF;
      IF ce.estado = 'cerrado' THEN
        RAISE EXCEPTION 'el caso % está cerrado', NEW.caso_id;
      END IF;
      IF NOT EXISTS (SELECT 1 FROM invoke.casos_no_discables WHERE caso_id = NEW.caso_id) THEN
        RAISE EXCEPTION 'el caso % no está en la lista de teléfonos no discables', NEW.caso_id;
      END IF;
    ELSIF v_origen = 'reclasificacion' THEN
      -- C60 (0031): la corrección de un intento la valida y la completa invoke.tg_evento_reclasificar,
      -- que corre antes que esta (los disparadores BEFORE van por orden alfabético).
      IF NOT (NEW.datos ? 'posicion') THEN
        RAISE EXCEPTION 'una corrección pasa por la validación de la 0031';
      END IF;
    ELSE
      IF ce.estado = 'cerrado' THEN
        RAISE EXCEPTION 'el caso % está cerrado', NEW.caso_id;
      END IF;
      -- Solo 4 "Contesta" habilita una disposición de encuesta.
      IF NEW.llamada_id IS NULL OR NOT EXISTS (
           SELECT 1 FROM invoke.evento WHERE llamada_id = NEW.llamada_id
             AND tipo = 'disposicion_telefono' AND (datos ->> 'codigo')::int = 4) THEN
        RAISE EXCEPTION 'la disposición de encuesta exige que la llamada tenga disposición 4 (Contesta)';
      END IF;
      IF v_cod = 5 AND NOT (NEW.datos ? 'agenda_desde') THEN
        RAISE EXCEPTION 'Agendada exige la ventana de agenda';
      END IF;
    END IF;

  WHEN 'reclasificacion_amd' THEN
    IF NEW.autor IS NULL OR NOT EXISTS (
         SELECT 1 FROM invoke.evento WHERE llamada_id = NEW.llamada_id
           AND tipo = 'disposicion_telefono' AND (datos ->> 'codigo')::int = 31) THEN
      RAISE EXCEPTION 'solo se reclasifica como 32 una llamada con disposición 31, con autor';
    END IF;

  WHEN 'caso_creado' THEN
    IF NEW.caso_id IS NULL OR NEW.autor IS NULL THEN
      RAISE EXCEPTION 'caso_creado requiere caso y autor';
    END IF;

  ELSE NULL;
  END CASE;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── accesos ───────────────────────────
-- R80.7: la aplicación lee todo; escribe el borrador; publica por la función (que valida). Solo la
-- administración llega a esas rutas.
GRANT SELECT, INSERT, UPDATE, DELETE ON invoke.diccionario_borrador TO invoke_app;
GRANT USAGE ON SEQUENCE invoke.diccionario_borrador_id_seq TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.ultima_version_diccionario(), invoke.disposiciones_obligatorias(),
  invoke.clonar_diccionario(text, integer), invoke.problemas_diccionario(bigint),
  invoke.publicar_diccionario(bigint, text, text) TO invoke_app;
