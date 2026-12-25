// @ts-check
/**
 * El editor de cuestionarios sin DOM (C34, C35, C45, C48): cómo un formulario va y vuelve de un
 * objeto, cómo se renombra, duplica, mueve y borra sin romper referencias, el historial para
 * deshacer, la carga de opciones pegadas y la comparación de dos versiones. editor.js pinta; esto
 * decide, y tests/js/editor_modelo.test.mjs lo prueba con los cuestionarios de tests/compartidos/.
 *
 * La regla de C34 (R34.1): Aplicar parte del objeto que ya existe y pisa solo lo que el formulario
 * muestra. Además, un campo que nadie tocó no se reescribe: si lo que muestra el formulario es lo
 * mismo que mostraba al abrirse, el valor original queda como estaba (sin normalizar `""` a nada, ni
 * `true` a su valor por defecto). Así el ida y vuelta de R34.5 es idéntico por construcción.
 */
import { origenes, preguntasEnOrden, referenciable } from './estructura.js';
import { variables as variablesExpr } from './expresiones.js';
import { normalizado } from './guardar.js';
import { AYUDA_AVANCE, MOTIVOS, motivoSinAvance } from './avance.js';

// ───────────────────────────── formularios (C34) ─────────────────────────────

/**
 * @typedef {object} Campo
 * @property {string} k ruta en el objeto («presentacion.texto»)
 * @property {'texto'|'area'|'numero'|'check'|'select'|'tri'|'json'|'orden'} tipo
 * @property {string} etiqueta
 * @property {[string, string][]} [opciones] para select: [valor, etiqueta]
 * @property {unknown} [porDefecto] lo que vale cuando no está (check y select): ese valor no se escribe
 * @property {boolean} [rico] admite referencias (C13) y formato (C51)
 * @property {boolean} [requerido]
 * @property {string} [ayuda] una línea debajo del control
 * @property {string} [deshabilitado] el control se pinta apagado y esto dice por qué (C95, R95.4)
 */

export const TIPOS_PREGUNTA = ['simple', 'multiple', 'ranking', 'grilla', 'suma', 'tabla', 'texto', 'numero', 'fecha', 'hora', 'codigo', 'formula', 'enunciado'];
/** C91: lo único que lleva un enunciado (`oculta` es de C98). Gemelo de CAMPOS_ENUNCIADO de cuestionario.py. */
export const CAMPOS_ENUNCIADO = ['id', 'tipo', 'texto', 'ayuda', 'mostrar_si', 'oculta'];
export const TIPOS_CELDA = ['simple', 'multiple', 'numero', 'texto'];
export const TIPOS_COLUMNA = ['simple', 'multiple', 'numero', 'texto', 'fecha'];
/** Las que tienen opciones. */
export const CON_OPCIONES = ['simple', 'multiple', 'ranking', 'grilla'];
/** Las que tienen filas. */
export const CON_FILAS = ['grilla', 'suma', 'tabla'];

/** @param {string} k @param {string} etiqueta @param {Partial<Campo>} [x] @returns {Campo} */
const c = (k, etiqueta, x = {}) => ({ k, etiqueta, tipo: 'texto', ...x });

/**
 * P-C84: los dos modos de orden. «Aleatorizar» es el de siempre (true en el JSON) y «Rotar» el nuevo
 * ("rotar"): reparte los órdenes en forma cíclica entre los casos del estudio.
 */
export const MODOS_ORDEN = /** @type {[string, string][]} */ ([['', 'Como está escrito'], ['aleatorizar', 'Aleatorizar'], ['rotar', 'Rotar']]);
export const AYUDA_ORDEN = 'Aleatorizar: cada caso ve un orden al azar. Rotar: los órdenes se reparten en forma cíclica entre los casos; con n elementos, cada uno sale primero en uno de cada n casos.';
/** @param {string} k @param {string} etiqueta @returns {Campo} */
const orden = (k, etiqueta) => c(k, etiqueta, { tipo: 'orden', opciones: MODOS_ORDEN, ayuda: AYUDA_ORDEN });

/** C98, R98.1: la casilla de la pregunta oculta. */
export const AYUDA_OCULTA = 'No se le muestra al encuestador y no corre su lógica. Lo ya respondido queda en la base, la exportación y el diccionario. No se puede ocultar si otra cosa la usa.';
const campoOculta = () => c('oculta', 'Oculta: no se le muestra al encuestador (C98)', { tipo: 'check', porDefecto: false, ayuda: AYUDA_OCULTA });

/**
 * C95: la casilla del avance automático. Si la pantalla no califica (R95.2, R95.4), se pinta apagada y dice
 * por qué: el editor no la ofrece.
 * @param {any} p la pantalla
 */
export function campoAvance(p) {
  const m = motivoSinAvance(p);
  return c('avance_automatico', 'Avance automático: responder pasa a la siguiente (C95)', { tipo: 'check', porDefecto: false, ayuda: AYUDA_AVANCE,
    ...(m ? { deshabilitado: `No se puede: ${MOTIVOS[m]}.` } : {}) });
}

/**
 * Los campos simples que muestra el formulario de cada elemento. Lo que tiene su propio editor
 * (opciones, filas, columnas, condiciones, flujo, validaciones, origen, repetir, precargar) no está acá.
 * @param {'cuestionario'|'bloque'|'pantalla'|'pregunta'|'columna'} tipo @param {any} obj
 * @returns {Campo[]}
 */
