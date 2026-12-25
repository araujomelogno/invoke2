// @ts-check
/**
 * El armador de condiciones (C14), sin DOM: el modelo que se edita, cómo va y vuelve del árbol de
 * expresiones y cómo se lee en castellano. La parte visual está en armador.js.
 *
 * Modelo:
 *   grupo     {tipo: 'grupo', conector: 'and'|'or', negado: boolean, hijos: (grupo|condicion)[]}
 *   condicion {tipo: 'cond', operando: {var: 'P1'} | {guia: 'clave'}, op: OP, valores: unknown[], cmp?: string}
 *
 * OP es uno de: == != < <= > >= entre in nin vacio contiene ncontiene cantidad. Cada uno se escribe
 * con los operadores del lenguaje de OPERADORES_ARMADOR, que son los que la base sabe evaluar en una
 * cuota (invoke.condicion_operadores(), SUBCONJUNTO_CUOTAS en Python: tests/test_c14.py los compara).
 *
 * Ida y vuelta: lo que el armador arma vuelve idéntico del JSON. Lo que no sabe representar (una
 * fórmula, un `si`, una comparación entre dos preguntas) desdeArbol lo devuelve como null y el
 * editor lo muestra como JSON, en solo lectura.
 */

/** Los operadores del lenguaje que el armador produce. */
import { filasEstaticas, opcionesEstaticas, preguntasEnOrden, referenciable, vueltasEstaticas } from './estructura.js';

export const OPERADORES_ARMADOR = ['!=', '<', '<=', '==', '>', '>=', 'and', 'cantidad', 'contiene', 'entre', 'in', 'not', 'or', 'vacio'];

/** Las columnas reservadas de la guía, que están en el caso y no en el catálogo. */
export const RESERVADAS = [
  { clave: 'estrato', etiqueta: 'Estrato' },
  { clave: 'area', etiqueta: 'Área' },
];

/**
 * Qué se le puede preguntar a cada tipo de operando, con la etiqueta que ve quien arma.
 * @type {Record<string, {op: string, etiqueta: string}[]>}
 */
export const OPERADORES_POR_TIPO = {
  categorica: [
    { op: '==', etiqueta: 'es' }, { op: '!=', etiqueta: 'no es' }, { op: 'in', etiqueta: 'es alguna de' },
    { op: 'nin', etiqueta: 'no es ninguna de' }, { op: 'vacio', etiqueta: 'está vacía' },
  ],
  numerica: [
    { op: '==', etiqueta: '=' }, { op: '!=', etiqueta: '≠' }, { op: '<', etiqueta: '<' }, { op: '<=', etiqueta: '≤' },
    { op: '>', etiqueta: '>' }, { op: '>=', etiqueta: '≥' }, { op: 'entre', etiqueta: 'entre' }, { op: 'vacio', etiqueta: 'está vacía' },
  ],
  texto: [
    { op: '==', etiqueta: 'es' }, { op: '!=', etiqueta: 'no es' }, { op: 'in', etiqueta: 'es alguna de' },
    { op: 'nin', etiqueta: 'no es ninguna de' }, { op: 'vacio', etiqueta: 'está vacía' },
  ],
  multiple: [
    { op: 'contiene', etiqueta: 'contiene' }, { op: 'ncontiene', etiqueta: 'no contiene' },
    { op: 'cantidad', etiqueta: 'cantidad elegida' }, { op: 'vacio', etiqueta: 'está vacía' },
  ],
  // C43, R43.2: solo en el cuestionario; una cuota no usa un ranking.
  ranking: [
    { op: 'en_posicion', etiqueta: 'tiene en la posición' }, { op: 'entre_primeras', etiqueta: 'tiene entre las primeras' },
    { op: 'vacio', etiqueta: 'está vacía' },
  ],
  // C42, R42.4: la rama A/B del caso.
  rama: [{ op: 'rama', etiqueta: 'es' }],
};

/** Los que el armador escribe solo en el cuestionario: no están en el subconjunto de las cuotas. */
export const OPERADORES_SOLO_CUESTIONARIO = ['en_posicion', 'entre_primeras'];
/** Los operadores con dos valores: la opción y la posición. */
const DE_POSICION = ['en_posicion', 'entre_primeras'];

