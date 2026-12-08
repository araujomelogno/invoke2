-- 0015 — Tablero propio de operativos (Fase 2): rollup diario por estudio y franja.
--
-- specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md, «Datos y desempeño».
--
-- invoke.tablero_dia es una PROYECCIÓN, no un hecho (regla 2 de CLAUDE.md):
--   * se reconstruye entera desde invoke.evento con invoke.reconstruir_tablero();
--   * la aplicación no puede escribirla: solo la escribe invoke.tablero_actualizar(),
--     que corre con los privilegios del dueño (verificar_accesos la trata como proyección);
--   * ningún reporte oficial la lee: la ficha técnica, la productividad y la exportación
--     siguen consultando el log. Si el rollup y el log discrepan, el log gana.
--
-- Cada cuenta se calcula igual que la función que ya la muestra, para que el tablero y
-- la consola o los reportes no den dos números distintos del mismo operativo:
--   llamadas, conectadas, abandonadas, fp_amd, amd_maquina  → invoke.tasa_abandono
--   intentos, contactos_humanos                             → invoke.tasa_contacto_observada
--   contactos                                               → disposición vigente que habilita encuesta
--   descartadas                                             → eventos llamada_descartada (consola)
--   completas, completas_fuera_marco                        → invoke.clasificar_casos (símbolo C)
--   frescos, reintentos                                     → invoke.reparto_frescos
-- Las cuentas por llamada se atribuyen al día y la franja en que se originó la llamada
-- (como tasa_abandono y tasa_contacto_observada); las demás, a la hora de su evento.
--
-- «completas» es el cambio NETO del día en la cantidad de casos cuya última disposición
-- de encuesta es una completa: +1 cuando un caso pasa a C (incluida una promoción), −1 si
-- deja de serlo. La suma desde el primer día hasta D es exactamente lo que la ficha técnica
-- cuenta como completas al cierre de D.

CREATE TABLE invoke.tablero_dia (
  estudio_id             bigint  NOT NULL REFERENCES invoke.estudio,
  dia                    date    NOT NULL,   -- en la zona horaria del estudio
  franja                 text    NOT NULL,   -- invoke.franja_de(); 'fuera_de_franja' si no cae en ninguna
  llamadas               integer NOT NULL,
  conectadas             integer NOT NULL,
  abandonadas            integer NOT NULL,
  fp_amd                 integer NOT NULL,
  amd_maquina            integer NOT NULL,
  intentos               integer NOT NULL,
  contactos              integer NOT NULL,
  contactos_humanos      integer NOT NULL,
  descartadas            integer NOT NULL,
  completas              integer NOT NULL,
  completas_fuera_marco  integer NOT NULL,
  frescos                integer NOT NULL,
  reintentos             integer NOT NULL,
  PRIMARY KEY (estudio_id, dia, franja)
);
COMMENT ON TABLE invoke.tablero_dia IS
  'Proyección del tablero (0015). Se reconstruye con invoke.reconstruir_tablero(); ningún reporte oficial la lee.';

-- Hasta qué evento está al día el rollup de cada estudio.
CREATE TABLE invoke.tablero_marca (
  estudio_id      bigint PRIMARY KEY REFERENCES invoke.estudio,
  ultimo_evento   bigint NOT NULL,
  actualizado_en  timestamptz NOT NULL
);

-- Los eventos nuevos de un estudio se buscan por id.
CREATE INDEX evento_estudio_id_idx ON invoke.evento (estudio_id, id);

