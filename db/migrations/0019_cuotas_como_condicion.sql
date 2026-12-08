-- 0019: C14, un solo armador de condiciones; las cuotas pasan a ser una condición
-- (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C14).
--
-- Una cuota deja de tener tres tipos fijos (pregunta, propiedad, área) que comparan texto exacto:
-- es un nombre, un objetivo y una condición en el mismo lenguaje de expresiones del cuestionario.
-- El conteo de cuotas es una invariante de la base (regla 3), así que el árbol se evalúa acá, con
-- una tercera implementación del lenguaje (las otras dos son invoke/dominio/expresiones.py y
-- web/js/expresiones.js). Cubre solo el subconjunto de operadores que produce el armador, y corre
-- la misma batería compartida que las otras dos (tests/test_c14.py). Una cuota con un operador
-- fuera del subconjunto no se guarda.
--
-- Dónde se evalúa una cuota se deduce de su condición (columna generada `momento`):
--   * solo propiedades de guía, estrato o area → 'pool': llena, saca del pool a los casos que la
--     cumplen, antes de discar;
--   * al menos una respuesta → 'entrevista': «Fuera de cuota» durante la entrevista, como antes.
--
-- Las cuotas existentes se convierten a su condición equivalente. `tipo`, `pregunta`, `propiedad`
-- y `valores` quedan sin uso; no se eliminan en esta migración.

-- ─────────────────────────── el evaluador (tercera implementación) ───────────────────────────

-- Gemelo de _numero / numero(): número JSON, o texto con un decimal simple. Ni booleanos ni null.
CREATE FUNCTION invoke.expr_numero(v jsonb) RETURNS numeric
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  t text;
  exp numeric;
