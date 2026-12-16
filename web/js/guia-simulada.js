// @ts-check
/**
 * C58: la guía simulada. Qué propiedades usa el cuestionario (gemelo de `claves_guia` en
 * invoke/dominio/cuestionario.py, regla 9; la batería tests/compartidos/claves_guia.json lo prueba
 * desde los dos lados) y el cuadro de cantidades por valor de la simulación (R58.1, R58.2).
 * Sin DOM.
 */

export const RESERVADAS_GUIA = ['estrato', 'area'];
const LLAVE = /\{([^{}]*)\}/g;
const REF_GUIA = /^guia\.([a-z][a-z0-9_]*)$/;

/** Cada texto que el puesto muestra con referencias, en el orden de `textos` (Python). @param {any} d */
function* textos(d) {
  const pres = d.presentacion || {};
  for (const k of ['texto', 'ayuda']) if (pres[k]) yield pres[k];
  for (const b of d.bloques || []) {
    for (const p of b.pantallas || []) {
      for (const k of ['texto', 'ayuda']) if (p[k]) yield p[k];
      for (const q of p.preguntas || []) {
        for (const k of ['texto', 'ayuda']) if (q[k]) yield q[k];
        for (const o of q.opciones || []) if (o.texto) yield o.texto;
        for (const f of q.filas || []) if (f.texto) yield f.texto;
        for (const c of q.columnas || []) {
          if (c.texto) yield c.texto;
          for (const o of c.opciones || []) if (o.texto) yield o.texto;
        }
      }
    }
  }
}

/** Las expresiones, en el orden de `_condiciones` (Python). @param {any} d */
function* condiciones(d) {
  for (const b of d.bloques || []) {
    if ('mostrar_si' in b) yield b.mostrar_si;
    if (b.repetir && typeof b.repetir.veces === 'object' && b.repetir.veces !== null) yield b.repetir.veces;
    for (const p of b.pantallas || []) {
      if ('mostrar_si' in p) yield p.mostrar_si;
      for (const r of p.siguiente || []) if ('si' in r) yield r.si;
      for (const v of p.validaciones || []) yield v.si;
      for (const q of p.preguntas || []) {
        if ('mostrar_si' in q) yield q.mostrar_si;
        if ('expresion' in q) yield q.expresion;
        if (typeof q.filas_veces === 'object' && q.filas_veces !== null) yield q.filas_veces;
        for (const o of [...(q.opciones || []), ...(q.filas || [])]) if ('mostrar_si' in o) yield o.mostrar_si;
        for (const c of q.columnas || []) if ('mostrar_si' in c) yield c.mostrar_si;
      }
    }
  }
}

/** Propiedades de guía que lee una expresión. @param {any} e @param {Set<string>} out */
function propiedades(e, out) {
  if (e && typeof e === 'object' && !Array.isArray(e)) {
    if (typeof e.guia === 'string') out.add(e.guia);
    for (const a of e.args || []) propiedades(a, out);
  }
  return out;
}

/**
 * Las propiedades del catálogo que el cuestionario cita, en textos, condiciones o precargas, en orden
 * de aparición, sin las reservadas.
 * @param {any} definicion @returns {string[]}
 */
export function clavesGuia(definicion) {
  /** @type {Set<string>} */ const vistas = new Set();
  for (const t of textos(definicion)) {
    for (const m of String(t).matchAll(LLAVE)) {
      const g = REF_GUIA.exec(m[1]);
      if (g) vistas.add(g[1]);
    }
  }
  for (const e of condiciones(definicion)) {
    for (const c of [...propiedades(e, new Set())].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0))) vistas.add(c);
  }
  /** @type {Set<string>} */ const vistasQ = new Set();
  for (const b of definicion.bloques || []) {
    for (const p of b.pantallas || []) {
      for (const q of p.preguntas || []) {
        if (vistasQ.has(q.id)) continue;
        vistasQ.add(q.id);
        if (q.precargar && 'guia' in q.precargar) vistas.add(q.precargar.guia);
      }
    }
  }
  return [...vistas].filter((k) => !RESERVADAS_GUIA.includes(k));
}

// ───────────────────────────── el cuadro (R58.1) ─────────────────────────────

/**
 * @typedef {{valor?: string, texto?: string, desde?: number, hasta?: number, sin_valor?: boolean, n: number}} Fila
 * @typedef {{tipo: 'categorica' | 'numerica' | 'texto', filas: Fila[], aviso?: string}} Propiedad
 */

