-- 0030: C60 y C61 de
-- specs/INVOKE 2 — C60 a C62 reclasificar, duplicados y el atajo de la sala.md
-- (C62 no toca la base: usa `invoke.mis_numeros` y `invoke.mis_llamadas` de la 0029).
--
--   * C61: `estudio.impedir_telefonos_repetidos` (apagado en todos los estudios que ya existen). Con el
--     parámetro encendido la base rechaza un teléfono que ya está en otro caso del estudio, venga de la
--     carga de una guía, del número que se agrega en una llamada o de un caso fuera de marco, y dice con
--     qué caso choca. `invoke.revisar_repetidos` es la cuenta del resumen previo de la carga y
--     `invoke.telefonos_repetidos`, el listado de los repetidos que ya hay.
--   * C60: ver la sección C60, más abajo.

-- ═══════════════════════════ C61 ═══════════════════════════

ALTER TABLE invoke.estudio ADD COLUMN impedir_telefonos_repetidos boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN invoke.estudio.impedir_telefonos_repetidos IS
  'C61: con true, un teléfono (normalizado) no puede estar en dos casos del estudio. Rige de ahí en adelante: '
  'no borra ni fusiona los repetidos que ya hay (R61.6).';

-- Con qué caso choca un número, dicho para quien carga: el caso, su identificador y de qué línea de
-- qué guía vino. Lo usan el disparador y el resumen previo, para que digan lo mismo.
CREATE FUNCTION invoke.texto_telefono_repetido(p_normalizado text, p_caso bigint) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT format('el %s ya está en el caso %s%s%s: este estudio no admite teléfonos repetidos',
                p_normalizado, c.id,
                CASE WHEN c.identificador IS NOT NULL THEN format(' («%s»)', c.identificador) ELSE '' END,
                CASE WHEN c.posicion IS NOT NULL THEN format(', línea %s de la guía «%s»', c.posicion, g.nombre)
                     ELSE format(', de la guía «%s»', g.nombre) END)
  FROM invoke.caso c JOIN invoke.guia g ON g.id = c.guia_id
  WHERE c.id = p_caso
$$;

-- R61.2 y R61.4: la regla vive en la base (regla 3). La comparación es sobre el número normalizado:
-- `099 123 456` y `+598 99 123 456` son el mismo. El mismo número dos veces en el mismo caso ya lo
-- impide el UNIQUE (caso_id, numero_normalizado) de la 0003. El candado por número evita que dos
-- cargas al mismo tiempo dejen pasar el mismo teléfono.
CREATE FUNCTION invoke.tg_telefono_repetido() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_norm text;
  v_caso bigint;
BEGIN
  IF NOT COALESCE((SELECT impedir_telefonos_repetidos FROM invoke.estudio WHERE id = NEW.estudio_id), false) THEN
    RETURN NEW;
  END IF;
  -- La columna generada todavía no está calculada en un disparador BEFORE.
  v_norm := invoke.normalizar_telefono(NEW.numero);
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.telefono:' || NEW.estudio_id || ':' || v_norm, 0));
  SELECT t.caso_id INTO v_caso FROM invoke.telefono t
  WHERE t.estudio_id = NEW.estudio_id AND t.numero_normalizado = v_norm AND t.caso_id <> NEW.caso_id
  ORDER BY t.caso_id LIMIT 1;
  IF v_caso IS NOT NULL THEN
    RAISE EXCEPTION '%', invoke.texto_telefono_repetido(v_norm, v_caso) USING ERRCODE = 'unique_violation';
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_telefono_repetido() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER telefono_repetido BEFORE INSERT OR UPDATE OF numero, estudio_id, caso_id ON invoke.telefono
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_telefono_repetido();

