// @ts-check
/**
 * Consola de supervisión en vivo. Con la sala 100% remota es el único
 * mecanismo de control (PRD): quién está y en qué estado, el caso en curso, el
 * tiempo en ese estado, la calidad de red de cada puesto, la escucha de llamadas
 * y, en power/predictivo, los indicadores del discador con el control de N.
 */
import { $, $$, api, apiArchivo, barraLateral, conectarSala, crearFiltro, descargar, duracion, encabezado, esc, exigir, fechaHora, guardarArchivo, hora, modal, salir, toast } from './comun.js';
import { GENERAL, NOTA_MAX, OPCIONES_CLASE, OPCIONES_ENTREGA, OPCIONES_FECHA, encuestadorDe, entrega, motivosNoEntrega, rangosDeFecha, situacion,
  textoAlertaHard, textoNoSeEntregan, ventana } from './agendas-reglas.js';
import { htmlNumeros } from './mis-numeros-reglas.js';
import { rotuloTelefono } from './telefonos-reglas.js';
import { AVISO_CERRADO, avisosCorreccion, disposicionDe, resumenLote } from './reclasificar-reglas.js';
import { montarDiccionario } from './diccionario.js';
import { resumenAlertaRed, textoAlertaRed } from './observabilidad.js';
import { TIPOS_HISTORIAL, confirmacionResolver, numerosElegidos, resumenGrupo, textoOrigen } from './lista-negra-reglas.js';
import { OPCIONES_INACTIVIDAD, errorRango, filasInforme, inactividadDePuesto, inactivoAhora, pausaDePuesto, resumenInactivos, rutaInforme, textoInactivoAhora,
  textoInactivoHoy } from './inactividad-reglas.js';
import { LIMITE_PARTE, avisoSinGrabacion, duracionTotal, estadoPedido, hayEnCurso, partesEstimadas, quedan, rangoPorDefecto, tamano, textoFiltro }
  from './descargas-reglas.js';
import { SIN_CASOS, filasVisibles, formularioDePedido, pedidoDeFormulario, pedidoDescargaCaso, textoCuantos, textoEstadoCaso, textoEventos, textoFiltroAuditoria,
  textoPorQue } from './auditoria-reglas.js';
import { COBRADO_CADA_MS, LEYENDA, RUTA_CERRAR, RUTA_DESCARGAR, RUTA_REABRIR, avisosLiquidacion, claseMonto, cuerpoCierre, cuerpoDescarga, cuerpoReapertura,
  horas as horasLiq, motivoValido, nombreDeDisposicion, pesos, rutaEncuestador, rutaLiquidacion, rutaTotales, seLiquida, textoCobrado, textoCompletasPorEstudio,
  textoCondicionMes, textoConfirmarCierre, textoConfirmarReapertura, textoDia, textoEstadoMes, textoHistorial, textoJornal, textoMes, textoMinimo,
  textoPorQueNo } from './liquidacion-reglas.js';

/** @type {any} */
const S = { yo: null, estudios: [], estudio: null, foto: null, vista: 'sala', telefono: null, sala: null, vivo: false };

// C32, R32.5: el investigador entra a la consola solo para el detalle de llamadas.
S.yo = await exigir(['supervisor', 'administrador', 'investigador']);
S.superv = S.yo.roles.some((/** @type {string} */ r) => r === 'supervisor' || r === 'administrador');
// C55: «Todo el sistema» en el detalle de llamadas, solo para administración.
S.admin = S.yo.roles.includes('administrador');
S.detalleSistema = false;
if (!S.superv) S.vista = 'detalle';
S.todosEstudios = await api('GET', '/api/estudios');
S.estudios = S.todosEstudios.filter((/** @type {any} */ e) => e.estado === 'activo');
S.estudio = (S.superv ? S.estudios : S.todosEstudios)[0]?.id ?? null;
pintar();
if (S.superv) {
  S.sala = conectarSala({ rol: 'supervisor', estudio: S.estudio }, (m) => {
    if (m.tipo === 'sala') { S.foto = m; S.fotoEn = Date.now(); if (S.vista === 'sala') pintarSala(); }
  }, (vivo) => { S.vivo = vivo; const e = $('#vivo'); if (e) e.className = `en-vivo ${vivo ? '' : 'off'}`; });
}
setInterval(() => { if (S.vista === 'sala' && S.foto) pintarSala(); }, 1000);
// R18.8: una agenda se vuelve huérfana con el reloj; el listado se refresca solo cada minuto.
setInterval(() => { if (S.vista === 'agendas' && !$('.modal-backdrop')) cargarAgendas(); }, 60_000);
// R20.2: «Mis descargas» se mira cada 5 segundos mientras algo se arma; si no, cada minuto (vencen).
setInterval(() => {
  if (!['descargas', 'detalle', 'auditoria_estudio'].includes(S.vista) || $('.modal-backdrop')) return;
  if (hayEnCurso(S.pedidos || []) || Date.now() - (S.pedidosEn || 0) > 60_000) cargarPedidos();
}, 5_000);

function pintar() {
  const items = [
    { id: 'sala', icono: '🎧', texto: 'Sala en vivo', seccion: 'Operación' },
    { id: 'inactividad', icono: '⏸️', texto: 'Inactividad' },
    { id: 'agendas', icono: '📅', texto: 'Agendas y asignación' },
    { id: 'parciales', icono: '✂️', texto: 'Parciales' },
    { id: 'correcciones', icono: '✏️', texto: 'Corregir clasificaciones' },
    { id: 'amd', icono: '🤖', texto: 'Revisión de AMD' },
    { id: 'fuera', icono: '🔗', texto: 'Fuera de marco' },
    { id: 'nodiscables', icono: '☎️', texto: 'Teléfonos no discables' },
    { id: 'listanegra', icono: '⛔', texto: 'Lista negra' },
    { id: 'disposiciones', icono: '🗂️', texto: 'Disposiciones' },
    { id: 'descargas', icono: '⬇️', texto: 'Descargar grabaciones' },
    { id: 'detalle', icono: '📞', texto: 'Detalle de llamadas' },
    // C102: la historia completa de los casos de un número (solo supervisión y administración, R102.4).
    { id: 'auditoria_caso', icono: '🔎', texto: 'Auditoría de caso', seccion: 'Auditoría' },
    // C103: el registro de todos los eventos de un estudio, con filtros, vista previa y descarga.
    { id: 'auditoria_estudio', icono: '🧾', texto: 'Auditoría de estudio' },
    // C104: lo que lleva cobrado cada encuestador en el mes (solo supervisión y administración, R104.6).
    { id: 'liquidacion', icono: '💲', texto: 'Liquidación', seccion: 'Liquidación' },
  ].filter((x) => S.superv || x.id === 'detalle');
  $('#app').innerHTML = barraLateral(S.yo, items, S.vista) + '<main class="main" id="main"></main>';
  $$('[data-nav]').forEach((b) => { b.onclick = () => { S.vista = b.dataset.nav; cerrarPanelPuesto(); pintar(); }; });
  $('#salir').onclick = salir;
  ({ sala: pintarSala, inactividad: pintarInactividad, agendas: pintarAgendas, parciales: pintarParciales, correcciones: pintarCorrecciones, amd: pintarAmd, fuera: pintarFuera, nodiscables: pintarNoDiscables, listanegra: pintarListaNegra, disposiciones: () => montarDiccionario($('#main'), { puedeEditar: false }), descargas: pintarDescargas, detalle: pintarDetalle, auditoria_caso: pintarAuditoriaCaso, auditoria_estudio: pintarAuditoriaEstudio, liquidacion: pintarLiquidacion })[S.vista]();
}

function selectorEstudio(lista = S.estudios) {
  return `<select class="fselect" id="sel-estudio" style="width:auto">${lista.map((/** @type {any} */ e) =>
    `<option value="${e.id}" ${e.id === S.estudio ? 'selected' : ''}>${esc(e.codigo)} · ${esc(e.nombre)}</option>`).join('')}</select>`;
}

function enlazarSelector(/** @type {() => void} */ despues) {
  const s = $('#sel-estudio');
  if (s) s.onchange = () => { S.estudio = Number(s.value); S.sala?.enviar({ tipo: 'estudio', estudio: S.estudio }); despues(); };
}

// ───────────────────────────── sala ─────────────────────────────

// C15: la sala se repinta sola cada segundo; el filtro se reaplica en cada pintada y no se pierde.
// Se crea al primer uso: la primera pintada corre antes de que el módulo llegue hasta acá.
function filtroPuestos() {
  return S.fPuestos ??= crearFiltro({ id: 'sup-puestos', placeholder: 'Buscar encuestador', buscarEn: (p) => [p.nombre],
    desplegables: [{ clave: 'estado', etiqueta: 'Estado', valor: (p) => p.estado, opciones: [['disponible', 'disponible'], ['preview', 'preview'],
      ['en_llamada', 'en llamada'], ['clasificando', 'clasificando'], ['pausa', 'pausa']] },
      { clave: 'salteos', etiqueta: 'Devolvió casos', valor: (p) => (p.salteos_turno > 0 ? 'si' : 'no'), opciones: [['si', 'devolvió en el turno'], ['no', 'no devolvió']] },
      // C99, R99.8: quién está inactivo ahora.
      { clave: 'inactividad', etiqueta: 'Inactividad', valor: inactivoAhora, opciones: OPCIONES_INACTIVIDAD }],
    alCambiar: () => pintarSala() });
}

function pintarSala() {
  const m = $('#main');
  const fPuestos = filtroPuestos();
  if (!$('#puestos')) {
    m.innerHTML = encabezado('Sala', 'en vivo', 'Estado, caso y calidad de red de cada puesto remoto.') +
      `<div id="alerta-red"></div><div id="reparto" class="mb"></div><div id="discador"></div><div class="card"><div class="card-header"><span class="card-header-title">Puestos</span>
       <span class="row"><span id="resumen-inactivos"></span><span id="resumen-codec" class="small muted"></span><span id="vivo" class="en-vivo ${S.vivo ? '' : 'off'}">en vivo</span></span></div>
       <div class="card-header">${fPuestos.barra()}</div><div class="card-body"><div class="puestos" id="puestos"></div></div></div>`;
    $('#ph-acciones').innerHTML = selectorEstudio() + '<button class="btn btn-outline btn-sm" id="audio-sup">Conectar audio de escucha</button>';
    enlazarSelector(() => { $('#puestos').innerHTML = ''; cerrarPanelPuesto(); });
    $('#audio-sup').onclick = conectarAudioSupervisor;
    S.cobradoEn = 0;                         // C104, P1: al entrar a la Sala se vuelve a pedir lo cobrado
  }
  refrescarCobrado();
  const f = S.foto;
  if (!f) return;
  // C108, R108.5: el aviso de caída del tronco, de todo el sistema, mientras está abierto. No pausa el discador.
  const av = f.alerta_red;
  $('#alerta-red').innerHTML = av ? `<div class="alert alert-error mb" role="alert"><span style="flex:1"><b>${esc(textoAlertaRed(av))}</b>
    <span class="small">Desde las ${esc(hora(av.iniciada_en))} · ${esc(resumenAlertaRed(av))}. No pausa el discador: lo decide la supervisión.</span></span></div>` : '';
  const puestos = f.puestos.filter((/** @type {any} */ p) => !S.estudio || p.estudio_id === S.estudio);
  const ahora = Date.now();
  // H4: cada puesto en Opus es transcodificación permanente en Asterisk; se ve acá, no en la CPU de la VM.
  const enOpus = puestos.filter((/** @type {any} */ p) => p.transcodifica).length;
  $('#resumen-codec').innerHTML = enOpus
    ? `<span class="badge badge-warn">${enOpus} en Opus · Asterisk transcodifica</span>` : 'Todos los puestos en G.711';
  // C99, R99.8: cuántos están inactivos ahora, a la vista aunque el filtro los esconda.
  const inactivos = resumenInactivos(puestos);
  $('#resumen-inactivos').innerHTML = inactivos ? `<span class="badge badge-warn">${esc(inactivos)}</span>` : '';
  const visibles = fPuestos.aplicar(puestos);
  $('#puestos').innerHTML = !puestos.length ? '<div class="empty-state"><span class="ei">🪑</span>No hay encuestadores conectados en este estudio.</div>'
    : !visibles.length ? fPuestos.vacio() : visibles.map((/** @type {any} */ p) => {
    const seg = p.segundos_en_estado + Math.floor((ahora - S.fotoEn) / 1000 || 0);
    // C99, R99.7 y R99.8: lo inactivo de hoy en este estudio, y si lo está ahora, hace cuánto y desde qué hora.
    const ina = inactividadDePuesto(p, (ahora - S.fotoEn) / 1000);
    // C107, R107.3: el tipo de la pausa y cuánto lleva; pasado el máximo del tipo, con el color de aviso. No la corta.
    const pz = pausaDePuesto(p, (ahora - S.fotoEn) / 1000);
    const malP = p.perdida_pct != null && p.perdida_pct > 3, malJ = p.jitter_ms != null && p.jitter_ms > 30;
    // C16: sin latido hace más de 45 s el puesto probablemente se fue; a los 90 s se cierra solo.
    const sinSenal = p.segundos_sin_latido != null && p.segundos_sin_latido > 45;
    // C62: tocar la tarjeta abre sus números del turno; los botones hacen lo suyo (R62.2).
    return `<div class="puesto p-${esc(p.estado)} ${p.red_degradada ? 'red-mala' : ''} ${p.no_atendio ? 'no-atendio' : ''} ${pz.excedida ? 'pausa-excedida' : ''} ${ina.hace_s != null ? 'inactivo' : ''} ${S.panel?.pid === p.participante_id ? 'elegido' : ''}"
      data-puesto="${p.participante_id}" tabindex="0" role="button" title="Ver sus números de hoy">
      <div class="row between"><span class="p-nombre">${esc(p.nombre)}</span><span class="est est-${esc(p.estado)}">${esc(p.estado.replace('_', ' '))}</span></div>
      <div class="p-meta">${duracion(seg)} en el estado${p.caso_id ? ` · caso ${esc(p.caso_identificador || p.caso_id)}` : ''}
        ${p.permite_devolver ? `<span class="p-salteos${p.salteos_turno ? ' con' : ''}" title="Casos que devolvió a la cola en este turno (no cuenta los que el sistema liberó solo)">· devolvió ${p.salteos_turno || 0}</span>` : ''}
        ${p.caso_origen && p.caso_origen !== 'marco' ? `<span class="badge badge-warn">${esc(p.caso_origen)}</span>` : ''}
        <span class="p-inactivo${ina.hoy_s ? ' con' : ''}" title="Tiempo inactivo de hoy en este estudio, con el caso y sin llamada">· ${esc(textoInactivoHoy(ina.hoy_s, ina.tramos))}</span>
        ${S.cobrado && seLiquida(p) ? `<span class="p-cobrado" title="Lo que lleva cobrado en el mes según la liquidación: no incluye aportes ni impuestos">· ${
          esc(textoCobrado(S.cobrado.mes, S.cobrado.totales[p.participante_id]))}</span>` : ''}</div>
      ${p.no_atendio ? '<div class="p-aviso">No atendió la llamada que le entregó el discador: quedó en pausa.</div>' : ''}
      ${pz.texto ? `<div class="p-aviso p-pausa${pz.excedida ? ' p-pausa-excedida' : ''}" title="${pz.excedida ? 'Pasó los minutos máximos de este tipo de pausa' : 'Tipo de pausa y cuánto lleva'}">${esc(pz.texto)}</div>` : ''}
      ${ina.hace_s != null ? `<div class="p-aviso p-aviso-inactivo">${esc(textoInactivoAhora(ina.hace_s, hora(p.inactivo_desde)))}</div>` : ''}
      <div class="p-red">${sinSenal ? `<span class="mal">sin señal hace ${duracion(p.segundos_sin_latido)}</span>` : ''}${p.audio_conectado ? '' : '<span class="mal">sin audio</span>'}
        <span class="${malP ? 'mal' : ''}">pérdida ${p.perdida_pct ?? '—'}%</span>
        <span class="${malJ ? 'mal' : ''}">jitter ${p.jitter_ms ?? '—'} ms</span>
        ${p.relay ? '<span>TURN</span>' : ''}
        <span class="${p.transcodifica ? 'mal' : ''}" title="${p.opus_habilitado ? 'Opus habilitado en este puesto' : 'Solo G.711'}">códec ${esc(p.codec || '—')}${p.transcodifica ? ' · transcodifica' : ''}</span></div>
      <div class="p-acciones">${p.estado === 'en_llamada'
        ? `<button class="btn btn-dark btn-sm" data-escuchar="${p.participante_id}">Escuchar</button>
           <button class="btn btn-outline btn-sm" data-susurrar="${p.participante_id}">Susurrar</button>
           <button class="btn btn-outline btn-sm" data-dejar="${p.participante_id}">Dejar</button>` : ''}
        <button class="btn btn-outline btn-sm btn-del" data-cerrar="${p.participante_id}" style="margin-left:auto">Cerrar sesión</button></div></div>`;
  }).join('');
  $$('[data-escuchar]').forEach((b) => { b.onclick = () => escuchar(Number(b.dataset.escuchar), false); });
  $$('[data-susurrar]').forEach((b) => { b.onclick = () => escuchar(Number(b.dataset.susurrar), true); });
  $$('[data-dejar]').forEach((b) => { b.onclick = () => api('POST', `/api/supervision/dejar-de-escuchar/${b.dataset.dejar}`, {}).catch((e) => toast(e.message, 'err')); });
  $$('[data-cerrar]').forEach((b) => {
    b.onclick = () => cerrarSesionPuesto(puestos.find((/** @type {any} */ p) => p.participante_id === Number(b.dataset.cerrar)));
  });
  $$('[data-puesto]').forEach((/** @type {HTMLElement} */ c) => {
    const p = puestos.find((/** @type {any} */ x) => x.participante_id === Number(c.dataset.puesto));
    c.onclick = (ev) => { if (!/** @type {HTMLElement} */ (ev.target).closest('button')) abrirPanelPuesto(p); };
    c.onkeydown = (ev) => { if (ev.key === 'Enter' && ev.target === c) abrirPanelPuesto(p); };
  });
  if (S.panel) estadoPanelPuesto(puestos.find((/** @type {any} */ x) => x.participante_id === S.panel.pid));
  pintarDiscador(f.discador);
  pintarReparto(f.reparto);
}

// C104, P1: lo que lleva cobrado cada encuestador en el mes, en su card (solo supervisión y administración: la consola
// con la sala es de ellos y la ruta lo vuelve a mirar). Se pide al entrar a la Sala y cada 5 minutos; si falla, no se
// muestra. Es el total de su fila en la liquidación: la pantalla no calcula nada.
function refrescarCobrado() {
  if (!S.superv || S.cobradoPidiendo || Date.now() - (S.cobradoEn || 0) < COBRADO_CADA_MS) return;
  S.cobradoPidiendo = true;
  api('GET', rutaTotales())
    .then((/** @type {any} */ r) => { S.cobrado = r; })
    .catch(() => { S.cobrado = null; })
    .finally(() => { S.cobradoPidiendo = false; S.cobradoEn = Date.now(); if (S.vista === 'sala' && S.foto) pintarSala(); });
}

// ───────────────────────────── C99: el informe de inactividad ─────────────────────────────

/**
 * R99.10: una fila por encuestador y día, con tiempo logueado, asignado e inactivo y cuántos tramos, filtrado por
 * fechas y por estudios (uno, varios o todos). Se ve antes de bajarlo, y baja en Excel o CSV con los mismos números.
 * Todas las horas en la zona del sistema: un mismo archivo puede mezclar estudios.
 */
