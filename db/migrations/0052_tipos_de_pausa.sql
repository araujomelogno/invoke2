-- C107: tipos de pausa (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md, «C107 Tipos de pausa»).
-- Exige C104 (0049): cambia la regla del mínimo de horas del jornal.
--
-- R107.1, los tipos (DI-270):
--
-- * `invoke.tipo_pausa` (el tipo, con `codigo_sistema` para los dos automáticos) y `invoke.tipo_pausa_version` (nombre,
--   activo, si cuenta como horas trabajadas, minutos máximos y orden). Las dos solo se agregan (ni UPDATE ni DELETE ni
--   TRUNCATE): lo vigente de un tipo es su versión de mayor id. No hay borrado: un tipo se desactiva.
-- * De arranque: Almuerzo (no cuenta) y Capacitación (cuenta), editables; Inactividad (C99) y No atendió (C16), del
--   sistema: cuentan, se ven en la lista y no se editan ni se ofrecen.
-- * `configurar_tipo_pausa` (solo la administración) agrega una versión y deja el hecho `tipo_pausa_configurado` con
--   quién y la foto completa de la versión. Nombres únicos sin distinguir mayúsculas ni espacios, y reservados los
--   códigos de las pausas automáticas (`inactividad`, `no_atendio`, `fin_inactividad`): el puesto y la base los buscan
--   en el motivo.
--
-- R107.2, la pausa con tipo, validada en la base (regla 3, DI-271): `evento_validar_pausa`.
--
-- * La pausa del encuestador (autor NULL) lleva `tipo_pausa_id` de un tipo activo y no del sistema; si no, no se pausa.
--   La base reescribe los datos: `{estado, motivo: nombre del tipo, tipo_pausa_id, tipo_pausa_version, sesion_id}`. El
--   tipo viaja en el motivo, con su identificador y la versión, que es la foto: cambiar después si un tipo cuenta no
--   cambia las pausas ya hechas.
-- * Las automáticas (autor `sistema` con motivo `inactividad`, autor `pacer` con motivo `no_atendio`) reciben el tipo
--   del sistema y su versión, con el mismo motivo: `_deshacer_pausa_automatica` y el puesto siguen igual.
-- * Cualquier otra pausa se rechaza, y un estado que no es pausa no lleva tipo. La pausa con que arranca una sesión
--   (`sesion_iniciada`) no es un evento: no tiene tipo y cuenta como trabajada, como las pausas de antes de C107.
--
-- R107.3, la card: con el tipo de la pausa, C16 no cierra la sesión por falta de interacción (DI-272): «no corta la
-- pausa ni saca al encuestador». El cierre sin latido (90 s) sigue.
--
-- R107.4, horas trabajadas (DI-273, DI-274):
--
-- * `pausas_por_dia`: los pedazos de cada pausa con tipo, de su evento hasta la primera transición del participante,
--   el fin de su sesión o ahora, partidos en la medianoche de la zona. Si cuenta sale de la versión de la pausa.
-- * `trabajado_por_dia`: logueado (C99, el de `logueado_por_dia`) menos las pausas de tipos que no cuentan.
-- * `liquidacion_calculo` usa las horas trabajadas para el mínimo del jornal (la columna `logueado_s` de la liquidación
--   pasa a ser «horas para el mínimo = horas trabajadas»); `calificado` sigue con el tiempo logueado. Un mes cerrado
--   devuelve lo guardado; una pausa con tipo que llega tarde a un mes cerrado entra como ajuste en el primer mes abierto
--   (`liquidacion_ajustes`). Antes de esta migración ninguna pausa tiene versión: aplicarla no genera ajustes.
-- * El informe de inactividad suma `informe_trabajado` y `informe_pausas`; `informe_inactividad` no cambia.
-- * Índice parcial `evento_pausa_idx`, con la guarda de la 0047 (DI-233).
--
-- Candados como en la 0048 y la 0049: evento primero (ACCESS EXCLUSIVE: disparador, índice y CHECK), esperándolo sin
-- tener nada. Las tablas nuevas no tienen claves foráneas a tablas que lea la sala. Cinco segundos en total; si no,
-- falla entera y se vuelve a correr. El CHECK de los tipos de evento va al final, NOT VALID: se valida aparte en la guía.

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

-- ═════════════════════════════ A. El índice de las pausas con tipo (DI-273) ═════════════════════════════
-- Las horas trabajadas de un mes buscan solo las pausas con tipo: sin el índice recorrerían todos los estado_participante.
-- Empieza vacío (antes de esta migración ninguna pausa tiene versión). La guarda de la 0047 (DI-233): un CREATE INDEX
-- CONCURRENTLY que falla deja el índice inválido, y IF NOT EXISTS lo saltearía; con más de un millón de eventos se arma
-- antes, con CONCURRENTLY, en el paso de la guía.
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
    ('evento_pausa_idx',
     'CREATE INDEX evento_pausa_idx ON invoke.evento USING btree (ocurrido_en) '
     'WHERE ((tipo = ''estado_participante''::text) AND (datos ? ''tipo_pausa_version''::text))')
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

CREATE INDEX IF NOT EXISTS evento_pausa_idx ON invoke.evento (ocurrido_en)
  WHERE tipo = 'estado_participante' AND datos ? 'tipo_pausa_version';

