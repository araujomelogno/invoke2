// @ts-check
/**
 * C57, R57.4: la pantalla de Observabilidad (Administración, solo administrador). Arma el HTML de lo
 * que devuelve `GET /api/observabilidad`; no toca el DOM, así se prueba en node. `admin.js` la pinta y
 * la refresca cada 30 s mientras está a la vista.
 *
 * C108 (R108.5): el aviso de caída del tronco. Su texto (`textoAlertaRed`) lo usa también el cartel de la Sala
 * (supervision.js); es gemelo de `observabilidad.texto_alerta_red` en Python.
 */

import { htmlRecalculos } from './recalculo-reglas.js';

/** @param {any} s */
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c);

export const REFRESCO_MS = 30000;

/** La hora de un instante en la zona del sistema. @param {string} t @param {string} zona */
export const hora = (t, zona) => {
  try { return new Date(t).toLocaleTimeString('es-UY', { hourCycle: 'h23', timeZone: zona }); } catch { return String(t); }
};
export const SIN_DATO = 'sin dato';

const COLOR = /** @type {Record<string, string>} */ ({ verde: 'completa', amarillo: 'sin_salida', rojo: 'no_ficho', gris: 'inactivo' });
const TEXTO = /** @type {Record<string, string>} */ ({ verde: 'Bien', amarillo: 'Atención', rojo: 'Falla', gris: 'Sin datos' });

/** @param {string} color @param {string} [texto] */
export const semaforo = (color, texto) => `<span class="est est-${COLOR[color] || 'inactivo'}" data-semaforo="${esc(color)}">${esc(texto ?? TEXTO[color] ?? color)}</span>`;

