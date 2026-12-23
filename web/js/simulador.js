// @ts-check
/**
 * C40: entrevistas simuladas. Gemelo de invoke/dominio/simulador.py (regla 9): con la misma semilla,
 * las dos dan el mismo informe y las mismas respuestas. Lo prueba la batería
 * tests/compartidos/simulacion.json desde los dos lados.
 *
 * Cada entrevista k usa la semilla de caso fnv1a(«semilla:k») (aleatorizaciones y rama, como un caso
 * real) y su propio generador de respuestas, mulberry32(fnv1a(«semilla:k:respuestas»)). C84: la entrevista k
 * es el k-ésimo caso de la rotación (ordinal k). Las respuestas
 * son válidas para cada tipo: dentro del rango, respetando exclusivas, mínimos y máximos y patrones.
 * Si una pantalla no valida después de tres intentos, la entrevista se corta y la validación queda
 * en el informe como «la que más bloquea». No escribe nada en ningún lado.
 *
 * C83 (R40.5): cada entrevista lleva `duracion` = {palabras que lee el encuestador, respuestas}, y el
 * informe `lectura` (lo mismo por pantalla) y `fatiga` (grillas de más de 10 filas y más de 3 abiertas
 * seguidas). Los segundos y el aviso de más de 20 minutos van en duracion-simulada.js, sin volver a simular.
 */
import { Motor, fnv1a, mulberry32, partir } from './motor.js';
import { contarPalabras, sinMarcas } from './formato.js';

export const MIN_ENTREVISTAS = 10;
export const MAX_ENTREVISTAS = 5000;
const INTENTOS = 3;
const MAX_PANTALLAS = 2000;
/** Lo que se prueba, en orden, en una pregunta abierta con patrón: el primero que valida queda. */
export const TEXTOS = ['respuesta simulada', 'simulado@ejemplo.com', '099123456', '12345678', 'ABC123', 'S'];
/** C83, R83.4: los umbrales de fatiga del requisito (estrictos: «más de»). */
export const MAX_FILAS_GRILLA = 10;
export const MAX_ABIERTAS_SEGUIDAS = 3;
/** C48, R48.1: una simple con más opciones que esto (o con buscar: true) usa el buscador: las opciones no se leen. */
export const LISTA_LARGA = 30;

/** @typedef {{n: number, semilla: number, fijadas?: Record<string, unknown>, guia?: Record<string, any> | null}} Opciones */

/**
 * C58, R58.3: la guía de cada entrevista, a partir del cuadro. Gemelo de repartir_guia en
 * invoke/dominio/simulador.py: por propiedad (en orden de clave), la lista de N filas (cada una
 * repetida según su cantidad, en el orden del cuadro) se baraja con mulberry32(fnv1a(«semilla:guia:clave»))
 * (Fisher–Yates, de atrás para adelante) y la entrevista k toma la k-ésima; después, en orden de k,
 * cada tramo numérico sortea su entero con el mismo generador.
 * @param {Record<string, any>} cuadro @param {number} n @param {number} semilla
 * @returns {[Record<string, any>, Record<string, string>, Record<string, number>][]}
 */
export function repartirGuia(cuadro, n, semilla) {
  /** @type {[Record<string, any>, Record<string, string>, Record<string, number>][]} */
  const salida = Array.from({ length: n }, () => [{}, {}, {}]);
  for (const clave of Object.keys(cuadro).sort(porTexto)) {
    const prop = cuadro[clave];
    const filas = prop.filas ?? [];
    /** @type {number[]} */ const lista = [];
    filas.forEach((/** @type {any} */ f, /** @type {number} */ i) => { for (let x = 0; x < Math.trunc(Number(f.n) || 0); x++) lista.push(i); });
    if (lista.length !== n) throw new Error(`las cantidades de «${clave}» suman ${lista.length} y no ${n}`);
    const azar = mulberry32(fnv1a(`${semilla}:guia:${clave}`));
    for (let i = n - 1; i > 0; i--) {
      const j = entero(azar, i + 1);
      [lista[i], lista[j]] = [lista[j], lista[i]];
    }
    lista.forEach((i, k) => {
      const f = filas[i];
      const [valores, textos, filasK] = salida[k];
      filasK[clave] = i;
      if (f.sin_valor) return;
      if (prop.tipo === 'numerica') {
        const lo = Math.trunc(Number(f.desde)), hi = Math.trunc(Number(f.hasta));
        const v = hi >= lo ? lo + entero(azar, hi - lo + 1) : lo;
        valores[clave] = v; textos[clave] = String(v);
      } else {
        valores[clave] = f.valor; textos[clave] = String(f.texto || f.valor);
      }
    });
  }
  return salida;
}

