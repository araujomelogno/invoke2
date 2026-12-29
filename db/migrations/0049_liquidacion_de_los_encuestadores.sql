-- C104: liquidación de los encuestadores (specs/INVOKE 2 — C104 liquidación de los encuestadores.md).
--
-- R104.1, configuración con vigencia (DI-248):
--
-- * Tres tablas a las que solo se agregan filas: el valor del caso de cada estudio y si es calificado
--   (`liquidacion_valor_estudio`), la condición de cada encuestador, fijo o variable, con sus sobreprecios por
--   antigüedad y por idiomas (`liquidacion_condicion`), y los parámetros del sistema: jornal mínimo, jornal mínimo
--   calificado y horas mínimas de semana y de fin de semana, en minutos (`liquidacion_parametros`). Están protegidas
--   como `invoke.respuesta` (ni UPDATE ni DELETE ni TRUNCATE, aunque alguien tenga el privilegio) y no tienen ningún
--   GRANT: las escriben solo `configurar_valor_estudio`, `configurar_condicion` y `configurar_parametros`, con el
--   autor, y las leen las pantallas por `liquidacion_historial` y `liquidacion_condiciones`.
-- * Lo vigente un día es la fila de mayor `desde <= día` y, con el mismo `desde`, la de mayor id: cargar otra con el
--   mismo `desde` corrige sin pisar nada (la vieja queda en el historial como «corregida»).
-- * Una vigencia nueva empieza hoy (en la zona del sistema, que pasa Python) o después; antes de la primera de esa
--   clave solo para la carga inicial, y nunca en un mes cerrado. Montos y porcentajes con dos decimales exactos:
--   `numeric` sin precisión con `CHECK (x = round(x, 2))` (con `numeric(5,2)` 10,555 entraría redondeado).
-- * Cada carga deja el hecho `liquidacion_configurada` en la misma transacción, con el ámbito, la vigencia, el desde
--   y quién, y sin montos: `invoke_lectura` lee `invoke.evento` y los montos son de administración (DI-249). Lo
--   valida un disparador (solo la administración, una vigencia real de ese autor y un solo hecho por vigencia).
--
-- R104.2, el cálculo vive en la base (DI-245, DI-246, DI-247): `liquidacion_calculo` es la regla del pedido, día por
-- día y estudio por estudio, con lo vigente cada día. Lee solo eventos y vigencias (regla 2), con:
--
-- * `liquidacion_completas`: una completa por caso como mucho, la disposición vigente del caso con el orden de
--   `clasificar_casos` (0048), acreditada al encuestador del intento (la corrección de C60 al intento que corrige, la
--   promoción al intento vigente antes de ella) en el día en que se clasificó la entrevista, en la zona del sistema.
-- * `logueado_por_dia`: las horas logueadas de C99, la misma cuenta que la columna `logueado_s` de
--   `inactividad_por_dia` (los pedazos de clase `sesion` del reloj), sin las ramas de asignado e inactivo, que no hacen
--   falta y recorren toda la historia de los casos. Dos índices parciales de sesión, con la guarda de la 0047 (DI-233).
--
-- R104.3, la pantalla de la sala: `liquidacion_mes` (las líneas de un mes, con el control de acceso) y
-- `liquidacion_resumen` (filas por encuestador, totales, estado del mes y avisos, de un solo cálculo). Las dos con
-- `SET jit = off`: compilar el plan con JIT suma unos 2 s a cada apertura.
--
-- R104.6, acceso (DI-250): cada función mira el rol en la base, con `p_uid` como primer parámetro
-- (`puede_ver_liquidacion` para ver; `es_administrador`, de la 0029, para configurar); `insufficient_privilege` si no.
-- Ningún GRANT a `invoke_lectura` ni sobre las tablas.
--
-- Candados como en la 0048: evento primero, esperándolo sin tener nada; después estudio, usuario y participante
-- (las claves foráneas de las tablas nuevas) con NOWAIT. Cinco segundos en total; si no, falla entera y se vuelve a
-- correr. No reemplaza ninguna función que usen la sala, el pacer o ari, ni agrega columnas a tablas que lean con
-- SELECT *. El CHECK de los tipos de evento va al final, NOT VALID: se valida aparte en la guía.

SET LOCAL lock_timeout = '5s';
DO $$
DECLARE
  v_limite timestamptz := clock_timestamp() + interval '5 seconds';
BEGIN
  LOOP
    BEGIN
      PERFORM set_config('lock_timeout',
        GREATEST(1, ceil(EXTRACT(epoch FROM v_limite - clock_timestamp()) * 1000))::bigint || 'ms', true);
      LOCK TABLE invoke.evento IN ACCESS EXCLUSIVE MODE;
      LOCK TABLE invoke.estudio IN SHARE ROW EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.usuario IN SHARE ROW EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.participante IN SHARE ROW EXCLUSIVE MODE NOWAIT;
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

-- ═════════════════════════════ B. Las horas: dos índices de sesión (DI-246) ═════════════════════════════

-- reloj_tramos (0045) aparea cada sesion_iniciada con su sesion_finalizada (mismo participante y sesion_id) y con la
-- siguiente sesion_iniciada del participante. Sin estos índices cada una de esas búsquedas cruza evento_tipo_idx con
-- evento_participante_idx: con 4,7 M eventos, las horas de un mes tardan 94 s; con ellos, 70 ms. No cambian ninguna
-- cuenta; también aceleran el informe de inactividad de C99.
-- La guarda de la 0047 (DI-233): un CREATE INDEX CONCURRENTLY que falla deja el índice inválido, y IF NOT EXISTS lo
-- saltearía; con más de un millón de eventos se arman antes, con CONCURRENTLY, en el paso B2 de la guía.
DO $$
DECLARE
  v_camino   text := current_setting('search_path');
  v_esperado text;
  v_nombre   text;
  v_oid      oid;
  v_valido   boolean;
  v_def      text;
BEGIN
  PERFORM set_config('search_path', 'pg_catalog', true);
  FOR v_nombre, v_esperado IN VALUES
    ('evento_sesion_fin_idx',
     'CREATE INDEX evento_sesion_fin_idx ON invoke.evento USING btree (participante_id, ((datos ->> ''sesion_id''::text)), id) '
     'WHERE (tipo = ''sesion_finalizada''::text)'),
    ('evento_sesion_ini_idx',
     'CREATE INDEX evento_sesion_ini_idx ON invoke.evento USING btree (participante_id, id) '
     'WHERE (tipo = ''sesion_iniciada''::text)')
  LOOP
    SELECT i.indexrelid, i.indisvalid, pg_get_indexdef(i.indexrelid) INTO v_oid, v_valido, v_def
    FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'invoke' AND c.relname = v_nombre;
    IF v_oid IS NOT NULL AND NOT v_valido THEN
      RAISE EXCEPTION 'el índice invoke.% quedó inválido: DROP INDEX CONCURRENTLY invoke.% y repetí el paso B2 de la guía',
        v_nombre, v_nombre USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;
    IF v_oid IS NOT NULL AND v_def <> v_esperado THEN
      RAISE EXCEPTION 'el índice invoke.% no es el esperado: %', v_nombre, v_def
        USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;
    IF v_oid IS NULL AND (SELECT reltuples FROM pg_class WHERE oid = 'invoke.evento'::regclass) > 1e6 THEN
      RAISE EXCEPTION 'falta el índice invoke.%: con más de un millón de eventos se arma antes con CREATE INDEX CONCURRENTLY (paso B2 de la guía)',
        v_nombre USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;
    v_oid := NULL;
  END LOOP;
  PERFORM set_config('search_path', v_camino, true);