export function camposDe(tipo, obj) {
  if (tipo === 'cuestionario') {
    return [c('id', 'Identificador', { requerido: true }), c('nombre', 'Nombre', { requerido: true }),
      c('presentacion.texto', 'Presentación (speech inicial)', { tipo: 'area', rico: true }),
      c('presentacion.ayuda', 'Ayuda de la presentación', { tipo: 'area', rico: true }),
      c('fuera_de_recorrido', 'Respuestas que quedan fuera del recorrido (C52)', { tipo: 'select', porDefecto: 'descartar',
        opciones: [['descartar', 'Se descartan al completar'], ['conservar', 'Se conservan y se marcan en la exportación']] })];
  }
  if (tipo === 'bloque') {
    return [c('id', 'Identificador', { requerido: true }), orden('aleatorizar', 'Orden de sus pantallas'),
      c('mostrar_al_azar', 'Mostrar solo k de sus pantallas, al azar (C42)', { tipo: 'numero' })];
  }
  if (tipo === 'pantalla') {
    return [c('id', 'Identificador', { requerido: true }), c('texto', 'Speech', { tipo: 'area', rico: true }), c('ayuda', 'Ayuda', { tipo: 'area', rico: true }),
      orden('aleatorizar', 'Orden de sus preguntas (C42)'), campoAvance(obj)];
  }
  if (tipo === 'columna') {
    const x = [c('id', 'Identificador', { requerido: true }), c('texto', 'Encabezado'),
      c('tipo', 'Tipo', { tipo: 'select', opciones: TIPOS_COLUMNA.map((t) => [t, t]) }),
      c('obligatoria', 'Obligatoria', { tipo: 'check', porDefecto: true })];
    // C86, R49.6: el total de la columna, con la misma etiqueta que la suma.
    if (obj.tipo === 'numero') x.push(c('minimo', 'Mínimo', { tipo: 'numero' }), c('maximo', 'Máximo', { tipo: 'numero' }), c('decimales', 'Decimales', { tipo: 'numero' }),
      c('total', 'Tienen que sumar', { tipo: 'numero' }));
    if (obj.tipo === 'texto') x.push(c('largo_maximo', 'Largo máximo', { tipo: 'numero' }), c('patron', 'Patrón (regex)'));
    return x;
  }
  const t = obj.tipo;
  // C91: un enunciado se lee y no pregunta nada: sin variable, obligatoria, error ni simulador.
  if (t === 'enunciado') {
    return [c('id', 'Identificador', { requerido: true }), c('tipo', 'Tipo', { tipo: 'select', opciones: TIPOS_PREGUNTA.map((y) => [y, y]) }),
      c('texto', 'Texto que se lee', { tipo: 'area', rico: true }), c('ayuda', 'Ayuda', { tipo: 'area', rico: true }), campoOculta()];
  }
  const x = [c('id', 'Variable', { requerido: true }), c('tipo', 'Tipo', { tipo: 'select', opciones: TIPOS_PREGUNTA.map((y) => [y, y]) }),
    c('texto', 'Texto', { tipo: 'area', rico: true }), c('ayuda', 'Ayuda', { tipo: 'area', rico: true }),
    c('obligatoria', 'Obligatoria', { tipo: 'check', porDefecto: true }), campoOculta()];
  if (['simple', 'multiple', 'ranking'].includes(t)) {
    x.push(orden('aleatorizar_opciones', 'Orden de las opciones: Aleatorizar opciones o Rotar'),
      c('opciones_al_azar', 'Mostrar solo k opciones al azar, más las fijas (C42)', { tipo: 'numero' }));
  }
  if (t === 'simple') x.push(c('buscar', 'Buscador en el puesto (C48)', { tipo: 'tri', opciones: [['', 'Automático (más de 30 opciones)'], ['si', 'Siempre'], ['no', 'Nunca']] }));
  if (t === 'multiple') x.push(c('min_respuestas', 'Mínimo de respuestas', { tipo: 'numero' }), c('max_respuestas', 'Máximo de respuestas', { tipo: 'numero' }));
  if (t === 'ranking') x.push(c('posiciones', 'Posiciones a ordenar (k)', { tipo: 'numero' }));
  if (t === 'grilla') x.push(c('tipo_celda', 'Respuesta por fila', { tipo: 'select', porDefecto: 'simple', opciones: TIPOS_CELDA.map((y) => [y, y]) }));
  if (CON_FILAS.includes(t)) x.push(orden('aleatorizar_filas', 'Orden de las filas'));
  if (t === 'suma') x.push(c('total', 'Tienen que sumar', { tipo: 'numero' }), c('maximo', 'Máximo por ítem', { tipo: 'numero' }), c('decimales', 'Decimales', { tipo: 'numero' }));
  if (t === 'numero' || t === 'codigo') x.push(c('minimo', 'Mínimo', { tipo: 'numero' }), c('maximo', 'Máximo', { tipo: 'numero' }), c('decimales', 'Decimales', { tipo: 'numero' }));
  if (t === 'texto') x.push(c('largo_maximo', 'Largo máximo', { tipo: 'numero' }), c('patron', 'Patrón (regex)'));
  if (t === 'formula') x.push(c('expresion', 'Expresión', { tipo: 'json' }));
  x.push(c('error', 'Mensaje de error propio'));
  // C74: solo la mira el simulador; en la entrevista real no hace nada.
  if (t !== 'formula') x.push(c('no_simular', 'El simulador no la responde (C74)', { tipo: 'check', porDefecto: false }));
  return x;
}

/** @param {any} obj @param {string} ruta */
export function obtener(obj, ruta) {
  let x = obj;
  for (const k of ruta.split('.')) { if (x == null) return undefined; x = x[k]; }
  return x;
}

/** Escribe (o borra, con undefined) y limpia el objeto padre que queda vacío. @param {any} obj @param {string} ruta @param {unknown} v */
export function poner(obj, ruta, v) {
  const ks = ruta.split('.');
  const ultimo = /** @type {string} */ (ks.pop());
  let x = obj;
  const cadena = [];
  for (const k of ks) {
    if (x[k] == null || typeof x[k] !== 'object') { if (v === undefined) return; x[k] = {}; }
    cadena.push([x, k]);
    x = x[k];
  }
  if (v === undefined) delete x[ultimo]; else x[ultimo] = v;
  for (let i = cadena.length - 1; i >= 0; i--) {
    const [p, k] = cadena[i];
    if (Object.keys(p[k]).length === 0) delete p[k]; else break;
  }
}

/**
 * Lo que el campo muestra para el valor del objeto: texto para un input, booleano para una casilla.
 * @param {Campo} campo @param {any} obj @returns {string|boolean}
 */
export function mostrar(campo, obj) {
  const v = obtener(obj, campo.k);
  if (campo.tipo === 'check') return v === undefined ? !!campo.porDefecto : !!v;
  if (campo.tipo === 'tri') return v === true ? 'si' : v === false ? 'no' : '';
  if (campo.tipo === 'orden') return v === 'rotar' ? 'rotar' : v ? 'aleatorizar' : '';
  if (campo.tipo === 'json') return v === undefined ? '' : JSON.stringify(v);
  if (campo.tipo === 'select') return v === undefined ? String(campo.porDefecto ?? '') : String(v);
  return v == null ? '' : String(v);
}

/**
 * El valor que el formulario escribe para lo que muestra; undefined es «sin el campo».
 * @param {Campo} campo @param {string|boolean} crudo
 */
export function leerCampo(campo, crudo) {
  if (campo.tipo === 'check') return crudo === !!campo.porDefecto ? undefined : !!crudo;
  if (campo.tipo === 'tri') return crudo === 'si' ? true : crudo === 'no' ? false : undefined;
  if (campo.tipo === 'orden') return crudo === 'rotar' ? 'rotar' : crudo === 'aleatorizar' ? true : undefined;
  const t = String(crudo);
  if (campo.tipo === 'select') return t === '' || t === String(campo.porDefecto ?? '') ? undefined : t;
  if (campo.tipo === 'json') {
    if (!t.trim()) return undefined;
    try { return JSON.parse(t); } catch { throw new Error(`${campo.etiqueta}: no es JSON válido`); }
  }
  if (campo.tipo === 'numero') {
    if (!t.trim()) return undefined;
    const n = Number(t);
    if (!Number.isFinite(n)) throw new Error(`${campo.etiqueta}: no es un número`);
    return n;
  }
  if (campo.requerido) {
    if (!t.trim()) throw new Error(`${campo.etiqueta}: no puede quedar vacío`);
    return t.trim();
  }
  return t === '' ? undefined : t;
}

/**
 * R34.1: aplica lo que muestra el formulario sobre una copia del objeto. Solo pisa los campos que
 * cambiaron; los que el formulario no muestra ni toca quedan como estaban.
 * @param {any} obj @param {Campo[]} campos @param {Record<string, string|boolean>} crudos
 */
export function aplicarCampos(obj, campos, crudos) {
  const out = structuredClone(obj);
  for (const campo of campos) {
    if (!(campo.k in crudos)) continue;
    if (crudos[campo.k] === mostrar(campo, obj)) continue;
    poner(out, campo.k, leerCampo(campo, crudos[campo.k]));
  }
  return out;
}

/** Lo que el formulario muestra de un objeto, campo por campo. @param {Campo[]} campos @param {any} obj */
export const crudosDe = (campos, obj) => Object.fromEntries(campos.map((x) => [x.k, mostrar(x, obj)]));

/**
 * Una condición vuelve del armador: si equivale a la original, queda la original, tal cual estaba.
 * @param {unknown} original @param {unknown} nueva @param {(e: unknown) => unknown} normalizar lo que el armador haría con la original
 */
export function condicionAplicada(original, nueva, normalizar) {
  if (JSON.stringify(nueva ?? null) === JSON.stringify(original ?? null)) return original;
  if (original !== undefined && JSON.stringify(nueva ?? null) === JSON.stringify(normalizar(original) ?? null)) return original;
  return nueva ?? undefined;
}

// ───────────────────────────── referencias (C35) ─────────────────────────────

/**
 * @typedef {object} Mapa
 * @property {(v: string, lugar: string, campo: string) => string} variable una pregunta, por su id base
 * @property {(p: string, lugar: string, campo: string) => string} pantalla
 * @property {(b: string, lugar: string, campo: string) => string} bloque
 */

const EXPR = ['mostrar_si', 'si', 'expresion'];
const TEXTOS = ['texto', 'ayuda', 'error'];
/** @type {Record<string, string>} */
const NOMBRE_CAMPO = { mostrar_si: 'Mostrar solo si', expresion: 'Fórmula', texto: 'Texto', ayuda: 'Ayuda', error: 'Mensaje', ir_a: 'Saltar a',
  cascada_de: 'En cascada de', opciones_desde: 'Opciones de otra pregunta', filas_desde: 'Filas de otra pregunta', filas_veces: 'Cantidad de filas',
  precargar: 'Precargar', repetir: 'Repetir', aleatorizar_bloques: 'Aleatorizar bloques', rotar_bloques: 'Rotar bloques' };

