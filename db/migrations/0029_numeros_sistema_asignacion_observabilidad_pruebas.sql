-- 0029: C54 a C59 de
-- specs/INVOKE 2 — C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md
--
--   * C56: `invoke.consecuencias_quitar_encuestadores` (lo que pasa si se guarda la lista sin esos
--     encuestadores) y `asignar_caso` rechaza a un encuestador que ya no está asignado al estudio.
--   * C54: `invoke.mis_numeros` y `invoke.mis_llamadas`, lo del propio participante.
--   * C55: `invoke.detalle_llamadas_sistema`, solo para administración; `invoke.descarga.estudio_id`
--     admite nulo para los pedidos de todo el sistema.
--   * C59: `invoke.link_prueba` y `invoke.entrevista_prueba`, aparte de los hechos del estudio.
--   * C57: `invoke.latido_servicio` y `invoke.latir_servicio`, `invoke.salud_sistema`,
--     `invoke.calidad_tronco`, `invoke.medicion_base`, `invoke.estado_base` y `invoke.medir_base`.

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

-- ═══════════════════════════ C54 ═══════════════════════════

-- Los estudios en los que el participante trabajó (sesión o llamada) entre dos días de campo, cada
-- estudio en su zona horaria. Con p_estudio, solo ese.
CREATE FUNCTION invoke.mis_estudios(p_participante bigint, p_desde date, p_hasta date, p_estudio bigint)
RETURNS TABLE (estudio_id bigint, t0 timestamptz, t1 timestamptz)
LANGUAGE sql STABLE AS $$
  SELECT e.id, (p_desde::timestamp AT TIME ZONE e.zona_horaria), ((p_hasta + 1)::timestamp AT TIME ZONE e.zona_horaria)
  FROM invoke.estudio e
  WHERE (p_estudio IS NULL OR e.id = p_estudio)
    AND (EXISTS (SELECT 1 FROM invoke.sesion s
                 WHERE s.participante_id = p_participante AND s.estudio_id = e.id
                   AND s.fin > (p_desde::timestamp AT TIME ZONE e.zona_horaria)
                   AND s.inicio < ((p_hasta + 1)::timestamp AT TIME ZONE e.zona_horaria))
      OR EXISTS (SELECT 1 FROM invoke.llamada l
                 WHERE l.participante_id = p_participante AND l.estudio_id = e.id
                   AND l.originada_en >= (p_desde::timestamp AT TIME ZONE e.zona_horaria)
                   AND l.originada_en < ((p_hasta + 1)::timestamp AT TIME ZONE e.zona_horaria)))
$$;

-- R54.3: la fila de cada estudio sale de `invoke.productividad`, la misma función que el tablero y
-- «Productividad», filtrada por el participante.
CREATE FUNCTION invoke.mis_numeros(p_participante bigint, p_desde date, p_hasta date, p_estudio bigint)
RETURNS TABLE (estudio_id bigint, codigo text, nombre text, zona_horaria text, completas integer,
               horas_sesion numeric, horas_en_llamada numeric)
LANGUAGE sql STABLE AS $$
  SELECT e.id, e.codigo, e.nombre, e.zona_horaria, p.completas, p.horas_sesion, p.horas_en_llamada
  FROM invoke.mis_estudios(p_participante, p_desde, p_hasta, p_estudio) m
  JOIN invoke.estudio e ON e.id = m.estudio_id
  CROSS JOIN LATERAL invoke.productividad(m.estudio_id, m.t0, m.t1) p
  WHERE p.participante_id = p_participante
  ORDER BY e.nombre, e.id
$$;

-- R54.4: las llamadas del participante, del detalle de C32 de cada estudio (mismas etiquetas, de la
-- versión del diccionario que fijó el estudio).
CREATE FUNCTION invoke.mis_llamadas(p_participante bigint, p_desde date, p_hasta date, p_estudio bigint)
RETURNS TABLE (estudio_id bigint, version_diccionario integer, tipo text, disp_tel smallint, disp_tel_etiqueta text,
               disp_tel_automatica boolean, disp_enc smallint, disp_enc_etiqueta text)