function pintarInactividad() {
  const f = S.fInactividad ??= { ...rangoPorDefecto(new Date()), estudios: [] };
  $('#main').innerHTML = encabezado('Inactividad', 'por encuestador y día',
    'Tiempo logueado, tiempo con un caso asignado y tiempo inactivo, con la cantidad de tramos: veinte minutos en un tramo no se corrigen igual que en quince.') +
    `<div class="card mb"><div class="card-header"><span class="card-header-title">Qué días y qué estudios</span></div><div class="card-body">
      <div class="grid-3">
        <div class="form-group"><label>Desde</label><input type="date" class="finput" id="i-desde" value="${esc(f.desde)}" required /></div>
        <div class="form-group"><label>Hasta</label><input type="date" class="finput" id="i-hasta" value="${esc(f.hasta)}" required />
          <div class="field-hint">Inclusive. A lo sumo 92 días.</div></div>
        ${multiple('i-estudios', 'Estudios', S.todosEstudios.map((/** @type {any} */ e) => [e.id, `${e.codigo} · ${e.nombre}`]), f.estudios, 'todos')}
      </div></div></div>
    <div class="card"><div class="card-header"><span class="card-header-title">Informe</span>
      <span class="row"><button class="btn btn-outline btn-sm" id="i-csv" disabled>Descargar CSV</button>
        <button class="btn btn-orange btn-sm" id="i-xlsx" disabled>Descargar Excel</button></span></div>
      <div class="card-body" id="i-informe" aria-live="polite"><div class="empty-state">Cargando…</div></div></div>`;
  $('#ph-acciones').innerHTML = '';
  const cambio = () => {
    resumirMultiple('i-estudios');
    S.fInactividad = { desde: $('#i-desde').value, hasta: $('#i-hasta').value, estudios: marcadasDe('i-estudios').map(Number) };
    cargarInactividad();
  };
  $$('#main input').forEach((/** @type {any} */ i) => { i.addEventListener('change', cambio); });
  resumirMultiple('i-estudios');
  for (const formato of /** @type {const} */ (['csv', 'xlsx'])) {
    $(`#i-${formato}`).onclick = async () => {
      const d = S.informeInactividad;
      if (!d) return;
      try { await descargar(rutaInforme({ ...S.fInactividad, formato }), d.nombre[formato]); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  }
  cargarInactividad();
}

async function cargarInactividad() {
  const f = S.fInactividad, caja = $('#i-informe');
  S.informeInactividad = null;
  $$('#i-csv, #i-xlsx').forEach((/** @type {any} */ b) => { b.disabled = true; });
  const error = errorRango(f.desde, f.hasta);
  if (error) { caja.innerHTML = `<div class="alert alert-warn">${esc(error)}</div>`; return; }
  /** @type {any} */
  let d;
  try { d = await api('GET', rutaInforme(f)); }
  catch (e) { caja.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  if (S.fInactividad !== f || S.vista !== 'inactividad') return;      // el filtro cambió mientras tanto
  S.informeInactividad = d;
  const filas = filasInforme(d);
  caja.innerHTML = `<p class="small muted mb">Días y horas en <b>${esc(d.zona)}</b> · ${d.filtro.estudios_codigos.length ? esc(d.filtro.estudios_codigos.join(', ')) : 'todos los estudios'}
      · cifras al ${esc(fechaHora(d.corte))}</p>
    ${filas.length ? `<div class="table-wrap"><table class="tabla-mini" id="i-tabla"><thead><tr>${d.columnas.map((/** @type {any} */ c) => `<th>${esc(c.titulo)}</th>`).join('')}</tr></thead>
      <tbody>${filas.map((x, i) => `<tr${i === filas.length - 1 ? ' class="td-strong"' : ''}>${x.map((v) => `<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
      : '<div class="empty-state">Nadie trabajó en esos días y estudios.</div>'}
    <ul class="small muted mt">${d.notas.map((/** @type {string} */ n) => `<li>${esc(n)}</li>`).join('')}</ul>`;
  $$('#i-csv, #i-xlsx').forEach((/** @type {any} */ b) => { b.disabled = !filas.length; });
}

// ───────────────────────────── C62: los números de un puesto ─────────────────────────────

/**
 * R62.1: un panel al costado, no una ventana encima: la sala sigue a la vista, en vivo, y sus botones
 * siguen a un clic (R62.2). Lo mismo que el encuestador ve de sí mismo, en el estudio que se mira y en
 * el turno de hoy, con el promedio de la sala al lado (R62.4). Se cierra con × o con Escape.
 * @param {any} p
 */
async function abrirPanelPuesto(p) {
  if (!p) return;
  const estudio = p.estudio_id || S.estudio;
  cerrarPanelPuesto();
  const panel = document.createElement('aside');
  panel.className = 'panel-lateral';
  panel.id = 'panel-puesto';
  panel.setAttribute('aria-label', `Números de ${p.nombre}`);
  panel.innerHTML = `<div class="panel-head"><div><div class="modal-title">${esc(p.nombre)}</div>
      <div class="small muted" id="panel-estado"></div></div>
      <div class="row"><button class="btn btn-ghost btn-sm" id="panel-actualizar" title="Volver a pedir los números">Actualizar</button>
      <button class="modal-close" id="panel-cerrar" aria-label="Cerrar">×</button></div></div>
    <div class="panel-body" id="panel-cuerpo"><div class="spinner"></div></div>`;
  document.body.appendChild(panel);
  S.panel = { pid: p.participante_id, estudio };
  $('#panel-cerrar').onclick = cerrarPanelPuesto;
  $('#panel-actualizar').onclick = () => cargarPanelPuesto();
  estadoPanelPuesto(p);
  $$('[data-puesto]').forEach((/** @type {HTMLElement} */ c) => c.classList.toggle('elegido', Number(c.dataset.puesto) === p.participante_id));
  await cargarPanelPuesto();
}

async function cargarPanelPuesto() {
  const sel = S.panel;
  if (!sel) return;
  try {
    const d = await api('GET', `/api/supervision/estudios/${sel.estudio}/puestos/${sel.pid}/numeros`);
    if (S.panel !== sel) return;          // se cerró o se eligió otro mientras llegaba
    $('#panel-cuerpo').innerHTML = `<p class="small muted">Hoy en ${esc(d.estudio_info.codigo)} · ${esc(d.estudio_info.nombre)}. Para otros días y para
      comparar a toda la sala, el tablero.</p>${htmlNumeros(d, { de: d.encuestador.nombre, sala: d.sala })}`;
  } catch (e) {
    if (S.panel === sel) $('#panel-cuerpo').innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`;
  }
}

/** El estado en vivo, del mismo dato que la tarjeta. @param {any} p */
function estadoPanelPuesto(p) {
  const caja = $('#panel-estado');
  if (caja) caja.textContent = p ? `${p.estado.replace('_', ' ')}${p.caso_id ? ` · caso ${p.caso_identificador || p.caso_id}` : ''}` : 'ya no está conectado';
}

function cerrarPanelPuesto() {
  const panel = $('#panel-puesto');
  if (panel) panel.parentNode.removeChild(panel);
  S.panel = null;
  $$('[data-puesto].elegido').forEach((/** @type {HTMLElement} */ c) => c.classList.toggle('elegido', false));
}
document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && S.panel && !$('.modal-backdrop')) cerrarPanelPuesto(); });
// Los números del turno cambian despacio: con el panel abierto se piden de nuevo cada minuto.
setInterval(() => { if (S.panel && S.vista === 'sala') cargarPanelPuesto(); }, 60_000);

/** Reparto efectivo de frescos y reintentos del día, junto al configurado (encargo H1). @param {any} r */
function pintarReparto(r) {
  const caja = $('#reparto');
  if (!caja) return;
  if (!r) { caja.innerHTML = ''; return; }
  const total = r.frescos + r.reintentos;
  const efectivo = total ? (r.frescos / total) * 100 : null;
  const conf = Number(r.configurada) * 100;
  caja.innerHTML = `<div class="card"><div class="card-body row between">
    <span class="small"><b>Casos nuevos del pool hoy</b> · ${r.frescos} frescos y ${r.reintentos} reintentos</span>
    <span class="small">Efectivo <b>${efectivo === null ? '—' : efectivo.toFixed(1) + ' %'}</b> frescos · configurado ${conf.toFixed(0)} %
      ${efectivo !== null && total >= 30 && Math.abs(efectivo - conf) > 10 ? '<span class="badge badge-warn">una población se está agotando</span>' : ''}</span>
    </div></div>`;
}

/** @param {any} d */
function pintarDiscador(d) {
  const caja = $('#discador');
  if (!d || !['power', 'predictivo'].includes(d.modo)) { caja.innerHTML = ''; return; }
  const real = d.abandono.abandono_real;
  const pct = (real.valor ?? 0) * 100, umbral = d.abandono_objetivo * 100;
  caja.innerHTML = `<div class="stat-grid">
      <div class="stat s-total"><div class="stat-num">${d.n_vigente.toFixed(2)}</div><div class="stat-label">N vigente (máx ${d.n_maximo})</div></div>
      <div class="stat ${d.sobre_umbral ? 's-bad' : 's-ok'}"><div class="stat-num">${esc(real.texto)}</div>
        <div class="stat-label">Abandono real · ${d.ventana_min} min</div>
        <div class="medidor ${d.sobre_umbral ? 'alto' : ''}"><div style="width:${Math.min(100, pct * 10)}%"></div><span class="umbral" style="left:${Math.min(100, umbral * 10)}%"></span></div></div>
      <div class="stat s-warn"><div class="stat-num">${d.abandono.abandono_reportada.texto}</div><div class="stat-label">Abandono reportado (sin FP de AMD)</div></div>
      <div class="stat s-free"><div class="stat-num">${d.descartadas_ventana}</div><div class="stat-label">Descartadas sin encuestador</div></div>
      <div class="stat"><div class="stat-num">${d.llamadas_en_curso}</div><div class="stat-label">Llamadas en curso</div></div>
    </div>
    <div class="card mb"><div class="card-body row between">
      <span class="small"><b>Modo ${esc(d.modo)}</b> · objetivo de abandono ${umbral.toFixed(1)}%${d.ultimo_ajuste ? ` · último ajuste ${fechaHora(d.ultimo_ajuste.ocurrido_en)}: ${esc(d.ultimo_ajuste.datos.motivo || '')}` : ''}</span>
      <div class="row"><input type="number" id="n-nuevo" step="0.1" min="1" max="${d.n_maximo}" value="${d.n_vigente.toFixed(1)}" style="width:90px" />
        <label class="check-inline"><input type="checkbox" id="n-auto" /> ajuste automático</label>
        <button class="btn btn-orange btn-sm" id="n-fijar">Fijar N</button></div></div></div>`;
  $('#n-fijar').onclick = async () => {
    try { await api('POST', `/api/supervision/estudios/${S.estudio}/n`, { n: Number($('#n-nuevo').value), ajuste_automatico: $('#n-auto').checked }); toast('N actualizado.', 'ok'); }
    catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  };
}

async function conectarAudioSupervisor() {
  try {
    if (!S.estudio) return toast('Elegí un estudio.', 'err');
    // C16: la sesión de escucha no se cierra por inactividad, pero sí sin latido: la consola late.
    const ses = await api('POST', '/api/estacion/sesion', { estudio_id: S.estudio, escucha: true });
    S.sala?.latir(true);
    const { Telefono } = await import('./telefono.js');
    S.telefono = new Telefono(ses.sip, ses.ice, /** @type {HTMLAudioElement} */ ($('#audio-remoto')), {
      alConectar: () => toast('Audio de escucha conectado.', 'ok'), alCaer: () => toast('Se cortó el audio de escucha.', 'err') });
    await S.telefono.conectar();
    $('#audio-sup').textContent = 'Audio de escucha listo';
    $('#audio-sup').disabled = true;
  } catch (e) { toast(/** @type {any} */ (e).message || 'No se pudo conectar el audio.', 'err'); }
}

/**
 * C16, P0: «Cerrar sesión» en la tarjeta. Cuelga la llamada en curso, devuelve el caso a la cola sin
 * contar intento y registra quién la cerró. El encuestador lo ve en el momento.
 * @param {any} p
 */
