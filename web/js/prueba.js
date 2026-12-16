// @ts-check
// C59: la página pública del link de prueba. Sin inicio de sesión: cada pedido lleva el token y la base
// lo valida (R59.4). Corre el cuestionario con el mismo motor del puesto (motor.js); el servidor rehace
// cada pantalla con el motor gemelo y guarda aparte, nunca como un caso. No pide nombre ni correo (R59.6).
import { Motor } from './motor.js';
import { escapar as esc } from './formato.js';
import { htmlPregunta, htmlResultados, leerPregunta, limpiarCascadas, precargar, rico, rotuloVuelta, totalSuma } from './preguntas.js';
import { htmlSelectorGuia } from './guia-simulada.js';
import { MOTIVOS, cabecera, llaveEntrevista, motivoDe, tokenDeHash } from './prueba-reglas.js';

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

/** @type {{info: any, e: any, m: any, r: Record<string, any>, avisos: Set<number>}} */
const S = { info: null, e: null, m: null, r: {}, avisos: new Set() };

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
  S.r = precargar(m, m.preguntas(pid, e.respuestas), e.respuestas);
  const it = m.iteracion(pid, S.r);
  const p = m.pantalla(pid);
  const vuelta = rotuloVuelta(it);
  pagina(`${vuelta ? `<div class="vuelta">${esc(vuelta)}</div>` : ''}
    ${p.texto ? `<div class="speech">${rico(m, p.texto, S.r, it)}</div>` : ''}${p.ayuda ? `<div class="ayuda">${rico(m, p.ayuda, S.r, it)}</div>` : ''}
    <div id="pr-preguntas">${m.preguntas(pid, S.r).map((/** @type {any} */ q) => htmlPregunta(m, q, S.r)).join('')}</div>
    <div id="pr-err"></div><div class="row between mt"><button class="btn btn-outline btn-sm" id="pr-atras" ${e.recorrido?.length ? '' : 'disabled'}>Atrás</button>
    <button class="btn btn-orange" id="pr-sig">Siguiente</button></div>`);
  enlazar();
}

function final() {
  guardarClave(null);
  const e = S.e;
  const texto = e?.estado === 'completa' ? `La entrevista terminó con la disposición ${esc(e.fin)}${Number(e.fin) === 3 ? ' (completa)' : ''}.`
    : 'Esta entrevista quedó abandonada.';
  pagina(`<h3>Listo</h3><p>${texto} Gracias por probar el cuestionario.</p>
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
    for (const q of m.preguntas(pid, S.r)) Object.assign(S.r, leerPregunta(m, q, S.r, lector));
    S.r = m.calcularFormulas(pid, S.r);
  };
  const enlazarBuscadores = () => {
    $$('input[data-buscar]', zona).forEach((b) => {
      const qid = b.dataset.buscar ?? '';
      const q = m.preguntas(pid, S.r).find((/** @type {any} */ x) => x.id === qid);
      b.oninput = () => { $(`[data-resultados="${CSS.escape(qid)}"]`, zona).innerHTML = htmlResultados(m.opciones(q, S.r), /** @type {HTMLInputElement} */ (b).value, qid); };
    });
  };
  const repintar = () => { zona.innerHTML = m.preguntas(pid, S.r).map((/** @type {any} */ q) => htmlPregunta(m, q, S.r)).join(''); enlazarBuscadores(); };
  enlazarBuscadores();
  zona.onclick = (ev) => {
    const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (ev.target).closest('[data-elegir]'));
    if (!b) return;
    const oculto = /** @type {HTMLInputElement} */ (zona.querySelector(`input[type=hidden][name="${CSS.escape(b.dataset.elegir ?? '')}"]`));
    oculto.value = b.dataset.codigo ?? '';
    leerTodo(); repintar();
  };
  zona.oninput = (ev) => {
    const t = /** @type {HTMLInputElement} */ (ev.target);
    const q = m.preguntas(pid, S.r).find((/** @type {any} */ x) => x.tipo === 'suma' && t.name?.startsWith(x.id + '.'));
    if (!q) return;
    leerTodo();
    const total = zona.querySelector(`[data-total="${CSS.escape(q.id)}"]`);
    if (total) total.textContent = String(totalSuma(m, q, S.r));
  };
  zona.onchange = (ev) => {
    const t = /** @type {HTMLInputElement} */ (ev.target);
    if (t.dataset?.buscar) return;
    const firma = () => m.preguntas(pid, S.r).map((/** @type {any} */ q) => `${q.id}:${m.opciones(q, S.r).length}`).join();
    const antes = firma();
    leerTodo();
    const it = m.iteracion(pid, S.r);
    const cascadas = m.pantalla(pid).preguntas.filter((/** @type {any} */ q) => q.cascada_de).map((/** @type {any} */ q) => m.instancia(q, it));
    if (antes !== firma() || limpiarCascadas(m, cascadas, S.r).length) repintar();
  };
  $('#pr-atras').onclick = async () => {
    try { mostrar(await pedir('atras', { entrevista: S.e.entrevista })); } catch (x) { fallo(x); }
  };
  const sig = /** @type {HTMLButtonElement} */ ($('#pr-sig'));
  sig.onclick = async () => {
    leerTodo();
    $$('[data-err]', zona).forEach((x) => { x.textContent = ''; });
    $('#pr-err').innerHTML = '';
    const err = m.validarPantalla(pid, S.r);
    const pintarErrores = (/** @type {Record<string, string>} */ errores) => {
      for (const [k, v] of Object.entries(errores)) {
        const x = zona.querySelector(`[data-err="${CSS.escape(k)}"]`);
        if (k !== '*' && x) x.textContent = String(v);
        else $('#pr-err').innerHTML = `<div class="alert alert-error mt">${esc(v)}</div>`;
      }
    };
    if (Object.keys(err).length) { pintarErrores(err); return; }
    // C36: un aviso se confirma y se sigue; en la prueba no deja ningún hecho.
    const aviso = m.avisos(pid, S.r).find((/** @type {any} */ a) => !S.avisos.has(a.indice));
    if (aviso) {
      $('#pr-err').innerHTML = `<div class="alert alert-warn mt">${esc(aviso.error)} <button class="btn btn-outline btn-sm" id="pr-confirmar">Confirmar y seguir</button></div>`;
      $('#pr-confirmar').onclick = () => { S.avisos.add(aviso.indice); sig.click(); };
      return;
    }
    sig.disabled = true;
    try {
      const respuestas = Object.fromEntries(Object.entries(S.r).filter(([k, v]) => v !== undefined && !k.startsWith('__')));
      mostrar(await pedir('pantalla', { entrevista: S.e.entrevista, pantalla: pid, respuestas }));
    } catch (x) {
      sig.disabled = false;
      const errores = /** @type {any} */ (x).detalle?.errores;
      if (errores) pintarErrores(errores); else fallo(x);
    }
  };
}

window.addEventListener('hashchange', () => location.reload());
inicio();
