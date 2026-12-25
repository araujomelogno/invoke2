-- C93: suplentes (specs/INVOKE 2 — C91 a C99 editor, exportación, suplentes e inactividad.md, «C93 — Suplentes»).
--
-- Lo que ya estaba (0003/0004) sigue siendo el modo uno a uno: una ranura (`sustituto`) con su cadena
-- ordenada (`grupo_sustituto`). Lo que cambia y lo que se agrega:
--
-- * El emparejamiento con la reserva es por estudio + ranura (R93.4): `elegir_suplente` y el índice
--   `caso_ranura_idx`. La ranura del titular es `COALESCE(sustituto, identificador)`: la guía de suplentes
--   trae en `sustituto` el identificador del titular (R93.5). Entre casos de guías titulares sigue siendo
--   guía + ranura, como antes de la 0044 (`tg_caso_nace`, la cadena de la misma guía): R93.4 da por hecho
--   que «comparten estudio» alcanza, pero un estudio de antes con varias guías titulares numera las
--   ranuras en cada guía, y por estudio entraría el suplente de otra guía. Así lo de antes sigue igual
--   (criterio 16) y la reserva, que es la única guía aparte que pide R93.4, empareja por estudio.
-- * Un caso de una guía de suplentes (`guia.de_suplentes`, 0043) nace inactivo, en cualquier modo: es la
--   reserva. Solo entra por un relevo.
-- * La carga valida al titular en uno a uno (R93.6): `caso_suplente_valido`, que rechaza también al suplente
--   que no podría entrar nunca. El motivo vuelve a la fila rechazada por el except de muestra.cargar_guia.
-- * El relevo deja de ser una escritura de la proyección sin hecho (`activar_siguiente_sustituto`, que
--   queda con cuerpo vacío para que las cuatro llamadas viejas de aplicar_evento_caso pasen solas) y pasa
--   a ser un hecho, `suplente_activado` (R93.11), que escribe el disparador `evento_suplente` y proyecta
--   `evento_aplicar_suplente`. El hecho lleva el caso caído en `caso_id` y el que entra en
--   `datos.entrante`, null si no hubo candidato (R93.12: el pedido no cubierto también es un hecho).
-- * El relevo se evalúa cuando el caso queda cerrado, con la disposición que lo dejó así: la de encuesta
--   que cierra, la de teléfono final, o la reintentable con la que se agotaron los intentos (así entran
--   «intentos de no contacto excedidos» y «fuera de servicio», que no son disposiciones que cierran por sí
--   mismas). Hasta la 0043 la 8 «Desconectado» levantaba al suplente con el titular todavía en la cola.
-- * Las condiciones se eligen por estudio (R93.10): `estudio_condicion_suplente` anula `activa_sustituto`
--   del diccionario; `condiciones_suplente` es la única fuente, para la pantalla y para el disparador.
-- * El modo queda fijo con la primera llamada (R93.2, el precedente de R67.4).
-- * Sin índices nuevos sobre invoke.evento: la unicidad del hecho (un relevo por caído, una entrada por
--   suplente) la controla `evento_validar_suplente`, con los locks que ya se toman. Los dos índices nuevos
--   son sobre invoke.caso.
-- * `clasificar_casos` no cambia (regla 12): la reserva sin usar se cuenta igual que hasta ahora en el marco;
--   el tablero la muestra aparte.

-- Los candados, como en la 0043: todos al principio, evento primero (SHARE ROW EXCLUSIVE, por los tres
-- CREATE TRIGGER: frena las escrituras de la sala, no las lecturas), y nunca se espera uno teniendo otro;
-- caso (los índices y su disparador), estudio (la FK de estudio_condicion_suplente y su disparador) y guia
-- se piden con NOWAIT y, si alguno está tomado, se suelta todo y se vuelve a probar. Cinco segundos en
-- total; si no, falla entera y se vuelve a correr. Una vez tomados, las escrituras de la sala esperan lo que
-- tardan los dos índices nuevos de caso (parciales; medio segundo cada 500 mil casos, medido) más el resto,
-- que es instantáneo. El índice viejo de guía + ranura se conserva (lo usan los titulares de antes, ver
-- elegir_suplente) y no hay DROP INDEX: caso nunca queda en ACCESS EXCLUSIVE.
SET LOCAL lock_timeout = '5s';
DO $$
DECLARE
  v_limite timestamptz := clock_timestamp() + interval '5 seconds';
