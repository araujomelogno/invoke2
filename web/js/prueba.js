// @ts-check
// C59: la página pública del link de prueba. Sin inicio de sesión: cada pedido lleva el token y la base
// lo valida (R59.4). Corre el cuestionario con el mismo motor del puesto (motor.js); el servidor rehace
// cada pantalla con el motor gemelo y guarda aparte, nunca como un caso. No pide nombre ni correo (R59.6).
import { Motor } from './motor.js';
import { escapar as esc } from './formato.js';
import { htmlPregunta, htmlResultados, leerPregunta, limpiarCascadas, precargar, rico, rotuloVuelta, conTotales, pintarTotales,
  alAlmacen, fueraDelCamino, nuevasFuera, previasDe, queCuenta } from './preguntas.js';
import { textoFueraDeRecorrido } from './estacion-reglas.js';
import { htmlSelectorGuia } from './guia-simulada.js';
import { MAX_COMENTARIO, MOTIVOS, cabecera, llaveEntrevista, motivoDe, preguntasComentables, tokenDeHash } from './prueba-reglas.js';
import { debeAvanzar, vigilarFlechas } from './avance.js';

/** @param {string} sel @param {ParentNode} [raiz] */
const $ = (sel, raiz = document) => /** @type {HTMLElement} */ (raiz.querySelector(sel));
/** @param {string} sel @param {ParentNode} [raiz] */
const $$ = (sel, raiz = document) => /** @type {HTMLElement[]} */ ([...raiz.querySelectorAll(sel)]);

class ErrorPrueba extends Error {
  /** @param {string} m @param {number} estado @param {any} detalle */
  constructor(m, estado, detalle) { super(m); this.estado = estado; this.detalle = detalle; }
}

const token = tokenDeHash(location.hash);
const raiz = /** @type {HTMLElement} */ (document.getElementById('prueba'));

/** @param {string} accion @param {Record<string, any>} [cuerpo] */
async function pedir(accion, cuerpo = {}) {
  const r = await fetch(`/api/prueba/${accion}`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token, ...cuerpo }) });
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw new ErrorPrueba(datos.error || `Error ${r.status}`, r.status, datos.detalle);
  return datos;
}

/**
 * `r` es el almacén: todo lo contestado, también lo de una rama abandonada (C101, R101.2). `previas`, lo que aportan
 * las pantallas anteriores del recorrido actual; `fueraAntes` y `avisoFuera`, el aviso de P1.
 * @type {{info: any, e: any, m: any, r: Record<string, any>, avisos: Set<number>, previas: Record<string, any>, fueraAntes: string[], avisoFuera: number}}
 */
const S = { info: null, e: null, m: null, r: {}, avisos: new Set(), previas: {}, fueraAntes: [], avisoFuera: 0 };

/** C101 (R101.1): lo que cuenta en la pantalla: las anteriores del recorrido, lo libre y lo propio; nunca el almacén entero. */
const ef = () => queCuenta(S.m, S.previas, S.e.pantalla, S.r);

const guardarClave = (/** @type {string|null} */ clave) => {
  try { if (clave) sessionStorage.setItem(llaveEntrevista(token), clave); else sessionStorage.removeItem(llaveEntrevista(token)); } catch { /* sin almacenamiento: no se retoma */ }
};
const claveGuardada = () => { try { return sessionStorage.getItem(llaveEntrevista(token)); } catch { return null; } };

/** @param {string} cuerpo */
function pagina(cuerpo) {
  raiz.innerHTML = `<div class="prueba-marco">
    <div class="alert alert-warn prueba-cabecera">${S.info ? esc(cabecera(S.info)) : 'Prueba del cuestionario. Las respuestas no son datos de campo.'}</div>
    <div class="card"><div class="card-body">${cuerpo}</div></div></div>`;
}

/** @param {any} e */
function fallo(e) {
  const motivo = motivoDe(e);
  if (motivo) {
    // Un link que no sirve no muestra nada del cuestionario.
    S.info = null;
    guardarClave(null);
    pagina(`<h3>No se puede abrir</h3><p>${esc(MOTIVOS[/** @type {keyof typeof MOTIVOS} */ (motivo)])}</p>`);
    return;
  }
  const caja = $('#pr-err');
  if (caja) caja.innerHTML = `<div class="alert alert-error mt">${esc(e.message)}</div>`;
  else pagina(`<div class="alert alert-error">${esc(e.message)}</div>`);
}

async function inicio() {
  if (!token) { fallo({ detalle: { motivo: 'invalido' } }); return; }
  const clave = claveGuardada();
  if (clave) {
    try {
      const e = await pedir('retomar', { entrevista: clave });
      S.info = e;
      if (e.estado === 'en_curso') { mostrar(e); return; }
    } catch (x) {
      if (motivoDe(x)) { fallo(x); return; }
    }
    guardarClave(null);
  }
  try {
    S.info = await pedir('abrir');
    elegirGuia();
  } catch (x) { fallo(x); }
}

