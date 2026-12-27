// @ts-check
// C101, R101.5: reglas puras de la tarjeta «Respuestas fuera del recorrido» de Administración → Exportar
// (specs/INVOKE 2 — C101 respuestas que quedan fuera del recorrido.md). Sin DOM, para probarlas con node --test.

/** Lo que explica la tarjeta antes de revisar. */
export const TEXTO_TARJETA = 'Casos ya tomados que guardaron respuestas de una rama que el encuestador abandonó al volver '
  + 'atrás. Los no completos se pueden limpiar; las completas inconsistentes solo se señalan: no se corrigen sin volver a preguntar.';

/** Cuando el informe no entra en el tiempo de una petición. */
export const TEXTO_SEGUNDO_PLANO = 'El informe tarda más de un minuto: se arma en segundo plano. Te avisamos acá cuando '
  + 'esté listo; también queda en «Mis descargas».';

/**
 * Si la respuesta de la API es el aviso de que el informe pasó a segundo plano (202 con JSON) y no el archivo: el Excel
 * rehace el informe y puede no entrar en el tiempo aunque la revisión sí haya entrado.
 * @param {unknown} r lo que devolvió api()
 */
export function pasoASegundoPlano(r) {
  return !!r && typeof r === 'object' && !(typeof Blob !== 'undefined' && r instanceof Blob)
    && /** @type {{segundo_plano?: unknown}} */ (r).segundo_plano === true;
}

/**
 * Si la tarjeta ofrece «Limpiar»: solo la administración, nunca con `conservar` y con algo para limpiar.
 * @param {boolean} esAdmin
 * @param {{ conservar: boolean, totales: { casos: number, variables: number } }} d el informe
 */
export function puedeLimpiar(esAdmin, d) {
  return esAdmin && !d.conservar && d.totales.casos > 0;
}

/** @param {number} n @param {string} uno @param {string} varios */
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;

/**
 * El rótulo del botón: «Limpiar 1 caso», «Limpiar 12 casos».
 * @param {{ casos: number }} totales
 */
export function textoBotonLimpiar(totales) {
  return `Limpiar ${plural(totales.casos, 'caso', 'casos')}`;
}

/**
 * R101.5: la limpieza se confirma con el total de casos y variables.
 * @param {{ casos: number, variables: number }} totales
 */
export function textoConfirmacion({ casos, variables }) {
  return `Se van a limpiar ${plural(casos, 'caso', 'casos')} y ${plural(variables, 'respuesta', 'respuestas')} fuera del recorrido. `
    + `${variables === 1 ? 'Queda' : 'Cada una queda'} en blanco con su evento «respuesta_descartada» y el valor anterior, `
    + 'y la limpieza queda registrada con tu nombre. Las completas y las entrevistas en curso no se tocan.';
}

/**
 * La ruta del informe y el nombre del Excel: `/api/estudios/{id}/fuera-de-recorrido?formato=…`.
 * @param {number | string} id
 * @param {string} codigo
 * @param {'json' | 'xlsx'} [formato]
 * @returns {{ ruta: string, nombre: string }}
 */
export function rutaInforme(id, codigo, formato = 'json') {
  return { ruta: `/api/estudios/${id}/fuera-de-recorrido?formato=${formato}`, nombre: `${codigo}-fuera-de-recorrido.xlsx` };
}

/**
 * Un valor guardado, para leer en la tabla: la lista de una múltiple separada por comas; lo demás, como JSON.
 * @param {any} v
 */
export function textoValor(v) {
  if (v === null || v === undefined) return '';
  if (Array.isArray(v) && v.every((x) => typeof x !== 'object')) return v.join(',');
  return typeof v === 'object' ? JSON.stringify(v) : String(v);
}

/**
 * Lo que se manda al limpiar: lo que se confirmó (la huella, los totales y los casos que se limpian).
 * @param {{ huella: string, totales: { casos: number, variables: number }, no_completos: { caso_id: number, limpiable: boolean }[] }} d
 */
export function cuerpoLimpiar(d) {
  return { huella: d.huella, casos: d.totales.casos, variables: d.totales.variables,
    caso_ids: d.no_completos.filter((f) => f.limpiable).map((f) => f.caso_id) };
}

/**
 * El pedido en segundo plano de este estudio que se espera, en «Mis descargas».
 * @param {any[]} pedidos lo de /api/supervision/descargas
 * @param {number} id del pedido
 * @returns {{ listo: boolean, fallo: string | null }}
 */
export function estadoPedido(pedidos, id) {
  const d = pedidos.find((x) => x.id === id);
  if (!d) return { listo: false, fallo: 'el pedido ya no está en tu lista' };
  if (d.estado === 'fallo') return { listo: false, fallo: d.error || 'falló' };
  return { listo: d.estado === 'lista', fallo: null };
}
