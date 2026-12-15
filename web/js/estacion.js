// @ts-check
/**
 * Puesto del encuestador remoto. Todo lo demás existe para que acá haya una
 * llamada válida enfrente (PRD, "Usuarios y escenarios").
 *
 * Flujo: elegir estudio → prueba de audio → pata permanente de audio → turno.
 * El modo de discado del estudio decide quién inicia la llamada:
 *   manual   el encuestador marca con el teclado (panel visible)
 *   preview  pide el caso y el sistema disca
 *   power / predictivo   el caso llega por la sala cuando alguien atiende; las reservas y
 *                        las agendas, en preview (el puesto las pide al quedar libre)
 */
import { $, $$, ErrorApi, api, conectarSala, crearFiltro, duracion, esc, exigir, fechaHora, hora, modal, salir, toast } from './comun.js';
import { Motor, FUERA_DE_CUOTA } from './motor.js';
import { vigilar } from './calidad.js';
import { DESACTIVADO, ESPERA_AUTO_MS, NO_ATENDIO, NO_DISCABLE, avisoCierre, cuerpoSalteo, esAuto, puedeLlamar,
  textoCierre, tipoDeCierre, CLASES_AGENDA, agendaCompleta, hastaSugerido } from './estacion-reglas.js';
import { AVISO_DISPARO, CALIFICAR_LLAMADA, CASO_CERRADO, ERROR_INESPERADO, MOMENTOS, NOTA_MAX, NOTAS_AYUDA, SALIDAS_ENCUESTA, TIPO_NOTA,
  atajo, contadorNota, cuerpoInterrupcion, despuesDeCerrar, fila, momento, pideMotivo, textoDisparo, textoLiberados,
  tituloNotas } from './acciones.js';
import { textoAgendasHoy } from './agendas-reglas.js';

/** @type {any} */
const S = {
  yo: null, sesion: null, modo: 'preview', catalogo: null, motor: null, cuestionario: null,
  caso: null, llamada: null, llamadaDesde: 0, conectada: false, estado: 'desconectado',
  respuestas: {}, historial: [], pantalla: null, pantallaDesde: 0, telefono: null, sala: null,
  mudo: false, ultimoCaso: null, fin: null, enPreview: false, esperaAuto: 0, pidiendo: false, relojAgendas: 0,
  // C27 a C29: lo que el servidor sabe del intento en curso (GET /api/estacion/intento).
  intento: null, relojIntento: 0, ocupado: false,
  // C25, R25.6: el aviso de la llamada que sale sola, una vez por turno.
  disparoAvisado: false, avisoDisparo: '',
};

const main = () => $('#main');

// ───────────────────────────── C24, R24.4: errores sin atrapar ─────────────────────────────

/**
 * Un error que nadie atrapó no deja la pantalla muda. Un error de la API (un 409 porque el caso ya
 * se cerró, por ejemplo) se dice con su texto y el puesto se vuelve a sincronizar con el servidor;
 * cualquier otro muestra un aviso con sentido y ofrece recargar.
 * @param {any} e
 */
function errorSinAtrapar(e) {
  if (e instanceof ErrorApi) {
    toast(e.message, 'err');
    if (S.sesion) resincronizar().catch(() => { /* el aviso de recargar llega por el próximo error */ });
    return;
  }
  console.error(e);
  if ($('#error-global')) return;
  const caja = document.createElement('div');
  caja.id = 'error-global';
  caja.className = 'error-global';
  caja.setAttribute('role', 'alert');
  caja.innerHTML = `<span>${esc(ERROR_INESPERADO)}</span><button class="btn btn-orange btn-sm" id="error-recargar">Recargar</button>`;
  document.body.prepend(caja);
  $('#error-recargar').onclick = () => location.reload();
}
window.addEventListener('error', (ev) => errorSinAtrapar(ev.error ?? ev.message));
window.addEventListener('unhandledrejection', (ev) => errorSinAtrapar(ev.reason));

// ───────────────────────────── arranque ─────────────────────────────

S.yo = await exigir(['encuestador', 'supervisor']);
$('#tb-nombre').textContent = S.yo.nombre;
$('#tb-avatar').textContent = (S.yo.nombre || '?')[0];
$('#tb-salir').onclick = async () => { await terminarTurno(); salir(); };
pintarEstado();
await elegirEstudio();

async function elegirEstudio() {
  const [estudios, { cierre }] = await Promise.all([api('GET', '/api/estacion/estudios'), api('GET', '/api/estacion/ultimo-cierre')]);
  // C16: si la sesión anterior la cerró otro (la supervisión, la conexión, la inactividad), se dice por qué y cuándo.
  const aviso = cierre ? `<div class="alert alert-warn" id="aviso-cierre">${esc(textoCierre(cierre, hora(cierre.cerrada_en)))}</div>` : '';
  main().innerHTML = `<div class="ficha-wrap" style="max-width:720px">${aviso}
    <div class="clock-hero"><div class="accent-bar"></div>
      <div class="greet">Hola, ${esc(S.yo.nombre.split(' ')[0])}</div>
      <div class="today-date">¿En qué estudio trabajás hoy?</div>
      <p class="ficha-note">Antes de empezar se hace una prueba de audio de unos segundos.</p>
      <div class="mt" id="barra-estudios"></div><div class="mt" id="lista-estudios"></div>
    </div></div>`;
  const lista = $('#lista-estudios');
  if (!estudios.length) {
    lista.innerHTML = '<div class="empty-state"><span class="ei">📭</span>No tenés estudios activos asignados. Avisale a la coordinación.</div>';
    return;
  }
  // C15: la lista crece con cada estudio al que lo asignan; la coordinación no siempre lo saca.
  const modos = [...new Set(estudios.map((/** @type {any} */ e) => String(e.modo_discado)))];
  const f = crearFiltro({ id: 'puesto-estudios', placeholder: 'Buscar por código, nombre o cliente', buscarEn: (e) => [e.codigo, e.nombre, e.cliente],
    desplegables: modos.length > 1 ? [{ clave: 'modo', etiqueta: 'Modo', valor: (e) => e.modo_discado, opciones: modos.map((m) => /** @type {[string, string]} */ ([m, m])) }] : [],
    alCambiar: () => opciones() });
  $('#barra-estudios').innerHTML = f.barra();
  const opciones = () => {
    const vis = f.aplicar(estudios);
    lista.innerHTML = !vis.length ? f.vacio() : vis.map((/** @type {any} */ e) => `<button class="opcion-grande" data-id="${e.id}">
      <b>${esc(e.nombre)} <span class="badge badge-modo" style="margin-left:.4rem">${esc(e.modo_discado)}</span></b>
      <span>${esc(e.codigo)}${e.cliente ? ' · ' + esc(e.cliente) : ''}</span></button>`).join('');
    $$('[data-id]', lista).forEach((b) => { b.onclick = () => pruebaAudio(Number(b.dataset.id)); });
  };
  opciones();
}

/** @param {number} estudioId */
async function pruebaAudio(estudioId) {
  const { probarMicrofono, tonoDePrueba } = await import('./telefono.js');
  main().innerHTML = `<div class="ficha-wrap"><div class="clock-hero"><div class="accent-bar"></div>
    <div class="greet">Prueba de audio</div><div class="today-date">Ponete el auricular</div>
    <p class="ficha-note">1. Tocá «Escuchar tono» y confirmá que lo oís. 2. Tocá «Probar micrófono» y decí tu nombre.</p>
    <div class="big-actions"><button class="big-btn big-btn-out" id="tono"><span class="bi">🎧</span>Escuchar tono</button>
    <button class="big-btn big-btn-in" id="mic"><span class="bi">🎙️</span>Probar micrófono</button></div>
    <div id="res" class="mt"></div>
    <button class="btn btn-dark btn-full mt" id="seguir" disabled>Empezar el turno</button></div></div>`;
  let oye = false, habla = false, resultado = /** @type {any} */ ({});
  const listo = () => { $('#seguir').disabled = !(oye && habla); };
  $('#tono').onclick = async () => {
    await tonoDePrueba();
    const r = await modal({ titulo: '¿Escuchaste el tono?', cuerpo: '<p>Si no lo oíste, revisá que el auricular sea la salida de audio del sistema.</p>',
      pie: '<button class="btn btn-outline" data-r="no">No</button><button class="btn btn-orange" data-r="si">Sí, lo escuché</button>' },
    (caja, cerrar) => $$('[data-r]', caja).forEach((b) => { b.onclick = () => cerrar(b.dataset.r === 'si'); }));
    oye = !!r;
    listo();
  };
  $('#mic').onclick = async () => {
    $('#res').innerHTML = '<div class="alert alert-info">Hablá ahora…</div>';
    resultado = await probarMicrofono(3);
    habla = resultado.microfono && resultado.nivel_max > 0.05;
    $('#res').innerHTML = habla
      ? `<div class="alert alert-success">Micrófono OK (${esc(resultado.dispositivo)}).</div>`
      : `<div class="alert alert-error">${resultado.microfono ? 'No se oyó tu voz: subí el volumen del micrófono.' : 'El navegador no tiene permiso para usar el micrófono.'}</div>`;
    listo();
  };
  $('#seguir').onclick = async () => {
    $('#seguir').disabled = true;
    try {
      await abrirTurno(estudioId, { ...resultado, tono: oye });
    } catch (e) {
      toast(String(/** @type {any} */ (e).message || e), 'err');
      $('#seguir').disabled = false;
    }
  };
}

