-- 0032: C63 de specs/INVOKE 2 — C63 códec alaw de punta a punta.md (R63.2).
--
-- Los puestos (p<participante>) se leen de asterisk.ps_endpoints por realtime (sorcery.conf) y los
-- escribe credenciales.rotar_sip. Con esta columna, el orden en que el puesto contesta la oferta del
-- navegador sale de su `allow` (alaw,ulaw, u opus,alaw,ulaw con Opus habilitado: R63.3) y no del
-- valor por defecto de Asterisk, que puede cambiar al actualizarlo (objetivo 4).
--
--   * `intersect`: el puesto contesta solo con códecs que están en la oferta y en su `allow`.
--   * `keep: all`: la respuesta lleva todos, en orden; nunca `keep: first` (R63.4), que haría fallar
--     la llamada con un navegador que no hable el primero.
--
-- La columna tiene valor por omisión: el INSERT de credenciales.py no la nombra y el valor entra solo.
-- ADD COLUMN con DEFAULT ya lo pone en las filas que existen; el UPDATE lo deja explícito.
-- Asterisk lee la columna en la próxima búsqueda del endpoint: los puestos no se reinician.
-- invoke_app y asterisk_rt ya tienen sus privilegios sobre la tabla entera (0005).
ALTER TABLE asterisk.ps_endpoints
  ADD COLUMN codec_prefs_incoming_offer text
  DEFAULT 'prefer: configured, operation: intersect, keep: all, transcode: allow';
UPDATE asterisk.ps_endpoints
   SET codec_prefs_incoming_offer = 'prefer: configured, operation: intersect, keep: all, transcode: allow'
 WHERE codec_prefs_incoming_offer IS NULL;
COMMENT ON COLUMN asterisk.ps_endpoints.codec_prefs_incoming_offer IS
  'C63, R63.2: el puesto contesta en el orden de su allow (alaw primero; Opus primero solo donde está habilitado).';
