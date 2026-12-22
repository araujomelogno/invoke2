// @ts-check
/**
 * C80: lo que la pantalla de disposiciones decide sin DOM. Los problemas que impiden publicar los
 * calcula la base; acá solo se arma lo que se muestra mientras se edita.
 */

/** R80.3: los símbolos de cálculo que existen, por tabla (documento de fórmulas). */
export const SIMBOLOS = /** @type {const} */ ({ telefono: ['', 'UD', 'AB'], encuesta: ['', 'C', 'I', 'R', 'NC', 'NE'] });

/** El aviso de R80 «Lo que esta pantalla no resuelve», al tocar un símbolo. */
export const AVISO_SIMBOLO = 'Cambiar el símbolo de cálculo cambia el mapeo AAPOR. Las fórmulas son otro documento, con su propia versión: hay que actualizarlo también.';

/**
 * ¿El código la nombra por número? Entonces no se saca (R80.5).
 * @param {{tabla: string, codigo: number, porque: string}[]} obligatorias @param {string} tabla @param {number} codigo
 * @returns {string|null} el porqué, o null si se puede sacar
 */
export function porQueObligatoria(obligatorias, tabla, codigo) {
  return obligatorias.find((o) => o.tabla === tabla && o.codigo === codigo)?.porque ?? null;
}

/**
 * Las diferencias de una fila del borrador con la versión de la que partió.
 * @param {Record<string, any>} fila @param {Record<string, any>|undefined} base
 * @returns {string[]} los campos que cambiaron
 */
export function cambios(fila, base) {
  if (!base) return [];
  const campos = ['etiqueta', 'comportamiento', 'simbolo', 'visible_encuestador'];
  const x = campos.filter((k) => k in fila && (fila[k] ?? null) !== (base[k] ?? null));
  if (fila.incluida === false) x.push('incluida');
  return x;
}

/**
 * Un número de versión con su estado, para la lista de versiones.
 * @param {{version: number, vigente: boolean, estudios: number}} v
 */
export function textoVersion(v) {
  const usos = v.estudios === 1 ? '1 estudio' : `${v.estudios} estudios`;
  return `Versión ${v.version}${v.vigente ? ' (vigente: la toman los estudios nuevos)' : ''} · ${usos}`;
}
