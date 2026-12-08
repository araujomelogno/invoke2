// @ts-check
/**
 * Reglas puras del puesto, sin DOM, para probarlas con node --test.
 *
 * C11 (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md): una disposición de
 * teléfono es el resultado de una llamada. Sin llamada no hay intento, y sin intento no hay nada
 * que clasificar. La API lo garantiza con un 400; el puesto lo hace visible antes.
 */

/** La línea que va al lado de «Clasificar» mientras no hubo llamada. */
export const SIN_LLAMADA = 'Para clasificar el intento hay que haber llamado. Si el teléfono no se puede discar, usá «Devolver a la cola».';

/**
 * Si se puede clasificar el caso en pantalla. La llamada se conserva después de colgar, así que
 * llamar, hablar, colgar y clasificar sigue igual: solo se bloquea el caso que nunca se intentó.
 * @param {string | null | undefined} llamada
 */
export function puedeClasificar(llamada) {
  return !!llamada;
}

/** Motivo con el que la base empuja el caso y lo lista para la coordinación (migración 0017). */
export const NO_DISCABLE = 'telefono_no_discable';

/**
 * Cuerpo de «Devolver a la cola».
 * @param {boolean} noDiscable @param {string} texto
 * @returns {{motivo: string, detalle?: string}}
 */
export function cuerpoSalteo(noDiscable, texto) {
  const t = (texto || '').trim();
  if (noDiscable) return t ? { motivo: NO_DISCABLE, detalle: t } : { motivo: NO_DISCABLE };
  return { motivo: t };
}
