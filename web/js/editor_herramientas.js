// Las herramientas del editor que no son el formulario de un elemento: traer de otro estudio y la
// librería (C41), armar desde Word (C47), comparar y comentar (C45), simular (C40) y el documento (C39).
// Trabajan sobre el estado del editor a través de `Ctx`; todo cambio del documento pasa por
// `ctx.cambiar`, así que queda en el historial y se deshace como cualquier otro.
import { $, $$, ErrorApi, api, base64DeArchivo, descargar, esc, fechaHora, modal, toast } from './comun.js';
import {
  NOMBRE_ELEMENTO, comparar, encabezadoCambio, etiquetaEstudio, pedidoDocumento, propiedadesUsadas, textoDiferencias, traer, ubicarPantalla,
  ubicarPregunta, versionesParaAnexo, actualDe, cabeceraComentario,
} from './editor_modelo.js';
import { MAX_ENTREVISTAS, MIN_ENTREVISTAS, simular as correrSimulacion } from './simulador.js';
import {
  clavesGuia, cuadroDesdeGuardado, cuadroInicial, cuadroParaGuardar, desdeReal, htmlSelectorGuia, mismoCuadro, paraSimular, problemaCuadroGuardado,
  problemaPropiedad, reescalar,
} from './guia-simulada.js';
import {
  PALABRAS_POR_MINUTO, SEGUNDOS_POR_RESPUESTA, avisosFatiga, htmlAvisos, htmlDuracion, leerValores,
} from './duracion-simulada.js';

/**
 * @typedef {{
 *   S: any,
 *   cambiar: (def: any, sel?: any) => void,
 *   operandos: () => any,
 *   leerCond: (e: unknown) => string,
 *   recargar: (o?: {descartar?: boolean}) => Promise<void>,
 *   guardar: () => Promise<any>,
 *   pintar: () => void,
 *   elemento: () => ({tipo: 'bloque'|'pantalla'|'pregunta', id: string, definicion: any} | null),
 *   cuadroUsado: (c: import('./guia-simulada.js').CuadroGuardado | null) => void,
 * }} Ctx
 */

