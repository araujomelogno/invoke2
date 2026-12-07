// @ts-check
/**
 * Gráficos del tablero de operativos, dibujados a mano en SVG
 * (specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md, «Cómo»).
 *
 * Funciones puras: reciben números y devuelven el texto del SVG. Sin DOM, sin
 * dependencias, sin paso de build; se prueban con node --test.
 *
 * Los colores son los del sistema (equipos.css) y se escriben como variables CSS,
 * así el gráfico sigue el tema de la página.
 */

const COLOR = {
  serie: 'var(--orange)',
  objetivo: 'var(--dark)',
  barra: 'var(--blue)',
  suave: 'var(--gray-light)',
  texto: 'var(--gray)',
  alerta: 'var(--red)',
};

/** @param {any} s */
export function escapar(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => /** @type {Record<string,string>} */ ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
}

/** Redondea a 2 decimales para que el SVG no cargue ruido de coma flotante. @param {number} v */
const r2 = (v) => Math.round(v * 100) / 100;

/**
 * Escala lineal [d0, d1] → [r0, r1].
 * @param {number} d0 @param {number} d1 @param {number} r0 @param {number} r1
 * @returns {(v: number) => number}
 */
export function escala(d0, d1, r0, r1) {
  if (d1 === d0) return () => r2((r0 + r1) / 2);
  return (v) => r2(r0 + ((v - d0) / (d1 - d0)) * (r1 - r0));
}

/** Un máximo "redondo" para el eje: 1, 2, 2,5 o 5 por potencia de 10. @param {number} v */
export function techo(v) {
  if (!(v > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 2.5, 5, 10]) if (v <= m * p) return m * p;
  return 10 * p;
}

/** @param {number} ancho @param {number} alto @param {string} titulo @param {string} cuerpo */
function lienzo(ancho, alto, titulo, cuerpo) {
  return `<svg class="grafico" viewBox="0 0 ${ancho} ${alto}" width="100%" role="img" aria-label="${escapar(titulo)}" ` +
    `preserveAspectRatio="xMidYMin meet" style="font-family:inherit;font-size:11px;max-width:${ancho}px;display:block"><title>${escapar(titulo)}</title>${cuerpo}</svg>`;
}

/** Fecha AAAA-MM-DD → «dd/mm». @param {string} d */
export function diaCorto(d) {
  const [, m, dd] = String(d).slice(0, 10).split('-');
  return `${dd}/${m}`;
}

/**
 * Completas por día (barras) y acumuladas (línea) contra el objetivo (línea punteada).
 * @param {{dia: string, completas: number, acumuladas: number}[]} serie
 * @param {number|null} objetivo
 * @param {{ancho?: number, alto?: number}} [o]
 */
export function completasContraObjetivo(serie, objetivo, o = {}) {
  const ancho = o.ancho ?? 720, alto = o.alto ?? 240, m = { i: 40, d: 12, s: 14, b: 28 };
  if (!serie.length) return lienzo(ancho, alto, 'Completas', `<text x="${ancho / 2}" y="${alto / 2}" text-anchor="middle" fill="${COLOR.texto}">Sin días en el período</text>`);
  const maxY = techo(Math.max(objetivo ?? 0, ...serie.map((s) => s.acumuladas), 1));
  const y = escala(0, maxY, alto - m.b, m.s);
  const paso = (ancho - m.i - m.d) / serie.length;
  const xc = (/** @type {number} */ i) => r2(m.i + paso * (i + 0.5));
  let c = '';
  for (const v of [0, maxY / 2, maxY]) {
    c += `<line x1="${m.i}" x2="${ancho - m.d}" y1="${y(v)}" y2="${y(v)}" stroke="${COLOR.suave}"/>` +
      `<text x="${m.i - 6}" y="${y(v) + 4}" text-anchor="end" fill="${COLOR.texto}">${v}</text>`;
  }
  const ancho_b = Math.max(2, r2(paso * 0.6));
  serie.forEach((s, i) => {
    const h = r2(y(0) - y(Math.max(0, s.completas)));
    c += `<rect class="barra-dia" x="${r2(xc(i) - ancho_b / 2)}" y="${r2(y(0) - h)}" width="${ancho_b}" height="${h}" fill="${COLOR.barra}" opacity="0.35">` +
      `<title>${escapar(diaCorto(s.dia))}: ${s.completas} completas (acumuladas ${s.acumuladas})</title></rect>`;
  });
  const cada = Math.max(1, Math.ceil(serie.length / 10));
  serie.forEach((s, i) => {
    if (i % cada === 0 || i === serie.length - 1) c += `<text x="${xc(i)}" y="${alto - 10}" text-anchor="middle" fill="${COLOR.texto}">${escapar(diaCorto(s.dia))}</text>`;
  });
  if (objetivo) {
    c += `<line class="objetivo" x1="${m.i}" x2="${ancho - m.d}" y1="${y(objetivo)}" y2="${y(objetivo)}" stroke="${COLOR.objetivo}" stroke-dasharray="5 4"/>` +
      `<text x="${ancho - m.d}" y="${y(objetivo) - 5}" text-anchor="end" fill="${COLOR.objetivo}">objetivo ${objetivo}</text>`;
  }
  const pts = serie.map((s, i) => `${xc(i)},${y(s.acumuladas)}`).join(' ');
  c += `<polyline class="acumuladas" points="${pts}" fill="none" stroke="${COLOR.serie}" stroke-width="2.5"/>`;
  return lienzo(ancho, alto, 'Completas acumuladas contra el objetivo', c);
}

