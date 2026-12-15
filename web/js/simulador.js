// @ts-check
/**
 * C40: entrevistas simuladas. Gemelo de invoke/dominio/simulador.py (regla 9): con la misma semilla,
 * las dos dan el mismo informe y las mismas respuestas. Lo prueba la batería
 * tests/compartidos/simulacion.json desde los dos lados.
 *
 * Cada entrevista k usa la semilla de caso fnv1a(«semilla:k») (aleatorizaciones y rama, como un caso
 * real) y su propio generador de respuestas, mulberry32(fnv1a(«semilla:k:respuestas»)). Las respuestas
 * son válidas para cada tipo: dentro del rango, respetando exclusivas, mínimos y máximos y patrones.
 * Si una pantalla no valida después de tres intentos, la entrevista se corta y la validación queda
 * en el informe como «la que más bloquea». No escribe nada en ningún lado.
 */
import { Motor, fnv1a, mulberry32, partir } from './motor.js';

export const MIN_ENTREVISTAS = 10;
export const MAX_ENTREVISTAS = 5000;
const INTENTOS = 3;
const MAX_PANTALLAS = 2000;
/** Lo que se prueba, en orden, en una pregunta abierta con patrón: el primero que valida queda. */
export const TEXTOS = ['respuesta simulada', 'simulado@ejemplo.com', '099123456', '12345678', 'ABC123', 'S'];

/** @typedef {{n: number, semilla: number, fijadas?: Record<string, unknown>}} Opciones */

/**
 * @param {any} definicion @param {Opciones} o
 * @returns {any} el informe (R40.2) y las entrevistas, para la exportación (R40.3)
 */
export function simular(definicion, o) {
  const n = Math.max(MIN_ENTREVISTAS, Math.min(MAX_ENTREVISTAS, Math.trunc(o.n)));
  const semilla = Math.trunc(o.semilla) >>> 0;
  const fijadas = o.fijadas ?? {};
  /** @type {Record<string, number>} */ const alcanzadas = {};
  /** @type {Record<string, number>} */ const fines = {};
  /** @type {Record<string, number>} */ const ramas = {};
  /** @type {Map<string, any>} */ const bloqueos = new Map();
  /** @type {Map<string, any>} */ const avisos = new Map();
  /** @type {{entrevista: number, mensaje: string}[]} */ const errores = [];
  /** @type {number[]} */ const largos = [];
  const entrevistas = [];
  let sinFin = 0;
  for (let k = 0; k < n; k++) {
    const semillaCaso = fnv1a(`${semilla}:${k}`);
    const m = new Motor(definicion, {}, semillaCaso);
    const azar = mulberry32(fnv1a(`${semilla}:${k}:respuestas`));
    if (m.rama !== null) ramas[m.rama] = (ramas[m.rama] ?? 0) + 1;
    /** @type {Record<string, any>} */ let r = { ...fijadas };
    /** @type {string[]} */ const visitadas = [];
    let largo = 0;
    /** @type {number|null} */ let fin = null;
    try {
      let paso = m.primera(r);
      while (paso.pantalla) {
        const pid = paso.pantalla;
        if (visitadas.includes(pid) || visitadas.length >= MAX_PANTALLAS) throw new Error(`el flujo vuelve a la pantalla ${pid} (ciclo)`);
        visitadas.push(pid);
        const base = partir(pid)[0];
        alcanzadas[base] = (alcanzadas[base] ?? 0) + 1;
        /** @type {Record<string, string>} */ let e = {};
        for (let intento = 0; intento < INTENTOS; intento++) {
          for (const q of m.preguntas(pid, r)) if (q.tipo !== 'formula' && !(q.id in fijadas)) generar(m, q, r, azar);
          r = m.calcularFormulas(pid, r);
          e = m.validarPantalla(pid, r);
          if (!Object.keys(e).length) break;
        }
        if (Object.keys(e).length) {
          for (const [variable, mensaje] of Object.entries(e)) {
            const clave = `${base}\u0000${variable}\u0000${mensaje}`;
            const x = bloqueos.get(clave) ?? { pantalla: base, variable: variable === '*' ? '' : partir(variable)[0], mensaje, veces: 0 };
            x.veces++;
            bloqueos.set(clave, x);
          }
          break;
        }
        for (const a of m.avisos(pid, r)) {
          const clave = `${base}\u0000${a.indice}`;
          const x = avisos.get(clave) ?? { pantalla: base, mensaje: a.error, veces: 0 };
          x.veces++;
          avisos.set(clave, x);
        }
        largo += m.preguntas(pid, r).filter((/** @type {any} */ q) => q.tipo !== 'formula').length;
        paso = m.siguiente(pid, r);
      }
      if (!paso.pantalla && paso.fin != null) fin = Number(paso.fin);
    } catch (x) {
      if (errores.length < 20) errores.push({ entrevista: k + 1, mensaje: String(/** @type {any} */ (x)?.message ?? x) });
    }
    if (fin === null) sinFin++;
    else fines[String(fin)] = (fines[String(fin)] ?? 0) + 1;
    largos.push(largo);
    entrevistas.push({ numero: k + 1, semilla: semillaCaso, rama: m.rama, fin, visitadas, respuestas: r });
  }
  const todas = [];
  for (const b of definicion.bloques) for (const p of b.pantallas) todas.push(p.id);
  const suma = largos.reduce((a, b) => a + b, 0);
  return {
    n, semilla,
    fines: ordenar(fines), sin_fin: sinFin,
    alcanzadas: Object.fromEntries(todas.map((p) => [p, alcanzadas[p] ?? 0])),
    nunca: todas.filter((p) => !alcanzadas[p]),
    bloqueos: [...bloqueos.values()].sort(porVeces),
    avisos: [...avisos.values()].sort(porVeces),
    largo: { media: Math.floor((suma / n) * 100 + 0.5) / 100, minimo: Math.min(...largos), maximo: Math.max(...largos) },
    ramas: ordenar(ramas),
    errores,
    entrevistas,
  };
}