/** @param {number} estudioId @param {any} prueba */
async function abrirTurno(estudioId, prueba) {
  S.sesion = await api('POST', '/api/estacion/sesion', { estudio_id: estudioId });
  await api('POST', '/api/estacion/prueba-audio', prueba);
  S.modo = S.sesion.estudio.modo_discado;
  S.catalogo = S.sesion.catalogo;
  S.cuestionario = S.sesion.cuestionario;
  $('#tb-estudio').innerHTML = `${esc(S.sesion.estudio.nombre)} <span class="badge badge-modo">${esc(S.modo)}</span>`;
  let reconexion = false;
  S.sala = conectarSala({ rol: 'encuestador' }, alMensajeSala, (vivo) => {
    // Una conexión que vuelve después de un corte largo puede encontrar la sesión ya cerrada por
    // falta de latido: el aviso de ese cierre no llegó, así que se pregunta.
    if (vivo && reconexion) revisarCierre();
    if (vivo) reconexion = true;
  }, { latido: true });
  S.estado = 'pausa';
  S.disparoAvisado = false;
  S.avisoDisparo = '';
  pintarEstado();
  pintarPuesto();
  // El audio se conecta en segundo plano: el puesto se pinta igual y avisa si no hay audio.
  conectarAudio();
  const actual = await api('GET', '/api/estacion/caso');
  if (actual.caso) await mostrarCaso(actual.caso);
  clearInterval(S.esperaAuto);
  if (esAuto(S.modo)) S.esperaAuto = setInterval(() => { pedirEnAuto().catch(() => { /* se reintenta */ }); }, ESPERA_AUTO_MS);
  // R18.7: «Tus agendas de hoy», al entrar, después de cada caso y cada minuto.
  clearInterval(S.relojAgendas);
  S.relojAgendas = setInterval(contarAgendas, 60_000);
  contarAgendas();
}

/** R18.7: cuántas reservas tiene hoy y a qué hora empieza la próxima ventana. */
async function contarAgendas() {
  const caja = $('#tb-agendas');
  if (!caja || !S.sesion) return;
  try {
    const t = textoAgendasHoy(await api('GET', '/api/estacion/agendas-hoy'));
    caja.textContent = t;
    caja.classList.toggle('hidden', !t);
  } catch { /* el próximo minuto */ }
}

async function conectarAudio() {
  const { Telefono } = await import('./telefono.js');
  S.telefono = new Telefono(S.sesion.sip, S.sesion.ice, /** @type {HTMLAudioElement} */ ($('#audio-remoto')), {
    alConectar: () => pintarAudio(true),
    alCaer: () => {
      if (!S.sesion) return; // el cierre de la sesión cuelga la pata de audio
      pintarAudio(false); toast('Se cortó el audio del puesto. Reconectando…', 'err'); setTimeout(reconectarAudio, 2000);
    },
  });
  try {
    await Promise.race([S.telefono.conectar(), new Promise((_, no) => setTimeout(() => no(new Error('tiempo agotado')), 10000))]);
  } catch (e) {
    pintarAudio(false);
    toast('No se pudo conectar el audio del puesto: revisá la conexión.', 'err');
  }
  vigilar(() => S.telefono?.conexion, (m) => api('POST', '/api/estacion/calidad', { muestras: m.map((/** @type {any} */ x) => ({ ...x, llamada_id: S.llamada })) }),
    (m) => {
      const mal = m.perdida_pct > 3 || m.jitter_ms > 30;
      $('#tb-red').innerHTML = `<span style="color:${mal ? '#ff8a73' : 'rgba(255,255,255,0.6)'}">red ${m.perdida_pct}% · ${m.jitter_ms} ms${m.relay ? ' · TURN' : ''}</span>`;
    });
}

async function reconectarAudio() {
  try { await S.telefono?.conectar(); } catch { setTimeout(reconectarAudio, 5000); }
}

/** @param {boolean} ok */
function pintarAudio(ok) {
  $('#tb-audio').className = `badge ${ok ? 'badge-on' : 'badge-err'}`;
  $('#tb-audio').textContent = ok ? 'Audio OK' : 'Sin audio';
}

function pintarEstado() {
  const textos = /** @type {Record<string,string>} */ ({ desconectado: 'Sin turno', pausa: 'En pausa', disponible: 'Disponible',
    preview: 'Con caso', en_llamada: 'En llamada', clasificando: 'Clasificando' });
  $('#tb-estado').innerHTML = `<span class="est est-${S.estado}">${textos[S.estado] || S.estado}</span>`;
}

async function terminarTurno() {
  if (!S.sesion) return;
  try { await api('DELETE', '/api/estacion/sesion'); } catch { /* ya cerrada */ }
  await soltarPuesto();
}

/** Deja el puesto sin sesión: sin sala, sin audio, sin caso. */
async function soltarPuesto() {
  S.sesion = null;
  clearInterval(S.esperaAuto);
  clearInterval(S.relojAgendas);
  $('#tb-agendas')?.classList.add('hidden');
  S.sala?.cerrar();
  S.sala = null;
  const tel = S.telefono;
  S.telefono = null;
  await tel?.desconectar().catch(() => { /* ya colgada */ });
  limpiarCaso();
  S.estado = 'desconectado';
  $('#tb-estudio').textContent = '';
  pintarAudio(false);
  pintarEstado();
}

/**
 * C16: la sesión de este puesto la cerró otro. Con la supervisión se avisa en el momento; en todos
 * los casos la elección de estudio muestra el motivo y la hora.
 * @param {any} datos
 */
async function sesionCerrada(datos) {
  const tipo = tipoDeCierre(datos?.motivo);
  if (tipo === 'propio' || !S.sesion) return;
  await soltarPuesto();
  if (tipo === 'desactivado') {
    // C19: la API ya no le contesta a un usuario desactivado; no hay estudio que elegir.
    main().innerHTML = `<div class="ficha-wrap" style="max-width:720px"><div class="alert alert-warn" id="aviso-desactivado">${esc(DESACTIVADO)}</div></div>`;
    return;
  }
  if (tipo === 'otra') toast('Abriste el puesto en otra pestaña o dispositivo: esta dejó de trabajar.', 'err');
  else if (avisoCierre(datos.motivo)) toast(avisoCierre(datos.motivo), 'err');
  await elegirEstudio(); // con el motivo y la hora arriba
}

/** Al reconectar la sala: ¿la sesión se cerró mientras no había conexión? */
async function revisarCierre() {
  if (!S.sesion) return;
  const { cierre } = await api('GET', '/api/estacion/ultimo-cierre').catch(() => ({ cierre: null }));
  if (cierre) await sesionCerrada({ motivo: cierre.motivo });
}

// ───────────────────────────── sala ─────────────────────────────

/** @param {any} m */
async function alMensajeSala(m) {
  switch (m.tipo) {
    case 'llamada_conectada':
      // Power/predictivo: el caso llega con la ficha; la pantalla tiene que estar lista en < 1 s.
      S.conectada = true;
      S.llamada = m.llamada_id;
      S.llamadaDesde = Date.now();
      // C16: si no hay interacción en 15 s el puesto pasa a pausa; la primera se informa ya.
      S.sala?.urgente();
      S.estado = 'en_llamada';
      // C29: al conectar no se abre el cuestionario solo; la fila dice qué sigue (calificar la línea
      // o, con el detector diciendo persona, la encuesta).
      if (m.caso && (!S.caso || S.caso.id !== m.caso.id)) { await mostrarCaso(m.caso, true); S.llamada = m.llamada_id; S.llamadaDesde = Date.now(); }
      pintarLlamada();
      await refrescarIntento();
      pintarEstado();
      break;
    case 'llamada_timbrando':
      if (m.llamada_id === S.llamada) $('#cb-estado') && ($('#cb-estado').textContent = 'Timbrando…');
      break;
    case 'llamada_finalizada':
      if (m.llamada_id === S.llamada) {
        S.estado = 'clasificando';
        pintarEstado();
        const conectada = S.conectada;
        S.conectada = false;
        pintarLlamada(true);
        if (!conectada) setTimeout(() => esperarDisposicionAutomatica(m.llamada_id), 600);
        else if (S.fin == null) toast('La llamada terminó. Cerrá el intento con la fila de acciones.', '');
        refrescarIntento();
      }
      break;
    case 'audio_desconectado':
      pintarAudio(false);
      break;
    case 'audio_conectado':
      pintarAudio(true);
      break;
    case 'escucha_iniciada':
      break; // el encuestador no se entera de la escucha
    case 'sesion_finalizada':
      // Solo la de esta pestaña: una sesión nueva en otra cierra la anterior con «nueva_sesion».
      if (S.sesion && m.datos?.sesion_id === S.sesion.sesion_id) await sesionCerrada(m.datos);
      break;
    case 'estado_participante':
      if (m.datos?.motivo === 'no_atendio') {
        S.estado = 'pausa';
        pintarEstado();
        toast(NO_ATENDIO, 'err');
      }
      break;
    default:
      break;
  }
}

