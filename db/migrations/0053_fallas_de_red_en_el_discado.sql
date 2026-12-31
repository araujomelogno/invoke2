-- C108: fallas de red en el discado (specs/INVOKE 2 — C108 fallas de red en el discado.md).
-- Exige C105 a C107 (0050 a 0052).
--
-- R108.1, la versión 3 del diccionario (DI-277, DI-278):
--
-- * La versión siguiente a la última publicada (la 3 si nadie publicó otra desde la 0037), basada en ella, con la
--   disposición de teléfono 33 «Falla de red telefónica»: 20 Termina, reintentable, no cuenta como intento, `UD`, no
--   activa sustituto, sin equivalente en el CDR del sistema anterior. Su regla de reintento por defecto: 30 minutos,
--   tope 5 por caso, ventana «cualquiera». Igual que la 0037 publicó la 2: las versiones publicadas no se tocan (R80.8)
--   y ningún estudio cambia de versión; los nuevos toman la última (R80.2). No pasa por clonar y publicar: publicar no
--   agrega códigos (DI-193).
-- * La 33 pasa a obligatoria en la administración de disposiciones (C80). Una versión sin la 33 (la 1 o la 2) ya no se
--   clona, y un borrador abierto basado en ella no se puede publicar: lo dice (`problemas_diccionario`), se descarta y
--   se clona la vigente.
-- * Un estudio en borrador que cambia de versión recibe las reglas por defecto que le falten (`estudio_defectos_version`).
-- * Solo el sistema la pone (`evento_validar_falla_de_red`): automática, con llamada y con una causa de red de la tabla.
--
-- R108.2, la traducción (DI-279): las causas Q.850 34, 38, 41 y 42 dan 33 si la versión del estudio la tiene y 6 No
-- contesta si no. La regla «33 o 6» vive acá (`disposicion_falla_de_red`); ari la lee en la consulta que ya hace a la
-- base por cada llamada que termina. La tabla de causas (`causa_q850`, DI-283) tiene el texto de cada una y la marca
-- `de_red`: su gemelo es `invoke/dominio/telefonia.py`.
--
-- R108.3 y R108.4, la proyección (DI-280, DI-281): una 33 no suma a los intentos del caso ni por franja, pero sí a su
-- propio contador por disposición, así que rige el tope de su regla y la quinta cierra con `tope_disposicion`. Tampoco
-- cierra por el tope por caso (un caso agendado justo en el tope sigue agendado); `recalculo_objetivos` repite eso.
-- Hace pasar al número siguiente en la cadena de C105. No es condición de suplente (C93): una disposición que no
-- cuenta como intento no agota los intentos, y el tope de la 33 tampoco levanta suplente cuando el hecho que cerró es
-- la disposición de un secundario (`levantar_suplente`).
--
-- Tablero y tasa de contacto (DI-282): solo cuentan como intento las disposiciones que cuentan como intento, y el
-- tablero suma las fallas de red por día (P1), contadas por causa.
--
-- R108.6 y P1, la causa en detalle (DI-284, DI-285): la vista de llamadas y el detalle de llamadas (C32 y C55) suman
-- `causa_texto`, de la tabla única, y `sip_fin`, el código SIP final cuando Asterisk lo manda.
--
-- Candados como en la 0052: evento primero (ACCESS EXCLUSIVE: disparadores y CHECK), esperándolo sin tener nada;
-- después, con NOWAIT, version_diccionario (la versión nueva, como publicar_diccionario), estudio (el disparador
-- nuevo) y tablero_dia (la columna nueva). Cinco segundos en total; si no, falla entera y se vuelve a correr.

SET LOCAL lock_timeout = '5s';
DO $$
DECLARE
  v_limite timestamptz := clock_timestamp() + interval '5 seconds';
BEGIN
  LOOP
    BEGIN
      PERFORM set_config('lock_timeout',
        GREATEST(1, ceil(EXTRACT(epoch FROM v_limite - clock_timestamp()) * 1000))::bigint || 'ms', true);
      LOCK TABLE invoke.evento IN ACCESS EXCLUSIVE MODE;
      LOCK TABLE invoke.version_diccionario IN EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.estudio IN SHARE ROW EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.tablero_dia IN ACCESS EXCLUSIVE MODE NOWAIT;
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

-- ═════════════════════════════ A. La tabla única de causas Q.850 (DI-283) ═════════════════════════════
-- El texto en castellano de cada causa y si es una falla de la red o del tránsito del operador. La usan la traducción
-- (las de red), el tablero y, desde el detalle, todos los lugares donde se mira una llamada. Solo la cambia una
-- migración nueva, junto con su gemelo `telefonia.TEXTOS_CAUSA` / `CAUSAS_DE_RED` (un test compara las dos).
CREATE TABLE invoke.causa_q850 (
  codigo  smallint PRIMARY KEY CHECK (codigo BETWEEN 0 AND 127),
  texto   text     NOT NULL CHECK (btrim(texto) <> ''),
  de_red  boolean  NOT NULL DEFAULT false
);
COMMENT ON TABLE invoke.causa_q850 IS
  'Causas Q.850 con su texto (C108, R108.6) y la marca de las fallas de red (R108.2). Gemela de invoke/dominio/telefonia.py.';
INSERT INTO invoke.causa_q850 (codigo, texto, de_red) VALUES
  (1,  'Número no asignado', false),
  (2,  'Sin ruta a la red', false),
  (3,  'Sin ruta al destino', false),
  (16, 'Liberación normal', false),
  (17, 'Usuario ocupado', false),
  (18, 'El usuario no responde', false),
  (19, 'No atiende (timbró)', false),
  (20, 'Abonado ausente', false),
  (21, 'Llamada rechazada', false),
  (22, 'Número cambiado', false),
  (27, 'Destino fuera de servicio', false),
  (28, 'Formato de número inválido', false),
  (31, 'Normal, sin especificar', false),
  (34, 'Sin circuito disponible', true),
  (38, 'Red fuera de servicio', true),
  (41, 'Falla temporaria', true),
  (42, 'Congestión del equipo de conmutación', true),
  (44, 'Canal pedido no disponible', false),
  (47, 'Recurso no disponible', false);

-- ═════════════════════════════ B. La versión 3 del diccionario (DI-277, DI-278, DI-279) ═════════════════════════════
-- La versión siguiente a la última publicada, basada en ella, con la 33 y su regla. Solo INSERT: el disparador de
-- inmutabilidad (R80.8) no se toca y las filas de las versiones publicadas quedan como estaban.
DO $$
DECLARE
  v_base  integer := invoke.ultima_version_diccionario();
  v_nueva integer := invoke.ultima_version_diccionario() + 1;
BEGIN
  IF EXISTS (SELECT 1 FROM invoke.disposicion_telefono WHERE version_diccionario = v_base AND codigo = 33) THEN
    RAISE EXCEPTION 'la versión % del diccionario ya tiene un código 33', v_base;
  END IF;
  INSERT INTO invoke.version_documento (documento, version, fecha, motivo)
  VALUES ('diccionario', v_nueva, DATE '2026-12-31',
          format('Versión %s: la %s más la disposición de teléfono 33 «Falla de red telefónica» (C108, R108.1)',
                 v_nueva, v_base));
  INSERT INTO invoke.version_diccionario (version, basada_en, publicada_por, publicada_en)
  VALUES (v_nueva, v_base, 'migracion_0053', now());

  INSERT INTO invoke.disposicion_telefono
    (version_diccionario, codigo, etiqueta, comportamiento, estado, cuenta_intento, es_estado_interno, simbolo,
     activa_sustituto, equivalente_cdr, sin_equivalente)
  SELECT v_nueva, codigo, etiqueta, comportamiento, estado, cuenta_intento, es_estado_interno, simbolo,
         activa_sustituto, equivalente_cdr, sin_equivalente
  FROM invoke.disposicion_telefono WHERE version_diccionario = v_base
  UNION ALL
  SELECT v_nueva, 33, 'Falla de red telefónica', 20, 'reintentable', false, false, 'UD', false, NULL, true;

  INSERT INTO invoke.disposicion_encuesta
    (version_diccionario, codigo, etiqueta, comportamiento, final, es_estado_interno, extendido, simbolo, efecto_caso,
     activa_sustituto, visible_encuestador, equivalente_cdr, sin_equivalente)
  SELECT v_nueva, codigo, etiqueta, comportamiento, final, es_estado_interno, extendido, simbolo, efecto_caso,
         activa_sustituto, visible_encuestador, equivalente_cdr, sin_equivalente
  FROM invoke.disposicion_encuesta WHERE version_diccionario = v_base;

  INSERT INTO invoke.regla_reintento_defecto (version_diccionario, codigo_telefono, espera_min, tope, ventana)
  SELECT v_nueva, codigo_telefono, espera_min, tope, ventana
  FROM invoke.regla_reintento_defecto WHERE version_diccionario = v_base
  UNION ALL
  SELECT v_nueva, 33, 30, 5, 'cualquiera';
END $$;

-- R80.5: las que no se sacan, las de la 0037 más la 33. Sin ella las fallas de red volverían a 6 No contesta.
CREATE OR REPLACE FUNCTION invoke.disposiciones_obligatorias()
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
    ('telefono', 33::smallint, 'la registra el sistema cuando la llamada falla por la red del operador: sin ella las fallas de red vuelven a 6 No contesta'),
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

-- C108: la 33 es obligatoria y las versiones 1 y 2 no la tienen. Un borrador basado en ellas no se publica nunca, y la
-- pantalla de C80 no agrega códigos. `clonar_diccionario` es la de la 0037 con un rechazo que dice qué hacer, y
-- `problemas_diccionario` la de la 0037 con otro texto para una obligatoria que la versión base no tiene (la etiqueta
-- de la última versión que la tiene, no «?», y el remedio): lo ve un borrador abierto antes del despliegue.
CREATE OR REPLACE FUNCTION invoke.clonar_diccionario(p_autor text, p_version integer DEFAULT NULL)
RETURNS invoke.diccionario_borrador LANGUAGE plpgsql AS $$
DECLARE
  v_base integer := COALESCE(p_version, invoke.ultima_version_diccionario());
  b      invoke.diccionario_borrador;
  v_falta text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM invoke.version_diccionario WHERE version = v_base) THEN
    RAISE EXCEPTION 'la versión % del diccionario no existe', v_base;
  END IF;
  -- C108: un borrador sin una obligatoria no se publica nunca (R80.5) y esta pantalla no agrega códigos: no se clona.
  SELECT format('La versión %s no tiene la disposición %s %s «%s»: no se puede publicar una versión sin ella. Cloná la vigente.',
                v_base, CASE o.tabla WHEN 'telefono' THEN 'de teléfono' ELSE 'de encuesta' END, o.codigo,
                COALESCE(ul.etiqueta, '?'))
  INTO v_falta
  FROM invoke.disposiciones_obligatorias() o
  LEFT JOIN LATERAL (
    SELECT x.etiqueta FROM (
      SELECT t.etiqueta, t.version_diccionario FROM invoke.disposicion_telefono t
      WHERE o.tabla = 'telefono' AND t.codigo = o.codigo
      UNION ALL
      SELECT d.etiqueta, d.version_diccionario FROM invoke.disposicion_encuesta d
      WHERE o.tabla = 'encuesta' AND d.codigo = o.codigo) x
    ORDER BY x.version_diccionario DESC LIMIT 1) ul ON true
  WHERE NOT EXISTS (SELECT 1 FROM invoke.disposicion_telefono t
                    WHERE o.tabla = 'telefono' AND t.version_diccionario = v_base AND t.codigo = o.codigo)
    AND NOT EXISTS (SELECT 1 FROM invoke.disposicion_encuesta d
                    WHERE o.tabla = 'encuesta' AND d.version_diccionario = v_base AND d.codigo = o.codigo)
  ORDER BY o.tabla DESC, o.codigo LIMIT 1;
  IF v_falta IS NOT NULL THEN
    RAISE EXCEPTION '%', v_falta;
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

