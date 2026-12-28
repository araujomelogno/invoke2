-- C100: recálculo de casos al cambiar reintentos, franjas, topes y cuota
-- (specs/INVOKE 2 — C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md).
--
-- Sección A, franjas (R100.5 y R100.8):
--
-- * R100.5: las franjas dejan de quedar fijas con la primera llamada (se va `franja_congelada`; queda
--   `estudio_primera_llamada`, que usa el modo de suplentes). Para que los reportes no se muevan, cada evento que el
--   tablero ubica en una franja (DI-49: `llamada_originada`, `llamada_descartada`, `caso_asignado`,
--   `disposicion_encuesta`) guarda la suya en `datos.franja` al insertarse (disparador `evento_franja`, en la base:
--   cubre el puesto y el pacer). Lo anterior a esta migración no se reescribe (el log es inmutable, ADR-002): su franja
--   va a `invoke.evento_franja_previa`, escrita una sola vez acá con `franja_de` de hoy, que es la correcta porque
--   hasta acá las franjas no podían cambiar. Los reportes (`llamada`, `cdr_compat`, `tasa_contacto_observada`,
--   `tablero_calcular` y por él `tablero_actualizar`, `reconstruir_tablero` y `tablero_dia`) leen la franja guardada.
--   La franja solo se calcula en vivo para programar reintentos: `intentos_por_franja` se recuenta en cada
--   disposición de teléfono por la hora de cada disposición con las franjas vigentes (DI-239), así renombrar o mover
--   una franja no deja intentos huérfanos.
-- * R100.8: el interruptor `estudio.control_franjas` (prendido por defecto, también en los estudios existentes).
--   Apagado, el próximo intento es la hora de la disposición más la espera: sin ventana y sin tope por franja. El
--   cierre del día (`cierre_de_operacion`) no lo mira (DI-240).
-- * `config_recalculo` es la foto de lo que usa la programación de reintentos, y `proximo_intento_cfg` el algoritmo
--   de la 0034 sobre esa foto: `calcular_proximo_intento` queda como envoltorio (una sola semántica; DI-234).
--
-- Sección B, el núcleo del recálculo (R100.3 y R100.4):
--
-- * `recalculo_objetivos` decide, con una foto de la configuración, qué pasa con cada caso; el aviso
--   (`consecuencias_recalculo`) y la corrida (`recalcular_tanda`) la usan igual (DI-234).
-- * La cola `invoke.recalculo` (gana el último, tandas de 500 con SKIP LOCKED, `pedir_recalculo`; DI-236).
-- * Tres hechos nuevos: `recalculo_iniciado`, `caso_recalculado` (que `aplicar_evento_caso` aplica tal cual) y
--   `recalculo_terminado`; solo los escribe la base (DI-235). `cerrar_caso` deja de duplicar el cierre al reconstruir.
-- * `invoke.evento_resultado`: la fila que dejó en vivo cada hecho que depende de la configuración; la reconstrucción
--   parte de la última, así no depende de la configuración vigente (DI-235).
-- * Gana el último: la base se hereda dentro de una cadena de recálculos sin terminar (`base_recalculo`), y la reserva
--   y el suplente de un cierre los deja el final de una corrida terminada, no cada tanda.
-- * Topes de los casos sin base (DI-238) y `clasificar_casos` con la reapertura (DI-243).
--
-- Sección C, el disparo (R100.1, R100.2 y P1):
--
-- * Cada cambio de lo que usa el recálculo (reglas, franjas, topes, control de franjas, zona horaria, cuotas de
--   entrevista y el objetivo de completas que las mueve) anota la foto de antes; al confirmar se compara con la de
--   después y, si cambió algo, deja un solo `recalculo_iniciado` por guardado (DI-237). Python confirma al terminar
--   de guardar; un disparador diferido es la red para cualquier otro camino. Reabrir un estudio cerrado recalcula.
-- * `config_propuesta` arma la foto que dejaría un guardado, sin escribir, para el aviso previo.
-- * El trabajo `descargas` toma la cola (`tomar_recalculo`), deja el error (`fallar_recalculo`) y Observabilidad
--   reintenta (`reintentar_recalculo`, solo administración).
--
-- Sección D, el puesto (R100.6):
--
-- * Discar un caso que no es elegible en ese momento (cerrado, de otro encuestador, o con próximo intento en el
--   futuro sin agenda vigente, reserva propia ni entrega desde una reserva o una agenda) lo rechaza la base al
--   insertar la `llamada_originada`, con el texto para el puesto, SQLSTATE 55000 y la pista `caso_no_elegible:<motivo>`
--   (DI-242). Es la misma regla con la que el recálculo decide sacar un caso de la pantalla.
-- * Cada rechazo queda en `invoke.discado_rechazado` (operativa, como `rechazo_por_tope`: no hubo llamada ni hecho
--   del caso); el pacer saltea el caso y sigue.
--
-- Sección E, cuotas de entrevista (R100.7):
--
-- * La disposición 6 Fuera de Cuota guarda los ids de las cuotas llenas que sacaron al caso (`datos.cuotas`).
-- * Un Fuera de Cuota se reabre (recálculo, sección B) solo si la 6 es atribuible a cuotas (las nombra, o es la 6
--   automática de antes de C100 y sus respuestas caen en alguna), ninguna de sus cuotas sigue llena y no supera ningún
--   tope. Queda pendiente, disponible ya, y la entrevista empieza de cero: sus respuestas se descartan con la regla
--   `reapertura` (DI-241). La 6 del flujo del cuestionario, la manual y la corrección de C60 no se reabren.
-- * Una completa que deja de serlo, en un estudio con cuotas de entrevista y algún Fuera de Cuota, recalcula.
--
-- Sección G: el CHECK de tipos de evento con los tres nuevos, NOT VALID y como última sentencia (como 0046 y 0047).
--
-- Candados como en la 0046 y la 0047: evento primero, esperándolo sin tener nada; después estudio, franja,
-- regla_reintento y cuota con NOWAIT. Cinco segundos en total; si no, falla entera y se vuelve a correr. Mientras dura
-- (el relleno de la franja previa: unos 5 s por millón de eventos de esos cuatro tipos) se frenan los INSERT de
-- eventos y las lecturas del estudio: no corta llamadas, pero se aplica fuera del horario de campo.
--
-- Reemplaza funciones y vistas que el pacer consulta en cada vuelta y agrega una columna a `estudio`, que la sala y
-- el pacer leen con SELECT *: las conexiones abiertas pueden tirar «cached plan must not change result type» hasta
-- que se reinician (la guía los reinicia enseguida).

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
      LOCK TABLE invoke.estudio IN ACCESS EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.franja IN ACCESS EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.regla_reintento IN SHARE ROW EXCLUSIVE MODE NOWAIT;
      LOCK TABLE invoke.cuota IN SHARE ROW EXCLUSIVE MODE NOWAIT;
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

-- ═════════════════════════════ A. Franjas (R100.5 y R100.8) ═════════════════════════════

-- ─────────────────────────── A1. R100.5: las franjas se pueden cambiar en campo ───────────────────────────
-- `estudio_primera_llamada` queda: la usan el modo de suplentes (0044) y la pantalla de suplentes.
DROP TRIGGER franja_congelada ON invoke.franja;
DROP FUNCTION invoke.tg_franja_congelada();

-- ─────────────────────────── A2. R100.8: el interruptor ───────────────────────────
-- Con un valor por omisión constante no reescribe la tabla: los estudios existentes y los nuevos, prendidos.
ALTER TABLE invoke.estudio ADD COLUMN control_franjas boolean NOT NULL DEFAULT true;

-- ─────────────────────────── A3. R100.5: cada evento guarda su franja ───────────────────────────
-- Los cuatro tipos que el tablero ubica en una franja (DI-49). Fuera de toda franja guarda JSON null (como
-- `franja_de`). La franja la calcula siempre la base, aunque el evento traiga una: es un hecho del momento, no un dato
-- de quien inserta. Corre antes de `evento_validar` (orden alfabético), que todavía no completó el estudio: lo busca
-- por el caso o por la llamada.
CREATE FUNCTION invoke.tg_evento_franja() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_estudio bigint := NEW.estudio_id;
BEGIN
  IF v_estudio IS NULL AND NEW.caso_id IS NOT NULL THEN
    SELECT estudio_id INTO v_estudio FROM invoke.caso WHERE id = NEW.caso_id;
  END IF;
  IF v_estudio IS NULL AND NEW.llamada_id IS NOT NULL THEN
    SELECT estudio_id INTO v_estudio FROM invoke.evento
    WHERE llamada_id = NEW.llamada_id AND tipo = 'llamada_originada' ORDER BY id LIMIT 1;
  END IF;
  IF v_estudio IS NOT NULL THEN
    NEW.datos := NEW.datos || jsonb_build_object('franja', invoke.franja_de(v_estudio, NEW.ocurrido_en));
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_franja() SET search_path = invoke, pg_temp;
-- Con el candado de evento tomado arriba, ningún INSERT entra entre el disparador y el relleno.
CREATE TRIGGER evento_franja BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('llamada_originada', 'llamada_descartada', 'caso_asignado', 'disposicion_encuesta'))
  EXECUTE FUNCTION invoke.tg_evento_franja();

-- ─────────────────────────── A4. R100.5: la franja de lo anterior ───────────────────────────
-- El log no se reescribe (ADR-002, DI-232): la franja de cada evento previo va a una tabla aparte, escrita una sola vez
-- e inmutable. IF NOT EXISTS: en una base grande la guía la crea y la prellena por tandas antes (franjas todavía
-- congeladas); acá se completa lo que falte. Sin el prellenado, con más de un millón de eventos falla sin cambiar nada.
DO $$
BEGIN
  IF to_regclass('invoke.evento_franja_previa') IS NULL
     AND (SELECT reltuples FROM pg_class WHERE oid = 'invoke.evento'::regclass) > 1e6 THEN
    RAISE EXCEPTION 'falta invoke.evento_franja_previa: con más de un millón de eventos se crea y se prellena antes, por tandas (paso B2 de la guía)'
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS invoke.evento_franja_previa (
  evento_id bigint PRIMARY KEY,
  franja    text
);
COMMENT ON TABLE invoke.evento_franja_previa IS
  'C100 (R100.5): franja de los eventos anteriores a la 0048 que el tablero ubica en una franja; los posteriores la guardan en datos.franja';
-- La misma lógica que franja_de, en conjunto (fila por fila tarda cuatro veces más).
INSERT INTO invoke.evento_franja_previa (evento_id, franja)
SELECT ev.id,
       (SELECT f.nombre FROM invoke.franja f
         WHERE f.estudio_id = ev.estudio_id AND f.tipo_dia = invoke.tipo_dia(x.l::date)
           AND x.l::time >= f.desde AND x.l::time < f.hasta ORDER BY f.desde LIMIT 1)
FROM invoke.evento ev
JOIN invoke.estudio e ON e.id = ev.estudio_id
CROSS JOIN LATERAL (SELECT ev.ocurrido_en AT TIME ZONE e.zona_horaria AS l) x
WHERE ev.tipo IN ('llamada_originada', 'llamada_descartada', 'caso_asignado', 'disposicion_encuesta')
  AND NOT (ev.datos ? 'franja')
  AND NOT EXISTS (SELECT 1 FROM invoke.evento_franja_previa p WHERE p.evento_id = ev.id)
ON CONFLICT (evento_id) DO NOTHING;
CREATE OR REPLACE TRIGGER evento_franja_previa_inmutable BEFORE UPDATE OR DELETE ON invoke.evento_franja_previa
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_evento_inmutable();
CREATE OR REPLACE TRIGGER evento_franja_previa_inmutable_truncate BEFORE TRUNCATE ON invoke.evento_franja_previa
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_evento_inmutable();

-- ─────────────────────────── A5. R100.5: los reportes leen la franja guardada ───────────────────────────

-- La franja de un evento: la guardada si la trae (también null, fuera de franja); si no, la previa.
CREATE FUNCTION invoke.franja_del_evento(p_id bigint, p_datos jsonb) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN p_datos ? 'franja' THEN p_datos ->> 'franja'
              ELSE (SELECT franja FROM invoke.evento_franja_previa WHERE evento_id = p_id) END
$$;

-- 0007: la vista de llamadas suma la franja guardada, al final (CREATE OR REPLACE VIEW solo agrega columnas al final).
CREATE OR REPLACE VIEW invoke.llamada AS
  SELECT o.llamada_id,
         o.estudio_id,
         o.caso_id,
         COALESCE(con.participante_id, o.participante_id) AS participante_id,
         (o.datos ->> 'telefono_id')::bigint AS telefono_id,
         o.datos ->> 'numero'               AS numero,
         o.datos ->> 'modo'                 AS modo,
         COALESCE(o.datos ->> 'tipo', 'encuesta') AS tipo,
         o.ocurrido_en                      AS originada_en,
         ate.ocurrido_en                    AS atendida_en,
         con.ocurrido_en                    AS conectada_en,
         fin.ocurrido_en                    AS finalizada_en,
         (fin.datos ->> 'causa')            AS causa_fin,
         amd.datos ->> 'resultado'          AS amd,
         (dt.datos ->> 'codigo')::smallint  AS disp_tel_original,
         CASE WHEN rc.id IS NOT NULL THEN 32::smallint ELSE (dt.datos ->> 'codigo')::smallint END AS disp_tel,
         rc.id IS NOT NULL                  AS reclasificada,
         des.id IS NOT NULL                 AS descartada,
         gra.datos ->> 'archivo'            AS grabacion,
         EXTRACT(epoch FROM (fin.ocurrido_en - con.ocurrido_en))::integer AS segundos_conectada,
         EXTRACT(epoch FROM (fin.ocurrido_en - o.ocurrido_en))::integer   AS segundos_total,
         CASE WHEN o.datos ? 'franja' THEN o.datos ->> 'franja' ELSE fp.franja END AS franja
  FROM invoke.evento o
  LEFT JOIN invoke.evento_franja_previa fp ON fp.evento_id = o.id
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_atendida'   ORDER BY id LIMIT 1) ate ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_conectada'  ORDER BY id LIMIT 1) con ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_finalizada' ORDER BY id LIMIT 1) fin ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'amd_resultado'      ORDER BY id LIMIT 1) amd ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'disposicion_telefono' LIMIT 1) dt ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'reclasificacion_amd' LIMIT 1) rc ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'llamada_descartada' LIMIT 1) des ON true
  LEFT JOIN LATERAL (SELECT * FROM invoke.evento x WHERE x.llamada_id = o.llamada_id AND x.tipo = 'grabacion' ORDER BY id DESC LIMIT 1) gra ON true
  WHERE o.tipo = 'llamada_originada';

-- 0008: el CDR compatible cuenta mañana y tarde por la franja guardada de cada llamada (sigue contando por nombre:
-- una franja renombrada deja de sumar en esas dos columnas, que son del formato heredado que se retira).
CREATE OR REPLACE VIEW invoke.cdr_compat AS
  SELECT
    l.originada_en                                     AS calldate,
    e.codigo                                           AS campana,
    e.es_estudio                                       AS es_estudio,
    split_part(u.email, '@', 1)                        AS agente,
    l.numero                                           AS dst,
    l.llamada_id::text                                 AS uniqueid,
    COALESCE(l.segundos_total, 0)                      AS duration,
    COALESCE(l.segundos_conectada, 0)                  AS billsec,
    CASE WHEN l.atendida_en IS NOT NULL THEN 'ANSWERED'
         WHEN l.disp_tel = 3 THEN 'BUSY'
         WHEN l.disp_tel IN (7, 8) THEN 'FAILED'
         ELSE 'NO ANSWER' END                          AS disposition,
    invoke.etiqueta_cdr(dt.equivalente_cdr, dt.sin_equivalente, l.disp_tel, dt.etiqueta)
      || '|' ||
    invoke.etiqueta_cdr(de.equivalente_cdr, de.sin_equivalente, enc.codigo, de.etiqueta)
                                                       AS disposicion,
    (SELECT count(*) FROM invoke.llamada x WHERE x.caso_id = l.caso_id AND x.disp_tel IS NOT NULL
       AND x.originada_en <= l.originada_en AND x.franja = 'manana')::int AS intentos_manana,
    (SELECT count(*) FROM invoke.llamada x WHERE x.caso_id = l.caso_id AND x.disp_tel IS NOT NULL
       AND x.originada_en <= l.originada_en AND x.franja = 'tarde')::int AS intentos_tarde,
    c.estrato                                          AS estrato,
    c.origen                                           AS origen_caso,
    l.modo                                             AS tipo_marcador,
    l.tipo                                             AS tipo_llamada
  FROM invoke.llamada l
  JOIN invoke.estudio e ON e.id = l.estudio_id
  LEFT JOIN invoke.caso c ON c.id = l.caso_id
  LEFT JOIN invoke.participante p ON p.id = l.participante_id
  LEFT JOIN invoke.usuario u ON u.uid = p.usuario_uid
  LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = e.version_diccionario AND dt.codigo = l.disp_tel
  LEFT JOIN LATERAL (
    SELECT (x.datos ->> 'codigo')::smallint AS codigo FROM invoke.evento x
    WHERE x.llamada_id = l.llamada_id AND x.tipo = 'disposicion_encuesta' ORDER BY x.id DESC LIMIT 1) enc ON true
  LEFT JOIN invoke.disposicion_encuesta de ON de.version_diccionario = e.version_diccionario AND de.codigo = enc.codigo
  WHERE NOT l.descartada;

-- 0011: la tasa de contacto por franja (la usa el pacer) filtra por la franja guardada de cada llamada.
CREATE OR REPLACE FUNCTION invoke.tasa_contacto_observada(p_estudio bigint, p_franja text, p_desde timestamptz)
RETURNS TABLE (intentos integer, contactos_humanos integer, tasa numeric)
LANGUAGE sql STABLE AS $$
  WITH l AS (
    SELECT l.*, dt.estado, dt.simbolo
    FROM invoke.llamada l
    JOIN invoke.estudio e ON e.id = l.estudio_id
    LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = e.version_diccionario AND dt.codigo = l.disp_tel
    WHERE l.estudio_id = p_estudio AND l.tipo = 'encuesta' AND l.originada_en >= p_desde
      AND NOT l.descartada AND l.disp_tel IS NOT NULL
      AND (p_franja IS NULL OR l.franja = p_franja)
  )
  -- Contacto humano: contestó o fue un abandono (alguien atendió del otro lado).
  SELECT count(*)::int,
         count(*) FILTER (WHERE estado = 'habilita_encuesta' OR simbolo = 'AB')::int,
         CASE WHEN count(*) > 0
              THEN round(count(*) FILTER (WHERE estado = 'habilita_encuesta' OR simbolo = 'AB')::numeric / count(*), 4) END
  FROM l
