-- 0033 — C64 de specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md:
-- el estudio declara qué tipos de número puede discar.
--
-- El candado ya estaba (0021): un número se disca solo si es de algún tipo del catálogo, y los del
-- catálogo eran todos nacionales. Esta migración agrega la llave, por estudio:
--
--   * R64.1: `invoke.tipo_numero` sigue siendo el catálogo de telefonía, común a todos. Encima, la
--     tabla `invoke.estudio_tipo_numero` dice qué tipos disca cada estudio. Un estudio nuevo arranca
--     con los tipos marcados `predeterminado` (los cinco nacionales de hoy); los que ya existen
--     quedan con todos los tipos de hoy, así nada que ya se discaba deja de discarse.
--   * R64.2: la restricción vive donde se arma la cadena de discado (`invoke.cadena_de_discado`, ahora
--     con el estudio) y la hace cumplir el disparador de `llamada_originada`: pacer, disparo
--     automático, Llamar, teclado y llamada administrativa pasan por el mismo código. El pool no
--     reparte un caso cuyo único teléfono es de un tipo que el estudio no disca.
--   * R64.3 y R64.4: `invoke.telefono_cargable(n, estudio)` y `invoke.clasificar_numero` distinguen
--     «no es un teléfono válido» de «es de un tipo que este estudio no disca».
--   * R64.5: los internacionales son tipos del catálogo con su patrón y su plantilla. Se carga un
--     tipo por código de país, de todos los países (P-C64a, ver docs/decisiones.md), apagados en
--     todos los estudios.
--   * R64.6: cada cambio del permiso queda en `invoke.estudio_tipo_numero_cambio`, con quién y cuándo.
--     Lo escribe solo el disparador.
--   * R64.7: la lista de números que nunca se discan se mira antes que el tipo, como en la 0021.
--
-- No toca el comando `originar`: lleva la cadena que quedó en el evento, así que services/ari no cambia.

-- ─────────────────────────── el catálogo ───────────────────────────
-- predeterminado: un estudio nuevo lo disca sin que nadie lo habilite. internacional: la pantalla
-- advierte el costo antes de habilitarlo (sin inventar una cifra: depende del destino).
ALTER TABLE invoke.tipo_numero
  ADD COLUMN predeterminado boolean NOT NULL DEFAULT false,
  ADD COLUMN internacional  boolean NOT NULL DEFAULT false;
-- Los cinco de hoy son los predeterminados. El UPDATE no cambia nada que el historial deba contar
-- como decisión de alguien: queda con el autor de la migración.
SELECT set_config('invoke.autor', 'migracion_0033', true);
UPDATE invoke.tipo_numero SET predeterminado = true;

-- ─────────────────────────── el permiso por estudio ───────────────────────────

CREATE TABLE invoke.estudio_tipo_numero (
  estudio_id     bigint NOT NULL REFERENCES invoke.estudio ON DELETE CASCADE,
  tipo           text   NOT NULL REFERENCES invoke.tipo_numero (clave) ON UPDATE CASCADE ON DELETE CASCADE,
  habilitado_por text   NOT NULL,
  habilitado_en  timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (estudio_id, tipo)
);

-- R64.6: el historial. Un hecho: lo escribe el disparador, la aplicación solo lo lee.
CREATE TABLE invoke.estudio_tipo_numero_cambio (
  id         bigserial PRIMARY KEY,
  estudio_id bigint NOT NULL REFERENCES invoke.estudio ON DELETE CASCADE,
  tipo       text   NOT NULL,
  accion     text   NOT NULL CHECK (accion IN ('habilita', 'deshabilita')),
  autor      text   NOT NULL,
  en         timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX estudio_tipo_numero_cambio_idx ON invoke.estudio_tipo_numero_cambio (estudio_id, id);

CREATE FUNCTION invoke.tg_estudio_tipo_numero_reglas() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'un permiso de tipo de número no se edita: se deshabilita y se vuelve a habilitar';
  END IF;
  IF TG_OP = 'DELETE' THEN
    -- Al borrar el estudio (ON DELETE CASCADE) no hay una decisión de nadie que registrar.
    IF EXISTS (SELECT 1 FROM invoke.estudio WHERE id = OLD.estudio_id) THEN
      PERFORM invoke.autor_catalogo();
    END IF;
    RETURN OLD;
  END IF;
  NEW.habilitado_por := invoke.autor_catalogo();
  NEW.habilitado_en := clock_timestamp();
  RETURN NEW;
END $$;
CREATE TRIGGER estudio_tipo_numero_reglas BEFORE INSERT OR UPDATE OR DELETE ON invoke.estudio_tipo_numero
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_estudio_tipo_numero_reglas();

-- SECURITY DEFINER porque la aplicación no escribe el historial. Si el estudio se está borrando
-- (ON DELETE CASCADE) no queda nada que historiar: su historial se va con él.
CREATE FUNCTION invoke.tg_estudio_tipo_numero_historial() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
DECLARE
  v_estudio bigint := CASE TG_OP WHEN 'DELETE' THEN OLD.estudio_id ELSE NEW.estudio_id END;
  v_tipo    text   := CASE TG_OP WHEN 'DELETE' THEN OLD.tipo ELSE NEW.tipo END;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM invoke.estudio WHERE id = v_estudio) THEN
    RETURN NULL;
  END IF;
  INSERT INTO invoke.estudio_tipo_numero_cambio (estudio_id, tipo, accion, autor)
  VALUES (v_estudio, v_tipo, CASE TG_OP WHEN 'DELETE' THEN 'deshabilita' ELSE 'habilita' END,
          invoke.autor_catalogo());
  RETURN NULL;
END $$;
CREATE TRIGGER estudio_tipo_numero_historial AFTER INSERT OR DELETE ON invoke.estudio_tipo_numero
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_estudio_tipo_numero_historial();

-- Un estudio nuevo arranca con los predeterminados. Lo hace el sistema, no una persona: el autor es
-- el del alta si la aplicación lo dio, y si no «sistema». SECURITY DEFINER: la aplicación crea
-- estudios pero no escribe permisos de telefonía por su cuenta en ese momento.
CREATE FUNCTION invoke.tg_estudio_tipos_predeterminados() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = invoke, pg_temp AS $$
DECLARE
  v_antes text := current_setting('invoke.autor', true);
BEGIN
  IF nullif(btrim(v_antes), '') IS NULL THEN
    PERFORM set_config('invoke.autor', 'sistema', true);
  END IF;
  INSERT INTO invoke.estudio_tipo_numero (estudio_id, tipo, habilitado_por)
  SELECT NEW.id, clave, 'sistema' FROM invoke.tipo_numero WHERE predeterminado;
  -- El autor no se le queda pegado al resto de la transacción.
  PERFORM set_config('invoke.autor', COALESCE(v_antes, ''), true);
  RETURN NEW;
