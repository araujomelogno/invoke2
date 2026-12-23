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

// ───────────────────────────── C88: el cuadro guardado con el borrador ─────────────────────────────

/**
 * Lo que se guarda con el borrador (cuestionario.cuadro_guia, R88.1): N y las filas de cada propiedad.
 * @typedef {{n: number, propiedades: Record<string, {tipo: 'categorica' | 'numerica' | 'texto', filas: Fila[]}>}} CuadroGuardado
 */

/**
 * Los topes con que el servidor acepta un cuadro (`_problema_cuadro` en invoke/servicios/cuestionarios.py;
 * tests/test_c81_c89.py comprueba que son los mismos). El cuadro viaja en el mismo guardado que la
 * definición (R88.3): uno que el servidor rechaza no deja guardar el borrador.
 */
export const MAX_PROPIEDADES_CUADRO = 200;
export const MAX_FILAS_CUADRO = 500;
export const MAX_BYTES_CUADRO = 200 * 1024;

/**
 * El JSON como lo escribe json.dumps de Python con sus separadores de siempre («, » y «: »): es lo que el
 * servidor mide contra MAX_BYTES_CUADRO. @param {any} x @returns {string}
 */
function jsonComoPython(x) {
  if (Array.isArray(x)) return `[${x.map(jsonComoPython).join(', ')}]`;
  if (x && typeof x === 'object') return `{${Object.entries(x).map(([k, v]) => `${JSON.stringify(k)}: ${jsonComoPython(v)}`).join(', ')}}`;
  return JSON.stringify(x);
}

/**
 * Por qué el servidor no aceptaría este cuadro guardado, o '' si lo acepta. Solo los topes: la forma la
 * arma cuadroParaGuardar. @param {CuadroGuardado} g
 */
export function problemaCuadroGuardado(g) {
  const props = Object.entries(g.propiedades);
  if (props.length > MAX_PROPIEDADES_CUADRO) return `usa más de ${MAX_PROPIEDADES_CUADRO} propiedades de guía`;
  for (const [k, p] of props) {
    if (p.filas.length > MAX_FILAS_CUADRO) return `«${k}» tiene más de ${MAX_FILAS_CUADRO} filas con cantidades`;
  }
  if (new TextEncoder().encode(jsonComoPython(g)).length > MAX_BYTES_CUADRO) return `pesa más de ${MAX_BYTES_CUADRO / 1024} KB`;
  return '';
}

/**
 * R88.1: el cuadro con que se corrió, listo para guardar. En una categórica solo van las categorías con
 * cantidad y «sin valor»: las que están en cero las vuelve a poner cuadroDesdeGuardado desde el catálogo,
 * y guardarlas haría que una propiedad con 500 categorías o más diera un cuadro que el servidor rechaza.
 * Las filas de una numérica o de un texto se escribieron a mano y van todas. Los avisos de C13 no se
 * guardan porque salen del catálogo cada vez.
 * @param {Record<string, Propiedad>} cuadro @param {number} n @returns {CuadroGuardado}
 */
export function cuadroParaGuardar(cuadro, n) {
  /** @type {CuadroGuardado['propiedades']} */ const propiedades = {};
  for (const [k, p] of Object.entries(cuadro)) {
    const filas = p.tipo === 'categorica' ? p.filas.filter((f) => f.sin_valor || (Math.trunc(Number(f.n)) || 0) > 0) : p.filas;
    propiedades[k] = { tipo: p.tipo, filas: filas.map((f) => {
      const x = /** @type {Fila} */ ({ n: Math.trunc(Number(f.n)) || 0 });
      if (f.sin_valor) x.sin_valor = true;
      else if (p.tipo === 'numerica') { x.desde = Number(f.desde); x.hasta = Number(f.hasta); }
      else { x.valor = String(f.valor ?? ''); if (f.texto) x.texto = String(f.texto); }
      return x;
    }) };
  }
  return { n: Math.trunc(n), propiedades };
}

/** Dos cuadros guardados son el mismo (null es «sin cuadro»). @param {CuadroGuardado|null|undefined} a @param {CuadroGuardado|null|undefined} b */
export function mismoCuadro(a, b) {
  /** @param {any} x @returns {any} */
  const canon = (x) => (Array.isArray(x) ? x.map(canon) : x && typeof x === 'object'
    ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, canon(x[k])])) : x);
  return JSON.stringify(canon(a ?? null)) === JSON.stringify(canon(b ?? null));
}

/**
 * R88.1: el cuadro del diálogo a partir del guardado, propiedad por propiedad. Cada propiedad que el
 * cuestionario usa toma la guardada si su tipo sigue siendo el del catálogo (o 'texto', si ya no está
 * en el catálogo); si no, arranca con su cuadro inicial. En una categórica, la categoría que dejó de
 * estar activa sale con aviso y la nueva entra con 0: si ya no suma N, la fila dice cuánto falta
 * (R58.1). Lo guardado que el cuestionario ya no usa se ignora. Con otra N, se reescala.
 * Sin cuadro guardado es exactamente el cuadro inicial: la simulación se comporta como antes de C88.
 * @param {CuadroGuardado|null|undefined} guardado @param {string[]} claves @param {any[]} catalogo @param {number} n
 * @returns {Record<string, Propiedad>}
 */
export function cuadroDesdeGuardado(guardado, claves, catalogo, n) {
  const inicial = cuadroInicial(claves, catalogo, n);
  if (!guardado || !guardado.propiedades) return inicial;
  /** @type {Record<string, Propiedad>} */ const tomado = {};
  for (const k of claves) {
    const g = guardado.propiedades[k];
    const base = inicial[k];
    if (!g || g.tipo !== base.tipo || !Array.isArray(g.filas)) { tomado[k] = base; continue; }
    /** @type {Fila[]} */ let filas = g.filas.map((f) => ({ ...f }));
    /** @type {string[]} */ const avisos = base.aviso ? [base.aviso] : [];
    if (base.tipo === 'categorica') {
      const activas = new Map(base.filas.filter((f) => !f.sin_valor).map((f) => [String(f.valor), f]));
      const fuera = filas.filter((f) => !f.sin_valor && !activas.has(String(f.valor)));
      for (const f of fuera) avisos.push(`la categoría «${f.texto ?? f.valor}» ya no está activa: se sacó del cuadro`);
      const guardadas = new Map(filas.filter((f) => !f.sin_valor).map((f) => [String(f.valor), f]));
      const sin = filas.find((f) => f.sin_valor) ?? { sin_valor: true, n: 0 };
      // El orden y los textos son los del catálogo; las cantidades, las guardadas.
      filas = [...[...activas.values()].map((f) => ({ ...f, n: guardadas.get(String(f.valor))?.n ?? 0 })), { ...sin }];
    }
    tomado[k] = { tipo: base.tipo, filas, ...(avisos.length ? { aviso: avisos.join('. ') } : {}) };
  }
  if (Number(guardado.n) === n) return tomado;
  // Solo se reescala lo que vino guardado: el cuadro inicial ya está en N.
  const reescalado = reescalar(Object.fromEntries(claves.filter((k) => tomado[k] !== inicial[k]).map((k) => [k, tomado[k]])), n);
  return Object.fromEntries(claves.map((k) => [k, reescalado[k] ?? tomado[k]]));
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
