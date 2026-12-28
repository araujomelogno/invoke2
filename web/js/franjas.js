// @ts-check
/**
 * C67 (specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md): franjas por
 * tipo de día, en Parámetros. Sin DOM, para probarlo con node --test.
 *
 * Una franja se identifica por su nombre: el tope de intentos por franja y la tasa de contacto del
 * discador cuentan por nombre. El tipo de día dice qué días rige y con qué horario.
 *
 * C100 (specs/INVOKE 2 — C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md): las
 * franjas se cambian con el estudio en campo (R100.5: cada llamada guarda la franja en que se hizo) y
 * el estudio tiene un interruptor «Control de franjas» (R100.8).
 */
import { escapar as esc } from './formato.js';

/** @type {readonly [string, string][]} */
export const TIPOS_DIA = [['semana', 'Lunes a viernes'], ['sabado', 'Sábado'], ['domingo', 'Domingo']];

/** R100.5: las franjas se cambian con el estudio en campo. */
export const AVISO_EN_CAMPO = 'Las franjas se pueden cambiar con el estudio en campo: cada llamada ya hecha conserva en los reportes '
  + 'la franja en que se hizo, y los intentos por franja de cada caso se vuelven a contar por la hora de cada llamada con las franjas nuevas.';

/** R100.8: la leyenda del interruptor, literal de la especificación. */
export const LEYENDA_CONTROL_FRANJAS = 'Apagado: los reintentos solo respetan la espera; las franjas se usan para reportes y para el cierre del día.';

/** R100.8: sin franjas no hay control. */
export const NOTA_SIN_FRANJAS = 'Este estudio no tiene franjas: sin franjas no hay control, y el interruptor no cambia nada.';

/** Cómo se cuentan, para quien las arma. */
export const AYUDA_FRANJAS = 'Cada tipo de día tiene sus franjas. Con el control de franjas prendido, un día sin franjas '
  + 'no se llama: el reintento lo saltea (apagado, el reintento solo respeta la espera). '
  + 'El tope de intentos por franja y la tasa de contacto del discador se cuentan por nombre: si la tarde del domingo '
  + 'rinde distinto que la de semana, ponele otro nombre («tarde domingo»). Renombrar una franja no deja intentos sueltos: '
  + 'se vuelven a contar por la hora de cada llamada.';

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
 * R100.8: el interruptor «Control de franjas», junto a las franjas, con su leyenda. Solo lo cambia un administrador.
 * @param {{franjas: unknown[], control_franjas?: boolean}} e @param {boolean} admin
 */
export function htmlControlFranjas(e, admin) {
  const prendido = e.control_franjas !== false;
  const sinFranjas = e.franjas.length ? '' : `<div class="small muted mb" data-control-sin-franjas>${esc(NOTA_SIN_FRANJAS)}</div>`;
  return `<label class="check-inline mb"><input type="checkbox" id="p-control_franjas" ${prendido ? 'checked' : ''} ${admin ? '' : 'disabled'} /> Control de franjas</label>
    <div class="field-hint mb" data-leyenda-control>${esc(LEYENDA_CONTROL_FRANJAS)}</div>${sinFranjas}`;
}

/**
 * La tarjeta entera: el aviso de que se cambian en campo, la ayuda y un bloque por tipo de día.
 * @param {{franjas: {tipo_dia?: string, nombre: string, desde: string, hasta: string}[]}} e
 * @param {boolean} admin
 */
export function htmlFranjas(e, admin) {
  const editable = admin;
  const aviso = `<div class="alert alert-info mb">${esc(AVISO_EN_CAMPO)}</div>`;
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