export const COMPARADORES = [['==', '='], ['!=', '≠'], ['<', '<'], ['<=', '≤'], ['>', '>'], ['>=', '≥']];

/**
 * @typedef {{var: string} | {guia: string} | {iter: string} | {rama: true}} Ref
 * @typedef {{valor: string, etiqueta: string}} Opcion
 * @typedef {{ref: Ref, clave: string, etiqueta: string, tipo: string, opciones: Opcion[], origen: string}} Operando
 * @typedef {{tipo: 'cond', operando: Ref, op: string, valores: any[], cmp?: string}} Cond
 * @typedef {{tipo: 'grupo', conector: 'and'|'or', negado: boolean, hijos: (Grupo|Cond)[], simple?: boolean}} Grupo
 */

/** @param {Ref} r */
export const claveRef = (r) => ('var' in r ? `var:${r.var}` : 'guia' in r ? `guia:${r.guia}` : 'iter' in r ? `iter:${r.iter}` : 'rama');

/** Cómo se nombra una referencia que no está entre los operandos. @param {Ref} r */
export const nombreRef = (r) => ('var' in r ? r.var : 'guia' in r ? r.guia : 'iter' in r ? `vuelta (${r.iter})` : 'rama');

/** El tipo del armador para una celda o una pregunta. @param {string} t */
const tipoDe = (t) => (t === 'simple' ? 'categorica' : t === 'multiple' ? 'multiple' : ['numero', 'codigo', 'formula'].includes(t) ? 'numerica' : 'texto');

/**
 * Las variables de una pregunta, con su tipo para el armador y si una cuota las puede usar.
 * @param {any} def @param {any} q
 * @returns {{sufijo: string, detalle: string, tipo: string, opciones: Opcion[], cuota: boolean}[]}
 */
function variablesDe(def, q) {
  // C91 y C98: un enunciado no tiene valor y una oculta no se contesta: no son operandos (ni de una cuota).
  if (!referenciable(q)) return [];
  /** @param {any[]} xs */
  const ops = (xs) => xs.map((o) => ({ valor: String(o.codigo), etiqueta: o.texto || String(o.codigo) }));
  const propias = ops(['simple', 'multiple', 'ranking'].includes(q.tipo) ? opcionesEstaticas(def, q.id) : q.opciones ?? []);
  /** @type {{sufijo: string, detalle: string, tipo: string, opciones: Opcion[], cuota: boolean}[]} */ const r = [];
  const filas = ['grilla', 'suma', 'tabla'].includes(q.tipo) ? filasEstaticas(def, q) ?? [] : [];
  if (q.tipo === 'grilla') {
    const celda = q.tipo_celda ?? 'simple';
    for (const f of filas) {
      r.push({ sufijo: `.${f.codigo}`, detalle: f.texto || f.codigo, tipo: celda === 'multiple' ? 'multiple' : celda === 'simple' ? 'categorica' : tipoDe(celda),
        opciones: ['simple', 'multiple'].includes(celda) ? propias : [], cuota: celda !== 'multiple' });
    }
  } else if (q.tipo === 'suma') {
    for (const f of filas) r.push({ sufijo: `.${f.codigo}`, detalle: f.texto || f.codigo, tipo: 'numerica', opciones: [], cuota: false });
  } else if (q.tipo === 'tabla') {
    for (const f of filas) for (const c of q.columnas ?? []) {
      r.push({ sufijo: `.${f.codigo}.${c.id}`, detalle: `fila ${f.texto || f.codigo}, ${c.texto || c.id}`, tipo: tipoDe(c.tipo), opciones: ops(c.opciones ?? []), cuota: false });
    }
  } else if (q.tipo === 'ranking') {
    r.push({ sufijo: '', detalle: '', tipo: 'ranking', opciones: propias, cuota: false });
  } else {
    r.push({ sufijo: '', detalle: '', tipo: tipoDe(q.tipo), opciones: ['simple', 'multiple'].includes(q.tipo) ? propias : [], cuota: true });
  }
  if (q.tipo !== 'tabla' && opcionesEstaticas(def, q.id).some((/** @type {any} */ o) => o.otro)) {
    r.push({ sufijo: '.otro', detalle: 'especificar', tipo: 'texto', opciones: [], cuota: true });
  }
  return r;
}

