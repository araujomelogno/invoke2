// @ts-check
/**
 * C99, R99.7 a R99.10: lo que ve la supervisión de la inactividad, sin DOM (se prueba con node --test).
 *
 * La foto de la sala se rehace con los eventos, no cada segundo: entre foto y foto la card corre sola, como el
 * tiempo en el estado. Solo corre lo que está abierto: lo inactivo de hoy crece mientras el puesto sigue
 * inactivo, y no se mueve si no lo está.
 *
 * Los nombres no chocan con los del puesto (estacion-reglas.js, `textoInactividad`): esto es lo del supervisor.
 */

/** Como `duracion` de comun.js: mm:ss, y desde la hora «1h 05m». @param {number} s */
export function tiempoInactivo(s) {
  s = Math.max(0, Math.floor(s));
  const m = Math.floor(s / 60), r = s % 60;
  return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m` : `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

/** Una duración del informe y de los tableros, h:mm:ss (como la celda [h]:mm:ss del Excel). @param {number|null|undefined} s */
export function hms(s) {
  if (s == null) return '—';
  s = Math.max(0, Math.round(s));
  return `${Math.floor(s / 3600)}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

/**
 * R99.7 y R99.8: lo inactivo de hoy y hace cuánto que está inactivo, con lo que pasó desde la foto.
 * @param {{inactivo_hoy_s?: number|null, tramos_hoy?: number|null, inactivo_hace_s?: number|null}} p el puesto de la foto
 * @param {number} transcurridoS segundos desde la foto
 * @returns {{hoy_s: number, tramos: number, hace_s: number|null}}
 */
export function inactividadDePuesto(p, transcurridoS) {
  const t = Math.max(0, Math.floor(transcurridoS || 0));
  const abierto = p.inactivo_hace_s != null;
  return {
    hoy_s: (p.inactivo_hoy_s || 0) + (abierto ? t : 0),
    tramos: p.tramos_hoy || 0,
    hace_s: abierto ? /** @type {number} */ (p.inactivo_hace_s) + t : null,
  };
}

/** «inactivo hoy 12:30 · 3 tramos». @param {number} hoyS @param {number} tramos */
export function textoInactivoHoy(hoyS, tramos) {
  return `inactivo hoy ${tiempoInactivo(hoyS)}${tramos ? ` · ${tramos} ${tramos === 1 ? 'tramo' : 'tramos'}` : ''}`;
}

/** «Inactivo hace 06:12 (desde 14:03)»: desde la última interacción, no desde el aviso. @param {number} haceS @param {string} [desde] la hora, ya formateada */
export function textoInactivoAhora(haceS, desde) {
  return `Inactivo hace ${tiempoInactivo(haceS)}${desde ? ` (desde ${desde})` : ''}`;
}

/** Las opciones del desplegable «Inactividad» del filtro de la sala. */
export const OPCIONES_INACTIVIDAD = /** @type {[string, string][]} */ ([['ahora', 'inactivo ahora'], ['no', 'no está inactivo']]);

/** El valor del puesto para ese desplegable. @param {{inactivo_hace_s?: number|null}} p */
export const inactivoAhora = (p) => (p.inactivo_hace_s != null ? 'ahora' : 'no');

/** «2 inactivos ahora», para la cabecera de la sala; vacío si no hay ninguno. @param {any[]} puestos */
export function resumenInactivos(puestos) {
  const n = puestos.filter((p) => inactivoAhora(p) === 'ahora').length;
  return n ? `${n} ${n === 1 ? 'inactivo' : 'inactivos'} ahora` : '';
}

export const MAX_DIAS = 92;

/**
 * El rango del informe: las dos fechas, en orden y a lo sumo 92 días (la API vuelve a mirarlo). '' si está bien.
 * @param {string} desde AAAA-MM-DD @param {string} hasta AAAA-MM-DD
 */
export function errorRango(desde, hasta) {
  if (!desde || !hasta) return 'Elegí las dos fechas.';
  const d0 = Date.parse(`${desde}T00:00:00Z`), d1 = Date.parse(`${hasta}T00:00:00Z`);
  if (Number.isNaN(d0) || Number.isNaN(d1)) return 'Fecha inválida.';
  if (d1 < d0) return 'El período termina antes de empezar.';
  if ((d1 - d0) / 86_400_000 + 1 > MAX_DIAS) return `A lo sumo ${MAX_DIAS} días por informe: pedilo en partes.`;
  return '';
}

/**
 * R99.10: la ruta del informe. Los estudios van separados por coma; sin ninguno, son todos.
 * @param {{desde: string, hasta: string, estudios?: (number|string)[], formato?: 'json'|'xlsx'|'csv'}} f
 */
export function rutaInforme(f) {
  const q = new URLSearchParams({ desde: f.desde, hasta: f.hasta });
  if (f.estudios && f.estudios.length) q.set('estudios', f.estudios.map(String).join(','));
  if (f.formato && f.formato !== 'json') q.set('formato', f.formato);
  return `/api/supervision/inactividad?${q}`;
}

/** Las columnas de C99, para un informe que no trae las suyas. */
const COLUMNAS_C99 = ['dia', 'encuestador', 'estudios', 'logueado_s', 'asignado_s', 'inactivo_s', 'tramos'];

/**
 * Las filas de la vista previa, en texto, con el total al final (el mismo que traen el Excel y el CSV). C107, R107.4:
 * las columnas las trae el informe: las de C99, una por tipo de pausa con tiempo en el período (`pausa_<id>_s`) y las
 * horas trabajadas (`trabajado_s`). Lo que termina en `_s` es una duración.
 * @param {{filas: any[], totales: any, columnas?: {campo: string}[]}} d lo que devuelve la API
 * @returns {string[][]}
 */
export function filasInforme(d) {
  const campos = d.columnas ? d.columnas.map((c) => c.campo) : COLUMNAS_C99;
  /** @param {any} f @param {string} c */
  const celda = (f, c) => (c.endsWith('_s') ? hms(f[c] ?? 0) : String(f[c] ?? ''));
  const filas = d.filas.map((f) => campos.map((c) => celda(f, c)));
  if (filas.length) {
    const t = { ...d.totales, dia: '', encuestador: 'Total', estudios: '' };
    filas.push(campos.map((c) => celda(t, c)));
  }
  return filas;
}

/**
 * C107, R107.3: lo que dice la card de un encuestador en pausa con tipo: «Almuerzo · 18 min» y, si el tipo tiene
 * minutos máximos y se pasaron, «Almuerzo · 42 min de 30», marcada (el color de aviso). Siempre en minutos («75 min de
 * 60»): el máximo se configura en minutos. Llegar justo al máximo no es pasarse. Sin tipo (la pausa con que arranca la
 * sesión), nada. No corta la pausa ni saca al encuestador: solo se muestra.
 * @param {{tipo?: string|null, segundos?: number|null, max?: number|null}} p
 * @returns {{texto: string, excedida: boolean}}
 */
export function textoPausa({ tipo, segundos, max }) {
  if (!tipo) return { texto: '', excedida: false };
  const min = Math.floor(Math.max(0, segundos || 0) / 60);
  const excedida = max != null && max > 0 && min > max;
  return { texto: excedida ? `${tipo} · ${min} min de ${max}` : `${tipo} · ${min} min`, excedida };
}

/**
 * La pausa de un puesto de la foto, con lo que pasó desde la foto (la card se repinta cada segundo).
 * @param {{pausa_tipo?: string|null, pausa_s?: number|null, pausa_max_min?: number|null}} p @param {number} transcurridoS
 */
export function pausaDePuesto(p, transcurridoS) {
  if (!p.pausa_tipo || p.pausa_s == null) return { texto: '', excedida: false };
  return textoPausa({ tipo: p.pausa_tipo, segundos: p.pausa_s + Math.max(0, Math.floor(transcurridoS || 0)), max: p.pausa_max_min });
}
