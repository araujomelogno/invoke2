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
-- R104.4, cierre, ajustes y reapertura (DI-251, DI-252, DI-253):
--
-- * `cerrar_liquidacion` guarda, de una sola foto, las líneas del mes (las mismas que se ven abierto), las completas
--   pagadas y el hecho `liquidacion_cerrada` con quién y los totales confirmados, en tres tablas protegidas como
--   `invoke.respuesta` (`liquidacion_cierre`, `liquidacion_linea`, `liquidacion_completa`), sin GRANT. Solo un mes
--   terminado, en orden (el primer cierre es libre) y sin estudios con completas y sin valor ni fijos sin parámetros.
-- * El estado del mes sale solo de los hechos `liquidacion_cerrada` y `liquidacion_reabierta`. Un mes cerrado devuelve
--   lo guardado; lo que cambia después (una corrección, una promoción, horas que cierran tarde) entra como ajuste en el
--   primer mes abierto (`liquidacion_ajustes`): una fila por intento y una de resto por día, con su motivo. Se
--   recalculan mientras ese mes está abierto y quedan guardados al cerrarlo.
-- * `reabrir_liquidacion`: solo el último mes cerrado, con motivo y el total cerrado; no borra nada.
--
-- R104.5, la descarga (DI-254): `registrar_liquidacion_descargada` decide el estado de lo que se baja (el mes abierto,
-- su cierre vigente o un cierre anterior, aunque se haya reabierto) y deja el hecho `liquidacion_descargada` con quién,
-- qué mes, qué estado y qué formato, sin montos. Lo que se baja sale de `liquidacion_resumen` y `liquidacion_mes` con
-- ese mismo cierre: el Excel y el CSV dicen lo mismo que la pantalla. P1 (DI-255): lo cobrado en la card del puesto
-- es el total de su fila en `liquidacion_resumen`.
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
-- Montos en pesos con dos decimales y con tope: en numeric, NaN e Infinity pasan «>= 0» y «= round(x, 2)», pero
-- ordenan arriba de cualquier número, así que el BETWEEN los deja afuera (un NaN volvería NaN todo el mes).

