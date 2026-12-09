// @ts-check
/**
 * C15: la lógica del filtro de listados, sin DOM, para probarla con node --test. El componente
 * que la usa está en comun.js (crearFiltro); todos los listados pasan por él.
 *
 * Busca sin distinguir mayúsculas ni tildes («nunez» encuentra «Núñez»), en las columnas que el
 * listado declara. Con varias palabras, cada una tiene que aparecer en alguna columna.
 */

/** @param {unknown} s */
export function normalizar(s) {
  return String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
}

/** @param {unknown[]} campos @param {string} texto */
export function coincide(campos, texto) {
  const palabras = normalizar(texto).split(/\s+/).filter(Boolean);
  if (!palabras.length) return true;
  const todo = campos.map(normalizar).join('\n');
  return palabras.every((p) => todo.includes(p));
}

/**
 * @typedef {{ clave: string, etiqueta: string, valor: (x: any) => unknown, opciones: [string, string][], inicial?: string }} Desplegable
 * @typedef {{ buscarEn: (x: any) => unknown[], desplegables?: Desplegable[] }} DefFiltro
 * @typedef {{ texto: string, sel: Record<string, string> }} EstadoFiltro
 */

/** @param {EstadoFiltro} e */
export function filtroActivo(e) {
  return !!normalizar(e.texto) || Object.values(e.sel).some((v) => v !== '');
}

/**
 * Lo que queda visible. Un desplegable en '' no filtra.
 * @template T @param {T[]} items @param {DefFiltro} def @param {EstadoFiltro} e @returns {T[]}
 */
export function aplicarFiltro(items, def, e) {
  const sel = (def.desplegables || []).filter((d) => (e.sel[d.clave] ?? '') !== '');
  // Un valor que es una lista (los roles de un usuario) coincide si contiene lo elegido.
  const cumple = (/** @type {unknown} */ v, /** @type {string} */ elegido) =>
    Array.isArray(v) ? v.map(String).includes(elegido) : String(v ?? '') === elegido;
  return items.filter((x) => sel.every((d) => cumple(d.valor(x), e.sel[d.clave])) && coincide(def.buscarEn(x), e.texto));
}

/** «12 de 48». @param {number} visibles @param {number} total */
export function textoCuenta(visibles, total) {
  return `${visibles} de ${total}`;
}

/**
 * Para el editor: dónde está cada coincidencia en un texto, en letras del original (no en las del
 * texto normalizado), para resaltarla.
 * @param {string} texto @param {string} buscado @returns {[number, number][]}
 */
export function tramos(texto, buscado) {
  const palabras = normalizar(buscado).split(/\s+/).filter(Boolean);
  if (!palabras.length) return [];
  const letras = [...String(texto ?? '')];
  const plano = letras.map((c) => c.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase());
  // dueño[i]: de qué letra del original sale el carácter i del texto plano.
  /** @type {number[]} */ const dueno = [];
  plano.forEach((p, k) => { for (let j = 0; j < p.length; j++) dueno.push(k); });
  const unido = plano.join('');
  /** @type {[number, number][]} */ const r = [];
  for (const p of palabras) {
    for (let i = unido.indexOf(p); i >= 0; i = unido.indexOf(p, i + p.length)) r.push([dueno[i], dueno[i + p.length - 1] + 1]);
  }
  r.sort((x, y) => x[0] - y[0]);
  /** @type {[number, number][]} */ const juntos = [];
  for (const t of r) {
    const u = juntos[juntos.length - 1];
    if (u && t[0] <= u[1]) u[1] = Math.max(u[1], t[1]); else juntos.push([t[0], t[1]]);
  }
  return juntos;
}

/**
 * El texto escapado, con cada coincidencia en <mark>.
 * @param {string} texto @param {string} buscado @param {(s: string) => string} escapar
 */
export function resaltar(texto, buscado, escapar) {
  const letras = [...String(texto ?? '')];
  let html = '', i = 0;
  for (const [a, b] of tramos(texto, buscado)) {
    html += escapar(letras.slice(i, a).join('')) + '<mark>' + escapar(letras.slice(a, b).join('')) + '</mark>';
    i = b;
  }
  return html + escapar(letras.slice(i).join(''));
}
