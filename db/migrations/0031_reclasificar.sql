-- 0031: C60 de specs/INVOKE 2 — C60 a C62 reclasificar, duplicados y el atajo de la sala.md
-- Corregir la disposición de encuesta de un intento, sin tocar la historia.
--
--   * La corrección es un hecho nuevo (R60.1): un `disposicion_encuesta` con `origen: 'reclasificacion'`,
--     de la llamada del intento, con el código nuevo, `desde` (lo que el intento decía), motivo y autor.
--     La base lo valida (R60.2, `invoke.tg_evento_reclasificar`) y lo completa: `posicion` es el id
--     del intento que corrige, `corrige` el evento que reemplaza (el intento o una corrección anterior)
--     y `estudio_cerrado` si el estudio estaba cerrado (R60.4). El participante del hecho es el
--     encuestador del intento: la corrección no es un intento nuevo ni una llamada nueva.
--   * Posición: la disposición vigente del caso deja de ser «la última escrita» y pasa a ser «la del
--     último intento», con la corrección en el lugar del intento que corrige
--     (`invoke.posicion_disp_enc`). Sin correcciones, las dos son la misma: la posición de cualquier
--     otra disposición es su propio id. Así, corregir un intento viejo de un caso que después siguió
--     no le cambia el resultado al caso; corregir el que decidió el caso, sí.
--   * Lo que lee la disposición vigente se redefine con ese orden, sin cambiar nada más: la vista
--     `caso_ultima_disp_enc` (cuotas, casos completos, parciales), `clasificar_casos` (ficha técnica,
--     tasas, exportación), `tablero_calcular` (las completas del día) y `productividad` (el intento
--     cuenta con lo que dice hoy, para el encuestador y a la hora del intento). Ninguna disposición
--     ni fórmula cambia (regla 12): cambia qué disposición tiene el intento.
--   * La proyección (`aplicar_evento_caso`) aplica la corrección solo si es del intento vigente, y
--     `reconstruir_caso_estado` da lo mismo porque mira solo los hechos anteriores a cada uno.
--   * Lecturas: `invoke.buscar_intentos` (R60.3, sobre `detalle_llamadas` de C32),
--     `invoke.consecuencias_reclasificar` (qué le pasa al caso, antes de confirmar),
--     `invoke.estudio_correcciones` (la marca de R60.4) y `invoke.correcciones_resumen` (R60.8).

-- ─────────────────────────── la posición ───────────────────────────

-- Dónde se ordena una disposición de encuesta entre las del caso: una corrección, en el lugar del
-- intento que corrige; cualquier otra, en el suyo.
CREATE FUNCTION invoke.posicion_disp_enc(p_id bigint, p_datos jsonb) RETURNS bigint
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN p_datos ->> 'origen' = 'reclasificacion' THEN (p_datos ->> 'posicion')::bigint ELSE p_id END
$$;

-- Mismas columnas que en la 0006: la vista no cambia de forma, cambia el orden.
CREATE OR REPLACE VIEW invoke.caso_ultima_disp_enc AS
  SELECT DISTINCT ON (caso_id) caso_id, (datos ->> 'codigo')::smallint AS codigo,
         datos ->> 'origen' AS origen, participante_id, ocurrido_en, id AS evento_id
  FROM invoke.evento
  WHERE tipo = 'disposicion_encuesta'
  ORDER BY caso_id, invoke.posicion_disp_enc(id, datos) DESC, id DESC;

-- ─────────────────────────── la validación (R60.2) ───────────────────────────

-- La corrección de un intento. Corre antes que `evento_validar` (los disparadores BEFORE van por
-- nombre), que solo comprueba que pasó por acá.
CREATE FUNCTION invoke.tg_evento_reclasificar() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  o       invoke.evento;
  base    invoke.evento;
  ant     invoke.evento;
  est     invoke.estudio;
  ce      invoke.caso_estado;
  nueva   invoke.disposicion_encuesta;
  v_cod   smallint;
  v_desde smallint;
  v_et    text;
