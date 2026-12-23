-- 0038: C81 de specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md
-- La plantilla institucional del documento del cuestionario (R39.5, desarrollado como R81.1 a R81.3).
--
--   * Logo, tipografía, color y pie del documento Word/PDF de C39, configurables desde Administración
--     (R81.2): viven acá y no en el código, así que cambiarlos no necesita desplegar.
--   * La tabla solo se agrega: cada cambio desde Administración es una fila nueva y la vigente es la
--     última (`invoke.plantilla_documento_vigente`). Así queda quién la cambió y cuándo. No es un hecho
--     operativo: no va a invoke.evento.
--   * `activa = false` es «sin plantilla»: el documento sale con el formato de C39 (R81.3). La tabla
--     arranca vacía, que es lo mismo: la carga del logo es un paso de la guía, desde Administración.
--   * El logo va en la base (bytea, a lo sumo 1 MiB) y no en un bucket: es la fuente de verdad (ADR-001),
--     cambia junto con el pie en una sola fila y son 31 KB. La base comprueba que la firma del archivo
--     coincide con el tipo declarado (PNG o JPEG); no confía en Python (regla 3).
--   * La tipografía es una de las que el sistema ya usa y el color es #RRGGBB: los dos terminan dentro
--     del CSS del documento, así que la base no acepta otra cosa.
--   * El pie va en una sola línea y sin caracteres de control (U+0001 a U+001F, U+007F a U+009F, U+FFFE y
--     U+FFFF): termina en el XML del Word, que no los admite, y un pie así haría fallar la exportación
--     .docx de todos los cuestionarios.
--   * «Plantilla» a secas ya es la del discado (invoke.plantilla_valida, tipo_numero.plantilla): por eso
--     esta se llama plantilla_documento.

CREATE TABLE invoke.plantilla_documento (
  id             bigserial   PRIMARY KEY,
  activa         boolean     NOT NULL,
  logo           bytea       CHECK (logo IS NULL OR octet_length(logo) BETWEEN 1 AND 1048576),
  logo_tipo      text        CHECK (logo_tipo IN ('image/png', 'image/jpeg')),
  logo_ancho_px  integer     CHECK (logo_ancho_px > 0),
  logo_alto_px   integer     CHECK (logo_alto_px > 0),
  tipografia     text        NOT NULL DEFAULT 'Montserrat' CHECK (tipografia IN ('Montserrat', 'Arial')),
  color          text        NOT NULL DEFAULT '#E96436' CHECK (color ~ '^#[0-9A-Fa-f]{6}$'),
  pie            text        NOT NULL DEFAULT 'Equipos Consultores'
                             CHECK (length(btrim(pie)) BETWEEN 1 AND 200
                                    AND pie !~ '[\x01-\x1f\x7f-\x9f\ufffe\uffff]'),
  creado_por     text        NOT NULL,
  creado_en      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT plantilla_documento_logo_completo
    CHECK ((logo IS NULL) = (logo_tipo IS NULL) AND (logo IS NULL) = (logo_ancho_px IS NULL)
           AND (logo IS NULL) = (logo_alto_px IS NULL)),
  CONSTRAINT plantilla_documento_logo_firma
    CHECK (logo IS NULL
           OR (logo_tipo = 'image/png'  AND substring(logo FROM 1 FOR 8) = '\x89504e470d0a1a0a'::bytea)
           OR (logo_tipo = 'image/jpeg' AND substring(logo FROM 1 FOR 3) = '\xffd8ff'::bytea))
);
COMMENT ON TABLE invoke.plantilla_documento IS
  'C81: logo, tipografía, color y pie del documento del cuestionario (C39). Solo se agrega; la vigente es la última fila. activa=false: sin plantilla.';

CREATE VIEW invoke.plantilla_documento_vigente AS
  SELECT * FROM invoke.plantilla_documento ORDER BY id DESC LIMIT 1;

-- Sin UPDATE ni DELETE: la historia de quién cambió la plantilla queda en la tabla.
GRANT SELECT, INSERT ON invoke.plantilla_documento TO invoke_app;
GRANT USAGE ON SEQUENCE invoke.plantilla_documento_id_seq TO invoke_app;
GRANT SELECT ON invoke.plantilla_documento_vigente TO invoke_app;