END $$;
CREATE TRIGGER estudio_tipos_predeterminados AFTER INSERT ON invoke.estudio
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_estudio_tipos_predeterminados();

-- Los estudios que ya existen discan lo mismo que discaban: todos los tipos de hoy.
INSERT INTO invoke.estudio_tipo_numero (estudio_id, tipo, habilitado_por)
SELECT e.id, t.clave, 'migracion_0033' FROM invoke.estudio e CROSS JOIN invoke.tipo_numero t;

-- ─────────────────────────── los destinos internacionales (R64.5, P-C64a) ───────────────────────────
-- Un tipo por código de país (E.164), para que cualquier país se pueda habilitar en un estudio sin
-- escribir un patrón: el administrador lo marca en Parámetros. Ninguno es predeterminado (ningún
-- estudio disca al exterior sin que un administrador lo habilite) y el pacer no los disca (como
-- cualquier tipo nuevo, P2 de C17). Salen hacia el tronco en E.164: +código y número.
--
-- El patrón es el código y el largo nacional posible según libphonenumber de Google; la lista la
-- escribe scripts/generar_destinos.py, que dice de dónde sale cada cosa. Un tipo por código, no por
-- país, porque los patrones no se pueden solapar y varios países comparten código (+1, +7, +44).
-- Se normaliza como cualquier número: «+54 11 …» y «0054 11 …» quedan 5411…
--
-- Quedan afuera Uruguay (+598, son los tipos nacionales) y los códigos que no son de un país
-- (satelitales, +800, redes globales). Un número del exterior tiene nueve dígitos o más contando el
-- código: los uruguayos normalizados tienen ocho o menos, así que uno uruguayo mal escrito no se lee
-- como de otro país. Los largos nacionales que no llegan se sacan del patrón (abajo, cuáles).
--
-- Si el catálogo ya tiene un tipo (cargado a mano) que se solapa con un destino, o con la misma
-- clave, ese destino no se carga y se avisa: el tipo que ya estaba no se toca.
-- Generado con scripts/generar_destinos.py (phonenumbers 9.0.45).
--   Santa Elena y Tristán de Acuña (+290): con el código, sus números tienen ocho dígitos o menos; no se carga.
--   Islas Malvinas (+500): con el código, sus números tienen ocho dígitos o menos; no se carga.
--   Islas Cook (+682): con el código, sus números tienen ocho dígitos o menos; no se carga.
--   Alemania (+49): sin los largos nacionales 4, 5, 6 (con el código, no llegan a nueve dígitos).
--   Alemania (+49): sin los largos nacionales 14, 15 (pasan los quince dígitos de E.164).
--   Australia, Islas Cocos y Isla de Navidad (+61): sin los largos nacionales 5, 6 (con el código, no llegan a nueve dígitos).
--   Austria (+43): sin los largos nacionales 4, 5, 6 (con el código, no llegan a nueve dígitos).
--   Corea del Sur (+82): sin los largos nacionales 5, 6 (con el código, no llegan a nueve dígitos).
--   Corea del Sur (+82): sin los largos nacionales 14 (pasan los quince dígitos de E.164).
--   Cuba (+53): sin los largos nacionales 6 (con el código, no llegan a nueve dígitos).
--   Emiratos Árabes Unidos (+971): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Eslovenia (+386): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Estados Unidos, Canadá y 23 más (+1): sin los largos nacionales 7 (con el código, no llegan a nueve dígitos).
--   Filipinas (+63): sin los largos nacionales 6 (con el código, no llegan a nueve dígitos).
--   Finlandia y Islas Aland (+358): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Indonesia (+62): sin los largos nacionales 14, 15, 16, 17 (pasan los quince dígitos de E.164).
--   Irán (+98): sin los largos nacionales 4, 5, 6 (con el código, no llegan a nueve dígitos).
--   Isla de la Ascensión (+247): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Islas Salomón (+677): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Italia y Ciudad del Vaticano (+39): sin los largos nacionales 6 (con el código, no llegan a nueve dígitos).
--   Japón (+81): sin los largos nacionales 14, 15, 16, 17 (pasan los quince dígitos de E.164).
--   Kiribati (+686): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Luxemburgo (+352): sin los largos nacionales 4, 5 (con el código, no llegan a nueve dígitos).
--   Myanmar (Birmania) (+95): sin los largos nacionales 6 (con el código, no llegan a nueve dígitos).
--   Nigeria (+234): sin los largos nacionales 13, 14 (pasan los quince dígitos de E.164).
--   Niue (+683): sin los largos nacionales 4 (con el código, no llegan a nueve dígitos).
--   Noruega y Svalbard y Jan Mayen (+47): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Nueva Zelanda (+64): sin los largos nacionales 5, 6 (con el código, no llegan a nueve dígitos).
--   Nueva Zelanda (+64): sin los largos nacionales 14 (pasan los quince dígitos de E.164).
--   Países Bajos (+31): sin los largos nacionales 5, 6 (con el código, no llegan a nueve dígitos).
--   Polonia (+48): sin los largos nacionales 6 (con el código, no llegan a nueve dígitos).
--   RAE de Hong Kong (China) (+852): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Rumanía (+40): sin los largos nacionales 6 (con el código, no llegan a nueve dígitos).
--   Samoa (+685): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Sudáfrica (+27): sin los largos nacionales 5, 6 (con el código, no llegan a nueve dígitos).
--   Suecia (+46): sin los largos nacionales 6 (con el código, no llegan a nueve dígitos).
--   Tokelau (+690): sin los largos nacionales 4, 5 (con el código, no llegan a nueve dígitos).
--   Tonga (+676): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Tuvalu (+688): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
--   Vanuatu (+678): sin los largos nacionales 5 (con el código, no llegan a nueve dígitos).
DO $$
DECLARE
  d record;
  v_omitidos text[] := '{}';
