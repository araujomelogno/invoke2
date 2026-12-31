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
-- R105.3, la cadena de discado automático (DI-260, DI-261): con el parámetro prendido, si el principal da 3, 6, 7, 8,
-- 9 o 31, se llama enseguida al siguiente secundario discable sin soltar el caso, y así hasta que uno da otro resultado
-- o no quedan números.
--
-- * Las marcas van en los hechos (`tg_evento_eslabon`): `rol_telefono` en cada llamada de encuesta y `eslabon` en las
--   automáticas y en sus disposiciones (si sigue, y la regla del principal). `eslabon_abierto` y `siguiente_eslabon`
--   leen eso; `telefono_a_discar` sigue por el número que toca.
-- * La reprogramación, en el núcleo de la proyección (`aplicar_evento_caso_0004`): a mitad de la cadena solo corta el
--   tope por caso; al terminar sin éxito, la regla de la disposición del principal. `recalculo_objetivos` (C100) repite
--   la misma decisión.
-- * El eslabón siguiente lo origina el pacer (primera vuelta de `reservar_casos_pacer`, `eslabones_pendientes`, dentro
--   del tope global de C90) o, en preview con disparo automático, el puesto (la API: `finalizar` y `disparar`).
--
-- R105.4, «Llamar a otro número» después de un corte (DI-262): con el caso en la pantalla del encuestador, en cualquier
-- modo, los otros teléfonos discables del caso (`invoke.otros_telefonos`). Si la llamada que se cortó estaba en
-- entrevista (`invoke.entrevista_abierta`), la nueva la retoma: el hecho lo dice (`retoma`), al contestar sigue la misma
-- entrevista (mismas respuestas, misma pantalla) y, si no contesta, el caso no se suelta (`retener` en la disposición:
-- el núcleo lo deja asignado, sin reprogramar ni cerrar por tope a mitad de la entrevista). La llamada nueva cuenta para
-- el tope.
--
-- P1 de C105: la auditoría de caso (C102) dice si cada llamada fue al principal o a un secundario (`rol_telefono`).
--
-- R105.5, «Agregar teléfono» desde el puesto (DI-263): `invoke.agregar_telefono_del_puesto` exige que el caso esté
-- asignado a quien lo agrega, toma el mismo candado por número que la 0030, valida con `clasificar_numero` (prohibido,
-- no discable, tipo no habilitado, lista negra, ya en el caso o en otro caso del estudio: no se agrega y vuelve el
-- motivo) y agrega con `agregar_telefono` (secundario, al final, con `telefono_agregado` y el encuestador como autor).
-- No se disca nada, así que no deja `discado_prohibido`.
--
-- Candados como en la 0048 y la 0049: evento primero (SHARE ROW EXCLUSIVE, para su disparador nuevo), esperándolo sin
-- tener nada; después telefono y estudio (las dos tablas que cambian) con NOWAIT. Cinco segundos en total; si no, falla entera y se vuelve a correr. No toca el CHECK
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

-- ═════════════════════════════ C. Qué número se disca (R105.2, R105.3, DI-259, DI-260) ═════════════════════════════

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

-- Las disposiciones de teléfono que siguen la cadena: 3 Ocupado, 6 No contesta, 7 Fuera de servicio, 8 Desconectado,
-- 9 Contestador verificado y 31 Contestador detectado (la decisión de la especificación). Además tienen que ser
-- reintentables en el diccionario del estudio: una versión del diccionario (C80) que haga final a una no la encadena.
CREATE FUNCTION invoke.disposiciones_de_eslabon() RETURNS smallint[]
LANGUAGE sql IMMUTABLE AS $$ SELECT '{3,6,7,8,9,31}'::smallint[] $$;