LANGUAGE sql STABLE AS $$
  SELECT e.id, e.version_diccionario, d.tipo, d.disp_tel, d.disp_tel_etiqueta, d.disp_tel_automatica,
         d.disp_enc, d.disp_enc_etiqueta
  FROM invoke.mis_estudios(p_participante, p_desde, p_hasta, p_estudio) m
  JOIN invoke.estudio e ON e.id = m.estudio_id
  JOIN invoke.participante pa ON pa.id = p_participante
  CROSS JOIN LATERAL invoke.detalle_llamadas(m.estudio_id,
      jsonb_build_object('desde', p_desde, 'hasta', p_hasta)) d
  WHERE d.encuestador_uid IS NOT DISTINCT FROM pa.usuario_uid
$$;

GRANT EXECUTE ON FUNCTION invoke.mis_estudios(bigint, date, date, bigint), invoke.mis_numeros(bigint, date, date, bigint),
  invoke.mis_llamadas(bigint, date, date, bigint) TO invoke_app;

-- ═══════════════════════════ C55 ═══════════════════════════

CREATE FUNCTION invoke.es_administrador(p_uid text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM invoke.usuario u WHERE u.uid = p_uid AND u.activo AND 'administrador' = ANY (u.roles))
$$;

-- R55.3: todas las llamadas de todos los estudios, encuestas y administrativas, con las columnas de
-- `invoke.detalle_llamadas`. Cada fila sale del detalle de su estudio (C32), así que es la misma
-- columna por columna; solo cambian la fecha y la hora, que van en una sola zona para todo el
-- archivo (`zona` en el filtro; la del sistema). Desde y hasta son días de esa zona.
-- Filtro: los de C32 más `estudios` (ids; vacío = todos) y `tipos` (encuesta, administrativa;
-- vacío = las dos). Solo administración: la base lo mira antes de devolver nada (regla 3).
CREATE FUNCTION invoke.detalle_llamadas_sistema(p_uid text, p_filtro jsonb)
RETURNS TABLE (llamada_id uuid, originada_en timestamptz, fecha date, hora time, estudio text, caso_id bigint,
               identificador text, muestra text, encuestador text, encuestador_uid text, modo text, disparo text,
               tipo text, numero text, atendida boolean, conectada boolean, segundos_total integer,
               segundos_conectada integer, amd text, causa_fin text, disp_tel smallint, disp_tel_etiqueta text,
               disp_tel_automatica boolean, disp_enc smallint, disp_enc_etiqueta text, motivo text)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_zona  text := COALESCE(nullif(p_filtro ->> 'zona', ''), 'America/Montevideo');
  v_desde date;
  v_hasta date;
  v_ancho jsonb;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración descarga el detalle de llamadas de todo el sistema';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = v_zona) THEN
    RAISE EXCEPTION 'zona horaria desconocida: %', v_zona;
  END IF;
  BEGIN
    v_desde := (p_filtro ->> 'desde')::date;
    v_hasta := (p_filtro ->> 'hasta')::date;
  EXCEPTION WHEN others THEN
    RAISE EXCEPTION 'las fechas del pedido no son válidas';
  END;
  IF v_desde IS NULL OR v_hasta IS NULL THEN
    RAISE EXCEPTION 'el rango de fechas es obligatorio';
  END IF;
  IF v_hasta < v_desde THEN
    RAISE EXCEPTION 'la fecha final es anterior a la inicial';
  END IF;
  -- Cada estudio cuenta sus días en su zona: se le pide un día más de cada lado y se recorta acá.
  v_ancho := p_filtro || jsonb_build_object('desde', v_desde - 1, 'hasta', v_hasta + 1);
  RETURN QUERY
  SELECT d.llamada_id, d.originada_en,
         (d.originada_en AT TIME ZONE v_zona)::date,
         date_trunc('second', (d.originada_en AT TIME ZONE v_zona))::time,
         d.estudio, d.caso_id, d.identificador, d.muestra, d.encuestador, d.encuestador_uid, d.modo, d.disparo,
         d.tipo, d.numero, d.atendida, d.conectada, d.segundos_total, d.segundos_conectada, d.amd, d.causa_fin,
         d.disp_tel, d.disp_tel_etiqueta, d.disp_tel_automatica, d.disp_enc, d.disp_enc_etiqueta, d.motivo
  FROM invoke.estudio e
  CROSS JOIN LATERAL invoke.detalle_llamadas(e.id, v_ancho) d
  WHERE (jsonb_array_length(COALESCE(p_filtro -> 'estudios', '[]')) = 0
         OR e.id IN (SELECT jsonb_array_elements_text(p_filtro -> 'estudios')::bigint))
    AND (jsonb_array_length(COALESCE(p_filtro -> 'tipos', '[]')) = 0
         OR d.tipo IN (SELECT jsonb_array_elements_text(p_filtro -> 'tipos')))
    AND d.originada_en >= (v_desde::timestamp AT TIME ZONE v_zona)
    AND d.originada_en <  ((v_hasta + 1)::timestamp AT TIME ZONE v_zona)
  ORDER BY d.originada_en, d.llamada_id;