BEGIN
  IF NEW.llamada_id IS NULL THEN
    RAISE EXCEPTION 'una corrección es de un intento: lleva la llamada';
  END IF;
  IF NEW.autor IS NULL OR COALESCE(btrim(NEW.datos ->> 'motivo'), '') = '' THEN
    RAISE EXCEPTION 'la corrección exige un motivo, y queda con el nombre de quien la hizo';
  END IF;
  IF COALESCE(NEW.datos ->> 'codigo', '') !~ '^[0-9]{1,4}$' THEN
    RAISE EXCEPTION 'la corrección lleva el código nuevo';
  END IF;
  v_cod := (NEW.datos ->> 'codigo')::smallint;
  SELECT * INTO o FROM invoke.evento WHERE llamada_id = NEW.llamada_id AND tipo = 'llamada_originada' ORDER BY id LIMIT 1;
  IF NOT FOUND OR o.caso_id IS NULL THEN
    RAISE EXCEPTION 'esa llamada no es un intento de un caso';
  END IF;
  IF NEW.caso_id IS NOT NULL AND NEW.caso_id <> o.caso_id THEN
    RAISE EXCEPTION 'la llamada no es del caso %', NEW.caso_id;
  END IF;
  NEW.caso_id := o.caso_id;
  NEW.estudio_id := o.estudio_id;

  IF NOT EXISTS (SELECT 1 FROM invoke.evento WHERE llamada_id = NEW.llamada_id
                   AND tipo = 'disposicion_telefono' AND (datos ->> 'codigo')::int = 4) THEN
    RAISE EXCEPTION 'solo se corrige un intento con disposición de teléfono 4 (Contesta): sin contacto no hay disposición de encuesta que corregir';
  END IF;
  -- El intento: la disposición que escribió el puesto. Lo vigente: la última corrección, o el intento.
  SELECT * INTO base FROM invoke.evento WHERE llamada_id = NEW.llamada_id AND tipo = 'disposicion_encuesta'
    AND COALESCE(datos ->> 'origen', 'encuestador') <> 'reclasificacion' ORDER BY id DESC LIMIT 1;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'ese intento no tiene disposición de encuesta que corregir';
  END IF;
  SELECT * INTO ant FROM invoke.evento WHERE llamada_id = NEW.llamada_id AND tipo = 'disposicion_encuesta'
  ORDER BY id DESC LIMIT 1;
  v_desde := (ant.datos ->> 'codigo')::smallint;

  SELECT * INTO est FROM invoke.estudio WHERE id = o.estudio_id;
  SELECT etiqueta INTO v_et FROM invoke.disposicion_encuesta
  WHERE version_diccionario = est.version_diccionario AND codigo = v_desde;
  -- Dos supervisores sobre el mismo intento: el segundo corrige lo que vio, no lo que hay.
  IF NEW.datos ? 'desde' AND (NEW.datos ->> 'desde') IS DISTINCT FROM v_desde::text THEN
    RAISE EXCEPTION 'el intento cambió mientras lo corregías: ahora dice «%»', COALESCE(v_et, v_desde::text);
  END IF;
  -- Regla 12: el código existe en la versión del diccionario que fijó el estudio.
  SELECT * INTO nueva FROM invoke.disposicion_encuesta
  WHERE version_diccionario = est.version_diccionario AND codigo = v_cod;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'el código % no está en la versión % del diccionario, la que fijó este estudio', v_cod, est.version_diccionario;
  END IF;
  IF nueva.es_estado_interno OR NOT (nueva.visible_encuestador OR nueva.extendido) THEN
    RAISE EXCEPTION '«%» no sirve para corregir: no lo ve el encuestador ni está habilitado para supervisión', nueva.etiqueta;
  END IF;
  IF nueva.efecto_caso = 'agendar' THEN
    RAISE EXCEPTION 'una corrección no agenda: «%» lleva una ventana que solo se acuerda en la llamada', nueva.etiqueta;
  END IF;
  IF v_cod = v_desde THEN
    RAISE EXCEPTION 'el intento ya dice «%»', nueva.etiqueta;
  END IF;
  -- El caso no se cambia debajo de quien lo está trabajando.
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = o.caso_id FOR UPDATE;
  IF ce.estado IN ('asignado', 'en_llamada') THEN
    RAISE EXCEPTION 'el caso % está en uso%: se corrige cuando lo suelten', o.caso_id,
      COALESCE(' (lo tiene ' || (SELECT nombre FROM invoke.participante WHERE id = ce.asignado_a) || ')', '');
  END IF;

  NEW.participante_id := base.participante_id;
  NEW.datos := NEW.datos || jsonb_build_object(
    'origen', 'reclasificacion', 'codigo', v_cod, 'desde', v_desde, 'motivo', btrim(NEW.datos ->> 'motivo'),
    'posicion', base.id, 'corrige', ant.id, 'estudio_cerrado', est.estado = 'cerrado');
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_reclasificar() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_reclasificar BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'disposicion_encuesta' AND NEW.datos ->> 'origen' = 'reclasificacion')
  EXECUTE FUNCTION invoke.tg_evento_reclasificar();

-- El validador de la 0004, igual salvo el origen nuevo: lo de arriba ya lo validó.
CREATE OR REPLACE FUNCTION invoke.tg_evento_validar() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  ce        invoke.caso_estado;
  v_cod     smallint;
  v_version integer;
  v_origen  text;
  v_disp    record;