/**
 * Barras horizontales de tasas (por franja, por ejemplo). Una tasa sin base suficiente
 * (regla de los 30 casos: `porcentaje` falso) no se dibuja como barra: se escribe «x de y».
 * @param {{etiqueta: string, tasa: {valor: number|null, texto: string, porcentaje: boolean}}[]} filas
 * @param {{ancho?: number, max?: number, referencia?: number|null}} [o]  referencia: línea vertical (p. ej. el objetivo de abandono)
 */
export function barrasTasa(filas, o = {}) {
  const ancho = o.ancho ?? 560, fila = 26, m = { i: 110, d: 120, s: 6 };
  const alto = m.s * 2 + fila * Math.max(1, filas.length);
  const max = o.max ?? Math.max(0.05, ...filas.map((f) => (f.tasa.porcentaje && f.tasa.valor != null ? f.tasa.valor : 0)), o.referencia ?? 0);
  const x = escala(0, max, m.i, ancho - m.d);
  let c = '';
  filas.forEach((f, i) => {
    const yy = m.s + i * fila;
    c += `<text x="${m.i - 8}" y="${yy + 17}" text-anchor="end" fill="${COLOR.texto}">${escapar(f.etiqueta)}</text>`;
    if (f.tasa.porcentaje && f.tasa.valor != null) {
      c += `<rect class="barra" x="${m.i}" y="${yy + 5}" width="${r2(x(f.tasa.valor) - m.i)}" height="${fila - 10}" fill="${COLOR.barra}">` +
        `<title>${escapar(f.etiqueta)}: ${escapar(f.tasa.texto)}</title></rect>`;
      c += `<text x="${r2(x(f.tasa.valor) + 6)}" y="${yy + 17}" fill="${COLOR.objetivo}">${escapar(f.tasa.texto)}</text>`;
    } else {
      c += `<text class="sin-base" x="${m.i}" y="${yy + 17}" fill="${COLOR.texto}" font-style="italic">${escapar(f.tasa.texto)}</text>`;
    }
  });
  if (o.referencia != null) {
    c += `<line class="referencia" x1="${x(o.referencia)}" x2="${x(o.referencia)}" y1="${m.s}" y2="${alto - m.s}" stroke="${COLOR.alerta}" stroke-dasharray="4 3"/>`;
  }
  return lienzo(ancho, alto, 'Tasas', c);
}

/**
 * N vigente del pacer en el tiempo, como escalones: horizontal hasta el ajuste,
 * vertical en el ajuste. Nunca se interpola entre dos valores (no hay diagonales).
 * Cada escalón tiene su marca con el motivo del pacer_ajuste en el <title>.
 * @param {{desde: string, hasta: string, inicial: number,
 *          escalones: {t: string, n: number, n_anterior?: number|null, motivo: string, origen: string}[]}} n
 * @param {{ancho?: number, alto?: number, formatoHora?: (t: string) => string}} [o]
 */
