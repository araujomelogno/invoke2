// @ts-check
/**
 * Utilidades compartidas por todas las pantallas: sesión (Firebase Auth o modo
 * desarrollo), llamadas a la API, WebSocket de sala y piezas de interfaz con la
 * estética de Equipos (toast, modal, encabezados).
 */

import { EVENTOS_INTERACCION, crearLatido, INTERVALO_MS as LATIDO_MS } from './latido.js';
import { aplicarFiltro, filtroActivo, textoCuenta } from './filtro.js';

const CFG = /** @type {any} */ (window).INVOKE_CONFIG || {};
const FB_VER = '10.12.2';

/** @param {string} sel @param {ParentNode} [ctx] @returns {any} */
export const $ = (sel, ctx = document) => ctx.querySelector(sel);
/** @param {string} sel @param {ParentNode} [ctx] @returns {any[]} */
export const $$ = (sel, ctx = document) => Array.from(ctx.querySelectorAll(sel));

/** @param {unknown} s */
export function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c);
}

/** @param {string} msg @param {''|'ok'|'err'} [tipo] */
export function toast(msg, tipo = '') {
  let w = document.getElementById('toast-wrap');
  if (!w) { w = document.createElement('div'); w.id = 'toast-wrap'; document.body.appendChild(w); }
  const t = document.createElement('div');
  t.className = 'toast ' + tipo;
  t.innerHTML = `<span>${tipo === 'ok' ? '✅' : tipo === 'err' ? '⚠️' : 'ℹ️'}</span><span>${esc(msg)}</span>`;
  w.appendChild(t);
  setTimeout(() => { t.style.opacity = '0'; t.style.transition = 'all .25s'; setTimeout(() => t.remove(), 260); }, 4200);
}

/**
 * Modal con la estética del sistema. Devuelve una promesa que resuelve con el
 * valor que pase `cerrar(valor)`, o null si se cierra con la X.
 * @param {{titulo: string, cuerpo: string, pie?: string, ancho?: number, sinCerrar?: boolean}} o
 * @param {(caja: HTMLElement, cerrar: (v: any) => void) => void} [alAbrir]
 * @returns {Promise<any>}
 */
export function modal(o, alAbrir) {
  return new Promise((resolver) => {
    const fondo = document.createElement('div');
    fondo.className = 'modal-backdrop';
    fondo.innerHTML = `<div class="modal-box" style="${o.ancho ? `max-width:${o.ancho}px` : ''}">
      <div class="modal-head"><div class="modal-title">${esc(o.titulo)}</div>
      ${o.sinCerrar ? '' : '<button class="modal-close" aria-label="Cerrar">×</button>'}</div>
      <div class="modal-body">${o.cuerpo}</div>${o.pie ? `<div class="modal-foot">${o.pie}</div>` : ''}</div>`;
    document.body.appendChild(fondo);
    /** @param {any} v */
    const cerrar = (v) => { fondo.remove(); resolver(v); };
    $('.modal-close', fondo)?.addEventListener('click', () => cerrar(null));
    alAbrir?.(/** @type {HTMLElement} */ ($('.modal-box', fondo)), cerrar);
  });
}

/**
 * El contenido de un archivo elegido en base64, sin el prefijo data:, para mandarlo dentro de un JSON
 * (el Word de C47, el logo de la plantilla del documento de C81).
 * @param {File} f
 * @returns {Promise<string>}
 */
export function base64DeArchivo(f) {
  return new Promise((ok, mal) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(',', 2)[1] ?? '');
    r.onerror = () => mal(r.error);
    r.readAsDataURL(f);
  });
}

/** @param {string} titulo @param {string} acento @param {string} sub */
export function encabezado(titulo, acento, sub) {
  return `<div class="page-header"><div class="accent-bar"></div><div class="header-row"><div>
    <h2>${esc(titulo)} <span class="accent">${esc(acento)}</span></h2><p>${esc(sub)}</p></div>
    <div id="ph-acciones" class="row"></div></div></div>`;
}

