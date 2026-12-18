-- 0033 — C64 de specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md:
-- el estudio declara qué tipos de número puede discar.
--
-- El candado ya estaba (0021): un número se disca solo si es de algún tipo del catálogo, y los del
-- catálogo eran todos nacionales. Esta migración agrega la llave, por estudio:
--
--   * R64.1: `invoke.tipo_numero` sigue siendo el catálogo de telefonía, común a todos. Encima, la
--     tabla `invoke.estudio_tipo_numero` dice qué tipos disca cada estudio. Un estudio nuevo arranca
--     con los tipos marcados `predeterminado` (los cinco nacionales de hoy); los que ya existen
--     quedan con todos los tipos de hoy, así nada que ya se discaba deja de discarse.
--   * R64.2: la restricción vive donde se arma la cadena de discado (`invoke.cadena_de_discado`, ahora
--     con el estudio) y la hace cumplir el disparador de `llamada_originada`: pacer, disparo
--     automático, Llamar, teclado y llamada administrativa pasan por el mismo código. El pool no
--     reparte un caso cuyo único teléfono es de un tipo que el estudio no disca.
--   * R64.3 y R64.4: `invoke.telefono_cargable(n, estudio)` y `invoke.clasificar_numero` distinguen
--     «no es un teléfono válido» de «es de un tipo que este estudio no disca».
--   * R64.5: los internacionales son tipos del catálogo con su patrón y su plantilla. Se carga
--     Argentina (P-C64a, ver docs/decisiones.md), apagada en todos los estudios.
--   * R64.6: cada cambio del permiso queda en `invoke.estudio_tipo_numero_cambio`, con quién y cuándo.
--     Lo escribe solo el disparador.
--   * R64.7: la lista de números que nunca se discan se mira antes que el tipo, como en la 0021.
--
-- No toca el comando `originar`: lleva la cadena que quedó en el evento, así que services/ari no cambia.

-- ─────────────────────────── el catálogo ───────────────────────────
-- predeterminado: un estudio nuevo lo disca sin que nadie lo habilite. internacional: la pantalla
-- advierte el costo antes de habilitarlo (sin inventar una cifra: depende del destino).
ALTER TABLE invoke.tipo_numero
  ADD COLUMN predeterminado boolean NOT NULL DEFAULT false,
  ADD COLUMN internacional  boolean NOT NULL DEFAULT false;
-- Los cinco de hoy son los predeterminados. El UPDATE no cambia nada que el historial deba contar
-- como decisión de alguien: queda con el autor de la migración.
SELECT set_config('invoke.autor', 'migracion_0033', true);
UPDATE invoke.tipo_numero SET predeterminado = true;

-- ─────────────────────────── el permiso por estudio ───────────────────────────

CREATE TABLE invoke.estudio_tipo_numero (
  estudio_id     bigint NOT NULL REFERENCES invoke.estudio ON DELETE CASCADE,
  tipo           text   NOT NULL REFERENCES invoke.tipo_numero (clave) ON UPDATE CASCADE ON DELETE CASCADE,
  habilitado_por text   NOT NULL,
  habilitado_en  timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (estudio_id, tipo)
);

