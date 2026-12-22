// @ts-check
/**
 * C83 (R40.5 → R83.1 a R83.5): la duración estimada y los avisos de fatiga del informe de la simulación.
 * Sin DOM, como guia-simulada.js: se prueba en node (tests/js/c81_c89.test.mjs).
 *
 * El simulador gemelo (simulador.js / simulador.py) deja en cada entrevista `duracion` = {palabras que lee
 * el encuestador, respuestas} y en el informe `lectura` (lo mismo por pantalla) y `fatiga` (grillas de
 * más de 10 filas y más de 3 abiertas seguidas). Acá se pasan a segundos con los dos valores del
 * informe (R83.2: 150 palabras por minuto y 5 s por respuesta, de fábrica) y se recalcula todo cuando se
 * cambian, sin volver a simular (R83.3). El aviso de más de 20 minutos depende de esos valores, así que
 * también se calcula acá.
 */
import { escapar as esc } from './formato.js';
import { MAX_ABIERTAS_SEGUIDAS, MAX_FILAS_GRILLA } from './simulador.js';

export const PALABRAS_POR_MINUTO = 150;
export const SEGUNDOS_POR_RESPUESTA = 5;
/** R83.4: un recorrido de más de esto avisa. */
export const MAX_MINUTOS = 20;
/** Cuántas pantallas se nombran en el aviso de recorridos largos y cuántas entrevistas se listan. */
const PANTALLAS_QUE_PESAN = 3;
const LARGAS_LISTADAS = 10;

/** @typedef {{duracion?: {palabras: number, respuestas: number}, numero: number, fin: number|null, rama?: string|null}} Entrevista */
/** @typedef {{n: number, mediana: number|null, p90: number|null}} Cifras */
/** @typedef {{disponible: boolean, motivo?: string, version?: number, completas?: number, mediana_s?: number, p90_s?: number}} Real */
/** @typedef {{tipo: 'grilla'|'abiertas'|'largo', texto: string}} Aviso */

/**
 * R83.2: los segundos de un recorrido. @param {Entrevista} e @param {number} [ppm] @param {number} [spr]
 */
export function segundos(e, ppm = PALABRAS_POR_MINUTO, spr = SEGUNDOS_POR_RESPUESTA) {
  const d = e.duracion ?? { palabras: 0, respuestas: 0 };
  return (d.palabras * 60) / ppm + d.respuestas * spr;
}

/**
 * Percentil con interpolación lineal: el mismo que percentile_cont de Postgres (la duración real) y que
 * PERCENTIL.INC de Excel. Sin datos, null. @param {number[]} xs @param {number} p entre 0 y 1
 */
export function cuantil(xs, p) {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const h = (s.length - 1) * p;
  const lo = Math.floor(h);
  return lo + 1 < s.length ? s[lo] + (h - lo) * (s[lo + 1] - s[lo]) : s[lo];
}

/** @param {number[]} xs @returns {Cifras} */
const cifras = (xs) => ({ n: xs.length, mediana: cuantil(xs, 0.5), p90: cuantil(xs, 0.9) });

/**
 * R83.1: mediana y percentil 90 de todos los recorridos y de los que terminaron en completa (fin 3), en
 * segundos. La real se compara contra la segunda: la real sale solo de completas.
 * @param {Entrevista[]} entrevistas @param {number} [ppm] @param {number} [spr]
 */
export function resumen(entrevistas, ppm = PALABRAS_POR_MINUTO, spr = SEGUNDOS_POR_RESPUESTA) {
  const todas = entrevistas.map((e) => segundos(e, ppm, spr));
  const completas = entrevistas.filter((e) => e.fin === 3).map((e) => segundos(e, ppm, spr));
  return { todas: cifras(todas), completas: cifras(completas) };
}

/**
 * R83.4: los recorridos de más de 20 minutos, del más largo al más corto, y las pantallas que más pesan en
 * la duración (minutos por entrevista, a partir de informe.lectura).
 * @param {any} res el informe de simular() @param {number} [ppm] @param {number} [spr]
 */
export function largas(res, ppm = PALABRAS_POR_MINUTO, spr = SEGUNDOS_POR_RESPUESTA) {
  const entrevistas = /** @type {Entrevista[]} */ (res.entrevistas)
    .map((e) => ({ numero: e.numero, minutos: segundos(e, ppm, spr) / 60, fin: e.fin, rama: e.rama ?? null }))
    .filter((e) => e.minutos > MAX_MINUTOS)
    .sort((a, b) => b.minutos - a.minutos || a.numero - b.numero);
  const pantallas = Object.entries(res.lectura ?? {})
    .map(([pantalla, l]) => ({ pantalla, minutos: ((l.palabras * 60) / ppm + l.respuestas * spr) / 60 / res.n }))
    .filter((p) => p.minutos > 0)
    .sort((a, b) => b.minutos - a.minutos || (a.pantalla < b.pantalla ? -1 : a.pantalla > b.pantalla ? 1 : 0))
    .slice(0, PANTALLAS_QUE_PESAN);
  return { entrevistas, pantallas };
}

/** Una cifra con coma decimal. @param {number} x @param {number} [dec] */
const num = (x, dec = 1) => x.toLocaleString('es-UY', { maximumFractionDigits: dec });

