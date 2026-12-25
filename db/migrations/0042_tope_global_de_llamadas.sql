-- C90: un tope global de llamadas simultáneas (specs/INVOKE 2 — C90 tope global de llamadas simultáneas.md).
--
-- El tronco tiene un techo duro de canales, compartido por todos los estudios. Un solo número para todo
-- INVOKE, en una tabla chica de parámetros globales (R90.1), que hace cumplir la base dentro del
-- disparador que ya valida cada `llamada_originada` (R90.3, regla 3): el pacer, el Llamar, el rediscado,
-- el disparo automático y la llamada administrativa pasan todos por ahí.
--
-- * El conteo (R90.4, R90.9) es el de «invoke.llamada WHERE finalizada_en IS NULL», leído de
--   invoke.evento: la vista corre ocho LATERAL por fila y no se le puede poner índice (es una vista). Lo
--   cubren los índices que ya existen (evento_tipo_idx sobre tipo + ocurrido_en, evento_llamada_idx), así
--   que no hay índice nuevo. Ignora las llamadas originadas antes del umbral de huérfanas (120 min,
--   configurable). La cota se calcula antes de la consulta, en una variable: clock_timestamp() es VOLATILE
--   y Postgres no usa una expresión volátil como condición de índice (con la cota adentro del WHERE recorría
--   toda la historia de llamadas, con el candado global tomado).
-- * El rechazo es SQLSTATE 53400 (configuration_limit_exceeded): quien lo atrapa distingue el tope de
--   cualquier otra regla del disparador. No es un hecho del caso (R90.6): no escribe evento. Para
--   contarlo (R90.8, R90.11) quien lo atrapa deja una fila en invoke.rechazo_por_tope, una medición
--   operativa como calidad_tronco que ningún reporte lee.
-- * La migración siembra 200, no 30 (tabla de decisiones de la spec): el pacer y la API viejos no
--   conocen el rechazo. Se baja a 30 desde Administración cuando está todo desplegado.

-- ─────────────────────────── parámetros globales (R90.1, R90.2) ───────────────────────────

CREATE TABLE invoke.parametro_global (
  clave          text PRIMARY KEY CHECK (clave ~ '^[a-z][a-z0-9_]*$'),
  valor          integer NOT NULL CONSTRAINT parametro_global_valor_positivo CHECK (valor > 0),
  descripcion    text NOT NULL CHECK (btrim(descripcion) <> ''),
  modificado_por text NOT NULL,
  modificado_en  timestamptz NOT NULL DEFAULT clock_timestamp(),
  -- Más corto que 10 min descontaría llamadas vivas y sobrevendería el tronco (R90.9).
  CONSTRAINT parametro_global_umbral_minimo CHECK (clave <> 'umbral_huerfanas_min' OR valor >= 10)
);