/** Baja el documento como JSON. @param {any} def @param {string} [sufijo] */
export function bajarJson(def, sufijo = '') {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(def, null, 2)], { type: 'application/json' }));
  a.download = `${def.id || 'cuestionario'}${sufijo}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

/** La definición de una versión, con caché (las publicadas no cambian). @param {Ctx} ctx @param {number} id */
async function definicionDe(ctx, id) {
  const S = ctx.S;
  if (S.publicadas.has(id)) return S.publicadas.get(id);
  const c = await api('GET', `/api/cuestionarios/${id}`);
  if (c.publicado_en) S.publicadas.set(id, c.definicion);
  return c.definicion;
}

/** Dónde caen las preguntas y pantallas que se insertan: junto a lo seleccionado. @param {Ctx} ctx */
function destinoActual(ctx) {
  const { S } = ctx;
  const s = S.sel;
  if (s?.tipo === 'pregunta') { const u = ubicarPregunta(S.def, s.pregunta); return { pantalla: u?.p.id, bloque: u?.b.id }; }
  if (s?.tipo === 'pantalla') { const u = ubicarPantalla(S.def, s.pantalla); return { pantalla: s.pantalla, bloque: u?.b.id }; }
  if (s?.tipo === 'bloque') return { bloque: s.bloque };
  return {};
}

/**
 * Inserta y cuenta lo que pasó: renombres (R35.4), referencias que quedaron rotas (R41.1) y propiedades
 * de guía que no están activas en el catálogo (R41.3).
 * @param {Ctx} ctx @param {{tipo: 'pregunta'|'pantalla'|'bloque', definicion: any}[]} elementos @param {{pantalla?: string, bloque?: string}} destino
 */
function insertar(ctx, elementos, destino) {
  const { S } = ctx;
  const r = traer(S.def, elementos, destino);
  const primero = elementos[0];
  const id = r.renombrados[primero.definicion.id] ?? primero.definicion.id;
  ctx.cambiar(r.def, primero.tipo === 'bloque' ? { tipo: 'bloque', bloque: id } : primero.tipo === 'pantalla' ? { tipo: 'pantalla', pantalla: id } : { tipo: 'pregunta', pregunta: id });
  const activas = new Set((S.catalogo ?? []).map((/** @type {any} */ p) => p.clave));
  const inactivas = propiedadesUsadas(elementos.map((e) => e.definicion)).filter((k) => !activas.has(k));
  const ren = Object.entries(r.renombrados);
  const partes = [];
  if (ren.length) partes.push(`<p><b>Renombrados</b> porque el id ya existía: ${ren.map(([a, b]) => `<span class="mono">${esc(a)}</span> → <span class="mono">${esc(b)}</span>`).join(', ')}. Sus referencias internas siguen a la copia.</p>`);
  if (r.rotas.length) partes.push(`<div class="alert alert-warn"><div><b>Referencias a lo que no se copió</b> (quedan rotas; se marcan al guardar): ${r.rotas.map((x) => `<span class="mono">${esc(x)}</span>`).join(', ')}</div></div>`);
  if (inactivas.length) partes.push(`<div class="alert alert-warn"><div><b>Propiedades de guía que no están activas en el catálogo</b> (C13): ${inactivas.map((x) => `<span class="mono">{guia.${esc(x)}}</span>`).join(', ')}</div></div>`);
  const n = elementos.length;
  if (partes.length) modal({ titulo: `Se insertó ${n} elemento${n > 1 ? 's' : ''}`, cuerpo: partes.join(''), ancho: 620 });
  else toast(`Se insertó ${n} elemento${n > 1 ? 's' : ''}.`, 'ok');
}

// ───────────────────────────── C41: traer de otro estudio ─────────────────────────────

/** R41.1. @param {Ctx} ctx */
export async function traerDeOtroEstudio(ctx) {
  const { S } = ctx;
  await modal({ titulo: 'Traer de otro estudio', ancho: 760,
    cuerpo: `<div class="form-row"><div class="form-group"><label>Estudio</label><input type="search" class="finput" id="t-buscar" autocomplete="off" placeholder="Código, nombre o cliente">
        <select class="fselect mt" id="t-estudio" size="5"></select></div>
      <div class="form-group"><label>Versión publicada</label><select class="fselect" id="t-version" disabled></select></div></div>
      <div class="field-hint mb"><b>Dos maneras.</b> Marcar en el árbol <b>agrega</b> lo marcado al borrador, como hasta ahora.
        <b>Traer entero</b> <b>reemplaza</b> el borrador por ese cuestionario: no se mezcla con lo que hay (C76).</div>
      <div id="t-arbol" class="arbol-traer"></div><div id="t-confirmar"></div>
      <div class="field-hint">Un bloque trae todas sus pantallas y una pantalla todas sus preguntas. Las preguntas van a la pantalla seleccionada
        en el editor y las pantallas a su bloque; los bloques, al final.</div>`,
    pie: '<button class="btn btn-outline" id="t-entero" disabled>Traer entero (reemplaza el borrador)</button><button class="btn btn-orange" id="t-traer" disabled>Agregar lo marcado</button>' },
  (caja, cerrar) => {
    /** @type {any} */ let def = null;
    const selV = /** @type {HTMLSelectElement} */ ($('#t-version', caja));
    const selE = /** @type {HTMLSelectElement} */ ($('#t-estudio', caja));
    // C70: el estudio se busca en el servidor, como en el editor.
    const buscar = async () => {
      const q = /** @type {HTMLInputElement} */ ($('#t-buscar', caja)).value.trim();
      const r = await api('GET', `/api/editor/estudios?${new URLSearchParams({ q })}`).catch(() => null);
      if (!r) return;
      const vistos = new Set();
      selE.innerHTML = [...r.recientes, ...r.estudios].filter((/** @type {any} */ e) => e.id !== S.estudio && !vistos.has(e.id) && vistos.add(e.id))
        .map((/** @type {any} */ e) => `<option value="${e.id}">${esc(etiquetaEstudio(e))}</option>`).join('');
    };
    let reloj = 0;
    $('#t-buscar', caja).oninput = () => { clearTimeout(reloj); reloj = window.setTimeout(buscar, 200); };
    buscar();
    selE.onchange = async (/** @type {Event} */ ev) => {
      const id = Number(/** @type {HTMLSelectElement} */ (ev.target).value);
      selV.innerHTML = ''; selV.disabled = true; $('#t-arbol', caja).innerHTML = ''; def = null;
      /** @type {HTMLButtonElement} */ ($('#t-entero', caja)).disabled = true;
      $('#t-confirmar', caja).innerHTML = '';
      if (!id) return;
      const vs = (await api('GET', `/api/estudios/${id}/cuestionarios`)).filter((/** @type {any} */ v) => v.publicado_en);
      if (!vs.length) { $('#t-arbol', caja).innerHTML = '<div class="empty-state">Ese estudio no tiene versiones publicadas.</div>'; return; }
      selV.innerHTML = vs.map((/** @type {any} */ v) => `<option value="${v.id}">v${v.version} · ${esc(v.nombre ?? '')} · ${esc(fechaHora(v.publicado_en))}</option>`).join('');
      selV.disabled = false;
      await cargarVersion();
    };
    const cargarVersion = async () => {
      def = await definicionDe(ctx, Number(selV.value));
      /** @type {HTMLButtonElement} */ ($('#t-entero', caja)).disabled = false;
      const chk = (/** @type {string} */ tipo, /** @type {string} */ id, /** @type {string} */ txt) =>
        `<label class="check-inline"><input type="checkbox" data-tipo="${tipo}" data-id="${esc(id)}"> ${txt}</label>`;
      $('#t-arbol', caja).innerHTML = def.bloques.map((/** @type {any} */ b) => `<div class="t-bloque">${chk('bloque', b.id, `<b>Bloque ${esc(b.id)}</b>`)}
        ${b.pantallas.map((/** @type {any} */ p) => `<div class="t-pantalla">${chk('pantalla', p.id, `Pantalla ${esc(p.id)}`)}
          ${p.preguntas.map((/** @type {any} */ q) => `<div class="t-pregunta">${chk('pregunta', q.id, `<span class="mono">${esc(q.id)}</span> ${esc(String(q.texto ?? '').slice(0, 70))}`)}</div>`).join('')}</div>`).join('')}</div>`).join('');
      // Marcar un contenedor tapa a sus hijos: se trae entero.
      $$('input[type=checkbox]', caja).forEach((i) => {
        i.onchange = () => {
          const cont = i.closest(i.dataset.tipo === 'bloque' ? '.t-bloque' : '.t-pantalla');
          if (i.dataset.tipo !== 'pregunta') $$('input[type=checkbox]', cont).forEach((h) => { if (h !== i) { h.checked = false; h.disabled = i.checked; } });
          /** @type {HTMLButtonElement} */ ($('#t-traer', caja)).disabled = !$$('input:checked', caja).length;
        };
      });
    };
    selV.onchange = cargarVersion;
    $('#t-traer', caja).onclick = () => {
      if (!def) return;
      const elementos = $$('input:checked', caja).map((i) => {
        const id = i.dataset.id;
        const x = i.dataset.tipo === 'bloque' ? def.bloques.find((/** @type {any} */ b) => b.id === id)
          : i.dataset.tipo === 'pantalla' ? ubicarPantalla(def, id)?.p : ubicarPregunta(def, id)?.q;
        return { tipo: i.dataset.tipo, definicion: x };
      });
      cerrar(true);
      insertar(ctx, elementos, destinoActual(ctx));
    };
    // R76.2: reemplaza el borrador; es destructivo, así que pide confirmación ahí mismo.
    $('#t-entero', caja).onclick = () => {
      if (!def) return;
      const v = selV.options[selV.selectedIndex]?.textContent ?? '';
      $('#t-confirmar', caja).innerHTML = `<div class="alert alert-warn mt"><b>Se reemplaza el borrador entero</b> por el cuestionario de ${esc(selE.options[selE.selectedIndex]?.textContent ?? '')}
        (${esc(v)}). Lo que hay ahora en el borrador no se mezcla: deja de estar. Se puede deshacer con Ctrl+Z mientras no cierres el editor.
        <div class="row mt"><button class="btn btn-outline btn-sm" id="t-no">Cancelar</button><button class="btn btn-orange btn-sm" id="t-si">Sí, reemplazar el borrador</button></div></div>`;
      $('#t-no', caja).onclick = () => { $('#t-confirmar', caja).innerHTML = ''; };
      $('#t-si', caja).onclick = () => {
        cerrar(true);
        ctx.cambiar(structuredClone(def), { tipo: 'cuestionario' });
        toast('El borrador es ahora el cuestionario traído. Guardá para dejarlo en el servidor.', 'ok');
      };
    };
  });
}

// ───────────────────────────── C41: la librería ─────────────────────────────

/** R41.2 y R41.4: insertar desde la librería, con buscador y filtro por tipo y etiqueta. @param {Ctx} ctx */
export async function insertarDeLibreria(ctx) {
  await modal({ titulo: 'Insertar desde la librería', ancho: 760,
    cuerpo: `<div class="row"><input type="search" id="l-buscar" placeholder="Buscar por nombre, descripción o etiqueta" style="flex:1">
      <select class="fselect" id="l-tipo" style="width:auto"><option value="">Todo</option><option value="pregunta">Preguntas</option>
      <option value="pantalla">Pantallas</option><option value="bloque">Bloques</option></select></div>
      <div id="l-etiquetas" class="row mt"></div><div id="l-lista" class="lista-ref"></div>`, },
  (caja, cerrar) => {
    let etiqueta = '';
    let reloj = 0;
    const pintar = async () => {
      const q = new URLSearchParams();
      const b = /** @type {HTMLInputElement} */ ($('#l-buscar', caja)).value.trim();
      const t = /** @type {HTMLSelectElement} */ ($('#l-tipo', caja)).value;
      if (b) q.set('buscar', b);
      if (t) q.set('tipo', t);
      if (etiqueta) q.set('etiqueta', etiqueta);
      // C73: las listas de opciones se insertan desde la pregunta, no como estructura.
      const lista = (await api('GET', `/api/libreria?${q}`)).filter((/** @type {any} */ x) => x.tipo !== 'opciones');
      const todas = [...new Set(lista.flatMap((/** @type {any} */ x) => x.etiquetas ?? []))].sort();
      $('#l-etiquetas', caja).innerHTML = (etiqueta ? [etiqueta] : todas).map((e) =>
        `<button class="chip ${e === etiqueta ? 'activa' : ''}" data-etiqueta="${esc(e)}">${esc(e)}${e === etiqueta ? ' ×' : ''}</button>`).join('');
      $$('[data-etiqueta]', caja).forEach((x) => { x.onclick = () => { etiqueta = etiqueta === x.dataset.etiqueta ? '' : x.dataset.etiqueta; pintar(); }; });
      $('#l-lista', caja).innerHTML = lista.length ? lista.map((/** @type {any} */ x, /** @type {number} */ i) => `<div class="item-ref lib-item">
        <span class="badge badge-info">${esc(x.tipo)}</span><b>${esc(x.nombre)}</b>
        ${x.autor === 'sistema' ? '<span class="badge badge-user">de fábrica</span>' : `<span class="small muted">${esc(x.autor_nombre)}</span>`}
        ${(x.etiquetas ?? []).map((/** @type {string} */ e) => `<span class="chip">${esc(e)}</span>`).join('')}
        <span style="flex:1"></span><button class="btn btn-dark btn-sm" data-i="${i}">Insertar</button>
        ${x.descripcion ? `<div class="small muted" style="width:100%">${esc(x.descripcion)}</div>` : ''}</div>`).join('')
        : '<div class="empty-state">No hay nada en la librería con ese filtro.</div>';
      $$('[data-i]', caja).forEach((x) => {
        x.onclick = () => { const e = lista[Number(x.dataset.i)]; cerrar(true); insertar(ctx, [{ tipo: e.tipo, definicion: e.definicion }], destinoActual(ctx)); };
      });
    };
    $('#l-buscar', caja).oninput = () => { clearTimeout(reloj); reloj = window.setTimeout(pintar, 250); };
    $('#l-tipo', caja).onchange = pintar;
    pintar();
  });
}

/**
 * R41.2: guardar el elemento seleccionado en la librería. Lo que se guarda es una copia.
 * C73: también la lista de opciones de una pregunta cerrada (`{id, opciones}`).
 * @param {Ctx} ctx @param {'bloque'|'pantalla'|'pregunta'|'opciones'} tipo @param {any} definicion
 */
export async function guardarEnLibreria(ctx, tipo, definicion) {
  const sugerido = tipo === 'pregunta' ? `${definicion.id} — ${String(definicion.texto ?? '').slice(0, 60)}`
    : tipo === 'opciones' ? `Opciones de ${definicion.id}: ${definicion.opciones.slice(0, 3).map((/** @type {any} */ o) => o.texto).join(', ')}${definicion.opciones.length > 3 ? '…' : ''}`
    : `${NOMBRE_ELEMENTO[tipo]} ${definicion.id}`;
  const condiciones = tipo === 'opciones' ? definicion.opciones.filter((/** @type {any} */ o) => o.mostrar_si || o.ir_a || o.padre).length : 0;
  const datos = await modal({ titulo: `Guardar ${tipo === 'pregunta' ? 'la pregunta' : tipo === 'pantalla' ? 'la pantalla' : tipo === 'opciones' ? 'la lista de opciones' : 'el bloque'} en la librería`, ancho: 560,
    cuerpo: `<div class="form-group"><label>Nombre</label><input type="text" id="g-nombre" value="${esc(sugerido)}"></div>
      <div class="form-group"><label>Descripción</label><textarea class="finput" id="g-desc"></textarea></div>
      <div class="form-group"><label>Etiquetas</label><input type="text" id="g-etiquetas" placeholder="sociodemográficas, NSE">
        <div class="field-hint">Separadas por coma. Sirven para filtrar al insertar.</div></div>
      ${tipo === 'opciones' ? `<div class="field-hint">Se guardan los códigos, los textos y las marcas (otro, exclusiva, fija).${condiciones
        ? ` <b>${condiciones} ${condiciones === 1 ? 'opción tiene' : 'opciones tienen'} condición, salto o padre: eso no se guarda</b>, porque nombra preguntas de este cuestionario.` : ''}</div>` : ''}
      <div class="field-hint">Lo que está en la librería es una copia: cambiarlo después no cambia este cuestionario ni ningún otro.</div>`,
    pie: '<button class="btn btn-orange" id="g-ok">Guardar</button>' },
  (caja, cerrar) => {
    $('#g-ok', caja).onclick = () => cerrar({
      nombre: /** @type {HTMLInputElement} */ ($('#g-nombre', caja)).value,
      descripcion: /** @type {HTMLTextAreaElement} */ ($('#g-desc', caja)).value,
      etiquetas: /** @type {HTMLInputElement} */ ($('#g-etiquetas', caja)).value.split(',').map((s) => s.trim()).filter(Boolean),
    });
  });
  if (!datos) return;
  try {
    const r = await api('POST', '/api/libreria', { ...datos, tipo, definicion });
    toast(r.aviso ? `Guardado en la librería. ${r.aviso}` : 'Guardado en la librería.', 'ok');
  } catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
}

/**
 * C73, R73.2: elegir una lista de opciones de la librería y cómo entra: por omisión al final; la otra
 * manera reemplaza las que hay. El diálogo dice qué va a pasar antes de hacerlo.
 * @param {any[]} actuales
 * @param {(a: any[], n: any[], m: 'agregar'|'reemplazar') => {opciones: any[], agregadas: number, repetidas: string[], reemplazadas: number}} insertarOpciones
 * @param {(a: any[], n: any[], m: 'agregar'|'reemplazar') => string} anuncio
 * @returns {Promise<{opciones: any[], agregadas: number, repetidas: string[], reemplazadas: number}|null>}
 */
export async function elegirListaDeOpciones(actuales, insertarOpciones, anuncio) {
  return modal({ titulo: 'Insertar una lista de opciones', ancho: 720,
    cuerpo: `<input type="search" id="o-buscar" placeholder="Buscar por nombre, descripción o etiqueta" style="width:100%">
      <div id="o-lista" class="lista-ref"></div>
      <div class="form-group mt"><label>Cómo entra</label>
        <label class="check-inline"><input type="radio" name="o-modo" value="agregar" checked> Agregar al final</label>
        <label class="check-inline"><input type="radio" name="o-modo" value="reemplazar"> Reemplazar las ${actuales.length} opciones que tiene la pregunta</label></div>
      <div id="o-anuncio" class="alert alert-info" hidden></div>
      <div class="field-hint">Las opciones pasan a ser de esta pregunta: si después cambia la lista en la librería, esta pregunta no cambia.</div>`,
    pie: '<button class="btn btn-orange" data-ok disabled>Insertar</button>' },
  (caja, cerrar) => {
    /** @type {any[]} */ let lista = [];
    /** @type {any} */ let elegida = null;
    const modo = () => /** @type {'agregar'|'reemplazar'} */ (/** @type {HTMLInputElement} */ ($('input[name=o-modo]:checked', caja)).value);
    const anunciar = () => {
      const a = $('#o-anuncio', caja);
      a.hidden = !elegida;
      if (elegida) a.textContent = anuncio(actuales, elegida.definicion.opciones, modo());
      /** @type {HTMLButtonElement} */ ($('[data-ok]', caja)).disabled = !elegida;
    };
    const pintar = async () => {
      const b = /** @type {HTMLInputElement} */ ($('#o-buscar', caja)).value.trim();
      lista = await api('GET', `/api/libreria?${new URLSearchParams({ tipo: 'opciones', ...(b ? { buscar: b } : {}) })}`).catch(() => []);
      $('#o-lista', caja).innerHTML = lista.length ? lista.map((x, i) => `<button type="button" class="item-ref ${elegida?.id === x.id ? 'activo' : ''}" data-i="${i}">
          <b>${esc(x.nombre)}</b><span class="small muted">${x.definicion.opciones.length} opciones · ${esc(x.autor_nombre ?? '')}</span>
          ${(x.etiquetas ?? []).map((/** @type {string} */ e) => `<span class="chip">${esc(e)}</span>`).join('')}
          <div class="small muted" style="width:100%">${esc(x.definicion.opciones.slice(0, 6).map((/** @type {any} */ o) => `${o.codigo} ${o.texto}`).join(' · '))}${x.definicion.opciones.length > 6 ? ' …' : ''}</div></button>`).join('')
        : '<div class="empty-state">No hay listas de opciones en la librería con ese filtro. Se guardan desde una pregunta cerrada.</div>';
      $$('[data-i]', caja).forEach((x) => { x.onclick = () => { elegida = lista[Number(x.dataset.i)]; $$('[data-i]', caja).forEach((y) => y.classList.toggle('activo', y === x)); anunciar(); }; });
    };
    let reloj = 0;
    $('#o-buscar', caja).oninput = () => { clearTimeout(reloj); reloj = window.setTimeout(pintar, 250); };
    $$('input[name=o-modo]', caja).forEach((x) => { x.onchange = anunciar; });
    $('[data-ok]', caja).onclick = () => cerrar(insertarOpciones(actuales, elegida.definicion.opciones, modo()));
    pintar();
  });
}

// ───────────────────────────── C47: armar desde un Word ─────────────────────────────

/**
 * C47: dónde se pide el borrador. Hosting corta a los 60 segundos y la API de Claude tarda minutos, así
 * que en el despliegue se llama directo a la función armar_desde_word (functions/main.py, misma región),
 * que tiene 30 minutos. En el servidor local, la ruta de siempre.
 * @param {number} estudio
 */
export function urlArmarDesdeWord(estudio) {
  const proyecto = /** @type {any} */ (window).INVOKE_CONFIG?.firebase?.projectId;
  if (!proyecto || ['localhost', '127.0.0.1'].includes(location.hostname)) return `/api/estudios/${estudio}/cuestionario/desde-word`;
  return `https://southamerica-east1-${proyecto}.cloudfunctions.net/armar_desde_word?estudio=${estudio}`;
}