END $$;

-- R55.4: un pedido de todo el sistema no es de un estudio.
ALTER TABLE invoke.descarga ALTER COLUMN estudio_id DROP NOT NULL;
ALTER TABLE invoke.descarga ADD CONSTRAINT descarga_estudio_check
  CHECK (estudio_id IS NOT NULL OR tipo = 'detalle_llamadas');

CREATE FUNCTION invoke.pedir_detalle_sistema(p_uid text, p_filtro jsonb, p_bytes bigint) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_filas integer;
  v_id    bigint;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración descarga el detalle de llamadas de todo el sistema';
  END IF;
  SELECT count(*) INTO v_filas FROM invoke.detalle_llamadas_sistema(p_uid, p_filtro);
  IF v_filas = 0 THEN
    RAISE EXCEPTION 'el pedido no tiene llamadas: no hay nada que descargar';
  END IF;
  INSERT INTO invoke.descarga (estudio_id, pedido_por, filtro, formato, grabaciones, bytes_estimados, tipo)
  VALUES (NULL, p_uid, p_filtro, 'invoke', v_filas, COALESCE(p_bytes, 0), 'detalle_llamadas')
  RETURNING id INTO v_id;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('descarga_pedida', NULL, p_uid,
          jsonb_build_object('descarga_id', v_id, 'tipo', 'detalle_llamadas', 'alcance', 'sistema', 'filtro', p_filtro,
                             'formato', 'invoke', 'llamadas', v_filas, 'bytes_estimados', p_bytes));
  RETURN v_id;
END $$;

-- R55.5: la descarga directa también queda, con estudio nulo.
CREATE FUNCTION invoke.registrar_detalle_sistema(p_uid text, p_filtro jsonb, p_filas integer) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración descarga el detalle de llamadas de todo el sistema';
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('detalle_llamadas_descargado', NULL, p_uid,
          jsonb_build_object('alcance', 'sistema', 'filtro', p_filtro, 'formato', 'invoke', 'llamadas', p_filas));
END $$;

-- El enlace de un pedido de todo el sistema, solo para la administración. Lo demás, igual que en la 0027.
CREATE OR REPLACE FUNCTION invoke.enlace_descarga(p_id bigint, p_uid text, p_parte integer) RETURNS timestamptz
LANGUAGE plpgsql AS $$
DECLARE
  d invoke.descarga;
BEGIN
  SELECT * INTO d FROM invoke.descarga WHERE id = p_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'pedido de descarga inexistente: %', p_id;
  END IF;
  IF d.pedido_por <> p_uid THEN
    RAISE EXCEPTION 'el enlace es para quien pidió la descarga';
  END IF;
  IF d.tipo = 'grabaciones' AND NOT invoke.puede_descargar(p_uid, d.estudio_id) THEN
    RAISE EXCEPTION 'solo la supervisión y la administración descargan grabaciones';
  END IF;
  IF d.tipo = 'detalle_llamadas' AND d.estudio_id IS NULL AND NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración descarga el detalle de llamadas de todo el sistema';
  END IF;
  IF d.tipo = 'detalle_llamadas' AND d.estudio_id IS NOT NULL AND NOT invoke.puede_descargar_detalle(p_uid, d.estudio_id) THEN
    RAISE EXCEPTION 'solo la supervisión, la administración y la investigación descargan el detalle de llamadas';
  END IF;
  IF d.estado <> 'lista' THEN
    RAISE EXCEPTION 'el pedido todavía no está listo';
  END IF;
  IF d.vence_en <= clock_timestamp() THEN
    RAISE EXCEPTION 'vencido, pedilo de nuevo';
  END IF;
  IF p_parte < 1 OR p_parte > jsonb_array_length(d.partes) THEN
    RAISE EXCEPTION 'el pedido no tiene la parte %', p_parte;
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('descarga_enlace', d.estudio_id, p_uid,
          jsonb_build_object('descarga_id', p_id, 'parte', p_parte, 'objeto', d.partes -> (p_parte - 1) ->> 'objeto',
                             'vence_en', d.vence_en));
  RETURN d.vence_en;