END $$;

CREATE INDEX IF NOT EXISTS evento_sesion_fin_idx ON invoke.evento (participante_id, (datos ->> 'sesion_id'), id)
  WHERE tipo = 'sesion_finalizada';
CREATE INDEX IF NOT EXISTS evento_sesion_ini_idx ON invoke.evento (participante_id, id) WHERE tipo = 'sesion_iniciada';

-- ═════════════════════════════ C. Acceso (R104.6) ═════════════════════════════

-- Ve y descarga la liquidación: supervisión y administración activas (como puede_auditar, 0047). Configurar, cerrar y
-- reabrir es solo de la administración: invoke.es_administrador (0029).
CREATE FUNCTION invoke.puede_ver_liquidacion(p_uid text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM invoke.usuario u WHERE u.uid = p_uid AND u.activo
                   AND u.roles && ARRAY['supervisor', 'administrador'])
$$;

-- ═════════════════════════════ D. Vigencias (R104.1): se agregan, nunca se cambian ═════════════════════════════

CREATE TABLE invoke.liquidacion_valor_estudio (
  id          bigserial PRIMARY KEY,
  estudio_id  bigint NOT NULL REFERENCES invoke.estudio,
  desde       date NOT NULL,
  valor_caso  numeric NOT NULL CHECK (valor_caso >= 0 AND valor_caso = round(valor_caso, 2)),
  calificado  boolean NOT NULL,
  creado_por  text NOT NULL REFERENCES invoke.usuario,
  creado_en   timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX liquidacion_valor_estudio_idx ON invoke.liquidacion_valor_estudio (estudio_id, desde DESC, id DESC);
CREATE TRIGGER liquidacion_valor_estudio_inmutable BEFORE UPDATE OR DELETE ON invoke.liquidacion_valor_estudio
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();
CREATE TRIGGER liquidacion_valor_estudio_inmutable_truncate BEFORE TRUNCATE ON invoke.liquidacion_valor_estudio
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_inmutable();

-- La condición es del usuario (Usuarios trabaja por uid); la tiene todo el que encuesta, es decir, el que tiene
-- participante (encuestador o supervisor). Los agentes no tienen usuario: no se liquidan.
CREATE TABLE invoke.liquidacion_condicion (
  id              bigserial PRIMARY KEY,
  usuario_uid     text NOT NULL REFERENCES invoke.usuario,
  desde           date NOT NULL,
  condicion       text NOT NULL CHECK (condicion IN ('fijo', 'variable')),
  pct_antiguedad  numeric NOT NULL CHECK (pct_antiguedad BETWEEN 0 AND 100 AND pct_antiguedad = round(pct_antiguedad, 2)),
  pct_idiomas     numeric NOT NULL CHECK (pct_idiomas BETWEEN 0 AND 100 AND pct_idiomas = round(pct_idiomas, 2)),
  creado_por      text NOT NULL REFERENCES invoke.usuario,
  creado_en       timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX liquidacion_condicion_idx ON invoke.liquidacion_condicion (usuario_uid, desde DESC, id DESC);
CREATE TRIGGER liquidacion_condicion_inmutable BEFORE UPDATE OR DELETE ON invoke.liquidacion_condicion
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();
CREATE TRIGGER liquidacion_condicion_inmutable_truncate BEFORE TRUNCATE ON invoke.liquidacion_condicion
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_inmutable();

-- Del sistema, sin clave. Las horas mínimas en minutos enteros: la pantalla las carga como h:mm.
CREATE TABLE invoke.liquidacion_parametros (
  id                 bigserial PRIMARY KEY,
  desde              date NOT NULL,
  jornal_minimo      numeric NOT NULL CHECK (jornal_minimo >= 0 AND jornal_minimo = round(jornal_minimo, 2)),
  jornal_calificado  numeric NOT NULL CHECK (jornal_calificado >= 0 AND jornal_calificado = round(jornal_calificado, 2)),
  minimo_semana_min  integer NOT NULL CHECK (minimo_semana_min BETWEEN 0 AND 1440),
  minimo_finde_min   integer NOT NULL CHECK (minimo_finde_min BETWEEN 0 AND 1440),
  creado_por         text NOT NULL REFERENCES invoke.usuario,
  creado_en          timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX liquidacion_parametros_idx ON invoke.liquidacion_parametros (desde DESC, id DESC);
CREATE TRIGGER liquidacion_parametros_inmutable BEFORE UPDATE OR DELETE ON invoke.liquidacion_parametros
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();
CREATE TRIGGER liquidacion_parametros_inmutable_truncate BEFORE TRUNCATE ON invoke.liquidacion_parametros
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_inmutable();

-- ═════════════════════════════ F. Estado del mes: sale solo de los eventos ═════════════════════════════

-- El cierre vigente de un mes: el del último liquidacion_cerrada o liquidacion_reabierta de ese mes (por id). Si el
-- último es un cierre, su cabecera (datos.cierre_id); si es una reapertura, o no hay ninguno, NULL.
CREATE FUNCTION invoke.liquidacion_cierre_vigente(p_mes date) RETURNS bigint
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN e.tipo = 'liquidacion_cerrada' THEN (e.datos ->> 'cierre_id')::bigint END
  FROM invoke.evento e
  WHERE e.tipo IN ('liquidacion_cerrada', 'liquidacion_reabierta') AND (e.datos ->> 'mes')::date = p_mes
  ORDER BY e.id DESC
  LIMIT 1
$$;

-- El último mes cerrado (su día 1), o NULL. Los cerrados son siempre un tramo contiguo: se reabre solo el último.
CREATE FUNCTION invoke.liquidacion_ultimo_cerrado() RETURNS date
LANGUAGE sql STABLE AS $$
  SELECT max(m.mes)
  FROM (SELECT DISTINCT (e.datos ->> 'mes')::date AS mes FROM invoke.evento e WHERE e.tipo = 'liquidacion_cerrada') m
  WHERE invoke.liquidacion_cierre_vigente(m.mes) IS NOT NULL
$$;

-- El primer mes que se cerró alguna vez, aunque después se haya reabierto (el log no cambia): la liquidación empieza
-- ahí. Antes de ese mes no hay cierre posible. NULL si nunca se cerró ninguno.
CREATE FUNCTION invoke.liquidacion_inicio() RETURNS date
LANGUAGE sql STABLE AS $$
  SELECT min((e.datos ->> 'mes')::date) FROM invoke.evento e WHERE e.tipo = 'liquidacion_cerrada'
$$;

-- Un monto en pesos como lo escribe el pedido: «$1.200,00», «−$230,00» (el menos tipográfico, U+2212). Para los motivos
-- de los ajustes, que la base escribe. to_char con «,» y «.» literales no depende de lc_numeric.
CREATE FUNCTION invoke.pesos_texto(p_monto numeric) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN round(p_monto, 2) < 0 THEN chr(8722) ELSE '' END || '$'
         || translate(to_char(abs(round(p_monto, 2)), 'FM999,999,999,999,990.00'), ',.', '.,')
$$;

-- ═════════════════════════════ G. El cálculo (R104.2) ═════════════════════════════
-- Sin SECURITY DEFINER, sin SET y sin GRANT: el planner las inlina en las de la pantalla y el cierre, que miran el rol.

-- Las horas logueadas de cada encuestador, día y estudio (DI-246). Es la columna logueado_s de
-- inactividad_por_dia (0045), con el mismo corte en la medianoche de p_zona, lo abierto contado hasta ahora y el mismo
-- redondeo por (día, participante, estudio), calculada solo con los pedazos de clase 'sesion' del reloj: el planner
-- poda las ramas de asignado e inactivo, que la liquidación no usa. Las sesiones de escucha no suman. Un test la
-- compara con inactividad_por_dia y con el informe de C99: si cambia una, tiene que cambiar la otra.
CREATE FUNCTION invoke.logueado_por_dia(p_desde date, p_hasta date, p_zona text)
RETURNS TABLE (dia date, participante_id bigint, estudio_id bigint, logueado_s integer)
LANGUAGE sql STABLE AS $$
  WITH dias AS (
    SELECT d::date AS dia, d AT TIME ZONE p_zona AS t0, (d + interval '1 day') AT TIME ZONE p_zona AS t1
    FROM generate_series(p_desde::timestamp, p_hasta::timestamp, interval '1 day') d
  ), lim AS (
    SELECT min(t0) AS t0, LEAST(max(t1), clock_timestamp()) AS t1 FROM dias
  ), t AS (
    SELECT r.* FROM lim, invoke.reloj_tramos(NULL, lim.t0, lim.t1) r WHERE lim.t0 < lim.t1 AND r.clase = 'sesion'
  )
  SELECT d.dia, t.participante_id, t.estudio_id,
         round(sum(EXTRACT(epoch FROM LEAST(t.hasta, d.t1) - GREATEST(t.desde, d.t0))))::int
  FROM dias d JOIN t ON t.hasta > d.t0 AND t.desde < d.t1
  GROUP BY d.dia, t.participante_id, t.estudio_id
$$;

-- Las completas de un período (DI-245): a lo sumo una por caso, la que cuentan clasificar_casos (0048) y las cuotas.
-- 1. Casos candidatos: los que tienen un intento clasificado en el período (origen encuestador o sistema).
-- 2. De esos casos, todas sus disposiciones de encuesta, de cualquier fecha (lo que vale es lo que se sabe hoy), sin
--    las anteriores a la última reapertura de un Fuera de Cuota (C100).
-- 3. La vigente: la de mayor posición (una corrección de C60 ocupa el lugar del intento que corrige) y, con la misma,
--    la de mayor id. Cuenta si es C en el diccionario del estudio y no agenda.
-- 4. Se acredita al intento: si la vigente es una promoción (sin encuestador), al intento vigente justo antes de ella
--    (pos_previa); si no, al de su posición (en una corrección, el intento corregido). El encuestador es el de ese
--    intento y el día, el de su clasificación en p_zona (la zona del sistema). Nunca quien corrigió o promovió.
-- 5. Queda si ese intento se clasificó en el período.
-- p_casos y p_participantes acotan (los ajustes de un mes cerrado); NULL, todos.
CREATE FUNCTION invoke.liquidacion_completas(p_desde date, p_hasta date, p_zona text, p_casos bigint[] DEFAULT NULL,
                                             p_participantes bigint[] DEFAULT NULL)
RETURNS TABLE (caso_id bigint, estudio_id bigint, participante_id bigint, dia date, intento_id bigint,
               vigente_id bigint, origen text)
LANGUAGE sql STABLE AS $$
  WITH lim AS (
    SELECT p_desde::timestamp AT TIME ZONE p_zona AS t0, (p_hasta + 1)::timestamp AT TIME ZONE p_zona AS t1
  ), cand AS (
    SELECT DISTINCT e.caso_id FROM lim, invoke.evento e
    WHERE e.tipo = 'disposicion_encuesta' AND e.ocurrido_en >= lim.t0 AND e.ocurrido_en < lim.t1
      AND COALESCE(e.datos ->> 'origen', 'encuestador') IN ('encuestador', 'sistema')
      AND (p_casos IS NULL OR e.caso_id = ANY (p_casos))
      AND (p_participantes IS NULL OR e.participante_id = ANY (p_participantes))
  ), ev AS MATERIALIZED (
    SELECT e.id, e.caso_id, e.estudio_id, e.participante_id, e.ocurrido_en, e.datos,
           invoke.posicion_disp_enc(e.id, e.datos) AS pos
    FROM cand JOIN invoke.evento e ON e.caso_id = cand.caso_id AND e.tipo = 'disposicion_encuesta'
  ), reab AS (
    SELECT r.caso_id, max(r.id) AS id
    FROM cand JOIN invoke.evento r ON r.caso_id = cand.caso_id AND r.tipo = 'caso_recalculado'
    WHERE r.datos ->> 'accion' = 'reabierto' AND r.datos ->> 'motivo' = 'fuera_de_cuota'
    GROUP BY r.caso_id
  ), ev2 AS (
    SELECT ev.*, (max(ARRAY[ev.pos, ev.id]) OVER (PARTITION BY ev.caso_id ORDER BY ev.id
                                                ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING))[1] AS pos_previa
    FROM ev LEFT JOIN reab ON reab.caso_id = ev.caso_id
    WHERE reab.id IS NULL OR ev.id > reab.id
  ), vig AS (
    SELECT DISTINCT ON (ev2.caso_id) ev2.* FROM ev2 ORDER BY ev2.caso_id, ev2.pos DESC, ev2.id DESC
  ), c AS (
    SELECT vig.*, CASE WHEN vig.datos ->> 'origen' = 'promocion' THEN vig.pos_previa ELSE vig.pos END AS slot
    FROM vig
    JOIN invoke.estudio est ON est.id = vig.estudio_id
    JOIN invoke.disposicion_encuesta de ON de.version_diccionario = est.version_diccionario
                                       AND de.codigo = (vig.datos ->> 'codigo')::smallint
    WHERE de.simbolo = 'C' AND de.efecto_caso <> 'agendar'
  )
  SELECT c.caso_id, c.estudio_id, b.participante_id, (b.ocurrido_en AT TIME ZONE p_zona)::date, b.id, c.id,
         COALESCE(c.datos ->> 'origen', 'encuestador')
  FROM c CROSS JOIN lim
  JOIN ev b ON b.id = c.slot
  WHERE b.ocurrido_en >= lim.t0 AND b.ocurrido_en < lim.t1
    AND (p_participantes IS NULL OR b.participante_id = ANY (p_participantes))
$$;

-- La regla (R104.2), con las mismas columnas que guarda el cierre. Una fila 'estudio' por encuestador, día y estudio
-- con completas o con horas, y una fila 'dia' por encuestador y día, todo con lo vigente ese día (la vigencia de mayor
-- desde <= día y, con el mismo desde, la de mayor id):
--   * 'estudio': por_casos = completas × valor del caso × (1 + (% antigüedad + % idiomas) / 100), sin redondear (los
--     sobreprecios se suman entre sí). Sin valor cargado, valor_caso es NULL y la fila suma 0: es el aviso y bloquea
--     el cierre.
--   * 'dia': por_casos = la suma redondeada al centavo (DI-247). calificado = tuvo tiempo logueado, por poco que sea,
--     en un estudio calificado. Solo para un fijo con parámetros vigentes: el mínimo de horas (de fin de semana el
--     sábado y el domingo, de semana los demás días, feriados incluidos), el jornal que aplica (común o calificado) y
--     el complemento = jornal − por casos si las horas llegan al mínimo y lo cobrado no llega al jornal. total = por
--     casos + complemento.
--   * Sin condición cargada: condicion NULL, se liquida como variable y sin sobreprecios. Un fijo sin parámetros
--     vigentes: jornal NULL y complemento 0 (aviso, y bloquea el cierre).
-- Solo encuestadores con usuario: un agente no se liquida.
CREATE FUNCTION invoke.liquidacion_calculo(p_desde date, p_hasta date, p_zona text, p_participantes bigint[] DEFAULT NULL)
RETURNS TABLE (clase text, participante_id bigint, usuario_uid text, dia date, estudio_id bigint, condicion text,
               pct_antiguedad numeric, pct_idiomas numeric, completas integer, valor_caso numeric, calificado boolean,
               por_casos numeric, logueado_s integer, minimo_horas_s integer, jornal_tipo text, jornal numeric,
               complemento numeric, total numeric)
LANGUAGE sql STABLE AS $$
  WITH comp AS (
    SELECT c.participante_id, c.dia, c.estudio_id, count(*)::int AS n
    FROM invoke.liquidacion_completas(p_desde, p_hasta, p_zona, NULL, p_participantes) c
    GROUP BY c.participante_id, c.dia, c.estudio_id
  ), hrs AS (
    SELECT h.participante_id, h.dia, h.estudio_id, h.logueado_s
    FROM invoke.logueado_por_dia(p_desde, p_hasta, p_zona) h
    WHERE h.logueado_s > 0 AND (p_participantes IS NULL OR h.participante_id = ANY (p_participantes))
  ), base AS (
    SELECT COALESCE(c.participante_id, h.participante_id) AS participante_id, COALESCE(c.dia, h.dia) AS dia,
           COALESCE(c.estudio_id, h.estudio_id) AS estudio_id, COALESCE(c.n, 0) AS n, COALESCE(h.logueado_s, 0) AS s
    FROM comp c
    FULL JOIN hrs h ON h.participante_id = c.participante_id AND h.dia = c.dia AND h.estudio_id = c.estudio_id
  ), lin AS (
    SELECT p.usuario_uid, b.participante_id, b.dia, b.estudio_id, b.n, b.s, cond.condicion,
           COALESCE(cond.pct_antiguedad, 0) AS pa, COALESCE(cond.pct_idiomas, 0) AS pi,
           v.valor_caso, COALESCE(v.calificado, false) AS calificado
    FROM base b
    JOIN invoke.participante p ON p.id = b.participante_id AND p.tipo = 'encuestador_webrtc' AND p.usuario_uid IS NOT NULL
    LEFT JOIN LATERAL (SELECT x.valor_caso, x.calificado FROM invoke.liquidacion_valor_estudio x
                       WHERE x.estudio_id = b.estudio_id AND x.desde <= b.dia
                       ORDER BY x.desde DESC, x.id DESC LIMIT 1) v ON true
    LEFT JOIN LATERAL (SELECT x.condicion, x.pct_antiguedad, x.pct_idiomas FROM invoke.liquidacion_condicion x
                       WHERE x.usuario_uid = p.usuario_uid AND x.desde <= b.dia
                       ORDER BY x.desde DESC, x.id DESC LIMIT 1) cond ON true
  ), lin2 AS (
    SELECT l.*, COALESCE(l.n * l.valor_caso * (1 + (l.pa + l.pi) / 100), 0) AS por_casos FROM lin l
  ), d AS (
    SELECT l.usuario_uid, l.participante_id, l.dia, min(l.condicion) AS condicion, max(l.pa) AS pa, max(l.pi) AS pi,
           sum(l.n)::int AS n, round(sum(l.por_casos), 2) AS por_casos, sum(l.s)::int AS s,
           bool_or(l.calificado AND l.s > 0) AS calificado
    FROM lin2 l
    GROUP BY l.usuario_uid, l.participante_id, l.dia
  ), dm AS (
    SELECT d.*, m.minimo_s, m.jornal, m.jornal_tipo,
           CASE WHEN d.s >= m.minimo_s AND d.por_casos < m.jornal THEN m.jornal - d.por_casos ELSE 0 END AS complemento
    FROM d
    LEFT JOIN LATERAL (
      SELECT 60 * CASE WHEN EXTRACT(isodow FROM d.dia) IN (6, 7) THEN x.minimo_finde_min ELSE x.minimo_semana_min END AS minimo_s,
             CASE WHEN d.calificado THEN x.jornal_calificado ELSE x.jornal_minimo END AS jornal,
             CASE WHEN d.calificado THEN 'calificado' ELSE 'comun' END AS jornal_tipo
      FROM invoke.liquidacion_parametros x
      WHERE d.condicion = 'fijo' AND x.desde <= d.dia
      ORDER BY x.desde DESC, x.id DESC LIMIT 1) m ON true
  )
  SELECT 'estudio'::text, l.participante_id, l.usuario_uid, l.dia, l.estudio_id, l.condicion, l.pa, l.pi, l.n,
         l.valor_caso, l.calificado, l.por_casos, l.s, NULL::integer, NULL::text, NULL::numeric, NULL::numeric,
         NULL::numeric
  FROM lin2 l
  UNION ALL
  SELECT 'dia'::text, m.participante_id, m.usuario_uid, m.dia, NULL::bigint, m.condicion, m.pa, m.pi, m.n, NULL::numeric,
         m.calificado, m.por_casos, m.s, m.minimo_s, m.jornal_tipo, m.jornal, COALESCE(m.complemento, 0),
         m.por_casos + COALESCE(m.complemento, 0)
  FROM dm m
$$;

-- ═════════════════════════════ H. Configuración (R104.1, DI-248) ═════════════════════════════

-- La regla del desde, igual para las tres: nunca en un mes cerrado; hoy (en p_zona) o después, salvo antes de la
-- primera vigencia de esa clave (la carga inicial del despliegue: solo llena días que nunca tuvieron valor, así que no
-- cambia ningún día ya valorizado). Interna: la llaman las configurar_*, que corren como el dueño.
CREATE FUNCTION invoke.liquidacion_validar_desde(p_desde date, p_primera date, p_zona text) RETURNS void
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_hoy     date := (clock_timestamp() AT TIME ZONE p_zona)::date;
  v_cerrado date := invoke.liquidacion_ultimo_cerrado();
BEGIN
  IF p_desde IS NULL THEN
    RAISE EXCEPTION 'falta la fecha desde la que rige';
  END IF;
  IF v_cerrado IS NOT NULL AND p_desde < (v_cerrado + interval '1 month')::date THEN
    RAISE EXCEPTION '% cae en un mes cerrado', to_char(p_desde, 'DD/MM/YYYY');
  END IF;
  IF p_desde < v_hoy AND p_primera IS NOT NULL AND p_desde >= p_primera THEN
    RAISE EXCEPTION 'una vigencia nueva empieza hoy (%) o después', to_char(v_hoy, 'DD/MM/YYYY');
  END IF;
END $$;

CREATE FUNCTION invoke.configurar_valor_estudio(p_uid text, p_estudio bigint, p_desde date, p_valor numeric,
                                                p_calificado boolean, p_zona text) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_id      bigint;
  v_corrige bigint;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración configura la liquidación' USING ERRCODE = 'insufficient_privilege';
  END IF;
  -- El mismo candado que el cierre: una vigencia no se cuela en un mes que se está cerrando.
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.liquidacion', 0));
  IF NOT EXISTS (SELECT 1 FROM invoke.estudio WHERE id = p_estudio) THEN
    RAISE EXCEPTION 'estudio inexistente: %', p_estudio;
  END IF;
  PERFORM invoke.liquidacion_validar_desde(
    p_desde, (SELECT min(v.desde) FROM invoke.liquidacion_valor_estudio v WHERE v.estudio_id = p_estudio), p_zona);
  SELECT max(v.id) INTO v_corrige FROM invoke.liquidacion_valor_estudio v
  WHERE v.estudio_id = p_estudio AND v.desde = p_desde;
  INSERT INTO invoke.liquidacion_valor_estudio (estudio_id, desde, valor_caso, calificado, creado_por)
  VALUES (p_estudio, p_desde, p_valor, p_calificado, p_uid)
  RETURNING id INTO v_id;
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('liquidacion_configurada', p_estudio, p_uid,
          jsonb_strip_nulls(jsonb_build_object('ambito', 'estudio', 'vigencia_id', v_id, 'desde', p_desde,
                                               'corrige', v_corrige)));
  RETURN v_id;
END $$;

CREATE FUNCTION invoke.configurar_condicion(p_uid text, p_usuario text, p_desde date, p_condicion text,
                                            p_antiguedad numeric, p_idiomas numeric, p_zona text) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_participante bigint;
  v_id           bigint;
  v_corrige      bigint;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración configura la liquidación' USING ERRCODE = 'insufficient_privilege';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.liquidacion', 0));
  IF NOT EXISTS (SELECT 1 FROM invoke.usuario WHERE uid = p_usuario) THEN
    RAISE EXCEPTION 'usuario inexistente: %', p_usuario;
  END IF;
  SELECT p.id INTO v_participante FROM invoke.participante p
  WHERE p.usuario_uid = p_usuario AND p.tipo <> 'agente_ia';
  IF v_participante IS NULL THEN
    RAISE EXCEPTION 'la condición de liquidación es de quien encuesta: este usuario no es encuestador ni supervisor';
  END IF;
  PERFORM invoke.liquidacion_validar_desde(
    p_desde, (SELECT min(c.desde) FROM invoke.liquidacion_condicion c WHERE c.usuario_uid = p_usuario), p_zona);
  SELECT max(c.id) INTO v_corrige FROM invoke.liquidacion_condicion c
  WHERE c.usuario_uid = p_usuario AND c.desde = p_desde;
  INSERT INTO invoke.liquidacion_condicion (usuario_uid, desde, condicion, pct_antiguedad, pct_idiomas, creado_por)
  VALUES (p_usuario, p_desde, p_condicion, p_antiguedad, p_idiomas, p_uid)
  RETURNING id INTO v_id;
  INSERT INTO invoke.evento (tipo, participante_id, autor, datos)
  VALUES ('liquidacion_configurada', v_participante, p_uid,
          jsonb_strip_nulls(jsonb_build_object('ambito', 'encuestador', 'vigencia_id', v_id, 'desde', p_desde,
                                               'uid', p_usuario, 'corrige', v_corrige)));
  RETURN v_id;
END $$;

CREATE FUNCTION invoke.configurar_parametros(p_uid text, p_desde date, p_jornal numeric, p_jornal_calificado numeric,
                                             p_min_semana integer, p_min_finde integer, p_zona text) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_id      bigint;
  v_corrige bigint;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración configura la liquidación' USING ERRCODE = 'insufficient_privilege';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.liquidacion', 0));
  PERFORM invoke.liquidacion_validar_desde(p_desde, (SELECT min(x.desde) FROM invoke.liquidacion_parametros x), p_zona);
  SELECT max(x.id) INTO v_corrige FROM invoke.liquidacion_parametros x WHERE x.desde = p_desde;
  INSERT INTO invoke.liquidacion_parametros (desde, jornal_minimo, jornal_calificado, minimo_semana_min,
                                             minimo_finde_min, creado_por)
  VALUES (p_desde, p_jornal, p_jornal_calificado, p_min_semana, p_min_finde, p_uid)
  RETURNING id INTO v_id;
  INSERT INTO invoke.evento (tipo, autor, datos)
  VALUES ('liquidacion_configurada', p_uid,
          jsonb_strip_nulls(jsonb_build_object('ambito', 'sistema', 'vigencia_id', v_id, 'desde', p_desde,
                                               'corrige', v_corrige)));
  RETURN v_id;