/** La pregunta de una variable: «G.a» → G, «P6[3].otro» → P6. @param {string} v */
export const baseDe = (v) => v.split(/[.[]/, 1)[0];

/** @param {string} v @param {(base: string) => string} f */
const mapearVar = (v, f) => { const b = baseDe(v); const n = f(b); return n === b ? v : n + v.slice(b.length); };

/** @param {unknown} e @param {(v: string) => string} f @returns {unknown} */
function reescribirExpr(e, f) {
  if (Array.isArray(e)) return e.map((x) => reescribirExpr(x, f));
  if (!e || typeof e !== 'object') return e;
  /** @type {any} */ const out = {};
  for (const [k, v] of Object.entries(e)) out[k] = k === 'var' && typeof v === 'string' ? f(v) : reescribirExpr(v, f);
  return out;
}

// Lo que el motor reemplaza en una llave (PIPE de motor.js, _REF_VAR de cuestionario.py): sin espacios.
const REF_VAR = /^([A-Za-z_][A-Za-z0-9_]*)(\[[A-Za-z0-9_-]+\])?((?:\.[A-Za-z0-9_]+)*)$/;

/**
 * {P1}, {P1.texto}, {G.a}, {P6[3]}; {guia.x}, {iter.x} y {ficha.x} no son variables. Una llave mal escrita
 * ({ P1 }) no es una referencia: el motor no la reemplaza y el servidor la rechaza por su forma; no se toca.
 * Igual que de_texto de referencias_a_preguntas (cuestionario.py). @param {string} t @param {(v: string) => string} f
 */
function reescribirTexto(t, f) {
  return t.replace(/\{([^{}]*)\}/g, (todo, adentro) => {
    const r = REF_VAR.exec(adentro);
    if (!r || ['guia', 'iter', 'ficha'].includes(r[1])) return todo;
    const n = f(adentro);
    return n === adentro ? todo : `{${n}}`;
  });
}

/**
 * Recorre todo lo que en el documento nombra una pregunta, una pantalla o un bloque (no los `id`
 * de los elementos mismos) y lo reescribe con el mapa. Con un mapa que devuelve lo mismo, sirve para
 * saber quién cita a quién.
 * @param {any} nodo @param {Mapa} m @param {string} [lugar] @param {string} [padre]
 * @returns {any}
 */
export function reescribir(nodo, m, lugar = 'Cuestionario', padre = '') {
  if (Array.isArray(nodo)) {
    return nodo.map((x, i) => {
      let l = lugar;
      if (x && typeof x === 'object') {
        if (padre === 'bloques') l = `Bloque ${x.id}`;
        else if (padre === 'pantallas') l = `Pantalla ${x.id}`;
        else if (padre === 'preguntas') l = `Pregunta ${x.id}`;
        else if (padre === 'opciones') l = `${lugar}, opción ${x.codigo}`;
        else if (padre === 'filas') l = `${lugar}, fila ${x.codigo}`;
        else if (padre === 'columnas') l = `${lugar}, columna ${x.id}`;
        else if (padre === 'siguiente') l = `${lugar}, regla ${i + 1}`;
        else if (padre === 'validaciones') l = `${lugar}, validación ${i + 1}`;
      }
      return reescribir(x, m, l, padre);
    });
  }
  if (!nodo || typeof nodo !== 'object') return nodo;
  /** @type {any} */ const out = {};
  for (const [k, v] of Object.entries(nodo)) {
    const campo = k === 'si' ? (padre === 'validaciones' ? 'Validación' : 'Flujo') : NOMBRE_CAMPO[k] ?? k;
    const fv = (/** @type {string} */ x) => mapearVar(x, (b) => m.variable(b, lugar, campo));
    if (EXPR.includes(k)) out[k] = reescribirExpr(v, fv);
    else if (TEXTOS.includes(k) && typeof v === 'string') out[k] = reescribirTexto(v, fv);
    else if (k === 'ir_a' && typeof v === 'string') out[k] = m.pantalla(v, lugar, campo);
    else if (k === 'cascada_de' && typeof v === 'string') out[k] = m.variable(v, lugar, campo);
    else if ((k === 'opciones_desde' || k === 'filas_desde') && v) {
      const conv = (/** @type {any} */ o) => ({ ...o, pregunta: m.variable(o.pregunta, lugar, campo) });
      out[k] = Array.isArray(v) ? v.map(conv) : conv(v);
    } else if (k === 'filas_veces') out[k] = reescribirExpr(v, fv);
    else if (k === 'precargar' && v && typeof v === 'object') out[k] = 'pregunta' in v ? { ...v, pregunta: m.variable(v.pregunta, lugar, campo) } : { ...v };
    else if (k === 'repetir' && v && typeof v === 'object') {
      out[k] = { ...v };
      if ('por' in v) out[k].por = m.variable(v.por, lugar, campo);
      if ('veces' in v) out[k].veces = reescribirExpr(v.veces, fv);
    } else if ((k === 'aleatorizar_bloques' || k === 'rotar_bloques') && Array.isArray(v)) out[k] = v.map((g) => g.map((/** @type {string} */ b) => m.bloque(b, lugar, campo)));
    else out[k] = reescribir(v, m, lugar, k);
  }
  return out;
}

/** @param {Record<string, string>} [vars] @param {Record<string, string>} [pants] @param {Record<string, string>} [bloqs] @returns {Mapa} */
export const mapa = (vars = {}, pants = {}, bloqs = {}) => ({
  variable: (v) => vars[v] ?? v, pantalla: (p) => pants[p] ?? p, bloque: (b) => bloqs[b] ?? b,
});

/**
 * R35.5: quién cita a una pregunta, una pantalla o un bloque, con dónde y en qué campo.
 * @param {any} def @param {{variable?: string, pantalla?: string, bloque?: string}} que
 * @returns {{lugar: string, campo: string}[]}
 */
export function quienCita(def, que) {
  /** @type {{lugar: string, campo: string}[]} */ const r = [];
  /** @param {string} tipo @returns {(x: string, lugar: string, campo: string) => string} */
  const anotar = (tipo) => (x, lugar, campo) => { if (/** @type {any} */ (que)[tipo] === x) r.push({ lugar, campo }); return x; };
  reescribir(def, { variable: anotar('variable'), pantalla: anotar('pantalla'), bloque: anotar('bloque') });
  // Lo que se cita desde adentro de sí mismo no impide borrarlo.
  const propio = que.variable ? `Pregunta ${que.variable}` : que.pantalla ? `Pantalla ${que.pantalla}` : `Bloque ${que.bloque}`;
  // Exacto: «Pregunta P50» no es de P5 (antes un startsWith lo confundía).
  const unicos = new Map(r.filter((x) => x.lugar !== propio && !x.lugar.startsWith(`${propio},`)).map((x) => [`${x.lugar}|${x.campo}`, x]));
  return [...unicos.values()];
}

// ───────────────────────────── C98: preguntas ocultas ─────────────────────────────

/** @type {Record<string, string>} De qué se trata cada campo que reescribir() anota (las fuentes de cuestionario.py). */
const FUENTE_DE_CAMPO = { 'Mostrar solo si': 'condicion', Flujo: 'flujo', Validación: 'validacion', Fórmula: 'formula',
  'Cantidad de filas': 'filas_veces', Repetir: 'repetir', 'Opciones de otra pregunta': 'opciones_desde',
  'Filas de otra pregunta': 'filas_desde', 'En cascada de': 'cascada_de', Precargar: 'precargar', Texto: 'texto', Ayuda: 'texto', Mensaje: 'texto' };

/** @typedef {{pregunta: string, fuente: string, lugar: string, campo: string, desde: string|null}} UsoDeOculta */

/**
 * C98, R98.4: cada uso de una pregunta oculta (una condición, un salto, una validación, una fórmula, una lista,
 * una cascada, una precarga, las vueltas de un bloque, una llave {X} o una cuota activa). Lo que está dentro de
 * una oculta, incluida ella misma, no cuenta: no corre. La regla es sobre el documento entero, así que cubre ocultar
 * algo que se usa y usar algo oculto. Gemelo de ocultas_referenciadas de cuestionario.py (batería oculta.json).
 * @param {any} def @param {{nombre: string, activa?: boolean, variables?: string[]}[]} [cuotas]
 * @returns {UsoDeOculta[]}
 */
export function ocultasReferenciadas(def, cuotas = []) {
  const ocultas = new Set(preguntasEnOrden(def).filter((x) => x.q.oculta).map((x) => x.q.id));
  if (!ocultas.size) return [];
  /** @type {Map<string, UsoDeOculta>} */ const usos = new Map();
  const anotar = (/** @type {string} */ x, /** @type {string} */ lugar, /** @type {string} */ campo) => {
    const fuente = FUENTE_DE_CAMPO[campo];
    // El mensaje de error propio de una pregunta no reemplaza llaves: solo el de una validación de pantalla.
    const esTexto = campo === 'Mensaje' && !lugar.includes(', validación ');
    const desde = /^Pregunta ([^,]+)/.exec(lugar)?.[1] ?? null;
    if (fuente && !esTexto && ocultas.has(x) && !(desde !== null && ocultas.has(desde))) {
      const u = { pregunta: x, fuente, lugar, campo, desde };
      usos.set(`${x}|${lugar}|${campo}`, u);
    }
    return x;
  };
  reescribir(def, { variable: anotar, pantalla: (p) => p, bloque: (b) => b });
  const out = [...usos.values()];
  for (const q of cuotas) {
    if (q.activa === false) continue;
    for (const v of [...new Set((q.variables ?? []).map(baseDe))].sort()) {
      if (ocultas.has(v)) out.push({ pregunta: v, fuente: 'cuota', lugar: `Cuota «${q.nombre}»`, campo: 'Condición', desde: null });
    }
  }
  return out;
}

/**
 * C98, R98.5: el rechazo nombra a quién usa cada oculta, para arreglarlo primero. Lo mismo que dice el servidor
 * (texto_ocultas de cuestionario.py), con los lugares del editor.
 * @param {{pregunta: string, lugar?: string, ubicacion?: string, campo: string}[]} usos
 */
export function textoOcultas(usos) {
  /** @type {Map<string, string[]>} */ const por = new Map();
  for (const u of usos) {
    const l = por.get(u.pregunta) ?? [];
    const t = `${u.lugar ?? u.ubicacion} (${u.campo})`;
    if (!l.includes(t)) l.push(t);
    por.set(u.pregunta, l);
  }
  return [...por].map(([q, l]) => `${q} está oculta y la usan: ${l.join('; ')}. Quitá esas referencias o volvé a mostrarla`).join(' · ');
}

/**
 * Los usos de ocultas que aparecen con un cambio (los que ya estaban no frenan otra edición).
 * @param {any} antes @param {any} despues @param {{nombre: string, activa?: boolean, variables?: string[]}[]} [cuotas]
 */
export function ocultasNuevas(antes, despues, cuotas = []) {
  const clave = (/** @type {UsoDeOculta} */ u) => `${u.pregunta}|${u.lugar}|${u.campo}`;
  const ya = new Set(ocultasReferenciadas(antes, cuotas).map(clave));
  return ocultasReferenciadas(despues, cuotas).filter((u) => !ya.has(clave(u)));
}

/** Todos los ids del documento, de cualquier tipo. @param {any} def */
export function idsUsados(def) {
  const s = new Set();
  for (const b of def.bloques ?? []) { s.add(b.id); for (const p of b.pantallas ?? []) { s.add(p.id); for (const q of p.preguntas ?? []) s.add(q.id); } }
  return s;
}

/** R35.2: el siguiente libre: P5 → P5_2, P5_3… @param {string} id @param {Set<string>} usados */
export function idLibre(id, usados) {
  for (let i = 2; ; i++) if (!usados.has(`${id}_${i}`)) return `${id}_${i}`;
}

/** Un id nuevo con prefijo: P1, P2… @param {string} prefijo @param {Set<string>} usados */
export function idNuevo(prefijo, usados) {
  for (let i = 1; ; i++) if (!usados.has(`${prefijo}${i}`)) return `${prefijo}${i}`;
}

/** @param {any} def @param {string} pid */
export function ubicarPantalla(def, pid) {
  for (const [bi, b] of def.bloques.entries()) for (const [pi, p] of b.pantallas.entries()) if (p.id === pid) return { b, bi, p, pi };
  return null;
}

/** @param {any} def @param {string} qid */
export function ubicarPregunta(def, qid) {
  for (const [bi, b] of def.bloques.entries()) for (const [pi, p] of b.pantallas.entries()) for (const [qi, q] of p.preguntas.entries()) if (q.id === qid) return { b, bi, p, pi, q, qi };
  return null;
}

/**
 * R35.4: renombra una pregunta, una pantalla o un bloque y reescribe todas sus referencias.
 * @param {any} def @param {'pregunta'|'pantalla'|'bloque'} tipo @param {string} viejo @param {string} nuevo
 */
export function renombrar(def, tipo, viejo, nuevo) {
  if (viejo === nuevo) return def;
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(nuevo)) throw new Error(`«${nuevo}» no sirve como identificador: letras, números y guión bajo, sin empezar con número`);
  if (idsUsados(def).has(nuevo)) throw new Error(`«${nuevo}» ya existe en el cuestionario`);
  if (tipo === 'pregunta' && ['guia', 'iter', 'rama'].includes(nuevo)) throw new Error(`«${nuevo}» es un nombre reservado`);
  const m = tipo === 'pregunta' ? mapa({ [viejo]: nuevo }) : tipo === 'pantalla' ? mapa({}, { [viejo]: nuevo }) : mapa({}, {}, { [viejo]: nuevo });
  const out = reescribir(def, m);
  const loc = tipo === 'pregunta' ? ubicarPregunta(out, viejo)?.q : tipo === 'pantalla' ? ubicarPantalla(out, viejo)?.p : out.bloques.find((/** @type {any} */ b) => b.id === viejo);
  if (!loc) throw new Error(`no existe ${viejo}`);
  loc.id = nuevo;
  return out;
}