-- ═════════════════════════════ B. Los tipos (R107.1, DI-270): se agregan, nunca se cambian ═════════════════════════════

CREATE TABLE invoke.tipo_pausa (
  id              bigserial PRIMARY KEY,
  codigo_sistema  text UNIQUE CHECK (codigo_sistema IN ('inactividad', 'no_atendio')),
  creado_por      text NOT NULL,
  creado_en       timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER tipo_pausa_inmutable BEFORE UPDATE OR DELETE ON invoke.tipo_pausa
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();
CREATE TRIGGER tipo_pausa_inmutable_truncate BEFORE TRUNCATE ON invoke.tipo_pausa
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_inmutable();

CREATE TABLE invoke.tipo_pausa_version (
  id                 bigserial PRIMARY KEY,
  tipo_pausa_id      bigint NOT NULL REFERENCES invoke.tipo_pausa,
  nombre             text NOT NULL CHECK (btrim(nombre) <> '' AND nombre = btrim(nombre) AND length(nombre) <= 40),
  activo             boolean NOT NULL,
  cuenta_trabajadas  boolean NOT NULL,
  minutos_maximos    integer CHECK (minutos_maximos BETWEEN 1 AND 1440),
  orden              integer NOT NULL CHECK (orden >= 0),
  creado_por         text NOT NULL,
  creado_en          timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX tipo_pausa_version_idx ON invoke.tipo_pausa_version (tipo_pausa_id, id DESC);
CREATE TRIGGER tipo_pausa_version_inmutable BEFORE UPDATE OR DELETE ON invoke.tipo_pausa_version
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_inmutable();
CREATE TRIGGER tipo_pausa_version_inmutable_truncate BEFORE TRUNCATE ON invoke.tipo_pausa_version
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_inmutable();

-- De arranque (la tabla del pedido). Sin hecho, como la versión 1 del diccionario (0037): no lo cargó nadie.
WITH t AS (
  INSERT INTO invoke.tipo_pausa (codigo_sistema, creado_por)
  VALUES (NULL, 'migracion_0052'), (NULL, 'migracion_0052'), ('inactividad', 'migracion_0052'), ('no_atendio', 'migracion_0052')
  RETURNING id, codigo_sistema
), n AS (
  SELECT t.id, t.codigo_sistema, row_number() OVER (ORDER BY t.id) AS k FROM t
)
INSERT INTO invoke.tipo_pausa_version (tipo_pausa_id, nombre, activo, cuenta_trabajadas, minutos_maximos, orden, creado_por)
SELECT n.id, v.nombre, true, v.cuenta, NULL, v.orden, 'migracion_0052'
FROM n JOIN (VALUES (1, 'Almuerzo', false, 10), (2, 'Capacitación', true, 20), (3, 'Inactividad', true, 900),
                    (4, 'No atendió', true, 910)) v (k, nombre, cuenta, orden) ON v.k = n.k
ORDER BY n.k;

-- La versión vigente de cada tipo (la de mayor id), con si es del sistema.
CREATE FUNCTION invoke.tipos_pausa_vigentes()
RETURNS TABLE (tipo_pausa_id bigint, version_id bigint, codigo_sistema text, nombre text, activo boolean,
               cuenta_trabajadas boolean, minutos_maximos integer, orden integer)
LANGUAGE sql STABLE AS $$
  SELECT DISTINCT ON (v.tipo_pausa_id) v.tipo_pausa_id, v.id, t.codigo_sistema, v.nombre, v.activo, v.cuenta_trabajadas,
         v.minutos_maximos, v.orden
  FROM invoke.tipo_pausa_version v JOIN invoke.tipo_pausa t ON t.id = v.tipo_pausa_id
  ORDER BY v.tipo_pausa_id, v.id DESC
$$;

-- Crear (p_tipo NULL), editar, desactivar o reactivar un tipo: una versión nueva y su hecho, con quién. Devuelve el id
-- del tipo. Sin cambios no escribe nada. Lo del sistema no se edita.
CREATE FUNCTION invoke.configurar_tipo_pausa(p_uid text, p_tipo bigint, p_nombre text, p_activo boolean, p_cuenta boolean,
                                             p_minutos integer, p_orden integer) RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_nombre text := btrim(COALESCE(p_nombre, ''));
  v_previa record;
  v_tipo   bigint := p_tipo;
  v_id     bigint;
  v_accion text;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración configura los tipos de pausa' USING ERRCODE = 'insufficient_privilege';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.tipo_pausa', 0));
  IF v_nombre = '' THEN
    RAISE EXCEPTION 'el tipo de pausa necesita un nombre' USING ERRCODE = 'check_violation';
  END IF;
  IF length(v_nombre) > 40 THEN
    RAISE EXCEPTION 'el nombre del tipo de pausa tiene hasta 40 caracteres' USING ERRCODE = 'check_violation';
  END IF;
  IF lower(v_nombre) IN ('inactividad', 'no_atendio', 'fin_inactividad') THEN
    RAISE EXCEPTION '«%» es un nombre reservado de las pausas automáticas', v_nombre USING ERRCODE = 'check_violation';
  END IF;
  IF p_activo IS NULL OR p_cuenta IS NULL THEN
    RAISE EXCEPTION 'falta decir si el tipo está activo y si cuenta como horas trabajadas' USING ERRCODE = 'check_violation';
  END IF;
  IF p_minutos IS NOT NULL AND p_minutos NOT BETWEEN 1 AND 1440 THEN
    RAISE EXCEPTION 'los minutos máximos van de 1 a 1440, o vacío' USING ERRCODE = 'check_violation';
  END IF;
  IF p_orden IS NULL OR p_orden < 0 THEN
    RAISE EXCEPTION 'el orden es un número entero desde 0' USING ERRCODE = 'check_violation';
  END IF;
  IF p_tipo IS NOT NULL THEN
    SELECT * INTO v_previa FROM invoke.tipos_pausa_vigentes() x WHERE x.tipo_pausa_id = p_tipo;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'no existe el tipo de pausa %', p_tipo USING ERRCODE = 'no_data_found';
    END IF;
    IF v_previa.codigo_sistema IS NOT NULL THEN
      RAISE EXCEPTION 'los tipos del sistema no se editan' USING ERRCODE = 'check_violation';
    END IF;
  END IF;
  IF EXISTS (SELECT 1 FROM invoke.tipos_pausa_vigentes() x
             WHERE lower(x.nombre) = lower(v_nombre) AND x.tipo_pausa_id IS DISTINCT FROM p_tipo) THEN
    RAISE EXCEPTION 'ya hay un tipo de pausa «%»', v_nombre USING ERRCODE = 'unique_violation';
  END IF;
  IF p_tipo IS NULL THEN
    INSERT INTO invoke.tipo_pausa (creado_por) VALUES (p_uid) RETURNING id INTO v_tipo;
    v_accion := 'creado';
  ELSIF v_previa.nombre = v_nombre AND v_previa.activo = p_activo AND v_previa.cuenta_trabajadas = p_cuenta
        AND v_previa.minutos_maximos IS NOT DISTINCT FROM p_minutos AND v_previa.orden = p_orden THEN
    RETURN p_tipo;
  ELSIF v_previa.activo AND NOT p_activo THEN
    v_accion := 'desactivado';
  ELSIF NOT v_previa.activo AND p_activo THEN
    v_accion := 'reactivado';
  ELSE
    v_accion := 'editado';
  END IF;
  INSERT INTO invoke.tipo_pausa_version (tipo_pausa_id, nombre, activo, cuenta_trabajadas, minutos_maximos, orden, creado_por)
  VALUES (v_tipo, v_nombre, p_activo, p_cuenta, p_minutos, p_orden, p_uid)
  RETURNING id INTO v_id;
  INSERT INTO invoke.evento (tipo, autor, datos)
  VALUES ('tipo_pausa_configurado', p_uid,
          jsonb_build_object('tipo_pausa_id', v_tipo, 'version_id', v_id, 'accion', v_accion, 'nombre', v_nombre,
                             'activo', p_activo, 'cuenta_trabajadas', p_cuenta, 'minutos_maximos', p_minutos,
                             'orden', p_orden));
  RETURN v_tipo;