END $$;

-- Lo que muestran las pantallas de administración: hoy y el último mes cerrado (para que la web no use la fecha del
-- navegador), la primera vigencia, la vigente hoy y el historial (desde, valores, quién y cuándo), con su estado:
-- vigente, programada (empieza después de hoy), anterior o corregida (otra con el mismo desde la reemplazó).
-- p_clave: el id del estudio, el uid del usuario o NULL para el sistema.
CREATE FUNCTION invoke.liquidacion_historial(p_uid text, p_ambito text, p_clave text, p_zona text) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_hoy     date := (clock_timestamp() AT TIME ZONE p_zona)::date;
  v_estudio bigint;
  v_extra   jsonb := '{}'::jsonb;
  v_r       jsonb;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración ve la configuración de la liquidación' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF p_ambito = 'estudio' THEN
    v_estudio := p_clave::bigint;
    SELECT jsonb_build_object('codigo', e.codigo, 'nombre', e.nombre) INTO v_extra FROM invoke.estudio e WHERE e.id = v_estudio;
    IF v_extra IS NULL THEN
      RAISE EXCEPTION 'estudio inexistente: %', p_clave;
    END IF;
  ELSIF p_ambito = 'encuestador' THEN
    SELECT jsonb_build_object('nombre', u.nombre, 'participante_id', p.id) INTO v_extra
    FROM invoke.usuario u LEFT JOIN invoke.participante p ON p.usuario_uid = u.uid AND p.tipo <> 'agente_ia'
    WHERE u.uid = p_clave;
    IF v_extra IS NULL THEN
      RAISE EXCEPTION 'usuario inexistente: %', p_clave;
    END IF;
  ELSIF p_ambito IS DISTINCT FROM 'sistema' THEN
    RAISE EXCEPTION 'ámbito de liquidación desconocido: % (estudio, encuestador o sistema)', p_ambito;
  END IF;
  WITH v AS (
    SELECT x.id, x.desde, x.creado_por, x.creado_en,
           jsonb_build_object('valor_caso', x.valor_caso, 'calificado', x.calificado) AS valores
    FROM invoke.liquidacion_valor_estudio x WHERE p_ambito = 'estudio' AND x.estudio_id = v_estudio
    UNION ALL
    SELECT x.id, x.desde, x.creado_por, x.creado_en,
           jsonb_build_object('condicion', x.condicion, 'pct_antiguedad', x.pct_antiguedad, 'pct_idiomas', x.pct_idiomas)
    FROM invoke.liquidacion_condicion x WHERE p_ambito = 'encuestador' AND x.usuario_uid = p_clave
    UNION ALL
    SELECT x.id, x.desde, x.creado_por, x.creado_en,
           jsonb_build_object('jornal_minimo', x.jornal_minimo, 'jornal_calificado', x.jornal_calificado,
                              'minimo_semana_min', x.minimo_semana_min, 'minimo_finde_min', x.minimo_finde_min)
    FROM invoke.liquidacion_parametros x WHERE p_ambito = 'sistema'
  ), u AS (
    SELECT v.*, v.id = max(v.id) OVER (PARTITION BY v.desde) AS ultima FROM v
  ), vig AS (
    SELECT u.id FROM u WHERE u.ultima AND u.desde <= v_hoy ORDER BY u.desde DESC LIMIT 1
  )
  SELECT jsonb_build_object(
    'ambito', p_ambito, 'clave', p_clave, 'hoy', v_hoy, 'ultimo_cerrado', invoke.liquidacion_ultimo_cerrado(),
    'primera', (SELECT min(v.desde) FROM v),
    'vigente', (SELECT u.valores || jsonb_build_object('id', u.id, 'desde', u.desde) FROM u WHERE u.id = (SELECT id FROM vig)),
    'historial', COALESCE((
      SELECT jsonb_agg(u.valores || jsonb_build_object(
               'id', u.id, 'desde', u.desde, 'quien', COALESCE(us.nombre, u.creado_por), 'creado_por', u.creado_por,
               'creado_en', u.creado_en,
               'estado', CASE WHEN NOT u.ultima THEN 'corregida'
                              WHEN u.id = (SELECT id FROM vig) THEN 'vigente'
                              WHEN u.desde > v_hoy THEN 'programada'
                              ELSE 'anterior' END)
             ORDER BY u.desde DESC, u.id DESC)
      FROM u LEFT JOIN invoke.usuario us ON us.uid = u.creado_por), '[]'::jsonb)) || v_extra
  INTO v_r;
  RETURN v_r;
