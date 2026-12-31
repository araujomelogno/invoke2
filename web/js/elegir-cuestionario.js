// @ts-check
/**
 * C106: los diálogos de un cuestionario en varios estudios, compartidos por el editor y la pantalla del estudio:
 * elegir un cuestionario de una lista con buscador, elegir un estudio, confirmar el cambio de cuestionario de un estudio
 * con su aviso (R106.2) y confirmar una publicación con su aviso (R106.3). Los textos salen de cuestionarios-reglas.js;
 * la regla y el hecho, de la base (invoke.usar_cuestionario, invoke.publicar_cuestionario).
 */
import { $, api, esc, modal, toast } from './comun.js';
import { nombreCuestionario, textoAvisoCambio, textoAvisoPublicar } from './cuestionarios-reglas.js';

/** @typedef {{ id: number, codigo: string, nombre?: string, estado?: string }} Estudio */

/**
 * Un buscador que pide al servidor mientras se escribe y pinta los resultados.
 * @param {HTMLElement} caja @param {(q: string) => Promise<string>} pintar
 */
function buscadorEn(caja, pintar) {
  const campo = /** @type {HTMLInputElement} */ ($('input[type=search]', caja));
  const lista = $('.cq-lista', caja);
  let reloj = 0;
  const buscar = async () => {
    const q = campo.value.trim();
    const html = await pintar(q).catch((/** @type {any} */ e) => `<div class="small muted">${esc(e.message)}</div>`);
    if (campo.value.trim() === q) lista.innerHTML = html;
  };
  campo.oninput = () => { clearTimeout(reloj); reloj = window.setTimeout(buscar, 200); };
  buscar();
  campo.focus();
}

/**
 * R106.2: un cuestionario de la lista con buscador (por su nombre o por los estudios que lo usan).
 * @param {{ titulo?: string, actual?: number|null }} [o]
 * @returns {Promise<{ id: number, nombre: string } | null>}
 */
export function buscarCuestionario(o = {}) {
  /** @type {Map<number, any>} */
  const vistos = new Map();
  return modal({
    titulo: o.titulo ?? 'Elegir el cuestionario', ancho: 640,
    cuerpo: `<input type="search" class="finput" id="cq-buscar" autocomplete="off" placeholder="Buscar por nombre del cuestionario o por estudio">
      <div class="cq-lista mt" id="cq-lista" style="max-height:340px;overflow:auto"></div>`,
  }, (caja, cerrar) => {
    buscadorEn(caja, async (q) => {
      const r = await api('GET', `/api/cuestionarios-base?${new URLSearchParams({ q })}`);
      for (const c of r.cuestionarios) vistos.set(c.id, c);
      if (!r.cuestionarios.length) return '<div class="small muted">Ningún cuestionario con ese nombre ni usado por un estudio así.</div>';
      return r.cuestionarios.map((/** @type {any} */ c) => `<button type="button" class="ed-res cq-opcion" data-base="${c.id}" ${c.id === o.actual ? 'disabled' : ''}>
          <b>${esc(c.nombre)}</b> <span class="small muted">${c.vigente ? `v${c.vigente.version}` : 'sin versión publicada'}</span>
          <span class="small muted">· ${c.usado_en.length ? `Usado en: ${esc(c.usado_en.map((/** @type {any} */ e) => e.codigo).join(', '))}` : 'sin estudios'}</span>
          ${c.id === o.actual ? '<span class="badge badge-user">el actual</span>' : ''}</button>`).join('') +
        (r.hay_mas ? '<div class="small muted">Hay más: escribí un poco más para acotar.</div>' : '');
    });
    caja.addEventListener('click', (e) => {
      const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('[data-base]'));
      if (b && !(/** @type {HTMLButtonElement} */ (b)).disabled) cerrar(vistos.get(Number(b.dataset.base)));
    });
  });
}

/**
 * Un estudio, por código, nombre o cliente (para «Agregar estudio» desde el editor).
 * @param {{ titulo?: string, excluir?: number[] }} [o]
 * @returns {Promise<Estudio|null>}
 */
export function buscarEstudio(o = {}) {
  /** @type {Map<number, any>} */
  const vistos = new Map();
  const excluir = new Set(o.excluir ?? []);
  return modal({
    titulo: o.titulo ?? 'Agregar estudio', ancho: 560,
    cuerpo: `<input type="search" class="finput" id="cq-buscar-estudio" autocomplete="off" placeholder="Buscar estudio por código, nombre o cliente">
      <div class="cq-lista mt" style="max-height:340px;overflow:auto"></div>`,
  }, (caja, cerrar) => {
    buscadorEn(caja, async (q) => {
      const r = await api('GET', `/api/editor/estudios?${new URLSearchParams({ q })}`);
      /** @type {Map<number, any>} */
      const unicos = new Map();
      for (const e of [...r.recientes, ...r.estudios]) if (!excluir.has(e.id) && !unicos.has(e.id)) unicos.set(e.id, e);
      for (const [id, e] of unicos) vistos.set(id, e);
      const todos = [...unicos.values()];
      return todos.length ? todos.map((e) => `<button type="button" class="ed-res" data-estudio="${e.id}">${esc(e.codigo)} · ${esc(e.nombre)}
          ${e.estado !== 'activo' ? `<span class="badge badge-user">${esc(e.estado)}</span>` : '<span class="badge badge-ok">en campo</span>'}</button>`).join('')
        : '<div class="small muted">Ningún estudio con ese código, nombre o cliente.</div>';
    });
    caja.addEventListener('click', (e) => {
      const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('[data-estudio]'));
      if (b) cerrar(vistos.get(Number(b.dataset.estudio)));
    });
  });
}