CREATE OR REPLACE FUNCTION invoke.problemas_diccionario(p_borrador bigint)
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
  -- R80.5: lo que el código nombra por número. C108: una obligatoria que la versión base no tiene (un borrador de la 1
  -- o la 2 abierto antes de que la 33 fuera obligatoria) no se sacó: se descarta y se clona la vigente.
  SELECT CASE WHEN ba.codigo IS NULL
              THEN format('El borrador está basado en la versión %s, que no tiene la disposición %s %s «%s»: descartalo y cloná la vigente.',
                          b.basada_en, CASE o.tabla WHEN 'telefono' THEN 'de teléfono' ELSE 'de encuesta' END, o.codigo,
                          COALESCE(ul.etiqueta, '?'))
              ELSE format('Falta la disposición %s %s «%s»: no se puede sacar porque %s.',
                          CASE o.tabla WHEN 'telefono' THEN 'de teléfono' ELSE 'de encuesta' END, o.codigo,
                          ba.etiqueta, o.porque) END
  FROM invoke.disposiciones_obligatorias() o
  LEFT JOIN f ON f.tabla = o.tabla AND f.codigo = o.codigo
  LEFT JOIN base ba ON ba.tabla = o.tabla AND ba.codigo = o.codigo
  LEFT JOIN LATERAL (
      SELECT x.etiqueta FROM (
        SELECT t.etiqueta, t.version_diccionario FROM invoke.disposicion_telefono t
        WHERE o.tabla = 'telefono' AND t.codigo = o.codigo
        UNION ALL
        SELECT d.etiqueta, d.version_diccionario FROM invoke.disposicion_encuesta d
        WHERE o.tabla = 'encuesta' AND d.codigo = o.codigo) x
      ORDER BY x.version_diccionario DESC LIMIT 1) ul ON true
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

-- R108.2: la disposición de una falla de red en un estudio. 33 si la versión de su diccionario la tiene; si no (un
-- estudio en la versión 1 o 2, cuya versión no cambia una vez activado, regla 12), 6 No contesta. Sin estudio, 6.
CREATE FUNCTION invoke.disposicion_falla_de_red(p_estudio bigint) RETURNS smallint
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN EXISTS (SELECT 1 FROM invoke.estudio e
                           JOIN invoke.disposicion_telefono d ON d.version_diccionario = e.version_diccionario
                                                             AND d.codigo = 33
                           WHERE e.id = p_estudio)
              THEN 33 ELSE 6 END::smallint
$$;

-- R108.1, «Visible para el encuestador: No, la pone solo el sistema»: la 33 es automática, de una llamada, y viene con
-- una causa de red de la tabla. Corre después de `evento_validar` (por nombre), que ya exige que el código exista en la
-- versión del estudio. Nadie más la repite: `finalizar` (el puesto) recibe el error de la base.
CREATE FUNCTION invoke.tg_evento_validar_falla_de_red() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT COALESCE(NEW.datos -> 'automatica' = 'true'::jsonb, false) OR NEW.llamada_id IS NULL
     OR jsonb_typeof(NEW.datos -> 'causa') IS DISTINCT FROM 'number'
     OR NOT EXISTS (SELECT 1 FROM invoke.causa_q850 q WHERE q.de_red AND q.codigo::text = NEW.datos ->> 'causa') THEN
    RAISE EXCEPTION 'la 33 «Falla de red telefónica» la pone solo el sistema, cuando la llamada termina por una causa de red';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER evento_validar_falla_de_red BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'disposicion_telefono' AND NEW.datos ->> 'codigo' = '33')
  EXECUTE FUNCTION invoke.tg_evento_validar_falla_de_red();

-- Las reglas y franjas por defecto de un estudio nuevo (0003), y ahora también las reglas que le falten a un estudio en
-- borrador que cambia de versión del diccionario (`version_diccionario` se edita hasta activarlo): sin la regla de la
-- 33, un estudio pasado a la versión 3 reprogramaría cada falla de red sin espera y sin tope.
CREATE OR REPLACE FUNCTION invoke.tg_estudio_defectos() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    INSERT INTO invoke.regla_reintento (estudio_id, codigo_telefono, espera_min, tope, ventana)
    SELECT NEW.id, codigo_telefono, espera_min, tope, ventana
    FROM invoke.regla_reintento_defecto WHERE version_diccionario = NEW.version_diccionario
    ON CONFLICT DO NOTHING;
    RETURN NEW;
  END IF;
  INSERT INTO invoke.regla_reintento (estudio_id, codigo_telefono, espera_min, tope, ventana)
  SELECT NEW.id, codigo_telefono, espera_min, tope, ventana
  FROM invoke.regla_reintento_defecto WHERE version_diccionario = NEW.version_diccionario;
  -- Franjas de la línea base: mañana hasta 16:30, tarde desde 16:30.
  INSERT INTO invoke.franja VALUES (NEW.id, 'manana', '09:00', '16:30'), (NEW.id, 'tarde', '16:30', '21:00');
  RETURN NEW;
END $$;
CREATE TRIGGER estudio_defectos_version AFTER UPDATE OF version_diccionario ON invoke.estudio
  FOR EACH ROW WHEN (NEW.version_diccionario IS DISTINCT FROM OLD.version_diccionario)
  EXECUTE FUNCTION invoke.tg_estudio_defectos();

