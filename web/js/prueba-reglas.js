// @ts-check
/**
 * C59: lo que la página del link de prueba decide sin DOM (para los tests de node).
 */

/** Los cuatro motivos por los que un link no abre (R59.3), con lo que se le dice a quien prueba. */
export const MOTIVOS = {
  invalido: 'Este link no es válido. Revisá que esté completo o pedile uno nuevo a quien te lo mandó.',
  vencido: 'Este link venció. Pedile uno nuevo a quien te lo mandó.',
  revocado: 'Este link fue revocado: ya no abre.',
  tope: 'Este link ya llegó a su tope de entrevistas.',
};

/** El token, de lo que va después del #. @param {string} hash */
export function tokenDeHash(hash) {
  const t = decodeURIComponent(String(hash || '').replace(/^#/, '')).trim();
  return /^[A-Za-z0-9_-]{20,100}$/.test(t) ? t : '';
}

/** Dónde queda la entrevista en curso: en la pestaña, por link. @param {string} token */
export const llaveEntrevista = (token) => `invoke-prueba:${token.slice(0, 16)}`;

/** @param {string} iso @param {string} [zona] */
export function fechaCorta(iso, zona) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString('es-UY', { day: '2-digit', month: '2-digit', year: 'numeric', ...(zona ? { timeZone: zona } : {}) });
}

/**
 * R59.3: lo que dice arriba, siempre.
 * @param {{estudio: string, borrador_en: string, revision: number}} info @param {string} [zona]
 */
export function cabecera(info, zona) {
  return `Prueba del cuestionario de ${info.estudio} · borrador del ${fechaCorta(info.borrador_en, zona)}, revisión ${info.revision}. Las respuestas no son datos de campo.`;
}

/** El motivo de un error de la API, si es uno de los cuatro. @param {any} e */
export function motivoDe(e) {
  const m = e?.detalle?.motivo;
  return typeof m === 'string' && m in MOTIVOS ? m : null;
}