END $$;

ALTER FUNCTION invoke.es_administrador(text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.pedir_detalle_sistema(text, jsonb, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.registrar_detalle_sistema(text, jsonb, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.enlace_descarga(bigint, text, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;
GRANT EXECUTE ON FUNCTION invoke.es_administrador(text), invoke.detalle_llamadas_sistema(text, jsonb),
  invoke.pedir_detalle_sistema(text, jsonb, bigint), invoke.registrar_detalle_sistema(text, jsonb, integer) TO invoke_app;

-- ═══════════════════════════ C59 ═══════════════════════════

-- R59.2: el link de prueba. Una foto del borrador (definición, revisión y fecha) que cualquiera con el
-- token recorre sin usuario. El token no se guarda: solo su SHA-256. No es parte del modelo de casos:
-- sus entrevistas no son casos, no tienen eventos ni respuestas, y ningún reporte las lee.
CREATE TABLE invoke.link_prueba (
  id               bigserial PRIMARY KEY,
  estudio_id       bigint      NOT NULL REFERENCES invoke.estudio,
  cuestionario_id  bigint      REFERENCES invoke.cuestionario ON DELETE SET NULL,
  version          integer     NOT NULL,
  nombre           text        NOT NULL CHECK (btrim(nombre) <> '' AND length(nombre) <= 120),
  token_hash       bytea       NOT NULL UNIQUE CHECK (length(token_hash) = 32),
  definicion       jsonb       NOT NULL CHECK (jsonb_typeof(definicion) = 'object'),
  revision         integer     NOT NULL,
  borrador_en      timestamptz NOT NULL,
  -- Las propiedades de guía fijadas por quien creó el link (no se muestran al entrar) y, del
  -- catálogo, lo que la página necesita de las propiedades que el cuestionario usa: la página
  -- pública no lee el catálogo.
  guia_fija        jsonb       NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(guia_fija) = 'object'),
  guia_catalogo    jsonb       NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(guia_catalogo) = 'array'),
  vence_en         timestamptz NOT NULL,
  tope             integer     NOT NULL DEFAULT 200 CHECK (tope BETWEEN 1 AND 1000),
  creado_por       text        NOT NULL REFERENCES invoke.usuario,
  creado_en        timestamptz NOT NULL DEFAULT now(),
  duplicado_de     bigint      REFERENCES invoke.link_prueba ON DELETE SET NULL,
  revocado_en      timestamptz,
  revocado_por     text        REFERENCES invoke.usuario,
  CHECK (vence_en > creado_en AND vence_en <= creado_en + interval '90 days'),
  CHECK ((revocado_en IS NULL) = (revocado_por IS NULL))
);
CREATE INDEX ON invoke.link_prueba (estudio_id, creado_en DESC);
COMMENT ON TABLE invoke.link_prueba IS
  'C59: link de prueba del cuestionario. Una foto del borrador; el token solo como SHA-256. No es un hecho del estudio.';

-- R59.2: cada vez que alguien entra por el link. `recorrido` es la pila de pantallas (para «Atrás»).
CREATE TABLE invoke.entrevista_prueba (
  id            bigserial PRIMARY KEY,
  link_id       bigint      NOT NULL REFERENCES invoke.link_prueba ON DELETE CASCADE,
  clave         uuid        NOT NULL UNIQUE DEFAULT gen_random_uuid(),
  semilla       integer     NOT NULL CHECK (semilla >= 0),
  rama          text,
  guia          jsonb       NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(guia) = 'object'),
  respuestas    jsonb       NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(respuestas) = 'object'),
  estado        text        NOT NULL DEFAULT 'en_curso' CHECK (estado IN ('en_curso', 'completa', 'abandonada')),
  pantalla      text,
  recorrido     jsonb       NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(recorrido) = 'array'),
  fin           integer,
  iniciada_en   timestamptz NOT NULL DEFAULT now(),
  actividad_en  timestamptz NOT NULL DEFAULT now(),
  terminada_en  timestamptz,
  CHECK ((estado = 'completa') = (fin IS NOT NULL))
);
CREATE INDEX ON invoke.entrevista_prueba (link_id, iniciada_en);
COMMENT ON TABLE invoke.entrevista_prueba IS
  'C59: una entrevista por el link de prueba. No es un caso: no tiene eventos ni respuestas del estudio. Se puede borrar.';