-- ═════════════════════════════ C. La proyección: tope propio, cadena y suplentes (DI-280, DI-281) ═════════════════════════════
-- El núcleo de la 0050, igual salvo el contador por disposición, que sale del IF: cada disposición suma a su propio
-- contador, cuente o no como intento. En las versiones 1 y 2 da lo mismo: las únicas que no cuentan como intento (1 y 2)
-- son internas y el validador no las deja llegar.
CREATE OR REPLACE FUNCTION invoke.aplicar_evento_caso_0004(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  ce          invoke.caso_estado;
  est         invoke.estudio;
  regla       invoke.regla_reintento;
  dt          invoke.disposicion_telefono;
  de          invoke.disposicion_encuesta;
  v_cod       smallint;
  v_franja    text;
  v_n_disp    integer;
  v_prox      timestamptz;
  v_agenda    boolean;
  v_regla_cod smallint;
  v_sigue     boolean;
  v_por       text;
  v_desde     timestamptz;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = e.caso_id FOR UPDATE;
  SELECT * INTO est FROM invoke.estudio WHERE id = ce.estudio_id;

  CASE e.tipo
  WHEN 'caso_asignado' THEN
    UPDATE invoke.caso_estado SET estado = 'asignado', asignado_a = e.participante_id
    WHERE caso_id = e.caso_id;

  WHEN 'caso_liberado' THEN
    UPDATE invoke.caso_estado
    SET estado = CASE WHEN agenda_desde IS NOT NULL THEN 'agendado' ELSE 'pendiente' END,
        asignado_a = NULL
    WHERE caso_id = e.caso_id AND estado IN ('asignado', 'en_llamada');
    IF e.datos ? 'eslabon' AND ce.estado <> 'cerrado' THEN
      -- C105, R105.3 (DI-260): soltó el caso con la cadena sin terminar. La cadena terminó sin éxito: la regla de la
      -- disposición del principal, desde la última disposición (su hora y su franja), como al final de la cadena.
      v_regla_cod := (e.datos #>> '{eslabon,regla}')::smallint;
      SELECT x.ocurrido_en INTO v_desde FROM invoke.evento x WHERE x.id = (e.datos #>> '{eslabon,disposicion}')::bigint;
      v_franja := COALESCE(ce.ultima_franja, 'fuera_de_franja');
      SELECT * INTO regla FROM invoke.regla_reintento
      WHERE estudio_id = ce.estudio_id AND codigo_telefono = v_regla_cod;
      v_n_disp := COALESCE((ce.intentos_por_disposicion ->> v_regla_cod::text)::int, 0);
      IF regla.tope IS NOT NULL AND v_n_disp >= regla.tope THEN
        PERFORM invoke.cerrar_caso(e.caso_id, 'tope_disposicion', e.ocurrido_en);
      ELSE
        v_prox := invoke.calcular_proximo_intento(
          ce.estudio_id, v_desde + make_interval(mins => COALESCE(regla.espera_min, 0)),
          COALESCE(regla.ventana, 'cualquiera'), v_franja, ce.intentos_por_franja);
        IF v_prox IS NULL THEN
          PERFORM invoke.cerrar_caso(e.caso_id, 'tope_franjas', e.ocurrido_en);
        ELSE
          v_agenda := ce.agenda_hasta IS NOT NULL AND ce.agenda_hasta > v_desde;
          UPDATE invoke.caso_estado
          SET estado = CASE WHEN v_agenda THEN 'agendado' ELSE 'pendiente' END,
              disponible_desde = v_prox, asignado_a = NULL,
              agenda_desde = CASE WHEN v_agenda THEN agenda_desde END,
              agenda_hasta = CASE WHEN v_agenda THEN agenda_hasta END,
              agenda_participante = CASE WHEN v_agenda THEN agenda_participante END
          WHERE caso_id = e.caso_id;
        END IF;
      END IF;
    END IF;

  WHEN 'llamada_originada' THEN
    IF e.participante_id IS NOT NULL THEN
      UPDATE invoke.caso_estado SET estado = 'en_llamada', asignado_a = e.participante_id
      WHERE caso_id = e.caso_id AND estado <> 'cerrado';
    ELSE
      -- Power y predictivo: el caso se reserva sin participante hasta que atienden.
      UPDATE invoke.caso_estado SET estado = 'en_llamada'
      WHERE caso_id = e.caso_id AND estado <> 'cerrado' AND asignado_a IS NULL
        AND estado IN ('pendiente', 'agendado');
    END IF;

  WHEN 'llamada_conectada' THEN
    UPDATE invoke.caso_estado SET estado = 'en_llamada', asignado_a = e.participante_id
    WHERE caso_id = e.caso_id AND estado <> 'cerrado';

  WHEN 'llamada_descartada' THEN
    -- El pacer cortó antes de que atiendan: no es un intento, el caso vuelve tal cual.
    UPDATE invoke.caso_estado
    SET estado = CASE WHEN agenda_desde IS NOT NULL THEN 'agendado' ELSE 'pendiente' END,
        asignado_a = NULL
    WHERE caso_id = e.caso_id AND estado = 'en_llamada';

  WHEN 'disposicion_telefono' THEN
    v_cod := (e.datos ->> 'codigo')::smallint;
    SELECT * INTO dt FROM invoke.disposicion_telefono
    WHERE version_diccionario = est.version_diccionario AND codigo = v_cod;
    v_franja := COALESCE(invoke.franja_de(ce.estudio_id, e.ocurrido_en), 'fuera_de_franja');

    IF dt.cuenta_intento THEN
      ce.intentos := ce.intentos + 1;
      ce.intentos_por_franja := jsonb_set(ce.intentos_por_franja, ARRAY[v_franja],
        to_jsonb(COALESCE((ce.intentos_por_franja ->> v_franja)::int, 0) + 1));
    END IF;
    -- C108, R108.3: cada disposición suma a su propio contador, cuente o no como intento (la 33 no suma a los
    -- intentos ni a la franja, pero su tope rige).
    ce.intentos_por_disposicion := jsonb_set(ce.intentos_por_disposicion, ARRAY[v_cod::text],
      to_jsonb(COALESCE((ce.intentos_por_disposicion ->> v_cod::text)::int, 0) + 1));

    UPDATE invoke.caso_estado
    SET intentos = ce.intentos, intentos_por_franja = ce.intentos_por_franja,
        intentos_por_disposicion = ce.intentos_por_disposicion,
        ultima_franja = v_franja, ultima_disp_tel = v_cod,
        abandonada_previa = abandonada_previa OR v_cod = 30
    WHERE caso_id = e.caso_id;

    IF dt.estado = 'habilita_encuesta' THEN
      NULL;  -- 4 Contesta: el caso sigue en llamada hasta la disposición de encuesta
    ELSIF dt.estado = 'final' THEN
      PERFORM invoke.cerrar_caso(e.caso_id, 'disposicion_final', e.ocurrido_en);
      IF dt.activa_sustituto THEN PERFORM invoke.activar_siguiente_sustituto(e.caso_id); END IF;
    ELSIF dt.estado = 'reintentable' THEN
      -- C105, R105.3: con la cadena terminada, la regla es la de la disposición del principal (`eslabon.regla`).
      v_regla_cod := COALESCE((e.datos #>> '{eslabon,regla}')::smallint, v_cod);
      v_sigue := COALESCE((e.datos #>> '{eslabon,sigue}')::boolean, false);
      v_por := e.datos #>> '{eslabon,por}';
      SELECT * INTO regla FROM invoke.regla_reintento
      WHERE estudio_id = ce.estudio_id AND codigo_telefono = v_regla_cod;
      v_n_disp := COALESCE((ce.intentos_por_disposicion ->> v_regla_cod::text)::int, 0);
      IF COALESCE((e.datos ->> 'retener')::boolean, false) THEN
        -- R105.4: la llamada que retomaba una entrevista no dio resultado. La entrevista sigue en la pantalla del
        -- encuestador: el caso vuelve a asignado, sin reprogramar ni cerrar por tope (cuenta el intento, nada más).
        UPDATE invoke.caso_estado SET estado = 'asignado' WHERE caso_id = e.caso_id AND estado = 'en_llamada';
      ELSIF dt.cuenta_intento AND ce.intentos >= est.tope_intentos_caso THEN
        -- C108, R108.3: el tope por caso lo corta solo una disposición que cuenta como intento. Una 33 con el caso
        -- justo en el tope (una 4 con 5 Agendada que lo llevó ahí) sigue por el tope de su regla y se reprograma
        -- conservando la agenda vigente.
        PERFORM invoke.cerrar_caso(e.caso_id, 'tope_intentos', e.ocurrido_en);
      ELSIF v_sigue THEN
        -- A mitad de la cadena solo corta el tope por caso (el de arriba): sin regla, sin tope por disposición ni por
        -- franja, y sin tocar `disponible_desde`. El caso no se suelta: en preview con disparo automático sigue en la
        -- pantalla de quien lo tiene; con el pacer vuelve sin participante, listo para el eslabón siguiente.
        UPDATE invoke.caso_estado
        SET estado = CASE WHEN v_por = 'puesto' AND ce.asignado_a IS NOT NULL THEN 'asignado'
                          WHEN agenda_desde IS NOT NULL THEN 'agendado' ELSE 'pendiente' END,
            asignado_a = CASE WHEN v_por = 'puesto' THEN ce.asignado_a END
        WHERE caso_id = e.caso_id;
      ELSIF regla.tope IS NOT NULL AND v_n_disp >= regla.tope THEN
        PERFORM invoke.cerrar_caso(e.caso_id, 'tope_disposicion', e.ocurrido_en);
      ELSE
        v_prox := invoke.calcular_proximo_intento(
          ce.estudio_id, e.ocurrido_en + make_interval(mins => COALESCE(regla.espera_min, 0)),
          COALESCE(regla.ventana, 'cualquiera'), v_franja, ce.intentos_por_franja);
        IF v_prox IS NULL THEN
          PERFORM invoke.cerrar_caso(e.caso_id, 'tope_franjas', e.ocurrido_en);
        ELSE
          -- Un caso agendado conserva la agenda mientras su ventana siga vigente.
          v_agenda := ce.agenda_hasta IS NOT NULL AND ce.agenda_hasta > e.ocurrido_en;
          UPDATE invoke.caso_estado
          SET estado = CASE WHEN v_agenda THEN 'agendado' ELSE 'pendiente' END,
              disponible_desde = v_prox, asignado_a = NULL,
              agenda_desde = CASE WHEN v_agenda THEN agenda_desde END,
              agenda_hasta = CASE WHEN v_agenda THEN agenda_hasta END,
              agenda_participante = CASE WHEN v_agenda THEN agenda_participante END
          WHERE caso_id = e.caso_id;
        END IF;
      END IF;
      IF dt.activa_sustituto THEN PERFORM invoke.activar_siguiente_sustituto(e.caso_id); END IF;
    END IF;

  WHEN 'reclasificacion_amd' THEN
    UPDATE invoke.caso_estado SET abandonada_previa = true WHERE caso_id = e.caso_id;

  WHEN 'disposicion_encuesta' THEN
    v_cod := (e.datos ->> 'codigo')::smallint;
    SELECT * INTO de FROM invoke.disposicion_encuesta
    WHERE version_diccionario = est.version_diccionario AND codigo = v_cod;
    UPDATE invoke.caso_estado SET ultima_disp_enc = v_cod WHERE caso_id = e.caso_id;
    IF de.efecto_caso = 'cerrar' THEN
      IF ce.estado <> 'cerrado' THEN
        PERFORM invoke.cerrar_caso(e.caso_id, 'disposicion_final', e.ocurrido_en);
      END IF;
      IF de.activa_sustituto THEN PERFORM invoke.activar_siguiente_sustituto(e.caso_id); END IF;
    ELSIF de.efecto_caso = 'reabrir' THEN
      UPDATE invoke.caso_estado
      SET estado = 'pendiente', cerrado_en = NULL, motivo_cierre = NULL,
          asignado_a = NULL, disponible_desde = e.ocurrido_en
      WHERE caso_id = e.caso_id;
    ELSIF de.efecto_caso = 'agendar' THEN
      UPDATE invoke.caso_estado
      SET estado = 'agendado', asignado_a = NULL,
          agenda_desde = (e.datos ->> 'agenda_desde')::timestamptz,
          agenda_hasta = COALESCE((e.datos ->> 'agenda_hasta')::timestamptz,
                                  (e.datos ->> 'agenda_desde')::timestamptz + interval '1 hour'),
          agenda_participante = CASE WHEN COALESCE((e.datos ->> 'preservar_encuestador')::boolean,
                                                   est.preservar_encuestador)
                                     THEN e.participante_id END,
          disponible_desde = (e.datos ->> 'agenda_desde')::timestamptz
      WHERE caso_id = e.caso_id;
    END IF;

  ELSE NULL;
  END CASE;

  UPDATE invoke.caso_estado SET ultimo_evento = e.id WHERE caso_id = e.caso_id;
END $$;

-- C100: los candidatos del recálculo, los de la 0048 con «tiene disposiciones de teléfono» en lugar de «tiene
-- intentos». Un caso con solo fallas de red tiene 0 intentos pero está programado (o cerrado por tope) por la regla de
-- la 33: si cambia esa regla, el recálculo lo tiene que ver. En las versiones 1 y 2 es lo mismo: toda disposición que
-- llegaba sumaba a los intentos y a su contador a la vez.
CREATE OR REPLACE FUNCTION invoke.candidato_recalculo(ce invoke.caso_estado) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT ((ce.intentos > 0 OR ce.intentos_por_disposicion <> '{}'::jsonb)
          AND (ce.estado IN ('pendiente', 'agendado', 'asignado')
               OR (ce.estado = 'cerrado' AND ce.motivo_cierre IN ('tope_intentos', 'tope_disposicion', 'tope_franjas'))))
      OR (ce.estado = 'cerrado' AND ce.motivo_cierre = 'disposicion_final' AND ce.ultima_disp_enc = 6)
$$;

-- R108.4: las disposiciones de teléfono que siguen la cadena de C105 (R105.3): 3 Ocupado, 6 No contesta, 7 Fuera de
-- servicio, 8 Desconectado, 9 Contestador verificado, 31 Contestador detectado y 33 Falla de red telefónica. Además
-- tienen que ser reintentables en el diccionario del estudio. `tg_evento_eslabon` ya suma 0 al tope por caso con una
-- que no cuenta como intento.
CREATE OR REPLACE FUNCTION invoke.disposiciones_de_eslabon() RETURNS smallint[]
LANGUAGE sql IMMUTABLE AS $$ SELECT '{3,6,7,8,9,31,33}'::smallint[] $$;

-- C93: la de la 0044 más una línea en la rama de teléfono. Una reintentable que no cuenta como intento (la 33) no
-- agota los intentos: no es condición de suplente, la pantalla no la ofrece, no se puede anular y `levantar_suplente`
-- no la encuentra. En las versiones 1 y 2 no cambia nada: todas sus reintentables cuentan como intento.
CREATE OR REPLACE FUNCTION invoke.condiciones_suplente(p_estudio bigint)
RETURNS TABLE (tabla text, codigo smallint, etiqueta text, cuando text, diccionario boolean, anulacion boolean, vale boolean)
LANGUAGE sql STABLE AS $$
  SELECT 'encuesta'::text, d.codigo, d.etiqueta, 'cierra'::text, d.activa_sustituto, a.levanta,
         COALESCE(a.levanta, d.activa_sustituto)
  FROM invoke.estudio e
  JOIN invoke.disposicion_encuesta d ON d.version_diccionario = e.version_diccionario
  LEFT JOIN invoke.estudio_condicion_suplente a ON a.estudio_id = e.id AND a.tabla = 'encuesta' AND a.codigo = d.codigo
  WHERE e.id = p_estudio AND d.efecto_caso = 'cerrar' AND NOT d.es_estado_interno
  UNION ALL
  SELECT 'telefono'::text, d.codigo, d.etiqueta,
         CASE d.estado WHEN 'final' THEN 'cierra' ELSE 'al_agotar_intentos' END,
         d.activa_sustituto, a.levanta, COALESCE(a.levanta, d.activa_sustituto)
  FROM invoke.estudio e
  JOIN invoke.disposicion_telefono d ON d.version_diccionario = e.version_diccionario
  LEFT JOIN invoke.estudio_condicion_suplente a ON a.estudio_id = e.id AND a.tabla = 'telefono' AND a.codigo = d.codigo
  WHERE e.id = p_estudio AND d.estado IN ('final', 'reintentable') AND NOT d.es_estado_interno
    AND (d.estado = 'final' OR d.cuenta_intento)
  ORDER BY 1, 2
$$;

-- C100 acoplado (DI-280): `recalculo_objetivos` repite la decisión del núcleo, así que cambia con él. La de la 0050
-- entera salvo el tope por caso de un caso con base o cerrado por tope: lo corta solo si su última disposición de
-- teléfono cuenta como intento (o si el recálculo baja el tope por caso). Con la misma configuración, un caso agendado
-- en el tope que recibió una 33 no se cierra, como en el núcleo.
CREATE OR REPLACE FUNCTION invoke.recalculo_objetivos(
  p_estudio bigint, p_cfg jsonb, p_ahora timestamptz, p_casos bigint[] DEFAULT NULL, p_base jsonb DEFAULT NULL
) RETURNS TABLE (caso_id bigint, estado text, accion text, motivo text, sacar boolean, por_suplente boolean,
                 estado_nuevo text, disponible_desde timestamptz, intentos_por_franja jsonb, ultima_franja text,
                 agenda_desde timestamptz, agenda_hasta timestamptz, agenda_participante bigint, agenda_clase text,
                 disponible_antes timestamptz, motivo_cierre_antes text, cuotas bigint[])
LANGUAGE plpgsql STABLE SET plan_cache_mode = force_custom_plan AS $$
#variable_conflict use_column
DECLARE
  v_version  integer := (p_cfg ->> 'version_diccionario')::int;
  v_zona     text := p_cfg ->> 'zona';
  v_tope     integer := (p_cfg ->> 'tope_caso')::int;
  v_tope_bajo boolean := p_base IS NOT NULL AND (p_cfg ->> 'tope_caso')::int < (p_base ->> 'tope_caso')::int;
  v_llenas   jsonb := '[]';
  v_terminado bigint := COALESCE((SELECT max(q.id) FROM invoke.recalculo q
                                  WHERE q.estudio_id = p_estudio AND q.estado = 'terminado'), 0);
BEGIN
  -- Las cuotas llenas solo si hay algún Fuera de Cuota entre los candidatos: contarlas es lo caro.
  IF EXISTS (SELECT 1 FROM invoke.caso_estado ce
             WHERE ce.estudio_id = p_estudio AND (p_casos IS NULL OR ce.caso_id = ANY (p_casos))
               AND ce.estado = 'cerrado' AND ce.motivo_cierre = 'disposicion_final' AND ce.ultima_disp_enc = 6) THEN
    v_llenas := invoke.cuotas_llenas_cfg(p_estudio, p_cfg);
  END IF;
  RETURN QUERY
  WITH cand AS MATERIALIZED (
    SELECT ce.* FROM invoke.caso_estado ce
    WHERE ce.estudio_id = p_estudio AND (p_casos IS NULL OR ce.caso_id = ANY (p_casos))
      AND invoke.candidato_recalculo(ce)
  ),
  ev AS MATERIALIZED (
    SELECT e.caso_id, e.id, e.tipo, e.ocurrido_en, e.datos
    FROM cand JOIN invoke.evento e ON e.caso_id = cand.caso_id
    WHERE e.tipo IN ('disposicion_telefono', 'disposicion_encuesta', 'caso_liberado', 'caso_asignado', 'suplente_activado')
  ),
  fr AS MATERIALIZED (
    SELECT * FROM jsonb_to_recordset(p_cfg -> 'franjas') AS f(nombre text, tipo_dia text, desde time, hasta time)
  ),
  dt AS MATERIALIZED (
    SELECT ev.caso_id, ev.id, ev.ocurrido_en, d.codigo, d.cuenta_intento, d.estado AS d_estado,
           -- C105, R105.3: la regla de una cadena terminada es la de la disposición del principal; a mitad de la
           -- cadena (`sigue`) el núcleo no reprogramó, salvo que después se haya soltado el caso con la cadena sin
           -- terminar (el `caso_liberado` con `eslabon` que apunta a esta disposición): ahí reprogramó desde ella.
           COALESCE((ev.datos #>> '{eslabon,regla}')::smallint, d.codigo) AS cod_regla,
           COALESCE((ev.datos #>> '{eslabon,sigue}')::boolean, false)
             AND NOT EXISTS (SELECT 1 FROM ev l WHERE l.caso_id = ev.caso_id AND l.tipo = 'caso_liberado'
                               AND l.datos #>> '{eslabon,disposicion}' = ev.id::text) AS sigue,
           -- R105.4: una llamada que retenía una entrevista no reprogramó el caso.
           COALESCE((ev.datos ->> 'retener')::boolean, false) AS retener,
           COALESCE((SELECT fr.nombre FROM fr
                     WHERE fr.tipo_dia = invoke.tipo_dia(x.l::date) AND x.l::time >= fr.desde AND x.l::time < fr.hasta
                     ORDER BY fr.desde LIMIT 1), 'fuera_de_franja') AS franja
    FROM ev
    JOIN invoke.disposicion_telefono d ON d.version_diccionario = v_version AND d.codigo = (ev.datos ->> 'codigo')::smallint
    CROSS JOIN LATERAL (SELECT ev.ocurrido_en AT TIME ZONE v_zona AS l) x
    WHERE ev.tipo = 'disposicion_telefono'
  ),
  pf AS (
    SELECT x.caso_id, jsonb_object_agg(x.franja, x.n) AS por_franja
    FROM (SELECT dt.caso_id, dt.franja, count(*) AS n FROM dt WHERE dt.cuenta_intento GROUP BY 1, 2) x
    GROUP BY 1
  ),
  ult AS (   -- la última disposición de teléfono
    SELECT DISTINCT ON (dt.caso_id) dt.caso_id, dt.id, dt.ocurrido_en, dt.codigo, dt.d_estado, dt.franja, dt.cod_regla,
           dt.sigue, dt.retener, dt.cuenta_intento
    FROM dt ORDER BY dt.caso_id, dt.id DESC
  ),
  urt AS (   -- la última reintentable (la del tope de la disposición)
    SELECT DISTINCT ON (dt.caso_id) dt.caso_id, dt.cod_regla AS codigo
    FROM dt WHERE dt.d_estado = 'reintentable' ORDER BY dt.caso_id, dt.id DESC
  ),
  otros AS (
    SELECT ev.caso_id,
           max(ev.id) FILTER (WHERE ev.tipo = 'disposicion_encuesta' AND de.efecto_caso IN ('agendar', 'reabrir')) AS agenda_id,
           bool_or(ev.tipo = 'caso_liberado' AND ev.datos ->> 'motivo' = 'telefono_no_discable') AS no_discable,
           (array_agg(ev.datos ->> 'paso' ORDER BY ev.id DESC) FILTER (WHERE ev.tipo = 'caso_asignado'))[1] AS paso,
           bool_or(ev.tipo = 'suplente_activado') AS supl
    FROM ev
    LEFT JOIN invoke.disposicion_encuesta de ON ev.tipo = 'disposicion_encuesta' AND de.version_diccionario = v_version
     AND de.codigo = (ev.datos ->> 'codigo')::smallint
    GROUP BY ev.caso_id
  ),
  -- Gana el último (R100.1): el cierre por tope que dejó un recálculo abandonado de esta cadena (posterior a la última
  -- corrida terminada) no cuenta como un cierre de verdad. Si el final lo reabre y antes de ese cierre estaba
  -- agendado, vuelve con su agenda (`antes` del `caso_recalculado`): lo que habría quedado con la configuración final
  -- sola. La reserva no se perdió (B4: la libera el final de una corrida terminada).
  lr AS (
    SELECT DISTINCT ON (x.caso_id) x.caso_id, x.datos
    FROM cand JOIN invoke.evento x ON x.caso_id = cand.caso_id AND x.tipo = 'caso_recalculado'
    WHERE cand.estado = 'cerrado' AND cand.motivo_cierre IN ('tope_intentos', 'tope_disposicion', 'tope_franjas')
    ORDER BY x.caso_id, x.id DESC
  ),
  b AS MATERIALIZED (
    SELECT c.*, u.id AS u_id, u.ocurrido_en AS u_t, u.franja AS u_franja, u.cuenta_intento AS u_cuenta,
           CASE WHEN lr.datos ->> 'estado' = 'cerrado' AND lr.datos #>> '{antes,agenda_desde}' IS NOT NULL
                     AND (lr.datos ->> 'recalculo')::bigint > v_terminado
                     AND (SELECT q.estado FROM invoke.recalculo q WHERE q.id = (lr.datos ->> 'recalculo')::bigint) = 'abandonado'
                THEN lr.datos -> 'antes' END AS ra,
           COALESCE(p.por_franja, '{}'::jsonb) AS pf_nuevo,
           p_cfg -> 'reglas' -> u.cod_regla::text AS regla,
           r.codigo AS r_cod,
           (c.estado = 'cerrado' AND c.motivo_cierre = 'disposicion_final') AS fdc,
           (u.d_estado = 'reintentable' AND NOT u.sigue AND NOT u.retener AND (o.agenda_id IS NULL OR o.agenda_id < u.id)) AS con_base,
           CASE WHEN o.no_discable THEN (
             SELECT max(x.ocurrido_en) + invoke.espera_no_discable() FROM invoke.evento x
             WHERE x.caso_id = c.caso_id AND x.tipo = 'caso_liberado' AND x.id > u.id
               AND x.datos ->> 'motivo' = 'telefono_no_discable') END AS empuje,
           COALESCE(o.supl, false) AS supl, o.paso,
           (c.agenda_desde IS NOT NULL
            OR (c.reservado_para IS NOT NULL AND c.reserva_hasta > p_ahora)
            OR (c.estado = 'asignado' AND o.paso IN ('1', '2', '3', '4', '5', '6'))) AS fija
    FROM cand c
    LEFT JOIN ult u ON u.caso_id = c.caso_id
    LEFT JOIN urt r ON r.caso_id = c.caso_id
    LEFT JOIN pf p ON p.caso_id = c.caso_id
    LEFT JOIN otros o ON o.caso_id = c.caso_id
    LEFT JOIN lr ON lr.caso_id = c.caso_id
  ),
  k AS MATERIALIZED (
    SELECT b.*, CASE WHEN b.con_base AND NOT b.fdc THEN invoke.proximo_intento_cfg(p_cfg,
                       b.u_t + make_interval(mins => COALESCE((b.regla ->> 'espera')::int, 0)),
                       COALESCE(b.regla ->> 'ventana', 'cualquiera'), b.u_franja, b.pf_nuevo) END AS prox_cfg,
           -- R100.7: ¿le queda alguna franja con intentos desde ahora? y ¿alguna de sus cuotas sigue llena?
           CASE WHEN b.fdc THEN invoke.proximo_intento_cfg(p_cfg, p_ahora, 'cualquiera', NULL, b.pf_nuevo) END AS prox_fdc,
           CASE WHEN b.fdc THEN invoke.cuotas_que_retienen(b.caso_id, v_llenas, p_cfg) END AS retiene,
           (p_cfg -> 'reglas' -> b.r_cod::text ->> 'tope')::int AS d_tope,
           COALESCE((b.intentos_por_disposicion ->> b.r_cod::text)::int, 0) AS n_disp,
           (p_base IS NOT NULL AND (p_cfg -> 'reglas' -> b.r_cod::text ->> 'tope') IS NOT NULL
            AND ((p_base -> 'reglas' -> b.r_cod::text ->> 'tope') IS NULL
                 OR (p_cfg -> 'reglas' -> b.r_cod::text ->> 'tope')::int < (p_base -> 'reglas' -> b.r_cod::text ->> 'tope')::int))
             AS d_tope_bajo
    FROM b
  ),
  t AS MATERIALIZED (
    SELECT k.*,
           -- GREATEST ignora los NULL: el empuje no tapa un «sin franja posible».
           CASE WHEN k.prox_cfg IS NOT NULL THEN GREATEST(k.prox_cfg, k.empuje) END AS prox,
           CASE
             WHEN k.fdc THEN
               CASE WHEN k.intentos >= v_tope THEN 'tope_intentos'
                    WHEN k.d_tope IS NOT NULL AND k.n_disp >= k.d_tope THEN 'tope_disposicion'
                    WHEN k.prox_fdc IS NULL THEN 'tope_franjas' END
             WHEN k.estado = 'cerrado' OR k.con_base THEN
               -- C108, R108.3: como el núcleo, el tope por caso lo corta una última disposición que cuenta como
               -- intento (una 33 sigue por el tope de su regla), salvo que el recálculo baje el tope por caso.
               CASE WHEN k.intentos >= v_tope AND (k.u_cuenta IS NOT FALSE OR v_tope_bajo) THEN 'tope_intentos'
                    WHEN k.d_tope IS NOT NULL AND k.n_disp >= k.d_tope THEN 'tope_disposicion'
                    WHEN k.con_base AND k.prox_cfg IS NULL THEN 'tope_franjas' END
             ELSE
               CASE WHEN k.intentos >= v_tope AND v_tope_bajo THEN 'tope_intentos'
                    WHEN k.d_tope IS NOT NULL AND k.n_disp >= k.d_tope AND k.d_tope_bajo THEN 'tope_disposicion' END
           END AS tope,
           (NOT k.fdc OR (k.retiene IS NOT NULL AND cardinality(k.retiene) = 0)) AS libre
    FROM k
  ),
  a AS (
    SELECT t.*,
           CASE
             WHEN t.fdc THEN CASE WHEN t.libre AND t.tope IS NULL AND NOT t.supl THEN 'reabierto' END
             WHEN t.estado = 'cerrado' THEN CASE WHEN t.tope IS NULL AND NOT t.supl THEN 'reabierto' END
             WHEN t.tope IS NOT NULL THEN CASE WHEN t.estado = 'asignado' THEN 'sacado_de_pantalla' ELSE 'cerrado' END
             -- R100.5 y DI-239: un agendado, reservado, asignado desde una agenda o sin base no cambia de próximo
             -- intento, pero sus intentos por franja se recuentan con las franjas de la foto (motivo `franjas`).
             WHEN t.fija OR NOT t.con_base THEN
               CASE WHEN t.pf_nuevo <> t.intentos_por_franja
                         OR COALESCE(t.u_franja, t.ultima_franja) IS DISTINCT FROM t.ultima_franja THEN 'reprogramado' END
             -- R100.6: la misma regla que el rechazo de un discado (sección D), con el próximo intento nuevo.
             WHEN t.estado = 'asignado'
                  AND invoke.no_disponible_para_discar(t.prox, t.agenda_desde, t.agenda_hasta,
                                                       t.reservado_para = t.asignado_a AND t.reserva_hasta > p_ahora,
                                                       t.paso, p_ahora) THEN 'sacado_de_pantalla'
             WHEN t.prox IS DISTINCT FROM t.disponible_desde OR t.pf_nuevo <> t.intentos_por_franja THEN 'reprogramado'
           END AS acc
    FROM t
  )
  SELECT a.caso_id, a.estado, a.acc,
         CASE WHEN a.acc IS NULL THEN NULL
              WHEN a.acc = 'reabierto' THEN CASE WHEN a.fdc THEN 'fuera_de_cuota' ELSE 'tope' END
              WHEN a.tope IS NOT NULL THEN a.tope
              WHEN a.acc = 'reprogramado' AND (a.fija OR NOT a.con_base) THEN 'franjas'
              ELSE 'proximo_intento' END,
         a.acc = 'sacado_de_pantalla',
         a.estado = 'cerrado' AND a.tope IS NULL AND a.supl AND a.libre,
         CASE WHEN a.acc IS NULL THEN a.estado
              WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN 'agendado'
              WHEN a.acc = 'reabierto' OR (a.acc = 'sacado_de_pantalla' AND a.tope IS NULL) THEN 'pendiente'
              WHEN a.tope IS NOT NULL THEN 'cerrado'
              ELSE a.estado END,
         CASE WHEN a.acc = 'reprogramado' AND (a.fija OR NOT a.con_base) THEN a.disponible_desde
              WHEN a.acc = 'reprogramado' OR (a.acc = 'sacado_de_pantalla' AND a.tope IS NULL) THEN a.prox
              WHEN a.acc = 'reabierto' AND a.fdc THEN p_ahora
              WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN (a.ra ->> 'disponible_desde')::timestamptz
              WHEN a.acc = 'reabierto' THEN COALESCE(a.prox, a.disponible_desde)
              ELSE a.disponible_desde END,
         CASE WHEN a.acc IS NULL THEN a.intentos_por_franja ELSE a.pf_nuevo END,
         CASE WHEN a.acc IS NULL THEN a.ultima_franja ELSE COALESCE(a.u_franja, a.ultima_franja) END,
         CASE WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN (a.ra ->> 'agenda_desde')::timestamptz
              WHEN a.tope IS NULL THEN a.agenda_desde END,
         CASE WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN (a.ra ->> 'agenda_hasta')::timestamptz
              WHEN a.tope IS NULL THEN a.agenda_hasta END,
         CASE WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN (a.ra ->> 'agenda_participante')::bigint
              WHEN a.tope IS NULL THEN a.agenda_participante END,
         CASE WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN a.ra ->> 'agenda_clase'
              WHEN a.tope IS NULL THEN a.agenda_clase END,
         a.disponible_desde, a.motivo_cierre,
         CASE WHEN a.acc = 'reabierto' AND a.fdc THEN invoke.cuotas_que_lo_sacaron(a.caso_id, p_cfg) END
  FROM a;
END $$;
-- CREATE OR REPLACE la deja SECURITY INVOKER: se repone como en la 0048.
ALTER FUNCTION invoke.recalculo_objetivos(bigint, jsonb, timestamptz, bigint[], jsonb) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R108.3 y C105 (DI-281): `levantar_suplente` es la de la 0048 con un corte. Con un cierre por `tope_disposicion`, mira
-- la regla cuyo tope cerró (en la cadena, la del principal) y no el código del hecho que cerró: si es la de una
-- disposición que no cuenta como intento, no levanta suplente. Con un principal en 3 Ocupado (que es intento) todo
-- sigue como en C105: se busca la condición con el código del hecho.
CREATE OR REPLACE FUNCTION invoke.levantar_suplente(p_ev invoke.evento, p_t timestamptz) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  ce      invoke.caso_estado;
  c       invoke.caso;
  est     invoke.estudio;
  v_tabla text := CASE WHEN p_ev.tipo IN ('disposicion_telefono', 'caso_recalculado') THEN 'telefono' ELSE 'encuesta' END;
  v_cod   smallint := (p_ev.datos ->> 'codigo')::smallint;
  cond    record;
  el      record;
  v_regla smallint;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = p_ev.caso_id;
  IF ce.estado IS DISTINCT FROM 'cerrado' THEN RETURN; END IF;
  IF p_ev.tipo = 'caso_recalculado' THEN
    v_cod := ce.ultima_disp_tel;
  END IF;
  IF v_tabla = 'encuesta' AND ce.ultima_disp_enc IS DISTINCT FROM v_cod THEN RETURN; END IF;
  IF v_tabla = 'telefono' AND ce.ultima_disp_tel IS DISTINCT FROM v_cod THEN RETURN; END IF;
  SELECT * INTO est FROM invoke.estudio WHERE id = ce.estudio_id;
  IF NOT est.sustitutos_habilitados THEN RETURN; END IF;
  -- C108, R108.3: ninguna 33 activa un suplente. En la cadena de C105 el tope por disposición que cierra es el de la
  -- regla del principal (`eslabon.regla`), aunque el hecho que cerró sea la disposición de un secundario: si esa regla
  -- es de una disposición que no cuenta como intento (la 33), no se agotaron los intentos y no hay suplente. En el
  -- recálculo, la regla de la última reintentable (la del tope por disposición de `recalculo_objetivos`).
  IF ce.motivo_cierre = 'tope_disposicion' THEN
    IF p_ev.tipo = 'caso_recalculado' THEN
      SELECT COALESCE((x.datos #>> '{eslabon,regla}')::smallint, d.codigo) INTO v_regla
      FROM invoke.evento x
      JOIN invoke.disposicion_telefono d ON d.version_diccionario = est.version_diccionario
                                        AND d.codigo = (x.datos ->> 'codigo')::smallint
      WHERE x.caso_id = p_ev.caso_id AND x.tipo = 'disposicion_telefono' AND d.estado = 'reintentable'
      ORDER BY x.id DESC LIMIT 1;
    ELSE
      v_regla := COALESCE((p_ev.datos #>> '{eslabon,regla}')::smallint, v_cod);
    END IF;
    IF EXISTS (SELECT 1 FROM invoke.disposicion_telefono d
               WHERE d.version_diccionario = est.version_diccionario AND d.codigo = v_regla AND NOT d.cuenta_intento) THEN
      RETURN;
    END IF;
  END IF;
  SELECT * INTO cond FROM invoke.condiciones_suplente(est.id) x WHERE x.tabla = v_tabla AND x.codigo = v_cod;
  IF NOT FOUND OR NOT cond.vale THEN RETURN; END IF;
  IF EXISTS (SELECT 1 FROM invoke.evento x WHERE x.caso_id = p_ev.caso_id AND x.tipo = 'suplente_activado') THEN
    RETURN;   -- un caso reabierto que vuelve a caer no pide otro reemplazo
  END IF;
  SELECT * INTO c FROM invoke.caso WHERE id = p_ev.caso_id;
  -- En uno a uno, un caso sin ranura propia y que ninguna ranura de la reserva nombra no tiene suplente
  -- previsto: no es un pedido (los estudios de antes no llenan el registro de reemplazos sin cubrir). Si la
  -- reserva llega después de que cayó, la carga la rechaza (tg_caso_suplente_valido).
  IF est.modo_suplentes = 'uno_a_uno' AND c.sustituto IS NULL
     AND (c.identificador IS NULL OR NOT EXISTS (
           SELECT 1 FROM invoke.caso s JOIN invoke.guia g ON g.id = s.guia_id AND g.de_suplentes
           WHERE s.estudio_id = c.estudio_id AND s.sustituto = c.identificador)) THEN
    RETURN;
  END IF;
  SELECT * INTO el FROM invoke.elegir_suplente(p_ev.caso_id);
  INSERT INTO invoke.evento (tipo, ocurrido_en, estudio_id, caso_id, autor, datos)
  VALUES ('suplente_activado', p_t, est.id, p_ev.caso_id, 'sistema', jsonb_build_object(
    'caso_caido', p_ev.caso_id, 'entrante', el.entrante, 'modo', el.modo, 'como_libre', el.como_libre,
    'ranura', el.ranura, 'motivo_cierre', ce.motivo_cierre, 'evento', p_ev.id,
    'disparo', jsonb_build_object('tabla', v_tabla, 'codigo', v_cod,
                                  'segun', CASE WHEN cond.anulacion IS NULL THEN 'diccionario' ELSE 'estudio' END)));
END $$;
-- CREATE OR REPLACE la deja SECURITY INVOKER: se repone como en la 0048 (los GRANT se conservan; no tiene).
ALTER FUNCTION invoke.levantar_suplente(invoke.evento, timestamptz) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ═════════════════════════════ D. Tablero y tasa de contacto (DI-282) ═════════════════════════════
-- Cuentan como intento solo las disposiciones que cuentan como intento: una caída del tronco no baja la contactabilidad
-- ni la tasa con la que el pacer predictivo calcula N. El tablero y la tasa siguen dando el mismo número (0015). En las
-- versiones 1 y 2 no cambia nada: toda disposición que llega cuenta como intento.
CREATE OR REPLACE FUNCTION invoke.tasa_contacto_observada(p_estudio bigint, p_franja text, p_desde timestamptz)
RETURNS TABLE (intentos integer, contactos_humanos integer, tasa numeric)
LANGUAGE sql STABLE AS $$
  WITH l AS (
    SELECT l.*, dt.estado, dt.simbolo
    FROM invoke.llamada l
    JOIN invoke.estudio e ON e.id = l.estudio_id
    LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = e.version_diccionario AND dt.codigo = l.disp_tel
    WHERE l.estudio_id = p_estudio AND l.tipo = 'encuesta' AND l.originada_en >= p_desde
      AND NOT l.descartada AND l.disp_tel IS NOT NULL AND COALESCE(dt.cuenta_intento, true)
      AND (p_franja IS NULL OR l.franja = p_franja)
  )
  -- Contacto humano: contestó o fue un abandono (alguien atendió del otro lado).
  SELECT count(*)::int,
         count(*) FILTER (WHERE estado = 'habilita_encuesta' OR simbolo = 'AB')::int,
         CASE WHEN count(*) > 0
              THEN round(count(*) FILTER (WHERE estado = 'habilita_encuesta' OR simbolo = 'AB')::numeric / count(*), 4) END
  FROM l
$$;

-- P1: las fallas de red por día. Al final: `tablero_actualizar` y `reconstruir_tablero` hacen INSERT ... SELECT *.
-- Solo metadatos (DEFAULT constante): no reescribe la tabla. Los días ya calculados quedan en 0 hasta que se rehacen.
ALTER TABLE invoke.tablero_dia ADD COLUMN fallas_red integer NOT NULL DEFAULT 0;

-- El de la 0048 con dos cambios: `intentos` filtra por `cuenta_intento` de la disposición vigente y `fallas_red`
-- cuenta las llamadas no descartadas ni atendidas que terminaron por una causa de red (por causa, no por la 33: vale
-- también para los estudios en la versión 1 o 2).
CREATE OR REPLACE FUNCTION invoke.tablero_calcular(p_estudio bigint, p_desde date, p_hasta date)
RETURNS SETOF invoke.tablero_dia
LANGUAGE sql STABLE AS $$
  WITH lim AS (
    SELECT (p_desde::timestamp AT TIME ZONE e.zona_horaria) AS t0,
           ((p_hasta + 1)::timestamp AT TIME ZONE e.zona_horaria) AS t1,
           e.zona_horaria AS tz, e.version_diccionario AS v
    FROM invoke.estudio e WHERE e.id = p_estudio
  ),
  l AS (
    SELECT l.*, dto.simbolo AS simbolo_orig, dto.estado AS estado_orig, dtv.simbolo AS simbolo_vig, dtv.estado AS estado_vig,
           dtv.cuenta_intento AS cuenta_vig,
           (l.originada_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(l.franja, 'fuera_de_franja') AS franja_r
    FROM invoke.llamada l
    CROSS JOIN lim
    LEFT JOIN invoke.disposicion_telefono dto ON dto.version_diccionario = lim.v AND dto.codigo = l.disp_tel_original
    LEFT JOIN invoke.disposicion_telefono dtv ON dtv.version_diccionario = lim.v AND dtv.codigo = l.disp_tel
    WHERE l.estudio_id = p_estudio AND l.tipo = 'encuesta' AND l.originada_en >= lim.t0 AND l.originada_en < lim.t1
  ),
  por_llamada AS (
    SELECT dia, franja_r AS franja,
           count(*)::int AS llamadas,
           count(*) FILTER (WHERE conectada_en IS NOT NULL)::int AS conectadas,
           count(*) FILTER (WHERE simbolo_orig = 'AB' AND estado_orig <> 'revision')::int AS abandonadas,
           count(*) FILTER (WHERE reclasificada)::int AS fp_amd,
           count(*) FILTER (WHERE disp_tel_original = 31)::int AS amd_maquina,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL AND COALESCE(cuenta_vig, true))::int AS intentos,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL AND estado_vig = 'habilita_encuesta')::int AS contactos,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL
                              AND (estado_vig = 'habilita_encuesta' OR simbolo_vig = 'AB'))::int AS contactos_humanos,
           count(*) FILTER (WHERE NOT descartada AND atendida_en IS NULL
                              AND causa_fin IN (SELECT q.codigo::text FROM invoke.causa_q850 q WHERE q.de_red))::int AS fallas_red
    FROM l GROUP BY dia, franja_r
  ),
  -- Disposiciones de encuesta de todo el estudio hasta el fin del rango: el cambio neto
  -- de un caso depende de su disposición anterior, aunque sea de otro día.
  -- C60 (0031): después de cada disposición, la vigente del caso es la de mayor posición
  -- (invoke.posicion_disp_enc), no la última escrita: corregir un intento viejo no cambia el caso.
  vig AS (
    SELECT e.id, e.caso_id, e.ocurrido_en, invoke.franja_del_evento(e.id, e.datos) AS franja,
           (max(ARRAY[invoke.posicion_disp_enc(e.id, e.datos), e.id, (e.datos ->> 'codigo')::bigint])
              OVER (PARTITION BY e.caso_id ORDER BY e.id))[3]::smallint AS codigo
    FROM invoke.evento e
    CROSS JOIN lim
    WHERE e.estudio_id = p_estudio AND e.tipo = 'disposicion_encuesta' AND e.ocurrido_en < lim.t1
  ),
  disp AS (
    SELECT e.ocurrido_en, e.franja, c.origen,
           COALESCE(d.simbolo = 'C' AND d.efecto_caso <> 'agendar', false) AS es_c,
           lag(COALESCE(d.simbolo = 'C' AND d.efecto_caso <> 'agendar', false))
             OVER (PARTITION BY e.caso_id ORDER BY e.id) AS era_c
    FROM vig e
    CROSS JOIN lim
    JOIN invoke.caso c ON c.id = e.caso_id
    LEFT JOIN invoke.disposicion_encuesta d ON d.version_diccionario = lim.v AND d.codigo = e.codigo
  ),
  por_completa AS (
    SELECT (ocurrido_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(franja, 'fuera_de_franja') AS franja,
           sum(es_c::int - COALESCE(era_c, false)::int)::int AS completas,
           COALESCE(sum(es_c::int - COALESCE(era_c, false)::int) FILTER (WHERE origen <> 'marco'), 0)::int AS completas_fuera_marco
    FROM disp CROSS JOIN lim
    WHERE ocurrido_en >= lim.t0
    GROUP BY 1, 2
  ),
  por_evento AS (
    SELECT (e.ocurrido_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(invoke.franja_del_evento(e.id, e.datos), 'fuera_de_franja') AS franja,
           count(*) FILTER (WHERE e.tipo = 'llamada_descartada')::int AS descartadas,
           count(*) FILTER (WHERE e.tipo <> 'llamada_descartada' AND e.datos ->> 'poblacion' = 'fresco')::int AS frescos,
           count(*) FILTER (WHERE e.tipo <> 'llamada_descartada' AND e.datos ->> 'poblacion' = 'reintento')::int AS reintentos
    FROM invoke.evento e CROSS JOIN lim
    WHERE e.estudio_id = p_estudio AND e.ocurrido_en >= lim.t0 AND e.ocurrido_en < lim.t1
      AND (e.tipo = 'llamada_descartada' OR (e.tipo IN ('caso_asignado', 'llamada_originada') AND e.datos ? 'poblacion'))
    GROUP BY 1, 2
  ),
  claves AS (
    SELECT dia, franja FROM por_llamada UNION SELECT dia, franja FROM por_completa UNION SELECT dia, franja FROM por_evento
  )
  SELECT p_estudio, k.dia, k.franja,
         COALESCE(a.llamadas, 0), COALESCE(a.conectadas, 0), COALESCE(a.abandonadas, 0), COALESCE(a.fp_amd, 0),
         COALESCE(a.amd_maquina, 0), COALESCE(a.intentos, 0), COALESCE(a.contactos, 0), COALESCE(a.contactos_humanos, 0),
         COALESCE(v.descartadas, 0), COALESCE(c.completas, 0), COALESCE(c.completas_fuera_marco, 0),
         COALESCE(v.frescos, 0), COALESCE(v.reintentos, 0), COALESCE(a.fallas_red, 0)
  FROM claves k
  LEFT JOIN por_llamada a ON a.dia = k.dia AND a.franja = k.franja
  LEFT JOIN por_completa c ON c.dia = k.dia AND c.franja = k.franja
  LEFT JOIN por_evento v ON v.dia = k.dia AND v.franja = k.franja
$$;

-- ═════════════════════════════ E. La causa de cada llamada, en detalle (R108.6 y P1, DI-284, DI-285) ═════════════════════════════
-- La vista de llamadas de la 0048, igual, con dos columnas al final (CREATE OR REPLACE VIEW solo agrega al final):
-- `causa_texto`, el texto de la causa Q.850 de la tabla única («causa no descripta» si no está; vacía sin causa), y
-- `sip_fin`, el código SIP final que ari guarda en `llamada_finalizada` cuando Asterisk lo manda (P1).
CREATE OR REPLACE VIEW invoke.llamada AS
  SELECT o.llamada_id,
         o.estudio_id,
         o.caso_id,
         COALESCE(con.participante_id, o.participante_id) AS participante_id,
         (o.datos ->> 'telefono_id')::bigint AS telefono_id,
         o.datos ->> 'numero'               AS numero,
         o.datos ->> 'modo'                 AS modo,
         COALESCE(o.datos ->> 'tipo', 'encuesta') AS tipo,
         o.ocurrido_en                      AS originada_en,
         ate.ocurrido_en                    AS atendida_en,
         con.ocurrido_en                    AS conectada_en,
         fin.ocurrido_en                    AS finalizada_en,
         (fin.datos ->> 'causa')            AS causa_fin,
         amd.datos ->> 'resultado'          AS amd,
         (dt.datos ->> 'codigo')::smallint  AS disp_tel_original,
         CASE WHEN rc.id IS NOT NULL THEN 32::smallint ELSE (dt.datos ->> 'codigo')::smallint END AS disp_tel,
         rc.id IS NOT NULL                  AS reclasificada,
         des.id IS NOT NULL                 AS descartada,
         gra.datos ->> 'archivo'            AS grabacion,
         EXTRACT(epoch FROM (fin.ocurrido_en - con.ocurrido_en))::integer AS segundos_conectada,
         EXTRACT(epoch FROM (fin.ocurrido_en - o.ocurrido_en))::integer   AS segundos_total,
         CASE WHEN o.datos ? 'franja' THEN o.datos ->> 'franja' ELSE fp.franja END AS franja,
         CASE WHEN fin.datos ->> 'causa' IS NOT NULL THEN COALESCE(q.texto, 'causa no descripta') END AS causa_texto,
         (fin.datos ->> 'sip')              AS sip_fin
  FROM invoke.evento o
  LEFT JOIN invoke.evento_franja_previa fp ON fp.evento_id = o.id
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_atendida'   ORDER BY id LIMIT 1) ate ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_conectada'  ORDER BY id LIMIT 1) con ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_finalizada' ORDER BY id LIMIT 1) fin ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'amd_resultado'      ORDER BY id LIMIT 1) amd ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'disposicion_telefono' LIMIT 1) dt ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'reclasificacion_amd' LIMIT 1) rc ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_descartada' LIMIT 1) des ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'grabacion' ORDER BY id DESC LIMIT 1) gra ON true
  LEFT JOIN invoke.causa_q850 q ON q.codigo::text = fin.datos ->> 'causa'
  WHERE o.tipo = 'llamada_originada';

-- El detalle de llamadas de C32 (0027) y el de todo el sistema de C55 (0029), iguales, con `causa_texto` y `sip_fin`
-- al lado de `causa_fin`. Cambia la forma que devuelven: DROP y CREATE (nadie depende de ellas en el catálogo; las que
-- las usan, como `mis_llamadas` y `buscar_intentos`, nombran sus columnas). El GRANT se vuelve a dar en G.
DROP FUNCTION invoke.detalle_llamadas(bigint, jsonb);
CREATE FUNCTION invoke.detalle_llamadas(p_estudio bigint, p_filtro jsonb)
RETURNS TABLE (llamada_id uuid, originada_en timestamptz, fecha date, hora time, estudio text, caso_id bigint,
               identificador text, muestra text, encuestador text, encuestador_uid text, modo text, disparo text,
               tipo text, numero text, atendida boolean, conectada boolean, segundos_total integer,
               segundos_conectada integer, amd text, causa_fin text, causa_texto text, sip_fin text, disp_tel smallint, disp_tel_etiqueta text,
               disp_tel_automatica boolean, disp_enc smallint, disp_enc_etiqueta text, motivo text)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  est     invoke.estudio;
  v_desde date;
  v_hasta date;
BEGIN
  SELECT * INTO est FROM invoke.estudio e WHERE e.id = p_estudio;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'estudio inexistente: %', p_estudio;
  END IF;
  BEGIN
    v_desde := (p_filtro ->> 'desde')::date;
    v_hasta := (p_filtro ->> 'hasta')::date;
  EXCEPTION WHEN others THEN
    RAISE EXCEPTION 'las fechas del pedido no son válidas';
  END;
  IF v_desde IS NULL OR v_hasta IS NULL THEN
    RAISE EXCEPTION 'el rango de fechas es obligatorio';
  END IF;
  IF v_hasta < v_desde THEN
    RAISE EXCEPTION 'la fecha final es anterior a la inicial';
  END IF;
  RETURN QUERY
  SELECT l.llamada_id, l.originada_en,
         (l.originada_en AT TIME ZONE est.zona_horaria)::date,
         date_trunc('second', (l.originada_en AT TIME ZONE est.zona_horaria))::time,
         est.codigo, l.caso_id, c.identificador, g.nombre,
         COALESCE(u.nombre, p.nombre), p.usuario_uid, l.modo,
         CASE WHEN o.datos ->> 'disparo' = 'automatico' THEN 'automatico'
              WHEN l.participante_id IS NULL OR l.modo IN ('power', 'predictivo') THEN 'discador'
              ELSE 'encuestador' END,
         l.tipo, l.numero, l.atendida_en IS NOT NULL, l.conectada_en IS NOT NULL,
         l.segundos_total, l.segundos_conectada, l.amd, l.causa_fin, l.causa_texto, l.sip_fin,
         l.disp_tel, dt.etiqueta, COALESCE((dte.datos ->> 'automatica')::boolean, false),
         (de.datos ->> 'codigo')::smallint, dd.etiqueta, de.datos ->> 'motivo'
  FROM invoke.llamada l
  JOIN invoke.evento o ON o.llamada_id = l.llamada_id AND o.tipo = 'llamada_originada'
  LEFT JOIN invoke.caso c ON c.id = l.caso_id
  LEFT JOIN invoke.guia g ON g.id = c.guia_id
  LEFT JOIN invoke.participante p ON p.id = l.participante_id
  LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid
  LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = est.version_diccionario AND dt.codigo = l.disp_tel
  LEFT JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = l.llamada_id AND x.tipo = 'disposicion_telefono'
                     ORDER BY x.id LIMIT 1) dte ON true
  LEFT JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = l.llamada_id AND x.tipo = 'disposicion_encuesta'
                     ORDER BY x.id DESC LIMIT 1) de ON true
  LEFT JOIN invoke.disposicion_encuesta dd ON dd.version_diccionario = est.version_diccionario
   AND dd.codigo = (de.datos ->> 'codigo')::smallint
  WHERE l.estudio_id = p_estudio AND NOT l.descartada
    AND l.originada_en >= (v_desde::timestamp AT TIME ZONE est.zona_horaria)
    AND l.originada_en <  ((v_hasta + 1)::timestamp AT TIME ZONE est.zona_horaria)
    AND (jsonb_array_length(COALESCE(p_filtro -> 'encuestadores', '[]')) = 0
         OR p.usuario_uid IN (SELECT jsonb_array_elements_text(p_filtro -> 'encuestadores')))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'disp_tel', '[]')) = 0
         OR l.disp_tel::int IN (SELECT jsonb_array_elements_text(p_filtro -> 'disp_tel')::int))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'disp_enc', '[]')) = 0
         OR (de.datos ->> 'codigo')::int IN (SELECT jsonb_array_elements_text(p_filtro -> 'disp_enc')::int))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'modos', '[]')) = 0
         OR l.modo IN (SELECT jsonb_array_elements_text(p_filtro -> 'modos')))
  ORDER BY l.originada_en, l.llamada_id;
END $$;

DROP FUNCTION invoke.detalle_llamadas_sistema(text, jsonb);
CREATE FUNCTION invoke.detalle_llamadas_sistema(p_uid text, p_filtro jsonb)
RETURNS TABLE (llamada_id uuid, originada_en timestamptz, fecha date, hora time, estudio text, caso_id bigint,
               identificador text, muestra text, encuestador text, encuestador_uid text, modo text, disparo text,
               tipo text, numero text, atendida boolean, conectada boolean, segundos_total integer,
               segundos_conectada integer, amd text, causa_fin text, causa_texto text, sip_fin text, disp_tel smallint, disp_tel_etiqueta text,
               disp_tel_automatica boolean, disp_enc smallint, disp_enc_etiqueta text, motivo text)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_zona  text := COALESCE(nullif(p_filtro ->> 'zona', ''), 'America/Montevideo');
  v_desde date;
  v_hasta date;
  v_ancho jsonb;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración descarga el detalle de llamadas de todo el sistema';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = v_zona) THEN
    RAISE EXCEPTION 'zona horaria desconocida: %', v_zona;
  END IF;
  BEGIN
    v_desde := (p_filtro ->> 'desde')::date;
    v_hasta := (p_filtro ->> 'hasta')::date;
  EXCEPTION WHEN others THEN
    RAISE EXCEPTION 'las fechas del pedido no son válidas';
  END;
  IF v_desde IS NULL OR v_hasta IS NULL THEN
    RAISE EXCEPTION 'el rango de fechas es obligatorio';
  END IF;
  IF v_hasta < v_desde THEN
    RAISE EXCEPTION 'la fecha final es anterior a la inicial';
  END IF;
  -- Cada estudio cuenta sus días en su zona: se le pide un día más de cada lado y se recorta acá.
  v_ancho := p_filtro || jsonb_build_object('desde', v_desde - 1, 'hasta', v_hasta + 1);
  RETURN QUERY
  SELECT d.llamada_id, d.originada_en,
         (d.originada_en AT TIME ZONE v_zona)::date,
         date_trunc('second', (d.originada_en AT TIME ZONE v_zona))::time,
         d.estudio, d.caso_id, d.identificador, d.muestra, d.encuestador, d.encuestador_uid, d.modo, d.disparo,
         d.tipo, d.numero, d.atendida, d.conectada, d.segundos_total, d.segundos_conectada, d.amd, d.causa_fin, d.causa_texto, d.sip_fin,
         d.disp_tel, d.disp_tel_etiqueta, d.disp_tel_automatica, d.disp_enc, d.disp_enc_etiqueta, d.motivo
  FROM invoke.estudio e
  CROSS JOIN LATERAL invoke.detalle_llamadas(e.id, v_ancho) d
  WHERE (jsonb_array_length(COALESCE(p_filtro -> 'estudios', '[]')) = 0
         OR e.id IN (SELECT jsonb_array_elements_text(p_filtro -> 'estudios')::bigint))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'tipos', '[]')) = 0
         OR d.tipo IN (SELECT jsonb_array_elements_text(p_filtro -> 'tipos')))
    AND d.originada_en >= (v_desde::timestamp AT TIME ZONE v_zona)
    AND d.originada_en <  ((v_hasta + 1)::timestamp AT TIME ZONE v_zona)
  ORDER BY d.originada_en, d.llamada_id;
