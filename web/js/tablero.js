// @ts-check
/**
 * Tablero propio de operativos (specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md).
 *
 * Se mira en diferido: cada vista pide su endpoint con el estudio y el período
 * elegidos, y los números vienen ya calculados por las mismas funciones que los
 * reportes y la consola. Acá solo se dibuja; ninguna cuenta se rehace en el navegador.
 *
 * Un rol sin ninguna vista (el encuestador) ve un 403 explícito, no una pantalla vacía
 * ni una redirección: el hosting es estático, así que el 403 lo pinta la página.
 */
import { $, $$, api, barraLateral, crearFiltro, descargar, encabezado, ErrorApi, esc, fechaHora, iniciarSesion, pantallaDe, salir, toast } from './comun.js';
import { completasContraObjetivo, barrasTasa, escalonesN, grillaAbandono } from './graficos.js';
import { PERIODOS, conFormato, consultaPeriodo, hoyEn, nombreExcel, vistasPara } from './tablero-vistas.js';
import { MODOS_SUPLENTES, cuentasTablero } from './suplentes.js';
import { minSeg } from './duracion-simulada.js';
import { hms } from './inactividad-reglas.js';

/** @type {any} */
const S = { yo: null, vistas: [], vista: null, estudios: [], estudio: null, periodo: 'operativo', fechas: {}, datos: null, ruta: null, despues: null };

const FRANJA_FUERA = 'fuera_de_franja';

/** El 403 de la página: el rol no tiene ninguna vista del tablero. */
function prohibido(/** @type {string} */ detalle = '') {
  $('#app').innerHTML = `<div class="center-screen"><div class="card" style="max-width:520px;width:100%">
    <div class="card-body"><div class="empty-state"><span class="ei">⛔</span>
    <h2 style="margin-bottom:.5rem">403 · Sin acceso al tablero</h2>
    <p>${esc(detalle || 'Tu rol no habilita ninguna vista del tablero de operativos. Lo ven administración, supervisión e investigación.')}</p>
    <p class="mt"><a class="btn btn-primary btn-sm" href="${pantallaDe(S.yo)}">Volver a mi pantalla</a></p></div></div></div></div>`;
}

function pintar() {
  const vista = S.vistas.find((/** @type {any} */ v) => v.id === S.vista);
  const items = S.vistas.map((/** @type {any} */ v, /** @type {number} */ i) => ({ id: v.id, icono: v.icono, texto: v.texto, seccion: i === 0 ? 'Tablero' : undefined }));
  $('#app').innerHTML = barraLateral(S.yo, items, S.vista) +
    `<main class="main" id="main">${encabezado('Tablero', vista.texto, vista.sub)}<div id="contenido"><div class="center-screen" style="min-height:30vh"><div class="spinner"></div></div></div></main>`;
  $$('[data-nav]').forEach((b) => { b.onclick = () => { S.vista = b.dataset.nav; history.replaceState(null, '', `#${S.vista}`); pintar(); }; });
  $('#salir').onclick = salir;
  $('#ph-acciones').innerHTML = selectores(vista) +
    '<button class="btn btn-outline btn-sm" id="exportar" disabled title="Baja esta vista, con el estudio y el período elegidos">Exportar a Excel</button>';
  enlazarSelectores();
  $('#exportar').onclick = exportar;
  cargar();
}

/** @param {any} vista */
function selectores(vista) {
  if (vista.id === 'resumen') return '';
  let h = `<select class="fselect" id="sel-estudio" style="width:auto">${S.estudios.map((/** @type {any} */ e) =>
    `<option value="${e.id}" ${e.id === S.estudio ? 'selected' : ''}>${esc(e.codigo)} · ${esc(e.nombre)}${e.estado !== 'activo' ? ` (${esc(e.estado)})` : ''}</option>`).join('')}</select>`;
  if (vista.periodo) {
    h += `<select class="fselect" id="sel-periodo" style="width:auto">${PERIODOS.map((p) =>
      `<option value="${p.id}" ${p.id === S.periodo ? 'selected' : ''}>${esc(p.texto)}</option>`).join('')}</select>`;
    if (S.periodo === 'fechas') {
      h += `<input type="date" class="fselect" id="f-desde" style="width:auto" value="${esc(S.fechas.desde || '')}">` +
        `<input type="date" class="fselect" id="f-hasta" style="width:auto" value="${esc(S.fechas.hasta || '')}">`;
    }
  }
  return h;
}

