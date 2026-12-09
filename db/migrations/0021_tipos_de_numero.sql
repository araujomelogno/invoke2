-- 0021 — Tipos de número discables (C17, specs/INVOKE 2 — C17 a C20 …, sección C17).
--
-- La regla fija de la 0013 (`^[249][0-9]{7}$`) pasa a una tabla administrable de tipos. Cada tipo
-- tiene un patrón sobre el número normalizado, si se puede cargar en la guía, si el pacer lo puede
-- discar y la plantilla de la cadena que recibe Asterisk (reemplaza a INVOKE_TRUNK). Más una lista
-- de números que nunca se discan, que la base hace cumplir en toda originación.
--
--   * `invoke.telefono_discable(n)` devuelve el tipo (su clave), no un booleano. NULL: no es de
--     ningún tipo o está en la lista de números que nunca se discan.
--   * Ningún patrón se solapa con otro: los patrones son de un lenguaje restringido (dígitos,
--     clases de dígitos y repeticiones acotadas) donde el solapamiento se puede decidir, y un
--     disparador lo impide.
--   * La normalización quita el prefijo 598 cuando lo que queda es un número de algún tipo, no
--     según el largo. Para todo número que ya se podía discar da lo mismo que antes.
--   * `llamada_originada` guarda el tipo y la cadena discada; la cadena la arma la base con la
--     plantilla vigente en ese momento, y el comando `originar` la lleva a services/ari.

-- ─────────────────────────── patrones ───────────────────────────
-- Lenguaje de los patrones: ^ … $ con, en el medio, una secuencia de dígitos sueltos o clases
-- de dígitos ([249], [0-8]), cada uno con una repetición opcional {n} o {n,m}. Alcanza para un
-- plan de numeración y deja decidir si dos patrones se solapan.

-- Los dígitos de una clase: '[2-49]' → '2349'; '7' → '7'.
CREATE FUNCTION invoke.patron_clase(c text) RETURNS text
LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE
  s   text := CASE WHEN c LIKE '[%' THEN substr(c, 2, length(c) - 2) ELSE c END;
  r   text := '';
  i   integer := 1;
  a   integer;
  b   integer;
BEGIN
  WHILE i <= length(s) LOOP
    IF substr(s, i + 1, 1) = '-' AND i + 2 <= length(s) THEN
      a := substr(s, i, 1)::integer; b := substr(s, i + 2, 1)::integer;
      FOR d IN a..b LOOP r := r || d::text; END LOOP;
      i := i + 3;
    ELSE
      r := r || substr(s, i, 1);
      i := i + 1;
    END IF;
  END LOOP;
  -- Sin repetidos y en orden.
  RETURN (SELECT string_agg(DISTINCT x, '' ORDER BY x) FROM regexp_split_to_table(r, '') x);
END $$;

-- Los elementos de un patrón, en orden: qué dígitos admite y cuántas veces.
CREATE FUNCTION invoke.patron_tokens(p text)
RETURNS TABLE (i integer, digitos text, minimo integer, maximo integer)
LANGUAGE sql IMMUTABLE STRICT ROWS 8 AS $$
  SELECT row_number() OVER ()::integer,
         invoke.patron_clase(m[1]),
         COALESCE(m[3]::integer, 1),
         COALESCE(m[5]::integer, m[3]::integer, 1)
  FROM regexp_matches(substr(p, 2, length(p) - 2), '(\[[0-9-]+\]|[0-9])(\{([0-9]+)(,([0-9]+))?\})?', 'g') AS m
$$;

-- ¿Es un patrón del lenguaje restringido, de 1 a 15 dígitos?
CREATE FUNCTION invoke.patron_valido(p text) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT AS $$
  SELECT p ~ '^\^((\[([0-9](-[0-9])?)+\]|[0-9])(\{[0-9]{1,2}(,[0-9]{1,2})?\})?)+[$]$'
     AND NOT EXISTS (SELECT 1 FROM invoke.patron_tokens(p) t WHERE t.minimo > t.maximo OR t.maximo = 0)
     AND (SELECT sum(maximo) FROM invoke.patron_tokens(p)) <= 15
$$;

-- Cada largo posible del patrón como una lista de posiciones: qué dígitos admite cada una.
CREATE FUNCTION invoke.patron_expandir(p text) RETURNS SETOF text[]
LANGUAGE sql IMMUTABLE STRICT ROWS 4 AS $$
  WITH RECURSIVE t AS (SELECT * FROM invoke.patron_tokens(p)),
  x(i, pos) AS (
    SELECT 0, ARRAY[]::text[]
    UNION ALL
    SELECT t.i, x.pos || array_fill(t.digitos, ARRAY[n])
    FROM x JOIN t ON t.i = x.i + 1
    CROSS JOIN LATERAL generate_series(t.minimo, t.maximo) n
  )
  SELECT pos FROM x WHERE i = (SELECT max(i) FROM t)