/** Una llamada que no conectó la clasifica el sistema (no contesta, ocupado...). @param {string} llamada */
async function esperarDisposicionAutomatica(llamada) {
  if (!S.caso) return;
  const ficha = await api('GET', `/api/estacion/caso`);
  const ultimo = ficha.caso ? ficha.caso.historial?.[0] : null;
  if (!ficha.caso) {
    toast(`Intento registrado automáticamente.`, 'ok');
    S.llamada = null;
    await siguienteOEsperar();
  } else if (ultimo?.disp_tel && S.llamada === llamada) {
    toast(`Intento registrado: ${ultimo.disp_tel_etiqueta}.`, 'ok');
  }
}

// ───────────────────────────── puesto ─────────────────────────────

function pintarPuesto() {
  main().innerHTML = `<div class="estacion">
    <div class="stack">
      <div class="callbar" id="callbar"></div>
      ${S.modo === 'manual' ? `<div class="card"><div class="card-header"><span class="card-header-title">Teclado</span>
        <button class="btn btn-outline btn-sm" id="kp-admin">Llamada administrativa</button></div>
        <div class="card-body"><input type="text" id="kp-num" class="dial-input" inputmode="tel" placeholder="Número" />
        <div class="keypad">${'123456789*0#'.split('').map((d) => `<button data-d="${d}">${d}</button>`).join('')}</div>
        <button class="btn btn-green btn-full mt" id="kp-llamar">Llamar</button></div></div>` : ''}
      <div class="card ficha"><div class="card-header"><span class="card-header-title">Ficha del contacto</span><span id="ficha-origen"></span></div>
        <div class="card-body" id="ficha"><div class="muted small">Sin caso en pantalla.</div></div></div>
      <div class="card hidden" id="notas"></div>
      <div class="card"><div class="card-header"><span class="card-header-title">Historial del caso</span></div>
        <div class="card-body hist" id="historial"><div class="muted small">—</div></div></div>
    </div>
    <div class="stack">
      <div class="card acciones hidden" id="acciones"></div>
      <div class="card" id="entrevista"></div>
    </div>
  </div>`;
  if (S.modo === 'manual') {
    $$('.keypad [data-d]').forEach((b) => { b.onclick = () => { $('#kp-num').value += b.dataset.d; if (S.conectada) dtmf(b.dataset.d); }; });
    $('#kp-llamar').onclick = () => marcarManual($('#kp-num').value);
    $('#kp-admin').onclick = () => marcarManual($('#kp-num').value, true);
  }
  pintarLlamada();
  pintarEspera();
}

/** La pantalla de espera: sin caso, sin botones del cuestionario ni fila de acciones. */
function pintarEspera() {
  if (S.caso) return;
  const auto = S.modo === 'power' || S.modo === 'predictivo';
  $('#entrevista').innerHTML = `<div class="vacio-grande" id="espera"><div class="accent-bar"></div>
    <h3>${S.estado === 'disponible' ? (auto ? 'Esperando que alguien atienda' : 'Listo para el próximo caso') : 'Estás en pausa'}</h3>
    <p>${auto ? 'En este estudio el sistema disca por vos: cuando un respondente atienda, su ficha y el cuestionario aparecen acá solos.'
      : S.modo === 'manual' ? 'Pedí un caso o marcá un número con el teclado.'
        : S.sesion?.estudio?.disparo_automatico ? 'Pedí el próximo caso: la llamada sale sola en cuanto llega.'
          : 'Pedí el próximo caso: vas a ver la ficha antes de que el sistema llame.'}</p>
    <div class="row" style="justify-content:center">
      ${S.estado !== 'disponible' ? '<button class="btn btn-green" id="disp">Quedar disponible</button>' : '<button class="btn btn-outline" id="pausa">Pausa</button>'}
      ${!auto && S.estado === 'disponible' ? '<button class="btn btn-orange" id="pedir">Pedir caso</button>' : ''}
    </div></div>`;
  $('#disp') && ($('#disp').onclick = () => cambiarEstado('disponible'));
  $('#pausa') && ($('#pausa').onclick = () => cambiarEstado('pausa'));
  $('#pedir') && ($('#pedir').onclick = () => pedirCaso().catch(alFallar));
  pintarAcciones();
}

/** @param {string} estado */
async function cambiarEstado(estado) {
  try {
    const r = await api('POST', '/api/estacion/estado', { estado });
    S.estado = r.estado;
    pintarEstado();
    pintarEspera();
    if (estado === 'disponible' && S.modo === 'preview') await pedirCaso();
    if (estado === 'disponible' && esAuto(S.modo)) await pedirEnAuto();
  } catch (e) { alFallar(e); }
}

/**
 * Pide el próximo caso. R24.1: si no hay, la pantalla vuelve a la espera (no queda el cuestionario
 * del caso anterior). C26, R26.3: los casos que el sistema liberó por no tener número discable se
 * cuentan.
 */
async function pedirCaso() {
  const r = await api('POST', '/api/estacion/siguiente');
  if (r.sesion_cerrada) { await sesionCerrada(r.sesion_cerrada); return; }
  const liberados = textoLiberados(r.liberados);
  if (liberados) toast(liberados, '');
  if (!r.caso) {
    limpiarCaso();
    pintarFicha();
    pintarLlamada();
    pintarEspera();
    toast('No hay casos disponibles en este momento.', '');
    return;
  }
  await mostrarCaso(r.caso);
}

/** Lo que el puesto sabe del caso en pantalla, en blanco. */
function limpiarCaso() {
  clearInterval(S.relojIntento);
  Object.assign(S, { caso: null, llamada: null, conectada: false, respuestas: {}, historial: [], fin: null, intento: null,
    pantalla: null, numero: null, administrativa: false, avisoDisparo: '' });
}

/**
 * Después de cerrar un intento. R24.3: una sola puerta de salida: primero se repinta la espera
 * (sin botones del cuestionario) y recién después se pide el próximo caso, así que el pedido que no
 * trae caso ya encuentra la pantalla limpia.
 */
async function siguienteOEsperar() {
  limpiarCaso();
  pintarFicha();
  pintarLlamada();
  pintarEspera();
  contarAgendas();
  const d = despuesDeCerrar({ estado: S.estado, modo: S.modo });
  if (d.pedir === 'preview') await pedirCaso().catch(alFallar);
  else if (d.pedir === 'auto') await pedirEnAuto().catch(() => { /* se reintenta */ });
}

/**
 * R24.2: un botón que quedó en pantalla con el caso ya cerrado no arma una URL con `S.caso.id`:
 * lo dice y repinta la espera. Devuelve true si no hay caso.
 */
function sinCaso() {
  if (S.caso) return false;
  toast(CASO_CERRADO, 'err');
  limpiarCaso();
  pintarFicha();
  pintarLlamada();
  pintarEspera();
  return true;
}

/** Vuelve a mirar en el servidor qué caso tiene este puesto, y pinta eso. */
async function resincronizar() {
  const { caso } = await api('GET', '/api/estacion/caso');
  if (!caso) {
    if (S.caso) toast(CASO_CERRADO, 'err');
    await siguienteOEsperar();
  } else if (!S.caso || S.caso.id !== caso.id) {
    await mostrarCaso(caso);
  } else {
    await refrescarIntento();
  }
}

/**
 * Un error de una acción: se dice, y si fue porque el caso ya no es de este puesto (409) se vuelve
 * a sincronizar para no dejar la pantalla con botones que no van a ningún lado (C24).
 * @param {any} e
 */
function alFallar(e) {
  toast(String(e?.message || e), 'err');
  if (e instanceof ErrorApi && e.estado === 409 && S.sesion) resincronizar().catch(() => { /* el próximo pedido */ });
}

/**
 * Power y predictivo (C18): ¿hay una reserva, una agenda o una abandonada previa para mí? Llega en
 * preview. Sin aviso si no hay nada: el puesto sigue esperando que el discador le pase una llamada.
 */
async function pedirEnAuto() {
  if (!S.sesion || S.caso || S.pidiendo || S.estado !== 'disponible' || !esAuto(S.modo)) return;
  S.pidiendo = true;
  try {
    const r = await api('POST', '/api/estacion/siguiente');
    if (r.sesion_cerrada) { await sesionCerrada(r.sesion_cerrada); return; }
    const liberados = textoLiberados(r.liberados);
    if (liberados) toast(liberados, '');
    if (r.caso && !S.caso) await mostrarCaso(r.caso);
  } finally {
    S.pidiendo = false;
  }
}

/** @param {any} caso @param {boolean} [conectada] */
async function mostrarCaso(caso, conectada = false) {
  limpiarCaso();
  S.caso = caso;
  S.enPreview = !conectada;
  S.ultimoCaso = caso.id;
  S.conectada = conectada;
  // C25: con el disparo automático la llamada ya salió al asignar el caso.
  if (caso.disparo?.ok) {
    S.llamada = caso.disparo.llamada_id;
    S.numero = caso.disparo.numero;
    S.llamadaDesde = Date.now();
    S.estado = 'preview';
    pintarEstado();
    avisarDisparo();
  }
  S.respuestas = await api('GET', `/api/estacion/casos/${caso.id}/respuestas`);
  if (S.caso?.id !== caso.id) return; // mientras tanto llegó otro
  S.motor = new Motor(S.cuestionario.definicion, caso.guia || {}, caso.id, caso.guia_textos || {});
  pintarFicha();
  pintarLlamada();
  pintarPrevia();
  contarAgendas();
  if (S.llamada) await refrescarIntento();
}