function enlazarSelectores() {
  const se = $('#sel-estudio');
  if (se) se.onchange = () => { S.estudio = Number(se.value); cargar(); };
  const sp = $('#sel-periodo');
  if (sp) sp.onchange = () => { S.periodo = sp.value; pintar(); };
  for (const k of ['desde', 'hasta']) {
    const f = $(`#f-${k}`);
    if (f) f.onchange = () => { S.fechas[k] = f.value; cargar(); };
  }
}

function estudioElegido() {
  return S.estudios.find((/** @type {any} */ e) => e.id === S.estudio);
}

async function cargar() {
  const c = $('#contenido');
  if (S.vista !== 'resumen' && !S.estudio) { c.innerHTML = vacio('No hay estudios para mostrar.'); return; }
  const est = estudioElegido();
  const q = consultaPeriodo(S.periodo, hoyEn(est?.zona_horaria || 'America/Montevideo'), S.fechas);
  const ruta = {
    operativo: `/api/estudios/${S.estudio}/tablero/operativo${q}`,
    sala: `/api/estudios/${S.estudio}/tablero/sala${q}`,
    muestra: `/api/estudios/${S.estudio}/tablero/muestra`,
    resumen: '/api/tablero/resumen',
  }[S.vista];
  const pedida = S.vista;
  S.datos = null;
  const b = $('#exportar');
  if (b) b.disabled = true;
  try {
    const d = await api('GET', ruta);
    if (pedida !== S.vista) return;
    S.datos = d;
    S.ruta = ruta;
    if (b) b.disabled = false;
    S.despues = null;
    c.innerHTML = ({ operativo: vOperativo, sala: vSala, muestra: vMuestra, resumen: vResumen })[S.vista](d);
    S.despues?.(); // los listados con filtro (C15) se pintan cuando su tarjeta ya está en la página
  } catch (e) {
    if (e instanceof ErrorApi && e.estado === 403) { prohibido(e.message); return; }
    c.innerHTML = `<div class="alert alert-error">⚠️ ${esc(/** @type {Error} */ (e).message)}</div>`;
  }
}

/** Baja la vista que se está mirando como libro de Excel: misma ruta, mismos parámetros. */
async function exportar() {
  if (!S.datos || !S.ruta) return;
  const b = $('#exportar');
  b.disabled = true;
  try {
    const est = estudioElegido();
    await descargar(conFormato(S.ruta, 'xlsx'), nombreExcel(S.vista, S.datos, hoyEn(est?.zona_horaria || 'America/Montevideo')));
  } catch (e) {
    toast(/** @type {Error} */ (e).message, 'err');
  } finally {
    b.disabled = false;
  }
}

// ───────────────────────────── piezas ─────────────────────────────

/** @param {string} t */
const vacio = (t) => `<div class="card"><div class="card-body"><div class="empty-state"><span class="ei">📭</span>${esc(t)}</div></div></div>`;

/** @param {string|number} n @param {string} etiqueta @param {string} [clase] @param {string} [extra] */
const stat = (n, etiqueta, clase = '', extra = '') =>
  `<div class="stat ${clase}"><div class="stat-num">${n}</div><div class="stat-label">${esc(etiqueta)}</div>${extra ? `<div class="small muted mt">${extra}</div>` : ''}</div>`;

