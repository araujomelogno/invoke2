// @ts-check
/**
 * Lo que un cuestionario puede llegar a mostrar, leído de la definición sin respuestas: las opciones
 * heredadas (C37), las filas de una grilla, suma o tabla, y las vueltas de un bloque que se repite
 * (C38). Es el espejo de `opciones_estaticas`, `filas_estaticas` y `vueltas_estaticas` de
 * invoke/dominio/cuestionario.py, que usan la exportación y el documento; acá lo usan el armador de
 * condiciones y el editor. No ejecuta nada: el motor sigue siendo motor.js.
 */

/**
 * Las preguntas en el orden del cuestionario, con su pantalla y su bloque.
 * @param {any} def @returns {{q: any, p: any, b: any, i: number}[]}
 */
export function preguntasEnOrden(def) {
  /** @type {{q: any, p: any, b: any, i: number}[]} */ const out = [];
  for (const b of def?.bloques ?? []) for (const p of b.pantallas ?? []) for (const q of p.preguntas ?? []) out.push({ q, p, b, i: out.length });
  return out;
}

/**
 * C91 y C98: si el resto del cuestionario puede nombrar esta pregunta (en una condición, un origen, una
 * precarga, una cuota o un {X}). Un enunciado no tiene valor y una oculta no se contesta. Es el único
 * criterio del editor: lo usan origenesPosibles, anterioresReferenciables, variablesDelCuestionario y
 * los operandos del armador. En el servidor, lo rechaza el recorrido referencias_a_preguntas.
 * @param {any} q @returns {boolean}
 */
export const referenciable = (q) => !!q && q.tipo !== 'enunciado' && !q.oculta;

/** @param {unknown} x @returns {{pregunta: string, tomar?: string}[]} */
export const origenes = (x) => (Array.isArray(x) ? x : x ? [/** @type {any} */ (x)] : []);

/**
 * Todas las opciones que una pregunta puede mostrar: las heredadas de sus orígenes y las propias.
 * @param {any} def @param {string} qid @param {Set<string>} [vistos] @returns {any[]}
 */
export function opcionesEstaticas(def, qid, vistos = new Set()) {
  const x = preguntasEnOrden(def).find((y) => y.q.id === qid);
  if (!x || vistos.has(qid)) return [];
  /** @type {Map<string, any>} */ const out = new Map();
  for (const o of origenes(x.q.opciones_desde)) {
    for (const h of opcionesEstaticas(def, o.pregunta, new Set([...vistos, qid]))) {
      if (!out.has(h.codigo)) out.set(h.codigo, { ...h, heredada: o.pregunta });
    }
  }
  for (const o of x.q.opciones ?? []) if (!out.has(o.codigo)) out.set(o.codigo, o);
  return [...out.values()];
}

/**
 * Las filas de una grilla, suma o tabla; null si salen de una expresión (`filas_veces`).
 * @param {any} def @param {any} q @returns {any[]|null}
 */
export function filasEstaticas(def, q) {
  if ('filas_veces' in q) {
    const n = q.filas_veces;
    return Number.isInteger(n) ? Array.from({ length: n }, (_, i) => ({ codigo: String(i + 1), texto: String(i + 1) })) : null;
  }
  /** @type {Map<string, any>} */ const out = new Map();
  for (const o of origenes(q.filas_desde)) {
    for (const h of opcionesEstaticas(def, o.pregunta)) if (!out.has(h.codigo)) out.set(h.codigo, { codigo: h.codigo, texto: h.texto, heredada: o.pregunta });
  }
  for (const f of q.filas ?? []) if (!out.has(f.codigo)) out.set(f.codigo, f);
  return [...out.values()];
}

/**
 * Las vueltas de un bloque que se repite; [] si no se repite, null si `veces` es una expresión.
 * @param {any} def @param {any} b @returns {{codigo: string, texto: string}[]|null}
 */
export function vueltasEstaticas(def, b) {
  const rep = b.repetir;
  if (!rep) return [];
  if ('veces' in rep) {
    const n = rep.veces;
    return Number.isInteger(n) ? Array.from({ length: n }, (_, i) => ({ codigo: String(i + 1), texto: String(i + 1) })) : null;
  }
  return opcionesEstaticas(def, rep.por).map((o) => ({ codigo: o.codigo, texto: o.texto }));
}

/** El bloque de una pregunta. @param {any} def @param {string} qid */
export const bloqueDePregunta = (def, qid) => preguntasEnOrden(def).find((x) => x.q.id === qid)?.b ?? null;
