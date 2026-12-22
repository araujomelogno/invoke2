// @ts-check
/**
 * C80: la pantalla de disposiciones. La usan administración (edita y publica) y supervisión e
 * investigación (miran, R80.7). Nunca edita una versión publicada: clona la vigente en un borrador,
 * el borrador se edita y se publica como versión nueva (R80.1, R80.8).
 */
import { $, $$, api, encabezado, esc, fechaHora, modal, toast } from './comun.js';
import { AVISO_SIMBOLO, SIMBOLOS, cambios, porQueObligatoria, textoVersion } from './diccionario-reglas.js';

/**
 * @param {HTMLElement} main
 * @param {{puedeEditar: boolean}} o
 */
export async function montarDiccionario(main, o) {
  const d = await api('GET', '/api/diccionario');
  /** @type {any} */
  const S = { d, ver: d.borrador && o.puedeEditar ? 'borrador' : d.vigente?.version };
  const pintar = async () => {
    const b = S.d.borrador;
    const verBorrador = S.ver === 'borrador' && b;
    const version = verBorrador ? null : (S.ver === S.d.vigente.version ? S.d.vigente : await api('GET', `/api/diccionario/versiones/${S.ver}`));
    main.innerHTML = encabezado('Disposiciones', 'diccionario', o.puedeEditar
      ? 'Una versión publicada no se edita: se clona la vigente, se edita el borrador y se publica como versión nueva. Los estudios en curso se quedan con la suya.'
      : 'Lo que usa cada versión del diccionario. Solo la administración publica versiones nuevas.') +
      `<div class="row" style="margin-bottom:12px;flex-wrap:wrap" id="dicc-versiones">
        ${b ? `<button class="btn btn-sm ${verBorrador ? 'btn-orange' : 'btn-outline'}" data-ver="borrador">Borrador (desde la ${b.basada_en})</button>` : ''}
        ${S.d.versiones.map((/** @type {any} */ v) => `<button class="btn btn-sm ${S.ver === v.version ? 'btn-orange' : 'btn-outline'}" data-ver="${v.version}"
          title="${esc(textoVersion(v))}">Versión ${v.version}${v.vigente ? ' · vigente' : ''}</button>`).join('')}</div>
      <div id="dicc-cuerpo"></div>`;
    $$('[data-ver]', main).forEach((x) => { x.onclick = () => { S.ver = x.dataset.ver === 'borrador' ? 'borrador' : Number(x.dataset.ver); pintar(); }; });
    const cuerpo = /** @type {HTMLElement} */ ($('#dicc-cuerpo', main));
    if (verBorrador) pintarBorrador(cuerpo, b); else pintarVersion(cuerpo, version);
  };

  /** @param {HTMLElement} caja @param {any} v */
  const pintarVersion = (caja, v) => {
    caja.innerHTML = `<div class="card"><div class="card-header"><span class="card-header-title">${esc(textoVersion(v))}</span>
        ${o.puedeEditar && !S.d.borrador ? '<button class="btn btn-orange btn-sm" id="dicc-clonar">Clonar para editar</button>' : ''}</div>
      <div class="card-body"><p class="small muted" style="margin-top:0">Publicada por ${esc(v.publicada_por)} el ${fechaHora(v.publicada_en)}${v.motivo ? ` · ${esc(v.motivo)}` : ''}.
        ${o.puedeEditar ? 'Una versión publicada no se edita: para cambiarla, se clona.' : ''}</p></div></div>
      ${tabla('telefono', 'Disposiciones de teléfono', v.telefono, null)}
      ${tabla('encuesta', 'Disposiciones de encuesta', v.encuesta, null)}`;
    const cl = $('#dicc-clonar', caja);
    if (cl) {
      cl.onclick = async () => {
        try { S.d.borrador = await api('POST', '/api/diccionario/borrador', { version: v.version }); S.ver = 'borrador'; pintar(); }
        catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
      };
    }
  };

  /**
   * @param {string} t @param {string} titulo @param {any[]} filas
   * @param {Record<string, any>|null} base las filas de la versión de origen, si es el borrador
   */
  const tabla = (t, titulo, filas, base) => {
    const editable = !!base && o.puedeEditar;
    const comp = (/** @type {any} */ f) => editable
      ? `<select class="fselect" data-campo="comportamiento" data-t="${t}" data-c="${f.codigo}" ${f.es_estado_interno ? 'disabled' : ''}>
          ${S.d.comportamientos.map((/** @type {any} */ c) => `<option value="${c.codigo}" ${c.codigo === f.comportamiento ? 'selected' : ''}>${c.codigo} · ${esc(c.nombre)}</option>`).join('')}</select>`
      : `${f.comportamiento} · ${esc(S.d.comportamientos.find((/** @type {any} */ c) => c.codigo === f.comportamiento)?.nombre || '')}`;
    const simb = (/** @type {any} */ f) => editable
      ? `<select class="fselect" data-campo="simbolo" data-t="${t}" data-c="${f.codigo}">${SIMBOLOS[/** @type {'telefono'|'encuesta'} */ (t)].map((s) =>
        `<option value="${s}" ${(f.simbolo || '') === s ? 'selected' : ''}>${s || '—'}</option>`).join('')}</select>`
      : esc(f.simbolo || '—');
    return `<div class="card mt"><div class="card-header"><span class="card-header-title">${esc(titulo)}</span></div>
      <div class="card-body tight"><div class="table-wrap"><table><thead><tr><th>Código</th><th>Etiqueta</th><th>Comportamiento</th><th>Símbolo</th>
        ${t === 'encuesta' ? '<th>Encuestador</th>' : ''}${editable ? '<th>En la versión</th>' : ''}</tr></thead><tbody>
      ${filas.map((f) => {
        const por = porQueObligatoria(S.d.obligatorias, t, f.codigo);
        const cam = cambios(f, base?.[f.codigo]);
        return `<tr class="${f.incluida === false ? 'td-muted' : ''}"><td class="td-strong">${f.codigo}${f.extendido ? ' <span class="badge badge-warn">extendido</span>' : ''}
          ${f.es_estado_interno ? ' <span class="badge badge-off">interno</span>' : ''}${cam.length ? ' <span class="badge badge-warn" title="Cambió en el borrador">✎</span>' : ''}</td>
        <td>${editable && !f.es_estado_interno ? `<input class="finput" data-campo="etiqueta" data-t="${t}" data-c="${f.codigo}" value="${esc(f.etiqueta)}" />` : esc(f.etiqueta)}</td>
        <td>${comp(f)}</td><td>${simb(f)}</td>
        ${t === 'encuesta' ? `<td>${editable && !f.es_estado_interno ? `<input type="checkbox" data-campo="visible_encuestador" data-t="${t}" data-c="${f.codigo}" ${f.visible_encuestador ? 'checked' : ''} />` : (f.visible_encuestador ? 'sí' : 'no')}</td>` : ''}
        ${editable ? `<td>${por ? `<span class="small muted" title="${esc(por)}">obligatoria</span>`
          : `<label class="row" style="gap:6px"><input type="checkbox" data-campo="incluida" data-t="${t}" data-c="${f.codigo}" ${f.incluida !== false ? 'checked' : ''} /> ${f.incluida !== false ? 'queda' : 'sale'}</label>`}</td>` : ''}</tr>`;
      }).join('')}</tbody></table></div></div></div>`;
  };

  /** @param {HTMLElement} caja @param {any} b */
  const pintarBorrador = async (caja, b) => {
    const base = await api('GET', `/api/diccionario/versiones/${b.basada_en}`);
    const indice = (/** @type {any[]} */ xs) => Object.fromEntries(xs.map((x) => [x.codigo, x]));
    caja.innerHTML = `<div class="card"><div class="card-header"><span class="card-header-title">Borrador de la versión ${S.d.versiones[0].version + 1}</span>
        ${o.puedeEditar ? `<div class="row"><button class="btn btn-outline btn-sm" id="dicc-descartar">Descartar</button>
          <button class="btn btn-orange btn-sm" id="dicc-publicar" ${b.problemas.length ? 'disabled' : ''}>Publicar</button></div>` : ''}</div>
      <div class="card-body"><p class="small muted" style="margin-top:0">Parte de la versión ${b.basada_en}. Lo empezó ${esc(b.creado_por_nombre)} el ${fechaHora(b.creado_en)};
        último cambio de ${esc(b.actualizado_por_nombre)}, ${fechaHora(b.actualizado_en)}. Los cambios se guardan solos.</p>
        ${b.problemas.length ? `<div class="alert alert-error" id="dicc-problemas"><b>No se puede publicar todavía:</b><ul>${b.problemas.map((/** @type {string} */ x) => `<li>${esc(x)}</li>`).join('')}</ul></div>` : ''}
        ${b.avisos.length ? `<div class="alert alert-warn" id="dicc-avisos"><ul>${b.avisos.map((/** @type {string} */ x) => `<li>${esc(x)}</li>`).join('')}</ul></div>` : ''}
        <p class="small muted">${esc(AVISO_SIMBOLO)}</p></div></div>
      ${tabla('telefono', 'Disposiciones de teléfono', b.telefono, indice(base.telefono))}
      ${tabla('encuesta', 'Disposiciones de encuesta', b.encuesta, indice(base.encuesta))}`;
    if (!o.puedeEditar) return;
    $$('[data-campo]', caja).forEach((x) => {
      const el = /** @type {HTMLInputElement} */ (x);
      el.onchange = async () => {
        const campo = el.dataset.campo || '';
        const valor = el.type === 'checkbox' ? el.checked : campo === 'comportamiento' ? Number(el.value) : el.value;
        try {
          S.d.borrador = await api('PATCH', '/api/diccionario/borrador', { tabla: el.dataset.t, codigo: Number(el.dataset.c), revision: S.d.borrador.revision, cambios: { [campo]: valor } });
          pintar();
        } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
      };
    });
    /** @type {HTMLElement} */ ($('#dicc-descartar', caja)).onclick = async () => {
      const ok = await modal({ titulo: 'Descartar el borrador', cuerpo: '<p>Se pierden los cambios del borrador. Las versiones publicadas no cambian.</p>',
        pie: '<button class="btn btn-orange" data-ok>Descartar</button>' }, (k, cerrar) => { /** @type {HTMLElement} */ ($('[data-ok]', k)).onclick = () => cerrar(true); });
      if (!ok) return;
      try { await api('DELETE', '/api/diccionario/borrador'); S.d = await api('GET', '/api/diccionario'); S.ver = S.d.vigente.version; pintar(); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
    /** @type {HTMLElement} */ ($('#dicc-publicar', caja)).onclick = async () => {
      const motivo = await modal({ titulo: `Publicar la versión ${S.d.versiones[0].version + 1}`, cuerpo: `<p>Los estudios nuevos la toman desde ahora. Los que ya existen se quedan con la suya y sus reportes no cambian.
          Una vez publicada no se edita.</p>${b.avisos.length ? `<div class="alert alert-warn">${b.avisos.map((/** @type {string} */ x) => esc(x)).join('<br>')}</div>` : ''}
          <div class="form-group"><label>Qué cambia (queda en la versión)</label><input class="finput" id="dicc-motivo" maxlength="200" /></div>`,
        pie: '<button class="btn btn-orange" data-ok>Publicar</button>' }, (k, cerrar) => {
        /** @type {HTMLElement} */ ($('[data-ok]', k)).onclick = () => cerrar(/** @type {HTMLInputElement} */ ($('#dicc-motivo', k)).value.trim());
      });
      if (!motivo) return;
      try {
        const r = await api('POST', '/api/diccionario/borrador/publicar', { motivo });
        toast(`Versión ${r.version} publicada.`, 'ok');
        S.d = await api('GET', '/api/diccionario');
        S.ver = r.version;
        pintar();
      } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  };

  await pintar();
}