/** @param {string|Date|null|undefined} t */
export function hora(t) {
  if (!t) return '—';
  return new Date(t).toLocaleTimeString('es-UY', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: CFG.zonaHoraria });
}
/** @param {string|Date|null|undefined} t */
export function fechaHora(t) {
  if (!t) return '—';
  return new Date(t).toLocaleString('es-UY', { dateStyle: 'short', timeStyle: 'short', hourCycle: 'h23', timeZone: CFG.zonaHoraria });
}
/** @param {number} s */
export function duracion(s) {
  s = Math.max(0, Math.floor(s));
  const m = Math.floor(s / 60), r = s % 60;
  return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m` : `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

// ───────────────────────────── sesión ─────────────────────────────

/** @type {{auth: any, usuario: any, token: () => Promise<string|null>, devUid: string|null, yo?: any}} */
export const sesion = { auth: null, usuario: null, token: async () => null, devUid: null };

function devUid() {
  const q = new URLSearchParams(location.search).get('dev_uid');
  try { if (q) localStorage.setItem('invoke_dev_uid', q); } catch { /* sin storage */ }
  try { return q || localStorage.getItem('invoke_dev_uid'); } catch { return q; }
}

/**
 * Inicia Firebase Auth (o el modo de desarrollo). Resuelve con el usuario de
 * INVOKE (/api/yo) o null si no hay sesión.
 */
export async function iniciarSesion() {
  sesion.devUid = devUid();
  if (sesion.devUid) {
    sesion.yo = await api('GET', '/api/yo').catch(() => null);
    return sesion.yo;
  }
  const { initializeApp } = await import(`https://www.gstatic.com/firebasejs/${FB_VER}/firebase-app.js`);
  const fbAuth = await import(`https://www.gstatic.com/firebasejs/${FB_VER}/firebase-auth.js`);
  const app = initializeApp(CFG.firebase);
  sesion.auth = { ...fbAuth, instancia: fbAuth.getAuth(app) };
  sesion.token = async () => (sesion.usuario ? sesion.usuario.getIdToken() : null);
  return new Promise((resolver) => {
    fbAuth.onAuthStateChanged(sesion.auth.instancia, async (/** @type {any} */ u) => {
      sesion.usuario = u;
      sesion.yo = u ? await api('GET', '/api/yo').catch(() => null) : null;
      resolver(sesion.yo);
    });
  });
}

/** @param {string} email @param {string} clave */
export async function entrar(email, clave) {
  const { signInWithEmailAndPassword, instancia } = sesion.auth;
  const cred = await signInWithEmailAndPassword(instancia, email, clave);
  sesion.usuario = cred.user;
  sesion.yo = await api('GET', '/api/yo');
  return sesion.yo;
}

export async function salir() {
  try { localStorage.removeItem('invoke_dev_uid'); } catch { /* sin storage */ }
  if (sesion.auth) await sesion.auth.signOut(sesion.auth.instancia);
  location.href = '/';
}

/** Redirige a la pantalla del rol principal. @param {any} yo */
export function pantallaDe(yo) {
  if (yo.roles.includes('administrador') || yo.roles.includes('investigador')) return '/admin.html';
  if (yo.roles.includes('supervisor')) return '/supervision.html';
  return '/estacion.html';
}

/** Exige sesión con alguno de los roles; si no, vuelve al login. @param {string[]} roles */
export async function exigir(roles) {
  const yo = await iniciarSesion();
  if (!yo) { location.href = '/'; throw new Error('sin sesión'); }
  if (roles.length && !roles.some((r) => yo.roles.includes(r))) { location.href = pantallaDe(yo); throw new Error('rol'); }
  return yo;
}

// ───────────────────────────── API ─────────────────────────────

export class ErrorApi extends Error {
  /** @param {string} m @param {number} estado @param {any} [detalle] lo que la API agrega para mostrar el error en su lugar */
  constructor(m, estado, detalle) { super(m); this.estado = estado; this.detalle = detalle; }
}

/**
 * @param {string} metodo @param {string} ruta @param {any} [cuerpo]
 * @returns {Promise<any>}
 */
export async function api(metodo, ruta, cuerpo) {
  return (await pedir(metodo, ruta, cuerpo)).datos;
}

/**
 * Como api(), pero para un archivo: además del contenido, el Content-Disposition con el que vino (null si no vino),
 * que trae el nombre que le dio el servidor al armarlo (C104, R104.5: con el estado del mes en ese momento).
 * @param {string} metodo @param {string} ruta @param {any} [cuerpo]
 * @returns {Promise<{blob: any, disposicion: string|null}>}
 */
export async function apiArchivo(metodo, ruta, cuerpo) {
  const { datos, r } = await pedir(metodo, ruta, cuerpo);
  return { blob: datos, disposicion: r.headers.get('content-disposition') };
}

/** @param {string} metodo @param {string} ruta @param {any} [cuerpo] @returns {Promise<{datos: any, r: Response}>} */
async function pedir(metodo, ruta, cuerpo) {
  /** @type {Record<string,string>} */
  const cab = { 'Content-Type': 'application/json' };
  if (sesion.devUid) cab['X-Dev-Uid'] = sesion.devUid;
  else { const t = await sesion.token(); if (t) cab.Authorization = `Bearer ${t}`; }
  const r = await fetch(ruta, { method: metodo, headers: cab, body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo) });
  const tipo = r.headers.get('content-type') || '';
  if (!tipo.includes('application/json')) {
    if (!r.ok) throw new ErrorApi(`Error ${r.status}`, r.status);
    return { datos: await r.blob(), r };
  }
  const datos = await r.json();
  if (!r.ok) throw new ErrorApi(datos.error || `Error ${r.status}`, r.status, datos.detalle);
  return { datos, r };
}