/** R47.1 y R47.2. @param {Ctx} ctx */
export async function armarDesdeWord(ctx) {
  const { S } = ctx;
  // C106: el Word entra al cuestionario del estudio; un cuestionario que no usa ningún estudio todavía no tiene por dónde.
  if (!S.estudio) { toast('Agregá un estudio a este cuestionario para armar el borrador desde un Word.', 'err'); return; }
  if (S.sucio && !confirm('Hay cambios sin guardar. El Word arma un borrador nuevo y los cambios en pantalla se pierden. ¿Seguís?')) return;
  const i = document.createElement('input');
  i.type = 'file';
  i.accept = '.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document';
  i.onchange = async () => {
    const f = /** @type {FileList} */ (i.files)[0];
    if (!f) return;
    const cuerpo = { nombre: f.name, contenido: await base64DeArchivo(f), reemplazar: false };
    let r = null;
    const espera = esperando('Armando el borrador desde el Word', 'La API de Claude lee el documento y arma el cuestionario. Puede tardar un par de minutos; no cierres la pestaña.');
    try {
      try {
        r = await api('POST', urlArmarDesdeWord(S.estudio), cuerpo);
      } catch (e) {
        if (!(e instanceof ErrorApi) || e.estado !== 409 || !e.detalle?.borrador) throw e;
        espera.cerrar();
        if (!confirm(`${e.message}. ¿Lo reemplazás con lo que salga del Word? (El borrador actual se pierde; las versiones publicadas no se tocan.)`)) return;
        espera.abrir();
        r = await api('POST', urlArmarDesdeWord(S.estudio), { ...cuerpo, reemplazar: true });
      }
    } catch (e) {
      espera.cerrar();
      toast(/** @type {Error} */ (e).message, 'err');
      return;
    }
    espera.cerrar();
    const tokens = `${r.tokens.entrada.toLocaleString('es-UY')} tokens de entrada y ${r.tokens.salida.toLocaleString('es-UY')} de salida`;
    if (!r.cuestionario) {
      modal({ titulo: 'No se pudo armar un borrador válido', ancho: 640,
        cuerpo: `<div class="alert alert-error"><div>${r.errores.map(esc).join('<br>')}</div></div>
          <p class="small muted">No se guardó nada. Se usaron ${tokens} en ${r.intentos} intento${r.intentos > 1 ? 's' : ''}.</p>` });
      return;
    }
    // C97: lo de pantalla se descarta sin volver a preguntar (ya se preguntó arriba); S.sucio es de solo lectura.
    await ctx.recargar({ descartar: true });
    notasDelWord(r, f.name, tokens);
  };
  i.click();
}

/** R47.2: lo que no se pudo interpretar queda al lado del editor hasta que se cierra. @param {any} r @param {string} archivo @param {string} tokens */
function notasDelWord(r, archivo, tokens) {
  let caja = document.getElementById('notas-word');
  if (!caja) { caja = document.createElement('div'); caja.id = 'notas-word'; $('#errores').before(caja); }
  const rotas = r.cuestionario.referencias ?? [];
  const items = [...r.no_interpretado.map((/** @type {any} */ x) => `<li><span class="mono">${esc(x.donde)}</span> — «${esc(x.texto)}»: ${esc(x.motivo)}</li>`),
    ...rotas.map((/** @type {any} */ x) => `<li>${esc(x.donde ?? '')} — ${esc(x.mensaje ?? JSON.stringify(x))}</li>`)];
  caja.innerHTML = `<div class="alert ${items.length ? 'alert-warn' : 'alert-success'} notas-word"><div style="flex:1">
    <b>Borrador v${r.cuestionario.version} armado desde «${esc(archivo)}».</b> No se publica solo: revisalo antes.
    ${items.length ? `<div class="mt">Lo que no se pudo interpretar o hay que revisar:</div><ul>${items.join('')}</ul>` : ''}
    <div class="small muted">${esc(tokens)}.</div></div><button class="btn btn-outline btn-sm" id="cerrar-notas">Cerrar</button></div>`;
  $('#cerrar-notas', caja).onclick = () => caja?.remove();
}

/** Un aviso de espera que no se puede cerrar a mano. @param {string} titulo @param {string} texto */
function esperando(titulo, texto) {
  /** @type {{fn: ((v: any) => void) | null}} */ const abierto = { fn: null };
  const abrir = () => { modal({ titulo, cuerpo: `<div class="row"><span class="girando"></span><span>${esc(texto)}</span></div>`, sinCerrar: true }, (_c, cerrar) => { abierto.fn = cerrar; }); };
  abrir();
  return { abrir, cerrar: () => { abierto.fn?.(null); abierto.fn = null; } };
}

// ───────────────────────────── C45: comparar ─────────────────────────────