/**
 * Los operandos que se pueden elegir: las preguntas del cuestionario, las propiedades activas del
 * catálogo y las reservadas. Con `cuota`, solo lo que una cuota puede contar (C43, C49: ni ranking,
 * ni suma, ni tabla, ni grilla múltiple; C38: las vueltas con su código, P6[3]).
 * @param {any} definicion @param {any[]} catalogo @param {{cuota?: boolean, bloque?: string}} [o]
 * @returns {Operando[]}
 */
export function operandos(definicion, catalogo, o = {}) {
  /** @type {Operando[]} */
  const r = [];
  const base = { origen: 'pregunta' };
  for (const { q, b } of preguntasEnOrden(definicion)) {
    const vueltas = b.repetir ? vueltasEstaticas(definicion, b) ?? [] : null;
    for (const v of variablesDe(definicion, q)) {
      if (o.cuota && !v.cuota) continue;
      const det = (/** @type {string} */ x) => (x ? ` (${x})` : '');
      if (!vueltas) {
        const id = q.id + v.sufijo;
        r.push({ ...base, ref: { var: id }, clave: id, etiqueta: id + det(v.detalle), tipo: v.tipo, opciones: v.opciones });
        continue;
      }
      // Dentro del bloque, P6 es la vuelta en curso; afuera, cada vuelta tiene su variable.
      if (!o.cuota) {
        const id = q.id + v.sufijo;
        r.push({ ...base, ref: { var: id }, clave: id, etiqueta: `${id}${det(v.detalle)} — en la vuelta en curso`, tipo: v.tipo, opciones: v.opciones });
      }
      for (const x of vueltas) {
        const id = `${q.id}[${x.codigo}]${v.sufijo}`;
        r.push({ ...base, ref: { var: id }, clave: id, etiqueta: `${id}${det([v.detalle, x.texto].filter(Boolean).join(', '))}`, tipo: v.tipo, opciones: v.opciones });
      }
    }
  }
  if (!o.cuota) {
    const repetido = (definicion?.bloques ?? []).find((/** @type {any} */ b) => b.id === o.bloque && b.repetir);
    const hayRepetidos = (definicion?.bloques ?? []).some((/** @type {any} */ b) => b.repetir);
    if (repetido || (!o.bloque && hayRepetidos)) {
      const vs = repetido ? vueltasEstaticas(definicion, repetido) ?? [] : [];
      r.push({ ...base, ref: { iter: 'codigo' }, clave: 'iter.codigo', etiqueta: 'Vuelta en curso (solo dentro de un bloque que se repite)', tipo: 'categorica',
        opciones: vs.map((x) => ({ valor: x.codigo, etiqueta: x.texto })) });
    }
    if (definicion?.ramas?.length) {
      r.push({ ...base, ref: { rama: true }, clave: 'rama', etiqueta: 'Rama', tipo: 'rama',
        opciones: definicion.ramas.map((/** @type {any} */ x) => ({ valor: x.id, etiqueta: x.id })) });
    }
  }
  for (const p of catalogo ?? []) {
    if (p.activa === false) continue;
    r.push({ ref: { guia: p.clave }, clave: p.clave, etiqueta: p.etiqueta, tipo: p.tipo, origen: 'guia',
      opciones: (p.categorias ?? []).filter((/** @type {any} */ c) => c.activa !== false)
        .map((/** @type {any} */ c) => ({ valor: c.clave, etiqueta: c.etiqueta })) });
  }
  for (const x of RESERVADAS) r.push({ ref: { guia: x.clave }, clave: x.clave, etiqueta: x.etiqueta, tipo: 'texto', origen: 'reservada', opciones: [] });
  return r;
}

/** @param {Operando[]} ops @param {Ref} ref */
export const buscarOperando = (ops, ref) => ops.find((o) => claveRef(o.ref) === claveRef(ref));

