// @ts-check
/**
 * Motor de cuestionario del puesto — gemelo de invoke/dominio/cuestionario.py.
 * Misma aleatorización reproducible (FNV-1a + mulberry32), mismas validaciones,
 * mismo flujo. tests/compartidos/cuestionario.json corre contra los dos.
 *
 * C84: cada elemento que se ordena elige su modo. `true` es «Aleatorizar» (barajar con la semilla) y
 * 'rotar' es «Rotar»: un corrimiento cíclico según el ordinal de rotación del caso en su estudio.
 */
import { evaluar, verdadero } from './expresiones.js';
import { escapar as escaparHtml } from './formato.js';

export const COMPLETA = 3;
export const FUERA_DE_CUOTA = 6;

/** @param {string} texto */
export function fnv1a(texto) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(texto)) {
    h ^= b;
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}

/** @param {number} semilla */
export function mulberry32(semilla) {
  let a = semilla >>> 0;
  return function () {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * @template T
 * @param {T[]} items @param {number} semilla @param {string} clave
 * @param {(x: T) => boolean} [fijo]
 * @returns {T[]}
 */
export function barajar(items, semilla, clave, fijo = () => false) {
  const rnd = mulberry32(fnv1a(`${semilla}:${clave}`));
  const movibles = items.map((x, i) => (fijo(x) ? -1 : i)).filter((i) => i >= 0);
  const valores = movibles.map((i) => items[i]);
  for (let i = valores.length - 1; i > 0; i--) {
    const j = Math.floor(rnd() * (i + 1));
    [valores[i], valores[j]] = [valores[j], valores[i]];
  }
  const res = items.slice();
  movibles.forEach((pos, k) => { res[pos] = valores[k]; });
  return res;
}

/**
 * C84, R84.1: corrimiento cíclico de los movibles, `indice mod n` lugares. Los fijos no se mueven.
 * @template T
 * @param {T[]} items @param {number} indice
 * @param {(x: T) => boolean} [fijo]
 * @returns {T[]}
 */
export function rotar(items, indice, fijo = () => false) {
  const movibles = items.map((x, i) => (fijo(x) ? -1 : i)).filter((i) => i >= 0);
  const res = items.slice();
  const n = movibles.length;
  if (n < 2) return res;
  const k = ((indice % n) + n) % n;
  const valores = movibles.map((i) => items[i]);
  const corridos = valores.slice(k).concat(valores.slice(0, k));
  movibles.forEach((pos, j) => { res[pos] = corridos[j]; });
  return res;
}

export const ROTAR = 'rotar';

// C91: un enunciado es un texto que se lee y no pregunta nada. No ocupa variable, admite mostrar_si y no se
// puede referenciar. Gemelo de ENUNCIADO / es_enunciado de cuestionario.py.
export const ENUNCIADO = 'enunciado';
/** @param {any} q @returns {boolean} */
export const esEnunciado = (q) => q?.tipo === ENUNCIADO;

/** @param {unknown} v */
const vacio = (v) => v === null || v === undefined || v === '' || (Array.isArray(v) && v.length === 0);
const NUMERICO = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;
/** @param {unknown} v @returns {number|null} */
const numero = (v) => {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  if (typeof v === 'string' && NUMERICO.test(v.trim())) { const n = Number(v.trim()); return Number.isFinite(n) ? n : null; }
  return null;
};
/** @param {number} n */
const normal = (n) => (Number.isInteger(n) ? String(n) : String(n));
// {VAR}, {VAR.texto}, {P6[3]}, {P6[3].texto}, {T.3.edad}, {iter.codigo}, {guia.clave} (C13, C38, C49).
const PIPE = /\{([A-Za-z_][A-Za-z0-9_]*(?:\[[A-Za-z0-9_-]+\])?(?:\.[A-Za-z0-9_]+)*)\}/g;
const VUELTA = /^([A-Za-z_][A-Za-z0-9_]*)\[([A-Za-z0-9_-]+)\](.*)$/;
export const MAX_VUELTAS = 50;
// Lo que arma su lista en el momento: si queda vacía, la pregunta no se muestra (C37, C48, C49).
const DINAMICAS = ['opciones_desde', 'filas_desde', 'filas_veces', 'cascada_de'];

/** C75: si la pantalla tiene texto propio para mostrar (el speech o la ayuda). @param {any} p */
const conTextoPropio = (p) => ['texto', 'ayuda'].some((k) => String(p[k] ?? '').trim() !== '');

/** «S5[3]» → ['S5', '3']; «S5» → ['S5', null]. @param {string} pid @returns {[string, string|null]} */
export function partir(pid) {
  const m = VUELTA.exec(pid);
  return m ? [m[1], m[2]] : [pid, null];
}

// C101: cuántos juegos de vueltas recuerda cada bloque (el almacén y lo que cuenta en la pantalla, a lo sumo).
const MEMO_VUELTAS = 4;
const FALTA = Symbol('falta');
const CABEZA = /^[A-Za-z_][A-Za-z0-9_]*/;

/**
 * Igualdad estricta de valores de respuesta para la memoria de las vueltas: '1', 1 y true no son lo mismo.
 * @param {unknown} a @param {unknown} b @returns {boolean}
 */
function mismo(a, b) {
  if (a === b) return true;
  if (Array.isArray(a) || Array.isArray(b)) {
    return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((x, i) => mismo(x, b[i]));
  }
  if (a && b && typeof a === 'object' && typeof b === 'object') {
    const ka = Object.keys(a), kb = Object.keys(b);
    return ka.length === kb.length && ka.every((k) => Object.hasOwn(b, k) && mismo(/** @type {any} */ (a)[k], /** @type {any} */ (b)[k]));
  }
  return false;
}

/**
 * Las respuestas, anotando qué se leyó (con su valor, o FALTA si no estaba). Si alguien las recorre enteras
 * (`todo`), lo calculado depende de todo y no se memoriza. Gemela de _Lectura en cuestionario.py.
 * @param {Record<string, any>} r
 */
function lectura(r) {
  /** @type {Map<string, unknown>} */ const leidas = new Map();
  const estado = { todo: false, leidas };
  /** @param {string} k */
  const leer = (k) => { const v = k in r ? r[k] : FALTA; if (!leidas.has(k)) leidas.set(k, v); return v; };
  const proxy = new Proxy({}, {
    get: (_, k) => { if (typeof k !== 'string') return Reflect.get(r, k); const v = leer(k); return v === FALTA ? undefined : v; },
    has: (_, k) => (typeof k !== 'string' ? Reflect.has(r, k) : leer(k) !== FALTA),
    ownKeys: () => { estado.todo = true; return Reflect.ownKeys(r); },
    getOwnPropertyDescriptor: (_, k) => {
      estado.todo = true;
      return k in r ? { value: r[/** @type {string} */ (k)], enumerable: true, configurable: true, writable: true } : undefined;
    },
  });
  return { proxy: /** @type {Record<string, any>} */ (proxy), estado };
}

/**
 * Las respuestas vistas desde la vuelta `codigo` (C38): «P6» (y «P6.otro», «P6.a») de una pregunta del bloque es
 * «P6[codigo]» (y «P6[codigo].otro»…) si está; si no, lo que haya bajo «P6». Sin copiar r (C101). Gemela de
 * _VistaVuelta en cuestionario.py.
 * @param {Record<string, any>} r @param {string} codigo @param {Set<string>} propias @returns {Record<string, any>}
 */
function vistaVuelta(r, codigo, propias) {
  /** @param {string} k @returns {string|null} */
  const alias = (k) => {
    const m = CABEZA.exec(k);
    if (!m || !propias.has(m[0]) || k[m[0].length] === '[') return null;
    return `${m[0]}[${codigo}]${k.slice(m[0].length)}`;
  };
  /** @param {string} k */
  const clave = (k) => { const a = alias(k); return a !== null && a in r ? a : k; };
  const claves = () => {
    /** @type {Set<string>} */ const out = new Set(Object.keys(r));
    for (const k of Object.keys(r)) {
      const m = VUELTA.exec(k);
      if (m && m[2] === codigo && propias.has(m[1])) out.add(m[1] + m[3]);
    }
    return [...out];
  };
  return /** @type {Record<string, any>} */ (new Proxy({}, {
    get: (_, k) => (typeof k !== 'string' ? Reflect.get(r, k) : r[clave(k)]),
    has: (_, k) => (typeof k !== 'string' ? Reflect.has(r, k) : clave(k) in r),
    ownKeys: () => claves(),
    getOwnPropertyDescriptor: (_, k) => (typeof k === 'string' && clave(k) in r
      ? { value: r[clave(k)], enumerable: true, configurable: true, writable: true } : undefined),
  }));
}

/**
 * @typedef {{pantalla?: string|null, fin?: number|null}} Resultado
 * @typedef {Record<string, any>} Respuestas
 * @typedef {{bloque: string, codigo: string, texto: string, n: number, de: number}} Vuelta
 * @typedef {{visitadas: string[], fin: number|null, errores: Record<string, Record<string, string>>, respuestas: Respuestas}} Recorrido
 */

export class Motor {
  /**
   * @param {any} definicion
   * @param {Record<string, unknown>} guia valores de las propiedades de guía del caso (C13): lo que ven las expresiones
   * @param {number} semilla
   * @param {Record<string, string>} guiaTextos lo que muestra {guia.clave}: la etiqueta de la categoría, no su clave
   * @param {number|null} [rotacion] C84: el ordinal de rotación del caso en su estudio; null usa la semilla
   */
  constructor(definicion, guia = {}, semilla = 0, guiaTextos = {}, rotacion = null) {
    this.definicion = definicion;
    this.guia = guia;
    this.guiaTextos = guiaTextos;
    this.semilla = semilla;
    /** @type {number|null} */ this.rotacion = rotacion ?? null;
    /** @type {Record<string, any>} */ this.pantallas = {};
    /** @type {Record<string, any>} */ this.bloqueDe = {};
    /** @type {string[]} */ this.secuencia = [];
    /** @type {[any, string[]][]} */ this.porBloque = [];
    /** @type {Set<string>} */ this.excluidas = new Set();
    /** @type {Record<string, any>} */ this.preguntasPorId = {};
    /** @type {Record<string, any>} */ this.bloqueDePregunta = {};
    /** @type {Record<string, Set<string>>} */ this.varsBloque = {};
    // C101: la pantalla de cada pregunta, para repartir las respuestas por pantalla (pantallaDe).
    /** @type {Record<string, string>} */ this.pantallaDePregunta = {};
    const bloques = definicion.bloques.slice();
    // C42, R42.1: cada grupo de bloques se baraja entre las posiciones que ocupa.
    /** @type {Record<string, number>} */ const indice = {};
    bloques.forEach((/** @type {any} */ b, /** @type {number} */ i) => { indice[b.id] = i; });
    (definicion.aleatorizar_bloques ?? []).forEach((/** @type {string[]} */ grupo, /** @type {number} */ g) => {
      const pos = [...new Set(grupo)].filter((x) => x in indice).map((x) => indice[x]).sort((a, b) => a - b);
      const orden = barajar(pos.map((i) => bloques[i]), semilla, `bloques:${g}`);
      pos.forEach((i, k) => { bloques[i] = orden[k]; });
    });
    // C84: los grupos de rotar_bloques se corren en forma cíclica entre las posiciones que ocupan.
    for (const grupo of definicion.rotar_bloques ?? []) {
      const pos = [...new Set(/** @type {string[]} */ (grupo))].filter((x) => x in indice).map((x) => indice[x]).sort((a, b) => a - b);
      const orden = this.ordenar(pos.map((i) => bloques[i]), ROTAR, '');
      pos.forEach((i, k) => { bloques[i] = orden[k]; });
    }
    /** @type {string[]} */ this.ordenBloques = bloques.map((/** @type {any} */ b) => b.id);
    for (const b of bloques) {
      const ps = this.ordenar(b.pantallas.slice(), b.aleatorizar, b.id);
      if (b.mostrar_al_azar) {
        const elegidas = new Set(barajar(b.pantallas.slice(), semilla, `${b.id}:al_azar`).slice(0, b.mostrar_al_azar).map((/** @type {any} */ p) => p.id));
        for (const p of b.pantallas) if (!elegidas.has(p.id)) this.excluidas.add(p.id);
      }
      this.porBloque.push([b, ps.map((/** @type {any} */ p) => p.id)]);
      this.varsBloque[b.id] = new Set();
      for (const p of ps) {
        this.pantallas[p.id] = p;
        this.bloqueDe[p.id] = b;
        this.secuencia.push(p.id);
        for (const q of p.preguntas) {
          this.preguntasPorId[q.id] = q;
          this.bloqueDePregunta[q.id] = b;
          this.varsBloque[b.id].add(q.id);
          this.pantallaDePregunta[q.id] = p.id;
        }
      }
    }
    /** @type {string|null} */ this.rama = this.elegirRama();
    // C101: las vueltas de cada bloque ya calculadas, con lo que se leyó para calcularlas (ver vueltas).
    /** @type {Map<string, [Map<string, unknown>, {codigo: string, texto: string}[]][]>} */ this.memoVueltas = new Map();
  }

  /**
   * C84, R84.2: el modo es del elemento. 'rotar' corre en forma cíclica; cualquier otro valor
   * verdadero baraja con la semilla, igual que antes de C84; falso deja el orden escrito.
   * @template T
   * @param {T[]} items @param {unknown} modo @param {string} clave @param {(x: T) => boolean} [fijo]
   * @returns {T[]}
   */
  ordenar(items, modo, clave, fijo = () => false) {
    if (modo === ROTAR) return rotar(items, this.rotacion ?? this.semilla, fijo);
    if (modo) return barajar(items, this.semilla, clave, fijo);
    return items.slice();
  }

  /** C42, R42.4: la rama del caso, determinística según la semilla y en proporción a los pesos. */
  elegirRama() {
    const ramas = this.definicion.ramas ?? [];
    if (!ramas.length) return null;
    const total = ramas.reduce((/** @type {number} */ s, /** @type {any} */ r) => s + r.peso, 0);
    const x = mulberry32(fnv1a(`${this.semilla}:ramas`))() * total;
    let acumulado = 0;
    for (const r of ramas) { acumulado += r.peso; if (x < acumulado) return r.id; }
    return ramas[ramas.length - 1].id;
  }

  // ── contexto de una vuelta (C38) ──

  /** @param {Vuelta|null|undefined} it */
  contexto(it) { return { iter: it ? { codigo: it.codigo, texto: it.texto } : null, rama: this.rama }; }

  /** Dentro de una vuelta, P6 es P6[codigo]. @param {Respuestas} r @param {Vuelta|null|undefined} it @returns {Respuestas} */
  vista(r, it) {
    if (!it) return r;
    // C101: una vista sobre r, no una copia: se arma en cada texto y cada expresión de la vuelta.
    return vistaVuelta(r, it.codigo, this.varsBloque[it.bloque] ?? new Set());
  }

  /** @param {unknown} expr @param {Respuestas} r @param {Vuelta|null} [it] */
  ev(expr, r, it = null) { return evaluar(expr, this.vista(r, it), this.guia, this.contexto(it)); }

  /** @param {any} nodo @param {Respuestas} r @param {Vuelta|null} [it] */
  visible(nodo, r, it = null) {
    return !('mostrar_si' in nodo) || verdadero(this.ev(nodo.mostrar_si, r, it));
  }

  /** @param {unknown} expr @param {Respuestas} r @param {Vuelta|null} [it] */
  cantidad(expr, r, it = null) {
    const n = typeof expr === 'number' ? expr : numero(this.ev(expr, r, it));
    return n === null ? 0 : Math.max(0, Math.min(MAX_VUELTAS, Math.trunc(n)));
  }

  /** Las vueltas de un bloque que se repite: [{codigo, texto}]. @param {any} b @param {Respuestas} r @returns {{codigo: string, texto: string}[]} */
  vueltas(b, r) {
    if (!b.repetir) return [];
    // C101: memorizadas por bloque con las respuestas que se leyeron para calcularlas (ver vueltas en
    // cuestionario.py). Sin cambio de semántica.
    const memo = this.memoVueltas.get(b.id) ?? [];
    this.memoVueltas.set(b.id, memo);
    for (const [leidas, items] of memo) {
      let igual = true;
      for (const [k, v] of leidas) if (!mismo(k in r ? r[k] : FALTA, v)) { igual = false; break; }
      if (igual) return items.map((x) => ({ ...x }));
    }
    const { proxy, estado } = lectura(r);
    const items = this.calcularVueltas(b, proxy);
    if (!estado.todo) {
      memo.unshift([estado.leidas, items.map((x) => ({ ...x }))]);
      memo.length = Math.min(memo.length, MEMO_VUELTAS);
    }
    return items;
  }

  /** @param {any} b @param {Respuestas} r @returns {{codigo: string, texto: string}[]} */
  calcularVueltas(b, r) {
    const rep = b.repetir;
    /** @type {{codigo: string, texto: string}[]} */ let items;
    if ('veces' in rep) {
      const n = this.cantidad(rep.veces, r);
      items = Array.from({ length: n }, (_, i) => ({ codigo: String(i + 1), texto: String(i + 1) }));
    } else {
      items = this.deOrigen({ pregunta: rep.por, tomar: rep.tomar ?? 'elegidas' }, r).map((o) => ({ codigo: o.codigo, texto: this.texto(o.texto, r) }));
    }
    items = this.ordenar(items, b.aleatorizar, `${b.id}:vueltas`);
    return items;
  }

  /** La vuelta de una pantalla «S5[3]», o null. @param {string} pid @param {Respuestas} r @returns {Vuelta|null} */
  iteracion(pid, r) {
    const [base, cod] = partir(pid);
    if (cod === null) return null;
    const b = this.bloqueDe[base];
    const items = this.vueltas(b, r);
    const i = items.findIndex((x) => x.codigo === cod);
    if (i >= 0) return { bloque: b.id, codigo: cod, texto: items[i].texto, n: i + 1, de: items.length };
    return { bloque: b.id, codigo: cod, texto: cod, n: 0, de: items.length };
  }

  /** @param {any} q @param {Vuelta|null} it */
  instancia(q, it) { return it ? { ...q, id: `${q.id}[${it.codigo}]`, iteracion: { ...it } } : { ...q }; }

  /** La secuencia con las vueltas expandidas. @param {Respuestas} r @returns {string[]} */
  secuenciaDe(r) {
    /** @type {string[]} */ const out = [];
    for (const [b, pids] of this.porBloque) {
      if (b.repetir) { for (const x of this.vueltas(b, r)) for (const pid of pids) out.push(`${pid}[${x.codigo}]`); }
      else out.push(...pids);
    }
    return out;
  }

  /** C84, R84.4: las pantallas de un bloque en el orden del caso, sin las que el k de n dejó fuera. @param {string} bid @returns {string[]} */
  pantallasDe(bid) {
    const par = this.porBloque.find(([b]) => b.id === bid);
    return par ? par[1].filter((pid) => !this.excluidas.has(pid)) : [];
  }

  /** La definición de una pantalla, también de una vuelta. @param {string} pid */
  pantalla(pid) { return this.pantallas[partir(pid)[0]]; }

  /** C37: las opciones de origen que corresponden. @param {{pregunta: string, tomar?: string}} origen @param {Respuestas} r @returns {any[]} */
  deOrigen(origen, r) {
    const src = this.preguntasPorId[origen.pregunta];
    if (!src) return [];
    const tomar = origen.tomar ?? 'elegidas';
    const v = r[src.id];
    const elegidas = new Set(Array.isArray(v) ? v.map(String) : vacio(v) ? [] : [String(v)]);
    const out = [];
    for (const o of this.opcionesBase(src, r)) {
      if (!this.visible(o, r)) continue;
      const elegida = elegidas.has(o.codigo);
      if ((tomar === 'elegidas' && !elegida) || (tomar === 'no_elegidas' && elegida)) continue;
      /** @type {any} */ const n = {};
      for (const k of ['codigo', 'texto', 'exclusiva', 'fija']) if (k in o) n[k] = o[k];
      if (o.otro && elegida && !vacio(r[`${src.id}.otro`])) n.texto = `${o.texto}: ${r[`${src.id}.otro`]}`;
      out.push(n);
    }
    return out;
  }

  /** @param {any} desde @param {Respuestas} r @returns {any[]} */
  heredadas(desde, r) {
    /** @type {Map<string, any>} */ const out = new Map();
    for (const origen of Array.isArray(desde) ? desde : [desde]) for (const o of this.deOrigen(origen, r)) if (!out.has(o.codigo)) out.set(o.codigo, o);
    return [...out.values()];
  }

  /** Antes de barajar y de las condiciones: heredadas, propias, cascada y k al azar. @param {any} q @param {Respuestas} r @returns {any[]} */
  opcionesBase(q, r) {
    const it = q.iteracion ?? null;
    const propias = (q.opciones ?? []).slice();
    let ops = propias;
    if ('opciones_desde' in q) {
      const her = this.heredadas(q.opciones_desde, this.vista(r, it));
      const cods = new Set(her.map((o) => o.codigo));
      ops = her.concat(propias.filter((/** @type {any} */ o) => !cods.has(o.codigo)));
    }
    if (q.cascada_de) {
      const padre = this.vista(r, it)[q.cascada_de];
      ops = ops.filter((/** @type {any} */ o) => !('padre' in o) || (!vacio(padre) && o.padre === String(padre)));
    }
    if (q.opciones_al_azar) {
      const libres = ops.filter((/** @type {any} */ o) => !o.fija);
      const elegidas = new Set(barajar(libres, this.semilla, `${q.id}:al_azar`).slice(0, q.opciones_al_azar));
      ops = ops.filter((/** @type {any} */ o) => o.fija || elegidas.has(o));
    }
    return ops;
  }

  /** @param {any} q @param {Respuestas} r @returns {any[]} */
  filasBase(q, r) {
    const it = q.iteracion ?? null;
    if ('filas_veces' in q) {
      const n = this.cantidad(q.filas_veces, r, it);
      return Array.from({ length: n }, (_, i) => ({ codigo: String(i + 1), texto: String(i + 1) }));
    }
    const propias = (q.filas ?? []).slice();
    if ('filas_desde' in q) {
      const her = this.heredadas(q.filas_desde, this.vista(r, it));
      const cods = new Set(her.map((o) => o.codigo));
      return her.concat(propias.filter((/** @type {any} */ f) => !cods.has(f.codigo)));
    }
    return propias;
  }

  /** @param {any} q @param {Respuestas} r @returns {any[]} */
  opciones(q, r) {
    const it = q.iteracion ?? null;
    let ops = this.opcionesBase(q, r);
    ops = this.ordenar(ops, q.aleatorizar_opciones, `${q.id}:opciones`, (/** @type {any} */ o) => !!o.fija);
    return ops.filter((/** @type {any} */ o) => this.visible(o, r, it)).map((/** @type {any} */ o) => this.conTexto(o, r, it));
  }

  /** @param {any} q @param {Respuestas} r @returns {any[]} */
  filas(q, r) {
    const it = q.iteracion ?? null;
    let fs = this.filasBase(q, r);
    fs = this.ordenar(fs, q.aleatorizar_filas, `${q.id}:filas`, (/** @type {any} */ o) => !!o.fija);
    return fs.filter((/** @type {any} */ f) => this.visible(f, r, it)).map((/** @type {any} */ f) => this.conTexto(f, r, it));
  }

  /** C49: las columnas visibles de una tabla. @param {any} q @param {Respuestas} r @returns {any[]} */
  columnas(q, r) {
    const it = q.iteracion ?? null;
    return (q.columnas ?? []).filter((/** @type {any} */ c) => this.visible(c, r, it)).map((/** @type {any} */ c) => this.conTexto(c, r, it));
  }

  /** Opción o fila con las referencias de su texto ya reemplazadas (C13). @param {any} item @param {Respuestas} r @param {Vuelta|null} [it] */
  conTexto(item, r, it = null) { return { ...item, texto: this.texto(item.texto, r, false, it) }; }

  /** @param {any} q @param {Respuestas} r */
  listaVacia(q, r) {
    if ('opciones_desde' in q) return !this.heredadas(q.opciones_desde, this.vista(r, q.iteracion ?? null)).length;
    if (q.cascada_de) return !this.opcionesBase(q, r).some((/** @type {any} */ o) => 'padre' in o);
    if ('filas_desde' in q || 'filas_veces' in q) return !this.filasBase(q, r).length;
    return false;
  }

  /** @param {string} pid @param {Respuestas} r */
  pantallaVisible(pid, r) {
    const [base] = partir(pid);
    if (this.excluidas.has(base)) return false;
    const it = this.iteracion(pid, r);
    if (it !== null && !it.n) return false;
    const p = this.pantallas[base];
    if (!(this.visible(this.bloqueDe[base], r, it) && this.visible(p, r, it))) return false;
    // C91: un enunciado vale como el texto de la pantalla: no sostiene una lista que quedó vacía.
    // C98: una dinámica oculta no cuenta (no se arma nunca): la pantalla sigue la regla de C75.
    if (p.preguntas.some((/** @type {any} */ q) => !q.oculta && DINAMICAS.some((k) => k in q))) return this.preguntas(pid, r).some((q) => q.tipo !== ENUNCIADO);
    // C75: una pantalla sin ninguna pregunta visible y sin texto no se muestra, y como no se visita,
    // tampoco corren sus reglas de flujo (R75.5). Una de solo texto sí (R75.2). Una fórmula cuenta
    // como pregunta: si la pantalla se salteara, la fórmula no se calcularía. Un enunciado visible
    // también la muestra (C91): se lee.
    return this.preguntas(pid, r).length > 0 || conTextoPropio(p);
  }

  /** @param {string} pid @param {Respuestas} r @returns {any[]} */
  preguntas(pid, r) {
    const p = this.pantalla(pid);
    const it = this.iteracion(pid, r);
    let qs = p.preguntas.slice();
    // C91: al aleatorizar o rotar, un enunciado queda en su lugar (sin enunciados, el orden es el de siempre).
    qs = this.ordenar(qs, p.aleatorizar, `${pid}:preguntas`, esEnunciado);
    /** @type {any[]} */ const out = [];
    for (const q of qs) {
      // C98 (R98.2, R98.3): una oculta no se muestra y no corre nada suyo (ni su condición, ni sus saltos, ni
      // su fórmula, ni su validación). Se saca después de ordenar: el orden de las demás no cambia.
      if (q.oculta) continue;
      const qi = this.instancia(q, it);
      if (this.visible(q, r, it) && !this.listaVacia(qi, r)) out.push(qi);
    }
    return out;
  }

  /**
   * La primera pantalla. C101 (R101.1): antes de la primera pantalla no hay recorrido, así que solo cuenta lo
   * que no es del cuestionario; una respuesta guardada (de una pasada anterior) no la decide.
   * @param {Respuestas} [respuestas] @returns {Resultado}
   */
  primera(respuestas = {}) {
    const r = this.repartir(respuestas)[0];
    return this.desde(this.secuenciaDe(r), 0, r);
  }

  /** @param {string[]} seq @param {number} i @param {Respuestas} r @returns {Resultado} */
  desde(seq, i, r) {
    for (; i < seq.length; i++) if (this.pantallaVisible(seq[i], r)) return { pantalla: seq[i] };
    return { fin: COMPLETA };
  }

  /** @param {string[]} seq @param {string} pid */
  despues(seq, pid) {
    const i = seq.indexOf(pid);
    if (i >= 0) return i + 1;
    const [base, cod] = partir(pid);
    const lugar = this.secuencia.indexOf(base);
    const b = this.bloqueDe[base];
    for (let k = 0; k < seq.length; k++) {
      const [xb] = partir(seq[k]);
      if (this.secuencia.indexOf(xb) > lugar && !(cod !== null && this.bloqueDe[xb] === b)) return k;
    }
    return seq.length;
  }

  /**
   * Reemplaza {guia.clave}, {VAR}, {VAR.texto}, {P6[3]} y, dentro de una vuelta, {iter.codigo} e {iter.texto}.
   * Lo que no reconoce queda tal cual: el que impide publicarlo es el validador del servidor, no el reemplazo.
   * Con `escapar`, cada valor que entra se escapa para HTML: se usa sobre un texto ya pasado por marcar() (C51).
   * @param {string|undefined} plantilla @param {Respuestas} respuestas @param {boolean} [anidado] @param {Vuelta|null} [it] @param {boolean} [escapar]
   */
  texto(plantilla, respuestas, anidado = false, it = null, escapar = false) {
    if (!plantilla) return '';
    const r = this.vista(respuestas, it);
    return plantilla.replace(PIPE, (_, clave) => (escapar ? escaparHtml(this.reemplazo(clave, r, anidado, it)) : this.reemplazo(clave, r, anidado, it)));
  }

  /** @param {string} clave @param {Respuestas} r @param {boolean} anidado @param {Vuelta|null} it @returns {string} */
  reemplazo(clave, r, anidado, it) {
    if (clave.startsWith('guia.')) {
      const prop = clave.slice(5);
      if (Object.hasOwn(this.guiaTextos, prop)) return this.guiaTextos[prop];
      const v = this.guia[prop];
      return v == null ? '' : String(v);
    }
    if (clave === 'iter.codigo' || clave === 'iter.texto') return it ? (clave === 'iter.codigo' ? it.codigo : it.texto) : '';
    if (clave.endsWith('.texto')) return this.etiqueta(clave.slice(0, -6), r, anidado, it);
    const v = r[clave];
    if (Array.isArray(v)) return v.join(', ');
    return v == null ? '' : String(v);
  }

  /** @param {string} variable @param {Respuestas} r @param {boolean} [anidado] @param {Vuelta|null} [it] */
  etiqueta(variable, r, anidado = false, it = null) {
    const v = r[variable];
    const [base, cod] = partir(variable);
    let q = this.preguntasPorId[base];
    if (!q || base.includes('.')) return '';
    if (cod !== null) {
      const b = this.bloqueDePregunta[base];
      const vuelta = this.vueltas(b, r).find((x) => x.codigo === cod) ?? { codigo: cod, texto: cod };
      q = this.instancia(q, { bloque: b.id, ...vuelta, n: 1, de: 1 });
    } else if (it && this.varsBloque[it.bloque]?.has(base)) q = this.instancia(q, it);
    // Un solo nivel: un {X.texto} dentro de una etiqueta citada no se vuelve a expandir.
    /** @type {Record<string,string>} */ const textos = {};
    for (const o of this.opcionesBase(q, r)) textos[o.codigo] = anidado ? o.texto : this.texto(o.texto, r, true, q.iteracion ?? null);
    const vals = Array.isArray(v) ? v : v == null ? [] : [v];
    return vals.map((x) => textos[String(x)] ?? String(x)).join(', ');
  }

  /** C44: el valor con que la pregunta aparece cargada, o null. @param {any} q @param {Respuestas} r */
  precarga(q, r) {
    const origen = q.precargar;
    if (!origen) return null;
    let v = 'guia' in origen ? this.guia[origen.guia] : this.vista(r, q.iteracion ?? null)[origen.pregunta];
    if (vacio(v)) return null;
    if (['simple', 'multiple', 'ranking'].includes(q.tipo)) {
      const codigos = new Set(this.opciones(q, r).map((o) => o.codigo));
      if (Array.isArray(v)) { const l = v.map(String).filter((x) => codigos.has(x)); return l.length ? l : null; }
      return codigos.has(String(v)) ? String(v) : null;
    }
    return v ?? null;
  }

  /** @param {string} pid @param {Respuestas} r */
  calcularFormulas(pid, r) {
    const res = { ...r };
    for (const q of this.preguntas(pid, res)) if (q.tipo === 'formula') res[q.id] = this.ev(q.expresion, res, q.iteracion ?? null);
    return res;
  }

  /** Errores por variable ('*' para las validaciones que bloquean). @param {string} pid @param {Respuestas} r @returns {Record<string,string>} */
  validarPantalla(pid, r) {
    /** @type {Record<string,string>} */ const errores = {};
    for (const q of this.preguntas(pid, r)) {
      const e = this.validarPregunta(q, r);
      if (e) errores[q.id] = e;
    }
    if (!Object.keys(errores).length) {
      const it = this.iteracion(pid, r);
      for (const v of this.pantalla(pid).validaciones ?? []) {
        if ((v.tipo ?? 'bloquea') === 'bloquea' && verdadero(this.ev(v.si, r, it))) { errores['*'] = v.error; break; }
      }
    }
    return errores;
  }

  /** C36: los avisos que se cumplen. @param {string} pid @param {Respuestas} r @returns {{indice: number, error: string}[]} */
  avisos(pid, r) {
    const it = this.iteracion(pid, r);
    return (this.pantalla(pid).validaciones ?? []).map((/** @type {any} */ v, /** @type {number} */ i) => ({ v, i }))
      .filter(({ v }) => v.tipo === 'aviso' && verdadero(this.ev(v.si, r, it))).map(({ v, i }) => ({ indice: i, error: v.error }));
  }

  /** @param {any} q @param {Respuestas} r @returns {string|null} */
  validarPregunta(q, r) {
    const obligatoria = q.obligatoria ?? true;
    const msg = q.error;
    if (q.tipo === 'formula' || q.tipo === ENUNCIADO) return null;
    if (q.tipo === 'grilla') {
      const celdas = new Set(this.opciones(q, r).map((o) => o.codigo));
      const celda = q.tipo_celda ?? 'simple';
      for (const f of this.filas(q, r)) {
        const v = r[`${q.id}.${f.codigo}`];
        if (vacio(v)) { if (obligatoria) return msg || `Falta responder la fila «${f.texto}»`; continue; }
        if (celda === 'simple' && !celdas.has(String(v))) return msg || `Respuesta inválida en «${f.texto}»`;
        if (celda === 'multiple' && (!Array.isArray(v) || new Set(v.map(String)).size !== v.length || v.some((x) => !celdas.has(String(x))))) return msg || `Respuesta inválida en «${f.texto}»`;
        if (celda === 'numero' && Motor.numeroInvalido(q, v)) return msg || `Valor fuera de rango en «${f.texto}»`;
      }
      return null;
    }
    if (q.tipo === 'suma') {
      return Motor.sumaConstante(q, this.filas(q, r).map((f) => /** @type {[string, unknown]} */ ([f.texto, r[`${q.id}.${f.codigo}`]])), msg);
    }
    if (q.tipo === 'tabla') {
      const cols = this.columnas(q, r);
      const filas = this.filas(q, r);
      for (const f of filas) {
        for (const c of cols) {
          /** @type {any} */ const celda = {};
          for (const [k, x] of Object.entries(c)) if (!['id', 'texto', 'mostrar_si', 'total'].includes(k)) celda[k] = x;
          celda.id = `${q.id}.${f.codigo}.${c.id}`;
          celda.obligatoria = c.obligatoria ?? obligatoria;
          if (q.iteracion) celda.iteracion = q.iteracion;
          const e = this.validarPregunta(celda, r);
          if (e) return `Fila «${f.texto}», ${c.texto || c.id}: ${e}`;
        }
      }
      // C86, R49.6: el total de una columna numérica, con la misma validación que la suma (R86.3)
      // y solo sobre las filas y columnas visibles (R86.4). Va después de las celdas.
      for (const c of cols) {
        if (c.tipo === 'numero' && 'total' in c) {
          const e = Motor.sumaConstante(c, filas.map((f) => /** @type {[string, unknown]} */ ([f.texto, r[`${q.id}.${f.codigo}.${c.id}`]])), null);
          if (e) return `Columna «${c.texto || c.id}»: ${e}`;
        }
      }
      return null;
    }
    const v = r[q.id];
    if (vacio(v)) return obligatoria ? msg || 'Respuesta obligatoria' : null;
    switch (q.tipo) {
      case 'simple': {
        const ops = Object.fromEntries(this.opciones(q, r).map((o) => [o.codigo, o]));
        if (Array.isArray(v) || !(String(v) in ops)) return msg || 'Opción inválida';
        if (ops[String(v)].otro && vacio(r[`${q.id}.otro`])) return 'Especificá la opción «otro»';
        return null;
      }
      case 'multiple': {
        const ops = Object.fromEntries(this.opciones(q, r).map((o) => [o.codigo, o]));
        if (!Array.isArray(v)) return msg || 'Se esperaba una lista de opciones';
        const vals = v.map(String);
        if (new Set(vals).size !== vals.length || vals.some((x) => !(x in ops))) return msg || 'Opción inválida';
        const minimo = q.min_respuestas ?? (obligatoria ? 1 : 0);
        const maximo = q.max_respuestas ?? Object.keys(ops).length;
        if (vals.length < minimo || vals.length > maximo) return msg || `Elegí entre ${minimo} y ${maximo} opciones`;
        if (vals.length > 1 && vals.some((x) => ops[x].exclusiva)) return 'Una opción exclusiva no se combina con otras';
        if (vals.some((x) => ops[x].otro) && vacio(r[`${q.id}.otro`])) return 'Especificá la opción «otro»';
        return null;
      }
      case 'ranking': {
        const ops = new Set(this.opciones(q, r).map((o) => o.codigo));
        if (!Array.isArray(v)) return msg || 'Se esperaba una lista ordenada';
        const vals = v.map(String);
        const k = Math.min(q.posiciones ?? ops.size, ops.size);
        if (new Set(vals).size !== vals.length || vals.some((x) => !ops.has(x))) return msg || 'Opción inválida o repetida';
        if (vals.length !== k) return msg || `Ordená ${k} opciones`;
        return null;
      }
      case 'texto':
        if (typeof v !== 'string') return msg || 'Se esperaba texto';
        if (q.largo_maximo && v.length > q.largo_maximo) return msg || `Máximo ${q.largo_maximo} caracteres`;
        if (q.patron && !new RegExp(`^(?:${q.patron})$`).test(v)) return msg || 'Formato inválido';
        return null;
      case 'numero':
      case 'codigo':
        if (q.tipo === 'codigo' && !/^-?\d+$/.test(String(v).trim())) return msg || 'Se esperaba un código entero';
        if (Motor.numeroInvalido(q, v)) return msg || Motor.rango(q);
        return null;
      case 'fecha': {
        if (typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return msg || 'Fecha inválida (AAAA-MM-DD)';
        const [a, m, d] = v.split('-').map(Number);
        const f = new Date(Date.UTC(a, m - 1, d));
        if (f.getUTCFullYear() !== a || f.getUTCMonth() !== m - 1 || f.getUTCDate() !== d || a < 1) return msg || 'Fecha inválida';
        return null;
      }
      case 'hora':
        if (typeof v !== 'string' || !/^([01]\d|2[0-3]):[0-5]\d$/.test(v)) return msg || 'Hora inválida (HH:MM)';
        return null;
      default:
        return null;
    }
  }

  /** @param {any} q */
  static rango(q) {
    return 'minimo' in q && 'maximo' in q ? `Ingresá un valor entre ${normal(q.minimo)} y ${normal(q.maximo)}` : 'Valor numérico inválido';
  }

  /**
   * R43.3 y R86.3, la única validación de una suma constante: la usan la pregunta `suma` y la columna
   * numérica de una `tabla` con `total`. Cada ítem cargado es un número válido (desde 0 si no dice otro
   * mínimo) y, si hay `total`, lo suman. Solo llegan los ítems visibles (R86.4).
   * @param {any} spec @param {Array<[string, unknown]>} items @param {string | null | undefined} msg
   * @returns {string | null}
   */
  static sumaConstante(spec, items, msg) {
    let total = 0;
    for (const [texto, v] of items) {
      if (vacio(v)) continue;
      if (Motor.numeroInvalido({ minimo: 0, ...spec }, v)) return msg || `Valor inválido en «${texto}»`;
      total += /** @type {number} */ (numero(v));
    }
    if ('total' in spec && Math.abs(total - spec.total) > 1e-9) return msg || `La suma tiene que dar ${normal(spec.total)} (da ${normal(total)})`;
    return null;
  }

  /** @param {any} q @param {unknown} v */
  static numeroInvalido(q, v) {
    const n = numero(v);
    if (n === null) return true;
    if ('minimo' in q && n < q.minimo) return true;
    if ('maximo' in q && n > q.maximo) return true;
    const t = String(v).trim();
    if (t.includes('.') && t.split('.', 2)[1].replace(/0+$/, '').length > (q.decimales ?? 0)) return true;
    return false;
  }

  /** @param {string} pid @param {Respuestas} r @returns {Resultado} */
  siguiente(pid, r) {
    const p = this.pantalla(pid);
    const it = this.iteracion(pid, r);
    for (const q of this.preguntas(pid, r)) {
      if (q.tipo === 'simple') {
        const o = (q.opciones ?? []).find((/** @type {any} */ o) => o.codigo === String(r[q.id]) && o.ir_a);
        if (o) return this.ir(o.ir_a, r, it);
      }
    }
    for (const regla of p.siguiente ?? []) {
      if ('si' in regla && !verdadero(this.ev(regla.si, r, it))) continue;
      if ('fin' in regla) return { fin: Number(regla.fin) };
      return this.ir(regla.ir_a, r, it);
    }
    const seq = this.secuenciaDe(r);
    return this.desde(seq, this.despues(seq, pid), r);
  }

  /** Un salto; dentro de una vuelta queda en la vuelta (C38). @param {string} destino @param {Respuestas} r @param {Vuelta|null} it @returns {Resultado} */
  ir(destino, r, it) {
    if (it) destino = `${destino}[${it.codigo}]`;
    if (this.pantallaVisible(destino, r)) return { pantalla: destino };
    const seq = this.secuenciaDe(r);
    return this.desde(seq, this.despues(seq, destino), r);
  }

  // ── el recorrido actual (C101), gemelo de cuestionario.py ──

  /**
   * La pantalla que guarda una variable, con su vuelta: «P6[3].otro» → «S6[3]», «G.a» → «S_GRILLA». null si no
   * es del cuestionario (lo «libre»: claves del puesto, etc.).
   * @param {string} variable @returns {string|null}
   */
  pantallaDe(variable) {
    const [base, cod] = partir(variable.split('.')[0]);
    const pid = Object.hasOwn(this.pantallaDePregunta, base) ? this.pantallaDePregunta[base] : null;
    if (pid === null) return null;
    return cod === null ? pid : `${pid}[${cod}]`;
  }

  /** [libres, porPantalla]. Lo libre no es del cuestionario y cuenta siempre. @param {Respuestas} respuestas @returns {[Respuestas, Record<string, Respuestas>]} */
  repartir(respuestas) {
    /** @type {Respuestas} */ const libres = {};
    /** @type {Record<string, Respuestas>} */ const por = {};
    for (const [k, v] of Object.entries(respuestas)) {
      const pid = this.pantallaDe(k);
      if (pid === null) libres[k] = v;
      else (por[pid] ??= {})[k] = v;
    }
    return [libres, por];
  }

  /** Solo las respuestas que guarda la pantalla pid (todas sus preguntas, visibles o no). @param {string} pid @param {Respuestas} respuestas @returns {Respuestas} */
  dePantalla(pid, respuestas) {
    /** @type {Respuestas} */ const out = {};
    for (const [k, v] of Object.entries(respuestas)) if (this.pantallaDe(k) === pid) out[k] = v;
    return out;
  }

  /**
   * El núcleo de recorrer y enRecorrido: el recorrido se arma a medida que se camina (cada pantalla ve lo libre,
   * lo de las pantallas visitadas antes y lo suyo). Con `hasta`, se detiene al llegar a esa pantalla, sin sumar lo suyo.
   * @param {Respuestas} respuestas @param {{validar?: boolean, hasta?: string|null}} [opciones]
   * @returns {Recorrido & {llego: boolean}}
   */
  caminar(respuestas, { validar = true, hasta = null } = {}) {
    const [libres, por] = this.repartir(respuestas);
    let r = { ...libres };
    /** @type {string[]} */ const visitadas = [];
    /** @type {Record<string, Record<string,string>>} */ const errores = {};
    let paso = this.desde(this.secuenciaDe(r), 0, r);
    while (paso.pantalla) {
      const pid = paso.pantalla;
      if (pid === hasta) return { visitadas, fin: null, errores, respuestas: r, llego: true };
      if (visitadas.includes(pid)) {
        errores[pid] = { '*': 'el flujo vuelve a una pantalla ya visitada (ciclo)' };
        return { visitadas, fin: null, errores, respuestas: r, llego: false };
      }
      visitadas.push(pid);
      Object.assign(r, por[pid] ?? {});
      r = this.calcularFormulas(pid, r);
      if (validar) {
        const e = this.validarPantalla(pid, r);
        if (Object.keys(e).length) { errores[pid] = e; return { visitadas, fin: null, errores, respuestas: r, llego: false }; }
      }
      paso = this.siguiente(pid, r);
    }
    return { visitadas, fin: paso.fin ?? null, errores, respuestas: r, llego: hasta === null };
  }

  /**
   * Rehace una entrevista desde el principio con sus respuestas guardadas (gemelo de Motor.recorrer). C101:
   * `respuestas` viene siempre y son las del recorrido; sin `validar` no corta por errores.
   * @param {Respuestas} respuestas @param {{validar?: boolean}} [opciones] @returns {Recorrido}
   */
  recorrer(respuestas, { validar = true } = {}) {
    const { llego: _, ...res } = this.caminar(respuestas, { validar });
    return res;
  }

  /**
   * C101 (R101.1, R101.2): lo que cuenta estando en la pantalla pid: lo libre, lo del camino hasta pid (sin cortar
   * por errores) y lo de pid. Es lo que se les pasa a siguiente, preguntas, validarPantalla y los textos; las
   * escrituras siguen yendo al almacén completo. Con pid null, solo lo libre.
   * @param {string|null} pid @param {Respuestas} respuestas @returns {Respuestas}
   */
  enRecorrido(pid, respuestas) {
    if (pid === null) return this.repartir(respuestas)[0];
    const res = this.caminar(respuestas, { validar: false, hasta: pid });
    if (!res.llego) console.warn(`C101: el recorrido no llega a ${pid}`);
    return { ...res.respuestas, ...this.dePantalla(pid, respuestas) };
  }

  /**
   * Las variables que guarda una pantalla (todas sus preguntas, visibles o no), con su vuelta. Un enunciado no
   * guarda nada (C91). Gemelo de variables_de.
   * @param {string} pid @param {Respuestas} r @returns {string[]}
   */
  variablesDe(pid, r) {
    const it = this.iteracion(pid, r);
    return this.pantalla(pid).preguntas.filter((/** @type {any} */ q) => !esEnunciado(q)).map((/** @type {any} */ q) => this.instancia(q, it).id);
  }

  /**
   * C52, R52.2: las variables respondidas que son de una pantalla que no está en `visitadas`. Lo que no es del
   * cuestionario no se toca; tampoco un enunciado (C91) ni una oculta (C98). Gemelo de fuera_de_recorrido.
   * @param {Respuestas} respuestas @param {string[]} visitadas @returns {string[]}
   */
  fueraDeRecorrido(respuestas, visitadas) {
    const propias = new Set(visitadas.flatMap((pid) => this.variablesDe(pid, respuestas)));
    /** @type {string[]} */ const out = [];
    for (const [k, v] of Object.entries(respuestas)) {
      if (v === null || v === undefined) continue;
      const [base] = partir(k);
      const raiz = k.split('.')[0];
      const qid = base.split('.')[0];
      const q = Object.hasOwn(this.preguntasPorId, qid) ? this.preguntasPorId[qid] : null;
      if (q === null || esEnunciado(q)) continue;
      if (q.oculta) continue;
      if (propias.has(raiz) || [...propias].some((x) => k === x || k.startsWith(`${x}.`))) continue;
      out.push(k);
    }
    return out.sort();
  }

  /** Lo que el puesto muestra de una pantalla, en datos (batería compartida). @param {string} pid @param {Respuestas} r */
  describirPantalla(pid, r) {
    const it = this.iteracion(pid, r);
    const p = this.pantalla(pid);
    const qs = this.preguntas(pid, r).map((q) => {
      /** @type {any} */ const d = { id: q.id, tipo: q.tipo, texto: this.texto(q.texto, r, false, it) };
      if (['simple', 'multiple', 'grilla', 'ranking'].includes(q.tipo)) d.opciones = this.opciones(q, r).map((o) => [o.codigo, o.texto]);
      if (['grilla', 'suma', 'tabla'].includes(q.tipo)) d.filas = this.filas(q, r).map((f) => [f.codigo, f.texto]);
      if (q.tipo === 'tabla') d.columnas = this.columnas(q, r).map((c) => c.id);
      const pre = this.precarga(q, r);
      if (pre !== null) d.precarga = pre;
      return d;
    });
    /** @type {any} */ const out = { pantalla: pid, texto: this.texto(p.texto, r, false, it), preguntas: qs };
    if (it) out.vuelta = `${it.texto} (${it.n} de ${it.de})`;
    return out;
  }
}