-- R59.4: por qué un token no sirve, o NULL si sirve. Sin tope: el tope solo frena entrevistas nuevas.
CREATE FUNCTION invoke.problema_link_prueba(l invoke.link_prueba) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN l.id IS NULL THEN 'invalido'
              WHEN l.revocado_en IS NOT NULL THEN 'revocado'
              WHEN l.vence_en <= clock_timestamp() THEN 'vencido' END
$$;

-- R59.5: una entrevista en curso sin actividad por 24 horas pasa a abandonada. Se aplica al leer.
CREATE FUNCTION invoke.abandonar_entrevistas_prueba(p_link bigint) RETURNS integer
LANGUAGE sql AS $$
  WITH x AS (UPDATE invoke.entrevista_prueba SET estado = 'abandonada'
             WHERE link_id = p_link AND estado = 'en_curso' AND actividad_en < clock_timestamp() - interval '24 hours'
             RETURNING 1)
  SELECT count(*)::int FROM x
$$;

-- R59.4 (regla 3): crear una entrevista hace cumplir vencimiento, revocación y tope en la misma
-- transacción. El tope cuenta las entrevistas creadas (en curso, completas y abandonadas), no solo las
-- completas. La aplicación no inserta entrevistas de otra forma: no tiene INSERT sobre la tabla.
CREATE FUNCTION invoke.crear_entrevista_prueba(p_token_hash bytea, p_guia jsonb, p_semilla integer, p_rama text)
RETURNS invoke.entrevista_prueba LANGUAGE plpgsql AS $$
DECLARE
  l invoke.link_prueba;
  n integer;
  e invoke.entrevista_prueba;
BEGIN
  SELECT * INTO l FROM invoke.link_prueba WHERE token_hash = p_token_hash FOR UPDATE;
  IF invoke.problema_link_prueba(l) IS NOT NULL THEN
    RAISE EXCEPTION 'link de prueba %', invoke.problema_link_prueba(l);
  END IF;
  SELECT count(*) INTO n FROM invoke.entrevista_prueba WHERE link_id = l.id;
  IF n >= l.tope THEN
    RAISE EXCEPTION 'link de prueba tope';
  END IF;
  INSERT INTO invoke.entrevista_prueba (link_id, semilla, rama, guia)
  VALUES (l.id, p_semilla, p_rama, COALESCE(p_guia, '{}')) RETURNING * INTO e;
  RETURN e;
END $$;

-- R59.4: con el link vencido o revocado, la entrevista ya no cambia de respuestas ni de pantalla.
-- Lo que sí puede pasar siempre: que pase a abandonada.
CREATE FUNCTION invoke.entrevista_prueba_controlar() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  l invoke.link_prueba;
BEGIN
  IF NEW.link_id <> OLD.link_id OR NEW.clave <> OLD.clave OR NEW.semilla <> OLD.semilla OR NEW.guia <> OLD.guia
     OR NEW.iniciada_en <> OLD.iniciada_en THEN
    RAISE EXCEPTION 'una entrevista de prueba no cambia de link, semilla ni guía';
  END IF;
  IF NEW.respuestas IS DISTINCT FROM OLD.respuestas OR NEW.pantalla IS DISTINCT FROM OLD.pantalla
     OR NEW.fin IS DISTINCT FROM OLD.fin THEN
    SELECT * INTO l FROM invoke.link_prueba WHERE id = NEW.link_id;
    IF invoke.problema_link_prueba(l) IS NOT NULL THEN
      RAISE EXCEPTION 'link de prueba %', invoke.problema_link_prueba(l);
    END IF;
    IF OLD.estado <> 'en_curso' THEN
      RAISE EXCEPTION 'la entrevista de prueba ya terminó';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER entrevista_prueba_controlar BEFORE UPDATE ON invoke.entrevista_prueba
  FOR EACH ROW EXECUTE FUNCTION invoke.entrevista_prueba_controlar();