$$;

-- Dos patrones se solapan si algún número los cumple a los dos: un mismo largo en el que cada
-- posición admite algún dígito en común.
CREATE FUNCTION invoke.patrones_se_solapan(a text, b text) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT SET jit = off AS $$
  SELECT EXISTS (
    SELECT 1 FROM invoke.patron_expandir(a) ea, invoke.patron_expandir(b) eb
    WHERE cardinality(ea) = cardinality(eb)
      AND NOT EXISTS (SELECT 1 FROM generate_subscripts(ea, 1) k WHERE translate(ea[k], eb[k], '') = ea[k]))
$$;

-- Las estimaciones de filas (ROWS) y jit = off importan: con las de fábrica, el planificador
-- supone millones de filas en las consultas recursivas y compila con JIT cada llamada (~0,3 s).

-- Todas las combinaciones de las posiciones fijas del principio: '[24][0-9]{7}' → 2, 4;
-- '80[05][0-9]{4}' → 800, 805. Vacío si la primera posición admite cualquier dígito.
CREATE FUNCTION invoke.patron_prefijos(p text) RETURNS SETOF text
LANGUAGE sql IMMUTABLE STRICT ROWS 10 SET jit = off AS $$
  WITH RECURSIVE e AS (
    SELECT pos, (SELECT COALESCE(min(k) - 1, cardinality(pos)) FROM generate_subscripts(pos, 1) k
                 WHERE pos[k] = '0123456789') AS fijas
    FROM invoke.patron_expandir(p) pos
  ),
  c(pos, fijas, k, txt) AS (
    SELECT pos, fijas, 0, '' FROM e WHERE fijas > 0
    UNION ALL
    SELECT c.pos, c.fijas, c.k + 1, c.txt || d
    FROM c CROSS JOIN LATERAL regexp_split_to_table(c.pos[c.k + 1], '') d
    WHERE c.k < c.fijas
  )
  SELECT DISTINCT txt FROM c WHERE k = fijas
$$;
-- El patrón en palabras, para la pantalla de carga (R17.7): qué largos tiene y con qué empieza.
CREATE FUNCTION invoke.patron_descripcion(p text) RETURNS jsonb
LANGUAGE sql IMMUTABLE STRICT SET jit = off AS $$
  SELECT jsonb_build_object(
    'largos', (SELECT jsonb_agg(DISTINCT cardinality(pos)) FROM invoke.patron_expandir(p) pos),
    'prefijos', COALESCE((SELECT jsonb_agg(x ORDER BY x) FROM invoke.patron_prefijos(p) x), '[]'))
$$;

-- Una plantilla de discado: lo que recibe Asterisk, con {numero} (el número normalizado) una sola
-- vez y sin caracteres que puedan armar otra cosa que un destino.
CREATE FUNCTION invoke.plantilla_valida(p text) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT AS $$
  SELECT p ~ '^[A-Za-z0-9_/+@.:{}-]+$'
     AND length(p) - length(replace(p, '{numero}', '')) = 8
     AND replace(p, '{numero}', '') !~ '[{}]'
     AND length(p) <= 200
$$;

-- ─────────────────────────── tablas ───────────────────────────