BEGIN
  FOR d IN SELECT * FROM
    (VALUES
    ('int_af', 'Afganistán (+93)', '^93[0-9]{9}$', '+93 23 456 7890', 1),
    ('int_al', 'Albania (+355)', '^355[0-9]{6,9}$', '+355 22 345 678', 2),
    ('int_de', 'Alemania (+49)', '^49[0-9]{7,13}$', '+49 30 123456', 3),
    ('int_ad', 'Andorra (+376)', '^376[0-9]{6,9}$', '+376 712 345', 4),
    ('int_ao', 'Angola (+244)', '^244[0-9]{9}$', '+244 222 123 456', 5),
    ('int_sa', 'Arabia Saudí (+966)', '^966[0-9]{9,10}$', '+966 11 234 5678', 6),
    ('int_dz', 'Argelia (+213)', '^213[0-9]{8,9}$', '+213 12 34 56 78', 7),
    ('int_ar', 'Argentina (+54)', '^54[0-9]{10,11}$', '+54 11 2345-6789', 8),
    ('int_am', 'Armenia (+374)', '^374[0-9]{8}$', '+374 10 123456', 9),
    ('int_aw', 'Aruba (+297)', '^297[0-9]{7}$', '+297 521 2345', 10),
    ('int_au', 'Australia, Islas Cocos y Isla de Navidad (+61)', '^61[0-9]{7,12}$', '+61 2 1234 5678', 11),
    ('int_at', 'Austria (+43)', '^43[0-9]{7,13}$', '+43 1 234567890', 12),
    ('int_az', 'Azerbaiyán (+994)', '^994[0-9]{9}$', '+994 12 312 34 56', 13),
    ('int_bd', 'Bangladés (+880)', '^880[0-9]{6,10}$', '+880 2-7111234', 14),
    ('int_bh', 'Baréin (+973)', '^973[0-9]{8}$', '+973 1700 1234', 15),
    ('int_be', 'Bélgica (+32)', '^32[0-9]{8,9}$', '+32 12 34 56 78', 16),
    ('int_bz', 'Belice (+501)', '^501[0-9]{7,11}$', '+501 222-1234', 17),
    ('int_bj', 'Benín (+229)', '^229[0-9]{10}$', '+229 2345678923', 18),
    ('int_by', 'Bielorrusia (+375)', '^375[0-9]{6,11}$', '+375 152 45-09-11', 19),
    ('int_bo', 'Bolivia (+591)', '^591[0-9]{8,9}$', '+591 2 2123456', 20),
    ('int_ba', 'Bosnia y Herzegovina (+387)', '^387[0-9]{8,9}$', '+387 30 212-345', 21),
    ('int_bw', 'Botsuana (+267)', '^267[0-9]{7,10}$', '+267 240 1234', 22),
    ('int_br', 'Brasil (+55)', '^55[0-9]{8,11}$', '+55 11 2345-6789', 23),
    ('int_bn', 'Brunéi (+673)', '^673[0-9]{7}$', '+673 234 5678', 24),
    ('int_bg', 'Bulgaria (+359)', '^359[0-9]{6,12}$', '+359 2 123 456', 25),
    ('int_bf', 'Burkina Faso (+226)', '^226[0-9]{8}$', '+226 20 49 12 34', 26),
    ('int_bi', 'Burundi (+257)', '^257[0-9]{8}$', '+257 22 20 12 34', 27),
    ('int_bt', 'Bután (+975)', '^975[0-9]{7,8}$', '+975 2 345 678', 28),
    ('int_cv', 'Cabo Verde (+238)', '^238[0-9]{7}$', '+238 221 12 34', 29),
    ('int_kh', 'Camboya (+855)', '^855[0-9]{8,10}$', '+855 23 756 789', 30),
    ('int_cm', 'Camerún (+237)', '^237[0-9]{8,9}$', '+237 2 22 12 34 56', 31),
    ('int_qa', 'Catar (+974)', '^974[0-9]{7,11}$', '+974 4412 3456', 32),
    ('int_td', 'Chad (+235)', '^235[0-9]{8}$', '+235 22 50 12 34', 33),
    ('int_cz', 'Chequia (+420)', '^420[0-9]{9,12}$', '+420 212 345 678', 34),
    ('int_cl', 'Chile (+56)', '^56[0-9]{9,11}$', '+56 600 123 456', 35),
    ('int_cn', 'China (+86)', '^86[0-9]{7,12}$', '+86 10 1234 5678', 36),
    ('int_cy', 'Chipre (+357)', '^357[0-9]{8}$', '+357 22 345678', 37),
    ('int_co', 'Colombia (+57)', '^57[0-9]{8,11}$', '+57 601 2345678', 38),
    ('int_km', 'Comoras (+269)', '^269[0-9]{7}$', '+269 771 23 45', 39),
    ('int_cg', 'Congo (+242)', '^242[0-9]{9}$', '+242 22 212 3456', 40),
    ('int_kp', 'Corea del Norte (+850)', '^850[0-9]{8,10}$', '+850 2 123 4567', 41),
    ('int_kr', 'Corea del Sur (+82)', '^82[0-9]{8,13}$', '+82 2-212-3456', 42),
    ('int_cr', 'Costa Rica (+506)', '^506[0-9]{8,10}$', '+506 2212 3456', 43),
    ('int_ci', 'Côte d’Ivoire (+225)', '^225[0-9]{10}$', '+225 21 23 4 56789', 44),
    ('int_hr', 'Croacia (+385)', '^385[0-9]{7,9}$', '+385 1 2345 678', 45),
    ('int_cu', 'Cuba (+53)', '^53[0-9]{7,10}$', '+53 7 1234567', 46),
    ('int_cw', 'Curazao y Caribe neerlandés (+599)', '^599[0-9]{7,8}$', '+599 9 435 1234', 47),
    ('int_dk', 'Dinamarca (+45)', '^45[0-9]{8}$', '+45 32 12 34 56', 48),
    ('int_ec', 'Ecuador (+593)', '^593[0-9]{8,11}$', '+593 2-212-3456', 49),
    ('int_eg', 'Egipto (+20)', '^20[0-9]{8,10}$', '+20 2 34567890', 50),
    ('int_sv', 'El Salvador (+503)', '^503[0-9]{7,11}$', '+503 2123 4567', 51),
    ('int_ae', 'Emiratos Árabes Unidos (+971)', '^971[0-9]{6,12}$', '+971 2 234 5678', 52),
    ('int_er', 'Eritrea (+291)', '^291[0-9]{7}$', '+291 8 370 362', 53),
    ('int_sk', 'Eslovaquia (+421)', '^421[0-9]{6,9}$', '+421 2 212 345 67', 54),
    ('int_si', 'Eslovenia (+386)', '^386[0-9]{6,8}$', '+386 1 234 56 78', 55),
    ('int_es', 'España (+34)', '^34[0-9]{9}$', '+34 810 12 34 56', 56),
    ('int_us', 'Estados Unidos, Canadá y 23 más (+1)', '^1[0-9]{10}$', '+1 201-555-0123', 57),
    ('int_ee', 'Estonia (+372)', '^372[0-9]{7,10}$', '+372 321 2345', 58),
    ('int_sz', 'Esuatini (+268)', '^268[0-9]{8,9}$', '+268 2217 1234', 59),
    ('int_et', 'Etiopía (+251)', '^251[0-9]{9}$', '+251 11 111 2345', 60),
    ('int_ph', 'Filipinas (+63)', '^63[0-9]{8,13}$', '+63 2 3234 5678', 61),
    ('int_fi', 'Finlandia y Islas Aland (+358)', '^358[0-9]{6,12}$', '+358 13 1234567', 62),
    ('int_fj', 'Fiyi (+679)', '^679[0-9]{7,11}$', '+679 321 2345', 63),
    ('int_fr', 'Francia (+33)', '^33[0-9]{9}$', '+33 1 23 45 67 89', 64),
    ('int_ga', 'Gabón (+241)', '^241[0-9]{7,8}$', '+241 01 44 12 34', 65),
    ('int_gm', 'Gambia (+220)', '^220[0-9]{7,9}$', '+220 566 1234', 66),
    ('int_ge', 'Georgia (+995)', '^995[0-9]{9}$', '+995 32 212 34 56', 67),
    ('int_gh', 'Ghana (+233)', '^233[0-9]{8,9}$', '+233 30 234 5678', 68),
    ('int_gi', 'Gibraltar (+350)', '^350[0-9]{8}$', '+350 200 12345', 69),
    ('int_gr', 'Grecia (+30)', '^30[0-9]{10,12}$', '+30 21 2345 6789', 70),
    ('int_gl', 'Groenlandia (+299)', '^299[0-9]{6}$', '+299 32 10 00', 71),
    ('int_gp', 'Guadalupe, San Bartolomé y San Martín (+590)', '^590[0-9]{9}$', '+590 590 20 12 34', 72),
    ('int_gt', 'Guatemala (+502)', '^502[0-9]{8,11}$', '+502 2245 6789', 73),
    ('int_gf', 'Guayana Francesa (+594)', '^594[0-9]{9}$', '+594 594 10 12 34', 74),
    ('int_gn', 'Guinea (+224)', '^224[0-9]{8,9}$', '+224 30 24 12 34', 75),
    ('int_gq', 'Guinea Ecuatorial (+240)', '^240[0-9]{9}$', '+240 333 091 234', 76),
    ('int_gw', 'Guinea-Bisáu (+245)', '^245[0-9]{7,9}$', '+245 443 201 234', 77),
    ('int_gy', 'Guyana (+592)', '^592[0-9]{7}$', '+592 220 1234', 78),
    ('int_ht', 'Haití (+509)', '^509[0-9]{8}$', '+509 22 45 3300', 79),
    ('int_hn', 'Honduras (+504)', '^504[0-9]{8,11}$', '+504 2212-3456', 80),
    ('int_hu', 'Hungría (+36)', '^36[0-9]{8,9}$', '+36 1 234 5678', 81),
    ('int_in', 'India (+91)', '^91[0-9]{8,13}$', '+91 74104 10123', 82),
    ('int_id', 'Indonesia (+62)', '^62[0-9]{7,13}$', '+62 21 8350123', 83),
    ('int_iq', 'Irak (+964)', '^964[0-9]{8,10}$', '+964 1 234 5678', 84),
    ('int_ir', 'Irán (+98)', '^98[0-9]{7,10}$', '+98 21 2345 6789', 85),
    ('int_ie', 'Irlanda (+353)', '^353[0-9]{7,10}$', '+353 22 12345', 86),
    ('int_ac', 'Isla de la Ascensión (+247)', '^247[0-9]{6}$', '+247 234567', 87),
    ('int_nf', 'Isla Norfolk (+672)', '^672[0-9]{6}$', '+672 10 6609', 88),
    ('int_is', 'Islandia (+354)', '^354[0-9]{7,9}$', '+354 410 1234', 89),
    ('int_fo', 'Islas Feroe (+298)', '^298[0-9]{6}$', '+298 20 12 34', 90),
    ('int_mh', 'Islas Marshall (+692)', '^692[0-9]{7}$', '+692 247-1234', 91),
    ('int_sb', 'Islas Salomón (+677)', '^677[0-9]{7}$', '+677 74 21234', 92),
    ('int_il', 'Israel (+972)', '^972[0-9]{7,12}$', '+972 2-123-4567', 93),
    ('int_it', 'Italia y Ciudad del Vaticano (+39)', '^39[0-9]{7,12}$', '+39 02 1234 5678', 94),
    ('int_jp', 'Japón (+81)', '^81[0-9]{8,13}$', '+81 3-1234-5678', 95),
    ('int_jo', 'Jordania (+962)', '^962[0-9]{8,9}$', '+962 6 200 1234', 96),
    ('int_ke', 'Kenia (+254)', '^254[0-9]{7,10}$', '+254 20 2012345', 97),
    ('int_kg', 'Kirguistán (+996)', '^996[0-9]{9,10}$', '+996 312 123 456', 98),
    ('int_ki', 'Kiribati (+686)', '^686[0-9]{8}$', '+686 72001234', 99),
    ('int_xk', 'Kosovo (+383)', '^383[0-9]{8,12}$', '+383 28 012 345', 100),
    ('int_kw', 'Kuwait (+965)', '^965[0-9]{7,8}$', '+965 2234 5678', 101),
    ('int_la', 'Laos (+856)', '^856[0-9]{8,10}$', '+856 21 212 862', 102),
    ('int_ls', 'Lesoto (+266)', '^266[0-9]{8}$', '+266 2212 3456', 103),
    ('int_lv', 'Letonia (+371)', '^371[0-9]{8}$', '+371 63 123 456', 104),
    ('int_lb', 'Líbano (+961)', '^961[0-9]{7,8}$', '+961 1 123 456', 105),
    ('int_lr', 'Liberia (+231)', '^231[0-9]{7,9}$', '+231 21 234 567', 106),
    ('int_ly', 'Libia (+218)', '^218[0-9]{9}$', '+218 21-2345678', 107),
    ('int_li', 'Liechtenstein (+423)', '^423[0-9]{7,9}$', '+423 234 56 78', 108),
    ('int_lt', 'Lituania (+370)', '^370[0-9]{8}$', '+370 312 34567', 109),
    ('int_lu', 'Luxemburgo (+352)', '^352[0-9]{6,11}$', '+352 27 12 34 56', 110),
    ('int_mk', 'Macedonia del Norte (+389)', '^389[0-9]{8}$', '+389 2 201 2345', 111),
    ('int_mg', 'Madagascar (+261)', '^261[0-9]{9}$', '+261 20 21 234 56', 112),
    ('int_my', 'Malasia (+60)', '^60[0-9]{8,10}$', '+60 3-2385 6789', 113),
    ('int_mw', 'Malaui (+265)', '^265[0-9]{7,9}$', '+265 1 234 567', 114),
    ('int_mv', 'Maldivas (+960)', '^960[0-9]{7,10}$', '+960 670-1234', 115),
    ('int_ml', 'Mali (+223)', '^223[0-9]{8}$', '+223 20 21 23 45', 116),
    ('int_mt', 'Malta (+356)', '^356[0-9]{8}$', '+356 2100 1234', 117),
    ('int_ma', 'Marruecos y Sáhara Occidental (+212)', '^212[0-9]{9}$', '+212 5 20 12 34 56', 118),
    ('int_mq', 'Martinica (+596)', '^596[0-9]{9}$', '+596 596 30 12 34', 119),
    ('int_mu', 'Mauricio (+230)', '^230[0-9]{7,10}$', '+230 5448 0123', 120),
    ('int_mr', 'Mauritania (+222)', '^222[0-9]{8}$', '+222 35 12 34 56', 121),
    ('int_mx', 'México (+52)', '^52[0-9]{10}$', '+52 200 123 4567', 122),
    ('int_fm', 'Micronesia (+691)', '^691[0-9]{7}$', '+691 320 1234', 123),
    ('int_md', 'Moldavia (+373)', '^373[0-9]{8}$', '+373 22 212 345', 124),
    ('int_mc', 'Mónaco (+377)', '^377[0-9]{8,9}$', '+377 99 12 34 56', 125),
    ('int_mn', 'Mongolia (+976)', '^976[0-9]{8,10}$', '+976 5312 3456', 126),
    ('int_me', 'Montenegro (+382)', '^382[0-9]{8,9}$', '+382 30 234 567', 127),
    ('int_mz', 'Mozambique (+258)', '^258[0-9]{8,9}$', '+258 21 123 456', 128),
    ('int_mm', 'Myanmar (Birmania) (+95)', '^95[0-9]{7,10}$', '+95 1 234 567', 129),
    ('int_na', 'Namibia (+264)', '^264[0-9]{8,9}$', '+264 61 221 234', 130),
    ('int_nr', 'Nauru (+674)', '^674[0-9]{7}$', '+674 444 1234', 131),
    ('int_np', 'Nepal (+977)', '^977[0-9]{8,11}$', '+977 1-4567890', 132),
    ('int_ni', 'Nicaragua (+505)', '^505[0-9]{8}$', '+505 2123 4567', 133),
    ('int_ne', 'Níger (+227)', '^227[0-9]{8}$', '+227 20 20 12 34', 134),
    ('int_ng', 'Nigeria (+234)', '^234[0-9]{10,12}$', '+234 2033 12 3456', 135),
    ('int_nu', 'Niue (+683)', '^683[0-9]{7}$', '+683 888 4012', 136),
    ('int_no', 'Noruega y Svalbard y Jan Mayen (+47)', '^47[0-9]{8}$', '+47 21 23 45 67', 137),
    ('int_nc', 'Nueva Caledonia (+687)', '^687[0-9]{6}$', '+687 20.12.34', 138),
    ('int_nz', 'Nueva Zelanda (+64)', '^64[0-9]{7,13}$', '+64 3 234 5678', 139),
    ('int_om', 'Omán (+968)', '^968[0-9]{7,9}$', '+968 23 123456', 140),
    ('int_nl', 'Países Bajos (+31)', '^31[0-9]{7,11}$', '+31 10 123 4567', 141),
    ('int_pk', 'Pakistán (+92)', '^92[0-9]{8,12}$', '+92 21 23456789', 142),
    ('int_pw', 'Palaos (+680)', '^680[0-9]{7}$', '+680 277 1234', 143),
    ('int_pa', 'Panamá (+507)', '^507[0-9]{7,11}$', '+507 200-1234', 144),
    ('int_pg', 'Papúa Nueva Guinea (+675)', '^675[0-9]{7,8}$', '+675 312 3456', 145),
    ('int_py', 'Paraguay (+595)', '^595[0-9]{6,11}$', '+595 21 234 5678', 146),
    ('int_pe', 'Perú (+51)', '^51[0-9]{8,9}$', '+51 1 1234567', 147),
    ('int_pf', 'Polinesia Francesa (+689)', '^689[0-9]{6,9}$', '+689 40 41 23 45', 148),
    ('int_pl', 'Polonia (+48)', '^48[0-9]{7,10}$', '+48 12 345 67 89', 149),
    ('int_pt', 'Portugal (+351)', '^351[0-9]{9}$', '+351 21 234 5678', 150),
    ('int_hk', 'RAE de Hong Kong (China) (+852)', '^852[0-9]{6,11}$', '+852 2123 4567', 151),
    ('int_mo', 'RAE de Macao (China) (+853)', '^853[0-9]{7,8}$', '+853 2821 2345', 152),
    ('int_gb', 'Reino Unido, Guernesey y 2 más (+44)', '^44[0-9]{7,10}$', '+44 121 234 5678', 153),
    ('int_cf', 'República Centroafricana (+236)', '^236[0-9]{8}$', '+236 21 61 23 45', 154),
    ('int_cd', 'República Democrática del Congo (+243)', '^243[0-9]{7,10}$', '+243 12 34567', 155),
    ('int_re', 'Reunión y Mayotte (+262)', '^262[0-9]{9}$', '+262 262 16 12 34', 156),
    ('int_rw', 'Ruanda (+250)', '^250[0-9]{8,9}$', '+250 250 123 456', 157),
    ('int_ro', 'Rumanía (+40)', '^40[0-9]{9}$', '+40 21 123 4567', 158),
    ('int_ru', 'Rusia y Kazajistán (+7)', '^7[0-9]{10,14}$', '+7 301 123-45-67', 159),
    ('int_ws', 'Samoa (+685)', '^685[0-9]{6,10}$', '+685 72 12345', 160),
    ('int_sm', 'San Marino (+378)', '^378[0-9]{8,10}$', '+378 0549 886377', 161),
    ('int_pm', 'San Pedro y Miquelón (+508)', '^508[0-9]{6,9}$', '+508 43 01 23', 162),
    ('int_st', 'Santo Tomé y Príncipe (+239)', '^239[0-9]{7}$', '+239 222 1234', 163),
    ('int_sn', 'Senegal (+221)', '^221[0-9]{9}$', '+221 30 101 23 45', 164),
    ('int_rs', 'Serbia (+381)', '^381[0-9]{6,12}$', '+381 10 234567', 165),
    ('int_sc', 'Seychelles (+248)', '^248[0-9]{7}$', '+248 4 217 123', 166),
    ('int_sl', 'Sierra Leona (+232)', '^232[0-9]{8}$', '+232 22 221234', 167),
    ('int_sg', 'Singapur (+65)', '^65[0-9]{8,11}$', '+65 6123 4567', 168),
    ('int_sy', 'Siria (+963)', '^963[0-9]{8,9}$', '+963 11 234 5678', 169),
    ('int_so', 'Somalia (+252)', '^252[0-9]{6,9}$', '+252 4 012345', 170),
    ('int_lk', 'Sri Lanka (+94)', '^94[0-9]{9}$', '+94 112 345 678', 171),
    ('int_za', 'Sudáfrica (+27)', '^27[0-9]{7,10}$', '+27 10 123 4567', 172),
    ('int_sd', 'Sudán (+249)', '^249[0-9]{9}$', '+249 15 312 3456', 173),
    ('int_ss', 'Sudán del Sur (+211)', '^211[0-9]{9}$', '+211 181 234 567', 174),
    ('int_se', 'Suecia (+46)', '^46[0-9]{7,12}$', '+46 8 12 34 56', 175),
    ('int_ch', 'Suiza (+41)', '^41[0-9]{9,12}$', '+41 21 234 56 78', 176),
    ('int_sr', 'Surinam (+597)', '^597[0-9]{6,7}$', '+597 211-234', 177),
    ('int_th', 'Tailandia (+66)', '^66[0-9]{8,13}$', '+66 2 123 4567', 178),
    ('int_tw', 'Taiwán (+886)', '^886[0-9]{7,11}$', '+886 2 2123 4567', 179),
    ('int_tz', 'Tanzania (+255)', '^255[0-9]{9}$', '+255 22 234 5678', 180),
    ('int_tj', 'Tayikistán (+992)', '^992[0-9]{9}$', '+992 372 12 3456', 181),
    ('int_io', 'Territorio Británico del Océano Índico (+246)', '^246[0-9]{7}$', '+246 370 9100', 182),
    ('int_ps', 'Territorios Palestinos (+970)', '^970[0-9]{8,10}$', '+970 2 223 4567', 183),
    ('int_tl', 'Timor-Leste (+670)', '^670[0-9]{7,8}$', '+670 211 2345', 184),
    ('int_tg', 'Togo (+228)', '^228[0-9]{8}$', '+228 22 21 23 45', 185),
    ('int_tk', 'Tokelau (+690)', '^690[0-9]{6,7}$', '+690 234567', 186),
    ('int_to', 'Tonga (+676)', '^676[0-9]{7}$', '+676 771 5123', 187),
    ('int_tn', 'Túnez (+216)', '^216[0-9]{8}$', '+216 30 010 123', 188),
    ('int_tm', 'Turkmenistán (+993)', '^993[0-9]{8}$', '+993 12 34-56-78', 189),
    ('int_tr', 'Turquía (+90)', '^90[0-9]{7,13}$', '+90 212 345 67 89', 190),
    ('int_tv', 'Tuvalu (+688)', '^688[0-9]{6,7}$', '+688 90 1234', 191),
    ('int_ua', 'Ucrania (+380)', '^380[0-9]{9,10}$', '+380 3112 34567', 192),
    ('int_ug', 'Uganda (+256)', '^256[0-9]{9}$', '+256 31 2345678', 193),
    ('int_uz', 'Uzbekistán (+998)', '^998[0-9]{9}$', '+998 66 905 01 23', 194),
    ('int_vu', 'Vanuatu (+678)', '^678[0-9]{7}$', '+678 591 2345', 195),
    ('int_ve', 'Venezuela (+58)', '^58[0-9]{10}$', '+58 212-1234567', 196),
    ('int_vn', 'Vietnam (+84)', '^84[0-9]{7,10}$', '+84 210 1234 567', 197),
    ('int_wf', 'Wallis y Futuna (+681)', '^681[0-9]{6,9}$', '+681 72 12 34', 198),
    ('int_ye', 'Yemen (+967)', '^967[0-9]{7,9}$', '+967 1 234 567', 199),
    ('int_dj', 'Yibuti (+253)', '^253[0-9]{8}$', '+253 21 36 00 03', 200),
    ('int_zm', 'Zambia (+260)', '^260[0-9]{9}$', '+260 211 234 567', 201),
    ('int_zw', 'Zimbabue (+263)', '^263[0-9]{7,10}$', '+263 20 2012345', 202)
    ) AS d(clave, nombre, patron, ejemplo, n)
    ORDER BY n
  LOOP
    IF EXISTS (SELECT 1 FROM invoke.tipo_numero t
               WHERE t.clave = d.clave OR invoke.patrones_se_solapan(d.patron, t.patron)) THEN
      v_omitidos := v_omitidos || d.nombre;
      CONTINUE;
    END IF;
    INSERT INTO invoke.tipo_numero (clave, nombre, patron, ejemplo, carga_en_guia, pacer, plantilla, orden,
                                    predeterminado, internacional)
    VALUES (d.clave, d.nombre, d.patron, d.ejemplo, true, false, 'PJSIP/+{numero}@trunk', 100 + d.n, false, true);
  END LOOP;
  IF cardinality(v_omitidos) > 0 THEN
    RAISE NOTICE '0033: % destino(s) no se cargaron porque el catálogo ya tiene un tipo que se solapa: %',
      cardinality(v_omitidos), array_to_string(v_omitidos, ', ');
  END IF;
