-- 0018: C12, catálogo de propiedades de guía
-- (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C12).
--
-- Una propiedad de guía es un dato de cada caso que viene en la muestra: departamento, segmento,
-- edad. Hasta acá cada columna del CSV entraba como texto suelto en `caso.propiedades`, con el
-- nombre que trajo. Desde acá se define una vez, en un catálogo que comparten todos los estudios,
-- y cada carga dice a qué propiedad va cada columna y, en las categóricas, a qué categoría va cada
-- valor. Lo transversal es el vocabulario; los valores son de cada caso y mueren con su estudio.
--
-- `caso.propiedades` queda como el almacén de lo «solo para la ficha»: se muestra al encuestador
-- y nada más. Los estudios cargados antes de este cambio son de prueba y no se migran.
--
-- Las reglas viven acá (regla 3):
--   * la clave es un identificador (^[a-z][a-z0-9_]*$), única, y no cambia una vez que hay valores,
--     porque es lo que referencian cuestionarios y cuotas; el tipo, tampoco;
--   * una propiedad o una categoría con valores no se borra: se desactiva. Desactivada no recibe
--     valores nuevos, salvo el caso fuera de marco que hereda los de su caso origen;
--   * un valor por caso y propiedad; uno categórico guarda la categoría canónica y nunca texto
--     libre; el crudo, tal como vino del archivo, se guarda siempre;
--   * toda alta, cambio, desactivación o baja del catálogo queda con autor y fecha en
--     `propiedad_guia_cambio`, que la aplicación solo lee. El autor sale de `invoke.autor`
--     (set_config local a la transacción): sin autor, la base no acepta el cambio.