-- R90.2: quién y cuándo. Solo lo escribe el disparador; la aplicación lo lee.
CREATE TABLE invoke.parametro_global_cambio (
  id      bigserial PRIMARY KEY,
  clave   text NOT NULL,
  antes   integer,
  despues integer NOT NULL,
  autor   text NOT NULL,
  en      timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX parametro_global_cambio_idx ON invoke.parametro_global_cambio (clave, id);

CREATE FUNCTION invoke.tg_parametro_global_reglas() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'un parámetro global no se borra: se cambia su valor';
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.clave <> OLD.clave THEN
    RAISE EXCEPTION 'la clave de un parámetro global no cambia';
  END IF;
  NEW.modificado_por := invoke.autor_catalogo();
  NEW.modificado_en := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER parametro_global_reglas BEFORE INSERT OR UPDATE OR DELETE ON invoke.parametro_global
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_parametro_global_reglas();

CREATE FUNCTION invoke.tg_parametro_global_historial() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.valor = OLD.valor THEN
    RETURN NULL;
  END IF;
  INSERT INTO invoke.parametro_global_cambio (clave, antes, despues, autor)
  VALUES (NEW.clave, CASE WHEN TG_OP = 'UPDATE' THEN OLD.valor END, NEW.valor, NEW.modificado_por);
  RETURN NULL;
END $$;
CREATE TRIGGER parametro_global_historial AFTER INSERT OR UPDATE ON invoke.parametro_global
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_parametro_global_historial();

-- Siembra 200, no 30: el pacer y la API viejos no conocen el tope. Se baja a 30 al final del despliegue.
SELECT set_config('invoke.autor', 'migración 0042', true);
INSERT INTO invoke.parametro_global (clave, valor, descripcion, modificado_por) VALUES
  ('max_llamadas_simultaneas', 200,
   'Llamadas en curso a la vez en todo INVOKE: los canales del tronco contratado', '-'),
  ('umbral_huerfanas_min', 120,
   'Minutos desde que se originó una llamada sin terminar a partir de los cuales deja de contar para el tope', '-');
SELECT set_config('invoke.autor', '', true);

CREATE FUNCTION invoke.valor_parametro(p_clave text) RETURNS integer LANGUAGE sql STABLE AS $$
  SELECT valor FROM invoke.parametro_global WHERE clave = p_clave
$$;

-- La única escritura de la aplicación: el autor lo pone invoke.autor_catalogo() (set_config).
CREATE FUNCTION invoke.fijar_parametro_global(p_clave text, p_valor integer) RETURNS invoke.parametro_global
LANGUAGE plpgsql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
DECLARE
  r invoke.parametro_global;
BEGIN
  UPDATE invoke.parametro_global SET valor = p_valor WHERE clave = p_clave RETURNING * INTO r;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'no hay un parámetro global «%»', p_clave;
  END IF;
  RETURN r;
END $$;

-- ─────────────────────────── el conteo (R90.4, R90.9) ───────────────────────────

-- Lo mismo que «invoke.llamada WHERE finalizada_en IS NULL», sin filtrar por estudio, leído de evento y
-- con la válvula de huérfanas. Es el número que corta y el que muestra Observabilidad.
-- VOLATILE a propósito: dentro del disparador, después del candado, tiene que ver lo que el otro ya confirmó.
-- La cota va en una variable (plpgsql): así es un parámetro de la consulta y queda en el Index Cond de
-- evento_tipo_idx junto con el tipo; las finalizadas se buscan por evento_llamada_idx. El costo depende de
-- las llamadas de las últimas dos horas, no de la historia.
CREATE FUNCTION invoke.llamadas_en_curso() RETURNS integer LANGUAGE plpgsql VOLATILE AS $$
DECLARE
  v_desde timestamptz := clock_timestamp() - make_interval(mins => invoke.valor_parametro('umbral_huerfanas_min'));
BEGIN
  RETURN (SELECT count(*)::int FROM invoke.evento o
          WHERE o.tipo = 'llamada_originada' AND o.ocurrido_en > v_desde
            AND NOT EXISTS (SELECT 1 FROM invoke.evento f
                            WHERE f.llamada_id = o.llamada_id AND f.tipo = 'llamada_finalizada'));
END $$;

-- ─────────────────────────── los rechazos (R90.6, R90.8, R90.11) ───────────────────────────

-- Una medición operativa, no un hecho del caso: nunca hubo llamada. Sin caso_id; ningún reporte la lee.
-- La escribe quien atrapa el rechazo (lo que escribiera el disparador se deshace con el rollback).
CREATE TABLE invoke.rechazo_por_tope (
  id              bigserial PRIMARY KEY,
  en              timestamptz NOT NULL DEFAULT clock_timestamp(),
  origen          text NOT NULL CHECK (origen IN ('pacer', 'manual')),
  camino          text NOT NULL CHECK (camino IN ('pacer', 'llamar', 'disparo', 'administrativa')),
  estudio_id      bigint REFERENCES invoke.estudio ON DELETE CASCADE,
  participante_id bigint REFERENCES invoke.participante,
  en_curso        integer NOT NULL,
  tope            integer NOT NULL,
  CONSTRAINT rechazo_por_tope_origen_camino CHECK ((origen = 'pacer') = (camino = 'pacer'))
);
CREATE INDEX rechazo_por_tope_en_idx ON invoke.rechazo_por_tope (en);

CREATE FUNCTION invoke.registrar_rechazo_por_tope(p_camino text, p_estudio bigint, p_participante bigint) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
  INSERT INTO invoke.rechazo_por_tope (origen, camino, estudio_id, participante_id, en_curso, tope)
  VALUES (CASE WHEN p_camino = 'pacer' THEN 'pacer' ELSE 'manual' END, p_camino, p_estudio, p_participante,
          invoke.llamadas_en_curso(), COALESCE(invoke.valor_parametro('max_llamadas_simultaneas'), 0))
$$;

-- R90.8, R90.10, R90.11: lo que muestra Observabilidad. Huérfanas: sin terminar, originadas antes del
-- umbral y dentro de las 24 h anteriores (limpiar las viejas es otro pedido; así no barre la historia).
-- Las cotas, como en llamadas_en_curso, en variables: con clock_timestamp() adentro del WHERE no hay Index Cond.
CREATE FUNCTION invoke.uso_del_tronco(OUT en_curso integer, OUT tope integer, OUT umbral_min integer,
                                      OUT huerfanas integer, OUT rechazos_pacer integer, OUT rechazos_manual integer)
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
  v_ahora timestamptz := clock_timestamp();
  v_hasta timestamptz;
BEGIN
  umbral_min := invoke.valor_parametro('umbral_huerfanas_min');
  v_hasta := v_ahora - make_interval(mins => umbral_min);
  en_curso := invoke.llamadas_en_curso();
  tope := invoke.valor_parametro('max_llamadas_simultaneas');
  huerfanas := (SELECT count(*)::int FROM invoke.evento o
                WHERE o.tipo = 'llamada_originada'
                  AND o.ocurrido_en <= v_hasta AND o.ocurrido_en > v_hasta - interval '24 hours'
                  AND NOT EXISTS (SELECT 1 FROM invoke.evento f
                                  WHERE f.llamada_id = o.llamada_id AND f.tipo = 'llamada_finalizada'));
  rechazos_pacer := (SELECT count(*)::int FROM invoke.rechazo_por_tope
                     WHERE origen = 'pacer' AND en > v_ahora - interval '1 hour');
  rechazos_manual := (SELECT count(*)::int FROM invoke.rechazo_por_tope
                      WHERE origen = 'manual' AND en > v_ahora - interval '1 hour');
END $$;

-- ─────────────────────────── el disparador (R90.3) ───────────────────────────

-- Sobre la versión de la 0033 (C64), que se conserva entera: prohibidos, tipo, tipo habilitado en el
-- estudio y lo que el pacer disca. El tope va al final: un número inválido sigue dando su motivo, y el
-- candado se toma solo para llamadas que de verdad saldrían.
CREATE OR REPLACE FUNCTION invoke.tg_evento_validar_discado() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  n text := COALESCE(NEW.datos ->> 'numero_normalizado', invoke.normalizar_telefono(NEW.datos ->> 'numero'));
  d jsonb;
  v_tope integer;
  v_en_curso integer;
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
  -- C90: un solo tope para todo el sistema (R90.4, R90.5: sin reserva, el primero que llega). El candado
  -- serializa las originaciones: dos inserts concurrentes no ven los dos «tope − 1». Se suelta en el
  -- commit (o el rollback) de quien origina.
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.tope_llamadas', 0));
  v_tope := invoke.valor_parametro('max_llamadas_simultaneas');
  v_en_curso := invoke.llamadas_en_curso();
  IF v_en_curso >= v_tope THEN
    RAISE EXCEPTION 'No hay canales libres: % llamadas en curso y el tope es %', v_en_curso, v_tope
      USING ERRCODE = 'configuration_limit_exceeded';
  END IF;
  NEW.datos := NEW.datos || jsonb_build_object('numero_normalizado', n, 'tipo_numero', d ->> 'tipo',
                                               'cadena', d ->> 'cadena');
  RETURN NEW;
END $$;

-- ─────────────────────────── el pacer (R90.7) ───────────────────────────

-- La de la 0022 entera (FOR SHARE del estudio incluido), con el INSERT envuelto: si pierde la carrera
-- contra el tope (el pacer descuenta antes, así que casi nunca), corta la ráfaga, deja el rechazo
-- contado y no lanza: el ciclo del pacer sigue sin excepciones.
CREATE OR REPLACE FUNCTION invoke.reservar_casos_pacer(p_estudio bigint, p_cantidad integer)
RETURNS TABLE (llamada_id uuid, caso_id bigint, telefono_id bigint, numero text, numero_normalizado text)
LANGUAGE plpgsql AS $$
DECLARE
  est      invoke.estudio;
  t        invoke.telefono;
  v_llam   uuid;
  v_pedido record;
BEGIN
  SELECT * INTO est FROM invoke.estudio WHERE id = p_estudio FOR SHARE;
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
    BEGIN
      INSERT INTO invoke.evento (tipo, estudio_id, caso_id, llamada_id, datos)
      VALUES ('llamada_originada', p_estudio, v_pedido.caso_id, v_llam,
              jsonb_build_object('telefono_id', t.id, 'numero', t.numero,
                                 'numero_normalizado', t.numero_normalizado, 'modo', est.modo_discado,
                                 'tipo', 'encuesta', 'grabar', true,
                                 'poblacion', CASE WHEN v_pedido.fresco THEN 'fresco' ELSE 'reintento' END,
                                 'sorteo', CASE WHEN v_pedido.sorteo_fresco THEN 'fresco' ELSE 'reintento' END));
    EXCEPTION WHEN configuration_limit_exceeded THEN
      PERFORM invoke.registrar_rechazo_por_tope('pacer', p_estudio, NULL);
      EXIT;
    END;
    llamada_id := v_llam; caso_id := v_pedido.caso_id; telefono_id := t.id;
    numero := t.numero; numero_normalizado := t.numero_normalizado;
    RETURN NEXT;
  END LOOP;
END $$;
-- CREATE OR REPLACE la deja SECURITY INVOKER: se repone como en la 0022.
ALTER FUNCTION invoke.reservar_casos_pacer(bigint, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── accesos (también en db/accesos_esperados.txt) ───────────────────────────

-- La aplicación lee los parámetros y los cambia solo por fijar_parametro_global. El disparador corre como
-- quien origina (invoke_app en el puesto): por eso valor_parametro y llamadas_en_curso.
GRANT SELECT ON invoke.parametro_global, invoke.parametro_global_cambio, invoke.rechazo_por_tope TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.valor_parametro(text), invoke.llamadas_en_curso(), invoke.uso_del_tronco(),
  invoke.fijar_parametro_global(text, integer), invoke.registrar_rechazo_por_tope(text, bigint, bigint) TO invoke_app;