-- Las cuentas del tablero para un rango de días, calculadas directo sobre el log.
-- Es la consulta que llena el rollup y la que lo verifica.
CREATE FUNCTION invoke.tablero_calcular(p_estudio bigint, p_desde date, p_hasta date)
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
  disp AS (
    SELECT e.ocurrido_en, c.origen,
           COALESCE(d.simbolo = 'C' AND d.efecto_caso <> 'agendar', false) AS es_c,
           lag(COALESCE(d.simbolo = 'C' AND d.efecto_caso <> 'agendar', false))
             OVER (PARTITION BY e.caso_id ORDER BY e.id) AS era_c
    FROM invoke.evento e
    CROSS JOIN lim
    JOIN invoke.caso c ON c.id = e.caso_id
    LEFT JOIN invoke.disposicion_encuesta d ON d.version_diccionario = lim.v AND d.codigo = (e.datos ->> 'codigo')::smallint
    WHERE e.estudio_id = p_estudio AND e.tipo = 'disposicion_encuesta' AND e.ocurrido_en < lim.t1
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

-- Marca segura: el último evento registrado hace más de cinco minutos. Lo más nuevo se
-- vuelve a mirar en la actualización siguiente, así un evento de una transacción que
-- confirmó tarde (con un id menor que otro ya visto) no se pierde.
CREATE FUNCTION invoke.tablero_marca_segura() RETURNS bigint
LANGUAGE sql STABLE AS $$
  SELECT COALESCE(max(id), 0) FROM invoke.evento WHERE registrado_en < clock_timestamp() - interval '5 minutes'
$$;

-- Reconstrucción completa del rollup de un estudio desde el log.
CREATE FUNCTION invoke.reconstruir_tablero(p_estudio bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  v_tz     text;
  v_desde  date;
  v_hoy    date;
  v_marca  bigint := invoke.tablero_marca_segura();
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.tablero:' || p_estudio, 0));
  SELECT zona_horaria INTO v_tz FROM invoke.estudio WHERE id = p_estudio;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'estudio % inexistente', p_estudio;
  END IF;
  v_hoy := (clock_timestamp() AT TIME ZONE v_tz)::date;
  SELECT least((min(ocurrido_en) AT TIME ZONE v_tz)::date, v_hoy) INTO v_desde
  FROM invoke.evento WHERE estudio_id = p_estudio;
  DELETE FROM invoke.tablero_dia WHERE estudio_id = p_estudio;
  IF v_desde IS NOT NULL THEN
    INSERT INTO invoke.tablero_dia SELECT * FROM invoke.tablero_calcular(p_estudio, v_desde, v_hoy);
  END IF;
  INSERT INTO invoke.tablero_marca (estudio_id, ultimo_evento, actualizado_en)
  VALUES (p_estudio, v_marca, clock_timestamp())
  ON CONFLICT (estudio_id) DO UPDATE SET ultimo_evento = EXCLUDED.ultimo_evento, actualizado_en = EXCLUDED.actualizado_en;
END $$;

-- Pone al día el rollup de un estudio. Lo llama el tablero cada vez que se abre.
-- Recalcula hoy, ayer y todo día que un evento nuevo haya tocado: por la hora del
-- evento, o por el día en que se originó su llamada (una reclasificación de AMD llega
-- días después y cambia el día de la llamada). Los demás días no se vuelven a escribir.
CREATE FUNCTION invoke.tablero_actualizar(p_estudio bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  v_tz     text;
  v_hoy    date;
  v_marca  bigint;
  v_nueva  bigint := invoke.tablero_marca_segura();
  v_dia    date;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.tablero:' || p_estudio, 0));
  SELECT ultimo_evento INTO v_marca FROM invoke.tablero_marca WHERE estudio_id = p_estudio;
  IF v_marca IS NULL THEN
    PERFORM invoke.reconstruir_tablero(p_estudio);
    RETURN;
  END IF;
  SELECT zona_horaria INTO v_tz FROM invoke.estudio WHERE id = p_estudio;
  v_hoy := (clock_timestamp() AT TIME ZONE v_tz)::date;
  FOR v_dia IN
    SELECT (e.ocurrido_en AT TIME ZONE v_tz)::date FROM invoke.evento e
    WHERE e.estudio_id = p_estudio AND e.id > v_marca
    UNION
    SELECT (o.ocurrido_en AT TIME ZONE v_tz)::date FROM invoke.evento e
    JOIN invoke.evento o ON o.llamada_id = e.llamada_id AND o.tipo = 'llamada_originada' AND o.estudio_id = p_estudio
    WHERE e.id > v_marca AND e.llamada_id IS NOT NULL
    UNION SELECT v_hoy
    UNION SELECT v_hoy - 1
  LOOP
    DELETE FROM invoke.tablero_dia WHERE estudio_id = p_estudio AND dia = v_dia;
    INSERT INTO invoke.tablero_dia SELECT * FROM invoke.tablero_calcular(p_estudio, v_dia, v_dia);
  END LOOP;
  UPDATE invoke.tablero_marca SET ultimo_evento = greatest(ultimo_evento, v_nueva), actualizado_en = clock_timestamp()
  WHERE estudio_id = p_estudio;
END $$;

ALTER FUNCTION invoke.reconstruir_tablero(bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.tablero_actualizar(bigint)  SECURITY DEFINER SET search_path = invoke, pg_temp;

GRANT SELECT ON invoke.tablero_dia TO invoke_app, invoke_lectura;
GRANT SELECT ON invoke.tablero_marca TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.tablero_actualizar(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.tablero_calcular(bigint, date, date) TO invoke_app, invoke_lectura;