END $$;

-- La condición vigente hoy de cada usuario que encuesta (la columna «Liquidación» de Usuarios). Sin ninguna vigente
-- hoy se liquida como variable y sin sobreprecios, y configurada = false: la pantalla lo marca «Sin condición cargada».
CREATE FUNCTION invoke.liquidacion_condiciones(p_uid text, p_zona text)
RETURNS TABLE (usuario_uid text, nombre text, roles text[], condicion text, pct_antiguedad numeric,
               pct_idiomas numeric, desde date, configurada boolean)
LANGUAGE plpgsql STABLE AS $$
#variable_conflict use_column
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración ve la configuración de la liquidación' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN QUERY
  SELECT u.uid, u.nombre, u.roles, COALESCE(c.condicion, 'variable'), COALESCE(c.pct_antiguedad, 0::numeric),
         COALESCE(c.pct_idiomas, 0::numeric), c.desde, c.id IS NOT NULL
  FROM invoke.usuario u
  JOIN invoke.participante p ON p.usuario_uid = u.uid AND p.tipo <> 'agente_ia'
  LEFT JOIN LATERAL (
    SELECT l.id, l.condicion, l.pct_antiguedad, l.pct_idiomas, l.desde FROM invoke.liquidacion_condicion l
    WHERE l.usuario_uid = u.uid AND l.desde <= (clock_timestamp() AT TIME ZONE p_zona)::date
    ORDER BY l.desde DESC, l.id DESC
    LIMIT 1) c ON true
  ORDER BY u.nombre, u.uid;