END $$;

-- ─────────────────────────── qué disca un estudio ───────────────────────────

CREATE FUNCTION invoke.tipo_habilitado(p_estudio bigint, p_tipo text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT p_estudio IS NULL
      OR EXISTS (SELECT 1 FROM invoke.estudio_tipo_numero WHERE estudio_id = p_estudio AND tipo = p_tipo)
$$;

-- La cadena con la plantilla del tipo, y si el estudio lo disca. NULL si el número no se puede
-- discar en ningún estudio (sin tipo o prohibido). Sin estudio, como la de un argumento.
CREATE FUNCTION invoke.cadena_de_discado(numero_normalizado text, p_estudio bigint) RETURNS jsonb
LANGUAGE sql STABLE AS $$
  SELECT d || jsonb_build_object('nombre', t.nombre, 'habilitado', invoke.tipo_habilitado(p_estudio, t.clave))
  FROM invoke.cadena_de_discado(numero_normalizado) d
  JOIN invoke.tipo_numero t ON t.clave = d ->> 'tipo'
$$;


-- R64.2: toda llamada originada. Igual que en la 0021, con el estudio: el tipo tiene que estar
-- habilitado en el estudio de la llamada. Lo prohibido se mira primero (R64.7).
CREATE OR REPLACE FUNCTION invoke.tg_evento_validar_discado() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  n text := COALESCE(NEW.datos ->> 'numero_normalizado', invoke.normalizar_telefono(NEW.datos ->> 'numero'));
  d jsonb;
BEGIN
  IF n IS NULL OR n = '' THEN
    RETURN NEW;
  END IF;
  IF invoke.numero_es_prohibido(n) THEN
    RAISE EXCEPTION 'Este número no se puede discar: % está en la lista de números que nunca se discan', n;
  END IF;
  d := invoke.cadena_de_discado(n, NEW.estudio_id);
  IF d IS NULL THEN
    RAISE EXCEPTION 'el número % no es de ningún tipo que se pueda discar', n;
  END IF;
  IF NOT (d ->> 'habilitado')::boolean THEN
    RAISE EXCEPTION 'Este estudio no disca números de tipo «%» (%): un administrador lo habilita en los parámetros del estudio',
      d ->> 'nombre', n;
  END IF;
  IF NEW.participante_id IS NULL AND NOT (d ->> 'pacer')::boolean THEN
    RAISE EXCEPTION 'el discador automático no disca números de tipo «%» (%)', d ->> 'tipo', n;
  END IF;
  NEW.datos := NEW.datos || jsonb_build_object('numero_normalizado', n, 'tipo_numero', d ->> 'tipo',
                                               'cadena', d ->> 'cadena');
  RETURN NEW;
END $$;

-- El teléfono que se disca y si el caso tiene alguno: además, de un tipo que el estudio del
-- teléfono disca. Misma firma: el pool y el pacer no cambian.
CREATE OR REPLACE FUNCTION invoke.telefono_a_discar(p_caso bigint, p_pacer boolean DEFAULT false) RETURNS invoke.telefono
LANGUAGE sql STABLE AS $$
  SELECT t.*
  FROM invoke.telefono t
  JOIN invoke.tipo_numero tn ON tn.clave = invoke.telefono_discable(t.numero_normalizado)
  JOIN invoke.estudio_tipo_numero et ON et.estudio_id = t.estudio_id AND et.tipo = tn.clave
  WHERE t.caso_id = p_caso
    AND (NOT p_pacer OR tn.pacer)
    AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado)
  ORDER BY (SELECT count(*) FROM invoke.evento e
            WHERE e.caso_id = p_caso AND e.tipo = 'llamada_originada'
              AND (e.datos ->> 'telefono_id')::bigint = t.id), t.orden, t.id
  LIMIT 1