END $$;

-- La pantalla de Administración: cada tipo con su versión vigente, si es del sistema, si se edita y si se ofrece, y su
-- historial (qué cambió, quién y cuándo; lo de arranque, sin quién).
CREATE FUNCTION invoke.tipos_pausa_admin(p_uid text) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'solo la administración configura los tipos de pausa' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN (
    WITH h AS (
      SELECT v.*, lag(v.activo) OVER (PARTITION BY v.tipo_pausa_id ORDER BY v.id) AS activo_antes,
             row_number() OVER (PARTITION BY v.tipo_pausa_id ORDER BY v.id) AS n
      FROM invoke.tipo_pausa_version v
    ), hist AS (
      SELECT h.tipo_pausa_id,
             jsonb_agg(jsonb_build_object(
               'version_id', h.id, 'nombre', h.nombre, 'activo', h.activo, 'cuenta_trabajadas', h.cuenta_trabajadas,
               'minutos_maximos', h.minutos_maximos, 'orden', h.orden, 'cuando', h.creado_en,
               'quien', CASE WHEN h.creado_por = 'migracion_0052' THEN NULL ELSE COALESCE(u.nombre, h.creado_por) END,
               'accion', CASE WHEN h.n = 1 THEN 'creado' WHEN h.activo_antes AND NOT h.activo THEN 'desactivado'
                              WHEN NOT h.activo_antes AND h.activo THEN 'reactivado' ELSE 'editado' END)
               ORDER BY h.id DESC) AS historial
      FROM h LEFT JOIN invoke.usuario u ON u.uid = h.creado_por
      GROUP BY h.tipo_pausa_id
    )
    SELECT COALESCE(jsonb_agg(jsonb_build_object(
             'id', x.tipo_pausa_id, 'version_id', x.version_id, 'nombre', x.nombre, 'activo', x.activo,
             'cuenta_trabajadas', x.cuenta_trabajadas, 'minutos_maximos', x.minutos_maximos, 'orden', x.orden,
             'sistema', x.codigo_sistema IS NOT NULL, 'codigo_sistema', x.codigo_sistema,
             'editable', x.codigo_sistema IS NULL, 'ofrecido', x.codigo_sistema IS NULL AND x.activo,
             'historial', hist.historial)
           ORDER BY x.codigo_sistema IS NOT NULL, x.orden, lower(x.nombre), x.tipo_pausa_id), '[]'::jsonb)
    FROM invoke.tipos_pausa_vigentes() x JOIN hist ON hist.tipo_pausa_id = x.tipo_pausa_id);
