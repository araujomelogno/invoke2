// @ts-check
/**
 * C64 (specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md): qué tipos
 * de número disca un estudio, en Parámetros. Sin DOM, para probarlo con node --test.
 *
 * El catálogo de tipos es de Telefonía y común a todos los estudios; acá se marca cuáles disca este.
 * Trae un destino del exterior por código de país (más de doscientos): no se listan todos, se agrega
 * el que se busca. Habilitar uno pide confirmación con la advertencia de costo, que no inventa una cifra.
 */
import { escapar as esc } from './formato.js';

/** @typedef {{clave: string, nombre: string, ejemplo: string, en_palabras: string, carga_en_guia: boolean, pacer: boolean, internacional: boolean, predeterminado: boolean, habilitado: boolean, habilitado_por?: string, habilitado_en?: string}} TipoEstudio */
/** @typedef {{tipo: string, tipo_nombre?: string, accion: 'habilita' | 'deshabilita', en: string, autor_nombre: string}} CambioTipo */

/** El texto de la tarjeta, arriba de la lista. */
export const AYUDA_TIPOS = 'El estudio solo disca números de los tipos marcados: los demás se rechazan al cargar la guía y al '
  + 'marcar a mano, con el motivo. Los números de emergencia no se discan nunca, aunque su tipo esté marcado.';

/** El texto de los destinos del exterior: el catálogo trae uno por código de país. */
export const AYUDA_EXTERIOR = 'Cualquier país, por su código. Un estudio no disca al exterior hasta que se agrega el país y se guarda.';

/** @param {string} x */
const plano = (x) => x.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

/**
 * Si un texto contiene lo buscado, sin mirar mayúsculas ni tildes: «peru» encuentra «Perú (+51)» y
 * «+51» también. Vacío encuentra todo.
 * @param {string} texto @param {string} consulta
 */
export function coincideBusqueda(texto, consulta) {
  return plano(texto).includes(plano(consulta));
}

/**
 * El destino del exterior que nombra lo escrito en el buscador: el nombre tal como lo lista (lo que
 * deja el desplegable del navegador), el código con o sin +, o un pedazo del nombre que sea de uno
 * solo. Si no hay uno solo, ninguno.
 * @param {TipoEstudio[]} tipos @param {string} texto
 * @returns {TipoEstudio | null}
 */
export function destinoPorTexto(tipos, texto) {
  const q = plano(texto);
  if (!q) return null;
  const ext = tipos.filter((t) => t.internacional);
  const exacto = ext.find((t) => plano(t.nombre) === q);
  if (exacto) return exacto;
  const codigo = q.match(/^\+?\s*(\d{1,3})$/);
  if (codigo) return ext.find((t) => t.nombre.endsWith(`(+${codigo[1]})`)) || null;
  const parciales = ext.filter((t) => plano(t.nombre).includes(q));
  return parciales.length === 1 ? parciales[0] : null;
}

/**
 * Una fila de la tarjeta: la casilla, el nombre y la forma del número.
 * @param {TipoEstudio} t @param {boolean} marcado @param {boolean} admin
 */
function fila(t, marcado, admin) {
  return `<label class="check-inline mb" style="display:flex;gap:8px;align-items:flex-start">
      <input type="checkbox" data-tipo-estudio="${esc(t.clave)}" ${marcado ? 'checked' : ''} ${admin ? '' : 'disabled'} />
      <span><b>${esc(t.nombre)}</b>${t.internacional ? ' <span class="badge badge-warn">internacional</span>' : ''}
        <br><span class="small muted">${esc(t.en_palabras)} · ej. ${esc(t.ejemplo)}${t.carga_en_guia ? '' : ' · solo a mano, no en la guía'}${t.pacer ? '' : ' · el discador automático no lo disca'}</span></span></label>`;
}

/**
 * La tarjeta: una casilla por tipo nacional; del exterior, los que el estudio disca y los que se
 * agregaron sin guardar, y un buscador para agregar otro; debajo, el historial de quién cambió qué.
 * @param {{tipos: TipoEstudio[], historial: CambioTipo[]}} d @param {boolean} admin
 * @param {(t: string) => string} [fechaHora] cómo se escribe un instante (comun.js lo hace en la zona de la sala)
 * @param {{marcados?: string[], agregados?: string[]}} [borrador] lo que se marcó y se agregó sin guardar
 */
export function htmlTiposEstudio(d, admin, fechaHora = (t) => t, borrador = {}) {
  const agregados = borrador.agregados || [];
  const marcado = (/** @type {TipoEstudio} */ t) => (borrador.marcados ? borrador.marcados.includes(t.clave) : t.habilitado);
  const nacionales = d.tipos.filter((t) => !t.internacional);
  const exterior = d.tipos.filter((t) => t.internacional && (t.habilitado || agregados.includes(t.clave)));
  const resto = d.tipos.filter((t) => t.internacional && !exterior.includes(t));
  const buscador = admin && resto.length
    ? `<div class="row mt" style="gap:8px;flex-wrap:wrap"><input type="text" id="agregar-destino" list="destinos-exterior" autocomplete="off"
        placeholder="Agregar un país: nombre o +código" style="flex:1;min-width:220px" />
      <datalist id="destinos-exterior">${resto.map((t) => `<option value="${esc(t.nombre)}"></option>`).join('')}</datalist>
      <button class="btn btn-outline btn-sm" id="agregar-destino-btn">Agregar</button></div>`
    : '';
  const hist = d.historial.length
    ? `<div class="small muted mt"><b>Cambios</b><br>${d.historial.slice(0, 10).map((h) => `${esc(fechaHora(h.en))} · ${esc(h.autor_nombre)} ${h.accion === 'habilita' ? 'habilitó' : 'deshabilitó'} ${esc(h.tipo_nombre || h.tipo)}`).join('<br>')}</div>`
    : '';
  return `<div class="field-hint mb">${esc(AYUDA_TIPOS)}</div>${nacionales.map((t) => fila(t, marcado(t), admin)).join('')}
    <div class="mt"><b>Destinos del exterior</b><div class="field-hint mb">${esc(AYUDA_EXTERIOR)}</div>
    ${exterior.length ? exterior.map((t) => fila(t, marcado(t), admin)).join('') : '<div class="small muted mb">Este estudio no disca al exterior.</div>'}
    ${buscador}</div>${admin ? '<button class="btn btn-outline btn-sm mt" id="guardar-tipos">Guardar tipos de número</button>' : ''}${hist}`;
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