// R59.3: antes de empezar, las propiedades de guía que el link no fijó, con «sin valor».
function elegirGuia() {
  const elegir = S.info.elegir ?? [];
  pagina(`<h3>${esc(S.info.nombre_cuestionario ?? 'Cuestionario')}</h3>
    ${elegir.length ? `<p class="small muted">Elegí los datos del caso con los que querés probarlo. Dejá «sin valor» si no importa.</p>
      <div class="form-row form-row-auto">${htmlSelectorGuia(elegir.map((/** @type {any} */ x) => x.clave), elegir, {})}</div>` : ''}
    <div id="pr-err"></div><div class="row mt"><button class="btn btn-orange" id="pr-empezar">Empezar</button></div>`);
  $('#pr-empezar').onclick = async () => {
    /** @type {Record<string, string>} */ const guia = {};
    $$('[data-guia]', raiz).forEach((x) => { guia[x.dataset.guia ?? ''] = /** @type {HTMLInputElement} */ (x).value; });
    /** @type {HTMLButtonElement} */ ($('#pr-empezar')).disabled = true;
    try {
      const e = await pedir('empezar', { guia });
      guardarClave(e.entrevista);
      mostrar(e);
    } catch (x) { fallo(x); const b = $('#pr-empezar'); if (b) /** @type {HTMLButtonElement} */ (b).disabled = false; }
  };
}

/** @param {any} e */
function mostrar(e) {
  S.e = e;
  S.info = { ...S.info, ...e };
  S.avisos = new Set();
  if (e.estado !== 'en_curso' || !e.pantalla) { final(); return; }
  S.m = new Motor(e.definicion, e.guia, e.semilla, e.textos);
  const m = S.m, pid = e.pantalla;
  // C101 (R101.1, R101.2): la lógica lee solo el recorrido actual; lo de una rama abandonada queda en el almacén.
  S.r = { ...e.respuestas };
  S.previas = previasDe(m, pid, S.r);
  const cargada = ef();
  alAlmacen(m, pid, precargar(m, m.preguntas(pid, cargada), cargada), S.r);
  S.fueraAntes = fueraDelCamino(m, S.r);
  const cuenta = ef();
  const fuera = textoFueraDeRecorrido(S.avisoFuera);
  S.avisoFuera = 0;
  const it = m.iteracion(pid, cuenta);
  const p = m.pantalla(pid);
  const vuelta = rotuloVuelta(it);
  pagina(`${fuera ? `<p class="small muted" id="pr-fuera-recorrido">${esc(fuera)}</p>` : ''}${vuelta ? `<div class="vuelta">${esc(vuelta)}</div>` : ''}
    ${p.texto ? `<div class="speech">${rico(m, p.texto, cuenta, it)}</div>` : ''}${p.ayuda ? `<div class="ayuda">${rico(m, p.ayuda, cuenta, it)}</div>` : ''}
    <div id="pr-preguntas">${m.preguntas(pid, cuenta).map((/** @type {any} */ q) => htmlPregunta(m, q, cuenta)).join('')}</div>
    <div id="pr-err"></div><div class="row between mt"><button class="btn btn-outline btn-sm" id="pr-atras" ${e.recorrido?.length ? '' : 'disabled'}>Atrás</button>
    <button class="btn btn-orange" id="pr-sig">Siguiente</button></div>
    ${htmlComentar(p.preguntas.some((/** @type {any} */ q) => q.tipo !== 'formula' && !q.oculta))}`);
  enlazar();
  enlazarComentario();
}

// C89 (R89.1): un comentario sobre una pregunta de esta pantalla. Va fuera de #pr-preguntas, que se
// repinta mientras se responde, y la lista se rearma con lo que la pantalla muestra en cada momento
// (una pregunta que aparece al responder otra también se comenta). Lo leen en el editor, con el
// nombre del link como autor (R89.3).
/** @param {boolean} hay si la pantalla tiene alguna pregunta que se ve */
function htmlComentar(hay) {
  if (!hay) return '';
  return `<details class="pr-comentar mt"><summary></summary>
    <div class="form-group" id="pr-com-elegir"><label class="small" for="pr-com-q">Pregunta</label><select class="finput" id="pr-com-q"></select></div>
    <div class="form-group"><textarea class="finput" id="pr-com-texto" rows="3" maxlength="${MAX_COMENTARIO}"
      placeholder="Qué viste: un texto confuso, una opción que falta, un salto raro…"></textarea></div>
    <div class="row between"><div id="pr-com-msg" class="small"></div><button class="btn btn-outline btn-sm" id="pr-com-enviar">Enviar comentario</button></div>
  </details>`;
}

