// @ts-check
/**
 * Reglas puras del paso de mapeo de la carga de guía y del catálogo de propiedades (C12).
 * Sin DOM, para que node --test las pruebe. La propuesta de destinos la hace el servidor
 * (muestra.analizar_guia); acá solo se arma el mapeo que la pantalla muestra preseleccionado.
 */

/**
 * @typedef {{ destino: string, reservada?: string, propiedad?: string, valores?: Record<string, string|null> }} Destino
 * @typedef {Record<string, Destino>} Mapeo
 */

/**
 * El mapeo que la pantalla muestra al principio: lo propuesto, con la categoría propuesta de
 * cada valor. Es solo la preselección: la carga lo aplica cuando quien carga lo confirma.
 * @param {any} analisis respuesta de POST /api/estudios/{id}/guias/analizar sin mapeo
 * @returns {Mapeo}
 */
export function mapeoInicial(analisis) {
  /** @type {Mapeo} */
  const m = {};
  for (const c of analisis.columnas) {
    m[c.columna] = { ...c.sugerido };
    if (c.sugerido.destino === 'propiedad') m[c.columna].valores = valoresPropuestos(c, c.sugerido.propiedad);
  }
  return m;
}

/**
 * Para una columna mandada a una propiedad categórica: cada valor distinto, con la categoría
 * propuesta o null («no mapear»).
 * @param {any} columna @param {string} propiedad
 * @returns {Record<string, string|null>}
 */
export function valoresPropuestos(columna, propiedad) {
  const sug = columna.categorias_sugeridas?.[propiedad] || {};
  return Object.fromEntries(columna.valores.map((/** @type {any} */ v) => [v.valor, sug[v.valor] ?? null]));
}

/** @param {Destino} d */
export function opcionDe(d) {
  if (d.destino === 'reservada') return `reservada:${d.reservada}`;
  if (d.destino === 'propiedad') return `propiedad:${d.propiedad}`;
  return d.destino;
}

/** @param {string} opcion @returns {Destino} */
export function destinoDe(opcion) {
  const [destino, valor] = opcion.split(':');
  if (destino === 'reservada') return { destino, reservada: valor };
  if (destino === 'propiedad') return { destino, propiedad: valor };
  return { destino };
}

/**
 * ¿La revisión encontró algo que va a quedar mal? Se puede confirmar igual, pero a sabiendas.
 * @param {any} rev
 */
export function hayProblemas(rev) {
  return rev.telefonos_no_discables.total > 0 || rev.lineas_que_no_entran.total > 0
    || rev.categoricas_sin_mapear.length > 0 || rev.numericas_ilegibles.length > 0 || rev.columnas_ignoradas.length > 0;
}

/**
 * Una clave válida a partir de una etiqueta, igual que propiedades.clave_sugerida en Python:
 * «Nivel educativo» → «nivel_educativo». La base valida igual (^[a-z][a-z0-9_]*$).
 * @param {string} texto
 */
export function claveSugerida(texto) {
  const t = (texto || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  return /^[a-z]/.test(t) ? t : (t ? `p_${t}` : '');
}

/** La misma forma de la base para una clave de propiedad. */
export const CLAVE_VALIDA = /^[a-z][a-z0-9_]*$/;
