// @ts-check
/**
 * Editor gráfico de cuestionarios (ADR-006). Produce y consume el mismo JSON
 * que ejecuta el puesto: no hay un formato intermedio. La vista previa corre
 * el motor real (motor.js), así que lo que se ve acá es lo que ve el encuestador.
 */
import { $, $$, api, barraLateral, crearFiltro, descargar, encabezado, esc, exigir, fechaHora, modal, salir, toast } from './comun.js';
import { resaltar } from './filtro.js';
import { Motor } from './motor.js';
import { variables } from './expresiones.js';
import { buscarPropiedades, buscarVariables, insertar, refGuia, refVariable, variablesDelCuestionario } from './referencias.js';
import { montarArmador } from './armador.js';
import { operandos } from './condiciones.js';

/** @type {any} */
const S = { yo: null, estudios: [], estudio: null, def: null, sel: null, versiones: [], previa: { respuestas: {}, pantalla: null }, catalogo: [], ultimaOpcion: null,
  /** @type {Record<string, any>} los armadores de condiciones del formulario abierto (C14) */ arm: {}, reglas: [], validaciones: [] };
S.yo = await exigir(['administrador', 'investigador']);
S.estudios = await api('GET', '/api/estudios');
// C13: las propiedades activas del catálogo, para «Insertar propiedad de guía» y la vista previa.
S.catalogo = await api('GET', '/api/propiedades?activas=1');
pintarMarco();

function nuevoCuestionario() {
  return { formato: 1, id: 'cuestionario', nombre: 'Nuevo cuestionario', presentacion: { texto: 'Buenas tardes, le llamo de Equipos Consultores…' },
    bloques: [{ id: 'B1', pantallas: [{ id: 'S1', preguntas: [{ id: 'P1', tipo: 'simple', texto: 'Pregunta', opciones: [{ codigo: '1', texto: 'Sí' }, { codigo: '2', texto: 'No' }] }] }] }] };
}

function pintarMarco() {
  $('#app').innerHTML = barraLateral(S.yo, [{ id: 'editor', icono: '✏️', texto: 'Editor', seccion: 'Cuestionario' }], 'editor') + '<main class="main" id="main"></main>';
  $('#salir').onclick = salir;
  $('#main').innerHTML = encabezado('Editor', 'de cuestionario', 'El JSON que se guarda acá es la fuente de verdad y el formato de ejecución.') +
    `<div class="card mb"><div class="card-body row between">
      <div class="row"><select class="fselect" id="estudio" style="width:auto"><option value="">Elegí un estudio…</option>${S.estudios.map((/** @type {any} */ e) =>
        `<option value="${e.id}">${esc(e.codigo)} · ${esc(e.nombre)}</option>`).join('')}</select><span id="version" class="small muted"></span></div>
      <div class="row"><button class="btn btn-outline btn-sm" id="importar">Importar JSON</button><button class="btn btn-outline btn-sm" id="exportar">Exportar JSON</button>
        <button class="btn btn-outline btn-sm" id="json">Ver JSON</button><button class="btn btn-dark btn-sm" id="guardar" disabled>Guardar borrador</button>
        <button class="btn btn-orange btn-sm" id="publicar" disabled>Publicar</button></div></div></div>
    <div id="errores"></div><div class="editor" id="editor"></div>`;
  $('#estudio').onchange = () => cargar(Number($('#estudio').value));
  $('#guardar').onclick = guardar;
  $('#publicar').onclick = publicar;
  $('#json').onclick = verJson;
  $('#exportar').onclick = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(S.def, null, 2)], { type: 'application/json' }));
    a.download = `${S.def?.id || 'cuestionario'}.json`;
    a.click();
  };
  $('#importar').onclick = () => {
    const i = document.createElement('input');
    i.type = 'file'; i.accept = '.json,application/json';
    i.onchange = async () => { try { S.def = JSON.parse(await /** @type {any} */ (i.files)[0].text()); S.sel = null; pintarEditor(); } catch { toast('JSON inválido.', 'err'); } };
    i.click();
  };
}

/** @param {number} estudioId */
async function cargar(estudioId) {
  S.estudio = estudioId;
  if (!estudioId) return;
  S.versiones = await api('GET', `/api/estudios/${estudioId}/cuestionarios`);
  const ultima = S.versiones[0];
  S.def = ultima ? (await api('GET', `/api/cuestionarios/${ultima.id}`)).definicion : nuevoCuestionario();
  $('#version').textContent = ultima ? `v${ultima.version} · ${ultima.publicado_en ? 'publicada ' + fechaHora(ultima.publicado_en) : 'borrador'}` : 'sin versiones';
  $('#guardar').disabled = false;
  $('#publicar').disabled = false;
  S.sel = { tipo: 'cuestionario' };
  pintarEditor();
}

// ───────────────────────────── estructura ─────────────────────────────

/** Ubica pantalla y pregunta por id. @param {string} pid */
function pantallaPorId(pid) {
  for (const b of S.def.bloques) for (const p of b.pantallas) if (p.id === pid) return { b, p };
  return null;
}

function pintarEditor() {
  const d = S.def;
  $('#editor').innerHTML = `<div class="card"><div class="card-header"><span class="card-header-title">Estructura</span>
      <button class="btn btn-outline btn-sm" id="mas-bloque">+ Bloque</button></div>
      <div class="card-body filtro-arbol">${filtroArbol().barra()}</div><div class="card-body arbol" id="arbol"></div></div>
    <div class="card"><div class="card-body" id="props"></div></div>
    <div class="card ed-preview"><div class="card-header"><span class="card-header-title">Vista previa</span><button class="btn btn-outline btn-sm" id="reiniciar">Reiniciar</button></div>
      <div class="card-body" id="previa"></div></div>`;
  pintarArbol();
  $('#mas-bloque').onclick = () => { S.def.bloques.push({ id: idLibre('B'), pantallas: [{ id: idLibre('S'), preguntas: [] }] }); pintarEditor(); };
  $('#reiniciar').onclick = () => { S.previa = { respuestas: {}, pantalla: null }; pintarPrevia(); };
  pintarPropiedades();
  pintarPrevia();
}

