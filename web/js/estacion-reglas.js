// @ts-check
/**
 * Reglas puras del puesto, sin DOM, para probarlas con node --test.
 *
 * C11 (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md): una disposición de
 * teléfono es el resultado de una llamada. Sin llamada no hay intento, y sin intento no hay nada
 * que clasificar. La API lo garantiza con un 400; el puesto lo hace visible antes.
 */

/** La línea que va al lado de «Clasificar» mientras no hubo llamada. */
export const SIN_LLAMADA = 'Para clasificar el intento hay que haber llamado. Si el teléfono no se puede discar, usá «Devolver a la cola».';

/**
 * Si se puede clasificar el caso en pantalla. La llamada se conserva después de colgar, así que
 * llamar, hablar, colgar y clasificar sigue igual: solo se bloquea el caso que nunca se intentó.
 * @param {string | null | undefined} llamada
 */
export function puedeClasificar(llamada) {
  return !!llamada;
}

/** Motivo con el que la base empuja el caso y lo lista para la coordinación (migración 0017). */
export const NO_DISCABLE = 'telefono_no_discable';

/**
 * Cuerpo de «Devolver a la cola».
 * @param {boolean} noDiscable @param {string} texto
 * @returns {{motivo: string, detalle?: string}}
 */
export function cuerpoSalteo(noDiscable, texto) {
  const t = (texto || '').trim();
  if (noDiscable) return t ? { motivo: NO_DISCABLE, detalle: t } : { motivo: NO_DISCABLE };
  return { motivo: t };
}

/**
 * C16: lo que ve el encuestador cuando vuelve después de un cierre que no hizo él, o en el momento
 * en que la supervisión le cierra la sesión. `hora` ya viene formateada (HH:MM).
 * @param {{motivo: string, inactividad_min?: number, cerrada_por?: string | null}} cierre @param {string} hora
 */
export function textoCierre(cierre, hora) {
  const porque = {
    sin_latido: 'porque se perdió la conexión',
    inactividad: `porque no hubo actividad durante ${cierre.inactividad_min || 20} minutos`,
    supervisor: `porque la cerró la supervisión${cierre.cerrada_por ? ` (${cierre.cerrada_por})` : ''}`,
    estudio_pausado: 'porque el estudio se pausó',
    estudio_cerrado: 'porque el estudio se cerró',
    desactivado: 'porque tu usuario fue desactivado',
  }[cierre.motivo];
  return porque ? `Tu sesión se cerró a las ${hora} ${porque}.` : `Tu sesión se cerró a las ${hora}.`;
}

/**
 * Qué hace el puesto con un `sesion_finalizada` que le llega por la sala.
 *   propio     lo cerró esta misma pestaña («Salir»): nada
 *   otra       se abrió una sesión en otra pestaña o dispositivo: esta deja de trabajar
 *   ajeno      la supervisión, la conexión, la inactividad, o el estudio se pausó o se cerró (C19):
 *              se avisa y se vuelve a elegir estudio
 *   desactivado el usuario fue desactivado (C19): se avisa y el puesto no sigue, porque la API ya
 *              no le contesta
 * @param {string | undefined} motivo
 * @returns {'propio' | 'otra' | 'ajeno' | 'desactivado'}
 */
export function tipoDeCierre(motivo) {
  if (motivo === 'nueva_sesion') return 'otra';
  if (motivo === 'desactivado') return 'desactivado';
  if (['supervisor', 'sin_latido', 'inactividad', 'estudio_pausado', 'estudio_cerrado'].includes(motivo ?? '')) return 'ajeno';
  return 'propio';
}

/** Lo que dice el puesto en el momento del cierre, si lo dice. @param {string | undefined} motivo */
export function avisoCierre(motivo) {
  return /** @type {Record<string, string>} */ ({
    supervisor: 'La supervisión cerró tu sesión.',
    estudio_pausado: 'El estudio se pausó.',
    estudio_cerrado: 'El estudio se cerró.',
  })[motivo ?? ''] ?? '';
}

export const DESACTIVADO = 'Tu usuario fue desactivado. Si es un error, avisale a la coordinación.';

/** El aviso de la pausa por una llamada que no se atendió a tiempo (power y predictivo). */
export const NO_ATENDIO = 'No interactuaste con la llamada a tiempo y el puesto pasó a pausa. Atendé a la persona: al clasificar, el puesto vuelve a disponible.';

/**
 * C18: en power y predictivo el discador entrega las llamadas atendidas, pero las reservas, las
 * agendas y las abandonadas previas llegan en preview (el encuestador ve la ficha y disca él). El
 * puesto las pide al quedar libre y, mientras espera, cada `ESPERA_AUTO_MS`.
 */
export const ESPERA_AUTO_MS = 60000;

/** @param {string} modo */
export function esAuto(modo) {
  return modo === 'power' || modo === 'predictivo';
}

/**
 * ¿El puesto muestra «Llamar»? En preview y manual siempre; en power y predictivo, solo con un caso
 * que llegó en preview (uno que entregó el discador ya está en llamada).
 * @param {string} modo @param {boolean} enPreview
 */
export function puedeLlamar(modo, enPreview) {
  return !esAuto(modo) || enPreview;
}

/**
 * C23, R23.2: las dos clases de agenda, con el texto que explica la diferencia (compromiso contra
 * preferencia), no con las palabras «hard» y «soft» solas. Ninguna viene elegida.
 */
export const CLASES_AGENDA = /** @type {const} */ ([
  { clave: 'hard', titulo: 'Se comprometió a esa hora',
    ayuda: '«Llamame el jueves a las 15 que ahí puedo hablar.» Si no se llama a esa hora, se rompe el acuerdo: va antes que las preferencias.' },
  { clave: 'soft', titulo: 'Es una preferencia',
    ayuda: '«Probá a la tarde», «en general estoy después de las 18». Llamar a otra hora no rompe nada; a esa hora rinde más.' },
]);

/** R23.6: el largo sugerido de la ventana, en minutos: angosta para un compromiso, ancha para una preferencia. */
export const VENTANA_SUGERIDA_MIN = { hard: 30, soft: 180 };

/**
 * R23.6: la hora «hasta» que se sugiere al elegir la clase, a partir de la hora «desde» («HH:MM»).
 * Es ayuda de carga: el encuestador la puede cambiar. No pasa de las 23:59 del mismo día.
 * @param {'hard'|'soft'} clase @param {string} desde @returns {string}
 */
export function hastaSugerido(clase, desde) {
  const [h, m] = desde.split(':').map(Number);
  const fin = Math.min(h * 60 + m + VENTANA_SUGERIDA_MIN[clase], 23 * 60 + 59);
  return `${String(Math.floor(fin / 60)).padStart(2, '0')}:${String(fin % 60).padStart(2, '0')}`;
}

/** R23.2: se puede confirmar una agenda recién cuando se eligió la clase. @param {string|null|undefined} clase */
export function agendaCompleta(clase) {
  return clase === 'hard' || clase === 'soft';
}