/**
 * Los operandos que coinciden con lo buscado, sin tildes ni mayúsculas.
 * @param {Operando[]} ops @param {string} q
 */
export function filtrarOperandos(ops, q) {
  const n = plano(q);
  if (!n) return ops;
  return ops.filter((o) => plano(`${o.clave} ${o.etiqueta}`).includes(n));
}

/** @param {string} s */
const plano = (s) => (s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();

// ───────────────────────────── modelo ─────────────────────────────

/** @returns {Grupo} */
export const grupoVacio = (raiz = false) => ({ tipo: 'grupo', conector: 'and', negado: false, hijos: [], ...(raiz ? { simple: true } : {}) });

/**
 * Una condición nueva sobre un operando, con el primer operador de su tipo.
 * @param {Operando} o @returns {Cond}
 */
export function condicionNueva(o) {
  const op = OPERADORES_POR_TIPO[o.tipo][0].op;
  return { tipo: 'cond', operando: o.ref, op, valores: valoresIniciales(o, op), ...(op === 'cantidad' ? { cmp: '>=' } : {}) };
}

/** Los valores con que arranca un operador. @param {Operando|undefined} o @param {string} op */
export function valoresIniciales(o, op) {
  if (op === 'vacio') return [];
  if (op === 'entre') return [null, null];
  if (['in', 'nin', 'contiene', 'ncontiene'].includes(op)) return [];
  if (op === 'cantidad') return [1];
  if (DE_POSICION.includes(op)) return [o?.opciones?.[0]?.valor ?? null, 1];
  if (op === 'rama') return [o?.opciones?.[0]?.valor ?? null];
  if (o?.opciones?.length && ['==', '!='].includes(op)) return [o.opciones[0].valor];
  return [o?.tipo === 'numerica' ? null : ''];
}

/** @param {unknown} v */
const esLiteral = (v) => v === null || ['string', 'number', 'boolean'].includes(typeof v);
/** @param {any} v @returns {v is Ref} */
const esRef = (v) => v && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).length === 1
  && (typeof v.var === 'string' || typeof v.guia === 'string' || typeof v.iter === 'string');
/** @param {any} e @param {string} op */
const es = (e, op) => e && typeof e === 'object' && !Array.isArray(e) && e.op === op && Array.isArray(e.args ?? []);
/** @param {any} e */
const args = (e) => e.args ?? [];

// ───────────────────────────── modelo → árbol ─────────────────────────────

/** @param {Ref} r */
const copiaRef = (r) => /** @type {Ref} */ ({ ...r });

/** @param {Cond} c @returns {any} */
function condAArbol(c) {
  const r = copiaRef(c.operando);
  const v = c.valores ?? [];
  switch (c.op) {
    case '==': case '!=': case '<': case '<=': case '>': case '>=': return { op: c.op, args: [r, v[0] ?? null] };
    case 'entre': return { op: 'entre', args: [r, v[0] ?? null, v[1] ?? null] };
    case 'in': return { op: 'in', args: [r, ...v] };
    case 'nin': return { op: 'not', args: [{ op: 'in', args: [r, ...v] }] };
    case 'vacio': return { op: 'vacio', args: [r] };
    case 'contiene': case 'ncontiene': {
      const una = v.length === 1 ? { op: 'contiene', args: [r, v[0]] }
        : { op: 'or', args: v.map((x) => ({ op: 'contiene', args: [copiaRef(c.operando), x] })) };
      return c.op === 'contiene' ? una : { op: 'not', args: [una] };
    }
    case 'cantidad': return { op: c.cmp ?? '>=', args: [{ op: 'cantidad', args: [r] }, v[0] ?? null] };
    case 'en_posicion': case 'entre_primeras': return { op: c.op, args: [r, v[0] ?? null, v[1] ?? null] };
    case 'rama': return { rama: v[0] ?? null };
    default: throw new Error(`operador del armador desconocido: ${c.op}`);
  }
}

/** @param {Grupo|Cond} n @returns {any} */
function nodoAArbol(n) {
  if (n.tipo === 'cond') return condAArbol(n);
  const g = { op: n.conector, args: n.hijos.map(nodoAArbol) };
  return n.negado ? { op: 'not', args: [g] } : g;
}