-- R61.3: el resumen previo de la carga. Recorre las líneas en orden, como la carga: una línea choca si
-- alguno de sus teléfonos ya está en el estudio o en una línea anterior que sí entraría; la que choca
-- no entra, así que no le quita el número a las siguientes. Recibe solo las líneas que van a ser un caso
-- y solo sus teléfonos cargables (los otros ya los informa la revisión). Devuelve una fila por línea que
-- choca, con el primer teléfono que choca y el motivo, aunque el estudio admita repetidos: con el
-- parámetro apagado, la pantalla lo muestra como dato y no como rechazo.
CREATE FUNCTION invoke.revisar_repetidos(p_estudio bigint, p_lineas integer[], p_numeros text[])
RETURNS TABLE (linea integer, numero text, normalizado text, caso_id bigint, linea_previa integer, motivo text)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_vistos jsonb := '{}';
  v_linea  integer;
  r        record;
  v_caso   bigint;
  v_previa integer;
  v_choca  boolean;
BEGIN
  IF array_length(p_lineas, 1) IS DISTINCT FROM array_length(p_numeros, 1) THEN
    RAISE EXCEPTION 'líneas y números no tienen el mismo largo';
  END IF;
  FOR v_linea IN SELECT DISTINCT x FROM unnest(p_lineas) x ORDER BY x LOOP
    v_choca := false;
    FOR r IN SELECT u.n AS numero, invoke.normalizar_telefono(u.n) AS norm
             FROM unnest(p_lineas, p_numeros) WITH ORDINALITY AS u(l, n, i) WHERE u.l = v_linea ORDER BY u.i LOOP
      SELECT t.caso_id INTO v_caso FROM invoke.telefono t
      WHERE t.estudio_id = p_estudio AND t.numero_normalizado = r.norm ORDER BY t.caso_id LIMIT 1;
      v_previa := (v_vistos ->> r.norm)::integer;
      IF v_caso IS NOT NULL OR v_previa IS NOT NULL THEN
        linea := v_linea; numero := r.numero; normalizado := r.norm; caso_id := v_caso; linea_previa := v_previa;
        motivo := CASE WHEN v_caso IS NOT NULL THEN invoke.texto_telefono_repetido(r.norm, v_caso)
                       ELSE format('el %s ya está en la línea %s de este archivo: este estudio no admite teléfonos repetidos',
                                   r.norm, v_previa) END;
        RETURN NEXT;
        v_choca := true;
        EXIT;
      END IF;
    END LOOP;
    IF NOT v_choca THEN
      SELECT v_vistos || COALESCE(jsonb_object_agg(invoke.normalizar_telefono(u.n), v_linea), '{}') INTO v_vistos
      FROM unnest(p_lineas, p_numeros) AS u(l, n) WHERE u.l = v_linea;
    END IF;
  END LOOP;
END $$;

-- R61.5: los números que ya están en más de un caso del estudio (los de antes de prender el parámetro,
-- o de un estudio que los admite). No corrige nada: deja verlos y decidir.
CREATE FUNCTION invoke.telefonos_repetidos(p_estudio bigint)
RETURNS TABLE (normalizado text, casos integer, detalle jsonb)
LANGUAGE sql STABLE AS $$
  SELECT t.numero_normalizado, count(DISTINCT t.caso_id)::int,
         jsonb_agg(DISTINCT jsonb_build_object('caso_id', c.id, 'identificador', c.identificador, 'guia', g.nombre,
                                               'linea', c.posicion, 'estado', ce.estado))
  FROM invoke.telefono t
  JOIN invoke.caso c ON c.id = t.caso_id
  JOIN invoke.guia g ON g.id = c.guia_id
  LEFT JOIN invoke.caso_estado ce ON ce.caso_id = c.id
  WHERE t.estudio_id = p_estudio
  GROUP BY t.numero_normalizado
  HAVING count(DISTINCT t.caso_id) > 1
  ORDER BY count(DISTINCT t.caso_id) DESC, t.numero_normalizado
$$;

GRANT EXECUTE ON FUNCTION invoke.texto_telefono_repetido(text, bigint), invoke.revisar_repetidos(bigint, integer[], text[]),
  invoke.telefonos_repetidos(bigint) TO invoke_app;
