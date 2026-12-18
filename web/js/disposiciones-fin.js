// @ts-check
/**
 * C68: con qué disposición termina una regla de flujo del cuestionario. Sin DOM, para probarlo en
 * tests/js/c64_c69.test.mjs; editor.js lo pinta.
 *
 * La lista la da el servidor (`GET /api/estudios/{id}/disposiciones-fin`): sale de la versión del
 * diccionario que fijó el estudio (R68.2) y ya viene filtrada a las válidas como fin de cuestionario
 * (R68.3). Acá solo se decide cómo se muestra.
 */
import { escapar } from './formato.js';

/** @typedef {{codigo: number, etiqueta: string, extendido?: boolean, pide_motivo?: boolean}} DispFin */

/** R68.1: código y etiqueta, para que quien ya conoce los códigos siga reconociéndolos. */
export function textoFin(/** @type {DispFin} */ d) {
  return `${d.codigo} · ${d.etiqueta}`;
}

/**
 * Las opciones del desplegable. R68.4: un valor guardado que no está en la lista se sigue mostrando,
 * elegido y marcado como fuera de lista, en vez de cambiarlo solo (igual que una pantalla de destino
 * que no existe). Las de revisión (estados extendidos) van aparte, al final.
 * @param {DispFin[]} lista @param {any} actual el `fin` guardado en la regla
 */
export function opcionesFin(lista, actual) {
  const op = (/** @type {DispFin} */ d) => `<option value="${d.codigo}" ${d.codigo === actual ? 'selected' : ''}>${escapar(textoFin(d))}${d.pide_motivo ? ' (pide motivo)' : ''}</option>`;
  const comunes = lista.filter((d) => !d.extendido);
  const revision = lista.filter((d) => d.extendido);
  const fuera = fueraDeLista(lista, actual)
    ? `<option value="${escapar(String(actual ?? ''))}" selected data-fuera-de-lista>${escapar(actual == null || actual === '' ? 'sin disposición' : String(actual))} · fuera de lista</option>`
    : '';
  return fuera + comunes.map(op).join('')
    + (revision.length ? `<optgroup label="Revisión">${revision.map(op).join('')}</optgroup>` : '');
}

/** R68.4: el valor guardado no es ninguna de las disposiciones que esta versión ofrece como fin. */
export function fueraDeLista(/** @type {DispFin[]} */ lista, /** @type {any} */ actual) {
  return !lista.some((d) => d.codigo === actual);
}

/**
 * R68.5: lo que se precarga al elegir «terminar con la disposición»: la primera opción válida de la
 * versión, no un número fijo. Sin lista (no cargó), `undefined`: la regla queda sin código y guardar
 * lo pide.
 */
export function finPrecargado(/** @type {DispFin[]} */ lista) {
  return lista[0]?.codigo;
}

/** El valor que vuelve del desplegable: el código como número (el fuera de lista vuelve tal cual). */
export function leerFin(/** @type {string} */ valor) {
  return valor === '' ? undefined : Number(valor);
}
