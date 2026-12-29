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
-- internas (liquidacion_validar_desde, liquidacion_cierre_vigente, liquidacion_ultimo_cerrado) no llevan GRANT: las
-- llaman estas, que ya corren como el dueño.
ALTER FUNCTION invoke.puede_ver_liquidacion(text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.configurar_valor_estudio(text, bigint, date, numeric, boolean, text)
  SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.configurar_condicion(text, text, date, text, numeric, numeric, text)
  SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.configurar_parametros(text, date, numeric, numeric, integer, integer, text)
  SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.liquidacion_historial(text, text, text, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.liquidacion_condiciones(text, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.tg_evento_liquidacion() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ═════════════════════════════ M. Accesos (también en db/accesos_esperados.txt) ═════════════════════════════
-- Solo invoke_app y solo EXECUTE: ninguno sobre las tablas ni las secuencias, ninguno a invoke_lectura.
GRANT EXECUTE ON FUNCTION invoke.puede_ver_liquidacion(text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.configurar_valor_estudio(text, bigint, date, numeric, boolean, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.configurar_condicion(text, text, date, text, numeric, numeric, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.configurar_parametros(text, date, numeric, numeric, integer, integer, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_historial(text, text, text, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.liquidacion_condiciones(text, text) TO invoke_app;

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
