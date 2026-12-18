-- 0034 — C67 de specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md:
-- franjas por tipo de día, congeladas cuando el estudio empieza.
--
--   * R67.1: la franja declara su tipo de día, `semana`, `sabado` o `domingo` (los feriados se siguen
--     manejando a mano). La clave pasa a ser (estudio, tipo de día, nombre): «tarde» puede existir en
--     los tres con horarios distintos. Una franja que llega sin tipo de día (la versión anterior de
--     Functions durante el despliegue, los valores por defecto de un estudio nuevo) vale para los
--     tres: el disparador la escribe tres veces.
--   * Identidad: una franja se identifica por su nombre, como hasta ahora. `franja_de` devuelve el
--     nombre; el tope de intentos por franja, la tasa de contacto del pacer, el tablero y `cdr_compat`
--     cuentan por nombre (P-C67b, docs/decisiones.md). Para separar la tarde del domingo de la de
--     semana, se le pone otro nombre.
--   * R67.2: `franja_de` mira primero el tipo de día del instante, en la zona del estudio.
--   * R67.3: `calcular_proximo_intento` mira, para cada día candidato, las franjas de su tipo: un
--     tipo de día sin franjas se saltea. El cierre del día de operación (C18, C23) es el fin de la
--     última franja de ese día.
--   * R67.4: «empezó» = tiene al menos una llamada originada. Desde ahí la base rechaza todo cambio
--     a sus franjas, con un mensaje que dice por qué (regla 12: cambiar una franja movería sus
--     reportes, que resuelven la franja al consultar).
--   * R67.6: cada franja existente se replica en los tres tipos de día con los mismos horarios. Todo
--     estudio en curso se comporta igual y ningún número ya publicado se mueve.
--   * R67.7: `cdr_compat` no cambia: cuenta por nombre (`manana`, `tarde`) con `franja_de`, que sigue
--     devolviendo el mismo nombre para el mismo instante en un estudio migrado.
--
-- Reemplaza funciones que el pacer consulta en cada vuelta: las conexiones abiertas pueden tirar
-- «cached plan must not change result type» unos minutos (como en la 0027). Se cura sola.

-- ─────────────────────────── el tipo de día ───────────────────────────

CREATE FUNCTION invoke.tipo_dia(d date) RETURNS text
LANGUAGE sql IMMUTABLE STRICT AS $$
  SELECT CASE extract(isodow FROM d) WHEN 6 THEN 'sabado' WHEN 7 THEN 'domingo' ELSE 'semana' END
$$;

-- ─────────────────────────── la tabla ───────────────────────────
-- Sin valor por omisión a propósito: una franja sin tipo de día la expande el disparador, y la
-- restricción NOT NULL se mira después de los disparadores BEFORE.
ALTER TABLE invoke.franja ADD COLUMN tipo_dia text CHECK (tipo_dia IN ('semana', 'sabado', 'domingo'));

-- R67.6: las que ya existen, en los tres tipos de día con los mismos horarios. La clave vieja
-- (estudio, nombre) no admite las copias: se cambia antes.
ALTER TABLE invoke.franja DROP CONSTRAINT franja_pkey;
UPDATE invoke.franja SET tipo_dia = 'semana';
INSERT INTO invoke.franja (estudio_id, nombre, desde, hasta, tipo_dia)
SELECT f.estudio_id, f.nombre, f.desde, f.hasta, t.tipo
FROM invoke.franja f CROSS JOIN (VALUES ('sabado'), ('domingo')) t(tipo)
WHERE f.tipo_dia = 'semana';
ALTER TABLE invoke.franja ALTER COLUMN tipo_dia SET NOT NULL;
ALTER TABLE invoke.franja ADD PRIMARY KEY (estudio_id, tipo_dia, nombre);

-- ─────────────────────────── R67.4: congeladas al empezar ───────────────────────────

-- La primera llamada originada del estudio (NULL si todavía no discó ninguna).
CREATE FUNCTION invoke.estudio_primera_llamada(p_estudio bigint) RETURNS timestamptz
LANGUAGE sql STABLE AS $$
  SELECT min(ocurrido_en) FROM invoke.evento WHERE estudio_id = p_estudio AND tipo = 'llamada_originada'
$$;

CREATE FUNCTION invoke.tg_franja_congelada() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_estudios bigint[] := CASE TG_OP WHEN 'DELETE' THEN ARRAY[OLD.estudio_id]
                                    WHEN 'UPDATE' THEN ARRAY[NEW.estudio_id, OLD.estudio_id]
                                    ELSE ARRAY[NEW.estudio_id] END;
  v_estudio  bigint;
  v_primera  timestamptz;
BEGIN
  -- Al borrar el estudio (ON DELETE CASCADE) sus franjas se van con él.
  IF TG_OP = 'DELETE' AND NOT EXISTS (SELECT 1 FROM invoke.estudio WHERE id = OLD.estudio_id) THEN
    RETURN OLD;
  END IF;
  FOREACH v_estudio IN ARRAY v_estudios LOOP
    v_primera := invoke.estudio_primera_llamada(v_estudio);
    IF v_primera IS NOT NULL THEN
      RAISE EXCEPTION 'Las franjas de este estudio ya no se pueden cambiar: quedaron fijas con la primera llamada (%). Cambiarlas movería sus reportes, que se calculan con las franjas del estudio.',
        to_char(v_primera AT TIME ZONE (SELECT zona_horaria FROM invoke.estudio WHERE id = v_estudio), 'DD/MM/YYYY HH24:MI')
        USING ERRCODE = 'check_violation';
    END IF;
  END LOOP;
  RETURN CASE TG_OP WHEN 'DELETE' THEN OLD ELSE NEW END;