BEGIN
  LOOP
    BEGIN
      PERFORM set_config('lock_timeout',
        GREATEST(1, ceil(EXTRACT(epoch FROM v_limite - clock_timestamp()) * 1000))::bigint || 'ms', true);
      LOCK TABLE invoke.evento IN SHARE ROW EXCLUSIVE MODE;
      LOCK TABLE invoke.caso, invoke.estudio, invoke.guia IN SHARE ROW EXCLUSIVE MODE NOWAIT;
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

-- ─────────────────────────── índices: estudio + ranura (R93.4) ───────────────────────────

-- La ranura de una guía de suplentes se busca por estudio (caso_sustituto_idx, de 0003, sigue por guía).
CREATE INDEX caso_ranura_idx ON invoke.caso (estudio_id, sustituto, grupo_sustituto) WHERE sustituto IS NOT NULL;
-- Para validar la ranura en la carga y emparejar por el identificador del titular.
CREATE INDEX caso_identificador_idx ON invoke.caso (estudio_id, identificador) WHERE identificador IS NOT NULL;

-- ─────────────────────────── la anulación por estudio (R93.10) ───────────────────────────

CREATE TABLE invoke.estudio_condicion_suplente (
  estudio_id bigint NOT NULL REFERENCES invoke.estudio ON DELETE CASCADE,
  tabla      text NOT NULL CHECK (tabla IN ('telefono', 'encuesta')),
  codigo     smallint NOT NULL,
  levanta    boolean NOT NULL,
  PRIMARY KEY (estudio_id, tabla, codigo)
);

-- Una fila por disposición que deja el caso cerrado, de la versión del diccionario del estudio: encuesta
-- con efecto «cerrar», teléfono final, y teléfono reintentable (cuenta cuando con ella se agotan los
-- intentos). `vale` es lo que rige: la anulación del estudio o, sin anulación, el diccionario.
CREATE FUNCTION invoke.condiciones_suplente(p_estudio bigint)
RETURNS TABLE (tabla text, codigo smallint, etiqueta text, cuando text, diccionario boolean, anulacion boolean, vale boolean)
LANGUAGE sql STABLE AS $$
  SELECT 'encuesta'::text, d.codigo, d.etiqueta, 'cierra'::text, d.activa_sustituto, a.levanta,
         COALESCE(a.levanta, d.activa_sustituto)
  FROM invoke.estudio e
  JOIN invoke.disposicion_encuesta d ON d.version_diccionario = e.version_diccionario
  LEFT JOIN invoke.estudio_condicion_suplente a ON a.estudio_id = e.id AND a.tabla = 'encuesta' AND a.codigo = d.codigo
  WHERE e.id = p_estudio AND d.efecto_caso = 'cerrar' AND NOT d.es_estado_interno
  UNION ALL
  SELECT 'telefono'::text, d.codigo, d.etiqueta,
         CASE d.estado WHEN 'final' THEN 'cierra' ELSE 'al_agotar_intentos' END,
         d.activa_sustituto, a.levanta, COALESCE(a.levanta, d.activa_sustituto)
  FROM invoke.estudio e
  JOIN invoke.disposicion_telefono d ON d.version_diccionario = e.version_diccionario
  LEFT JOIN invoke.estudio_condicion_suplente a ON a.estudio_id = e.id AND a.tabla = 'telefono' AND a.codigo = d.codigo
  WHERE e.id = p_estudio AND d.estado IN ('final', 'reintentable') AND NOT d.es_estado_interno
  ORDER BY 1, 2
$$;

-- Solo se anula una disposición que cierra (la pantalla y la API mandan las de condiciones_suplente).
CREATE FUNCTION invoke.tg_condicion_suplente_valida() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM invoke.condiciones_suplente(NEW.estudio_id) c
                 WHERE c.tabla = NEW.tabla AND c.codigo = NEW.codigo) THEN
    RAISE EXCEPTION 'la disposición % de % no cierra el caso en el diccionario del estudio: no levanta suplente',
      NEW.codigo, NEW.tabla USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER condicion_suplente_valida BEFORE INSERT OR UPDATE ON invoke.estudio_condicion_suplente
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_condicion_suplente_valida();