-- R64.6: el historial. Un hecho: lo escribe el disparador, la aplicación solo lo lee.
CREATE TABLE invoke.estudio_tipo_numero_cambio (
  id         bigserial PRIMARY KEY,
  estudio_id bigint NOT NULL REFERENCES invoke.estudio ON DELETE CASCADE,
  tipo       text   NOT NULL,
  accion     text   NOT NULL CHECK (accion IN ('habilita', 'deshabilita')),
  autor      text   NOT NULL,
  en         timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX estudio_tipo_numero_cambio_idx ON invoke.estudio_tipo_numero_cambio (estudio_id, id);

CREATE FUNCTION invoke.tg_estudio_tipo_numero_reglas() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'un permiso de tipo de número no se edita: se deshabilita y se vuelve a habilitar';
  END IF;
  IF TG_OP = 'DELETE' THEN
    -- Al borrar el estudio (ON DELETE CASCADE) no hay una decisión de nadie que registrar.
    IF EXISTS (SELECT 1 FROM invoke.estudio WHERE id = OLD.estudio_id) THEN
      PERFORM invoke.autor_catalogo();
    END IF;
    RETURN OLD;
  END IF;
  NEW.habilitado_por := invoke.autor_catalogo();
  NEW.habilitado_en := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER estudio_tipo_numero_reglas BEFORE INSERT OR UPDATE OR DELETE ON invoke.estudio_tipo_numero
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_estudio_tipo_numero_reglas();

-- SECURITY DEFINER porque la aplicación no escribe el historial. Si el estudio se está borrando
-- (ON DELETE CASCADE) no queda nada que historiar: su historial se va con él.
CREATE FUNCTION invoke.tg_estudio_tipo_numero_historial() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
DECLARE
  v_estudio bigint := CASE TG_OP WHEN 'DELETE' THEN OLD.estudio_id ELSE NEW.estudio_id END;
  v_tipo    text   := CASE TG_OP WHEN 'DELETE' THEN OLD.tipo ELSE NEW.tipo END;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM invoke.estudio WHERE id = v_estudio) THEN
    RETURN NULL;
  END IF;
  INSERT INTO invoke.estudio_tipo_numero_cambio (estudio_id, tipo, accion, autor)
  VALUES (v_estudio, v_tipo, CASE TG_OP WHEN 'DELETE' THEN 'deshabilita' ELSE 'habilita' END,
          invoke.autor_catalogo());
  RETURN NULL;
END $$;
CREATE TRIGGER estudio_tipo_numero_historial AFTER INSERT OR DELETE ON invoke.estudio_tipo_numero
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_estudio_tipo_numero_historial();

-- Un estudio nuevo arranca con los predeterminados. Lo hace el sistema, no una persona: el autor es
-- el del alta si la aplicación lo dio, y si no «sistema». SECURITY DEFINER: la aplicación crea
-- estudios pero no escribe permisos de telefonía por su cuenta en ese momento.
CREATE FUNCTION invoke.tg_estudio_tipos_predeterminados() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
DECLARE
  v_antes text := current_setting('invoke.autor', true);
BEGIN
  IF nullif(btrim(v_antes), '') IS NULL THEN
    PERFORM set_config('invoke.autor', 'sistema', true);
  END IF;
  INSERT INTO invoke.estudio_tipo_numero (estudio_id, tipo, habilitado_por)
  SELECT NEW.id, clave, 'sistema' FROM invoke.tipo_numero WHERE predeterminado;
  -- El autor no se le queda pegado al resto de la transacción.
  PERFORM set_config('invoke.autor', COALESCE(v_antes, ''), true);
  RETURN NEW;
END $$;
CREATE TRIGGER estudio_tipos_predeterminados AFTER INSERT ON invoke.estudio
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_estudio_tipos_predeterminados();

-- Los estudios que ya existen discan lo mismo que discaban: todos los tipos de hoy.
INSERT INTO invoke.estudio_tipo_numero (estudio_id, tipo, habilitado_por)
SELECT e.id, t.clave, 'migracion_0033' FROM invoke.estudio e CROSS JOIN invoke.tipo_numero t;

-- ─────────────────────────── el primer internacional (R64.5, P-C64a) ───────────────────────────
-- Argentina, como la escribe quien carga una muestra de Buenos Aires: +54, el código de área y el
-- abonado; diez dígitos nacionales, once con el 9 de los celulares. Normalizado queda 54…: ningún
-- número uruguayo empieza con 5, así que no se solapa con nada. Sale hacia el tronco en E.164
-- (+54…), no con la plantilla de los nacionales. El pacer no lo disca hasta que alguien lo decida
-- (como cualquier tipo nuevo, P2 de C17) y no es predeterminado: ningún estudio lo disca sin que un
-- administrador lo habilite.
INSERT INTO invoke.tipo_numero (clave, nombre, patron, ejemplo, carga_en_guia, pacer, plantilla, orden,
                                predeterminado, internacional) VALUES
  ('argentina', 'Argentina (+54)', '^54[0-9]{10,11}$', '+54 11 4123 4567', true, false, 'PJSIP/+{numero}@trunk', 6,
   false, true);

-- ─────────────────────────── qué disca un estudio ───────────────────────────