/** Cómo se nombra una fila del cuadro en el informe. @param {any} prop @param {any} f */
export function etiquetaFila(prop, f) {
  if (f.sin_valor) return '(sin valor)';
  if (prop.tipo === 'numerica') return `${Math.trunc(Number(f.desde))}–${Math.trunc(Number(f.hasta))}`;
  return String(f.texto || f.valor);
}

/** El orden de Python (por punto de código) para claves ASCII. @param {string} a @param {string} b */
const porTexto = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

/**
 * @param {any} definicion @param {Opciones} o
 * @returns {any} el informe (R40.2) y las entrevistas, para la exportación (R40.3)
 */
export function simular(definicion, o) {
  const n = Math.max(MIN_ENTREVISTAS, Math.min(MAX_ENTREVISTAS, Math.trunc(o.n)));
  const semilla = Math.trunc(o.semilla) >>> 0;
  const fijadas = o.fijadas ?? {};
  // C58: sin cuadro, la guía queda vacía, como en C40.
  const guia = o.guia && Object.keys(o.guia).length ? o.guia : null;
  const guias = guia ? repartirGuia(guia, n, semilla) : null;
  /** @type {Record<string, {valor: string, entrevistas: number, con_fin: number}[]>} */
  const porValor = {};
  for (const clave of Object.keys(guia ?? {}).sort(porTexto)) {
    porValor[clave] = (guia?.[clave].filas ?? []).map((/** @type {any} */ f) => ({ valor: etiquetaFila(guia?.[clave], f), entrevistas: 0, con_fin: 0 }));
  }
  /** @type {Record<string, number>} */ const alcanzadas = {};
  /** @type {Record<string, number>} */ const fines = {};
  /** @type {Record<string, number>} */ const ramas = {};
  /** @type {Map<string, any>} */ const bloqueos = new Map();
  /** @type {Map<string, any>} */ const avisos = new Map();
  /** @type {{entrevista: number, mensaje: string}[]} */ const errores = [];
  /** @type {number[]} */ const largos = [];
  /** @type {Record<string, {visitas: number, palabras: number, respuestas: number}>} */ const lecturaPorPantalla = {};
  /** @type {Map<string, any>} */ const grillas = new Map();
  /** @type {Map<string, any>} */ const abiertas = new Map();
  const entrevistas = [];
  let sinFin = 0;
  for (let k = 0; k < n; k++) {
    const semillaCaso = fnv1a(`${semilla}:${k}`);
    const [valores, textosGuia, filasGuia] = guias ? guias[k] : [{}, {}, {}];
    const m = new Motor(definicion, valores, semillaCaso, textosGuia, k);
    const azar = mulberry32(fnv1a(`${semilla}:${k}:respuestas`));
    if (m.rama !== null) ramas[m.rama] = (ramas[m.rama] ?? 0) + 1;
    /** @type {Record<string, any>} */ let r = { ...fijadas };
    /** @type {string[]} */ const visitadas = [];
    let largo = 0;
    let palabras = 0, respuestas = 0;
    // C83: lo que esta entrevista ya contó (una vez por entrevista) y la racha de abiertas en curso.
    /** @type {Set<string>} */ const vistas = new Set();
    /** @type {[string, string][]} */ const racha = [];
    const cerrarRacha = () => {
      if (racha.length > MAX_ABIERTAS_SEGUIDAS) {
        const clave = racha.map(([, q]) => q).join('\u0000');
        const x = abiertas.get(clave) ?? { pantalla: racha[0][0], desde: racha[0][1], hasta: racha[racha.length - 1][1], preguntas: racha.length, veces: 0 };
        abiertas.set(clave, x);
        if (!vistas.has(`abiertas\u0000${clave}`)) { vistas.add(`abiertas\u0000${clave}`); x.veces++; }
      }
      racha.length = 0;
    };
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
          // C74: una pregunta marcada no se responde; si traba el flujo, queda trabado.
          for (const q of m.preguntas(pid, r)) if (q.tipo !== 'formula' && q.tipo !== 'enunciado' && !(q.id in fijadas) && !q.no_simular) generar(m, q, r, azar);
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
        // C91: un enunciado se lee (está en qs, sus palabras cuentan) pero no es una pregunta del largo.
        const qs = m.preguntas(pid, r).filter((/** @type {any} */ q) => q.tipo !== 'formula');
        largo += qs.filter((/** @type {any} */ q) => q.tipo !== 'enunciado').length;
        // C83: lo que se lee y lo que se contesta en esta pantalla.
        const [w, nR] = lectura(m, pid, qs, r);
        palabras += w;
        respuestas += nR;
        const lp = lecturaPorPantalla[base] ?? (lecturaPorPantalla[base] = { visitas: 0, palabras: 0, respuestas: 0 });
        lp.visitas++;
        lp.palabras += w;
        lp.respuestas += nR;
        for (const q of qs) {
          const qbase = partir(q.id)[0];
          if (q.tipo === 'texto') { racha.push([base, qbase]); continue; }
          if (q.tipo === 'enunciado') continue; // C91: como la fórmula, no corta la racha de abiertas
          cerrarRacha();
          const nf = q.tipo === 'grilla' ? m.filas(q, r).length : 0;
          if (nf > MAX_FILAS_GRILLA) {
            const clave = `${base}\u0000${qbase}`;
            const g = grillas.get(clave) ?? { pantalla: base, pregunta: qbase, filas: nf, veces: 0 };
            grillas.set(clave, g);
            g.filas = Math.max(g.filas, nf);
            if (!vistas.has(`grilla\u0000${clave}`)) { vistas.add(`grilla\u0000${clave}`); g.veces++; }
          }
        }
        paso = m.siguiente(pid, r);
      }
      if (!paso.pantalla && paso.fin != null) fin = Number(paso.fin);
    } catch (x) {
      if (errores.length < 20) errores.push({ entrevista: k + 1, mensaje: String(/** @type {any} */ (x)?.message ?? x) });
    }
    cerrarRacha(); // también la de una entrevista que cortó un bloqueo o un error
    if (fin === null) sinFin++;
    else fines[String(fin)] = (fines[String(fin)] ?? 0) + 1;
    largos.push(largo);
    /** @type {any} */
    const ek = { numero: k + 1, semilla: semillaCaso, rotacion: k, rama: m.rama, fin, visitadas, respuestas: r, duracion: { palabras, respuestas } };
    if (guia) {
      ek.guia = Object.fromEntries(Object.keys(guia).sort(porTexto).map((c) => [c, valores[c] ?? null]));
      for (const [clave, i] of Object.entries(filasGuia)) {
        porValor[clave][i].entrevistas++;
        if (fin !== null) porValor[clave][i].con_fin++;
      }
    }
    entrevistas.push(ek);
  }
  const todas = [];
  for (const b of definicion.bloques) for (const p of b.pantallas) todas.push(p.id);
  const suma = largos.reduce((a, b) => a + b, 0);
  /** @type {any} */
  const informe = {
    n, semilla,
    fines: ordenar(fines), sin_fin: sinFin,
    alcanzadas: Object.fromEntries(todas.map((p) => [p, alcanzadas[p] ?? 0])),
    nunca: todas.filter((p) => !alcanzadas[p]),
    bloqueos: [...bloqueos.values()].sort(porVeces),
    avisos: [...avisos.values()].sort(porVeces),
    largo: { media: Math.floor((suma / n) * 100 + 0.5) / 100, minimo: Math.min(...largos), maximo: Math.max(...largos) },
    ramas: ordenar(ramas),
    errores,
    lectura: Object.fromEntries(todas.map((p) => [p, lecturaPorPantalla[p] ?? { visitas: 0, palabras: 0, respuestas: 0 }])),
    fatiga: {
      grillas: [...grillas.values()].sort((a, b) => b.veces - a.veces || cmp(a.pantalla, b.pantalla) || cmp(a.pregunta, b.pregunta)),
      abiertas: [...abiertas.values()].sort((a, b) => b.veces - a.veces || cmp(a.pantalla, b.pantalla) || cmp(a.desde, b.desde)
        || cmp(a.hasta, b.hasta) || a.preguntas - b.preguntas),
    },
    entrevistas,
  };
  if (guia) informe.guia = porValor;
  return informe;
}