CREATE TABLE invoke.tipo_numero (
  clave          text PRIMARY KEY CONSTRAINT tipo_numero_clave_identificador CHECK (clave ~ '^[a-z][a-z0-9_]*$'),
  nombre         text NOT NULL CHECK (btrim(nombre) <> ''),
  patron         text NOT NULL UNIQUE CONSTRAINT tipo_numero_patron_restringido CHECK (invoke.patron_valido(patron)),
  ejemplo        text NOT NULL CHECK (btrim(ejemplo) <> ''),     -- como lo escribe quien carga la guía
  carga_en_guia  boolean NOT NULL,
  pacer          boolean NOT NULL,
  -- La cadena que recibe Asterisk: {numero} es el número normalizado, una sola vez.
  plantilla      text NOT NULL CONSTRAINT tipo_numero_plantilla CHECK (invoke.plantilla_valida(plantilla)),
  orden          integer NOT NULL DEFAULT 0,
  modificado_por text NOT NULL,
  modificado_en  timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Números que nunca se discan (R17.4). Ninguna originación, manual o del pacer, sale hacia uno.
CREATE TABLE invoke.numero_prohibido (
  numero_normalizado text PRIMARY KEY CHECK (numero_normalizado ~ '^[1-9][0-9]*$'),
  motivo             text NOT NULL CHECK (btrim(motivo) <> ''),
  creado_por         text NOT NULL,
  creado_en          timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Historial de los dos: lo escribe solo el disparador; la aplicación lo lee.
CREATE TABLE invoke.telefonia_cambio (
  id       bigserial PRIMARY KEY,
  tabla    text NOT NULL CHECK (tabla IN ('tipo_numero', 'numero_prohibido')),
  clave    text NOT NULL,
  accion   text NOT NULL CHECK (accion IN ('alta', 'cambio', 'baja')),
  antes    jsonb,
  despues  jsonb,
  autor    text NOT NULL,
  en       timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX telefonia_cambio_idx ON invoke.telefonia_cambio (tabla, clave, id);

-- El autor de un cambio en un catálogo (el de propiedades, desde la 0018, y estos dos). El texto
-- ya no nombra a uno solo.
CREATE OR REPLACE FUNCTION invoke.autor_catalogo() RETURNS text LANGUAGE plpgsql STABLE AS $$
DECLARE v text := nullif(btrim(current_setting('invoke.autor', true)), '');
BEGIN
  IF v IS NULL THEN
    RAISE EXCEPTION 'un cambio en un catálogo necesita autor (set_config(''invoke.autor'', ...))';
  END IF;
  RETURN v;
END $$;

CREATE FUNCTION invoke.tg_tipo_numero_reglas() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  otro invoke.tipo_numero;
BEGIN
  IF TG_OP = 'DELETE' THEN
    PERFORM invoke.autor_catalogo();
    RETURN OLD;
  END IF;
  NEW.modificado_por := invoke.autor_catalogo();
  NEW.modificado_en := clock_timestamp();
  -- Un patrón fuera del lenguaje lo rechaza el CHECK, que corre después: acá no se puede revisar.
  IF NOT COALESCE(invoke.patron_valido(NEW.patron), false) THEN
    RETURN NEW;
  END IF;
  -- Dos tipos a la vez no pueden revisar los solapamientos uno contra el otro.
  LOCK TABLE invoke.tipo_numero IN SHARE ROW EXCLUSIVE MODE;
  FOR otro IN SELECT * FROM invoke.tipo_numero WHERE clave <> COALESCE(OLD.clave, '') AND clave <> NEW.clave LOOP
    IF invoke.patrones_se_solapan(NEW.patron, otro.patron) THEN
      RAISE EXCEPTION 'el patrón % se solapa con el del tipo «%» (%): un número sería de los dos',
        NEW.patron, otro.nombre, otro.patron;
    END IF;
  END LOOP;
  IF invoke.normalizar_telefono(NEW.ejemplo) !~ NEW.patron THEN
    RAISE EXCEPTION 'el ejemplo «%» no es de este tipo: queda en % y el patrón es %',
      NEW.ejemplo, invoke.normalizar_telefono(NEW.ejemplo), NEW.patron;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER tipo_numero_reglas BEFORE INSERT OR UPDATE OR DELETE ON invoke.tipo_numero
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_tipo_numero_reglas();

CREATE FUNCTION invoke.tg_numero_prohibido_reglas() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    PERFORM invoke.autor_catalogo();
    RETURN OLD;
  END IF;
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'un número prohibido no se edita: se saca de la lista y se vuelve a poner';
  END IF;
  NEW.creado_por := invoke.autor_catalogo();
  NEW.creado_en := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER numero_prohibido_reglas BEFORE INSERT OR UPDATE OR DELETE ON invoke.numero_prohibido
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_numero_prohibido_reglas();

-- SECURITY DEFINER porque la aplicación no escribe el historial.
CREATE FUNCTION invoke.tg_telefonia_historial() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
DECLARE
  v_accion text := CASE TG_OP WHEN 'INSERT' THEN 'alta' WHEN 'DELETE' THEN 'baja' ELSE 'cambio' END;
  v_clave  text;
BEGIN
  IF TG_OP = 'UPDATE' AND to_jsonb(NEW) - 'modificado_en' = to_jsonb(OLD) - 'modificado_en' THEN
    RETURN NULL;
  END IF;
  v_clave := COALESCE(to_jsonb(NEW), to_jsonb(OLD))
             ->> CASE TG_TABLE_NAME WHEN 'tipo_numero' THEN 'clave' ELSE 'numero_normalizado' END;
  INSERT INTO invoke.telefonia_cambio (tabla, clave, accion, antes, despues, autor)
  VALUES (TG_TABLE_NAME, v_clave, v_accion,
          CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END,
          CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END,
          invoke.autor_catalogo());
  RETURN NULL;
END $$;
CREATE TRIGGER tipo_numero_historial AFTER INSERT OR UPDATE OR DELETE ON invoke.tipo_numero
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_telefonia_historial();
CREATE TRIGGER numero_prohibido_historial AFTER INSERT OR DELETE ON invoke.numero_prohibido
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_telefonia_historial();

-- ─────────────────────────── los datos iniciales ───────────────────────────
-- Fijos y celulares como hasta ahora. Los no geográficos según el Plan Nacional de Numeración
-- de URSEC (y su comunicación a la UIT, 2014; resolución 136/017): siete dígitos nacionales,
-- 800 gratuito, 805 cobro alternativo y 900 a 908 valor agregado. El encargo proponía
-- ^[89]00[0-9]{4}$, que dejaba afuera 805 y 901 a 908 (DI-84). Los cortos, de 3 o 4 dígitos.
SELECT set_config('invoke.autor', 'migracion_0021', true);
INSERT INTO invoke.tipo_numero (clave, nombre, patron, ejemplo, carga_en_guia, pacer, plantilla, orden) VALUES
  ('fijo',     'Fijo',                              '^[24][0-9]{7}$',   '2400 1234', true,  true,  'PJSIP/+598{numero}@trunk', 1),
  ('celular',  'Celular',                           '^9[0-9]{7}$',      '099 123 456', true, true,  'PJSIP/+598{numero}@trunk', 2),
  ('gratuito', 'Gratuito (0800, 0805)',             '^80[05][0-9]{4}$', '0800 1234', true,  false, 'PJSIP/{numero}@trunk', 3),
  ('tarifado', 'Tarifado (0900 a 0908)',            '^90[0-8][0-9]{4}$', '0900 1234', true, false, 'PJSIP/{numero}@trunk', 4),
  ('corto',    'Corto (3 o 4 dígitos)',             '^[0-9]{3,4}$',     '1930',      false, false, 'PJSIP/{numero}@trunk', 5);
INSERT INTO invoke.numero_prohibido (numero_normalizado, motivo) VALUES ('911', 'Emergencias');

-- ─────────────────────────── normalización ───────────────────────────
-- R17.3: el 598 de adelante se quita cuando lo que queda es un número de algún tipo, no según el
-- largo. «+598 1930» → 1930; «598 2 900 1234» → 29001234. Se conserva la regla vieja (más de
-- nueve dígitos) para todo lo demás, así ningún número que ya se cargó cambia de valor.
--
-- No lee la tabla de tipos: la normalización es IMMUTABLE porque la usa la columna generada
-- telefono.numero_normalizado, y una función que lee una tabla no puede serlo. Las formas de
-- abajo son las de los tipos iniciales; un tipo nuevo con otra forma necesita una migración para
-- que «+598 …» lo reconozca (DI-85). Sin el 598, un tipo nuevo funciona sin tocar esto.
CREATE FUNCTION invoke.forma_nacional(n text) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT AS $$
  SELECT n ~ '^([249][0-9]{7}|80[05][0-9]{4}|90[0-8][0-9]{4}|[1-9][0-9]{2,3})$'
$$;

CREATE OR REPLACE FUNCTION invoke.normalizar_telefono(numero text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT AS $$
  SELECT ltrim(CASE
    WHEN d LIKE '00598%' THEN substr(d, 6)
    WHEN d LIKE '598%' AND (invoke.forma_nacional(ltrim(substr(d, 4), '0')) OR length(d) > 9) THEN substr(d, 4)
    ELSE d
  END, '0')
  FROM (SELECT regexp_replace(numero, '[^0-9]', '', 'g') AS d) s
$$;

-- La columna generada telefono.numero_normalizado no se recalcula al cambiar la función. Solo
-- cambiaría un número que empieza con 598, de nueve dígitos o menos, cuyo resto es de algún tipo
-- (antes no se podía discar). Se avisa cuántos hay; la guía de despliegue dice qué hacer.
DO $$
DECLARE v integer;
BEGIN
  SELECT count(*) INTO v FROM invoke.telefono WHERE numero_normalizado <> invoke.normalizar_telefono(numero);
  IF v > 0 THEN
    RAISE NOTICE '0021: % teléfono(s) cargados normalizarían distinto con la regla nueva', v;
  END IF;
END $$;

-- ─────────────────────────── qué tipo es y si se disca ───────────────────────────

CREATE FUNCTION invoke.tipo_de_numero(n text) RETURNS text
LANGUAGE sql STABLE STRICT AS $$
  SELECT clave FROM invoke.tipo_numero WHERE n ~ patron
$$;

CREATE FUNCTION invoke.numero_es_prohibido(n text) RETURNS boolean
LANGUAGE sql STABLE STRICT AS $$
  SELECT EXISTS (SELECT 1 FROM invoke.numero_prohibido WHERE numero_normalizado = n)
$$;

-- R17.1: devuelve el tipo. Cambia el tipo de retorno, así que se recrea: el CASCADE se lleva el
-- CHECK de la 0013, que se repone abajo con la regla nueva.
DROP FUNCTION invoke.telefono_discable(text) CASCADE;
CREATE FUNCTION invoke.telefono_discable(numero_normalizado text) RETURNS text
LANGUAGE sql STABLE STRICT AS $$
  SELECT invoke.tipo_de_numero(numero_normalizado) WHERE NOT invoke.numero_es_prohibido(numero_normalizado)
$$;

-- Se puede cargar en la guía: de un tipo que lo permite y no prohibido.
CREATE FUNCTION invoke.telefono_cargable(numero_normalizado text) RETURNS boolean
LANGUAGE sql STABLE STRICT AS $$
  SELECT COALESCE((SELECT carga_en_guia FROM invoke.tipo_numero
                   WHERE clave = invoke.telefono_discable(numero_normalizado)), false)
$$;

-- La cadena de discado con la plantilla vigente (R17.2). NULL si el número no se puede discar.
CREATE FUNCTION invoke.cadena_de_discado(numero_normalizado text) RETURNS jsonb
LANGUAGE sql STABLE STRICT AS $$
  SELECT jsonb_build_object('tipo', t.clave, 'cadena', replace(t.plantilla, '{numero}', numero_normalizado),
                            'pacer', t.pacer)
  FROM invoke.tipo_numero t
  WHERE t.clave = invoke.telefono_discable(numero_normalizado)
$$;

-- En la tabla de teléfonos entra un número de cualquier tipo, también uno que no se carga en la
-- guía: el encuestador puede sumar al caso un corto que discó a mano (R17.5). La guía se filtra
-- al cargar (telefono_cargable). El largo mínimo de la 0003 dejaba afuera a los cortos.
ALTER TABLE invoke.telefono DROP CONSTRAINT telefono_numero_check;
ALTER TABLE invoke.telefono
  ADD CONSTRAINT telefono_discable CHECK (invoke.telefono_discable(numero_normalizado) IS NOT NULL) NOT VALID;

-- ─────────────────────────── la base hace cumplir ───────────────────────────
-- Toda llamada originada: el número tiene un tipo y no está prohibido; si la origina el pacer
-- (sin participante), el tipo lo permite. El evento queda con el tipo y la cadena que arma la
-- base: la aplicación no la elige.
CREATE FUNCTION invoke.tg_evento_validar_discado() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  n text := COALESCE(NEW.datos ->> 'numero_normalizado', invoke.normalizar_telefono(NEW.datos ->> 'numero'));
  d jsonb;
BEGIN
  IF n IS NULL OR n = '' THEN
    -- Un hecho sin número no se disca: lo que sale hacia Asterisk es el comando, que sin número
    -- no se acepta (tg_comando_originar).
    RETURN NEW;
  END IF;
  IF invoke.numero_es_prohibido(n) THEN
    RAISE EXCEPTION 'Este número no se puede discar: % está en la lista de números que nunca se discan', n;
  END IF;
  d := invoke.cadena_de_discado(n);
  IF d IS NULL THEN
    RAISE EXCEPTION 'el número % no es de ningún tipo que se pueda discar', n;
  END IF;
  IF NEW.participante_id IS NULL AND NOT (d ->> 'pacer')::boolean THEN
    RAISE EXCEPTION 'el discador automático no disca números de tipo «%» (%)', d ->> 'tipo', n;
  END IF;
  NEW.datos := NEW.datos || jsonb_build_object('numero_normalizado', n, 'tipo_numero', d ->> 'tipo',
                                               'cadena', d ->> 'cadena');
  RETURN NEW;
END $$;
CREATE TRIGGER evento_validar_discado BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'llamada_originada') EXECUTE FUNCTION invoke.tg_evento_validar_discado();

-- El comando que va a Asterisk lleva la misma cadena que quedó en el evento de su llamada; una
-- prueba de discado (sin llamada) la toma de la plantilla vigente. Tampoco sale nada hacia un
-- número prohibido, aunque alguien escriba la cola a mano.
CREATE FUNCTION invoke.tg_comando_originar() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  n  text := NEW.datos ->> 'numero_normalizado';
  ev jsonb;
  d  jsonb;
BEGIN
  IF n IS NULL OR n = '' THEN
    RAISE EXCEPTION 'comando % sin numero_normalizado', NEW.tipo;
  END IF;
  IF invoke.numero_es_prohibido(n) THEN
    RAISE EXCEPTION 'Este número no se puede discar: % está en la lista de números que nunca se discan', n;
  END IF;
  SELECT datos INTO ev FROM invoke.evento WHERE llamada_id = NEW.llamada_id AND tipo = 'llamada_originada' LIMIT 1;
  IF NEW.tipo = 'probar' AND NEW.datos ? 'plantilla' THEN
    -- R17.6: probar una plantilla antes de guardarla. Mismas reglas que la de la tabla.
    IF NOT COALESCE(invoke.plantilla_valida(NEW.datos ->> 'plantilla'), false) THEN
      RAISE EXCEPTION 'la plantilla % no es válida: lleva {numero} una vez y solo letras, dígitos y _/+@.:-',
        NEW.datos ->> 'plantilla';
    END IF;
    d := jsonb_build_object('tipo', invoke.tipo_de_numero(n),
                            'cadena', replace(NEW.datos ->> 'plantilla', '{numero}', n));
  ELSIF ev IS NOT NULL AND NEW.tipo = 'originar' THEN
    IF ev ->> 'numero_normalizado' <> n THEN
      RAISE EXCEPTION 'el comando disca % y la llamada es a %', n, ev ->> 'numero_normalizado';
    END IF;
    d := jsonb_build_object('tipo', ev ->> 'tipo_numero', 'cadena', ev ->> 'cadena');
  ELSE
    d := invoke.cadena_de_discado(n);
    IF d IS NULL THEN
      RAISE EXCEPTION 'el número % no es de ningún tipo que se pueda discar', n;
    END IF;
  END IF;
  NEW.datos := NEW.datos || jsonb_build_object('tipo_numero', d ->> 'tipo', 'cadena', d ->> 'cadena');
  RETURN NEW;
END $$;

ALTER TABLE invoke.comando_telefonia DROP CONSTRAINT comando_telefonia_tipo_check;
ALTER TABLE invoke.comando_telefonia ADD CONSTRAINT comando_telefonia_tipo_check CHECK (tipo IN (
  'originar', 'colgar', 'escuchar', 'dejar_escuchar', 'mudo', 'transferir', 'grabar', 'dtmf', 'probar'));
CREATE TRIGGER comando_originar BEFORE INSERT ON invoke.comando_telefonia
  FOR EACH ROW WHEN (NEW.tipo IN ('originar', 'probar')) EXECUTE FUNCTION invoke.tg_comando_originar();

-- Hechos nuevos: un discado a un número prohibido (quién lo intentó) y la prueba de discado
-- de administración (R17.6), con su resultado.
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
  'discado_prohibido', 'prueba_discado', 'prueba_discado_resultado'));

-- ─────────────────────────── el pool y el pacer ───────────────────────────
-- El teléfono que se disca: de un tipo que se puede discar y, para el pacer, que el pacer disca.
DROP FUNCTION invoke.telefono_a_discar(bigint);
CREATE FUNCTION invoke.telefono_a_discar(p_caso bigint, p_pacer boolean DEFAULT false) RETURNS invoke.telefono
LANGUAGE sql STABLE AS $$
  SELECT t.*
  FROM invoke.telefono t
  JOIN invoke.tipo_numero tn ON tn.clave = invoke.telefono_discable(t.numero_normalizado)
  WHERE t.caso_id = p_caso
    AND (NOT p_pacer OR tn.pacer)
    AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado)
  ORDER BY (SELECT count(*) FROM invoke.evento e
            WHERE e.caso_id = p_caso AND e.tipo = 'llamada_originada'
              AND (e.datos ->> 'telefono_id')::bigint = t.id), t.orden, t.id
  LIMIT 1