BEGIN
  IF NEW.caso_id IS NOT NULL THEN
    SELECT estudio_id INTO v_version FROM invoke.caso WHERE id = NEW.caso_id;
    IF NEW.estudio_id IS NULL THEN
      NEW.estudio_id := v_version;
    ELSIF NEW.estudio_id <> v_version THEN
      RAISE EXCEPTION 'el caso % no pertenece al estudio %', NEW.caso_id, NEW.estudio_id;
    END IF;
    SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = NEW.caso_id FOR UPDATE;
  END IF;

  IF NEW.estudio_id IS NOT NULL THEN
    SELECT version_diccionario INTO v_version FROM invoke.estudio WHERE id = NEW.estudio_id;
  END IF;

  CASE NEW.tipo
  WHEN 'caso_asignado' THEN
    IF NEW.caso_id IS NULL OR NEW.participante_id IS NULL THEN
      RAISE EXCEPTION 'caso_asignado requiere caso y participante';
    END IF;
    IF ce.estado = 'cerrado' THEN
      RAISE EXCEPTION 'el caso % está cerrado', NEW.caso_id;
    END IF;
    IF ce.asignado_a IS NOT NULL AND ce.asignado_a <> NEW.participante_id THEN
      RAISE EXCEPTION 'el caso % ya está asignado a otro participante', NEW.caso_id;
    END IF;

  WHEN 'disposicion_telefono' THEN
    v_cod := (NEW.datos ->> 'codigo')::smallint;
    IF NEW.llamada_id IS NULL OR v_cod IS NULL THEN
      RAISE EXCEPTION 'disposicion_telefono requiere llamada y código';
    END IF;
    SELECT * INTO v_disp FROM invoke.disposicion_telefono
    WHERE version_diccionario = COALESCE(v_version, 1) AND codigo = v_cod;
    IF NOT FOUND OR v_disp.es_estado_interno OR v_disp.estado = 'revision' THEN
      RAISE EXCEPTION 'código de teléfono % no es una disposición de intento', v_cod;
    END IF;
    IF NEW.caso_id IS NULL AND NOT EXISTS (
         SELECT 1 FROM invoke.evento WHERE llamada_id = NEW.llamada_id AND tipo = 'llamada_originada'
           AND datos ->> 'tipo' = 'administrativa') THEN
      RAISE EXCEPTION 'no hay llamadas huérfanas (ADR-008): la disposición necesita un caso';
    END IF;

  WHEN 'disposicion_encuesta' THEN
    v_cod := (NEW.datos ->> 'codigo')::smallint;
    v_origen := COALESCE(NEW.datos ->> 'origen', 'encuestador');
    IF NEW.caso_id IS NULL OR v_cod IS NULL THEN
      RAISE EXCEPTION 'disposicion_encuesta requiere caso y código';
    END IF;
    SELECT * INTO v_disp FROM invoke.disposicion_encuesta
    WHERE version_diccionario = COALESCE(v_version, 1) AND codigo = v_cod;
    IF NOT FOUND OR v_disp.es_estado_interno THEN
      RAISE EXCEPTION 'código de encuesta % no es una disposición', v_cod;
    END IF;
    IF v_origen NOT IN ('encuestador', 'sistema', 'promocion', 'supervisor', 'reclasificacion') THEN
      RAISE EXCEPTION 'origen de disposición desconocido: %', v_origen;
    END IF;
    IF v_disp.comportamiento = 21 AND v_origen IN ('encuestador', 'sistema')
       AND COALESCE(btrim(NEW.datos ->> 'motivo'), '') = '' THEN
      RAISE EXCEPTION 'la disposición % exige un texto de motivo', v_cod;
    END IF;
    IF v_origen = 'promocion' THEN
      -- Decisión 6 del diccionario: una parcial pasa a completa solo si la promueve
      -- un supervisor, con autor, motivo y marca de tiempo.
      IF v_cod <> 3 OR ce.ultima_disp_enc IS DISTINCT FROM 7 THEN
        RAISE EXCEPTION 'solo se promueve una Interrumpida (7) a Completa (3)';
      END IF;
      IF NEW.autor IS NULL OR COALESCE(btrim(NEW.datos ->> 'motivo'), '') = '' THEN
        RAISE EXCEPTION 'la promoción exige autor y motivo';
      END IF;
    ELSIF v_origen = 'supervisor' THEN
      IF NEW.autor IS NULL OR NOT v_disp.extendido THEN
        RAISE EXCEPTION 'un supervisor solo aplica estados extendidos, con autor';
      END IF;
    ELSIF v_origen = 'reclasificacion' THEN
      -- C60 (0031): la corrección de un intento la valida y la completa invoke.tg_evento_reclasificar,
      -- que corre antes que esta (los disparadores BEFORE van por orden alfabético).
      IF NOT (NEW.datos ? 'posicion') THEN
        RAISE EXCEPTION 'una corrección pasa por la validación de la 0031';
      END IF;
    ELSE
      IF ce.estado = 'cerrado' THEN
        RAISE EXCEPTION 'el caso % está cerrado', NEW.caso_id;
      END IF;
      -- Solo 4 "Contesta" habilita una disposición de encuesta.
      IF NEW.llamada_id IS NULL OR NOT EXISTS (
           SELECT 1 FROM invoke.evento WHERE llamada_id = NEW.llamada_id
             AND tipo = 'disposicion_telefono' AND (datos ->> 'codigo')::int = 4) THEN
        RAISE EXCEPTION 'la disposición de encuesta exige que la llamada tenga disposición 4 (Contesta)';
      END IF;
      IF v_cod = 5 AND NOT (NEW.datos ? 'agenda_desde') THEN
        RAISE EXCEPTION 'Agendada exige la ventana de agenda';
      END IF;
    END IF;

  WHEN 'reclasificacion_amd' THEN
    IF NEW.autor IS NULL OR NOT EXISTS (
         SELECT 1 FROM invoke.evento WHERE llamada_id = NEW.llamada_id
           AND tipo = 'disposicion_telefono' AND (datos ->> 'codigo')::int = 31) THEN
      RAISE EXCEPTION 'solo se reclasifica como 32 una llamada con disposición 31, con autor';
    END IF;

  WHEN 'caso_creado' THEN
    IF NEW.caso_id IS NULL OR NEW.autor IS NULL THEN
      RAISE EXCEPTION 'caso_creado requiere caso y autor';
    END IF;

  ELSE NULL;
  END CASE;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── la proyección ───────────────────────────

-- Igual que en 0017 a 0027, se envuelve la función anterior. Una corrección no pasa por la 0004:
-- solo cambia el caso si es del intento vigente, es decir, si ninguna disposición anterior a ella
-- está en una posición más adelante (mirar solo las anteriores hace que la reconstrucción dé lo
-- mismo). Corregir no agenda (lo rechaza la validación); reabrir no reabre un caso que se cerró por
-- otra cosa que una disposición (el tope de intentos sigue valiendo).
ALTER FUNCTION invoke.aplicar_evento_caso(invoke.evento) RENAME TO aplicar_evento_caso_0030;

CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  de invoke.disposicion_encuesta;
  ce invoke.caso_estado;
