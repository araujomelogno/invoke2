-- 0028: C34 a C53 de
-- specs/INVOKE 2 — C34 a C53 lo que le falta al editor de cuestionarios.md
--
--   * C36: el hecho `aviso_confirmado` (el encuestador vio un aviso y siguió: la pantalla, la validación,
--     su mensaje y las respuestas que lo dispararon).
--   * C52: el hecho `respuesta_descartada` (al aceptar una completa, cada respuesta de una pantalla que
--     quedó fuera del recorrido se reemplaza por un nulo en `invoke.respuesta` y queda este hecho con
--     el valor anterior). Descartar no borra: agrega.
--   * C47: el hecho `cuestionario_importado` (quién armó un borrador desde un Word, de qué tamaño y con
--     cuántos tokens).
--   * C46: `cuestionario.revision` y `guardado_en`: cada guardado de un borrador suma uno, y el editor
--     manda la revisión que tenía; si no coincide, el guardado se rechaza con quién y cuándo (409).
--   * C41: `invoke.libreria_elemento`, la librería de preguntas, pantallas y bloques, con las piezas de
--     fábrica de R41.5 (autor `sistema`).
--   * C45: `invoke.comentario_cuestionario`, los comentarios del borrador. No son hechos: se resuelven.
--   * C43, C49: una cuota no puede usar una pregunta ranking, suma o tabla, ni una grilla múltiple
--     (trigger `cuota_tipos_permitidos`): la base lo rechaza como ya rechaza los operadores fuera del
--     subconjunto de C14. Las variables con corchetes de C38 (P6[3]) sí: el evaluador las lee como
--     cualquier otra variable.

-- ─────────────────────────── hechos ───────────────────────────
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
  'aviso_confirmado', 'respuesta_descartada', 'cuestionario_importado'));

-- ─────────────────────────── C46: revisión del borrador ───────────────────────────
ALTER TABLE invoke.cuestionario
  ADD COLUMN revision    integer     NOT NULL DEFAULT 1,
  ADD COLUMN guardado_en timestamptz NOT NULL DEFAULT now();
COMMENT ON COLUMN invoke.cuestionario.revision IS
  'C46: cuántas veces se guardó este borrador. El editor manda la que tenía; si otro guardó en el medio, no coincide y se rechaza.';

-- ─────────────────────────── C41: librería ───────────────────────────
CREATE TABLE invoke.libreria_elemento (
  id           bigserial PRIMARY KEY,
  nombre       text        NOT NULL CHECK (length(btrim(nombre)) > 0),
  descripcion  text,
  tipo         text        NOT NULL CHECK (tipo IN ('pregunta', 'pantalla', 'bloque')),
  definicion   jsonb       NOT NULL CHECK (jsonb_typeof(definicion) = 'object'),
  etiquetas    text[]      NOT NULL DEFAULT '{}',
  autor        text        NOT NULL,
  creado_en    timestamptz NOT NULL DEFAULT now(),
  activo       boolean     NOT NULL DEFAULT true
);
CREATE INDEX libreria_elemento_nombre_idx ON invoke.libreria_elemento (lower(nombre));
COMMENT ON TABLE invoke.libreria_elemento IS
  'C41: preguntas, pantallas y bloques para reusar. Las guardan investigadores y administradores; las insertan todos los que editan. Las de autor sistema son las piezas de fábrica (R41.5).';

INSERT INTO invoke.libreria_elemento (nombre, descripcion, tipo, definicion, etiquetas, autor) VALUES
('NPS 0 a 10', 'Probabilidad de recomendar, de 0 a 10, con Ns/Nc fija.', 'pregunta',
 '{"id": "NPS", "tipo": "simple", "texto": "En una escala de 0 a 10, ¿qué tan probable es que recomiende … a un familiar o amigo?",
   "opciones": [{"codigo": "0", "texto": "0"}, {"codigo": "1", "texto": "1"}, {"codigo": "2", "texto": "2"}, {"codigo": "3", "texto": "3"},
                {"codigo": "4", "texto": "4"}, {"codigo": "5", "texto": "5"}, {"codigo": "6", "texto": "6"}, {"codigo": "7", "texto": "7"},
                {"codigo": "8", "texto": "8"}, {"codigo": "9", "texto": "9"}, {"codigo": "10", "texto": "10"},
                {"codigo": "99", "texto": "Ns/Nc", "fija": true}]}', '{escala,nps}', 'sistema'),
