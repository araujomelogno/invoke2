-- C91 a C99: la base compartida (specs/INVOKE 2 — C91 a C99 editor, exportación, suplentes e inactividad.md).
--
-- Lo que los nueve pedidos agregan a tablas que ya existen, en una sola migración corta: las columnas, el
-- control de las cuotas y los tres tipos de evento nuevos. Las funciones y disparadores de cada pedido van
-- en 0044 (C93, suplentes) y 0045 (el reloj, C94 y C99), que solo crean funciones.
--
-- * Todas las columnas nuevas están acá para que el «cached plan must not change result type» de los
--   `SELECT *` preparados sobre invoke.estudio y invoke.participante_estado (pacer, sala, Functions) pase
--   una sola vez: la guía reinicia lo que corresponde después de esta migración.
-- * Los candados se toman todos al principio, empezando por invoke.evento, y la migración nunca espera un
--   candado teniendo otro. Una escritura de la sala toma evento con el INSERT y recién después lee caso y
--   estudio (tg_evento_validar) y escribe participante_estado; una transacción de la sala también puede
--   leer estudio o caso antes de insertar un evento. Si la migración esperara estudio teniendo evento (o al
--   revés, que era el orden de antes: el CHECK de evento al final), el ciclo con esa escritura lo cortaría
--   el detector de deadlocks, y la que aborta es la que completó el ciclo: la escritura de la sala. Por eso
--   el bloque de abajo espera evento sin tener nada y pide el resto con NOWAIT; si alguno está tomado,
--   suelta evento (el bloque con EXCEPTION es una subtransacción: al deshacerse libera sus candados), deja
--   pasar a la sala 50 ms y vuelve a probar.
-- * Cinco segundos en total para conseguirlos: si no, la migración falla entera con lock_not_available y
--   se vuelve a correr, en lugar de dejar la sala esperando detrás de la cola del lock. Mientras espera
--   evento (como mucho esos 5 s), y una vez que lo tiene hasta el commit (milisegundos: las columnas nuevas
--   tienen DEFAULT constante y no reescriben tablas), las escrituras y lecturas de evento esperan.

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
      LOCK TABLE invoke.caso IN SHARE ROW EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.estudio, invoke.guia, invoke.cuota, invoke.participante_estado IN ACCESS EXCLUSIVE MODE NOWAIT;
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

-- ─────────────────────────── C93: el modo de suplentes y la guía de suplentes ───────────────────────────

-- R93.1: uno a uno (la ranura que ya existe), por cuota o libre. R93.2 (no se cambia con intentos) es un
-- disparador de 0044.
ALTER TABLE invoke.estudio ADD COLUMN modo_suplentes text NOT NULL DEFAULT 'uno_a_uno'
  CONSTRAINT estudio_modo_suplentes_check CHECK (modo_suplentes IN ('uno_a_uno', 'cuota', 'libre'));

-- R93.3: la marca va en la guía, no en el caso. Las guías de antes son todas titulares.
ALTER TABLE invoke.guia ADD COLUMN de_suplentes boolean NOT NULL DEFAULT false;

-- ─────────────────────────── C99: la tolerancia y el tramo inactivo abierto ───────────────────────────

-- R99.1: minutos, por estudio, 5 por omisión. Se cambia en caliente; R99.2: no reescribe el pasado (los
-- tramos son eventos con su `tolerancia_min`).
ALTER TABLE invoke.estudio ADD COLUMN tolerancia_inactividad_min integer NOT NULL DEFAULT 5
  CONSTRAINT estudio_tolerancia_inactividad_check CHECK (tolerancia_inactividad_min BETWEEN 1 AND 60);

-- La proyección operativa del tramo inactivo abierto (si lo hay) del participante. La escribe solo el
-- disparador de eventos (0045), como el resto de participante_estado; ningún reporte la lee.
ALTER TABLE invoke.participante_estado
  ADD COLUMN inactivo_desde timestamptz,
  ADD COLUMN inactivo_caso  bigint REFERENCES invoke.caso,
  ADD CONSTRAINT participante_estado_inactivo_check CHECK ((inactivo_desde IS NULL) = (inactivo_caso IS NULL));

-- ─────────────────────────── C91 y C98: lo que una cuota no puede usar ───────────────────────────

-- El cuerpo de 0028 más dos rechazos (regla 3):
-- * C91: un enunciado no tiene valor; una cuota sobre él no se llenaría nunca.
-- * C98 (R98.4): una cuota activa sobre una pregunta oculta tampoco. El editor ya no deja ocultar una
--   pregunta que una cuota usa; esto es el respaldo de la base, y por eso el disparador también mira
--   `activa` (reactivar una cuota se controla).
-- Desactivar una cuota sin cambiarle la condición no se controla: no puede empeorar nada, y si el
-- cuestionario cambió desde que se creó tiene que poder apagarse.
CREATE OR REPLACE FUNCTION invoke.tg_cuota_tipos_permitidos() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  def jsonb;
  v text;
  q jsonb;
BEGIN
  IF TG_OP = 'UPDATE' AND NOT NEW.activa AND NEW.condicion IS NOT DISTINCT FROM OLD.condicion THEN
    RETURN NEW;
  END IF;
  SELECT definicion INTO def FROM invoke.cuestionario WHERE estudio_id = NEW.estudio_id ORDER BY version DESC LIMIT 1;
  IF def IS NULL THEN
    RETURN NEW;
  END IF;
  FOREACH v IN ARRAY invoke.condicion_variables(NEW.condicion) LOOP
    SELECT x INTO q FROM jsonb_path_query(def, 'strict $.bloques[*].pantallas[*].preguntas[*]') x
     WHERE x ->> 'id' = invoke.pregunta_de_variable(v) LIMIT 1;
    IF q ->> 'tipo' = 'enunciado' THEN
      RAISE EXCEPTION 'una cuota no puede usar %: es un enunciado, que no tiene valor', v
        USING ERRCODE = 'check_violation';
    END IF;
    IF q ->> 'tipo' IN ('ranking', 'suma', 'tabla') OR (q ->> 'tipo' = 'grilla' AND q ->> 'tipo_celda' = 'multiple') THEN
      RAISE EXCEPTION 'una cuota no puede usar % (%): las preguntas ranking, suma, tabla y las grillas múltiples no entran en cuotas',
        v, CASE WHEN q ->> 'tipo' = 'grilla' THEN 'grilla múltiple' ELSE q ->> 'tipo' END
        USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.activa AND COALESCE((q ->> 'oculta')::boolean, false) THEN
      RAISE EXCEPTION 'la cuota «%» no puede usar %: la pregunta % está oculta en el cuestionario y la cuota no se llenaría nunca',
        NEW.nombre, v, q ->> 'id'
        USING ERRCODE = 'check_violation';
    END IF;
  END LOOP;
  RETURN NEW;
END $$;
-- Sin GRANT: CREATE OR REPLACE conserva dueño y ACL, y una función de disparador no lleva EXECUTE.
DROP TRIGGER cuota_tipos_permitidos ON invoke.cuota;
CREATE TRIGGER cuota_tipos_permitidos BEFORE INSERT OR UPDATE OF condicion, activa ON invoke.cuota
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_cuota_tipos_permitidos();

-- ─────────────────────────── hechos: tres tipos nuevos (último, NOT VALID) ───────────────────────────

-- La lista de 0036 más inactividad_iniciada, inactividad_terminada (C99) y suplente_activado (C93).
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
  'inactividad_iniciada', 'inactividad_terminada', 'suplente_activado')) NOT VALID;