/** Descarga un archivo de la API. @param {string} ruta @param {string} nombre */
export async function descargar(ruta, nombre) {
  guardarArchivo(await api('GET', ruta), nombre);
}

/**
 * Baja un archivo que ya trajo api(). Si la API contestó con JSON (un 202, por ejemplo) no es un archivo: se dice con
 * su mensaje en vez de fallar en createObjectURL.
 * @param {unknown} blob @param {string} nombre
 */
export function guardarArchivo(blob, nombre) {
  if (!(blob instanceof Blob)) {
    const d = /** @type {{mensaje?: string, error?: string}} */ (blob ?? {});
    throw new ErrorApi(d.mensaje || d.error || 'La respuesta no es un archivo', 200);
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = nombre;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

// ───────────────────────────── sala (WebSocket) ─────────────────────────────

/**
 * Conexión con reconexión automática al gateway de sala.
 *
 * Con `latido` (C16), la pestaña manda cada 30 s el latido con los segundos desde la última
 * interacción en ella; sin latido, la base cierra la sesión del participante a los 90 s. El puesto
 * late siempre; la consola, solo mientras tiene abierta una sesión de escucha (`latir(true)`).
 * @param {{rol?: string, estudio?: number|null}} hola
 * @param {(m: any) => void} alMensaje
 * @param {(vivo: boolean) => void} [alEstado]
 * @param {{latido?: boolean}} [opciones]
 */
export function conectarSala(hola, alMensaje, alEstado, opciones = {}) {
  let ws = /** @type {WebSocket|null} */ (null);
  let cerrado = false;
  let espera = 1000;
  let latiendo = !!opciones.latido;
  const url = CFG.salaWs || `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/sala`;
  const enviar = (/** @type {any} */ m) => ws?.readyState === 1 && ws.send(JSON.stringify(m));
  const latido = crearLatido({ enviar: (m) => { if (latiendo) enviar(m); } });
  const interaccion = () => latido.interaccion();
  const eventos = EVENTOS_INTERACCION;
  eventos.forEach((t) => document.addEventListener(t, interaccion, { passive: true, capture: true }));
  const abrir = async () => {
    ws = new WebSocket(url);
    ws.onopen = async () => {
      espera = 1000;
      const token = sesion.devUid ? null : await sesion.token();
      ws?.send(JSON.stringify({ ...hola, token, dev_uid: sesion.devUid }));
      latido.latir();
      alEstado?.(true);
    };
    ws.onmessage = (e) => { try { alMensaje(JSON.parse(e.data)); } catch { /* mensaje inválido */ } };
    ws.onclose = () => {
      alEstado?.(false);
      if (!cerrado) setTimeout(abrir, espera = Math.min(espera * 2, 15000));
    };
  };
  abrir();
  const ping = setInterval(() => ws?.readyState === 1 && ws.send('{"tipo":"ping"}'), 25000);
  const pulso = setInterval(latido.latir, LATIDO_MS);
  return {
    enviar,
    cerrar: () => {
      cerrado = true; clearInterval(ping); clearInterval(pulso);
      eventos.forEach((t) => document.removeEventListener(t, interaccion, { capture: true }));
      ws?.close();
    },
    /** Una llamada acaba de llegar: la próxima interacción se informa en el momento. */
    urgente: () => latido.urgente(),
    /** @param {boolean} si */
    latir: (si) => { latiendo = si; if (si) latido.latir(); },
  };
}

// ───────────────────────────── filtro de listados (C15) ─────────────────────────────

/** @type {Map<string, {texto: string, sel: Record<string, string>}>} Vive mientras la página está abierta. */
const ESTADOS_FILTRO = new Map();
/** @type {Map<string, any>} El filtro vigente de cada listado (el último que se pintó). */
const FILTROS = new Map();

/**
 * C15: el filtro de todos los listados. Una caja que busca en las columnas que el listado declara
 * (sin mayúsculas ni tildes, mientras se escribe), hasta dos desplegables para los campos con valores
 * cerrados, la cuenta «12 de 48», y el aviso con «Limpiar filtro» cuando no queda nada. El filtro se
 * conserva mientras la página está abierta (también entre vistas y en cada actualización de la sala);
 * al recargar se limpia.
 *
 * Uso: `const f = crearFiltro({...})`; la barra (`f.barra()`) se pinta una vez, arriba del listado, y
 * cada vez que se pinta el listado se pasa por `f.aplicar(items)`. Si no queda nada, `f.vacio()`.
 * `alCambiar` vuelve a pintar el listado (no la barra, para no perder el foco).
 *
 * @param {{
 *   id: string,
 *   buscarEn: (x: any) => unknown[],
 *   placeholder?: string,
 *   desplegables?: { clave: string, etiqueta: string, valor: (x: any) => unknown, opciones: [string, string][], inicial?: string }[],
 *   alCambiar: () => void,
 * }} def
 */
export function crearFiltro(def) {
  // C19: un desplegable puede empezar elegido (usuarios activos, estudios no cerrados). «Limpiar
  // filtro» vuelve a todos, así un listado nunca queda vacío sin salida.
  const estado = ESTADOS_FILTRO.get(def.id)
    || { texto: '', sel: Object.fromEntries((def.desplegables || []).filter((d) => d.inicial).map((d) => [d.clave, String(d.inicial)])) };
  ESTADOS_FILTRO.set(def.id, estado);
  let total = 0, visibles = 0;
  const pintarCuenta = () => {
    const c = $(`[data-filtro="${def.id}"] .filtro-cuenta`);
    if (c) c.textContent = textoCuenta(visibles, total);
  };
  const f = {
    id: def.id,
    estado,
    /** La barra: se pinta una vez arriba del listado. */
    barra() {
      const sel = (def.desplegables || []).map((d) => `<select class="fselect filtro-sel" data-filtro-sel="${esc(def.id)}" data-clave="${esc(d.clave)}" aria-label="${esc(d.etiqueta)}">
        <option value="">${esc(d.etiqueta)}: todos</option>${d.opciones.map(([v, t]) =>
          `<option value="${esc(v)}" ${estado.sel[d.clave] === v ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select>`).join('');
      return `<div class="filtro" data-filtro="${esc(def.id)}">
        <input class="finput filtro-texto" type="search" data-filtro-texto="${esc(def.id)}" value="${esc(estado.texto)}"
          placeholder="${esc(def.placeholder || 'Buscar…')}" aria-label="${esc(def.placeholder || 'Buscar')}" autocomplete="off">
        ${sel}<span class="filtro-cuenta" aria-live="polite">${textoCuenta(visibles, total)}</span></div>`;
    },
    /** @template T @param {T[]} items @returns {T[]} */
    aplicar(items) {
      const r = aplicarFiltro(items, def, estado);
      total = items.length; visibles = r.length;
      pintarCuenta();
      return r;
    },
    activo: () => filtroActivo(estado),
    /** Vuelve a aplicar el filtro guardado (lo mismo que tocar la barra). */
    refrescar: () => def.alCambiar(),
    /** Lo que se muestra cuando el filtro no deja nada. @param {number} [columnas] para ir dentro de un tbody */
    vacio(columnas) {
      const h = `<div class="empty-state filtro-vacio"><span class="ei">🔍</span>Ningún resultado con este filtro.
        <button class="btn btn-outline btn-sm" data-limpiar-filtro="${esc(def.id)}">Limpiar filtro</button></div>`;
      return columnas ? `<tr><td colspan="${columnas}">${h}</td></tr>` : h;
    },
    limpiar() {
      estado.texto = ''; estado.sel = {};
      $$(`[data-filtro="${def.id}"] input, [data-filtro="${def.id}"] select`).forEach((/** @type {any} */ e) => { e.value = ''; });
      def.alCambiar();
    },
    /** P2: lo mismo, para pasárselo a la API cuando un listado deje de cargarse entero. */
    consulta: () => ({ q: estado.texto, ...estado.sel }),
  };
  FILTROS.set(def.id, { ...f, __alCambiar: def.alCambiar });
  return f;
}

// Un solo juego de escuchas para todos los filtros: los listados se vuelven a pintar y no hay que
// enlazar nada en cada uno.
document.addEventListener('input', (e) => {
  const t = /** @type {any} */ (e.target);
  const id = t?.dataset?.filtroTexto;
  if (!id || !FILTROS.has(id)) return;
  const f = FILTROS.get(id);
  f.estado.texto = t.value;
  f.__alCambiar();
});
document.addEventListener('change', (e) => {
  const t = /** @type {any} */ (e.target);
  const id = t?.dataset?.filtroSel;
  if (!id || !FILTROS.has(id)) return;
  const f = FILTROS.get(id);
  f.estado.sel[t.dataset.clave] = t.value;
  f.__alCambiar();
});
document.addEventListener('click', (e) => {
  const b = /** @type {any} */ (e.target)?.closest?.('[data-limpiar-filtro]');
  if (b && FILTROS.has(b.dataset.limpiarFiltro)) FILTROS.get(b.dataset.limpiarFiltro).limpiar();
});

/** Barra lateral oscura con logo, secciones y usuario. */
/** @param {any} yo @param {{id: string, icono: string, texto: string, seccion?: string}[]} items @param {string} activo */
export function barraLateral(yo, items, activo) {
  let seccion = '';
  const nav = items.map((i) => {
    let h = '';
    if (i.seccion && i.seccion !== seccion) { seccion = i.seccion; h += `<div class="sidebar-section-label">${esc(seccion)}</div>`; }
    return h + `<button class="nav-item ${i.id === activo ? 'active' : ''}" data-nav="${esc(i.id)}"><span class="nav-icon">${i.icono}</span>${esc(i.texto)}</button>`;
  }).join('');
  return `<aside class="sidebar"><div class="sidebar-top"><img class="logo-horizontal-white" src="/img/logo-horizontal-blanco.png" alt="Equipos Consultores"></div>
    ${nav}
    <div class="sidebar-footer"><div class="user-pill"><div class="user-avatar">${esc((yo.nombre || '?')[0])}</div>
    <div class="user-info-wrap"><div class="user-email">${esc(yo.nombre)}</div><div class="user-role">${esc(yo.roles.join(' · '))}</div></div></div>
    <div class="row">${otrasPantallas(yo)}</div>
    <button class="btn btn-outline btn-full btn-sm mt" id="salir" style="border-color:rgba(255,255,255,0.2); color:rgba(255,255,255,0.85);">Cerrar sesión</button></div></aside>`;
}

/** @param {any} yo */
function otrasPantallas(yo) {
  const l = [];
  if (yo.roles.includes('administrador') || yo.roles.includes('investigador')) l.push(['/admin.html', 'Admin']);
  if (yo.roles.some((/** @type {string} */ r) => r === 'supervisor' || r === 'administrador')) l.push(['/supervision.html', 'Sala']);
  // C32, R32.4: el investigador entra a la consola solo para el detalle de llamadas.
  else if (yo.roles.includes('investigador')) l.push(['/supervision.html', 'Detalle de llamadas']);
  if (yo.roles.includes('administrador') || yo.roles.includes('investigador')) l.push(['/editor.html', 'Editor']);
  if (yo.roles.some((/** @type {string} */ r) => r === 'administrador' || r === 'supervisor' || r === 'investigador')) l.push(['/tablero.html', 'Tablero']);
  if (yo.roles.includes('encuestador') || yo.roles.includes('supervisor')) l.push(['/estacion.html', 'Puesto']);
  return l.filter(([u]) => u !== location.pathname).map(([u, t]) => `<a class="badge badge-user" style="text-decoration:none" href="${u}">${t}</a>`).join('');
}