END $$;

-- Lo que el puesto ofrece al pausar (R107.2): los activos que no son del sistema, en su orden.
CREATE FUNCTION invoke.tipos_pausa_ofrecidos()
RETURNS TABLE (id bigint, nombre text, minutos_maximos integer, cuenta_trabajadas boolean, orden integer)
LANGUAGE sql STABLE AS $$
  SELECT x.tipo_pausa_id, x.nombre, x.minutos_maximos, x.cuenta_trabajadas, x.orden
  FROM invoke.tipos_pausa_vigentes() x
  WHERE x.activo AND x.codigo_sistema IS NULL
  ORDER BY x.orden, lower(x.nombre), x.tipo_pausa_id
$$;

-- ═════════════════════════════ C. La pausa con tipo, en la base (R107.2, DI-271) ═════════════════════════════
-- Corre después de evento_validar (los BEFORE van por nombre): la pausa del encuestador viene sin autor.
CREATE FUNCTION invoke.tg_evento_pausa() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  d       jsonb := NEW.datos;
  v       record;
  v_ses   uuid;
  v_est   bigint;
  v_cod   text;
BEGIN
  IF NEW.tipo = 'tipo_pausa_configurado' THEN
    IF NOT invoke.es_administrador(NEW.autor) THEN
      RAISE EXCEPTION 'solo la administración configura los tipos de pausa' USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.caso_id IS NOT NULL OR NEW.llamada_id IS NOT NULL OR NEW.estudio_id IS NOT NULL
       OR NEW.participante_id IS NOT NULL OR jsonb_typeof(d) IS DISTINCT FROM 'object'
       OR EXISTS (SELECT 1 FROM jsonb_object_keys(d) k
                  WHERE k NOT IN ('tipo_pausa_id', 'version_id', 'accion', 'nombre', 'activo', 'cuenta_trabajadas',
                                  'minutos_maximos', 'orden'))
       OR jsonb_typeof(d -> 'version_id') IS DISTINCT FROM 'number'
       OR jsonb_typeof(d -> 'tipo_pausa_id') IS DISTINCT FROM 'number'
       OR d ->> 'accion' IS NULL OR d ->> 'accion' NOT IN ('creado', 'editado', 'desactivado', 'reactivado') THEN
      RAISE EXCEPTION 'un tipo de pausa se configura con invoke.configurar_tipo_pausa' USING ERRCODE = 'check_violation';
    END IF;
    SELECT x.* INTO v FROM invoke.tipo_pausa_version x WHERE x.id = (d ->> 'version_id')::bigint;
    IF v.id IS NULL OR v.tipo_pausa_id <> (d ->> 'tipo_pausa_id')::bigint OR v.creado_por <> NEW.autor
       OR v.nombre IS DISTINCT FROM d ->> 'nombre' OR v.activo IS DISTINCT FROM (d ->> 'activo')::boolean
       OR v.cuenta_trabajadas IS DISTINCT FROM (d ->> 'cuenta_trabajadas')::boolean
       OR v.minutos_maximos IS DISTINCT FROM (d ->> 'minutos_maximos')::int OR v.orden IS DISTINCT FROM (d ->> 'orden')::int
       OR EXISTS (SELECT 1 FROM invoke.evento e WHERE e.tipo = 'tipo_pausa_configurado'
                    AND e.datos ->> 'version_id' = v.id::text) THEN
      RAISE EXCEPTION 'un tipo de pausa se configura con invoke.configurar_tipo_pausa' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;

  -- estado_participante
  IF d ->> 'estado' IS DISTINCT FROM 'pausa' THEN
    IF d ? 'tipo_pausa_id' OR d ? 'tipo_pausa_version' THEN
      RAISE EXCEPTION 'solo una pausa lleva tipo' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  SELECT pe.sesion_id, pe.estudio_id INTO v_ses, v_est
  FROM invoke.participante_estado pe WHERE pe.participante_id = NEW.participante_id;
  IF NEW.autor IS NULL THEN
    IF jsonb_typeof(d -> 'tipo_pausa_id') IS DISTINCT FROM 'number' THEN
      RAISE EXCEPTION 'elegí el tipo de pausa: sin tipo no se pausa' USING ERRCODE = 'check_violation';
    END IF;
    SELECT x.* INTO v FROM invoke.tipos_pausa_vigentes() x WHERE x.tipo_pausa_id = (d ->> 'tipo_pausa_id')::bigint;
    IF v.tipo_pausa_id IS NULL OR v.codigo_sistema IS NOT NULL THEN
      RAISE EXCEPTION 'elegí el tipo de pausa: sin tipo no se pausa' USING ERRCODE = 'check_violation';
    END IF;
    IF NOT v.activo THEN
      RAISE EXCEPTION 'el tipo de pausa «%» ya no está activo: elegí otro', v.nombre USING ERRCODE = 'check_violation';
    END IF;
    NEW.datos := jsonb_strip_nulls(jsonb_build_object('estado', 'pausa', 'motivo', v.nombre,
                                                      'tipo_pausa_id', v.tipo_pausa_id, 'tipo_pausa_version', v.version_id,
                                                      'sesion_id', v_ses));
    NEW.estudio_id := COALESCE(NEW.estudio_id, v_est);
    RETURN NEW;
  END IF;
  IF NEW.autor = 'sistema' AND d ->> 'motivo' = 'inactividad' THEN
    v_cod := 'inactividad';
  ELSIF NEW.autor = 'pacer' AND d ->> 'motivo' = 'no_atendio' THEN
    v_cod := 'no_atendio';
  ELSE
    RAISE EXCEPTION 'una pausa la pide el encuestador con su tipo; las automáticas son la de inactividad (sistema) y la de no_atendio (pacer)'
      USING ERRCODE = 'check_violation';
  END IF;
  SELECT x.* INTO v FROM invoke.tipos_pausa_vigentes() x WHERE x.codigo_sistema = v_cod;
  NEW.datos := d - 'tipo_pausa_id' - 'tipo_pausa_version' - 'sesion_id'
               || jsonb_strip_nulls(jsonb_build_object('tipo_pausa_id', v.tipo_pausa_id, 'tipo_pausa_version', v.version_id,
                                                       'sesion_id', v_ses));
  RETURN NEW;
