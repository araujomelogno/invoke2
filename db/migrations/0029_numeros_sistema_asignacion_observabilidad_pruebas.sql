-- 0029: C54 a C59 de
-- specs/INVOKE 2 — C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md
--
--   * C56: `invoke.consecuencias_quitar_encuestadores` (lo que pasa si se guarda la lista sin esos
--     encuestadores) y `asignar_caso` rechaza a un encuestador que ya no está asignado al estudio.
--   * C54: `invoke.mis_numeros` y `invoke.mis_llamadas`, lo del propio participante.
--   * C55: `invoke.detalle_llamadas_sistema`, solo para administración; `invoke.descarga.estudio_id`
--     admite nulo para los pedidos de todo el sistema.
--   * C59: `invoke.link_prueba` y `invoke.entrevista_prueba`, aparte de los hechos del estudio.
--   * C57: `invoke.latido_servicio`, `invoke.calidad_tronco`, `invoke.salud_sistema` y
--     `invoke.observabilidad`.

-- ═══════════════════════════ C56 ═══════════════════════════

-- Quién no necesita estar asignado a un estudio para trabajar en él: el supervisor y el
-- administrador (su sesión es la de escucha, o una de prueba), y un participante que no es un
-- usuario (ADR-007: un agente no se asigna desde la administración).
CREATE FUNCTION invoke.participante_habilitado(p_participante bigint, p_estudio bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT CASE
    WHEN p.usuario_uid IS NULL THEN true
    WHEN u.roles && ARRAY['supervisor', 'administrador'] THEN true
    ELSE EXISTS (SELECT 1 FROM invoke.estudio_usuario eu WHERE eu.estudio_id = p_estudio AND eu.usuario_uid = p.usuario_uid)
  END
  FROM invoke.participante p LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid
  WHERE p.id = p_participante
$$;
ALTER FUNCTION invoke.participante_habilitado(bigint, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R56.3: lo que pasaría al quitar a estos usuarios del estudio. Los que no están asignados no
-- cuentan. En sesión: los que trabajan en el estudio ahora y no están exentos (los saca R56.4);
-- reservas: las mismas que libera `liberar_reservas` (0023) cuando se borra la asignación.
CREATE FUNCTION invoke.consecuencias_quitar_encuestadores(p_estudio bigint, p_uids text[]) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  WITH q AS (
    SELECT u.uid, u.nombre, p.id AS pid,
           NOT (u.roles && ARRAY['supervisor', 'administrador']) AS sale,
           pe.estudio_id = p_estudio AND pe.estado <> 'desconectado' AS en_sesion,
           pe.estado IN ('en_llamada', 'clasificando') AS en_llamada
    FROM invoke.estudio_usuario eu
    JOIN invoke.usuario u ON u.uid = eu.usuario_uid
    LEFT JOIN invoke.participante p ON p.usuario_uid = u.uid
    LEFT JOIN invoke.participante_estado pe ON pe.participante_id = p.id
    WHERE eu.estudio_id = p_estudio AND eu.usuario_uid = ANY (p_uids)
  ), r AS (
    SELECT q.uid, count(ce.caso_id)::int AS reservas
    FROM q LEFT JOIN invoke.caso_estado ce ON ce.reservado_para = q.pid AND ce.estudio_id = p_estudio
    GROUP BY q.uid
  )
  SELECT jsonb_build_object(
    'quitados', COALESCE(jsonb_agg(jsonb_build_object(
                  'uid', q.uid, 'nombre', q.nombre,
                  'en_sesion', COALESCE(q.sale AND q.en_sesion, false),
                  'en_llamada', COALESCE(q.sale AND q.en_sesion AND q.en_llamada, false),
                  'reservas', r.reservas) ORDER BY q.nombre), '[]'::jsonb),
    'en_sesion', count(*) FILTER (WHERE q.sale AND q.en_sesion),
    'reservas', COALESCE(sum(r.reservas), 0))
  FROM q JOIN r ON r.uid = q.uid
$$;
ALTER FUNCTION invoke.consecuencias_quitar_encuestadores(bigint, text[]) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R56.4: igual que 0026, más una condición: el participante tiene que estar asignado al estudio.
CREATE OR REPLACE FUNCTION invoke.asignar_caso(p_participante bigint, p_estudio bigint)
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
  est      invoke.estudio;
  pe       invoke.participante_estado;
  v_ahora  timestamptz;
  v_caso   bigint;
  v_paso   integer;
  v_llenas jsonb;
  v_pedido record;
BEGIN
  SELECT * INTO est FROM invoke.estudio WHERE id = p_estudio;
  IF est.estado <> 'activo' THEN
    RAISE EXCEPTION 'el estudio % no está activo', est.codigo;
  END IF;
  SELECT * INTO pe FROM invoke.participante_estado WHERE participante_id = p_participante;
  IF pe.estudio_id IS DISTINCT FROM p_estudio OR pe.estado = 'desconectado' THEN
    RAISE EXCEPTION 'el participante % no tiene sesión en el estudio', p_participante;
  END IF;
  IF NOT invoke.participante_habilitado(p_participante, p_estudio) THEN
    RAISE EXCEPTION 'el participante % no está asignado al estudio %', p_participante, est.codigo;
  END IF;

  SELECT ce.caso_id, ce.estudio_id INTO v_caso, v_paso FROM invoke.caso_estado ce WHERE ce.asignado_a = p_participante;
  IF FOUND THEN
    IF v_paso <> p_estudio THEN
      RAISE EXCEPTION 'tenés el caso % sin clasificar en otro estudio: clasificalo antes de pedir uno nuevo', v_caso;
    END IF;
    RETURN v_caso;
  END IF;

  PERFORM invoke.vencer_reservas(p_estudio);
  v_ahora := clock_timestamp();

  IF invoke.estudio_completo(p_estudio) THEN RETURN NULL; END IF;

  v_llenas := invoke.cuotas_pool_llenas(p_estudio);

  SELECT ce.caso_id,
         CASE WHEN ce.reservado_para IS NOT NULL
              THEN CASE WHEN COALESCE(ce.reserva_clase, 'soft') = 'hard' THEN 0 ELSE 3 END
                   + CASE WHEN ce.agenda_desde <= v_ahora AND ce.agenda_hasta >= v_ahora THEN 1 ELSE 2 END
              ELSE CASE WHEN COALESCE(ce.agenda_clase, 'soft') = 'hard' THEN 3 ELSE 6 END END
    INTO v_caso, v_paso
  FROM invoke.caso_estado ce
  JOIN invoke.guia g ON g.id = ce.guia_id AND g.activa
  WHERE ce.estudio_id = p_estudio AND ce.activo AND ce.asignado_a IS NULL
    AND ((ce.reservado_para = p_participante AND ce.reserva_hasta > v_ahora
          AND ce.estado IN ('pendiente', 'agendado')
          AND (ce.agenda_desde IS NULL OR ce.agenda_desde <= v_ahora)
          AND (ce.reserva_origen = 'supervisor' OR ce.disponible_desde <= v_ahora))
      OR (NOT est.ignorar_agendados AND ce.reservado_para IS NULL AND ce.estado = 'agendado'
          AND ce.agenda_desde <= v_ahora AND ce.agenda_hasta >= v_ahora
          AND ce.disponible_desde <= v_ahora))
    AND NOT invoke.caso_excluido_por_cuota(ce.caso_id, v_llenas)
  ORDER BY 2, ce.agenda_desde NULLS LAST, ce.caso_id
  LIMIT 1
  FOR UPDATE OF ce SKIP LOCKED;
  IF v_caso IS NOT NULL THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, datos)
    VALUES ('caso_asignado', p_estudio, v_caso, p_participante,
            jsonb_build_object('paso', v_paso, 'modo', est.modo_discado,
                               'clase', CASE WHEN v_paso <= 3 THEN 'hard' ELSE 'soft' END)
            || CASE WHEN v_paso IN (1, 2, 4, 5) THEN '{"reserva": true}'::jsonb ELSE '{}'::jsonb END);
    RETURN v_caso;
  END IF;

  SELECT * INTO v_pedido FROM invoke.pedir_al_pool(p_estudio, v_ahora,
                                                   p_solo_abandonadas => est.modo_discado IN ('power', 'predictivo'));
  IF v_pedido.caso_id IS NULL THEN RETURN NULL; END IF;

  INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, datos)
  VALUES ('caso_asignado', p_estudio, v_pedido.caso_id, p_participante,
          jsonb_build_object('paso', 7, 'modo', est.modo_discado,
                             'poblacion', CASE WHEN v_pedido.fresco THEN 'fresco' ELSE 'reintento' END,
                             'sorteo', CASE WHEN v_pedido.sorteo_fresco THEN 'fresco' ELSE 'reintento' END));
  RETURN v_pedido.caso_id;
END $$;
ALTER FUNCTION invoke.asignar_caso(bigint, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

GRANT EXECUTE ON FUNCTION invoke.participante_habilitado(bigint, bigint),
  invoke.consecuencias_quitar_encuestadores(bigint, text[]) TO invoke_app;
