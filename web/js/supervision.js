// @ts-check
/**
 * Consola de supervisión en vivo. Con la sala 100% remota es el único
 * mecanismo de control (PRD): quién está y en qué estado, el caso en curso, el
 * tiempo en ese estado, la calidad de red de cada puesto, la escucha de llamadas
 * y, en power/predictivo, los indicadores del discador con el control de N.
 */
import { $, $$, api, barraLateral, conectarSala, crearFiltro, duracion, encabezado, esc, exigir, fechaHora, modal, salir, toast } from './comun.js';

/** @type {any} */
const S = { yo: null, estudios: [], estudio: null, foto: null, vista: 'sala', telefono: null, sala: null, vivo: false };

S.yo = await exigir(['supervisor', 'administrador']);
S.estudios = (await api('GET', '/api/estudios')).filter((/** @type {any} */ e) => e.estado === 'activo');
S.estudio = S.estudios[0]?.id ?? null;
pintar();
S.sala = conectarSala({ rol: 'supervisor', estudio: S.estudio }, (m) => {
  if (m.tipo === 'sala') { S.foto = m; S.fotoEn = Date.now(); if (S.vista === 'sala') pintarSala(); }
}, (vivo) => { S.vivo = vivo; const e = $('#vivo'); if (e) e.className = `en-vivo ${vivo ? '' : 'off'}`; });
setInterval(() => { if (S.vista === 'sala' && S.foto) pintarSala(); }, 1000);

function pintar() {
  const items = [
    { id: 'sala', icono: '🎧', texto: 'Sala en vivo', seccion: 'Operación' },
    { id: 'parciales', icono: '✂️', texto: 'Parciales' },
    { id: 'amd', icono: '🤖', texto: 'Revisión de AMD' },
    { id: 'fuera', icono: '🔗', texto: 'Fuera de marco' },
    { id: 'nodiscables', icono: '☎️', texto: 'Teléfonos no discables' },
  ];
  $('#app').innerHTML = barraLateral(S.yo, items, S.vista) + '<main class="main" id="main"></main>';
  $$('[data-nav]').forEach((b) => { b.onclick = () => { S.vista = b.dataset.nav; pintar(); }; });
  $('#salir').onclick = salir;
  ({ sala: pintarSala, parciales: pintarParciales, amd: pintarAmd, fuera: pintarFuera, nodiscables: pintarNoDiscables })[S.vista]();
}

function selectorEstudio() {
  return `<select class="fselect" id="sel-estudio" style="width:auto">${S.estudios.map((/** @type {any} */ e) =>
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
      ['en_llamada', 'en llamada'], ['clasificando', 'clasificando'], ['pausa', 'pausa']] }],
    alCambiar: () => pintarSala() });
}

function pintarSala() {
  const m = $('#main');
  const fPuestos = filtroPuestos();
  if (!$('#puestos')) {
    m.innerHTML = encabezado('Sala', 'en vivo', 'Estado, caso y calidad de red de cada puesto remoto.') +
      `<div id="reparto" class="mb"></div><div id="discador"></div><div class="card"><div class="card-header"><span class="card-header-title">Puestos</span>
       <span class="row"><span id="resumen-codec" class="small muted"></span><span id="vivo" class="en-vivo ${S.vivo ? '' : 'off'}">en vivo</span></span></div>
       <div class="card-header">${fPuestos.barra()}</div><div class="card-body"><div class="puestos" id="puestos"></div></div></div>`;
    $('#ph-acciones').innerHTML = selectorEstudio() + '<button class="btn btn-outline btn-sm" id="audio-sup">Conectar audio de escucha</button>';
    enlazarSelector(() => { $('#puestos').innerHTML = ''; });
    $('#audio-sup').onclick = conectarAudioSupervisor;
  }
  const f = S.foto;
  if (!f) return;
  const puestos = f.puestos.filter((/** @type {any} */ p) => !S.estudio || p.estudio_id === S.estudio);
  const ahora = Date.now();
  // H4: cada puesto en Opus es transcodificación permanente en Asterisk; se ve acá, no en la CPU de la VM.
  const enOpus = puestos.filter((/** @type {any} */ p) => p.transcodifica).length;
  $('#resumen-codec').innerHTML = enOpus
    ? `<span class="badge badge-warn">${enOpus} en Opus · Asterisk transcodifica</span>` : 'Todos los puestos en G.711';
  const visibles = fPuestos.aplicar(puestos);
  $('#puestos').innerHTML = !puestos.length ? '<div class="empty-state"><span class="ei">🪑</span>No hay encuestadores conectados en este estudio.</div>'
    : !visibles.length ? fPuestos.vacio() : visibles.map((/** @type {any} */ p) => {
    const seg = p.segundos_en_estado + Math.floor((ahora - S.fotoEn) / 1000 || 0);
    const malP = p.perdida_pct != null && p.perdida_pct > 3, malJ = p.jitter_ms != null && p.jitter_ms > 30;
    // C16: sin latido hace más de 45 s el puesto probablemente se fue; a los 90 s se cierra solo.
    const sinSenal = p.segundos_sin_latido != null && p.segundos_sin_latido > 45;
    return `<div class="puesto p-${esc(p.estado)} ${p.red_degradada ? 'red-mala' : ''} ${p.no_atendio ? 'no-atendio' : ''}">
      <div class="row between"><span class="p-nombre">${esc(p.nombre)}</span><span class="est est-${esc(p.estado)}">${esc(p.estado.replace('_', ' '))}</span></div>
      <div class="p-meta">${duracion(seg)} en el estado${p.caso_id ? ` · caso ${esc(p.caso_identificador || p.caso_id)}` : ''}
        ${p.caso_origen && p.caso_origen !== 'marco' ? `<span class="badge badge-warn">${esc(p.caso_origen)}</span>` : ''}</div>
      ${p.no_atendio ? '<div class="p-aviso">No atendió la llamada que le entregó el discador: quedó en pausa.</div>' : ''}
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
  pintarDiscador(f.discador);
  pintarReparto(f.reparto);
}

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