$$;

-- ¿El caso tiene algún teléfono para discar? Liviana: la usa el pool para cada caso.
CREATE FUNCTION invoke.caso_tiene_telefono(p_caso bigint, p_pacer boolean) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (
    SELECT 1 FROM invoke.telefono t
    JOIN invoke.tipo_numero tn ON t.numero_normalizado ~ tn.patron
    WHERE t.caso_id = p_caso AND (NOT p_pacer OR tn.pacer)
      AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado)
      AND NOT EXISTS (SELECT 1 FROM invoke.numero_prohibido x WHERE x.numero_normalizado = t.numero_normalizado))
$$;

-- El pool, igual que en 0019 salvo el teléfono: uno que se pueda discar.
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
    AND invoke.caso_tiene_telefono(c.id, false)
    AND NOT invoke.caso_excluido_por_cuota(ce.caso_id, (SELECT invoke.cuotas_pool_llenas(p_estudio)))
$$;

-- tomar_del_pool y pedir_al_pool suman p_pacer: el pacer no toma un caso que no puede discar
-- (si no, lo volvía a tomar en cada vuelta y no lo discaba nunca). Cambia la firma: se recrean.
DROP FUNCTION invoke.pedir_al_pool(bigint, timestamptz, boolean, boolean);
DROP FUNCTION invoke.tomar_del_pool(bigint, timestamptz, boolean, integer, boolean, boolean);
CREATE FUNCTION invoke.tomar_del_pool(
  p_estudio bigint, p_ahora timestamptz, p_fresco boolean, p_cantidad integer,
  p_solo_abandonadas boolean DEFAULT false, p_excluir_abandonadas boolean DEFAULT false,
  p_pacer boolean DEFAULT false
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
        AND invoke.caso_tiene_telefono(c.id, p_pacer)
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
ALTER FUNCTION invoke.tomar_del_pool(bigint, timestamptz, boolean, integer, boolean, boolean, boolean)
  SECURITY DEFINER SET search_path = invoke, pg_temp;

CREATE FUNCTION invoke.pedir_al_pool(
  p_estudio bigint, p_ahora timestamptz, p_solo_abandonadas boolean DEFAULT false,
  p_excluir_abandonadas boolean DEFAULT false, p_pacer boolean DEFAULT false,
  OUT caso_id bigint, OUT fresco boolean, OUT sorteo_fresco boolean
) LANGUAGE plpgsql AS $$
DECLARE
  v_prop numeric;
BEGIN
  SELECT proporcion_frescos INTO v_prop FROM invoke.estudio WHERE id = p_estudio;
  sorteo_fresco := random() < v_prop;
  fresco := sorteo_fresco;
  SELECT t INTO caso_id FROM invoke.tomar_del_pool(p_estudio, p_ahora, fresco, 1, p_solo_abandonadas, p_excluir_abandonadas, p_pacer) t;
  IF caso_id IS NULL THEN
    fresco := NOT sorteo_fresco;
    SELECT t INTO caso_id FROM invoke.tomar_del_pool(p_estudio, p_ahora, fresco, 1, p_solo_abandonadas, p_excluir_abandonadas, p_pacer) t;
  END IF;
  IF caso_id IS NULL THEN fresco := NULL; END IF;
END $$;
ALTER FUNCTION invoke.pedir_al_pool(bigint, timestamptz, boolean, boolean, boolean)
  SECURITY DEFINER SET search_path = invoke, pg_temp;

-- Pacer: igual que en 0013 salvo que pide al pool y elige el teléfono como pacer. El tipo y la
-- cadena los pone el disparador del evento.
CREATE OR REPLACE FUNCTION invoke.reservar_casos_pacer(p_estudio bigint, p_cantidad integer)
RETURNS TABLE (llamada_id uuid, caso_id bigint, telefono_id bigint, numero text, numero_normalizado text)
LANGUAGE plpgsql AS $$
DECLARE
  est      invoke.estudio;
  t        invoke.telefono;
  v_llam   uuid;
  v_pedido record;
BEGIN
  SELECT * INTO est FROM invoke.estudio WHERE id = p_estudio;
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

-- Antes de discar a mano. Igual que en 0013, con dos situaciones nuevas al principio: un número
-- prohibido (la estación lo registra con quién lo intentó) y uno de ningún tipo.
CREATE OR REPLACE FUNCTION invoke.clasificar_numero(p_estudio bigint, p_numero text, p_caso_actual bigint)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_norm  text := invoke.normalizar_telefono(p_numero);
  v_caso  bigint;
  est     invoke.estudio;
BEGIN
  IF v_norm <> '' AND invoke.numero_es_prohibido(v_norm) THEN
    RETURN jsonb_build_object('situacion', 'prohibido', 'numero_normalizado', v_norm);
  END IF;
  IF v_norm = '' OR invoke.telefono_discable(v_norm) IS NULL THEN
    RETURN jsonb_build_object('situacion', 'no_discable', 'numero_normalizado', v_norm);
  END IF;
  SELECT * INTO est FROM invoke.estudio WHERE id = p_estudio;
  IF EXISTS (SELECT 1 FROM invoke.lista_negra WHERE numero_normalizado = v_norm) THEN
    RETURN jsonb_build_object('situacion', 'lista_negra');
  END IF;
  IF p_caso_actual IS NOT NULL AND EXISTS (
       SELECT 1 FROM invoke.telefono WHERE caso_id = p_caso_actual AND numero_normalizado = v_norm) THEN
    RETURN jsonb_build_object('situacion', 'en_caso_actual', 'caso_id', p_caso_actual);
  END IF;
  SELECT caso_id INTO v_caso FROM invoke.telefono
  WHERE estudio_id = p_estudio AND numero_normalizado = v_norm ORDER BY caso_id LIMIT 1;
  IF v_caso IS NOT NULL THEN
    RETURN jsonb_build_object('situacion', 'en_otro_caso', 'caso_id', v_caso);
  END IF;
  RETURN jsonb_build_object(
    'situacion', 'desconocido', 'tipo', invoke.telefono_discable(v_norm),
    'puede_mismo_caso', p_caso_actual IS NOT NULL,
    'puede_derivado', est.fuera_marco_habilitado,
    'motivo_derivado', CASE WHEN NOT est.fuera_marco_habilitado
      THEN 'Este estudio no admite casos fuera de marco: su muestra es cerrada.' END);
END $$;

-- ─────────────────────────── la regla en palabras (R17.7) ───────────────────────────
-- Cambia lo que devuelven: se recrean. La regla son los tipos que se cargan en la guía, cada uno
-- con sus largos y prefijos sacados del patrón y el ejemplo de la tabla.
DROP FUNCTION invoke.regla_telefono();
CREATE FUNCTION invoke.regla_telefono() RETURNS jsonb LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object(
    'tipos', COALESCE((SELECT jsonb_agg(jsonb_build_object('clave', clave, 'nombre', nombre, 'ejemplo', ejemplo,
                                                           'normalizado', invoke.normalizar_telefono(ejemplo))
                                        || invoke.patron_descripcion(patron) ORDER BY orden, clave)
                       FROM invoke.tipo_numero WHERE carga_en_guia), '[]'),
    'largos', COALESCE((SELECT jsonb_agg(DISTINCT l ORDER BY l) FROM invoke.tipo_numero,
                          jsonb_array_elements(invoke.patron_descripcion(patron) -> 'largos') l
                        WHERE carga_en_guia), '[]'),
    'no_se_cargan', COALESCE((SELECT jsonb_agg(nombre ORDER BY orden, clave) FROM invoke.tipo_numero
                              WHERE NOT carga_en_guia), '[]'),
    -- La forma de la 0018, para la versión anterior de Functions mientras dura el despliegue
    -- (y si se vuelve atrás): con qué dígito empieza un número de la guía.
    'primeros', COALESCE((SELECT jsonb_agg(DISTINCT left(x, 1) ORDER BY left(x, 1)) FROM invoke.tipo_numero,
                            jsonb_array_elements_text(invoke.patron_descripcion(patron) -> 'prefijos') x
                          WHERE carga_en_guia), '[]'))
$$;

DROP FUNCTION invoke.ejemplos_telefono();
CREATE FUNCTION invoke.ejemplos_telefono()
RETURNS TABLE (numero text, normalizado text, tipo text, discable boolean, prohibido boolean)
LANGUAGE sql STABLE AS $$
  SELECT x.n, invoke.normalizar_telefono(x.n), invoke.tipo_de_numero(invoke.normalizar_telefono(x.n)),
         invoke.telefono_cargable(invoke.normalizar_telefono(x.n)),
         invoke.numero_es_prohibido(invoke.normalizar_telefono(x.n))
  FROM unnest(ARRAY['099 123 456', '+598 99 123 456', '0059899123456', '2400 1234', '4723 4567',
                    '(099) 123-456', '0800 1234', '099 123 45', '0991234567', '5123 4567',
                    '1930', '911', '+54 11 4123 4567']) WITH ORDINALITY AS x(n, i)
  ORDER BY x.i
$$;

-- ─────────────────────────── accesos ───────────────────────────
-- Administración edita los tipos y la lista; el historial lo escribe el disparador. Los CHECK y
-- los disparadores corren con los privilegios de quien escribe, así que la aplicación ejecuta
-- las funciones que usan.
GRANT SELECT, INSERT, UPDATE, DELETE ON invoke.tipo_numero TO invoke_app;
GRANT SELECT, INSERT, DELETE ON invoke.numero_prohibido TO invoke_app;
GRANT SELECT ON invoke.telefonia_cambio TO invoke_app;
GRANT EXECUTE ON FUNCTION
  invoke.patron_clase(text), invoke.patron_valido(text), invoke.patron_tokens(text), invoke.patron_expandir(text),
  invoke.patrones_se_solapan(text, text), invoke.patron_descripcion(text), invoke.patron_prefijos(text),
  invoke.plantilla_valida(text), invoke.forma_nacional(text), invoke.tipo_de_numero(text), invoke.numero_es_prohibido(text),
  invoke.telefono_discable(text), invoke.telefono_cargable(text), invoke.cadena_de_discado(text),
  invoke.telefono_a_discar(bigint, boolean), invoke.caso_tiene_telefono(bigint, boolean),
  invoke.regla_telefono(), invoke.ejemplos_telefono()
  TO invoke_app;