END $$;

-- ═════════════════════════════ F. El aviso de caída del tronco (R108.5, DI-286) ═════════════════════════════
-- Los tres parámetros van en `parametro_global` (0042), con su historial, y se cambian en Administración → Telefonía.
-- Sus rangos los controla el disparador de reglas (sin ALTER TABLE: el pacer lee la tabla y después inserta en evento,
-- y la migración ya tiene evento). La de la 0042, más el umbral (1 a 99 %) y la ventana (1 a 120 minutos).
CREATE OR REPLACE FUNCTION invoke.tg_parametro_global_reglas() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'un parámetro global no se borra: se cambia su valor';
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.clave <> OLD.clave THEN
    RAISE EXCEPTION 'la clave de un parámetro global no cambia';
  END IF;
  IF NEW.clave = 'alerta_red_umbral_pct' AND NEW.valor NOT BETWEEN 1 AND 99 THEN
    RAISE EXCEPTION 'el umbral del aviso de caída del tronco es un porcentaje entre 1 y 99'
      USING ERRCODE = 'check_violation', CONSTRAINT = 'parametro_global_alerta_red_umbral';
  END IF;
  IF NEW.clave = 'alerta_red_ventana_min' AND NEW.valor NOT BETWEEN 1 AND 120 THEN
    RAISE EXCEPTION 'la ventana del aviso de caída del tronco va de 1 a 120 minutos'
      USING ERRCODE = 'check_violation', CONSTRAINT = 'parametro_global_alerta_red_ventana';
  END IF;
  NEW.modificado_por := invoke.autor_catalogo();
  NEW.modificado_en := clock_timestamp();
  RETURN NEW;