export function escalonesN(n, o = {}) {
  const ancho = o.ancho ?? 720, alto = o.alto ?? 200, m = { i: 40, d: 12, s: 14, b: 26 };
  const fmt = o.formatoHora ?? ((/** @type {string} */ t) => String(t).slice(0, 16).replace('T', ' '));
  const t0 = Date.parse(n.desde), t1 = Date.parse(n.hasta);
  const valores = [n.inicial, ...n.escalones.map((e) => e.n)];
  const minY = Math.max(0, Math.floor(Math.min(...valores) - 0.5)), maxY = Math.ceil(Math.max(...valores) + 0.5);
  const x = escala(t0, t1, m.i, ancho - m.d), y = escala(minY, maxY, alto - m.b, m.s);
  let c = '';
  for (const v of [minY, (minY + maxY) / 2, maxY]) {
    c += `<line x1="${m.i}" x2="${ancho - m.d}" y1="${y(v)}" y2="${y(v)}" stroke="${COLOR.suave}"/>` +
      `<text x="${m.i - 6}" y="${y(v) + 4}" text-anchor="end" fill="${COLOR.texto}">${r2(v)}</text>`;
  }
  // Camino solo con M, H y V: escalón puro.
  let d = `M${x(t0)} ${y(n.inicial)}`;
  for (const e of n.escalones) d += ` H${x(Date.parse(e.t))} V${y(e.n)}`;
  d += ` H${x(t1)}`;
  c += `<path class="escalones" d="${d}" fill="none" stroke="${COLOR.serie}" stroke-width="2.5"/>`;
  for (const e of n.escalones) {
    const quien = e.origen === 'supervisor' ? 'supervisor' : e.origen === 'pacer' ? 'pacer' : e.origen || '—';
    c += `<circle class="ajuste ajuste-${escapar(quien)}" cx="${x(Date.parse(e.t))}" cy="${y(e.n)}" r="4.5" ` +
      `fill="${e.origen === 'supervisor' ? COLOR.objetivo : COLOR.serie}">` +
      `<title>${escapar(fmt(e.t))} · N ${e.n_anterior ?? '—'} → ${e.n} (${escapar(quien)}): ${escapar(e.motivo || 'sin motivo registrado')}</title></circle>`;
  }
  c += `<text x="${m.i}" y="${alto - 8}" fill="${COLOR.texto}">${escapar(fmt(n.desde))}</text>` +
    `<text x="${ancho - m.d}" y="${alto - 8}" text-anchor="end" fill="${COLOR.texto}">${escapar(fmt(n.hasta))}</text>`;
  return lienzo(ancho, alto, 'N vigente del discador', c);
}

/**
 * Grilla día × franja del abandono real (las celdas sin base suficiente van en gris
 * con «x de y»), para ver cuándo se abandona.
 * @param {{dia: string, franja: string, abandono: {real: {valor: number|null, texto: string, porcentaje: boolean}}}[]} celdas
 * @param {string[]} franjas
 * @param {number} objetivo  proporción (0,03 = 3 %)
 * @param {Record<string, string>} [etiquetas]  nombre a mostrar de cada franja
 */
export function grillaAbandono(celdas, franjas, objetivo, etiquetas = {}) {
  const dias = [...new Set(celdas.map((c) => String(c.dia).slice(0, 10)))].sort();
  const cw = 64, ch = 24, m = { i: 110, s: 22 };
  const ancho = m.i + cw * Math.max(1, dias.length) + 8, alto = m.s + ch * Math.max(1, franjas.length) + 6;
  let c = '';
  dias.forEach((d, j) => { c += `<text x="${m.i + cw * j + cw / 2}" y="14" text-anchor="middle" fill="${COLOR.texto}">${escapar(diaCorto(d))}</text>`; });
  franjas.forEach((f, i) => {
    c += `<text x="${m.i - 8}" y="${m.s + ch * i + 16}" text-anchor="end" fill="${COLOR.texto}">${escapar(etiquetas[f] ?? f)}</text>`;
    dias.forEach((d, j) => {
      const celda = celdas.find((x) => String(x.dia).slice(0, 10) === d && x.franja === f);
      if (!celda) return;
      const t = celda.abandono.real;
      const fondo = !t.porcentaje || t.valor == null ? COLOR.suave : t.valor > objetivo ? 'var(--red-light)' : 'var(--green-light)';
      c += `<rect x="${m.i + cw * j + 1}" y="${m.s + ch * i + 1}" width="${cw - 2}" height="${ch - 2}" fill="${fondo}"><title>${escapar(diaCorto(d))} · ${escapar(f)}: ${escapar(t.texto)}</title></rect>` +
        `<text x="${m.i + cw * j + cw / 2}" y="${m.s + ch * i + 16}" text-anchor="middle" fill="${COLOR.objetivo}">${escapar(t.texto)}</text>`;
    });
  });
  return lienzo(ancho, alto, 'Abandono real por día y franja', c);
}