/** R25.6: la primera llamada que sale sola en el turno se avisa en la cabecera de la llamada. */
function avisarDisparo() {
  if (S.disparoAvisado) return;
  S.disparoAvisado = true;
  S.avisoDisparo = AVISO_DISPARO;
}

function pintarFicha() {
  const c = S.caso;
  if (!c) {
    $('#ficha').innerHTML = '<div class="muted small">Sin caso en pantalla.</div>'; $('#historial').innerHTML = '—'; $('#ficha-origen').innerHTML = '';
    $('#notas')?.classList.add('hidden');
    return;
  }
  const props = Object.entries(c.propiedades || {});
  $('#ficha-origen').innerHTML = c.origen !== 'marco' ? `<span class="badge badge-warn">${esc(c.origen)}</span>` : '';
  // R18.4 y R25.5: la nota que dejó el supervisor al asignarlo, destacada y sin abrir nada (también
  // mientras suena la llamada que salió sola).
  const nota = c.nota_supervisor;
  // C25: sin disparo automático, «Llamar»; con disparo, la llamada ya salió (o la pantalla dice por qué no).
  const conBoton = puedeLlamar(S.modo, S.enPreview) && !S.sesion?.estudio?.disparo_automatico;
  const disparo = textoDisparo(c.disparo);
  $('#ficha').innerHTML = `${nota ? `<div class="nota-supervisor nota-destacada" id="nota-supervisor"><b>Nota de ${esc(nota.autor)}:</b> ${esc(nota.nota || 'te asignó este caso.')}</div>` : ''}
    ${disparo && !S.llamada ? `<div class="alert alert-warn" id="disparo-fallido">${esc(disparo)}
      ${c.disparo?.reintentar ? '<button class="btn btn-orange btn-sm mt" id="reintentar-disparo">Reintentar</button>' : ''}</div>` : ''}
    <dl>${c.identificador ? `<dt>Id</dt><dd>${esc(c.identificador)}</dd>` : ''}
      ${c.muestra ? `<dt>Muestra</dt><dd id="ficha-muestra">${esc(c.muestra)}</dd>` : ''}
      ${(c.propiedades_guia || []).map((/** @type {any} */ p) => `<dt>${esc(p.etiqueta)}</dt><dd>${esc(p.valor)}</dd>`).join('')}
      ${props.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}
      ${c.estrato ? `<dt>Estrato</dt><dd>${esc(c.estrato)}</dd>` : ''}
      <dt>Intentos</dt><dd>${c.intentos}</dd>
      ${c.agenda_desde ? `<dt>Agenda</dt><dd>${fechaHora(c.agenda_desde)} – ${fechaHora(c.agenda_hasta)}</dd>` : ''}</dl>
    <div class="tel-list mt">${c.telefonos.map((/** @type {any} */ t) => `<div class="tel"><span class="num">${esc(t.numero)}</span>
      ${t.bloqueado ? '<span class="badge badge-err">No llamar</span>'
        : !conBoton ? '' : `<button class="btn btn-green btn-sm" data-tel="${t.id}" ${S.llamada ? 'disabled' : ''}>Llamar</button>`}</div>`).join('')}</div>`;
  $$('[data-tel]').forEach((b) => { b.onclick = () => llamar(Number(b.dataset.tel)); });
  $('#reintentar-disparo') && ($('#reintentar-disparo').onclick = reintentarDisparo);
  $('#historial').innerHTML = c.historial?.length
    ? `<ul>${c.historial.map((/** @type {any} */ h) => `<li><b>${fechaHora(h.originada_en)}</b> · ${esc(h.disp_tel_etiqueta || 'en curso')}
        ${h.encuestador ? ` · ${esc(h.encuestador)}` : ''}${h.nota ? `<br><span class="muted">${esc(h.nota)}</span>` : ''}</li>`).join('')}</ul>`
    : '<div class="muted small">Primer intento.</div>';
  pintarNotas();
}

/**
 * C31: el panel de notas. Mezcla las notas, los motivos de clasificación y la nota de la
 * supervisión, cada una con quién y cuándo. La última se ve sin abrir nada; las demás, al desplegar.
 */
function pintarNotas() {
  const caja = $('#notas');
  const c = S.caso;
  if (!caja || !c) return;
  const notas = c.notas || [];
  const item = (/** @type {any} */ n) => `<li class="nota-item"><span class="nota-tipo nt-${esc(n.tipo)}">${esc(TIPO_NOTA[n.tipo] || n.tipo)}</span>
      <span class="nota-texto">${esc(n.texto)}</span>
      <span class="small muted">${esc(n.autor || '')} · ${fechaHora(n.ocurrido_en)}${n.detalle ? ` · ${esc(n.detalle)}` : ''}</span></li>`;
  caja.classList.remove('hidden');
  caja.innerHTML = `<div class="card-header"><span class="card-header-title" id="notas-titulo">${esc(tituloNotas(notas))}</span></div>
    <div class="card-body">
      <p class="small muted" style="margin-top:0">${esc(NOTAS_AYUDA)}</p>
      ${notas.length ? `<ul class="notas-lista" id="notas-ultima">${item(notas[0])}</ul>
        ${notas.length > 1 ? `<details class="mt-sm"><summary class="small">Ver las otras ${notas.length - 1}</summary>
          <ul class="notas-lista">${notas.slice(1).map(item).join('')}</ul></details>` : ''}` : '<div class="muted small">Todavía no hay notas.</div>'}
      <div class="form-group mt"><label for="nota-texto">Agregar una nota</label>
        <textarea class="finput" id="nota-texto" maxlength="${NOTA_MAX}" rows="2" placeholder="Ej.: atiende la abuela, el titular vuelve después de las 19">${esc(S.notaBorrador || '')}</textarea>
        <div class="row between"><span class="field-hint" id="nota-cuenta"></span>
        <button class="btn btn-outline btn-sm" id="nota-guardar" disabled>Guardar nota</button></div></div>
    </div>`;
  const t = $('#nota-texto');
  const cuenta = () => {
    const k = contadorNota(t.value);
    $('#nota-cuenta').textContent = k.texto;
    $('#nota-guardar').disabled = !k.ok;
    S.notaBorrador = t.value;
  };
  t.oninput = cuenta;
  cuenta();
  $('#nota-guardar').onclick = guardarNota;
}

async function guardarNota() {
  if (sinCaso()) return;
  const caso = S.caso.id;
  const texto = $('#nota-texto').value;
  try {
    const r = await api('POST', `/api/estacion/casos/${caso}/notas`, { texto, llamada_id: S.llamada });
    if (S.caso?.id !== caso) return;
    S.caso.notas = r.notas;
    S.notaBorrador = '';
    pintarNotas();
    toast('Nota guardada.', 'ok');
  } catch (e) { alFallar(e); }
}

/** Antes de la entrevista: la presentación del cuestionario. La fila de acciones dice qué sigue. */
function pintarPrevia() {
  if (!S.caso) return pintarEspera();
  const devolver = S.sesion?.estudio?.permite_devolver !== false;
  $('#entrevista').innerHTML = `<div class="card-header"><span class="card-header-title">Caso ${esc(S.caso.identificador || S.caso.id)}</span>
      ${devolver ? '<button class="btn btn-outline btn-sm" id="saltar">Devolver a la cola</button>' : ''}</div>
    <div class="card-body"><div class="speech">${esc(S.motor.texto(S.cuestionario.definicion.presentacion?.texto, S.respuestas)) || 'Revisá la ficha y llamá.'}</div>
    ${S.cuestionario.definicion.presentacion?.ayuda ? `<div class="ayuda">${esc(S.motor.texto(S.cuestionario.definicion.presentacion.ayuda, S.respuestas))}</div>` : ''}
    <p class="muted small mt" id="previa-ayuda">Cuando atiendan, calificá la llamada y después la encuesta: con «Acepta» se abre el cuestionario.</p></div>`;
  // C26, R26.2: con el parámetro apagado el botón no se dibuja. Encendido, es la única salida sin llamada (C11).
  $('#saltar') && ($('#saltar').onclick = devolverALaCola);
  pintarAcciones();
}

async function devolverALaCola() {
  if (sinCaso()) return;
  const r = await modal({
    titulo: 'Devolver a la cola', ancho: 520,
    cuerpo: `<div class="form-group"><label class="check-inline"><input type="radio" name="por" value="nd" /> El teléfono no se puede discar</label>
        <div class="field-hint">Mal cargado o de otro país. El caso no vuelve a salir por unas horas y queda en la lista de la coordinación para que corrijan el número. No cuenta como intento.</div></div>
      <div class="form-group"><label class="check-inline"><input type="radio" name="por" value="otro" checked /> Otro motivo</label></div>
      <div class="form-group"><label>Contá brevemente por qué</label><textarea class="finput" id="sal-texto"></textarea></div>`,
    pie: '<button class="btn btn-orange" data-ok>Devolver</button>',
  }, (caja, cerrar) => {
    $('[data-ok]', caja).onclick = () => cerrar(cuerpoSalteo($('input[name="por"]:checked', caja).value === 'nd', $('#sal-texto', caja).value));
  });
  if (!r || sinCaso()) return;
  try {
    const res = await api('POST', `/api/estacion/casos/${S.caso.id}/saltar`, r);
    if (r.motivo === NO_DISCABLE) toast('Caso devuelto: queda para que la coordinación corrija el teléfono.', 'ok');
    if (res?.sesion_cerrada) { await sesionCerrada(res.sesion_cerrada); return; }
    await siguienteOEsperar();
  } catch (e) { alFallar(e); }
}