/**
 * R35.2: duplica una pregunta, pantalla o bloque, justo después del original. Los ids de la copia
 * son nuevos y las referencias que apuntan adentro de lo copiado se reescriben hacia la copia.
 * @param {any} def @param {'pregunta'|'pantalla'|'bloque'} tipo @param {string} id
 * @returns {{def: any, id: string, ids: Record<string, string>}}
 */
export function duplicar(def, tipo, id) {
  const out = structuredClone(def);
  const usados = idsUsados(out);
  /** @type {Record<string, string>} */ const vars = {};
  /** @type {Record<string, string>} */ const pants = {};
  /** @type {Record<string, string>} */ const bloqs = {};
  /** @param {string} x @param {Record<string, string>} dic */
  const nuevo = (x, dic) => { const n = idLibre(x, usados); usados.add(n); dic[x] = n; return n; };
  /** @param {any} p */
  const pantalla = (p) => { nuevo(p.id, pants); p.preguntas.forEach((/** @type {any} */ q) => nuevo(q.id, vars)); };
  let copia, contenedor, i;
  if (tipo === 'pregunta') {
    const l = ubicarPregunta(out, id);
    if (!l) throw new Error(`no existe ${id}`);
    copia = structuredClone(l.q); nuevo(copia.id, vars); contenedor = l.p.preguntas; i = l.qi;
  } else if (tipo === 'pantalla') {
    const l = ubicarPantalla(out, id);
    if (!l) throw new Error(`no existe ${id}`);
    copia = structuredClone(l.p); pantalla(copia); contenedor = l.b.pantallas; i = l.pi;
  } else {
    i = out.bloques.findIndex((/** @type {any} */ b) => b.id === id);
    if (i < 0) throw new Error(`no existe ${id}`);
    copia = structuredClone(out.bloques[i]); nuevo(copia.id, bloqs); copia.pantallas.forEach(pantalla); contenedor = out.bloques;
  }
  copia = reescribir(copia, mapa(vars, pants, bloqs));
  /** @param {any} x @param {Record<string, string>} dic */
  const reid = (x, dic) => { x.id = dic[x.id] ?? x.id; };
  if (tipo === 'pregunta') reid(copia, vars);
  else if (tipo === 'pantalla') { reid(copia, pants); copia.preguntas.forEach((/** @type {any} */ q) => reid(q, vars)); }
  else { reid(copia, bloqs); copia.pantallas.forEach((/** @type {any} */ p) => { reid(p, pants); p.preguntas.forEach((/** @type {any} */ q) => reid(q, vars)); }); }
  contenedor.splice(i + 1, 0, copia);
  return { def: out, id: copia.id, ids: { ...vars, ...pants, ...bloqs } };
}