/**
 * R106.2: el aviso y la confirmación del cambio de cuestionario de un estudio. Devuelve true si se cambió.
 * @param {Estudio} estudio @param {number|null} baseId null: dejarlo sin cuestionario (borrador o cerrado)
 * @returns {Promise<boolean>}
 */
export async function confirmarCambio(estudio, baseId) {
  /** @type {any} */
  let aviso = await api('GET', `/api/estudios/${estudio.id}/aviso-cuestionario?${new URLSearchParams({ cuestionario: baseId == null ? '' : String(baseId) })}`);
  for (;;) {
    const ok = await modal({
      titulo: baseId == null ? `Quitar el cuestionario de ${estudio.codigo}` : `Cambiar el cuestionario de ${estudio.codigo}`, ancho: 620,
      cuerpo: `<div class="alert alert-warn" id="cq-aviso">${textoAvisoCambio(aviso, estudio.codigo).map((l) => `<p>${esc(l)}</p>`).join('')}</div>`,
      pie: '<button class="btn btn-outline" id="cq-cancelar">Cancelar</button><button class="btn btn-dark" id="cq-confirmar">Confirmar el cambio</button>',
    }, (caja, cerrar) => {
      $('#cq-cancelar', caja).onclick = () => cerrar(false);
      $('#cq-confirmar', caja).onclick = () => cerrar(true);
    });
    if (!ok) return false;
    try {
      await api('POST', `/api/estudios/${estudio.id}/usar-cuestionario`, { cuestionario_id: baseId, huella: aviso.huella });
      toast(baseId == null ? `${estudio.codigo} quedó sin cuestionario.` : `${estudio.codigo} usa ahora ${nombreCuestionario(aviso.despues)}.`, 'ok');
      return true;
    } catch (/** @type {any} */ e) {
      if (e.detalle?.aviso) { aviso = e.detalle.aviso; toast(e.message, ''); continue; }   // cambió algo: se vuelve a mostrar
      toast(e.message, 'err');
      return false;
    }
  }
}

/**
 * Elegir de la lista y confirmar. Devuelve true si el estudio cambió de cuestionario.
 * @param {Estudio} estudio @param {number|null} [actual]
 */
export async function cambiarCuestionario(estudio, actual = null) {
  const b = await buscarCuestionario({ titulo: `El cuestionario de ${estudio.codigo}`, actual });
  return b ? confirmarCambio(estudio, b.id) : false;
}

/**
 * R106.3: publicar con el aviso: los estudios que lo usan, cuáles están en campo y sus cuotas sin variable. Hay que
 * confirmar. Devuelve la versión publicada, o null si no se confirmó. Un rechazo (422) se tira para quien llama.
 * @param {number} versionId
 */
export async function confirmarPublicar(versionId) {
  // Sin huella el servidor no publica: valida (un 422 sale de acá para quien llama) y responde 409 con el aviso.
  /** @type {any} */
  let aviso;
  try {
    await api('POST', `/api/cuestionarios/${versionId}/publicar`, {});
    aviso = await api('GET', `/api/cuestionarios/${versionId}/aviso-publicar`);
  } catch (/** @type {any} */ e) {
    if (e.estado === 409 && e.detalle?.aviso) aviso = e.detalle.aviso;
    else throw e;
  }
  for (;;) {
    const t = textoAvisoPublicar(aviso);
    const ok = await modal({
      titulo: 'Publicar', ancho: 620,
      cuerpo: `<p><b>${esc(t.titulo)}</b></p>${t.estudios.length ? `<ul id="cq-publicar-estudios">${t.estudios.map((e) => `<li>${esc(e)}</li>`).join('')}</ul>` : ''}
        ${t.lineas.length ? `<div class="alert alert-warn">${t.lineas.map((l) => `<p>${esc(l)}</p>`).join('')}</div>` : ''}`,
      pie: '<button class="btn btn-outline" id="cq-cancelar">Cancelar</button><button class="btn btn-orange" id="cq-confirmar">Publicar</button>',
    }, (caja, cerrar) => {
      $('#cq-cancelar', caja).onclick = () => cerrar(false);
      $('#cq-confirmar', caja).onclick = () => cerrar(true);
    });
    if (!ok) return null;
    try {
      return await api('POST', `/api/cuestionarios/${versionId}/publicar`, { huella: aviso.huella });
    } catch (/** @type {any} */ e) {
      if (e.estado === 409 && e.detalle?.aviso) { aviso = e.detalle.aviso; toast(e.message, ''); continue; }
      throw e;
    }
  }
}
