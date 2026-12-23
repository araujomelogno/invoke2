// @ts-check
/**
 * C95: avance automático de pantalla. Es presentación (R95.5): el motor no cambia. Esto decide, sin DOM:
 *
 * - si una pantalla puede tener la casilla (`motivoSinAvance`, gemelo de `motivo_sin_avance` de
 *   invoke/dominio/cuestionario.py, con la batería tests/compartidos/avance.json corrida por los dos);
 * - qué pasa cuando una edición la deja sin calificar (`apagarAvances`: se apaga sola y se avisa, R95.2);
 * - si una respuesta recién elegida avanza (`debeAvanzar`). Es síncrono y sin retardo (R95.3): el puesto,
 *   el link de prueba y la vista previa del editor lo llaman en el `change` y siguen por el mismo camino que
 *   Siguiente (validaciones, avisos C36, cuotas). Para el error está Atrás.
 *
 * R95.4 en INVOKE 2: Atrás está en toda pantalla salvo la primera. Lo único sin vuelta que la definición
 * puede prever es el fin de la entrevista (en el link de prueba cierra la entrevista en el acto). Así que:
 * no se ofrece en una pantalla con una regla de flujo que termina (estático, 'fin'), y en ejecución no se
 * avanza si lo que sigue es el fin (la última pantalla, o las que siguen no se muestran): ahí confirma
 * Siguiente. Probado en tests/js/avance.test.mjs y en la sección C95 de tests/test_c91_c99.py.
 */

/** Los motivos, con los mismos códigos y textos que MOTIVOS_SIN_AVANCE de cuestionario.py. */
export const MOTIVOS = /** @type {const} */ ({
  preguntas: 'tiene que tener una sola pregunta (los enunciados no cuentan)',
  tipo: 'la pregunta tiene que ser simple',
  fin: 'una regla de flujo termina la entrevista y después del fin no hay Volver',
});

/** @typedef {keyof typeof MOTIVOS} Motivo */

/** La ayuda de la casilla en el editor. */
export const AYUDA_AVANCE = 'Elegir la respuesta pasa a la siguiente pantalla al instante, sin Siguiente. Solo con una pregunta simple. Si el encuestador se equivoca, usa Atrás.';

/**
 * R95.2: si la pregunta cuenta para «una sola pregunta». No cuentan el enunciado (C91), la fórmula (no se
 * muestra ni se contesta) ni la oculta (C98).
 * @param {any} q
 */
export const cuentan = (q) => q?.tipo !== 'enunciado' && q?.tipo !== 'formula' && !q?.oculta;

/**
 * null si la pantalla puede tener avance automático; si no, el código del motivo. Estático: `mostrar_si` no
 * se mira (dos simples, aunque una sea condicional, no califican).
 * @param {any} p la pantalla de la definición
 * @returns {Motivo|null}
 */
export function motivoSinAvance(p) {
  const qs = (p?.preguntas ?? []).filter(cuentan);
  if (qs.length !== 1) return 'preguntas';
  if (qs[0].tipo !== 'simple') return 'tipo';
  if ((p.siguiente ?? []).some((/** @type {any} */ r) => r && 'fin' in r)) return 'fin';
  return null;
}

/**
 * R95.2, párrafo 2: después de una edición, se apaga la casilla de toda pantalla que dejó de calificar, con
 * un aviso por pantalla. Si no hay nada que apagar devuelve la misma definición (no copia).
 * @param {any} def
 * @returns {{def: any, avisos: string[]}}
 */
export function apagarAvances(def) {
  /** @type {string[]} */ const avisos = [];
  /** @type {any} */ let out = def;
  (def?.bloques ?? []).forEach((/** @type {any} */ b, /** @type {number} */ bi) => {
    (b?.pantallas ?? []).forEach((/** @type {any} */ p, /** @type {number} */ pi) => {
      if (!p?.avance_automatico) return;
      const m = motivoSinAvance(p);
      if (!m) return;
      if (out === def) out = structuredClone(def);
      delete out.bloques[bi].pantallas[pi].avance_automatico;
      avisos.push(`Pantalla ${p.id}: se apagó el avance automático: ${MOTIVOS[m]}.`);
    });
  });
  return { def: out, avisos };
}

/**
 * Si la respuesta recién elegida hace avanzar la pantalla. Verdadero solo si la pantalla tiene la casilla y
 * califica, la única pregunta que se ve es esa simple (`nombre` es el id de instancia: «P1[2]» en una
 * vuelta), tiene valor, no es la opción «otro» (hay que especificar) y lo que sigue no es el fin.
 * @param {any} m el Motor (motor.js) de la entrevista
 * @param {string} pid la pantalla (con vuelta, si la tiene)
 * @param {Record<string, any>} r las respuestas, ya con lo recién elegido
 * @param {string} nombre la variable que cambió
 * @returns {boolean}
 */
export function debeAvanzar(m, pid, r, nombre) {
  try {
    const p = m.pantalla(pid);
    if (!p?.avance_automatico || motivoSinAvance(p)) return false;
    const qs = m.preguntas(pid, r).filter(cuentan);
    if (qs.length !== 1) return false;
    const q = qs[0];
    if (q.tipo !== 'simple' || q.id !== nombre) return false;
    const v = r[q.id];
    if (v === undefined || v === null || v === '') return false;
    const o = m.opciones(q, r).find((/** @type {any} */ x) => String(x.codigo) === String(v));
    if (!o || o.otro) return false;
    // R95.4 en ejecución: después del fin no hay Volver (en el link de prueba). Las fórmulas de la pantalla
    // se calculan antes, como al apretar Siguiente.
    return m.siguiente(pid, m.calcularFormulas(pid, r)).fin == null;
  } catch {
    return false;
  }
}

const FLECHAS = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'];

/**
 * Con el teclado, una flecha sobre un grupo de radios cambia la elección y dispara `change`: si eso avanzara,
 * el primer flechazo se llevaría la pantalla. Devuelve una función que dice si el `change` en curso viene de
 * una flecha (entre su keydown y su keyup). Espacio, Enter y el clic sí avanzan. Se registra una vez por zona.
 * @param {HTMLElement} zona el contenedor de las preguntas
 * @returns {() => boolean}
 */
export function vigilarFlechas(zona) {
  const z = /** @type {any} */ (zona);
  if (z.__flechas) return z.__flechas;
  let flecha = false;
  zona.addEventListener('keydown', (e) => { if (FLECHAS.includes(/** @type {KeyboardEvent} */ (e).key)) flecha = true; });
  // La flecha mueve el foco antes del change (focusout en el medio): se suelta con la tecla o con el puntero.
  zona.addEventListener('keyup', () => { flecha = false; });
  zona.addEventListener('pointerdown', () => { flecha = false; });
  z.__flechas = () => flecha;
  return z.__flechas;
}
