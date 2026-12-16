// @ts-check
/**
 * C54: «Mis números» en el puesto. Lo del propio encuestador: el servidor toma el participante de
 * la sesión (R54.5). Abrirla no cambia el estado del puesto para el discador: es una ventana encima.
 */
import { $, $$, api, descargar, esc, modal, toast } from './comun.js';
import { hoyEn, htmlNumeros, problemaRango, rangoAtajo } from './mis-numeros-reglas.js';

export { porQueApagado } from './mis-numeros-reglas.js';

/**
 * La ventana. `estudios` es la lista del puesto (para el selector «Todos los estudios / uno»).
 * @param {{zona?: string, estudios?: {id: number, nombre: string}[]}} o
 */
export async function abrirMisNumeros(o) {
  const hoy = hoyEn(new Date(), o.zona);
  let r = rangoAtajo('hoy', hoy);
  const atajos = [['hoy', 'Hoy'], ['ayer', 'Ayer'], ['semana', 'Últimos 7 días'], ['mes', 'Este mes']];
  const cuerpo = `<div class="row mb" id="mn-atajos">${atajos.map(([k, t]) => `<button class="btn btn-ghost btn-sm" data-atajo="${k}">${t}</button>`).join('')}</div>
    <div class="row mb"><label class="small">Desde <input type="date" id="mn-desde" value="${r.desde}" max="${hoy}"></label>
      <label class="small">Hasta <input type="date" id="mn-hasta" value="${r.hasta}" max="${hoy}"></label>
      <select class="fselect" id="mn-estudio"><option value="">Todos los estudios</option>
        ${(o.estudios || []).map((e) => `<option value="${e.id}">${esc(e.nombre)}</option>`).join('')}</select>
      <button class="btn btn-outline btn-sm" id="mn-ver">Ver</button>
      <button class="btn btn-ghost btn-sm" id="mn-excel">Excel</button></div>
    <div id="mn-cuerpo"><div class="spinner"></div></div>`;
  const consulta = () => {
    const q = new URLSearchParams({ desde: r.desde, hasta: r.hasta });
    const est = /** @type {HTMLSelectElement} */ ($('#mn-estudio')).value;
    if (est) q.set('estudio', est);
    return q;
  };
  const ver = async () => {
    r = { desde: /** @type {HTMLInputElement} */ ($('#mn-desde')).value, hasta: /** @type {HTMLInputElement} */ ($('#mn-hasta')).value };
    const mal = problemaRango(r.desde, r.hasta);
    if (mal) { $('#mn-cuerpo').innerHTML = `<div class="alert alert-warn">${esc(mal)}</div>`; return; }
    $('#mn-cuerpo').innerHTML = '<div class="spinner"></div>';
    try {
      $('#mn-cuerpo').innerHTML = htmlNumeros(await api('GET', `/api/estacion/mis-numeros?${consulta()}`));
    } catch (e) {
      $('#mn-cuerpo').innerHTML = `<div class="alert alert-error">${esc(String(/** @type {any} */ (e).message || e))}</div>`;
    }
  };
  await modal({ titulo: 'Mis números', cuerpo, ancho: 760 }, (caja) => {
    $$('[data-atajo]', caja).forEach((b) => { b.onclick = () => {
      r = rangoAtajo(/** @type {any} */ (b.dataset.atajo), hoy);
      /** @type {HTMLInputElement} */ ($('#mn-desde')).value = r.desde;
      /** @type {HTMLInputElement} */ ($('#mn-hasta')).value = r.hasta;
      ver();
    }; });
    $('#mn-ver').onclick = ver;
    $('#mn-estudio').onchange = ver;
    $('#mn-excel').onclick = () => {
      const q = consulta(); q.set('formato', 'xlsx');
      descargar(`/api/estacion/mis-numeros?${q}`, `mis-numeros-${r.desde}_${r.hasta}.xlsx`).catch((e) => toast(String(e.message || e), 'err'));
    };
    ver();
  });
}