('Acuerdo 1 a 5', 'Escala de acuerdo de cinco puntos, con Ns/Nc fija.', 'pregunta',
 '{"id": "ACUERDO", "tipo": "simple", "texto": "¿Qué tan de acuerdo está con …?",
   "opciones": [{"codigo": "1", "texto": "Muy en desacuerdo"}, {"codigo": "2", "texto": "En desacuerdo"}, {"codigo": "3", "texto": "Ni de acuerdo ni en desacuerdo"},
                {"codigo": "4", "texto": "De acuerdo"}, {"codigo": "5", "texto": "Muy de acuerdo"}, {"codigo": "99", "texto": "Ns/Nc", "fija": true}]}',
 '{escala,acuerdo}', 'sistema'),
('Satisfacción 1 a 5', 'Escala de satisfacción de cinco puntos, con Ns/Nc fija.', 'pregunta',
 '{"id": "SATIS", "tipo": "simple", "texto": "¿Qué tan satisfecho está con …?",
   "opciones": [{"codigo": "1", "texto": "Muy insatisfecho"}, {"codigo": "2", "texto": "Insatisfecho"}, {"codigo": "3", "texto": "Ni satisfecho ni insatisfecho"},
                {"codigo": "4", "texto": "Satisfecho"}, {"codigo": "5", "texto": "Muy satisfecho"}, {"codigo": "99", "texto": "Ns/Nc", "fija": true}]}',
 '{escala,satisfaccion}', 'sistema'),
('Satisfacción 1 a 7', 'Escala de satisfacción de siete puntos con extremos rotulados, con Ns/Nc fija.', 'pregunta',
 '{"id": "SATIS7", "tipo": "simple", "texto": "Del 1 al 7, donde 1 es nada satisfecho y 7 totalmente satisfecho, ¿qué tan satisfecho está con …?",
   "opciones": [{"codigo": "1", "texto": "1 Nada satisfecho"}, {"codigo": "2", "texto": "2"}, {"codigo": "3", "texto": "3"}, {"codigo": "4", "texto": "4"},
                {"codigo": "5", "texto": "5"}, {"codigo": "6", "texto": "6"}, {"codigo": "7", "texto": "7 Totalmente satisfecho"},
                {"codigo": "99", "texto": "Ns/Nc", "fija": true}]}', '{escala,satisfaccion}', 'sistema'),
('Diferencial semántico', 'Grilla de pares de adjetivos, de 1 a 5.', 'pregunta',
 '{"id": "DIFSEM", "tipo": "grilla", "texto": "Para cada par, ¿dónde ubica a …? 1 es el de la izquierda y 5 el de la derecha.",
   "filas": [{"codigo": "a", "texto": "Caro — Barato"}, {"codigo": "b", "texto": "Antiguo — Moderno"}, {"codigo": "c", "texto": "Lejano — Cercano"}],
   "opciones": [{"codigo": "1", "texto": "1"}, {"codigo": "2", "texto": "2"}, {"codigo": "3", "texto": "3"}, {"codigo": "4", "texto": "4"}, {"codigo": "5", "texto": "5"}]}',
 '{escala,grilla}', 'sistema'),
('Correo electrónico', 'Texto con el patrón de un correo.', 'pregunta',
 '{"id": "EMAIL", "tipo": "texto", "texto": "¿A qué correo electrónico le podemos escribir?", "obligatoria": false,
   "patron": "[^@\\s]+@[^@\\s]+\\.[^@\\s]+", "error": "Revisá el correo: falta la arroba o el dominio"}', '{contacto}', 'sistema'),
('Teléfono de contacto', 'Texto con el patrón de un teléfono uruguayo (fijo o celular).', 'pregunta',
 '{"id": "TEL", "tipo": "texto", "texto": "¿A qué teléfono lo podemos llamar?", "obligatoria": false,
   "patron": "0?9\\d{7}|[24]\\d{7}", "error": "Un celular (09…) o un fijo de 8 cifras"}', '{contacto}', 'sistema'),
('Bloque de contacto', 'Nombre, teléfono y correo para recontactar, en una pantalla.', 'pantalla',
 '{"id": "CONTACTO", "texto": "Para terminar, ¿nos deja un dato de contacto por si necesitamos confirmar alguna respuesta?", "preguntas": [
   {"id": "C_NOMBRE", "tipo": "texto", "texto": "Nombre", "obligatoria": false},
   {"id": "C_TEL", "tipo": "texto", "texto": "Teléfono", "obligatoria": false, "patron": "0?9\\d{7}|[24]\\d{7}", "error": "Un celular (09…) o un fijo de 8 cifras"},
   {"id": "C_EMAIL", "tipo": "texto", "texto": "Correo electrónico", "obligatoria": false, "patron": "[^@\\s]+@[^@\\s]+\\.[^@\\s]+",
    "error": "Revisá el correo: falta la arroba o el dominio"}]}', '{contacto}', 'sistema'),
