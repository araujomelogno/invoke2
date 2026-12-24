// @ts-check
/**
 * Referencias del cuestionario (C13): lo que el editor necesita para que una referencia no la
 * escriba una persona. Sin DOM, para poder probarlo con node --test. La validación de verdad
 * vive en el servidor (invoke/dominio/cuestionario.py, validar_referencias).
 */

import { referenciable } from './estructura.js';

/** Sin tildes y en minúsculas, para buscar «educacion» y encontrar «Educación». @param {string} t */
export const plano = (t) => String(t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

/** @param {string} clave */
export const refGuia = (clave) => `{guia.${clave}}`;

/** @param {string} variable @param {boolean} [etiqueta] */
export const refVariable = (variable, etiqueta = false) => `{${variable}${etiqueta ? '.texto' : ''}}`;

/**
 * Pega `ref` reemplazando la selección [inicio, fin) y deja el cursor justo después.
 * @param {string} texto @param {number|null} inicio @param {number|null} fin @param {string} ref
 * @returns {{texto: string, cursor: number}}
 */
export function insertar(texto, inicio, fin, ref) {
  const t = texto ?? '';
  const a = Math.max(0, Math.min(inicio ?? t.length, t.length));
  const b = Math.max(a, Math.min(fin ?? a, t.length));
  return { texto: t.slice(0, a) + ref + t.slice(b), cursor: a + ref.length };
}

/**
 * Propiedades del catálogo que coinciden con lo buscado, por clave o por etiqueta.
 * @param {any[]} catalogo @param {string} q
 */
export function buscarPropiedades(catalogo, q) {
  const b = plano(q).trim();
  return catalogo.filter((p) => p.activa !== false && (!b || plano(p.clave).includes(b) || plano(p.etiqueta).includes(b)));
}

/**
 * Lo que {X} puede nombrar en el cuestionario, con el mismo criterio que el validador del
 * servidor: las preguntas, las filas de grilla y el «otro». {X.texto} solo en simples y múltiples.
 * @param {any} def
 * @returns {{variable: string, descripcion: string, etiqueta: boolean}[]}
 */
export function variablesDelCuestionario(def) {
  /** @type {{variable: string, descripcion: string, etiqueta: boolean}[]} */
  const vars = [];
  for (const b of def?.bloques ?? []) for (const p of b.pantallas ?? []) for (const q of p.preguntas ?? []) {
    if (!referenciable(q)) continue; // C91: un enunciado no tiene valor que mostrar (C98: una oculta tampoco)
    const texto = String(q.texto ?? '').trim();
    vars.push({ variable: q.id, descripcion: `${q.tipo}${texto ? ` · ${texto}` : ''}`, etiqueta: q.tipo === 'simple' || q.tipo === 'multiple' });
    if ((q.opciones ?? []).some((/** @type {any} */ o) => o.otro)) vars.push({ variable: `${q.id}.otro`, descripcion: 'lo que especificó en «otro»', etiqueta: false });
    if (q.tipo === 'grilla') for (const f of q.filas ?? []) vars.push({ variable: `${q.id}.${f.codigo}`, descripcion: `fila · ${f.texto}`, etiqueta: false });
  }
  return vars;
}

/** @param {{variable: string, descripcion: string}[]} vars @param {string} q */
export function buscarVariables(vars, q) {
  const b = plano(q).trim();
  return vars.filter((v) => !b || plano(v.variable).includes(b) || plano(v.descripcion).includes(b));
}