END $$;
CREATE TRIGGER evento_validar_pausa BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('estado_participante', 'tipo_pausa_configurado'))
  EXECUTE FUNCTION invoke.tg_evento_pausa();

-- ═════════════════════════════ D. C16 con una pausa con tipo (R107.3, DI-272) ═════════════════════════════

-- El cuerpo de 0045 con un cambio: el cierre por falta de interacción no corre mientras el encuestador está en una
-- pausa que pidió, con su tipo (el último estado_participante de su sesión actual, de autor NULL y con versión). La
-- pausa no lo saca: la sala la ve con su tipo y sus minutos. El cierre sin latido sigue igual; la pausa con que
-- arranca la sesión y la automática de inactividad siguen cerrando a los 20 minutos, como hoy.
CREATE OR REPLACE FUNCTION invoke.sesiones_vencidas(p_sin_latido interval, p_inactividad interval)
RETURNS TABLE (participante_id bigint, motivo text, cerrada_en timestamptz)
LANGUAGE sql STABLE AS $$
  SELECT x.participante_id,
         CASE WHEN x.visto < clock_timestamp() - p_sin_latido THEN 'sin_latido' ELSE 'inactividad' END,
         CASE WHEN x.visto < clock_timestamp() - p_sin_latido THEN x.visto
              WHEN x.inactivo_desde IS NOT NULL THEN GREATEST(x.visto, x.actividad)
              ELSE x.actividad END
  FROM (
    SELECT pe.participante_id, pe.estado, pe.llamada_id, pe.inactivo_desde, COALESCE(l.escucha, false) AS escucha,
           COALESCE(l.visto_en, pe.desde) AS visto,
           GREATEST(COALESCE(l.interaccion_en, pe.desde), pe.desde) AS actividad,
           COALESCE(pt.con_tipo, false) AS pausa_con_tipo
    FROM invoke.participante_estado pe
    LEFT JOIN invoke.latido l ON l.participante_id = pe.participante_id
    LEFT JOIN LATERAL (
      SELECT u.autor IS NULL AND u.datos ? 'tipo_pausa_version' AND u.datos ->> 'sesion_id' = pe.sesion_id::text AS con_tipo
      FROM invoke.evento u
      WHERE pe.estado = 'pausa' AND u.participante_id = pe.participante_id AND u.tipo = 'estado_participante'
      ORDER BY u.ocurrido_en DESC, u.id DESC LIMIT 1) pt ON true
    WHERE pe.estado <> 'desconectado'
  ) x
  WHERE x.visto < clock_timestamp() - p_sin_latido
     OR (NOT x.escucha AND x.llamada_id IS NULL AND x.estado <> 'en_llamada' AND NOT x.pausa_con_tipo
         AND x.actividad < clock_timestamp() - p_inactividad)
$$;

-- ═════════════════════════════ E. Horas trabajadas (R107.4, DI-273) ═════════════════════════════
-- Sin SECURITY DEFINER, sin SET: el planner las inlina (en la liquidación y en el informe).

