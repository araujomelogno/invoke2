// @ts-check
/**
 * C60: corregir la disposición de encuesta de un intento (specs/INVOKE 2 — C60 a C62 reclasificar,
 * duplicados y el atajo de la sala.md). La parte sin DOM: qué se avisa antes de confirmar y cómo se
 * dicen el resultado y la marca del estudio. Qué se permite lo decide la base (0031); esto solo lo
 * cuenta en palabras.
 */

/** Los efectos de una disposición sobre el caso, dichos para quien corrige. */
const EFECTO = /** @type {Record<string, string>} */ ({
  cerrar: 'cierra el caso', reabrir: 'devuelve el caso a la cola', agendar: 'agenda el caso', ninguno: 'no cambia el caso',
});

const MOTIVO_CIERRE = /** @type {Record<string, string>} */ ({
  tope_intentos: 'el tope de intentos', tope_franjas: 'el tope de intentos por franja', tope_disposicion: 'el tope de una disposición',
});

/**
 * R60.2 y R60.4: lo que hay que saber antes de confirmar una corrección, a partir de
 * `GET /api/supervision/llamadas/{id}/consecuencias`. Lista vacía: no cambia nada más que el intento.
 * @param {any} c
 * @returns {{nivel: 'warn'|'info', texto: string}[]}
 */
export function avisosCorreccion(c) {
  /** @type {{nivel: 'warn'|'info', texto: string}[]} */
  const avisos = [];
  if (!c || c.a == null) return avisos;
  if (!c.decide_caso) {
    avisos.push({ nivel: 'info', texto: 'Este intento no es el que decide el caso: el caso sigue con lo que dijo un intento posterior. '
      + 'La corrección cambia el intento, la productividad del encuestador y el detalle de llamadas, no el resultado del caso.' });
  } else {
    if (c.desde_efecto !== c.a_efecto) {
      if (c.a_efecto === 'reabrir' && c.caso_estado === 'cerrado' && c.motivo_cierre && c.motivo_cierre !== 'disposicion_final') {
        avisos.push({ nivel: 'info', texto: `«${c.a_etiqueta}» ${EFECTO.reabrir}, pero este caso se cerró por ${MOTIVO_CIERRE[c.motivo_cierre] || c.motivo_cierre}: sigue cerrado.` });
      } else if (c.a_efecto === 'reabrir') {
        avisos.push({ nivel: 'warn', texto: `Antes ${EFECTO[c.desde_efecto] || c.desde_efecto}; «${c.a_etiqueta}» ${EFECTO.reabrir}: se va a volver a llamar.` });
      } else if (c.a_efecto === 'cerrar' && c.caso_estado !== 'cerrado') {
        avisos.push({ nivel: 'warn', texto: `«${c.a_etiqueta}» cierra el caso${c.caso_estado === 'agendado' ? ': sale de la cola y su agenda deja de valer' : ': sale de la cola'}.` });
      } else {
        avisos.push({ nivel: 'warn', texto: `Antes ${EFECTO[c.desde_efecto] || c.desde_efecto}; ahora ${EFECTO[c.a_efecto] || c.a_efecto}.` });
      }
    }
    const eraC = c.desde_simbolo === 'C';
    const esC = c.a_simbolo === 'C';
    if (esC && !eraC) avisos.push({ nivel: 'info', texto: 'Suma una completa: la ficha técnica, las tasas y las cuotas la cuentan.' });
    if (eraC && !esC) avisos.push({ nivel: 'warn', texto: 'Resta una completa: la ficha técnica, las tasas y las cuotas dejan de contarla.' });
  }
  if (c.estudio_estado === 'cerrado') avisos.push({ nivel: 'warn', texto: AVISO_CERRADO });
  return avisos;
}

/** R60.4: al confirmar sobre un estudio cerrado. */
export const AVISO_CERRADO = 'El estudio está cerrado y su informe pudo haberse entregado. La corrección cambia sus números, '
  + 'y el estudio queda marcado («números cambiados después del cierre») hasta que investigación lo dé por revisado.';

/**
 * R60.7: el resultado de corregir varios a la vez, en una línea.
 * @param {{corregidos: any[], sin_cambio: any[], rechazados: any[]}} r
 */
export function resumenLote(r) {
  const partes = [];
  const n = (/** @type {number} */ k, /** @type {string} */ uno, /** @type {string} */ varios) => `${k} ${k === 1 ? uno : varios}`;
  if (r.corregidos.length) partes.push(n(r.corregidos.length, 'intento corregido', 'intentos corregidos'));
  if (r.sin_cambio.length) partes.push(n(r.sin_cambio.length, 'ya decía eso', 'ya decían eso'));
  if (r.rechazados.length) partes.push(n(r.rechazados.length, 'no se pudo corregir', 'no se pudieron corregir'));
  return partes.length ? `${partes.join(', ')}.` : 'No había nada que corregir.';
}

/**
 * R60.4: la marca de un estudio cuyos números cambiaron después del cierre. `cuando` ya viene escrito.
 * @param {number} n correcciones posteriores al cierre sin revisar
 * @param {string} cuando la fecha de la última
 */
export function textoMarca(n, cuando) {
  if (!n) return '';
  return `Números cambiados después del cierre: ${n} ${n === 1 ? 'corrección' : 'correcciones'}, la última el ${cuando}. `
    + 'Si el informe ya se entregó, conviene avisar.';
}

/**
 * La columna de la disposición en la búsqueda: lo que dice hoy y, si se corrigió, lo que decía.
 * @param {any} i una fila de `invoke.buscar_intentos`
 * @returns {{actual: string, original: string|null, veces: number}}
 */
export function disposicionDe(i) {
  const actual = `${i.disp_enc} · ${i.disp_enc_etiqueta || '?'}`;
  return i.correcciones ? { actual, original: `${i.original} · ${i.original_etiqueta || '?'}`, veces: i.correcciones }
    : { actual, original: null, veces: 0 };
}