CREATE FUNCTION invoke.tipo_habilitado(p_estudio bigint, p_tipo text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT p_estudio IS NULL
      OR EXISTS (SELECT 1 FROM invoke.estudio_tipo_numero WHERE estudio_id = p_estudio AND tipo = p_tipo)
$$;

-- La cadena con la plantilla del tipo, y si el estudio lo disca. NULL si el número no se puede
-- discar en ningún estudio (sin tipo o prohibido). Sin estudio, como la de un argumento.
CREATE FUNCTION invoke.cadena_de_discado(numero_normalizado text, p_estudio bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT d || jsonb_build_object('nombre', t.nombre, 'habilitado', invoke.tipo_habilitado(p_estudio, t.clave))
  FROM invoke.cadena_de_discado(numero_normalizado) d
  JOIN invoke.tipo_numero t ON t.clave = d ->> 'tipo'
$$;


-- R64.2: toda llamada originada. Igual que en la 0021, con el estudio: el tipo tiene que estar
-- habilitado en el estudio de la llamada. Lo prohibido se mira primero (R64.7).
CREATE OR REPLACE FUNCTION invoke.tg_evento_validar_discado() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  n text := COALESCE(NEW.datos ->> 'numero_normalizado', invoke.normalizar_telefono(NEW.datos ->> 'numero'));
  d jsonb;
BEGIN
  IF n IS NULL OR n = '' THEN
    RETURN NEW;
  END IF;
  IF invoke.numero_es_prohibido(n) THEN
    RAISE EXCEPTION 'Este número no se puede discar: % está en la lista de números que nunca se discan', n;
  END IF;
  d := invoke.cadena_de_discado(n, NEW.estudio_id);
  IF d IS NULL THEN
    RAISE EXCEPTION 'el número % no es de ningún tipo que se pueda discar', n;
  END IF;
  IF NOT (d ->> 'habilitado')::boolean THEN
    RAISE EXCEPTION 'Este estudio no disca números de tipo «%» (%): un administrador lo habilita en los parámetros del estudio',
      d ->> 'nombre', n;
  END IF;
  IF NEW.participante_id IS NULL AND NOT (d ->> 'pacer')::boolean THEN
    RAISE EXCEPTION 'el discador automático no disca números de tipo «%» (%)', d ->> 'tipo', n;
  END IF;
  NEW.datos := NEW.datos || jsonb_build_object('numero_normalizado', n, 'tipo_numero', d ->> 'tipo',
                                               'cadena', d ->> 'cadena');
  RETURN NEW;
END $$;

-- El teléfono que se disca y si el caso tiene alguno: además, de un tipo que el estudio del
-- teléfono disca. Misma firma: el pool y el pacer no cambian.
CREATE OR REPLACE FUNCTION invoke.telefono_a_discar(p_caso bigint, p_pacer boolean DEFAULT false) RETURNS invoke.telefono
LANGUAGE sql STABLE AS $$
  SELECT t.*
  FROM invoke.telefono t
  JOIN invoke.tipo_numero tn ON tn.clave = invoke.telefono_discable(t.numero_normalizado)
  JOIN invoke.estudio_tipo_numero et ON et.estudio_id = t.estudio_id AND et.tipo = tn.clave
  WHERE t.caso_id = p_caso
    AND (NOT p_pacer OR tn.pacer)
    AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado)
  ORDER BY (SELECT count(*) FROM invoke.evento e
            WHERE e.caso_id = p_caso AND e.tipo = 'llamada_originada'
              AND (e.datos ->> 'telefono_id')::bigint = t.id), t.orden, t.id
  LIMIT 1
$$;

CREATE OR REPLACE FUNCTION invoke.caso_tiene_telefono(p_caso bigint, p_pacer boolean) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (
    SELECT 1 FROM invoke.telefono t
    JOIN invoke.tipo_numero tn ON t.numero_normalizado ~ tn.patron
    JOIN invoke.estudio_tipo_numero et ON et.estudio_id = t.estudio_id AND et.tipo = tn.clave
    WHERE t.caso_id = p_caso AND (NOT p_pacer OR tn.pacer)
      AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado)
      AND NOT EXISTS (SELECT 1 FROM invoke.numero_prohibido x WHERE x.numero_normalizado = t.numero_normalizado))
$$;