-- ─────────────────────────── el nacimiento ───────────────────────────

-- La reserva nace inactiva. Un titular con ranura, como antes de la 0044, dentro de su guía: activo solo el
-- grupo menor de su ranura en la guía; al llegar un grupo menor se desactivan los mayores sin intentos,
-- salvo el que ya entró por un relevo (que es un hecho y no se deshace). Por guía y no por estudio: un
-- estudio de antes con varias guías titulares numera las ranuras en cada guía (1..N, cada una con su
-- cadena), y por estudio una guía nueva le desactivaría a otra un suplente que ya había entrado.
CREATE OR REPLACE FUNCTION invoke.tg_caso_nace() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_activo boolean := true;
BEGIN
  IF (SELECT de_suplentes FROM invoke.guia WHERE id = NEW.guia_id) THEN
    v_activo := false;
  ELSIF NEW.sustituto IS NOT NULL THEN
    v_activo := NOT EXISTS (
      SELECT 1 FROM invoke.caso c
      WHERE c.guia_id = NEW.guia_id AND c.sustituto = NEW.sustituto
        AND c.grupo_sustituto < NEW.grupo_sustituto AND c.id <> NEW.id);
    IF v_activo THEN
      UPDATE invoke.caso_estado ce SET activo = false
      FROM invoke.caso c
      WHERE ce.caso_id = c.id AND c.guia_id = NEW.guia_id AND c.sustituto = NEW.sustituto
        AND c.grupo_sustituto > NEW.grupo_sustituto AND ce.intentos = 0
        AND NOT EXISTS (SELECT 1 FROM invoke.evento x
                        WHERE x.estudio_id = NEW.estudio_id AND x.tipo = 'suplente_activado'
                          AND (x.datos ->> 'entrante')::bigint = c.id);
    END IF;
  END IF;
  INSERT INTO invoke.caso_estado (caso_id, estudio_id, guia_id, activo)
  VALUES (NEW.id, NEW.estudio_id, NEW.guia_id, v_activo);
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_caso_nace() SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R93.6: en uno a uno, cada suplente de la reserva trae la ranura de un titular que existe, y la carga
-- rechaza, con el motivo, el que no podría entrar nunca. Un titular es un caso de una guía titular del
-- mismo estudio con esa ranura (`sustituto`), o con ese identificador si no tiene ranura propia. La
-- cadena de la ranura son sus titulares y los suplentes de la reserva que ya la nombran. Se rechaza:
--   * la ranura de ningún titular, o de más de uno por identificador, o de titulares de más de una guía
--     (un estudio de antes que numera las ranuras por guía): no se sabe a quién reemplaza;
--   * un orden que no supera al de los que ya están en campo o cerrados en la cadena (elegir_suplente
--     solo toma un orden mayor que el del caído), o que repite el de otro de la cadena (el segundo con
--     ese orden no entraría nunca);
--   * una cadena sin nadie en campo: el titular ya cerró (sin pedir reemplazo, porque todavía no había
--     reserva, o con su relevo ya resuelto) y no queda ninguno activo que pueda caerse.
CREATE FUNCTION invoke.tg_caso_suplente_valido() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_ranura integer;
  v_guias  integer;
  v_ident  integer;
  v_pasado integer;
  v_vivos  integer;
