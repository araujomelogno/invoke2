// @ts-check
/**
 * C18b: reglas puras de la vista «Agendas» de la sala y del contador del puesto (R18.5 y R18.7 de
 * specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).
 * Sin DOM, para probarlas con node --test.
 */

/** Medianoche local del día de `t`. @param {Date} t */
function dia(t) {
  return new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime();
}

const DIA_MS = 24 * 3600 * 1000;

/**
 * En qué rango de fecha cae una fila, para el desplegable «Fecha». Es una lista porque los rangos se
 * pisan: lo de hoy también es de los próximos 7 días. Sin horario (una asignación del supervisor sin
 * agenda) se cuenta como de hoy: vale hasta el cierre del día.
 * @param {{agenda_desde?: string|null}} f @param {Date} ahora @returns {string[]}
 */
export function rangosDeFecha(f, ahora) {
  if (!f.agenda_desde) return ['hoy', '7d', 'sin_horario'];
  const d = Math.round((dia(new Date(f.agenda_desde)) - dia(ahora)) / DIA_MS);
  if (d < 0) return ['antes'];
  if (d === 0) return ['hoy', '7d'];
  if (d === 1) return ['manana', '7d'];
  return d <= 7 ? ['7d'] : ['despues'];
}

export const OPCIONES_FECHA = /** @type {[string, string][]} */ ([
  ['hoy', 'hoy'], ['manana', 'mañana'], ['7d', 'próximos 7 días'], ['despues', 'más adelante'], ['antes', 'días anteriores'],
  ['sin_horario', 'sin horario'],
]);

/**
 * La situación de una fila: vencida (su ventana o su exclusividad ya pasaron), huérfana (R18.8) o
 * vigente.
 * @param {{vencida?: boolean, huerfana?: boolean}} f
 */
export function situacion(f) {
  return f.vencida ? 'vencida' : f.huerfana ? 'huerfana' : 'vigente';
}

/** Valor del desplegable «Encuestador»: el uid de para quién está reservada o `_general`. */
export const GENERAL = '_general';

/** @param {{para_uid?: string|null}} f */
export function encuestadorDe(f) {
  return f.para_uid || GENERAL;
}

/**
 * «09:30–10:00», «mañana 18:00–18:30», «12/05 18:00–18:30» o «sin horario (hasta el cierre)».
 * @param {{agenda_desde?: string|null, agenda_hasta?: string|null}} f @param {Date} ahora
 */
export function ventana(f, ahora) {
  if (!f.agenda_desde) return 'sin horario (hasta el cierre)';
  const d = new Date(f.agenda_desde), h = f.agenda_hasta ? new Date(f.agenda_hasta) : null;
  const hhmm = (/** @type {Date} */ t) => `${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}`;
  const dif = Math.round((dia(d) - dia(ahora)) / DIA_MS);
  const anio = d.getFullYear() !== ahora.getFullYear() ? `/${d.getFullYear()}` : '';
  const pref = dif === 0 ? '' : dif === 1 ? 'mañana ' : `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}${anio} `;
  return `${pref}${hhmm(d)}${h ? `–${hhmm(h)}` : ''}`;
}

/**
 * R18.7: el contador del puesto. «Tus agendas de hoy: 3 · próxima 18:00»; sin ninguna, nada.
 * @param {{cantidad: number, proxima?: string|null}|null} r
 */
export function textoAgendasHoy(r) {
  if (!r || !r.cantidad) return '';
  const p = r.proxima ? new Date(r.proxima) : null;
  const hhmm = p ? `${String(p.getHours()).padStart(2, '0')}:${String(p.getMinutes()).padStart(2, '0')}` : '';
  return `Tus agendas de hoy: ${r.cantidad}${hhmm ? ` · próxima ${hhmm}` : ''}`;
}

/** El largo máximo de la nota al encuestador (la base lo vuelve a mirar). */
export const NOTA_MAX = 200;

// ───────────── C21 a C23 (specs/INVOKE 2 — C21 y C22 cuota llena y guía desactivada…) ─────────────

/**
 * C21 y C22: por qué una fila no se va a entregar (vacío si se entrega). Se calcula en la base en el
 * momento: si la cuota se desocupa o la guía se reactiva, la marca desaparece sola.
 * @param {{fuera_de_cuota?: string|null, guia_desactivada?: boolean, guia?: string|null}} f @returns {string[]}
 */
export function motivosNoEntrega(f) {
  const m = [];
  if (f.fuera_de_cuota) m.push(`fuera de cuota («${f.fuera_de_cuota}»)`);
  if (f.guia_desactivada) m.push(`guía desactivada${f.guia ? ` («${f.guia}»)` : ''}`);
  return m;
}

/** Valor del desplegable «Entrega». @param {any} f */
export function entrega(f) {
  return motivosNoEntrega(f).length ? 'no_se_entrega' : 'se_entrega';
}

export const OPCIONES_ENTREGA = /** @type {[string, string][]} */ ([
  ['no_se_entrega', 'no se van a entregar'], ['se_entrega', 'se entregan'],
]);

export const OPCIONES_CLASE = /** @type {[string, string][]} */ ([
  ['hard', 'hard (compromiso de hora)'], ['soft', 'soft (preferencia)'],
]);

/**
 * R23.4: la alerta de una hard que hay que rescatar: su ventana está por empezar, o ya pasó sin que
 * nadie llamara. Vacío si no hay nada que rescatar.
 * @param {{alerta?: string|null}} f
 */
export function textoAlertaHard(f) {
  return f.alerta === 'por_empezar' ? 'compromiso por empezar' : f.alerta === 'se_paso' ? 'compromiso: se pasó sin llamada' : '';
}

/**
 * R21.4, R21.6 y R22.3: el aviso de arriba del listado. «3 agendas o reservas no se van a entregar:
 * 2 fuera de cuota, 1 por guía desactivada.» Vacío si no hay ninguna.
 * @param {any[]} filas
 */
export function textoNoSeEntregan(filas) {
  const no = filas.filter((f) => entrega(f) === 'no_se_entrega');
  if (!no.length) return '';
  const cuota = no.filter((f) => f.fuera_de_cuota).length, guia = no.filter((f) => f.guia_desactivada).length;
  const partes = [cuota ? `${cuota} fuera de cuota` : '', guia ? `${guia} por guía desactivada` : ''].filter(Boolean);
  return `${no.length === 1 ? 'Una agenda o reserva no se va' : `${no.length} agendas o reservas no se van`} a entregar: ${partes.join(', ')}.`;
}