$$;

-- 0015/0031: el tablero, con la franja guardada de cada evento (la atribución de DI-49 no cambia: llamadas por su
-- origen, completas por su disposición de encuesta, descartadas, frescos y reintentos por su evento). Lo usan
-- `tablero_actualizar` (que rehace hoy y ayer) y `reconstruir_tablero`: cambiar franjas ya no mueve lo publicado.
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
           COALESCE(l.franja, 'fuera_de_franja') AS franja_r
    FROM invoke.llamada l
    CROSS JOIN lim
    LEFT JOIN invoke.disposicion_telefono dto ON dto.version_diccionario = lim.v AND dto.codigo = l.disp_tel_original
    LEFT JOIN invoke.disposicion_telefono dtv ON dtv.version_diccionario = lim.v AND dtv.codigo = l.disp_tel
    WHERE l.estudio_id = p_estudio AND l.tipo = 'encuesta' AND l.originada_en >= lim.t0 AND l.originada_en < lim.t1
  ),
  por_llamada AS (
    SELECT dia, franja_r AS franja,
           count(*)::int AS llamadas,
           count(*) FILTER (WHERE conectada_en IS NOT NULL)::int AS conectadas,
           count(*) FILTER (WHERE simbolo_orig = 'AB' AND estado_orig <> 'revision')::int AS abandonadas,
           count(*) FILTER (WHERE reclasificada)::int AS fp_amd,
           count(*) FILTER (WHERE disp_tel_original = 31)::int AS amd_maquina,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL)::int AS intentos,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL AND estado_vig = 'habilita_encuesta')::int AS contactos,
           count(*) FILTER (WHERE NOT descartada AND disp_tel IS NOT NULL
                              AND (estado_vig = 'habilita_encuesta' OR simbolo_vig = 'AB'))::int AS contactos_humanos
    FROM l GROUP BY dia, franja_r
  ),
  -- Disposiciones de encuesta de todo el estudio hasta el fin del rango: el cambio neto
  -- de un caso depende de su disposición anterior, aunque sea de otro día.
  -- C60 (0031): después de cada disposición, la vigente del caso es la de mayor posición
  -- (invoke.posicion_disp_enc), no la última escrita: corregir un intento viejo no cambia el caso.
  vig AS (
    SELECT e.id, e.caso_id, e.ocurrido_en, invoke.franja_del_evento(e.id, e.datos) AS franja,
           (max(ARRAY[invoke.posicion_disp_enc(e.id, e.datos), e.id, (e.datos ->> 'codigo')::bigint])
              OVER (PARTITION BY e.caso_id ORDER BY e.id))[3]::smallint AS codigo
    FROM invoke.evento e
    CROSS JOIN lim
    WHERE e.estudio_id = p_estudio AND e.tipo = 'disposicion_encuesta' AND e.ocurrido_en < lim.t1
  ),
  disp AS (
    SELECT e.ocurrido_en, e.franja, c.origen,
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
           COALESCE(franja, 'fuera_de_franja') AS franja,
           sum(es_c::int - COALESCE(era_c, false)::int)::int AS completas,
           COALESCE(sum(es_c::int - COALESCE(era_c, false)::int) FILTER (WHERE origen <> 'marco'), 0)::int AS completas_fuera_marco
    FROM disp CROSS JOIN lim
    WHERE ocurrido_en >= lim.t0
    GROUP BY 1, 2
  ),
  por_evento AS (
    SELECT (e.ocurrido_en AT TIME ZONE lim.tz)::date AS dia,
           COALESCE(invoke.franja_del_evento(e.id, e.datos), 'fuera_de_franja') AS franja,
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

-- ─────────────────────────── A6. La programación de reintentos sobre una foto de la configuración ───────────────────────────

-- La foto de lo que usa la programación de reintentos (DI-234), armada con las filas del estudio, sus franjas, sus
-- reglas y sus cuotas (como las da to_jsonb). Una sola forma para la foto de las tablas (`config_recalculo`) y para la
-- propuesta del aviso (`config_propuesta`, sección C): compararlas es comparar configuraciones. Las cuotas son las de
-- entrevista (R100.1: las de pool no disparan), por id, con el objetivo efectivo (el absoluto o el porcentaje del
-- objetivo del estudio, como `cuota_avance`).
CREATE FUNCTION invoke.armar_config(p_estudio jsonb, p_franjas jsonb, p_reglas jsonb, p_cuotas jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE AS $$
  SELECT jsonb_build_object(
    'zona', p_estudio ->> 'zona_horaria',
    'tope_caso', (p_estudio ->> 'tope_intentos_caso')::integer,
    'tope_franja', (p_estudio ->> 'tope_intentos_franja')::integer,
    'control_franjas', (p_estudio ->> 'control_franjas')::boolean,
    'version_diccionario', p_estudio -> 'version_diccionario',
    'franjas', COALESCE((SELECT jsonb_agg(jsonb_build_object('tipo_dia', f ->> 'tipo_dia', 'nombre', f ->> 'nombre',
                                                             'desde', (f ->> 'desde')::time, 'hasta', (f ->> 'hasta')::time)
                                          ORDER BY f ->> 'tipo_dia', (f ->> 'desde')::time, f ->> 'nombre')
                         FROM jsonb_array_elements(COALESCE(p_franjas, '[]')) f), '[]'::jsonb),
    'reglas', COALESCE((SELECT jsonb_object_agg(r ->> 'codigo_telefono',
                                                jsonb_build_object('espera', (r ->> 'espera_min')::integer,
                                                                   'tope', (r ->> 'tope')::integer, 'ventana', r ->> 'ventana'))
                        FROM jsonb_array_elements(COALESCE(p_reglas, '[]')) r), '{}'::jsonb),
    'cuotas', COALESCE((SELECT jsonb_object_agg(COALESCE(q ->> 'id', 'nueva'), jsonb_build_object(
                                 'objetivo', COALESCE((q ->> 'objetivo')::integer,
                                                      round((p_estudio ->> 'objetivo_completas')::numeric
                                                            * (q ->> 'porcentaje')::numeric / 100)::integer),
                                 'condicion', q -> 'condicion',
                                 'variables', to_jsonb(invoke.condicion_variables(q -> 'condicion')),
                                 'activa', COALESCE((q ->> 'activa')::boolean, true)))
                        FROM jsonb_array_elements(COALESCE(p_cuotas, '[]')) q
                        WHERE cardinality(invoke.condicion_variables(q -> 'condicion')) > 0), '{}'::jsonb))
$$;

-- La foto de las tablas. Barata: no cuenta nada (las logradas no están en la foto).
CREATE FUNCTION invoke.config_recalculo(p_estudio bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT invoke.armar_config(
    to_jsonb(e),
    (SELECT jsonb_agg(to_jsonb(f)) FROM invoke.franja f WHERE f.estudio_id = e.id),
    (SELECT jsonb_agg(to_jsonb(r)) FROM invoke.regla_reintento r WHERE r.estudio_id = e.id),
    (SELECT jsonb_agg(to_jsonb(q)) FROM invoke.cuota q WHERE q.estudio_id = e.id AND q.momento = 'entrevista'))
  FROM invoke.estudio e WHERE e.id = p_estudio
$$;

-- A qué franja de la foto pertenece un instante: lo mismo que `franja_de` (0034), con las franjas de la foto.
CREATE FUNCTION invoke.franja_en(p_cfg jsonb, p_t timestamptz) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT f ->> 'nombre'
  FROM jsonb_array_elements(p_cfg -> 'franjas') f
  CROSS JOIN LATERAL (SELECT p_t AT TIME ZONE (p_cfg ->> 'zona') AS l) x
  WHERE f ->> 'tipo_dia' = invoke.tipo_dia(x.l::date)
    AND x.l::time >= (f ->> 'desde')::time
    AND x.l::time <  (f ->> 'hasta')::time
  ORDER BY (f ->> 'desde')::time LIMIT 1
$$;

-- El próximo intento: el algoritmo de la 0034 tal cual, con las franjas y el tope de la foto. R100.8: con el control de
-- franjas apagado, o sin franjas, es la base que recibe (la disposición más la espera): sin ventana y sin tope por
-- franja, nunca NULL.
CREATE FUNCTION invoke.proximo_intento_cfg(
  p_cfg jsonb, p_desde timestamptz, p_ventana text, p_franja_previa text, p_por_franja jsonb
) RETURNS timestamptz LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  v_tz     text := p_cfg ->> 'zona';
  v_tope   integer := (p_cfg ->> 'tope_franja')::int;
  v_dia    date;
  v_inicio timestamptz;
  v_fin    timestamptz;
  v_mejor  timestamptz;
  v_cualq  timestamptz;
  f        record;
BEGIN
  IF COALESCE(jsonb_array_length(p_cfg -> 'franjas'), 0) = 0
     OR NOT COALESCE((p_cfg ->> 'control_franjas')::boolean, true) THEN
    RETURN p_desde;
  END IF;
  FOR i IN 0..14 LOOP
    v_dia := (p_desde AT TIME ZONE v_tz)::date + i;
    FOR f IN SELECT x ->> 'nombre' AS nombre, (x ->> 'desde')::time AS desde, (x ->> 'hasta')::time AS hasta
             FROM jsonb_array_elements(p_cfg -> 'franjas') x
             WHERE x ->> 'tipo_dia' = invoke.tipo_dia(v_dia) ORDER BY 2 LOOP
      CONTINUE WHEN COALESCE((p_por_franja ->> f.nombre)::int, 0) >= v_tope;
      v_inicio := greatest(p_desde, (v_dia + f.desde) AT TIME ZONE v_tz);
      v_fin    := (v_dia + f.hasta) AT TIME ZONE v_tz;
      CONTINUE WHEN v_inicio >= v_fin;
      IF v_cualq IS NULL THEN v_cualq := v_inicio; END IF;
      IF p_ventana = 'cualquiera' OR p_franja_previa IS NULL
         OR (p_ventana = 'misma' AND f.nombre = p_franja_previa)
         OR (p_ventana = 'rotar' AND f.nombre <> p_franja_previa) THEN
        v_mejor := v_inicio;
        EXIT;
      END IF;
    END LOOP;
    EXIT WHEN v_mejor IS NOT NULL;
  END LOOP;
  RETURN COALESCE(v_mejor, v_cualq);
END $$;

-- Misma firma y mismo GRANT que en la 0004: ahora envuelve a proximo_intento_cfg con la foto vigente.
CREATE OR REPLACE FUNCTION invoke.calcular_proximo_intento(
  p_estudio bigint, p_desde timestamptz, p_ventana text, p_franja_previa text, p_por_franja jsonb
) RETURNS timestamptz LANGUAGE sql STABLE AS $$
  SELECT invoke.proximo_intento_cfg(invoke.config_recalculo(p_estudio), p_desde, p_ventana, p_franja_previa, p_por_franja)
$$;

-- R100.3 punto 1 y DI-239: los intentos por franja de un caso, recontados con las franjas de la foto por la hora de cada
-- disposición de teléfono que cuenta intento (exactamente lo que suma la 0004), las anteriores a `p_antes_de` (todas
-- si es NULL). Fuera de toda franja, 'fuera_de_franja'.
CREATE FUNCTION invoke.recuento_por_franja(p_caso bigint, p_cfg jsonb, p_antes_de bigint DEFAULT NULL) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT COALESCE(jsonb_object_agg(x.franja, x.n), '{}'::jsonb)
  FROM (SELECT COALESCE(invoke.franja_en(p_cfg, e.ocurrido_en), 'fuera_de_franja') AS franja, count(*) AS n
        FROM invoke.evento e
        JOIN invoke.disposicion_telefono d ON d.version_diccionario = (p_cfg ->> 'version_diccionario')::int
         AND d.codigo = (e.datos ->> 'codigo')::smallint
        WHERE e.caso_id = p_caso AND e.tipo = 'disposicion_telefono' AND d.cuenta_intento
          AND (p_antes_de IS NULL OR e.id < p_antes_de)
        GROUP BY 1) x
$$;

-- ─────────────────────────── A7. La proyección: recuento antes de cada disposición de teléfono ───────────────────────────
-- Igual que en 0017 a 0031, se envuelve la función anterior. Antes de aplicar una disposición de teléfono,
-- `intentos_por_franja` se recuenta con las franjas vigentes (las disposiciones anteriores a esta); después la 0004
-- suma la de esta como siempre. Así una franja renombrada o movida no deja intentos huérfanos y la reconstrucción
-- (que reaplica en orden) da lo mismo que en vivo.
-- R100.4 (sección B, DI-235): `caso_recalculado` se aplica tal cual. Trae todas las columnas que una rama que depende
-- de la configuración puede escribir y no se lee ninguna regla, franja ni tope.
--
-- R100.4 y regla 2: lo que resulta de aplicar en vivo un hecho que depende de la configuración (una disposición de
-- teléfono: intentos por franja, última franja, topes, próximo intento; un `caso_recalculado`) queda en
-- `invoke.evento_resultado`, la fila de `caso_estado` tal como la dejó ese hecho, escrita una sola vez e inmutable
-- (como `evento_franja_previa`: el log no se reescribe). Es un hecho del momento, como la franja guardada: con qué
-- configuración se programó. `reconstruir_caso_estado` (B1) parte de la última y reaplica solo lo posterior, que no
-- depende de la configuración: reconstruir da lo mismo aunque la configuración haya cambiado después, también para
-- un agendado, un reservado o un cerrado que el recálculo no toca (DI-235). Lo anterior a esta migración no tiene
-- resultado guardado y se reaplica con la configuración vigente, como antes.
CREATE TABLE invoke.evento_resultado (
  evento_id bigint PRIMARY KEY,
  caso_id   bigint NOT NULL,
  fila      jsonb NOT NULL
);
CREATE INDEX evento_resultado_caso_idx ON invoke.evento_resultado (caso_id, evento_id);
COMMENT ON TABLE invoke.evento_resultado IS
  'C100 (R100.4): la fila de caso_estado que dejó en vivo cada hecho que depende de la configuración (disposicion_telefono, caso_recalculado); la reconstrucción parte de la última';
CREATE TRIGGER evento_resultado_inmutable BEFORE UPDATE OR DELETE ON invoke.evento_resultado
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_evento_inmutable();
CREATE TRIGGER evento_resultado_inmutable_truncate BEFORE TRUNCATE ON invoke.evento_resultado
  FOR EACH STATEMENT EXECUTE FUNCTION invoke.tg_evento_inmutable();

ALTER FUNCTION invoke.aplicar_evento_caso(invoke.evento) RENAME TO aplicar_evento_caso_0047;

CREATE FUNCTION invoke.aplicar_evento_caso(e invoke.evento) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  v_estado text := e.datos ->> 'estado';
  v_reconstruyendo boolean := COALESCE(current_setting('invoke.reconstruyendo', true), '') = 'si';
BEGIN
  IF e.tipo = 'caso_recalculado' THEN
    UPDATE invoke.caso_estado
    SET estado = v_estado,
        disponible_desde = (e.datos ->> 'disponible_desde')::timestamptz,
        intentos_por_franja = e.datos -> 'intentos_por_franja',
        ultima_franja = e.datos ->> 'ultima_franja',
        agenda_desde = (e.datos ->> 'agenda_desde')::timestamptz,
        agenda_hasta = (e.datos ->> 'agenda_hasta')::timestamptz,
        agenda_participante = (e.datos ->> 'agenda_participante')::bigint,
        agenda_clase = e.datos ->> 'agenda_clase',
        cerrado_en = CASE WHEN v_estado = 'cerrado' THEN e.ocurrido_en END,
        motivo_cierre = CASE WHEN v_estado = 'cerrado' THEN e.datos ->> 'motivo' END,
        asignado_a = CASE WHEN v_estado = 'asignado' THEN asignado_a END,
        ultimo_evento = e.id
    WHERE caso_id = e.caso_id;
  ELSE
    IF e.tipo = 'disposicion_telefono' AND e.caso_id IS NOT NULL THEN
      -- Red de la reconstrucción de lo anterior a esta migración (sin resultado guardado): con un tope que bajó
      -- después, reaplicar con la configuración vigente puede cerrar por tope un caso que en vivo siguió; que después
      -- llegue otra disposición de teléfono prueba que en vivo no estaba cerrado (un caso cerrado no se disca). Se
      -- deshace ese cierre antes de seguir, en vez de chocar con el CHECK de `caso_estado` en la rama de agendar.
      IF v_reconstruyendo THEN
        UPDATE invoke.caso_estado
        SET estado = 'pendiente', cerrado_en = NULL, motivo_cierre = NULL
        WHERE caso_id = e.caso_id AND estado = 'cerrado'
          AND motivo_cierre IN ('tope_intentos', 'tope_disposicion', 'tope_franjas');
      END IF;
      UPDATE invoke.caso_estado ce
      SET intentos_por_franja = invoke.recuento_por_franja(e.caso_id, invoke.config_recalculo(ce.estudio_id), e.id)
      WHERE ce.caso_id = e.caso_id;
    END IF;
    PERFORM invoke.aplicar_evento_caso_0047(e);
  END IF;
  IF e.tipo IN ('disposicion_telefono', 'caso_recalculado') AND e.caso_id IS NOT NULL AND NOT v_reconstruyendo THEN
    INSERT INTO invoke.evento_resultado (evento_id, caso_id, fila)
    SELECT e.id, e.caso_id, to_jsonb(ce) - ARRAY['caso_id', 'estudio_id', 'guia_id', 'activo']
    FROM invoke.caso_estado ce WHERE ce.caso_id = e.caso_id;
  END IF;
END $$;

-- ═════════════════════════════ B. Núcleo del recálculo (R100.3 y R100.4) ═════════════════════════════

-- ─────────────────────────── B1. Reconstruir no duplica los cierres ───────────────────────────
-- El cuerpo de la 0004 con una guarda: mientras `reconstruir_caso_estado` reaplica los hechos, el cierre por tope no
-- vuelve a escribir su `caso_cerrado` (ya está en el log). Antes de la 0048 cada reconstrucción duplicaba el hecho de
-- cada cierre por tope, y con C100 rompería el orden entre un cierre y una reapertura por recálculo (DI-235).
CREATE OR REPLACE FUNCTION invoke.cerrar_caso(p_caso bigint, p_motivo text, p_t timestamptz) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  UPDATE invoke.caso_estado
  SET estado = 'cerrado', cerrado_en = p_t, motivo_cierre = p_motivo,
      asignado_a = NULL, agenda_desde = NULL, agenda_hasta = NULL, agenda_participante = NULL
  WHERE caso_id = p_caso;
  IF p_motivo <> 'disposicion_final' AND COALESCE(current_setting('invoke.reconstruyendo', true), '') <> 'si' THEN
    INSERT INTO invoke.evento (tipo, ocurrido_en, caso_id, autor, datos)
    VALUES ('caso_cerrado', p_t, p_caso, 'sistema', jsonb_build_object('motivo', p_motivo));
  END IF;
END $$;

-- El cuerpo de la 0044 con `caso_recalculado` en la lista (se aplica tal cual), la marca de reconstrucción y el
-- punto de partida (A7, DI-235): la fila que dejó en vivo el último hecho del caso que depende de la configuración
-- (`evento_resultado`); desde ahí se reaplica lo posterior. Sin ninguno (un caso sin disposiciones desde esta
-- migración), desde cero como antes. `activo` no está en la foto: lo mueven los suplentes, fuera de estos hechos.
CREATE OR REPLACE FUNCTION invoke.reconstruir_caso_estado(p_caso bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  e invoke.evento;
  c invoke.caso;
  v_activo boolean;
  v_desde  bigint := 0;
  v_fila   jsonb;
BEGIN
  PERFORM set_config('invoke.reconstruyendo', 'si', true);
  SELECT * INTO c FROM invoke.caso WHERE id = p_caso;
  SELECT activo INTO v_activo FROM invoke.caso_estado WHERE caso_id = p_caso;
  v_activo := CASE
    WHEN EXISTS (SELECT 1 FROM invoke.evento x WHERE x.estudio_id = c.estudio_id AND x.tipo = 'suplente_activado'
                   AND (x.datos ->> 'entrante')::bigint = p_caso) THEN true
    WHEN (SELECT de_suplentes FROM invoke.guia WHERE id = c.guia_id) THEN false
    ELSE COALESCE(v_activo, true) END;
  SELECT r.evento_id, r.fila INTO v_desde, v_fila FROM invoke.evento_resultado r
  WHERE r.caso_id = p_caso ORDER BY r.evento_id DESC LIMIT 1;
  DELETE FROM invoke.caso_estado WHERE caso_id = p_caso;
  IF v_fila IS NULL THEN
    v_desde := 0;
    INSERT INTO invoke.caso_estado (caso_id, estudio_id, guia_id, activo)
    VALUES (c.id, c.estudio_id, c.guia_id, v_activo);
  ELSE
    INSERT INTO invoke.caso_estado
    SELECT (jsonb_populate_record(NULL::invoke.caso_estado, v_fila || jsonb_build_object(
      'caso_id', c.id, 'estudio_id', c.estudio_id, 'guia_id', c.guia_id, 'activo', v_activo))).*;
  END IF;
  FOR e IN SELECT * FROM invoke.evento WHERE caso_id = p_caso AND id > v_desde AND tipo IN (
      'caso_asignado', 'caso_liberado', 'llamada_originada', 'llamada_conectada', 'llamada_descartada',
      'disposicion_telefono', 'disposicion_encuesta', 'reclasificacion_amd', 'reserva_liberada',
      'caso_reservado', 'caso_recalculado') ORDER BY id LOOP
    PERFORM invoke.aplicar_evento_caso(e);
  END LOOP;
  PERFORM set_config('invoke.reconstruyendo', '', true);
END $$;
ALTER FUNCTION invoke.reconstruir_caso_estado(bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── B2. La cola de recálculos ───────────────────────────
-- Operativa, como `invoke.descarga`: la aplicación la lee y la escriben solo las funciones de abajo (SECURITY
-- DEFINER). Los hechos (inicio, cada caso tocado, fin) van al log; la fila es el estado de la corrida.
--   anotado → pendiente → corriendo → terminado | abandonado | fallido (Reintentar lo vuelve a pendiente)
-- `despues` es la foto con la que se recalcula (la corrida nunca lee las tablas vivas: ningún caso queda con una
-- configuración intermedia); `base`, la de la última corrida terminada (DI-238). `cursor_caso` recorre los casos por
-- id; NULL quiere decir que el recorrido terminó y quedan solo los `pendientes` (los que otra transacción tenía
-- tomados cuando pasó la tanda).
CREATE TABLE invoke.recalculo (
  id              bigserial PRIMARY KEY,
  estudio_id      bigint NOT NULL REFERENCES invoke.estudio ON DELETE CASCADE,
  xid             xid8,
  motivo          text NOT NULL CHECK (motivo IN ('configuracion', 'logradas', 'reapertura', 'pedido')),
  forzar          boolean NOT NULL DEFAULT false,
  pedido_por      text NOT NULL,
  pedido_en       timestamptz NOT NULL DEFAULT clock_timestamp(),
  antes           jsonb,
  despues         jsonb,
  base            jsonb,
  cambios         jsonb NOT NULL DEFAULT '{}',
  estado          text NOT NULL DEFAULT 'anotado'
                  CHECK (estado IN ('anotado', 'pendiente', 'corriendo', 'terminado', 'abandonado', 'fallido')),
  total           integer,
  hechos          integer NOT NULL DEFAULT 0,
  cursor_caso     bigint DEFAULT 0,
  pendientes      bigint[] NOT NULL DEFAULT '{}',
  desde_evento    bigint,
  tomado_en       timestamptz,
  avanzado_en     timestamptz,
  terminado_en    timestamptz,
  reemplazado_por bigint REFERENCES invoke.recalculo,
  -- Las veces que una ejecución del trabajo lo tomó sin terminarlo (a la tercera queda fallido), el último error y
  -- quién lo reintentó (Reintentar no deja hecho: queda en la fila).
  intentos        smallint NOT NULL DEFAULT 0,
  error           text,
  reintentado_por text,
  reintentado_en  timestamptz
);
COMMENT ON TABLE invoke.recalculo IS
  'C100 (R100.3): la cola de recálculos de casos; los hechos van a invoke.evento (recalculo_iniciado, caso_recalculado, recalculo_terminado)';
-- Gana el último: un solo recálculo vivo por estudio.
CREATE UNIQUE INDEX recalculo_vivo_idx ON invoke.recalculo (estudio_id) WHERE estado IN ('pendiente', 'corriendo');
CREATE UNIQUE INDEX recalculo_anotado_idx ON invoke.recalculo (estudio_id, xid) WHERE estado = 'anotado';
CREATE INDEX recalculo_estudio_idx ON invoke.recalculo (estudio_id, id);

-- ─────────────────────────── B3. Los hechos del recálculo ───────────────────────────
-- Forma y exclusividad. Los tres los escribe solo la base, dentro de una función del recálculo (SECURITY DEFINER,
-- dueña de la cola): la marca de transacción `invoke.recalculando` nombra el recálculo y quien inserta tiene que poder
-- escribir la cola, cosa que la aplicación no puede (la marca sola la podría poner cualquiera). Corre después de
-- `evento_validar` (por nombre), que ya completó el estudio desde el caso. Sin SECURITY DEFINER a propósito: mira
-- quién inserta.
CREATE FUNCTION invoke.tg_evento_validar_recalculo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_rec    text := NEW.datos ->> 'recalculo';
  v_estudio bigint;
  v_accion text := NEW.datos ->> 'accion';
  v_estado text := NEW.datos ->> 'estado';
  v_motivo text := NEW.datos ->> 'motivo';
BEGIN
  IF NOT has_table_privilege('invoke.recalculo', 'UPDATE')
     OR v_rec IS NULL OR COALESCE(current_setting('invoke.recalculando', true), '') IS DISTINCT FROM v_rec THEN
    RAISE EXCEPTION '% lo escribe solo el recálculo de casos (invoke.recalcular_tanda), no la aplicación', NEW.tipo;
  END IF;
  SELECT estudio_id INTO v_estudio FROM invoke.recalculo WHERE id = v_rec::bigint;
  IF NOT FOUND OR v_estudio IS DISTINCT FROM NEW.estudio_id THEN
    RAISE EXCEPTION 'el recálculo % no es del estudio %', v_rec, NEW.estudio_id;
  END IF;
  IF NEW.tipo <> 'caso_recalculado' THEN
    IF NEW.caso_id IS NOT NULL THEN
      RAISE EXCEPTION '% es un hecho del estudio, sin caso', NEW.tipo;
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.caso_id IS NULL THEN
    RAISE EXCEPTION 'caso_recalculado lleva el caso';
  END IF;
  IF v_accion IS NULL OR v_accion NOT IN ('reprogramado', 'cerrado', 'reabierto', 'sacado_de_pantalla') THEN
    RAISE EXCEPTION 'acción de recálculo desconocida: %', v_accion;
  END IF;
  IF v_estado IS NULL OR v_estado NOT IN ('pendiente', 'agendado', 'asignado', 'cerrado')
     OR (v_estado = 'cerrado') IS DISTINCT FROM (v_motivo IN ('tope_intentos', 'tope_disposicion', 'tope_franjas'))
     OR (v_accion = 'reabierto' AND (v_estado NOT IN ('pendiente', 'agendado') OR v_motivo NOT IN ('tope', 'fuera_de_cuota')
                                     OR (v_estado = 'agendado' AND v_motivo <> 'tope')))
     OR (v_accion = 'cerrado' AND v_estado <> 'cerrado')
     OR (v_accion = 'reprogramado' AND COALESCE(v_motivo, '') NOT IN ('proximo_intento', 'franjas'))
     OR (v_estado = 'agendado' AND NEW.datos ->> 'agenda_desde' IS NULL)
     OR jsonb_typeof(NEW.datos -> 'intentos_por_franja') IS DISTINCT FROM 'object'
     OR NEW.datos ->> 'disponible_desde' IS NULL THEN
    RAISE EXCEPTION 'caso_recalculado mal formado: acción %, estado %, motivo %', v_accion, v_estado, v_motivo;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_recalculo() SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_recalculo BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo IN ('recalculo_iniciado', 'caso_recalculado', 'recalculo_terminado'))
  EXECUTE FUNCTION invoke.tg_evento_validar_recalculo();

-- La proyección: igual que en 0022 y 0044, un disparador propio en vez de reescribir `tg_evento_aplicar`. La reserva
-- y el suplente de un cierre los deja el final de la corrida (B4), no este hecho.
CREATE FUNCTION invoke.tg_evento_aplicar_recalculo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.aplicar_evento_caso(NEW);
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_aplicar_recalculo() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_aplicar_recalculo AFTER INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'caso_recalculado') EXECUTE FUNCTION invoke.tg_evento_aplicar_recalculo();

-- ─────────────────────────── B4. Lo que sigue a un cierre por recálculo ───────────────────────────
-- R100.3: un agendado o reservado que supera un tope se cierra y pierde la reserva, y un cierre por tope del recálculo
-- levanta suplente como el cierre por tope en vivo. Las dos cosas no se deshacen (un suplente activado no se
-- desactiva; una reserva liberada no vuelve sola), así que no las hace cada tanda sino el final de una corrida
-- terminada (`_terminar_recalculo`): un recálculo abandonado por otro (gana el último, R100.1) no deja reemplazos ni
-- reservas perdidas que la configuración final no habría dejado. Mientras corre, un caso cerrado por el recálculo
-- puede conservar su reserva: nadie lo entrega ni lo disca (está cerrado).
--
-- El cuerpo de la 0044, como función: el disparador la llama con la disposición, y el final del recálculo con el
-- `caso_recalculado` que cerró el caso (tabla teléfono, el código de la última disposición de teléfono del caso, que es
-- la que el cierre por tope en vivo habría mirado). Un caso que ya pidió su reemplazo no pide otro (0044).
CREATE FUNCTION invoke.levantar_suplente(p_ev invoke.evento, p_t timestamptz) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  ce      invoke.caso_estado;
  c       invoke.caso;
  est     invoke.estudio;
  v_tabla text := CASE WHEN p_ev.tipo IN ('disposicion_telefono', 'caso_recalculado') THEN 'telefono' ELSE 'encuesta' END;
  v_cod   smallint := (p_ev.datos ->> 'codigo')::smallint;
  cond    record;
  el      record;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = p_ev.caso_id;
  IF ce.estado IS DISTINCT FROM 'cerrado' THEN RETURN; END IF;
  IF p_ev.tipo = 'caso_recalculado' THEN
    v_cod := ce.ultima_disp_tel;
  END IF;
  IF v_tabla = 'encuesta' AND ce.ultima_disp_enc IS DISTINCT FROM v_cod THEN RETURN; END IF;
  IF v_tabla = 'telefono' AND ce.ultima_disp_tel IS DISTINCT FROM v_cod THEN RETURN; END IF;
  SELECT * INTO est FROM invoke.estudio WHERE id = ce.estudio_id;
  IF NOT est.sustitutos_habilitados THEN RETURN; END IF;
  SELECT * INTO cond FROM invoke.condiciones_suplente(est.id) x WHERE x.tabla = v_tabla AND x.codigo = v_cod;
  IF NOT FOUND OR NOT cond.vale THEN RETURN; END IF;
  IF EXISTS (SELECT 1 FROM invoke.evento x WHERE x.caso_id = p_ev.caso_id AND x.tipo = 'suplente_activado') THEN
    RETURN;   -- un caso reabierto que vuelve a caer no pide otro reemplazo
  END IF;
  SELECT * INTO c FROM invoke.caso WHERE id = p_ev.caso_id;
  -- En uno a uno, un caso sin ranura propia y que ninguna ranura de la reserva nombra no tiene suplente
  -- previsto: no es un pedido (los estudios de antes no llenan el registro de reemplazos sin cubrir). Si la
  -- reserva llega después de que cayó, la carga la rechaza (tg_caso_suplente_valido).
  IF est.modo_suplentes = 'uno_a_uno' AND c.sustituto IS NULL
     AND (c.identificador IS NULL OR NOT EXISTS (
           SELECT 1 FROM invoke.caso s JOIN invoke.guia g ON g.id = s.guia_id AND g.de_suplentes
           WHERE s.estudio_id = c.estudio_id AND s.sustituto = c.identificador)) THEN
    RETURN;
  END IF;
  SELECT * INTO el FROM invoke.elegir_suplente(p_ev.caso_id);
  INSERT INTO invoke.evento (tipo, ocurrido_en, estudio_id, caso_id, autor, datos)
  VALUES ('suplente_activado', p_t, est.id, p_ev.caso_id, 'sistema', jsonb_build_object(
    'caso_caido', p_ev.caso_id, 'entrante', el.entrante, 'modo', el.modo, 'como_libre', el.como_libre,
    'ranura', el.ranura, 'motivo_cierre', ce.motivo_cierre, 'evento', p_ev.id,
    'disparo', jsonb_build_object('tabla', v_tabla, 'codigo', v_cod,
                                  'segun', CASE WHEN cond.anulacion IS NULL THEN 'diccionario' ELSE 'estudio' END)));
END $$;
ALTER FUNCTION invoke.levantar_suplente(invoke.evento, timestamptz) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- La validación de la 0044 con un camino más: además de un disparador (el cierre en vivo), escribe el suplente el
-- final de una corrida del recálculo, que no es un disparador. Se reconoce como `caso_recalculado` (B3): la marca de
-- transacción `invoke.recalculando` y quien inserta puede escribir la cola, cosa que la aplicación no puede. Por eso
-- ya no es SECURITY DEFINER: mira quién inserta (lo que lee, la aplicación también lo puede leer).
CREATE OR REPLACE FUNCTION invoke.tg_evento_validar_suplente() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_entrante bigint := (NEW.datos ->> 'entrante')::bigint;
  se invoke.caso_estado;
BEGIN
  IF NEW.caso_id IS NULL THEN
    RAISE EXCEPTION 'suplente_activado lleva el caso que se cayó';
  END IF;
  IF EXISTS (SELECT 1 FROM invoke.evento x WHERE x.caso_id = NEW.caso_id AND x.tipo = 'suplente_activado') THEN
    RAISE EXCEPTION 'el caso % ya tiene su suplente_activado: un caso pide un solo reemplazo', NEW.caso_id
      USING ERRCODE = 'unique_violation';
  END IF;
  IF NEW.autor IS DISTINCT FROM 'sistema'
     OR (pg_trigger_depth() < 2
         AND NOT (COALESCE(current_setting('invoke.recalculando', true), '') <> ''
                  AND has_table_privilege(current_user, 'invoke.recalculo', 'UPDATE'))) THEN
    RAISE EXCEPTION 'suplente_activado lo escribe la base al cerrarse el caso, no la aplicación';
  END IF;
  IF (SELECT estado FROM invoke.caso_estado WHERE caso_id = NEW.caso_id) IS DISTINCT FROM 'cerrado' THEN
    RAISE EXCEPTION 'el caso % no está cerrado: no pide reemplazo', NEW.caso_id;
  END IF;
  IF v_entrante IS NOT NULL THEN
    SELECT * INTO se FROM invoke.caso_estado WHERE caso_id = v_entrante;
    IF se.estudio_id IS DISTINCT FROM NEW.estudio_id OR se.activo OR se.estado = 'cerrado' THEN
      RAISE EXCEPTION 'el suplente % no está disponible para entrar (otro estudio, ya activo o cerrado)', v_entrante
        USING ERRCODE = 'unique_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_suplente() SECURITY INVOKER SET search_path = invoke, pg_temp;

-- El disparador de la 0044, igual (disposiciones de teléfono y de encuesta), sobre la función.
CREATE OR REPLACE FUNCTION invoke.tg_evento_suplente() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.levantar_suplente(NEW, NEW.ocurrido_en);
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_suplente() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── B5. El núcleo: una sola función para simular y para aplicar ───────────────────────────

-- Qué cambió entre dos fotos: {clave: {antes, despues}}; las reglas por código de disposición y las cuotas por id
-- (una que se crea tiene «antes» null; una que se borra, «despues» null). {} si nada.
CREATE FUNCTION invoke.diferencias_config(p_antes jsonb, p_despues jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE AS $$
  SELECT COALESCE(jsonb_object_agg(k.clave, CASE
           WHEN k.clave IN ('reglas', 'cuotas') THEN (
             SELECT jsonb_object_agg(c.cod, jsonb_build_object('antes', p_antes -> k.clave -> c.cod,
                                                               'despues', p_despues -> k.clave -> c.cod))
             FROM (SELECT jsonb_object_keys(COALESCE(p_antes -> k.clave, '{}')) AS cod
                   UNION SELECT jsonb_object_keys(COALESCE(p_despues -> k.clave, '{}'))) c
             WHERE p_antes -> k.clave -> c.cod IS DISTINCT FROM p_despues -> k.clave -> c.cod)
           ELSE jsonb_build_object('antes', p_antes -> k.clave, 'despues', p_despues -> k.clave) END), '{}'::jsonb)
  FROM (SELECT jsonb_object_keys(COALESCE(p_antes, '{}')) AS clave
        UNION SELECT jsonb_object_keys(COALESCE(p_despues, '{}'))) k
  WHERE p_antes -> k.clave IS DISTINCT FROM p_despues -> k.clave
$$;

-- R100.3 y R100.6: lo que se le dice al encuestador cuando el caso sale de su pantalla.
CREATE FUNCTION invoke.texto_no_corresponde(p_motivo text, p_proximo timestamptz, p_zona text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE p_motivo
    WHEN 'tope_intentos' THEN 'está cerrado (llegó al tope de intentos)'
    WHEN 'tope_disposicion' THEN 'está cerrado (llegó al tope de intentos de su última disposición)'
    WHEN 'tope_franjas' THEN 'está cerrado (no le quedan franjas con intentos en los próximos 15 días)'
    WHEN 'proximo_intento' THEN 'su próximo intento es el '
                                || to_char(p_proximo AT TIME ZONE p_zona, 'DD/MM "a las" HH24:MI')
    -- Los dos que solo da el rechazo de un discado (sección D).
    WHEN 'cerrado' THEN 'está cerrado'
    WHEN 'no_asignado' THEN 'lo tiene otro encuestador'
    ELSE p_motivo END
$$;

-- Los candidatos del recálculo (el núcleo, la cuenta del `total` y la tanda los eligen igual): con intentos y
-- pendientes, agendados o asignados sin llamada, o cerrados por un tope; y (R100.7, sección E) los cerrados con la 6
-- Fuera de Cuota. Nunca en llamada, frescos ni cerrados por otro motivo. SQL simple: se inlina en cada consulta.
CREATE FUNCTION invoke.candidato_recalculo(ce invoke.caso_estado) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT (ce.intentos > 0
          AND (ce.estado IN ('pendiente', 'agendado', 'asignado')
               OR (ce.estado = 'cerrado' AND ce.motivo_cierre IN ('tope_intentos', 'tope_disposicion', 'tope_franjas'))))
      OR (ce.estado = 'cerrado' AND ce.motivo_cierre = 'disposicion_final' AND ce.ultima_disp_enc = 6)
$$;

-- El núcleo (R100.3): para cada caso del estudio (o de `p_casos`), qué haría el recálculo con la foto `p_cfg`. No
-- escribe: lo usan el aviso (R100.2, con todos los casos) y cada tanda (con los casos que tomó). Una fila por
-- candidato (`candidato_recalculo`); `accion` NULL es «no cambia» (R100.4: no genera evento).
--
-- * Intentos por franja: recontados por la hora de cada disposición de teléfono que cuenta intento, con las franjas de
--   la foto (como la proyección desde la sección A, DI-239).
-- * Con base: la última disposición de teléfono es reintentable y no hubo después una agenda ni una reapertura de
--   encuesta. Topes en el orden de la 0004 y con >=: por caso, de la disposición, por franja (sin franja posible en
--   15 días). Próximo intento: proximo_intento_cfg con la hora de esa disposición más la espera, su ventana y su
--   franja; y los empujes de teléfono no discable posteriores (0017).
-- * Sin base (DI-238): los topes por caso y de la última disposición reintentable solo si ese tope bajó respecto de
--   `p_base` (la foto de la última corrida terminada); el de franjas nunca; el próximo intento no se toca. Un cerrado
--   por tope se evalúa siempre con >=.
-- * Por estado: pendiente → cerrado o reprogramado; agendado, reservado o asignado desde una agenda o una reserva
--   (fija) → solo topes, sin tocar la agenda ni `disponible_desde` (si solo cambian sus intentos por franja,
--   «reprogramado» con motivo `franjas`, igual que un sin base); asignado → con tope o con próximo intento en el
--   futuro, se saca de la pantalla (R100.6: lo mismo que el rechazo de un discado, `no_disponible_para_discar`; las
--   excepciones de esa regla están todas dentro de «fija»); cerrado por tope → reabierto si ya no supera ninguno, salvo que haya activado un
--   suplente (`por_suplente`). Un cerrado que sigue superando un tope (aunque sea otro) no cambia.
-- * R100.7 (sección E, DI-241): un Fuera de Cuota atribuible a cuotas se reabre si ninguna de sus cuotas sigue llena
--   (`cuotas_que_retienen`, con las cuotas de entrevista de la foto llenas según las logradas de ahora, contadas una
--   sola vez por llamada) y no supera ningún tope, mirados como en un pendiente con intentos: por caso, de su última
--   disposición reintentable y por franja (alguna franja con intentos en 15 días desde ahora). Queda pendiente y
--   disponible ya (`p_ahora`, guardado en el evento: reconstruir da lo mismo), con las cuotas que lo habían sacado.
--   Si supera un tope no se reabre ni se toca: lo vuelve a mirar el próximo recálculo. Con suplente, `por_suplente`.
--   Bajar un objetivo no cierra a nadie: el núcleo nunca cierra por cuota (se controla en la entrevista, como antes).
-- * Una hora ya pasada se guarda tal cual: el pool la toma por <= ahora (guardar «ahora» rompería la igualdad entre
--   dos corridas con la misma configuración). El Fuera de Cuota reabierto deja de ser candidato de ese tipo: su «ya»
--   no se vuelve a calcular.
-- plpgsql con RETURN QUERY y plan a medida: escrita en SQL, el plan genérico con el jsonb tardaba diez veces más.
CREATE FUNCTION invoke.recalculo_objetivos(
  p_estudio bigint, p_cfg jsonb, p_ahora timestamptz, p_casos bigint[] DEFAULT NULL, p_base jsonb DEFAULT NULL
) RETURNS TABLE (caso_id bigint, estado text, accion text, motivo text, sacar boolean, por_suplente boolean,
                 estado_nuevo text, disponible_desde timestamptz, intentos_por_franja jsonb, ultima_franja text,
                 agenda_desde timestamptz, agenda_hasta timestamptz, agenda_participante bigint, agenda_clase text,
                 disponible_antes timestamptz, motivo_cierre_antes text, cuotas bigint[])
LANGUAGE plpgsql STABLE SET plan_cache_mode = force_custom_plan AS $$
#variable_conflict use_column
DECLARE
  v_version  integer := (p_cfg ->> 'version_diccionario')::int;
  v_zona     text := p_cfg ->> 'zona';
  v_tope     integer := (p_cfg ->> 'tope_caso')::int;
  v_tope_bajo boolean := p_base IS NOT NULL AND (p_cfg ->> 'tope_caso')::int < (p_base ->> 'tope_caso')::int;
  v_llenas   jsonb := '[]';
  v_terminado bigint := COALESCE((SELECT max(q.id) FROM invoke.recalculo q
                                  WHERE q.estudio_id = p_estudio AND q.estado = 'terminado'), 0);
BEGIN
  -- Las cuotas llenas solo si hay algún Fuera de Cuota entre los candidatos: contarlas es lo caro.
  IF EXISTS (SELECT 1 FROM invoke.caso_estado ce
             WHERE ce.estudio_id = p_estudio AND (p_casos IS NULL OR ce.caso_id = ANY (p_casos))
               AND ce.estado = 'cerrado' AND ce.motivo_cierre = 'disposicion_final' AND ce.ultima_disp_enc = 6) THEN
    v_llenas := invoke.cuotas_llenas_cfg(p_estudio, p_cfg);
  END IF;
  RETURN QUERY
  WITH cand AS MATERIALIZED (
    SELECT ce.* FROM invoke.caso_estado ce
    WHERE ce.estudio_id = p_estudio AND (p_casos IS NULL OR ce.caso_id = ANY (p_casos))
      AND invoke.candidato_recalculo(ce)
  ),
  ev AS MATERIALIZED (
    SELECT e.caso_id, e.id, e.tipo, e.ocurrido_en, e.datos
    FROM cand JOIN invoke.evento e ON e.caso_id = cand.caso_id
    WHERE e.tipo IN ('disposicion_telefono', 'disposicion_encuesta', 'caso_liberado', 'caso_asignado', 'suplente_activado')
  ),
  fr AS MATERIALIZED (
    SELECT * FROM jsonb_to_recordset(p_cfg -> 'franjas') AS f(nombre text, tipo_dia text, desde time, hasta time)
  ),
  dt AS MATERIALIZED (
    SELECT ev.caso_id, ev.id, ev.ocurrido_en, d.codigo, d.cuenta_intento, d.estado AS d_estado,
           COALESCE((SELECT fr.nombre FROM fr
                     WHERE fr.tipo_dia = invoke.tipo_dia(x.l::date) AND x.l::time >= fr.desde AND x.l::time < fr.hasta
                     ORDER BY fr.desde LIMIT 1), 'fuera_de_franja') AS franja
    FROM ev
    JOIN invoke.disposicion_telefono d ON d.version_diccionario = v_version AND d.codigo = (ev.datos ->> 'codigo')::smallint
    CROSS JOIN LATERAL (SELECT ev.ocurrido_en AT TIME ZONE v_zona AS l) x
    WHERE ev.tipo = 'disposicion_telefono'
  ),
  pf AS (
    SELECT x.caso_id, jsonb_object_agg(x.franja, x.n) AS por_franja
    FROM (SELECT dt.caso_id, dt.franja, count(*) AS n FROM dt WHERE dt.cuenta_intento GROUP BY 1, 2) x
    GROUP BY 1
  ),
  ult AS (   -- la última disposición de teléfono
    SELECT DISTINCT ON (dt.caso_id) dt.caso_id, dt.id, dt.ocurrido_en, dt.codigo, dt.d_estado, dt.franja
    FROM dt ORDER BY dt.caso_id, dt.id DESC
  ),
  urt AS (   -- la última reintentable (la del tope de la disposición)
    SELECT DISTINCT ON (dt.caso_id) dt.caso_id, dt.codigo
    FROM dt WHERE dt.d_estado = 'reintentable' ORDER BY dt.caso_id, dt.id DESC
  ),
  otros AS (
    SELECT ev.caso_id,
           max(ev.id) FILTER (WHERE ev.tipo = 'disposicion_encuesta' AND de.efecto_caso IN ('agendar', 'reabrir')) AS agenda_id,
           bool_or(ev.tipo = 'caso_liberado' AND ev.datos ->> 'motivo' = 'telefono_no_discable') AS no_discable,
           (array_agg(ev.datos ->> 'paso' ORDER BY ev.id DESC) FILTER (WHERE ev.tipo = 'caso_asignado'))[1] AS paso,
           bool_or(ev.tipo = 'suplente_activado') AS supl
    FROM ev
    LEFT JOIN invoke.disposicion_encuesta de ON ev.tipo = 'disposicion_encuesta' AND de.version_diccionario = v_version
     AND de.codigo = (ev.datos ->> 'codigo')::smallint
    GROUP BY ev.caso_id
  ),
  -- Gana el último (R100.1): el cierre por tope que dejó un recálculo abandonado de esta cadena (posterior a la última
  -- corrida terminada) no cuenta como un cierre de verdad. Si el final lo reabre y antes de ese cierre estaba
  -- agendado, vuelve con su agenda (`antes` del `caso_recalculado`): lo que habría quedado con la configuración final
  -- sola. La reserva no se perdió (B4: la libera el final de una corrida terminada).
  lr AS (
    SELECT DISTINCT ON (x.caso_id) x.caso_id, x.datos
    FROM cand JOIN invoke.evento x ON x.caso_id = cand.caso_id AND x.tipo = 'caso_recalculado'
    WHERE cand.estado = 'cerrado' AND cand.motivo_cierre IN ('tope_intentos', 'tope_disposicion', 'tope_franjas')
    ORDER BY x.caso_id, x.id DESC
  ),
  b AS MATERIALIZED (
    SELECT c.*, u.id AS u_id, u.ocurrido_en AS u_t, u.franja AS u_franja,
           CASE WHEN lr.datos ->> 'estado' = 'cerrado' AND lr.datos #>> '{antes,agenda_desde}' IS NOT NULL
                     AND (lr.datos ->> 'recalculo')::bigint > v_terminado
                     AND (SELECT q.estado FROM invoke.recalculo q WHERE q.id = (lr.datos ->> 'recalculo')::bigint) = 'abandonado'
                THEN lr.datos -> 'antes' END AS ra,
           COALESCE(p.por_franja, '{}'::jsonb) AS pf_nuevo,
           p_cfg -> 'reglas' -> u.codigo::text AS regla,
           r.codigo AS r_cod,
           (c.estado = 'cerrado' AND c.motivo_cierre = 'disposicion_final') AS fdc,
           (u.d_estado = 'reintentable' AND (o.agenda_id IS NULL OR o.agenda_id < u.id)) AS con_base,
           CASE WHEN o.no_discable THEN (
             SELECT max(x.ocurrido_en) + invoke.espera_no_discable() FROM invoke.evento x
             WHERE x.caso_id = c.caso_id AND x.tipo = 'caso_liberado' AND x.id > u.id
               AND x.datos ->> 'motivo' = 'telefono_no_discable') END AS empuje,
           COALESCE(o.supl, false) AS supl, o.paso,
           (c.agenda_desde IS NOT NULL
            OR (c.reservado_para IS NOT NULL AND c.reserva_hasta > p_ahora)
            OR (c.estado = 'asignado' AND o.paso IN ('1', '2', '3', '4', '5', '6'))) AS fija
    FROM cand c
    LEFT JOIN ult u ON u.caso_id = c.caso_id
    LEFT JOIN urt r ON r.caso_id = c.caso_id
    LEFT JOIN pf p ON p.caso_id = c.caso_id
    LEFT JOIN otros o ON o.caso_id = c.caso_id
    LEFT JOIN lr ON lr.caso_id = c.caso_id
  ),
  k AS MATERIALIZED (
    SELECT b.*, CASE WHEN b.con_base AND NOT b.fdc THEN invoke.proximo_intento_cfg(p_cfg,
                       b.u_t + make_interval(mins => COALESCE((b.regla ->> 'espera')::int, 0)),
                       COALESCE(b.regla ->> 'ventana', 'cualquiera'), b.u_franja, b.pf_nuevo) END AS prox_cfg,
           -- R100.7: ¿le queda alguna franja con intentos desde ahora? y ¿alguna de sus cuotas sigue llena?
           CASE WHEN b.fdc THEN invoke.proximo_intento_cfg(p_cfg, p_ahora, 'cualquiera', NULL, b.pf_nuevo) END AS prox_fdc,
           CASE WHEN b.fdc THEN invoke.cuotas_que_retienen(b.caso_id, v_llenas, p_cfg) END AS retiene,
           (p_cfg -> 'reglas' -> b.r_cod::text ->> 'tope')::int AS d_tope,
           COALESCE((b.intentos_por_disposicion ->> b.r_cod::text)::int, 0) AS n_disp,
           (p_base IS NOT NULL AND (p_cfg -> 'reglas' -> b.r_cod::text ->> 'tope') IS NOT NULL
            AND ((p_base -> 'reglas' -> b.r_cod::text ->> 'tope') IS NULL
                 OR (p_cfg -> 'reglas' -> b.r_cod::text ->> 'tope')::int < (p_base -> 'reglas' -> b.r_cod::text ->> 'tope')::int))
             AS d_tope_bajo
    FROM b
  ),
  t AS MATERIALIZED (
    SELECT k.*,
           -- GREATEST ignora los NULL: el empuje no tapa un «sin franja posible».
           CASE WHEN k.prox_cfg IS NOT NULL THEN GREATEST(k.prox_cfg, k.empuje) END AS prox,
           CASE
             WHEN k.fdc THEN
               CASE WHEN k.intentos >= v_tope THEN 'tope_intentos'
                    WHEN k.d_tope IS NOT NULL AND k.n_disp >= k.d_tope THEN 'tope_disposicion'
                    WHEN k.prox_fdc IS NULL THEN 'tope_franjas' END
             WHEN k.estado = 'cerrado' OR k.con_base THEN
               CASE WHEN k.intentos >= v_tope THEN 'tope_intentos'
                    WHEN k.d_tope IS NOT NULL AND k.n_disp >= k.d_tope THEN 'tope_disposicion'
                    WHEN k.con_base AND k.prox_cfg IS NULL THEN 'tope_franjas' END
             ELSE
               CASE WHEN k.intentos >= v_tope AND v_tope_bajo THEN 'tope_intentos'
                    WHEN k.d_tope IS NOT NULL AND k.n_disp >= k.d_tope AND k.d_tope_bajo THEN 'tope_disposicion' END
           END AS tope,
           (NOT k.fdc OR (k.retiene IS NOT NULL AND cardinality(k.retiene) = 0)) AS libre
    FROM k
  ),
  a AS (
    SELECT t.*,
           CASE
             WHEN t.fdc THEN CASE WHEN t.libre AND t.tope IS NULL AND NOT t.supl THEN 'reabierto' END
             WHEN t.estado = 'cerrado' THEN CASE WHEN t.tope IS NULL AND NOT t.supl THEN 'reabierto' END
             WHEN t.tope IS NOT NULL THEN CASE WHEN t.estado = 'asignado' THEN 'sacado_de_pantalla' ELSE 'cerrado' END
             -- R100.5 y DI-239: un agendado, reservado, asignado desde una agenda o sin base no cambia de próximo
             -- intento, pero sus intentos por franja se recuentan con las franjas de la foto (motivo `franjas`).
             WHEN t.fija OR NOT t.con_base THEN
               CASE WHEN t.pf_nuevo <> t.intentos_por_franja
                         OR COALESCE(t.u_franja, t.ultima_franja) IS DISTINCT FROM t.ultima_franja THEN 'reprogramado' END
             -- R100.6: la misma regla que el rechazo de un discado (sección D), con el próximo intento nuevo.
             WHEN t.estado = 'asignado'
                  AND invoke.no_disponible_para_discar(t.prox, t.agenda_desde, t.agenda_hasta,
                                                       t.reservado_para = t.asignado_a AND t.reserva_hasta > p_ahora,
                                                       t.paso, p_ahora) THEN 'sacado_de_pantalla'
             WHEN t.prox IS DISTINCT FROM t.disponible_desde OR t.pf_nuevo <> t.intentos_por_franja THEN 'reprogramado'
           END AS acc
    FROM t
  )
  SELECT a.caso_id, a.estado, a.acc,
         CASE WHEN a.acc IS NULL THEN NULL
              WHEN a.acc = 'reabierto' THEN CASE WHEN a.fdc THEN 'fuera_de_cuota' ELSE 'tope' END
              WHEN a.tope IS NOT NULL THEN a.tope
              WHEN a.acc = 'reprogramado' AND (a.fija OR NOT a.con_base) THEN 'franjas'
              ELSE 'proximo_intento' END,
         a.acc = 'sacado_de_pantalla',
         a.estado = 'cerrado' AND a.tope IS NULL AND a.supl AND a.libre,
         CASE WHEN a.acc IS NULL THEN a.estado
              WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN 'agendado'
              WHEN a.acc = 'reabierto' OR (a.acc = 'sacado_de_pantalla' AND a.tope IS NULL) THEN 'pendiente'
              WHEN a.tope IS NOT NULL THEN 'cerrado'
              ELSE a.estado END,
         CASE WHEN a.acc = 'reprogramado' AND (a.fija OR NOT a.con_base) THEN a.disponible_desde
              WHEN a.acc = 'reprogramado' OR (a.acc = 'sacado_de_pantalla' AND a.tope IS NULL) THEN a.prox
              WHEN a.acc = 'reabierto' AND a.fdc THEN p_ahora
              WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN (a.ra ->> 'disponible_desde')::timestamptz
              WHEN a.acc = 'reabierto' THEN COALESCE(a.prox, a.disponible_desde)
              ELSE a.disponible_desde END,
         CASE WHEN a.acc IS NULL THEN a.intentos_por_franja ELSE a.pf_nuevo END,
         CASE WHEN a.acc IS NULL THEN a.ultima_franja ELSE COALESCE(a.u_franja, a.ultima_franja) END,
         CASE WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN (a.ra ->> 'agenda_desde')::timestamptz
              WHEN a.tope IS NULL THEN a.agenda_desde END,
         CASE WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN (a.ra ->> 'agenda_hasta')::timestamptz
              WHEN a.tope IS NULL THEN a.agenda_hasta END,
         CASE WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN (a.ra ->> 'agenda_participante')::bigint
              WHEN a.tope IS NULL THEN a.agenda_participante END,
         CASE WHEN a.acc = 'reabierto' AND a.ra IS NOT NULL THEN a.ra ->> 'agenda_clase'
              WHEN a.tope IS NULL THEN a.agenda_clase END,
         a.disponible_desde, a.motivo_cierre,
         CASE WHEN a.acc = 'reabierto' AND a.fdc THEN invoke.cuotas_que_lo_sacaron(a.caso_id, p_cfg) END
  FROM a;
END $$;

-- DI-238 y R100.1 (gana el último): la base de un recálculo es la foto con la que quedaron calculados los casos, la
-- `despues` de la última corrida terminada. Si después de esa hubo recálculos que no terminaron (abandonados,
-- fallidos o el vivo que el nuevo va a reemplazar), la base es la del primero de ellos: la que heredan todos los de
-- la cadena, porque ninguno llegó a recorrer todos los casos. Sin nada de eso, NULL (el que inicia usa su `antes`).
-- `p_antes_de`: los recálculos anteriores a ese id (NULL, todos). La usan la corrida, el pedido y el aviso: cuentan
-- contra la misma base.
CREATE FUNCTION invoke.base_recalculo(p_estudio bigint, p_antes_de bigint DEFAULT NULL) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  WITH t AS (
    SELECT x.id, x.despues FROM invoke.recalculo x
    WHERE x.estudio_id = p_estudio AND x.estado = 'terminado' AND (p_antes_de IS NULL OR x.id < p_antes_de)
    ORDER BY x.id DESC LIMIT 1
  )
  SELECT COALESCE(
    (SELECT despues FROM t),
    (SELECT COALESCE(x.base, x.antes) FROM invoke.recalculo x
     WHERE x.estudio_id = p_estudio AND x.estado IN ('pendiente', 'corriendo', 'fallido', 'abandonado')
       AND (p_antes_de IS NULL OR x.id < p_antes_de) AND x.id > COALESCE((SELECT id FROM t), 0)
       AND COALESCE(x.base, x.antes) IS NOT NULL
     ORDER BY x.id LIMIT 1))
$$;

-- R100.2: el aviso. Los mismos totales que va a dejar la corrida, contados sobre lo que diría el núcleo con la foto
-- propuesta y la misma base (`base_recalculo`); no escribe nada ni toma candados. `en_curso` es el recálculo vivo del
-- estudio, si hay.
CREATE FUNCTION invoke.consecuencias_recalculo(p_estudio bigint, p_cfg jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_base jsonb := COALESCE(invoke.base_recalculo(p_estudio), invoke.config_recalculo(p_estudio));
  v      jsonb;
BEGIN
  SELECT jsonb_build_object(
    'casos', (SELECT count(*) FROM invoke.caso_estado WHERE estudio_id = p_estudio),
    'reprogramado', count(*) FILTER (WHERE o.accion = 'reprogramado' AND o.motivo <> 'franjas'),
    'cerrado', jsonb_build_object(
      'tope_intentos', count(*) FILTER (WHERE o.accion IS NOT NULL AND o.estado_nuevo = 'cerrado' AND o.motivo = 'tope_intentos'),
      'tope_disposicion', count(*) FILTER (WHERE o.accion IS NOT NULL AND o.estado_nuevo = 'cerrado' AND o.motivo = 'tope_disposicion'),
      'tope_franjas', count(*) FILTER (WHERE o.accion IS NOT NULL AND o.estado_nuevo = 'cerrado' AND o.motivo = 'tope_franjas')),
    'reabierto', jsonb_build_object(
      'tope', count(*) FILTER (WHERE o.accion = 'reabierto' AND o.motivo = 'tope'),
      'fuera_de_cuota', count(*) FILTER (WHERE o.accion = 'reabierto' AND o.motivo = 'fuera_de_cuota')),
    'sacado_de_pantalla', count(*) FILTER (WHERE o.accion = 'sacado_de_pantalla'),
    'no_reabre_suplente', count(*) FILTER (WHERE o.por_suplente),
    'en_curso', (SELECT jsonb_build_object('id', r.id, 'estado', r.estado, 'hechos', r.hechos, 'total', r.total)
                 FROM invoke.recalculo r WHERE r.estudio_id = p_estudio AND r.estado IN ('pendiente', 'corriendo')))
  INTO v
  FROM invoke.recalculo_objetivos(p_estudio, p_cfg, clock_timestamp(), NULL, v_base) o;
  RETURN v;
END $$;

-- R100.4: los totales de un recálculo, contados sobre sus `caso_recalculado` (ADR-002: no hay contador). Un caso que
-- se saca de la pantalla y queda cerrado cuenta en los dos (sacados, y cerrados por ese tope).
CREATE FUNCTION invoke.totales_recalculo(p_recalculo bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object(
    'reprogramado', count(*) FILTER (WHERE x.accion = 'reprogramado' AND x.motivo <> 'franjas'),
    'cerrado', jsonb_build_object(
      'tope_intentos', count(*) FILTER (WHERE x.estado = 'cerrado' AND x.motivo = 'tope_intentos'),
      'tope_disposicion', count(*) FILTER (WHERE x.estado = 'cerrado' AND x.motivo = 'tope_disposicion'),
      'tope_franjas', count(*) FILTER (WHERE x.estado = 'cerrado' AND x.motivo = 'tope_franjas')),
    'reabierto', jsonb_build_object(
      'tope', count(*) FILTER (WHERE x.accion = 'reabierto' AND x.motivo = 'tope'),
      'fuera_de_cuota', count(*) FILTER (WHERE x.accion = 'reabierto' AND x.motivo = 'fuera_de_cuota')),
    'sacado_de_pantalla', count(*) FILTER (WHERE x.accion = 'sacado_de_pantalla'))
  FROM invoke.recalculo r
  LEFT JOIN LATERAL (
    SELECT e.datos ->> 'accion' AS accion, e.datos ->> 'motivo' AS motivo, e.datos ->> 'estado' AS estado
    FROM invoke.evento e
    WHERE e.estudio_id = r.estudio_id AND e.id > r.desde_evento AND e.tipo = 'caso_recalculado'
      AND e.datos ->> 'recalculo' = r.id::text) x ON true
  WHERE r.id = p_recalculo
$$;

-- El fin de un recálculo: su `recalculo_terminado` (exactamente uno por recálculo) y la fila. Terminado: los totales
-- de sus hechos, y los cerrados por tope o Fuera de Cuota que no se reabren porque ya activaron un suplente (no dejan
-- hecho: un caso que no cambia no genera evento; se cuentan con el núcleo sobre esos pocos casos). Abandonado: quién lo reemplazó.
-- Terminado, además, lo que los cierres por recálculo dejan para el final (B4): la reserva de cada caso cerrado que
-- la conserva (`reserva_liberada`, motivo caso_cerrado) y el suplente de cada caso que sigue cerrado por el
-- `caso_recalculado` de un recálculo (de este o de uno abandonado de la misma cadena: el final lo dejó cerrado).
CREATE FUNCTION invoke._terminar_recalculo(p_recalculo bigint, p_resultado text, p_reemplazado_por bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  r        invoke.recalculo;
  v_tot    jsonb;
  v_supl   integer := 0;
  v_marca  text := current_setting('invoke.recalculando', true);
  v_ce     invoke.caso_estado;
  v_ev     invoke.evento;
BEGIN
  SELECT * INTO r FROM invoke.recalculo WHERE id = p_recalculo FOR UPDATE;
  v_tot := invoke.totales_recalculo(p_recalculo);
  PERFORM set_config('invoke.recalculando', r.id::text, true);
  IF p_resultado = 'terminado' THEN
    SELECT count(*) INTO v_supl
    FROM invoke.recalculo_objetivos(r.estudio_id, r.despues, clock_timestamp(),
           ARRAY(SELECT ce.caso_id FROM invoke.caso_estado ce
                 WHERE ce.estudio_id = r.estudio_id AND ce.estado = 'cerrado' AND invoke.candidato_recalculo(ce)
                   AND EXISTS (SELECT 1 FROM invoke.evento x WHERE x.caso_id = ce.caso_id AND x.tipo = 'suplente_activado')),
           r.base) o
    WHERE o.por_suplente;
    FOR v_ce IN SELECT * FROM invoke.caso_estado x
                WHERE x.estudio_id = r.estudio_id AND x.estado = 'cerrado' AND x.reservado_para IS NOT NULL
                ORDER BY x.caso_id LOOP
      INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
      VALUES ('reserva_liberada', v_ce.estudio_id, v_ce.caso_id, v_ce.reservado_para, 'sistema',
              jsonb_build_object('motivo', 'caso_cerrado', 'recalculo', r.id));
    END LOOP;
    FOR v_ev IN SELECT u.* FROM invoke.caso_estado x
              CROSS JOIN LATERAL (SELECT e.* FROM invoke.evento e
                                  WHERE e.caso_id = x.caso_id AND e.tipo = 'caso_recalculado'
                                  ORDER BY e.id DESC LIMIT 1) u
              WHERE x.estudio_id = r.estudio_id AND x.estado = 'cerrado'
                AND x.motivo_cierre IN ('tope_intentos', 'tope_disposicion', 'tope_franjas')
                AND u.datos ->> 'estado' = 'cerrado'
                AND (SELECT s.sustitutos_habilitados FROM invoke.estudio s WHERE s.id = r.estudio_id)
                AND NOT EXISTS (SELECT 1 FROM invoke.evento y WHERE y.caso_id = x.caso_id AND y.tipo = 'suplente_activado')
              ORDER BY x.caso_id LOOP
      PERFORM invoke.levantar_suplente(v_ev, clock_timestamp());
    END LOOP;
  END IF;
  PERFORM set_config('invoke.recalculando', r.id::text, true);
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('recalculo_terminado', r.estudio_id, 'sistema', jsonb_strip_nulls(jsonb_build_object(
    'recalculo', r.id, 'resultado', p_resultado, 'reemplazado_por', p_reemplazado_por,
    'totales', v_tot || jsonb_build_object('no_reabre_suplente', v_supl),
    'casos', r.hechos,
    'segundos', round(EXTRACT(epoch FROM clock_timestamp() - COALESCE(r.tomado_en, r.pedido_en))::numeric, 1))));
  PERFORM set_config('invoke.recalculando', COALESCE(v_marca, ''), true);
  UPDATE invoke.recalculo
  SET estado = p_resultado, terminado_en = clock_timestamp(), reemplazado_por = p_reemplazado_por
  WHERE id = p_recalculo;
END $$;

-- Pone en marcha un recálculo anotado (con su foto `despues`): gana el último (el vivo del estudio se abandona, con su
-- `recalculo_terminado`), queda pendiente con su `base` y escribe `recalculo_iniciado` con quién lo pidió, qué cambió
-- y cuántos casos va a revisar (los candidatos del núcleo; el avance `hechos` cuenta sobre ellos). Quien la llama
-- tiene el candado del estudio.
CREATE FUNCTION invoke._iniciar_recalculo(p_recalculo bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  r      invoke.recalculo;
  v_viejo bigint;
  v_total integer;
  v_ev   bigint;
BEGIN
  SELECT * INTO r FROM invoke.recalculo WHERE id = p_recalculo FOR UPDATE;
  FOR v_viejo IN SELECT id FROM invoke.recalculo
                 WHERE estudio_id = r.estudio_id AND id <> r.id AND estado IN ('pendiente', 'corriendo', 'fallido')
                 ORDER BY id FOR UPDATE LOOP
    PERFORM invoke._terminar_recalculo(v_viejo, 'abandonado', r.id);
  END LOOP;
  SELECT count(*) INTO v_total FROM invoke.caso_estado ce
  WHERE ce.estudio_id = r.estudio_id AND invoke.candidato_recalculo(ce);
  PERFORM set_config('invoke.recalculando', r.id::text, true);
  INSERT INTO invoke.evento (tipo, estudio_id, autor, datos)
  VALUES ('recalculo_iniciado', r.estudio_id, r.pedido_por, jsonb_build_object(
    'recalculo', r.id, 'motivo', r.motivo, 'cambios', r.cambios, 'total', v_total))
  RETURNING id INTO v_ev;
  PERFORM set_config('invoke.recalculando', '', true);
  UPDATE invoke.recalculo
  SET estado = 'pendiente', total = v_total, desde_evento = v_ev,
      base = COALESCE(invoke.base_recalculo(r.estudio_id, r.id), r.antes, r.despues)
  WHERE id = r.id;
END $$;

-- Recalcular a pedido, con la configuración de ahora (P2 de la especificación: la puerta queda abierta; hoy la usan
-- los tests y el uso local). En un estudio cerrado no corre (NULL). Si en esta misma transacción ya se cambió la
-- configuración (hay una foto «antes» anotada, sección C), el pedido es ese recálculo: un solo inicio, con lo que
-- cambió.
CREATE FUNCTION invoke.pedir_recalculo(p_estudio bigint, p_uid text, p_motivo text DEFAULT 'pedido') RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_estado  text;
  v_despues jsonb;
  v_base    jsonb;
  v_id      bigint;
BEGIN
  SELECT estado INTO v_estado FROM invoke.estudio WHERE id = p_estudio;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'estudio % inexistente', p_estudio;
  END IF;
  IF v_estado = 'cerrado' THEN
    RETURN NULL;
  END IF;
  IF COALESCE(btrim(p_uid), '') = '' THEN
    RAISE EXCEPTION 'un recálculo lleva quién lo pidió';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.recalculo:' || p_estudio, 0));
  v_despues := invoke.config_recalculo(p_estudio);
  v_base := COALESCE(invoke.base_recalculo(p_estudio), v_despues);
  SELECT id INTO v_id FROM invoke.recalculo
  WHERE estudio_id = p_estudio AND xid = pg_current_xact_id() AND estado = 'anotado' FOR UPDATE;
  IF FOUND THEN
    UPDATE invoke.recalculo
    SET forzar = true, pedido_por = p_uid, despues = v_despues, cambios = invoke.diferencias_config(antes, v_despues)
    WHERE id = v_id;
  ELSE
    INSERT INTO invoke.recalculo (estudio_id, xid, motivo, forzar, pedido_por, antes, despues, cambios)
    VALUES (p_estudio, pg_current_xact_id(), p_motivo, true, p_uid, v_base, v_despues,
            invoke.diferencias_config(v_base, v_despues))
    RETURNING id INTO v_id;
  END IF;
  PERFORM invoke._iniciar_recalculo(v_id);
  RETURN v_id;
END $$;

-- Una tanda (R100.3), en la transacción de quien la llama (el trabajo `descargas` llama una por transacción hasta que
-- termina). Toma hasta `p_limite` candidatos del estudio (los mismos que mira el núcleo: nunca un caso fresco, en
-- llamada o cerrado por otro motivo) por id desde el cursor con FOR UPDATE SKIP LOCKED: el pool, el
-- asignador y el pacer siguen entregando los demás, y un caso que otra transacción tiene tomado (una disposición en
-- vuelo) queda en `pendientes` y se reintenta al final, con la configuración del recálculo; la última vuelta lo
-- espera (`lock_timeout` de 2 s: si no llega, la tanda falla entera y se reintenta). Por cada caso que cambia escribe,
-- en este orden: `caso_liberado` (si sale de la pantalla: mueve al participante, el reloj y la sala), `caso_recalculado`
-- (autor: quien pidió el cambio), las respuestas descartadas de un Fuera de Cuota reabierto (R100.7) y `caso_cerrado`
-- (si queda cerrado, como todo cierre por tope). Gana el último: si el
-- recálculo ya no es el vivo, o el estudio se cerró, sale sin tocar casos.
CREATE FUNCTION invoke.recalcular_tanda(p_recalculo bigint, p_limite integer DEFAULT 500) RETURNS jsonb
LANGUAGE plpgsql AS $$
DECLARE
  r          invoke.recalculo;
  v_estudio  bigint;
  v_lt       text := current_setting('lock_timeout');
  v_ahora    timestamptz := clock_timestamp();
  v_ids      bigint[];
  v_hasta    bigint;
  v_salt     bigint[] := '{}';
  v_cursor   bigint;
  v_resto    bigint[];
  v_cambios  integer := 0;
  v_ev       bigint;
  ce         invoke.caso_estado;
  o          record;
BEGIN
  SELECT estudio_id INTO v_estudio FROM invoke.recalculo WHERE id = p_recalculo;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'recálculo % inexistente', p_recalculo;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.recalculo:' || v_estudio, 0));
  SELECT * INTO r FROM invoke.recalculo WHERE id = p_recalculo FOR UPDATE;
  IF r.estado NOT IN ('pendiente', 'corriendo') THEN
    RETURN jsonb_build_object('estado', r.estado, 'hechos', r.hechos, 'total', r.total, 'cambios', 0, 'saltados', 0);
  END IF;
  IF (SELECT estado FROM invoke.estudio WHERE id = r.estudio_id) = 'cerrado' THEN
    PERFORM invoke._terminar_recalculo(r.id, 'abandonado', NULL);
    RETURN jsonb_build_object('estado', 'abandonado', 'hechos', r.hechos, 'total', r.total, 'cambios', 0, 'saltados', 0);
  END IF;
  PERFORM set_config('lock_timeout', '2s', true);
  PERFORM set_config('invoke.recalculando', r.id::text, true);
  v_cursor := r.cursor_caso;
  v_resto := r.pendientes;

  IF v_cursor IS NOT NULL THEN
    SELECT array_agg(x.caso_id ORDER BY x.caso_id) INTO v_ids FROM (
      SELECT ce2.caso_id FROM invoke.caso_estado ce2
      WHERE ce2.estudio_id = r.estudio_id AND ce2.caso_id > v_cursor AND invoke.candidato_recalculo(ce2)
      ORDER BY ce2.caso_id LIMIT p_limite FOR UPDATE SKIP LOCKED) x;
    v_hasta := CASE WHEN COALESCE(cardinality(v_ids), 0) = p_limite THEN v_ids[p_limite] END;
    SELECT COALESCE(array_agg(ce2.caso_id ORDER BY ce2.caso_id), '{}') INTO v_salt FROM invoke.caso_estado ce2
    WHERE ce2.estudio_id = r.estudio_id AND ce2.caso_id > v_cursor AND (v_hasta IS NULL OR ce2.caso_id <= v_hasta)
      AND ce2.caso_id <> ALL (COALESCE(v_ids, '{}')) AND invoke.candidato_recalculo(ce2);
    v_resto := v_resto || v_salt;
    v_cursor := v_hasta;          -- NULL: el recorrido terminó
  ELSIF cardinality(v_resto) > 0 THEN
    SELECT array_agg(x.caso_id ORDER BY x.caso_id) INTO v_ids FROM (
      SELECT ce2.caso_id FROM invoke.caso_estado ce2 WHERE ce2.caso_id = ANY (v_resto)
      ORDER BY ce2.caso_id LIMIT p_limite FOR UPDATE SKIP LOCKED) x;
    IF v_ids IS NULL THEN         -- ninguno libre: la última vuelta espera
      SELECT array_agg(x.caso_id ORDER BY x.caso_id) INTO v_ids FROM (
        SELECT ce2.caso_id FROM invoke.caso_estado ce2 WHERE ce2.caso_id = ANY (v_resto)
        ORDER BY ce2.caso_id LIMIT p_limite FOR UPDATE) x;
    END IF;
    v_resto := ARRAY(SELECT x FROM unnest(v_resto) x WHERE x <> ALL (COALESCE(v_ids, '{}')) ORDER BY x);
  END IF;

  IF cardinality(v_ids) > 0 THEN
    FOR o IN SELECT * FROM invoke.recalculo_objetivos(r.estudio_id, r.despues, v_ahora, v_ids, r.base) x
             WHERE x.accion IS NOT NULL ORDER BY x.caso_id LOOP
      SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = o.caso_id;
      IF o.sacar THEN
        INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
        VALUES ('caso_liberado', r.estudio_id, o.caso_id, ce.asignado_a, 'sistema', jsonb_build_object(
          'motivo', 'recalculo', 'automatica', true, 'recalculo', r.id, 'por', o.motivo,
          'detalle', 'Este caso ya no corresponde llamarlo: '
                     || invoke.texto_no_corresponde(o.motivo, o.disponible_desde, r.despues ->> 'zona')));
      END IF;
      INSERT INTO invoke.evento (tipo, estudio_id, caso_id, autor, datos)
      VALUES ('caso_recalculado', r.estudio_id, o.caso_id, r.pedido_por, jsonb_build_object(
        'recalculo', r.id, 'accion', o.accion, 'motivo', o.motivo, 'estado', o.estado_nuevo,
        'disponible_desde', o.disponible_desde, 'intentos_por_franja', o.intentos_por_franja,
        'ultima_franja', o.ultima_franja, 'agenda_desde', o.agenda_desde, 'agenda_hasta', o.agenda_hasta,
        'agenda_participante', o.agenda_participante, 'agenda_clase', o.agenda_clase,
        'antes', jsonb_build_object('estado', o.estado, 'disponible_desde', o.disponible_antes,
                                    'motivo_cierre', o.motivo_cierre_antes, 'agenda_desde', ce.agenda_desde,
                                    'agenda_hasta', ce.agenda_hasta, 'agenda_participante', ce.agenda_participante,
                                    'agenda_clase', ce.agenda_clase))
        || CASE WHEN o.cuotas IS NOT NULL THEN jsonb_build_object('cuotas', to_jsonb(o.cuotas)) ELSE '{}' END)
      RETURNING id INTO v_ev;
      -- R100.7: el Fuera de Cuota reabierto empieza la entrevista de cero (sección E).
      IF o.accion = 'reabierto' AND o.motivo = 'fuera_de_cuota' THEN
        PERFORM invoke.descartar_para_reabrir(o.caso_id, r.id, r.pedido_por);
      END IF;
      IF o.estado_nuevo = 'cerrado' THEN
        INSERT INTO invoke.evento (tipo, estudio_id, caso_id, autor, datos)
        VALUES ('caso_cerrado', r.estudio_id, o.caso_id, 'sistema',
                jsonb_build_object('motivo', o.motivo, 'recalculo', r.id, 'evento', v_ev));
      END IF;
      v_cambios := v_cambios + 1;
    END LOOP;
  END IF;

  UPDATE invoke.recalculo
  SET estado = 'corriendo', tomado_en = COALESCE(tomado_en, v_ahora), avanzado_en = clock_timestamp(),
      hechos = hechos + COALESCE(cardinality(v_ids), 0), cursor_caso = v_cursor, pendientes = v_resto,
      -- Un caso que se volvió candidato después del inicio (un fresco que recibió su primer intento) entra en el
      -- recorrido: el total crece con él y el avance nunca pasa del total.
      total = GREATEST(COALESCE(total, 0), hechos + COALESCE(cardinality(v_ids), 0) + cardinality(v_resto))
  WHERE id = r.id
  RETURNING * INTO r;
  IF r.cursor_caso IS NULL AND cardinality(r.pendientes) = 0 THEN
    PERFORM invoke._terminar_recalculo(r.id, 'terminado', NULL);
    r.estado := 'terminado';
  END IF;
  PERFORM set_config('invoke.recalculando', '', true);
  PERFORM set_config('lock_timeout', v_lt, true);
  RETURN jsonb_build_object('estado', r.estado, 'hechos', r.hechos, 'total', r.total, 'cambios', v_cambios,
                            'saltados', cardinality(v_salt));
END $$;

-- Todas como el dueño: el núcleo y el aviso solo leen, pero usan funciones internas (espera_no_discable) que la
-- aplicación no ejecuta; la tanda, el pedido y el inicio y fin escriben la cola y los hechos del recálculo.
ALTER FUNCTION invoke.recalculo_objetivos(bigint, jsonb, timestamptz, bigint[], jsonb) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.consecuencias_recalculo(bigint, jsonb) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.base_recalculo(bigint, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke._terminar_recalculo(bigint, text, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke._iniciar_recalculo(bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.pedir_recalculo(bigint, text, text) SECURITY DEFINER SET search_path = invoke, pg_temp;
ALTER FUNCTION invoke.recalcular_tanda(bigint, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── B6. Reportes: una reapertura por recálculo anula el cierre anterior ───────────────────────────
-- DI-243. El cuerpo de la 0031 con dos cambios en los insumos, ninguno en las fórmulas ni en los símbolos (regla 12):
-- un caso está cerrado si su último hecho entre `caso_cerrado` y `caso_recalculado` reabierto es un `caso_cerrado`
-- (antes, cualquier `caso_cerrado`: un caso reabierto seguía «tope alcanzado»); y las disposiciones de encuesta
-- anteriores a una reapertura de un Fuera de Cuota (R100.7) ya no son la del caso.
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
  reab_cuota AS (
    SELECT ev.caso_id, max(ev.id) AS id FROM ev
    WHERE ev.tipo = 'caso_recalculado' AND ev.datos ->> 'accion' = 'reabierto' AND ev.datos ->> 'motivo' = 'fuera_de_cuota'
    GROUP BY ev.caso_id
  ),
  enc AS (
    SELECT DISTINCT ON (ev.caso_id) ev.caso_id, (ev.datos ->> 'codigo')::smallint AS codigo, ev.participante_id
    FROM ev LEFT JOIN reab_cuota rc ON rc.caso_id = ev.caso_id
    WHERE ev.tipo = 'disposicion_encuesta' AND (rc.id IS NULL OR ev.id > rc.id)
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
    SELECT x.caso_id FROM (
      SELECT DISTINCT ON (ev.caso_id) ev.caso_id, ev.tipo FROM ev
      WHERE ev.tipo = 'caso_cerrado' OR (ev.tipo = 'caso_recalculado' AND ev.datos ->> 'accion' = 'reabierto')
      ORDER BY ev.caso_id, ev.id DESC) x
    WHERE x.tipo = 'caso_cerrado'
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

-- ═════════════════════════════ C. Disparo del recálculo (R100.1, R100.2 y P1) ═════════════════════════════

-- ─────────────────────────── C1. La foto «antes» de cada guardado y su confirmación ───────────────────────────
-- DI-237: el disparo vive en la base, así cubre cualquier camino (la pantalla, un script, psql). Cada cambio de
-- reglas, franjas, topes, control de franjas, zona horaria o cuotas anota, la primera vez en la transacción, la foto
-- de antes (`antes`, en una fila «anotado» de la cola). Al confirmar se la compara con la de después: si no cambió
-- nada de lo que usa el recálculo (volver a guardar lo mismo, una cuota de pool, el nombre de una cuota), la fila se
-- borra y no queda rastro; si cambió, un solo recálculo por guardado, con lo que cambió. Un estudio sin ninguna
-- llamada no anota (no tiene intentos, topes ni Fuera de Cuota: un borrador o un estudio recién creado).
CREATE FUNCTION invoke.anotar_recalculo(p_estudio bigint, p_motivo text, p_forzar boolean) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM invoke.recalculo
             WHERE estudio_id = p_estudio AND xid = pg_current_xact_id() AND estado = 'anotado') THEN
    IF p_forzar THEN
      UPDATE invoke.recalculo SET forzar = true, motivo = p_motivo
      WHERE estudio_id = p_estudio AND xid = pg_current_xact_id() AND estado = 'anotado';
    END IF;
    RETURN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM invoke.estudio WHERE id = p_estudio)
     OR NOT EXISTS (SELECT 1 FROM invoke.evento WHERE estudio_id = p_estudio AND tipo = 'llamada_originada') THEN
    RETURN;
  END IF;
  INSERT INTO invoke.recalculo (estudio_id, xid, motivo, forzar, pedido_por, antes)
  VALUES (p_estudio, pg_current_xact_id(), p_motivo, p_forzar, invoke.autor_o_sistema(), invoke.config_recalculo(p_estudio))
  ON CONFLICT (estudio_id, xid) WHERE estado = 'anotado' DO NOTHING;
END $$;
ALTER FUNCTION invoke.anotar_recalculo(bigint, text, boolean) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- Confirma lo anotado en esta transacción: por estudio (con su candado: dos guardados a la vez se ordenan), la foto
-- de después. Sin diferencias (y sin forzar), o con el estudio cerrado (R100.1: en uno cerrado no se dispara), la
-- fila se borra. Si no, gana el último (el vivo se abandona con su `recalculo_terminado`) y queda pendiente con su
-- `recalculo_iniciado`: quién (el autor de la transacción), qué cambió (antes y después) y su id. La llaman los
-- servicios al terminar de guardar (para devolver el estado en la respuesta) y, como red para cualquier otro camino,
-- el disparador diferido de abajo al confirmar la transacción; la segunda vez no encuentra nada.
CREATE FUNCTION invoke.confirmar_recalculos() RETURNS SETOF bigint
LANGUAGE plpgsql AS $$
DECLARE
  v_xid     xid8 := pg_current_xact_id_if_assigned();
  r         invoke.recalculo;
  v_estado  text;
  v_despues jsonb;
  v_cambios jsonb;
BEGIN
  IF v_xid IS NULL THEN
    RETURN;
  END IF;
  FOR r IN SELECT * FROM invoke.recalculo WHERE xid = v_xid AND estado = 'anotado' ORDER BY estudio_id, id LOOP
    PERFORM pg_advisory_xact_lock(hashtextextended('invoke.recalculo:' || r.estudio_id, 0));
    SELECT estado INTO v_estado FROM invoke.estudio WHERE id = r.estudio_id;
    v_despues := invoke.config_recalculo(r.estudio_id);
    v_cambios := invoke.diferencias_config(r.antes, v_despues);
    IF v_estado IS NULL OR v_estado = 'cerrado' OR (v_cambios = '{}'::jsonb AND NOT r.forzar) THEN
      DELETE FROM invoke.recalculo WHERE id = r.id;
      CONTINUE;
    END IF;
    UPDATE invoke.recalculo SET despues = v_despues, cambios = v_cambios WHERE id = r.id;
    PERFORM invoke._iniciar_recalculo(r.id);
    RETURN NEXT r.id;
  END LOOP;
END $$;
ALTER FUNCTION invoke.confirmar_recalculos() SECURITY DEFINER SET search_path = invoke, pg_temp;

CREATE FUNCTION invoke.tg_recalculo_confirmar() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.confirmar_recalculos();
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_recalculo_confirmar() SECURITY DEFINER SET search_path = invoke, pg_temp;
-- Diferido: corre al confirmar la transacción que anotó (el WHEN se evalúa al insertar). Si falla, falla el COMMIT
-- del guardado entero: es barato (la foto no cuenta logradas) y espera solo el candado de su estudio.
CREATE CONSTRAINT TRIGGER recalculo_confirmar AFTER INSERT ON invoke.recalculo
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW WHEN (NEW.estado = 'anotado') EXECUTE FUNCTION invoke.tg_recalculo_confirmar();

-- ─────────────────────────── C2. Qué anota ───────────────────────────
-- R100.1: reglas de reintento (espera, tope, ventana), franjas (alta, baja, horario, nombre) y cuotas (las de pool
-- anotan también, pero no cambian la foto: la confirmación las descarta). BEFORE ROW: la foto es la de antes del
-- primer cambio de la transacción. El de franja ordena antes de `franja_sin_tipo_dia`.
CREATE FUNCTION invoke.tg_anotar_recalculo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP IN ('UPDATE', 'DELETE') THEN
    PERFORM invoke.anotar_recalculo(OLD.estudio_id, 'configuracion', false);
  END IF;
  IF TG_OP IN ('INSERT', 'UPDATE') AND (TG_OP = 'INSERT' OR NEW.estudio_id IS DISTINCT FROM OLD.estudio_id) THEN
    PERFORM invoke.anotar_recalculo(NEW.estudio_id, 'configuracion', false);
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
ALTER FUNCTION invoke.tg_anotar_recalculo() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER regla_reintento_anotar_recalculo BEFORE INSERT OR UPDATE OR DELETE ON invoke.regla_reintento
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_anotar_recalculo();
CREATE TRIGGER franja_anotar_recalculo BEFORE INSERT OR UPDATE OR DELETE ON invoke.franja
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_anotar_recalculo();
CREATE TRIGGER cuota_anotar_recalculo BEFORE INSERT OR UPDATE OR DELETE ON invoke.cuota
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_anotar_recalculo();

-- Del estudio: los topes, el control de franjas (R100.8), la zona horaria (mueve la franja de cada instante) y el
-- objetivo de completas (el objetivo efectivo de las cuotas de entrevista por porcentaje: sin ellas no cambia la foto).
CREATE FUNCTION invoke.tg_estudio_anotar_recalculo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.anotar_recalculo(NEW.id, 'configuracion', false);
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_estudio_anotar_recalculo() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER estudio_anotar_recalculo
  BEFORE UPDATE OF tope_intentos_caso, tope_intentos_franja, control_franjas, zona_horaria, objetivo_completas ON invoke.estudio
  FOR EACH ROW WHEN (OLD.tope_intentos_caso IS DISTINCT FROM NEW.tope_intentos_caso
                     OR OLD.tope_intentos_franja IS DISTINCT FROM NEW.tope_intentos_franja
                     OR OLD.control_franjas IS DISTINCT FROM NEW.control_franjas
                     OR OLD.zona_horaria IS DISTINCT FROM NEW.zona_horaria
                     OR OLD.objetivo_completas IS DISTINCT FROM NEW.objetivo_completas)
  EXECUTE FUNCTION invoke.tg_estudio_anotar_recalculo();

-- Reabrir un estudio cerrado recalcula siempre (mientras estuvo cerrado no se recalculó y se le pudo cambiar la
-- configuración). Cerrarlo no dispara y abandona el recálculo pendiente, corriendo o fallido (abajo).
CREATE FUNCTION invoke.tg_estudio_reabierto_recalculo() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM invoke.anotar_recalculo(NEW.id, 'reapertura', true);
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_estudio_reabierto_recalculo() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER estudio_reabierto_recalculo AFTER UPDATE OF estado ON invoke.estudio
  FOR EACH ROW WHEN (OLD.estado = 'cerrado' AND NEW.estado <> 'cerrado')
  EXECUTE FUNCTION invoke.tg_estudio_reabierto_recalculo();

-- P1: cerrar un estudio abandona su recálculo pendiente, corriendo o fallido, con su `recalculo_terminado`: un
-- fallido no lo toma ninguna tanda y en un estudio cerrado no se reintenta, así que quedaría en Observabilidad para
-- siempre. Con el candado del estudio, como todo lo que toca la cola. Reabrirlo recalcula de nuevo (arriba).
CREATE FUNCTION invoke.tg_estudio_cerrado_recalculo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_id bigint;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.recalculo:' || NEW.id, 0));
  FOR v_id IN SELECT id FROM invoke.recalculo
              WHERE estudio_id = NEW.id AND estado IN ('pendiente', 'corriendo', 'fallido') ORDER BY id FOR UPDATE LOOP
    PERFORM invoke._terminar_recalculo(v_id, 'abandonado', NULL);
  END LOOP;
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_estudio_cerrado_recalculo() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER estudio_cerrado_recalculo AFTER UPDATE OF estado ON invoke.estudio
  FOR EACH ROW WHEN (NEW.estado = 'cerrado' AND OLD.estado <> 'cerrado')
  EXECUTE FUNCTION invoke.tg_estudio_cerrado_recalculo();

-- ─────────────────────────── C3. R100.2: la configuración propuesta del aviso ───────────────────────────
-- La foto que dejaría un guardado, sin escribir nada (un UPDATE en un savepoint frenaría al pacer, que lee el estudio
-- con FOR SHARE): la de las tablas con los cambios encima, armada igual que `config_recalculo`. `p_cambios`:
-- columnas del estudio (zona_horaria, tope_intentos_caso, tope_intentos_franja, control_franjas, objetivo_completas),
-- `franjas` (todas, como quedarían), `reglas` (las que cambian, por codigo_telefono) y `cuota` ({id: null si es
-- nueva, borrar, datos}). Las validaciones son las del guardado (los servicios usan los mismos validadores).
CREATE FUNCTION invoke.config_propuesta(p_estudio bigint, p_cambios jsonb) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT invoke.armar_config(
    to_jsonb(e) || COALESCE((SELECT jsonb_object_agg(x.k, x.v) FROM jsonb_each(COALESCE(p_cambios, '{}')) AS x(k, v)
                             WHERE x.k IN ('zona_horaria', 'tope_intentos_caso', 'tope_intentos_franja', 'control_franjas',
                                           'objetivo_completas')), '{}'::jsonb),
    CASE WHEN p_cambios ? 'franjas' THEN p_cambios -> 'franjas'
         ELSE (SELECT jsonb_agg(to_jsonb(f)) FROM invoke.franja f WHERE f.estudio_id = e.id) END,
    (SELECT jsonb_agg(y.r) FROM (
       SELECT to_jsonb(r) AS r FROM invoke.regla_reintento r
       WHERE r.estudio_id = e.id
         AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(p_cambios -> 'reglas', '[]')) n
                         WHERE (n ->> 'codigo_telefono')::integer = r.codigo_telefono)
       UNION ALL
       SELECT n FROM jsonb_array_elements(COALESCE(p_cambios -> 'reglas', '[]')) n) y),
    (SELECT jsonb_agg(y.q) FROM (
       SELECT CASE WHEN q.id IS NOT DISTINCT FROM (p_cambios #>> '{cuota,id}')::bigint
                   THEN to_jsonb(q) || COALESCE(p_cambios #> '{cuota,datos}', '{}') ELSE to_jsonb(q) END AS q
       FROM invoke.cuota q
       WHERE q.estudio_id = e.id
         AND NOT (q.id IS NOT DISTINCT FROM (p_cambios #>> '{cuota,id}')::bigint
                  AND COALESCE((p_cambios #>> '{cuota,borrar}')::boolean, false))
       UNION ALL
       SELECT p_cambios #> '{cuota,datos}' WHERE p_cambios ? 'cuota' AND p_cambios #>> '{cuota,id}' IS NULL) y))
  FROM invoke.estudio e WHERE e.id = p_estudio
$$;

-- El aviso de un guardado: si dispara (cambia algo de lo que usa el recálculo, en un estudio no cerrado que ya llamó:
-- las mismas condiciones que `anotar_recalculo` y `confirmar_recalculos`) y, si dispara, lo que contaría el núcleo con
-- la foto propuesta (`consecuencias_recalculo`).
CREATE FUNCTION invoke.aviso_recalculo(p_estudio bigint, p_cfg jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_cambios jsonb := invoke.diferencias_config(invoke.config_recalculo(p_estudio), p_cfg);
  v_no      text;
BEGIN
  v_no := CASE
    WHEN v_cambios = '{}'::jsonb THEN 'sin_cambios'
    WHEN (SELECT estado FROM invoke.estudio WHERE id = p_estudio) = 'cerrado' THEN 'cerrado'
    WHEN NOT EXISTS (SELECT 1 FROM invoke.evento WHERE estudio_id = p_estudio AND tipo = 'llamada_originada') THEN 'sin_llamadas'
  END;
  IF v_no IS NOT NULL THEN
    RETURN jsonb_build_object('dispara', false, 'no_dispara', v_no, 'cambios', v_cambios);
  END IF;
  RETURN jsonb_build_object('dispara', true, 'cambios', v_cambios) || invoke.consecuencias_recalculo(p_estudio, p_cfg);
END $$;
ALTER FUNCTION invoke.aviso_recalculo(bigint, jsonb) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── C4. P1: el trabajo toma, falla y se reintenta ───────────────────────────
-- El trabajo `descargas` (DI-236) toma un recálculo pendiente, o uno corriendo que no avanza hace más de 2 minutos
-- (su ejecución se cortó), con SKIP LOCKED: dos ejecuciones a la vez no se pisan. Lo corre de a tandas
-- (`recalcular_tanda`), cada una en su transacción: si se corta, las tandas hechas quedan y la siguiente retoma
-- desde el cursor. A la tercera vez que se corta sin terminar queda fallido.
CREATE FUNCTION invoke.tomar_recalculo() RETURNS SETOF invoke.recalculo
LANGUAGE plpgsql AS $$
DECLARE
  r invoke.recalculo;
BEGIN
  LOOP
    SELECT * INTO r FROM invoke.recalculo
    WHERE estado = 'pendiente' OR (estado = 'corriendo' AND avanzado_en < clock_timestamp() - interval '2 minutes')
    ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED;
    IF NOT FOUND THEN
      RETURN;
    END IF;
    IF r.intentos >= 3 THEN
      UPDATE invoke.recalculo
      SET estado = 'fallido', error = COALESCE(error, 'La corrida se cortó tres veces sin terminar.')
      WHERE id = r.id;
      CONTINUE;
    END IF;
    UPDATE invoke.recalculo
    SET estado = 'corriendo', intentos = intentos + 1, tomado_en = COALESCE(tomado_en, clock_timestamp()),
        avanzado_en = clock_timestamp()
    WHERE id = r.id
    RETURNING * INTO r;
    RETURN NEXT r;
    RETURN;
  END LOOP;
END $$;
ALTER FUNCTION invoke.tomar_recalculo() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- Un error que no es transitorio: el recálculo queda fallido con el error (no deja hecho: un fallo es estado de la
-- fila). Las tandas hechas quedan.
CREATE FUNCTION invoke.fallar_recalculo(p_recalculo bigint, p_error text) RETURNS void
LANGUAGE sql AS $$
  UPDATE invoke.recalculo SET estado = 'fallido', error = left(COALESCE(p_error, 'error sin detalle'), 2000)
  WHERE id = p_recalculo AND estado IN ('pendiente', 'corriendo')
$$;
ALTER FUNCTION invoke.fallar_recalculo(bigint, text) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- Reintentar (Observabilidad, solo administración): solo un fallido que sigue vigente (un recálculo nuevo del estudio
-- lo abandona) en un estudio no cerrado. Vuelve a pendiente y conserva el cursor: retoma donde quedó. No deja hecho;
-- la fila guarda quién y cuándo.
CREATE FUNCTION invoke.reintentar_recalculo(p_recalculo bigint, p_uid text) RETURNS SETOF invoke.recalculo
LANGUAGE plpgsql AS $$
DECLARE
  v_estudio bigint;
  r         invoke.recalculo;
BEGIN
  IF NOT invoke.es_administrador(p_uid) THEN
    RAISE EXCEPTION 'Solo administración puede reintentar un recálculo.';
  END IF;
  SELECT estudio_id INTO v_estudio FROM invoke.recalculo WHERE id = p_recalculo;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'El recálculo % no existe.', p_recalculo;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('invoke.recalculo:' || v_estudio, 0));
  SELECT * INTO r FROM invoke.recalculo WHERE id = p_recalculo FOR UPDATE;
  IF r.estado <> 'fallido' OR (SELECT estado FROM invoke.estudio WHERE id = v_estudio) = 'cerrado' THEN
    RAISE EXCEPTION 'Solo se reintenta un recálculo fallido que sigue vigente (este está %).', r.estado;
  END IF;
  UPDATE invoke.recalculo
  SET estado = 'pendiente', intentos = 0, error = NULL, reintentado_por = p_uid, reintentado_en = clock_timestamp()
  WHERE id = r.id
  RETURNING * INTO r;
  RETURN NEXT r;
END $$;
ALTER FUNCTION invoke.reintentar_recalculo(bigint, text) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ═════════════════════════════ D. El puesto (R100.6) ═════════════════════════════

-- ─────────────────────────── D1. Quién puede discar un caso ───────────────────────────
-- DI-242. Un caso que espera su próximo intento no se disca antes de hora, salvo las entregas que no esperan el
-- reintento (las mismas de `asignar_caso`, 0029): la agenda vigente, la reserva vigente de quien disca y un caso que le
-- llegó por una reserva o una agenda (pasos 1 a 6 de su último `caso_asignado`). La usan el rechazo de abajo y el
-- núcleo del recálculo para decidir qué sale de la pantalla (sección B): una sola regla.
CREATE FUNCTION invoke.no_disponible_para_discar(
  p_disponible_desde timestamptz, p_agenda_desde timestamptz, p_agenda_hasta timestamptz,
  p_reserva_propia boolean, p_paso text, p_ahora timestamptz
) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
  SELECT COALESCE(p_disponible_desde > p_ahora, false)
     AND NOT COALESCE(p_agenda_desde <= p_ahora AND p_agenda_hasta >= p_ahora, false)
     AND NOT COALESCE(p_reserva_propia, false)
     AND NOT COALESCE(p_paso IN ('1', '2', '3', '4', '5', '6'), false)
$$;

-- Por qué un caso no se puede discar ahora (NULL si se puede): 'cerrado'; 'no_asignado' si lo tiene otro encuestador
-- (el pacer disca sin participante); 'no_disponible' si espera su próximo intento. En llamada no se mira la hora: es
-- el mismo intento (lo que ya salió no se saca, R100.6). Un caso sin dueño y disponible se puede discar, como antes
-- (la 0004 lo asigna al originar).
CREATE FUNCTION invoke.motivo_no_discable(ce invoke.caso_estado, p_participante bigint, p_ahora timestamptz)
RETURNS text LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_paso text;
BEGIN
  IF ce.estado = 'cerrado' THEN
    RETURN 'cerrado';
  END IF;
  IF p_participante IS NOT NULL AND ce.asignado_a IS NOT NULL AND ce.asignado_a <> p_participante THEN
    RETURN 'no_asignado';
  END IF;
  IF ce.estado NOT IN ('pendiente', 'agendado', 'asignado') OR NOT COALESCE(ce.disponible_desde > p_ahora, false) THEN
    RETURN NULL;
  END IF;
  IF ce.estado = 'asignado' AND p_participante IS NOT NULL AND ce.asignado_a = p_participante THEN
    SELECT e.datos ->> 'paso' INTO v_paso FROM invoke.evento e
    WHERE e.caso_id = ce.caso_id AND e.tipo = 'caso_asignado' AND e.participante_id = p_participante
    ORDER BY e.id DESC LIMIT 1;
  END IF;
  IF invoke.no_disponible_para_discar(ce.disponible_desde, ce.agenda_desde, ce.agenda_hasta,
                                      p_participante IS NOT NULL AND ce.reservado_para = p_participante
                                        AND ce.reserva_hasta > p_ahora,
                                      v_paso, p_ahora) THEN
    RETURN 'no_disponible';
  END IF;
  RETURN NULL;
END $$;

-- Lo que lee el encuestador: las mismas palabras que la liberación por recálculo (`texto_no_corresponde`).
CREATE FUNCTION invoke.texto_no_discable(ce invoke.caso_estado, p_motivo text) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE
    WHEN p_motivo = 'cerrado' AND ce.motivo_cierre IN ('tope_intentos', 'tope_disposicion', 'tope_franjas')
      THEN invoke.texto_no_corresponde(ce.motivo_cierre, NULL, NULL)
    WHEN p_motivo = 'no_disponible'
      THEN invoke.texto_no_corresponde('proximo_intento', ce.disponible_desde,
                                       (SELECT zona_horaria FROM invoke.estudio WHERE id = ce.estudio_id))
    ELSE invoke.texto_no_corresponde(p_motivo, NULL, NULL) END
$$;

-- Lo mismo para quien pregunta antes de discar (el puesto, cuando el caso ya no está a su nombre): el motivo y el
-- texto entero, o motivo NULL si se puede discar. No toma candados: el que decide es el disparador de abajo.
CREATE FUNCTION invoke.caso_no_discable(p_caso bigint, p_participante bigint,
                                        OUT motivo text, OUT texto text, OUT estudio_id bigint)
LANGUAGE plpgsql STABLE AS $$
DECLARE
  ce invoke.caso_estado;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = p_caso;
  IF NOT FOUND THEN
    RETURN;
  END IF;
  estudio_id := ce.estudio_id;
  motivo := invoke.motivo_no_discable(ce, p_participante, clock_timestamp());
  IF motivo IS NOT NULL THEN
    texto := 'Este caso ya no corresponde llamarlo: ' || invoke.texto_no_discable(ce, motivo);
  END IF;
END $$;
ALTER FUNCTION invoke.caso_no_discable(bigint, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R100.6: el servidor rechaza discar un caso que no es elegible en ese momento, aunque el puesto todavía lo muestre.
-- Corre después de `evento_validar` (por nombre), que ya tomó la fila del caso FOR UPDATE: la carrera con la tanda del
-- recálculo (que la toma igual) queda en fila, y el que llega segundo ve lo que hizo el primero. Antes de
-- `evento_validar_discado`, que toma el candado global del tope: un rechazo no lo ocupa. «Ahora» es el reloj, no el
-- `ocurrido_en` que traiga el evento.
CREATE FUNCTION invoke.tg_evento_validar_caso_elegible() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  ce       invoke.caso_estado;
  v_motivo text;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = NEW.caso_id FOR UPDATE;
  IF NOT FOUND THEN
    RETURN NEW;
  END IF;
  v_motivo := invoke.motivo_no_discable(ce, NEW.participante_id, clock_timestamp());
  IF v_motivo IS NOT NULL THEN
    RAISE EXCEPTION 'Este caso ya no corresponde llamarlo: %', invoke.texto_no_discable(ce, v_motivo)
      USING ERRCODE = 'object_not_in_prerequisite_state', HINT = 'caso_no_elegible:' || v_motivo;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_caso_elegible() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_caso_elegible BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'llamada_originada' AND NEW.caso_id IS NOT NULL)
  EXECUTE FUNCTION invoke.tg_evento_validar_caso_elegible();

-- ─────────────────────────── D2. Los rechazos ───────────────────────────
-- Una medición operativa, como `rechazo_por_tope` (0042): nunca hubo llamada ni hecho del caso. Muchos rechazos dicen
-- que los puestos tardan en enterarse de las liberaciones. La escribe quien atrapa el rechazo (lo del disparador se
-- deshace), en otra transacción o en un savepoint.
CREATE TABLE invoke.discado_rechazado (
  id              bigserial PRIMARY KEY,
  en              timestamptz NOT NULL DEFAULT clock_timestamp(),
  camino          text NOT NULL CHECK (camino IN ('llamar', 'disparo', 'pacer')),
  estudio_id      bigint REFERENCES invoke.estudio ON DELETE CASCADE,
  caso_id         bigint REFERENCES invoke.caso ON DELETE CASCADE,
  participante_id bigint REFERENCES invoke.participante,
  motivo          text NOT NULL CHECK (motivo IN ('cerrado', 'no_asignado', 'no_disponible'))
);
CREATE INDEX discado_rechazado_en_idx ON invoke.discado_rechazado (en);

CREATE FUNCTION invoke.registrar_discado_rechazado(p_camino text, p_estudio bigint, p_caso bigint,
                                                   p_participante bigint, p_motivo text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
  INSERT INTO invoke.discado_rechazado (camino, estudio_id, caso_id, participante_id, motivo)
  VALUES (p_camino, p_estudio, p_caso, p_participante, p_motivo)
$$;

-- La de la 0042 entera, con un rechazo más: si un caso del pool no es elegible (casi nunca: el pool ya pide
-- `disponible_desde <= ahora`), se deja el rechazo y se sigue con otro. El caso queda tomado por esta transacción
-- (el pool no lo saltea): si vuelve, la ráfaga termina.
CREATE OR REPLACE FUNCTION invoke.reservar_casos_pacer(p_estudio bigint, p_cantidad integer)
RETURNS TABLE (llamada_id uuid, caso_id bigint, telefono_id bigint, numero text, numero_normalizado text)
LANGUAGE plpgsql AS $$
DECLARE
  est        invoke.estudio;
  t          invoke.telefono;
  v_llam     uuid;
  v_pedido   record;
  v_hint     text;
  v_saltados bigint[] := '{}';
BEGIN
  SELECT * INTO est FROM invoke.estudio WHERE id = p_estudio FOR SHARE;
  IF est.estado <> 'activo' OR est.modo_discado NOT IN ('power', 'predictivo') OR p_cantidad <= 0 THEN
    RETURN;
  END IF;
  IF invoke.estudio_completo(p_estudio) THEN RETURN; END IF;
  FOR i IN 1..p_cantidad LOOP
    SELECT * INTO v_pedido FROM invoke.pedir_al_pool(p_estudio, clock_timestamp(), p_excluir_abandonadas => true,
                                                     p_pacer => true);
    EXIT WHEN v_pedido.caso_id IS NULL OR v_pedido.caso_id = ANY (v_saltados);
    t := invoke.telefono_a_discar(v_pedido.caso_id, true);
    CONTINUE WHEN t.id IS NULL;
    v_llam := gen_random_uuid();
    BEGIN
      INSERT INTO invoke.evento (tipo, estudio_id, caso_id, llamada_id, datos)
      VALUES ('llamada_originada', p_estudio, v_pedido.caso_id, v_llam,
              jsonb_build_object('telefono_id', t.id, 'numero', t.numero,
                                 'numero_normalizado', t.numero_normalizado, 'modo', est.modo_discado,
                                 'tipo', 'encuesta', 'grabar', true,
                                 'poblacion', CASE WHEN v_pedido.fresco THEN 'fresco' ELSE 'reintento' END,
                                 'sorteo', CASE WHEN v_pedido.sorteo_fresco THEN 'fresco' ELSE 'reintento' END));
    EXCEPTION
      WHEN configuration_limit_exceeded THEN
        PERFORM invoke.registrar_rechazo_por_tope('pacer', p_estudio, NULL);
        EXIT;
      WHEN object_not_in_prerequisite_state THEN
        GET STACKED DIAGNOSTICS v_hint = PG_EXCEPTION_HINT;
        IF v_hint NOT LIKE 'caso_no_elegible:%' THEN
          RAISE;
        END IF;
        PERFORM invoke.registrar_discado_rechazado('pacer', p_estudio, v_pedido.caso_id, NULL,
                                                   substr(v_hint, length('caso_no_elegible:') + 1));
        v_saltados := v_saltados || v_pedido.caso_id;
        CONTINUE;
    END;
    llamada_id := v_llam; caso_id := v_pedido.caso_id; telefono_id := t.id;
    numero := t.numero; numero_normalizado := t.numero_normalizado;
    RETURN NEXT;
  END LOOP;
END $$;
-- CREATE OR REPLACE la deja SECURITY INVOKER: se repone como en la 0022 y la 0042.
ALTER FUNCTION invoke.reservar_casos_pacer(bigint, integer) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ═════════════════════════════ E. Cuotas de entrevista: los Fuera de Cuota vuelven (R100.7) ═════════════════════════════

-- ─────────────────────────── E1. La 6 nombra las cuotas que lo sacaron ───────────────────────────
-- Desde C100 el puesto guarda en la disposición 6 Fuera de Cuota los ids de las cuotas llenas en que cayó
-- (`estacion.terminar_encuesta`, las que devuelve `cuotas.evaluar`): `datos.cuotas`. Solo la 6 los lleva, y tienen
-- que ser cuotas del estudio del caso. Corre después de `evento_validar` (por nombre), que ya completó el estudio.
CREATE FUNCTION invoke.tg_evento_validar_fuera_de_cuota() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_cuotas jsonb := NEW.datos -> 'cuotas';
BEGIN
  IF (NEW.datos ->> 'codigo')::int IS DISTINCT FROM 6 THEN
    RAISE EXCEPTION 'solo la disposición 6 Fuera de Cuota nombra las cuotas que sacaron al caso';
  END IF;
  IF jsonb_typeof(v_cuotas) IS DISTINCT FROM 'array' OR jsonb_array_length(v_cuotas) = 0
     OR EXISTS (SELECT 1 FROM jsonb_array_elements(v_cuotas) x
                WHERE jsonb_typeof(x) <> 'number' OR x::text !~ '^[0-9]+$'
                   OR NOT EXISTS (SELECT 1 FROM invoke.cuota q WHERE q.id = x::text::bigint AND q.estudio_id = NEW.estudio_id)) THEN
    RAISE EXCEPTION 'las cuotas de un Fuera de Cuota tienen que ser ids de cuotas del estudio del caso: %', v_cuotas;
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_evento_validar_fuera_de_cuota() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_fuera_de_cuota BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'disposicion_encuesta' AND NEW.datos ? 'cuotas')
  EXECUTE FUNCTION invoke.tg_evento_validar_fuera_de_cuota();

-- ─────────────────────────── E2. Cuáles siguen llenas y cuáles retienen a un caso ───────────────────────────
-- Las cuotas de entrevista de la foto que están llenas: activas, con objetivo, y con tantas logradas como su objetivo
-- (las logradas como en `cuota_avance`: casos cuya disposición de encuesta vigente es 3 y que cumplen la condición,
-- contadas ahora, sobre hechos). La foto es la de la corrida o la propuesta del aviso: así cuentan el objetivo, la
-- condición y el estado que se van a guardar. Cara (la condición por completa y por cuota): una vez por llamada al
-- núcleo, y solo si hay algún Fuera de Cuota. [{id, condicion, variables}], con el id como lo nombra la foto.
CREATE FUNCTION invoke.cuotas_llenas_cfg(p_estudio bigint, p_cfg jsonb) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  WITH q AS (
    SELECT x.key AS id, x.value AS v FROM jsonb_each(COALESCE(p_cfg -> 'cuotas', '{}')) x
    WHERE COALESCE((x.value ->> 'activa')::boolean, true) AND x.value ->> 'objetivo' IS NOT NULL
  ),
  comp AS MATERIALIZED (
    SELECT u.caso_id, invoke.caso_respuestas(u.caso_id) AS resp
    FROM (SELECT DISTINCT ON (e.caso_id) e.caso_id, (e.datos ->> 'codigo')::smallint AS codigo
          FROM invoke.evento e
          WHERE e.estudio_id = p_estudio AND e.tipo = 'disposicion_encuesta'
          ORDER BY e.caso_id, invoke.posicion_disp_enc(e.id, e.datos) DESC, e.id DESC) u
    WHERE u.codigo = 3 AND EXISTS (SELECT 1 FROM q)
  )
  SELECT COALESCE(jsonb_agg(jsonb_build_object('id', q.id, 'condicion', q.v -> 'condicion', 'variables', q.v -> 'variables')
                            ORDER BY q.id), '[]'::jsonb)
  FROM q
  WHERE (SELECT count(*) FROM comp WHERE invoke.caso_cumple(q.v -> 'condicion', comp.caso_id, comp.resp))
        >= (q.v ->> 'objetivo')::int
$$;

-- Las cuotas que retienen a un Fuera de Cuota (vacío: se puede reabrir; NULL: no se reabre nunca por recálculo): de
-- las llenas, las que lo sacaron y en las que sigue cayendo. Solo se reabre una 6 atribuible a cuotas de entrevista
-- (R100.7: «por esa cuota»): la que nombra sus cuotas (desde C100, la 6 automática del puesto) o la 6 automática de
-- antes de C100 (origen `sistema`, sin cuotas), cuyas cuotas se deducen por sus respuestas: las de la foto en que
-- caen (`cuotas_que_lo_sacaron`), y si no cae en ninguna no es atribuible. La 6 con que termina una regla de flujo
-- del cuestionario, la que carga a mano el encuestador y la corrección de C60 (origen `reclasificacion`) no nombran
-- cuotas: el recálculo no las toca (DI-241). «Cae» como en `evaluar_cuotas`: con las respuestas vigentes sin nulos y
-- todas las variables de la condición respondidas (sin el strip, una condición negada da verdadero con una respuesta
-- nula). Solo retienen las de entrevista (las de pool no están en la foto: se controlan en cada entrega). Devuelve
-- los ids como los nombra la foto.
CREATE FUNCTION invoke.cuotas_que_retienen(p_caso bigint, p_llenas jsonb, p_cfg jsonb) RETURNS text[]
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_disp jsonb;
  v_resp jsonb;
  v_ids  text[];
BEGIN
  SELECT e.datos INTO v_disp FROM invoke.evento e
  WHERE e.caso_id = p_caso AND e.tipo = 'disposicion_encuesta'
  ORDER BY invoke.posicion_disp_enc(e.id, e.datos) DESC, e.id DESC LIMIT 1;
  IF NOT COALESCE(v_disp ? 'cuotas', false)
     AND (v_disp ->> 'origen' IS DISTINCT FROM 'sistema' OR cardinality(invoke.cuotas_que_lo_sacaron(p_caso, p_cfg)) = 0) THEN
    RETURN NULL;
  END IF;
  IF COALESCE(jsonb_array_length(p_llenas), 0) = 0 THEN
    RETURN '{}';
  END IF;
  v_resp := jsonb_strip_nulls(invoke.caso_respuestas(p_caso));
  SELECT COALESCE(array_agg(l ->> 'id' ORDER BY l ->> 'id'), '{}') INTO v_ids
  FROM jsonb_array_elements(p_llenas) l
  WHERE (NOT COALESCE(v_disp ? 'cuotas', false)
         OR EXISTS (SELECT 1 FROM jsonb_array_elements_text(v_disp -> 'cuotas') x WHERE x = l ->> 'id'))
    AND v_resp ?& ARRAY(SELECT jsonb_array_elements_text(l -> 'variables'))
    AND invoke.caso_cumple(l -> 'condicion', p_caso, v_resp);
  RETURN v_ids;
END $$;

-- Las cuotas que sacaron a un Fuera de Cuota, para su `caso_recalculado`: las que nombra la 6; antes de C100, las
-- cuotas de entrevista de la foto en que caen sus respuestas (llenas o no).
CREATE FUNCTION invoke.cuotas_que_lo_sacaron(p_caso bigint, p_cfg jsonb) RETURNS bigint[]
LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_disp jsonb;
  v_resp jsonb;
BEGIN
  SELECT e.datos INTO v_disp FROM invoke.evento e
  WHERE e.caso_id = p_caso AND e.tipo = 'disposicion_encuesta'
  ORDER BY invoke.posicion_disp_enc(e.id, e.datos) DESC, e.id DESC LIMIT 1;
  IF v_disp ? 'cuotas' THEN
    RETURN ARRAY(SELECT x::bigint FROM jsonb_array_elements_text(v_disp -> 'cuotas') x ORDER BY 1);
  END IF;
  v_resp := jsonb_strip_nulls(invoke.caso_respuestas(p_caso));
  RETURN ARRAY(SELECT q.key::bigint FROM jsonb_each(COALESCE(p_cfg -> 'cuotas', '{}')) q
               WHERE q.key ~ '^[0-9]+$'
                 AND v_resp ?& ARRAY(SELECT jsonb_array_elements_text(q.value -> 'variables'))
                 AND invoke.caso_cumple(q.value -> 'condicion', p_caso, v_resp)
               ORDER BY 1);
END $$;

-- ─────────────────────────── E3. La entrevista empieza de cero ───────────────────────────
-- DI-241. Al reabrir un Fuera de Cuota, cada respuesta vigente no nula queda tapada por un nulo (la respuesta es
-- inmutable: se agrega, como el descarte de C52 y C101) con su `respuesta_descartada` (regla `reapertura`, origen
-- `recalculo`), aunque el cuestionario diga «conservar»: la próxima entrevista no precarga nada, las respuestas viejas
-- no cuentan para cuotas, flujos ni la exportación de vigentes, y quedan en el historial del caso. La llama la tanda,
-- en la transacción del `caso_recalculado`. Devuelve cuántas descartó.
CREATE FUNCTION invoke.descartar_para_reabrir(p_caso bigint, p_recalculo bigint, p_autor text) RETURNS integer
LANGUAGE plpgsql AS $$
DECLARE
  v record;
  n integer := 0;
BEGIN
  FOR v IN SELECT r.variable, r.valor, r.cuestionario_id FROM invoke.respuesta_vigente r
           WHERE r.caso_id = p_caso AND r.valor IS NOT NULL AND r.valor <> 'null'::jsonb ORDER BY r.variable LOOP
    INSERT INTO invoke.respuesta (caso_id, cuestionario_id, variable, valor)
    VALUES (p_caso, v.cuestionario_id, v.variable, NULL);
    INSERT INTO invoke.evento (tipo, caso_id, autor, datos)
    VALUES ('respuesta_descartada', p_caso, p_autor, jsonb_build_object(
      'variable', v.variable, 'valor_anterior', v.valor, 'regla', 'reapertura', 'origen', 'recalculo',
      'recalculo', p_recalculo));
    n := n + 1;
  END LOOP;
  RETURN n;
END $$;

-- ─────────────────────────── E4. Bajaron las logradas ───────────────────────────
-- R100.7: una cuota también se desocupa cuando baja su cantidad de logradas: una completa que deja de serlo (una
-- corrección de C60, un estado extendido o un cierre de la supervisión). Cuando la disposición de encuesta vigente de
-- un caso pasa de 3 a otra, en un estudio que tiene cuotas de entrevista activas y algún Fuera de Cuota, se anota un
-- recálculo forzado (motivo `logradas`): se confirma como los de configuración (sección C) y es el que reabre. No se
-- mira si la cuota estaba llena: sale más caro que un recálculo de más, y gana el último. El caso que se corrige no
-- cuenta como Fuera de Cuota (una completa corregida a 6 no se reabre: DI-241). Cubre cualquier camino,
-- también sin Python. Quien lo pidió es el autor de la disposición (si la transacción no había anotado ya otro).
CREATE FUNCTION invoke.tg_evento_logradas_recalculo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_previa record;
  v_habia  boolean;
BEGIN
  IF (NEW.datos ->> 'codigo')::int IS NOT DISTINCT FROM 3 THEN
    RETURN NULL;
  END IF;
  SELECT (e.datos ->> 'codigo')::int AS codigo, invoke.posicion_disp_enc(e.id, e.datos) AS pos INTO v_previa
  FROM invoke.evento e
  WHERE e.caso_id = NEW.caso_id AND e.tipo = 'disposicion_encuesta' AND e.id <> NEW.id
  ORDER BY invoke.posicion_disp_enc(e.id, e.datos) DESC, e.id DESC LIMIT 1;
  IF NOT FOUND OR v_previa.codigo <> 3 OR invoke.posicion_disp_enc(NEW.id, NEW.datos) < v_previa.pos THEN
    RETURN NULL;
  END IF;
  IF (SELECT estado FROM invoke.estudio WHERE id = NEW.estudio_id) = 'cerrado'
     OR NOT EXISTS (SELECT 1 FROM invoke.cuota q WHERE q.estudio_id = NEW.estudio_id AND q.activa AND q.momento = 'entrevista')
     OR NOT EXISTS (SELECT 1 FROM invoke.caso_estado ce
                    WHERE ce.estudio_id = NEW.estudio_id AND ce.estado = 'cerrado' AND ce.caso_id <> NEW.caso_id
                      AND ce.motivo_cierre = 'disposicion_final' AND ce.ultima_disp_enc = 6) THEN
    RETURN NULL;
  END IF;
  v_habia := EXISTS (SELECT 1 FROM invoke.recalculo
                     WHERE estudio_id = NEW.estudio_id AND xid = pg_current_xact_id() AND estado = 'anotado');
  PERFORM invoke.anotar_recalculo(NEW.estudio_id, 'logradas', true);
  IF NOT v_habia AND COALESCE(btrim(NEW.autor), '') <> '' THEN
    UPDATE invoke.recalculo SET pedido_por = NEW.autor
    WHERE estudio_id = NEW.estudio_id AND xid = pg_current_xact_id() AND estado = 'anotado';
  END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_logradas_recalculo() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_logradas_recalculo AFTER INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'disposicion_encuesta' AND NEW.caso_id IS NOT NULL)
  EXECUTE FUNCTION invoke.tg_evento_logradas_recalculo();

-- ═════════════════════════════ F. Accesos (también en db/accesos_esperados.txt) ═════════════════════════════
-- `evento_franja_previa` es de solo lectura para todos (la escribe esta migración); la leen los reportes que corren
-- con los permisos de quien los llama (tablero_calcular).
GRANT SELECT ON invoke.evento_franja_previa TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.franja_del_evento(bigint, jsonb) TO invoke_app, invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.config_recalculo(bigint) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.franja_en(jsonb, timestamptz) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.proximo_intento_cfg(jsonb, timestamptz, text, text, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.recuento_por_franja(bigint, jsonb, bigint) TO invoke_app;
-- La cola la lee la aplicación (el estado del recálculo) y la escriben solo las funciones del recálculo (SECURITY
-- DEFINER). `totales_recalculo`, `texto_no_corresponde`, `_iniciar_recalculo` y `_terminar_recalculo` son internas.
GRANT SELECT ON invoke.recalculo TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.diferencias_config(jsonb, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.recalculo_objetivos(bigint, jsonb, timestamptz, bigint[], jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.consecuencias_recalculo(bigint, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.pedir_recalculo(bigint, text, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.recalcular_tanda(bigint, integer) TO invoke_app;
-- C: la confirmación, la propuesta del aviso y lo que usa el trabajo. `anotar_recalculo` es interna (la llaman los
-- disparadores, que corren como el dueño).
GRANT EXECUTE ON FUNCTION invoke.armar_config(jsonb, jsonb, jsonb, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.confirmar_recalculos() TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.config_propuesta(bigint, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.aviso_recalculo(bigint, jsonb) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.tomar_recalculo() TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.fallar_recalculo(bigint, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.reintentar_recalculo(bigint, text) TO invoke_app;
-- D: los rechazos los lee la aplicación y los deja `registrar_discado_rechazado`; el puesto pregunta con
-- `caso_no_discable`. La regla y el texto son internos (los usan el disparador y el núcleo, que corren como el dueño).
GRANT SELECT ON invoke.discado_rechazado TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.registrar_discado_rechazado(text, bigint, bigint, bigint, text) TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.caso_no_discable(bigint, bigint) TO invoke_app;

-- ═════════════════════════════ G. Hechos: tres tipos nuevos (último, NOT VALID) ═════════════════════════════
-- La lista de 0047 más recalculo_iniciado, caso_recalculado y recalculo_terminado (R100.1 y R100.4). NOT VALID y al
-- final, como en la 0046 y la 0047: no recorre el log con las escrituras frenadas; el VALIDATE va aparte en la guía.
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
  'recalculo_iniciado', 'caso_recalculado', 'recalculo_terminado')) NOT VALID;