BEGIN
  IF NOT (SELECT de_suplentes FROM invoke.guia WHERE id = NEW.guia_id)
     OR (SELECT modo_suplentes FROM invoke.estudio WHERE id = NEW.estudio_id) <> 'uno_a_uno' THEN
    RETURN NEW;
  END IF;
  IF NEW.sustituto IS NULL THEN
    RAISE EXCEPTION 'un suplente uno a uno necesita la ranura del titular (sustituto) y su orden (grupo_sustituto)'
      USING ERRCODE = 'check_violation';
  END IF;
  SELECT count(*), count(DISTINCT c.guia_id) INTO v_ranura, v_guias
  FROM invoke.caso c JOIN invoke.guia g ON g.id = c.guia_id AND NOT g.de_suplentes
  WHERE c.estudio_id = NEW.estudio_id AND c.sustituto = NEW.sustituto;
  SELECT count(*) INTO v_ident FROM invoke.caso c JOIN invoke.guia g ON g.id = c.guia_id AND NOT g.de_suplentes
  WHERE c.estudio_id = NEW.estudio_id AND c.identificador = NEW.sustituto AND c.sustituto IS NULL;
  IF v_ranura = 0 AND v_ident = 0 THEN
    RAISE EXCEPTION 'la ranura «%» no corresponde a ningún titular del estudio', NEW.sustituto
      USING ERRCODE = 'check_violation';
  END IF;
  IF v_ident > 1 OR (v_ident > 0 AND v_ranura > 0) THEN
    RAISE EXCEPTION 'la ranura «%» corresponde a % titulares del estudio: el identificador tiene que ser único',
      NEW.sustituto, v_ident + LEAST(v_ranura, 1) USING ERRCODE = 'check_violation';
  END IF;
  IF v_guias > 1 THEN
    RAISE EXCEPTION 'la ranura «%» está en % guías titulares del estudio: no se sabe a qué titular reemplaza',
      NEW.sustituto, v_guias USING ERRCODE = 'check_violation';
  END IF;
  -- La cadena: los titulares de la ranura y la reserva que ya la nombra.
  WITH cadena AS (
    SELECT c.grupo_sustituto AS grupo, ce.activo, ce.estado
    FROM invoke.caso c JOIN invoke.guia g ON g.id = c.guia_id JOIN invoke.caso_estado ce ON ce.caso_id = c.id
    WHERE c.estudio_id = NEW.estudio_id
      AND (c.sustituto = NEW.sustituto OR (c.identificador = NEW.sustituto AND c.sustituto IS NULL AND NOT g.de_suplentes))
  )
  SELECT max(grupo) FILTER (WHERE activo OR estado = 'cerrado'),
         count(*) FILTER (WHERE activo AND estado <> 'cerrado')
  INTO v_pasado, v_vivos FROM cadena;
  IF NEW.grupo_sustituto <= v_pasado THEN
    RAISE EXCEPTION 'el orden % no sirve en la ranura «%»: tiene que ser mayor que %, el del titular o del último suplente que entró; si no, no entraría nunca',
      NEW.grupo_sustituto, NEW.sustituto, v_pasado USING ERRCODE = 'check_violation';
  END IF;
  IF EXISTS (SELECT 1 FROM invoke.caso c
             WHERE c.estudio_id = NEW.estudio_id AND c.sustituto = NEW.sustituto
               AND c.grupo_sustituto = NEW.grupo_sustituto) THEN
    RAISE EXCEPTION 'la ranura «%» ya tiene un caso con orden %: con el mismo orden, el segundo no entraría nunca',
      NEW.sustituto, NEW.grupo_sustituto USING ERRCODE = 'check_violation';
  END IF;
  IF v_vivos = 0 THEN
    RAISE EXCEPTION 'el titular de la ranura «%» ya cerró y no queda nadie de su cadena en campo: el suplente no entraría nunca',
      NEW.sustituto USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_caso_suplente_valido() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER caso_suplente_valido BEFORE INSERT ON invoke.caso
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_caso_suplente_valido();

-- R93.3: la marca va al cargar. Cambiarla con casos convertiría muestra en reserva (o al revés).
CREATE FUNCTION invoke.tg_guia_suplentes_fija() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM invoke.caso WHERE guia_id = NEW.id) THEN
    RAISE EXCEPTION 'una guía con casos no cambia de titular a suplentes ni al revés: se marca al cargarla'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guia_suplentes_fija BEFORE UPDATE OF de_suplentes ON invoke.guia
  FOR EACH ROW WHEN (NEW.de_suplentes IS DISTINCT FROM OLD.de_suplentes)
  EXECUTE FUNCTION invoke.tg_guia_suplentes_fija();

-- ─────────────────────────── el modo queda fijo (R93.2) ───────────────────────────

CREATE FUNCTION invoke.tg_estudio_modo_suplentes_fijo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_primera timestamptz := invoke.estudio_primera_llamada(NEW.id);
BEGIN
  IF v_primera IS NOT NULL THEN
    RAISE EXCEPTION 'El modo de suplentes de este estudio ya no se puede cambiar: quedó fijo con la primera llamada (%). Cambiarlo dejaría parte de la muestra reemplazada con un criterio y parte con otro.',
      to_char(v_primera AT TIME ZONE NEW.zona_horaria, 'DD/MM/YYYY HH24:MI')
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
ALTER FUNCTION invoke.tg_estudio_modo_suplentes_fijo() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER estudio_modo_suplentes_fijo BEFORE UPDATE OF modo_suplentes ON invoke.estudio
  FOR EACH ROW WHEN (NEW.modo_suplentes IS DISTINCT FROM OLD.modo_suplentes)
  EXECUTE FUNCTION invoke.tg_estudio_modo_suplentes_fijo();