$$;

CREATE OR REPLACE FUNCTION invoke.caso_tiene_telefono(p_caso bigint, p_pacer boolean) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (
    SELECT 1 FROM invoke.telefono t
    JOIN invoke.tipo_numero tn ON t.numero_normalizado ~ tn.patron
    JOIN invoke.estudio_tipo_numero et ON et.estudio_id = t.estudio_id AND et.tipo = tn.clave
    WHERE t.caso_id = p_caso AND (NOT p_pacer OR tn.pacer)
      AND NOT EXISTS (SELECT 1 FROM invoke.lista_negra n WHERE n.numero_normalizado = t.numero_normalizado)
      AND NOT EXISTS (SELECT 1 FROM invoke.numero_prohibido x WHERE x.numero_normalizado = t.numero_normalizado))
$$;

-- Por qué un caso no se puede discar (0027), con la situación nueva: sus números tienen tipo, pero
-- ninguno que este estudio disque.
CREATE OR REPLACE FUNCTION invoke.por_que_no_discable(p_caso bigint) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM invoke.telefono t WHERE t.caso_id = p_caso) THEN 'sin_telefono'
    WHEN bool_and(EXISTS (SELECT 1 FROM invoke.lista_negra l WHERE l.numero_normalizado = t.numero_normalizado)) THEN 'lista_negra'
    WHEN bool_and(invoke.numero_es_prohibido(t.numero_normalizado)
                  OR EXISTS (SELECT 1 FROM invoke.lista_negra l WHERE l.numero_normalizado = t.numero_normalizado)) THEN 'prohibido'
    WHEN bool_or(invoke.telefono_discable(t.numero_normalizado) IS NOT NULL
                 AND NOT invoke.tipo_habilitado(t.estudio_id, invoke.telefono_discable(t.numero_normalizado))) THEN 'tipo_no_habilitado'
    ELSE 'sin_tipo' END
  FROM invoke.telefono t WHERE t.caso_id = p_caso