END $$;

SELECT set_config('invoke.autor', 'migración 0053', true);
INSERT INTO invoke.parametro_global (clave, valor, descripcion, modificado_por) VALUES
  ('alerta_red_ventana_min', 10,
   'Minutos hacia atrás que mira el aviso de caída del tronco', '-'),
  ('alerta_red_minimo_llamadas', 20,
   'Llamadas originadas en la ventana por debajo de las cuales el aviso de caída del tronco no aparece ni se va', '-'),
  ('alerta_red_umbral_pct', 20,
   'Porcentaje de las llamadas de la ventana que terminan por una causa de red (34, 38, 41, 42) por encima del cual aparece el aviso', '-');
SELECT set_config('invoke.autor', '', true);

-- La medición, una consulta sobre eventos (regla 2): las `llamada_originada` de la ventana, de todos los estudios y de
-- todos los tipos (el tronco es uno solo), y de ellas las que terminaron (su primera `llamada_finalizada`) por una
-- causa marcada `de_red` en la tabla única. `p_hasta` es el final de la ventana (ahora, si no se da). Las cotas van en
-- variables, así quedan en el Index Cond de evento_tipo_idx (como `llamadas_en_curso`, DI-210); la finalizada se busca
-- por evento_llamada_idx. `supera`: aparece («al menos el mínimo y más del umbral»); `baja`: se va («baja del
-- umbral», estricto: justo en el umbral no cambia). Con menos del mínimo, ninguna de las dos.
CREATE FUNCTION invoke.medicion_red_telefonica(p_hasta timestamptz DEFAULT NULL,
  OUT llamadas integer, OUT fallas integer, OUT porcentaje numeric, OUT por_causa jsonb,
  OUT ventana_min integer, OUT minimo integer, OUT umbral_pct integer, OUT desde timestamptz, OUT hasta timestamptz,
  OUT supera boolean, OUT baja boolean)
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
  v_desde timestamptz;
  v_hasta timestamptz;