END $$;

-- ═════════════════════════════ J. Lo que ve la sala (R104.3) ═════════════════════════════

-- Las líneas de un mes (el de p_mes; NULL, el actual en p_zona), con las columnas que guarda el cierre: 'dia' y
-- 'estudio' del cálculo y, con los ajustes, 'ajuste'. Un mes abierto se calcula al pedirlo, con lo que se sabe en ese
-- momento. p_participante acota a un encuestador (el detalle de una fila). p_cierre pide las líneas guardadas de un
-- cierre: todavía no hay ninguno.
CREATE FUNCTION invoke.liquidacion_mes(p_uid text, p_mes date, p_zona text, p_participante bigint DEFAULT NULL,
                                       p_cierre bigint DEFAULT NULL)
RETURNS TABLE (clase text, participante_id bigint, usuario_uid text, dia date, estudio_id bigint, condicion text,
               pct_antiguedad numeric, pct_idiomas numeric, completas integer, valor_caso numeric, calificado boolean,
               por_casos numeric, logueado_s integer, minimo_horas_s integer, jornal_tipo text, jornal numeric,
               complemento numeric, total numeric, mes_origen date, caso_id bigint, intento_id bigint,
               completas_delta integer, horas_delta_s integer, monto numeric, motivo text, causa_evento_id bigint)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_mes date := date_trunc('month', COALESCE(p_mes, (clock_timestamp() AT TIME ZONE p_zona)::date))::date;