/** @param {Record<string, number>} x */
const ordenar = (x) => Object.fromEntries(Object.entries(x).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));
/** @param {any} a @param {any} b */
const porVeces = (a, b) => b.veces - a.veces || (a.pantalla < b.pantalla ? -1 : a.pantalla > b.pantalla ? 1 : 0) || (a.mensaje < b.mensaje ? -1 : a.mensaje > b.mensaje ? 1 : 0);

/** Un entero en [0, n). @param {() => number} azar @param {number} n */
const entero = (azar, n) => Math.floor(azar() * n);

/** k índices distintos de n, en el orden en que salieron. @param {() => number} azar @param {number} n @param {number} k */
function elegir(azar, n, k) {
  const idx = Array.from({ length: n }, (_, i) => i);
  for (let i = 0; i < k; i++) {
    const j = i + entero(azar, n - i);
    [idx[i], idx[j]] = [idx[j], idx[i]];
  }
  return idx.slice(0, k);
}

/** Un número válido para la pregunta o la columna, como texto. @param {any} q @param {() => number} azar */
function numeroPara(q, azar) {
  const lo = Math.ceil(q.minimo ?? 0);
  const hi = Math.floor(q.maximo ?? lo + 100);
  if (hi < lo) return String(lo);
  return String(lo + entero(azar, hi - lo + 1));
}