// ───────────────────────────── C27 a C29: la fila de acciones ─────────────────────────────

/** Lo que el servidor sabe del intento (sobre los eventos, ADR-003). */
async function refrescarIntento() {
  const caso = S.caso?.id;
  const llamada = S.llamada;
  if (!caso || !llamada || S.administrativa) { S.intento = null; pintarAcciones(); return; }
  try {
    const it = await api('GET', `/api/estacion/intento?caso=${caso}&llamada=${encodeURIComponent(llamada)}`);
    if (S.caso?.id !== caso || S.llamada !== llamada) return;
    S.intento = it;
    if (it.conectada) S.conectada = S.conectada || !it.terminada;
  } catch { /* el próximo */ }
  pintarAcciones();
  // Mientras suena, se vuelve a mirar: la sala avisa cuando conecta, pero si el aviso se pierde
  // la fila no puede quedar trabada en «Llamando».
  clearInterval(S.relojIntento);
  if (momento(S) === 'sonando' && !S.intento?.terminada) S.relojIntento = setInterval(() => { if (momento(S) === 'sonando') refrescarIntento(); else clearInterval(S.relojIntento); }, 3000);
}

function etiquetaFin() {
  if (S.fin == null) return '';
  return S.catalogo.encuesta.find((/** @type {any} */ d) => d.codigo === S.fin)?.etiqueta ?? String(S.fin);
}

/** R29.5 y R29.7: la fila y el indicador del paso. Lo habilitado sale de `acciones.js`. */
function pintarAcciones() {
  const caja = $('#acciones');
  if (!caja) return;
  if (!S.caso || S.administrativa) { caja.classList.add('hidden'); caja.innerHTML = ''; return; }
  const m = momento(S);
  const acciones = fila(m, S.intento, { finEtiqueta: etiquetaFin() });
  const i = MOMENTOS.findIndex((x) => x.id === m);
  caja.classList.remove('hidden');
  caja.innerHTML = `<div class="card-body">
    <ol class="pasos" id="pasos" aria-label="En qué paso está el intento">${MOMENTOS.map((x, j) => `<li class="${j < i ? 'hecho' : j === i ? 'actual' : ''}" ${j === i ? 'aria-current="step"' : ''}>${esc(x.texto)}</li>`).join('')}</ol>
    <p class="small muted paso-ayuda" id="paso-ayuda">${esc(MOMENTOS[i].ayuda)}</p>
    <div class="row fila-acciones" id="fila-acciones">${acciones.filter((a) => a.visible).map((a) => `<button class="btn ${a.id === 'terminar' ? 'btn-orange' : a.id === 'interrumpir' ? 'btn-outline btn-del' : 'btn-outline'}"
        data-accion="${a.id}" ${a.habilitada && !S.ocupado ? '' : 'disabled'} title="${esc(a.porque || `Atajo: Alt+${a.tecla.toUpperCase()}`)}">${esc(a.texto)} <span class="kbd">Alt+${a.tecla.toUpperCase()}</span></button>`).join('')}</div>
    ${acciones.some((a) => a.visible && !a.habilitada && a.porque) && m !== 'fin'
      ? `<div class="field-hint" id="fila-porque">${esc(acciones.find((a) => a.visible && !a.habilitada && a.porque)?.porque || '')}</div>` : ''}
  </div>`;
  $$('[data-accion]', caja).forEach((b) => { b.onclick = () => ejecutar(b.dataset.accion); });
}

// R28.4 y R29.6: atajos de teclado (Alt + letra) para la fila.
document.addEventListener('keydown', (ev) => {
  if (!S.caso || $('.modal-backdrop')) return;
  const id = atajo(ev, fila(momento(S), S.intento, { finEtiqueta: etiquetaFin() }));
  if (!id) return;
  ev.preventDefault();
  ejecutar(id);
});

/** @param {string} id */
async function ejecutar(id) {
  if (sinCaso() || S.ocupado) return;
  if (id === 'calificar_llamada') return calificarLlamada();
  if (id === 'calificar_encuesta') return calificarEncuesta();
  if (id === 'agendar') return agendar();
  if (id === 'interrumpir') return interrumpir();
  if (id === 'terminar') return confirmarFin();
}

/**
 * Manda una acción de la fila. Las que cierran el intento devuelven el caso (como `finalizar`) y
 * pasan por la misma salida; «Calificar llamada» con 4 y «Acepta» devuelven el intento y siguen.
 * @param {string} ruta @param {any} cuerpo
 */
async function accion(ruta, cuerpo) {
  if (sinCaso()) return null;
  S.ocupado = true;
  pintarAcciones();
  try {
    /** @type {any} */ const d = { caso_id: S.caso.id, llamada_id: S.llamada, ...cuerpo };
    // R29.4: «Pausa al terminar» sigue valiendo con todas las salidas.
    if (S.pausaAlTerminar) d.siguiente_estado = 'pausa';
    const r = await api('POST', ruta, d);
    if (r.intento) { S.intento = r.intento; return r; }
    S.pausaAlTerminar = false;
    await cerrado(r, d.siguiente_estado);
    return r;
  } catch (e) {
    alFallar(e);
    return null;
  } finally {
    S.ocupado = false;
    pintarAcciones();
  }
}

/**
 * El intento se cerró. La llamada se corta sola (R27.3, R28.3) y la pantalla vuelve a la espera
 * antes de pedir el siguiente caso (R24.3).
 * @param {any} res @param {string} [siguienteEstado]
 */
async function cerrado(res, siguienteEstado) {
  if (S.llamada) await api('POST', '/api/estacion/llamada/colgar', {}).catch(() => { /* ya colgada */ });
  toast('Intento clasificado.', 'ok');
  // C21, R21.5: agendó un caso que ya cae en una cuota completa. No se impide: se dice.
  if (res?.aviso) toast(res.aviso, 'err');
  // C19: el estudio se pausó o se cerró mientras estaba en llamada: recién ahora sale.
  if (res?.sesion_cerrada) { await sesionCerrada(res.sesion_cerrada); return; }
  S.estado = siguienteEstado || 'disponible';
  pintarEstado();
  await siguienteOEsperar();
}

/** R29.1: 4, 5, 9 u 8. Con 4 el intento sigue y se abre «Calificar encuesta». */
async function calificarLlamada() {
  const ops = CALIFICAR_LLAMADA.map((c) => S.catalogo.telefono.find((/** @type {any} */ d) => d.codigo === c)).filter(Boolean);
  const codigo = await modal({
    titulo: 'Calificar llamada', ancho: 520,
    cuerpo: `<p class="muted small mb">¿Qué pasó con la línea? Ocupado, no contesta y fuera de servicio los registra el sistema solo.</p>
      ${ops.map((/** @type {any} */ d) => `<button class="opcion-grande" data-codigo="${d.codigo}"><b>${esc(d.etiqueta)} <span class="kbd">${d.codigo}</span></b>
        <span>${d.codigo === 4 ? 'Atendió una persona: después calificás la encuesta.' : 'Cierra el intento.'}</span></button>`).join('')}`,
  }, (caja, cerrar) => {
    $$('[data-codigo]', caja).forEach((b) => { b.onclick = () => cerrar(Number(b.dataset.codigo)); });
    caja.onkeydown = (/** @type {KeyboardEvent} */ ev) => { const c = Number(ev.key); if (CALIFICAR_LLAMADA.includes(c)) { ev.preventDefault(); cerrar(c); } };
    caja.tabIndex = -1; caja.focus();
  });
  if (codigo == null) return;
  const r = await accion('/api/estacion/calificar-llamada', { codigo });
  if (r?.intento && momento(S) === 'contesta') await calificarEncuesta();
}

