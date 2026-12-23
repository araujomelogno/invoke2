-- 0039: C88 de specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md
-- El último cuadro de la guía simulada queda guardado con el borrador del cuestionario (R58.6,
-- desarrollado como R88.1 a R88.3).
--
--   * Es un dato de trabajo del editor, no parte del cuestionario: va en su propia columna y no en
--     `definicion`. Así no entra al esquema, a la publicación, al puesto, a Comparar (C45) ni al anexo
--     de cambios (C82).
--   * Viaja en el mismo guardado que la definición (PUT /api/estudios/{id}/cuestionario), con la
--     revisión de C46: si el 409 frena el documento, también frena el cuadro (R88.3).
--   * NULL es «sin cuadro»: la simulación arranca del cuadro inicial, como antes de C88.
--   * Una versión publicada congela también su cuadro (tg_cuestionario_publicado no deja tocar la
--     fila); la versión nueva lo hereda al abrirse.
--   * No es un hecho ni una proyección: ningún reporte lo lee.
--   * Forma (la valida invoke/servicios/cuestionarios.py; acá, solo que sea un objeto acotado):
--     {"n": 500, "propiedades": {"zona": {"tipo": "categorica",
--        "filas": [{"valor": "MVD", "texto": "Montevideo", "n": 300}, {"sin_valor": true, "n": 200}]}}}
--   * Sin GRANT nuevo: invoke_app ya tiene SELECT, INSERT y UPDATE sobre invoke.cuestionario. La vista
--     invoke.cuestionario_vigente fijó sus columnas al crearse y no cambia.

ALTER TABLE invoke.cuestionario
  ADD COLUMN cuadro_guia jsonb
    CONSTRAINT cuestionario_cuadro_guia_forma
    CHECK (cuadro_guia IS NULL OR (jsonb_typeof(cuadro_guia) = 'object' AND octet_length(cuadro_guia::text) <= 262144));

COMMENT ON COLUMN invoke.cuestionario.cuadro_guia IS
  'C88 (R58.6): el último cuadro de la guía simulada usado en el editor, guardado con el borrador. NULL: sin cuadro.';