/**
 * C15: el filtro de la estructura. Busca en la variable y el texto de cada pregunta, pero no oculta
 * la estructura: deja las pantallas que tienen alguna coincidencia, enteras y dentro de su bloque,
 * con la coincidencia resaltada (las demás preguntas de esa pantalla quedan atenuadas).
 */
function filtroArbol() {
  return S.fArbol ||= crearFiltro({ id: 'editor-estructura', placeholder: 'Buscar por variable o texto de la pregunta',
    buscarEn: (/** @type {any} */ x) => [x.q.id, x.q.texto], alCambiar: () => pintarArbol() });
}

function pintarArbol() {
  const d = S.def, f = filtroArbol(), buscado = f.estado.texto;
  const todas = d.bloques.flatMap((/** @type {any} */ b) => b.pantallas.flatMap((/** @type {any} */ p) => p.preguntas.map((/** @type {any} */ q) => ({ q }))));
  const halladas = new Set(f.aplicar(todas).map((x) => x.q));
  const activo = f.activo();
  const marca = (/** @type {unknown} */ t) => activo ? resaltar(String(t ?? ''), buscado, esc) : esc(t);
  const bloques = d.bloques.map((/** @type {any} */ b, /** @type {number} */ bi) => ({ b, bi,
    ps: b.pantallas.filter((/** @type {any} */ p) => !activo || p.preguntas.some((/** @type {any} */ q) => halladas.has(q))) }))
    .filter((/** @type {any} */ x) => !activo || x.ps.length);
  const pregunta = (/** @type {any} */ p, /** @type {any} */ q) => {
    const fuera = activo && !halladas.has(q);
    const texto = activo && !fuera && q.texto ? `<span class="preg-texto">${marca(q.texto)}</span>` : '';
    return `<button class="item preg ${S.sel?.pregunta === q.id ? 'activo' : ''} ${fuera ? 'fuera' : ''}" data-pantalla="${esc(p.id)}" data-pregunta="${esc(q.id)}">${fuera ? esc(q.id) : marca(q.id)} · ${esc(q.tipo)}${texto}</button>`;
  };
  $('#arbol').innerHTML = `<button class="item ${S.sel?.tipo === 'cuestionario' ? 'activo' : ''}" data-sel="cuestionario">📄 ${esc(d.nombre)}</button>` +
    (activo && !bloques.length ? f.vacio() : bloques.map(({ b, bi, ps }) => `<div class="bloque"><div class="b-titulo"><span>Bloque ${esc(b.id)}${b.aleatorizar ? ' 🔀' : ''}</span>
      <span><button class="btn btn-outline btn-sm" data-bloque="${bi}">⚙</button> <button class="btn btn-outline btn-sm" data-mas-pantalla="${bi}">+ Pantalla</button></span></div>
      ${ps.map((/** @type {any} */ p) => `<button class="item ${S.sel?.pantalla === p.id && !S.sel?.pregunta ? 'activo' : ''}" data-pantalla="${esc(p.id)}">▸ ${esc(p.id)}${p.mostrar_si ? ' ⓘ' : ''}</button>
        ${p.preguntas.map((/** @type {any} */ q) => pregunta(p, q)).join('')}`).join('')}</div>`).join(''));
  const arbol = $('#arbol');
  $('[data-sel=cuestionario]', arbol).onclick = () => { S.sel = { tipo: 'cuestionario' }; pintarEditor(); };
  $$('[data-pantalla]', arbol).forEach((b) => { b.onclick = () => { S.sel = { tipo: b.dataset.pregunta ? 'pregunta' : 'pantalla', pantalla: b.dataset.pantalla, pregunta: b.dataset.pregunta }; pintarEditor(); }; });
  $$('[data-bloque]', arbol).forEach((b) => { b.onclick = () => { S.sel = { tipo: 'bloque', bloque: Number(b.dataset.bloque) }; pintarEditor(); }; });
  $$('[data-mas-pantalla]', arbol).forEach((b) => {
    b.onclick = () => {
      const id = idLibre('S');
      S.def.bloques[Number(b.dataset.masPantalla)].pantallas.push({ id, preguntas: [] });
      S.sel = { tipo: 'pantalla', pantalla: id };
      pintarEditor();
    };
  });
}