BEGIN
  ventana_min := invoke.valor_parametro('alerta_red_ventana_min');
  minimo := invoke.valor_parametro('alerta_red_minimo_llamadas');
  umbral_pct := invoke.valor_parametro('alerta_red_umbral_pct');
  v_hasta := COALESCE(p_hasta, clock_timestamp());
  v_desde := v_hasta - make_interval(mins => ventana_min);
  desde := v_desde;
  hasta := v_hasta;
  WITH fin AS (
    SELECT (SELECT CASE WHEN f.datos ->> 'causa' ~ '^[0-9]{1,4}$' THEN (f.datos ->> 'causa')::int END
            FROM invoke.evento f
            WHERE f.llamada_id = o.llamada_id AND f.tipo = 'llamada_finalizada'
            ORDER BY f.id LIMIT 1) AS causa
    FROM invoke.evento o
    WHERE o.tipo = 'llamada_originada' AND o.ocurrido_en >= v_desde AND o.ocurrido_en <= v_hasta),
  por AS (SELECT fin.causa AS c, count(*)::int AS n FROM fin GROUP BY fin.causa)
  SELECT COALESCE(sum(por.n), 0)::int,
         COALESCE(sum(por.n) FILTER (WHERE q.de_red), 0)::int,
         COALESCE(jsonb_object_agg(por.c::text, por.n ORDER BY por.c) FILTER (WHERE q.de_red), '{}'::jsonb)
    INTO llamadas, fallas, por_causa
  FROM por LEFT JOIN invoke.causa_q850 q ON q.codigo = por.c;
  porcentaje := CASE WHEN llamadas > 0 THEN round(100.0 * fallas / llamadas, 1) END;
  supera := llamadas >= minimo AND fallas * 100 > umbral_pct * llamadas;
  baja := llamadas >= minimo AND fallas * 100 < umbral_pct * llamadas;