/**
 * R35.1: mueve un elemento dentro de su contenedor (delta −1 o +1) o a otro contenedor.
 * @param {any} def @param {'pregunta'|'pantalla'|'bloque'} tipo @param {string} id
 * @param {{delta?: number, destino?: string, indice?: number}} a destino: la pantalla (de una pregunta) o el bloque (de una pantalla)
 */
export function mover(def, tipo, id, a) {
  const out = structuredClone(def);
  let lista, i;
  if (tipo === 'pregunta') { const l = ubicarPregunta(out, id); if (!l) throw new Error(`no existe ${id}`); lista = l.p.preguntas; i = l.qi; }
  else if (tipo === 'pantalla') { const l = ubicarPantalla(out, id); if (!l) throw new Error(`no existe ${id}`); lista = l.b.pantallas; i = l.pi; }
  else { lista = out.bloques; i = out.bloques.findIndex((/** @type {any} */ b) => b.id === id); }
  if (a.destino === undefined) {
    const j = i + (a.delta ?? 0);
    if (j < 0 || j >= lista.length) return out;
    [lista[i], lista[j]] = [lista[j], lista[i]];
    return out;
  }
  const destino = tipo === 'pregunta' ? ubicarPantalla(out, a.destino)?.p.preguntas : out.bloques.find((/** @type {any} */ b) => b.id === a.destino)?.pantallas;
  if (!destino) throw new Error(`no existe ${a.destino}`);
  if (tipo === 'pantalla' && lista.length === 1) throw new Error('un bloque no puede quedar sin pantallas');
  const [x] = lista.splice(i, 1);
  destino.splice(a.indice ?? destino.length, 0, x);
  return out;
}

/** Mueve un ítem de una lista (opciones, filas, columnas, reglas). @template T @param {T[]} lista @param {number} i @param {number} delta */
export function moverEn(lista, i, delta) {
  const out = lista.slice();
  const j = i + delta;
  if (j < 0 || j >= out.length) return out;
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}

/**
 * R35.6: condiciones que usan una respuesta que en el orden del cuestionario todavía no se preguntó.
 * Avisa, no bloquea. Una condición de una pregunta puede usar las anteriores de su misma pantalla.
 * @param {any} def @returns {string[]}
 */
export function referenciasAdelante(def) {
  /** @type {Record<string, number>} */ const pos = {};
  let n = 0;
  for (const b of def.bloques ?? []) for (const p of b.pantallas ?? []) { for (const q of p.preguntas ?? []) pos[q.id] = n; n++; }
  const avisos = [];
  /** @param {unknown} e @param {number} limite @param {string} donde @param {boolean} incluida */
  const ver = (e, limite, donde, incluida) => {
    for (const v of variablesExpr(e)) {
      const b = baseDe(v);
      if (!(b in pos)) continue;
      if (pos[b] > limite || (!incluida && pos[b] === limite)) avisos.push(`${donde} usa ${v}, que se pregunta después`);
    }
  };
  n = 0;
  for (const b of def.bloques ?? []) {
    ver(b.mostrar_si, n, `Bloque ${b.id} (mostrar solo si)`, false);
    ver(b.repetir?.veces, n, `Bloque ${b.id} (cantidad de vueltas)`, false);
    for (const p of b.pantallas ?? []) {
      ver(p.mostrar_si, n, `Pantalla ${p.id} (mostrar solo si)`, false);
      for (const q of p.preguntas ?? []) {
        ver(q.mostrar_si, n, `Pregunta ${q.id} (mostrar solo si)`, true);
        for (const o of [...(q.opciones ?? []), ...(q.filas ?? [])]) ver(o.mostrar_si, n, `Pregunta ${q.id}, opción ${o.codigo}`, true);
        for (const col of q.columnas ?? []) ver(col.mostrar_si, n, `Pregunta ${q.id}, columna ${col.id}`, true);
        ver(q.filas_veces, n, `Pregunta ${q.id} (cantidad de filas)`, true);
      }
      (p.siguiente ?? []).forEach((/** @type {any} */ r, /** @type {number} */ i) => ver(r.si, n, `Pantalla ${p.id}, regla ${i + 1}`, true));
      (p.validaciones ?? []).forEach((/** @type {any} */ r, /** @type {number} */ i) => ver(r.si, n, `Pantalla ${p.id}, validación ${i + 1}`, true));
      n++;
    }
  }
  return [...new Set(avisos)];
}

/**
 * Las preguntas que pueden ser origen de opciones, filas, vueltas o precarga de `qid`: simples o
 * múltiples, anteriores (en una pantalla anterior) y fuera de un bloque que se repite (C37, C38).
 * @param {any} def @param {string} qid @param {{mismaPantalla?: boolean, tipos?: string[]}} [o]
 */
export function origenesPosibles(def, qid, o = {}) {
  const orden = preguntasEnOrden(def);
  const yo = orden.find((x) => x.q.id === qid);
  const tipos = o.tipos ?? ['simple', 'multiple'];
  return orden.filter((x) => tipos.includes(x.q.tipo) && referenciable(x.q) && !x.b.repetir && x.q.id !== qid
    && (!yo || x.i < yo.i) && (!yo || o.mismaPantalla || x.p !== yo.p)).map((x) => x.q);
}

/**
 * C91, R91.3: las preguntas anteriores a `qid` que se pueden nombrar (el selector de «Precargar con la
 * respuesta a otra pregunta»): sin enunciados ni ocultas. Si `qid` no está, ninguna.
 * @param {any} def @param {string} qid @returns {{q: any, p: any, b: any, i: number}[]}
 */
export function anterioresReferenciables(def, qid) {
  const orden = preguntasEnOrden(def);
  const yo = orden.findIndex((x) => x.q.id === qid);
  return orden.filter((x, i) => i < yo && referenciable(x.q));
}

// ───────────────────────────── deshacer (C35) ─────────────────────────────

/** R35.3: al menos 50 pasos; se guardan 100. */
export const PASOS = 100;

export class Historial {
  constructor(max = PASOS) {
    this.max = max;
    /** @type {string[]} */ this.atras = [];
    /** @type {string[]} */ this.adelante = [];
  }

  /** Antes de cambiar el documento: guarda cómo estaba. @param {unknown} doc */
  registrar(doc) {
    const s = JSON.stringify(doc);
    if (this.atras[this.atras.length - 1] === s) return;
    this.atras.push(s);
    if (this.atras.length > this.max) this.atras.shift();
    this.adelante = [];
  }

  /** @param {unknown} actual @returns {any|null} */
  deshacer(actual) {
    const s = this.atras.pop();
    if (s === undefined) return null;
    this.adelante.push(JSON.stringify(actual));
    return JSON.parse(s);
  }

  /** @param {unknown} actual @returns {any|null} */
  rehacer(actual) {
    const s = this.adelante.pop();
    if (s === undefined) return null;
    this.atras.push(JSON.stringify(actual));
    return JSON.parse(s);
  }

  get puedeDeshacer() { return this.atras.length > 0; }
  get puedeRehacer() { return this.adelante.length > 0; }
}

// ───────────────────────────── pegar opciones (C48) ─────────────────────────────