/** R45.1: elegir otra versión del estudio y compararla con lo que está en pantalla. @param {Ctx} ctx */
export async function compararCon(ctx) {
  const { S } = ctx;
  const otras = S.versiones.filter((/** @type {any} */ v) => v.id !== S.cuestionarioId);
  if (!otras.length) { toast('El estudio no tiene otra versión para comparar.'); return; }
  const id = await modal({ titulo: 'Comparar con…', ancho: 520,
    cuerpo: `<div class="form-group"><label>Versión</label><select class="fselect" id="c-version">${otras.map((/** @type {any} */ v) =>
      `<option value="${v.id}">v${v.version} · ${v.publicado_en ? `publicada ${esc(fechaHora(v.publicado_en))}` : 'borrador'}</option>`).join('')}</select></div>
      <div class="field-hint">Se compara contra lo que está en pantalla, aunque no esté guardado.</div>`,
    pie: '<button class="btn btn-orange" id="c-ok">Comparar</button>' },
  (caja, cerrar) => { $('#c-ok', caja).onclick = () => cerrar(Number(/** @type {HTMLSelectElement} */ ($('#c-version', caja)).value)); });
  if (!id) return;
  const v = otras.find((/** @type {any} */ x) => x.id === id);
  await mostrarComparacion(ctx, await definicionDe(ctx, id), S.def, `v${v.version}`, 'lo que está en pantalla');
}

const ICONO = { agregado: '＋', quitado: '−', movido: '↕', cambiado: '✎' };

/**
 * El árbol de diferencias de R45.1: lo agregado, lo quitado, lo movido y lo cambiado con el antes y el después.
 * @param {Ctx} ctx @param {any} a @param {any} b @param {string} tituloA @param {string} tituloB
 */
export async function mostrarComparacion(ctx, a, b, tituloA, tituloB) {
  const cambios = comparar(a, b, ctx.leerCond);
  const cuerpo = !cambios.length ? '<div class="empty-state">No hay diferencias.</div>'
    : `<p class="small muted">De <b>${esc(tituloA)}</b> a <b>${esc(tituloB)}</b>: ${textoDiferencias(cambios.length)}.</p>
      <div class="comparacion">${cambios.map((c) => { const e = encabezadoCambio(c); return `<div class="cmp cmp-${c.tipo}">
        <div><span class="cmp-icono">${ICONO[c.tipo]}</span><b>${esc(e.elemento)} <span class="mono">${esc(e.id)}</span></b>
          <span class="small muted">${esc(e.detalle)}</span></div>
        ${c.cambios?.length ? `<table class="tabla-cmp"><tr><th>Campo</th><th>Antes</th><th>Después</th></tr>${c.cambios.map((x) =>
          `<tr><td class="mono">${esc(x.campo)}</td><td class="cmp-antes">${esc(x.antes)}</td><td class="cmp-despues">${esc(x.despues)}</td></tr>`).join('')}</table>` : ''}
      </div>`; }).join('')}</div>`;
  await modal({ titulo: 'Comparación', ancho: 900, cuerpo });
}

// ───────────────────────────── C45: comentarios ─────────────────────────────

/** Los comentarios se dejan sobre el borrador guardado: si todavía no hay, se guarda. @param {Ctx} ctx */
async function borradorGuardado(ctx) {
  const { S } = ctx;
  if (S.cuestionarioId && !S.sucio) return S.cuestionarioId;
  if (!confirm(S.cuestionarioId ? 'Hay cambios sin guardar. Se guarda el borrador antes de comentar. ¿Seguís?'
    : 'Lo que está en pantalla es una versión publicada: para comentar se guarda como borrador nuevo. ¿Seguís?')) return null;
  const r = await ctx.guardar();
  return r ? r.id : null;
}

async function recargarComentarios(/** @type {Ctx} */ ctx) {
  const { S } = ctx;
  const id = S.cuestionarioId ?? S.versionVista?.id;
  S.comentarios = id ? await api('GET', `/api/cuestionarios/${id}/comentarios`) : [];
  ctx.pintar();
}

/** R45.2: comentar un elemento. @param {Ctx} ctx @param {string} elemento */
export async function comentar(ctx, elemento) {
  const id = await borradorGuardado(ctx);
  if (!id) return;
  const texto = await modal({ titulo: `Comentar ${elemento}`, ancho: 520,
    cuerpo: '<div class="form-group"><textarea class="finput" id="k-texto" placeholder="Qué hay que revisar"></textarea></div>',
    pie: '<button class="btn btn-orange" id="k-ok">Comentar</button>' },
  (caja, cerrar) => { const t = /** @type {HTMLTextAreaElement} */ ($('#k-texto', caja)); t.focus(); $('#k-ok', caja).onclick = () => cerrar(t.value.trim()); });
  if (!texto) return;
  try {
    await api('POST', `/api/cuestionarios/${id}/comentarios`, { elemento, texto });
    await recargarComentarios(ctx);
    toast('Comentario guardado.', 'ok');
  } catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
}

/** Selecciona en el árbol el elemento de un comentario, si todavía existe. @param {Ctx} ctx @param {string} id */
function irA(ctx, id) {
  const { S } = ctx;
  if (S.def.bloques.some((/** @type {any} */ b) => b.id === id)) S.sel = { tipo: 'bloque', bloque: id };
  else if (ubicarPantalla(S.def, id)) S.sel = { tipo: 'pantalla', pantalla: id };
  else if (ubicarPregunta(S.def, id)) S.sel = { tipo: 'pregunta', pregunta: id };
  else { toast(`${id} ya no está en el cuestionario.`); return; }
  ctx.pintar();
}

/** R45.2: todos los comentarios; en una versión publicada, solo lectura. @param {Ctx} ctx */
export async function verComentarios(ctx) {
  const { S } = ctx;
  const soloLectura = !S.cuestionarioId;
  await modal({ titulo: 'Comentarios', ancho: 720,
    cuerpo: `${soloLectura ? '<div class="alert alert-info">Es una versión publicada: los comentarios se leen. Para comentar, editá y guardá un borrador.</div>' : ''}<div id="k-lista"></div>` },
  (caja, cerrar) => {
    const pintar = () => {
      const cs = S.comentarios;
      // C89 (R89.4): el mismo rótulo que en el panel del elemento, con los de una revisión anterior aparte.
      const actual = actualDe(S);
      $('#k-lista', caja).innerHTML = cs.length ? `<div class="coment-lista">${cs.map((/** @type {any} */ k) => {
        const c = cabeceraComentario(k, actual, esc, fechaHora);
        return `<div class="coment ${c.clase}">
        <div class="row between"><div class="small"><button class="btn-link mono" data-ir="${esc(k.elemento)}">${esc(k.elemento)}</button> · ${c.cabecera}</div>
          ${soloLectura ? '' : `<button class="btn btn-outline btn-sm" data-k="${k.id}" data-r="${k.resuelto ? '0' : '1'}">${k.resuelto ? 'Reabrir' : 'Resolver'}</button>`}</div>
        <div>${esc(k.texto)}</div></div>`;
      }).join('')}</div>` : '<div class="empty-state">Sin comentarios. Se comenta desde la barra de cada elemento.</div>';
      $$('[data-ir]', caja).forEach((x) => { x.onclick = () => { cerrar(true); irA(ctx, x.dataset.ir); }; });
      $$('[data-k]', caja).forEach((x) => {
        x.onclick = async () => {
          try {
            await api('POST', `/api/comentarios/${x.dataset.k}/resolver`, { resuelto: x.dataset.r === '1' });
            await recargarComentarios(ctx);
            pintar();
          } catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
        };
      });
    };
    pintar();
  });
}

// ───────────────────────────── C40: simular ─────────────────────────────

