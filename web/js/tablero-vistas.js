// @ts-check
/**
 * Piezas puras del tablero de operativos: qué vista ve cada rol y cómo se traduce
 * un período elegido a los parámetros `desde`/`hasta` de la API. Sin DOM, para
 * probarlas con node --test.
 */

/**
 * Las cuatro vistas, en el orden de las pestañas, con los roles que la API habilita
 * para cada una (invoke/api.py: ADMIN, SUPERV, INVEST). Si se cambia uno, se cambia el otro.
 * @type {{id: string, texto: string, icono: string, roles: string[], periodo: boolean, sub: string}[]}
 */
export const VISTAS = [
  { id: 'operativo', texto: 'Operativo', icono: '📈', roles: ['administrador'], periodo: true,
    sub: '¿El estudio rinde? Completas contra objetivo, abandono, N, descartadas y contactabilidad.' },
  { id: 'sala', texto: 'Sala', icono: '🎧', roles: ['supervisor', 'administrador'], periodo: true,
    sub: '¿Qué pasó con la gente? Productividad, calidad de audio, parciales y casos fuera de marco.' },
  { id: 'muestra', texto: 'Muestra y cuotas', icono: '🧮', roles: ['investigador', 'administrador'], periodo: false,
    sub: '¿La muestra se comporta? Cuotas, disposiciones finales, tasas parciales y agotamiento.' },
  { id: 'resumen', texto: 'Resumen', icono: '🗂️', roles: ['administrador'], periodo: false,
    sub: 'Una fila por operativo abierto. Sin nombres de encuestadores y sin comparar estudios entre sí.' },
];

/** @param {string[]} roles */
export function vistasPara(roles) {
  return VISTAS.filter((v) => v.roles.some((r) => roles.includes(r)));
}

/** Períodos rápidos. `operativo` = sin parámetros: el operativo completo (decisión provisoria). */
export const PERIODOS = [
  { id: 'hoy', texto: 'Hoy' },
  { id: '7d', texto: 'Últimos 7 días' },
  { id: 'operativo', texto: 'Operativo completo' },
  { id: 'fechas', texto: 'Entre fechas' },
];

/** @param {string} dia AAAA-MM-DD @param {number} n */
export function sumarDias(dia, n) {
  const d = new Date(`${dia}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/**
 * Parámetros de consulta para un período. `hoy` es el día local del estudio.
 * @param {string} id @param {string} hoy @param {{desde?: string, hasta?: string}} [fechas]
 * @returns {string} query string, con «?» si hace falta
 */
export function consultaPeriodo(id, hoy, fechas = {}) {
  /** @type {Record<string,string>} */
  let q = {};
  if (id === 'hoy') q = { desde: hoy, hasta: hoy };
  else if (id === '7d') q = { desde: sumarDias(hoy, -6), hasta: hoy };
  else if (id === 'fechas') {
    if (fechas.desde) q.desde = fechas.desde;
    if (fechas.hasta) q.hasta = fechas.hasta;
  }
  const s = new URLSearchParams(q).toString();
  return s ? `?${s}` : '';
}

/**
 * El día de hoy en una zona horaria, como AAAA-MM-DD.
 * @param {string} zona @param {Date} [ahora]
 */
export function hoyEn(zona, ahora = new Date()) {
  return new Intl.DateTimeFormat('en-CA', { timeZone: zona, year: 'numeric', month: '2-digit', day: '2-digit' }).format(ahora);
}

/**
 * La misma ruta de la vista, pidiendo otro formato (`xlsx` baja el libro de Excel).
 * @param {string} ruta @param {string} formato
 */
export function conFormato(ruta, formato) {
  return `${ruta}${ruta.includes('?') ? '&' : '?'}formato=${encodeURIComponent(formato)}`;
}

/**
 * Nombre del archivo de Excel de una vista, igual al que arma el servidor
 * (invoke/servicios/tablero_excel.py, `_nombre` y `resumen`).
 * @param {string} vista @param {any} datos lo que devolvió la vista @param {string} hoy AAAA-MM-DD
 */
export function nombreExcel(vista, datos, hoy) {
  if (vista === 'resumen') return `tablero-resumen-${hoy}.xlsx`;
  const p = datos.periodo;
  const sufijo = !p ? '' : p.desde === p.hasta ? `-${p.desde}` : `-${p.desde}_${p.hasta}`;
  return `tablero-${datos.estudio.codigo}-${vista}${sufijo}.xlsx`;
}