-- Los pedazos de las pausas con tipo, por día, encuestador, estudio y tipo, con la medianoche de p_zona. Cada pausa
-- empieza en su evento y termina en lo primero que pase después: otra transición del participante (un estado, un caso
-- asignado, una llamada conectada, el inicio o el fin de una sesión, por hora y, a la misma hora, por id; en
-- evento_participante_idx), el fin de su sesión (evento_sesion_fin_idx: cubre un cierre sin latido, fechado en el
-- último latido) o ahora; nunca antes de empezar. Si cuenta como horas trabajadas sale de la versión que la pausa tiene
-- (la foto): cambiar el tipo no cambia lo hecho. Las pausas sin tipo (la del inicio de la sesión, las de antes de C107)
-- no son pedazos: cuentan como trabajadas. Las pausas se buscan desde un día antes del período (evento_pausa_idx) y,
-- como una pausa con tipo puede durar más (C16 ya no cierra la sesión mientras el navegador late, DI-272), también la
-- que venía de antes: de cada encuestador, su última transición anterior a esa cota (evento_participante_idx), si es una
-- pausa con tipo. Las anteriores a esa terminaron antes de la cota (las terminó otra transición), y el cruce con los días
-- descarta la que terminó antes del período. p_solo_no_cuenta: solo las que se restan (las horas trabajadas).
CREATE FUNCTION invoke.pausas_por_dia(p_desde date, p_hasta date, p_zona text, p_estudios bigint[] DEFAULT NULL,
                                      p_solo_no_cuenta boolean DEFAULT false)
RETURNS TABLE (dia date, participante_id bigint, estudio_id bigint, tipo_pausa_id bigint, pausa_s integer, cuenta boolean)
LANGUAGE sql STABLE AS $$
  WITH dias AS (
    SELECT d::date AS dia, d AT TIME ZONE p_zona AS t0, (d + interval '1 day') AT TIME ZONE p_zona AS t1
    FROM generate_series(p_desde::timestamp, p_hasta::timestamp, interval '1 day') d
  ), lim AS (
    SELECT min(t0) AS t0, LEAST(max(t1), clock_timestamp()) AS t1 FROM dias
  ), ini AS (
    SELECT e.id, e.participante_id, e.estudio_id, e.ocurrido_en, e.datos, v.tipo_pausa_id, v.cuenta_trabajadas
    FROM lim
    JOIN invoke.evento e ON e.tipo = 'estado_participante' AND e.datos ? 'tipo_pausa_version'
                        AND e.ocurrido_en >= lim.t0 - interval '1 day' AND e.ocurrido_en < lim.t1
    JOIN invoke.tipo_pausa_version v ON v.id = (e.datos ->> 'tipo_pausa_version')::bigint
    WHERE lim.t0 < lim.t1 AND e.participante_id IS NOT NULL
      AND (p_estudios IS NULL OR e.estudio_id = ANY (p_estudios))
      AND (NOT p_solo_no_cuenta OR NOT v.cuenta_trabajadas)
    UNION ALL
    SELECT e.id, e.participante_id, e.estudio_id, e.ocurrido_en, e.datos, v.tipo_pausa_id, v.cuenta_trabajadas
    FROM lim
    CROSS JOIN invoke.participante p
    CROSS JOIN LATERAL (
      SELECT x.id, x.participante_id, x.estudio_id, x.ocurrido_en, x.datos, x.tipo FROM invoke.evento x
      WHERE x.participante_id = p.id AND x.ocurrido_en < lim.t0 - interval '1 day'
        AND x.tipo IN ('estado_participante', 'caso_asignado', 'llamada_conectada', 'sesion_iniciada', 'sesion_finalizada')
      ORDER BY x.ocurrido_en DESC, x.id DESC LIMIT 1) e
    JOIN invoke.tipo_pausa_version v ON v.id = (e.datos ->> 'tipo_pausa_version')::bigint
    WHERE lim.t0 < lim.t1 AND e.tipo = 'estado_participante'
      AND (p_estudios IS NULL OR e.estudio_id = ANY (p_estudios))
      AND (NOT p_solo_no_cuenta OR NOT v.cuenta_trabajadas)
  ), t AS (
    SELECT ini.participante_id, ini.estudio_id, ini.tipo_pausa_id, ini.cuenta_trabajadas, ini.ocurrido_en AS desde,
           GREATEST(ini.ocurrido_en, LEAST(sig.en, fin.en, clock_timestamp())) AS hasta
    FROM ini
    LEFT JOIN LATERAL (
      SELECT x.ocurrido_en AS en FROM invoke.evento x
      WHERE x.participante_id = ini.participante_id AND x.ocurrido_en >= ini.ocurrido_en
        AND (x.ocurrido_en > ini.ocurrido_en OR x.id > ini.id)
        AND x.tipo IN ('estado_participante', 'caso_asignado', 'llamada_conectada', 'sesion_iniciada', 'sesion_finalizada')
      ORDER BY x.ocurrido_en, x.id LIMIT 1) sig ON true
    LEFT JOIN LATERAL (
      SELECT f.ocurrido_en AS en FROM invoke.evento f
      WHERE f.participante_id = ini.participante_id AND f.tipo = 'sesion_finalizada'
        AND f.datos ->> 'sesion_id' = ini.datos ->> 'sesion_id' AND f.id > ini.id
      ORDER BY f.id LIMIT 1) fin ON true
  )
  SELECT d.dia, t.participante_id, t.estudio_id, t.tipo_pausa_id,
         round(sum(EXTRACT(epoch FROM LEAST(t.hasta, d.t1) - GREATEST(t.desde, d.t0))))::int, t.cuenta_trabajadas
  FROM dias d JOIN t ON t.hasta > d.t0 AND t.desde < d.t1
  GROUP BY d.dia, t.participante_id, t.estudio_id, t.tipo_pausa_id, t.cuenta_trabajadas