/**
 * R48.3: líneas `codigo;texto` o `codigo;texto;padre`, copiadas de Excel (tabuladas) o de un CSV
 * (con ; o ,). Una opción con un código que ya existe se reemplaza en su texto y su padre, y
 * conserva todo lo demás (C34). Las líneas con error no se aplican.
 * @param {any[]} actuales @param {string} texto @param {{padres?: Set<string>|null}} [o]
 * @returns {{opciones: any[], agregadas: number, reemplazadas: number, errores: {linea: number, texto: string, error: string}[]}}
 */
export function importarOpciones(actuales, texto, o = {}) {
  const lineas = texto.replace(/\r\n?/g, '\n').split('\n');
  const sep = (/** @type {string} */ l) => (l.includes('\t') ? '\t' : l.includes(';') ? ';' : ',');
  /** @type {{linea: number, texto: string, error: string}[]} */ const errores = [];
  const out = actuales.map((x) => ({ ...x }));
  const indice = new Map(out.map((x, i) => [String(x.codigo), i]));
  const vistos = new Set();
  let agregadas = 0, reemplazadas = 0;
  lineas.forEach((l, n) => {
    if (!l.trim()) return;
    const partes = l.split(sep(l)).map((x) => x.trim().replace(/^"(.*)"$/, '$1'));
    const [codigo, txt, padre] = partes;
    if (n === 0 && /^c[oó]digo$/i.test(codigo ?? '')) return;
    const err = (/** @type {string} */ e) => errores.push({ linea: n + 1, texto: l, error: e });
    if (!codigo) return err('falta el código');
    if (!txt) return err('falta el texto');
    if (vistos.has(codigo)) return err(`el código ${codigo} está repetido en lo pegado`);
    if (padre !== undefined && padre !== '' && o.padres && !o.padres.has(padre)) return err(`el padre ${padre} no es un código de la pregunta de la que depende`);
    vistos.add(codigo);
    const nuevo = /** @type {any} */ ({ codigo, texto: txt });
    if (padre) nuevo.padre = padre;
    if (indice.has(codigo)) {
      const x = out[/** @type {number} */ (indice.get(codigo))];
      x.texto = txt;
      if (padre) x.padre = padre;
      reemplazadas++;
    } else {
      indice.set(codigo, out.length);
      out.push(nuevo);
      agregadas++;
    }
  });
  return { opciones: out, agregadas, reemplazadas, errores };
}

// ───────────────────────────── comparar versiones (C45) ─────────────────────────────

/**
 * @typedef {{tipo: 'agregado'|'quitado'|'movido'|'cambiado', elemento: string, id: string, donde: string,
 *   cambios?: {campo: string, antes: string, despues: string}[]}} Cambio
 */

/** Los campos de un elemento sin sus hijos. @param {any} x @param {string} hijos */
const propios = (x, hijos) => Object.fromEntries(Object.entries(x).filter(([k]) => k !== hijos && k !== 'id'));

/**
 * Qué cambió de un elemento a otro, campo por campo. Las condiciones se comparan por su lectura en
 * castellano; las opciones y las filas, una por una por su código.
 * @param {any} a @param {any} b @param {(e: unknown) => string} leerCond
 */
function cambiosDe(a, b, leerCond) {
  /** @type {{campo: string, antes: string, despues: string}[]} */ const r = [];
  const fmt = (/** @type {string} */ k, /** @type {unknown} */ v) => (v === undefined ? '—' : EXPR.includes(k) || k === 'si' ? leerCond(v) : typeof v === 'string' ? v : JSON.stringify(v));
  for (const k of [...new Set([...Object.keys(a), ...Object.keys(b)])]) {
    if (['opciones', 'filas', 'columnas'].includes(k) && Array.isArray(a[k] ?? []) && Array.isArray(b[k] ?? [])) {
      const clave = k === 'columnas' ? 'id' : 'codigo';
      const ma = new Map((a[k] ?? []).map((/** @type {any} */ x) => [x[clave], x]));
      const mb = new Map((b[k] ?? []).map((/** @type {any} */ x) => [x[clave], x]));
      const nombre = k === 'opciones' ? 'opción' : k === 'filas' ? 'fila' : 'columna';
      for (const [cod, x] of ma) {
        if (!mb.has(cod)) { r.push({ campo: `${nombre} ${cod}`, antes: x.texto ?? cod, despues: '—' }); continue; }
        for (const c of cambiosDe(x, mb.get(cod), leerCond)) if (c.campo !== clave) r.push({ ...c, campo: `${nombre} ${cod}: ${c.campo}` });
      }
      for (const [cod, x] of mb) if (!ma.has(cod)) r.push({ campo: `${nombre} ${cod}`, antes: '—', despues: x.texto ?? cod });
      const oa = [...ma.keys()].filter((x) => mb.has(x)), ob = [...mb.keys()].filter((x) => ma.has(x));
      if (oa.join('\u0000') !== ob.join('\u0000')) r.push({ campo: `orden de ${k}`, antes: oa.join(', '), despues: ob.join(', ') });
      continue;
    }
    if (['siguiente', 'validaciones'].includes(k)) {
      const la = (a[k] ?? []).map((/** @type {any} */ x) => ({ ...x, si: x.si === undefined ? undefined : leerCond(x.si) }));
      const lb = (b[k] ?? []).map((/** @type {any} */ x) => ({ ...x, si: x.si === undefined ? undefined : leerCond(x.si) }));
      if (JSON.stringify(la) !== JSON.stringify(lb)) r.push({ campo: k === 'siguiente' ? 'flujo' : 'validaciones', antes: JSON.stringify(la), despues: JSON.stringify(lb) });
      continue;
    }
    const va = fmt(k, a[k]), vb = fmt(k, b[k]);
    if (va !== vb) r.push({ campo: k, antes: va, despues: vb });
  }
  return r;
}

/**
 * R45.1: lo agregado, lo quitado, lo movido y lo cambiado entre la versión `a` y la `b`.
 * @param {any} a @param {any} b @param {(e: unknown) => string} leerCond la lectura en castellano (R39.2)
 * @returns {Cambio[]}
 */
export function comparar(a, b, leerCond) {
  /** @type {Cambio[]} */ const r = [];
  /** @param {any} def */
  const indexar = (def) => {
    /** @type {Map<string, {x: any, elemento: string, padre: string, orden: number}>} */ const m = new Map();
    def.bloques.forEach((/** @type {any} */ bl, /** @type {number} */ bi) => {
      m.set(`bloque:${bl.id}`, { x: bl, elemento: 'bloque', padre: '', orden: bi });
      bl.pantallas.forEach((/** @type {any} */ p, /** @type {number} */ pi) => {
        m.set(`pantalla:${p.id}`, { x: p, elemento: 'pantalla', padre: bl.id, orden: pi });
        p.preguntas.forEach((/** @type {any} */ q, /** @type {number} */ qi) => m.set(`pregunta:${q.id}`, { x: q, elemento: 'pregunta', padre: p.id, orden: qi }));
      });
    });
    return m;
  };
  const ia = indexar(a), ib = indexar(b);
  const raiz = cambiosDe(propios(a, 'bloques'), propios(b, 'bloques'), leerCond);
  if (raiz.length) r.push({ tipo: 'cambiado', elemento: 'cuestionario', id: b.id ?? a.id, donde: '', cambios: raiz });
  const hijos = { bloque: 'pantallas', pantalla: 'preguntas', pregunta: '' };
  /** Orden relativo entre los que están en las dos versiones. @param {Map<string, any>} m @param {Map<string, any>} otro @param {string} k */
  const relativo = (m, otro, k) => {
    const e = /** @type {any} */ (m.get(k));
    return [...m.entries()].filter(([kk, v]) => v.elemento === e.elemento && v.padre === e.padre && otro.has(kk)
      && /** @type {any} */ (otro.get(kk)).padre === e.padre && v.orden < e.orden).length;
  };
  for (const [k, ea] of ia) {
    const eb = ib.get(k);
    const id = k.split(':')[1];
    if (!eb) { r.push({ tipo: 'quitado', elemento: ea.elemento, id, donde: ea.padre }); continue; }
    if (ea.padre !== eb.padre) r.push({ tipo: 'movido', elemento: ea.elemento, id, donde: `de ${ea.padre || 'la raíz'} a ${eb.padre || 'la raíz'}` });
    else if (relativo(ia, ib, k) !== relativo(ib, ia, k)) r.push({ tipo: 'movido', elemento: ea.elemento, id, donde: `dentro de ${eb.padre || 'el cuestionario'}` });
    const h = /** @type {any} */ (hijos)[ea.elemento];
    const cambios = cambiosDe(h ? propios(ea.x, h) : propios(ea.x, ''), h ? propios(eb.x, h) : propios(eb.x, ''), leerCond);
    if (cambios.length) r.push({ tipo: 'cambiado', elemento: ea.elemento, id, donde: eb.padre, cambios });
  }
  for (const [k, eb] of ib) if (!ia.has(k)) r.push({ tipo: 'agregado', elemento: eb.elemento, id: k.split(':')[1], donde: eb.padre });
  return r;
}