BEGIN
  IF NOT invoke.puede_ver_liquidacion(p_uid) THEN
    RAISE EXCEPTION 'la liquidación la ven solo la supervisión y la administración' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF p_cierre IS NOT NULL THEN
    RAISE EXCEPTION 'cierre de liquidación inexistente: %', p_cierre;
  END IF;
  RETURN QUERY
  SELECT c.clase, c.participante_id, c.usuario_uid, c.dia, c.estudio_id, c.condicion, c.pct_antiguedad, c.pct_idiomas,
         c.completas, c.valor_caso, c.calificado, c.por_casos, c.logueado_s, c.minimo_horas_s, c.jornal_tipo, c.jornal,
         c.complemento, c.total, NULL::date, NULL::bigint, NULL::bigint, NULL::integer, NULL::integer, NULL::numeric,
         NULL::text, NULL::bigint
  FROM invoke.liquidacion_calculo(v_mes, (v_mes + interval '1 month' - interval '1 day')::date, p_zona,
                                  CASE WHEN p_participante IS NOT NULL THEN ARRAY[p_participante] END) c
  ORDER BY c.participante_id, c.dia, c.estudio_id NULLS FIRST;
END $$;

-- Lo que carga la pantalla, de un solo cálculo del mes: el mes, el actual (en p_zona) y los 24 últimos para el
-- selector; el estado (abierto o cerrado) y cuándo se calculó; una fila por encuestador con producción u horas
-- (condición del mes, completas, por casos, complementos, ajustes y total), los totales y los avisos: estudios con
-- completas y sin valor, encuestadores sin condición cargada y fijos sin parámetros del sistema vigentes. Todos los
-- montos los suma la base: la pantalla no suma nada.
CREATE FUNCTION invoke.liquidacion_resumen(p_uid text, p_mes date, p_zona text) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_actual date := date_trunc('month', clock_timestamp() AT TIME ZONE p_zona)::date;
  v_mes    date := COALESCE(date_trunc('month', p_mes)::date, v_actual);
  v_inicio date := invoke.liquidacion_inicio();
  v_r      jsonb;