/** @param {Record<string, number>} x */
const ordenar = (x) => Object.fromEntries(Object.entries(x).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));
/** @param {any} a @param {any} b */
const porVeces = (a, b) => b.veces - a.veces || (a.pantalla < b.pantalla ? -1 : a.pantalla > b.pantalla ? 1 : 0) || (a.mensaje < b.mensaje ? -1 : a.mensaje > b.mensaje ? 1 : 0);

/** @param {string} a @param {string} b */
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

/**
 * C83, R83.2: [palabras que lee el encuestador, respuestas] en una visita a la pantalla. Gemela de
 * _lectura en invoke/dominio/simulador.py: el speech y el texto de cada pregunta; las opciones de simple,
 * múltiple y ranking (no las de una simple con buscador, C48); en grilla, filas y escala una vez; en
 * suma, las filas; en tabla, filas y columnas. La ayuda y la presentación no se leen. Respuestas: una por
 * pregunta; en grilla y suma, una por fila; en tabla, una por celda.
 * @param {Motor} m @param {string} pid @param {any[]} qs @param {Record<string, any>} r @returns {[number, number]}
 */
function lectura(m, pid, qs, r) {
  const it = m.iteracion(pid, r);
  const w = (/** @type {any} */ t) => contarPalabras(sinMarcas(m.texto(t, r, false, it)));
  const ws = (/** @type {any[]} */ xs) => xs.reduce((s, x) => s + contarPalabras(sinMarcas(x.texto)), 0);
  let palabras = w(m.pantalla(pid).texto);
  let respuestas = 0;
  for (const q of qs) {
    const t = q.tipo;
    palabras += w(q.texto);
    if (t === 'enunciado') continue; // C91, R91.4: sus palabras sí, ninguna respuesta (ni su ayuda)
    if (t === 'simple' || t === 'multiple' || t === 'ranking') {
      const ops = m.opciones(q, r);
      if (!(t === 'simple' && (q.buscar === true || (q.buscar !== false && ops.length > LISTA_LARGA)))) palabras += ws(ops);
      respuestas += 1;
    } else if (t === 'grilla') {
      const filas = m.filas(q, r);
      palabras += ws(filas) + ws(m.opciones(q, r));
      respuestas += filas.length;
    } else if (t === 'suma') {
      const filas = m.filas(q, r);
      palabras += ws(filas);
      respuestas += filas.length;
    } else if (t === 'tabla') {
      const filas = m.filas(q, r), cols = m.columnas(q, r);
      palabras += ws(filas) + ws(cols);
      respuestas += filas.length * cols.length;
    } else respuestas += 1;
  }
  return [palabras, respuestas];
}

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