/** Bytes legibles. @param {number|null|undefined} n */
export function bytes(n) {
  if (n == null) return SIN_DATO;
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let v = n, i = 0;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toLocaleString('es-UY', { maximumFractionDigits: i ? 1 : 0 })} ${u[i]}`;
}

/** Una proporción (0..1) como porcentaje; null es «sin dato», nunca 0. @param {number|null|undefined} p */
export const pct = (p) => (p == null ? SIN_DATO : `${(p * 100).toLocaleString('es-UY', { maximumFractionDigits: 1 })} %`);

/** Un número con unidad; null es «sin dato». @param {number|null|undefined} v @param {string} unidad */
export const num = (v, unidad = '') => (v == null ? SIN_DATO : `${Number(v).toLocaleString('es-UY', { maximumFractionDigits: 1 })}${unidad ? ` ${unidad}` : ''}`);

/** Un porcentaje que ya viene en 0..100 (30 → «30 %», 13.3 → «13,3 %»). @param {number|null|undefined} v */
export const porcentaje = (v) => (v == null ? SIN_DATO : `${Number(v).toLocaleString('es-UY', { maximumFractionDigits: 1 })} %`);

/**
 * C108, R108.5: el texto del aviso, con los parámetros con que se abrió. Con 20 y 10 es el del pedido.
 * @param {{ umbral_pct: number, ventana_min: number }} a
 */
export function textoAlertaRed(a) {
  return `Más del ${a.umbral_pct} % de las llamadas de los últimos ${a.ventana_min} minutos fallan por la red del operador. Revisá el tronco antes de seguir.`;
}

/** «9 de 30 llamadas (30 %)». @param {{ fallas: number, llamadas: number, porcentaje: number|null }} a */
export const resumenAlertaRed = (a) => `${a.fallas} de ${a.llamadas} llamadas (${porcentaje(a.porcentaje)})`;

/** «31/12 21:05» en la zona del sistema. @param {string} t @param {string} zona */
const diaHora = (t, zona) => {
  try { return new Date(t).toLocaleString('es-UY', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: zona }); } catch { return String(t); }
};

/** El cartel de arriba de la pantalla, solo con el aviso abierto. @param {any} v el aviso abierto o null @param {string} zona */
function cartelAlertaRed(v, zona) {
  if (!v) return '';
  return `<div class="alert alert-error" id="obs-alerta-red" role="alert"><span><b>${esc(textoAlertaRed(v))}</b>
    Desde las ${esc(hora(v.iniciada_en, zona).slice(0, 5))} · ${esc(resumenAlertaRed(v))}.</span></div>`;
}

/**
 * C108, R108.5: el aviso de caída del tronco: la medición de ahora y los últimos episodios (cuándo empezó y terminó
 * cada uno, con el porcentaje al empezar y al terminar). @param {any} a `alerta_red` de /api/observabilidad @param {string} zona
 */
export function htmlAlertaRed(a, zona) {
  const m = a.medicion;
  const estado = a.vigente ? semaforo('rojo', 'Abierto') : semaforo('verde', 'Sin aviso');
  const episodios = a.episodios.length
    ? `<table class="mt" id="obs-episodios-red"><thead><tr><th>Empezó</th><th>Terminó</th><th class="num">Al empezar</th><th class="num">Al terminar</th></tr></thead><tbody>${
      a.episodios.map((/** @type {any} */ x) => `<tr><td>${esc(diaHora(x.inicio, zona))}</td>
        <td>${x.fin ? `${esc(diaHora(x.fin, zona))}` : '<b>sigue abierto</b>'}</td>
        <td class="num">${esc(porcentaje(x.porcentaje_inicio))} de ${esc(x.llamadas_inicio)}</td>
        <td class="num">${x.fin ? `${esc(porcentaje(x.porcentaje_fin))} de ${esc(x.llamadas_fin)}` : '—'}</td></tr>`).join('')}</tbody></table>`
    : '<p class="small muted mt">Todavía no hubo ningún aviso.</p>';
  return `<div class="card obs-bloque" id="obs-aviso-red"><div class="card-header"><h3>Aviso de caída del tronco</h3>${estado}</div>
    <div class="card-body"><p>Ahora: <b>${esc(m.fallas)} de ${esc(m.llamadas)} llamadas</b> (${esc(porcentaje(m.porcentaje))}) terminaron por la red del operador en los últimos ${esc(m.ventana_min)} minutos.
      ${m.llamadas < m.minimo ? `Hacen falta al menos ${esc(m.minimo)} para que el aviso aparezca o se vaya.` : ''}</p>
      <h4 class="mt">Últimos avisos</h4>${episodios}<p class="small muted mt">${esc(a.regla)}</p></div></div>`;
}

/** @param {string} titulo @param {any} b @param {string} cuerpo */
function bloque(titulo, b, cuerpo) {
  const motivos = (b.motivos || []).length ? `<ul class="obs-motivos">${b.motivos.map((/** @type {string} */ m) => `<li>${esc(m)}</li>`).join('')}</ul>` : '';
  return `<div class="card obs-bloque"><div class="card-header"><h3>${esc(titulo)}</h3>${semaforo(b.semaforo)}</div>
    <div class="card-body">${motivos}${cuerpo}<p class="small muted mt">${esc(b.regla)}</p></div></div>`;
}

/** @param {any} s */
function filaServicio(s) {
  if (!s.instancias.length) {
    return `<tr><td class="td-strong">${esc(s.servicio)}</td><td>${semaforo(s.semaforo)}</td><td colspan="3" class="td-muted">${esc(s.motivo || 'sin latidos')}</td></tr>`;
  }
  return s.instancias.map((/** @type {any} */ i, /** @type {number} */ k) => {
    const d = i.datos || {};
    const extra = s.servicio === 'ari'
      ? `Asterisk: ${d.asterisk ? 'conectado' : 'desconectado'}${d.desde ? ` desde ${esc(String(d.desde).slice(0, 16).replace('T', ' '))}` : ''} · tronco: ${esc(d.tronco || SIN_DATO)}${d.llamadas != null ? ` · ${esc(d.llamadas)} en curso` : ''}`
      : s.servicio === 'pacer' ? `${esc(d.estudios ?? SIN_DATO)} estudio(s) en power o predictivo · ciclo ${esc(num(d.ciclo_ms, 'ms'))}`
      : s.servicio === 'sala' ? `${esc(d.puestos ?? SIN_DATO)} puesto(s) · ${esc(d.supervisores ?? 0)} supervisor(es)`
      : `${esc(d.fase || '')}${d.resultado ? ` · ${esc(d.resultado)}` : ''}${d.detalle ? ` · ${esc(d.detalle)}` : ''}`;
    const sem = k === 0 ? semaforo(s.semaforo) : i.reemplazada ? semaforo('gris', 'Reemplazada') : i.semaforo ? semaforo(i.semaforo) : '';
    return `<tr${i.reemplazada ? ' class="td-muted"' : ''}><td class="td-strong">${k === 0 ? esc(s.servicio) : ''}</td><td>${sem}</td>
      <td>hace ${esc(i.hace)}<div class="small muted">${esc(i.instancia)}</div></td><td class="small">${esc(i.revision || SIN_DATO)}</td><td class="small">${extra}</td></tr>`;
  }).join('');
}

/** @param {any} b */
function servicios(b) {
  return `<div class="table-wrap"><table><thead><tr><th>Servicio</th><th>Estado</th><th>Último latido</th><th>Revisión</th><th>Detalle</th></tr></thead>
    <tbody>${b.servicios.map(filaServicio).join('')}</tbody></table></div>`;
}

/** @param {any} b @param {string} zona */
function base(b, zona) {
  const conex = b.conexiones.map((/** @type {any} */ c) => `<tr><td>${esc(c.servicio)}</td><td class="num">${esc(c.n)}</td></tr>`).join('');
  const tablas = b.tablas.map((/** @type {any} */ t) => `<tr><td>${esc(t.tabla)}</td><td class="num">${esc(bytes(t.bytes))}</td></tr>`).join('');
  const largas = b.largas.length
    ? `<h4 class="mt">Consultas de más de 30 s</h4><table><thead><tr><th>Servicio</th><th>Desde</th><th>Segundos</th></tr></thead><tbody>${b.largas.map((/** @type {any} */ l) =>
      `<tr><td>${esc(l.servicio)}</td><td>${esc(hora(l.desde, zona))}</td><td class="num">${esc(l.segundos)}</td></tr>`).join('')}</tbody></table>`
    : '<p class="small muted mt">Ninguna consulta de más de 30 s.</p>';
  const hist = b.historia.length >= 2
    ? `${esc(bytes(b.historia[0].tamano))} el ${esc(b.historia[0].dia)} → ${esc(bytes(b.historia[b.historia.length - 1].tamano))} el ${esc(b.historia[b.historia.length - 1].dia)}`
    : 'todavía no hay dos mediciones diarias';
  return `<div class="stat-grid">
      <div class="stat s-total"><div class="stat-num">${esc(bytes(b.tamano))}</div><div class="stat-label">Tamaño${b.disco ? ` de ${esc(bytes(b.disco))} (${esc(pct(b.uso_disco))})` : ''}</div></div>
      <div class="stat"><div class="stat-num">${esc(b.en_uso)} / ${esc(b.maximo)}</div><div class="stat-label">Conexiones (${esc(pct(b.uso_conexiones))})</div></div>
      <div class="stat"><div class="stat-num">${b.dias_al_80 == null ? '—' : esc(b.dias_al_80)}</div><div class="stat-label">Días para el 80 % del disco</div></div>
    </div>
    <p class="small muted">Últimos 30 días: ${hist}.${b.disco ? '' : ' Para calcular los días al 80 %, el despliegue declara el disco en INVOKE_DISCO_DB_GB.'}</p>
    <div class="obs-dos mt"><div><h4>Conexiones por servicio</h4><table><tbody>${conex}</tbody></table></div>
    <div><h4>Tablas más grandes</h4><table><tbody>${tablas}</tbody></table></div></div>${largas}`;
}

/** @param {any} t */
function telefonia(t) {
  /** @param {string} n @param {any} h @param {any} d */
  const fila = (n, h, d) => `<tr><td>${n}</td><td class="num">${h}</td><td class="num">${d}</td></tr>`;
  const { hora: h, hoy: d } = t;
  const fallas = d.fallas_por_causa.length ? d.fallas_por_causa.map((/** @type {any} */ f) => `${esc(f.etiqueta)} (${esc(f.causa)}): ${esc(f.n)}`).join(' · ') : 'ninguna hoy';
  const causas = d.causas.map((/** @type {any} */ c) => `<tr><td>${esc(c.causa)}</td><td>${esc(c.etiqueta || '')}</td><td class="num">${esc(c.n)}</td></tr>`).join('')
    || '<tr><td colspan="3" class="td-muted">Ninguna llamada terminó hoy.</td></tr>';
  // C90: en curso contra el tope global (R90.8), las que el umbral ignora (R90.10) y los rechazos del
  // tope de la última hora, automático y manual por separado (R90.11).
  const tope = t.tope == null
    ? `<div class="stat s-free"><div class="stat-num">${esc(t.en_curso)}</div><div class="stat-label">Llamadas en curso</div></div>`
    : `<div class="stat s-free" id="obs-tope"><div class="stat-num">${esc(t.en_curso)} / ${esc(t.tope)}</div><div class="stat-label">Llamadas en curso / tope</div></div>
      <div class="stat${t.huerfanas ? ' s-warn' : ''}" title="Sin terminar hace más de ${esc(t.umbral_min)} min. El tope no las cuenta. Si no es 0, algo se rompió."><div class="stat-num">${esc(t.huerfanas)}</div><div class="stat-label">Ignoradas por antigüedad (más de ${esc(t.umbral_min)} min)</div></div>
      <div class="stat" title="Originaciones que el tope rechazó en la última hora. Si el manual crece, hace falta reservar canales para el discado manual."><div class="stat-num">${esc(t.rechazos_hora?.pacer ?? 0)} · ${esc(t.rechazos_hora?.manual ?? 0)}</div><div class="stat-label">Rechazadas por el tope (última hora): automático · manual</div></div>`;
  return `<div class="stat-grid">${tope}
      <div class="stat"><div class="stat-num">${esc(pct(d.abandono))}</div><div class="stat-label">Abandono del predictivo hoy</div></div></div>
    <div class="obs-dos"><div><table><thead><tr><th></th><th class="num">Última hora</th><th class="num">Hoy</th></tr></thead><tbody>
      ${fila('Originadas', esc(h.originadas), esc(d.originadas))}
      ${fila('Atendidas', `${esc(h.atendidas)} (${esc(pct(h.atendidas_pct))})`, `${esc(d.atendidas)} (${esc(pct(d.atendidas_pct))})`)}
      ${fila('Contestador', esc(h.contestador), esc(d.contestador))}
      ${fila('Fallas del tronco', esc(h.fallas_tronco), esc(d.fallas_tronco))}
      ${fila('Administrativas', esc(h.administrativas), esc(d.administrativas))}
    </tbody></table><p class="small muted mt">Fallas del tronco hoy: ${fallas}.</p></div>
    <div><h4>Causas de fin más frecuentes hoy</h4><table><tbody>${causas}</tbody></table></div></div>`;
}

/** @param {string} nombre @param {any} t @param {boolean} puesto */
function tramo(nombre, t, puesto) {
  /** @param {any} p */
  const col = (p) => `<td class="num">${esc(p.muestras)}</td><td class="num">${esc(pct(p.degradadas_pct))}</td>
    <td class="num">${esc(num(p.jitter_p50, 'ms'))} / ${esc(num(p.jitter_p95, 'ms'))}</td>
    <td class="num">${esc(num(p.perdida_p50, '%'))} / ${esc(num(p.perdida_p95, '%'))}</td><td class="num">${esc(num(p.rtt_p50, 'ms'))}</td>`;
  const extra = puesto
    ? `<p class="small mt">Por TURN en la última hora: ${esc(t.por_turn)} puesto(s).</p>${t.peores.length ? `<table class="mt"><thead><tr><th>Peores hoy</th><th class="num">Muestras</th><th class="num">Degradadas</th><th class="num">Pérdida media</th><th class="num">Jitter medio</th></tr></thead><tbody>${t.peores.map((/** @type {any} */ p) =>
      `<tr><td>${esc(p.nombre)}${p.por_turn ? ' <span class="badge badge-user">TURN</span>' : ''}</td><td class="num">${esc(p.muestras)}</td><td class="num">${esc(p.degradadas)}</td><td class="num">${esc(num(p.perdida_media, '%'))}</td><td class="num">${esc(num(p.jitter_medio, 'ms'))}</td></tr>`).join('')}</tbody></table>` : ''}`
    : `<p class="small mt">Lo que el proveedor recibe de nosotros hoy (RTCP): jitter ${esc(num(t.hoy.tx_jitter_p50, 'ms'))}, pérdida ${esc(num(t.hoy.tx_perdida_p50, '%'))}. Sin RTCP del proveedor queda «${SIN_DATO}».</p>`;
  return `<h4>${esc(nombre)}</h4><div class="table-wrap"><table><thead><tr><th></th><th class="num">Muestras</th><th class="num">Degradadas</th><th class="num">Jitter p50 / p95</th><th class="num">Pérdida p50 / p95</th><th class="num">RTT p50</th></tr></thead>
    <tbody><tr><td>Última hora</td>${col(t.hora)}</tr><tr><td>Hoy</td>${col(t.hoy)}</tr></tbody></table></div>${extra}`;
}

/** @param {any} q */
const calidad = (q) => tramo('Puesto ↔ PBX (navegador)', q.puesto, true) + '<div class="mt"></div>' + tramo('PBX ↔ proveedor (tronco)', q.tronco, false);

/** El HTML de la pantalla entera. @param {any} e lo que devuelve /api/observabilidad */
export function htmlObservabilidad(e) {
  const g = e.general;
  const aviso = g.semaforo === 'verde' ? 'alert-success' : g.semaforo === 'rojo' ? 'alert-error' : g.semaforo === 'amarillo' ? 'alert-warn' : 'alert-info';
  const resumen = g.motivos.length ? g.motivos.map((/** @type {string} */ m) => esc(m)).join(' · ')
    : g.semaforo === 'verde' ? 'Todo en orden.' : 'Sin datos suficientes.';
  const panel = e.panel_infra
    ? `<a class="btn btn-outline btn-sm" href="${esc(e.panel_infra)}" target="_blank" rel="noopener">Infraestructura en Google Cloud</a>`
    : '<span class="small muted">Infraestructura en Google Cloud: el despliegue no declaró el enlace (INVOKE_PANEL_MONITOREO_URL).</span>';
  return `${cartelAlertaRed(e.alerta_red?.vigente, e.zona)}<div class="alert ${aviso}" id="obs-general">${semaforo(g.semaforo)} <span>${resumen}</span></div>
    <div class="row mb"><span class="small muted">Actualizado ${esc(hora(e.ahora, e.zona))} · se refresca cada 30 s · zona ${esc(e.zona)}</span><span class="obs-espacio"></span>${panel}</div>
    ${bloque('Servicios', e.servicios, servicios(e.servicios))}
    ${bloque('Base', e.base, base(e.base, e.zona))}
    ${bloque('Telefonía, todo el sistema', e.telefonia, telefonia(e.telefonia))}
    ${e.alerta_red ? htmlAlertaRed(e.alerta_red, e.zona) : ''}
    ${bloque('Calidad del audio, por tramo', e.calidad, calidad(e.calidad))}
    ${e.recalculos ? bloque('Recálculos de casos', e.recalculos, htmlRecalculos(e.recalculos, e.zona)) : ''}`;
}