-- ─────────────────────────── el relevo ───────────────────────────

-- El relevo viejo escribía la proyección sin dejar hecho. Lo reemplaza evento_suplente; el cuerpo vacío
-- hace que las llamadas de aplicar_evento_caso (0004 y 0031) pasen sin hacer nada, también al reconstruir.
CREATE OR REPLACE FUNCTION invoke.activar_siguiente_sustituto(p_caso bigint) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  -- Desde la 0044 el relevo lo decide invoke.tg_evento_suplente y queda como hecho (suplente_activado).
  RETURN;
END $$;

-- Quién entra cuando cae `p_caido`, según el modo del estudio. Los candidatos se toman con FOR UPDATE: dos
-- caídas simultáneas no eligen el mismo suplente. Sin SKIP LOCKED: la segunda espera a la primera; si la
-- primera confirma, la recomprobación (READ COMMITTED) descarta al que ya quedó activo y sigue con el
-- próximo, y si se deshace lo toma. Con SKIP LOCKED la segunda escribía un «no cubierto» (un hecho, para
-- siempre) aunque la primera se deshiciera. No arma ciclos: el caído ya está tomado (evento_validar) y la
-- reserva solo la toman los relevos, siempre después de su caído.
--   uno a uno  la ranura del caído (su `sustituto` o, si no tiene, su identificador), el grupo siguiente
--              al suyo que no esté activo ni cerrado (R93.5): de la reserva del estudio (estudio + ranura,
--              R93.4) o, como antes de la 0044, de la misma guía (la cadena de un titular con ranura propia).
--              Entre guías titulares no se empareja: un estudio de antes con varias guías numera las
--              ranuras en cada una (test_c93_ranuras_repetidas_entre_guias).
--   libre      un caso sin usar de una guía de suplentes activa, por orden_aleatorio (R93.9).
--   cuota      lo mismo, pero el primero que cae en las mismas celdas que el caído en todas las cuotas
--              activas que se resuelven con la guía (momento 'pool': área y propiedades, R93.7 y R93.8).
--              Las cuotas por pregunta no participan; sin cuotas de pool elige como el libre (como_libre).
CREATE FUNCTION invoke.elegir_suplente(p_caido bigint)
RETURNS TABLE (entrante bigint, modo text, como_libre boolean, ranura text)
LANGUAGE plpgsql AS $$
DECLARE
  c       invoke.caso;
  v_firma boolean[];
BEGIN
  SELECT * INTO c FROM invoke.caso WHERE id = p_caido;
  SELECT e.modo_suplentes INTO modo FROM invoke.estudio e WHERE e.id = c.estudio_id;
  como_libre := false;
  IF modo = 'uno_a_uno' THEN
    ranura := COALESCE(c.sustituto, c.identificador);
    SELECT s.id INTO entrante
    FROM invoke.caso s JOIN invoke.guia g ON g.id = s.guia_id JOIN invoke.caso_estado se ON se.caso_id = s.id
    WHERE s.estudio_id = c.estudio_id AND s.sustituto = ranura
      AND (g.de_suplentes OR (c.sustituto IS NOT NULL AND s.guia_id = c.guia_id))
      AND s.grupo_sustituto > COALESCE(c.grupo_sustituto, -2147483648) AND s.id <> c.id
      AND NOT se.activo AND se.estado <> 'cerrado'
    ORDER BY s.grupo_sustituto, s.id
    LIMIT 1 FOR UPDATE OF se;
    RETURN NEXT;
    RETURN;
  END IF;
  IF modo = 'cuota' THEN
    SELECT array_agg(invoke.caso_cumple(q.condicion, c.id) ORDER BY q.id) INTO v_firma
    FROM invoke.cuota q WHERE q.estudio_id = c.estudio_id AND q.activa AND q.momento = 'pool';
    como_libre := v_firma IS NULL;
  END IF;
  SELECT s.id INTO entrante
  FROM invoke.caso s
  JOIN invoke.guia g ON g.id = s.guia_id AND g.de_suplentes AND g.activa
  JOIN invoke.caso_estado se ON se.caso_id = s.id
  WHERE s.estudio_id = c.estudio_id AND s.id <> c.id
    AND NOT se.activo AND se.estado = 'pendiente' AND se.intentos = 0
    AND (v_firma IS NULL OR v_firma = (
      SELECT array_agg(invoke.caso_cumple(q.condicion, s.id) ORDER BY q.id)
      FROM invoke.cuota q WHERE q.estudio_id = c.estudio_id AND q.activa AND q.momento = 'pool'))
  ORDER BY s.orden_aleatorio, s.id
  LIMIT 1 FOR UPDATE OF se;
  RETURN NEXT;