CREATE TABLE invoke.propiedad_guia (
  id           bigserial PRIMARY KEY,
  clave        text NOT NULL UNIQUE
               CONSTRAINT propiedad_guia_clave_identificador CHECK (clave ~ '^[a-z][a-z0-9_]*$'),
  etiqueta     text NOT NULL CHECK (btrim(etiqueta) <> ''),
  -- P2 de la spec: una propiedad derivada (el tramo etario desde la edad) entra como otro tipo y
  -- una definición; nada de este modelo lo impide.
  tipo         text NOT NULL CHECK (tipo IN ('categorica', 'numerica', 'texto')),
  descripcion  text NOT NULL DEFAULT '',
  activa       boolean NOT NULL DEFAULT true,
  orden        integer NOT NULL DEFAULT 0,
  creada_por   text NOT NULL,
  creada_en    timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE invoke.propiedad_categoria (
  id            bigserial PRIMARY KEY,
  propiedad_id  bigint NOT NULL REFERENCES invoke.propiedad_guia ON DELETE CASCADE,
  clave         text NOT NULL
                CONSTRAINT propiedad_categoria_clave_identificador CHECK (clave ~ '^[a-z0-9][a-z0-9_]*$'),
  etiqueta      text NOT NULL CHECK (btrim(etiqueta) <> ''),
  orden         integer NOT NULL DEFAULT 0,
  activa        boolean NOT NULL DEFAULT true,
  creada_por    text NOT NULL,
  creada_en     timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (propiedad_id, clave),
  UNIQUE (id, propiedad_id)
);

CREATE TABLE invoke.caso_propiedad (
  caso_id       bigint NOT NULL REFERENCES invoke.caso,
  propiedad_id  bigint NOT NULL REFERENCES invoke.propiedad_guia,
  categoria_id  bigint,
  valor_num     numeric,
  valor_texto   text,
  valor_crudo   text NOT NULL,
  PRIMARY KEY (caso_id, propiedad_id),
  -- La categoría es de esta propiedad, no de otra.
  FOREIGN KEY (categoria_id, propiedad_id) REFERENCES invoke.propiedad_categoria (id, propiedad_id)
);
CREATE INDEX caso_propiedad_propiedad_idx ON invoke.caso_propiedad (propiedad_id, categoria_id);

-- Historial del catálogo. Lo escribe solo el disparador; la aplicación lo lee.
CREATE TABLE invoke.propiedad_guia_cambio (
  id            bigserial PRIMARY KEY,
  propiedad_id  bigint NOT NULL,          -- sin FK: el historial sobrevive a la baja
  categoria_id  bigint,
  accion        text NOT NULL CHECK (accion IN ('alta', 'cambio', 'desactivacion', 'reactivacion', 'baja')),
  antes         jsonb,
  despues       jsonb,
  autor         text NOT NULL,
  en            timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX propiedad_guia_cambio_idx ON invoke.propiedad_guia_cambio (propiedad_id, id);

CREATE FUNCTION invoke.autor_catalogo() RETURNS text LANGUAGE plpgsql STABLE AS $$
DECLARE v text := nullif(btrim(current_setting('invoke.autor', true)), '');
BEGIN
  IF v IS NULL THEN
    RAISE EXCEPTION 'un cambio en el catálogo de propiedades necesita autor (set_config(''invoke.autor'', ...))';
  END IF;
  RETURN v;
END $$;

-- Reglas del catálogo antes de escribir.
CREATE FUNCTION invoke.tg_propiedad_guia_reglas() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.creada_por := invoke.autor_catalogo();
    NEW.creada_en := clock_timestamp();
    RETURN NEW;
  END IF;
  IF TG_OP = 'DELETE' THEN
    IF EXISTS (SELECT 1 FROM invoke.caso_propiedad WHERE propiedad_id = OLD.id) THEN
      RAISE EXCEPTION 'la propiedad «%» tiene valores cargados: no se borra, se desactiva', OLD.clave;
    END IF;
    PERFORM invoke.autor_catalogo();
    RETURN OLD;
  END IF;
  PERFORM invoke.autor_catalogo();
  IF NEW.creada_por <> OLD.creada_por OR NEW.creada_en <> OLD.creada_en THEN
    RAISE EXCEPTION 'quién creó la propiedad y cuándo no se modifican';
  END IF;
  IF (NEW.clave <> OLD.clave OR NEW.tipo <> OLD.tipo)
     AND EXISTS (SELECT 1 FROM invoke.caso_propiedad WHERE propiedad_id = OLD.id) THEN
    RAISE EXCEPTION 'la propiedad «%» tiene valores cargados: su clave y su tipo ya no cambian', OLD.clave;
  END IF;
  IF NEW.tipo <> 'categorica' AND EXISTS (SELECT 1 FROM invoke.propiedad_categoria WHERE propiedad_id = OLD.id) THEN
    RAISE EXCEPTION 'la propiedad «%» tiene categorías: sigue siendo categórica', OLD.clave;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER propiedad_guia_reglas BEFORE INSERT OR UPDATE OR DELETE ON invoke.propiedad_guia
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_propiedad_guia_reglas();

CREATE FUNCTION invoke.tg_propiedad_categoria_reglas() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF EXISTS (SELECT 1 FROM invoke.caso_propiedad WHERE categoria_id = OLD.id) THEN
      RAISE EXCEPTION 'la categoría «%» tiene valores cargados: no se borra, se desactiva', OLD.clave;
    END IF;
    PERFORM invoke.autor_catalogo();
    RETURN OLD;
  END IF;
  IF (SELECT tipo FROM invoke.propiedad_guia WHERE id = NEW.propiedad_id) <> 'categorica' THEN
    RAISE EXCEPTION 'solo una propiedad categórica tiene categorías';
  END IF;
  IF TG_OP = 'INSERT' THEN
    NEW.creada_por := invoke.autor_catalogo();
    NEW.creada_en := clock_timestamp();
    RETURN NEW;
  END IF;
  PERFORM invoke.autor_catalogo();
  IF NEW.creada_por <> OLD.creada_por OR NEW.creada_en <> OLD.creada_en THEN
    RAISE EXCEPTION 'quién creó la categoría y cuándo no se modifican';
  END IF;
  IF NEW.propiedad_id <> OLD.propiedad_id THEN
    RAISE EXCEPTION 'una categoría no se pasa a otra propiedad';
  END IF;
  IF NEW.clave <> OLD.clave AND EXISTS (SELECT 1 FROM invoke.caso_propiedad WHERE categoria_id = OLD.id) THEN
    RAISE EXCEPTION 'la categoría «%» tiene valores cargados: su clave ya no cambia', OLD.clave;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER propiedad_categoria_reglas BEFORE INSERT OR UPDATE OR DELETE ON invoke.propiedad_categoria
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_propiedad_categoria_reglas();

-- Historial: SECURITY DEFINER porque la aplicación no escribe la tabla.
CREATE FUNCTION invoke.tg_propiedad_guia_historial() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
DECLARE
  v_accion text;
  v_prop   bigint;
  v_cat    bigint;
BEGIN
  IF TG_OP = 'INSERT' THEN v_accion := 'alta';
  ELSIF TG_OP = 'DELETE' THEN v_accion := 'baja';
  ELSIF NEW.activa AND NOT OLD.activa THEN v_accion := 'reactivacion';
  ELSIF OLD.activa AND NOT NEW.activa THEN v_accion := 'desactivacion';
  ELSIF to_jsonb(NEW) = to_jsonb(OLD) THEN RETURN NULL;
  ELSE v_accion := 'cambio';
  END IF;
  IF TG_TABLE_NAME = 'propiedad_guia' THEN
    v_prop := COALESCE(NEW.id, OLD.id);
  ELSE
    v_prop := COALESCE(NEW.propiedad_id, OLD.propiedad_id);
    v_cat := COALESCE(NEW.id, OLD.id);
  END IF;
  INSERT INTO invoke.propiedad_guia_cambio (propiedad_id, categoria_id, accion, antes, despues, autor)
  VALUES (v_prop, v_cat, v_accion,
          CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END,
          CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END,
          invoke.autor_catalogo());
  RETURN NULL;
END $$;
CREATE TRIGGER propiedad_guia_historial AFTER INSERT OR UPDATE OR DELETE ON invoke.propiedad_guia
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_propiedad_guia_historial();
CREATE TRIGGER propiedad_categoria_historial AFTER INSERT OR UPDATE OR DELETE ON invoke.propiedad_categoria
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_propiedad_guia_historial();

-- El valor de cada caso: coherente con el tipo, y nunca en una propiedad o categoría desactivada,
-- salvo que el caso herede de su caso origen (fuera de marco).
CREATE FUNCTION invoke.tg_caso_propiedad_validar() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  p        invoke.propiedad_guia;
  heredado boolean;
BEGIN
  SELECT * INTO p FROM invoke.propiedad_guia WHERE id = NEW.propiedad_id;
  IF p.tipo = 'categorica' AND (NEW.valor_num IS NOT NULL OR NEW.valor_texto IS NOT NULL) THEN
    RAISE EXCEPTION 'la propiedad «%» es categórica: guarda la categoría, no texto ni número (el crudo va en valor_crudo)', p.clave;
  ELSIF p.tipo = 'numerica' AND (NEW.categoria_id IS NOT NULL OR NEW.valor_texto IS NOT NULL) THEN
    RAISE EXCEPTION 'la propiedad «%» es numérica', p.clave;
  ELSIF p.tipo = 'texto' AND (NEW.categoria_id IS NOT NULL OR NEW.valor_num IS NOT NULL OR NEW.valor_texto IS NULL) THEN
    RAISE EXCEPTION 'la propiedad «%» es de texto: guarda valor_texto', p.clave;
  END IF;
  heredado := (SELECT caso_origen IS NOT NULL FROM invoke.caso WHERE id = NEW.caso_id);
  IF NOT heredado AND NOT p.activa THEN
    RAISE EXCEPTION 'la propiedad «%» está desactivada: no recibe valores nuevos', p.clave;
  END IF;
  IF NOT heredado AND NEW.categoria_id IS NOT NULL
     AND NOT (SELECT activa FROM invoke.propiedad_categoria WHERE id = NEW.categoria_id) THEN
    RAISE EXCEPTION 'la categoría % de «%» está desactivada: no recibe valores nuevos', NEW.categoria_id, p.clave;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER caso_propiedad_validar BEFORE INSERT OR UPDATE ON invoke.caso_propiedad
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_caso_propiedad_validar();

-- El caso fuera de marco hereda los valores del catálogo de su caso origen, como ya heredaba
-- estrato, área y propiedades (0006, política, decisión 5).
CREATE FUNCTION invoke.tg_caso_hereda_propiedades() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_num, valor_texto, valor_crudo)
  SELECT NEW.id, propiedad_id, categoria_id, valor_num, valor_texto, valor_crudo
  FROM invoke.caso_propiedad WHERE caso_id = NEW.caso_origen;
  RETURN NULL;
END $$;
CREATE TRIGGER caso_hereda_propiedades AFTER INSERT ON invoke.caso
  FOR EACH ROW WHEN (NEW.caso_origen IS NOT NULL) EXECUTE FUNCTION invoke.tg_caso_hereda_propiedades();

-- La regla del teléfono dicha en palabras, para la pantalla de carga. Sale de las mismas
-- funciones, no se escribe aparte: regla_telefono() le pregunta a invoke.telefono_discable qué
-- largos y qué primeros dígitos acepta, y ejemplos_telefono() pasa una lista fija de números
-- por la normalización y la regla. Si la regla cambia, la pantalla cambia sola.
CREATE FUNCTION invoke.regla_telefono() RETURNS jsonb LANGUAGE sql STABLE AS $$
  WITH ok AS (
    SELECT l, d::text AS d
    FROM generate_series(1, 15) l, generate_series(0, 9) d
    WHERE invoke.telefono_discable(d::text || repeat('1', l - 1))
  )
  SELECT jsonb_build_object(
    'largos',   COALESCE((SELECT jsonb_agg(DISTINCT l) FROM ok), '[]'),
    'primeros', COALESCE((SELECT jsonb_agg(DISTINCT d) FROM ok), '[]'))
$$;

CREATE FUNCTION invoke.ejemplos_telefono() RETURNS TABLE (numero text, normalizado text, discable boolean)
LANGUAGE sql STABLE AS $$
  SELECT x.n, invoke.normalizar_telefono(x.n), invoke.telefono_discable(invoke.normalizar_telefono(x.n))
  FROM unnest(ARRAY['099 123 456', '+598 99 123 456', '0059899123456', '2400 1234', '4723 4567',
                    '(099) 123-456', '099.123.456', '099 123 45', '0991234567', '5123 4567',
                    '+54 11 4123 4567']) WITH ORDINALITY AS x(n, i)
  ORDER BY x.i
$$;

GRANT SELECT, INSERT, UPDATE, DELETE ON invoke.propiedad_guia, invoke.propiedad_categoria TO invoke_app;
GRANT USAGE ON SEQUENCE invoke.propiedad_guia_id_seq, invoke.propiedad_categoria_id_seq TO invoke_app;
GRANT SELECT, INSERT ON invoke.caso_propiedad TO invoke_app;
GRANT SELECT ON invoke.propiedad_guia_cambio TO invoke_app;
GRANT SELECT ON invoke.propiedad_guia, invoke.propiedad_categoria, invoke.caso_propiedad TO invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.ejemplos_telefono(), invoke.regla_telefono(), invoke.autor_catalogo() TO invoke_app;