BEGIN
  IF v IS NULL THEN RETURN NULL; END IF;
  IF jsonb_typeof(v) = 'number' THEN
    t := v #>> '{}';
  ELSIF jsonb_typeof(v) = 'string' THEN
    t := regexp_replace(v #>> '{}', '^\s+|\s+$', '', 'g');
    IF t !~ '^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$' THEN RETURN NULL; END IF;
  ELSE
    RETURN NULL;
  END IF;
  -- Python y JS trabajan en coma flotante: lo que se va a infinito no es un número, lo que se va
  -- a cero es cero. numeric no tiene ese límite y con exponentes absurdos ni siquiera convierte.
  exp := COALESCE(substring(t FROM '[eE]([+-]?\d+)$')::numeric, 0);
  IF exp > 400 THEN RETURN NULL; END IF;
  IF exp < -400 THEN RETURN 0; END IF;
  RETURN CASE WHEN abs(t::numeric) > 1.7976931348623157e308 THEN NULL ELSE t::numeric END;
END $$;

-- Gemelo de _igual / igual(): número con número; listas elemento a elemento; booleano solo con
-- booleano; el resto, igualdad exacta (null es igual a null).
CREATE FUNCTION invoke.expr_igual(a jsonb, b jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  na numeric := invoke.expr_numero(a);
  nb numeric := invoke.expr_numero(b);
  i  integer;
BEGIN
  a := COALESCE(a, 'null'); b := COALESCE(b, 'null');
  IF na IS NOT NULL AND nb IS NOT NULL THEN RETURN na = nb; END IF;
  IF jsonb_typeof(a) = 'array' OR jsonb_typeof(b) = 'array' THEN
    IF jsonb_typeof(a) <> 'array' OR jsonb_typeof(b) <> 'array'
       OR jsonb_array_length(a) <> jsonb_array_length(b) THEN
      RETURN false;
    END IF;
    FOR i IN 0 .. jsonb_array_length(a) - 1 LOOP
      IF NOT invoke.expr_igual(a -> i, b -> i) THEN RETURN false; END IF;
    END LOOP;
    RETURN true;
  END IF;
  RETURN a = b;
END $$;

-- Gemelo de verdadero().
CREATE FUNCTION invoke.expr_verdadero(v jsonb) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE jsonb_typeof(COALESCE(v, 'null'))
    WHEN 'null'    THEN false
    WHEN 'boolean' THEN v = 'true'
    WHEN 'number'  THEN (v #>> '{}')::numeric <> 0
    WHEN 'string'  THEN length(v #>> '{}') > 0
    WHEN 'array'   THEN jsonb_array_length(v) > 0
    ELSE v <> '{}'
  END
$$;

-- Los operadores que la base evalúa: los que produce el armador. SUBCONJUNTO_CUOTAS en Python y
-- OPERADORES_ARMADOR en web/js/condiciones.js tienen que ser exactamente estos (tests/test_c14.py).
CREATE FUNCTION invoke.condicion_operadores() RETURNS text[]
LANGUAGE sql IMMUTABLE AS $$
  SELECT ARRAY['!=', '<', '<=', '==', '>', '>=', 'and', 'cantidad', 'contiene', 'entre', 'in', 'not', 'or', 'vacio']
$$;

-- Evalúa una condición. `resp` son las respuestas (variable → valor) y `guia` las propiedades de
-- guía del caso (clave → valor, como invoke.caso_guia). Misma semántica que evaluar() en Python.
CREATE FUNCTION invoke.condicion_eval(e jsonb, resp jsonb, guia jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  op    text;
  args  jsonb;
  n     integer;
  v     jsonb;
  w     jsonb;
  x     numeric;
  y     numeric;
  z     numeric;
  i     integer;
BEGIN
  IF e IS NULL THEN RETURN 'null'; END IF;
  CASE jsonb_typeof(e)
    WHEN 'null', 'boolean', 'number', 'string' THEN RETURN e;
    WHEN 'array' THEN RAISE EXCEPTION 'las listas solo van como argumentos de un operador';
    ELSE NULL;
  END CASE;
  IF e ? 'var'  THEN RETURN COALESCE(COALESCE(resp, '{}') -> (e ->> 'var'), 'null'); END IF;
  IF e ? 'guia' THEN RETURN COALESCE(COALESCE(guia, '{}') -> (e ->> 'guia'), 'null'); END IF;
  IF e ? 'ficha' THEN RAISE EXCEPTION '{"ficha": …} ya no existe: usá {"guia": "clave"}'; END IF;
  op := e ->> 'op';
  args := COALESCE(e -> 'args', '[]');
  IF jsonb_typeof(args) <> 'array' THEN RAISE EXCEPTION 'args debe ser una lista'; END IF;
  n := jsonb_array_length(args);

  IF op = 'and' THEN
    FOR i IN 0 .. n - 1 LOOP
      IF NOT invoke.expr_verdadero(invoke.condicion_eval(args -> i, resp, guia)) THEN RETURN 'false'; END IF;
    END LOOP;
    RETURN 'true';
  ELSIF op = 'or' THEN
    FOR i IN 0 .. n - 1 LOOP
      IF invoke.expr_verdadero(invoke.condicion_eval(args -> i, resp, guia)) THEN RETURN 'true'; END IF;
    END LOOP;
    RETURN 'false';
  ELSIF op = 'not' THEN
    IF n <> 1 THEN RAISE EXCEPTION 'not espera 1 argumentos'; END IF;
    RETURN to_jsonb(NOT invoke.expr_verdadero(invoke.condicion_eval(args -> 0, resp, guia)));
  ELSIF op IN ('==', '!=') THEN
    IF n <> 2 THEN RAISE EXCEPTION '% espera 2 argumentos', op; END IF;
    RETURN to_jsonb(invoke.expr_igual(invoke.condicion_eval(args -> 0, resp, guia),
                                      invoke.condicion_eval(args -> 1, resp, guia)) = (op = '=='));
  ELSIF op IN ('<', '<=', '>', '>=') THEN
    IF n <> 2 THEN RAISE EXCEPTION '% espera 2 argumentos', op; END IF;
    x := invoke.expr_numero(invoke.condicion_eval(args -> 0, resp, guia));
    y := invoke.expr_numero(invoke.condicion_eval(args -> 1, resp, guia));
    IF x IS NULL OR y IS NULL THEN RETURN 'false'; END IF;
    RETURN to_jsonb(CASE op WHEN '<' THEN x < y WHEN '<=' THEN x <= y WHEN '>' THEN x > y ELSE x >= y END);
  ELSIF op = 'entre' THEN
    IF n <> 3 THEN RAISE EXCEPTION 'entre espera 3 argumentos'; END IF;
    x := invoke.expr_numero(invoke.condicion_eval(args -> 0, resp, guia));
    y := invoke.expr_numero(invoke.condicion_eval(args -> 1, resp, guia));
    z := invoke.expr_numero(invoke.condicion_eval(args -> 2, resp, guia));
    RETURN to_jsonb(x IS NOT NULL AND y IS NOT NULL AND z IS NOT NULL AND y <= x AND x <= z);
  ELSIF op = 'in' THEN
    IF n < 2 THEN RAISE EXCEPTION 'in espera al menos 2 argumentos'; END IF;
    v := invoke.condicion_eval(args -> 0, resp, guia);
    FOR i IN 1 .. n - 1 LOOP
      IF invoke.expr_igual(v, invoke.condicion_eval(args -> i, resp, guia)) THEN RETURN 'true'; END IF;
    END LOOP;
    RETURN 'false';
  ELSIF op = 'contiene' THEN
    IF n <> 2 THEN RAISE EXCEPTION 'contiene espera 2 argumentos'; END IF;
    v := invoke.condicion_eval(args -> 0, resp, guia);
    w := invoke.condicion_eval(args -> 1, resp, guia);
    IF jsonb_typeof(v) <> 'array' THEN
      RETURN to_jsonb(v <> 'null' AND invoke.expr_igual(v, w));
    END IF;
    RETURN to_jsonb(EXISTS (SELECT 1 FROM jsonb_array_elements(v) t(x) WHERE invoke.expr_igual(t.x, w)));
  ELSIF op = 'vacio' THEN
    IF n <> 1 THEN RAISE EXCEPTION 'vacio espera 1 argumentos'; END IF;
    v := invoke.condicion_eval(args -> 0, resp, guia);
    RETURN to_jsonb(v = 'null' OR v = '""' OR v = '[]');
  ELSIF op = 'cantidad' THEN
    IF n <> 1 THEN RAISE EXCEPTION 'cantidad espera 1 argumentos'; END IF;
    v := invoke.condicion_eval(args -> 0, resp, guia);
    RETURN to_jsonb(CASE jsonb_typeof(v) WHEN 'null' THEN 0 WHEN 'array' THEN jsonb_array_length(v) ELSE 1 END);
  END IF;
  RAISE EXCEPTION 'operador desconocido para la base: %', COALESCE(op, '(ninguno)');
END $$;

-- Qué tiene de malo una condición para la base, o NULL si se puede guardar: un operador fuera del
-- subconjunto, una aridad mal, un nodo inválido, más de 64 niveles o más de 500 nodos.
CREATE FUNCTION invoke.condicion_error_nodo(e jsonb, prof integer, INOUT nodos integer, OUT error text)
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  op   text;
  n    integer;
  i    integer;
  sub  record;
BEGIN
  nodos := nodos + 1;
  IF nodos > 500 THEN error := 'la condición es demasiado grande (más de 500 nodos)'; RETURN; END IF;
  IF prof > 64 THEN error := 'la condición está demasiado anidada (más de 64 niveles)'; RETURN; END IF;
  CASE jsonb_typeof(e)
    WHEN 'null', 'boolean', 'number', 'string' THEN RETURN;
    WHEN 'array' THEN error := 'las listas solo van como argumentos de un operador'; RETURN;
    ELSE NULL;
  END CASE;
  IF e ? 'ficha' THEN error := '{"ficha": …} ya no existe: usá {"guia": "clave"}'; RETURN; END IF;
  IF e ? 'var' OR e ? 'guia' THEN
    IF (SELECT count(*) FROM jsonb_object_keys(e)) <> 1
       OR jsonb_typeof(e -> CASE WHEN e ? 'var' THEN 'var' ELSE 'guia' END) <> 'string' THEN
      error := 'var y guia van solos y con un texto';
    END IF;
    RETURN;
  END IF;
  op := e ->> 'op';
  IF op IS NULL OR NOT (op = ANY (invoke.condicion_operadores())) THEN
    error := format('el operador %s no está entre los que evalúa la base (%s)', COALESCE(op, '(ninguno)'),
                    array_to_string(invoke.condicion_operadores(), ' '));
    RETURN;
  END IF;
  IF EXISTS (SELECT 1 FROM jsonb_object_keys(e) k WHERE k NOT IN ('op', 'args')) THEN
    error := 'un operador lleva solo op y args'; RETURN;
  END IF;
  IF jsonb_typeof(COALESCE(e -> 'args', '[]')) <> 'array' THEN error := 'args debe ser una lista'; RETURN; END IF;
  n := jsonb_array_length(COALESCE(e -> 'args', '[]'));
  IF (op IN ('not', 'vacio', 'cantidad') AND n <> 1)
     OR (op IN ('==', '!=', '<', '<=', '>', '>=', 'contiene') AND n <> 2)
     OR (op = 'entre' AND n <> 3)
     OR (op = 'in' AND n < 2) THEN
    error := format('%s no lleva %s argumentos', op, n); RETURN;
  END IF;
  FOR i IN 0 .. n - 1 LOOP
    SELECT * INTO sub FROM invoke.condicion_error_nodo(e -> 'args' -> i, prof + 1, nodos);
    nodos := sub.nodos;
    IF sub.error IS NOT NULL THEN error := sub.error; RETURN; END IF;
  END LOOP;
END $$;

CREATE FUNCTION invoke.condicion_error(e jsonb) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN e IS NULL THEN 'falta la condición'
              ELSE (SELECT r.error FROM invoke.condicion_error_nodo(e, 1, 0) r) END
$$;

-- Las preguntas que lee una condición. Si lee alguna, se evalúa durante la entrevista.
CREATE FUNCTION invoke.condicion_variables(e jsonb) RETURNS text[]
LANGUAGE sql IMMUTABLE AS $$
  SELECT COALESCE(array_agg(DISTINCT v #>> '{}' ORDER BY v #>> '{}'), '{}')
  FROM jsonb_path_query(e, 'lax $.**.var') v
  WHERE jsonb_typeof(v) = 'string'
$$;

-- ─────────────────────────── el contexto de un caso ───────────────────────────

-- Las propiedades de guía del caso, como las ve el motor del cuestionario (C13,
-- invoke/servicios/muestra.py: guia_del_caso): la clave de la categoría, el número o el texto, más
-- las reservadas estrato y area. Una categoría sin mapear no tiene valor.
-- En plpgsql y no en SQL: con un agregado, una función SQL no se expande en línea y se vuelve a
-- planificar en cada llamada; plpgsql guarda el plan por sesión. El pool la llama una vez por caso.
CREATE FUNCTION invoke.caso_guia(p_caso bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
BEGIN
  RETURN (
  SELECT COALESCE(jsonb_object_agg(k, v), '{}')
  FROM (
    SELECT p.clave AS k,
           CASE p.tipo
             WHEN 'categorica' THEN to_jsonb(cat.clave)
             WHEN 'numerica'   THEN to_jsonb(CASE WHEN v.valor_num = trunc(v.valor_num) THEN trunc(v.valor_num) ELSE v.valor_num END)
             ELSE to_jsonb(v.valor_texto)
           END AS v
    FROM invoke.caso_propiedad v
    JOIN invoke.propiedad_guia p ON p.id = v.propiedad_id
    LEFT JOIN invoke.propiedad_categoria cat ON cat.id = v.categoria_id
    WHERE v.caso_id = p_caso
    UNION ALL
    SELECT r.k, r.v FROM invoke.caso c,
      LATERAL (VALUES ('estrato', to_jsonb(c.estrato)), ('area', to_jsonb(c.area))) r(k, v)
    WHERE c.id = p_caso
  ) x
  WHERE v IS NOT NULL);
END $$;

-- Las respuestas vigentes del caso, variable → valor.
CREATE FUNCTION invoke.caso_respuestas(p_caso bigint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
BEGIN
  RETURN (SELECT COALESCE(jsonb_object_agg(variable, valor), '{}') FROM invoke.respuesta_vigente WHERE caso_id = p_caso);
END $$;

-- ¿Una condición incluye al caso? Con las respuestas vigentes, o con las que se pasen.
CREATE FUNCTION invoke.caso_cumple(p_condicion jsonb, p_caso bigint, p_respuestas jsonb DEFAULT NULL) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT invoke.expr_verdadero(invoke.condicion_eval(
    p_condicion,
    CASE WHEN cardinality(invoke.condicion_variables(p_condicion)) = 0 THEN '{}'
         ELSE COALESCE(p_respuestas, invoke.caso_respuestas(p_caso)) END,
    invoke.caso_guia(p_caso)))
$$;

-- ─────────────────────────── las cuotas ───────────────────────────

-- El catálogo no puede tener una propiedad que se llame como una reservada: {"guia": "area"} es
-- siempre el área del caso.
ALTER TABLE invoke.propiedad_guia ADD CONSTRAINT propiedad_guia_clave_no_reservada
  CHECK (clave NOT IN ('estrato', 'area'));

ALTER TABLE invoke.cuota ADD COLUMN condicion jsonb;
ALTER TABLE invoke.cuota ALTER COLUMN tipo DROP NOT NULL;
ALTER TABLE invoke.cuota ALTER COLUMN valores DROP NOT NULL;

-- Conversión. Igual que antes, salvo dos cosas que ahora siguen al lenguaje (DI-66):
--   * los valores se comparan con la igualdad del lenguaje: texto numérico como número;
--   * una cuota de propiedad lee el catálogo (caso_propiedad), no `caso.propiedades`, que desde C12
--     es solo para la ficha. Si el valor era el texto de una categoría, pasa a su clave.
UPDATE invoke.cuota q SET condicion = CASE q.tipo
  WHEN 'area' THEN jsonb_build_object('op', 'in', 'args',
    jsonb_build_array(jsonb_build_object('guia', 'area')) || to_jsonb(q.valores))
  WHEN 'propiedad' THEN jsonb_build_object('op', 'in', 'args',
    jsonb_build_array(jsonb_build_object('guia', q.propiedad)) || (
      SELECT jsonb_agg(COALESCE(cat.clave, u.v) ORDER BY u.o)
      FROM unnest(q.valores) WITH ORDINALITY u(v, o)
      LEFT JOIN LATERAL (
        SELECT c.clave FROM invoke.propiedad_guia p JOIN invoke.propiedad_categoria c ON c.propiedad_id = p.id
        WHERE p.clave = q.propiedad AND (c.clave = u.v OR lower(c.etiqueta) = lower(u.v))
        ORDER BY (c.clave = u.v) DESC, c.id LIMIT 1) cat ON true))
  WHEN 'pregunta' THEN CASE WHEN cardinality(q.valores) = 1
    THEN jsonb_build_object('op', 'contiene', 'args', jsonb_build_array(jsonb_build_object('var', q.pregunta), q.valores[1]))
    ELSE jsonb_build_object('op', 'or', 'args', (
      SELECT jsonb_agg(jsonb_build_object('op', 'contiene', 'args', jsonb_build_array(jsonb_build_object('var', q.pregunta), u.v)) ORDER BY u.o)
      FROM unnest(q.valores) WITH ORDINALITY u(v, o)))
  END
END;

ALTER TABLE invoke.cuota ALTER COLUMN condicion SET NOT NULL;
ALTER TABLE invoke.cuota ADD CONSTRAINT cuota_condicion_valida
  CHECK (jsonb_typeof(condicion) = 'object' AND condicion ? 'op' AND invoke.condicion_error(condicion) IS NULL);
ALTER TABLE invoke.cuota ADD COLUMN momento text NOT NULL
  GENERATED ALWAYS AS (CASE WHEN cardinality(invoke.condicion_variables(condicion)) > 0 THEN 'entrevista' ELSE 'pool' END) STORED;
COMMENT ON COLUMN invoke.cuota.condicion IS
  'C14: qué casos caen en la cuota, en el lenguaje de expresiones (subconjunto de invoke.condicion_operadores()).';
COMMENT ON COLUMN invoke.cuota.momento IS
  'C14: pool si la condición solo usa propiedades de guía, estrato o area (llena, saca casos del pool); entrevista si usa alguna respuesta.';
COMMENT ON COLUMN invoke.cuota.tipo IS 'Sin uso desde C14 (0019): la cuota es su condición.';

CREATE OR REPLACE FUNCTION invoke.caso_en_cuota(q invoke.cuota, c invoke.caso) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT invoke.caso_cumple(q.condicion, c.id)
$$;

CREATE OR REPLACE VIEW invoke.cuota_avance AS
  SELECT q.id AS cuota_id, q.estudio_id, q.nombre, q.tipo, q.pregunta, q.propiedad, q.valores, q.activa,
         COALESCE(q.objetivo, round(e.objetivo_completas * q.porcentaje / 100)::int) AS objetivo,
         (SELECT count(*) FROM invoke.caso c JOIN invoke.caso_ultima_disp_enc u ON u.caso_id = c.id AND u.codigo = 3
           WHERE c.estudio_id = q.estudio_id AND invoke.caso_en_cuota(q, c))::int AS logradas,
         (SELECT count(*) FROM invoke.caso c JOIN invoke.caso_ultima_disp_enc u ON u.caso_id = c.id AND u.codigo = 3
           WHERE c.estudio_id = q.estudio_id AND c.origen <> 'marco'
             AND invoke.caso_en_cuota(q, c))::int AS logradas_fuera_marco,
         q.condicion, q.momento, q.objetivo AS objetivo_absoluto, q.porcentaje
  FROM invoke.cuota q JOIN invoke.estudio e ON e.id = q.estudio_id;

DROP VIEW invoke.cuota_llena;
CREATE VIEW invoke.cuota_llena AS
  SELECT * FROM invoke.cuota_avance
  WHERE activa AND objetivo IS NOT NULL AND logradas >= objetivo;

-- Durante la entrevista: las cuotas llenas en las que el caso cae con sus respuestas vigentes más
-- las en curso. Una cuota se mira recién cuando todas las preguntas que usa tienen respuesta: así
-- «no contiene» o «no es» no sacan a nadie por una pregunta que todavía no se hizo.
CREATE OR REPLACE FUNCTION invoke.evaluar_cuotas(p_caso bigint, p_respuestas jsonb) RETURNS TABLE (cuota_id bigint, nombre text)
LANGUAGE sql STABLE AS $$
  WITH r AS (SELECT jsonb_strip_nulls(invoke.caso_respuestas(p_caso) || COALESCE(p_respuestas, '{}')) AS resp)
  SELECT l.cuota_id, l.nombre
  FROM invoke.cuota_llena l
  JOIN invoke.caso c ON c.id = p_caso AND c.estudio_id = l.estudio_id
  CROSS JOIN r
  WHERE r.resp ?& invoke.condicion_variables(l.condicion)
    AND invoke.caso_cumple(l.condicion, p_caso, r.resp)
$$;

-- Antes de discar: las condiciones de las cuotas llenas que se controlan en el pool.
CREATE FUNCTION invoke.cuotas_pool_llenas(p_estudio bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT COALESCE(jsonb_agg(l.condicion), '[]') FROM invoke.cuota_llena l
  WHERE l.estudio_id = p_estudio AND l.momento = 'pool'
$$;

-- ¿Lo saca del pool alguna de esas condiciones? Sin cuotas llenas no lee la guía. En plpgsql por lo
-- mismo que caso_guia; el pool la pasa al final de sus filtros (sobre ce.caso_id), así se evalúa solo
-- para los casos que ya están en condiciones de discarse.
CREATE FUNCTION invoke.caso_excluido_por_cuota(p_caso bigint, p_condiciones jsonb) RETURNS boolean
LANGUAGE plpgsql STABLE AS $$
DECLARE
  g jsonb;
  i integer;
BEGIN
  IF p_condiciones IS NULL OR jsonb_array_length(p_condiciones) = 0 THEN RETURN false; END IF;
  g := invoke.caso_guia(p_caso);
  FOR i IN 0 .. jsonb_array_length(p_condiciones) - 1 LOOP
    IF invoke.expr_verdadero(invoke.condicion_eval(p_condiciones -> i, '{}', g)) THEN RETURN true; END IF;
  END LOOP;
  RETURN false;
END $$;

-- Cuántos casos de la muestra cargada caen en una condición de pool (P1, vista previa de la cuota).
CREATE FUNCTION invoke.cuota_vista_previa(p_estudio bigint, p_condicion jsonb) RETURNS integer
LANGUAGE sql STABLE AS $$
  SELECT count(*)::int FROM invoke.caso c
  WHERE c.estudio_id = p_estudio AND c.origen = 'marco'
    AND invoke.expr_verdadero(invoke.condicion_eval(p_condicion, '{}', invoke.caso_guia(c.id)))
$$;

-- El pool, igual que en 0010 salvo la exclusión por cuotas, que ahora es la condición.
CREATE OR REPLACE FUNCTION invoke.pool_elegible(p_estudio bigint, p_ahora timestamptz)
RETURNS TABLE (caso_id bigint, guia_id bigint, prioridad integer, orden double precision,
               abandonada_previa boolean, fresco boolean)
LANGUAGE sql STABLE AS $$
  SELECT ce.caso_id, c.guia_id, g.prioridad, c.orden_aleatorio, ce.abandonada_previa, ce.intentos = 0
  FROM invoke.caso_estado ce
  JOIN invoke.caso c ON c.id = ce.caso_id
  JOIN invoke.guia g ON g.id = ce.guia_id AND g.activa
  WHERE ce.estudio_id = p_estudio
    AND ce.activo
    AND ce.asignado_a IS NULL
    AND (ce.estado = 'pendiente' OR (ce.estado = 'agendado' AND ce.agenda_hasta < p_ahora))
    AND ce.disponible_desde <= p_ahora
    AND EXISTS (SELECT 1 FROM invoke.telefono t WHERE t.caso_id = c.id
                AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado))
    AND NOT invoke.caso_excluido_por_cuota(ce.caso_id, (SELECT invoke.cuotas_pool_llenas(p_estudio)))
$$;

CREATE OR REPLACE FUNCTION invoke.tomar_del_pool(
  p_estudio bigint, p_ahora timestamptz, p_fresco boolean, p_cantidad integer,
  p_solo_abandonadas boolean DEFAULT false, p_excluir_abandonadas boolean DEFAULT false
) RETURNS SETOF bigint LANGUAGE plpgsql AS $$
DECLARE
  v_llenas jsonb   := invoke.cuotas_pool_llenas(p_estudio);
  v_n      integer := 0;
  g        record;
  r        record;
BEGIN
  FOR g IN SELECT id FROM invoke.guia WHERE estudio_id = p_estudio AND activa ORDER BY prioridad DESC, id LOOP
    FOR r IN
      SELECT ce.caso_id
      FROM invoke.caso c
      JOIN invoke.caso_estado ce ON ce.caso_id = c.id
      WHERE c.estudio_id = p_estudio AND c.guia_id = g.id
        AND ce.activo AND ce.asignado_a IS NULL
        AND (ce.estado = 'pendiente' OR (ce.estado = 'agendado' AND ce.agenda_hasta < p_ahora))
        AND ce.disponible_desde <= p_ahora
        AND (ce.intentos = 0) = p_fresco
        AND (NOT p_solo_abandonadas OR ce.abandonada_previa)
        AND (NOT p_excluir_abandonadas OR NOT ce.abandonada_previa)
        AND EXISTS (SELECT 1 FROM invoke.telefono t WHERE t.caso_id = c.id
                    AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado))
        AND NOT invoke.caso_excluido_por_cuota(ce.caso_id, v_llenas)
      ORDER BY c.orden_aleatorio
      LIMIT p_cantidad - v_n
      FOR UPDATE OF ce SKIP LOCKED
    LOOP
      RETURN NEXT r.caso_id;
      v_n := v_n + 1;
    END LOOP;
    EXIT WHEN v_n >= p_cantidad;
  END LOOP;
END $$;

-- CREATE OR REPLACE vuelve los atributos a los de la sentencia: se repiten los de 0010.
ALTER FUNCTION invoke.tomar_del_pool(bigint, timestamptz, boolean, integer, boolean, boolean)
  SECURITY DEFINER SET search_path = invoke, pg_temp;

-- Ya no las usa nadie: el pool mira la condición.
DROP FUNCTION invoke.areas_llenas(bigint);
DROP FUNCTION invoke.propiedades_llenas(bigint);

-- ─────────────────────────── accesos ───────────────────────────
-- Las vistas de cuotas llaman a estas funciones con los privilegios de quien consulta, y el CHECK
-- y la columna generada de invoke.cuota, con los de quien escribe.
GRANT SELECT ON invoke.cuota_llena TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION
  invoke.expr_numero(jsonb), invoke.expr_igual(jsonb, jsonb), invoke.expr_verdadero(jsonb),
  invoke.condicion_operadores(), invoke.condicion_eval(jsonb, jsonb, jsonb),
  invoke.condicion_error_nodo(jsonb, integer, integer), invoke.condicion_error(jsonb), invoke.condicion_variables(jsonb),
  invoke.caso_guia(bigint), invoke.caso_respuestas(bigint), invoke.caso_cumple(jsonb, bigint, jsonb)
  TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.cuotas_pool_llenas(bigint), invoke.caso_excluido_por_cuota(bigint, jsonb),
  invoke.cuota_vista_previa(bigint, jsonb) TO invoke_app;
