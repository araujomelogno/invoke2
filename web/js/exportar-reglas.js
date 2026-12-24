// @ts-check
// C92 y C96: reglas puras del diálogo «Exportar» de Administración (specs/INVOKE 2 — C91 a C99 editor,
// exportación, suplentes e inactividad.md). Sin DOM, para probarlas con node --test.

/** C92, R92.1: el rótulo de la casilla. Es una opción de cada exportación, no del estudio. */
export const TEXTO_MAYUSCULAS = 'Respuestas abiertas en mayúscula, sin tildes (la Ñ se conserva)';

/** C92, R92.2 y R92.3: lo que la casilla no cambia. */
export const NOTA_MAYUSCULAS = 'Solo cambia el archivo que baja: el dato guardado no se toca. Etiquetas, códigos, '
  + 'nombres de variable y propiedades del caso quedan igual. «José Muñoz» sale «JOSE MUÑOZ».';

/** C96, R96.1 y R96.2: el rótulo de la casilla del archivo adicional. */
export const TEXTO_INTERVENCIONES = 'Agregar el archivo de intervenciones: una fila por caso y encuestador, con cuántas '
  + 'preguntas respondió y la duración neta de sus tramos';

/** C96: lo que baja con la casilla, y por qué la suma puede superar las preguntas del cuestionario (R96.4). */
export const NOTA_INTERVENCIONES = 'Baja un .zip con los dos archivos, en el formato elegido y con los mismos casos. '
  + 'Si dos encuestadores contestaron la misma pregunta, le cuenta a los dos. Lleva los nombres de los encuestadores.';

/**
 * La ruta de la exportación y el nombre del archivo que baja. Sin opciones, la de siempre:
 * `/api/estudios/{id}/exportar?formato=…`. `todas` suma los casos no completos, `mayusculas` las abiertas en
 * mayúscula (C92) e `intervenciones` el archivo adicional de C96, que hace que baje un .zip con los dos.
 * @param {number | string} id
 * @param {string} codigo
 * @param {{ formato: string, todas?: boolean, mayusculas?: boolean, intervenciones?: boolean }} op
 * @returns {{ ruta: string, nombre: string }}
 */
export function rutaExportar(id, codigo, { formato, todas = false, mayusculas = false, intervenciones = false }) {
  const q = new URLSearchParams({ formato });
  if (todas) q.set('todas', '1');
  if (mayusculas) q.set('mayusculas', '1');
  if (intervenciones) q.set('intervenciones', '1');
  return { ruta: `/api/estudios/${id}/exportar?${q}`, nombre: `${codigo}.${intervenciones ? 'zip' : formato}` };
}
