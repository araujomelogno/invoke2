-- C105: teléfonos principal y secundarios (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md).
--
-- R105.1, principal y secundarios (DI-257):
--
-- * `invoke.telefono.principal`: cada teléfono es principal o secundario, y hay exactamente un principal por caso que
--   tenga teléfonos. Lo hace cumplir la base (regla 3): un índice único parcial (a lo sumo uno) y un disparador BEFORE
--   INSERT (el primer teléfono de un caso es el principal; los que se agregan después son secundarios, y pedir otro
--   principal se rechaza). La aplicación no actualiza ni borra teléfonos (invoke_app tiene solo INSERT y SELECT), así
--   que después de cada sentencia queda uno solo. La carga de guía inserta primero la columna elegida como principal
--   (orden 1); los secundarios siguen en el orden de sus columnas.
-- * Casos ya cargados: el principal es el de orden 1 y, a igualdad de orden (la semilla y los casos de prueba cargan
--   todo en 1), el de menor id. El UPDATE del relleno vuelve a mirar todos los CHECK de la fila, también los NOT VALID:
--   un teléfono de la guía que después entró en la lista de números prohibidos lo haría fallar. Por eso
--   `telefono_discable` se saca, se rellena y se repone NOT VALID con el texto exacto de la 0021 (DI-44: los viejos
--   quedan como están), todo en la misma transacción.
--
-- R105.2, qué número se disca (DI-259, DI-264):
--
-- * `invoke.estudio.llamar_secundarios`, apagado por defecto. El parámetro se guarda como cualquier otro: la aplicación
--   deja `estudio_modificado` con el cambio.
-- * `invoke.telefonos_discables(caso, pacer)`: la única definición de «discable» de un caso (la de la 0033: de un tipo,
--   no prohibido, de un tipo que el estudio disca, que el discador automático disca si es el pacer, y fuera de la lista
--   negra), con el puesto de cada uno: el principal primero y después los secundarios por orden.
-- * `invoke.telefono_a_discar(caso, pacer)` devuelve el primero: el principal o, si no se puede discar, el primer
--   secundario discable. Deja de rotar al menos llamado. Misma firma: el disparo automático, el pacer y
--   `liberar_no_discable` no cambian.
--
-- R105.5, «Agregar teléfono» desde el puesto (DI-263): `invoke.agregar_telefono_del_puesto` exige que el caso esté
-- asignado a quien lo agrega, toma el mismo candado por número que la 0030, valida con `clasificar_numero` (prohibido,
-- no discable, tipo no habilitado, lista negra, ya en el caso o en otro caso del estudio: no se agrega y vuelve el
-- motivo) y agrega con `agregar_telefono` (secundario, al final, con `telefono_agregado` y el encuestador como autor).
-- No se disca nada, así que no deja `discado_prohibido`.
--
-- Candados como en la 0048 y la 0049: evento primero, esperándolo sin tener nada; después telefono y estudio (las dos
-- tablas que cambian) con NOWAIT. Cinco segundos en total; si no, falla entera y se vuelve a correr. No toca el CHECK
-- de los tipos de evento.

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
      LOCK TABLE invoke.telefono IN ACCESS EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.estudio IN ACCESS EXCLUSIVE MODE NOWAIT;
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

-- ═════════════════════════════ A. Principal y secundarios (R105.1, DI-257) ═════════════════════════════

-- Un default constante no reescribe la tabla.
ALTER TABLE invoke.telefono ADD COLUMN principal boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN invoke.telefono.principal IS
  'C105: el teléfono principal del caso (exactamente uno por caso con teléfonos); los demás son secundarios';

-- El relleno: el de orden 1 y, a igualdad, el de menor id. El CHECK sale y vuelve NOT VALID (ver el encabezado).
ALTER TABLE invoke.telefono DROP CONSTRAINT telefono_discable;
UPDATE invoke.telefono t SET principal = true
FROM (SELECT DISTINCT ON (caso_id) id FROM invoke.telefono ORDER BY caso_id, orden, id) p
WHERE t.id = p.id;
ALTER TABLE invoke.telefono
  ADD CONSTRAINT telefono_discable CHECK (invoke.telefono_discable(numero_normalizado) IS NOT NULL) NOT VALID;

CREATE UNIQUE INDEX telefono_un_principal ON invoke.telefono (caso_id) WHERE principal;