/** «12:05» (minutos y segundos). @param {number|null} s */
export function minSeg(s) {
  if (s === null || !Number.isFinite(s)) return '—';
  const t = Math.round(s);
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`;
}

/**
 * R83.4: los avisos de fatiga, cada uno diciendo dónde está el problema: qué grilla y en qué pantalla,
 * qué abiertas seguidas, y qué recorridos pasan de 20 minutos y qué pantallas pesan más.
 * @param {any} res @param {number} [ppm] @param {number} [spr] @returns {Aviso[]}
 */
export function avisosFatiga(res, ppm = PALABRAS_POR_MINUTO, spr = SEGUNDOS_POR_RESPUESTA) {
  /** @type {Aviso[]} */ const out = [];
  for (const g of res.fatiga?.grillas ?? []) {
    out.push({ tipo: 'grilla', texto: `La grilla ${g.pregunta} (pantalla ${g.pantalla}) muestra ${g.filas} filas, más de ${MAX_FILAS_GRILLA}: la vieron ${g.veces} de ${res.n} entrevistas.` });
  }
  for (const a of res.fatiga?.abiertas ?? []) {
    out.push({ tipo: 'abiertas', texto: `${a.preguntas} abiertas seguidas, más de ${MAX_ABIERTAS_SEGUIDAS}: de ${a.desde} a ${a.hasta} (desde la pantalla ${a.pantalla}), en ${a.veces} de ${res.n} entrevistas.` });
  }
  const l = largas(res, ppm, spr);
  if (l.entrevistas.length) {
    const max = l.entrevistas[0];
    const pesan = l.pantallas.map((p) => `${p.pantalla} (${num(p.minutos)} min por entrevista)`).join(', ');
    out.push({ tipo: 'largo', texto: `${l.entrevistas.length} ${l.entrevistas.length === 1 ? 'recorrido pasa' : 'recorridos pasan'} de ${MAX_MINUTOS} min (${num((100 * l.entrevistas.length) / res.n)} %); `
      + `el más largo es la entrevista ${max.numero} (${minSeg(max.minutos * 60)} min)`
      + `${l.entrevistas.length > 1 ? `; las más largas: ${l.entrevistas.slice(0, LARGAS_LISTADAS).map((e) => e.numero).join(', ')}` : ''}`
      + `${pesan ? `. Lo que más pesa: ${pesan}` : ''}.` });
  }
  return out;
}

/**
 * R83.1 y R83.5: la tabla de duración estimada (mediana y percentil 90 de todos los recorridos y de las
 * completas) con la real de la versión publicada al lado de las completas, si la hay. Sin real, la
 * columna no aparece y, si el servidor dijo por qué, se dice abajo.
 * @param {any} res @param {Real|null} real @param {number} [ppm] @param {number} [spr]
 */
export function htmlDuracion(res, real, ppm = PALABRAS_POR_MINUTO, spr = SEGUNDOS_POR_RESPUESTA) {
  const r = resumen(res.entrevistas, ppm, spr);
  const hayReal = !!real?.disponible;
  const cab = ['Recorridos', 'Entrevistas', 'Mediana', 'Percentil 90', ...(hayReal ? [`Real (v${real?.version}, ${real?.completas} ${real?.completas === 1 ? 'completa' : 'completas'})`] : [])];
  const fila = (/** @type {string} */ nombre, /** @type {Cifras} */ c, /** @type {string|null} */ extra) =>
    `<tr><td>${esc(nombre)}</td><td>${c.n}</td><td>${minSeg(c.mediana)}</td><td>${minSeg(c.p90)}</td>${hayReal ? `<td>${extra ?? ''}</td>` : ''}</tr>`;
  const realTxt = hayReal ? `mediana ${minSeg(real?.mediana_s ?? null)} · p90 ${minSeg(real?.p90_s ?? null)}` : null;
  return `<table class="tabla-sim" data-duracion><tr>${cab.map((c) => `<th>${esc(c)}</th>`).join('')}</tr>
    ${fila('Todos', r.todas, '')}${fila('Completas (fin 3)', r.completas, realTxt)}</table>
    <p class="small muted mb-0">En minutos:segundos. Palabras que lee el encuestador (el texto de la pantalla, las preguntas y las opciones que se leen; no la ayuda) a ${num(ppm)} por minuto, más ${num(spr)} s por respuesta.</p>
    ${!hayReal && real?.motivo ? `<p class="small muted mb-0">Duración real: ${esc(real.motivo)}</p>` : ''}`;
}

/** Los avisos de fatiga en HTML; sin avisos, «Ninguno». @param {Aviso[]} avisos */
export function htmlAvisos(avisos) {
  if (!avisos.length) return '<p class="muted">Ninguno.</p>';
  const rotulo = { grilla: 'Grilla larga', abiertas: 'Abiertas seguidas', largo: 'Recorridos largos' };
  return `<ul class="avisos-fatiga">${avisos.map((a) => `<li data-aviso="${a.tipo}"><b>${rotulo[a.tipo]}.</b> ${esc(a.texto)}</li>`).join('')}</ul>`;
}

/**
 * R83.3: lee los dos valores del informe. Devuelve null si alguno no sirve (las palabras por minuto
 * tienen que ser más que 0 y los segundos por respuesta, 0 o más).
 * @param {string} ppm @param {string} spr @returns {{ppm: number, spr: number} | null}
 */
export function leerValores(ppm, spr) {
  const p = Number(ppm), s = Number(spr);
  if (ppm.trim() === '' || spr.trim() === '' || !Number.isFinite(p) || !Number.isFinite(s) || p <= 0 || s < 0) return null;
  return { ppm: p, spr: s };
}