/**
 * El árbol de expresiones del modelo, o null si no hay ninguna condición. Un grupo raíz que nació
 * de una sola condición, y sigue teniendo una sola, se escribe como esa condición.
 * @param {Grupo} raiz
 */
export function aArbol(raiz) {
  if (!raiz.hijos.length) return null;
  if (raiz.hijos.length === 1 && !raiz.negado && raiz.simple) return nodoAArbol(raiz.hijos[0]);
  return nodoAArbol(raiz);
}

// ───────────────────────────── árbol → modelo ─────────────────────────────

/** Varios «contiene» sobre la misma pregunta, unidos con O: una sola condición con varias casillas. @param {any} e */
function contieneVarios(e) {
  if (!es(e, 'or') || args(e).length < 2) return null;
  const xs = args(e);
  if (!xs.every((x) => es(x, 'contiene') && args(x).length === 2 && esRef(args(x)[0]) && esLiteral(args(x)[1]))) return null;
  const k = claveRef(args(xs[0])[0]);
  if (!xs.every((x) => claveRef(args(x)[0]) === k)) return null;
  return { ref: copiaRef(args(xs[0])[0]), valores: xs.map((x) => args(x)[1]) };
}

/** @param {any} e @returns {Cond|null} */
function arbolACond(e) {
  if (!e || typeof e !== 'object' || Array.isArray(e)) return null;
  const a = args(e);
  const varios = contieneVarios(e);
  if (varios) return { tipo: 'cond', operando: varios.ref, op: 'contiene', valores: varios.valores };
  if (es(e, 'not') && a.length === 1) {
    const x = a[0];
    const v2 = contieneVarios(x);
    if (v2) return { tipo: 'cond', operando: v2.ref, op: 'ncontiene', valores: v2.valores };
    if (es(x, 'in') && args(x).length >= 2 && esRef(args(x)[0]) && args(x).slice(1).every(esLiteral)) {
      return { tipo: 'cond', operando: copiaRef(args(x)[0]), op: 'nin', valores: args(x).slice(1) };
    }
    if (es(x, 'contiene') && args(x).length === 2 && esRef(args(x)[0]) && esLiteral(args(x)[1])) {
      return { tipo: 'cond', operando: copiaRef(args(x)[0]), op: 'ncontiene', valores: [args(x)[1]] };
    }
    return null;
  }
  // Comparar contra null no lo escribe el armador (un valor vacío no se guarda): queda como expresión
  // avanzada y se conserva tal cual (R34.1), en vez de abrirse como una condición incompleta.
  if (['==', '!=', '<', '<=', '>', '>='].includes(e.op) && a.length === 2 && esLiteral(a[1]) && a[1] !== null) {
    if (esRef(a[0])) return { tipo: 'cond', operando: copiaRef(a[0]), op: e.op, valores: [a[1]] };
    if (es(a[0], 'cantidad') && args(a[0]).length === 1 && esRef(args(a[0])[0]) && Object.keys(a[0]).every((k) => k === 'op' || k === 'args')) {
      return { tipo: 'cond', operando: copiaRef(args(a[0])[0]), op: 'cantidad', cmp: e.op, valores: [a[1]] };
    }
    return null;
  }
  if (es(e, 'entre') && a.length === 3 && esRef(a[0]) && esLiteral(a[1]) && esLiteral(a[2])) {
    return { tipo: 'cond', operando: copiaRef(a[0]), op: 'entre', valores: [a[1], a[2]] };
  }
  if (es(e, 'in') && a.length >= 2 && esRef(a[0]) && a.slice(1).every(esLiteral)) {
    return { tipo: 'cond', operando: copiaRef(a[0]), op: 'in', valores: a.slice(1) };
  }
  if (DE_POSICION.includes(e.op) && a.length === 3 && esRef(a[0]) && esLiteral(a[1]) && esLiteral(a[2])) {
    return { tipo: 'cond', operando: copiaRef(a[0]), op: e.op, valores: [a[1], a[2]] };
  }
  if (es(e, 'vacio') && a.length === 1 && esRef(a[0])) return { tipo: 'cond', operando: copiaRef(a[0]), op: 'vacio', valores: [] };
  if (es(e, 'contiene') && a.length === 2 && esRef(a[0]) && esLiteral(a[1])) {
    return { tipo: 'cond', operando: copiaRef(a[0]), op: 'contiene', valores: [a[1]] };
  }
  return null;
}