-- Por qué un caso no se puede discar (0027), con la situación nueva: sus números tienen tipo, pero
-- ninguno que este estudio disque.
CREATE OR REPLACE FUNCTION invoke.por_que_no_discable(p_caso bigint) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM invoke.telefono t WHERE t.caso_id = p_caso) THEN 'sin_telefono'
    WHEN bool_and(EXISTS (SELECT 1 FROM invoke.lista_negra l WHERE l.numero_normalizado = t.numero_normalizado)) THEN 'lista_negra'
    WHEN bool_and(invoke.numero_es_prohibido(t.numero_normalizado)
                  OR EXISTS (SELECT 1 FROM invoke.lista_negra l WHERE l.numero_normalizado = t.numero_normalizado)) THEN 'prohibido'
    WHEN bool_or(invoke.telefono_discable(t.numero_normalizado) IS NOT NULL
                 AND NOT invoke.tipo_habilitado(t.estudio_id, invoke.telefono_discable(t.numero_normalizado))) THEN 'tipo_no_habilitado'
    ELSE 'sin_tipo' END
  FROM invoke.telefono t WHERE t.caso_id = p_caso
$$;

CREATE OR REPLACE FUNCTION invoke.liberar_no_discable(p_caso bigint, p_participante bigint) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  ce    invoke.caso_estado;
  v_por text;
  v_det text;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = p_caso FOR UPDATE;
  IF NOT FOUND OR ce.asignado_a IS DISTINCT FROM p_participante OR ce.estado <> 'asignado' THEN
    RAISE EXCEPTION 'el caso % no está asignado a ese participante sin llamada', p_caso;
  END IF;
  IF (invoke.telefono_a_discar(p_caso)).id IS NOT NULL THEN
    RETURN NULL;
  END IF;
  v_por := invoke.por_que_no_discable(p_caso);
  v_det := CASE v_por
    WHEN 'sin_telefono' THEN 'el caso no tiene teléfonos'
    WHEN 'lista_negra'  THEN 'todos sus números pidieron no ser llamados'
    WHEN 'prohibido'    THEN 'sus números están en la lista de números que nunca se discan'
    WHEN 'tipo_no_habilitado' THEN 'sus números son de un tipo que este estudio no disca'
    ELSE 'ninguno de sus números es de un tipo que se pueda discar' END;
  IF ce.reservado_para = p_participante THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('reserva_liberada', ce.estudio_id, p_caso, p_participante, 'sistema',
            jsonb_build_object('motivo', 'telefono_no_discable'));
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
  VALUES ('caso_liberado', ce.estudio_id, p_caso, p_participante, 'sistema',
          jsonb_build_object('motivo', 'telefono_no_discable', 'automatica', true, 'por', v_por,
                             'detalle', 'Liberado por el sistema: ' || v_det));
  RETURN v_por;
END $$;
-- CREATE OR REPLACE vuelve a SECURITY INVOKER: se repone lo de la 0027 (escribe la proyección).
ALTER FUNCTION invoke.liberar_no_discable(bigint, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R64.4: antes de discar a mano. Igual que en la 0021, con una situación nueva entre «no es de
-- ningún tipo» y el resto: el tipo existe y este estudio no lo disca.
CREATE OR REPLACE FUNCTION invoke.clasificar_numero(p_estudio bigint, p_numero text, p_caso_actual bigint)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_norm  text := invoke.normalizar_telefono(p_numero);
  v_caso  bigint;
  v_tipo  text;
  est     invoke.estudio;
BEGIN
  IF v_norm <> '' AND invoke.numero_es_prohibido(v_norm) THEN
    RETURN jsonb_build_object('situacion', 'prohibido', 'numero_normalizado', v_norm);
  END IF;
  v_tipo := CASE WHEN v_norm <> '' THEN invoke.telefono_discable(v_norm) END;
  IF v_tipo IS NULL THEN
    RETURN jsonb_build_object('situacion', 'no_discable', 'numero_normalizado', v_norm);
  END IF;
  IF NOT invoke.tipo_habilitado(p_estudio, v_tipo) THEN
    RETURN jsonb_build_object('situacion', 'tipo_no_habilitado', 'numero_normalizado', v_norm, 'tipo', v_tipo,
                              'tipo_nombre', (SELECT nombre FROM invoke.tipo_numero WHERE clave = v_tipo));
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
    'situacion', 'desconocido', 'tipo', v_tipo,
    'puede_mismo_caso', p_caso_actual IS NOT NULL,
    'puede_derivado', est.fuera_marco_habilitado,
    'motivo_derivado', CASE WHEN NOT est.fuera_marco_habilitado
      THEN 'Este estudio no admite casos fuera de marco: su muestra es cerrada.' END);