/** Las preguntas que hoy muestra la pantalla, en el desplegable; si hay una sola, no se elige. */
function refrescarComentables() {
  const sel = /** @type {HTMLSelectElement|null} */ (document.getElementById('pr-com-q'));
  if (!sel || !S.m || !S.e?.pantalla) return;
  const qs = preguntasComentables(S.m.preguntas(S.e.pantalla, ef()));
  const antes = sel.value;
  sel.innerHTML = qs.map((q) => `<option value="${esc(q.id)}">${esc(q.id)}${q.texto ? ` · ${esc(q.texto)}` : ''}</option>`).join('');
  if (qs.some((q) => q.id === antes)) sel.value = antes;
  $('#pr-com-elegir').hidden = qs.length < 2;
  $('.pr-comentar summary').textContent = qs.length === 1 ? `Comentar la pregunta ${qs[0].id}` : 'Comentar una pregunta';
}

function enlazarComentario() {
  const b = /** @type {HTMLButtonElement|null} */ (document.getElementById('pr-com-enviar'));
  if (!b) return;
  refrescarComentables();
  /** @type {HTMLDetailsElement} */ ($('.pr-comentar')).ontoggle = refrescarComentables;
  const caja = /** @type {HTMLTextAreaElement} */ ($('#pr-com-texto'));
  const msg = $('#pr-com-msg');
  b.onclick = async () => {
    const texto = caja.value.trim();
    const elemento = /** @type {HTMLSelectElement} */ ($('#pr-com-q')).value;
    if (!elemento) { msg.textContent = 'Esta pantalla no muestra ninguna pregunta ahora.'; return; }
    if (!texto) { msg.textContent = 'Escribí el comentario.'; return; }
    b.disabled = true;
    try {
      await pedir('comentar', { entrevista: S.e.entrevista, elemento, texto });
      caja.value = '';
      msg.textContent = 'Comentario enviado: lo ven en el editor.';
    } catch (x) {
      if (motivoDe(x)) { fallo(x); return; }
      msg.textContent = /** @type {Error} */ (x).message;
    } finally { b.disabled = false; }
  };
}

function final() {
  guardarClave(null);
  const e = S.e;
  const texto = e?.estado === 'completa' ? `La entrevista terminó con la disposición ${esc(e.fin)}${Number(e.fin) === 3 ? ' (completa)' : ''}.`
    : 'Esta entrevista quedó abandonada.';
  // P1 también si el último avance terminó la entrevista, y se borra: «Empezar otra» no hereda el aviso.
  const fuera = textoFueraDeRecorrido(S.avisoFuera);
  S.avisoFuera = 0;
  pagina(`<h3>Listo</h3><p>${texto} Gracias por probar el cuestionario.</p>${fuera ? `<p class="small muted" id="pr-fuera-recorrido">${esc(fuera)}</p>` : ''}
    <div class="row mt"><button class="btn btn-orange" id="pr-otra">Empezar otra</button></div>`);
  $('#pr-otra').onclick = async () => {
    try { S.info = await pedir('abrir'); elegirGuia(); } catch (x) { fallo(x); }
  };
}