BEGIN
  IF NOT invoke.puede_ver_liquidacion(p_uid) THEN
    RAISE EXCEPTION 'la liquidación la ven solo la supervisión y la administración' USING ERRCODE = 'insufficient_privilege';
  END IF;
  WITH l AS MATERIALIZED (
    SELECT * FROM invoke.liquidacion_mes(p_uid, v_mes, p_zona)
  ), por AS (
    SELECT l.participante_id,
           COALESCE(sum(l.completas) FILTER (WHERE l.clase = 'dia'), 0)::int AS completas,
           COALESCE(sum(l.por_casos) FILTER (WHERE l.clase = 'dia'), 0) AS por_casos,
           COALESCE(sum(l.complemento) FILTER (WHERE l.clase = 'dia'), 0) AS complementos,
           COALESCE(sum(l.monto) FILTER (WHERE l.clase = 'ajuste'), 0) AS ajustes,
           COALESCE(sum(l.total) FILTER (WHERE l.clase = 'dia'), 0) + COALESCE(sum(l.monto) FILTER (WHERE l.clase = 'ajuste'), 0) AS total,
           array_agg(DISTINCT l.condicion ORDER BY l.condicion) FILTER (WHERE l.clase = 'dia' AND l.condicion IS NOT NULL) AS conds,
           COALESCE(bool_or(l.clase = 'dia' AND l.condicion IS NULL), false) AS sin_condicion,
           COALESCE(bool_or(l.clase = 'dia' AND l.condicion = 'fijo' AND l.jornal IS NULL), false) AS fijo_sin_parametros
    FROM l GROUP BY l.participante_id
  ), filas AS (
    SELECT por.*, COALESCE(u.nombre, p.nombre) AS nombre, p.usuario_uid,
           CASE WHEN por.conds IS NULL THEN NULL ELSE array_to_string(por.conds, ' y ') END AS condicion
    FROM por
    JOIN invoke.participante p ON p.id = por.participante_id
    LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid
  ), sin_valor AS (
    SELECT l.estudio_id, sum(COALESCE(l.completas, 0) + COALESCE(abs(l.completas_delta), 0))::int AS completas
    FROM l WHERE l.clase IN ('estudio', 'ajuste') AND l.estudio_id IS NOT NULL AND l.valor_caso IS NULL
    GROUP BY l.estudio_id
    HAVING sum(COALESCE(l.completas, 0) + COALESCE(abs(l.completas_delta), 0)) > 0
  )
  SELECT jsonb_build_object(
    'mes', v_mes, 'mes_actual', v_actual, 'zona', p_zona, 'calculado_en', clock_timestamp(),
    'meses', (SELECT jsonb_agg(m.mes ORDER BY m.mes DESC) FROM (
                SELECT g::date AS mes FROM generate_series(v_actual - interval '23 months', v_actual, interval '1 month') g
                UNION SELECT v_mes) m),
    'estado', CASE WHEN invoke.liquidacion_cierre_vigente(v_mes) IS NULL THEN 'abierto' ELSE 'cerrado' END,
    'anterior_al_inicio', v_inicio IS NOT NULL AND v_mes < v_inicio,
    'filas', COALESCE((SELECT jsonb_agg(jsonb_build_object(
                'participante_id', f.participante_id, 'usuario_uid', f.usuario_uid, 'nombre', f.nombre,
                'condicion', f.condicion, 'sin_condicion', f.sin_condicion, 'completas', f.completas,
                'por_casos', f.por_casos, 'complementos', f.complementos, 'ajustes', f.ajustes, 'total', f.total)
              ORDER BY f.nombre, f.participante_id) FROM filas f), '[]'::jsonb),
    'totales', (SELECT jsonb_build_object(
                'encuestadores', count(*), 'completas', COALESCE(sum(f.completas), 0),
                'por_casos', COALESCE(sum(f.por_casos), 0), 'complementos', COALESCE(sum(f.complementos), 0),
                'ajustes', COALESCE(sum(f.ajustes), 0), 'total', COALESCE(sum(f.total), 0)) FROM filas f),
    'avisos', jsonb_build_object(
      'estudios_sin_valor', COALESCE((SELECT jsonb_agg(jsonb_build_object(
                'estudio_id', s.estudio_id, 'codigo', e.codigo, 'nombre', e.nombre, 'completas', s.completas)
              ORDER BY e.codigo) FROM sin_valor s JOIN invoke.estudio e ON e.id = s.estudio_id), '[]'::jsonb),
      'sin_condicion', COALESCE((SELECT jsonb_agg(jsonb_build_object('participante_id', f.participante_id, 'nombre', f.nombre)
              ORDER BY f.nombre, f.participante_id) FROM filas f WHERE f.sin_condicion), '[]'::jsonb),
      'fijos_sin_parametros', COALESCE((SELECT jsonb_agg(jsonb_build_object('participante_id', f.participante_id, 'nombre', f.nombre)
              ORDER BY f.nombre, f.participante_id) FROM filas f WHERE f.fijo_sin_parametros), '[]'::jsonb)))
  INTO v_r;
  RETURN v_r;
END $$;

-- ═════════════════════════════ K. Los hechos de la liquidación (DI-249) ═════════════════════════════

-- Hechos sin caso ni llamada, con autor de la administración. liquidacion_configurada: solo con una vigencia real de
-- ese autor, en la tabla de su ámbito, con su misma clave y su mismo desde, un solo hecho por vigencia, y sin montos
-- (las claves de datos son exactamente las que dejan las configurar_*). Así solo la escriben esas funciones.
CREATE FUNCTION invoke.tg_evento_liquidacion() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  d         jsonb := NEW.datos;
  v_ambito  text;
  v_id      bigint;
  v_desde   date;
  v_ok      boolean;
  v_previa  bigint;