$$;

-- Horas trabajadas por día, encuestador y estudio = logueado (logueado_por_dia, la columna de C99) menos las pausas de
-- tipos que no cuentan. Enteros por construcción, como la neta de reloj_caso; los pedazos de pausa están dentro de su
-- sesión, el GREATEST solo cubre el redondeo con varios tipos que no cuentan. Sin GRANT, como logueado_por_dia.
CREATE FUNCTION invoke.trabajado_por_dia(p_desde date, p_hasta date, p_zona text)
RETURNS TABLE (dia date, participante_id bigint, estudio_id bigint, logueado_s integer, trabajado_s integer)
LANGUAGE sql STABLE AS $$
  WITH p AS (
    SELECT x.dia, x.participante_id, x.estudio_id, sum(x.pausa_s) AS s
    FROM invoke.pausas_por_dia(p_desde, p_hasta, p_zona, NULL, true) x
    GROUP BY x.dia, x.participante_id, x.estudio_id
  )
  SELECT l.dia, l.participante_id, l.estudio_id, l.logueado_s, GREATEST(0, l.logueado_s - COALESCE(p.s, 0))::int
  FROM invoke.logueado_por_dia(p_desde, p_hasta, p_zona) l
  LEFT JOIN p ON p.dia = l.dia AND p.participante_id = l.participante_id AND p.estudio_id = l.estudio_id
$$;

-- ═════════════════════════════ F. C104 con horas trabajadas (R107.4, DI-274) ═════════════════════════════

-- La regla de la 0049 con un cambio: el mínimo de horas del jornal se compara con las horas trabajadas (logueado
-- menos las pausas de tipos que no cuentan), que es lo que guarda y muestra la columna logueado_s. calificado sigue
-- siendo «tuvo tiempo logueado en un estudio calificado». Misma firma y mismas columnas: liquidacion_viva, los
-- ajustes, la pantalla, el cierre y la descarga no cambian. Un mes cerrado devuelve sus líneas guardadas.
CREATE OR REPLACE FUNCTION invoke.liquidacion_calculo(p_desde date, p_hasta date, p_zona text,
                                                      p_participantes bigint[] DEFAULT NULL)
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
    SELECT h.participante_id, h.dia, h.estudio_id, h.logueado_s, h.trabajado_s
    FROM invoke.trabajado_por_dia(p_desde, p_hasta, p_zona) h
    WHERE h.logueado_s > 0 AND (p_participantes IS NULL OR h.participante_id = ANY (p_participantes))
  ), base AS (
    SELECT COALESCE(c.participante_id, h.participante_id) AS participante_id, COALESCE(c.dia, h.dia) AS dia,
           COALESCE(c.estudio_id, h.estudio_id) AS estudio_id, COALESCE(c.n, 0) AS n, COALESCE(h.trabajado_s, 0) AS s,
           COALESCE(h.logueado_s, 0) AS lg
    FROM comp c
    FULL JOIN hrs h ON h.participante_id = c.participante_id AND h.dia = c.dia AND h.estudio_id = c.estudio_id
  ), lin AS (
    SELECT p.usuario_uid, b.participante_id, b.dia, b.estudio_id, b.n, b.s, b.lg, cond.condicion,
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
           bool_or(l.calificado AND l.lg > 0) AS calificado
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
COMMENT ON FUNCTION invoke.liquidacion_calculo(date, date, text, bigint[]) IS
  'C104 con C107 (0052): la columna logueado_s son las horas para el mínimo = horas trabajadas (logueado menos las pausas de tipos que no cuentan).';
COMMENT ON COLUMN invoke.liquidacion_linea.logueado_s IS
  'Horas para el mínimo del jornal. Desde la 0052 (C107), horas trabajadas; antes, todo el tiempo logueado (eran iguales: ninguna pausa tenía tipo).';

-- Los ajustes de la 0049 con un cambio: también se recalculan los encuestadores con una pausa con tipo de un mes cerrado
-- registrada desde la foto (una pausa que llega tarde cambia sus horas trabajadas y quizás el complemento). Antes de esta
-- migración ninguna pausa tiene versión, así que aplicarla no genera ajustes.
CREATE OR REPLACE FUNCTION invoke.liquidacion_ajustes(p_destino date)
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
        AND e.registrado_en >= v_desde
      UNION
      -- C107: una pausa con tipo de S registrada desde la foto (llegó tarde) cambia sus horas trabajadas. También la
      -- que empezó antes del mes y seguía (la última transición del encuestador antes de esa cota, como pausas_por_dia).
      SELECT e.participante_id FROM invoke.evento e
      WHERE e.tipo = 'estado_participante' AND e.datos ? 'tipo_pausa_version' AND e.participante_id IS NOT NULL
        AND e.ocurrido_en >= s.mes::timestamp AT TIME ZONE s.zona - interval '1 day'
        AND e.ocurrido_en < (v_fin + 1)::timestamp AT TIME ZONE s.zona
        AND e.registrado_en >= v_desde
      UNION
      SELECT p.id FROM invoke.participante p
      CROSS JOIN LATERAL (
        SELECT x.tipo, x.datos, x.registrado_en FROM invoke.evento x
        WHERE x.participante_id = p.id AND x.ocurrido_en < s.mes::timestamp AT TIME ZONE s.zona - interval '1 day'
          AND x.tipo IN ('estado_participante', 'caso_asignado', 'llamada_conectada', 'sesion_iniciada', 'sesion_finalizada')
        ORDER BY x.ocurrido_en DESC, x.id DESC LIMIT 1) e
      WHERE e.tipo = 'estado_participante' AND e.datos ? 'tipo_pausa_version' AND e.registrado_en >= v_desde) x;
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