/** @param {string} titulo @param {string} cuerpo @param {string} [derecha] @param {boolean} [tight] */
const tarjeta = (titulo, cuerpo, derecha = '', tight = false) =>
  `<div class="card mb"><div class="card-header"><span class="card-header-title">${esc(titulo)}</span>${derecha ? `<span class="small muted">${derecha}</span>` : ''}</div>` +
  `<div class="card-body ${tight ? 'tight' : ''}">${cuerpo}</div></div>`;

/**
 * C15: una tarjeta con un listado filtrable. La barra se pinta una vez; el cuerpo, cada vez que
 * cambia el filtro. La exportación a Excel baja la vista entera, sin filtrar.
 * @param {string} titulo @param {any} f el filtro (crearFiltro) @param {any[]} items
 * @param {string[]} cab @param {(x: any) => (string | number)[]} fila @param {string} [derecha]
 */
function tarjetaFiltrada(titulo, f, items, cab, fila, derecha = '') {
  const id = `t-${f.id}`;
  f.alCambiarCuerpo = () => {
    const vis = f.aplicar(items);
    $(`#${id}`).innerHTML = !items.length ? '<div class="empty-state">Sin datos.</div>' : !vis.length ? f.vacio() : tabla(cab, vis.map(fila));
  };
  S.despues = f.alCambiarCuerpo;
  return `<div class="card mb"><div class="card-header"><span class="card-header-title">${esc(titulo)}</span>${derecha ? `<span class="small muted">${derecha}</span>` : ''}</div>` +
    `<div class="card-header">${f.barra()}</div><div class="card-body tight" id="${id}"></div></div>`;
}

