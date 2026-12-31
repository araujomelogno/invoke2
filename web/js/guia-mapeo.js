// @ts-check
/**
 * Reglas puras del paso de mapeo de la carga de guía y del catálogo de propiedades (C12).
 * Sin DOM, para que node --test las pruebe. La propuesta de destinos la hace el servidor
 * (muestra.analizar_guia); acá solo se arma el mapeo que la pantalla muestra preseleccionado.
 */

/**
 * @typedef {{ destino: string, reservada?: string, propiedad?: string, valores?: Record<string, string|null>, principal?: boolean }} Destino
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
  // C105, R105.1: viene marcada como principal la primera columna de teléfono (la elige el servidor).
  if (analisis.principal_sugerido && m[analisis.principal_sugerido]?.destino === 'telefono') m[analisis.principal_sugerido].principal = true;
  return m;
}

/**
 * C105, R105.1: la columna elegida pasa a ser la principal y las demás de teléfono, secundarias. Solo una columna de
 * teléfono puede ser la principal; si no es de teléfono, el mapeo queda como estaba.
 * @param {Mapeo} mapeo @param {string} columna
 * @returns {Mapeo}
 */
export function elegirPrincipal(mapeo, columna) {
  if (mapeo[columna]?.destino !== 'telefono') return mapeo;
  /** @type {Mapeo} */
  const m = {};
  for (const [c, d] of Object.entries(mapeo)) {
    const { principal: _, ...resto } = d;
    m[c] = c === columna ? { ...resto, principal: true } : resto;
  }
  return m;
}

/**
 * C105, R105.1: la columna principal del mapeo, o null (el servidor elige entonces la primera de teléfono).
 * @param {Mapeo} mapeo
 */
export function columnaPrincipal(mapeo) {
  return Object.entries(mapeo).find(([, d]) => d.destino === 'telefono' && d.principal)?.[0] ?? null;
}

/**
 * C105: lo que la revisión dice del teléfono principal, antes de confirmar. Es un dato, no un problema.
 * @param {{ columna: string|null, sin_principal: { total: number } }} p
 * @returns {string[]}
 */
export function textosPrincipal(p) {
  if (!p?.columna) return [];
  const t = [`Teléfono principal: «${p.columna}»; las demás columnas de teléfono son secundarias.`];
  const n = p.sin_principal?.total ?? 0;
  if (n) {
    t.push(`${n === 1 ? 'En 1 línea' : `En ${n} líneas`} «${p.columna}» está vacío o no se carga: hace de principal el primer secundario que se carga.`);
  }
  return t;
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
    || (rev.telefonos_repetidos?.impedidos === true && rev.telefonos_repetidos.filas > 0)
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

/**
 * C61, R61.3: las líneas que chocan con un teléfono que ya está en el estudio o en una línea anterior.
 * Con el parámetro prendido se rechazan; apagado, es un dato y entran igual.
 * @param {{impedidos: boolean, filas: number}} rep
 */
export function textoRevisionRepetidos(rep) {
  const n = rep.filas;
  const lineas = n === 1 ? '1 línea repite' : `${n} líneas repiten`;
  return rep.impedidos
    ? `${lineas} un teléfono que ya está en el estudio o en una línea anterior: ${n === 1 ? 'se va a rechazar' : 'se van a rechazar'}.`
    : `${lineas} un teléfono que ya está en el estudio o en una línea anterior. Este estudio admite repetidos: ${n === 1 ? 'entra' : 'entran'} igual.`;
}

/**
 * C61, R61.6: el mismo texto que devuelve el servidor (estudios.aviso_repetidos).
 * @param {number} n
 */
export function textoRepetidos(n) {
  return `Este estudio ya tiene ${n} ${n === 1 ? 'número repetido' : 'números repetidos'} en más de un caso. `
    + 'El parámetro rige de acá en adelante: no borra ni fusiona los que ya están.';
}