BEGIN
  IF e.tipo <> 'disposicion_encuesta' OR COALESCE(e.datos ->> 'origen', '') <> 'reclasificacion' THEN
    PERFORM invoke.aplicar_evento_caso_0030(e);
    RETURN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM invoke.evento x
                 WHERE x.caso_id = e.caso_id AND x.tipo = 'disposicion_encuesta' AND x.id < e.id
                   AND invoke.posicion_disp_enc(x.id, x.datos) > (e.datos ->> 'posicion')::bigint) THEN
    SELECT d.* INTO de FROM invoke.estudio est
    JOIN invoke.disposicion_encuesta d ON d.version_diccionario = est.version_diccionario
     AND d.codigo = (e.datos ->> 'codigo')::smallint
    WHERE est.id = e.estudio_id;
    SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = e.caso_id;
    UPDATE invoke.caso_estado SET ultima_disp_enc = de.codigo WHERE caso_id = e.caso_id;
    IF de.efecto_caso = 'cerrar' THEN
      IF ce.estado <> 'cerrado' THEN
        PERFORM invoke.cerrar_caso(e.caso_id, 'disposicion_final', e.ocurrido_en);
      END IF;
      IF de.activa_sustituto THEN PERFORM invoke.activar_siguiente_sustituto(e.caso_id); END IF;
    ELSIF de.efecto_caso = 'reabrir' AND (ce.estado <> 'cerrado' OR ce.motivo_cierre = 'disposicion_final') THEN
      UPDATE invoke.caso_estado
      SET estado = 'pendiente', cerrado_en = NULL, motivo_cierre = NULL, asignado_a = NULL,
          agenda_desde = NULL, agenda_hasta = NULL, agenda_participante = NULL, disponible_desde = e.ocurrido_en
      WHERE caso_id = e.caso_id;
    END IF;
  END IF;
  UPDATE invoke.caso_estado SET ultimo_evento = e.id WHERE caso_id = e.caso_id;
END $$;

-- ─────────────────────────── lo que lee la disposición vigente ───────────────────────────

CREATE OR REPLACE FUNCTION invoke.clasificar_casos(p_estudio bigint, p_corte text, p_hasta timestamptz DEFAULT clock_timestamp())
RETURNS TABLE (caso_id bigint, origen text, estrato text, simbolo text, ultima_disp_enc smallint,
               ultima_disp_tel smallint, intentos integer, participante_cierre bigint)
LANGUAGE sql STABLE AS $$
  WITH est AS (
    SELECT * FROM invoke.estudio WHERE id = p_estudio
  ),
  ev AS (
    SELECT e.* FROM invoke.evento e WHERE e.estudio_id = p_estudio AND e.ocurrido_en <= p_hasta
  ),
  enc AS (
    SELECT DISTINCT ON (ev.caso_id) ev.caso_id, (ev.datos ->> 'codigo')::smallint AS codigo, ev.participante_id
    FROM ev WHERE ev.tipo = 'disposicion_encuesta'
    -- C60 (0031): la corrección de un intento ocupa el lugar del intento (invoke.posicion_disp_enc).
    ORDER BY ev.caso_id, invoke.posicion_disp_enc(ev.id, ev.datos) DESC, ev.id DESC
  ),
  tel AS (
    SELECT ev.caso_id, ev.llamada_id, (ev.datos ->> 'codigo')::smallint AS codigo, ev.id
    FROM ev WHERE ev.tipo = 'disposicion_telefono' AND ev.caso_id IS NOT NULL
  ),
  rec AS MATERIALIZED (
    -- Reclasificación de AMD: el código al que pasó la llamada (32 en v1).
    SELECT ev.llamada_id, (ev.datos ->> 'a')::smallint AS a FROM ev WHERE ev.tipo = 'reclasificacion_amd'
  ),
  tel_resumen AS (
    SELECT t.caso_id,
           (array_agg(t.codigo ORDER BY t.id DESC))[1] AS ultima,
           (array_agg(dt.estado ORDER BY t.id DESC))[1] AS ultima_estado,
           (array_agg(dt.simbolo ORDER BY t.id DESC))[1] AS ultima_simbolo,
           count(*) FILTER (WHERE dt.cuenta_intento)::int AS intentos,
           bool_or(dt.simbolo = 'AB' OR dr.simbolo = 'AB') AS abandonada,
           bool_or(dt.estado = 'habilita_encuesta') AS contesto
    FROM tel t
    CROSS JOIN est
    JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = est.version_diccionario AND dt.codigo = t.codigo
    LEFT JOIN rec ON rec.llamada_id = t.llamada_id
    LEFT JOIN invoke.disposicion_telefono dr ON dr.version_diccionario = est.version_diccionario AND dr.codigo = rec.a
    GROUP BY t.caso_id
  ),
  cerrado AS (
    SELECT DISTINCT ev.caso_id FROM ev WHERE ev.tipo = 'caso_cerrado'
  )
  SELECT c.id, c.origen, c.estrato,
    CASE
      WHEN de.simbolo IS NOT NULL AND de.efecto_caso <> 'agendar' THEN de.simbolo            -- disposición final clasificada
      WHEN de.codigo IS NOT NULL AND de.simbolo IS NULL AND de.efecto_caso = 'cerrar' THEN 'SC'  -- extendido sin clasificar
      WHEN de.codigo IS NOT NULL AND de.efecto_caso = 'reabrir' AND p_corte = 'parcial' THEN 'EP'
      WHEN de.efecto_caso = 'agendar' THEN                                                  -- agendada sin cierre
        CASE WHEN p_corte = 'cierre' OR ce.caso_id IS NOT NULL THEN de.simbolo ELSE 'EP' END
      WHEN tr.abandonada THEN
        CASE WHEN p_corte = 'cierre' OR ce.caso_id IS NOT NULL THEN 'AB' ELSE 'EP' END
      WHEN tr.ultima_estado = 'final' THEN tr.ultima_simbolo                               -- ej. No volver a llamar
      WHEN tr.contesto THEN
        CASE WHEN p_corte = 'cierre' OR ce.caso_id IS NOT NULL THEN 'NC' ELSE 'EP' END
      WHEN ce.caso_id IS NOT NULL THEN COALESCE(tr.ultima_simbolo, 'UD')                    -- tope alcanzado
      WHEN p_corte = 'cierre' THEN 'UD'                                                     -- nunca se supo (fórmulas)
      ELSE 'EP'
    END,
    enc.codigo, tr.ultima, COALESCE(tr.intentos, 0), enc.participante_id
  FROM invoke.caso c
  CROSS JOIN est
  LEFT JOIN enc ON enc.caso_id = c.id
  LEFT JOIN invoke.disposicion_encuesta de ON de.version_diccionario = est.version_diccionario AND de.codigo = enc.codigo
  LEFT JOIN tel_resumen tr ON tr.caso_id = c.id
  LEFT JOIN cerrado ce ON ce.caso_id = c.id
  WHERE c.estudio_id = p_estudio AND c.creado_en <= p_hasta