/** Cómo se nombra cada elemento en «Comparar con…» y en el anexo del documento (C82). */
export const NOMBRE_ELEMENTO = { bloque: 'Bloque', pantalla: 'Pantalla', pregunta: 'Pregunta', cuestionario: 'Cuestionario' };

/**
 * Las palabras de un cambio: «Pregunta P3», «cambiado · en S2». Las usa la pantalla y, con su gemelo
 * `encabezado` de invoke/dominio/comparar.py, el anexo del documento (R82.2).
 * @param {Cambio} c @returns {{elemento: string, id: string, detalle: string}}
 */
export function encabezadoCambio(c) {
  const elemento = /** @type {Record<string, string>} */ (NOMBRE_ELEMENTO)[c.elemento] ?? c.elemento;
  return { elemento, id: String(c.id), detalle: `${c.tipo}${c.donde ? ` · ${c.tipo === 'movido' ? c.donde : `en ${c.donde}`}` : ''}` };
}

/** «1 diferencia», «3 diferencias». @param {number} n */
export const textoDiferencias = (n) => `${n} diferencia${n > 1 ? 's' : ''}`;

/**
 * C82: las versiones con las que se puede pedir el anexo de cambios: todas las del estudio menos la que se exporta.
 * @param {{id: number, version: number, publicado_en?: string|null}[]} versiones @param {number} actual el id de la versión exportada
 */
export const versionesParaAnexo = (versiones, actual) => versiones.filter((v) => v.id !== actual);

/**
 * C82: la ruta y el nombre del documento; con `desde`, el anexo de lo que cambió desde esa versión.
 * @param {number} id @param {'docx'|'html'} formato @param {string} codigo @param {number|string} version @param {number} [desde]
 */
export function pedidoDocumento(id, formato, codigo, version, desde) {
  const anexo = desde === undefined ? '' : `-cambios-desde-v${desde}`;
  return { url: `/api/cuestionarios/${id}/documento?formato=${formato}${desde === undefined ? '' : `&desde=${desde}`}`,
    nombre: `${codigo}-v${version}${anexo}.${formato}` };
}

/** Para C37 en el editor: los orígenes declarados, siempre como lista. */
export { origenes };

// ───────────────────────────── traer de otro lado (C41) ─────────────────────────────

/** Las variables (base) que un pedazo de cuestionario cita. @param {unknown} x */
export function variablesCitadas(x) {
  const s = new Set();
  reescribir(x, { variable: (v) => { s.add(v); return v; }, pantalla: (p) => p, bloque: (b) => b });
  return s;
}

/** Las pantallas que un pedazo de cuestionario cita en sus saltos. @param {unknown} x */
export function pantallasCitadas(x) {
  const s = new Set();
  reescribir(x, { variable: (v) => v, pantalla: (p) => { s.add(p); return p; }, bloque: (b) => b });
  return s;
}

/**
 * Las propiedades de guía que usa un elemento: {guia.x} en textos, {"guia": "x"} en condiciones y
 * precargas. R41.3: el editor avisa de las que no están activas en el catálogo.
 * @param {unknown} x @returns {string[]}
 */