$$;

CREATE OR REPLACE FUNCTION invoke.liberar_no_discable(p_caso bigint, p_participante bigint) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE
  ce    invoke.caso_estado;
  v_por text;
  v_det text;
BEGIN
  SELECT * INTO ce FROM invoke.caso_estado WHERE caso_id = p_caso FOR UPDATE;
  IF NOT FOUND OR ce.asignado_a IS DISTINCT FROM p_participante OR ce.estado <> 'asignado' THEN
    RAISE EXCEPTION 'el caso % no está asignado a ese participante sin llamada', p_caso;
  END IF;
  IF (invoke.telefono_a_discar(p_caso)).id IS NOT NULL THEN
    RETURN NULL;
  END IF;
  v_por := invoke.por_que_no_discable(p_caso);
  v_det := CASE v_por
    WHEN 'sin_telefono' THEN 'el caso no tiene teléfonos'
    WHEN 'lista_negra'  THEN 'todos sus números pidieron no ser llamados'
    WHEN 'prohibido'    THEN 'sus números están en la lista de números que nunca se discan'
    WHEN 'tipo_no_habilitado' THEN 'sus números son de un tipo que este estudio no disca'
    ELSE 'ninguno de sus números es de un tipo que se pueda discar' END;
  IF ce.reservado_para = p_participante THEN
    INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
    VALUES ('reserva_liberada', ce.estudio_id, p_caso, p_participante, 'sistema',
            jsonb_build_object('motivo', 'telefono_no_discable'));
  END IF;
  INSERT INTO invoke.evento (tipo, estudio_id, caso_id, participante_id, autor, datos)
  VALUES ('caso_liberado', ce.estudio_id, p_caso, p_participante, 'sistema',
          jsonb_build_object('motivo', 'telefono_no_discable', 'automatica', true, 'por', v_por,
                             'detalle', 'Liberado por el sistema: ' || v_det));
  RETURN v_por;