END $$;

-- Después de aplicar una disposición (corre por nombre después de evento_aplicar, evento_reclasificar y
-- evento_reserva_consecuencias): si el caso quedó cerrado con una disposición que levanta suplente en este
-- estudio, y el caso no pidió ya su reemplazo, se escribe el hecho. Una disposición vigente es la que la
-- proyección acaba de tomar (una corrección de un intento viejo no cambia el caso y no levanta nada).
CREATE FUNCTION invoke.tg_evento_suplente() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  ce      invoke.caso_estado;
  c       invoke.caso;
  est     invoke.estudio;
  v_tabla text := CASE NEW.tipo WHEN 'disposicion_telefono' THEN 'telefono' ELSE 'encuesta' END;
  v_cod   smallint := (NEW.datos ->> 'codigo')::smallint;
  cond    record;
  el      record;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = NEW.caso_id;
  IF ce.estado IS DISTINCT FROM 'cerrado' THEN RETURN NULL; END IF;
  IF v_tabla = 'encuesta' AND ce.ultima_disp_enc IS DISTINCT FROM v_cod THEN RETURN NULL; END IF;
  IF v_tabla = 'telefono' AND ce.ultima_disp_tel IS DISTINCT FROM v_cod THEN RETURN NULL; END IF;
  SELECT * INTO est FROM invoke.estudio WHERE id = ce.estudio_id;
  IF NOT est.sustitutos_habilitados THEN RETURN NULL; END IF;
  SELECT * INTO cond FROM invoke.condiciones_suplente(est.id) x WHERE x.tabla = v_tabla AND x.codigo = v_cod;
  IF NOT FOUND OR NOT cond.vale THEN RETURN NULL; END IF;
  IF EXISTS (SELECT 1 FROM invoke.evento x WHERE x.caso_id = NEW.caso_id AND x.tipo = 'suplente_activado') THEN
    RETURN NULL;   -- un caso reabierto que vuelve a caer no pide otro reemplazo
  END IF;
  SELECT * INTO c FROM invoke.caso WHERE id = NEW.caso_id;
  -- En uno a uno, un caso sin ranura propia y que ninguna ranura de la reserva nombra no tiene suplente
  -- previsto: no es un pedido (los estudios de antes no llenan el registro de reemplazos sin cubrir). Si la
  -- reserva llega después de que cayó, la carga la rechaza (tg_caso_suplente_valido).
  IF est.modo_suplentes = 'uno_a_uno' AND c.sustituto IS NULL
     AND (c.identificador IS NULL OR NOT EXISTS (
           SELECT 1 FROM invoke.caso s JOIN invoke.guia g ON g.id = s.guia_id AND g.de_suplentes
           WHERE s.estudio_id = c.estudio_id AND s.sustituto = c.identificador)) THEN
    RETURN NULL;
  END IF;
  SELECT * INTO el FROM invoke.elegir_suplente(NEW.caso_id);
  INSERT INTO invoke.evento (tipo, ocurrido_en, estudio_id, caso_id, autor, datos)
  VALUES ('suplente_activado', NEW.ocurrido_en, est.id, NEW.caso_id, 'sistema', jsonb_build_object(
    'caso_caido', NEW.caso_id, 'entrante', el.entrante, 'modo', el.modo, 'como_libre', el.como_libre,
    'ranura', el.ranura, 'motivo_cierre', ce.motivo_cierre, 'evento', NEW.id,
    'disparo', jsonb_build_object('tabla', v_tabla, 'codigo', v_cod,
                                  'segun', CASE WHEN cond.anulacion IS NULL THEN 'diccionario' ELSE 'estudio' END)));
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_suplente() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_suplente AFTER INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.caso_id IS NOT NULL AND NEW.tipo IN ('disposicion_telefono', 'disposicion_encuesta'))
  EXECUTE FUNCTION invoke.tg_evento_suplente();