/**
 * Lo que le toca a un ítem al repartir un total (la suma de C43 y la columna con total de C86):
 * la última fila se lleva lo que falta; las demás, al azar entre 0 y lo que queda (tope `maximo`).
 * @param {any} spec @param {number} resto @param {boolean} ultima @param {() => number} azar @returns {number}
 */
function parte(spec, resto, ultima, azar) {
  if (ultima) return resto;
  const tope = spec.maximo !== undefined ? Math.min(resto, Math.floor(spec.maximo)) : resto;
  return entero(azar, Math.max(tope, 0) + 1);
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
      const v = parte(q, resto, i === filas.length - 1, azar);
      resto -= v;
      r[`${q.id}.${f.codigo}`] = String(v);
    });
  } else if (t === 'tabla') {
    const cols = m.columnas(q, r);
    const filas = m.filas(q, r);
    // C86: una columna con total se reparte como la suma; lo que falta va a la última fila visible.
    /** @type {Map<string, number>} */ const restos = new Map();
    for (const c of cols) if (c.tipo === 'numero' && 'total' in c) restos.set(c.id, Math.floor(c.total));
    filas.forEach((/** @type {any} */ f, /** @type {number} */ i) => {
      for (const c of cols) {
        const v = `${q.id}.${f.codigo}.${c.id}`;
        const ops = c.opciones ?? [];
        if (c.tipo === 'simple') { if (ops.length) r[v] = ops[entero(azar, ops.length)].codigo; }
        else if (c.tipo === 'multiple') { if (ops.length) r[v] = elegidas(ops, c, azar); }
        else if (c.tipo === 'numero' && restos.has(c.id)) {
          const resto = /** @type {number} */ (restos.get(c.id));
          const x = parte(c, resto, i === filas.length - 1, azar);
          restos.set(c.id, resto - x);
          r[v] = String(x);
        } else if (c.tipo === 'numero') r[v] = numeroPara(c, azar);
        else if (c.tipo === 'fecha') r[v] = fecha(azar);
        else r[v] = textoPara(m, { ...c, id: v, tipo: 'texto' }, r);
      }
    });
  } else if (t === 'numero' || t === 'codigo') r[q.id] = numeroPara(q, azar);
  else if (t === 'fecha') r[q.id] = fecha(azar);
  else if (t === 'hora') r[q.id] = hora(azar);
  else if (t === 'texto') r[q.id] = textoPara(m, q, r);
}
