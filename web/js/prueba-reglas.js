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

// ─────────────── C89: comentar desde el link (R89.1) ───────────────

/** El largo máximo de un comentario (el mismo tope que la base y el servidor). */
export const MAX_COMENTARIO = 2000;

/** El id de la pregunta sin la vuelta: «P5[3]» → «P5», como la lee el editor. @param {string} id */
export const preguntaBase = (id) => String(id).split('[')[0];

/**
 * Las preguntas de la pantalla que se pueden comentar, una vez cada una y sin las fórmulas (no se ven).
 * El texto va plano y corto, para el desplegable: sin las referencias {…} ni el formato.
 * @param {any[]} preguntas las instancias que muestra la pantalla (Motor.preguntas)
 * @returns {{id: string, texto: string}[]}
 */
export function preguntasComentables(preguntas) {
  /** @type {Map<string, string>} */ const vistas = new Map();
  for (const q of preguntas ?? []) {
    if (!q || q.tipo === 'formula') continue;
    const id = preguntaBase(q.id);
    if (vistas.has(id)) continue;
    const plano = String(q.texto ?? '').replace(/\{[^}]*\}/g, '…').replace(/[*_#>`]/g, '').replace(/\s+/g, ' ').trim();
    vistas.set(id, plano.length > 60 ? `${plano.slice(0, 59)}…` : plano);
  }
  return [...vistas].map(([id, texto]) => ({ id, texto }));
}
