-- 0013 — Se disca el número normalizado y un teléfono no discable no entra a la muestra
-- (Correcciones del despliegue, segunda tanda, C9).
--
-- Hasta acá el camino de discado usaba `telefono.numero`, el texto tal como vino en la
-- muestra: «598 99 980 5351» salía al trunk con los espacios y pjsip no llegaba a armar
-- el INVITE. La base ya sabía normalizar (`normalizar_telefono`, 0001) y no lo hacía
-- justo donde hacía falta.
--
-- Desde esta migración:
--   * `llamada_originada` lleva `numero_normalizado` además de `numero`. services/ari
--     disca ese campo; `numero` queda para mostrar en pantalla y en reportes. El
--     prefijo internacional lo pone la plantilla INVOKE_TRUNK (PJSIP/+598{numero}@trunk),
--     porque la normalización lo saca.
--   * `telefono_discable` dice si un número normalizado se puede discar. Es la regla del
--     plan de numeración uruguayo: ocho dígitos, que empiezan con 2 (Montevideo), 4
--     (interior) o 9 (móviles). Todo lo demás —vacío, corto, largo, 0800/0900— se rechaza
--     al cargar la muestra, no en el momento de llamar, donde gastaba un intento.

CREATE FUNCTION invoke.telefono_discable(numero_normalizado text) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT AS $$
  SELECT numero_normalizado ~ '^[249][0-9]{7}$'
$$;
-- La aplicación la consulta antes de insertar (para informar por línea) y el CHECK de
-- abajo la evalúa con los privilegios de quien inserta.
GRANT EXECUTE ON FUNCTION invoke.telefono_discable(text) TO invoke_app;

-- NOT VALID: los teléfonos que ya estaban no se revalidan (una base en uso puede tener
-- alguno); todo teléfono nuevo, de una muestra o agregado desde el puesto, sí. Los viejos
-- no discables los saltea telefono_a_discar.
ALTER TABLE invoke.telefono
  ADD CONSTRAINT telefono_discable CHECK (invoke.telefono_discable(numero_normalizado)) NOT VALID;

-- Mismo cuerpo que en 0006, más el filtro: un teléfono viejo no discable no se elige.
CREATE OR REPLACE FUNCTION invoke.telefono_a_discar(p_caso bigint) RETURNS invoke.telefono
LANGUAGE sql STABLE AS $$
  SELECT t.*
  FROM invoke.telefono t
  WHERE t.caso_id = p_caso
    AND invoke.telefono_discable(t.numero_normalizado)
    AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado)
  ORDER BY (SELECT count(*) FROM invoke.evento e
            WHERE e.caso_id = p_caso AND e.tipo = 'llamada_originada'
              AND (e.datos ->> 'telefono_id')::bigint = t.id), t.orden, t.id
  LIMIT 1
$$;

-- Antes de discar a mano: un número que no se puede discar se dice antes de abrir el
-- diálogo de tres opciones. Mismo cuerpo que en 0006 con la primera comprobación nueva.
CREATE OR REPLACE FUNCTION invoke.clasificar_numero(p_estudio bigint, p_numero text, p_caso_actual bigint)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_norm  text := invoke.normalizar_telefono(p_numero);
  v_caso  bigint;
  est     invoke.estudio;
BEGIN
  IF NOT invoke.telefono_discable(v_norm) THEN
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
    -- Caso límite: el "derivado" ya estaba en la muestra. Es el tipo 1, no el 2.
    RETURN jsonb_build_object('situacion', 'en_otro_caso', 'caso_id', v_caso);
  END IF;
  RETURN jsonb_build_object(
    'situacion', 'desconocido',
    'puede_mismo_caso', p_caso_actual IS NOT NULL,
    'puede_derivado', est.fuera_marco_habilitado,
    'motivo_derivado', CASE WHEN NOT est.fuera_marco_habilitado
      THEN 'Este estudio no admite casos fuera de marco: su muestra es cerrada.' END);
END $$;

-- Pacer: igual que en 0010, con numero_normalizado en el evento y en lo que devuelve.
-- Cambia el tipo de retorno, así que se recrea; DROP se lleva el GRANT y el SECURITY
-- DEFINER, que se reponen abajo.
DROP FUNCTION invoke.reservar_casos_pacer(bigint, integer);
CREATE FUNCTION invoke.reservar_casos_pacer(p_estudio bigint, p_cantidad integer)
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
    SELECT * INTO v_pedido FROM invoke.pedir_al_pool(p_estudio, clock_timestamp(), p_excluir_abandonadas => true);
    EXIT WHEN v_pedido.caso_id IS NULL;
    t := invoke.telefono_a_discar(v_pedido.caso_id);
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
GRANT EXECUTE ON FUNCTION invoke.reservar_casos_pacer(bigint, integer) TO invoke_app;