/** Solo op y args: cualquier otra clave no la escribe el armador. @param {any} e */
const limpio = (e) => Object.keys(e).every((k) => k === 'op' || k === 'args');

/** @param {any} e @returns {Grupo|Cond|null} */
function arbolANodo(e) {
  if (e && typeof e === 'object' && !Array.isArray(e) && Object.keys(e).length === 1 && typeof e.rama === 'string') {
    return { tipo: 'cond', operando: { rama: true }, op: 'rama', valores: [e.rama] };
  }
  if (!e || typeof e !== 'object' || Array.isArray(e) || !limpio(e)) return null;
  const c = arbolACond(e);
  if (c) return c;
  let negado = false;
  let g = e;
  if (es(e, 'not') && args(e).length === 1 && (es(args(e)[0], 'and') || es(args(e)[0], 'or')) && limpio(args(e)[0])) {
    negado = true;
    g = args(e)[0];
  }
  if (!es(g, 'and') && !es(g, 'or')) return null;
  const hijos = [];
  for (const x of args(g)) {
    const h = arbolANodo(x);
    if (!h) return null;
    hijos.push(h);
  }
  return { tipo: 'grupo', conector: g.op, negado, hijos };
}

/**
 * El modelo de un árbol, o null si el armador no lo puede representar. Sin condición, un grupo vacío.
 * @param {unknown} expr @returns {Grupo|null}
 */
export function desdeArbol(expr) {
  if (expr === undefined || expr === null) return grupoVacio(true);
  const n = arbolANodo(expr);
  if (!n) return null;
  if (n.tipo === 'cond') return { ...grupoVacio(true), hijos: [n] };
  // Un grupo raíz explícito con una sola condición se sigue escribiendo como grupo; con más, da igual.
  return { ...n, simple: n.hijos.length !== 1 };
}

// ───────────────────────────── lectura en castellano ─────────────────────────────

/**
 * @param {Grupo} raiz @param {Operando[]} ops
 * @param {{html?: boolean}} [o] con html, los conectores en negrita y el resto escapado
 */
export function leer(raiz, ops, o = {}) {
  const h = o.html ? escapar : (/** @type {string} */ s) => s;
  const b = o.html ? (/** @type {string} */ s) => `<b>${s}</b>` : (/** @type {string} */ s) => s;
  /** @param {Cond} c */
  const cond = (c) => {
    const opd = buscarOperando(ops, c.operando);
    const nombre = opd ? opd.etiqueta : nombreRef(c.operando);
    /** @param {any} v */
    const val = (v) => {
      if (v === null || v === undefined || v === '') return '…';
      const x = opd?.opciones?.find((p) => String(p.valor) === String(v));
      return x ? x.etiqueta : String(v);
    };
    const lista = (/** @type {any[]} */ vs) => (vs.length ? vs.map(val).join(', ') : '…');
    const v = c.valores ?? [];
    const simbolo = Object.fromEntries(COMPARADORES);
    switch (c.op) {
      case '==': return h(`${nombre} ${opd?.tipo === 'numerica' ? '=' : 'es'} ${val(v[0])}`);
      case '!=': return h(`${nombre} ${opd?.tipo === 'numerica' ? '≠' : 'no es'} ${val(v[0])}`);
      case '<': case '<=': case '>': case '>=': return h(`${nombre} ${simbolo[c.op]} ${val(v[0])}`);
      case 'entre': return h(`${nombre} entre ${val(v[0])} y ${val(v[1])}`);
      case 'in': return h(`${nombre} es alguna de ${lista(v)}`);
      case 'nin': return h(`${nombre} no es ninguna de ${lista(v)}`);
      case 'vacio': return h(`${nombre} está vacía`);
      case 'contiene': return h(v.length > 1 ? `${nombre} contiene alguna de ${lista(v)}` : `${nombre} contiene ${lista(v)}`);
      case 'ncontiene': return h(v.length > 1 ? `${nombre} no contiene ninguna de ${lista(v)}` : `${nombre} no contiene ${lista(v)}`);
      case 'cantidad': return h(`cantidad elegida en ${nombre} ${simbolo[c.cmp ?? '>=']} ${v[0] ?? '…'}`); // un número, no una opción
      case 'en_posicion': return h(`${nombre} tiene ${val(v[0])} en la posición ${v[1] ?? '…'}`);
      case 'entre_primeras': return h(`${nombre} tiene ${val(v[0])} entre las primeras ${v[1] ?? '…'}`);
      case 'rama': return h(`la rama es ${val(v[0])}`);
      default: return h(`${nombre} ?`);
    }
  };
  /** @param {Grupo|Cond} n @param {boolean} anidado @returns {string} */
  const nodo = (n, anidado) => {
    if (n.tipo === 'cond') return cond(n);
    const partes = n.hijos.map((x) => nodo(x, true));
    let t = partes.join(` ${b(n.conector === 'and' ? 'y' : 'o')} `) || h('(grupo vacío)');
    if (n.negado) return `${b('no')} (${t})`;
    if (anidado && n.hijos.length > 1) t = `(${t})`;
    return t;
  };
  if (!raiz.hijos.length) return h('Sin condición: siempre.');
  return nodo(raiz, false);
}