/** R29.2: Acepta abre el cuestionario; 22, 4 y 8 cierran el caso (con motivo si lo pide). */
async function calificarEncuesta() {
  const r = await modal({
    titulo: 'Calificar encuesta', ancho: 560,
    cuerpo: `${SALIDAS_ENCUESTA.map((s) => `<button class="opcion-grande" data-salida="${s.salida}"><b>${esc(s.texto)} <span class="kbd">${s.tecla.toUpperCase()}</span></b>
        <span>${esc(s.ayuda)}</span></button>`).join('')}
      <div class="form-group hidden mt" id="g-motivo"><label for="ce-motivo">Motivo</label><textarea class="finput" id="ce-motivo"></textarea>
        <div class="row mt-sm" style="justify-content:flex-end"><button class="btn btn-orange" id="ce-ok">Cerrar el caso</button></div></div>`,
  }, (caja, cerrar) => {
    let elegida = /** @type {any} */ (null);
    const elegir = (/** @type {any} */ s) => {
      if (s.salida === 'acepta' || !pideMotivo(S.catalogo.encuesta, s.codigo)) return cerrar({ salida: s.salida });
      elegida = s;
      $$('[data-salida]', caja).forEach((b) => b.classList.toggle('activa', b.dataset.salida === s.salida));
      $('#g-motivo', caja).classList.remove('hidden');
      $('#ce-motivo', caja).focus();
    };
    $$('[data-salida]', caja).forEach((b) => { b.onclick = () => elegir(SALIDAS_ENCUESTA.find((s) => s.salida === b.dataset.salida)); });
    $('#ce-ok', caja).onclick = () => {
      const motivo = $('#ce-motivo', caja).value.trim();
      if (!motivo) return toast('Esta disposición pide un motivo.', 'err');
      cerrar({ salida: elegida.salida, motivo });
    };
    caja.onkeydown = (/** @type {KeyboardEvent} */ ev) => {
      if (/** @type {any} */ (ev.target)?.tagName === 'TEXTAREA') return;
      const s = SALIDAS_ENCUESTA.find((x) => x.tecla === ev.key.toLowerCase());
      if (s) { ev.preventDefault(); elegir(s); }
    };
    caja.tabIndex = -1; caja.focus();
  });
  if (!r) return;
  const res = await accion('/api/estacion/calificar-encuesta', r);
  if (res?.intento && r.salida === 'acepta') iniciarEntrevista();
}

/** C27: disposición 7 con un motivo de la lista corta y observaciones libres. */
async function interrumpir() {
  const motivos = S.sesion?.motivos_interrupcion || [];
  const r = await modal({
    titulo: 'Interrumpir la entrevista', ancho: 540,
    cuerpo: `<p class="muted small mb">Queda como Interrumpida: las respuestas ya cargadas se guardan como parcial y la supervisión decide si se promueve.</p>
      <div class="form-group"><label>¿Por qué?</label>
        ${motivos.map((/** @type {any} */ m) => `<label class="check-inline" style="display:flex;gap:8px;margin-bottom:6px">
          <input type="radio" name="int-motivo" value="${esc(m.clave)}" /> ${esc(m.etiqueta)}</label>`).join('')}</div>
      <div class="form-group"><label for="int-obs">Observaciones <span class="muted small" id="int-obs-pide"></span></label>
        <textarea class="finput" id="int-obs" maxlength="${NOTA_MAX}"></textarea></div>
      <div class="field-hint" id="int-error"></div>`,
    pie: '<button class="btn btn-danger" data-ok>Interrumpir</button>',
  }, (caja, cerrar) => {
    const marcar = () => {
      const clave = $('input[name="int-motivo"]:checked', caja)?.value;
      const m = motivos.find((/** @type {any} */ x) => x.clave === clave);
      $('#int-obs-pide', caja).textContent = m?.exige_observaciones ? '(obligatorias con este motivo)' : '(opcional)';
    };
    $$('input[name="int-motivo"]', caja).forEach((/** @type {any} */ x) => { x.onchange = marcar; });
    marcar();
    $('[data-ok]', caja).onclick = () => {
      const c = cuerpoInterrupcion(motivos, $('input[name="int-motivo"]:checked', caja)?.value, $('#int-obs', caja).value);
      if (!c.ok) { $('#int-error', caja).textContent = c.error; return; }
      cerrar(c.cuerpo);
    };
  });
  if (r) await accion('/api/estacion/interrumpir', r);
}

/** C28: disposición 5 con el diálogo de agenda (C18 y C23) y, de C31, una nota opcional. */
async function agendar() {
  const ahora = new Date();
  const pad = (/** @type {number} */ n) => String(n).padStart(2, '0');
  const fechaLocal = `${ahora.getFullYear()}-${pad(ahora.getMonth() + 1)}-${pad(ahora.getDate())}`;
  const r = await modal({
    titulo: 'Agendar', ancho: 600,
    cuerpo: `<div class="form-row">
        <div class="form-group"><label>Día</label><input type="date" id="ag-dia" value="${fechaLocal}" /></div>
        <div class="form-group"><label>Desde / hasta</label><div class="row" style="flex-wrap:nowrap"><input type="time" id="ag-desde" value="18:00" /><input type="time" id="ag-hasta" value="19:00" /></div></div></div>
      <div class="form-group"><label>¿La hora es un compromiso o una preferencia?</label>
        ${CLASES_AGENDA.map((c) => `<label class="check-inline" style="display:flex;align-items:flex-start;gap:8px;margin-bottom:6px">
          <input type="radio" name="ag-clase" value="${c.clave}" /><span><b>${esc(c.titulo)}</b><br><span class="small muted">${esc(c.ayuda)}</span></span></label>`).join('')}
        <div class="field-hint" id="ag-clase-falta">Elegí una para poder agendar.</div></div>
      <label class="check-inline"><input type="checkbox" id="ag-mismo" checked /> Que la retome yo</label>
      <div class="form-group mt"><label for="ag-nota">Nota para quien llame (opcional)</label>
        <textarea class="finput" id="ag-nota" maxlength="${NOTA_MAX}" rows="2" placeholder="Ej.: pidió que pregunten por Marta"></textarea></div>`,
    pie: '<button class="btn btn-orange" data-ok disabled>Agendar</button>',
  }, (caja, cerrar) => {
    const actualizar = () => {
      // R23.2: no se confirma hasta elegir la clase (no hay ninguna por defecto).
      const falta = !agendaCompleta($('input[name="ag-clase"]:checked', caja)?.value);
      $('#ag-clase-falta', caja).classList.toggle('hidden', !falta);
      $('[data-ok]', caja).disabled = falta;
    };
    // R23.6: al elegir la clase se sugiere el largo de la ventana (se puede cambiar).
    $$('input[name="ag-clase"]', caja).forEach((/** @type {any} */ x) => {
      x.onchange = () => { $('#ag-hasta', caja).value = hastaSugerido(x.value, $('#ag-desde', caja).value); actualizar(); };
    });
    actualizar();
    $('[data-ok]', caja).onclick = () => {
      const dia = $('#ag-dia', caja).value;
      const nota = $('#ag-nota', caja).value.trim();
      cerrar({
        agenda: { desde: new Date(`${dia}T${$('#ag-desde', caja).value}`).toISOString(), hasta: new Date(`${dia}T${$('#ag-hasta', caja).value}`).toISOString(),
                  preservar_encuestador: $('#ag-mismo', caja).checked, clase: $('input[name="ag-clase"]:checked', caja)?.value },
        ...(nota ? { nota } : {}),
      });
    };
  });
  if (r) await accion('/api/estacion/agendar', r);
}

/**
 * R25.4: «Reintentar» cuando la llamada no salió sola (sin audio). Si sale, el puesto sigue como
 * con cualquier llamada.
 */
async function reintentarDisparo() {
  if (sinCaso()) return;
  try {
    const r = await api('POST', `/api/estacion/casos/${S.caso.id}/disparar`, {});
    S.caso.disparo = { ok: true, ...r };
    S.llamada = r.llamada_id; S.numero = r.numero; S.llamadaDesde = Date.now(); S.conectada = false;
    S.estado = 'preview';
    avisarDisparo();
    pintarEstado(); pintarFicha(); pintarLlamada();
    await refrescarIntento();
  } catch (e) { alFallar(e); }
}

// ───────────────────────────── llamada ─────────────────────────────

/** @param {boolean} [terminada] */
function pintarLlamada(terminada = false) {
  const cb = $('#callbar');
  if (!cb) return;
  const en = !!S.llamada && !terminada;
  cb.innerHTML = `<div class="cb-estado" id="cb-estado">${en ? (S.conectada ? 'Conectada' : 'Llamando…') : terminada ? 'Llamada terminada' : 'Sin llamada'}</div>
    ${en && S.avisoDisparo ? `<div class="cb-aviso" id="cb-aviso-disparo">${esc(S.avisoDisparo)}</div>` : ''}
    <div class="cb-numero">${esc(S.numero || (S.caso ? (S.caso.telefonos?.[0]?.numero ?? '') : '—'))}</div>
    <div class="cb-timer" id="cb-timer">${en ? duracion((Date.now() - S.llamadaDesde) / 1000) : '00:00'}</div>
    <div class="cb-acciones">
      <button class="btn btn-danger btn-sm" id="cb-colgar" ${en ? '' : 'disabled'}>Colgar</button>
      <button class="btn btn-outline btn-sm" id="cb-mudo" ${en ? '' : 'disabled'}>${S.mudo ? 'Activar micrófono' : 'Mudo'}</button>
      <button class="btn btn-outline btn-sm" id="cb-pausa">${S.estado === 'pausa' ? 'Disponible' : S.pausaAlTerminar ? 'Pausa al terminar ✓' : 'Pausa al terminar'}</button>
    </div>`;
  // R25.5: Colgar funciona desde el primer segundo, también con la llamada que salió sola.
  $('#cb-colgar').onclick = () => api('POST', '/api/estacion/llamada/colgar', {}).catch((e) => toast(e.message, 'err'));
  $('#cb-mudo').onclick = async () => {
    S.mudo = !S.mudo;
    await api('POST', '/api/estacion/llamada/mudo', { activar: S.mudo }).catch((e) => toast(e.message, 'err'));
    pintarLlamada();
  };
  $('#cb-pausa').onclick = () => {
    if (S.estado === 'pausa') return cambiarEstado('disponible');
    S.pausaAlTerminar = !S.pausaAlTerminar;
    toast(S.pausaAlTerminar ? 'Quedás en pausa al cerrar este caso.' : 'Seguís disponible al terminar.');
    pintarLlamada(terminada);
  };
  clearInterval(S.reloj);
  if (en) S.reloj = setInterval(() => { const t = $('#cb-timer'); if (t) t.textContent = duracion((Date.now() - S.llamadaDesde) / 1000); }, 500);
}