/**
 * R58.1: reparte un total en enteros proporcionales a unos pesos, por el resto mayor (a igual resto,
 * la fila de más arriba). Suma exactamente `total`.
 * @param {number[]} pesos @param {number} total
 */
export function proporcional(pesos, total) {
  const suma = pesos.reduce((a, b) => a + Math.max(0, b), 0);
  if (!pesos.length) return [];
  if (suma <= 0) {
    const base = pesos.map(() => 0);
    base[base.length - 1] = total;
    return base;
  }
  const exactos = pesos.map((p) => (Math.max(0, p) * total) / suma);
  const enteros = exactos.map(Math.floor);
  let faltan = total - enteros.reduce((a, b) => a + b, 0);
  const orden = exactos.map((x, i) => [x - Math.floor(x), i]).sort((a, b) => b[0] - a[0] || a[1] - b[1]);
  for (const [, i] of orden) { if (faltan <= 0) break; enteros[i]++; faltan--; }
  return enteros;
}

/** R58.1: al cambiar N, las cantidades se reescalan manteniendo las proporciones. @param {Record<string, Propiedad>} cuadro @param {number} n */
export function reescalar(cuadro, n) {
  /** @type {Record<string, Propiedad>} */ const out = {};
  for (const [k, p] of Object.entries(cuadro)) {
    const ns = proporcional(p.filas.map((f) => f.n), n);
    out[k] = { ...p, filas: p.filas.map((f, i) => ({ ...f, n: ns[i] })) };
  }
  return out;
}

/**
 * El cuadro inicial: por cada propiedad que el cuestionario usa, según su tipo en el catálogo. Una
 * categórica, una fila por categoría activa más «sin valor»; una numérica, un tramo más «sin valor»;
 * un texto, solo «sin valor» (los valores se escriben a mano). Todo empieza en «sin valor».
 * Una propiedad que no está en el catálogo, o desactivada, va con aviso (como en C13).
 * @param {string[]} claves @param {any[]} catalogo @param {number} n
 * @returns {Record<string, Propiedad>}
 */
export function cuadroInicial(claves, catalogo, n) {
  /** @type {Record<string, Propiedad>} */ const out = {};
  for (const clave of claves) {
    const c = catalogo.find((x) => x.clave === clave);
    const sin = { sin_valor: true, n };
    if (!c) { out[clave] = { tipo: 'texto', filas: [sin], aviso: `la propiedad de guía «${clave}» no existe en el catálogo` }; continue; }
    const aviso = c.activa === false ? `la propiedad de guía «${clave}» está desactivada` : undefined;
    if (c.tipo === 'categorica') {
      const cats = (c.categorias || []).filter((/** @type {any} */ x) => x.activa !== false);
      out[clave] = { tipo: 'categorica', filas: [...cats.map((/** @type {any} */ x) => ({ valor: x.clave, texto: x.etiqueta, n: 0 })), sin], aviso };
    } else if (c.tipo === 'numerica') {
      out[clave] = { tipo: 'numerica', filas: [{ desde: 0, hasta: 100, n: 0 }, sin], aviso };
    } else {
      out[clave] = { tipo: 'texto', filas: [sin], aviso };
    }
  }
  return out;
}

/**
 * R58.1: lo que está mal en una propiedad del cuadro, o '' si suma N y cada fila es válida.
 * @param {Propiedad} p @param {number} n
 */
export function problemaPropiedad(p, n) {
  const suma = p.filas.reduce((a, f) => a + (Math.trunc(Number(f.n)) || 0), 0);
  if (p.filas.some((f) => !Number.isInteger(Number(f.n)) || Number(f.n) < 0)) return 'Las cantidades son enteros desde 0.';
  if (p.tipo === 'numerica' && p.filas.some((f) => !f.sin_valor && (!Number.isFinite(Number(f.desde)) || !Number.isFinite(Number(f.hasta)) || Number(f.hasta) < Number(f.desde)))) {
    return 'Cada tramo va de un número a otro mayor o igual.';
  }
  if (p.tipo === 'texto' && p.filas.some((f) => !f.sin_valor && !String(f.valor ?? '').trim())) return 'Escribí el valor de cada fila.';
  if (suma < n) return `Faltan ${n - suma} para llegar a ${n}.`;
  if (suma > n) return `Sobran ${suma - n}: tienen que sumar ${n}.`;
  return '';
}