$$;

CREATE OR REPLACE FUNCTION invoke.tablero_calcular(p_estudio bigint, p_desde date, p_hasta date)
RETURNS SETOF invoke.tablero_dia
LANGUAGE sql STABLE AS $$
  WITH lim AS (
    SELECT (p_desde::timestamp AT TIME ZONE e.zona_horaria) AS t0,
           ((p_hasta + 1)::timestamp AT TIME ZONE e.zona_horaria) AS t1,
           e.zona_horaria AS tz, e.version_diccionario AS v
    FROM invoke.estudio e WHERE e.id = p_estudio
  ),
  l AS (
    SELECT l.*, dto.simbolo AS simbolo_orig, dto.estado AS estado_orig, dtv.simbolo AS simbolo_vig, dtv.estado AS estado_vig,
           (l.originada_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(invoke.franja_de(p_estudio, l.originada_en), 'fuera_de_franja') AS franja
    FROM invoke.llamada l
    CROSS JOIN lim
    LEFT JOIN invoke.disposicion_telefono dto ON dto.version_diccionario = lim.v AND dto.codigo = l.disp_tel_original
    LEFT JOIN invoke.disposicion_telefono dtv ON dtv.version_diccionario = lim.v AND dtv.codigo = l.disp_tel
    WHERE l.estudio_id = p_estudio AND l.tipo = 'encuesta' AND l.originada_en >= lim.t0 AND l.originada_en < lim.t1
  ),
  por_llamada AS (
    SELECT dia, franja,
           count(*)::int AS llamadas,
           count(*) FILTER (WHERE conectada_en IS NOT NULL)::int AS conectadas,
           count(*) FILTER (WHERE simbolo_orig = 'AB' AND estado_orig <> 'revision')::int AS abandonadas,
           count(*) FILTER (WHERE reclasificada)::int AS fp_amd,
           count(*) FILTER (WHERE disp_tel_original = 31)::int AS amd_maquina,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL)::int AS intentos,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL AND estado_vig = 'habilita_encuesta')::int AS contactos,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL
                              AND (estado_vig = 'habilita_encuesta' OR simbolo_vig = 'AB'))::int AS contactos_humanos
    FROM l GROUP BY dia, franja
  ),
  -- Disposiciones de encuesta de todo el estudio hasta el fin del rango: el cambio neto
  -- de un caso depende de su disposición anterior, aunque sea de otro día.
  -- C60 (0031): después de cada disposición, la vigente del caso es la de mayor posición
  -- (invoke.posicion_disp_enc), no la última escrita: corregir un intento viejo no cambia el caso.
  vig AS (
    SELECT e.id, e.caso_id, e.ocurrido_en,
           (max(ARRAY[invoke.posicion_disp_enc(e.id, e.datos), e.id, (e.datos ->> 'codigo')::bigint])
              OVER (PARTITION BY e.caso_id ORDER BY e.id))[3]::smallint AS codigo
    FROM invoke.evento e
    CROSS JOIN lim
    WHERE e.estudio_id = p_estudio AND e.tipo = 'disposicion_encuesta' AND e.ocurrido_en < lim.t1
  ),
  disp AS (
    SELECT e.ocurrido_en, c.origen,
           COALESCE(d.simbolo = 'C' AND d.efecto_caso <> 'agendar', false) AS es_c,
           lag(COALESCE(d.simbolo = 'C' AND d.efecto_caso <> 'agendar', false))
             OVER (PARTITION BY e.caso_id ORDER BY e.id) AS era_c
    FROM vig e
    CROSS JOIN lim
    JOIN invoke.caso c ON c.id = e.caso_id
    LEFT JOIN invoke.disposicion_encuesta d ON d.version_diccionario = lim.v AND d.codigo = e.codigo
  ),
  por_completa AS (
    SELECT (ocurrido_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(invoke.franja_de(p_estudio, ocurrido_en), 'fuera_de_franja') AS franja,
           sum(es_c::int - COALESCE(era_c, false)::int)::int AS completas,
           COALESCE(sum(es_c::int - COALESCE(era_c, false)::int) FILTER (WHERE origen <> 'marco'), 0)::int AS completas_fuera_marco
    FROM disp CROSS JOIN lim
    WHERE ocurrido_en >= lim.t0
    GROUP BY 1, 2
  ),
  por_evento AS (
    SELECT (e.ocurrido_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(invoke.franja_de(p_estudio, e.ocurrido_en), 'fuera_de_franja') AS franja,
           count(*) FILTER (WHERE e.tipo = 'llamada_descartada')::int AS descartadas,
           count(*) FILTER (WHERE e.tipo <> 'llamada_descartada' AND e.datos ->> 'poblacion' = 'fresco')::int AS frescos,
           count(*) FILTER (WHERE e.tipo <> 'llamada_descartada' AND e.datos ->> 'poblacion' = 'reintento')::int AS reintentos
    FROM invoke.evento e CROSS JOIN lim
    WHERE e.estudio_id = p_estudio AND e.ocurrido_en >= lim.t0 AND e.ocurrido_en < lim.t1
      AND (e.tipo = 'llamada_descartada' OR (e.tipo IN ('caso_asignado', 'llamada_originada') AND e.datos ? 'poblacion'))
    GROUP BY 1, 2
  ),
  claves AS (
    SELECT dia, franja FROM por_llamada UNION SELECT dia, franja FROM por_completa UNION SELECT dia, franja FROM por_evento
  )
  SELECT p_estudio, k.dia, k.franja,
         COALESCE(a.llamadas, 0), COALESCE(a.conectadas, 0), COALESCE(a.abandonadas, 0), COALESCE(a.fp_amd, 0),
         COALESCE(a.amd_maquina, 0), COALESCE(a.intentos, 0), COALESCE(a.contactos, 0), COALESCE(a.contactos_humanos, 0),
         COALESCE(v.descartadas, 0), COALESCE(c.completas, 0), COALESCE(c.completas_fuera_marco, 0),
         COALESCE(v.frescos, 0), COALESCE(v.reintentos, 0)
  FROM claves k
  LEFT JOIN por_llamada a ON a.dia = k.dia AND a.franja = k.franja
  LEFT JOIN por_completa c ON c.dia = k.dia AND c.franja = k.franja
  LEFT JOIN por_evento v ON v.dia = k.dia AND v.franja = k.franja
$$;

CREATE OR REPLACE FUNCTION invoke.productividad(p_estudio bigint, p_desde timestamptz, p_hasta timestamptz)
RETURNS TABLE (participante_id bigint, nombre text, horas_sesion numeric, horas_en_llamada numeric,
               intentos integer, contactos integer, completas integer, interrumpidas integer, rechazos integer,
               agendadas integer, fuera_marco_creados integer)
LANGUAGE sql STABLE AS $$
  WITH est AS (
    SELECT * FROM invoke.estudio WHERE id = p_estudio
  ), s AS (
    SELECT participante_id,
           sum(EXTRACT(epoch FROM (least(fin, p_hasta) - greatest(inicio, p_desde)))) / 3600.0 AS horas
    FROM invoke.sesion
    WHERE estudio_id = p_estudio AND fin > p_desde AND inicio < p_hasta
    GROUP BY participante_id
  ), l AS (
    SELECT l.participante_id,
           sum(COALESCE(l.segundos_conectada, 0)) / 3600.0 AS horas_llamada,
           count(*) FILTER (WHERE l.disp_tel IS NOT NULL AND l.tipo = 'encuesta') AS intentos,
           count(*) FILTER (WHERE dt.estado = 'habilita_encuesta') AS contactos
    FROM invoke.llamada l
    CROSS JOIN est
    LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = est.version_diccionario AND dt.codigo = l.disp_tel
    WHERE l.estudio_id = p_estudio AND l.originada_en >= p_desde AND l.originada_en < p_hasta
      AND l.participante_id IS NOT NULL
    GROUP BY l.participante_id
  ), d AS (
    SELECT ev.participante_id,
           count(*) FILTER (WHERE de.simbolo = 'C') AS c,
           count(*) FILTER (WHERE de.simbolo = 'I') AS i,
           count(*) FILTER (WHERE de.simbolo = 'R') AS r,
           count(*) FILTER (WHERE de.efecto_caso = 'agendar') AS ag
    FROM invoke.evento ev
    CROSS JOIN est
    -- C60 (0031): el intento cuenta con lo que dice hoy: su última corrección, si la tiene. Sigue
    -- siendo del encuestador y de la hora del intento; la corrección no es un intento nuevo.
    LEFT JOIN LATERAL (SELECT (r.datos ->> 'codigo')::smallint AS codigo FROM invoke.evento r
                       WHERE r.llamada_id = ev.llamada_id AND r.tipo = 'disposicion_encuesta'
                         AND r.datos ->> 'origen' = 'reclasificacion' AND (r.datos ->> 'posicion')::bigint = ev.id
                       ORDER BY r.id DESC LIMIT 1) rc ON ev.llamada_id IS NOT NULL
    JOIN invoke.disposicion_encuesta de ON de.version_diccionario = est.version_diccionario
                                       AND de.codigo = COALESCE(rc.codigo, (ev.datos ->> 'codigo')::smallint)
    WHERE ev.estudio_id = p_estudio AND ev.tipo = 'disposicion_encuesta'
      AND COALESCE(ev.datos ->> 'origen', 'encuestador') IN ('encuestador', 'sistema')
      AND ev.ocurrido_en >= p_desde AND ev.ocurrido_en < p_hasta
    GROUP BY ev.participante_id
  ), f AS (
    SELECT p.id AS participante_id, count(*) AS n
    FROM invoke.caso c JOIN invoke.participante p ON p.usuario_uid = c.usuario_creador
    WHERE c.estudio_id = p_estudio AND c.origen <> 'marco' AND c.creado_en >= p_desde AND c.creado_en < p_hasta
    GROUP BY p.id
  )
  SELECT p.id, p.nombre,
         round(COALESCE(s.horas, 0)::numeric, 2), round(COALESCE(l.horas_llamada, 0)::numeric, 2),
         COALESCE(l.intentos, 0)::int, COALESCE(l.contactos, 0)::int,
         COALESCE(d.c, 0)::int, COALESCE(d.i, 0)::int, COALESCE(d.r, 0)::int, COALESCE(d.ag, 0)::int,
         COALESCE(f.n, 0)::int
  FROM invoke.participante p
  LEFT JOIN s ON s.participante_id = p.id
  LEFT JOIN l ON l.participante_id = p.id
  LEFT JOIN d ON d.participante_id = p.id
  LEFT JOIN f ON f.participante_id = p.id
  WHERE s.horas IS NOT NULL OR l.intentos IS NOT NULL OR d.c IS NOT NULL
$$;

-- ─────────────────────────── R60.3: la búsqueda ───────────────────────────

-- Los intentos con disposición de encuesta, del detalle de C32 (mismos filtros, mismas etiquetas),
-- más el teléfono (normalizado: el discado o cualquiera del caso) y lo que hace falta para corregir:
-- lo que el intento decía al principio, cuántas correcciones tiene, si es el que decide el caso y
-- si el caso está en uso. Los más nuevos primero, hasta `limite` (500).
CREATE FUNCTION invoke.buscar_intentos(p_estudio bigint, p_filtro jsonb)
RETURNS TABLE (llamada_id uuid, originada_en timestamptz, fecha date, hora time, caso_id bigint, identificador text,
               muestra text, encuestador text, encuestador_uid text, numero text, disp_tel smallint,
               disp_tel_etiqueta text, disp_enc smallint, disp_enc_etiqueta text, original smallint,
               original_etiqueta text, correcciones integer, ultima_correccion timestamptz, corregida_por text,
               decide_caso boolean, caso_en_uso boolean, motivo text)
LANGUAGE sql STABLE AS $$
  WITH est AS (SELECT * FROM invoke.estudio WHERE id = p_estudio),
  tel AS (SELECT invoke.normalizar_telefono(NULLIF(btrim(p_filtro ->> 'telefono'), '')) AS n)
  SELECT d.llamada_id, d.originada_en, d.fecha, d.hora, d.caso_id, d.identificador, d.muestra, d.encuestador,
         d.encuestador_uid, d.numero, d.disp_tel, d.disp_tel_etiqueta, d.disp_enc, d.disp_enc_etiqueta,
         (b.datos ->> 'codigo')::smallint, bo.etiqueta, COALESCE(r.n, 0)::int, r.ultima,
         COALESCE(ru.nombre, r.autor),
         NOT EXISTS (SELECT 1 FROM invoke.evento x WHERE x.caso_id = d.caso_id AND x.tipo = 'disposicion_encuesta'
                       AND invoke.posicion_disp_enc(x.id, x.datos) > b.id),
         COALESCE(ce.estado IN ('asignado', 'en_llamada'), false), d.motivo
  FROM invoke.detalle_llamadas(p_estudio, p_filtro) d
  CROSS JOIN est CROSS JOIN tel
  JOIN LATERAL (SELECT x.* FROM invoke.evento x WHERE x.llamada_id = d.llamada_id AND x.tipo = 'disposicion_encuesta'
                  AND COALESCE(x.datos ->> 'origen', 'encuestador') <> 'reclasificacion'
                ORDER BY x.id DESC LIMIT 1) b ON true
  LEFT JOIN invoke.disposicion_encuesta bo ON bo.version_diccionario = est.version_diccionario
   AND bo.codigo = (b.datos ->> 'codigo')::smallint
  LEFT JOIN LATERAL (SELECT count(*) AS n, max(x.ocurrido_en) AS ultima,
                            (array_agg(x.autor ORDER BY x.id DESC))[1] AS autor
                     FROM invoke.evento x WHERE x.llamada_id = d.llamada_id AND x.tipo = 'disposicion_encuesta'
                       AND x.datos ->> 'origen' = 'reclasificacion') r ON true
  LEFT JOIN invoke.usuario ru ON ru.uid = r.autor
  LEFT JOIN invoke.caso_estado ce ON ce.caso_id = d.caso_id
  WHERE d.tipo = 'encuesta'
    AND (tel.n IS NULL
         OR invoke.normalizar_telefono(d.numero) = tel.n
         OR EXISTS (SELECT 1 FROM invoke.telefono t WHERE t.caso_id = d.caso_id AND t.numero_normalizado = tel.n))
    AND (COALESCE(p_filtro ->> 'caso', '') = '' OR d.caso_id::text = p_filtro ->> 'caso')
    AND (NOT COALESCE((p_filtro ->> 'solo_corregidos')::boolean, false) OR COALESCE(r.n, 0) > 0)
  ORDER BY d.originada_en DESC, d.llamada_id
  LIMIT LEAST(COALESCE((p_filtro ->> 'limite')::int, 500), 500)
$$;

-- Qué le pasa al caso si el intento pasa a `p_codigo`, para avisar antes de confirmar (R60.2, R60.4).
-- Solo describe: la validación es la del disparador.
CREATE FUNCTION invoke.consecuencias_reclasificar(p_llamada uuid, p_codigo smallint) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  o    invoke.evento;
  b    invoke.evento;
  ant  invoke.evento;
  est  invoke.estudio;
  ce   invoke.caso_estado;
  d0   invoke.disposicion_encuesta;
  d1   invoke.disposicion_encuesta;
  v_decide boolean;
BEGIN
  SELECT * INTO o FROM invoke.evento WHERE llamada_id = p_llamada AND tipo = 'llamada_originada' ORDER BY id LIMIT 1;
  IF NOT FOUND OR o.caso_id IS NULL THEN
    RAISE EXCEPTION 'esa llamada no es un intento de un caso';
  END IF;
  SELECT * INTO est FROM invoke.estudio WHERE id = o.estudio_id;
  SELECT * INTO b FROM invoke.evento WHERE llamada_id = p_llamada AND tipo = 'disposicion_encuesta'
    AND COALESCE(datos ->> 'origen', 'encuestador') <> 'reclasificacion' ORDER BY id DESC LIMIT 1;
  SELECT * INTO ant FROM invoke.evento WHERE llamada_id = p_llamada AND tipo = 'disposicion_encuesta' ORDER BY id DESC LIMIT 1;
  SELECT * INTO d0 FROM invoke.disposicion_encuesta
  WHERE version_diccionario = est.version_diccionario AND codigo = (ant.datos ->> 'codigo')::smallint;
  SELECT * INTO d1 FROM invoke.disposicion_encuesta WHERE version_diccionario = est.version_diccionario AND codigo = p_codigo;
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = o.caso_id;
  v_decide := b.id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM invoke.evento x WHERE x.caso_id = o.caso_id AND x.tipo = 'disposicion_encuesta'
      AND invoke.posicion_disp_enc(x.id, x.datos) > b.id);
  RETURN jsonb_build_object(
    'llamada_id', p_llamada, 'caso_id', o.caso_id,
    'desde', d0.codigo, 'desde_etiqueta', d0.etiqueta, 'desde_efecto', d0.efecto_caso, 'desde_simbolo', d0.simbolo,
    'a', d1.codigo, 'a_etiqueta', d1.etiqueta, 'a_efecto', d1.efecto_caso, 'a_simbolo', d1.simbolo,
    'decide_caso', v_decide, 'caso_estado', ce.estado, 'motivo_cierre', ce.motivo_cierre,
    'estudio_estado', est.estado, 'estudio_codigo', est.codigo);
END $$;

-- ─────────────────────────── R60.4: la marca del estudio corregido ───────────────────────────

-- Cuántas correcciones tiene el estudio y cuántas se hicieron con el estudio cerrado desde la última
-- vez que alguien las dio por revisadas (un `estudio_modificado` con accion `correcciones_revisadas`
-- y `hasta_evento`, la última que vio). La marca no se borra sola: es una consulta sobre el log.
CREATE FUNCTION invoke.estudio_correcciones(p_estudio bigint)
RETURNS TABLE (correcciones integer, tras_cierre integer, ultima_tras_cierre timestamptz,
               revisadas_por text, revisadas_en timestamptz, hasta_evento bigint)
LANGUAGE sql STABLE AS $$
  WITH r AS (
    SELECT e.id, e.ocurrido_en, COALESCE((e.datos ->> 'estudio_cerrado')::boolean, false) AS cerrado
    FROM invoke.evento e
    WHERE e.estudio_id = p_estudio AND e.tipo = 'disposicion_encuesta' AND e.datos ->> 'origen' = 'reclasificacion'
  ), rev AS (
    SELECT e.autor, e.ocurrido_en, (e.datos ->> 'hasta_evento')::bigint AS hasta
    FROM invoke.evento e
    WHERE e.estudio_id = p_estudio AND e.tipo = 'estudio_modificado' AND e.datos ->> 'accion' = 'correcciones_revisadas'
    ORDER BY e.id DESC LIMIT 1
  )
  SELECT (SELECT count(*) FROM r)::int,
         (SELECT count(*) FROM r WHERE r.cerrado AND r.id > COALESCE((SELECT hasta FROM rev), 0))::int,
         (SELECT max(r.ocurrido_en) FROM r WHERE r.cerrado AND r.id > COALESCE((SELECT hasta FROM rev), 0)),
         (SELECT autor FROM rev), (SELECT ocurrido_en FROM rev),
         (SELECT max(r.id) FROM r WHERE r.cerrado)
$$;

-- ─────────────────────────── R60.8: las correcciones, contadas ───────────────────────────

-- Por encuestador (el del intento corregido), las correcciones hechas en el rango: todas, las que
-- dejaron una completa y las que sacaron una. Muchas sobre el mismo encuestador es capacitación.
CREATE FUNCTION invoke.correcciones_resumen(p_estudio bigint, p_desde timestamptz, p_hasta timestamptz)
RETURNS TABLE (participante_id bigint, nombre text, correcciones integer, a_completa integer, de_completa integer)
LANGUAGE sql STABLE AS $$
  SELECT e.participante_id, p.nombre, count(*)::int,
         count(*) FILTER (WHERE da.simbolo = 'C')::int, count(*) FILTER (WHERE dd.simbolo = 'C')::int
  FROM invoke.evento e
  JOIN invoke.estudio est ON est.id = e.estudio_id
  LEFT JOIN invoke.participante p ON p.id = e.participante_id
  LEFT JOIN invoke.disposicion_encuesta da ON da.version_diccionario = est.version_diccionario
   AND da.codigo = (e.datos ->> 'codigo')::smallint
  LEFT JOIN invoke.disposicion_encuesta dd ON dd.version_diccionario = est.version_diccionario
   AND dd.codigo = (e.datos ->> 'desde')::smallint
  WHERE e.estudio_id = p_estudio AND e.tipo = 'disposicion_encuesta' AND e.datos ->> 'origen' = 'reclasificacion'
    AND e.ocurrido_en >= p_desde AND e.ocurrido_en < p_hasta
  GROUP BY e.participante_id, p.nombre
  ORDER BY count(*) DESC, p.nombre
$$;

GRANT EXECUTE ON FUNCTION invoke.posicion_disp_enc(bigint, jsonb) TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.buscar_intentos(bigint, jsonb), invoke.consecuencias_reclasificar(uuid, smallint),
  invoke.estudio_correcciones(bigint), invoke.correcciones_resumen(bigint, timestamptz, timestamptz) TO invoke_app;
