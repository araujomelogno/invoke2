// @ts-check
/**
 * C16: el latido del navegador, sin DOM, para probarlo con node --test.
 *
 * Cada 30 s la pestaña le dice a la sala que está viva y cuántos segundos pasaron desde la última
 * interacción (mouse, teclado o toque). La base decide con eso qué sesiones cerrar
 * (invoke.sesiones_vencidas) y si una llamada entregada en power fue atendida.
 *
 * Esto último no puede esperar al próximo latido: el pacer pone el puesto en pausa si no hubo
 * interacción en los 15 s siguientes a la llamada. Por eso el puesto llama a `urgente()` cuando le
 * llega una llamada, y la primera interacción que sigue se informa en el momento.
 */

export const INTERVALO_MS = 30000;

/**
 * Lo que cuenta como interacción: mouse, teclado, toque y rueda. C99: tipear una respuesta abierta larga es
 * interacción (keydown), así que no dispara la advertencia de inactividad aunque no cambie de pantalla.
 */
export const EVENTOS_INTERACCION = /** @type {const} */ (['pointerdown', 'pointermove', 'keydown', 'touchstart', 'wheel']);

/**
 * @param {{ enviar: (m: {tipo: 'latido', sin_interaccion_s: number}) => void, ahora?: () => number }} o
 */
export function crearLatido({ enviar, ahora = Date.now }) {
  let interaccion = ahora();
  let urgente = false;
  const latir = () => {
    const s = Math.max(0, (ahora() - interaccion) / 1000);
    enviar({ tipo: 'latido', sin_interaccion_s: Math.round(s * 10) / 10 });
  };
  return {
    /** El latido periódico, y el de cada reconexión. */
    latir,
    /** Mouse, teclado o toque en la pestaña. */
    interaccion() {
      interaccion = ahora();
      if (urgente) { urgente = false; latir(); }
    },
    /** La próxima interacción se informa sin esperar el latido. */
    urgente() { urgente = true; },
  };
}