ALTER FUNCTION invoke.crear_entrevista_prueba(bytea, jsonb, integer, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
GRANT SELECT, INSERT, UPDATE ON invoke.link_prueba TO invoke_app;
GRANT USAGE ON SEQUENCE invoke.link_prueba_id_seq TO invoke_app;
GRANT SELECT, UPDATE, DELETE ON invoke.entrevista_prueba TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.problema_link_prueba(invoke.link_prueba), invoke.abandonar_entrevistas_prueba(bigint),
  invoke.crear_entrevista_prueba(bytea, jsonb, integer, text) TO invoke_app;

-- ═══════════════════════════ C57 ═══════════════════════════

-- R57.1: el latido de cada servicio, una fila por instancia que se pisa. No es un hecho (como
-- invoke.latido): es estado operativo y ningún reporte lo lee. Los servicios lo escriben solo por la
-- función; la aplicación solo lee.
CREATE TABLE invoke.latido_servicio (
  servicio   text        NOT NULL CHECK (servicio IN ('ari', 'pacer', 'sala', 'descargas')),
  instancia  text        NOT NULL CHECK (btrim(instancia) <> '' AND length(instancia) <= 200),
  revision   text,
  visto_en   timestamptz NOT NULL DEFAULT clock_timestamp(),
  datos      jsonb       NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(datos) = 'object'),
  PRIMARY KEY (servicio, instancia)
);
COMMENT ON TABLE invoke.latido_servicio IS
  'C57, R57.1: último latido de cada instancia de ari, pacer, sala y descargas. Se pisa; no es un hecho.';

CREATE FUNCTION invoke.latir_servicio(p_servicio text, p_instancia text, p_revision text, p_datos jsonb)
RETURNS void LANGUAGE sql AS $$
  INSERT INTO invoke.latido_servicio (servicio, instancia, revision, visto_en, datos)
  VALUES (p_servicio, p_instancia, p_revision, clock_timestamp(), COALESCE(p_datos, '{}'))
  ON CONFLICT (servicio, instancia) DO UPDATE
    SET revision = EXCLUDED.revision, visto_en = EXCLUDED.visto_en, datos = EXCLUDED.datos;
  -- Las instancias que Cloud Run apagó no quedan para siempre: a la semana se borran.
  DELETE FROM invoke.latido_servicio WHERE servicio = p_servicio AND visto_en < clock_timestamp() - interval '7 days';
$$;

-- R57.2: ok si ari, pacer y sala latieron hace menos de 3 minutos (cada uno con al menos una
-- instancia) y ari dice que Asterisk está conectado. `descargas` es un trabajo que corre a pedido: no
-- late cuando no hay pedidos, así que no cuenta para la salud.
CREATE FUNCTION invoke.salud_sistema() RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT (SELECT count(DISTINCT servicio) FROM invoke.latido_servicio
           WHERE servicio IN ('ari', 'pacer', 'sala') AND visto_en > clock_timestamp() - interval '3 minutes') = 3
     AND EXISTS (SELECT 1 FROM invoke.latido_servicio
                  WHERE servicio = 'ari' AND visto_en > clock_timestamp() - interval '3 minutes'
                    AND (datos ->> 'asterisk')::boolean)
$$;