/**
 * La lectura de una condición tal como la muestra «Comparar con…» (C45) y el anexo del documento (C82):
 * sin condición, «siempre»; lo que el armador no representa, su JSON. El gemelo es `lector` de
 * invoke/dominio/comparar.py, atado por tests/compartidos/comparar.json.
 * @param {Operando[]} ops @returns {(e: unknown) => string}
 */
export function lectorCondiciones(ops) {
  return (e) => {
    if (e === undefined || e === null) return 'siempre';
    const t = desdeArbol(e);
    return t ? leer(t, ops) : JSON.stringify(e);
  };
}

/** @param {string} s */
function escapar(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c);
}

/**
 * Dónde se controla una cuota con esta condición: antes de discar si solo usa la guía, durante la
 * entrevista si usa alguna respuesta. Lo mismo que la columna generada invoke.cuota.momento.
 * @param {unknown} expr @returns {'pool'|'entrevista'}
 */
export function momento(expr) {
  /** @param {any} e @returns {boolean} */
  const usa = (e) => !!e && typeof e === 'object' && (Array.isArray(e) ? e.some(usa) : ('var' in e || (e.args ?? []).some(usa)));
  return usa(expr) ? 'entrevista' : 'pool';
}

/**
 * Lo que le falta a una condición para guardarse: un valor vacío, un rango sin extremo.
 * @param {Grupo} raiz @returns {string[]}
 */
export function incompletas(raiz) {
  /** @type {string[]} */
  const r = [];
  /** @param {Grupo|Cond} n */
  const rec = (n) => {
    if (n.tipo === 'grupo') { if (!n.hijos.length && n !== raiz) r.push('hay un grupo vacío'); n.hijos.forEach(rec); return; }
    const v = n.valores ?? [];
    const nombre = nombreRef(n.operando);
    if (n.op === 'vacio') return;
    if (DE_POSICION.includes(n.op)) {
      if (v[0] === null || v[0] === undefined || v[0] === '' || !Number.isInteger(v[1]) || v[1] < 1) r.push(`${nombre}: elegí la opción y la posición`);
      return;
    }
    if (['in', 'nin', 'contiene', 'ncontiene'].includes(n.op) && !v.length) r.push(`${nombre}: elegí al menos un valor`);
    else if (n.op === 'entre' && (v[0] === null || v[0] === '' || v[1] === null || v[1] === '')) r.push(`${nombre}: el rango necesita sus dos extremos`);
    else if (!['in', 'nin', 'contiene', 'ncontiene', 'entre'].includes(n.op) && (v[0] === null || v[0] === undefined || v[0] === '')) r.push(`${nombre}: falta el valor`);
  };
  rec(raiz);
  return r;
}