END $$;
CREATE TRIGGER franja_congelada BEFORE INSERT OR UPDATE OR DELETE ON invoke.franja
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_franja_congelada();

-- Una franja sin tipo de día vale para los tres. Corre después de franja_congelada (orden
-- alfabético), así que una franja de un estudio que empezó se rechaza antes de expandirse.
CREATE FUNCTION invoke.tg_franja_sin_tipo_dia() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.tipo_dia IS NOT NULL THEN
    RETURN NEW;
  END IF;
  INSERT INTO invoke.franja (estudio_id, nombre, desde, hasta, tipo_dia)
  SELECT NEW.estudio_id, NEW.nombre, NEW.desde, NEW.hasta, t
  FROM unnest(ARRAY['semana', 'sabado', 'domingo']) t;
  RETURN NULL;
END $$;
CREATE TRIGGER franja_sin_tipo_dia BEFORE INSERT ON invoke.franja
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_franja_sin_tipo_dia();

-- ─────────────────────────── R67.2: a qué franja pertenece un instante ───────────────────────────

CREATE OR REPLACE FUNCTION invoke.franja_de(p_estudio bigint, p_t timestamptz) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT f.nombre
  FROM invoke.franja f JOIN invoke.estudio e ON e.id = f.estudio_id
  WHERE f.estudio_id = p_estudio
    AND f.tipo_dia = invoke.tipo_dia((p_t AT TIME ZONE e.zona_horaria)::date)
    AND (p_t AT TIME ZONE e.zona_horaria)::time >= f.desde
    AND (p_t AT TIME ZONE e.zona_horaria)::time <  f.hasta
  ORDER BY f.desde LIMIT 1
$$;

-- ─────────────────────────── R67.3: el próximo intento ───────────────────────────
-- Igual que en la 0004, salvo que cada día candidato mira las franjas de su tipo de día. Un tipo de
-- día sin franjas no tiene dónde intentar: se saltea, y un estudio sin franjas de domingo no agenda
-- reintentos para el domingo. Sin franjas en ningún día, solo cuenta la espera (como antes).
CREATE OR REPLACE FUNCTION invoke.calcular_proximo_intento(
  p_estudio bigint, p_desde timestamptz, p_ventana text, p_franja_previa text, p_por_franja jsonb
) RETURNS timestamptz LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_tz       text;
  v_tope     integer;
  v_dia      date;
  v_inicio   timestamptz;
  v_fin      timestamptz;
  v_mejor    timestamptz;
  v_cualq    timestamptz;
  f          record;
BEGIN
  SELECT zona_horaria, tope_intentos_franja INTO v_tz, v_tope FROM invoke.estudio WHERE id = p_estudio;
  IF NOT EXISTS (SELECT 1 FROM invoke.franja WHERE estudio_id = p_estudio) THEN
    RETURN p_desde;
  END IF;
  FOR i IN 0..14 LOOP
    v_dia := (p_desde AT TIME ZONE v_tz)::date + i;
    FOR f IN SELECT * FROM invoke.franja
             WHERE estudio_id = p_estudio AND tipo_dia = invoke.tipo_dia(v_dia) ORDER BY desde LOOP
      CONTINUE WHEN COALESCE((p_por_franja ->> f.nombre)::int, 0) >= v_tope;
      v_inicio := greatest(p_desde, (v_dia + f.desde) AT TIME ZONE v_tz);
      v_fin    := (v_dia + f.hasta) AT TIME ZONE v_tz;
      CONTINUE WHEN v_inicio >= v_fin;
      IF v_cualq IS NULL THEN v_cualq := v_inicio; END IF;
      IF p_ventana = 'cualquiera' OR p_franja_previa IS NULL
         OR (p_ventana = 'misma' AND f.nombre = p_franja_previa)
         OR (p_ventana = 'rotar' AND f.nombre <> p_franja_previa) THEN
        v_mejor := v_inicio;
        EXIT;
      END IF;
    END LOOP;
    EXIT WHEN v_mejor IS NOT NULL;
  END LOOP;
  RETURN COALESCE(v_mejor, v_cualq);
END $$;

-- El cierre del día de operación (0023): el fin de la última franja de ese día. Un día sin franjas
-- de su tipo cierra con la última del estudio (como antes); un estudio sin franjas, a la medianoche.
CREATE OR REPLACE FUNCTION invoke.cierre_de_operacion(p_estudio bigint, p_t timestamptz) RETURNS timestamptz
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_tz     text;
  v_hora   time;
  v_todas  time;
  v_dia    date;
  v_cierre timestamptz;
BEGIN
  SELECT zona_horaria INTO v_tz FROM invoke.estudio WHERE id = p_estudio;
  SELECT max(hasta) INTO v_todas FROM invoke.franja WHERE estudio_id = p_estudio;
  v_dia := (p_t AT TIME ZONE v_tz)::date;
  FOR i IN 1..2 LOOP
    SELECT COALESCE(max(hasta), v_todas) INTO v_hora FROM invoke.franja
    WHERE estudio_id = p_estudio AND tipo_dia = invoke.tipo_dia(v_dia);
    v_cierre := CASE WHEN v_hora IS NULL THEN (v_dia + 1)::timestamp AT TIME ZONE v_tz
                     ELSE (v_dia + v_hora) AT TIME ZONE v_tz END;
    IF v_cierre >= p_t THEN RETURN v_cierre; END IF;
    v_dia := v_dia + 1;
  END LOOP;
  RETURN v_cierre;
END $$;

-- ─────────────────────────── accesos ───────────────────────────
-- La aplicación ya escribe franjas (0003); el congelado lo hace cumplir el disparador.
GRANT EXECUTE ON FUNCTION invoke.tipo_dia(date), invoke.estudio_primera_llamada(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.tipo_dia(date) TO invoke_lectura;