END $$;

-- El aviso abierto: el último hecho del aviso, si es un inicio; NULL si no hay ninguno abierto.
CREATE FUNCTION invoke.alerta_red_vigente() RETURNS invoke.evento LANGUAGE sql STABLE AS $$
  SELECT u.* FROM (SELECT e.* FROM invoke.evento e
                   WHERE e.tipo IN ('alerta_red_iniciada', 'alerta_red_terminada')
                   ORDER BY e.ocurrido_en DESC, e.id DESC LIMIT 1) u
  WHERE u.tipo = 'alerta_red_iniciada'
$$;

-- La evaluación: mide y, si hace falta, deja el hecho de inicio o el de fin, con la foto de la medición y de los
-- parámetros (el texto de después no cambia si se cambia el umbral). Devuelve 'iniciada', 'terminada' o NULL: dos
-- evaluaciones seguidas no repiten el hecho. Interna, sin GRANT: la llama `evaluar_alerta_red` (y los tests, con su
-- reloj).
CREATE FUNCTION invoke._evaluar_alerta_red(p_hasta timestamptz) RETURNS text LANGUAGE plpgsql AS $$
DECLARE
  m        record;
  v_abierto invoke.evento := invoke.alerta_red_vigente();
  v_datos  jsonb;
BEGIN
  SELECT * INTO m FROM invoke.medicion_red_telefonica(p_hasta);
  IF NOT (m.supera AND v_abierto.id IS NULL) AND NOT (m.baja AND v_abierto.id IS NOT NULL) THEN
    RETURN NULL;   -- con menos del mínimo, o sin cambio, el estado queda como está
  END IF;
  v_datos := jsonb_build_object('llamadas', m.llamadas, 'fallas', m.fallas, 'porcentaje', m.porcentaje,
    'por_causa', m.por_causa, 'ventana_min', m.ventana_min, 'minimo', m.minimo, 'umbral_pct', m.umbral_pct,
    'desde', m.desde, 'hasta', m.hasta);
  PERFORM set_config('invoke.alerta_red', 'evaluando', true);
  IF v_abierto.id IS NULL THEN
    INSERT INTO invoke.evento (tipo, ocurrido_en, autor, datos) VALUES ('alerta_red_iniciada', m.hasta, 'sistema', v_datos);
  ELSE
    INSERT INTO invoke.evento (tipo, ocurrido_en, autor, datos)
    VALUES ('alerta_red_terminada', m.hasta, 'sistema', v_datos || jsonb_build_object('inicio', v_abierto.id));
  END IF;
  PERFORM set_config('invoke.alerta_red', '', true);
  RETURN CASE WHEN v_abierto.id IS NULL THEN 'iniciada' ELSE 'terminada' END;
