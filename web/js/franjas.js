// @ts-check
/**
 * C67 (specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md): franjas por
 * tipo de día, en Parámetros. Sin DOM, para probarlo con node --test.
 *
 * Una franja se identifica por su nombre: el tope de intentos por franja y la tasa de contacto del
 * discador cuentan por nombre. El tipo de día dice qué días rige y con qué horario. Las franjas
 * quedan fijas con la primera llamada del estudio (la base lo hace cumplir); la pantalla lo avisa
 * mientras todavía se pueden cambiar (R67.5).
 */
import { escapar as esc } from './formato.js';

/** @type {readonly [string, string][]} */
export const TIPOS_DIA = [['semana', 'Lunes a viernes'], ['sabado', 'Sábado'], ['domingo', 'Domingo']];

/** R67.5: el aviso antes de la primera llamada. */
export const AVISO_ANTES = 'Las franjas quedan fijas en cuanto se disque la primera llamada del estudio: después no se pueden cambiar, '
  + 'porque los reportes se calculan con ellas. Revisalas ahora.';

/** Cómo se cuentan, para quien las arma. */
export const AYUDA_FRANJAS = 'Cada tipo de día tiene sus franjas. Un día sin franjas no se llama: el reintento lo saltea. '
  + 'El tope de intentos por franja y la tasa de contacto del discador se cuentan por nombre: si la tarde del domingo '
  + 'rinde distinto que la de semana, ponele otro nombre («tarde domingo»).';

/** R67.4: el aviso cuando ya no se pueden cambiar. @param {string} desde la primera llamada, ya escrita */
export function avisoFijas(desde) {
  return `Las franjas quedaron fijas con la primera llamada (${desde}). No se pueden cambiar: los reportes del estudio se calculan con ellas.`;
}

/** «09:00:00» → «09:00». @param {unknown} t */
const hhmm = (t) => String(t ?? '').slice(0, 5);

/** @param {{nombre: string, desde: string, hasta: string}} f @param {string} tipo @param {boolean} editable */
export function filaFranja(f, tipo, editable) {
  const dis = editable ? '' : 'disabled';
  return `<div class="row mb" data-franja data-tipo-dia="${esc(tipo)}"><input type="text" data-k="nombre" value="${esc(f.nombre)}" placeholder="nombre" style="width:160px" ${dis} />
    <input type="time" data-k="desde" value="${esc(hhmm(f.desde))}" style="width:130px" ${dis} />
    <input type="time" data-k="hasta" value="${esc(hhmm(f.hasta))}" style="width:130px" ${dis} />
    ${editable ? '<button class="btn btn-ghost btn-sm" data-quitar-franja title="Quitar esta franja">✕</button>' : ''}</div>`;
}

/**
 * La tarjeta entera: el aviso (antes o después de la primera llamada), la ayuda y un bloque por tipo de día.
 * @param {{franjas: {tipo_dia?: string, nombre: string, desde: string, hasta: string}[], franjas_fijas_desde?: string | null}} e
 * @param {boolean} admin @param {(t: string) => string} [fechaHora]
 */
export function htmlFranjas(e, admin, fechaHora = (t) => t) {
  const fijas = !!e.franjas_fijas_desde;
  const editable = admin && !fijas;
  const aviso = fijas
    ? `<div class="alert alert-info mb">${esc(avisoFijas(fechaHora(/** @type {string} */ (e.franjas_fijas_desde))))}</div>`
    : `<div class="alert alert-warn mb">${esc(AVISO_ANTES)}</div>`;
  const bloques = TIPOS_DIA.map(([tipo, titulo]) => {
    const fs = e.franjas.filter((f) => (f.tipo_dia ?? 'semana') === tipo);
    return `<div class="mb" data-bloque-dia="${tipo}"><div class="row" style="justify-content:space-between"><b>${esc(titulo)}</b>
      ${editable ? `<button class="btn btn-outline btn-sm" data-franja-mas="${tipo}">Agregar</button>` : ''}</div>
      <div data-franjas-de="${tipo}">${fs.map((f) => filaFranja(f, tipo, editable)).join('') || '<div class="small muted mb" data-sin-franjas>Sin franjas: ese día no se llama.</div>'}</div></div>`;
  }).join('');
  return `${aviso}<div class="field-hint mb">${esc(AYUDA_FRANJAS)}</div>${bloques}`;
}

/**
 * Lo que se manda al guardar: las filas completas, cada una con su tipo de día.
 * @param {{tipo_dia: string, nombre: string, desde: string, hasta: string}[]} filas
 */
export function franjasParaGuardar(filas) {
  return filas.map((f) => ({ tipo_dia: f.tipo_dia, nombre: f.nombre.trim(), desde: f.desde, hasta: f.hasta }))
    .filter((f) => f.nombre && f.desde && f.hasta);
}