-- R57.5: el resumen de la calidad del tramo PBX ↔ proveedor de cada llamada, de las estadísticas
-- RTCP que Asterisk expone por ARI. Lo guarda ari al terminar la llamada. Es una medición, como
-- calidad_red: no se modifica. Un campo que Asterisk no devolvió queda nulo («sin dato», no 0).
CREATE TABLE invoke.calidad_tronco (
  llamada_id      uuid PRIMARY KEY,
  muestras        integer      NOT NULL CHECK (muestras >= 0),
  rx_jitter_ms    numeric(8,2) CHECK (rx_jitter_ms >= 0),
  rx_perdida_pct  numeric(5,2) CHECK (rx_perdida_pct BETWEEN 0 AND 100),
  rtt_ms          numeric(8,2) CHECK (rtt_ms >= 0),
  tx_jitter_ms    numeric(8,2) CHECK (tx_jitter_ms >= 0),
  tx_perdida_pct  numeric(5,2) CHECK (tx_perdida_pct BETWEEN 0 AND 100),
  tomada_en       timestamptz  NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX calidad_tronco_tomada_idx ON invoke.calidad_tronco (tomada_en);
CREATE TRIGGER calidad_tronco_inmutable BEFORE UPDATE OR DELETE ON invoke.calidad_tronco
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();

-- R57.7: el tamaño de la base, una vez por día (lo pide el pacer en cada ciclo; repetir no hace nada).
CREATE TABLE invoke.medicion_base (
  dia      date        PRIMARY KEY,
  tamano   bigint      NOT NULL,
  tablas   jsonb       NOT NULL DEFAULT '[]',
  medida_en timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- R57.4 (bloque Base) y R57.8: tamaño, las 10 tablas más grandes, conexiones por servicio (por su
-- application_name) contra el máximo, y las consultas de más de 30 s. SECURITY DEFINER para ver las
-- sesiones de todos los servicios (P-C57c): devuelve cuentas y nombres, nunca el texto de una consulta.
CREATE FUNCTION invoke.estado_base() RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object(
    'tamano', pg_database_size(current_database()),
    'tablas', (SELECT COALESCE(jsonb_agg(t ORDER BY t.bytes DESC), '[]') FROM (
                 SELECT c.relname AS tabla, pg_total_relation_size(c.oid) AS bytes
                 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                 WHERE n.nspname IN ('invoke', 'asterisk') AND c.relkind IN ('r', 'p')
                 ORDER BY pg_total_relation_size(c.oid) DESC LIMIT 10) t),
    'conexiones', (SELECT COALESCE(jsonb_agg(x ORDER BY x.servicio), '[]') FROM (
                 SELECT COALESCE(NULLIF(application_name, ''), '(sin nombre)') AS servicio, count(*)::int AS n
                 FROM pg_stat_activity WHERE datname = current_database() AND backend_type = 'client backend'
                 GROUP BY 1) x),
    'maximo', current_setting('max_connections')::int,
    'largas', (SELECT COALESCE(jsonb_agg(l ORDER BY l.desde), '[]') FROM (
                 SELECT COALESCE(NULLIF(application_name, ''), '(sin nombre)') AS servicio, query_start AS desde,
                        round(EXTRACT(epoch FROM clock_timestamp() - query_start))::int AS segundos
                 FROM pg_stat_activity
                 WHERE datname = current_database() AND state = 'active' AND backend_type = 'client backend'
                   AND pid <> pg_backend_pid() AND query_start < clock_timestamp() - interval '30 seconds') l))
$$;

CREATE FUNCTION invoke.medir_base() RETURNS void
LANGUAGE sql AS $$
  INSERT INTO invoke.medicion_base (dia, tamano, tablas)
  SELECT (clock_timestamp() AT TIME ZONE 'UTC')::date, (b ->> 'tamano')::bigint, b -> 'tablas'
  FROM invoke.estado_base() b
  ON CONFLICT (dia) DO NOTHING;
$$;

ALTER FUNCTION invoke.latir_servicio(text, text, text, jsonb) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.estado_base() SECURITY DEFINER SET search_path = invoke, pg_catalog, pg_temp;
ALTER FUNCTION invoke.medir_base() SECURITY DEFINER SET search_path = invoke, pg_temp;
GRANT SELECT ON invoke.latido_servicio, invoke.medicion_base TO invoke_app;
GRANT SELECT, INSERT ON invoke.calidad_tronco TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.latir_servicio(text, text, text, jsonb), invoke.salud_sistema(),
  invoke.estado_base(), invoke.medir_base() TO invoke_app;