-- ═════════════════════════════ G. El informe de inactividad (R107.4) ═════════════════════════════
-- informe_inactividad (0045) no cambia: el informe le suma estas dos, por encuestador y día, sumando los estudios
-- elegidos (NULL: todos), y la aplicación las junta por (día, encuestador).

-- El tiempo logueado (el mismo de informe_inactividad) y las horas trabajadas. Como el dueño: trabajado_por_dia y
-- logueado_por_dia no tienen GRANT (la liquidación las usa solo desde funciones que miran el rol).
CREATE FUNCTION invoke.informe_trabajado(p_desde date, p_hasta date, p_zona text, p_estudios bigint[] DEFAULT NULL)
RETURNS TABLE (dia date, participante_id bigint, logueado_s integer, trabajado_s integer)
LANGUAGE sql STABLE AS $$
  SELECT t.dia, t.participante_id, sum(t.logueado_s)::int, sum(t.trabajado_s)::int
  FROM invoke.trabajado_por_dia(p_desde, p_hasta, p_zona) t
  WHERE p_estudios IS NULL OR t.estudio_id = ANY (p_estudios)
  GROUP BY t.dia, t.participante_id
$$;

-- El tiempo en cada tipo de pausa, con el nombre, si cuenta y el orden de hoy del tipo (los encabezados del informe;
-- una pausa vieja de un tipo renombrado o desactivado se ve con el tipo de hoy).
CREATE FUNCTION invoke.informe_pausas(p_desde date, p_hasta date, p_zona text, p_estudios bigint[] DEFAULT NULL)
RETURNS TABLE (dia date, participante_id bigint, tipo_pausa_id bigint, tipo text, cuenta boolean, orden integer,
               pausa_s integer)
LANGUAGE sql STABLE AS $$
  SELECT p.dia, p.participante_id, p.tipo_pausa_id, v.nombre, v.cuenta_trabajadas, v.orden, sum(p.pausa_s)::int
  FROM invoke.pausas_por_dia(p_desde, p_hasta, p_zona, p_estudios, false) p
  JOIN invoke.tipos_pausa_vigentes() v ON v.tipo_pausa_id = p.tipo_pausa_id
  GROUP BY p.dia, p.participante_id, p.tipo_pausa_id, v.nombre, v.cuenta_trabajadas, v.orden
$$;

-- ═════════════════════════════ H. Quién ejecuta como el dueño ═════════════════════════════
-- configurar_tipo_pausa y tipos_pausa_admin miran el rol (es_administrador) y escriben o leen como el dueño; el disparador
-- lee participante_estado. informe_trabajado, como el dueño por trabajado_por_dia. liquidacion_ajustes recupera su plan
-- propio en cada llamada (CREATE OR REPLACE lo borra), como en la 0049.
ALTER FUNCTION invoke.configurar_tipo_pausa(text, bigint, text, boolean, boolean, integer, integer)
  SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.tipos_pausa_admin(text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.tg_evento_pausa() SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.informe_trabajado(date, date, text, bigint[]) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.liquidacion_ajustes(date) SET plan_cache_mode = force_custom_plan;

-- ═════════════════════════════ I. Accesos (también en db/accesos_esperados.txt) ═════════════════════════════
-- Los tipos se leen (la sala, los informes); se escriben solo por configurar_tipo_pausa. trabajado_por_dia no
-- lleva GRANT (como logueado_por_dia): la llaman la liquidación y informe_trabajado, como el dueño.
GRANT SELECT ON invoke.tipo_pausa, invoke.tipo_pausa_version TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.configurar_tipo_pausa(text, bigint, text, boolean, boolean, integer, integer),
                          invoke.tipos_pausa_admin(text), invoke.tipos_pausa_ofrecidos() TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.tipos_pausa_vigentes(), invoke.pausas_por_dia(date, date, text, bigint[], boolean),
                          invoke.informe_trabajado(date, date, text, bigint[]),
                          invoke.informe_pausas(date, date, text, bigint[]) TO invoke_app, invoke_lectura;

-- ═════════════════════════════ J. Hechos: el tipo nuevo (último, NOT VALID) ═════════════════════════════
-- La lista de 0049 más tipo_pausa_configurado (R107.1): 70 tipos. C105 y C106 no suman tipos. NOT VALID y al final,
-- como desde la 0046: no recorre el log con las escrituras frenadas; el VALIDATE va aparte en la guía.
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
  'liquidacion_configurada', 'liquidacion_cerrada', 'liquidacion_reabierta', 'liquidacion_descargada',
  'tipo_pausa_configurado')) NOT VALID;