export function propiedadesUsadas(x) {
  const s = new Set();
  /** @param {unknown} n */
  const rec = (n) => {
    if (typeof n === 'string') { for (const m of n.matchAll(/\{guia\.([A-Za-z0-9_]+)/g)) s.add(m[1]); return; }
    if (Array.isArray(n)) { n.forEach(rec); return; }
    if (!n || typeof n !== 'object') return;
    for (const [k, v] of Object.entries(n)) { if (k === 'guia' && typeof v === 'string') s.add(v); else rec(v); }
  };
  rec(x);
  return [...s].sort();
}

/**
 * R41.1: copia bloques, pantallas o preguntas de otro cuestionario (o de la librería) en este. Lo que
 * choca con un id que ya existe se renombra (R35.2: EDAD → EDAD_2) y las referencias internas de lo
 * copiado siguen a la copia. Lo que lo copiado cita y no existe acá queda como referencia rota, y
 * se lista para que C13 lo marque al guardar.
 * @param {any} def
 * @param {{tipo: 'pregunta'|'pantalla'|'bloque', definicion: any}[]} elementos
 * @param {{pantalla?: string, bloque?: string}} destino dónde van preguntas (pantalla) y pantallas (bloque)
 * @returns {{def: any, renombrados: Record<string, string>, rotas: string[]}}
 */
export function traer(def, elementos, destino = {}) {
  const out = structuredClone(def);
  const usados = idsUsados(out);
  /** @type {Record<string, string>} */ const vars = {};
  /** @type {Record<string, string>} */ const pants = {};
  /** @type {Record<string, string>} */ const bloqs = {};
  /** @param {string} id @param {Record<string, string>} dic */
  const reservar = (id, dic) => { const n = usados.has(id) ? idLibre(id, usados) : id; usados.add(n); if (n !== id) dic[id] = n; return n; };
  // Primero se reservan todos los ids, para que las referencias cruzadas entre lo traído se resuelvan.
  /** @param {any} p */
  const idsPantalla = (p) => { reservar(p.id, pants); for (const q of p.preguntas ?? []) reservar(q.id, vars); };
  for (const e of elementos) {
    if (e.tipo === 'pregunta') reservar(e.definicion.id, vars);
    else if (e.tipo === 'pantalla') idsPantalla(e.definicion);
    else { reservar(e.definicion.id, bloqs); (e.definicion.pantallas ?? []).forEach(idsPantalla); }
  }
  const m = mapa(vars, pants, bloqs);
  /** @param {any} x @param {Record<string, string>} dic */
  const reid = (x, dic) => { x.id = dic[x.id] ?? x.id; };
  /** @param {any} p */
  const reidPantalla = (p) => { reid(p, pants); (p.preguntas ?? []).forEach((/** @type {any} */ q) => reid(q, vars)); };
  const copias = elementos.map((e) => {
    const x = reescribir(structuredClone(e.definicion), m);
    if (e.tipo === 'pregunta') reid(x, vars);
    else if (e.tipo === 'pantalla') reidPantalla(x);
    else { reid(x, bloqs); (x.pantallas ?? []).forEach(reidPantalla); }
    return { tipo: e.tipo, x };
  });
  const ultimoBloque = out.bloques[out.bloques.length - 1];
  const bloqueDestino = out.bloques.find((/** @type {any} */ b) => b.id === destino.bloque) ?? ultimoBloque;
  const pantallaDestino = (destino.pantalla && ubicarPantalla(out, destino.pantalla)?.p) ?? bloqueDestino.pantallas[bloqueDestino.pantallas.length - 1];
  for (const { tipo, x } of copias) {
    if (tipo === 'bloque') out.bloques.push(x);
    else if (tipo === 'pantalla') bloqueDestino.pantallas.push(x);
    else pantallaDestino.preguntas.push(x);
  }
  const existentes = new Set(preguntasEnOrden(out).map((y) => y.q.id));
  const pantallas = new Set(out.bloques.flatMap((/** @type {any} */ b) => b.pantallas.map((/** @type {any} */ p) => p.id)));
  const rotas = new Set();
  for (const { x } of copias) {
    for (const v of variablesCitadas(x)) if (!existentes.has(v)) rotas.add(v);
    for (const p of pantallasCitadas(x)) if (!pantallas.has(p)) rotas.add(p);
  }
  return { def: out, renombrados: { ...vars, ...pants, ...bloqs }, rotas: [...rotas].sort() };
}

// ───────────────────────────── C73: una lista de opciones de la librería ─────────────────────────────

/**
 * R73.2: insertar una lista de la librería en una pregunta cerrada. Por omisión se agrega al final;
 * la otra opción reemplaza las que haya. Al agregar, un código que la pregunta ya tiene queda como
 * está (dos opciones con el mismo código no se pueden guardar) y se cuenta para avisarlo.
 * Es una copia (R73.5): las opciones pasan a ser de la pregunta.
 * @param {any[]} actuales @param {any[]} nuevas @param {'agregar'|'reemplazar'} modo
 * @returns {{opciones: any[], agregadas: number, repetidas: string[], reemplazadas: number}}
 */
export function insertarOpciones(actuales, nuevas, modo) {
  const copia = structuredClone(nuevas ?? []);
  if (modo === 'reemplazar') return { opciones: copia, agregadas: copia.length, repetidas: [], reemplazadas: (actuales ?? []).length };
  const usados = new Set((actuales ?? []).map((o) => String(o.codigo)));
  const repetidas = copia.filter((o) => usados.has(String(o.codigo))).map((o) => String(o.codigo));
  const van = copia.filter((o) => !usados.has(String(o.codigo)));
  return { opciones: [...structuredClone(actuales ?? []), ...van], agregadas: van.length, repetidas, reemplazadas: 0 };
}

/**
 * Lo que el diálogo dice antes de insertar (R73.2: «el editor dice cuál de las dos va a hacer»).
 * @param {any[]} actuales @param {any[]} nuevas @param {'agregar'|'reemplazar'} modo
 */
export function anuncioInsertarOpciones(actuales, nuevas, modo) {
  const r = insertarOpciones(actuales, nuevas, modo);
  const n = (/** @type {number} */ k, /** @type {string} */ s, /** @type {string} */ p) => `${k} ${k === 1 ? s : p}`;
  if (modo === 'reemplazar') return `Se reemplazan ${n(r.reemplazadas, 'opción actual', 'opciones actuales')} por ${n(r.agregadas, 'opción', 'opciones')} de la lista.`;
  return `Se ${r.agregadas === 1 ? 'agrega' : 'agregan'} ${n(r.agregadas, 'opción', 'opciones')} al final.` +
    (r.repetidas.length ? ` ${n(r.repetidas.length, 'código ya estaba', 'códigos ya estaban')} en la pregunta (${r.repetidas.join(', ')}) y no se ${r.repetidas.length === 1 ? 'toca' : 'tocan'}.` : '');
}

// ───────────────────────────── C70: el estudio en el buscador ─────────────────────────────

/** @param {{codigo: string, nombre: string, cliente?: string|null}} e */
export const etiquetaEstudio = (e) => `${e.codigo} · ${e.nombre}${e.cliente ? ` · ${e.cliente}` : ''}`;

// ───────────────────────────── C79: el borrador en el navegador ─────────────────────────────

/** R79.3: por usuario y por estudio (cada estudio tiene un solo borrador a la vez). @param {string} uid @param {number} estudio */
export const claveBorradorLocal = (uid, estudio) => `invoke.editor.borrador.${uid}.${estudio}`;

/**
 * R79.3 y R79.7: qué hacer con la copia del navegador al abrir un estudio.
 * - «descartar»: no hay nada propio que recuperar (es igual a lo guardado).
 * - «restaurar»: se hizo sobre lo mismo que hay en el servidor: se recupera.
 * - «preguntar»: mientras tanto alguien guardó o publicó: se avisa y se deja elegir.
 * C88 (R88.3): el cuadro de la simulación viaja en la misma copia. Una copia que solo cambió el cuadro
 * también se recupera; una copia de antes de C88 (sin la clave `cuadro`) se compara solo por la definición.
 * @param {{def: any, cuadro?: any, cuestionarioId: number|null, revision: number}|null} local
 * @param {{def: any, cuadro?: any, cuestionarioId: number|null, revision: number}} servidor
 * @returns {'ninguna'|'descartar'|'restaurar'|'preguntar'}
 */
export function recuperacionLocal(local, servidor) {
  if (!local || !local.def) return 'ninguna';
  // C97 (R97.2): comparado normalizado: jsonb reordena las claves y una copia igual en contenido no es «tus cambios».
  const cuadroIgual = !('cuadro' in local) || normalizado(local.cuadro ?? null) === normalizado(servidor.cuadro ?? null);
  if (normalizado(local.def) === normalizado(servidor.def) && cuadroIgual) return 'descartar';
  if ((local.cuestionarioId ?? null) === (servidor.cuestionarioId ?? null) && (local.revision ?? 0) === (servidor.revision ?? 0)) return 'restaurar';
  return 'preguntar';
}

// ───────────────────────────── C72: quién más lo tiene abierto ─────────────────────────────

/**
 * R72.1: «También lo tiene abierto Ana (desde las 10:32).»
 * @param {{nombre: string|null, usuario_uid: string, desde: string}[]} otros @param {(iso: string) => string} hora
 */
export function textoPresencia(otros, hora) {
  if (!otros.length) return '';
  const quienes = otros.map((o) => `${o.nombre || o.usuario_uid} (desde ${hora(o.desde)})`);
  const lista = quienes.length === 1 ? quienes[0] : `${quienes.slice(0, -1).join(', ')} y ${quienes[quienes.length - 1]}`;
  return `También ${otros.length === 1 ? 'lo tiene' : 'lo tienen'} abierto ${lista}.`;
}

// ───────────────────────────── C89: la revisión de cada comentario ─────────────────────────────

/**
 * Lo que se está mirando: el borrador abierto (con su revisión) o la versión publicada que se ve.
 * @param {{cuestionarioId: number|null, revision: number, versionVista?: any}} S
 * @returns {{id: number|null, revision: number|null}}
 */
export function actualDe(S) {
  if (S.cuestionarioId) return { id: S.cuestionarioId, revision: S.revision };
  return { id: S.versionVista?.id ?? null, revision: S.versionVista?.revision ?? null };
}

/**
 * R89.4: un comentario es de una revisión anterior si se hizo sobre otra versión o sobre otra revisión del
 * borrador que se mira. Uno sin revisión registrada (anterior a C89) sobre la misma versión no se marca:
 * no hay cómo saberlo.
 * @param {{cuestionario_id: number|null, revision?: number|null}} k @param {{id: number|null, revision: number|null}} actual
 */
export function comentarioAnterior(k, actual) {
  if ((k.cuestionario_id ?? null) !== (actual.id ?? null)) return true;
  return k.revision != null && actual.revision != null && k.revision !== actual.revision;
}

/** « · v3 rev. 5», o solo la versión si no hay revisión registrada. @param {{version?: number|null, revision?: number|null}} k */
export function rotuloRevision(k) {
  if (!k.version) return '';
  return ` · v${k.version}${k.revision ? ` rev. ${k.revision}` : ''}`;
}

/**
 * La cabecera de un comentario, igual en el panel del elemento y en el modal: autor (el nombre del link si
 * vino del link de prueba, R89.3), fecha, versión y revisión, y si es de una revisión anterior.
 * @param {any} k @param {{id: number|null, revision: number|null}} actual @param {(s: any) => string} esc
 * @param {(iso: string) => string} fecha
 * @returns {{clase: string, cabecera: string}}
 */
export function cabeceraComentario(k, actual, esc, fecha) {
  const anterior = comentarioAnterior(k, actual);
  return {
    clase: `${k.resuelto ? 'resuelto' : ''}${anterior ? ' anterior' : ''}`.trim(),
    cabecera: `<b>${esc(k.autor)}</b> · ${esc(fecha(k.creado_en))}${esc(rotuloRevision(k))}${anterior ? ' · <span class="rev-anterior">sobre una revisión anterior</span>' : ''}${k.resuelto ? ` · resuelto por ${esc(k.resuelto_por)}` : ''}`,
  };
}