/** Lo que se manda al simulador: sin avisos ni filas en cero. @param {Record<string, Propiedad>} cuadro */
export function paraSimular(cuadro) {
  /** @type {Record<string, any>} */ const out = {};
  for (const [k, p] of Object.entries(cuadro)) {
    out[k] = { tipo: p.tipo, filas: p.filas.filter((f) => Number(f.n) > 0).map((f) => {
      const x = /** @type {any} */ ({ n: Math.trunc(Number(f.n)) });
      if (f.sin_valor) x.sin_valor = true;
      else if (p.tipo === 'numerica') { x.desde = Math.trunc(Number(f.desde)); x.hasta = Math.trunc(Number(f.hasta)); }
      else { x.valor = String(f.valor); if (f.texto) x.texto = f.texto; }
      return x;
    }) };
  }
  return out;
}

/**
 * R58.2: el cuadro a partir de la guía real (la API devuelve las cantidades reales), escalado a N.
 * @param {Record<string, {tipo: string, filas: Fila[]}>} real @param {Record<string, Propiedad>} cuadro @param {number} n
 */
export function desdeReal(real, cuadro, n) {
  /** @type {Record<string, Propiedad>} */ const out = { ...cuadro };
  for (const k of Object.keys(cuadro)) {
    const r = real[k];
    if (!r || !r.filas.length) continue;
    out[k] = { ...cuadro[k], tipo: /** @type {any} */ (r.tipo), filas: r.filas.map((f) => ({ ...f })) };
    const ns = proporcional(r.filas.map((f) => f.n), n);
    out[k].filas.forEach((f, i) => { f.n = ns[i]; });
  }
  return out;
}

/**
 * R58.5: la guía de la vista previa, de lo elegido (clave → valor, '' es «sin valor»).
 * @param {Record<string, string>} elegido @param {any[]} catalogo
 * @returns {{guia: Record<string, any>, textos: Record<string, string>}}
 */
export function guiaElegida(elegido, catalogo) {
  /** @type {Record<string, any>} */ const guia = {};
  /** @type {Record<string, string>} */ const txt = {};
  for (const [clave, v] of Object.entries(elegido)) {
    if (v === '' || v === undefined || v === null) continue;
    const c = catalogo.find((x) => x.clave === clave);
    if (c?.tipo === 'numerica') {
      const n = Number(v);
      if (!Number.isFinite(n)) continue;
      guia[clave] = n; txt[clave] = String(v);
    } else if (c?.tipo === 'categorica') {
      const cat = (c.categorias || []).find((/** @type {any} */ x) => x.clave === v);
      guia[clave] = v; txt[clave] = cat?.etiqueta ?? v;
    } else {
      guia[clave] = v; txt[clave] = v;
    }
  }
  return { guia, textos: txt };
}

/** @param {unknown} s */
const escHtml = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => /** @type {Record<string, string>} */ ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

/**
 * R58.5: el selector «Guía del caso»: un control por propiedad que el cuestionario usa (categoría,
 * número o texto; vacío es «sin valor»). Cada control lleva `data-guia="clave"`. Lo usan la vista
 * previa del editor y el link de prueba (C59).
 * @param {string[]} claves @param {any[]} catalogo @param {Record<string, string>} elegido
 */
export function htmlSelectorGuia(claves, catalogo, elegido) {
  return claves.map((clave) => {
    const c = catalogo.find((x) => x.clave === clave);
    const v = elegido[clave] ?? '';
    const rotulo = `${escHtml(c?.etiqueta ?? clave)} <span class="mono small muted">guia.${escHtml(clave)}</span>`;
    let control;
    if (c?.tipo === 'categorica') {
      const cats = (c.categorias || []).filter((/** @type {any} */ x) => x.activa !== false);
      control = `<select class="fselect" data-guia="${escHtml(clave)}"><option value="">(sin valor)</option>${cats.map((/** @type {any} */ x) =>
        `<option value="${escHtml(x.clave)}" ${x.clave === v ? 'selected' : ''}>${escHtml(x.etiqueta)}</option>`).join('')}</select>`;
    } else if (c?.tipo === 'numerica') {
      control = `<input type="number" class="finput" data-guia="${escHtml(clave)}" value="${escHtml(v)}" placeholder="(sin valor)">`;
    } else {
      control = `<input type="text" class="finput" data-guia="${escHtml(clave)}" value="${escHtml(v)}" placeholder="(sin valor)">`;
    }
    return `<div class="form-group"><label>${rotulo}</label>${control}${c ? '' : `<div class="field-hint field-error">No está en el catálogo activo.</div>`}</div>`;
  }).join('');
}