/** «P1=1» por línea; para una múltiple, los códigos separados por coma. @param {string} texto @param {any} def */
export function leerFijadas(texto, def) {
  /** @type {Record<string, any>} */ const r = {};
  const tipos = new Map();
  for (const b of def.bloques) for (const p of b.pantallas) for (const q of p.preguntas) tipos.set(q.id, q.tipo);
  for (const linea of texto.split(/\n|;/)) {
    const s = linea.trim();
    if (!s) continue;
    const m = /^([A-Za-z_][A-Za-z0-9_.[\]]*)\s*=\s*(.*)$/.exec(s);
    if (!m) throw new Error(`«${s}»: se escribe VARIABLE=valor`);
    const [, v, valor] = m;
    const tipo = tipos.get(v.split(/[.[]/, 1)[0]);
    if (!tipo) throw new Error(`${v} no está en el cuestionario`);
    if (tipo === 'enunciado') throw new Error(`${v} es un enunciado: no tiene respuesta para fijar`);
    r[v] = tipo === 'multiple' ? valor.split(',').map((x) => x.trim()).filter(Boolean) : tipo === 'numero' && valor.trim() !== '' && !Number.isNaN(Number(valor)) ? Number(valor) : valor.trim();
  }
  return r;
}

/**
 * El informe de R40.2. C83: con la duración estimada (R83.1), los dos valores que se ajustan sin volver a
 * simular (R83.3: #s-ppm y #s-spr; las cifras de #s-duracion y #s-fatiga se repintan, los campos no) y la
 * real al lado, si se pasa (R83.5).
 * @param {ReturnType<typeof correrSimulacion>} res
 * @param {{ppm?: number, spr?: number, real?: import('./duracion-simulada.js').Real | null}} [o]
 */
export function htmlInforme(res, o = {}) {
  const ppm = o.ppm ?? PALABRAS_POR_MINUTO, spr = o.spr ?? SEGUNDOS_POR_RESPUESTA;
  const pct = (/** @type {number} */ n) => `${(100 * n / res.n).toLocaleString('es-UY', { maximumFractionDigits: 1 })} %`;
  const fines = Object.entries(res.fines);
  const tabla = (/** @type {string[]} */ cab, /** @type {string[][]} */ filas) =>
    `<table class="tabla-sim"><tr>${cab.map((c) => `<th>${esc(c)}</th>`).join('')}</tr>${filas.map((f) => `<tr>${f.map((x) => `<td>${x}</td>`).join('')}</tr>`).join('')}</table>`;
  return `<div class="stat-grid">
      <div class="stat s-total"><div class="stat-num">${res.n}</div><div class="stat-label">entrevistas · semilla ${res.semilla}</div></div>
      <div class="stat ${res.nunca.length ? 's-warn' : 's-ok'}"><div class="stat-num">${res.nunca.length}</div><div class="stat-label">pantallas nunca alcanzadas</div></div>
      <div class="stat ${res.bloqueos.length ? 's-bad' : 's-ok'}"><div class="stat-num">${res.bloqueos.reduce((s, b) => s + b.veces, 0)}</div><div class="stat-label">bloqueos de validación</div></div>
      <div class="stat ${res.errores.length ? 's-bad' : 's-ok'}"><div class="stat-num">${res.errores.length}</div><div class="stat-label">errores del motor</div></div>
      <div class="stat s-free"><div class="stat-num">${res.largo.media.toLocaleString('es-UY', { maximumFractionDigits: 1 })}</div>
        <div class="stat-label">preguntas por entrevista (mín. ${res.largo.minimo}, máx. ${res.largo.maximo})</div></div></div>
    <h4>Duración estimada</h4>
    <div class="form-row form-row-auto"><div class="form-group"><label for="s-ppm">Palabras por minuto</label><input type="number" id="s-ppm" min="1" max="400" step="1" style="width:8rem" value="${ppm}"></div>
      <div class="form-group"><label for="s-spr">Segundos por respuesta</label><input type="number" id="s-spr" min="0" max="120" step="0.5" style="width:8rem" value="${spr}">
        <div class="field-hint">Cambialos para ver cómo se mueve: no vuelve a simular.</div></div></div>
    <div id="s-duracion">${htmlDuracion(res, o.real ?? null, ppm, spr)}</div>
    <h4>Avisos de fatiga</h4><div id="s-fatiga">${htmlAvisos(avisosFatiga(res, ppm, spr))}</div>
    <h4>Pantallas nunca alcanzadas</h4>${res.nunca.length ? `<p>${res.nunca.map((p) => `<span class="mono">${esc(p)}</span>`).join(', ')}</p><p class="small muted">Saltos o filtros mal armados, o una rama que nadie toma.</p>` : '<p class="muted">Todas se alcanzaron al menos una vez.</p>'}
    <h4>Fin por disposición</h4>${tabla(['Disposición', 'Entrevistas', '%'], [...fines.map(([d, n]) => [esc(d === '3' ? '3 · completa' : d), String(n), pct(n)]),
      ...(res.sin_fin ? [['sin terminar (bloqueo o error)', String(res.sin_fin), pct(res.sin_fin)]] : [])])}
    ${res.guia ? `<h4>Guía simulada</h4>${Object.entries(res.guia).map(([clave, filas]) => `<p class="small mb-0"><span class="mono">guia.${esc(clave)}</span></p>${tabla(['Valor', 'Entrevistas', '%', 'Llegaron al final'],
      /** @type {any[]} */ (filas).map((f) => [esc(f.valor), String(f.entrevistas), pct(f.entrevistas), String(f.con_fin)]))}`).join('')}` : ''}
    ${Object.keys(res.ramas).length ? `<h4>Ramas</h4>${tabla(['Rama', 'Entrevistas', '%'], Object.entries(res.ramas).map(([r, n]) => [esc(r), String(n), pct(n)]))}` : ''}
    <h4>Validaciones que más bloquean</h4>${res.bloqueos.length ? tabla(['Pantalla', 'Variable', 'Mensaje', 'Veces'],
      res.bloqueos.slice(0, 15).map((b) => [`<span class="mono">${esc(b.pantalla)}</span>`, `<span class="mono">${esc(b.variable)}</span>`, esc(b.mensaje), String(b.veces)]))
      : '<p class="muted">Ninguna validación bloqueó después de tres intentos.</p>'}
    ${res.avisos.length ? `<h4>Avisos que saltaron</h4>${tabla(['Pantalla', 'Mensaje', 'Veces'], res.avisos.slice(0, 15).map((a) => [`<span class="mono">${esc(a.pantalla)}</span>`, esc(a.mensaje), String(a.veces)]))}` : ''}
    <h4>Errores del motor</h4>${res.errores.length ? tabla(['Entrevista', 'Error'], res.errores.map((e) => [String(e.entrevista), esc(e.mensaje)])) : '<p class="muted">Ninguno.</p>'}`;
}

/**
 * C58, R58.1: el cuadro de la guía simulada, en HTML. Una tabla por propiedad que el cuestionario usa,
 * cada fila con su cantidad; abajo, lo que falta o sobra para llegar a N.
 * @param {Record<string, import('./guia-simulada.js').Propiedad>} cuadro @param {number} n @param {any[]} catalogo
 */
export function htmlCuadroGuia(cuadro, n, catalogo) {
  const num = (/** @type {string} */ k, /** @type {number} */ i, /** @type {string} */ campo, /** @type {any} */ v, ancho = 5) =>
    `<input type="number" class="finput" style="width:${ancho}rem" data-g="${esc(k)}" data-i="${i}" data-c="${campo}" value="${esc(String(v ?? ''))}">`;
  return Object.entries(cuadro).map(([k, p]) => {
    const etiqueta = catalogo.find((x) => x.clave === k)?.etiqueta ?? k;
    const problema = problemaPropiedad(p, n);
    const filas = p.filas.map((f, i) => {
      let valor;
      if (f.sin_valor) valor = '<span class="muted">(sin valor)</span>';
      else if (p.tipo === 'categorica') valor = `${esc(f.texto ?? f.valor ?? '')} <span class="mono small muted">${esc(f.valor ?? '')}</span>`;
      else if (p.tipo === 'numerica') valor = `${num(k, i, 'desde', f.desde)} – ${num(k, i, 'hasta', f.hasta)}`;
      else valor = `<input type="text" class="finput" style="width:12rem" data-g="${esc(k)}" data-i="${i}" data-c="valor" value="${esc(f.valor ?? '')}">`;
      const quitar = !f.sin_valor && p.tipo !== 'categorica' ? `<button class="btn btn-ghost btn-sm" data-quitar="${esc(k)}" data-i="${i}" title="Quitar">✕</button>` : '';
      return `<tr><td>${valor}</td><td>${num(k, i, 'n', f.n)}</td><td>${quitar}</td></tr>`;
    }).join('');
    const agregar = p.tipo === 'numerica' ? 'Agregar tramo' : p.tipo === 'texto' ? 'Agregar valor' : '';
    return `<div class="mb cuadro-guia"><p class="mb-0"><b>${esc(etiqueta)}</b> <span class="mono small muted">guia.${esc(k)} · ${esc(p.tipo)}</span></p>
      ${p.aviso ? `<div class="alert alert-warn small">${esc(p.aviso)}</div>` : ''}
      <table class="tabla-sim"><tr><th>${p.tipo === 'numerica' ? 'Tramo' : 'Valor'}</th><th>Entrevistas</th><th></th></tr>${filas}</table>
      <div class="row small">${agregar ? `<button class="btn btn-outline btn-sm" data-agregar="${esc(k)}">${agregar}</button>` : ''}
        <span class="${problema ? 'text-error' : 'muted'}" data-problema="${esc(k)}">${problema ? esc(problema) : `Suma ${n}.`}</span></div></div>`;
  }).join('');
}

/** R40.1, R40.2, R40.4 en el navegador y R40.3 en el servidor; C58: con la guía simulada. @param {Ctx} ctx */
export async function simular(ctx) {
  const { S } = ctx;
  const claves = clavesGuia(S.def);
  const idGuardado = S.cuestionarioId ?? S.versionVista?.id;
  await modal({ titulo: 'Simular entrevistas', ancho: 980,
    cuerpo: `<div class="form-row form-row-auto"><div class="form-group"><label>Entrevistas</label><input type="number" id="s-n" min="${MIN_ENTREVISTAS}" max="${MAX_ENTREVISTAS}" value="${S.cuadroGuia?.n ?? S.simulacionN ?? 500}"></div>
      <div class="form-group"><label>Semilla</label><input type="number" id="s-semilla" value="${1 + Math.floor(Math.random() * 9999)}"><div class="field-hint">La misma semilla repite la misma corrida.</div></div>
      <div class="form-group"><label>Respuestas fijadas</label><textarea class="finput" id="s-fijadas" placeholder="P1=1&#10;P4=1,3"></textarea>
        <div class="field-hint">Una por línea, para probar una rama. En una múltiple, los códigos separados por coma.</div></div></div>
      ${claves.length ? `<details open class="mb"><summary><b>Guía simulada</b> <span class="small muted">· ${claves.length} ${claves.length === 1 ? 'propiedad' : 'propiedades'} que el cuestionario usa</span></summary>
        <div class="field-hint">Cuántas entrevistas tienen cada valor; en cada propiedad tienen que sumar las entrevistas. Cada propiedad se sortea por separado.</div>
        <div class="row mb"><button class="btn btn-outline btn-sm" id="s-copiar" disabled>Copiar de la guía del estudio</button><span id="s-copiar-motivo" class="small muted"></span></div>
        <div class="row mb small"><span id="s-cuadro-estado" class="muted"></span>
          <button class="btn btn-ghost btn-sm" id="s-de-cero" title="Vuelve al cuadro inicial en pantalla; lo guardado no cambia hasta que simules">Empezar de cero</button>
          <button class="btn btn-ghost btn-sm" id="s-borrar-cuadro" title="Saca el cuadro del borrador; se guarda con Guardar">Borrar el cuadro guardado</button></div>
        <div id="s-guia"></div></details>` : ''}
      <div class="row"><button class="btn btn-orange" id="s-correr">Simular</button><span id="s-estado" class="small muted"></span></div>
      <div id="s-informe" class="mt"></div>
      <div id="s-exportar" class="row mt" hidden><span class="small muted">Exportar la misma corrida con las columnas de la exportación real (SIMULADO):</span>
        <button class="btn btn-outline btn-sm" data-f="xlsx">Excel</button><button class="btn btn-outline btn-sm" data-f="csv">CSV</button><button class="btn btn-outline btn-sm" data-f="sav">SPSS</button></div>
      <div class="field-hint mt">No escribe nada en la base: corre en el navegador con el mismo motor que el puesto.</div>` },
  (caja) => {
    /** @type {{n: number, semilla: number, fijadas: Record<string, any>, guia?: Record<string, any>} | null} */ let ultima = null;
    // C83: el último informe y la duración real se guardan acá para repintar la duración sin volver a simular (R83.3).
    /** @type {any} */ let informe = null;
    /** @type {import('./duracion-simulada.js').Real | null} */ let real = null;
    const repintarDuracion = () => {
      if (!informe) return;
      const ppmEl = /** @type {HTMLInputElement|null} */ ($('#s-ppm', caja));
      const sprEl = /** @type {HTMLInputElement|null} */ ($('#s-spr', caja));
      if (!ppmEl || !sprEl) return;
      const v = leerValores(ppmEl.value, sprEl.value);
      // Un valor que no sirve queda marcado y las cifras siguen con los últimos que sirvieron.
      ppmEl.classList.toggle('input-error', !leerValores(ppmEl.value, '0'));
      sprEl.classList.toggle('input-error', !leerValores('1', sprEl.value));
      if (!v) return;
      S.simulacionPpm = v.ppm;
      S.simulacionSpr = v.spr;
      $('#s-duracion', caja).innerHTML = htmlDuracion(informe, real, v.ppm, v.spr);
      $('#s-fatiga', caja).innerHTML = htmlAvisos(avisosFatiga(informe, v.ppm, v.spr));
    };
    $('#s-informe', caja).addEventListener('input', (ev) => {
      const t = /** @type {HTMLElement} */ (ev.target);
      if (t.id === 's-ppm' || t.id === 's-spr') repintarDuracion();
    });
    // R83.5: la duración real de la versión publicada del estudio. Si no se puede traer, el informe sale sin ella.
    if (idGuardado) {
      api('GET', `/api/cuestionarios/${idGuardado}/duracion-real`)
        .then((/** @type {any} */ x) => { real = x; repintarDuracion(); })
        .catch(() => { real = null; });
    }
    const leerN = () => Number(/** @type {HTMLInputElement} */ ($('#s-n', caja)).value);
    // R58.6 y R88.1: el último cuadro usado vuelve con el borrador, aunque sea otro día u otra computadora.
    // Se reconcilia propiedad por propiedad con lo que el cuestionario usa y el catálogo; sin cuadro, el inicial.
    let n0 = leerN();
    /** @type {Record<string, import('./guia-simulada.js').Propiedad>} */
    let cuadro = claves.length ? cuadroDesdeGuardado(S.cuadroGuia, claves, S.catalogo, n0) : {};
    // R88.2: dónde está el cuadro: guardado con el borrador, por guardar, o sin cuadro.
    const pintarEstadoCuadro = () => {
      const el = $('#s-cuadro-estado', caja);
      if (!el) return;
      const hay = !!S.cuadroGuia;
      el.textContent = !hay && !S.cuadroGuardado ? 'Sin cuadro guardado: al simular, el cuadro queda con el borrador.'
        : mismoCuadro(S.cuadroGuia, S.cuadroGuardado) ? 'Cuadro guardado con el borrador.'
        : !S.cuestionarioId && !S.sucio ? 'Lo abierto es una versión publicada: el cuadro se guarda con el borrador que abras al guardar.'
        : hay ? 'El cuadro cambió: se guarda con Guardar.' : 'Cuadro borrado: se saca del borrador con Guardar.';
      /** @type {HTMLButtonElement} */ ($('#s-borrar-cuadro', caja)).disabled = !hay;
    };
    const problemas = () => Object.values(cuadro).map((p) => problemaPropiedad(p, leerN())).filter(Boolean);
    const habilitar = () => {
      const b = /** @type {HTMLButtonElement} */ ($('#s-correr', caja));
      const hay = problemas();
      b.disabled = hay.length > 0;
      b.title = hay.length ? 'Las cantidades de la guía simulada no suman las entrevistas.' : '';
    };
    const pintarGuia = () => {
      const zona = $('#s-guia', caja);
      if (!zona) return;
      zona.innerHTML = htmlCuadroGuia(cuadro, leerN(), S.catalogo);
      habilitar();
    };
    const avisarProblemas = () => {
      for (const [k, p] of Object.entries(cuadro)) {
        const el = $(`[data-problema="${CSS.escape(k)}"]`, caja);
        if (!el) continue;
        const pr = problemaPropiedad(p, leerN());
        el.textContent = pr || `Suma ${leerN()}.`;
        el.className = pr ? 'text-error' : 'muted';
      }
      habilitar();
    };
    if (claves.length) {
      pintarGuia();
      pintarEstadoCuadro();
      // R88.2: volver al cuadro inicial en pantalla; reemplaza al guardado recién al simular con él.
      $('#s-de-cero', caja).onclick = () => { cuadro = cuadroInicial(claves, S.catalogo, leerN()); n0 = leerN(); pintarGuia(); };
      // R88.2: sacarlo del borrador.
      $('#s-borrar-cuadro', caja).onclick = () => {
        ctx.cuadroUsado(null);
        cuadro = cuadroInicial(claves, S.catalogo, leerN());
        n0 = leerN();
        pintarGuia();
        pintarEstadoCuadro();
      };
      const zona = /** @type {HTMLElement} */ ($('#s-guia', caja));
      zona.addEventListener('input', (ev) => {
        const t = /** @type {HTMLInputElement} */ (ev.target);
        const k = t.dataset.g, campo = t.dataset.c;
        if (!k || !campo) return;
        const f = /** @type {any} */ (cuadro[k].filas[Number(t.dataset.i)]);
        f[campo] = campo === 'valor' ? t.value : t.value === '' ? '' : Number(t.value);
        avisarProblemas();
      });
      zona.addEventListener('click', (ev) => {
        const t = /** @type {HTMLElement} */ (ev.target);
        const k = t.dataset.agregar ?? t.dataset.quitar;
        if (!k) return;
        const filas = cuadro[k].filas;
        if (t.dataset.agregar) {
          const ult = [...filas].reverse().find((f) => !f.sin_valor);
          const nueva = cuadro[k].tipo === 'numerica' ? { desde: ult ? Number(ult.hasta) + 1 : 0, hasta: ult ? Number(ult.hasta) + 10 : 10, n: 0 } : { valor: '', n: 0 };
          filas.splice(filas.findIndex((f) => f.sin_valor), 0, nueva);
        } else {
          filas.splice(Number(t.dataset.i), 1);
        }
        pintarGuia();
      });
      // N cambia: las cantidades se reescalan manteniendo las proporciones.
      $('#s-n', caja).addEventListener('change', () => {
        const n = leerN();
        if (!Number.isInteger(n) || n < MIN_ENTREVISTAS || n > MAX_ENTREVISTAS || n === n0) return;
        cuadro = reescalar(cuadro, n);
        n0 = n;
        pintarGuia();
      });
      // R58.2: copiar la guía real. Lee la versión guardada (su estudio); sin guía cargada, apagado con el motivo.
      const copiar = /** @type {HTMLButtonElement} */ ($('#s-copiar', caja));
      const motivo = $('#s-copiar-motivo', caja);
      if (!idGuardado) motivo.textContent = 'Guardá el cuestionario para copiar la guía de su estudio.';
      else {
        api('GET', `/api/cuestionarios/${idGuardado}/guia-real`).then((/** @type {any} */ real) => {
          if (!real.disponible) { motivo.textContent = real.motivo; copiar.title = real.motivo; return; }
          copiar.disabled = false;
          motivo.textContent = `${real.casos} casos en el estudio.`;
          copiar.onclick = () => {
            cuadro = desdeReal(real.propiedades, cuadro, leerN());
            pintarGuia();
            const otros = Object.entries(real.propiedades).filter(([, p]) => /** @type {any} */ (p).otros > 0).map(([k]) => k);
            if (otros.length) toast(`En ${otros.join(', ')} se copiaron los valores más frecuentes; el resto se reparte entre ellos.`);
          };
        }).catch((e) => { motivo.textContent = /** @type {Error} */ (e).message; });
      }
    }
    $('#s-correr', caja).onclick = () => {
      const n = leerN();
      const semilla = Number(/** @type {HTMLInputElement} */ ($('#s-semilla', caja)).value);
      if (!Number.isInteger(n) || n < MIN_ENTREVISTAS || n > MAX_ENTREVISTAS) { toast(`Entre ${MIN_ENTREVISTAS} y ${MAX_ENTREVISTAS} entrevistas.`, 'err'); return; }
      if (!Number.isInteger(semilla)) { toast('La semilla es un número entero.', 'err'); return; }
      if (problemas().length) { toast(problemas()[0], 'err'); return; }
      let fijadas;
      try { fijadas = leerFijadas(/** @type {HTMLTextAreaElement} */ ($('#s-fijadas', caja)).value, S.def); } catch (e) { toast(/** @type {Error} */ (e).message, 'err'); return; }
      const guia = claves.length ? paraSimular(cuadro) : undefined;
      $('#s-estado', caja).textContent = 'Simulando…';
      setTimeout(() => {
        const t0 = performance.now();
        try {
          const res = correrSimulacion(S.def, { n, semilla, fijadas, guia });
          $('#s-informe', caja).innerHTML = htmlInforme(res, { ppm: S.simulacionPpm, spr: S.simulacionSpr, real });
          informe = res;
          $('#s-estado', caja).textContent = `${n} entrevistas en ${Math.round(performance.now() - t0)} ms.`;
          ultima = guia ? { n, semilla, fijadas, guia } : { n, semilla, fijadas };
          // R88.2: correr con otro cuadro reemplaza al guardado; viaja con el próximo Guardar (R88.3).
          if (claves.length) {
            // El cuadro viaja con el guardado del borrador: uno que el servidor rechazaría no se guarda, para no
            // bloquear el Guardar del cuestionario. Queda el anterior.
            const g = cuadroParaGuardar(cuadro, n);
            const problema = problemaCuadroGuardado(g);
            if (problema) toast(`La simulación corrió, pero este cuadro no se guarda con el borrador: ${problema}.`, 'err');
            else ctx.cuadroUsado(g);
            pintarEstadoCuadro();
          }
          S.simulacionN = n;
          $('#s-exportar', caja).hidden = false;
        } catch (e) { $('#s-estado', caja).textContent = ''; toast(/** @type {Error} */ (e).message, 'err'); }
      }, 20);
    };
    $$('[data-f]', caja).forEach((x) => {
      x.onclick = async () => {
        if (!ultima) return;
        // El servidor simula la versión guardada: lo que está en pantalla tiene que estar guardado.
        if (S.sucio || !(S.cuestionarioId ?? S.versionVista?.id)) {
          if (!confirm('La exportación usa la versión guardada. ¿Guardás el borrador ahora?')) return;
          if (!(await ctx.guardar())) return;
        }
        const id = S.cuestionarioId ?? S.versionVista.id;
        try {
          const blob = await api('POST', `/api/cuestionarios/${id}/simulacion`, { ...ultima, formato: x.dataset.f });
          const v = S.versionVista?.version ?? '';
          bajar(blob, `${S.estudioInfo?.codigo ?? 'estudio'}-v${v}-SIMULADO-${ultima.n}x${ultima.semilla}.${x.dataset.f}`);
        } catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
      };
    });
  });
}

/** @param {Blob} blob @param {string} nombre */
function bajar(blob, nombre) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = nombre;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

// ───────────────────────────── C59: links de prueba ─────────────────────────────

const ESTADO_LINK = { activo: 'Activo', vencido: 'Vencido', revocado: 'Revocado', tope: 'Llegó al tope' };

/** Una línea con los valores de guía, «clave: valor». @param {Record<string, any>} g */
const textoGuia = (g) => Object.entries(g ?? {}).map(([k, v]) => `${k}: ${v}`).join(' · ') || 'sin valores';

/**
 * R59.1, R59.5 y R59.7: crear links de prueba de la versión guardada, listarlos, ver y exportar sus
 * entrevistas, revocarlos, borrar sus entrevistas y duplicarlos con otra guía fijada.
 * @param {Ctx} ctx
 */
export async function linksPrueba(ctx) {
  const { S } = ctx;
  const claves = clavesGuia(S.def);
  await modal({ titulo: 'Links de prueba', ancho: 1000,
    cuerpo: `<p class="small muted">Cualquiera con el link recorre una <b>foto del borrador guardado</b>, sin usuario de INVOKE. Las entrevistas se guardan aparte: no son casos y no suman a cuotas, reportes ni exportaciones del estudio.</p>
      <details class="mb" id="l-nuevo"><summary><b>Nuevo link</b></summary>
        <div class="form-row form-row-auto mt"><div class="form-group"><label>Nombre</label><input type="text" class="finput" id="l-nombre" maxlength="120" placeholder="Cliente: revisión 1"></div>
          <div class="form-group"><label>Vence en (días)</label><input type="number" class="finput" id="l-dias" min="1" max="90" value="14"></div>
          <div class="form-group"><label>Tope de entrevistas</label><input type="number" class="finput" id="l-tope" min="1" max="1000" value="200"></div></div>
        ${claves.length ? `<p class="small muted mb-0">Guía fijada: lo que elijas acá no se pregunta al entrar ni se muestra. Lo que quede en «sin valor» lo elige quien prueba.</p>
          <div class="form-row form-row-auto" id="l-guia">${htmlSelectorGuia(claves, S.catalogo, {})}</div>` : ''}
        <div id="l-err"></div><div class="row"><button class="btn btn-orange btn-sm" id="l-crear">Crear link</button></div></details>
      <div class="row between mb"><label class="check-inline"><input type="checkbox" id="l-todos"> Ver también los de otras versiones del estudio</label>
        <button class="btn btn-orange btn-sm" id="l-otro" title="C78: con 14 días y 200 entrevistas; los que ya existen siguen andando">Generar otro link</button></div>
      <div id="l-nuevo-link"></div>
      <div id="l-lista"></div><div id="l-entrevistas" class="mt"></div>` },
  (caja) => {
    const id = () => S.cuestionarioId ?? S.versionVista?.id;
    /** @param {HTMLElement} donde */
    const guiaDe = (donde) => {
      /** @type {Record<string, string>} */ const g = {};
      $$('[data-guia]', donde).forEach((x) => { const v = /** @type {HTMLInputElement} */ (x).value; if (v !== '') g[x.dataset.guia ?? ''] = v; });
      return g;
    };
    /** @param {{token: string, ruta: string}} r */
    const mostrarToken = (r) => {
      const url = `${location.origin}${r.ruta}`;
      // R78.3: una sola vez, con copiar bien visible y el aviso de que no se recupera.
      $('#l-nuevo-link', caja).innerHTML = `<div class="alert alert-success mt mb"><b>Copiá el link ahora: después no se puede recuperar.</b>
        <div class="row mt"><input type="text" class="finput mono" id="l-url" readonly value="${esc(url)}" style="flex:1"><button class="btn btn-orange" id="l-copiar">📋 Copiar el link</button></div>
        <div class="small mt">INVOKE guarda solo una huella del link, no el link: ni vos ni un administrador lo van a poder volver a ver.
          Si lo perdés, generá otro. Los que ya mandaste siguen andando hasta que los revoques.</div></div>`;
      const campo = /** @type {HTMLInputElement} */ ($('#l-url', caja));
      campo.onfocus = () => campo.select();
      $('#l-copiar', caja).onclick = async () => {
        try { await navigator.clipboard.writeText(url); toast('Link copiado.', 'ok'); } catch { campo.select(); }
      };
    };
    const pintar = async () => {
      /** @type {any[]} */ let links;
      // R78.1: los de este cuestionario; con la casilla, los de todo el estudio.
      const todos = /** @type {HTMLInputElement} */ ($('#l-todos', caja)).checked;
      try {
        links = (todos || !id()) && S.estudio ? await api('GET', `/api/estudios/${S.estudio}/links-prueba`)
          : id() ? await api('GET', `/api/cuestionarios/${id()}/links-prueba`) : [];
      }
      catch (e) { toast(/** @type {Error} */ (e).message, 'err'); return; }
      $('#l-lista', caja).innerHTML = links.length ? `<table class="tabla-sim"><tr><th>Link</th><th>Estado</th><th>Vence</th><th>Borrador</th><th>Entrevistas</th><th></th></tr>
        ${links.map((l) => `<tr><td><b>${esc(l.nombre)}</b><div class="small muted">${esc(l.creado_por_nombre)} · ${esc(fechaHora(l.creado_en))}${l.guia_fija && Object.keys(l.guia_fija).length ? `<br>fijada: ${esc(textoGuia(l.guia_fija))}` : ''}</div></td>
          <td>${esc(/** @type {any} */ (ESTADO_LINK)[l.estado] ?? l.estado)}${l.revocado_en ? `<div class="small muted">por ${esc(l.revocado_por_nombre)}</div>` : ''}</td>
          <td class="small">${esc(fechaHora(l.vence_en))}</td><td class="small">v${l.version} · rev. ${l.revision}<br>${esc(fechaHora(l.borrador_en))}</td>
          <td class="small">${l.entrevistas} de ${l.tope}<br>${l.en_curso} en curso · ${l.completas} completas · ${l.abandonadas} abandonadas</td>
          <td><div class="row small"><button class="btn btn-outline btn-sm" data-ver="${l.id}">Ver</button>
            <button class="btn btn-outline btn-sm" data-x="${l.id}" data-f="xlsx">Excel</button><button class="btn btn-outline btn-sm" data-x="${l.id}" data-f="csv">CSV</button><button class="btn btn-outline btn-sm" data-x="${l.id}" data-f="sav">SPSS</button>
            <button class="btn btn-outline btn-sm" data-dup="${l.id}">Duplicar</button>
            ${l.revocado_en ? '' : `<button class="btn btn-outline btn-sm btn-del" data-rev="${l.id}">Revocar</button>`}
            ${l.entrevistas ? `<button class="btn btn-outline btn-sm btn-del" data-borrar="${l.id}">Borrar entrevistas</button>` : ''}</div></td></tr>`).join('')}</table>`
        : `<div class="empty-state">Todavía no hay links de prueba ${todos ? 'para este estudio' : 'de este cuestionario'}.</div>`;
      $$('[data-ver]', caja).forEach((x) => { x.onclick = () => verEntrevistas(Number(x.dataset.ver)); });
      $$('[data-x]', caja).forEach((x) => {
        x.onclick = async () => {
          const l = links.find((y) => y.id === Number(x.dataset.x));
          const codigo = S.estudioInfo?.codigo ?? 'estudio';
          try { await descargar(`/api/links-prueba/${x.dataset.x}/exportar?formato=${x.dataset.f}`, `${codigo}-v${l.version}-PRUEBA-${l.id}.${x.dataset.f}`); }
          catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
        };
      });
      $$('[data-rev]', caja).forEach((x) => {
        x.onclick = async () => {
          if (!confirm('¿Revocar el link? Deja de abrir enseguida, también para quien está a mitad de una entrevista.')) return;
          try { await api('POST', `/api/links-prueba/${x.dataset.rev}/revocar`); await pintar(); } catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
        };
      });
      $$('[data-borrar]', caja).forEach((x) => {
        x.onclick = async () => {
          if (!confirm('¿Borrar todas las entrevistas de prueba de este link? No se pueden recuperar.')) return;
          try { const r = await api('DELETE', `/api/links-prueba/${x.dataset.borrar}/entrevistas`); toast(`${r.borradas} entrevistas borradas.`, 'ok'); $('#l-entrevistas', caja).innerHTML = ''; await pintar(); }
          catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
        };
      });
      $$('[data-dup]', caja).forEach((x) => { x.onclick = () => duplicar(links.find((y) => y.id === Number(x.dataset.dup))); });
    };
    /** @param {number} linkId */
    const verEntrevistas = async (linkId) => {
      try {
        const { link, entrevistas } = await api('GET', `/api/links-prueba/${linkId}/entrevistas`);
        $('#l-entrevistas', caja).innerHTML = `<h4>Entrevistas de «${esc(link.nombre)}»</h4>${entrevistas.length ? `<table class="tabla-sim"><tr><th>#</th><th>Estado</th><th>Guía</th><th>Respuestas</th><th>Inicio</th></tr>
          ${entrevistas.map((/** @type {any} */ e, /** @type {number} */ i) => `<tr><td>${i + 1}</td><td>${esc(e.estado)}${e.fin != null ? ` · fin ${esc(e.fin)}` : e.pantalla ? ` · en ${esc(e.pantalla)}` : ''}${e.rama ? `<br><span class="small muted">rama ${esc(e.rama)}</span>` : ''}</td>
            <td class="small">${esc(textoGuia(e.guia))}</td><td class="small mono">${Object.entries(e.respuestas).map(([k, v]) => `${esc(k)}=${esc(JSON.stringify(v))}`).join('<br>') || '—'}</td>
            <td class="small">${esc(fechaHora(e.iniciada_en))}</td></tr>`).join('')}</table>` : '<p class="muted">Sin entrevistas.</p>'}`;
      } catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
    };
    /** R59.7: la misma foto con otra guía fijada. @param {any} l */
    const duplicar = (l) => {
      $('#l-entrevistas', caja).innerHTML = `<h4>Duplicar «${esc(l.nombre)}»</h4><p class="small muted">La misma foto del borrador (rev. ${l.revision}) con otra guía fijada y un link nuevo.</p>
        <div class="form-row form-row-auto"><div class="form-group"><label>Nombre</label><input type="text" class="finput" id="d-nombre" maxlength="120" value="${esc(l.nombre)} (copia)"></div>
          <div class="form-group"><label>Vence en (días)</label><input type="number" class="finput" id="d-dias" min="1" max="90" value="14"></div>
          <div class="form-group"><label>Tope</label><input type="number" class="finput" id="d-tope" min="1" max="1000" value="${l.tope}"></div></div>
        ${claves.length ? `<div class="form-row form-row-auto" id="d-guia">${htmlSelectorGuia(claves, S.catalogo, l.guia_fija ?? {})}</div>` : ''}
        <div class="row"><button class="btn btn-orange btn-sm" id="d-crear">Crear el duplicado</button></div><div id="d-link"></div>`;
      $('#d-crear', caja).onclick = async () => {
        try {
          const r = await api('POST', `/api/links-prueba/${l.id}/duplicar`, { nombre: /** @type {HTMLInputElement} */ ($('#d-nombre', caja)).value,
            dias: Number(/** @type {HTMLInputElement} */ ($('#d-dias', caja)).value), tope: Number(/** @type {HTMLInputElement} */ ($('#d-tope', caja)).value),
            guia_fija: claves.length ? guiaDe($('#d-guia', caja)) : {} });
          /** @type {HTMLDetailsElement} */ ($('#l-nuevo', caja)).open = true;
          mostrarToken(r);
          $('#l-entrevistas', caja).innerHTML = '';
          await pintar();
        } catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
      };
    };
    /** @param {{nombre: string, dias: number, tope: number, guia_fija: Record<string, string>}} datos */
    const crear = async (datos) => {
      $('#l-err', caja).innerHTML = '';
      // La foto es del borrador guardado: lo que está en pantalla tiene que estar guardado.
      if (S.sucio || !id()) {
        if (!confirm('El link lleva una foto del borrador guardado. ¿Guardás ahora?')) return;
        if (!(await ctx.guardar())) return;
      }
      try {
        // R78.5: uno nuevo no revoca los anteriores.
        const r = await api('POST', `/api/cuestionarios/${id()}/links-prueba`, datos);
        mostrarToken(r);
        await pintar();
      } catch (e) {
        // Un borrador que no se podría publicar no se comparte: se dice qué falla.
        $('#l-err', caja).innerHTML = `<div class="alert alert-error">${esc(/** @type {Error} */ (e).message)}</div>`;
        /** @type {HTMLDetailsElement} */ ($('#l-nuevo', caja)).open = true;
      }
    };
    $('#l-crear', caja).onclick = () => crear({
      nombre: /** @type {HTMLInputElement} */ ($('#l-nombre', caja)).value,
      dias: Number(/** @type {HTMLInputElement} */ ($('#l-dias', caja)).value), tope: Number(/** @type {HTMLInputElement} */ ($('#l-tope', caja)).value),
      guia_fija: claves.length ? guiaDe($('#l-guia', caja)) : {} });
    // R78.2: otro, en un clic.
    $('#l-otro', caja).onclick = () => crear({ nombre: `Prueba ${fechaHora(new Date())}`, dias: 14, tope: 200, guia_fija: {} });
    $('#l-todos', caja).onchange = () => { pintar(); };
    pintar();
  });
}

// ───────────────────────────── C39: el documento ─────────────────────────────

/**
 * R39.1: el documento de la versión guardada, en Word o listo para imprimir como PDF. C82: con `desde`, lleva al
 * final el anexo de lo que cambió desde esa versión (la misma comparación que «Comparar con…»).
 * @param {Ctx} ctx @param {'docx'|'html'} formato @param {number} [desde] el número de versión
 */
export async function documento(ctx, formato, desde) {
  const { S } = ctx;
  if (S.sucio) {
    if (!confirm('El documento sale de la versión guardada. ¿Guardás el borrador ahora?')) return;
    if (!(await ctx.guardar())) return;
  }
  const id = S.cuestionarioId ?? S.versionVista?.id;
  if (!id) { toast('Guardá el cuestionario primero.', 'err'); return; }
  const codigo = S.estudioInfo?.codigo ?? 'cuestionario';
  const v = S.versionVista?.version ?? '';
  const docx = pedidoDocumento(id, 'docx', codigo, v, desde), html = pedidoDocumento(id, 'html', codigo, v, desde);
  try {
    if (formato === 'docx') { await descargar(docx.url, docx.nombre); return; }
    // El HTML se pide con la sesión y se abre aparte, con su botón para imprimir o guardar como PDF.
    const blob = await api('GET', html.url);
    const url = URL.createObjectURL(blob);
    if (!window.open(url, '_blank')) bajar(blob, html.nombre);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (e) { toast(/** @type {Error} */ (e).message, 'err'); }
}

/**
 * C82 (R82.1): el documento con un anexo al final de lo que cambió desde otra versión del estudio. Se elige la
 * versión y el formato; si la versión no existe, el servidor lo rechaza y el mensaje sale en un aviso.
 * Con cambios sin guardar se guarda antes de armar la lista: si lo abierto es una publicada vN, el guardado
 * abre vN+1, que es la que se exporta, y vN tiene que poder elegirse como «desde».
 * @param {Ctx} ctx
 */
export async function documentoConCambios(ctx) {
  const { S } = ctx;
  if (S.sucio) {
    if (!confirm('El documento sale de la versión guardada. ¿Guardás el borrador ahora?')) return;
    if (!(await ctx.guardar())) return;
  }
  const id = S.cuestionarioId ?? S.versionVista?.id;
  const otras = versionesParaAnexo(S.versiones ?? [], id);
  if (!otras.length) { toast('El estudio no tiene otra versión para comparar.'); return; }
  const r = await modal({ titulo: 'Documento con cambios…', ancho: 520,
    cuerpo: `<div class="form-group"><label>Cambios desde la versión</label><select class="fselect" id="dc-version">${otras.map((v) =>
      `<option value="${v.version}">v${v.version} · ${v.publicado_en ? `publicada ${esc(fechaHora(v.publicado_en))}` : 'borrador'}</option>`).join('')}</select></div>
      <div class="field-hint">El documento de la versión guardada lleva al final un anexo con lo mismo que muestra «Comparar con…» entre esa versión y esta.</div>`,
    pie: '<button class="btn btn-ghost" id="dc-docx">Documento Word</button><button class="btn btn-orange" id="dc-pdf">Descargar PDF</button>' },
  (caja, cerrar) => {
    const version = () => Number(/** @type {HTMLSelectElement} */ ($('#dc-version', caja)).value);
    $('#dc-docx', caja).onclick = () => cerrar({ formato: 'docx', desde: version() });
    $('#dc-pdf', caja).onclick = () => cerrar({ formato: 'html', desde: version() });
  });
  if (!r) return;
  await documento(ctx, r.formato, r.desde);
}