async function cerrarSesionPuesto(p) {
  if (!p) return;
  const advertencia = p.estado === 'clasificando'
    ? '<div class="alert alert-warn">Hay un intento sin clasificar; si cerrás la sesión queda sin disposición.</div>'
    : p.estado === 'en_llamada' ? '<div class="alert alert-warn">El puesto está en una llamada: se cuelga.</div>' : '';
  const ok = await modal({ titulo: `Cerrar la sesión de ${p.nombre}`, cuerpo: `${advertencia}
      <p>Si tiene un caso asignado, el caso vuelve a la cola sin contar intento. Queda registrado que la cerraste vos.</p>`,
  pie: '<button class="btn btn-outline" data-no>Cancelar</button><button class="btn btn-danger" data-ok>Cerrar sesión</button>' },
  (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar(true); $('[data-no]', caja).onclick = () => cerrar(false); });
  if (!ok) return;
  try { await api('POST', `/api/supervision/puestos/${p.participante_id}/cerrar`, {}); toast(`Sesión de ${p.nombre} cerrada.`, 'ok'); }
  catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

/** @param {number} pid @param {boolean} susurro */
async function escuchar(pid, susurro) {
  try { await api('POST', `/api/supervision/escuchar/${pid}`, { susurro }); toast(susurro ? 'Susurrando al encuestador.' : 'Escuchando la llamada.', 'ok'); }
  catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

// ───────────────────────────── agendas y asignación (C18b) ─────────────────────────────

/** R18.5: el listado se filtra por encuestador, tipo, situación y fecha, y se busca por caso,
 * teléfono, encuestador o nota. */
function filtroAgendas() {
  return S.fAgendas ??= crearFiltro({ id: 'sup-agendas', placeholder: 'Buscar por caso, teléfono, encuestador o nota',
    buscarEn: (x) => [x.identificador, x.caso_id, x.telefono, x.para, x.nota, x.ultima_nota?.texto],
    desplegables: [
      // C30, R30.2: la muestra (guía) del caso.
      { clave: 'muestra', etiqueta: 'Muestra', valor: (x) => x.guia, opciones: muestrasDe(S.agendas) },
      { clave: 'encuestador', etiqueta: 'Encuestador', valor: encuestadorDe,
        opciones: [[GENERAL, 'agenda general (cualquiera)'], ...(S.encuestadores || []).map((/** @type {any} */ u) => [u.uid, u.nombre])] },
      { clave: 'tipo', etiqueta: 'Tipo', valor: (x) => (x.personal ? 'personal' : 'general'), opciones: [['personal', 'personal (reservada)'], ['general', 'general']] },
      { clave: 'situacion', etiqueta: 'Situación', valor: situacion, opciones: [['vigente', 'vigentes'], ['huerfana', 'huérfanas'], ['vencida', 'vencidas']] },
      // C21 y C22 (R21.4, R22.3): las que no se van a entregar, por cuota llena o guía desactivada.
      { clave: 'entrega', etiqueta: 'Entrega', valor: entrega, opciones: OPCIONES_ENTREGA },
      // C23 (R23.4): hard o soft.
      { clave: 'clase', etiqueta: 'Clase', valor: (x) => x.clase, opciones: OPCIONES_CLASE },
      { clave: 'fecha', etiqueta: 'Fecha', valor: (x) => rangosDeFecha(x, new Date()), opciones: OPCIONES_FECHA },
    ],
    alCambiar: () => tablaAgendas() });
}

async function pintarAgendas() {
  $('#main').innerHTML = encabezado('Agendas', 'y asignación',
    'Buscá un caso y asignáselo a un encuestador: es lo próximo que le llega. Abajo, las agendas del estudio: reasignalas o liberalas.') +
    `<div class="card mb"><div class="card-header"><span class="card-header-title">Asignar un caso</span></div>
      <div class="card-body"><form class="row" id="buscar-caso"><input type="search" class="finput" id="q-caso" style="flex:1;min-width:220px"
        placeholder="Teléfono (como sea: 099 123 456, +598…), número de caso o identificador" autocomplete="off" />
        <button class="btn btn-orange">Buscar</button></form><div id="resultado-busqueda" class="mt"></div></div></div>
    <div id="aviso-huerfanas"></div><div id="aviso-no-entrega"></div>
    <div class="card"><div class="card-header"><span class="card-header-title">Agendas del estudio</span>
      <span class="row" id="acciones-bloque"></span></div><div id="barra-agendas"></div><div class="card-body tight" id="tabla-agendas"></div></div>`;
  $('#ph-acciones').innerHTML = selectorEstudio();
  enlazarSelector(() => { S.fAgendas = null; pintarAgendas(); });
  $('#buscar-caso').onsubmit = (/** @type {Event} */ ev) => { ev.preventDefault(); buscarCaso(); };
  S.encuestadores = await api('GET', `/api/supervision/estudios/${S.estudio}/encuestadores`);
  S.fAgendas = null;
  $('#barra-agendas').innerHTML = `<div class="card-header">${filtroAgendas().barra()}</div>`;
  await cargarAgendas();
}

async function cargarAgendas() {
  if (!$('#tabla-agendas')) return;
  try { S.agendas = await api('GET', `/api/supervision/estudios/${S.estudio}/agendas`); }
  catch (e) { toast(/** @type {any} */ (e).message, 'err'); return; }
  // Las muestras del desplegable salen de las filas: si cambian, se rearma la barra (el filtro elegido se conserva).
  const muestras = muestrasDe(S.agendas).map(([v]) => v).join('|');
  if (S.muestrasAgendas !== muestras) {
    S.muestrasAgendas = muestras;
    S.fAgendas = null;
    $('#barra-agendas').innerHTML = `<div class="card-header">${filtroAgendas().barra()}</div>`;
  }
  S.marcadas = new Set([...(S.marcadas || [])].filter((id) => S.agendas.some((/** @type {any} */ f) => f.caso_id === id)));
  tablaAgendas();
}

function tablaAgendas() {
  const caja = $('#tabla-agendas');
  if (!caja) return;
  const filas = S.agendas || [], f = filtroAgendas(), ahora = new Date();
  const vis = f.aplicar(filas);
  // R18.8: las huérfanas se ven arriba de todo, aunque el filtro no las muestre.
  const huerfanas = filas.filter((/** @type {any} */ x) => x.huerfana);
  $('#aviso-huerfanas').innerHTML = huerfanas.length ? `<div class="alert alert-warn mb"><span style="flex:1"><b>${huerfanas.length} ${huerfanas.length === 1 ? 'agenda huérfana' : 'agendas huérfanas'}:</b>
    ${huerfanas.length === 1 ? 'es de alguien que no está conectado y su ventana' : 'son de alguien que no está conectado y su ventana'} empieza en menos de 30 minutos.
    Reasignalas o liberalas para que no se pierdan.</span><button class="btn btn-outline btn-sm" id="ver-huerfanas">Ver solo las huérfanas</button></div>` : '';
  const verH = $('#ver-huerfanas');
  if (verH) verH.onclick = () => { f.estado.sel.situacion = 'huerfana'; $('#barra-agendas').innerHTML = `<div class="card-header">${f.barra()}</div>`; tablaAgendas(); };
  // R21.4, R21.6 y R22.3: cuántas no se van a entregar y por qué, también arriba de todo.
  const noEntrega = textoNoSeEntregan(filas);
  $('#aviso-no-entrega').innerHTML = noEntrega ? `<div class="alert alert-warn mb"><span style="flex:1"><b>${esc(noEntrega)}</b>
    Mientras la cuota siga llena o la guía desactivada no le llegan a nadie: liberalas, reactivá la guía o avisale al encuestador.</span>
    <button class="btn btn-outline btn-sm" id="ver-no-entrega">Ver solo esas</button></div>` : '';
  const verN = $('#ver-no-entrega');
  if (verN) verN.onclick = () => { f.estado.sel.entrega = 'no_se_entrega'; $('#barra-agendas').innerHTML = `<div class="card-header">${f.barra()}</div>`; tablaAgendas(); };
  S.marcadas ??= new Set();
  const marcadas = /** @type {Set<number>} */ (S.marcadas);
  caja.innerHTML = !filas.length ? '<div class="empty-state"><span class="ei">📅</span>Este estudio no tiene casos agendados ni reservados.</div>' : !vis.length ? f.vacio()
    : `<div class="table-wrap"><table><thead><tr><th><input type="checkbox" id="marcar-todas" aria-label="Marcar todas" ${vis.every((/** @type {any} */ x) => marcadas.has(x.caso_id)) ? 'checked' : ''} /></th>
      <th>Caso</th><th>Ventana</th><th>Clase</th><th>Para</th><th>Situación</th><th>Nota</th><th></th></tr></thead><tbody>
    ${vis.map((/** @type {any} */ x) => `<tr class="${x.huerfana || x.alerta ? 'fila-huerfana' : ''}">
      <td><input type="checkbox" data-marcar="${x.caso_id}" ${marcadas.has(x.caso_id) ? 'checked' : ''} aria-label="Marcar el caso ${esc(x.identificador || x.caso_id)}" /></td>
      <td style="white-space:nowrap"><span class="td-strong">${esc(x.identificador || x.caso_id)}</span><div class="small mono">${esc(x.telefono || '—')}</div></td>
      <td>${esc(ventana(x, ahora))}${x.reserva_hasta ? `<div class="small muted">exclusiva hasta ${esc(new Date(x.reserva_hasta).toDateString() === ahora.toDateString()
        ? hora(x.reserva_hasta) : fechaHora(x.reserva_hasta))}</div>` : ''}</td>
      <td>${x.clase === 'hard' ? '<span class="badge badge-warn" title="La persona se comprometió a esa hora">hard</span>' : '<span class="badge badge-off" title="Una preferencia de horario">soft</span>'}</td>
      <td>${x.para ? `<span style="white-space:nowrap">${esc(x.para)} <span class="${x.conectado ? 'text-ok' : 'muted'}" title="${x.conectado ? 'conectado' : 'no conectado'}">${x.conectado ? '●' : '○'}</span></span>
        <div class="small muted">${x.origen === 'supervisor' ? 'asignada por la supervisión' : 'la agendó para sí'}${x.conectado ? '' : ' · no conectado'}</div>` : '<span class="muted">cualquiera (general)</span>'}</td>
      <td>${x.vencida ? '<span class="badge badge-err">vencida</span>' : x.huerfana ? '<span class="badge badge-warn">huérfana</span>' : '<span class="badge badge-ok">vigente</span>'}
        ${x.abierto_por ? `<span class="badge badge-warn">la tiene abierta ${esc(x.abierto_por)}</span>` : ''}
        ${textoAlertaHard(x) ? `<span class="badge badge-warn">${esc(textoAlertaHard(x))}</span>` : ''}
        ${motivosNoEntrega(x).map((m) => `<span class="badge badge-err" title="No se le va a entregar a nadie">no se entrega: ${esc(m)}</span>`).join(' ')}</td>
      <td class="td-muted">${esc(x.nota || '')}${x.ultima_nota ? `<div class="small" title="${esc(`${x.ultima_nota.autor} · ${fechaHora(x.ultima_nota.ocurrido_en)}`)}">📝 ${esc(x.ultima_nota.texto)}${x.ultima_nota.cuantas > 1 ? ` <span class="muted">(+${x.ultima_nota.cuantas - 1})</span>` : ''}</div>` : ''}</td>
      <td><div class="row" style="flex-wrap:nowrap"><button class="btn btn-outline btn-sm" data-reasignar="${x.caso_id}" ${x.abierto_por ? 'disabled' : ''}>Reasignar</button>
        ${x.para ? `<button class="btn btn-outline btn-sm btn-del" data-liberar="${x.caso_id}">Liberar</button>` : ''}</div></td></tr>`).join('')}</tbody></table></div>`;
  $$('[data-marcar]').forEach((/** @type {any} */ c) => {
    c.onchange = () => { const id = Number(c.dataset.marcar); c.checked ? marcadas.add(id) : marcadas.delete(id); accionesBloque(); };
  });
  $$('[data-reasignar]').forEach((b) => { b.onclick = () => elegirEncuestador([Number(b.dataset.reasignar)], 'Reasignar el caso'); });
  $$('[data-liberar]').forEach((b) => { b.onclick = () => liberar([Number(b.dataset.liberar)]); });
  const todas = $('#marcar-todas');
  if (todas) todas.onchange = () => { vis.forEach((/** @type {any} */ x) => (todas.checked ? marcadas.add(x.caso_id) : marcadas.delete(x.caso_id))); tablaAgendas(); };
  accionesBloque();
}

/** R18.5: reasignar o liberar varias de una vez, con confirmación. */
function accionesBloque() {
  const n = S.marcadas?.size || 0;
  $('#acciones-bloque').innerHTML = n ? `<span class="small">${n} ${n === 1 ? 'marcada' : 'marcadas'}</span>
    <button class="btn btn-orange btn-sm" id="bloque-reasignar">Reasignar…</button><button class="btn btn-outline btn-sm" id="bloque-liberar">Liberar</button>` : '';
  if (!n) return;
  const ids = [...S.marcadas];
  $('#bloque-reasignar').onclick = () => elegirEncuestador(ids, `Reasignar ${n === 1 ? 'un caso' : `${n} casos`}`);
  $('#bloque-liberar').onclick = () => liberar(ids);
}

/** R18.5: liberar al pool general, con confirmación. @param {number[]} ids */
async function liberar(ids) {
  const n = ids.length;
  const reservadas = S.agendas.filter((/** @type {any} */ x) => ids.includes(x.caso_id) && x.para).length;
  const ok = await modal({ titulo: `Liberar ${n === 1 ? 'un caso' : `${n} casos`}`,
    cuerpo: `<p>${reservadas ? `${reservadas === 1 ? 'La reserva deja' : `Las ${reservadas} reservas dejan`} de ser de su encuestador: el caso queda como agenda general (lo atiende cualquiera) o vuelve al pool si no tenía horario.` : 'Ninguno de los marcados está reservado: no hay nada que liberar.'}</p>
      <p class="small muted">Queda registrado que lo liberaste vos.</p>`,
    pie: '<button class="btn btn-outline" data-no>Cancelar</button><button class="btn btn-danger" data-ok>Liberar</button>' },
  (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar(true); $('[data-no]', caja).onclick = () => cerrar(false); });
  if (!ok) return;
  try {
    const r = await api('POST', `/api/supervision/estudios/${S.estudio}/liberar`, { casos: ids });
    toast(r.liberados === 1 ? 'Liberada.' : `${r.liberados} liberadas.`, 'ok');
    S.marcadas?.clear(); cargarAgendas();
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

async function buscarCaso() {
  const q = $('#q-caso').value.trim();
  const caja = $('#resultado-busqueda');
  if (!q) { caja.innerHTML = ''; return; }
  let filas;
  try { filas = await api('GET', `/api/supervision/estudios/${S.estudio}/casos?q=${encodeURIComponent(q)}`); }
  catch (e) { toast(/** @type {any} */ (e).message, 'err'); return; }
  caja.innerHTML = !filas.length ? '<div class="empty-state">No hay ningún caso de este estudio con ese teléfono, número o identificador.</div>'
    : `${filas.length > 1 ? `<div class="alert alert-warn">${filas.length} casos con ese dato: elegí el que corresponde.</div>` : ''}
    <div class="table-wrap"><table><thead><tr><th>Caso</th><th>Teléfonos</th><th>Estado</th><th>Intentos</th><th>Última disposición</th><th></th></tr></thead><tbody>
    ${filas.map((/** @type {any} */ c) => `<tr><td class="td-strong">${esc(c.identificador || c.caso_id)}</td>
      <td>${c.telefonos.map((/** @type {any} */ t) => `<span class="mono">${esc(t.numero)}</span> <span class="small muted">${esc(rotuloTelefono(t))}</span>${t.lista_negra ? ' <span class="badge badge-err">no volver a llamar</span>' : ''}`).join('<br>') || '—'}</td>
      <td>${esc(c.estado)}${c.reservado_para ? ` · reservado para ${esc(c.reservado_para)}` : ''}</td><td>${c.intentos}</td>
      <td class="td-muted">${esc(c.ultima_disp_enc || c.ultima_disp_tel || '—')}</td>
      <td><div class="row" style="flex-wrap:nowrap">${c.asignable ? `<button class="btn btn-orange btn-sm" data-asignar="${c.caso_id}">Asignar…</button>` : ''}
        <button class="btn btn-outline btn-sm" data-grabaciones="${c.caso_id}" title="Descargar las grabaciones de este caso">Grabaciones…</button></div>
        ${c.aviso ? `<div class="small ${c.asignable ? 'muted' : 'text-err'}">${esc(c.aviso)}</div>` : ''}</td></tr>`).join('')}</tbody></table></div>`;
  $$('[data-asignar]').forEach((b) => {
    b.onclick = () => elegirEncuestador([Number(b.dataset.asignar)], 'Asignar el caso', () => buscarCaso());
  });
  // R20.8: el atajo arma el pedido con ese caso y el rango de sus llamadas.
  $$('[data-grabaciones]').forEach((b) => { b.onclick = () => irADescargas({ caso: Number(b.dataset.grabaciones) }); });
}

/**
 * Elegir a quién (R18.4, R19.2: solo usuarios activos del estudio), con una nota corta opcional.
 * @param {number[]} casos @param {string} titulo @param {() => void} [despues]
 */
async function elegirEncuestador(casos, titulo, despues) {
  const lista = S.encuestadores || [];
  if (!lista.length) return toast('Este estudio no tiene encuestadores activos asignados.', 'err');
  const r = await modal({ titulo, cuerpo: `<div class="form-group"><label>Encuestador</label>
      <select class="fselect" id="para">${lista.map((/** @type {any} */ u) => `<option value="${esc(u.uid)}">${esc(u.nombre)}${u.conectado ? ' · conectado' : ' · no conectado'}</option>`).join('')}</select>
      <div class="field-hint">Si no está conectado, le llega al entrar. Es exclusivo hasta el cierre del día de operación.</div></div>
    <div class="form-group"><label>Nota para el encuestador (opcional)</label><textarea class="finput" id="nota" maxlength="${NOTA_MAX}" rows="2"
      placeholder="Ej.: pidió que la llame una mujer"></textarea><div class="field-hint">Hasta ${NOTA_MAX} caracteres. La ve al abrir el caso.</div></div>`,
  pie: '<button class="btn btn-outline" data-no>Cancelar</button><button class="btn btn-orange" data-ok>Asignar</button>' },
  (caja, cerrar) => {
    $('[data-ok]', caja).onclick = () => cerrar({ uid: $('#para', caja).value, nota: $('#nota', caja).value.trim() });
    $('[data-no]', caja).onclick = () => cerrar(null);
  });
  if (!r) return;
  try {
    await api('POST', `/api/supervision/estudios/${S.estudio}/asignar`, { casos, uid: r.uid, nota: r.nota });
    const quien = lista.find((/** @type {any} */ u) => u.uid === r.uid)?.nombre || '';
    toast(casos.length === 1 ? `Asignado a ${quien}: es lo próximo que le llega.` : `${casos.length} casos asignados a ${quien}.`, 'ok');
    S.marcadas?.clear();
    despues?.();
    cargarAgendas();
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

// ───────────────────────────── descargar grabaciones (C20) ─────────────────────────────

/** El pedido que se está armando en el formulario: sobrevive a la recarga de la lista. */
S.pedido = null;
// Un desplegable múltiple abierto se cierra al tocar afuera (o al abrir otro).
document.addEventListener('click', (ev) => {
  $$('details.multi[open]').forEach((/** @type {any} */ d) => { if (!d.contains(/** @type {Node} */ (ev.target))) d.open = false; });
});

/** R20.8: abrir la vista con un filtro ya puesto (desde la búsqueda de un caso, o «Pedir de nuevo»).
 * @param {any} filtro */
function irADescargas(filtro) {
  S.pedidoInicial = filtro;
  S.vista = 'descargas';
  pintar();
}

/**
 * C30, R30.2: las muestras (guías) que aparecen en un listado, para su desplegable.
 * @param {any[]|undefined} filas @param {string} [campo]
 * @returns {[string, string][]}
 */
function muestrasDe(filas, campo = 'guia') {
  return [...new Set((filas || []).map((x) => x[campo]).filter(Boolean))].sort().map((m) => /** @type {[string, string]} */ ([m, m]));
}

/** El filtro de un pedido en una línea, según su tipo. @param {any} d @param {any} ops */
function textoPedido(d, ops) {
  if (d.tipo === 'fuera_de_recorrido') return 'Informe de respuestas fuera del recorrido (C101)';
  // C103: los nombres de los encuestadores salen de las opciones de la auditoría, si es el estudio elegido.
  if (d.tipo === 'auditoria') {
    return `Auditoría de estudio · ${textoFiltroAuditoria(d.filtro, d.estudio_id === S.estudio ? S.opcionesAuditoria || {} : {})}`;
  }
  return textoFiltro(d.filtro, ops);
}

function filtroPedidos() {
  return S.fPedidos ??= crearFiltro({ id: 'sup-descargas', placeholder: 'Buscar por estudio o filtro',
    buscarEn: (d) => [d.estudio, textoPedido(d, S.opcionesDescarga || {})],
    desplegables: [{ clave: 'estado', etiqueta: 'Estado', valor: (d) => estadoPedido(d, new Date()).clave,
      opciones: [['en_cola', 'en cola'], ['armando', 'armando'], ['lista', 'listas'], ['vencida', 'vencidas'], ['fallo', 'fallaron']] }],
    alCambiar: () => tablaPedidos() });
}

/** Un desplegable de opciones múltiples. Ninguna marcada = todas.
 * @param {string} id @param {string} etiqueta @param {[string|number, string][]} opciones @param {any[]} [marcadas] @param {string} [todas] */
function multiple(id, etiqueta, opciones, marcadas = [], todas = 'todas') {
  const m = new Set(marcadas.map(String));
  return `<div class="form-group"><label>${esc(etiqueta)}</label><details class="multi" id="${id}" data-todas="${esc(todas)}"><summary>${esc(todas)}</summary>
    <div class="multi-lista">${opciones.map(([v, t]) => `<label class="check-inline"><input type="checkbox" value="${esc(v)}" ${m.has(String(v)) ? 'checked' : ''} /> ${esc(t)}</label>`).join('')
      || '<span class="small muted">No hay opciones.</span>'}</div></details></div>`;
}

/** @param {string} id */
const marcadasDe = (id) => $$(`#${id} input:checked`).map((/** @type {any} */ c) => c.value);

function resumirMultiple(/** @type {string} */ id) {
  const caja = $(`#${id}`);
  if (!caja) return;
  const m = $$('input:checked', caja).map((/** @type {any} */ c) => c.parentElement.textContent.trim());
  $('summary', caja).textContent = !m.length ? caja.dataset.todas : m.length <= 2 ? m.join(', ') : `${m.length} elegidas`;
}

async function pintarDescargas() {
  $('#main').innerHTML = encabezado('Descargar', 'grabaciones',
    'Armá un pedido con un filtro: se arma aparte (no frena la sala) y lo bajás desde «Mis descargas» durante 24 horas.') +
    `<div class="card mb"><div class="card-header"><span class="card-header-title">Nuevo pedido</span></div><div class="card-body" id="form-descarga">
      <div class="empty-state">Cargando…</div></div></div>
    <div class="card"><div class="card-header"><span class="card-header-title">Mis descargas</span></div><div id="barra-pedidos"></div>
      <div class="card-body tight" id="tabla-pedidos"></div></div>`;
  $('#ph-acciones').innerHTML = selectorEstudio();
  enlazarSelector(() => { S.pedidoInicial = null; pintarDescargas(); });
  const inicial = S.pedidoInicial;
  S.pedidoInicial = null;
  try {
    S.opcionesDescarga = await api('GET', `/api/supervision/estudios/${S.estudio}/descargas/opciones${inicial?.caso ? `?caso=${inicial.caso}` : ''}`);
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); return; }
  const op = S.opcionesDescarga;
  /** @type {any} */
  let f = { ...rangoPorDefecto(new Date()), formato: 'wav', ...(inicial || {}) };
  if (inicial?.caso && op.caso) {
    if (!op.caso.llamadas) toast('Ese caso no tiene llamadas conectadas: no hay grabaciones para bajar.', 'err');
    else f = { ...f, desde: op.caso.desde, hasta: op.caso.hasta };
  }
  formularioDescarga(f);
  $('#barra-pedidos').innerHTML = `<div class="card-header">${filtroPedidos().barra()}</div>`;
  await cargarPedidos();
}

/** R20.1 y R20.7: el formulario, con el resumen que se recalcula solo. @param {any} f */
function formularioDescarga(f) {
  const op = S.opcionesDescarga;
  $('#form-descarga').innerHTML = `
    ${f.caso ? `<div class="alert alert-info mb"><span style="flex:1">Solo las llamadas del caso <b>${esc(op.caso?.identificador || f.caso)}</b>.</span>
      <button class="btn btn-outline btn-sm" id="quitar-caso">Quitar el caso</button></div>` : ''}
    <div class="grid-3">
      <div class="form-group"><label>Desde</label><input type="date" class="finput" id="d-desde" value="${esc(f.desde)}" required /></div>
      <div class="form-group"><label>Hasta</label><input type="date" class="finput" id="d-hasta" value="${esc(f.hasta)}" required />
        <div class="field-hint">Fecha de la llamada, inclusive. Obligatoria.</div></div>
      <div class="form-group"><label>Formato</label><div class="row" style="padding-top:.45rem">
        <label class="check-inline"><input type="radio" name="d-formato" value="wav" ${f.formato !== 'mp3' ? 'checked' : ''} /> WAV original</label>
        <label class="check-inline"><input type="radio" name="d-formato" value="mp3" ${f.formato === 'mp3' ? 'checked' : ''} /> MP3 (pesa 4 veces menos)</label></div></div>
      ${multiple('d-tel', 'Disposición de teléfono', op.telefono.map((/** @type {any} */ x) => [x.codigo, `${x.codigo} · ${x.etiqueta}`]), f.disp_tel)}
      ${multiple('d-enc', 'Disposición de encuesta', op.encuesta.map((/** @type {any} */ x) => [x.codigo, `${x.codigo} · ${x.etiqueta}`]), f.disp_enc)}
      ${multiple('d-quien', 'Encuestador', op.encuestadores.map((/** @type {any} */ u) => [u.uid, `${u.nombre}${u.activo ? '' : ' (inactivo)'}`]), f.encuestadores, 'todos')}
      <div class="form-group"><label>Número llamado</label><input type="search" class="finput" id="d-llamado" value="${esc(f.numero_llamado || '')}"
        placeholder="como sea: 099 123 456, +598…" autocomplete="off" /><div class="field-hint">El que se discó, aunque se haya agregado en la encuesta.</div></div>
      <div class="form-group"><label>Número original del caso</label><input type="search" class="finput" id="d-original" value="${esc(f.numero_original || '')}"
        placeholder="el que vino en la guía" autocomplete="off" /></div>
    </div>
    <div id="d-resumen" aria-live="polite"></div>`;
  S.pedido = f;
  const leer = () => {
    /** @type {any} */
    const n = { desde: $('#d-desde').value, hasta: $('#d-hasta').value, formato: $('[name=d-formato]:checked').value,
      disp_tel: marcadasDe('d-tel').map(Number), disp_enc: marcadasDe('d-enc').map(Number), encuestadores: marcadasDe('d-quien'),
      numero_llamado: $('#d-llamado').value.trim(), numero_original: $('#d-original').value.trim() };
    if (S.pedido?.caso) n.caso = S.pedido.caso;
    return n;
  };
  /** @type {any} */
  let espera = null;
  const cambio = () => { ['d-tel', 'd-enc', 'd-quien'].forEach(resumirMultiple); S.pedido = leer(); clearTimeout(espera); espera = setTimeout(resumen, 350); };
  $$('#form-descarga input').forEach((/** @type {any} */ i) => { i.addEventListener(i.type === 'search' ? 'input' : 'change', cambio); });
  const quitar = $('#quitar-caso');
  if (quitar) quitar.onclick = () => { const { caso, ...resto } = leer(); formularioDescarga(resto); };
  ['d-tel', 'd-enc', 'd-quien'].forEach(resumirMultiple);
  resumen();
}

/** R20.1: cuántas, cuántos minutos, cuánto pesa y cuántas no tienen grabación, antes de confirmar. */
async function resumen() {
  const caja = $('#d-resumen');
  if (!caja) return;
  const pedido = S.pedido;
  if (!pedido.desde || !pedido.hasta) {
    caja.innerHTML = '<div class="alert alert-warn">Elegí el rango de fechas: es obligatorio, para no pedir un estudio entero sin querer.</div>';
    return;
  }
  /** @type {any} */
  let r;
  try { r = await api('POST', `/api/supervision/estudios/${S.estudio}/descargas/resumen`, pedido); }
  catch (e) { caja.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  if (S.pedido !== pedido) return;          // ya cambió el filtro: este resumen llegó tarde
  const partes = partesEstimadas(r.bytes);
  const avisos = avisoSinGrabacion(r);
  caja.innerHTML = `<div class="stat-grid mt">
      <div class="stat s-total"><div class="stat-num">${r.grabaciones}</div><div class="stat-label">${r.grabaciones === 1 ? 'Grabación' : 'Grabaciones'}</div></div>
      <div class="stat"><div class="stat-num">${esc(duracionTotal(r.segundos))}</div><div class="stat-label">De audio</div></div>
      <div class="stat"><div class="stat-num">${esc(tamano(r.bytes))}</div><div class="stat-label">${r.formato === 'mp3' ? 'En MP3, aproximado' : 'En WAV'}${partes > 1 ? ` · en ${partes} partes` : ''}</div></div>
      <div class="stat ${r.sin_grabar + r.por_subir ? 's-warn' : 's-ok'}"><div class="stat-num">${r.sin_grabar + r.por_subir}</div><div class="stat-label">Llamadas sin grabación</div></div>
    </div>
    ${avisos.map((a) => `<div class="alert alert-warn mb">${esc(a)}</div>`).join('')}
    ${partes > 1 ? `<div class="alert alert-info mb">Pasa de ${tamano(LIMITE_PARTE)}: llega en ${partes} archivos ZIP numerados, cada uno con su índice.</div>` : ''}
    <div class="row between"><span class="small muted">${r.grabaciones ? 'Cada grabación con un nombre legible y un indice.csv con una fila por llamada.' : 'Con este filtro no hay ninguna grabación: no hay nada que pedir.'}</span>
      <button class="btn btn-orange" id="d-pedir" ${r.grabaciones ? '' : 'disabled'}>Pedir la descarga</button></div>`;
  $('#d-pedir').onclick = () => pedirDescarga(pedido, r);
}

/** @param {any} pedido @param {any} r */
async function pedirDescarga(pedido, r) {
  const b = $('#d-pedir');
  b.disabled = true;
  try {
    await api('POST', `/api/supervision/estudios/${S.estudio}/descargas`, pedido);
    toast(`Pedido en cola: ${r.grabaciones} ${r.grabaciones === 1 ? 'grabación' : 'grabaciones'}. Te avisa acá abajo cuando esté listo.`, 'ok');
    await cargarPedidos();
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  finally { b.disabled = false; }
}

async function cargarPedidos() {
  if (!$('#tabla-pedidos')) return;
  try { S.pedidos = await api('GET', '/api/supervision/descargas'); S.pedidosEn = Date.now(); }
  catch (e) { toast(/** @type {any} */ (e).message, 'err'); return; }
  tablaPedidos();
}

/** R20.2 y R20.4: estado, filtro, y lo que se puede hacer con cada pedido. */
function tablaPedidos() {
  const caja = $('#tabla-pedidos');
  if (!caja) return;
  const todos = S.pedidos || [], f = filtroPedidos(), ahora = new Date();
  const vis = f.aplicar(todos);
  const op = S.opcionesDescarga || {};
  caja.innerHTML = !todos.length ? '<div class="empty-state"><span class="ei">⬇️</span>Todavía no pediste ninguna descarga.</div>' : !vis.length ? f.vacio()
    : `<div class="table-wrap"><table><thead><tr><th>Pedido</th><th>Filtro</th><th>Contenido</th><th>Estado</th><th></th></tr></thead><tbody>
    ${vis.map((/** @type {any} */ d) => {
      const st = estadoPedido(d, ahora);
      const ops = d.estudio_id === S.estudio ? op : {};
      let acciones = '';
      if (st.clave === 'lista') {
        acciones = d.partes.map((/** @type {any} */ p) => `<button class="btn btn-orange btn-sm" data-bajar="${d.id}" data-parte="${p.numero}">
          ${d.partes.length > 1 ? `Parte ${p.numero} de ${d.partes.length}` : 'Descargar'} · ${esc(tamano(p.bytes))}</button>`).join('') +
          `<div class="small muted">vence en ${esc(quedan(d.vence_en, ahora))}</div>`;
      } else if (st.clave === 'vencida') {
        acciones = `<span class="small muted">Vencido, pedilo de nuevo.</span> <button class="btn btn-outline btn-sm" data-repetir="${d.id}">Pedir de nuevo</button>`;
      } else if (st.clave === 'fallo') {
        acciones = `<button class="btn btn-outline btn-sm" data-reintentar="${d.id}">Reintentar</button>`;
      }
      return `<tr><td style="white-space:nowrap"><span class="td-strong">${esc(d.estudio)}</span><div class="small muted">${esc(fechaHora(d.pedido_en))}</div></td>
        <td class="td-muted">${esc(textoPedido(d, ops))}</td>
        <td style="white-space:nowrap">${d.tipo === 'auditoria' ? esc(textoEventos(d.grabaciones)) : d.tipo === 'fuera_de_recorrido' ? (d.partes.length ? `${d.partes[0].grabaciones} ${d.partes[0].grabaciones === 1 ? 'caso' : 'casos'}` : 'Informe') : d.tipo === 'detalle_llamadas' ? `${d.grabaciones} ${d.grabaciones === 1 ? 'llamada' : 'llamadas'}` : `${d.grabaciones} ${d.grabaciones === 1 ? 'grabación' : 'grabaciones'}`}<div class="small muted">${d.tipo === 'detalle_llamadas' ? `CSV ${d.formato === 'cdr' ? 'CDR anterior' : 'INVOKE 2'}` : d.formato.toUpperCase()} · ${esc(tamano(d.partes.length ? d.partes.reduce((/** @type {number} */ a, /** @type {any} */ p) => a + (p.bytes || 0), 0) : d.bytes_estimados))}</div></td>
        <td><span class="badge ${st.clase}">${esc(st.texto)}</span>
          ${st.clave === 'armando' ? `<div class="medidor"><div style="width:${d.progreso || 0}%"></div></div>` : ''}
          ${st.clave === 'fallo' && d.error ? `<div class="small text-err">${esc(d.error)}</div>` : ''}</td>
        <td><div class="row">${acciones}</div></td></tr>`;
    }).join('')}</tbody></table></div>`;
  $$('[data-bajar]').forEach((b) => { b.onclick = () => bajar(Number(b.dataset.bajar), Number(b.dataset.parte)); });
  $$('[data-reintentar]').forEach((b) => {
    b.onclick = async () => {
      try { await api('POST', `/api/supervision/descargas/${b.dataset.reintentar}/reintentar`); toast('Vuelve a la cola.', 'ok'); cargarPedidos(); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  });
  $$('[data-repetir]').forEach((b) => {
    b.onclick = () => {
      const d = todos.find((/** @type {any} */ x) => x.id === Number(b.dataset.repetir));
      if (d.estudio_id !== S.estudio) { S.estudio = d.estudio_id; S.sala?.enviar({ tipo: 'estudio', estudio: S.estudio }); }
      // C101: el informe fuera del recorrido se vuelve a pedir desde Administración → Exportar.
      if (d.tipo === 'fuera_de_recorrido') { toast('Pedilo de nuevo desde Administración → Exportar → Respuestas fuera del recorrido.'); return; }
      if (d.tipo === 'detalle_llamadas') { S.pedidoInicial = { ...d.filtro, formato: d.formato }; S.detalleSistema = d.estudio_id === null; S.vista = 'detalle'; pintar(); return; }
      // C103: vuelve a la auditoría de estudio con el mismo filtro (sin el corte: cuenta lo que haya ahora).
      if (d.tipo === 'auditoria') { S.pedidoInicial = d.filtro; S.vista = 'auditoria_estudio'; pintar(); return; }
      irADescargas({ ...d.filtro, formato: d.formato });
    };
  });
}

/** R20.4: el enlace firmado se pide en el momento (cada uno queda registrado, R20.5). @param {number} id @param {number} parte */
async function bajar(id, parte) {
  try {
    const r = await api('GET', `/api/supervision/descargas/${id}/enlace?parte=${parte}`);
    const a = document.createElement('a');
    a.href = r.url; a.download = r.nombre; a.rel = 'noopener';
    document.body.appendChild(a); a.click(); a.remove();
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); cargarPedidos(); }
}

// ───────────────────────────── parciales ─────────────────────────────

async function pintarParciales() {
  $('#main').innerHTML = encabezado('Entrevistas', 'parciales', 'Una interrumpida solo pasa a completa si un supervisor la promueve, con motivo (decisión 6 del diccionario).') +
    '<div class="card"><div class="card-body tight" id="tabla"></div></div>';
  $('#ph-acciones').innerHTML = selectorEstudio();
  enlazarSelector(pintarParciales);
  const filas = await api('GET', `/api/supervision/estudios/${S.estudio}/parciales`);
  const f = crearFiltro({ id: 'sup-parciales', placeholder: 'Buscar por encuestador, caso, motivo o nota',
    buscarEn: (x) => [x.encuestador, x.identificador, x.caso_id, x.motivo, x.observaciones, x.nota?.texto],
    desplegables: [{ clave: 'muestra', etiqueta: 'Muestra', valor: (x) => x.muestra, opciones: muestrasDe(filas, 'muestra') },
      { clave: 'motivo', etiqueta: 'Motivo', valor: (x) => x.motivo_frecuente || '', opciones: [...new Set(filas.map((/** @type {any} */ x) => x.motivo_frecuente).filter(Boolean))].map((m) => [m, m]) }],
    alCambiar: () => tabla() });
  $('#tabla').insertAdjacentHTML('beforebegin', `<div class="card-header">${f.barra()}</div>`);
  const tabla = () => {
    const vis = f.aplicar(filas);
    $('#tabla').innerHTML = !filas.length ? '<div class="empty-state"><span class="ei">✅</span>No hay entrevistas interrumpidas.</div>' : !vis.length ? f.vacio()
      : `<div class="table-wrap"><table><thead><tr><th>Caso</th><th>Cuándo</th><th>Encuestador</th><th>Motivo</th><th>Observaciones</th><th>Respuestas</th><th></th></tr></thead><tbody>
    ${vis.map((/** @type {any} */ f) => `<tr><td><span class="td-strong">${esc(f.identificador || f.caso_id)}</span>${f.muestra ? `<div class="small muted">${esc(f.muestra)}</div>` : ''}</td>
      <td>${fechaHora(f.ocurrido_en)}</td><td>${esc(f.encuestador || '—')}</td>
      <td>${f.motivo_frecuente ? `<span class="badge badge-warn">${esc(f.motivo_frecuente)}</span>` : `<span class="td-muted">${esc(f.motivo || '')}</span>`}</td>
      <td class="td-muted">${esc(f.observaciones || '')}${f.nota ? `<div class="small" title="${esc(`${f.nota.autor} · ${fechaHora(f.nota.ocurrido_en)}`)}">📝 ${esc(f.nota.texto)}</div>` : ''}</td><td>${f.respuestas}</td>
      <td><button class="btn btn-orange btn-sm" data-promover="${f.caso_id}">Promover a completa</button></td></tr>`).join('')}</tbody></table></div>`;
    enlazarPromover();
  };
  tabla();
}

function enlazarPromover() {
  $$('[data-promover]').forEach((b) => {
    b.onclick = async () => {
      const motivo = await modal({ titulo: 'Promover a completa', cuerpo: '<div class="form-group"><label>Motivo (queda registrado con tu nombre y la hora)</label><textarea class="finput" id="mot"></textarea></div>',
        pie: '<button class="btn btn-orange" data-ok>Promover</button>' }, (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar($('#mot', caja).value.trim()); });
      if (!motivo) return;
      try { await api('POST', `/api/supervision/casos/${b.dataset.promover}/promover`, { motivo }); toast('Promovida.', 'ok'); pintarParciales(); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  });
}

// ───────────────────────────── C60: corregir clasificaciones ─────────────────────────────
// R60.3: buscar el intento por teléfono, fechas y encuestador; R60.7: corregir varios a la vez. La
// búsqueda queda en S.corr: corregir, ver un caso o cambiar de vista y volver no la pierde.

async function pintarCorrecciones() {
  $('#main').innerHTML = encabezado('Corregir', 'clasificaciones', 'Cuando un intento quedó mal clasificado se corrige con un hecho nuevo, con motivo y con tu nombre: el intento original queda tal cual y los reportes se recalculan solos.') +
    `<div class="card mb"><div class="card-header"><span class="card-header-title">Buscar el intento</span></div><div class="card-body" id="c-form">
      <div class="empty-state">Cargando…</div></div></div>
    <div class="card"><div class="card-header" id="c-barra"></div><div class="card-body tight" id="c-tabla"></div></div>`;
  // Un estudio cerrado también se corrige (R60.4): el selector los lista todos.
  $('#ph-acciones').innerHTML = selectorEstudio(S.todosEstudios);
  enlazarSelector(() => { S.corr = null; pintarCorrecciones(); });
  if (!S.corr || S.corr.estudio !== S.estudio) S.corr = { estudio: S.estudio, filtro: {}, res: null, elegidos: new Set() };
  try {
    const [op, opciones] = await Promise.all([api('GET', `/api/detalle-llamadas/${S.estudio}/opciones`),
      api('GET', `/api/supervision/estudios/${S.estudio}/correcciones/opciones`)]);
    S.corr.encuestadores = op.encuestadores;
    S.corr.opciones = opciones;
  } catch (e) { $('#c-form').innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  formularioCorrecciones();
  if (S.corr.res) tablaCorrecciones(); else buscarIntentos();
}

function formularioCorrecciones() {
  const f = S.corr.filtro;
  $('#c-form').innerHTML = `<div class="grid-3">
      <div class="form-group"><label for="c-tel">Teléfono</label><input class="finput" id="c-tel" value="${esc(f.telefono || '')}" placeholder="como sea: 099 123 456, +598…" /></div>
      <div class="form-group"><label for="c-desde">Desde</label><input type="date" class="finput" id="c-desde" value="${esc(f.desde || '')}" /></div>
      <div class="form-group"><label for="c-hasta">Hasta</label><input type="date" class="finput" id="c-hasta" value="${esc(f.hasta || '')}" />
        <div class="field-hint">Fecha del intento. Vacías: todo el estudio.</div></div>
      ${multiple('c-quien', 'Encuestador', S.corr.encuestadores.map((/** @type {any} */ u) => [u.uid, `${u.nombre}${u.activo ? '' : ' (inactivo)'}`]), f.encuestadores || [], 'todos')}
      <div class="form-group"><label for="c-caso">Caso</label><input class="finput" id="c-caso" inputmode="numeric" value="${esc(f.caso || '')}" placeholder="número de caso" /></div>
      <div class="form-group"><label>&nbsp;</label><label class="check-inline"><input type="checkbox" id="c-solo" ${f.solo_corregidos ? 'checked' : ''} /> Solo los ya corregidos</label></div>
    </div>
    <div class="row"><button class="btn btn-dark" id="c-buscar">Buscar</button><span class="small muted" id="c-cuantos" aria-live="polite"></span></div>`;
  resumirMultiple('c-quien');
  $$('#c-quien input').forEach((/** @type {any} */ i) => { i.addEventListener('change', () => resumirMultiple('c-quien')); });
  $('#c-buscar').onclick = () => {
    S.corr.filtro = { telefono: $('#c-tel').value.trim(), desde: $('#c-desde').value, hasta: $('#c-hasta').value,
      encuestadores: marcadasDe('c-quien'), caso: $('#c-caso').value.trim(), solo_corregidos: $('#c-solo').checked };
    buscarIntentos();
  };
  $$('#c-form input.finput').forEach((/** @type {any} */ i) => { i.onkeydown = (/** @type {KeyboardEvent} */ ev) => { if (ev.key === 'Enter') $('#c-buscar').click(); }; });
}

async function buscarIntentos() {
  $('#c-tabla').innerHTML = '<div class="spinner"></div>';
  try { S.corr.res = await api('POST', `/api/supervision/estudios/${S.estudio}/intentos`, S.corr.filtro); }
  catch (e) { $('#c-tabla').innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  const vigentes = new Set(S.corr.res.intentos.map((/** @type {any} */ i) => String(i.llamada_id)));
  S.corr.elegidos = new Set([...S.corr.elegidos].filter((x) => vigentes.has(x)));
  tablaCorrecciones();
}

function tablaCorrecciones() {
  const r = S.corr.res;
  const cerrado = r.estudio.estado === 'cerrado';
  $('#c-cuantos').textContent = `${r.intentos.length}${r.truncado ? '+' : ''} intentos con disposición de encuesta, del ${r.desde} al ${r.hasta}`
    + (r.truncado ? ` (se muestran los ${r.limite} más nuevos: acotá la búsqueda)` : '');
  $('#c-barra').innerHTML = `<span class="card-header-title">Intentos</span><span class="row">
    ${cerrado ? '<span class="badge badge-warn" title="Corregir cambia los números de un estudio cerrado">Estudio cerrado</span>' : ''}
    <button class="btn btn-orange btn-sm" id="c-varios" ${S.corr.elegidos.size ? '' : 'disabled'}>Corregir ${S.corr.elegidos.size || ''} elegidos</button></span>`;
  $('#c-varios').onclick = () => corregirIntentos(r.intentos.filter((/** @type {any} */ i) => S.corr.elegidos.has(String(i.llamada_id))));
  if (!r.intentos.length) {
    $('#c-tabla').innerHTML = '<div class="empty-state"><span class="ei">🔎</span>Ningún intento con disposición de encuesta coincide con la búsqueda.</div>';
    return;
  }
  $('#c-tabla').innerHTML = `<div class="table-wrap"><table><thead><tr><th><input type="checkbox" id="c-todos" aria-label="Elegir todos" /></th>
    <th>Cuándo</th><th>Caso</th><th>Encuestador</th><th>Teléfono</th><th>Disposición de teléfono</th><th>Disposición de encuesta</th><th></th></tr></thead><tbody>
    ${r.intentos.map((/** @type {any} */ i) => {
    const d = disposicionDe(i);
    const id = String(i.llamada_id);
    return `<tr><td><input type="checkbox" data-elegir="${esc(id)}" ${S.corr.elegidos.has(id) ? 'checked' : ''} ${i.caso_en_uso ? 'disabled' : ''} aria-label="Elegir" /></td>
      <td class="nowrap">${esc(i.fecha)} ${esc(String(i.hora).slice(0, 5))}</td>
      <td><a href="#" data-caso="${i.caso_id}" class="td-strong">${esc(i.identificador || i.caso_id)}</a>${i.muestra ? `<div class="small muted">${esc(i.muestra)}</div>` : ''}
        ${i.decide_caso ? '' : '<div class="small muted" title="Un intento posterior decide el resultado del caso">no decide el caso</div>'}</td>
      <td>${esc(i.encuestador || '—')}</td><td class="mono">${esc(i.numero || '')}</td>
      <td>${esc(`${i.disp_tel} · ${i.disp_tel_etiqueta || ''}`)}</td>
      <td><span class="td-strong">${esc(d.actual)}</span>${d.original ? `<div class="small muted">decía ${esc(d.original)}
        <span class="badge badge-info" title="${esc(`${i.corregida_por || ''} · ${fechaHora(i.ultima_correccion)}`)}">corregida${d.veces > 1 ? ` ×${d.veces}` : ''}</span></div>` : ''}</td>
      <td>${i.caso_en_uso ? '<span class="small muted" title="Se corrige cuando lo suelten">caso en uso</span>'
        : `<button class="btn btn-outline btn-sm" data-corregir-intento="${esc(id)}">Corregir</button>`}</td></tr>`;
  }).join('')}</tbody></table></div>`;
  const porId = new Map(r.intentos.map((/** @type {any} */ i) => [String(i.llamada_id), i]));
  $$('[data-corregir-intento]').forEach((b) => { b.onclick = () => corregirIntentos([porId.get(b.dataset.corregirIntento)]); });
  $$('[data-caso]').forEach((b) => { b.onclick = (/** @type {Event} */ ev) => { ev.preventDefault(); verCasoCorregido(Number(b.dataset.caso)); }; });
  $$('[data-elegir]').forEach((/** @type {any} */ c) => {
    c.onchange = () => { if (c.checked) S.corr.elegidos.add(c.dataset.elegir); else S.corr.elegidos.delete(c.dataset.elegir); tablaCorrecciones(); };
  });
  const todos = $('#c-todos');
  const libres = r.intentos.filter((/** @type {any} */ i) => !i.caso_en_uso).map((/** @type {any} */ i) => String(i.llamada_id));
  todos.checked = libres.length > 0 && libres.every((/** @type {string} */ x) => S.corr.elegidos.has(x));
  todos.onchange = () => { S.corr.elegidos = new Set(todos.checked ? libres : []); tablaCorrecciones(); };
}

/**
 * R60.1, R60.2, R60.7: la corrección de uno o varios intentos, con un motivo. Con uno, antes de
 * confirmar se ve qué le pasa al caso; con varios, cada intento se valida solo.
 * @param {any[]} intentos
 */
async function corregirIntentos(intentos) {
  if (!intentos.length) return;
  const uno = intentos.length === 1 ? intentos[0] : null;
  const cerrado = S.corr.res.estudio.estado === 'cerrado';
  const opciones = S.corr.opciones.map((/** @type {any} */ o) =>
    `<option value="${o.codigo}" ${uno && o.codigo === uno.disp_enc ? 'disabled' : ''}>${o.codigo} · ${esc(o.etiqueta)}${o.extendido ? ' (supervisión)' : ''}</option>`).join('');
  const titulo = uno ? `Corregir el intento del ${uno.fecha} ${String(uno.hora).slice(0, 5)}` : `Corregir ${intentos.length} intentos`;
  const cuerpo = `${uno ? `<p class="small">Caso <b>${esc(uno.identificador || uno.caso_id)}</b> · ${esc(uno.encuestador || '—')} · hoy dice <b>${esc(disposicionDe(uno).actual)}</b></p>`
    : `<p class="small">La misma corrección, con el mismo motivo, a los ${intentos.length} intentos elegidos. Los que ya dicen eso quedan como están; si la base rechaza alguno, se dice cuál y por qué.</p>`}
    <div class="form-group"><label for="c-codigo">Pasa a</label><select class="fselect" id="c-codigo"><option value="">Elegí la disposición</option>${opciones}</select></div>
    <div id="c-avisos" aria-live="polite">${!uno && cerrado ? `<div class="alert alert-warn">${esc(AVISO_CERRADO)}</div>` : ''}</div>
    <div class="form-group"><label for="c-motivo">Motivo (obligatorio: queda con tu nombre y la hora)</label>
      <textarea class="finput" id="c-motivo" rows="3" placeholder="Ej.: la grabación muestra la entrevista completa"></textarea></div>`;
  const pedido = await modal({ titulo, cuerpo, ancho: 620,
    pie: '<button class="btn btn-ghost" data-no>Cancelar</button><button class="btn btn-orange" data-si disabled>Confirmar la corrección</button>' },
  (caja, fin) => {
    const sel = $('#c-codigo', caja);
    const mot = $('#c-motivo', caja);
    const ok = $('[data-si]', caja);
    const listo = () => { ok.disabled = !sel.value || !mot.value.trim(); };
    sel.onchange = async () => {
      listo();
      if (!uno || !sel.value) return;
      const caj = $('#c-avisos', caja);
      caj.innerHTML = '<div class="spinner"></div>';
      try {
        const c = await api('GET', `/api/supervision/llamadas/${uno.llamada_id}/consecuencias?codigo=${sel.value}`);
        const av = avisosCorreccion(c);
        caj.innerHTML = av.length ? av.map((a) => `<div class="alert alert-${a.nivel} mb">${esc(a.texto)}</div>`).join('')
          : '<div class="alert alert-info mb">Cambia lo que dice el intento; el caso sigue como está.</div>';
      } catch (e) { caj.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; }
    };
    mot.oninput = listo;
    $('[data-no]', caja).onclick = () => fin(null);
    ok.onclick = () => fin({ codigo: Number(sel.value), motivo: mot.value.trim() });
  });
  if (!pedido) return;
  try {
    if (uno) {
      await api('POST', `/api/supervision/llamadas/${uno.llamada_id}/corregir`, { ...pedido, desde: uno.disp_enc });
      toast('Intento corregido.', 'ok');
    } else {
      const r = await api('POST', `/api/supervision/estudios/${S.estudio}/corregir`, { ...pedido, llamadas: intentos.map((i) => i.llamada_id) });
      toast(resumenLote(r), r.rechazados.length ? '' : 'ok');
      if (r.rechazados.length) {
        const fila = (/** @type {any} */ x) => { const i = intentos.find((y) => String(y.llamada_id) === String(x.llamada_id)); return i ? `${i.fecha} ${String(i.hora).slice(0, 5)} · caso ${esc(i.identificador || i.caso_id)}` : esc(x.llamada_id); };
        await modal({ titulo: 'Algunos no se corrigieron', cuerpo: `<p class="small">${esc(resumenLote(r))}</p><ul class="small">${r.rechazados.map((/** @type {any} */ x) => `<li>${fila(x)}: ${esc(x.motivo)}</li>`).join('')}</ul>`,
          pie: '<button class="btn btn-dark" data-ok>Entendido</button>' }, (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar(true); });
      }
      S.corr.elegidos = new Set();
    }
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  buscarIntentos();
}

/** R60.6: el caso con sus intentos y, junto a cada uno, sus correcciones. @param {number} casoId */
async function verCasoCorregido(casoId) {
  let c;
  try { c = await api('GET', `/api/casos/${casoId}`); } catch (e) { toast(/** @type {any} */ (e).message, 'err'); return; }
  const corr = (/** @type {any} */ x) => `<li class="small"><b>${esc(x.desde_etiqueta || x.desde)} → ${esc(x.etiqueta || x.codigo)}</b> · ${esc(x.autor)} · ${fechaHora(x.ocurrido_en)}
    ${x.estudio_cerrado ? '<span class="badge badge-warn">con el estudio cerrado</span>' : ''}<br><span class="muted">${esc(x.motivo)}</span></li>`;
  await modal({ titulo: `Caso ${c.identificador || c.id}`, ancho: 720,
    cuerpo: `<p class="small muted">Estado: ${esc(c.estado)} · ${c.intentos} intentos${c.muestra ? ` · ${esc(c.muestra)}` : ''}</p>
    ${(c.telefonos || []).length ? `<ul class="hist" id="caso-telefonos">${c.telefonos.map((/** @type {any} */ t) =>
      `<li class="small"><span class="badge ${t.principal ? 'badge-info' : 'badge-user'}">${esc(rotuloTelefono(t))}</span> <span class="mono">${esc(t.numero)}</span>
        ${t.bloqueado ? ' <span class="badge badge-err">no volver a llamar</span>' : !t.discable ? ' <span class="badge badge-warn">no se puede discar</span>' : ''}</li>`).join('')}</ul>` : ''}
    ${c.historial.length ? `<ul class="hist">${c.historial.map((/** @type {any} */ h) => `<li><b>${fechaHora(h.originada_en)}</b> · ${esc(h.disp_tel_etiqueta || 'en curso')}
      ${h.causa_descripcion ? ` · <span class="muted small">${esc(h.causa_descripcion)}</span>` : ''}
      ${h.disp_enc != null ? ` · <span class="td-strong">${esc(h.disp_enc_etiqueta || h.disp_enc)}</span>` : ''}${h.encuestador ? ` · ${esc(h.encuestador)}` : ''}
      ${h.nota ? `<br><span class="muted small">${esc(h.nota)}</span>` : ''}
      ${h.correcciones.length ? `<ul class="correcciones">${h.correcciones.map(corr).join('')}</ul>` : ''}</li>`).join('')}</ul>`
    : '<div class="muted small">Sin intentos.</div>'}
    ${(c.recalculos || []).length ? `<ul class="hist">${c.recalculos.map((/** @type {any} */ r) =>
      `<li class="small"><b>${fechaHora(r.ocurrido_en)}</b> · ${esc(r.texto)}</li>`).join('')}</ul>` : ''}`,
    // C102, P1: desde la ficha, la auditoría de este caso (toda su historia, no solo las llamadas).
    pie: `${S.superv ? '<button class="btn btn-outline" data-auditoria>Ver auditoría</button>' : ''}<button class="btn btn-dark" data-ok>Cerrar</button>` },
    (caja, cerrar) => {
      $('[data-ok]', caja).onclick = () => cerrar(true);
      const aud = $('[data-auditoria]', caja);
      if (aud) aud.onclick = () => { cerrar(true); verAuditoriaDeCaso(c.estudio_id, c.id); };
    });
}

/** C102, P1: abre la auditoría de caso con ese caso (desde la ficha, y desde una fila de la auditoría de estudio). */
function verAuditoriaDeCaso(/** @type {number} */ estudioId, /** @type {number} */ casoId) {
  S.vista = 'auditoria_caso';
  S.estudio = estudioId;
  S.audCaso = casoId;
  S.aud = null;
  cerrarPanelPuesto();
  pintar();
}

// ───────────────────────────── AMD ─────────────────────────────

async function pintarAmd() {
  $('#main').innerHTML = encabezado('Revisión', 'de AMD', 'Escuchá llamadas que el detector clasificó como contestador. Si era una persona, es un abandono disfrazado: marcalo como falso positivo (32).') +
    '<div class="stat-grid" id="cal"></div><div class="card"><div class="card-body tight" id="tabla"></div></div>';
  $('#ph-acciones').innerHTML = selectorEstudio();
  enlazarSelector(pintarAmd);
  const [cal, filas] = await Promise.all([api('GET', `/api/estudios/${S.estudio}/reportes/amd`), api('GET', `/api/supervision/estudios/${S.estudio}/amd`)]);
  $('#cal').innerHTML = `<div class="stat s-total"><div class="stat-num">${cal.detectadas}</div><div class="stat-label">Detectadas como máquina</div></div>
    <div class="stat s-free"><div class="stat-num">${cal.con_grabacion}</div><div class="stat-label">Con grabación</div></div>
    <div class="stat s-bad"><div class="stat-num">${cal.falsos_positivos}</div><div class="stat-label">Falsos positivos</div></div>
    <div class="stat s-warn"><div class="stat-num">${esc(cal.tasa_falsos_positivos.texto)}</div><div class="stat-label">Tasa de error del AMD</div></div>`;
  const f = crearFiltro({ id: 'sup-amd', placeholder: 'Buscar por caso o número', buscarEn: (x) => [x.identificador, x.caso_id, x.numero],
    desplegables: [{ clave: 'revisada', etiqueta: 'Revisión', valor: (x) => (x.reclasificada ? 'si' : 'no'), opciones: [['no', 'pendientes'], ['si', 'falsos positivos marcados']] }],
    alCambiar: () => tabla() });
  $('#tabla').insertAdjacentHTML('beforebegin', `<div class="card-header">${f.barra()}</div>`);
  const tabla = () => {
    const vis = f.aplicar(filas);
    $('#tabla').innerHTML = !filas.length ? '<div class="empty-state"><span class="ei">🎙️</span>No hay llamadas de contestador grabadas para revisar.</div>' : !vis.length ? f.vacio()
      : `<div class="table-wrap"><table><thead><tr><th>Cuándo</th><th>Caso</th><th>Número</th><th>Grabación</th><th></th></tr></thead><tbody>
    ${vis.map((/** @type {any} */ f) => `<tr><td>${fechaHora(f.originada_en)}</td><td>${esc(f.identificador || f.caso_id || '—')}</td><td class="td-strong">${esc(f.numero)}</td>
      <td>${f.en_bucket ? `<button class="btn btn-dark btn-sm" data-oir="${f.llamada_id}">Escuchar</button>` : '<span class="badge badge-off">subiendo…</span>'}</td><td>${f.reclasificada ? '<span class="badge badge-err">Falso positivo</span>'
        : `<button class="btn btn-outline btn-sm btn-del" data-fp="${f.llamada_id}">Era una persona</button>`}</td></tr>`).join('')}</tbody></table></div>`;
    $$('[data-fp]').forEach((b) => { b.onclick = async () => { await api('POST', `/api/supervision/llamadas/${b.dataset.fp}/falso-positivo`, {}); pintarAmd(); }; });
    enlazarEscucha();
  };
  tabla();
}

// ───────────────────────────── fuera de marco ─────────────────────────────

/** Botones «Escuchar»: URL firmada de 15 minutos sobre la grabación en el bucket. */
function enlazarEscucha() {
  $$('[data-oir]').forEach((b) => {
    b.onclick = async () => {
      try {
        const { url } = await api('GET', `/api/supervision/llamadas/${b.dataset.oir}/grabacion`);
        await modal({ titulo: 'Grabación', cuerpo: `<audio controls autoplay src="${esc(url)}" style="width:100%"></audio>` });
      } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  });
}

async function pintarFuera() {
  $('#main').innerHTML = encabezado('Casos', 'fuera de marco', 'Quién creó casos derivados y cuántos terminaron en completa. Se marca al que se desvía del resto de la sala.') +
    '<div class="card"><div class="card-body tight" id="tabla"></div></div>';
  $('#ph-acciones').innerHTML = selectorEstudio();
  enlazarSelector(pintarFuera);
  const [filas, revision] = await Promise.all([api('GET', `/api/supervision/estudios/${S.estudio}/fuera-de-marco`),
    api('GET', `/api/supervision/estudios/${S.estudio}/revision-fuera-de-marco`)]);
  const f = crearFiltro({ id: 'sup-fuera', placeholder: 'Buscar encuestador', buscarEn: (x) => [x.nombre], alCambiar: () => tabla() });
  const fr = crearFiltro({ id: 'sup-revision', placeholder: 'Buscar por encuestador o caso', buscarEn: (r) => [r.creado_por, r.identificador, r.caso_id],
    alCambiar: () => tablaRevision() });
  $('#tabla').insertAdjacentHTML('beforebegin', `<div class="card-header">${f.barra()}</div>`);
  const tabla = () => {
    const vis = f.aplicar(filas);
    $('#tabla').innerHTML = !filas.length ? '<div class="empty-state"><span class="ei">🔗</span>Este estudio no tiene casos fuera de marco.</div>' : !vis.length ? f.vacio()
      : `<div class="table-wrap"><table><thead><tr><th>Encuestador</th><th>Creados</th><th>Completas</th><th></th></tr></thead><tbody>
    ${vis.map((/** @type {any} */ f) => `<tr><td class="td-strong">${esc(f.nombre)}</td><td>${f.creados}</td><td>${f.completas}</td>
      <td>${f.desviado ? '<span class="badge badge-err">Se desvía de la sala</span>' : ''}</td></tr>`).join('')}</tbody></table></div>`;
  };
  $('#main').insertAdjacentHTML('beforeend', `<div class="card mt"><div class="card-header"><span class="card-header-title">Revisión prioritaria de grabaciones</span>
    <span class="small muted">Completas de origen fuera de marco: se escuchan antes que el resto</span></div><div class="card-header">${fr.barra()}</div>
    <div class="card-body tight" id="tabla-revision"></div></div>`);
  const tablaRevision = () => {
    const vis = fr.aplicar(revision);
    $('#tabla-revision').innerHTML = !revision.length ? '<div class="empty-state">No hay completas de origen fuera de marco.</div>' : !vis.length ? fr.vacio()
      : `<div class="table-wrap"><table><thead><tr><th>Caso</th><th>Origen</th><th>Creado por</th><th>Completa</th><th></th></tr></thead><tbody>
      ${vis.map((/** @type {any} */ r) => `<tr><td class="td-strong">${esc(r.identificador || r.caso_id)}</td><td><span class="badge badge-warn">${esc(r.origen)}</span></td>
        <td>${esc(r.creado_por || '—')}</td><td>${fechaHora(r.completada_en)}</td>
        <td>${r.en_bucket ? `<button class="btn btn-dark btn-sm" data-oir="${r.llamada_id}">Escuchar</button>` : r.grabada ? '<span class="badge badge-off">subiendo…</span>' : '<span class="badge badge-err">sin grabación</span>'}</td></tr>`).join('')}
    </tbody></table></div>`;
    enlazarEscucha();
  };
  tabla();
  tablaRevision();
}

// ───────────────────────────── teléfonos no discables ─────────────────────────────

/** Casos devueltos a la cola porque el teléfono no se puede discar (C11): la coordinación
 * corrige el número o cierra el caso. No son intentos: no cuentan en ninguna tasa. */
async function pintarNoDiscables() {
  $('#main').innerHTML = encabezado('Casos', 'con teléfono no discable', 'Los devolvió un encuestador porque el número no se puede discar. Vuelven a salir solos a las 4 horas: corregí el número o cerrá el caso.') +
    '<div class="card"><div class="card-body tight" id="tabla"></div></div>';
  $('#ph-acciones').innerHTML = selectorEstudio();
  enlazarSelector(pintarNoDiscables);
  const filas = await api('GET', `/api/supervision/estudios/${S.estudio}/no-discables`);
  const fnd = crearFiltro({ id: 'sup-no-discables', placeholder: 'Buscar por caso, teléfono o encuestador',
    buscarEn: (x) => [x.identificador, x.caso_id, x.encuestador, ...x.telefonos.map((/** @type {any} */ t) => t.numero)], alCambiar: () => tabla() });
  $('#tabla').insertAdjacentHTML('beforebegin', `<div class="card-header">${fnd.barra()}</div>`);
  const tabla = () => {
    const vis = fnd.aplicar(filas);
    $('#tabla').innerHTML = !filas.length ? '<div class="empty-state"><span class="ei">✅</span>No hay casos con el teléfono pendiente de corregir.</div>' : !vis.length ? fnd.vacio()
      : `<div class="table-wrap"><table><thead><tr><th>Caso</th><th>Teléfonos</th><th>Reportado</th><th>Encuestador</th><th>Detalle</th><th></th></tr></thead><tbody>
    ${vis.map((/** @type {any} */ f) => `<tr><td class="td-strong">${esc(f.identificador || f.caso_id)}</td>
      <td>${f.telefonos.map((/** @type {any} */ t) => `<span class="mono">${esc(t.numero)}</span> <span class="small muted">${esc(rotuloTelefono(t))}</span>${t.discable ? '' : ' <span class="badge badge-err">no discable</span>'}`).join('<br>') || '—'}</td>
      <td>${fechaHora(f.reportado_en)}${f.reportes > 1 ? ` <span class="badge badge-warn">${f.reportes} veces</span>` : ''}</td>
      <td>${esc(f.encuestador || '—')}</td><td class="td-muted">${esc(f.detalle || '')}</td>
      <td><div class="row" style="flex-wrap:nowrap"><button class="btn btn-orange btn-sm" data-corregir="${f.caso_id}">Agregar teléfono</button>
        <button class="btn btn-outline btn-sm" data-cerrar="${f.caso_id}">Cerrar caso</button></div></td></tr>`).join('')}</tbody></table></div>`;
    enlazarNoDiscables();
  };
  tabla();
}

function enlazarNoDiscables() {
  $$('[data-corregir]').forEach((b) => {
    b.onclick = async () => {
      const numero = await modal({ titulo: 'Agregar el teléfono correcto', cuerpo: `<div class="form-group"><label>Número</label><input class="finput" id="num" placeholder="099 123 456" />
          <div class="field-hint">Un fijo o celular de ocho dígitos (con o sin 0 o +598), un 0800, un 0900 o un número corto. El número viejo queda en la muestra y el discado ya no lo elige.</div></div>`,
        pie: '<button class="btn btn-orange" data-ok>Agregar</button>' }, (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar($('#num', caja).value.trim()); });
      if (!numero) return;
      try { await api('POST', `/api/supervision/casos/${b.dataset.corregir}/telefono`, { numero }); toast('Teléfono agregado.', 'ok'); pintarNoDiscables(); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  });
  $$('[data-cerrar]').forEach((b) => {
    b.onclick = async () => {
      // C80, R80.10: se cierra con la 20 «Filtrada» (antes, con un estado extendido que cerraba).
      const r = await modal({ titulo: 'Cerrar el caso', cuerpo: `<p>El caso se cierra como <b>20 · Filtrada</b>: no se puede llamar porque no tiene un teléfono discable.</p>
          <div class="form-group"><label>Motivo (queda registrado con tu nombre y la hora)</label><textarea class="finput" id="mot"></textarea></div>`,
        pie: '<button class="btn btn-orange" data-ok>Cerrar caso</button>' }, (caja, cerrar) => {
        $('[data-ok]', caja).onclick = () => cerrar({ motivo: $('#mot', caja).value.trim() });
      });
      if (!r) return;
      try { await api('POST', `/api/supervision/casos/${b.dataset.cerrar}/cerrar-no-discable`, r); toast('Caso cerrado.', 'ok'); pintarNoDiscables(); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  });
}

// ───────────────────────────── C77: lista negra ─────────────────────────────

/**
 * R77.3 y R77.5: la cola de números reportados, agrupada por motivo, para validar o descartar de a
 * uno o varios; y los números que están en la lista, para darlos de baja. La lista negra es de toda
 * la casa: esta pantalla no depende del estudio elegido.
 */
async function pintarListaNegra() {
  S.ln ??= { pestana: 'pendientes', marcados: new Set(), buscar: '' };
  $('#main').innerHTML = encabezado('Lista negra', 'reportes y bajas', 'Un número reportado sigue saliendo hasta que lo validás. Validado, no se disca en ningún estudio. La baja lo devuelve a la muestra.') +
    `<div class="row" id="ln-tabs" style="margin-bottom:12px">
      <button class="btn btn-sm ${S.ln.pestana === 'pendientes' ? 'btn-orange' : 'btn-outline'}" data-ln="pendientes">Pendientes</button>
      <button class="btn btn-sm ${S.ln.pestana === 'lista' ? 'btn-orange' : 'btn-outline'}" data-ln="lista">En la lista</button></div>
    <div id="ln-cuerpo"></div>`;
  $$('[data-ln]').forEach((b) => { b.onclick = () => { S.ln.pestana = b.dataset.ln; pintarListaNegra(); }; });
  if (S.ln.pestana === 'pendientes') await pendientesListaNegra(); else await enListaNegra();
}

async function pendientesListaNegra() {
  const r = await api('GET', '/api/supervision/lista-negra/pendientes');
  const vigentes = new Set(r.grupos.flatMap((/** @type {any} */ g) => g.numeros.map((/** @type {any} */ n) => n.numero_normalizado)));
  S.ln.marcados = new Set([...S.ln.marcados].filter((n) => vigentes.has(n)));
  const caja = $('#ln-cuerpo');
  if (!r.grupos.length) {
    caja.innerHTML = '<div class="card"><div class="card-body"><div class="empty-state"><span class="ei">✅</span>No hay números reportados esperando.</div></div></div>';
    return;
  }
  caja.innerHTML = `<div class="card"><div class="card-header"><span class="card-header-title" id="ln-elegidos"></span>
      <div class="row"><button class="btn btn-orange btn-sm" id="ln-validar">Validar</button>
      <button class="btn btn-outline btn-sm" id="ln-descartar">Descartar</button></div></div></div>
    ${r.grupos.map((/** @type {any} */ g, /** @type {number} */ i) => `<div class="card mt"><div class="card-header">
      <label class="row" style="gap:8px"><input type="checkbox" data-grupo="${i}" /> <span class="card-header-title">${esc(g.motivo)}</span></label>
      <span class="muted small">${esc(resumenGrupo(g))}</span></div>
      <div class="card-body tight"><div class="table-wrap"><table><thead><tr><th></th><th>Número</th><th>Reportes</th></tr></thead><tbody>
      ${g.numeros.map((/** @type {any} */ n) => `<tr><td><input type="checkbox" data-num="${esc(n.numero_normalizado)}" data-de="${i}" /></td>
        <td class="mono td-strong">${esc(n.numero)}</td>
        <td>${n.reportes.map((/** @type {any} */ x) => `${esc(x.encuestador || '—')} · ${fechaHora(x.ocurrido_en)} · ${esc(x.estudio || '')} caso ${esc(x.identificador || x.caso_id)}`).join('<br>')}</td></tr>`).join('')}
      </tbody></table></div></div></div>`).join('')}`;
  const contar = () => {
    const n = S.ln.marcados.size;
    $('#ln-elegidos').textContent = n ? `${n} ${n === 1 ? 'número elegido' : 'números elegidos'}` : `${r.numeros} ${r.numeros === 1 ? 'número' : 'números'} esperando`;
    $('#ln-validar').disabled = $('#ln-descartar').disabled = !n;
    $$('[data-num]').forEach((c) => { c.checked = S.ln.marcados.has(c.dataset.num); });
  };
  $$('[data-num]').forEach((c) => {
    c.onchange = () => { if (c.checked) S.ln.marcados.add(c.dataset.num); else S.ln.marcados.delete(c.dataset.num); contar(); };
  });
  $$('[data-grupo]').forEach((c) => {
    c.onchange = () => {
      $$(`[data-de="${c.dataset.grupo}"]`).forEach((x) => { if (c.checked) S.ln.marcados.add(x.dataset.num); else S.ln.marcados.delete(x.dataset.num); });
      contar();
    };
  });
  /** @param {'validar'|'descartar'} accion */
  const resolver = async (accion) => {
    const numeros = numerosElegidos(S.ln.marcados);
    const nota = await modal({ titulo: accion === 'validar' ? 'Validar' : 'Descartar', cuerpo: `<p>${esc(confirmacionResolver(accion, numeros.length))}</p>
        <div class="form-group"><label>Nota (opcional; queda con tu nombre y la hora)</label><textarea class="finput" id="ln-nota"></textarea></div>`,
      pie: `<button class="btn btn-orange" data-ok>${accion === 'validar' ? 'Validar' : 'Descartar'}</button>` }, (k, cerrar) => {
      $('[data-ok]', k).onclick = () => cerrar({ texto: $('#ln-nota', k).value.trim() });
    });
    if (!nota) return;
    try {
      const x = await api('POST', '/api/supervision/lista-negra/resolver', { accion, numeros, nota: nota.texto });
      toast(`${x.numeros} ${x.numeros === 1 ? 'número' : 'números'} ${accion === 'validar' ? 'validados' : 'descartados'}.`, 'ok');
      S.ln.marcados.clear();
      pendientesListaNegra();
    } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  };
  $('#ln-validar').onclick = () => resolver('validar');
  $('#ln-descartar').onclick = () => resolver('descartar');
  contar();
}

async function enListaNegra() {
  const caja = $('#ln-cuerpo');
  caja.innerHTML = `<div class="card"><div class="card-header"><input class="finput" id="ln-buscar" placeholder="Buscar un número" value="${esc(S.ln.buscar)}" style="max-width:260px" /></div>
    <div class="card-body tight" id="ln-tabla"></div></div>`;
  const cargar = async () => {
    const r = await api('GET', `/api/supervision/lista-negra?buscar=${encodeURIComponent(S.ln.buscar)}`);
    $('#ln-tabla').innerHTML = !r.filas.length ? '<div class="empty-state"><span class="ei">📭</span>No hay números en la lista con esa búsqueda.</div>'
      : `<div class="table-wrap"><table><thead><tr><th>Número</th><th>Desde</th><th>Origen</th><th>Motivo</th><th>Por</th><th></th></tr></thead><tbody>
      ${r.filas.map((/** @type {any} */ f) => `<tr><td class="mono td-strong">${esc(f.numero_normalizado)}</td><td>${fechaHora(f.desde)}</td>
        <td>${esc(textoOrigen(f.origen))}${f.estudio ? ` <span class="muted small">${esc(f.estudio)}</span>` : ''}</td><td>${esc(f.motivo || '—')}</td><td>${esc(f.por || '—')}</td>
        <td><div class="row" style="flex-wrap:nowrap"><button class="btn btn-outline btn-sm" data-hist="${esc(f.numero_normalizado)}">Historial</button>
          <button class="btn btn-outline btn-sm" data-baja="${esc(f.numero_normalizado)}">Dar de baja</button></div></td></tr>`).join('')}</tbody></table></div>
      ${r.hay_mas ? '<p class="small muted" style="padding:8px 12px">Se muestran los más recientes. Buscá el número para encontrar uno más viejo.</p>' : ''}`;
    $$('[data-hist]').forEach((b) => { b.onclick = () => historialListaNegra(b.dataset.hist); });
    $$('[data-baja]').forEach((b) => {
      b.onclick = async () => {
        const nota = await modal({ titulo: `Dar de baja ${b.dataset.baja}`, cuerpo: `<p>El número vuelve a discarse en todos los estudios. Queda la baja con tu nombre.</p>
            <div class="form-group"><label>Nota (opcional)</label><textarea class="finput" id="ln-nota"></textarea></div>`,
          pie: '<button class="btn btn-orange" data-ok>Dar de baja</button>' }, (k, cerrar) => { $('[data-ok]', k).onclick = () => cerrar({ texto: $('#ln-nota', k).value.trim() }); });
        if (!nota) return;
        try { await api('POST', '/api/supervision/lista-negra/baja', { numero: b.dataset.baja, nota: nota.texto }); toast('Número dado de baja.', 'ok'); cargar(); }
        catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
      };
    });
  };
  let t = 0;
  $('#ln-buscar').oninput = (/** @type {any} */ ev) => { S.ln.buscar = ev.target.value; clearTimeout(t); t = window.setTimeout(cargar, 300); };
  await cargar();
}

/** R77.8: todo lo que pasó con un número. @param {string} numero */
async function historialListaNegra(numero) {
  const h = await api('GET', `/api/supervision/lista-negra/historial?numero=${encodeURIComponent(numero)}`);
  await modal({ titulo: `Historial de ${numero}`, cuerpo: !h.length ? '<p class="muted">Sin movimientos.</p>'
    : `<ul class="notas-lista">${h.map((/** @type {any} */ x) => `<li class="nota-item"><b>${esc(TIPOS_HISTORIAL[x.tipo] || x.tipo)}</b>${x.motivo ? ` · ${esc(x.motivo)}` : ''}
        <br><span class="small muted">${esc(x.autor_nombre || '')} · ${fechaHora(x.ocurrido_en)}${x.estudio ? ` · ${esc(x.estudio)}` : ''}${x.caso_id ? ` · caso ${esc(x.caso_id)}` : ''}</span></li>`).join('')}</ul>`,
    pie: '<button class="btn btn-outline" data-ok>Cerrar</button>' }, (k, cerrar) => { $('[data-ok]', k).onclick = () => cerrar(null); });
}

S.fotoEn = Date.now();

// ───────────────────────────── C32: detalle de llamadas ─────────────────────────────

/**
 * R32.1 a R32.7: el detalle de llamadas de un estudio, en CSV, sin pedírselo a sistemas. Rango de
 * fechas obligatorio, filtros de C15, cuántas y cuánto pesa antes de confirmar, las primeras filas,
 * y dos formatos: el de INVOKE 2 (por defecto) y el compatible con el CDR anterior (de transición).
 * Lo chico baja en el momento; lo grande se arma aparte, como las grabaciones (C20).
 */
async function pintarDetalle() {
  const sistema = S.admin && S.detalleSistema;
  $('#main').innerHTML = encabezado('Detalle', 'de llamadas', sistema
    ? 'Una fila por llamada de todos los estudios, encuestas y administrativas, en CSV. Las horas, todas en la zona del sistema.'
    : 'Una fila por llamada del estudio, en CSV (separado por punto y coma, abre en Excel). Las horas, en la zona del estudio.') +
    `<div class="card mb"><div class="card-header"><span class="card-header-title">Qué llamadas</span></div><div class="card-body" id="form-detalle">
      <div class="empty-state">Cargando…</div></div></div>
    <div class="card"><div class="card-header"><span class="card-header-title">Mis descargas</span></div><div id="barra-pedidos"></div>
      <div class="card-body tight" id="tabla-pedidos"></div></div>`;
  $('#ph-acciones').innerHTML = (sistema ? '' : selectorEstudio(S.todosEstudios)) +
    (S.admin ? `<label class="check-inline"><input type="checkbox" id="l-sistema" ${sistema ? 'checked' : ''} /> Todo el sistema</label>` : '');
  enlazarSelector(() => { S.pedidoInicial = null; pintarDetalle(); });
  if (S.admin) $('#l-sistema').onchange = () => { S.detalleSistema = $('#l-sistema').checked; S.pedidoInicial = null; pintarDetalle(); };
  const inicial = S.pedidoInicial;
  S.pedidoInicial = null;
  try { S.opcionesDescarga = await api('GET', sistema ? '/api/detalle-llamadas-sistema/opciones' : `/api/detalle-llamadas/${S.estudio}/opciones`); }
  catch (e) { $('#form-detalle').innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  formularioDetalle({ ...rangoPorDefecto(new Date()), formato: 'invoke', ...(inicial || {}) });
  $('#barra-pedidos').innerHTML = `<div class="card-header">${filtroPedidos().barra()}</div>`;
  await cargarPedidos();
}

/** @param {any} f */
function formularioDetalle(f) {
  const op = S.opcionesDescarga;
  const sistema = S.admin && S.detalleSistema;
  // C55: en todo el sistema, solo el formato propio, y se eligen estudios (vacío es todos) y tipo.
  const formato = sistema
    ? `<div class="form-group"><label>Zona horaria</label><div class="field-hint" style="padding-top:.5rem">Todas las horas del archivo, en <b>${esc(op.zona)}</b>.</div></div>`
    : `<div class="form-group"><label>Formato</label><div class="column" style="padding-top:.3rem">
        <label class="check-inline"><input type="radio" name="l-formato" value="invoke" ${f.formato !== 'cdr' ? 'checked' : ''} /> INVOKE 2</label>
        <label class="check-inline"><input type="radio" name="l-formato" value="cdr" ${f.formato === 'cdr' ? 'checked' : ''} /> Compatible con el CDR anterior</label></div>
        <div class="field-hint ${f.formato === 'cdr' ? '' : 'hidden'}" id="l-aviso-cdr">${esc(op.aviso_cdr)}</div></div>`;
  const extra = sistema
    ? `${multiple('l-estudios', 'Estudios', op.estudios.map((/** @type {any} */ e) => [e.id, `${e.codigo} · ${e.nombre}`]), f.estudios, 'todos')}
      ${multiple('l-tipos', 'Tipo de llamada', [['encuesta', 'encuesta'], ['administrativa', 'administrativa']], f.tipos, 'los dos')}`
    : '';
  $('#form-detalle').innerHTML = `<div class="grid-3">
      <div class="form-group"><label>Desde</label><input type="date" class="finput" id="l-desde" value="${esc(f.desde)}" required /></div>
      <div class="form-group"><label>Hasta</label><input type="date" class="finput" id="l-hasta" value="${esc(f.hasta)}" required />
        <div class="field-hint">Fecha de la llamada, inclusive. Obligatoria.</div></div>
      ${formato}${extra}
      ${multiple('l-quien', 'Encuestador', op.encuestadores.map((/** @type {any} */ u) => [u.uid, `${u.nombre}${u.activo ? '' : ' (inactivo)'}`]), f.encuestadores, 'todos')}
      ${multiple('l-tel', 'Disposición de teléfono', op.telefono.map((/** @type {any} */ x) => [x.codigo, `${x.codigo} · ${x.etiqueta}`]), f.disp_tel)}
      ${multiple('l-enc', 'Disposición de encuesta', op.encuesta.map((/** @type {any} */ x) => [x.codigo, `${x.codigo} · ${x.etiqueta}`]), f.disp_enc)}
      ${multiple('l-modo', 'Modo de discado', op.modos.map((/** @type {string} */ m) => [m, m]), f.modos, 'todos')}
    </div>
    <div id="l-resumen" aria-live="polite"></div>`;
  const multiples = ['l-quien', 'l-tel', 'l-enc', 'l-modo', ...(sistema ? ['l-estudios', 'l-tipos'] : [])];
  const leer = () => ({ desde: $('#l-desde').value, hasta: $('#l-hasta').value, formato: sistema ? 'invoke' : $('[name=l-formato]:checked').value,
    encuestadores: marcadasDe('l-quien'), disp_tel: marcadasDe('l-tel').map(Number), disp_enc: marcadasDe('l-enc').map(Number), modos: marcadasDe('l-modo'),
    ...(sistema ? { estudios: marcadasDe('l-estudios').map(Number), tipos: marcadasDe('l-tipos') } : {}) });
  /** @type {any} */
  let espera = null;
  const cambio = () => {
    multiples.forEach(resumirMultiple);
    S.pedidoDetalle = leer();
    $('#l-aviso-cdr')?.classList.toggle('hidden', S.pedidoDetalle.formato !== 'cdr');
    clearTimeout(espera);
    espera = setTimeout(resumenDetalle, 350);
  };
  $$('#form-detalle input').forEach((/** @type {any} */ i) => { i.addEventListener('change', cambio); });
  multiples.forEach(resumirMultiple);
  S.pedidoDetalle = leer();
  resumenDetalle();
}

/** C55: el detalle de un estudio, o el de todo el sistema (solo administración). */
function baseDetalle() {
  return S.admin && S.detalleSistema ? '/api/detalle-llamadas-sistema' : `/api/detalle-llamadas/${S.estudio}`;
}

/** R32.1: cuántas llamadas y cuánto pesa, antes de confirmar; con cero no se confirma. R32.6: las primeras filas. */
async function resumenDetalle() {
  const caja = $('#l-resumen');
  if (!caja) return;
  const pedido = S.pedidoDetalle;
  if (!pedido.desde || !pedido.hasta) {
    caja.innerHTML = '<div class="alert alert-warn">Elegí el rango de fechas: es obligatorio, para no bajar un estudio entero sin querer.</div>';
    return;
  }
  /** @type {any} */
  let r;
  try { r = await api('POST', `${baseDetalle()}/resumen`, pedido); }
  catch (e) { caja.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  if (S.pedidoDetalle !== pedido) return;      // el filtro cambió mientras tanto
  const n = r.llamadas;
  caja.innerHTML = `<div class="stat-grid mt">
      <div class="stat s-total"><div class="stat-num" id="l-cuantas">${n}</div><div class="stat-label">${n === 1 ? 'Llamada' : 'Llamadas'}</div></div>
      <div class="stat"><div class="stat-num">${esc(tamano(r.bytes))}</div><div class="stat-label">Aproximado, en CSV</div></div>
      <div class="stat"><div class="stat-num" style="font-size:1rem;word-break:break-all">${esc(r.nombre)}</div><div class="stat-label">Archivo</div></div>
    </div>
    ${r.aviso ? `<div class="alert alert-warn mb">${esc(r.aviso)}</div>` : ''}
    ${n && !r.directa ? `<div class="alert alert-info mb">Son más de ${r.umbral.toLocaleString('es-UY')} llamadas: se arma aparte y la bajás desde «Mis descargas».</div>` : ''}
    ${r.primeras.length ? `<details class="mb" id="l-primeras"><summary class="small">Ver las primeras ${r.primeras.length} filas</summary>
      <div class="table-wrap mt"><table class="tabla-mini"><thead><tr>${r.columnas.map((/** @type {string} */ c) => `<th>${esc(c)}</th>`).join('')}</tr></thead>
      <tbody>${r.primeras.map((/** @type {string[]} */ f) => `<tr>${f.map((v) => `<td class="small">${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div></details>` : ''}
    <div class="row between"><span class="small muted">${n ? 'Cada descarga queda registrada con quién la hizo y con qué filtro.' : 'Con este filtro no hay ninguna llamada: no hay nada que bajar.'}</span>
      <button class="btn btn-orange" id="l-bajar" ${n ? '' : 'disabled'}>${!n || r.directa ? 'Descargar el CSV' : 'Pedir la descarga'}</button></div>`;
  $('#l-bajar').onclick = () => (r.directa ? bajarDetalle(pedido, r) : pedirDetalle(pedido, r));
}

/** @param {any} pedido @param {any} r */
async function bajarDetalle(pedido, r) {
  const b = $('#l-bajar');
  b.disabled = true;
  try {
    const blob = await api('POST', `${baseDetalle()}/descargar`, pedido);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = r.nombre;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    toast(`Bajaste ${r.llamadas} ${r.llamadas === 1 ? 'llamada' : 'llamadas'}.`, 'ok');
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  finally { b.disabled = false; }
}

/** @param {any} pedido @param {any} r */
async function pedirDetalle(pedido, r) {
  const b = $('#l-bajar');
  b.disabled = true;
  try {
    await api('POST', `${baseDetalle()}/pedir`, pedido);
    toast(`Pedido en cola: ${r.llamadas} llamadas. Te avisa acá abajo cuando esté listo.`, 'ok');
    await cargarPedidos();
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  finally { b.disabled = false; }
}

// ───────────────────────────── C102: auditoría de caso ─────────────────────────────

/** Los títulos de las columnas de R102.1 en pantalla (el CSV lleva los nombres técnicos). */
const TITULOS_AUDITORIA = { fecha: 'Fecha', hora: 'Hora', caso: 'Caso', identificador: 'Identificador', numero: 'Número', evento: 'Evento',
  descripcion: 'Descripción', encuestador: 'Encuestador', autor: 'Autor', llamada: 'Llamada', detalle: 'Detalle' };

/** @param {string[]} cols */
const encabezadoAuditoria = (cols) => cols.map((k) => `<th>${esc(TITULOS_AUDITORIA[/** @type {keyof typeof TITULOS_AUDITORIA} */ (k)] || k)}</th>`).join('');

/** Una celda de una fila de R102.1 (auditoría de caso y de estudio). @param {any} x @param {string} k */
function celdaAuditoria(x, k) {
  const v = x[k] == null ? '' : String(x[k]);
  const c = `aud-c-${k}`;
  if (k === 'detalle') return `<td class="small ${c}"><details><summary>ver</summary><code class="aud-detalle">${esc(v)}</code></details></td>`;
  if (k === 'llamada') return `<td class="small mono ${c}" title="${esc(v)}">${esc(v.slice(0, 8))}</td>`;
  if (k === 'descripcion') return `<td class="td-strong ${c}">${esc(v)}</td>`;
  if (k === 'evento') return `<td class="small muted mono ${c}">${esc(v)}</td>`;
  return `<td class="small ${c}">${esc(v)}</td>`;
}

// R102.5 y R102.6: se elige el estudio (también los cerrados: un reclamo suele llegar después), se escribe el
// teléfono como sea y la búsqueda trae la línea de tiempo de cada caso de una vez. Los filtros se aplican acá, sin
// volver a pedir: cada búsqueda deja un solo registro (R102.3). La descarga la rehace el servidor (R102.7).
async function pintarAuditoriaCaso() {
  const lista = S.todosEstudios;
  if (!lista.some((/** @type {any} */ e) => e.id === S.estudio)) S.estudio = lista[0]?.id ?? null;
  S.audFiltro ??= { tecnicos: false, soloNumero: false };
  $('#main').innerHTML = encabezado('Auditoría', 'de caso',
    'Elegí el estudio y escribí un teléfono: la historia completa de cada caso que tiene ese número, con fecha y hora de cada evento. Cada consulta y cada descarga quedan registradas con quién las hizo.') +
    `<div class="card mb"><div class="card-body"><form class="row" id="aud-buscar">
      <input type="search" class="finput" id="aud-tel" style="flex:1;min-width:220px" autocomplete="off" value="${esc(S.audTel || '')}"
        placeholder="Teléfono, como sea: 099 123 456, 099123456 o +598 99 123 456" aria-label="Teléfono" />
      <button class="btn btn-orange" id="aud-ir">Buscar</button></form></div></div>
    <div id="aud-resultado" aria-live="polite"></div>`;
  $('#ph-acciones').innerHTML = lista.length ? selectorEstudio(lista) : '';
  enlazarSelector(() => { S.aud = null; pintarAuditoriaCaso(); });
  $('#aud-buscar').onsubmit = (/** @type {Event} */ ev) => { ev.preventDefault(); buscarAuditoriaCaso(); };
  if (!S.estudio) { $('#aud-resultado').innerHTML = '<div class="empty-state"><span class="ei">🔎</span>No hay estudios.</div>'; return; }
  if (S.audCaso) {
    const id = S.audCaso;
    S.audCaso = null;
    $('#aud-resultado').innerHTML = '<div class="empty-state">Cargando…</div>';
    try { S.aud = await api('POST', `/api/auditoria/casos/${id}`); S.audElegido = id; }
    catch (e) { $('#aud-resultado').innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  }
  pintarResultadoAuditoria();
}

async function buscarAuditoriaCaso() {
  const tel = $('#aud-tel').value.trim();
  const caja = $('#aud-resultado');
  if (!/\d/.test(tel)) { caja.innerHTML = '<div class="alert alert-warn">Escribí un teléfono: con 0, con +598 o con espacios, como sea.</div>'; return; }
  S.audTel = tel;
  const b = $('#aud-ir');
  b.disabled = true;
  caja.innerHTML = '<div class="empty-state">Buscando…</div>';
  try {
    S.aud = await api('POST', `/api/auditoria/estudios/${S.estudio}/caso`, { telefono: tel });
    S.audElegido = S.aud.casos.length === 1 ? S.aud.casos[0].caso_id : null;
  } catch (e) { S.aud = null; caja.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  finally { b.disabled = false; }
  pintarResultadoAuditoria();
}

function pintarResultadoAuditoria() {
  const caja = $('#aud-resultado');
  const r = S.aud;
  if (!caja || !r) return;
  if (!r.casos.length) { caja.innerHTML = `<div class="empty-state"><span class="ei">🔎</span>${esc(r.mensaje || SIN_CASOS)}</div>`; return; }
  const varios = r.casos.length > 1;
  // R102.5: con más de uno, se listan y el supervisor elige; con uno solo, se abre directo.
  const listado = varios ? `<div class="card mb"><div class="card-header"><span class="card-header-title">${r.total} casos con ese número</span>
      <button class="btn btn-outline btn-sm" id="aud-todos">Descargar todos</button></div>
      ${r.truncado ? `<div class="card-body"><div class="alert alert-warn">${esc(r.mensaje)}</div></div>` : ''}
      <div class="card-body tight"><div class="table-wrap"><table id="aud-casos"><thead><tr><th>Identificador</th><th>Muestra</th><th>Estado</th>
      <th>Última disposición</th><th>Por qué aparece</th><th></th></tr></thead><tbody>
      ${r.casos.map((/** @type {any} */ c) => `<tr class="${c.caso_id === S.audElegido ? 'resaltada' : ''}">
        <td class="td-strong">${esc(c.identificador || `caso ${c.caso_id}`)}</td><td>${esc(c.muestra || '—')}</td><td>${esc(textoEstadoCaso(c))}</td>
        <td>${esc(c.ultima_disposicion || '—')}</td><td class="small muted">${esc(textoPorQue(c))}</td>
        <td><button class="btn btn-dark btn-sm" data-ver-caso="${c.caso_id}">Ver</button></td></tr>`).join('')}
      </tbody></table></div></div></div>` : '';
  caja.innerHTML = listado + '<div id="aud-linea"></div>';
  $$('[data-ver-caso]').forEach((b) => { b.onclick = () => { S.audElegido = Number(b.dataset.verCaso); pintarResultadoAuditoria(); }; });
  const todos = $('#aud-todos');
  if (todos) todos.onclick = () => bajarAuditoriaCaso('todos', todos);
  pintarLineaAuditoria();
}

function pintarLineaAuditoria() {
  const caja = $('#aud-linea');
  const r = S.aud;
  if (!caja || !r) return;
  const c = r.casos.find((/** @type {any} */ x) => x.caso_id === S.audElegido);
  if (!c) { caja.innerHTML = '<div class="muted small">Elegí un caso con «Ver» para ver su historia.</div>'; return; }
  const filas = r.lineas[String(c.caso_id)] || [];
  const f = S.audFiltro;
  const conNumero = !!r.telefono;
  const vis = filasVisibles(filas, { tecnicos: f.tecnicos, soloNumero: conNumero && f.soloNumero });
  const cols = /** @type {string[]} */ (r.columnas);
  caja.innerHTML = `<div class="card"><div class="card-header"><span class="card-header-title">Caso ${esc(c.identificador || c.caso_id)}
      <span class="small muted">${esc(c.muestra || '')}${c.estado ? ` · ${esc(textoEstadoCaso(c))}` : ''}</span></span>
      <span class="row"><label class="check-inline"><input type="checkbox" id="aud-tecnicos" ${f.tecnicos ? 'checked' : ''} /> Incluir técnicos</label>
      ${conNumero ? `<label class="check-inline"><input type="checkbox" id="aud-solo" ${f.soloNumero ? 'checked' : ''} /> Solo este número</label>` : ''}
      <span class="small muted" id="aud-cuantos">${esc(textoCuantos(vis.length, filas.length))}</span>
      <button class="btn btn-orange btn-sm" id="aud-bajar" ${vis.length ? '' : 'disabled'}>Descargar</button></span></div>
    <div class="card-body tight">${!vis.length ? `<div class="empty-state">${filas.length ? 'Con estos filtros no queda ningún evento.' : 'Este caso no tiene ningún evento registrado.'}</div>`
      : `<div class="table-wrap"><table class="aud-linea" id="aud-tabla"><thead><tr>${encabezadoAuditoria(cols)}</tr></thead>
      <tbody>${vis.map((/** @type {any} */ x) => `<tr class="${x.del_numero ? 'resaltada' : ''}${x.grupo === 'tecnico' ? ' tecnica' : ''}">${cols.map((k) => celdaAuditoria(x, k)).join('')}</tr>`).join('')}</tbody></table></div>`}
      ${conNumero ? '<div class="small muted aud-nota">Resaltadas, las llamadas al número buscado.</div>' : ''}</div></div>`;
  $('#aud-tecnicos').onchange = () => { f.tecnicos = $('#aud-tecnicos').checked; pintarLineaAuditoria(); };
  const solo = $('#aud-solo');
  if (solo) solo.onchange = () => { f.soloNumero = solo.checked; pintarLineaAuditoria(); };
  $('#aud-bajar').onclick = () => bajarAuditoriaCaso(c.caso_id, $('#aud-bajar'));
}

/** R102.7: baja lo que se ve (un caso) o todos los casos del número en un archivo, con los mismos filtros. */
async function bajarAuditoriaCaso(/** @type {number|'todos'} */ caso, /** @type {HTMLButtonElement} */ boton) {
  const r = S.aud;
  boton.disabled = true;
  try {
    const blob = await api('POST', `/api/auditoria/estudios/${r.estudio_id}/caso/descargar`, pedidoDescargaCaso(r, { caso, ...S.audFiltro }));
    guardarArchivo(blob, r.nombre_archivo);
    toast('Descarga lista: quedó registrada con tu nombre.', 'ok');
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  finally { boton.disabled = false; }
}

// ───────────────────────────── C103: auditoría de estudio ─────────────────────────────

// R103.1 y R103.2: el registro de todos los eventos de un estudio. No es una pantalla con todo (un estudio grande tiene
// cientos de miles): «Ver» trae el total y las primeras 50 filas; «Descargar» baja directo hasta el umbral y, por
// encima, lo pide a la cola de C20 y queda en «Mis descargas», acá abajo. Los grupos de tipos los da el servidor.
async function pintarAuditoriaEstudio() {
  const lista = S.todosEstudios;
  if (!lista.some((/** @type {any} */ e) => e.id === S.estudio)) S.estudio = lista[0]?.id ?? null;
  $('#main').innerHTML = encabezado('Auditoría', 'de estudio',
    'Todos los eventos de un estudio, con filtros: el total y las primeras 50 filas antes de bajar. Un clic en una fila con caso abre su auditoría de caso. Cada descarga queda registrada con quién la hizo.') +
    `<div class="card mb"><div class="card-header"><span class="card-header-title">Qué eventos</span></div><div class="card-body" id="form-aud-est">
      <div class="empty-state">Cargando…</div></div></div>
    <div id="aud-est-resultado" aria-live="polite"></div>
    <div class="card"><div class="card-header"><span class="card-header-title">Mis descargas</span></div><div id="barra-pedidos"></div>
      <div class="card-body tight" id="tabla-pedidos"></div></div>`;
  $('#ph-acciones').innerHTML = lista.length ? selectorEstudio(lista) : '';
  enlazarSelector(() => { S.pedidoInicial = null; S.audEstForm = null; S.audEst = null; pintarAuditoriaEstudio(); });
  const inicial = S.pedidoInicial;
  S.pedidoInicial = null;
  if (!S.estudio) { $('#form-aud-est').innerHTML = '<div class="empty-state"><span class="ei">🧾</span>No hay estudios.</div>'; return; }
  try { S.opcionesAuditoria = await api('GET', `/api/auditoria/estudios/${S.estudio}/eventos/opciones`); }
  catch (e) { $('#form-aud-est').innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  const op = S.opcionesAuditoria;
  const f = inicial ? formularioDePedido(inicial)
    : S.audEstForm?.estudio === S.estudio ? S.audEstForm
      : { desde: op.desde, hasta: op.hasta, encuestadores: [], categorias: [], elegidos: [], incluirTecnicos: false };
  formularioAuditoriaEstudio(f);
  $('#barra-pedidos').innerHTML = `<div class="card-header">${filtroPedidos().barra()}</div>`;
  // «Pedir de nuevo» cuenta enseguida; al volver de un caso, queda lo que se estaba viendo.
  if (inicial) verAuditoriaEstudio();
  else if (S.audEst?.estudio_id === S.estudio) pintarResumenAuditoria();
  await cargarPedidos();
}

/** @param {import('./auditoria-reglas.js').FormularioAuditoria} f */
function formularioAuditoriaEstudio(f) {
  const op = S.opcionesAuditoria;
  const grupos = new Set(f.categorias || []), elegidos = new Set(f.elegidos || []);
  // «Técnicos» no se elige como grupo: lo suma la casilla.
  const cats = op.categorias.filter((/** @type {any} */ c) => !c.tecnica);
  $('#form-aud-est').innerHTML = `<div class="grid-3">
      <div class="form-group"><label>Desde</label><input type="date" class="finput" id="ae-desde" value="${esc(f.desde)}" required /></div>
      <div class="form-group"><label>Hasta</label><input type="date" class="finput" id="ae-hasta" value="${esc(f.hasta)}" required />
        <div class="field-hint">Los dos días incluidos, en la hora del estudio (${esc(op.estudio.zona_horaria)}).</div></div>
      ${multiple('ae-quien', 'Encuestador', op.encuestadores.map((/** @type {any} */ u) => [u.uid, `${u.nombre}${u.activo ? '' : ' (inactivo)'}`]), f.encuestadores, 'todos')}
    </div>
    <div class="form-group"><label>Tipo de evento</label>
      <div class="aud-grupos" id="ae-grupos">${cats.map((/** @type {any} */ c) => `<div class="aud-grupo">
        <label class="check-inline td-strong"><input type="checkbox" data-grupo="${esc(c.nombre)}" ${grupos.has(c.nombre) ? 'checked' : ''} /> ${esc(c.nombre)}</label>
        <details class="aud-tipos"><summary class="small muted">por tipo</summary><div class="column">${c.tipos.map((/** @type {string} */ t) =>
          `<label class="check-inline small"><input type="checkbox" data-tipo="${esc(t)}" ${elegidos.has(t) ? 'checked' : ''} /> <span class="mono">${esc(t)}</span></label>`).join('')}
        </div></details></div>`).join('')}</div>
      <div class="field-hint">Sin elegir ningún grupo ni tipo, entran todos los operativos. Un grupo marcado trae todos sus tipos.</div></div>
    <div class="row between"><label class="check-inline"><input type="checkbox" id="ae-tecnicos" ${f.incluirTecnicos ? 'checked' : ''} /> Incluir técnicos</label>
      <button class="btn btn-dark" id="ae-ver">Ver</button></div>`;
  // Un grupo marcado ya trae sus tipos: se ven marcados y no se tocan sueltos; al desmarcarlo vuelven como estaban.
  const sincronizar = () => $$('.aud-grupo').forEach((/** @type {any} */ g) => {
    const todo = $('[data-grupo]', g).checked;
    $$('[data-tipo]', g).forEach((/** @type {any} */ t) => {
      if (todo && t.dataset.antes === undefined) { t.dataset.antes = t.checked ? '1' : '0'; t.checked = true; }
      if (!todo && t.dataset.antes !== undefined) { t.checked = t.dataset.antes === '1'; delete t.dataset.antes; }
      t.disabled = todo;
    });
  });
  const cambio = () => {
    resumirMultiple('ae-quien');
    sincronizar();
    S.audEstForm = leerFormularioAuditoria();
    if (S.audEst) { S.audEst = null; $('#aud-est-resultado').innerHTML = '<div class="alert alert-info mb">Cambió el filtro: tocá «Ver» para contar de nuevo.</div>'; }
  };
  $$('#form-aud-est input').forEach((/** @type {any} */ i) => { i.addEventListener('change', cambio); });
  resumirMultiple('ae-quien');
  sincronizar();
  S.audEstForm = leerFormularioAuditoria();
  $('#ae-ver').onclick = verAuditoriaEstudio;
}

/** @returns {import('./auditoria-reglas.js').FormularioAuditoria & {estudio: number}} */
function leerFormularioAuditoria() {
  const grupos = $$('[data-grupo]:checked').map((/** @type {any} */ g) => g.dataset.grupo);
  return {
    estudio: S.estudio, desde: $('#ae-desde').value, hasta: $('#ae-hasta').value, encuestadores: marcadasDe('ae-quien'),
    categorias: grupos,
    // Los tipos de un grupo marcado no van sueltos: ya los trae el grupo.
    elegidos: $$('[data-tipo]:checked:not(:disabled)').map((/** @type {any} */ t) => t.dataset.tipo),
    incluirTecnicos: $('#ae-tecnicos').checked,
  };
}

/** R103.1: el total y las primeras 50 filas. El corte que devuelve viaja al bajar o pedir. */
async function verAuditoriaEstudio() {
  const f = S.audEstForm = leerFormularioAuditoria();
  const caja = $('#aud-est-resultado');
  if (!f.desde || !f.hasta) {
    caja.innerHTML = '<div class="alert alert-warn mb">Elegí el rango de fechas: es obligatorio.</div>';
    return;
  }
  const b = $('#ae-ver');
  b.disabled = true;
  caja.innerHTML = '<div class="empty-state">Contando…</div>';
  try {
    const r = await api('POST', `/api/auditoria/estudios/${S.estudio}/eventos/resumen`, pedidoDeFormulario(f));
    S.audEst = { ...r, pedido: pedidoDeFormulario({ ...f, corte: r.corte }) };
  } catch (e) { S.audEst = null; caja.innerHTML = `<div class="alert alert-error mb">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  finally { b.disabled = false; }
  pintarResumenAuditoria();
}

function pintarResumenAuditoria() {
  const r = S.audEst, caja = $('#aud-est-resultado');
  if (!r || !caja) return;
  const n = r.total, cols = /** @type {string[]} */ (r.columnas);
  const filas = /** @type {any[]} */ (r.primeras);
  caja.innerHTML = `<div class="card mb"><div class="card-header"><span class="card-header-title" id="ae-total">${esc(textoEventos(n))}</span>
      <span class="row"><span class="small muted">${n ? `${esc(tamano(r.bytes))} aprox. · ` : ''}${esc(r.nombre)}</span>
      <button class="btn btn-orange btn-sm" id="ae-bajar" ${n ? '' : 'disabled'}>${!n || r.directa ? 'Descargar' : 'Pedir la descarga'}</button></span></div>
    ${n && !r.directa ? `<div class="card-body"><div class="alert alert-info">Son más de ${Number(r.umbral).toLocaleString('es-UY')} eventos: se arma aparte, sin frenar la sala, y lo bajás desde «Mis descargas», acá abajo.</div></div>` : ''}
    <div class="card-body tight">${!n ? '<div class="empty-state">Con este filtro no hay ningún evento.</div>'
      : `<div class="table-wrap"><table class="aud-linea" id="ae-tabla"><thead><tr>${encabezadoAuditoria(cols)}</tr></thead>
      <tbody>${filas.map((x) => `<tr class="${x.caso ? 'aud-con-caso' : ''}${x.grupo === 'tecnico' ? ' tecnica' : ''}"${x.caso ? ` data-caso="${x.caso}" title="Ver la auditoría del caso"` : ''}>${cols.map((k) => celdaAuditoria(x, k)).join('')}</tr>`).join('')}</tbody></table></div>`}
      ${n ? `<div class="small muted aud-nota">${n > filas.length ? `Las primeras ${filas.length} de ${esc(textoEventos(n))}` : 'Todos'}, en orden de fecha y hora. Un clic en una fila con caso abre su auditoría de caso.</div>` : ''}</div></div>`;
  $$('#ae-tabla [data-caso]').forEach((/** @type {any} */ tr) => {
    tr.onclick = (/** @type {MouseEvent} */ ev) => {
      if (/** @type {HTMLElement} */ (ev.target).closest('details')) return;      // abrir el detalle no navega
      S.vista = 'auditoria_caso'; S.audCaso = Number(tr.dataset.caso); pintar();
    };
  });
  $('#ae-bajar').onclick = bajarAuditoriaEstudio;
}

/** R103.2: directa hasta el umbral; por encima, a la cola de C20 y a «Mis descargas». */
async function bajarAuditoriaEstudio() {
  const r = S.audEst;
  const b = $('#ae-bajar');
  b.disabled = true;
  try {
    if (r.directa) {
      const blob = await api('POST', `/api/auditoria/estudios/${r.estudio_id}/eventos/descargar`, r.pedido);
      guardarArchivo(blob, r.nombre);
      toast(`Bajaste ${textoEventos(r.total)}: quedó registrado con tu nombre.`, 'ok');
    } else {
      await api('POST', `/api/auditoria/estudios/${r.estudio_id}/eventos/pedir`, r.pedido);
      toast(`Pedido en cola: ${textoEventos(r.total)}. Te avisa en «Mis descargas» cuando esté listo.`, 'ok');
      await cargarPedidos();
      $('#tabla-pedidos')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  finally { b.disabled = false; }
}

// ───────────────────────────── C104: la liquidación del mes ─────────────────────────────

/**
 * R104.3: una fila por encuestador con producción u horas en el mes, con el detalle día por día al abrirla. Todo lo
 * calcula la base al pedirlo (un mes abierto refleja lo que se sabe en ese momento): la pantalla no suma ningún monto.
 * Se vuelve a pedir al entrar, al cambiar de mes y con «Actualizar». Las filas abiertas siguen abiertas.
 */
function pintarLiquidacion() {
  S.liqAbiertos ??= new Set();
  $('#main').innerHTML = encabezado('Liquidación', 'de producción',
    'Lo que lleva cobrado cada encuestador en el mes: completas por el valor del caso con sus sobreprecios y, si es fijo, el complemento hasta el jornal mínimo.') +
    `<div class="alert alert-info mb" id="liq-leyenda">${esc(LEYENDA)}</div>
    <div class="card mb"><div class="card-header"><span class="card-header-title">Estado del mes</span></div>
      <div class="card-body" id="liq-estado" aria-live="polite"><div class="empty-state">Cargando…</div></div></div>
    <div class="card"><div class="card-header"><span class="card-header-title">Encuestadores</span>
      <span class="small muted">Tocá una fila para ver el detalle día por día.</span></div>
      <div class="card-body" id="liq-tabla"></div></div>`;
  $('#ph-acciones').innerHTML = `<select class="fselect" id="liq-mes" style="width:auto" aria-label="Mes"></select>
    <button class="btn btn-outline btn-sm" id="liq-actualizar">Actualizar</button>
    <button class="btn btn-outline btn-sm" id="liq-csv" disabled>Descargar CSV</button>
    <button class="btn btn-orange btn-sm" id="liq-xlsx" disabled>Descargar Excel</button>`;
  $('#liq-mes').onchange = () => { S.liqMes = $('#liq-mes').value; S.liqAbiertos.clear(); cargarLiquidacion(); };
  $('#liq-actualizar').onclick = () => cargarLiquidacion();
  $('#liq-csv').onclick = () => bajarLiquidacion('csv');
  $('#liq-xlsx').onclick = () => bajarLiquidacion('xlsx');
  cargarLiquidacion();
}

async function cargarLiquidacion() {
  const pedido = S.liqMes || null;
  /** @type {any} */
  let d;
  try { d = await api('GET', rutaLiquidacion(pedido)); }
  catch (e) {
    if (S.vista === 'liquidacion') $('#liq-estado').innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`;
    return;
  }
  if (S.vista !== 'liquidacion' || (S.liqMes || null) !== pedido) return;   // cambió de vista o de mes mientras tanto
  S.liq = d;
  S.liqMes = d.mes;
  $('#liq-mes').innerHTML = d.meses.map((/** @type {string} */ m) =>
    `<option value="${esc(m)}" ${m === d.mes ? 'selected' : ''}>${esc(textoMes(m))}${m === d.mes_actual ? ' (actual)' : ''}</option>`).join('');
  const avisos = avisosLiquidacion(d.avisos);
  $('#liq-estado').innerHTML = `<p class="mb"><span class="badge ${d.estado === 'cerrado' ? 'badge-off' : 'badge-on'}">${d.estado === 'cerrado' ? 'Cerrado' : 'Abierto'}</span>
      ${esc(textoEstadoMes(d, fechaHora))} <span class="small muted">Días en ${esc(d.zona)}.</span></p>
    ${avisos.length ? `<ul class="liq-avisos">${avisos.map((a) => `<li class="alert alert-warn">${esc(a)}</li>`).join('')}</ul>`
      : '<p class="small muted">Sin avisos: todos los estudios con completas tienen valor y todos los encuestadores, condición.</p>'}
    ${S.admin ? botonesCierre(d) : ''}${d.historial.length ? `<h4 class="liq-subtitulo">Historial del mes</h4><ul class="liq-historial" id="liq-historial">${
      d.historial.map((/** @type {any} */ h) => `<li>${esc(textoHistorial(h, fechaHora))}${h.tipo === 'cerrado' && h.nombre ? ` <span class="liq-bajar-cierre">· bajar
        <button class="btn-link" data-liq-cierre="${h.cierre_id}" data-formato="xlsx">Excel</button> ·
        <button class="btn-link" data-liq-cierre="${h.cierre_id}" data-formato="csv">CSV</button></span>` : ''}</li>`).join('')}</ul>` : ''}`;
  if (S.admin) enlazarCierre(d);
  $('#liq-csv').disabled = false;
  $('#liq-xlsx').disabled = false;
  $$('#liq-historial [data-liq-cierre]').forEach((/** @type {any} */ b) => {
    b.onclick = () => bajarLiquidacion(b.dataset.formato, Number(b.dataset.liqCierre));
  });
  pintarTablaLiquidacion();
}

/**
 * R104.5: el Excel (tres hojas, la leyenda primero) o el CSV del detalle, del mes como está o de un cierre del
 * historial (aunque se haya reabierto). El servidor deja el hecho de la descarga y da el nombre del archivo, con el
 * estado de ese momento: si el mes se cerró o se reabrió desde que se cargó la pantalla, el archivo dice lo que trae
 * y la pantalla se pone al día. Los botones quedan deshabilitados mientras tanto: cada clic es una descarga (y un
 * hecho) más.
 * @param {'xlsx'|'csv'} formato @param {number} [cierre]
 */
async function bajarLiquidacion(formato, cierre) {
  const d = S.liq;
  if (!d || S.liqBajando) return;
  const local = cierre ? d.historial.find((/** @type {any} */ h) => h.cierre_id === cierre && h.tipo === 'cerrado')?.nombre?.[formato]
    : d.nombre?.[formato];
  const botones = [$('#liq-csv'), $('#liq-xlsx'), ...$$('#liq-historial [data-liq-cierre]')].filter(Boolean);
  S.liqBajando = true;
  botones.forEach((/** @type {any} */ b) => { b.disabled = true; });
  try {
    const { blob, disposicion } = await apiArchivo('POST', RUTA_DESCARGAR, cuerpoDescarga(d, formato, cierre));
    const nombre = nombreDeDisposicion(disposicion);
    guardarArchivo(blob, nombre || local || `liquidacion.${formato}`);
    if (nombre && local && nombre !== local) cargarLiquidacion();
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  finally {
    S.liqBajando = false;
    botones.forEach((/** @type {any} */ b) => { b.disabled = false; });
  }
}

// R104.4: cerrar y reabrir, solo administración. Si no se puede, el botón queda deshabilitado con el porqué de la base.
/** @param {any} d */
function botonesCierre(d) {
  const boton = (/** @type {string} */ id, /** @type {string} */ texto, /** @type {boolean} */ puede, /** @type {string[]} */ porque, /** @type {string} */ clase) =>
    `<button class="btn ${clase} btn-sm" id="${id}" ${puede ? '' : `disabled title="${esc(textoPorQueNo(porque))}"`}>${texto}</button>`;
  const motivos = [...(d.estado === 'cerrado' ? d.por_que_no_reabrir : d.por_que_no_cerrar)];
  return `<div class="row liq-cierre" id="liq-cierre">${d.estado === 'cerrado'
    ? boton('liq-reabrir', 'Reabrir el mes', d.puede_reabrir, d.por_que_no_reabrir, 'btn-outline')
    : boton('liq-cerrar', 'Cerrar el mes', d.puede_cerrar, d.por_que_no_cerrar, 'btn-orange')}
    ${motivos.length ? `<span class="small muted" id="liq-por-que-no">${esc(textoPorQueNo(motivos))}</span>` : ''}</div>`;
}

/** @param {any} d */
function enlazarCierre(d) {
  const cerrarBtn = $('#liq-cerrar');
  if (cerrarBtn && d.puede_cerrar) {
    cerrarBtn.onclick = async () => {
      const ok = await modal({ titulo: `Cerrar ${textoMes(d.mes)}`, cuerpo: `<p>${esc(textoConfirmarCierre(d))}</p>`,
        pie: '<button class="btn btn-outline" data-no>Cancelar</button><button class="btn btn-orange" data-ok>Cerrar el mes</button>' },
      (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar(true); $('[data-no]', caja).onclick = () => cerrar(false); });
      if (!ok) return;
      try { await api('POST', RUTA_CERRAR, cuerpoCierre(d)); toast(`${textoMes(d.mes)} quedó cerrado.`, 'ok'); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
      cargarLiquidacion();
    };
  }
  const reabrirBtn = $('#liq-reabrir');
  if (reabrirBtn && d.puede_reabrir) {
    reabrirBtn.onclick = async () => {
      const motivo = await modal({ titulo: `Reabrir ${textoMes(d.mes)}`, cuerpo: `<p class="mb">${esc(textoConfirmarReapertura(d, fechaHora))}</p>
          <div class="form-group"><label for="liq-motivo">Motivo (queda registrado con tu nombre y la hora)</label>
          <textarea class="finput" id="liq-motivo"></textarea><div class="small muted" id="liq-motivo-error" role="alert"></div></div>`,
        pie: '<button class="btn btn-outline" data-no>Cancelar</button><button class="btn btn-danger" data-ok>Reabrir el mes</button>' },
      (caja, cerrar) => {
        $('[data-no]', caja).onclick = () => cerrar(null);
        $('[data-ok]', caja).onclick = () => {
          const texto = $('#liq-motivo', caja).value;
          if (!motivoValido(texto)) { $('#liq-motivo-error', caja).textContent = 'Escribí por qué se reabre.'; return; }
          cerrar(texto.trim());
        };
      });
      if (!motivo) return;
      try { await api('POST', RUTA_REABRIR, cuerpoReapertura(d, motivo)); toast(`${textoMes(d.mes)} quedó abierto otra vez.`, 'ok'); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
      cargarLiquidacion();
    };
  }
}

function pintarTablaLiquidacion() {
  const d = S.liq;
  if (!d.filas.length) { $('#liq-tabla').innerHTML = '<div class="empty-state">Nadie tuvo completas ni horas en este mes.</div>'; return; }
  const monto = (/** @type {any} */ n) => `<td class="td-num ${claseMonto(n)}">${esc(pesos(n))}</td>`;
  const t = d.totales;
  $('#liq-tabla').innerHTML = `<div class="table-wrap"><table class="liq-tabla"><thead><tr><th>Encuestador</th><th>Condición</th>
      <th class="td-num">Completas</th><th class="td-num">Por casos</th><th class="td-num">Complementos</th><th class="td-num">Ajustes</th>
      <th class="td-num">Total</th></tr></thead><tbody>${d.filas.map((/** @type {any} */ f) => {
    const abierta = S.liqAbiertos.has(f.participante_id);
    return `<tr class="liq-fila" data-liq-pid="${f.participante_id}" tabindex="0" role="button" aria-expanded="${abierta}">
        <td><span class="liq-flecha" aria-hidden="true">${abierta ? '▾' : '▸'}</span> ${esc(f.nombre)}</td>
        <td>${f.condicion || !f.sin_condicion ? esc(textoCondicionMes(f)) : `<span class="badge badge-warn">${esc(textoCondicionMes(f))}</span>`}</td>
        <td class="td-num">${f.completas}</td>${monto(f.por_casos)}${monto(f.complementos)}${monto(f.ajustes)}
        <td class="td-num td-strong ${claseMonto(f.total)}">${esc(pesos(f.total))}</td></tr>
      ${abierta ? `<tr class="liq-detalle" data-liq-detalle="${f.participante_id}"><td colspan="7"><div class="empty-state">Cargando…</div></td></tr>` : ''}`;
  }).join('')}</tbody><tfoot><tr class="td-strong"><td>Total</td><td>${t.encuestadores} ${t.encuestadores === 1 ? 'encuestador' : 'encuestadores'}</td>
      <td class="td-num">${t.completas}</td>${monto(t.por_casos)}${monto(t.complementos)}${monto(t.ajustes)}${monto(t.total)}</tr></tfoot></table></div>`;
  $$('#liq-tabla [data-liq-pid]').forEach((/** @type {any} */ tr) => {
    const alternar = () => {
      const pid = Number(tr.dataset.liqPid);
      if (S.liqAbiertos.has(pid)) S.liqAbiertos.delete(pid); else S.liqAbiertos.add(pid);
      pintarTablaLiquidacion();
    };
    tr.onclick = alternar;
    tr.onkeydown = (/** @type {KeyboardEvent} */ e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); alternar(); } };
  });
  for (const pid of S.liqAbiertos) cargarDetalleLiquidacion(pid);
}

async function cargarDetalleLiquidacion(/** @type {number} */ pid) {
  const mes = S.liq.mes;
  /** @type {any} */
  let r;
  try { r = await api('GET', rutaEncuestador(pid, mes)); }
  catch (e) { r = { error: /** @type {any} */ (e).message }; }
  const celda = $(`#liq-tabla [data-liq-detalle="${pid}"] td`);
  if (!celda || S.liq?.mes !== mes) return;
  if (r.error) { celda.innerHTML = `<div class="alert alert-error">${esc(r.error)}</div>`; return; }
  const dias = r.dias.length ? `<table class="tabla-mini liq-dias"><thead><tr><th>Día</th><th>Completas por estudio</th><th class="td-num">Por casos</th>
      <th class="td-num" title="Tiempo logueado menos las pausas de tipos que no cuentan como horas trabajadas">Horas trabajadas</th><th class="td-num">Mínimo de horas</th><th>Jornal</th><th class="td-num">Complemento</th><th class="td-num">Total del día</th></tr></thead>
      <tbody>${r.dias.map((/** @type {any} */ x) => `<tr><td>${esc(textoDia(x.dia))}</td><td>${esc(textoCompletasPorEstudio(x.estudios))}</td>
        <td class="td-num">${esc(pesos(x.por_casos))}</td><td class="td-num">${esc(horasLiq(x.logueado_s))}</td><td class="td-num">${esc(textoMinimo(x))}</td>
        <td>${esc(textoJornal(x))}</td><td class="td-num">${esc(pesos(x.complemento))}</td><td class="td-num td-strong">${esc(pesos(x.total))}</td></tr>`).join('')}</tbody></table>`
    : '<p class="small muted">Sin días en este mes.</p>';
  const ajustes = r.ajustes.length ? `<ul class="liq-ajustes">${r.ajustes.map((/** @type {any} */ a) =>
      `<li><span class="${claseMonto(a.monto)}">${esc(pesos(a.monto))}</span> · ${esc(a.motivo)}</li>`).join('')}</ul>`
    : '<p class="small muted">Sin ajustes en este mes.</p>';
  celda.innerHTML = `<div class="liq-detalle-caja">${dias}<h4 class="liq-subtitulo">Ajustes</h4>${ajustes}</div>`;
}
