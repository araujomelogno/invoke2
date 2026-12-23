// @ts-check
/**
 * C51: texto con formato en el cuestionario. Gemelo de invoke/dominio/formato.py (regla 9).
 * Marcas: **negrita**, *cursiva*, __subrayado__ y el salto de línea; nada más. El texto se escapa
 * entero antes de aplicar las marcas; las referencias se reemplazan después con su valor escapado
 * (Motor.texto(…, escapar = true)). Batería: tests/compartidos/formato.json.
 */

/** @param {unknown} s */
export function escapar(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c);
}

/** El texto escapado, con las marcas pasadas a <b>, <i>, <u> y <br>. @param {string|null|undefined} texto */
export function marcar(texto) {
  return escapar(texto)
    // Una marca no abre seguida de un espacio ni cierra después de uno: «5 * 3 * 2» no es cursiva.
    .replace(/\*\*(?!\s)(.+?)(?<!\s)\*\*/g, '<b>$1</b>')
    .replace(/__(?!\s)(.+?)(?<!\s)__/g, '<u>$1</u>')
    .replace(/\*(?!\s)(.+?)(?<!\s)\*/g, '<i>$1</i>')
    .replace(/\r\n/g, '\n').replace(/\n/g, '<br>');
}

/** El texto sin las marcas, como lo lee alguien. @param {string|null|undefined} texto */
export function sinMarcas(texto) {
  return marcar(texto).replace(/<br>/g, '\n').replace(/<\/?[biu]>/g, '')
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
}

const SEPARADORES = /[\s\x1c-\x1f\x85\ufeff]+/u;

/**
 * C83, R83.2: las palabras de un texto, para la duración estimada. Gemela de contar_palabras en
 * invoke/dominio/formato.py: lo que queda entre espacios (NBSP, saltos, U+0085 y el BOM U+FEFF incluidos) con
 * al menos una letra o un dígito. Los separadores son los mismos que _SEPARADORES en Python: \s de JS no incluye
 * U+001C a U+001F ni U+0085, que str.split() sí, y por eso se suman a mano. Se usa sobre sinMarcas().
 * @param {string|null|undefined} texto
 */
export function contarPalabras(texto) {
  return String(texto ?? '').split(SEPARADORES).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
}