-- El primer teléfono de un caso es el principal; los que se agregan después, secundarios. Las filas que la misma
-- sentencia ya insertó se ven: una carga de varias filas a la vez deja una sola principal.
CREATE FUNCTION invoke.tg_telefono_principal() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM invoke.telefono WHERE caso_id = NEW.caso_id) THEN
    NEW.principal := true;
  ELSIF NEW.principal THEN
    RAISE EXCEPTION 'el caso % ya tiene un teléfono principal: los que se agregan son secundarios', NEW.caso_id
      USING ERRCODE = 'unique_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER telefono_principal BEFORE INSERT ON invoke.telefono
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_telefono_principal();

-- ═════════════════════════════ B. El parámetro del estudio (R105.2, DI-264) ═════════════════════════════

ALTER TABLE invoke.estudio ADD COLUMN llamar_secundarios boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN invoke.estudio.llamar_secundarios IS
  'C105, R105.2: «Llamar automáticamente a los teléfonos secundarios». Rige en preview con disparo automático, power y predictivo';

-- ═════════════════════════════ C. Qué número se disca (R105.2, DI-259) ═════════════════════════════

-- Los teléfonos discables del caso, con su puesto: el principal primero, después los secundarios por orden. Los mismos
-- filtros que telefono_a_discar de la 0033.
CREATE FUNCTION invoke.telefonos_discables(p_caso bigint, p_pacer boolean DEFAULT false)
RETURNS TABLE (telefono_id bigint, principal boolean, orden smallint, puesto integer)
LANGUAGE sql STABLE AS $$
  SELECT t.id, t.principal, t.orden, (row_number() OVER (ORDER BY t.principal DESC, t.orden, t.id))::integer
  FROM invoke.telefono t
  JOIN invoke.tipo_numero tn ON tn.clave = invoke.telefono_discable(t.numero_normalizado)
  JOIN invoke.estudio_tipo_numero et ON et.estudio_id = t.estudio_id AND et.tipo = tn.clave
  WHERE t.caso_id = p_caso
    AND (NOT p_pacer OR tn.pacer)
    AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado)
  ORDER BY t.principal DESC, t.orden, t.id
$$;

-- El principal efectivo: el principal o, si no se puede discar, el primer secundario discable. Misma firma (y el mismo
-- GRANT) que la de la 0033; ya no rota al menos llamado.
CREATE OR REPLACE FUNCTION invoke.telefono_a_discar(p_caso bigint, p_pacer boolean DEFAULT false) RETURNS invoke.telefono
LANGUAGE sql STABLE AS $$
  SELECT t.*
  FROM invoke.telefonos_discables(p_caso, p_pacer) d
  JOIN invoke.telefono t ON t.id = d.telefono_id
  WHERE d.puesto = 1
$$;

-- ═════════════════════════════ D. «Agregar teléfono» desde el puesto (R105.5, DI-263) ═════════════════════════════

CREATE FUNCTION invoke.agregar_telefono_del_puesto(p_participante bigint, p_caso bigint, p_numero text, p_autor text)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  ce     invoke.caso_estado;
  v_norm text := invoke.normalizar_telefono(COALESCE(p_numero, ''));
  r      jsonb;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = p_caso;
  IF NOT FOUND OR ce.asignado_a IS DISTINCT FROM p_participante THEN
    RAISE EXCEPTION 'el caso % no está asignado a ese participante: sin caso asignado no se agrega un teléfono', p_caso
      USING ERRCODE = 'check_violation';
  END IF;
  -- El mismo candado que telefono_repetido (0030): dos agregados del mismo número a la vez no pasan los dos.
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.telefono:' || ce.estudio_id || ':' || v_norm, 0));
  r := invoke.clasificar_numero(ce.estudio_id, COALESCE(p_numero, ''), p_caso);
  IF r ->> 'situacion' <> 'desconocido' THEN
    RETURN r || jsonb_build_object('agregado', false);
  END IF;
  RETURN jsonb_build_object('agregado', true, 'situacion', 'agregado',
                            'telefono_id', invoke.agregar_telefono(p_caso, p_numero, p_autor));
END $$;

-- ═════════════════════════════ E. Accesos ═════════════════════════════

GRANT EXECUTE ON FUNCTION invoke.telefonos_discables(bigint, boolean) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.agregar_telefono_del_puesto(bigint, bigint, text, text) TO invoke_app;