BEGIN
  IF NEW.caso_id IS NOT NULL OR NEW.llamada_id IS NOT NULL THEN
    RAISE EXCEPTION 'la liquidación es un hecho sin caso ni llamada' USING ERRCODE = 'check_violation';
  END IF;
  IF NOT invoke.es_administrador(NEW.autor) THEN
    RAISE EXCEPTION 'solo la administración configura la liquidación' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF NEW.tipo = 'liquidacion_configurada' THEN
    IF jsonb_typeof(d) IS DISTINCT FROM 'object'
       OR EXISTS (SELECT 1 FROM jsonb_object_keys(d) k WHERE k NOT IN ('ambito', 'vigencia_id', 'desde', 'uid', 'corrige'))
       OR jsonb_typeof(d -> 'vigencia_id') IS DISTINCT FROM 'number'
       OR jsonb_typeof(d -> 'desde') IS DISTINCT FROM 'string'
       OR (d ? 'corrige' AND jsonb_typeof(d -> 'corrige') IS DISTINCT FROM 'number') THEN
      RAISE EXCEPTION 'liquidacion_configurada lleva solo ámbito, vigencia, desde, uid y corrige: los valores quedan en su tabla'
        USING ERRCODE = 'check_violation';
    END IF;
    v_ambito := d ->> 'ambito';
    v_id := (d ->> 'vigencia_id')::bigint;
    v_desde := (d ->> 'desde')::date;
    IF v_ambito = 'estudio' THEN
      v_ok := NEW.estudio_id IS NOT NULL AND NEW.participante_id IS NULL AND NOT d ? 'uid'
              AND EXISTS (SELECT 1 FROM invoke.liquidacion_valor_estudio x
                          WHERE x.id = v_id AND x.creado_por = NEW.autor AND x.estudio_id = NEW.estudio_id AND x.desde = v_desde);
      SELECT max(x.id) INTO v_previa FROM invoke.liquidacion_valor_estudio x
      WHERE x.estudio_id = NEW.estudio_id AND x.desde = v_desde AND x.id < v_id;
    ELSIF v_ambito = 'encuestador' THEN
      v_ok := NEW.estudio_id IS NULL
              AND EXISTS (SELECT 1 FROM invoke.liquidacion_condicion x
                          JOIN invoke.participante p ON p.usuario_uid = x.usuario_uid AND p.tipo <> 'agente_ia'
                          WHERE x.id = v_id AND x.creado_por = NEW.autor AND x.usuario_uid = d ->> 'uid'
                            AND x.desde = v_desde AND p.id = NEW.participante_id);
      SELECT max(x.id) INTO v_previa FROM invoke.liquidacion_condicion x
      WHERE x.usuario_uid = d ->> 'uid' AND x.desde = v_desde AND x.id < v_id;
    ELSIF v_ambito = 'sistema' THEN
      v_ok := NEW.estudio_id IS NULL AND NEW.participante_id IS NULL AND NOT d ? 'uid'
              AND EXISTS (SELECT 1 FROM invoke.liquidacion_parametros x
                          WHERE x.id = v_id AND x.creado_por = NEW.autor AND x.desde = v_desde);
      SELECT max(x.id) INTO v_previa FROM invoke.liquidacion_parametros x WHERE x.desde = v_desde AND x.id < v_id;
    ELSE
      v_ok := false;
    END IF;
    IF NOT v_ok OR (d ->> 'corrige')::bigint IS DISTINCT FROM v_previa THEN
      RAISE EXCEPTION 'liquidacion_configurada no corresponde a una vigencia cargada por % en ese ámbito', NEW.autor
        USING ERRCODE = 'check_violation';
    END IF;
    IF EXISTS (SELECT 1 FROM invoke.evento e
               WHERE e.tipo = 'liquidacion_configurada' AND e.datos ->> 'ambito' = v_ambito
                 AND (e.datos ->> 'vigencia_id')::bigint = v_id) THEN
      RAISE EXCEPTION 'la vigencia % ya tiene su liquidacion_configurada', v_id USING ERRCODE = 'check_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER evento_validar_liquidacion BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('liquidacion_configurada'))
  EXECUTE FUNCTION invoke.tg_evento_liquidacion();

-- ═════════════════════════════ L. Quién ejecuta como el dueño ═════════════════════════════
-- Las de las pantallas y el disparador leen y escriben tablas sin GRANT; cada una mira el rol antes (R104.6). Las
-- internas (liquidacion_validar_desde, liquidacion_cierre_vigente, liquidacion_ultimo_cerrado, liquidacion_inicio,
-- pesos_texto y las del cálculo: logueado_por_dia, liquidacion_completas, liquidacion_calculo) no llevan GRANT: las
-- llaman estas, que ya corren como el dueño. Las de la sala con jit apagado: compilar el plan cuesta más que correrlo.
ALTER FUNCTION invoke.puede_ver_liquidacion(text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.configurar_valor_estudio(text, bigint, date, numeric, boolean, text)
  SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.configurar_condicion(text, text, date, text, numeric, numeric, text)
  SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.configurar_parametros(text, date, numeric, numeric, integer, integer, text)
  SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.liquidacion_historial(text, text, text, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.liquidacion_condiciones(text, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.liquidacion_mes(text, date, text, bigint, bigint)
  SECURITY DEFINER SET search_path = invoke, pg_temp SET jit = off;
ALTER FUNCTION invoke.liquidacion_resumen(text, date, text) SECURITY DEFINER SET search_path = invoke, pg_temp SET jit = off;
ALTER FUNCTION invoke.tg_evento_liquidacion() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ═════════════════════════════ M. Accesos (también en db/accesos_esperados.txt) ═════════════════════════════
-- Solo invoke_app y solo EXECUTE: ninguno sobre las tablas ni las secuencias, ninguno a invoke_lectura.
GRANT EXECUTE ON FUNCTION invoke.puede_ver_liquidacion(text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.configurar_valor_estudio(text, bigint, date, numeric, boolean, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.configurar_condicion(text, text, date, text, numeric, numeric, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.configurar_parametros(text, date, numeric, numeric, integer, integer, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_historial(text, text, text, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_condiciones(text, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_mes(text, date, text, bigint, bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_resumen(text, date, text) TO invoke_app;

-- ═════════════════════════════ N. Hechos: el tipo nuevo (último, NOT VALID) ═════════════════════════════
-- La lista de 0048 más liquidacion_configurada (R104.1). NOT VALID y al final, como en la 0046, la 0047 y la 0048: no
-- recorre el log con las escrituras frenadas; el VALIDATE va aparte en la guía.
ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check;
ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check CHECK (tipo IN (
  'muestra_cargada', 'caso_creado', 'telefono_agregado',
  'caso_asignado', 'caso_liberado',
  'llamada_originada', 'llamada_timbrando', 'llamada_atendida', 'amd_resultado',
  'llamada_conectada', 'llamada_abandonada', 'llamada_descartada', 'llamada_finalizada',
  'grabacion', 'grabacion_subida', 'disposicion_telefono', 'reclasificacion_amd',
  'encuesta_iniciada', 'pantalla', 'disposicion_encuesta', 'reagendada',
  'sesion_iniciada', 'estado_participante', 'sesion_finalizada',
  'audio_conectado', 'audio_desconectado', 'prueba_audio',
  'escucha_iniciada', 'escucha_finalizada',
  'caso_cerrado', 'pacer_ajuste', 'estudio_modificado', 'cuota_excedida',
  'discado_prohibido', 'prueba_discado', 'prueba_discado_resultado',
  'reserva_liberada', 'usuario_desactivado', 'usuario_reactivado',
  'caso_reservado',
  'descarga_pedida', 'descarga_reintentada', 'descarga_lista', 'descarga_fallida', 'descarga_enlace',
  'guia_activada', 'guia_desactivada',
  'caso_nota', 'detalle_llamadas_descargado',
  'aviso_confirmado', 'respuesta_descartada', 'cuestionario_importado',
  'lista_negra_reporte', 'lista_negra_validada', 'lista_negra_descartada', 'lista_negra_baja',
  'inactividad_iniciada', 'inactividad_terminada', 'suplente_activado',
  'limpieza_fuera_de_recorrido',
  'auditoria_consultada', 'auditoria_descargada',
  'recalculo_iniciado', 'caso_recalculado', 'recalculo_terminado',
  'liquidacion_configurada')) NOT VALID;