function enlazar() {
  const m = S.m, pid = S.e.pantalla;
  const zona = $('#pr-preguntas');
  /** @type {import('./preguntas.js').Lector} */
  const lector = {
    marcado: (n) => /** @type {HTMLInputElement|null} */ (zona.querySelector(`input[name="${CSS.escape(n)}"]:checked`))?.value ?? null,
    marcados: (n) => $$(`input[name="${CSS.escape(n)}"]:checked`, zona).map((x) => /** @type {HTMLInputElement} */ (x).value),
    valor: (n) => /** @type {HTMLInputElement|null} */ (zona.querySelector(`[name="${CSS.escape(n)}"]`))?.value ?? null,
  };
  const leerTodo = () => {
    const cuenta = ef();
    for (const q of m.preguntas(pid, cuenta)) {
      const leidas = leerPregunta(m, q, cuenta, lector);
      Object.assign(S.r, leidas);
      Object.assign(cuenta, leidas);
    }
    alAlmacen(m, pid, m.calcularFormulas(pid, cuenta), S.r);
  };
  const enlazarBuscadores = () => {
    $$('input[data-buscar]', zona).forEach((b) => {
      const qid = b.dataset.buscar ?? '';
      const q = m.preguntas(pid, ef()).find((/** @type {any} */ x) => x.id === qid);
      b.oninput = () => { $(`[data-resultados="${CSS.escape(qid)}"]`, zona).innerHTML = htmlResultados(m.opciones(q, ef()), /** @type {HTMLInputElement} */ (b).value, qid); };
    });
  };
  const repintar = () => { const c = ef(); zona.innerHTML = m.preguntas(pid, c).map((/** @type {any} */ q) => htmlPregunta(m, q, c)).join(''); enlazarBuscadores(); refrescarComentables(); };
  enlazarBuscadores();
  zona.onclick = (ev) => {
    const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (ev.target).closest('[data-elegir]'));
    if (!b) return;
    const oculto = /** @type {HTMLInputElement} */ (zona.querySelector(`input[type=hidden][name="${CSS.escape(b.dataset.elegir ?? '')}"]`));
    oculto.value = b.dataset.codigo ?? '';
    leerTodo();
    // C95: con avance automático, elegir pasa al instante (sig.click(): mismo camino que Siguiente, y con
    // el botón deshabilitado mientras viaja la pantalla no hay doble avance).
    if (debeAvanzar(m, pid, ef(), b.dataset.elegir ?? '')) { sig.click(); return; }
    repintar();
  };
  const porFlecha = vigilarFlechas(zona);
  zona.oninput = (ev) => {
    const t = /** @type {HTMLInputElement} */ (ev.target);
    const q = m.preguntas(pid, ef()).find((/** @type {any} */ x) => conTotales(x) && t.name?.startsWith(x.id + '.'));
    if (!q) return;
    leerTodo();
    pintarTotales(zona, m, q, ef());
  };
  zona.onchange = (ev) => {
    const t = /** @type {HTMLInputElement} */ (ev.target);
    if (t.dataset?.buscar) return;
    const firma = () => { const c = ef(); return m.preguntas(pid, c).map((/** @type {any} */ q) => `${q.id}:${m.opciones(q, c).length}`).join(); };
    const antes = firma();
    leerTodo();
    if (!porFlecha() && debeAvanzar(m, pid, ef(), t.name)) { sig.click(); return; }
    const cuenta = ef();
    const it = m.iteracion(pid, cuenta);
    const cascadas = m.pantalla(pid).preguntas.filter((/** @type {any} */ q) => q.cascada_de).map((/** @type {any} */ q) => m.instancia(q, it));
    const limpias = limpiarCascadas(m, cascadas, cuenta);
    for (const k of limpias) S.r[k] = null;
    if (antes !== firma() || limpias.length) repintar();
  };
  $('#pr-atras').onclick = async () => {
    try { mostrar(await pedir('atras', { entrevista: S.e.entrevista })); } catch (x) { fallo(x); }
  };
  const sig = /** @type {HTMLButtonElement} */ ($('#pr-sig'));
  sig.onclick = async () => {
    leerTodo();
    $$('[data-err]', zona).forEach((x) => { x.textContent = ''; });
    $('#pr-err').innerHTML = '';
    const cuenta = ef();
    const err = m.validarPantalla(pid, cuenta);
    const pintarErrores = (/** @type {Record<string, string>} */ errores) => {
      for (const [k, v] of Object.entries(errores)) {
        const x = zona.querySelector(`[data-err="${CSS.escape(k)}"]`);
        if (k !== '*' && x) x.textContent = String(v);
        else $('#pr-err').innerHTML = `<div class="alert alert-error mt">${esc(v)}</div>`;
      }
    };
    if (Object.keys(err).length) { pintarErrores(err); return; }
    // C36: un aviso se confirma y se sigue; en la prueba no deja ningún hecho.
    const aviso = m.avisos(pid, cuenta).find((/** @type {any} */ a) => !S.avisos.has(a.indice));
    if (aviso) {
      $('#pr-err').innerHTML = `<div class="alert alert-warn mt">${esc(aviso.error)} <button class="btn btn-outline btn-sm" id="pr-confirmar">Confirmar y seguir</button></div>`;
      $('#pr-confirmar').onclick = () => { S.avisos.add(aviso.indice); sig.click(); };
      return;
    }
    sig.disabled = true;
    try {
      // El servidor toma solo lo de esta pantalla y lo suma a su almacén (pruebas.pantalla).
      const respuestas = Object.fromEntries(Object.entries(S.r).filter(([k, v]) => v !== undefined && !k.startsWith('__')));
      // C101 (P1): la pantalla que sigue dice si el cambio dejó respuestas fuera del recorrido.
      S.avisoFuera = nuevasFuera(S.fueraAntes, fueraDelCamino(m, S.r));
      mostrar(await pedir('pantalla', { entrevista: S.e.entrevista, pantalla: pid, respuestas }));
    } catch (x) {
      S.avisoFuera = 0;
      sig.disabled = false;
      const errores = /** @type {any} */ (x).detalle?.errores;
      if (errores) pintarErrores(errores); else fallo(x);
    }
  };
}

window.addEventListener('hashchange', () => location.reload());
inicio();