/** @param {() => number} azar */
function fecha(azar) {
  const a = 2000 + entero(azar, 25), m = 1 + entero(azar, 12), d = 1 + entero(azar, 28);
  return `${a}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
}

/** @param {() => number} azar */
function hora(azar) {
  const h = entero(azar, 24), m = entero(azar, 60);
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

/** El primero de TEXTOS que la pregunta acepta. @param {Motor} m @param {any} q @param {Record<string, any>} r */
function textoPara(m, q, r) {
  for (const t of TEXTOS) if (m.validarPregunta({ ...q, obligatoria: true }, { ...r, [q.id]: t }) === null) return t;
  return TEXTOS[0];
}

/** Elegidas de una múltiple: entre el mínimo y el máximo, y una exclusiva va sola. @param {any[]} ops @param {any} q @param {() => number} azar */
function elegidas(ops, q, azar) {
  const n = ops.length;
  const minimo = Math.min(n, Math.max(1, q.min_respuestas ?? 1));
  const maximo = Math.max(minimo, Math.min(n, q.max_respuestas ?? n));
  const k = minimo + entero(azar, maximo - minimo + 1);
  const xs = elegir(azar, n, k).sort((a, b) => a - b).map((i) => ops[i]);
  const excl = xs.find((o) => o.exclusiva);
  return (excl && xs.length > 1 ? xs.filter((o) => !o.exclusiva) : xs).map((o) => o.codigo);
}

/** Carga en `r` una respuesta al azar para la pregunta. @param {Motor} m @param {any} q @param {Record<string, any>} r @param {() => number} azar */
function generar(m, q, r, azar) {
  const t = q.tipo;
  if (t === 'simple') {
    const ops = m.opciones(q, r);
    if (!ops.length) return;
    const o = ops[entero(azar, ops.length)];
    r[q.id] = o.codigo;
    if (o.otro) r[`${q.id}.otro`] = 'otro simulado';
  } else if (t === 'multiple') {
    const ops = m.opciones(q, r);
    if (!ops.length) return;
    const xs = elegidas(ops, q, azar);
    r[q.id] = xs;
    if (ops.some((/** @type {any} */ o) => o.otro && xs.includes(o.codigo))) r[`${q.id}.otro`] = 'otro simulado';
  } else if (t === 'grilla') {
    const ops = m.opciones(q, r);
    const celda = q.tipo_celda ?? 'simple';
    for (const f of m.filas(q, r)) {
      const v = `${q.id}.${f.codigo}`;
      if (celda === 'simple') { if (ops.length) r[v] = ops[entero(azar, ops.length)].codigo; }
      else if (celda === 'multiple') { if (ops.length) r[v] = elegidas(ops, {}, azar); }
      else if (celda === 'numero') r[v] = numeroPara(q, azar);
      else r[v] = 'respuesta simulada';
    }
  } else if (t === 'ranking') {
    const ops = m.opciones(q, r);
    const k = Math.min(q.posiciones ?? ops.length, ops.length);
    if (k) r[q.id] = elegir(azar, ops.length, k).map((i) => ops[i].codigo);
  } else if (t === 'suma') {
    const filas = m.filas(q, r);
    let resto = Math.floor(q.total ?? 100);
    filas.forEach((/** @type {any} */ f, /** @type {number} */ i) => {
      let v;
      if (i === filas.length - 1) v = resto;
      else { const tope = q.maximo !== undefined ? Math.min(resto, Math.floor(q.maximo)) : resto; v = entero(azar, Math.max(tope, 0) + 1); }
      resto -= v;
      r[`${q.id}.${f.codigo}`] = String(v);
    });
  } else if (t === 'tabla') {
    const cols = m.columnas(q, r);
    for (const f of m.filas(q, r)) {
      for (const c of cols) {
        const v = `${q.id}.${f.codigo}.${c.id}`;
        const ops = c.opciones ?? [];
        if (c.tipo === 'simple') { if (ops.length) r[v] = ops[entero(azar, ops.length)].codigo; }
        else if (c.tipo === 'multiple') { if (ops.length) r[v] = elegidas(ops, c, azar); }
        else if (c.tipo === 'numero') r[v] = numeroPara(c, azar);
        else if (c.tipo === 'fecha') r[v] = fecha(azar);
        else r[v] = textoPara(m, { ...c, id: v, tipo: 'texto' }, r);
      }
    }
  } else if (t === 'numero' || t === 'codigo') r[q.id] = numeroPara(q, azar);
  else if (t === 'fecha') r[q.id] = fecha(azar);
  else if (t === 'hora') r[q.id] = hora(azar);
  else if (t === 'texto') r[q.id] = textoPara(m, q, r);
}