/** @param {number} telefonoId */
async function llamar(telefonoId) {
  if (sinCaso()) return;
  try {
    const r = await api('POST', '/api/estacion/llamar', { caso_id: S.caso.id, telefono_id: telefonoId });
    S.llamada = r.llamada_id; S.numero = r.numero; S.llamadaDesde = Date.now(); S.conectada = false;
    S.estado = 'preview';
    pintarEstado(); pintarLlamada(); pintarFicha();
    await refrescarIntento();
  } catch (e) { alFallar(e); }
}

/** @param {string} d */
function dtmf(d) { api('POST', '/api/estacion/llamada/dtmf', { digitos: d }).catch(() => { /* sin llamada */ }); }

/**
 * Discado manual. ADR-008: antes de discar, un número desconocido se clasifica
 * con el diálogo de tres opciones, que no se puede saltear.
 * @param {string} numero @param {boolean} [administrativa]
 */
async function marcarManual(numero, administrativa = false) {
  numero = (numero || '').trim();
  // Qué se puede discar lo decide la base (C17: también cortos como el 1930); acá solo que haya algo.
  if (!/\d/.test(numero)) return toast('Marcá un número.', 'err');
  try {
    if (administrativa) return await llamarAdministrativa(numero);
    const c = await api('POST', '/api/estacion/numero/clasificar', { numero, caso_actual: S.caso?.id ?? null });
    // C17, R17.4: la base ya registró el intento, con quién.
    if (c.situacion === 'prohibido') return toast('Este número no se puede discar.', 'err');
    if (c.situacion === 'no_discable') return toast(`Ese número no se puede discar: ${c.numero_normalizado || 'sin dígitos'} no es fijo, celular, 0800, 0900 ni un número corto de 3 o 4 dígitos.`, 'err');
    if (c.situacion === 'lista_negra') return toast('Ese número pidió no ser llamado nunca más.', 'err');
    if (c.situacion === 'en_caso_actual') {
      const t = S.caso.telefonos.find((/** @type {any} */ x) => x.numero.replace(/\D/g, '').endsWith(numero.replace(/\D/g, '').replace(/^0+/, '')));
      return llamar(t ? t.id : S.caso.telefonos[0].id);
    }
    if (c.situacion === 'en_otro_caso') {
      return modal({ titulo: 'Ese número ya está en la muestra', cuerpo: `<p>Pertenece al caso <b>${esc(c.caso_id)}</b> de este estudio. No se crea un caso duplicado: si corresponde, pedí ese caso a la coordinación.</p>`,
        pie: '<button class="btn btn-dark" data-ok>Entendido</button>' }, (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar(null); });
    }
    const opcion = await dialogoTresOpciones(numero, c);
    if (!opcion) return;
    if (opcion.opcion === 'administrativa') return await llamarAdministrativa(numero);
    const r = await api('POST', '/api/estacion/numero/resolver', { ...opcion, numero });
    if (opcion.opcion !== 'mismo_caso') {
      const ficha = await api('GET', '/api/estacion/caso');
      await mostrarCaso(ficha.caso);
    } else {
      S.caso.telefonos.push({ id: r.telefono_id, numero, bloqueado: false });
    }
    await llamar(r.telefono_id);
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

/** @param {string} numero */
async function llamarAdministrativa(numero) {
  const r = await api('POST', '/api/estacion/llamar', { administrativa: true, numero });
  S.llamada = r.llamada_id; S.numero = numero; S.llamadaDesde = Date.now(); S.administrativa = true;
  pintarLlamada();
  toast('Llamada administrativa: no cuenta como intento ni lleva disposición.');
}

/** @param {string} numero @param {any} c */
function dialogoTresOpciones(numero, c) {
  const origen = S.caso?.id ?? S.ultimoCaso;
  return modal({
    titulo: `¿Quién es ${numero}?`, sinCerrar: false, ancho: 560,
    cuerpo: `<p class="muted small mb">El número no está en la muestra. Elegí antes de llamar: es el único momento en que sabés la respuesta.</p>
      <button class="opcion-grande" data-o="mismo_caso" ${c.puede_mismo_caso ? '' : 'disabled'}><b>Otro teléfono del mismo caso</b>
        <span>${c.puede_mismo_caso ? 'Ej.: «el titular no está, llamalo al celular». Se agrega al caso actual.' : 'Necesitás un caso abierto en pantalla.'}</span></button>
      <button class="opcion-grande" data-o="derivado" ${c.puede_derivado && origen ? '' : 'disabled'}><b>Persona nueva derivada</b>
        <span>${c.puede_derivado ? (origen ? 'Ej.: «hablá con mi colega». Crea un caso fuera de marco, atribuido a vos.' : 'Necesitás haber trabajado un caso que la derive.') : esc(c.motivo_derivado)}</span></button>
      <button class="opcion-grande" data-o="administrativa"><b>Llamada administrativa</b>
        <span>Coordinación, verificación o supervisión. No es un intento de encuesta.</span></button>
      <div id="extra-derivado" class="hidden mt"><div class="form-group"><label>Motivo de la derivación</label>
        <input type="text" id="motivo-der" placeholder="Ej.: es la gerenta de compras" /></div>
        <button class="btn btn-orange btn-full" id="confirmar-der">Crear caso y llamar</button></div>`,
  }, (caja, cerrar) => {
    $$('[data-o]', caja).forEach((b) => {
      b.onclick = () => {
        if (b.dataset.o === 'derivado') { $('#extra-derivado', caja).classList.remove('hidden'); $('#motivo-der', caja).focus(); return; }
        cerrar({ opcion: b.dataset.o });
      };
    });
    $('#confirmar-der', caja).onclick = () => {
      const motivo = $('#motivo-der', caja).value.trim();
      if (!motivo) return toast('Contá brevemente por qué se deriva.', 'err');
      cerrar({ opcion: 'derivado', caso_origen: origen, motivo });
    };
  });
}

// ───────────────────────────── entrevista ─────────────────────────────

/**
 * Abre el cuestionario. Desde C29 el evento `encuesta_iniciada` lo escribe «Calificar encuesta →
 * Acepta»: acá solo se pinta.
 */
function iniciarEntrevista() {
  if (sinCaso()) return;
  const primera = S.motor.primera(S.respuestas);
  S.historial = [];
  pintarAcciones();
  if (primera.fin != null) return terminarEntrevista(primera.fin);
  mostrarPantalla(primera.pantalla);
}

/** @param {string} pid */
function mostrarPantalla(pid) {
  if (sinCaso()) return;
  S.pantalla = pid;
  S.pantallaDesde = Date.now();
  const m = S.motor;
  const p = m.pantallas[pid];
  const preguntas = m.preguntas(pid, S.respuestas);
  const idx = m.secuencia.indexOf(pid);
  $('#entrevista').innerHTML = `<div class="card-header"><span class="card-header-title">${esc(S.cuestionario.definicion.nombre)}</span>
      <span class="small muted">${idx + 1} / ${m.secuencia.length}</span></div>
    <div class="progreso"><div style="width:${Math.round(((idx + 1) / m.secuencia.length) * 100)}%"></div></div>
    <div class="card-body">
      ${p.texto ? `<div class="speech">${esc(m.texto(p.texto, S.respuestas))}</div>` : ''}
      ${p.ayuda ? `<div class="ayuda">${esc(m.texto(p.ayuda, S.respuestas))}</div>` : ''}
      <div id="preguntas">${preguntas.map((/** @type {any} */ q) => pregunta(q)).join('')}</div>
      <div id="err-pantalla"></div>
      <div class="row between mt">
        <button class="btn btn-outline" id="atras" ${S.historial.length ? '' : 'disabled'}>Atrás</button>
        <button class="btn btn-orange" id="siguiente">Siguiente</button>
      </div></div>`;
  // R24.2: con el caso ya cerrado, Atrás y Siguiente lo dicen y repintan.
  $('#atras').onclick = () => { if (sinCaso()) return; const prev = S.historial.pop(); if (prev) mostrarPantalla(prev); };
  $('#siguiente').onclick = () => avanzar().catch(alFallar);
  enlazarPreguntas();
  const primero = $('#preguntas input, #preguntas select, #preguntas textarea');
  primero?.focus();
}

/** Visibilidad en vivo: una respuesta puede mostrar u ocultar preguntas de la misma pantalla. */
function enlazarPreguntas() {
  $$('input[data-otro]').forEach((i) => { i.oninput = () => { S.respuestas[i.dataset.otro] = i.value; }; });
  $('#preguntas').onchange = (/** @type {Event} */ e) => {
    const ids = () => S.motor.preguntas(S.pantalla, S.respuestas).map((/** @type {any} */ q) => q.id).join();
    const antes = ids();
    leerPantalla();
    if (antes === ids()) return;
    const foco = /** @type {any} */ (e.target)?.name;
    $('#preguntas').innerHTML = S.motor.preguntas(S.pantalla, S.respuestas).map((/** @type {any} */ q) => pregunta(q)).join('');
    enlazarPreguntas();
    if (foco) $(`[name="${CSS.escape(foco)}"]`)?.focus();
  };
}

/** @param {any} q */
function pregunta(q) {
  const m = S.motor;
  const r = S.respuestas;
  const v = r[q.id];
  const cab = `<div class="q-id">${esc(q.id)}</div><div class="q-texto">${esc(m.texto(q.texto, r))}</div>${q.ayuda ? `<div class="ayuda">${esc(m.texto(q.ayuda, r))}</div>` : ''}`;
  let cuerpo = '';
  if (q.tipo === 'simple' || q.tipo === 'multiple') {
    const tipo = q.tipo === 'simple' ? 'radio' : 'checkbox';
    const sel = Array.isArray(v) ? v.map(String) : v != null ? [String(v)] : [];
    cuerpo = `<div class="opciones">${m.opciones(q, r).map((/** @type {any} */ o) => `<label class="opcion">
        <input type="${tipo}" name="${esc(q.id)}" value="${esc(o.codigo)}" ${sel.includes(o.codigo) ? 'checked' : ''} />
        ${esc(o.texto)}<span class="cod">${esc(o.codigo)}</span></label>
        ${o.otro ? `<input type="text" class="mt" data-otro="${esc(q.id)}.otro" placeholder="Especificar" value="${esc(r[q.id + '.otro'] ?? '')}" />` : ''}`).join('')}</div>`;
  } else if (q.tipo === 'grilla') {
    const ops = m.opciones(q, r);
    cuerpo = `<div class="grilla table-wrap"><table><thead><tr><th></th>${ops.map((/** @type {any} */ o) => `<th>${esc(o.texto)}</th>`).join('')}</tr></thead><tbody>
      ${m.filas(q, r).map((/** @type {any} */ f) => `<tr><td>${esc(f.texto)}</td>${ops.map((/** @type {any} */ o) => `<td><input type="radio" name="${esc(q.id)}.${esc(f.codigo)}" value="${esc(o.codigo)}"
        ${String(r[`${q.id}.${f.codigo}`] ?? '') === o.codigo ? 'checked' : ''} style="accent-color:var(--orange)" /></td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  } else if (q.tipo === 'formula') {
    return '';
  } else {
    const tipo = q.tipo === 'fecha' ? 'date' : q.tipo === 'hora' ? 'time' : q.tipo === 'numero' || q.tipo === 'codigo' ? 'text' : 'text';
    const modo = q.tipo === 'numero' || q.tipo === 'codigo' ? 'inputmode="decimal"' : '';
    cuerpo = q.tipo === 'texto' && (q.largo_maximo ?? 0) > 120
      ? `<textarea class="finput" name="${esc(q.id)}" maxlength="${q.largo_maximo}">${esc(v ?? '')}</textarea>`
      : `<input type="${tipo}" ${modo} name="${esc(q.id)}" value="${esc(v ?? '')}" />`;
  }
  return `<div class="pregunta" data-q="${esc(q.id)}">${cab}${cuerpo}<div class="q-error" data-err="${esc(q.id)}"></div></div>`;
}

function leerPantalla() {
  const m = S.motor;
  for (const q of m.preguntas(S.pantalla, S.respuestas)) {
    if (q.tipo === 'simple') {
      const x = $(`input[name="${CSS.escape(q.id)}"]:checked`);
      S.respuestas[q.id] = x ? x.value : null;
    } else if (q.tipo === 'multiple') {
      S.respuestas[q.id] = $$(`input[name="${CSS.escape(q.id)}"]:checked`).map((x) => x.value);
    } else if (q.tipo === 'grilla') {
      for (const f of m.filas(q, S.respuestas)) {
        const x = $(`input[name="${CSS.escape(q.id + '.' + f.codigo)}"]:checked`);
        S.respuestas[`${q.id}.${f.codigo}`] = x ? x.value : null;
      }
    } else if (q.tipo !== 'formula') {
      const x = $(`[name="${CSS.escape(q.id)}"]`);
      const val = x ? x.value.trim() : '';
      S.respuestas[q.id] = val === '' ? null : val;
    }
  }
  S.respuestas = m.calcularFormulas(S.pantalla, S.respuestas);
}

async function avanzar() {
  if (sinCaso()) return;
  leerPantalla();
  const errores = S.motor.validarPantalla(S.pantalla, S.respuestas);
  $$('[data-err]').forEach((e) => { e.textContent = ''; });
  $('#err-pantalla').innerHTML = '';
  if (Object.keys(errores).length) {
    for (const [k, msg] of Object.entries(errores)) {
      if (k === '*') $('#err-pantalla').innerHTML = `<div class="alert alert-error mt">${esc(msg)}</div>`;
      else { const e = $(`[data-err="${CSS.escape(k)}"]`); if (e) e.textContent = msg; }
    }
    return;
  }
  const visibles = Object.fromEntries(Object.entries(S.respuestas).filter(([, v]) => v !== undefined));
  const caso = S.caso.id;
  try {
    await api('POST', `/api/estacion/casos/${caso}/respuestas`, {
      respuestas: visibles, llamada_id: S.llamada,
      pantalla: { id: S.pantalla, segundos: Math.round((Date.now() - S.pantallaDesde) / 1000) } });
    // Cuotas en vivo: se reevalúan en cada pantalla, no una sola vez al cargar el caso.
    const llenas = await api('POST', `/api/estacion/casos/${caso}/cuotas`, { respuestas: visibles });
    if (S.caso?.id !== caso) return sinCaso();
    if (llenas.length) return fueraDeCuota(llenas);
  } catch (e) { return alFallar(e); }
  const sig = S.motor.siguiente(S.pantalla, S.respuestas);
  if (sig.fin != null) return terminarEntrevista(sig.fin);
  S.historial.push(S.pantalla);
  mostrarPantalla(sig.pantalla);
}

/** Una cuota del caso se llenó en el medio: se cierra como Fuera de cuota (lo vuelve a mirar el servidor). @param {any[]} llenas */
async function fueraDeCuota(llenas) {
  await modal({ titulo: 'Fuera de cuota', cuerpo: `<p>La cuota <b>${esc(llenas.map((q) => q.nombre).join(', '))}</b> ya está completa.
      Agradecé y cerrá la entrevista: queda clasificada como <b>Fuera de Cuota</b>.</p>`,
    pie: '<button class="btn btn-orange" data-ok>Cerrar entrevista</button>', sinCerrar: true },
  (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar(true); });
  await accion('/api/estacion/terminar', { fuera_de_cuota: true });
}

/**
 * R29.3: el cuestionario terminó con `codigo` (Completa, Filtrada, No cumple condición…). La fila
 * muestra «Terminar como …»; se puede volver a la última pantalla antes de confirmar.
 * @param {number} codigo
 */
function terminarEntrevista(codigo) {
  if (sinCaso()) return;
  S.fin = codigo;
  const etiqueta = etiquetaFin();
  $('#entrevista').innerHTML = `<div class="vacio-grande" id="fin-cuestionario"><div class="accent-bar"></div><h3>Fin del cuestionario</h3>
    <p>La entrevista termina como <b>${esc(etiqueta)}</b>. Despedite y confirmá.</p>
    <div class="row" style="justify-content:center">
      <button class="btn btn-orange" id="confirmar">Terminar como ${esc(etiqueta)}</button>
      <button class="btn btn-outline" id="volver">Volver a la última pantalla</button></div></div>`;
  $('#confirmar').onclick = () => confirmarFin();
  $('#volver').onclick = () => { if (sinCaso()) return; S.fin = null; pintarAcciones(); mostrarPantalla(S.pantalla || S.motor.primera(S.respuestas).pantalla); };
  pintarAcciones();
}

/** R29.3: una disposición de comportamiento 21 pide motivo en un diálogo, no con `prompt()`. */
async function confirmarFin() {
  if (sinCaso() || S.fin == null) return;
  const codigo = S.fin;
  const etiqueta = etiquetaFin();
  /** @type {any} */ let cuerpo = { codigo };
  if (pideMotivo(S.catalogo.encuesta, codigo)) {
    const motivo = await modal({
      titulo: `Terminar como ${etiqueta}`, ancho: 520,
      cuerpo: `<div class="form-group"><label for="fin-motivo">«${esc(etiqueta)}» pide un motivo</label><textarea class="finput" id="fin-motivo"></textarea></div>`,
      pie: '<button class="btn btn-orange" data-ok>Terminar</button>',
    }, (caja, cerrar) => {
      $('#fin-motivo', caja).focus();
      $('[data-ok]', caja).onclick = () => {
        const m = $('#fin-motivo', caja).value.trim();
        if (!m) return toast('Escribí el motivo.', 'err');
        cerrar(m);
      };
    });
    if (!motivo) return;
    cuerpo = { codigo, motivo };
  }
  await accion('/api/estacion/terminar', cuerpo);
}