// ───────────────────────────── parciales ─────────────────────────────

async function pintarParciales() {
  $('#main').innerHTML = encabezado('Entrevistas', 'parciales', 'Una interrumpida solo pasa a completa si un supervisor la promueve, con motivo (decisión 6 del diccionario).') +
    '<div class="card"><div class="card-body tight" id="tabla"></div></div>';
  $('#ph-acciones').innerHTML = selectorEstudio();
  enlazarSelector(pintarParciales);
  const filas = await api('GET', `/api/supervision/estudios/${S.estudio}/parciales`);
  const f = crearFiltro({ id: 'sup-parciales', placeholder: 'Buscar por encuestador o caso', buscarEn: (x) => [x.encuestador, x.identificador, x.caso_id],
    alCambiar: () => tabla() });
  $('#tabla').insertAdjacentHTML('beforebegin', `<div class="card-header">${f.barra()}</div>`);
  const tabla = () => {
    const vis = f.aplicar(filas);
    $('#tabla').innerHTML = !filas.length ? '<div class="empty-state"><span class="ei">✅</span>No hay entrevistas interrumpidas.</div>' : !vis.length ? f.vacio()
      : `<div class="table-wrap"><table><thead><tr><th>Caso</th><th>Cuándo</th><th>Encuestador</th><th>Motivo</th><th>Respuestas</th><th></th></tr></thead><tbody>
    ${vis.map((/** @type {any} */ f) => `<tr><td class="td-strong">${esc(f.identificador || f.caso_id)}</td><td>${fechaHora(f.ocurrido_en)}</td>
      <td>${esc(f.encuestador || '—')}</td><td class="td-muted">${esc(f.motivo || '')}</td><td>${f.respuestas}</td>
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
  const [filas, cat] = await Promise.all([api('GET', `/api/supervision/estudios/${S.estudio}/no-discables`),
    api('GET', `/api/estudios/${S.estudio}/catalogo`)]);
  const cierres = cat.encuesta.filter((/** @type {any} */ d) => d.extendido && d.efecto_caso === 'cerrar');
  const fnd = crearFiltro({ id: 'sup-no-discables', placeholder: 'Buscar por caso, teléfono o encuestador',
    buscarEn: (x) => [x.identificador, x.caso_id, x.encuestador, ...x.telefonos.map((/** @type {any} */ t) => t.numero)], alCambiar: () => tabla() });
  $('#tabla').insertAdjacentHTML('beforebegin', `<div class="card-header">${fnd.barra()}</div>`);
  const tabla = () => {
    const vis = fnd.aplicar(filas);
    $('#tabla').innerHTML = !filas.length ? '<div class="empty-state"><span class="ei">✅</span>No hay casos con el teléfono pendiente de corregir.</div>' : !vis.length ? fnd.vacio()
      : `<div class="table-wrap"><table><thead><tr><th>Caso</th><th>Teléfonos</th><th>Reportado</th><th>Encuestador</th><th>Detalle</th><th></th></tr></thead><tbody>
    ${vis.map((/** @type {any} */ f) => `<tr><td class="td-strong">${esc(f.identificador || f.caso_id)}</td>
      <td>${f.telefonos.map((/** @type {any} */ t) => `<span class="mono">${esc(t.numero)}</span>${t.discable ? '' : ' <span class="badge badge-err">no discable</span>'}`).join('<br>') || '—'}</td>
      <td>${fechaHora(f.reportado_en)}${f.reportes > 1 ? ` <span class="badge badge-warn">${f.reportes} veces</span>` : ''}</td>
      <td>${esc(f.encuestador || '—')}</td><td class="td-muted">${esc(f.detalle || '')}</td>
      <td><div class="row" style="flex-wrap:nowrap"><button class="btn btn-orange btn-sm" data-corregir="${f.caso_id}">Agregar teléfono</button>
        ${cierres.length ? `<button class="btn btn-outline btn-sm" data-cerrar="${f.caso_id}">Cerrar caso</button>` : ''}</div></td></tr>`).join('')}</tbody></table></div>`;
    enlazarNoDiscables(cierres);
  };
  tabla();
}

/** @param {any[]} cierres */
function enlazarNoDiscables(cierres) {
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
      const r = await modal({ titulo: 'Cerrar el caso', cuerpo: `<div class="form-group"><label>Estado extendido</label>
          <select class="fselect" id="cod">${cierres.map((/** @type {any} */ d) => `<option value="${d.codigo}">${d.codigo} · ${esc(d.etiqueta)}</option>`).join('')}</select></div>
          <div class="form-group"><label>Motivo (queda registrado con tu nombre y la hora)</label><textarea class="finput" id="mot"></textarea></div>`,
        pie: '<button class="btn btn-orange" data-ok>Cerrar caso</button>' }, (caja, cerrar) => {
        $('[data-ok]', caja).onclick = () => cerrar({ codigo: Number($('#cod', caja).value), motivo: $('#mot', caja).value.trim() });
      });
      if (!r) return;
      try { await api('POST', `/api/supervision/casos/${b.dataset.cerrar}/estado-extendido`, r); toast('Caso cerrado.', 'ok'); pintarNoDiscables(); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  });
}

S.fotoEn = Date.now();
