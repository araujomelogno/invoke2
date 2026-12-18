// @ts-check
/**
 * C64 (specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md): qué tipos
 * de número disca un estudio, en Parámetros. Sin DOM, para probarlo con node --test.
 *
 * El catálogo de tipos es de Telefonía y común a todos los estudios; acá se marca cuáles disca este.
 * Habilitar un internacional pide confirmación con la advertencia de costo, que no inventa una cifra.
 */
import { escapar as esc } from './formato.js';

/** @typedef {{clave: string, nombre: string, ejemplo: string, en_palabras: string, carga_en_guia: boolean, pacer: boolean, internacional: boolean, predeterminado: boolean, habilitado: boolean, habilitado_por?: string, habilitado_en?: string}} TipoEstudio */
/** @typedef {{tipo: string, tipo_nombre?: string, accion: 'habilita' | 'deshabilita', en: string, autor_nombre: string}} CambioTipo */

/** El texto de la tarjeta, arriba de la lista. */
export const AYUDA_TIPOS = 'El estudio solo disca números de los tipos marcados: los demás se rechazan al cargar la guía y al '
  + 'marcar a mano, con el motivo. Los números de emergencia no se discan nunca, aunque su tipo esté marcado.';

/**
 * La tarjeta: una casilla por tipo y, debajo, el historial de quién cambió qué.
 * @param {{tipos: TipoEstudio[], historial: CambioTipo[]}} d @param {boolean} admin
 * @param {(t: string) => string} [fechaHora] cómo se escribe un instante (comun.js lo hace en la zona de la sala)
 */
export function htmlTiposEstudio(d, admin, fechaHora = (t) => t) {
  const filas = d.tipos.map((t) => `<label class="check-inline mb" style="display:flex;gap:8px;align-items:flex-start">
      <input type="checkbox" data-tipo-estudio="${esc(t.clave)}" ${t.habilitado ? 'checked' : ''} ${admin ? '' : 'disabled'} />
      <span><b>${esc(t.nombre)}</b>${t.internacional ? ' <span class="badge badge-warn">internacional</span>' : ''}
        <br><span class="small muted">${esc(t.en_palabras)} · ej. ${esc(t.ejemplo)}${t.carga_en_guia ? '' : ' · solo a mano, no en la guía'}${t.pacer ? '' : ' · el discador automático no lo disca'}</span></span></label>`).join('');
  const hist = d.historial.length
    ? `<div class="small muted mt"><b>Cambios</b><br>${d.historial.slice(0, 10).map((h) => `${esc(fechaHora(h.en))} · ${esc(h.autor_nombre)} ${h.accion === 'habilita' ? 'habilitó' : 'deshabilitó'} ${esc(h.tipo_nombre || h.tipo)}`).join('<br>')}</div>`
    : '';
  return `<div class="field-hint mb">${esc(AYUDA_TIPOS)}</div>${filas}${admin ? '<button class="btn btn-outline btn-sm mt" id="guardar-tipos">Guardar tipos de número</button>' : ''}${hist}`;
}

/**
 * Los internacionales que se están por habilitar (estaban apagados y quedan marcados): para ellos
 * va la advertencia antes de guardar.
 * @param {TipoEstudio[]} tipos @param {string[]} marcados
 */
export function internacionalesNuevos(tipos, marcados) {
  return tipos.filter((t) => t.internacional && !t.habilitado && marcados.includes(t.clave));
}

/**
 * El cuerpo de la confirmación (R64, costo): el aviso general y los destinos que se habilitan.
 * @param {TipoEstudio[]} nuevos @param {string} aviso
 */
export function textoAvisoInternacional(nuevos, aviso) {
  const nombres = nuevos.map((t) => t.nombre);
  const cuales = nombres.length === 1 ? `el tipo «${nombres[0]}»` : `los tipos ${nombres.map((n) => `«${n}»`).join(', ')}`;
  return `Vas a habilitar ${cuales} en este estudio. ${aviso}`;
}