-- El hecho solo lo escribe la base, uno por caído, y un suplente entra una sola vez. Sin índices únicos
-- sobre invoke.evento (armarlos recorrería la tabla con las escrituras frenadas): evento_validar ya tomó
-- el caso caído FOR UPDATE, y el entrante lo tomó elegir_suplente.
CREATE FUNCTION invoke.tg_evento_validar_suplente() RETURNS trigger LANGUAGE plpgsql AS $$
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
  IF pg_trigger_depth() < 2 OR NEW.autor IS DISTINCT FROM 'sistema' THEN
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
ALTER FUNCTION invoke.tg_evento_validar_suplente() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_validar_suplente BEFORE INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'suplente_activado')
  EXECUTE FUNCTION invoke.tg_evento_validar_suplente();

-- La proyección del hecho: el que entra queda activo (ADR-002: la escribe el disparador de eventos).
CREATE FUNCTION invoke.tg_evento_aplicar_suplente() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.datos ->> 'entrante' IS NOT NULL THEN
    UPDATE invoke.caso_estado SET activo = true WHERE caso_id = (NEW.datos ->> 'entrante')::bigint;
  END IF;
  RETURN NULL;
END $$;
ALTER FUNCTION invoke.tg_evento_aplicar_suplente() SECURITY DEFINER SET search_path = invoke, pg_temp;
CREATE TRIGGER evento_aplicar_suplente AFTER INSERT ON invoke.evento
  FOR EACH ROW WHEN (NEW.tipo = 'suplente_activado')
  EXECUTE FUNCTION invoke.tg_evento_aplicar_suplente();

-- La reconstrucción (0023) toma `activo` de los hechos cuando los hay: el que entró por un relevo está
-- activo; la reserva que no entró, inactiva. Lo demás (la ranura de los titulares de antes) se conserva.
CREATE OR REPLACE FUNCTION invoke.reconstruir_caso_estado(p_caso bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  e invoke.evento;
  c invoke.caso;
  v_activo boolean;
BEGIN
  SELECT * INTO c FROM invoke.caso WHERE id = p_caso;
  SELECT activo INTO v_activo FROM invoke.caso_estado WHERE caso_id = p_caso;
  v_activo := CASE
    WHEN EXISTS (SELECT 1 FROM invoke.evento x WHERE x.estudio_id = c.estudio_id AND x.tipo = 'suplente_activado'
                   AND (x.datos ->> 'entrante')::bigint = p_caso) THEN true
    WHEN (SELECT de_suplentes FROM invoke.guia WHERE id = c.guia_id) THEN false
    ELSE COALESCE(v_activo, true) END;
  DELETE FROM invoke.caso_estado WHERE caso_id = p_caso;
  INSERT INTO invoke.caso_estado (caso_id, estudio_id, guia_id, activo)
  VALUES (c.id, c.estudio_id, c.guia_id, v_activo);
  FOR e IN SELECT * FROM invoke.evento WHERE caso_id = p_caso AND tipo IN (
      'caso_asignado', 'caso_liberado', 'llamada_originada', 'llamada_conectada', 'llamada_descartada',
      'disposicion_telefono', 'disposicion_encuesta', 'reclasificacion_amd', 'reserva_liberada',
      'caso_reservado') ORDER BY id LOOP
    PERFORM invoke.aplicar_evento_caso(e);
  END LOOP;
END $$;
ALTER FUNCTION invoke.reconstruir_caso_estado(bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- ─────────────────────────── accesos (también en db/accesos_esperados.txt) ───────────────────────────

-- La aplicación edita la anulación (Administración) y lee las condiciones. elegir_suplente y los
-- disparadores corren como el dueño del esquema: no llevan GRANT.
GRANT SELECT, INSERT, UPDATE, DELETE ON invoke.estudio_condicion_suplente TO invoke_app;
GRANT SELECT ON invoke.estudio_condicion_suplente TO invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.condiciones_suplente(bigint) TO invoke_app;