END $$;

-- La que llama ari en su latido (cada 30 s). SECURITY DEFINER: la aplicación no puede escribir estos hechos por su
-- cuenta (el disparador mira quién inserta). El candado pone en fila dos evaluaciones a la vez.
CREATE FUNCTION invoke.evaluar_alerta_red() RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.alerta_red', 0));
  RETURN invoke._evaluar_alerta_red(NULL);
END $$;

-- Forma y exclusividad de los dos hechos, como los del recálculo (0048): los escribe solo `_evaluar_alerta_red`, con la
-- marca de transacción `invoke.alerta_red` puesta y desde un rol que puede escribir los parámetros, cosa que la
-- aplicación no puede (la marca sola la podría poner cualquiera). Sin SECURITY DEFINER a propósito: mira quién
-- inserta. Son hechos del sistema, sin estudio, caso, participante ni llamada, con los datos exactos, y alternan: un
-- inicio solo sin un aviso abierto; un fin solo del aviso abierto, que nombra, y no antes de que empiece.
CREATE FUNCTION invoke.tg_evento_validar_alerta_red() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_abierto invoke.evento;
  v_claves  text[] := ARRAY['desde', 'fallas', 'hasta', 'llamadas', 'minimo', 'por_causa', 'porcentaje', 'umbral_pct',
                            'ventana_min'];
BEGIN
  IF NOT has_table_privilege('invoke.parametro_global', 'UPDATE')
     OR COALESCE(current_setting('invoke.alerta_red', true), '') <> 'evaluando' THEN
    RAISE EXCEPTION '% lo escribe solo invoke.evaluar_alerta_red, no la aplicación', NEW.tipo
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.estudio_id IS NOT NULL OR NEW.caso_id IS NOT NULL OR NEW.participante_id IS NOT NULL
     OR NEW.llamada_id IS NOT NULL OR NEW.autor IS DISTINCT FROM 'sistema' THEN
    RAISE EXCEPTION '% es un hecho del sistema: sin estudio, caso, participante ni llamada, y su autor es sistema', NEW.tipo
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.tipo = 'alerta_red_terminada' THEN
    v_claves := array_append(v_claves, 'inicio');
  END IF;
  IF jsonb_typeof(NEW.datos) IS DISTINCT FROM 'object'
     OR (SELECT array_agg(k ORDER BY k) FROM jsonb_object_keys(NEW.datos) k)
        IS DISTINCT FROM (SELECT array_agg(k ORDER BY k) FROM unnest(v_claves) k) THEN
    RAISE EXCEPTION '% mal formado: sus datos son %', NEW.tipo, array_to_string(v_claves, ', ')
      USING ERRCODE = 'check_violation';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.alerta_red', 0));
  v_abierto := invoke.alerta_red_vigente();
  IF NEW.tipo = 'alerta_red_iniciada' AND v_abierto.id IS NOT NULL THEN
    RAISE EXCEPTION 'ya hay un aviso de caída del tronco abierto (evento %)', v_abierto.id
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.tipo = 'alerta_red_terminada'
     AND (v_abierto.id IS NULL OR NEW.datos ->> 'inicio' IS DISTINCT FROM v_abierto.id::text
          OR NEW.ocurrido_en < v_abierto.ocurrido_en) THEN
    RAISE EXCEPTION 'alerta_red_terminada sin el aviso abierto que cierra' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_alerta_red() SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_alerta_red BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('alerta_red_iniciada', 'alerta_red_terminada'))
  EXECUTE FUNCTION invoke.tg_evento_validar_alerta_red();

-- ═════════════════════════════ G. Accesos (también en db/accesos_esperados.txt) ═════════════════════════════
-- La tabla de causas es de solo lectura para todos (la escribe esta migración), como el diccionario. ari (invoke_app)
-- pregunta la disposición de una falla de red.
GRANT SELECT ON invoke.causa_q850 TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.disposicion_falla_de_red(bigint) TO invoke_app;
-- Las dos del detalle, como antes del DROP (las mismas líneas de db/accesos_esperados.txt).
GRANT EXECUTE ON FUNCTION invoke.detalle_llamadas(bigint, jsonb), invoke.detalle_llamadas_sistema(text, jsonb) TO invoke_app;
-- R108.5: ari (invoke_app) evalúa el aviso; Observabilidad y la sala lo leen. `_evaluar_alerta_red` queda sin GRANT.
GRANT EXECUTE ON FUNCTION invoke.medicion_red_telefonica(timestamptz), invoke.alerta_red_vigente(),
                          invoke.evaluar_alerta_red() TO invoke_app;

-- ═════════════════════════════ H. Hechos: los dos tipos nuevos (último, NOT VALID) ═════════════════════════════
-- La lista de 0052 más alerta_red_iniciada y alerta_red_terminada (R108.5): 72 tipos. NOT VALID y al final, como desde
-- la 0046: no recorre el log con las escrituras frenadas; el VALIDATE va aparte en la guía.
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
  'lista_negra_reporte', 'lista_negra_validada', 'lista_negra_descartada', 'lista_negra_baja',
  'inactividad_iniciada', 'inactividad_terminada', 'suplente_activado',
  'limpieza_fuera_de_recorrido',
  'auditoria_consultada', 'auditoria_descargada',
  'recalculo_iniciado', 'caso_recalculado', 'recalculo_terminado',
  'liquidacion_configurada', 'liquidacion_cerrada', 'liquidacion_reabierta', 'liquidacion_descargada',
  'tipo_pausa_configurado',
  'alerta_red_iniciada', 'alerta_red_terminada')) NOT VALID;