CREATE TABLE invoke.liquidacion_valor_estudio (
  id          bigserial PRIMARY KEY,
  estudio_id  bigint NOT NULL REFERENCES invoke.estudio,
  desde       date NOT NULL,
  valor_caso  numeric NOT NULL CHECK (valor_caso BETWEEN 0 AND 999999999999.99 AND valor_caso = round(valor_caso, 2)),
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
  jornal_minimo      numeric NOT NULL
                     CHECK (jornal_minimo BETWEEN 0 AND 999999999999.99 AND jornal_minimo = round(jornal_minimo, 2)),
  jornal_calificado  numeric NOT NULL
                     CHECK (jornal_calificado BETWEEN 0 AND 999999999999.99 AND jornal_calificado = round(jornal_calificado, 2)),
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

-- ═════════════════════════════ E. Los hechos del cierre (R104.4, DI-251) ═════════════════════════════
-- Protegidas como invoke.respuesta (ni UPDATE ni DELETE, aunque alguien tenga el privilegio) y además contra TRUNCATE,
-- como evento. Sin ningún GRANT: las escribe solo cerrar_liquidacion y las leen las funciones de la pantalla, que miran
-- el rol. Un mes reabierto no se borra: volver a cerrarlo agrega otra cabecera con sus líneas.

-- La cabecera: un cierre de un mes, con la zona en que se cortaron los días (los ajustes de ese mes se recalculan con
-- ella aunque INVOKE_TZ cambie), quién y cuándo, y los totales que se confirmaron.
CREATE TABLE invoke.liquidacion_cierre (
  id             bigserial PRIMARY KEY,
  mes            date NOT NULL CHECK (mes = date_trunc('month', mes)::date),
  zona           text NOT NULL,
  cerrado_por    text NOT NULL REFERENCES invoke.usuario,
  cerrado_en     timestamptz NOT NULL DEFAULT clock_timestamp(),
  encuestadores  integer NOT NULL CHECK (encuestadores >= 0),
  total          numeric NOT NULL CHECK (total = round(total, 2)),
  total_dias     numeric NOT NULL CHECK (total_dias = round(total_dias, 2)),
  total_ajustes  numeric NOT NULL CHECK (total_ajustes = round(total_ajustes, 2)),
  CHECK (total = total_dias + total_ajustes)
);
CREATE INDEX liquidacion_cierre_mes_idx ON invoke.liquidacion_cierre (mes, id);
CREATE TRIGGER liquidacion_cierre_inmutable BEFORE UPDATE OR DELETE ON invoke.liquidacion_cierre
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();
CREATE TRIGGER liquidacion_cierre_inmutable_truncate BEFORE TRUNCATE ON invoke.liquidacion_cierre
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_inmutable();

-- Las líneas: las mismas columnas que da liquidacion_calculo ('estudio' por encuestador, día y estudio; 'dia' por
-- encuestador y día) más las de los ajustes que el mes trajo de meses cerrados antes ('ajuste': el día de origen, el
-- caso y el intento, cuántas completas y cuántos segundos cambiaron, el monto, el motivo, el evento que lo causó y la
-- disposición vigente que refleja). El cierre es un INSERT … SELECT de lo que se ve: un mes cerrado devuelve estas filas
-- tal cual, iguales a las que daba abierto.
CREATE TABLE invoke.liquidacion_linea (
  id               bigserial PRIMARY KEY,
  cierre_id        bigint NOT NULL REFERENCES invoke.liquidacion_cierre,
  clase            text NOT NULL CHECK (clase IN ('estudio', 'dia', 'ajuste')),
  participante_id  bigint NOT NULL REFERENCES invoke.participante,
  usuario_uid      text NOT NULL,
  dia              date NOT NULL,
  estudio_id       bigint REFERENCES invoke.estudio,
  condicion        text CHECK (condicion IN ('fijo', 'variable')),
  pct_antiguedad   numeric,
  pct_idiomas      numeric,
  completas        integer,
  valor_caso       numeric,
  calificado       boolean,
  por_casos        numeric,
  logueado_s       integer,
  minimo_horas_s   integer,
  jornal_tipo      text CHECK (jornal_tipo IN ('comun', 'calificado')),
  jornal           numeric,
  complemento      numeric,
  total            numeric CHECK (total = round(total, 2)),
  mes_origen       date,
  caso_id          bigint,
  intento_id       bigint,
  completas_delta  integer,
  horas_delta_s    integer,
  monto            numeric CHECK (monto = round(monto, 2)),
  motivo           text,
  causa_evento_id  bigint,
  vigente_id       bigint,
  CHECK (clase <> 'estudio' OR (estudio_id IS NOT NULL AND total IS NULL AND monto IS NULL)),
  CHECK (clase <> 'dia' OR (estudio_id IS NULL AND total IS NOT NULL AND monto IS NULL)),
  CHECK (clase <> 'ajuste' OR (mes_origen IS NOT NULL AND monto IS NOT NULL AND motivo IS NOT NULL AND total IS NULL))
);
CREATE INDEX liquidacion_linea_cierre_idx ON invoke.liquidacion_linea (cierre_id, participante_id, dia);
CREATE TRIGGER liquidacion_linea_inmutable BEFORE UPDATE OR DELETE ON invoke.liquidacion_linea
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();
CREATE TRIGGER liquidacion_linea_inmutable_truncate BEFORE TRUNCATE ON invoke.liquidacion_linea
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_inmutable();

-- Las completas que se pagaron en ese cierre, una por caso, con el intento al que se acreditaron y la disposición
-- vigente al cerrar. Es lo que se sabía: de acá salen los ajustes de cada caso que cambie después, con su motivo.
CREATE TABLE invoke.liquidacion_completa (
  cierre_id        bigint NOT NULL REFERENCES invoke.liquidacion_cierre,
  caso_id          bigint NOT NULL,
  intento_id       bigint NOT NULL,
  vigente_id       bigint NOT NULL,
  participante_id  bigint NOT NULL REFERENCES invoke.participante,
  estudio_id       bigint NOT NULL REFERENCES invoke.estudio,
  dia              date NOT NULL,
  origen           text NOT NULL,
  PRIMARY KEY (cierre_id, caso_id)
);
CREATE TRIGGER liquidacion_completa_inmutable BEFORE UPDATE OR DELETE ON invoke.liquidacion_completa
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();
CREATE TRIGGER liquidacion_completa_inmutable_truncate BEFORE TRUNCATE ON invoke.liquidacion_completa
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

-- El número de un cierre entre los de su mes (1 el primero; un mes reabierto y vuelto a cerrar tiene el 2): nombra la
-- descarga de un cierre anterior (liquidacion_2026-11_cerrada_cierre-1.xlsx, DI-254).
CREATE FUNCTION invoke.liquidacion_numero_cierre(p_cierre bigint) RETURNS integer
LANGUAGE sql STABLE AS $$
  SELECT count(*)::int FROM invoke.liquidacion_cierre c
  WHERE c.mes = (SELECT x.mes FROM invoke.liquidacion_cierre x WHERE x.id = p_cierre) AND c.id <= p_cierre
$$;

-- Un monto en pesos como lo escribe el pedido: «$1.200,00», «−$230,00» (el menos tipográfico, U+2212). Para los motivos
-- de los ajustes, que la base escribe. to_char con «,» y «.» literales no depende de lc_numeric.
CREATE FUNCTION invoke.pesos_texto(p_monto numeric) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN round(p_monto, 2) < 0 THEN chr(8722) ELSE '' END || '$'
         || translate(to_char(abs(round(p_monto, 2)), 'FM999,999,999,999,990.00'), ',.', '.,')
$$;

-- Lo mismo con el signo de un ajuste: «+$230,00», «−$230,00» (cero, «$0,00»).
CREATE FUNCTION invoke.pesos_con_signo(p_monto numeric) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN round(p_monto, 2) > 0 THEN '+' ELSE '' END || invoke.pesos_texto(p_monto)
$$;

-- Un mes en palabras, para los porqués del cierre y la reapertura: «noviembre de 2026» («Noviembre de 2026» al
-- principio de una frase). Sin to_char('TMMonth'), que depende de lc_time.
CREATE FUNCTION invoke.liquidacion_texto_mes(p_mes date, p_mayuscula boolean DEFAULT false) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN p_mayuscula THEN upper(left(m, 1)) || substr(m, 2) ELSE m END
  FROM (SELECT (ARRAY['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
                      'noviembre', 'diciembre'])[EXTRACT(month FROM p_mes)::int]
               || ' de ' || EXTRACT(year FROM p_mes)::int AS m) x
$$;

-- Segundos en horas, como la pantalla: «5 h», «3 h 30 min», «45 min» (los motivos de los ajustes de horas).
CREATE FUNCTION invoke.liquidacion_horas_texto(p_segundos integer) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN h = 0 AND m > 0 THEN m || ' min' WHEN m > 0 THEN h || ' h ' || m || ' min' ELSE h || ' h' END
  FROM (SELECT t / 60 AS h, t % 60 AS m FROM (SELECT round(GREATEST(COALESCE(p_segundos, 0), 0) / 60.0)::int AS t) x) y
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

-- ─────────── Los ajustes (R104.4, DI-252): lo que cambió de un mes cerrado entra en el primer mes abierto ───────────

-- El código de la disposición de encuesta vigente de un caso (la regla de liquidacion_completas y de clasificar_casos),
-- con lo que había hasta el evento p_hasta (NULL: hoy). Para las etiquetas de los motivos: «completa → rechazada».
CREATE FUNCTION invoke.liquidacion_codigo_vigente(p_caso bigint, p_hasta bigint DEFAULT NULL) RETURNS smallint
LANGUAGE sql STABLE AS $$
  SELECT (e.datos ->> 'codigo')::smallint
  FROM invoke.evento e
  WHERE e.caso_id = p_caso AND e.tipo = 'disposicion_encuesta' AND (p_hasta IS NULL OR e.id <= p_hasta)
    AND e.id > COALESCE((SELECT max(r.id) FROM invoke.evento r
                         WHERE r.caso_id = p_caso AND r.tipo = 'caso_recalculado' AND r.datos ->> 'accion' = 'reabierto'
                           AND r.datos ->> 'motivo' = 'fuera_de_cuota' AND (p_hasta IS NULL OR r.id <= p_hasta)), 0)
  ORDER BY invoke.posicion_disp_enc(e.id, e.datos) DESC, e.id DESC
  LIMIT 1
$$;

-- Las completas de un mes cerrado que cambiaron, entre los casos p_casos (los tocados desde la última foto):
-- * Lo que se sabía, K: las completas guardadas en su cierre vigente p_cierre, más y menos las que sumaron o restaron
--   los ajustes ya congelados de ese mes en los cierres vigentes posteriores (por caso e intento, el neto).
-- * Lo de hoy, C: liquidacion_completas del mes, con la zona de su cierre, de encuestadores que se liquidan.
-- Una fila −1 por cada (caso, intento) de K que ya no está en C y una +1 por cada uno de C que no estaba en K, con el
-- encuestador, el día y el estudio del intento y la disposición vigente que refleja (la de K en un −1, la de hoy en un
-- +1). Lo que no cambió no aparece.
CREATE FUNCTION invoke.liquidacion_cambios(p_cierre bigint, p_mes date, p_zona text, p_casos bigint[])
RETURNS TABLE (completas_delta integer, caso_id bigint, intento_id bigint, participante_id bigint, estudio_id bigint,
               dia date, vigente_id bigint)
LANGUAGE sql STABLE AS $$
  WITH cong AS (
    SELECT l.caso_id, l.intento_id, l.participante_id, l.estudio_id, l.dia, l.vigente_id, l.completas_delta, l.cierre_id
    FROM invoke.liquidacion_linea l
    JOIN invoke.liquidacion_cierre c ON c.id = l.cierre_id
    WHERE l.clase = 'ajuste' AND l.mes_origen = p_mes AND l.caso_id = ANY (p_casos) AND l.completas_delta <> 0
      AND c.mes > p_mes AND c.id = invoke.liquidacion_cierre_vigente(c.mes)
  ), k AS (
    SELECT x.caso_id, x.intento_id, x.participante_id, x.estudio_id, x.dia,
           (array_agg(x.vigente_id ORDER BY x.orden DESC))[1] AS vigente_id
    FROM (SELECT lc.caso_id, lc.intento_id, lc.participante_id, lc.estudio_id, lc.dia, lc.vigente_id, 1 AS n,
                 0::bigint AS orden
          FROM invoke.liquidacion_completa lc WHERE lc.cierre_id = p_cierre AND lc.caso_id = ANY (p_casos)
          UNION ALL
          SELECT g.caso_id, g.intento_id, g.participante_id, g.estudio_id, g.dia, g.vigente_id, g.completas_delta,
                 g.cierre_id
          FROM cong g) x
    GROUP BY x.caso_id, x.intento_id, x.participante_id, x.estudio_id, x.dia
    HAVING sum(x.n) > 0
  ), c AS (
    SELECT c.* FROM invoke.liquidacion_completas(p_mes, (p_mes + interval '1 month' - interval '1 day')::date, p_zona,
                                                 p_casos) c
    JOIN invoke.participante p ON p.id = c.participante_id AND p.tipo = 'encuestador_webrtc' AND p.usuario_uid IS NOT NULL
  )
  SELECT -1, k.caso_id, k.intento_id, k.participante_id, k.estudio_id, k.dia, k.vigente_id FROM k
  WHERE NOT EXISTS (SELECT 1 FROM c WHERE c.caso_id = k.caso_id AND c.intento_id = k.intento_id)
  UNION ALL
  SELECT 1, c.caso_id, c.intento_id, c.participante_id, c.estudio_id, c.dia, c.vigente_id FROM c
  WHERE NOT EXISTS (SELECT 1 FROM k WHERE k.caso_id = c.caso_id AND k.intento_id = c.intento_id)
$$;

-- Los ajustes que trae p_destino: solo si es el primer mes abierto (el último cerrado + 1). Para cada mes S con cierre
-- vigente, con la zona de su cabecera:
-- 1. Casos tocados T, uno solo para todos: los que tienen una corrección, una promoción, un estado extendido o un
--    recálculo registrado desde un día antes de la foto del último cierre vigente (el margen cubre una transacción que
--    escribió antes de la foto y confirmó después; no depende del orden de los ids). Todo lo anterior ya está en algún
--    cierre vigente: en el de S o congelado en un ajuste de un cierre posterior. Un caso que no está en T no cambió de
--    completa: una entrevista nueva de otro mes no le saca la completa a un caso cerrado (no se vuelve a llamar) y,
--    si completa, cuenta el día de ese intento, no en S.
-- 2. liquidacion_cambios(S, T): una fila por intento que ganó o perdió la completa, ±round(valor × (1 + % antigüedad
--    + % idiomas), 2) con lo vigente ese día (las vigencias de un mes cerrado ya no cambian). Sin valor del caso ese
--    día, monto 0 (aviso; no bloquea el cierre del mes destino: en un mes cerrado no se carga una vigencia). Motivo
--    «Corrección|Promoción|Estado extendido «…»|Recálculo del caso N del dd/mm: antes → ahora, ±$X» según el último
--    evento de T sobre el caso, con las etiquetas del diccionario del estudio en minúscula. En un −1, «ahora» es lo que
--    dejó ese evento (con «Corregir» y la entrevista rehecha, la completa vuelve a ser de hoy, pero de otro intento:
--    «completa → corregir», no «completa → completa»); en un +1, lo vigente hoy.
-- 3. Una fila por día (estudio NULL) para los encuestadores de esas filas y los que tienen una sesión de S registrada
--    desde la foto (el cierre por vencimiento escribe el fin con la hora del último latido): Δ = total de hoy − (total
--    guardado + ajustes ya congelados de ese día) − las filas del paso 2 de ese día. Si no es cero: «Complemento del
--    dd/mm recalculado: $a → $b» (más «, horas x → y» si cambiaron), o «Redondeo del dd/mm». $a es el último
--    complemento que se conoció: el guardado o el del último ajuste de ese día ya congelado (la fila del día guarda en
--    complemento el de hoy). Un redondeo congelado no es complemento: un variable nunca lo tuvo.
-- Así Σ ajustes de S = total de S hoy − total cerrado − ajustes ya congelados: cada peso se explica. Al reabrir S su
-- cierre deja de ser vigente y sus ajustes desaparecen del mes siguiente (abierto, nunca se congelaron); al cerrar el
-- destino, quedan guardados como líneas 'ajuste' de su cierre.
CREATE FUNCTION invoke.liquidacion_ajustes(p_destino date)
RETURNS TABLE (clase text, participante_id bigint, usuario_uid text, dia date, estudio_id bigint, condicion text,
               pct_antiguedad numeric, pct_idiomas numeric, completas integer, valor_caso numeric, calificado boolean,
               por_casos numeric, logueado_s integer, minimo_horas_s integer, jornal_tipo text, jornal numeric,
               complemento numeric, total numeric, mes_origen date, caso_id bigint, intento_id bigint,
               completas_delta integer, horas_delta_s integer, monto numeric, motivo text, causa_evento_id bigint,
               vigente_id bigint)
LANGUAGE plpgsql STABLE AS $$
#variable_conflict use_column
DECLARE
  v_ultimo date := invoke.liquidacion_ultimo_cerrado();
  v_desde  timestamptz;
  v_casos  bigint[];
  v_p      bigint[];
  v_fin    date;
  s        record;
BEGIN
  IF v_ultimo IS NULL OR p_destino IS DISTINCT FROM (v_ultimo + interval '1 month')::date THEN
    RETURN;
  END IF;
  SELECT c.cerrado_en - interval '1 day' INTO v_desde
  FROM invoke.liquidacion_cierre c WHERE c.id = invoke.liquidacion_cierre_vigente(v_ultimo);
  SELECT COALESCE(array_agg(DISTINCT e.caso_id), '{}') INTO v_casos
  FROM invoke.evento e
  WHERE e.tipo IN ('disposicion_encuesta', 'caso_recalculado') AND e.ocurrido_en >= v_desde
    AND e.registrado_en >= v_desde AND e.caso_id IS NOT NULL
    AND (e.tipo = 'caso_recalculado' OR COALESCE(e.datos ->> 'origen', 'encuestador') NOT IN ('encuestador', 'sistema'));
  FOR s IN SELECT c.id, c.mes, c.zona FROM invoke.liquidacion_cierre c
           WHERE c.id = invoke.liquidacion_cierre_vigente(c.mes) ORDER BY c.mes LOOP
    v_fin := (s.mes + interval '1 month' - interval '1 day')::date;
    SELECT array_agg(DISTINCT x.p) INTO v_p FROM (
      SELECT d.participante_id AS p FROM invoke.liquidacion_cambios(s.id, s.mes, s.zona, v_casos) d
      UNION
      SELECT e.participante_id FROM invoke.evento e
      WHERE e.tipo IN ('sesion_iniciada', 'sesion_finalizada') AND e.participante_id IS NOT NULL
        AND e.ocurrido_en >= s.mes::timestamp AT TIME ZONE s.zona AND e.ocurrido_en < (v_fin + 1)::timestamp AT TIME ZONE s.zona
        AND e.registrado_en >= v_desde) x;
    CONTINUE WHEN v_p IS NULL;
    RETURN QUERY
    WITH dif AS (
      SELECT * FROM invoke.liquidacion_cambios(s.id, s.mes, s.zona, v_casos)
    ), causa AS (
      SELECT DISTINCT ON (e.caso_id) e.caso_id, e.id, e.tipo, e.datos
      FROM invoke.evento e
      WHERE e.caso_id IN (SELECT dif.caso_id FROM dif) AND e.tipo IN ('disposicion_encuesta', 'caso_recalculado')
        AND e.ocurrido_en >= v_desde AND e.registrado_en >= v_desde
        AND (e.tipo = 'caso_recalculado' OR COALESCE(e.datos ->> 'origen', 'encuestador') NOT IN ('encuestador', 'sistema'))
      ORDER BY e.caso_id, e.id DESC
    ), f AS (
      SELECT d.*, p.usuario_uid AS uid, est.version_diccionario AS version, cond.condicion AS cond,
             COALESCE(cond.pct_antiguedad, 0) AS pa, COALESCE(cond.pct_idiomas, 0) AS pi, v.valor_caso AS valor,
             COALESCE(v.calificado, false) AS calif, ca.id AS causa_id, ca.tipo AS causa_tipo, ca.datos AS causa_datos,
             CASE WHEN v.valor_caso IS NULL THEN 0
                  ELSE d.completas_delta * round(v.valor_caso * (1 + (COALESCE(cond.pct_antiguedad, 0)
                                                                     + COALESCE(cond.pct_idiomas, 0)) / 100), 2)
             END AS m,
             CASE WHEN d.completas_delta < 0
                  THEN (SELECT (x.datos ->> 'codigo')::smallint FROM invoke.evento x WHERE x.id = d.vigente_id)
                  ELSE invoke.liquidacion_codigo_vigente(d.caso_id, ca.id - 1) END AS cod_antes,
             CASE WHEN d.completas_delta < 0 AND ca.id IS NOT NULL
                  THEN invoke.liquidacion_codigo_vigente(d.caso_id, ca.id)
                  ELSE invoke.liquidacion_codigo_vigente(d.caso_id) END AS cod_ahora
      FROM dif d
      JOIN invoke.participante p ON p.id = d.participante_id
      JOIN invoke.estudio est ON est.id = d.estudio_id
      LEFT JOIN causa ca ON ca.caso_id = d.caso_id
      LEFT JOIN LATERAL (SELECT x.valor_caso, x.calificado FROM invoke.liquidacion_valor_estudio x
                         WHERE x.estudio_id = d.estudio_id AND x.desde <= d.dia
                         ORDER BY x.desde DESC, x.id DESC LIMIT 1) v ON true
      LEFT JOIN LATERAL (SELECT x.condicion, x.pct_antiguedad, x.pct_idiomas FROM invoke.liquidacion_condicion x
                         WHERE x.usuario_uid = p.usuario_uid AND x.desde <= d.dia
                         ORDER BY x.desde DESC, x.id DESC LIMIT 1) cond ON true
    ), intento AS (
      SELECT f.*,
             CASE WHEN f.causa_tipo IS DISTINCT FROM 'disposicion_encuesta' THEN 'Recálculo'
                  WHEN f.causa_datos ->> 'origen' = 'reclasificacion' THEN 'Corrección'
                  WHEN f.causa_datos ->> 'origen' = 'promocion' THEN 'Promoción'
                  ELSE 'Estado extendido «' || COALESCE(ec.etiqueta, f.causa_datos ->> 'codigo') || '»' END
             || ' del caso ' || f.caso_id || ' del ' || to_char(f.dia, 'DD/MM') || ': '
             || COALESCE(lower(ea.etiqueta), 'sin clasificar') || ' → ' || COALESCE(lower(eh.etiqueta), 'sin clasificar')
             || ', ' || invoke.pesos_con_signo(f.m)
             || CASE WHEN f.valor IS NULL THEN ' (el estudio no tenía valor del caso ese día)' ELSE '' END AS texto
      FROM f
      LEFT JOIN invoke.disposicion_encuesta ea ON ea.version_diccionario = f.version AND ea.codigo = f.cod_antes
      LEFT JOIN invoke.disposicion_encuesta eh ON eh.version_diccionario = f.version AND eh.codigo = f.cod_ahora
      LEFT JOIN invoke.disposicion_encuesta ec ON ec.version_diccionario = f.version
                                              AND ec.codigo = (f.causa_datos ->> 'codigo')::smallint
    ), vivo AS (
      SELECT c.participante_id, c.dia, c.total, c.complemento, c.logueado_s
      FROM invoke.liquidacion_calculo(s.mes, v_fin, s.zona, v_p) c WHERE c.clase = 'dia'
    ), guardado AS (
      SELECT l.participante_id, l.dia, l.total, l.complemento, l.logueado_s
      FROM invoke.liquidacion_linea l
      WHERE l.cierre_id = s.id AND l.clase = 'dia' AND l.participante_id = ANY (v_p)
    ), congelado AS (
      SELECT l.participante_id, l.dia, sum(l.monto) AS monto, sum(COALESCE(l.horas_delta_s, 0)) AS horas,
             (array_agg(l.complemento ORDER BY c.mes DESC) FILTER (WHERE l.caso_id IS NULL))[1] AS complemento,
             count(*) FILTER (WHERE l.caso_id IS NOT NULL) AS intentos
      FROM invoke.liquidacion_linea l
      JOIN invoke.liquidacion_cierre c ON c.id = l.cierre_id
      WHERE l.clase = 'ajuste' AND l.mes_origen = s.mes AND l.participante_id = ANY (v_p)
        AND c.mes > s.mes AND c.id = invoke.liquidacion_cierre_vigente(c.mes)
      GROUP BY l.participante_id, l.dia
    ), nuevo AS (
      SELECT i.participante_id, i.dia, sum(i.m) AS monto, count(*) AS intentos FROM intento i
      GROUP BY i.participante_id, i.dia
    ), claves AS (
      SELECT vivo.participante_id, vivo.dia FROM vivo UNION SELECT guardado.participante_id, guardado.dia FROM guardado
      UNION SELECT congelado.participante_id, congelado.dia FROM congelado
      UNION SELECT nuevo.participante_id, nuevo.dia FROM nuevo
    ), resto AS (
      SELECT k.participante_id, k.dia, p.usuario_uid AS uid,
             COALESCE(v.total, 0) - COALESCE(g.total, 0) - COALESCE(cg.monto, 0) - COALESCE(n.monto, 0) AS delta,
             COALESCE(cg.complemento, g.complemento, 0) AS comp_antes, COALESCE(v.complemento, 0) AS comp_ahora,
             COALESCE(g.logueado_s, 0) + COALESCE(cg.horas, 0)::int AS horas_antes, COALESCE(v.logueado_s, 0) AS horas_ahora,
             COALESCE(cg.intentos, 0) + COALESCE(n.intentos, 0) AS intentos
      FROM claves k
      JOIN invoke.participante p ON p.id = k.participante_id
      LEFT JOIN vivo v ON v.participante_id = k.participante_id AND v.dia = k.dia
      LEFT JOIN guardado g ON g.participante_id = k.participante_id AND g.dia = k.dia
      LEFT JOIN congelado cg ON cg.participante_id = k.participante_id AND cg.dia = k.dia
      LEFT JOIN nuevo n ON n.participante_id = k.participante_id AND n.dia = k.dia
    )
    SELECT 'ajuste'::text, i.participante_id, i.uid, i.dia, i.estudio_id, i.cond, i.pa, i.pi, NULL::integer, i.valor,
           i.calif, NULL::numeric, NULL::integer, NULL::integer, NULL::text, NULL::numeric, NULL::numeric, NULL::numeric,
           s.mes, i.caso_id, i.intento_id, i.completas_delta, NULL::integer, i.m, i.texto, i.causa_id, i.vigente_id
    FROM intento i
    UNION ALL
    SELECT 'ajuste'::text, r.participante_id, r.uid, r.dia, NULL::bigint, NULL::text, NULL::numeric, NULL::numeric,
           NULL::integer, NULL::numeric, NULL::boolean, NULL::numeric, NULL::integer, NULL::integer, NULL::text,
           NULL::numeric, r.comp_ahora, NULL::numeric, s.mes, NULL::bigint, NULL::bigint, 0,
           r.horas_ahora - r.horas_antes, r.delta,
           CASE WHEN r.comp_ahora <> r.comp_antes
                  THEN 'Complemento del ' || to_char(r.dia, 'DD/MM') || ' recalculado: ' || invoke.pesos_texto(r.comp_antes)
                       || ' → ' || invoke.pesos_texto(r.comp_ahora)
                WHEN r.horas_ahora = r.horas_antes AND r.intentos > 0 THEN 'Redondeo del ' || to_char(r.dia, 'DD/MM')
                ELSE 'Recálculo del ' || to_char(r.dia, 'DD/MM') END
           || CASE WHEN r.horas_ahora <> r.horas_antes
                   THEN ', horas ' || invoke.liquidacion_horas_texto(r.horas_antes) || ' → '
                        || invoke.liquidacion_horas_texto(r.horas_ahora)
                   ELSE '' END
           || ', ' || invoke.pesos_con_signo(r.delta),
           NULL::bigint, NULL::bigint
    FROM resto r
    WHERE r.delta <> 0;
  END LOOP;
END $$;

-- Lo que vale hoy un mes abierto: el cálculo del mes y los ajustes que trae (solo el primer mes abierto los trae).
CREATE FUNCTION invoke.liquidacion_viva(p_mes date, p_zona text, p_participantes bigint[] DEFAULT NULL)
RETURNS TABLE (clase text, participante_id bigint, usuario_uid text, dia date, estudio_id bigint, condicion text,
               pct_antiguedad numeric, pct_idiomas numeric, completas integer, valor_caso numeric, calificado boolean,
               por_casos numeric, logueado_s integer, minimo_horas_s integer, jornal_tipo text, jornal numeric,
               complemento numeric, total numeric, mes_origen date, caso_id bigint, intento_id bigint,
               completas_delta integer, horas_delta_s integer, monto numeric, motivo text, causa_evento_id bigint,
               vigente_id bigint)
LANGUAGE sql STABLE AS $$
  SELECT c.clase, c.participante_id, c.usuario_uid, c.dia, c.estudio_id, c.condicion, c.pct_antiguedad, c.pct_idiomas,
         c.completas, c.valor_caso, c.calificado, c.por_casos, c.logueado_s, c.minimo_horas_s, c.jornal_tipo, c.jornal,
         c.complemento, c.total, NULL::date, NULL::bigint, NULL::bigint, NULL::integer, NULL::integer, NULL::numeric,
         NULL::text, NULL::bigint, NULL::bigint
  FROM invoke.liquidacion_calculo(p_mes, (p_mes + interval '1 month' - interval '1 day')::date, p_zona, p_participantes) c
  UNION ALL
  SELECT a.* FROM invoke.liquidacion_ajustes(p_mes) a
  WHERE p_participantes IS NULL OR a.participante_id = ANY (p_participantes)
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

-- ═════════════════════════════ I. Cierre y reapertura (R104.4, DI-251, DI-253) ═════════════════════════════

-- Por qué no se puede cerrar un mes, por su estado (vacío: se puede). Solo un mes terminado en la zona del sistema, que
-- no esté cerrado y, si ya hubo cierres, el inicio de la liquidación (el primer mes que se cerró alguna vez) o el
-- siguiente al último cerrado: los cerrados son siempre un tramo seguido. El primer cierre de todos es libre. Lo que
-- depende de los números (estudios sin valor, fijos sin parámetros) lo agrega liquidacion_bloqueos.
CREATE FUNCTION invoke.liquidacion_motivos_cierre(p_mes date, p_zona text) RETURNS text[]
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_actual   date := date_trunc('month', clock_timestamp() AT TIME ZONE p_zona)::date;
  v_inicio   date := invoke.liquidacion_inicio();
  v_ultimo   date := invoke.liquidacion_ultimo_cerrado();
  v_anterior date := (p_mes - interval '1 month')::date;
BEGIN
  IF invoke.liquidacion_cierre_vigente(p_mes) IS NOT NULL THEN
    RETURN ARRAY[invoke.liquidacion_texto_mes(p_mes, true) || ' ya está cerrado'];
  END IF;
  IF p_mes >= v_actual THEN
    RETURN ARRAY[invoke.liquidacion_texto_mes(p_mes, true) || ' todavía no terminó: se puede cerrar desde el '
                 || to_char((p_mes + interval '1 month')::date, 'DD/MM/YYYY')];
  END IF;
  IF v_inicio IS NOT NULL AND p_mes < v_inicio THEN
    RETURN ARRAY[invoke.liquidacion_texto_mes(p_mes, true) || ' es anterior al inicio de la liquidación ('
                 || invoke.liquidacion_texto_mes(v_inicio) || ')'];
  END IF;
  IF v_inicio IS NOT NULL AND p_mes > v_inicio AND v_ultimo IS DISTINCT FROM v_anterior THEN
    RETURN ARRAY['Primero se cierra ' || invoke.liquidacion_texto_mes(v_anterior) || ': el mes anterior está abierto'];
  END IF;
  RETURN '{}';
END $$;

-- Los porqués que dependen de los números del mes: estudios con completas y sin valor del caso, fijos sin parámetros
-- del sistema (los ids, de la foto del cierre o del resumen). Los ajustes sin valor no bloquean (DI-252).
CREATE FUNCTION invoke.liquidacion_bloqueos(p_estudios bigint[], p_fijos bigint[]) RETURNS text[]
LANGUAGE sql STABLE AS $$
  SELECT array_remove(ARRAY[
    (SELECT 'Hay estudios con completas y sin valor del caso: ' || string_agg(e.codigo, ', ' ORDER BY e.codigo)
     FROM invoke.estudio e WHERE e.id = ANY (p_estudios)),
    (SELECT 'Hay fijos sin parámetros del sistema: ' || string_agg(COALESCE(u.nombre, p.nombre), ', '
                                                                   ORDER BY COALESCE(u.nombre, p.nombre))
     FROM invoke.participante p LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid WHERE p.id = ANY (p_fijos))], NULL)
$$;

-- Por qué no se puede reabrir un mes (vacío: se puede): tiene que estar cerrado y ser el último cerrado.
CREATE FUNCTION invoke.liquidacion_motivos_reapertura(p_mes date) RETURNS text[]
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_ultimo date := invoke.liquidacion_ultimo_cerrado();
BEGIN
  IF invoke.liquidacion_cierre_vigente(p_mes) IS NULL THEN
    RETURN ARRAY[invoke.liquidacion_texto_mes(p_mes, true) || ' no está cerrado'];
  END IF;
  IF v_ultimo IS DISTINCT FROM p_mes THEN
    RETURN ARRAY['Para reabrir ' || invoke.liquidacion_texto_mes(p_mes) || ', primero se reabre '
                 || invoke.liquidacion_texto_mes(v_ultimo)];
  END IF;
  RETURN '{}';
END $$;

-- Cierra un mes (R104.4): guarda sus líneas, las completas pagadas y el hecho liquidacion_cerrada, con quién y los
-- totales. Solo la administración, con el candado de la configuración (una vigencia no se cuela en un mes que se está
-- cerrando, y dos cierres no se pisan). Todo sale de una sola foto: en READ COMMITTED cada sentencia de plpgsql toma la
-- suya, así que el mes (cálculo y ajustes que trae) y sus completas se materializan en una sola sentencia y los
-- bloqueos, los totales, las líneas y las completas se leen de ahí. p_total y p_encuestadores son los que vio quien
-- confirma: si cambiaron mientras confirmaba (una corrección en el medio), no cierra y dice los de ahora.
CREATE FUNCTION invoke.cerrar_liquidacion(p_uid text, p_mes date, p_zona text, p_total numeric, p_encuestadores integer)
RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_mes      date := date_trunc('month', p_mes)::date;
  v_motivos  text[];
  v_dias     numeric;
  v_ajustes  numeric;
  v_total    numeric;
  v_enc      integer;
  v_id       bigint;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración cierra el mes' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF v_mes IS NULL THEN
    RAISE EXCEPTION 'falta el mes que se cierra';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.liquidacion', 0));
  v_motivos := invoke.liquidacion_motivos_cierre(v_mes, p_zona);
  IF cardinality(v_motivos) > 0 THEN
    RAISE EXCEPTION '%', v_motivos[1];
  END IF;
  DROP TABLE IF EXISTS pg_temp.liquidacion_foto;
  CREATE TEMP TABLE liquidacion_foto ON COMMIT DROP AS
    SELECT v.*, NULL::text AS origen FROM invoke.liquidacion_viva(v_mes, p_zona) v
    UNION ALL
    SELECT 'completa', c.participante_id, p.usuario_uid, c.dia, c.estudio_id, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
           NULL, NULL, NULL, NULL, NULL, NULL, NULL, c.caso_id, c.intento_id, NULL, NULL, NULL, NULL, NULL, c.vigente_id,
           c.origen
    FROM invoke.liquidacion_completas(v_mes, (v_mes + interval '1 month' - interval '1 day')::date, p_zona) c
    JOIN invoke.participante p ON p.id = c.participante_id AND p.tipo = 'encuestador_webrtc' AND p.usuario_uid IS NOT NULL;
  v_motivos := invoke.liquidacion_bloqueos(
    ARRAY(SELECT DISTINCT f.estudio_id FROM pg_temp.liquidacion_foto f
          WHERE f.clase = 'estudio' AND f.completas > 0 AND f.valor_caso IS NULL),
    ARRAY(SELECT DISTINCT f.participante_id FROM pg_temp.liquidacion_foto f
          WHERE f.clase = 'dia' AND f.condicion = 'fijo' AND f.jornal IS NULL));
  IF cardinality(v_motivos) > 0 THEN
    RAISE EXCEPTION '%', array_to_string(v_motivos, '. ');
  END IF;
  SELECT COALESCE(sum(f.total) FILTER (WHERE f.clase = 'dia'), 0), COALESCE(sum(f.monto) FILTER (WHERE f.clase = 'ajuste'), 0),
         count(DISTINCT f.participante_id) FILTER (WHERE f.clase <> 'completa')
  INTO v_dias, v_ajustes, v_enc
  FROM pg_temp.liquidacion_foto f;
  v_total := v_dias + v_ajustes;
  IF p_total IS DISTINCT FROM v_total OR p_encuestadores IS DISTINCT FROM v_enc THEN
    RAISE EXCEPTION 'el total cambió mientras confirmabas: ahora es % para % %', invoke.pesos_texto(v_total), v_enc,
      CASE WHEN v_enc = 1 THEN 'encuestador' ELSE 'encuestadores' END;
  END IF;
  INSERT INTO invoke.liquidacion_cierre (mes, zona, cerrado_por, encuestadores, total, total_dias, total_ajustes)
  VALUES (v_mes, p_zona, p_uid, v_enc, v_total, v_dias, v_ajustes)
  RETURNING id INTO v_id;
  INSERT INTO invoke.liquidacion_linea (cierre_id, clase, participante_id, usuario_uid, dia, estudio_id, condicion,
         pct_antiguedad, pct_idiomas, completas, valor_caso, calificado, por_casos, logueado_s, minimo_horas_s,
         jornal_tipo, jornal, complemento, total, mes_origen, caso_id, intento_id, completas_delta, horas_delta_s, monto,
         motivo, causa_evento_id, vigente_id)
  SELECT v_id, f.clase, f.participante_id, f.usuario_uid, f.dia, f.estudio_id, f.condicion, f.pct_antiguedad,
         f.pct_idiomas, f.completas, f.valor_caso, f.calificado, f.por_casos, f.logueado_s, f.minimo_horas_s,
         f.jornal_tipo, f.jornal, f.complemento, f.total, f.mes_origen, f.caso_id, f.intento_id, f.completas_delta,
         f.horas_delta_s, f.monto, f.motivo, f.causa_evento_id, f.vigente_id
  FROM pg_temp.liquidacion_foto f WHERE f.clase <> 'completa';
  INSERT INTO invoke.liquidacion_completa (cierre_id, caso_id, intento_id, vigente_id, participante_id, estudio_id, dia, origen)
  SELECT v_id, f.caso_id, f.intento_id, f.vigente_id, f.participante_id, f.estudio_id, f.dia, f.origen
  FROM pg_temp.liquidacion_foto f WHERE f.clase = 'completa';
  DROP TABLE pg_temp.liquidacion_foto;
  INSERT INTO invoke.evento (tipo, autor, datos)
  VALUES ('liquidacion_cerrada', p_uid, jsonb_build_object('mes', v_mes, 'cierre_id', v_id, 'zona', p_zona,
                                                           'total', v_total, 'encuestadores', v_enc));
  RETURN v_id;
END $$;

-- Reabre el último mes cerrado (DI-253): solo la administración, con un motivo y con el total cerrado que se mostró
-- (si no es ese, la pantalla está vieja). No borra nada: deja liquidacion_reabierta (quién, cuándo, motivo, el cierre y
-- su total) y el mes vuelve a calcularse en vivo; las líneas del cierre quedan como historial. Devuelve el id del hecho.
CREATE FUNCTION invoke.reabrir_liquidacion(p_uid text, p_mes date, p_motivo text, p_total numeric) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_mes      date := date_trunc('month', p_mes)::date;
  v_motivos  text[];
  v_total    numeric;
  v_id       bigint;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración reabre el mes' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF btrim(COALESCE(p_motivo, '')) = '' THEN
    RAISE EXCEPTION 'reabrir un mes pide un motivo';
  END IF;
  IF v_mes IS NULL THEN
    RAISE EXCEPTION 'falta el mes que se reabre';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.liquidacion', 0));
  v_motivos := invoke.liquidacion_motivos_reapertura(v_mes);
  IF cardinality(v_motivos) > 0 THEN
    RAISE EXCEPTION '%', v_motivos[1];
  END IF;
  SELECT c.total INTO v_total FROM invoke.liquidacion_cierre c WHERE c.id = invoke.liquidacion_cierre_vigente(v_mes);
  IF p_total IS DISTINCT FROM v_total THEN
    RAISE EXCEPTION 'el cierre de % es de %: volvé a cargar la pantalla antes de reabrirlo',
      invoke.liquidacion_texto_mes(v_mes), invoke.pesos_texto(v_total);
  END IF;
  INSERT INTO invoke.evento (tipo, autor, datos)
  VALUES ('liquidacion_reabierta', p_uid, jsonb_build_object('mes', v_mes, 'motivo', btrim(p_motivo)))
  RETURNING id INTO v_id;
  RETURN v_id;
END $$;

-- ═════════════════════════════ J. Lo que ve la sala (R104.3) ═════════════════════════════

-- Las líneas de un mes (el de p_mes; NULL, el actual en p_zona), con las columnas que guarda el cierre: 'dia' y
-- 'estudio' del cálculo y 'ajuste' (lo que trae de meses cerrados). Un mes cerrado devuelve las líneas guardadas de su
-- cierre vigente, tal cual (no se recalcula); uno abierto se calcula al pedirlo, con lo que se sabe en ese momento, más
-- los ajustes si es el primero abierto. p_participante acota a un encuestador (el detalle de una fila). p_cierre pide
-- las líneas guardadas de un cierre, aunque se haya reabierto (su descarga sigue disponible).
CREATE FUNCTION invoke.liquidacion_mes(p_uid text, p_mes date, p_zona text, p_participante bigint DEFAULT NULL,
                                       p_cierre bigint DEFAULT NULL)
RETURNS TABLE (clase text, participante_id bigint, usuario_uid text, dia date, estudio_id bigint, condicion text,
               pct_antiguedad numeric, pct_idiomas numeric, completas integer, valor_caso numeric, calificado boolean,
               por_casos numeric, logueado_s integer, minimo_horas_s integer, jornal_tipo text, jornal numeric,
               complemento numeric, total numeric, mes_origen date, caso_id bigint, intento_id bigint,
               completas_delta integer, horas_delta_s integer, monto numeric, motivo text, causa_evento_id bigint,
               vigente_id bigint)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_mes    date := date_trunc('month', COALESCE(p_mes, (clock_timestamp() AT TIME ZONE p_zona)::date))::date;
  v_cierre bigint;
BEGIN
  IF NOT invoke.puede_ver_liquidacion(p_uid) THEN
    RAISE EXCEPTION 'la liquidación la ven solo la supervisión y la administración' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF p_cierre IS NOT NULL THEN
    IF NOT EXISTS (SELECT 1 FROM invoke.liquidacion_cierre c WHERE c.id = p_cierre) THEN
      RAISE EXCEPTION 'cierre de liquidación inexistente: %', p_cierre;
    END IF;
    v_cierre := p_cierre;
  ELSE
    v_cierre := invoke.liquidacion_cierre_vigente(v_mes);
  END IF;
  IF v_cierre IS NOT NULL THEN
    RETURN QUERY
    SELECT l.clase, l.participante_id, l.usuario_uid, l.dia, l.estudio_id, l.condicion, l.pct_antiguedad, l.pct_idiomas,
           l.completas, l.valor_caso, l.calificado, l.por_casos, l.logueado_s, l.minimo_horas_s, l.jornal_tipo, l.jornal,
           l.complemento, l.total, l.mes_origen, l.caso_id, l.intento_id, l.completas_delta, l.horas_delta_s, l.monto,
           l.motivo, l.causa_evento_id, l.vigente_id
    FROM invoke.liquidacion_linea l
    WHERE l.cierre_id = v_cierre AND (p_participante IS NULL OR l.participante_id = p_participante)
    ORDER BY l.participante_id, l.clase = 'ajuste', l.dia, l.estudio_id NULLS FIRST, l.caso_id NULLS LAST;
    RETURN;
  END IF;
  RETURN QUERY
  SELECT v.* FROM invoke.liquidacion_viva(v_mes, p_zona, CASE WHEN p_participante IS NOT NULL THEN ARRAY[p_participante] END) v
  ORDER BY v.participante_id, v.clase = 'ajuste', v.dia, v.estudio_id NULLS FIRST, v.caso_id NULLS LAST;
END $$;

-- Lo que carga la pantalla, de un solo cálculo del mes: el mes, el actual (en p_zona) y los 24 últimos para el
-- selector; el estado (abierto o cerrado) y cuándo se calculó; una fila por encuestador con producción u horas
-- (condición del mes, completas, por casos, complementos, ajustes y total), los totales y los avisos: estudios con
-- completas y sin valor, encuestadores sin condición cargada y fijos sin parámetros del sistema vigentes. Todos los
-- montos los suma la base: la pantalla no suma nada. R104.4: el cierre vigente (quién, cuándo, total y encuestadores),
-- el historial del mes (cierres y reaperturas, con quién, cuándo, total y motivo) y si quien pide puede cerrarlo o
-- reabrirlo, con los porqués para el botón deshabilitado (los mismos textos con que rechazan las funciones).
-- R104.5: con p_cierre, lo mismo de un cierre de ese mes tal como se guardó (vigente o anterior, ya reabierto): es lo
-- que baja la descarga de ese cierre; `vigente` dice si sigue siendo el cierre del mes.
CREATE FUNCTION invoke.liquidacion_resumen(p_uid text, p_mes date, p_zona text, p_cierre bigint DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_actual  date := date_trunc('month', clock_timestamp() AT TIME ZONE p_zona)::date;
  v_mes     date := COALESCE(date_trunc('month', p_mes)::date, v_actual);
  v_inicio  date := invoke.liquidacion_inicio();
  v_vigente bigint := invoke.liquidacion_cierre_vigente(COALESCE(date_trunc('month', p_mes)::date, v_actual));
  v_cierre  bigint := COALESCE(p_cierre, v_vigente);
  v_admin   boolean := invoke.es_administrador(p_uid);
  v_r       jsonb;
BEGIN
  IF NOT invoke.puede_ver_liquidacion(p_uid) THEN
    RAISE EXCEPTION 'la liquidación la ven solo la supervisión y la administración' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF p_cierre IS NOT NULL AND NOT EXISTS (SELECT 1 FROM invoke.liquidacion_cierre c WHERE c.id = p_cierre AND c.mes = v_mes) THEN
    RAISE EXCEPTION 'el cierre % no es de %', p_cierre, invoke.liquidacion_texto_mes(v_mes);
  END IF;
  WITH l AS MATERIALIZED (
    SELECT * FROM invoke.liquidacion_mes(p_uid, v_mes, p_zona, NULL, p_cierre)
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
  ), no_cerrar AS (
    SELECT CASE WHEN v_admin THEN '{}'::text[] ELSE ARRAY['Solo la administración cierra el mes'] END
           || invoke.liquidacion_motivos_cierre(v_mes, p_zona)
           || CASE WHEN v_cierre IS NOT NULL THEN '{}'::text[] ELSE invoke.liquidacion_bloqueos(
                ARRAY(SELECT DISTINCT l.estudio_id FROM l WHERE l.clase = 'estudio' AND l.completas > 0 AND l.valor_caso IS NULL),
                ARRAY(SELECT DISTINCT l.participante_id FROM l WHERE l.clase = 'dia' AND l.condicion = 'fijo' AND l.jornal IS NULL))
              END AS m
  ), no_reabrir AS (
    SELECT CASE WHEN v_admin THEN '{}'::text[] ELSE ARRAY['Solo la administración reabre el mes'] END
           || invoke.liquidacion_motivos_reapertura(v_mes) AS m
  )
  SELECT jsonb_build_object(
    'mes', v_mes, 'mes_actual', v_actual, 'zona', p_zona, 'calculado_en', clock_timestamp(),
    'meses', (SELECT jsonb_agg(m.mes ORDER BY m.mes DESC) FROM (
                SELECT g::date AS mes FROM generate_series(v_actual - interval '23 months', v_actual, interval '1 month') g
                UNION SELECT v_mes) m),
    'estado', CASE WHEN v_cierre IS NULL THEN 'abierto' ELSE 'cerrado' END,
    'vigente', v_cierre IS NOT DISTINCT FROM v_vigente,
    'anterior_al_inicio', v_inicio IS NOT NULL AND v_mes < v_inicio,
    'cierre', (SELECT jsonb_build_object('id', c.id, 'cerrado_por', c.cerrado_por, 'nombre', COALESCE(u.nombre, c.cerrado_por),
                                         'cerrado_en', c.cerrado_en, 'total', c.total, 'encuestadores', c.encuestadores,
                                         'zona', c.zona, 'numero', invoke.liquidacion_numero_cierre(c.id))
               FROM invoke.liquidacion_cierre c LEFT JOIN invoke.usuario u ON u.uid = c.cerrado_por WHERE c.id = v_cierre),
    'historial', COALESCE((
      SELECT jsonb_agg(jsonb_build_object(
               'tipo', CASE WHEN e.tipo = 'liquidacion_cerrada' THEN 'cerrado' ELSE 'reabierto' END,
               'cuando', e.ocurrido_en, 'autor', e.autor, 'quien', COALESCE(u.nombre, e.autor),
               'cierre_id', (e.datos ->> 'cierre_id')::bigint,
               'total', COALESCE(e.datos -> 'total', e.datos -> 'total_cerrado'),
               'encuestadores', c.encuestadores, 'motivo', e.datos ->> 'motivo',
               'numero', CASE WHEN e.tipo = 'liquidacion_cerrada' THEN invoke.liquidacion_numero_cierre(c.id) END,
               'vigente', (e.datos ->> 'cierre_id')::bigint IS NOT DISTINCT FROM v_vigente AND e.tipo = 'liquidacion_cerrada')
             ORDER BY e.id)
      FROM invoke.evento e
      LEFT JOIN invoke.usuario u ON u.uid = e.autor
      LEFT JOIN invoke.liquidacion_cierre c ON c.id = (e.datos ->> 'cierre_id')::bigint
      WHERE e.tipo IN ('liquidacion_cerrada', 'liquidacion_reabierta') AND (e.datos ->> 'mes')::date = v_mes), '[]'::jsonb),
    'puede_cerrar', (SELECT cardinality(m) = 0 FROM no_cerrar), 'por_que_no_cerrar', (SELECT to_jsonb(m) FROM no_cerrar),
    'puede_reabrir', (SELECT cardinality(m) = 0 FROM no_reabrir), 'por_que_no_reabrir', (SELECT to_jsonb(m) FROM no_reabrir),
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

-- R104.5 (DI-254): cada descarga deja su hecho antes de armar el archivo, en la misma transacción. La base decide qué se
-- baja: con p_cierre, ese cierre del mes (vigente o anterior, ya reabierto); sin él, el cierre vigente del mes o, si
-- está abierto, el cálculo de ahora. El candado del cierre, compartido, hasta el final de la transacción: un cierre o
-- una reapertura no se cuela entre el hecho y las líneas que se bajan (el estado del hecho es el del archivo).
-- Devuelve el mes, el estado ('abierta' o 'cerrada'), el cierre, si es el vigente y su número en el mes (para el
-- nombre del archivo), y el hecho.
CREATE FUNCTION invoke.registrar_liquidacion_descargada(p_uid text, p_mes date, p_formato text, p_cierre bigint DEFAULT NULL)
RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  v_mes     date := date_trunc('month', p_mes)::date;
  v_vigente bigint;
  v_cierre  bigint;
  v_datos   jsonb;
  v_id      bigint;
BEGIN
  IF NOT invoke.puede_ver_liquidacion(p_uid) THEN
    RAISE EXCEPTION 'la liquidación la ven y la descargan solo la supervisión y la administración'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF v_mes IS NULL THEN
    RAISE EXCEPTION 'falta el mes que se descarga';
  END IF;
  IF p_formato IS NULL OR p_formato NOT IN ('xlsx', 'csv') THEN
    RAISE EXCEPTION 'la liquidación se descarga en xlsx o csv' USING ERRCODE = 'check_violation';
  END IF;
  PERFORM pg_advisory_xact_lock_shared(hashtextextended('invoke.liquidacion', 0));
  v_vigente := invoke.liquidacion_cierre_vigente(v_mes);
  IF p_cierre IS NOT NULL AND NOT EXISTS (SELECT 1 FROM invoke.liquidacion_cierre c WHERE c.id = p_cierre AND c.mes = v_mes) THEN
    RAISE EXCEPTION 'el cierre % no es de %', p_cierre, invoke.liquidacion_texto_mes(v_mes);
  END IF;
  v_cierre := COALESCE(p_cierre, v_vigente);
  v_datos := jsonb_build_object('mes', v_mes, 'estado', CASE WHEN v_cierre IS NULL THEN 'abierta' ELSE 'cerrada' END,
                                'formato', p_formato, 'vigente', v_cierre IS NOT DISTINCT FROM v_vigente)
             || CASE WHEN v_cierre IS NULL THEN '{}'::jsonb ELSE jsonb_build_object('cierre_id', v_cierre) END;
  INSERT INTO invoke.evento (tipo, autor, datos) VALUES ('liquidacion_descargada', p_uid, v_datos) RETURNING id INTO v_id;
  RETURN v_datos || jsonb_build_object('evento_id', v_id, 'numero',
                                       CASE WHEN v_cierre IS NOT NULL THEN invoke.liquidacion_numero_cierre(v_cierre) END);
END $$;

-- ═════════════════════════════ K. Los hechos de la liquidación (DI-249) ═════════════════════════════

-- Hechos sin caso ni llamada, con autor de la administración. liquidacion_configurada: solo con una vigencia real de
-- ese autor, en la tabla de su ámbito, con su misma clave y su mismo desde, un solo hecho por vigencia, y sin montos
-- (las claves de datos son exactamente las que dejan las configurar_*). Así solo la escriben esas funciones.
-- liquidacion_cerrada (DI-251): solo con una cabecera que ningún otro hecho usó, del mismo mes, zona, autor, total y
-- encuestadores; la cabecera la inserta solo cerrar_liquidacion, así que un cierre falso es imposible.
-- liquidacion_reabierta (DI-253): con motivo, solo el último mes cerrado y con el candado del cierre; el disparador
-- completa el cierre que se reabre y su total. Los dos llevan solo agregados (DI-249), sin estudio ni encuestador.
-- liquidacion_descargada (R104.5, DI-254): de la supervisión o la administración, con el mes, el formato y el estado de
-- lo que se bajó, que tiene que ser el que dice la base (un cierre de ese mes, si es el vigente; o el mes abierto). Sin
-- montos: lo escribe registrar_liquidacion_descargada.
CREATE FUNCTION invoke.tg_evento_liquidacion() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  d         jsonb := NEW.datos;
  v_ambito  text;
  v_id      bigint;
  v_desde   date;
  v_ok      boolean;
  v_previa  bigint;
  v_mes     date;
  v_motivos text[];
  c         invoke.liquidacion_cierre;
BEGIN
  IF NEW.caso_id IS NOT NULL OR NEW.llamada_id IS NOT NULL THEN
    RAISE EXCEPTION 'la liquidación es un hecho sin caso ni llamada' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.tipo = 'liquidacion_descargada' THEN
    IF NOT invoke.puede_ver_liquidacion(NEW.autor) THEN
      RAISE EXCEPTION 'la liquidación la descargan solo la supervisión y la administración' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.estudio_id IS NOT NULL OR NEW.participante_id IS NOT NULL OR jsonb_typeof(d) IS DISTINCT FROM 'object'
       OR EXISTS (SELECT 1 FROM jsonb_object_keys(d) k WHERE k NOT IN ('mes', 'estado', 'formato', 'vigente', 'cierre_id'))
       OR jsonb_typeof(d -> 'mes') IS DISTINCT FROM 'string' OR jsonb_typeof(d -> 'vigente') IS DISTINCT FROM 'boolean'
       OR d ->> 'formato' IS NULL OR d ->> 'formato' NOT IN ('xlsx', 'csv')
       OR d ->> 'estado' IS NULL OR d ->> 'estado' NOT IN ('abierta', 'cerrada')
       OR (d ? 'cierre_id') <> (d ->> 'estado' = 'cerrada')
       OR (d ? 'cierre_id' AND jsonb_typeof(d -> 'cierre_id') IS DISTINCT FROM 'number') THEN
      RAISE EXCEPTION 'una descarga se registra con invoke.registrar_liquidacion_descargada' USING ERRCODE = 'check_violation';
    END IF;
    v_mes := (d ->> 'mes')::date;
    v_previa := invoke.liquidacion_cierre_vigente(v_mes);
    IF v_mes <> date_trunc('month', v_mes)::date
       OR (d ? 'cierre_id' AND NOT EXISTS (SELECT 1 FROM invoke.liquidacion_cierre x
                                          WHERE x.id = (d ->> 'cierre_id')::bigint AND x.mes = v_mes))
       OR (d -> 'vigente')::boolean IS DISTINCT FROM ((d ->> 'cierre_id')::bigint IS NOT DISTINCT FROM v_previa) THEN
      RAISE EXCEPTION 'una descarga se registra con invoke.registrar_liquidacion_descargada' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF NOT invoke.es_administrador(NEW.autor) THEN
    IF NEW.tipo = 'liquidacion_configurada' THEN
      RAISE EXCEPTION 'solo la administración configura la liquidación' USING ERRCODE = 'insufficient_privilege';
    END IF;
    RAISE EXCEPTION 'solo la administración cierra y reabre el mes' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF NEW.tipo IN ('liquidacion_cerrada', 'liquidacion_reabierta') THEN
    IF NEW.estudio_id IS NOT NULL OR NEW.participante_id IS NOT NULL OR jsonb_typeof(d) IS DISTINCT FROM 'object'
       OR jsonb_typeof(d -> 'mes') IS DISTINCT FROM 'string' THEN
      RAISE EXCEPTION '% es un hecho del mes, sin estudio ni encuestador', NEW.tipo USING ERRCODE = 'check_violation';
    END IF;
    v_mes := (d ->> 'mes')::date;
    PERFORM pg_advisory_xact_lock(hashtextextended('invoke.liquidacion', 0));
  END IF;
  IF NEW.tipo = 'liquidacion_cerrada' THEN
    IF EXISTS (SELECT 1 FROM jsonb_object_keys(d) k WHERE k NOT IN ('mes', 'cierre_id', 'zona', 'total', 'encuestadores'))
       OR jsonb_typeof(d -> 'cierre_id') IS DISTINCT FROM 'number' THEN
      RAISE EXCEPTION 'un cierre se hace con invoke.cerrar_liquidacion' USING ERRCODE = 'check_violation';
    END IF;
    SELECT * INTO c FROM invoke.liquidacion_cierre x WHERE x.id = (d ->> 'cierre_id')::bigint;
    IF c.id IS NULL OR c.mes <> v_mes OR c.cerrado_por <> NEW.autor OR c.zona IS DISTINCT FROM d ->> 'zona'
       OR c.total IS DISTINCT FROM (d ->> 'total')::numeric OR c.encuestadores IS DISTINCT FROM (d ->> 'encuestadores')::int
       OR EXISTS (SELECT 1 FROM invoke.evento e WHERE e.tipo = 'liquidacion_cerrada' AND e.datos ->> 'cierre_id' = c.id::text) THEN
      RAISE EXCEPTION 'un cierre se hace con invoke.cerrar_liquidacion' USING ERRCODE = 'check_violation';
    END IF;
  ELSIF NEW.tipo = 'liquidacion_reabierta' THEN
    IF EXISTS (SELECT 1 FROM jsonb_object_keys(d) k WHERE k NOT IN ('mes', 'motivo', 'cierre_id', 'total_cerrado'))
       OR btrim(COALESCE(d ->> 'motivo', '')) = '' THEN
      RAISE EXCEPTION 'reabrir un mes pide un motivo' USING ERRCODE = 'check_violation';
    END IF;
    v_motivos := invoke.liquidacion_motivos_reapertura(v_mes);
    IF cardinality(v_motivos) > 0 THEN
      RAISE EXCEPTION '%', v_motivos[1] USING ERRCODE = 'check_violation';
    END IF;
    SELECT * INTO c FROM invoke.liquidacion_cierre x WHERE x.id = invoke.liquidacion_cierre_vigente(v_mes);
    NEW.datos := jsonb_build_object('mes', v_mes, 'motivo', btrim(d ->> 'motivo'), 'cierre_id', c.id,
                                    'total_cerrado', c.total);
  ELSIF NEW.tipo = 'liquidacion_configurada' THEN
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
  FOR EACH ROW WHEN (NEW.tipo IN ('liquidacion_configurada', 'liquidacion_cerrada', 'liquidacion_reabierta',
                                  'liquidacion_descargada'))
  EXECUTE FUNCTION invoke.tg_evento_liquidacion();

-- ═════════════════════════════ L. Quién ejecuta como el dueño ═════════════════════════════
-- Las de las pantallas y el disparador leen y escriben tablas sin GRANT; cada una mira el rol antes (R104.6). Las
-- internas (liquidacion_validar_desde, el estado del mes, los textos, los porqués del cierre y la reapertura, y las del
-- cálculo y los ajustes: logueado_por_dia, liquidacion_completas, liquidacion_calculo, liquidacion_codigo_vigente,
-- liquidacion_cambios, liquidacion_ajustes, liquidacion_viva) no llevan GRANT: las llaman estas, que ya corren como el
-- dueño. Las de la sala y el cierre con jit apagado: compilar el plan cuesta más que correrlo. Y con plan propio en
-- cada llamada (plan_cache_mode): plpgsql guarda el plan de sus consultas por conexión y, desde la sexta ejecución,
-- puede pasar al plan genérico, que sobre el cálculo del mes tarda minutos en lugar de un segundo; las conexiones del
-- pool se reusan (y P1 pide el resumen cada 5 minutos), así que la pantalla se colgaba en una instancia caliente.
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
  SECURITY DEFINER SET search_path = invoke, pg_temp SET jit = off SET plan_cache_mode = force_custom_plan;
ALTER FUNCTION invoke.liquidacion_resumen(text, date, text, bigint)
  SECURITY DEFINER SET search_path = invoke, pg_temp SET jit = off SET plan_cache_mode = force_custom_plan;
ALTER FUNCTION invoke.cerrar_liquidacion(text, date, text, numeric, integer)
  SECURITY DEFINER SET search_path = invoke, pg_temp SET jit = off SET plan_cache_mode = force_custom_plan;
ALTER FUNCTION invoke.reabrir_liquidacion(text, date, text, numeric) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.registrar_liquidacion_descargada(text, date, text, bigint)
  SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.tg_evento_liquidacion() SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.liquidacion_ajustes(date) SET plan_cache_mode = force_custom_plan;

-- ═════════════════════════════ M. Accesos (también en db/accesos_esperados.txt) ═════════════════════════════
-- Solo invoke_app y solo EXECUTE: ninguno sobre las tablas ni las secuencias, ninguno a invoke_lectura.
GRANT EXECUTE ON FUNCTION invoke.puede_ver_liquidacion(text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.configurar_valor_estudio(text, bigint, date, numeric, boolean, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.configurar_condicion(text, text, date, text, numeric, numeric, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.configurar_parametros(text, date, numeric, numeric, integer, integer, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_historial(text, text, text, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_condiciones(text, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_mes(text, date, text, bigint, bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_resumen(text, date, text, bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.cerrar_liquidacion(text, date, text, numeric, integer) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.reabrir_liquidacion(text, date, text, numeric) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.registrar_liquidacion_descargada(text, date, text, bigint) TO invoke_app;

-- ═════════════════════════════ N. Hechos: los tipos nuevos (último, NOT VALID) ═════════════════════════════
-- La lista de 0048 más liquidacion_configurada (R104.1), liquidacion_cerrada y liquidacion_reabierta (R104.4) y
-- liquidacion_descargada (R104.5). NOT VALID y al final, como en la 0046, la 0047 y la 0048: no recorre el log con las
-- escrituras frenadas; el VALIDATE va aparte en la guía.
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
  'liquidacion_configurada', 'liquidacion_cerrada', 'liquidacion_reabierta', 'liquidacion_descargada')) NOT VALID;