('Opción Ns/Nc fija', 'Una pregunta simple de ejemplo con la opción Ns/Nc fija al final (no se baraja).', 'pregunta',
 '{"id": "NSNC", "tipo": "simple", "texto": "…", "aleatorizar_opciones": true,
   "opciones": [{"codigo": "1", "texto": "Opción 1"}, {"codigo": "2", "texto": "Opción 2"}, {"codigo": "99", "texto": "Ns/Nc", "fija": true, "exclusiva": true}]}',
 '{opciones}', 'sistema');

-- ─────────────────────────── C45: comentarios ───────────────────────────
CREATE TABLE invoke.comentario_cuestionario (
  id               bigserial PRIMARY KEY,
  estudio_id       bigint      NOT NULL REFERENCES invoke.estudio,
  cuestionario_id  bigint      REFERENCES invoke.cuestionario,
  elemento         text        NOT NULL,
  autor            text        NOT NULL,
  texto            text        NOT NULL CHECK (length(btrim(texto)) > 0),
  creado_en        timestamptz NOT NULL DEFAULT now(),
  resuelto         boolean     NOT NULL DEFAULT false,
  resuelto_por     text,
  resuelto_en      timestamptz
);
CREATE INDEX comentario_cuestionario_estudio_idx ON invoke.comentario_cuestionario (estudio_id, resuelto);
COMMENT ON TABLE invoke.comentario_cuestionario IS
  'C45: comentarios sobre un elemento del borrador (su id: B1, S3, P5). No son hechos: se resuelven.';

-- ─────────────────────────── C43, C49: tipos que una cuota no usa ───────────────────────────
-- La pregunta de una variable: «P6[3]» → P6, «G.a» → G, «T.3.edad» → T.
CREATE FUNCTION invoke.pregunta_de_variable(v text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$ SELECT split_part(regexp_replace(v, '\[[^\]]*\]', '', 'g'), '.', 1) $$;

CREATE FUNCTION invoke.tg_cuota_tipos_permitidos() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  def jsonb;
  v text;
  q jsonb;
BEGIN
  SELECT definicion INTO def FROM invoke.cuestionario WHERE estudio_id = NEW.estudio_id ORDER BY version DESC LIMIT 1;
  IF def IS NULL THEN
    RETURN NEW;
  END IF;
  FOREACH v IN ARRAY invoke.condicion_variables(NEW.condicion) LOOP
    SELECT x INTO q FROM jsonb_path_query(def, 'strict $.bloques[*].pantallas[*].preguntas[*]') x
     WHERE x ->> 'id' = invoke.pregunta_de_variable(v) LIMIT 1;
    IF q ->> 'tipo' IN ('ranking', 'suma', 'tabla') OR (q ->> 'tipo' = 'grilla' AND q ->> 'tipo_celda' = 'multiple') THEN
      RAISE EXCEPTION 'una cuota no puede usar % (%): las preguntas ranking, suma, tabla y las grillas múltiples no entran en cuotas',
        v, CASE WHEN q ->> 'tipo' = 'grilla' THEN 'grilla múltiple' ELSE q ->> 'tipo' END
        USING ERRCODE = 'check_violation';
    END IF;
  END LOOP;
  RETURN NEW;
END $$;
CREATE TRIGGER cuota_tipos_permitidos BEFORE INSERT OR UPDATE OF condicion ON invoke.cuota
  FOR EACH ROW EXECUTE FUNCTION invoke.tg_cuota_tipos_permitidos();

-- ─────────────────────────── accesos ───────────────────────────
GRANT SELECT, INSERT, UPDATE ON invoke.libreria_elemento, invoke.comentario_cuestionario TO invoke_app;
GRANT USAGE ON SEQUENCE invoke.libreria_elemento_id_seq, invoke.comentario_cuestionario_id_seq TO invoke_app;
GRANT SELECT ON invoke.libreria_elemento, invoke.comentario_cuestionario TO invoke_lectura;
GRANT EXECUTE ON FUNCTION invoke.pregunta_de_variable(text) TO invoke_app, invoke_lectura;
