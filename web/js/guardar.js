// @ts-check
/**
 * C97: el botón Guardar del editor, sin DOM. El estado no se marca a mano: sale de comparar lo que está
 * en pantalla, normalizado, contra lo que tiene el servidor (R97.1, R97.2). editor.js fija la base en
 * dos lugares (al cargar y al guardar con éxito, con la foto que mandó) y todo lo demás se calcula:
 * deshacer hasta lo guardado apaga el botón (R97.3) y un guardado que falla no mueve la base, así que
 * el botón vuelve a quedar activo (R97.4). tests/js/guardar.test.mjs lo prueba.
 *
 * Módulo hoja: no importa nada (lo usan editor.js, editor_modelo.js y guia-simulada.js).
 */

/** R97.6: apagado, el botón dice por qué. */
export const SIN_CAMBIOS = 'No hay cambios para guardar';
export const CON_CAMBIOS = 'Manda al servidor todos los cambios juntos (C79)';
export const GUARDANDO = 'Guardando…';
export const PRIMER_BORRADOR = 'Todavía no hay nada guardado: Guardar crea el primer borrador';

/**
 * @param {any} x @returns {any}
 */
function canon(x) {
  if (Array.isArray(x)) return x.map(canon);
  if (x && typeof x === 'object') return Object.fromEntries(Object.keys(x).sort().map((k) => [k, canon(x[k])]));
  return x;
}

/**
 * R97.2: el JSON de un valor con las claves ordenadas en forma recursiva. Los arrays conservan su orden
 * (opciones, pantallas: el orden es contenido). Lo que JSON ya iguala (espacios, `1` y `1.0`, una clave
 * con `undefined`) también queda igual. `undefined` en la raíz es `null`.
 * @param {unknown} x @returns {string}
 */
export function normalizado(x) {
  return JSON.stringify(canon(x === undefined ? null : x));
}

/**
 * @typedef {{def: any, cuadro?: any, conBorrador?: boolean}} Actual lo de la pantalla; `conBorrador`: si hay un
 *   borrador en el servidor (C88, DI-208: en una publicada sin borrador el cuadro solo no es un cambio)
 * @typedef {{def: string, cuadro?: any}} Base lo del servidor: la definición ya normalizada y el cuadro
 */

/**
 * R97.1: hay cambios si lo de la pantalla difiere de lo guardado.
 * @param {Actual} actual @param {Base} base @returns {boolean}
 */
export function hayCambios(actual, base) {
  if (normalizado(actual.def) !== base.def) return true;
  return !!actual.conBorrador && normalizado(actual.cuadro ?? null) !== normalizado(base.cuadro ?? null);
}

/**
 * El botón: activo y con qué explicación.
 * - `guardando`: apagado con «Guardando…» (un doble clic mandaría dos PUT con la misma revisión y el segundo
 *   daría el 409 de C46 contra uno mismo).
 * - `pendiente` (difiere de lo guardado) o `porVolcar` (lo que el formulario escribe con la pausa de C79):
 *   activo. Lo por volcar cuenta para no dejarlo apagado los primeros 350 ms de escritura.
 * - `nuevo` (el estudio no tiene ningún cuestionario): activo, crea el primer borrador.
 * - si no, apagado con «No hay cambios para guardar» (R97.6).
 * @param {{pendiente: boolean, porVolcar?: boolean, nuevo?: boolean, guardando?: boolean}} e
 * @returns {{activo: boolean, titulo: string}}
 */
export function estadoBoton(e) {
  if (e.guardando) return { activo: false, titulo: GUARDANDO };
  if (e.pendiente || e.porVolcar) return { activo: true, titulo: CON_CAMBIOS };
  if (e.nuevo) return { activo: true, titulo: PRIMER_BORRADOR };
  return { activo: false, titulo: SIN_CAMBIOS };
}

/**
 * R97.1 y R97.4: guarda una foto de lo que hay en pantalla. Si sale bien, la base nueva es **la foto
 * mandada** (no lo que haya en pantalla al volver: lo escrito mientras el pedido viajaba sigue pendiente).
 * Si falla, propaga el error y la base no se mueve: el botón vuelve a quedar activo.
 * @template R
 * @param {{def: any, cuadro?: any}} foto
 * @param {(foto: {def: any, cuadro?: any}) => Promise<R & {cuadro_guia?: any}>} enviar
 * @returns {Promise<{r: R & {cuadro_guia?: any}, base: Base}>}
 */
export async function guardarFoto(foto, enviar) {
  const r = await enviar(foto);
  return { r, base: { def: normalizado(foto.def), cuadro: r?.cuadro_guia ?? null } };
}