-- El próximo teléfono de una cadena: el primero discable, en el orden de telefonos_discables, que esa cadena todavía
-- no llamó (una llamada descartada por el pacer no cuenta: se vuelve a discar). Un secundario en la lista negra, un
-- prohibido o de un tipo que no se disca se saltea solo, porque no es discable.
CREATE FUNCTION invoke.siguiente_eslabon(p_caso bigint, p_raiz uuid, p_pacer boolean) RETURNS bigint
LANGUAGE sql STABLE AS $$
  SELECT d.telefono_id
  FROM invoke.telefonos_discables(p_caso, p_pacer) d
  WHERE NOT EXISTS (
    SELECT 1 FROM invoke.evento o
    WHERE o.caso_id = p_caso AND o.tipo = 'llamada_originada'
      AND o.datos #>> '{eslabon,raiz}' = p_raiz::text
      AND (o.datos ->> 'telefono_id')::bigint = d.telefono_id
      AND NOT EXISTS (SELECT 1 FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_descartada'))
  ORDER BY d.puesto
  LIMIT 1
$$;

-- La cadena abierta del caso, {raiz, n, por}, o NULL. Está abierta cuando la última disposición de teléfono del caso
-- dijo que sigue, todas las llamadas que salieron después se descartaron (ninguna está en curso ni tiene resultado),
-- el caso no se soltó ni se volvió a asignar desde entonces, no está cerrado y queda un teléfono por llamar. `n` es el
-- eslabón de esa disposición; `por`, quién origina el siguiente: el pacer (power y predictivo) o el puesto (preview con
-- disparo automático). Una cadena vive dentro de su asignación (DI-260): un `caso_liberado` (el encuestador devuelve
-- el caso, cierra la sesión) o un `caso_asignado` la terminan, y la próxima asignación empieza por el principal y
-- solo encadena si el parámetro está prendido en ese momento.
CREATE FUNCTION invoke.eslabon_abierto(p_caso bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object('raiz', d.datos #>> '{eslabon,raiz}', 'n', (d.datos #>> '{eslabon,n}')::int,
                            'por', d.datos #>> '{eslabon,por}')
  FROM (SELECT e.id, e.datos FROM invoke.evento e
        WHERE e.caso_id = p_caso AND e.tipo = 'disposicion_telefono'
        ORDER BY e.id DESC LIMIT 1) d
  WHERE COALESCE((d.datos #>> '{eslabon,sigue}')::boolean, false)
    AND NOT EXISTS (SELECT 1 FROM invoke.caso_estado ce WHERE ce.caso_id = p_caso AND ce.estado = 'cerrado')
    AND NOT EXISTS (SELECT 1 FROM invoke.evento o
                    WHERE o.caso_id = p_caso AND o.id > d.id
                      AND (o.tipo IN ('caso_liberado', 'caso_asignado')
                           OR (o.tipo = 'llamada_originada'
                               AND NOT EXISTS (SELECT 1 FROM invoke.evento x
                                               WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_descartada'))))
    AND invoke.siguiente_eslabon(p_caso, (d.datos #>> '{eslabon,raiz}')::uuid,
                                 d.datos #>> '{eslabon,por}' = 'pacer') IS NOT NULL
$$;

-- Qué se disca: con una cadena abierta, su próximo teléfono (R105.3); si no, el principal efectivo: el principal o, si
-- no se puede discar, el primer secundario discable (R105.2). Si quien pregunta no puede discar el número que sigue
-- (una cadena del puesto y el pacer, que no disca ese tipo), también el principal efectivo: un caso no queda sin
-- llamar por su principal (el disparador lo toma como una cadena nueva). Misma firma (y el mismo GRANT) que la de la
-- 0033; ya no rota al menos llamado.
CREATE OR REPLACE FUNCTION invoke.telefono_a_discar(p_caso bigint, p_pacer boolean DEFAULT false) RETURNS invoke.telefono
LANGUAGE sql STABLE AS $$
  SELECT t.*
  FROM (SELECT invoke.eslabon_abierto(p_caso) AS a) c
  JOIN invoke.telefono t ON t.id = COALESCE(
    CASE WHEN c.a IS NOT NULL THEN invoke.siguiente_eslabon(p_caso, (c.a ->> 'raiz')::uuid, p_pacer) END,
    (SELECT d.telefono_id FROM invoke.telefonos_discables(p_caso, p_pacer) d WHERE d.puesto = 1))
$$;

-- ═════════════════════════════ D. Las marcas de la cadena (R105.3, DI-260) ═════════════════════════════

-- Las marcas de la cadena, en el hecho mismo (regla 2: nada se cuenta con contadores; lo que se decide al aceptar el
-- evento queda escrito en él, como la franja o la rotación). Corre después de evento_validar (que ya tomó la fila del
-- caso FOR UPDATE), de evento_validar_caso_elegible y de evento_validar_discado (los nombres ordenan): una llamada que
-- no se puede hacer falla con su motivo antes. La clave `cadena` de los datos ya la usa la 0042 (lo que se marca):
-- estas son `rol_telefono` y `eslabon`.
--
-- * llamada_originada de encuesta: `rol_telefono` (principal o secundario) siempre. Si es automática (la del pacer,
--   sin participante, o la del disparo automático del puesto): con una cadena abierta, es su eslabón siguiente
--   (`eslabon` {raiz, n, por}) y tiene que ir al teléfono que toca; sin cadena, si el estudio llama a los secundarios,
--   empieza una (n = 1, raíz = esta llamada). El parámetro se lee solo acá: rige desde la próxima asignación.
--   Si el que la origina no puede discar el número que sigue (una cadena del puesto que le llega al pacer), la cadena
--   termina ahí y esta llamada al principal empieza otra, con las mismas condiciones.
-- * llamada_originada del encuestador (sin disparo automático: «Llamar» o «Llamar a otro número»): si el caso tiene una
--   entrevista abierta con él, `retoma` (la llamada de esa entrevista, R105.4). Con el caso ya en el tope de intentos
--   se rechaza: la llamada nueva cuenta para el tope, y la disposición que retiene la entrevista (abajo) no cierra por
--   tope, así que el tope se hace cumplir acá, para «Llamar» y para «Llamar a otro número» (regla 3).
-- * disposicion_telefono de una llamada con `retoma`, reintentable y con la entrevista todavía abierta: `retener`.
-- * disposicion_telefono de una llamada con eslabón: `eslabon` {raiz, n, por, sigue, regla}. Sigue si la disposición
--   es de la cadena y reintentable, el caso no llega con ella al tope por caso, no está cerrado y queda un teléfono
--   por llamar. `regla` (solo con una disposición de la cadena) es el código de la disposición del principal: con
--   ella se reprograma el caso cuando la cadena termina sin éxito (R105.3 punto 5). En el eslabón 1 es la propia.
-- * caso_liberado con una cadena sin terminar (su última disposición dijo que sigue y todavía no salió el eslabón
--   siguiente): `eslabon` {raiz, regla, disposicion}. La liberación termina la cadena sin éxito, así que el núcleo
--   reprograma el caso con la regla del principal desde esa disposición, como si la cadena hubiera terminado ahí.
CREATE FUNCTION invoke.tg_evento_eslabon() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  ce       invoke.caso_estado;
  est      invoke.estudio;
  dt       invoke.disposicion_telefono;
  v_orig   jsonb;
  v_ab     jsonb;
  v_por    text;
  v_tel    bigint;
  v_sigue  boolean;
  v_cod    smallint;
  v_regla  smallint;
  v_esl    jsonb;
  v_ret    uuid;
  v_sig    bigint;
  v_disp   bigint;
BEGIN
  IF NEW.tipo = 'caso_liberado' THEN
    SELECT d.id, d.datos -> 'eslabon' INTO v_disp, v_esl
    FROM (SELECT e.id, e.datos FROM invoke.evento e
          WHERE e.caso_id = NEW.caso_id AND e.tipo = 'disposicion_telefono'
          ORDER BY e.id DESC LIMIT 1) d
    WHERE COALESCE((d.datos #>> '{eslabon,sigue}')::boolean, false)
      AND NOT EXISTS (SELECT 1 FROM invoke.evento o
                      WHERE o.caso_id = NEW.caso_id AND o.id > d.id
                        AND (o.tipo IN ('caso_liberado', 'caso_asignado')
                             OR (o.tipo = 'llamada_originada'
                                 AND NOT EXISTS (SELECT 1 FROM invoke.evento x
                                                 WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_descartada'))));
    IF v_disp IS NOT NULL AND v_esl ? 'regla'
       AND EXISTS (SELECT 1 FROM invoke.caso_estado c WHERE c.caso_id = NEW.caso_id AND c.estado <> 'cerrado') THEN
      NEW.datos := COALESCE(NEW.datos, '{}'::jsonb) || jsonb_build_object('eslabon', jsonb_build_object(
        'raiz', v_esl ->> 'raiz', 'regla', (v_esl ->> 'regla')::smallint, 'disposicion', v_disp));
    END IF;
    RETURN NEW;
  END IF;
  SELECT * INTO est FROM invoke.estudio WHERE id = NEW.estudio_id;
  IF NEW.tipo = 'llamada_originada' THEN
    IF NEW.datos ->> 'tipo' IS DISTINCT FROM 'encuesta' OR NOT (NEW.datos ? 'telefono_id') THEN
      RETURN NEW;
    END IF;
    v_tel := (NEW.datos ->> 'telefono_id')::bigint;
    NEW.datos := NEW.datos || jsonb_build_object('rol_telefono',
      CASE WHEN (SELECT t.principal FROM invoke.telefono t WHERE t.id = v_tel AND t.caso_id = NEW.caso_id)
           THEN 'principal' ELSE 'secundario' END);
    IF NEW.participante_id IS NOT NULL AND NEW.datos ->> 'disparo' IS DISTINCT FROM 'automatico' THEN
      -- R105.4: la llamada que hace el encuestador con una entrevista abierta en el caso la retoma.
      v_ret := invoke.entrevista_abierta(NEW.caso_id, NEW.participante_id);
      IF v_ret IS NOT NULL THEN
        SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = NEW.caso_id;
        IF ce.intentos >= est.tope_intentos_caso THEN
          RAISE EXCEPTION 'No quedan intentos: el caso ya hizo % de %. Cerrá la entrevista con Agendar o Interrumpir.',
            ce.intentos, est.tope_intentos_caso USING ERRCODE = 'check_violation', HINT = 'sin_intentos';
        END IF;
        NEW.datos := NEW.datos || jsonb_build_object('retoma', v_ret);
      END IF;
      RETURN NEW;
    END IF;
    v_por := CASE WHEN NEW.participante_id IS NULL THEN 'pacer' ELSE 'puesto' END;
    v_ab := invoke.eslabon_abierto(NEW.caso_id);
    IF v_ab IS NOT NULL THEN
      v_sig := invoke.siguiente_eslabon(NEW.caso_id, (v_ab ->> 'raiz')::uuid, v_por = 'pacer');
      IF v_sig IS NULL THEN
        v_ab := NULL;   -- quien origina no puede discar el número que sigue: la cadena termina acá
      END IF;
    END IF;
    IF v_ab IS NOT NULL THEN
      IF v_tel IS DISTINCT FROM v_sig THEN
        RAISE EXCEPTION 'la cadena de discado del caso % sigue por otro teléfono: el discado automático llama al que toca',
          NEW.caso_id;
      END IF;
      NEW.datos := NEW.datos || jsonb_build_object('eslabon', jsonb_build_object(
        'raiz', v_ab ->> 'raiz', 'n', (v_ab ->> 'n')::int + 1, 'por', v_por));
    ELSIF est.llamar_secundarios THEN
      NEW.datos := NEW.datos || jsonb_build_object('eslabon', jsonb_build_object(
        'raiz', NEW.llamada_id, 'n', 1, 'por', v_por));
    END IF;
    RETURN NEW;
  END IF;

  -- disposicion_telefono
  SELECT o.datos INTO v_orig FROM invoke.evento o
  WHERE o.llamada_id = NEW.llamada_id AND o.tipo = 'llamada_originada' ORDER BY o.id LIMIT 1;
  v_esl := v_orig -> 'eslabon';
  IF v_esl IS NULL AND NOT COALESCE(v_orig ? 'retoma', false) THEN
    RETURN NEW;
  END IF;
  v_cod := (NEW.datos ->> 'codigo')::smallint;
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = NEW.caso_id;
  SELECT * INTO dt FROM invoke.disposicion_telefono
  WHERE version_diccionario = est.version_diccionario AND codigo = v_cod;
  IF v_orig ? 'retoma' THEN
    -- R105.4: la llamada que retomaba una entrevista no dio resultado y la entrevista sigue abierta: el caso no se
    -- suelta (`retener`). Una llamada del encuestador nunca es un eslabón de la cadena.
    IF dt.estado = 'reintentable' AND invoke.entrevista_abierta(NEW.caso_id, ce.asignado_a) IS NOT NULL THEN
      NEW.datos := NEW.datos || jsonb_build_object('retener', true);
    END IF;
    RETURN NEW;
  END IF;
  IF v_cod = ANY (invoke.disposiciones_de_eslabon()) THEN
    v_regla := CASE WHEN (v_esl ->> 'n')::int = 1 THEN v_cod
                    ELSE (SELECT (x.datos ->> 'codigo')::smallint FROM invoke.evento x
                          WHERE x.llamada_id = (v_esl ->> 'raiz')::uuid AND x.tipo = 'disposicion_telefono'
                          ORDER BY x.id LIMIT 1) END;
  END IF;
  v_sigue := COALESCE(v_regla IS NOT NULL AND dt.estado = 'reintentable' AND ce.estado <> 'cerrado'
             AND ce.intentos + CASE WHEN dt.cuenta_intento THEN 1 ELSE 0 END < est.tope_intentos_caso
             AND invoke.siguiente_eslabon(NEW.caso_id, (v_esl ->> 'raiz')::uuid, v_esl ->> 'por' = 'pacer') IS NOT NULL,
             false);
  NEW.datos := NEW.datos || jsonb_build_object('eslabon',
    jsonb_strip_nulls(v_esl || jsonb_build_object('sigue', v_sigue, 'regla', v_regla)));
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_eslabon() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_telefono_eslabon BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('llamada_originada', 'disposicion_telefono', 'caso_liberado') AND NEW.caso_id IS NOT NULL)
  EXECUTE FUNCTION invoke.tg_evento_eslabon();

-- ═════════════════════════════ E. La reprogramación (R105.3, DI-260) ═════════════════════════════

-- El núcleo de la 0004 (renombrado aplicar_evento_caso_0004 en la 0017 y envuelto desde entonces) con su cuerpo tal
-- cual salvo la rama reintentable de la disposición de teléfono. Precedente: la 0048 rehízo cerrar_caso desde el cuerpo
-- de la 0004. El conteo sigue por el código de cada llamada (cada eslabón cuenta para el tope por caso, R105.3); el
-- orden es: una llamada que retenía una entrevista (R105.4: el caso sigue asignado, nada más), tope por caso (cierra,
-- también a mitad de la cadena), cadena que sigue (no reprograma), y si no lo de siempre con la regla de
-- `eslabon.regla` (la del principal cuando la cadena terminó). La rama de la liberación también cambia: un
-- `caso_liberado` con `eslabon` (el disparador de las marcas: soltó el caso con la cadena sin terminar) reprograma con
-- la regla del principal desde esa disposición, lo mismo que el final de la rama reintentable (repetido a propósito,
-- para no tocar el orden de esa rama). Los hechos viejos no tienen marcas, y `evento_resultado` (0048) guarda la fila
-- de cada disposición y de esas liberaciones: reconstruir da lo mismo.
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
      ce.intentos_por_disposicion := jsonb_set(ce.intentos_por_disposicion, ARRAY[v_cod::text],
        to_jsonb(COALESCE((ce.intentos_por_disposicion ->> v_cod::text)::int, 0) + 1));
    END IF;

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
      ELSIF ce.intentos >= est.tope_intentos_caso THEN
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

-- La envoltura de la 0048 entera, con un hecho más que guarda su fila (A7, DI-235): la liberación que reprograma el
-- caso con la regla del principal (`caso_liberado` con `eslabon`) depende de la configuración como una disposición.
CREATE OR REPLACE FUNCTION invoke.aplicar_evento_caso(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  v_estado text := e.datos ->> 'estado';
  v_reconstruyendo boolean := COALESCE(current_setting('invoke.reconstruyendo', true), '') = 'si';
BEGIN
  IF e.tipo = 'caso_recalculado' THEN
    UPDATE invoke.caso_estado
    SET estado = v_estado,
        disponible_desde = (e.datos ->> 'disponible_desde')::timestamptz,
        intentos_por_franja = e.datos -> 'intentos_por_franja',
        ultima_franja = e.datos ->> 'ultima_franja',
        agenda_desde = (e.datos ->> 'agenda_desde')::timestamptz,
        agenda_hasta = (e.datos ->> 'agenda_hasta')::timestamptz,
        agenda_participante = (e.datos ->> 'agenda_participante')::bigint,
        agenda_clase = e.datos ->> 'agenda_clase',
        cerrado_en = CASE WHEN v_estado = 'cerrado' THEN e.ocurrido_en END,
        motivo_cierre = CASE WHEN v_estado = 'cerrado' THEN e.datos ->> 'motivo' END,
        asignado_a = CASE WHEN v_estado = 'asignado' THEN asignado_a END,
        ultimo_evento = e.id
    WHERE caso_id = e.caso_id;
  ELSE
    IF e.tipo = 'disposicion_telefono' AND e.caso_id IS NOT NULL THEN
      -- Red de la reconstrucción de lo anterior a esta migración (sin resultado guardado): con un tope que bajó
      -- después, reaplicar con la configuración vigente puede cerrar por tope un caso que en vivo siguió; que después
      -- llegue otra disposición de teléfono prueba que en vivo no estaba cerrado (un caso cerrado no se disca). Se
      -- deshace ese cierre antes de seguir, en vez de chocar con el CHECK de `caso_estado` en la rama de agendar.
      IF v_reconstruyendo THEN
        UPDATE invoke.caso_estado
        SET estado = 'pendiente', cerrado_en = NULL, motivo_cierre = NULL
        WHERE caso_id = e.caso_id AND estado = 'cerrado'
          AND motivo_cierre IN ('tope_intentos', 'tope_disposicion', 'tope_franjas');
      END IF;
      UPDATE invoke.caso_estado ce
      SET intentos_por_franja = invoke.recuento_por_franja(e.caso_id, invoke.config_recalculo(ce.estudio_id), e.id)
      WHERE ce.caso_id = e.caso_id;
    END IF;
    PERFORM invoke.aplicar_evento_caso_0047(e);
  END IF;
  IF (e.tipo IN ('disposicion_telefono', 'caso_recalculado') OR (e.tipo = 'caso_liberado' AND e.datos ? 'eslabon'))
     AND e.caso_id IS NOT NULL AND NOT v_reconstruyendo THEN
    INSERT INTO invoke.evento_resultado (evento_id, caso_id, fila)
    SELECT e.id, e.caso_id, to_jsonb(ce) - ARRAY['caso_id', 'estudio_id', 'guia_id', 'activo']
    FROM invoke.caso_estado ce WHERE ce.caso_id = e.caso_id;
  END IF;
END $$;

-- C100 acoplado (DI-260): recalculo_objetivos repite la decisión del núcleo, así que cambia con él. La de la 0048
-- entera, con la regla (y el tope por disposición) de `eslabon.regla`, y un caso a mitad de la cadena o retenido por
-- una entrevista (R105.4) como uno «sin base» (el núcleo no lo reprogramó): con la misma configuración, ninguna acción.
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
           dt.sigue, dt.retener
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
    SELECT c.*, u.id AS u_id, u.ocurrido_en AS u_t, u.franja AS u_franja,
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
               CASE WHEN k.intentos >= v_tope THEN 'tope_intentos'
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

-- ═════════════════════════════ F. El pacer origina el eslabón siguiente (R105.3, DI-261) ═════════════════════════════

-- Una llamada del caso que salió y todavía no terminó (ni se descartó), con la válvula de huérfanas de la 0042
-- (`llamadas_en_curso`): la cadena es de a una llamada. Un encuestador que califica 9 u 8 con la línea abierta deja el
-- caso libre antes de que la línea termine; el eslabón siguiente espera a `llamada_finalizada`, como el del puesto.
CREATE FUNCTION invoke.caso_con_llamada_abierta(p_caso bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (
    SELECT 1 FROM invoke.evento o
    WHERE o.caso_id = p_caso AND o.tipo = 'llamada_originada'
      AND o.ocurrido_en > clock_timestamp() - make_interval(mins => invoke.valor_parametro('umbral_huerfanas_min'))
      AND NOT EXISTS (SELECT 1 FROM invoke.evento x
                      WHERE x.llamada_id = o.llamada_id AND x.tipo IN ('llamada_finalizada', 'llamada_descartada')))
$$;

-- Los casos del estudio con una cadena del pacer abierta: su última disposición (de la última media hora, por el índice
-- del estudio) dijo que sigue, y el caso está libre para discar (pendiente o agendado, activo, sin participante ni
-- reserva, sin una llamada abierta). Los que otra transacción tiene tomados se saltean. Una cadena más vieja no se
-- pierde: el pool la vuelve a entregar y telefono_a_discar sigue por el teléfono que toca.
CREATE FUNCTION invoke.eslabones_pendientes(p_estudio bigint, p_cantidad integer) RETURNS SETOF bigint
LANGUAGE sql AS $$
  SELECT ce.caso_id
  FROM invoke.caso_estado ce
  WHERE ce.caso_id IN (SELECT e.caso_id FROM invoke.evento e
                       WHERE e.estudio_id = p_estudio AND e.tipo = 'disposicion_telefono'
                         AND e.ocurrido_en > clock_timestamp() - interval '30 minutes'
                         AND (e.datos #>> '{eslabon,sigue}')::boolean AND e.datos #>> '{eslabon,por}' = 'pacer')
    AND ce.estudio_id = p_estudio AND ce.estado IN ('pendiente', 'agendado') AND ce.activo
    AND ce.asignado_a IS NULL AND ce.reservado_para IS NULL
    AND invoke.eslabon_abierto(ce.caso_id) ->> 'por' = 'pacer'
    AND NOT invoke.caso_con_llamada_abierta(ce.caso_id)
  ORDER BY ce.caso_id
  LIMIT GREATEST(p_cantidad, 0)
  FOR UPDATE OF ce SKIP LOCKED
$$;

-- La de la 0048 entera, con una primera vuelta: los eslabones siguientes de las cadenas abiertas salen antes que los
-- casos nuevos del pool, sin pasar por un encuestador y dentro del tope global (C90: el mismo disparador y el mismo
-- manejo del rechazo). Sin `poblacion` ni `sorteo`: no son una entrega del pool (reparto_frescos cuenta solo esas). En
-- la vuelta del pool, una línea más: un caso con una llamada abierta (el de una cadena cuya línea todavía no terminó)
-- no se disca; queda tomado por esta transacción, así que, como un rechazo, si vuelve la ráfaga termina.
CREATE OR REPLACE FUNCTION invoke.reservar_casos_pacer(p_estudio bigint, p_cantidad integer)
RETURNS TABLE (llamada_id uuid, caso_id bigint, telefono_id bigint, numero text, numero_normalizado text)
LANGUAGE plpgsql AS $$
DECLARE
  est        invoke.estudio;
  t          invoke.telefono;
  v_llam     uuid;
  v_pedido   record;
  v_hint     text;
  v_saltados bigint[] := '{}';
  v_caso     bigint;
  v_hechas   integer := 0;
BEGIN
  SELECT * INTO est FROM invoke.estudio WHERE id = p_estudio FOR SHARE;
  IF est.estado <> 'activo' OR est.modo_discado NOT IN ('power', 'predictivo') OR p_cantidad <= 0 THEN
    RETURN;
  END IF;
  IF invoke.estudio_completo(p_estudio) THEN RETURN; END IF;
  FOR v_caso IN SELECT x FROM invoke.eslabones_pendientes(p_estudio, p_cantidad) x LOOP
    t := invoke.telefono_a_discar(v_caso, true);
    CONTINUE WHEN t.id IS NULL;
    v_llam := gen_random_uuid();
    BEGIN
      INSERT INTO invoke.evento (tipo, estudio_id, caso_id, llamada_id, datos)
      VALUES ('llamada_originada', p_estudio, v_caso, v_llam,
              jsonb_build_object('telefono_id', t.id, 'numero', t.numero,
                                 'numero_normalizado', t.numero_normalizado, 'modo', est.modo_discado,
                                 'tipo', 'encuesta', 'grabar', true));
    EXCEPTION
      WHEN configuration_limit_exceeded THEN
        PERFORM invoke.registrar_rechazo_por_tope('pacer', p_estudio, NULL);
        RETURN;
      WHEN object_not_in_prerequisite_state THEN
        GET STACKED DIAGNOSTICS v_hint = PG_EXCEPTION_HINT;
        IF v_hint NOT LIKE 'caso_no_elegible:%' THEN
          RAISE;
        END IF;
        PERFORM invoke.registrar_discado_rechazado('pacer', p_estudio, v_caso, NULL,
                                                   substr(v_hint, length('caso_no_elegible:') + 1));
        v_saltados := v_saltados || v_caso;
        CONTINUE;
    END;
    llamada_id := v_llam; caso_id := v_caso; telefono_id := t.id;
    numero := t.numero; numero_normalizado := t.numero_normalizado;
    v_hechas := v_hechas + 1;
    RETURN NEXT;
  END LOOP;
  FOR i IN 1..(p_cantidad - v_hechas) LOOP
    SELECT * INTO v_pedido FROM invoke.pedir_al_pool(p_estudio, clock_timestamp(), p_excluir_abandonadas => true,
                                                     p_pacer => true);
    EXIT WHEN v_pedido.caso_id IS NULL OR v_pedido.caso_id = ANY (v_saltados);
    IF invoke.caso_con_llamada_abierta(v_pedido.caso_id) THEN v_saltados := v_saltados || v_pedido.caso_id; CONTINUE; END IF;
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
    EXCEPTION
      WHEN configuration_limit_exceeded THEN
        PERFORM invoke.registrar_rechazo_por_tope('pacer', p_estudio, NULL);
        EXIT;
      WHEN object_not_in_prerequisite_state THEN
        GET STACKED DIAGNOSTICS v_hint = PG_EXCEPTION_HINT;
        IF v_hint NOT LIKE 'caso_no_elegible:%' THEN
          RAISE;
        END IF;
        PERFORM invoke.registrar_discado_rechazado('pacer', p_estudio, v_pedido.caso_id, NULL,
                                                   substr(v_hint, length('caso_no_elegible:') + 1));
        v_saltados := v_saltados || v_pedido.caso_id;
        CONTINUE;
    END;
    llamada_id := v_llam; caso_id := v_pedido.caso_id; telefono_id := t.id;
    numero := t.numero; numero_normalizado := t.numero_normalizado;
    RETURN NEXT;
  END LOOP;
END $$;
-- CREATE OR REPLACE la deja SECURITY INVOKER: se repone como en la 0022, la 0042 y la 0048.
ALTER FUNCTION invoke.reservar_casos_pacer(bigint, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ═════════════════════════════ G. «Llamar a otro número» (R105.4, DI-262) ═════════════════════════════

-- La entrevista abierta del caso con ese encuestador: la llamada de su último `encuesta_iniciada`, si conectó con él,
-- el caso sigue a su nombre y desde entonces no hubo disposición de encuesta, liberación ni asignación nueva. Es la que
-- retoma una llamada nueva del encuestador (el disparador de las marcas).
CREATE FUNCTION invoke.entrevista_abierta(p_caso bigint, p_participante bigint) RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT i.llamada_id
  FROM (SELECT e.id, e.llamada_id FROM invoke.evento e
        WHERE e.caso_id = p_caso AND e.tipo = 'encuesta_iniciada'
        ORDER BY e.id DESC LIMIT 1) i
  WHERE i.llamada_id IS NOT NULL
    AND EXISTS (SELECT 1 FROM invoke.caso_estado ce
                WHERE ce.caso_id = p_caso AND ce.asignado_a = p_participante AND ce.estado <> 'cerrado')
    AND EXISTS (SELECT 1 FROM invoke.evento c
                WHERE c.llamada_id = i.llamada_id AND c.tipo = 'llamada_conectada' AND c.participante_id = p_participante)
    AND NOT EXISTS (SELECT 1 FROM invoke.evento x
                    WHERE x.caso_id = p_caso AND x.id > i.id
                      AND x.tipo IN ('disposicion_encuesta', 'caso_liberado', 'caso_asignado'))
$$;

-- Los otros teléfonos discables del caso, en el orden de telefonos_discables: todos menos el de la llamada que terminó
-- (los secundarios y, si fue a un secundario, también el principal). Ninguno si el caso está cerrado o ya llegó al tope
-- de intentos: la llamada nueva cuenta para el tope.
CREATE FUNCTION invoke.otros_telefonos(p_caso bigint, p_llamada uuid)
RETURNS TABLE (telefono_id bigint, numero text, principal boolean)
LANGUAGE sql STABLE AS $$
  SELECT t.id, t.numero, t.principal
  FROM invoke.telefonos_discables(p_caso) d
  JOIN invoke.telefono t ON t.id = d.telefono_id
  JOIN invoke.caso_estado ce ON ce.caso_id = p_caso
  JOIN invoke.estudio est ON est.id = ce.estudio_id
  WHERE ce.estado <> 'cerrado' AND ce.intentos < est.tope_intentos_caso
    AND t.id IS DISTINCT FROM (SELECT (o.datos ->> 'telefono_id')::bigint FROM invoke.evento o
                               WHERE o.llamada_id = p_llamada AND o.tipo = 'llamada_originada' ORDER BY o.id LIMIT 1)
  ORDER BY d.puesto
$$;

-- ═════════════════════════════ H. «Agregar teléfono» desde el puesto (R105.5, DI-263) ═════════════════════════════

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

-- ═════════════════════════════ I. Accesos ═════════════════════════════

GRANT EXECUTE ON FUNCTION invoke.telefonos_discables(bigint, boolean) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.agregar_telefono_del_puesto(bigint, bigint, text, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.siguiente_eslabon(bigint, uuid, boolean) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.eslabon_abierto(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.entrevista_abierta(bigint, bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.otros_telefonos(bigint, uuid) TO invoke_app;