/** @param {string[]} cab @param {(string|number)[][]} filas */
const tabla = (cab, filas) => filas.length
  ? `<div class="table-wrap"><table><thead><tr>${cab.map((h) => `<th>${h}</th>`).join('')}</tr></thead>` +
    `<tbody>${filas.map((f) => `<tr>${f.map((x) => `<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
  : '<div class="empty-state">Sin datos.</div>';

/** El texto de una tasa tal como lo decide la regla de los 30 casos («x de y» o porcentaje). @param {any} t */
const tasa = (t) => (t ? esc(t.texto) : '—');

/** @param {any} p */
const periodoTexto = (p) => (String(p.desde) === String(p.hasta) ? esc(p.desde) : `${esc(p.desde)} → ${esc(p.hasta)}`);

/** @param {string} f */
const franja = (f) => (f === FRANJA_FUERA ? 'Fuera de franja' : esc(f));

// ───────────────────────────── Operativo ─────────────────────────────

/** @param {any} d */
function vOperativo(d) {
  const c = d.completas, pr = c.proyeccion, auto = d.estudio.discador_automatico;
  const proy = {
    estimada: `${esc(pr.fecha_estimada)}`, alcanzado: 'Alcanzado', sin_objetivo: 'Sin objetivo', sin_ritmo: 'Sin ritmo aún',
  }[/** @type {'estimada'|'alcanzado'|'sin_objetivo'|'sin_ritmo'} */ (pr.estado)];
  const ab = d.abandono.total;
  let h = `<p class="small muted mb">Período ${periodoTexto(d.periodo)} · ${d.dias_campo} días de campo en el operativo</p>`;
  h += '<div class="stat-grid">' +
    stat(`${c.acumuladas}${c.objetivo ? ` <span class="small muted">/ ${c.objetivo}</span>` : ''}`, 'Completas acumuladas', 's-total') +
    stat(c.en_periodo, 'Completas en el período', 's-ok', c.fuera_marco_en_periodo ? `${c.fuera_marco_en_periodo} de origen fuera de marco` : '') +
    stat(proy, 'Fecha estimada de cierre', 's-free',
      pr.estado === 'estimada' ? `${esc(String(pr.ritmo).replace('.', ','))} completas por día de campo · ${esc(pr.advertencia)}` : esc(pr.advertencia)) +
    (auto ? stat(`${tasa(ab.real)}`, 'Abandono real', ab.real.valor != null && ab.real.valor > d.abandono.objetivo ? 's-bad' : 's-ok',
      `Reportado: ${tasa(ab.reportada)} · objetivo ${esc(String(d.abandono.objetivo * 100).replace('.', ','))} %`) : '') +
    stat(d.descartadas, 'Descartadas', 's-warn', 'Llamadas que el discador soltó sin encuestador. No son intentos ni abandonos.') +
    // C108 (P1): las llamadas no atendidas que terminaron por una falla de la red del operador.
    stat(d.fallas_red, 'Fallas de red', d.fallas_red ? 's-bad' : 's-ok', 'Causas Q.850 34, 38, 41 y 42. No cuentan como intento.') +
    stat(tasa(d.contactabilidad), 'Contactabilidad', 's-free', 'Contactos humanos sobre intentos') +
    // C99, R99.9: tiempo y tramos, no una tasa (un «% inactivo» sería una fórmula nueva).
    (d.inactividad ? stat(esc(hms(d.inactividad.inactivo_s)), 'Tiempo inactivo', 's-warn',
      `en ${d.inactividad.tramos} ${d.inactividad.tramos === 1 ? 'tramo' : 'tramos'} · de ${esc(hms(d.inactividad.asignado_s))} con un caso asignado`) : '') +
    '</div>';

  h += tarjeta('Completas contra objetivo', completasContraObjetivo(
    d.serie.map((/** @type {any} */ s) => ({ dia: String(s.dia), completas: s.completas, acumuladas: s.acumuladas })), c.objetivo));

  if (auto) {
    h += tarjeta('N vigente del discador', escalonesN({ ...d.n, desde: String(d.n.desde), hasta: String(d.n.hasta) }, { formatoHora: fechaHora }) +
      `<div class="mt">${tabla(['Cuándo', 'N', 'Quién', 'Motivo'], d.n.escalones.map((/** @type {any} */ e) =>
        [esc(fechaHora(e.t)), `${esc(e.n_anterior ?? '—')} → <b>${esc(e.n)}</b>`, esc(e.origen), esc(e.motivo)]))}</div>`,
      'escalonado: cada salto es un ajuste con su motivo');
  }

  const conLlamadas = d.serie.filter((/** @type {any} */ s) => s.llamadas > 0);
  h += tarjeta('Fallas de red por día', tabla(['Día', 'Llamadas', 'Fallas de red'],
    conLlamadas.map((/** @type {any} */ s) => [esc(s.dia), s.llamadas, s.fallas_red])),
  'llamadas no atendidas que terminaron por una falla de la red del operador');

  const fr = d.por_franja;
  h += tarjeta('Por franja', tabla(
    ['Franja', 'Llamadas', 'Intentos', 'Contactabilidad', ...(auto ? ['Abandono real', 'Abandono reportado'] : []), 'Descartadas', 'Completas', 'Frescos'],
    fr.map((/** @type {any} */ f) => [franja(f.franja), f.llamadas, f.intentos, tasa(f.contactabilidad),
      ...(auto ? [tasa(f.abandono.real), tasa(f.abandono.reportada)] : []), f.descartadas, f.completas, `${f.frescos} de ${f.frescos + f.reintentos}`])) +
    `<div class="mt">${barrasTasa(fr.map((/** @type {any} */ f) => ({ etiqueta: f.franja === FRANJA_FUERA ? 'Fuera de franja' : f.franja, tasa: f.contactabilidad })))}</div>`,
  'contactabilidad por franja; con menos de 30 intentos se muestra «x de y»');

  if (auto) {
    const franjas = fr.map((/** @type {any} */ f) => f.franja);
    h += tarjeta('Abandono real por día y franja', d.abandono.grilla.length
      ? `<div class="table-wrap">${grillaAbandono(d.abandono.grilla, franjas, d.abandono.objetivo, { [FRANJA_FUERA]: 'Fuera de franja' })}</div><p class="small muted mt">${esc(d.abandono.nota)}</p>`
      : '<div class="empty-state">Sin llamadas en el período.</div>');
    h += '<div class="grid-2">' +
      tarjeta('Detector de contestador (AMD)', `<div class="stat-grid">${stat(d.amd.detectadas, 'Detectadas como máquina')}${stat(d.amd.falsos_positivos, 'Falsos positivos (32)', 's-warn')}${stat(tasa(d.amd.tasa_falsos_positivos), 'Tasa de falsos positivos')}</div>`) +
      tarjeta('Reparto de frescos', `<div class="stat-grid">${stat(tasa(d.reparto.efectivo), 'Frescos entregados', 's-free', `${d.reparto.frescos} frescos · ${d.reparto.reintentos} reintentos`)}${stat(`${esc(String(Math.round(d.reparto.configurada * 100)))} %`, 'Proporción configurada')}</div>`) +
      '</div>';
  }
  return h;
}

// ───────────────────────────── Sala ─────────────────────────────

/** @param {any} d */
function vSala(d) {
  const num = (/** @type {any} */ v, n = 1) => (v == null ? '—' : esc(Number(v).toFixed(n).replace('.', ',')));
  let h = `<p class="small muted mb">Período ${periodoTexto(d.periodo)}</p>`;
  const fSala = crearFiltro({ id: 'tablero-sala', placeholder: 'Buscar encuestador', buscarEn: (f) => [f.nombre], alCambiar: () => fSala.alCambiarCuerpo() });
  // C94, R94.6: la duración neta media por caso, del estudio y de cada encuestador, en minutos:segundos (como C83).
  const neta = d.duracion_neta || {};
  h += `<p class="small mb" id="duracion-neta-estudio">Duración neta media por caso del estudio: <b>${esc(minSeg(neta.media_s ?? null))}</b>${
    neta.casos ? ` <span class="muted">(${esc(neta.casos)} casos trabajados; tiempo asignado menos inactividad, sin la escucha)</span>` : ' <span class="muted">(ningún caso trabajado en el período)</span>'}</p>`;
  h += tarjetaFiltrada('Productividad por encuestador', fSala, d.productividad,
    ['Encuestador', 'Horas de sesión', 'Ocupación', 'Intentos', 'Contactos', 'Completas', 'Cooperación', 'Completas por hora', 'Duración neta media'],
    (f) => [`<span class="td-strong">${esc(f.nombre)}</span>`, num(f.horas_sesion), f.ocupacion == null ? '—' : `${num(f.ocupacion * 100, 0)} %`,
      f.intentos, f.contactos, f.completas, tasa(f.cooperacion), esc(f.completas_por_hora_texto), esc(minSeg(f.duracion_neta_media_s ?? null))],
    'cooperación y completas por hora van juntas: una sin la otra engaña · duración neta: por caso trabajado, en minutos:segundos');

  // C99, R99.9: el tiempo asignado y lo inactivo de cada encuestador, con los tramos (del mismo reloj que la neta).
  const ina = d.inactividad;
  if (ina) {
    const fila = (/** @type {any} */ f, /** @type {string} */ nombre) => [nombre, esc(hms(f.logueado_s)), esc(hms(f.asignado_s)), esc(hms(f.inactivo_s)), f.tramos];
    h += tarjeta('Tiempo asignado e inactividad', tabla(['Encuestador', 'Logueado', 'Asignado', 'Inactivo', 'Tramos inactivos'],
      [...ina.por_encuestador.map((/** @type {any} */ f) => fila(f, `<span class="td-strong">${esc(f.nombre)}</span>`)),
        ...(ina.por_encuestador.length ? [fila(ina.total, '<b>Total</b>')] : [])]),
    'inactivo: con el caso y sin llamada, quieto más que la tolerancia, contado entero · asignado menos inactivo es la duración neta', true);
  }

  const q = d.calidad;
  h += tarjeta('Calidad de audio', tabla(['Encuestador', 'Muestras', 'Red degradada', 'Por TURN', 'En Opus (transcodifica)'],
    [...q.por_encuestador.map((/** @type {any} */ f) => [esc(f.nombre), f.muestras, tasa(f.degradadas), tasa(f.por_turn), tasa(f.transcodifica)]),
      ...(q.por_encuestador.length ? [['<b>Total</b>', q.total.muestras, tasa(q.total.degradadas), tasa(q.total.por_turn), tasa(q.total.transcodifica)]] : [])]),
  `degradada: pérdida &gt; ${esc(q.umbral_perdida_pct)} % o jitter &gt; ${esc(q.umbral_jitter_ms)} ms`, true);

  h += '<div class="grid-2">' +
    tarjeta('Parciales', tabla(['Caso', 'Encuestador', 'Cuándo', 'Motivo', 'Respuestas'],
      d.parciales.map((/** @type {any} */ p) => [esc(p.identificador || p.caso_id), esc(p.encuestador), esc(fechaHora(p.ocurrido_en)), esc(p.motivo), p.respuestas])), '', true) +
    tarjeta('Casos fuera de marco por encuestador', tabla(['Encuestador', 'Creados', 'Completas', 'Conversión'],
      d.fuera_de_marco.map((/** @type {any} */ f) => [`${esc(f.nombre)}${f.desviado ? ' <span class="badge badge-warn">se desvía</span>' : ''}`, f.creados, f.completas, tasa(f.conversion)])), '', true) +
    '</div>';

  // C25 a C27 (R25.7, R26.5, R27.5): del caso a la llamada, los devueltos a la cola y las interrumpidas por motivo.
  const pu = d.puesto;
  const seg = (/** @type {number|null} */ v) => (v == null ? '—' : `${num(v, 0)} s`);
  h += '<div class="grid-3">' +
    tarjeta('Del caso a la llamada (preview)', tabla(['Quién la originó', 'Llamadas', 'Mediana', 'Percentil 90'],
      pu.hueco.map((/** @type {any} */ x) => [x.disparo === 'automatico' ? 'Salió sola' : 'El encuestador', x.llamadas, seg(x.mediana_s), seg(x.p90_s)])),
    'segundos entre que llega el caso y sale la llamada', true) +
    tarjeta('Devueltos a la cola', tabla(['Encuestador', 'Casos'],
      [...pu.salteos.map((/** @type {any} */ x) => [esc(x.nombre), x.salteos]), ...(pu.salteos.length ? [['<b>Total</b>', pu.salteos_total]] : [])]),
    `no cuenta los ${pu.liberados_por_sistema} que el sistema liberó solo por no tener número discable`, true) +
    tarjeta('Interrumpidas por motivo', tabla(['Motivo', 'Casos', 'Proporción'],
      pu.interrumpidas.map((/** @type {any} */ x) => [esc(x.motivo), x.casos, tasa(x.proporcion)])),
    'si la mitad son de audio, el problema no es de campo', true) +
    '</div>';

  // C60, R60.8: muchas correcciones sobre el mismo encuestador es una señal de capacitación.
  const co = d.correcciones || [];
  const sum = (/** @type {string} */ k) => co.reduce((/** @type {number} */ a, /** @type {any} */ x) => a + x[k], 0);
  h += tarjeta('Correcciones de clasificación', tabla(['Encuestador', 'Intentos corregidos', 'Pasaron a completa', 'Dejaron de ser completa'],
    [...co.map((/** @type {any} */ x) => [esc(x.nombre || '—'), x.correcciones, x.a_completa, x.de_completa]),
      ...(co.length ? [['<b>Total</b>', sum('correcciones'), sum('a_completa'), sum('de_completa')]] : [])]),
  'por el encuestador del intento, en el período: muchas sobre el mismo es capacitación, no supervisión', true);
  return h;
}

// ───────────────────────────── Muestra y cuotas ─────────────────────────────

/** @param {any} d */
function vMuestra(d) {
  let h = `<p class="small muted mb">Corte parcial al ${esc(fechaHora(d.hasta))}</p>`;
  for (const aviso of [d.aviso_prueba, d.advertencia_comparabilidad, d.aviso_corte]) if (aviso) h += `<div class="alert alert-warn">${esc(aviso)}</div>`;
  h += '<div class="stat-grid">' + stat(d.tamano_marco, 'Tamaño del marco', 's-total') + stat(d.casos_trabajados, 'Casos trabajados', 's-free') +
    stat(d.completas_entregadas, 'Completas entregadas', 's-ok') + stat(d.completas_fuera_de_marco, 'Completas fuera de marco', 's-warn') + '</div>';

  h += tarjeta('Cuotas', tabla(['Cuota', 'Objetivo', 'Logradas', 'Fuera de marco', 'Avance'],
    d.cuotas.map((/** @type {any} */ q) => {
      const pct = q.objetivo ? Math.min(100, Math.round((q.logradas / q.objetivo) * 100)) : null;
      return [`<span class="td-strong">${esc(q.nombre)}</span>${q.activa ? '' : ' <span class="badge badge-user">inactiva</span>'}`, q.objetivo ?? '—', q.logradas, q.logradas_fuera_marco,
        pct == null ? '—' : `<div style="background:var(--gray-light);height:8px;width:140px;border-radius:2px"><div style="background:${q.logradas >= q.objetivo ? 'var(--green)' : 'var(--orange)'};height:8px;width:${pct}%;border-radius:2px"></div></div>`];
    })), '', true);

  h += '<div class="grid-2">' +
    tarjeta('Tasas parciales (AAPOR, e = 1)', tabla(['Tasa', 'Valor'],
      Object.values(d.tasas).map((/** @type {any} */ t) => [esc(t.nombre), tasa(t)])), '', true) +
    tarjeta('Disposiciones finales', tabla(['Disposición', 'Casos'],
      d.disposiciones_finales.map((/** @type {any} */ f) => [esc(f.etiqueta), f.casos])), '', true) +
    '</div>';

  const a = d.agotamiento;
  const veredicto = a.alcanza == null ? '<span class="badge badge-user">sin datos suficientes</span>'
    : a.alcanza ? '<span class="badge badge-ok">alcanza</span>' : '<span class="badge badge-err">no alcanza</span>';
  h += tarjeta('Agotamiento de la muestra', `<div class="stat-grid">${stat(a.en_proceso, 'Casos en proceso', 's-free', `${a.sin_intentos} sin ningún intento`)}` +
    `${stat(tasa(a.rendimiento), 'Completas por caso resuelto')}${stat(a.completas_esperadas ?? '—', 'Completas esperadas del pool')}` +
    `${stat(a.faltan ?? '—', 'Faltan para el objetivo', a.alcanza === false ? 's-bad' : 's-ok')}</div><p>${veredicto} <span class="small muted">Supone que los casos en proceso rinden como los ya resueltos.</span></p>`);

  // C23, R23.7: si la parte de hard sube y el cumplimiento baja, la etiqueta se usa como atajo.
  const g = d.agendas;
  h += tarjeta('Agendas hard (compromiso de hora)', `<div class="stat-grid">${stat(g.agendas, 'Agendas con la ventana terminada', 's-free')}` +
    `${stat(tasa(g.parte_hard), 'Marcadas hard', 's-free', 'Compromisos sobre el total de agendas')}` +
    `${stat(tasa(g.cumplimiento_hard), 'Hard llamadas en su ventana', 's-free', `${g.hard_en_ventana} de ${g.hard}`)}</div>` +
    '<p class="small muted">Si las hard suben y el cumplimiento baja, la etiqueta se está usando para que el caso vuelva antes: hay que hablarlo con la sala.</p>');

  // C93, R93.12: los reemplazos pedidos y los que no se pudieron cubrir. Solo si el estudio usa suplentes.
  const sup = d.suplentes;
  if (sup) {
    const modo = MODOS_SUPLENTES.find(([v]) => v === sup.modo)?.[1] ?? sup.modo;
    h += tarjeta('Suplentes', (sup.aviso ? `<div class="alert alert-warn">${esc(sup.aviso)}</div>` : '') +
      `<div class="stat-grid">${cuentasTablero(sup).map((x) => stat(x.n, x.etiqueta, x.clase, x.extra ? esc(x.extra) : '')).join('')}</div>`, esc(modo));
  }

  const f = d.fuera_de_marco;
  h += '<div class="grid-2">' +
    tarjeta('Casos fuera de marco por origen', tabla(['Origen', 'Casos', 'Completas'], f.por_origen.map((/** @type {any} */ o) => [esc(o.origen), o.casos, o.completas])), '', true) +
    tarjeta('Composición derivada por estrato', tabla(['Estrato', 'Completas', 'Fuera de marco', 'Proporción'],
      f.alertas_por_estrato.map((/** @type {any} */ x) => [esc(x.estrato ?? '—'), x.completas, x.completas_fuera_marco,
        `${esc((Number(x.proporcion) * 100).toFixed(1).replace('.', ','))} %${x.en_alerta ? ' <span class="badge badge-err">supera el umbral</span>' : ''}`])),
    f.umbral == null ? 'sin umbral configurado' : `umbral ${esc((f.umbral * 100).toFixed(0))} %`, true) +
    '</div>';
  return h;
}

// ───────────────────────────── Resumen ─────────────────────────────

/** @param {any[]} filas */
function vResumen(filas) {
  const estados = [...new Set(filas.map((f) => String(f.estado)))].sort();
  const fRes = crearFiltro({ id: 'tablero-resumen', placeholder: 'Buscar estudio', buscarEn: (f) => [f.codigo, f.nombre],
    desplegables: [{ clave: 'estado', etiqueta: 'Estado', valor: (f) => f.estado, opciones: estados.map((e) => /** @type {[string, string]} */ ([e, e])) }],
    alCambiar: () => fRes.alCambiarCuerpo() });
  return tarjetaFiltrada('Operativos abiertos', fRes, filas,
    ['Estudio', 'Estado', 'Días de campo', 'Completas', 'Avance', 'Tasa de respuesta', 'Abandono real', 'Fecha estimada', 'Correcciones', 'Inactivo'],
    (f) => [`<span class="td-strong">${esc(f.codigo)}</span> · ${esc(f.nombre)}`, esc(f.estado), f.dias_campo,
      `${f.completas}${f.objetivo ? ` / ${f.objetivo}` : ''}`, tasa(f.avance), tasa(f.tasa_respuesta), tasa(f.abandono_real),
      f.fecha_estimada ? esc(f.fecha_estimada) : esc({ alcanzado: 'alcanzado', sin_objetivo: 'sin objetivo', sin_ritmo: 'sin ritmo aún' }[/** @type {'alcanzado'} */ (f.proyeccion)] || '—'),
      f.correcciones ?? 0,
      // C99, R99.9: lo inactivo de todo el operativo, con sus tramos.
      f.inactivo_s == null ? '—' : `${esc(hms(f.inactivo_s))} <span class="small muted">· ${f.tramos_inactivos} tramos</span>`],
    'cada estudio tiene su marco: las tasas no se comparan entre filas');
}

// ───────────────────────────── arranque ─────────────────────────────
// Al final del módulo: las vistas usan constantes declaradas más arriba.

S.yo = await iniciarSesion();
if (!S.yo) {
  location.href = '/';
} else {
  S.vistas = vistasPara(S.yo.roles);
  if (!S.vistas.length) prohibido();
  else {
    const hash = location.hash.slice(1);
    S.vista = (S.vistas.find((/** @type {any} */ v) => v.id === hash) || S.vistas[0]).id;
    S.estudios = (await api('GET', '/api/estudios')).filter((/** @type {any} */ e) => e.estado !== 'borrador');
    S.estudio = (S.estudios.find((/** @type {any} */ e) => e.estado === 'activo') || S.estudios[0])?.id ?? null;
    pintar();
  }
}