END $$;

-- ─────────────────────────── la regla en palabras, por estudio ───────────────────────────
-- La de la 0021 con los tipos que el estudio disca; sin estudio, la de un estudio nuevo (los
-- predeterminados). La de cero argumentos queda como estaba, con todo el catálogo, para la versión
-- anterior de Functions mientras dura el despliegue.
CREATE FUNCTION invoke.tipo_en_regla(p_estudio bigint, p_tipo text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN p_estudio IS NULL
              THEN COALESCE((SELECT predeterminado FROM invoke.tipo_numero WHERE clave = p_tipo), false)
              ELSE invoke.tipo_habilitado(p_estudio, p_tipo) END
$$;

-- R64.3: se carga en la guía de ese estudio: de un tipo que se carga, que el estudio disca, y no
-- prohibido. Sin estudio, como en un estudio nuevo.
CREATE FUNCTION invoke.telefono_cargable(numero_normalizado text, p_estudio bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT invoke.telefono_cargable(numero_normalizado)
     AND COALESCE(invoke.tipo_en_regla(p_estudio, invoke.telefono_discable(numero_normalizado)), false)
$$;

CREATE FUNCTION invoke.regla_telefono(p_estudio bigint) RETURNS jsonb LANGUAGE sql STABLE AS $$
  WITH t AS (SELECT * FROM invoke.tipo_numero WHERE invoke.tipo_en_regla(p_estudio, clave))
  SELECT jsonb_build_object(
    'tipos', COALESCE((SELECT jsonb_agg(jsonb_build_object('clave', clave, 'nombre', nombre, 'ejemplo', ejemplo,
                                                           'normalizado', invoke.normalizar_telefono(ejemplo))
                                        || invoke.patron_descripcion(patron) ORDER BY orden, clave)
                       FROM t WHERE carga_en_guia), '[]'),
    'largos', COALESCE((SELECT jsonb_agg(DISTINCT l ORDER BY l) FROM t,
                          jsonb_array_elements(invoke.patron_descripcion(patron) -> 'largos') l
                        WHERE carga_en_guia), '[]'),
    'no_se_cargan', COALESCE((SELECT jsonb_agg(nombre ORDER BY orden, clave) FROM t
                              WHERE NOT carga_en_guia), '[]'),
    'no_habilitados', COALESCE((SELECT jsonb_agg(nombre ORDER BY orden, clave) FROM invoke.tipo_numero x
                                WHERE NOT invoke.tipo_en_regla(p_estudio, x.clave)), '[]'),
    'primeros', COALESCE((SELECT jsonb_agg(DISTINCT left(x, 1) ORDER BY left(x, 1)) FROM t,
                            jsonb_array_elements_text(invoke.patron_descripcion(patron) -> 'prefijos') x
                          WHERE carga_en_guia), '[]'))
$$;

CREATE FUNCTION invoke.ejemplos_telefono(p_estudio bigint)
RETURNS TABLE (numero text, normalizado text, tipo text, discable boolean, prohibido boolean)
LANGUAGE sql STABLE AS $$
  SELECT e.numero, e.normalizado, e.tipo, invoke.telefono_cargable(e.normalizado, p_estudio), e.prohibido
  FROM invoke.ejemplos_telefono() e
$$;

-- ─────────────────────────── accesos ───────────────────────────
-- El administrador habilita y deshabilita; el historial lo escribe el disparador.
GRANT SELECT, INSERT, DELETE ON invoke.estudio_tipo_numero TO invoke_app;
GRANT SELECT ON invoke.estudio_tipo_numero_cambio TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.tipo_habilitado(bigint, text), invoke.tipo_en_regla(bigint, text), invoke.cadena_de_discado(text, bigint),
  invoke.telefono_cargable(text, bigint), invoke.regla_telefono(bigint), invoke.ejemplos_telefono(bigint)
  TO invoke_app;