/** @param {string} prefijo */
function idLibre(prefijo) {
  const usados = new Set(JSON.stringify(S.def).match(/"id":"[^"]+"/g)?.map((x) => x.slice(6, -1)) ?? []);
  for (let i = 1; ; i++) if (!usados.has(`${prefijo}${i}`)) return `${prefijo}${i}`;
}

// ───────────────────────────── propiedades ─────────────────────────────

/** @param {string} k @param {string} etq @param {any} v @param {string} [tipo] */
const inp = (k, etq, v, tipo = 'text') => `<div class="form-group"><label>${etq}</label>${tipo === 'area'
  ? `<textarea class="finput" data-k="${k}">${esc(v ?? '')}</textarea>` : `<input type="${tipo}" data-k="${k}" value="${esc(v ?? '')}" />`}</div>`;
/**
 * Campo de texto que admite referencias (C13): al lado, las dos acciones que las pegan escritas bien.
 * @param {string} k @param {string} etq @param {any} v
 */
const inpRef = (k, etq, v) => `<div class="form-group"><div class="row between"><label>${etq}</label>${accionesRef(`[data-k="${k}"]`)}</div>
  <textarea class="finput" data-k="${k}">${esc(v ?? '')}</textarea></div>`;
/** @param {string} destino selector del campo, u «opcion» para la última opción enfocada */
const accionesRef = (destino) => `<span class="ins-ref"><button type="button" class="btn btn-ghost btn-sm" data-ins="guia" data-para="${esc(destino)}"
  title="Elegí una propiedad del catálogo: se pega {guia.clave} donde está el cursor">+ Propiedad de guía</button><button type="button" class="btn btn-ghost btn-sm"
  data-ins="var" data-para="${esc(destino)}" title="Elegí una variable del cuestionario: se pega {VARIABLE} o {VARIABLE.texto}">+ Respuesta</button></span>`;
/** @param {string} k @param {string} etq @param {boolean} v */
const chk = (k, etq, v) => `<label class="check-inline mb"><input type="checkbox" data-k="${k}" ${v ? 'checked' : ''} /> ${etq}</label> `;

// ───────────────────────────── condiciones (C14) ─────────────────────────────

/** Los operandos del armador: las preguntas del cuestionario, el catálogo activo y las reservadas. */
const operandosEditor = () => operandos(S.def, S.catalogo);

/** Lugar para un armador; se monta con montarCondiciones después de pintar el formulario. @param {string} k @param {string} etq */
const condicion = (k, etq = 'Mostrar solo si') => `<div class="form-group"><label>${etq}</label><div data-armador="${k}"></div></div>`;

/** Monta los armadores de los lugares pintados con condicion(). @param {HTMLElement} c @param {Record<string, unknown>} exprs */
function montarCondiciones(c, exprs) {
  S.arm = {};
  const ops = operandosEditor();
  for (const [k, expr] of Object.entries(exprs)) {
    const caja = $(`[data-armador="${k}"]`, c);
    if (caja) S.arm[k] = montarArmador(caja, { expr, operandos: ops, vacio: 'Sin condición: se muestra siempre.' });
  }
}

/** Copia la condición del armador al objeto, o la borra si no hay. @param {any} obj @param {string} k @param {string} [armador] */
function leerCondicion(obj, k, armador = k) {
  const r = S.arm[armador]?.valor();
  if (!r) return;
  if (!r.ok) throw new Error(r.error);
  if (r.expr === undefined || r.expr === null) delete obj[k];
  else obj[k] = r.expr;
}

/** Las reglas del flujo, cada una con su armador: «si … ir a / terminar con». @param {HTMLElement} c */
function pintarReglas(c) {
  const caja = $('#reglas', c);
  const pantallas = S.def.bloques.flatMap((/** @type {any} */ b) => b.pantallas.map((/** @type {any} */ x) => x.id));
  caja.innerHTML = S.reglas.map((/** @type {any} */ r, i) => `<div class="regla" data-regla="${i}"><div class="row between"><b class="small">Regla ${i + 1}</b>
      <span>${i ? `<button type="button" class="btn btn-ghost btn-sm" data-subir="${i}" title="Antes">↑</button>` : ''}<button type="button" class="btn btn-ghost btn-sm" data-quitar-regla="${i}" title="Quitar la regla">×</button></span></div>
    <div class="small muted">Si se cumple</div><div data-armador="regla-${i}"></div>
    <div class="row mt"><span class="small muted">entonces</span><select class="fselect" data-destino="${i}" style="width:auto">
      <option value="ir_a" ${r.fin === undefined ? 'selected' : ''}>ir a la pantalla</option><option value="fin" ${r.fin !== undefined ? 'selected' : ''}>terminar con la disposición</option></select>
      ${r.fin === undefined ? `<select class="fselect" data-ir-a="${i}" style="width:auto">${pantallas.map((/** @type {string} */ x) => `<option ${x === r.ir_a ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select>`
        : `<input type="number" data-fin="${i}" value="${esc(r.fin)}" style="width:90px" title="Código de disposición de encuesta (por ejemplo, 20 filtrada)" />`}</div></div>`).join('')
    || '<div class="muted small">Sin reglas: después de esta pantalla viene la siguiente.</div>';
  const ops = operandosEditor();
  S.reglas.forEach((/** @type {any} */ r, i) => { S.arm[`regla-${i}`] = montarArmador($(`[data-armador="regla-${i}"]`, caja), { expr: r.si, operandos: ops, vacio: 'Sin condición: la regla se aplica siempre.' }); });
  const sincronizar = () => { S.reglas.forEach((/** @type {any} */ r, i) => { const e = S.arm[`regla-${i}`]?.borrador(); if (e === undefined) delete r.si; else r.si = e; }); };
  $$('[data-quitar-regla]', caja).forEach((b) => { b.onclick = () => { sincronizar(); S.reglas.splice(Number(b.dataset.quitarRegla), 1); pintarReglas(c); }; });
  $$('[data-subir]', caja).forEach((b) => { b.onclick = () => { sincronizar(); const i = Number(b.dataset.subir); [S.reglas[i - 1], S.reglas[i]] = [S.reglas[i], S.reglas[i - 1]]; pintarReglas(c); }; });
  $$('[data-destino]', caja).forEach((x) => {
    x.onchange = () => {
      sincronizar();
      const r = S.reglas[Number(x.dataset.destino)];
      if (x.value === 'fin') { delete r.ir_a; r.fin = 20; } else { delete r.fin; r.ir_a = pantallas[0]; }
      pintarReglas(c);
    };
  });
  $$('[data-ir-a]', caja).forEach((x) => { x.onchange = () => { S.reglas[Number(x.dataset.irA)].ir_a = x.value; }; });
  $$('[data-fin]', caja).forEach((x) => { x.oninput = () => { S.reglas[Number(x.dataset.fin)].fin = x.value === '' ? undefined : Number(x.value); }; });
  $('#mas-regla', c).onclick = () => { sincronizar(); S.reglas.push({ ir_a: pantallas[0] }); pintarReglas(c); };
}

/** Las validaciones de la pantalla: «es un error si … » y el mensaje. @param {HTMLElement} c */
function pintarValidaciones(c) {
  const caja = $('#validaciones', c);
  caja.innerHTML = S.validaciones.map((/** @type {any} */ v, i) => `<div class="regla"><div class="row between"><b class="small">Validación ${i + 1}</b>
      <button type="button" class="btn btn-ghost btn-sm" data-quitar-val="${i}" title="Quitar la validación">×</button></div>
    <div class="small muted">Es un error si se cumple</div><div data-armador="val-${i}"></div>
    <div class="form-group mt"><label>Mensaje para el encuestador</label><input type="text" data-error-val="${i}" value="${esc(v.error ?? '')}" /></div></div>`).join('')
    || '<div class="muted small">Sin validaciones de pantalla.</div>';
  const ops = operandosEditor();
  S.validaciones.forEach((/** @type {any} */ v, i) => { S.arm[`val-${i}`] = montarArmador($(`[data-armador="val-${i}"]`, caja), { expr: v.si, operandos: ops, vacio: 'Armá la combinación de respuestas que no se acepta.' }); });
  const sincronizar = () => { S.validaciones.forEach((/** @type {any} */ v, i) => { v.si = S.arm[`val-${i}`]?.borrador(); }); };
  $$('[data-quitar-val]', caja).forEach((b) => { b.onclick = () => { sincronizar(); S.validaciones.splice(Number(b.dataset.quitarVal), 1); pintarValidaciones(c); }; });
  $$('[data-error-val]', caja).forEach((x) => { x.oninput = () => { S.validaciones[Number(x.dataset.errorVal)].error = x.value; }; });
  $('#mas-val', c).onclick = () => { sincronizar(); S.validaciones.push({ error: '' }); pintarValidaciones(c); };
}

/** Lee reglas y validaciones de sus armadores. @param {any} p */
function leerFlujoYValidaciones(p) {
  const reglas = S.reglas.map((/** @type {any} */ r, i) => {
    const out = /** @type {any} */ ({});
    leerCondicion(out, 'si', `regla-${i}`);
    if (r.fin !== undefined) {
      if (!Number.isInteger(r.fin)) throw new Error(`regla ${i + 1}: falta el código de disposición`);
      out.fin = r.fin;
    } else out.ir_a = r.ir_a;
    return out;
  });
  const vals = S.validaciones.map((/** @type {any} */ v, i) => {
    const out = /** @type {any} */ ({});
    leerCondicion(out, 'si', `val-${i}`);
    if (out.si === undefined) throw new Error(`validación ${i + 1}: falta la condición`);
    if (!v.error?.trim()) throw new Error(`validación ${i + 1}: falta el mensaje`);
    return { si: out.si, error: v.error.trim() };
  });
  if (reglas.length) p.siguiente = reglas; else delete p.siguiente;
  if (vals.length) p.validaciones = vals; else delete p.validaciones;
}

function pintarPropiedades() {
  const c = $('#props');
  const s = S.sel;
  if (!s) { c.innerHTML = '<div class="empty-state">Elegí un elemento de la estructura.</div>'; return; }
  if (s.tipo === 'cuestionario') {
    c.innerHTML = `<div class="card-header-title mb">Cuestionario</div>${inp('id', 'Identificador', S.def.id)}${inp('nombre', 'Nombre', S.def.nombre)}
      ${inpRef('presentacion.texto', 'Presentación (speech inicial)', S.def.presentacion?.texto)}${inpRef('presentacion.ayuda', 'Ayuda de la presentación', S.def.presentacion?.ayuda)}
      ${AYUDA_REF}<button class="btn btn-dark btn-sm mt" id="aplicar">Aplicar</button>`;
    enlazarReferencias(c);
    $('#aplicar').onclick = () => {
      S.def.id = $('[data-k=id]', c).value.trim(); S.def.nombre = $('[data-k=nombre]', c).value.trim();
      S.def.presentacion = { texto: $('[data-k="presentacion.texto"]', c).value, ayuda: $('[data-k="presentacion.ayuda"]', c).value || undefined };
      pintarEditor();
    };
    return;
  }
  if (s.tipo === 'bloque') {
    const b = S.def.bloques[s.bloque];
    c.innerHTML = `<div class="card-header-title mb">Bloque</div>${inp('id', 'Identificador', b.id)}${chk('aleatorizar', 'Aleatorizar el orden de sus pantallas', b.aleatorizar)}
      ${condicion('mostrar_si')}<div class="row"><button class="btn btn-dark btn-sm" id="aplicar">Aplicar</button><button class="btn btn-outline btn-sm btn-del" id="borrar">Borrar bloque</button></div>`;
    montarCondiciones(c, { mostrar_si: b.mostrar_si });
    $('#aplicar').onclick = () => intentar(() => { leerCondicion(b, 'mostrar_si'); b.id = $('[data-k=id]', c).value.trim(); b.aleatorizar = $('[data-k=aleatorizar]', c).checked || undefined; });
    $('#borrar').onclick = () => { if (S.def.bloques.length > 1) { S.def.bloques.splice(s.bloque, 1); S.sel = null; pintarEditor(); } };
    return;
  }
  const loc = pantallaPorId(s.pantalla);
  if (!loc) return;
  const p = loc.p;
  if (s.tipo === 'pantalla') {
    c.innerHTML = `<div class="card-header-title mb">Pantalla</div>${inp('id', 'Identificador', p.id)}${inpRef('texto', 'Speech', p.texto)}${inpRef('ayuda', 'Ayuda', p.ayuda)}
      ${AYUDA_REF}${condicion('mostrar_si')}
      <div class="form-group"><label>Flujo (reglas en orden; la primera que aplica gana)</label><div id="reglas"></div>
        <button type="button" class="btn btn-outline btn-sm" id="mas-regla">+ Regla</button></div>
      <div class="form-group"><label>Validaciones de pantalla</label><div id="validaciones"></div>
        <button type="button" class="btn btn-outline btn-sm" id="mas-val">+ Validación</button></div>
      <div class="row"><button class="btn btn-dark btn-sm" id="aplicar">Aplicar</button><button class="btn btn-outline btn-sm" id="mas-preg">+ Pregunta</button>
        <button class="btn btn-outline btn-sm btn-del" id="borrar">Borrar pantalla</button></div>`;
    enlazarReferencias(c);
    montarCondiciones(c, { mostrar_si: p.mostrar_si });
    S.reglas = structuredClone(p.siguiente ?? []);
    S.validaciones = structuredClone(p.validaciones ?? []);
    pintarReglas(c);
    pintarValidaciones(c);
    $('#aplicar').onclick = () => intentar(() => {
      const viejo = p.id;
      leerCondicion(p, 'mostrar_si');
      leerFlujoYValidaciones(p);
      p.id = $('[data-k=id]', c).value.trim(); p.texto = $('[data-k=texto]', c).value || undefined; p.ayuda = $('[data-k=ayuda]', c).value || undefined;
      if (viejo !== p.id) S.sel.pantalla = p.id;
    });
    $('#mas-preg').onclick = () => { const id = idLibre('P'); p.preguntas.push({ id, tipo: 'simple', texto: '', opciones: [{ codigo: '1', texto: 'Opción 1' }] }); S.sel = { tipo: 'pregunta', pantalla: p.id, pregunta: id }; pintarEditor(); };
    $('#borrar').onclick = () => { if (loc.b.pantallas.length > 1) { loc.b.pantallas.splice(loc.b.pantallas.indexOf(p), 1); S.sel = null; pintarEditor(); } };
    return;
  }
  const q = p.preguntas.find((/** @type {any} */ x) => x.id === s.pregunta);
  if (!q) return;
  const conOpciones = ['simple', 'multiple', 'grilla'].includes(q.tipo);
  c.innerHTML = `<div class="card-header-title mb">Pregunta</div><div class="form-row">${inp('id', 'Variable', q.id)}
      <div class="form-group"><label>Tipo</label><select class="fselect" data-k="tipo">${['simple', 'multiple', 'grilla', 'texto', 'numero', 'fecha', 'hora', 'codigo', 'formula']
        .map((t) => `<option ${t === q.tipo ? 'selected' : ''}>${t}</option>`).join('')}</select></div></div>
    ${inpRef('texto', 'Texto', q.texto)}${inpRef('ayuda', 'Ayuda', q.ayuda)}${AYUDA_REF}${chk('obligatoria', 'Obligatoria', q.obligatoria !== false)}
    ${conOpciones ? `${chk('aleatorizar_opciones', 'Aleatorizar opciones', q.aleatorizar_opciones)}<div class="form-group"><div class="row between"><label>${q.tipo === 'grilla' ? 'Columnas' : 'Opciones'} (código · texto · otro · exclusiva · fija)</label>${accionesRef('opcion')}</div><div id="ops">
      ${(q.opciones ?? []).map((/** @type {any} */ o) => filaOpcion(o)).join('')}</div><button class="btn btn-outline btn-sm" id="mas-op">+ Opción</button></div>` : ''}
    ${q.tipo === 'multiple' ? `<div class="form-row">${inp('min_respuestas', 'Mínimo', q.min_respuestas, 'number')}${inp('max_respuestas', 'Máximo', q.max_respuestas, 'number')}</div>` : ''}
    ${q.tipo === 'grilla' ? `${chk('aleatorizar_filas', 'Aleatorizar filas', q.aleatorizar_filas)}<div class="form-group"><div class="row between"><label>Filas (código: texto, una por línea)</label>${accionesRef('[data-k="filas"]')}</div>
      <textarea class="finput" data-k="filas">${esc((q.filas ?? []).map((/** @type {any} */ f) => `${f.codigo}: ${f.texto}`).join('\n'))}</textarea></div>` : ''}
    ${['numero', 'codigo'].includes(q.tipo) ? `<div class="form-row">${inp('minimo', 'Mínimo', q.minimo, 'number')}${inp('maximo', 'Máximo', q.maximo, 'number')}</div>${inp('decimales', 'Decimales', q.decimales ?? 0, 'number')}` : ''}
    ${q.tipo === 'texto' ? `<div class="form-row">${inp('largo_maximo', 'Largo máximo', q.largo_maximo, 'number')}${inp('patron', 'Patrón (regex)', q.patron)}</div>` : ''}
    ${q.tipo === 'formula' ? `<div class="form-group"><label>Expresión</label><textarea class="finput json-area" data-k="expresion">${esc(JSON.stringify(q.expresion ?? null))}</textarea></div>` : ''}
    ${inp('error', 'Mensaje de error propio', q.error)}${condicion('mostrar_si')}
    <div class="row"><button class="btn btn-dark btn-sm" id="aplicar">Aplicar</button><button class="btn btn-outline btn-sm btn-del" id="borrar">Borrar pregunta</button></div>`;
  $('#mas-op') && ($('#mas-op').onclick = () => $('#ops').insertAdjacentHTML('beforeend', filaOpcion({ codigo: String((q.opciones?.length ?? 0) + 1), texto: '' })));
  enlazarReferencias(c);
  montarCondiciones(c, { mostrar_si: q.mostrar_si });
  $('[data-k=tipo]', c).onchange = () => { q.tipo = $('[data-k=tipo]', c).value; if (['simple', 'multiple', 'grilla'].includes(q.tipo) && !q.opciones) q.opciones = [{ codigo: '1', texto: 'Opción 1' }]; if (q.tipo === 'grilla' && !q.filas) q.filas = [{ codigo: 'a', texto: 'Fila a' }]; if (q.tipo === 'formula' && !q.expresion) q.expresion = 0; pintarEditor(); };
  $('#borrar').onclick = () => { p.preguntas.splice(p.preguntas.indexOf(q), 1); S.sel = { tipo: 'pantalla', pantalla: p.id }; pintarEditor(); };
  $('#aplicar').onclick = () => intentar(() => {
    /** @param {string} k */ const val = (k) => $(`[data-k="${k}"]`, c)?.value;
    /** @param {string} k */ const num = (k) => { const v = val(k); if (v === undefined) return; if (v === '' || v === null) delete q[k]; else q[k] = Number(v); };
    /** @param {string} k */ const bool = (k) => { const e = $(`[data-k="${k}"]`, c); if (e) { if (e.checked) q[k] = true; else delete q[k]; } };
    leerCondicion(q, 'mostrar_si');
    q.id = val('id').trim(); q.texto = val('texto');
    if (val('ayuda')) q.ayuda = val('ayuda'); else delete q.ayuda;
    if (!$('[data-k=obligatoria]', c).checked) q.obligatoria = false; else delete q.obligatoria;
    bool('aleatorizar_opciones'); bool('aleatorizar_filas');
    ['min_respuestas', 'max_respuestas', 'minimo', 'maximo', 'decimales', 'largo_maximo'].forEach(num);
    if (val('patron') !== undefined) { if (val('patron')) q.patron = val('patron'); else delete q.patron; }
    if (val('error')) q.error = val('error'); else delete q.error;
    if (val('expresion') !== undefined) q.expresion = JSON.parse(val('expresion'));
    if ($('#ops')) q.opciones = $$('.op-fila', c).map((f) => {
      /** @type {any} */ const o = { codigo: $('[data-o=codigo]', f).value.trim(), texto: $('[data-o=texto]', f).value };
      for (const k of ['otro', 'exclusiva', 'fija']) if ($(`[data-o=${k}]`, f).checked) o[k] = true;
      return o;
    }).filter((/** @type {any} */ o) => o.codigo);
    if (val('filas') !== undefined) q.filas = val('filas').split('\n').map((/** @type {string} */ l) => l.trim()).filter(Boolean)
      .map((/** @type {string} */ l) => { const [cod, ...t] = l.split(':'); return { codigo: cod.trim(), texto: t.join(':').trim() || cod.trim() }; });
    S.sel.pregunta = q.id;
  });
}

/** @param {any} o */
function filaOpcion(o) {
  return `<div class="op-fila"><input type="text" data-o="codigo" value="${esc(o.codigo)}" /><input type="text" data-o="texto" value="${esc(o.texto)}" />
    <span class="row" style="gap:.3rem;flex-wrap:nowrap">${['otro', 'exclusiva', 'fija'].map((k) => `<label class="check-inline" title="${k}"><input type="checkbox" data-o="${k}" ${o[k] ? 'checked' : ''}/>${k[0]}</label>`).join('')}</span>
    <button class="btn btn-outline btn-sm btn-del" onclick="this.parentElement.remove()">×</button></div>`;
}

const AYUDA_REF = `<div class="field-hint">En los textos, {guia.clave} pone el dato de la guía (en una categórica, la etiqueta),
  {VARIABLE} el código respondido y {VARIABLE.texto} la etiqueta elegida. Usá los botones para pegarlas: al guardar se verifica cada una.</div>`;

// ───────────────────────────── referencias (C13) ─────────────────────────────

/** Enlaza «+ Propiedad de guía» y «+ Respuesta» de un formulario. @param {HTMLElement} c */
function enlazarReferencias(c) {
  S.ultimaOpcion = null;
  c.addEventListener('focusin', (e) => { const t = /** @type {HTMLElement} */ (e.target); if (t.matches?.('[data-o=texto]')) S.ultimaOpcion = t; });
  $$('[data-ins]', c).forEach((b) => {
    b.onclick = async () => {
      const para = b.dataset.para || '';
      /** @type {HTMLInputElement|HTMLTextAreaElement|null} */
      const campo = para === 'opcion' ? (S.ultimaOpcion && S.ultimaOpcion.isConnected ? S.ultimaOpcion : $('[data-o=texto]', c)) : $(para, c);
      if (!campo) { toast('Agregá una opción primero.', 'err'); return; }
      const ref = b.dataset.ins === 'guia' ? await elegirPropiedad() : await elegirVariable();
      if (!ref) return;
      const r = insertar(campo.value, campo.selectionStart, campo.selectionEnd, ref);
      campo.value = r.texto;
      campo.focus();
      campo.setSelectionRange(r.cursor, r.cursor);
    };
  });
}

/** Catálogo con buscador; devuelve {guia.clave} o null. @returns {Promise<string|null>} */
function elegirPropiedad() {
  const fila = (/** @type {any} */ p) => `<button type="button" class="item-ref" data-ref="${esc(refGuia(p.clave))}"><b>${esc(p.etiqueta)}</b>
    <span class="kbd">${esc(refGuia(p.clave))}</span><span class="muted small">${esc(p.tipo)}${p.tipo === 'categorica'
      ? ` · ${esc((p.categorias || []).filter((/** @type {any} */ x) => x.activa !== false).map((/** @type {any} */ x) => x.etiqueta).slice(0, 6).join(', '))}` : ''}</span></button>`;
  return modal({ titulo: 'Insertar propiedad de guía', ancho: 560, cuerpo: S.catalogo.length
    ? `<input type="search" id="buscar-ref" placeholder="Buscar por clave o etiqueta" /><div class="lista-ref" id="lista-ref"></div>
       <div class="field-hint">En una categórica se muestra la etiqueta de la categoría. Un caso sin valor muestra vacío.</div>`
    : '<div class="empty-state">El catálogo no tiene propiedades activas. Las define el administrador en Administración → Propiedades de guía.</div>' },
  (caja, cerrar) => {
    const lista = $('#lista-ref', caja);
    if (!lista) return;
    const pintar = () => {
      const hay = buscarPropiedades(S.catalogo, $('#buscar-ref', caja).value);
      lista.innerHTML = hay.map(fila).join('') || '<div class="muted small">Ninguna propiedad coincide.</div>';
      $$('[data-ref]', lista).forEach((x) => { x.onclick = () => cerrar(x.dataset.ref); });
    };
    $('#buscar-ref', caja).oninput = pintar;
    $('#buscar-ref', caja).onkeydown = (/** @type {KeyboardEvent} */ e) => { if (e.key === 'Enter') /** @type {HTMLElement|null} */ ($('[data-ref]', lista))?.click(); };
    pintar();
    $('#buscar-ref', caja).focus();
  });
}

/** Variables del cuestionario con buscador; devuelve {VAR} o {VAR.texto}, o null. @returns {Promise<string|null>} */
function elegirVariable() {
  const vars = variablesDelCuestionario(S.def);
  const fila = (/** @type {any} */ v) => `<div class="item-ref"><b class="mono">${esc(v.variable)}</b><span class="muted small">${esc(v.descripcion)}</span>
    <span class="row" style="gap:.3rem;margin-left:auto"><button type="button" class="btn btn-outline btn-sm" data-ref="${esc(refVariable(v.variable))}">Código</button>
    ${v.etiqueta ? `<button type="button" class="btn btn-outline btn-sm" data-ref="${esc(refVariable(v.variable, true))}">Etiqueta</button>` : ''}</span></div>`;
  return modal({ titulo: 'Insertar respuesta', ancho: 620, cuerpo: `<input type="search" id="buscar-ref" placeholder="Buscar por variable o texto" />
    <div class="lista-ref" id="lista-ref"></div><div class="field-hint">«Código» pone lo respondido (1, 2…); «Etiqueta», el texto de la opción elegida.
    Si la variable es nueva, aplicá antes los cambios de su pregunta.</div>` }, (caja, cerrar) => {
    const lista = $('#lista-ref', caja);
    const pintar = () => {
      const hay = buscarVariables(vars, $('#buscar-ref', caja).value);
      lista.innerHTML = hay.map(fila).join('') || '<div class="muted small">Ninguna variable coincide.</div>';
      $$('[data-ref]', lista).forEach((x) => { x.onclick = () => cerrar(x.dataset.ref); });
    };
    $('#buscar-ref', caja).oninput = pintar;
    pintar();
    $('#buscar-ref', caja).focus();
  });
}

/** La lista de referencias rotas, con dónde está cada una. @param {any[]} refs @param {boolean} bloquea */
function pintarReferencias(refs, bloquea) {
  if (!refs?.length) { $('#errores').innerHTML = ''; return; }
  const n = refs.length;
  $('#errores').innerHTML = `<div class="alert ${bloquea ? 'alert-error' : 'alert-warn'}"><div><b>${n} referencia${n > 1 ? 's' : ''} rota${n > 1 ? 's' : ''}.</b>
    ${bloquea ? 'No se publicó.' : 'El borrador se guardó igual; no se va a poder publicar hasta corregirlas.'}
    <table class="tabla-mini mt" id="refs-rotas"><tbody>${refs.map((/** @type {any} */ r) => `<tr><td>${esc(r.ubicacion)}</td><td>${esc(r.campo)}</td>
      <td class="mono">${esc(r.referencia)}</td><td>${esc(r.error)}</td></tr>`).join('')}</tbody></table></div></div>`;
}

/** @param {() => void} f */
function intentar(f) {
  try { f(); pintarEditor(); validarLocal(); }
  catch (e) { toast(`No se aplicó: ${/** @type {any} */ (e).message}`, 'err'); }
}

function validarLocal() {
  const errores = [];
  const vars = new Set();
  const pantallas = new Set();
  for (const b of S.def.bloques) for (const p of b.pantallas) { pantallas.add(p.id); for (const q of p.preguntas) { if (vars.has(q.id)) errores.push(`Variable repetida: ${q.id}`); vars.add(q.id); } }
  for (const b of S.def.bloques) for (const p of b.pantallas) {
    for (const r of p.siguiente ?? []) if (r.ir_a && !pantallas.has(r.ir_a)) errores.push(`${p.id}: salta a ${r.ir_a}, que no existe`);
    for (const q of p.preguntas) for (const v of variables(q.mostrar_si)) if (!vars.has(v) && !v.includes('.')) errores.push(`${q.id}: la condición usa ${v}, que no existe`);
  }
  $('#errores').innerHTML = errores.length ? `<div class="alert alert-warn">${errores.map(esc).join('<br>')}</div>` : '';
}

// ───────────────────────────── vista previa ─────────────────────────────

function pintarPrevia() {
  const caja = $('#previa');
  let m;
  // Sin un caso real, cada {guia.clave} se muestra con la etiqueta de la propiedad entre corchetes.
  /** @type {Record<string, string>} */ const ejemplo = {};
  for (const x of S.catalogo) ejemplo[x.clave] = `[${x.etiqueta}]`;
  try { m = new Motor(S.def, {}, 1, ejemplo); }
  catch (e) { caja.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  const pr = S.previa;
  if (!pr.pantalla) { const r = m.primera(pr.respuestas); pr.pantalla = r.pantalla; pr.fin = r.fin; }
  if (!pr.pantalla) { caja.innerHTML = `<div class="alert alert-success">Fin con disposición ${pr.fin}.</div>`; return; }
  const p = m.pantallas[pr.pantalla];
  caja.innerHTML = `<div class="small muted mb">${esc(pr.pantalla)}</div>${p.texto ? `<div class="speech">${esc(m.texto(p.texto, pr.respuestas))}</div>` : ''}
    ${m.preguntas(pr.pantalla, pr.respuestas).filter((/** @type {any} */ q) => q.tipo !== 'formula').map((/** @type {any} */ q) => `<div class="pregunta"><div class="q-id">${esc(q.id)}</div>
      <div class="q-texto">${esc(m.texto(q.texto, pr.respuestas))}</div>
      ${['simple', 'multiple'].includes(q.tipo) ? `<div class="opciones">${m.opciones(q, pr.respuestas).map((/** @type {any} */ o) => `<label class="opcion"><input type="${q.tipo === 'simple' ? 'radio' : 'checkbox'}" name="pv-${esc(q.id)}" value="${esc(o.codigo)}" />${esc(o.texto)}</label>`).join('')}</div>`
        : q.tipo === 'grilla' ? m.filas(q, pr.respuestas).map((/** @type {any} */ f) => `<div class="small mt"><b>${esc(f.texto)}</b> <select class="fselect" name="pv-${esc(q.id)}.${esc(f.codigo)}"><option value=""></option>${m.opciones(q, pr.respuestas).map((/** @type {any} */ o) => `<option value="${esc(o.codigo)}">${esc(o.texto)}</option>`).join('')}</select></div>`).join('')
        : `<input type="text" name="pv-${esc(q.id)}" />`}<div class="q-error" data-pv-err="${esc(q.id)}"></div></div>`).join('')}
    <div id="pv-err"></div><button class="btn btn-orange btn-sm mt" id="pv-sig">Siguiente</button>`;
  $('#pv-sig').onclick = () => {
    for (const q of m.preguntas(pr.pantalla, pr.respuestas)) {
      if (q.tipo === 'simple') pr.respuestas[q.id] = $(`[name="pv-${CSS.escape(q.id)}"]:checked`, caja)?.value ?? null;
      else if (q.tipo === 'multiple') pr.respuestas[q.id] = $$(`[name="pv-${CSS.escape(q.id)}"]:checked`, caja).map((x) => x.value);
      else if (q.tipo === 'grilla') for (const f of m.filas(q, pr.respuestas)) pr.respuestas[`${q.id}.${f.codigo}`] = $(`[name="pv-${CSS.escape(q.id + '.' + f.codigo)}"]`, caja).value || null;
      else if (q.tipo !== 'formula') pr.respuestas[q.id] = $(`[name="pv-${CSS.escape(q.id)}"]`, caja).value || null;
    }
    pr.respuestas = m.calcularFormulas(pr.pantalla, pr.respuestas);
    const err = m.validarPantalla(pr.pantalla, pr.respuestas);
    if (Object.keys(err).length) {
      for (const [k, v] of Object.entries(err)) { const e = k === '*' ? $('#pv-err', caja) : $(`[data-pv-err="${CSS.escape(k)}"]`, caja); if (e) e.textContent = v; }
      return;
    }
    const r = m.siguiente(pr.pantalla, pr.respuestas);
    pr.pantalla = r.pantalla ?? null; pr.fin = r.fin;
    pintarPrevia();
  };
}

// ───────────────────────────── guardar y publicar ─────────────────────────────

async function guardar() {
  try {
    const r = await api('PUT', `/api/estudios/${S.estudio}/cuestionario`, S.def);
    $('#version').textContent = `v${r.version} · borrador guardado`;
    pintarReferencias(r.referencias, false);
    toast(r.referencias?.length ? 'Borrador guardado, con referencias rotas.' : 'Borrador guardado.', r.referencias?.length ? 'err' : 'ok');
    return r;
  } catch (e) { $('#errores').innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return null; }
}

async function publicar() {
  const ok = await modal({ titulo: 'Publicar versión', cuerpo: '<p>Una versión publicada no se modifica: las entrevistas quedan atadas a ella. Los cambios posteriores abren una versión nueva.</p>',
    pie: '<button class="btn btn-orange" data-ok>Publicar</button>' }, (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar(true); });
  if (!ok) return;
  const r = await guardar();
  if (!r) return;
  try { await api('POST', `/api/cuestionarios/${r.id}/publicar`); toast(`Versión ${r.version} publicada.`, 'ok'); await cargar(S.estudio); }
  catch (e) {
    const refs = /** @type {any} */ (e).detalle?.referencias;
    if (refs) pintarReferencias(refs, true);
    toast(refs ? 'No se publicó: hay referencias rotas.' : /** @type {any} */ (e).message, 'err');
  }
}

async function verJson() {
  await modal({ titulo: 'JSON del cuestionario', ancho: 760, cuerpo: `<textarea class="finput json-area" id="j" style="min-height:420px !important">${esc(JSON.stringify(S.def, null, 2))}</textarea>`,
    pie: '<button class="btn btn-dark" data-ok>Aplicar cambios</button>' }, (caja, cerrar) => {
    $('[data-ok]', caja).onclick = () => { try { S.def = JSON.parse($('#j', caja).value); cerrar(true); pintarEditor(); } catch { toast('JSON inválido.', 'err'); } };
  });
}

void descargar;