END $$;
-- CREATE OR REPLACE vuelve a SECURITY INVOKER: se repone lo de la 0027 (escribe la proyección).
ALTER FUNCTION invoke.liberar_no_discable(bigint, bigint) SECURITY DEFINER SET search_path = invoke, pg_temp;

-- R64.4: antes de discar a mano. Igual que en la 0021, con una situación nueva entre «no es de
-- ningún tipo» y el resto: el tipo existe y este estudio no lo disca.
CREATE OR REPLACE FUNCTION invoke.clasificar_numero(p_estudio bigint, p_numero text, p_caso_actual bigint)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE
  v_norm  text := invoke.normalizar_telefono(p_numero);
  v_caso  bigint;
  v_tipo  text;
  est     invoke.estudio;
BEGIN
  IF v_norm <> '' AND invoke.numero_es_prohibido(v_norm) THEN
    RETURN jsonb_build_object('situacion', 'prohibido', 'numero_normalizado', v_norm);
  END IF;
  v_tipo := CASE WHEN v_norm <> '' THEN invoke.telefono_discable(v_norm) END;
  IF v_tipo IS NULL THEN
    RETURN jsonb_build_object('situacion', 'no_discable', 'numero_normalizado', v_norm);
  END IF;
  IF NOT invoke.tipo_habilitado(p_estudio, v_tipo) THEN
    RETURN jsonb_build_object('situacion', 'tipo_no_habilitado', 'numero_normalizado', v_norm, 'tipo', v_tipo,
                              'tipo_nombre', (SELECT nombre FROM invoke.tipo_numero WHERE clave = v_tipo));
  END IF;
  SELECT * INTO est FROM invoke.estudio WHERE id = p_estudio;
  IF EXISTS (SELECT 1 FROM invoke.lista_negra WHERE numero_normalizado = v_norm) THEN
    RETURN jsonb_build_object('situacion', 'lista_negra');
  END IF;
  IF p_caso_actual IS NOT NULL AND EXISTS (
       SELECT 1 FROM invoke.telefono WHERE caso_id = p_caso_actual AND numero_normalizado = v_norm) THEN
    RETURN jsonb_build_object('situacion', 'en_caso_actual', 'caso_id', p_caso_actual);
  END IF;
  SELECT caso_id INTO v_caso FROM invoke.telefono
  WHERE estudio_id = p_estudio AND numero_normalizado = v_norm ORDER BY caso_id LIMIT 1;
  IF v_caso IS NOT NULL THEN
    RETURN jsonb_build_object('situacion', 'en_otro_caso', 'caso_id', v_caso);
  END IF;
  RETURN jsonb_build_object(
    'situacion', 'desconocido', 'tipo', v_tipo,
    'puede_mismo_caso', p_caso_actual IS NOT NULL,
    'puede_derivado', est.fuera_marco_habilitado,
    'motivo_derivado', CASE WHEN NOT est.fuera_marco_habilitado
      THEN 'Este estudio no admite casos fuera de marco: su muestra es cerrada.' END);
END $$;

-- ─────────────────────────── la regla en palabras, por estudio ───────────────────────────
-- La de la 0021 con los tipos que el estudio disca; sin estudio, la de un estudio nuevo (los
-- predeterminados). Las formas de antes (sin estudio) pasan a ser las de un estudio nuevo: la versión
-- anterior de Functions, mientras dura el despliegue o si se vuelve atrás, sigue viendo y cargando
-- los tipos nacionales de siempre, y no los destinos internacionales que no conoce.
CREATE FUNCTION invoke.tipo_en_regla(p_estudio bigint, p_tipo text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN p_estudio IS NULL
              THEN COALESCE((SELECT predeterminado FROM invoke.tipo_numero WHERE clave = p_tipo), false)
              ELSE invoke.tipo_habilitado(p_estudio, p_tipo) END
$$;

-- R64.3: se carga en la guía de ese estudio: de un tipo que se carga, que el estudio disca, y no
-- prohibido. Sin estudio, como en un estudio nuevo.
CREATE FUNCTION invoke.telefono_cargable(numero_normalizado text, p_estudio bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT COALESCE((SELECT t.carga_en_guia AND invoke.tipo_en_regla(p_estudio, t.clave) FROM invoke.tipo_numero t
                   WHERE t.clave = invoke.telefono_discable(numero_normalizado)), false)
$$;

CREATE OR REPLACE FUNCTION invoke.telefono_cargable(numero_normalizado text) RETURNS boolean
LANGUAGE sql STABLE STRICT AS $$
  SELECT invoke.telefono_cargable(numero_normalizado, NULL::bigint)
$$;

CREATE FUNCTION invoke.regla_telefono(p_estudio bigint) RETURNS jsonb LANGUAGE sql STABLE AS $$
  WITH t AS (SELECT * FROM invoke.tipo_numero WHERE invoke.tipo_en_regla(p_estudio, clave))
  SELECT jsonb_build_object(
    'tipos', COALESCE((SELECT jsonb_agg(jsonb_build_object('clave', clave, 'nombre', nombre, 'ejemplo', ejemplo,
                                                           'normalizado', invoke.normalizar_telefono(ejemplo))
                                        || invoke.patron_descripcion(patron) ORDER BY orden, clave)
                       FROM t WHERE carga_en_guia), '[]'),
    'largos', COALESCE((SELECT jsonb_agg(DISTINCT l ORDER BY l) FROM t,
                          jsonb_array_elements(invoke.patron_descripcion(patron) -> 'largos') l
                        WHERE carga_en_guia), '[]'),
    'no_se_cargan', COALESCE((SELECT jsonb_agg(nombre ORDER BY orden, clave) FROM t
                              WHERE NOT carga_en_guia), '[]'),
    -- Los nacionales que no disca, por nombre; los del exterior son doscientos y se dicen juntos.
    'no_habilitados', COALESCE((SELECT jsonb_agg(nombre ORDER BY orden, clave) FROM invoke.tipo_numero x
                                WHERE NOT x.internacional AND NOT invoke.tipo_en_regla(p_estudio, x.clave)), '[]'),
    'exterior', jsonb_build_object(
      'habilitados', (SELECT count(*) FROM t WHERE internacional),
      'no_habilitados', (SELECT count(*) FROM invoke.tipo_numero x
                         WHERE x.internacional AND NOT invoke.tipo_en_regla(p_estudio, x.clave))),
    'primeros', COALESCE((SELECT jsonb_agg(DISTINCT left(x, 1) ORDER BY left(x, 1)) FROM t,
                            jsonb_array_elements_text(invoke.patron_descripcion(patron) -> 'prefijos') x
                          WHERE carga_en_guia), '[]'))
$$;

CREATE OR REPLACE FUNCTION invoke.regla_telefono() RETURNS jsonb LANGUAGE sql STABLE AS $$
  SELECT invoke.regla_telefono(NULL::bigint) - 'no_habilitados' - 'exterior'
$$;

CREATE FUNCTION invoke.ejemplos_telefono(p_estudio bigint)
RETURNS TABLE (numero text, normalizado text, tipo text, discable boolean, prohibido boolean)
LANGUAGE sql STABLE AS $$
  SELECT e.numero, e.normalizado, e.tipo, invoke.telefono_cargable(e.normalizado, p_estudio), e.prohibido
  FROM invoke.ejemplos_telefono() e
$$;

-- ─────────────────────────── accesos ───────────────────────────
-- El administrador habilita y deshabilita; el historial lo escribe el disparador.
GRANT SELECT, INSERT, DELETE ON invoke.estudio_tipo_numero TO invoke_app;
GRANT SELECT ON invoke.estudio_tipo_numero_cambio TO invoke_app;
GRANT EXECUTE ON FUNCTION invoke.tipo_habilitado(bigint, text), invoke.tipo_en_regla(bigint, text), invoke.cadena_de_discado(text, bigint),
  invoke.telefono_cargable(text, bigint), invoke.regla_telefono(bigint), invoke.ejemplos_telefono(bigint)
  TO invoke_app;
