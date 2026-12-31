// @ts-check
/**
 * Editor gráfico de cuestionarios (ADR-006). Produce y consume el mismo JSON que ejecuta el puesto:
 * no hay un formato intermedio. La vista previa corre el motor real (motor.js) con las mismas
 * piezas que el puesto (preguntas.js), así que lo que se ve acá es lo que ve el encuestador.
 *
 * Lo que decide (cómo un formulario vuelve al objeto, renombrar, duplicar, mover, deshacer, pegar
 * opciones, comparar) vive sin DOM en editor_modelo.js y se prueba en tests/js/editor_modelo.test.mjs.
 * La regla de C34: el formulario parte del objeto que ya existe y solo pisa lo que cambió.
 *
 * C79: no hay «Aplicar» en el formulario del elemento: cada cambio entra al borrador al editarse
 * (enVivo) y queda también en el navegador, por persona y estudio, hasta que Guardar lo manda al
 * servidor. C71: la estructura vive en la barra lateral. C70: el estudio se busca. C72: se ve quién
 * más tiene abierto el cuestionario.
 *
 * C97: Guardar está activo solo si lo que está en pantalla difiere de lo que tiene el servidor. No se marca
 * «sucio» a mano: `S.sucio` es un getter que compara (guardar.js), y la base se fija solo al cargar y al
 * guardar con éxito.
 */
import { $, $$, api, barraLateral, crearFiltro, encabezado, esc, exigir, fechaHora, hora, modal as modalBase, salir, toast } from './comun.js';
import { resaltar } from './filtro.js';
import { Motor } from './motor.js';
import { apagarAvances, debeAvanzar, vigilarFlechas } from './avance.js';
import { marcar } from './formato.js';
import { buscarPropiedades, buscarVariables, insertar, refGuia, refVariable, variablesDelCuestionario } from './referencias.js';
import { montarArmador } from './armador.js';
import { aArbol, desdeArbol, lectorCondiciones, operandos } from './condiciones.js';
import { opcionesEstaticas, preguntasEnOrden } from './estructura.js';
import {
  CAMPOS_ENUNCIADO, CON_FILAS, CON_OPCIONES, Historial, TIPOS_COLUMNA, anterioresReferenciables, aplicarCampos, campoAvance, camposDe, condicionAplicada, crudosDe, duplicar, idNuevo, idsUsados,
  importarOpciones, mover, moverEn, origenes, quienCita, referenciasAdelante, renombrar, ubicarPantalla, ubicarPregunta,
  ocultasNuevas, ocultasReferenciadas, textoOcultas, anuncioInsertarOpciones, claveBorradorLocal, etiquetaEstudio, insertarOpciones, recuperacionLocal, textoPresencia, actualDe, cabeceraComentario,
} from './editor_modelo.js';
import { htmlPregunta, htmlResultados, leerPregunta, limpiarCascadas, paraGuardar, precargar, rico, rotuloVuelta, conTotales, pintarTotales,
  alAlmacen, fueraDelCamino, nuevasFuera, previasDe, queCuenta } from './preguntas.js';
import { textoFueraDeRecorrido } from './estacion-reglas.js';
import * as H from './editor_herramientas.js';
import { clavesGuia, guiaElegida, htmlSelectorGuia, mismoCuadro } from './guia-simulada.js';
import { finPrecargado, fueraDeLista, leerFin, opcionesFin, textoFin } from './disposiciones-fin.js';
import { SIN_CAMBIOS, estadoBoton, guardarFoto, hayCambios, normalizado } from './guardar.js';
import { quitarPideReemplazo, textoUsadoEn, unirFinales } from './cuestionarios-reglas.js';
import { buscarEstudio, cambiarCuestionario, confirmarCambio, confirmarPublicar } from './elegir-cuestionario.js';

/** @typedef {import('./editor_modelo.js').Campo} Campo */
/** @typedef {{tipo: 'cuestionario'} | {tipo: 'bloque', bloque: string} | {tipo: 'pantalla', pantalla: string} | {tipo: 'pregunta', pregunta: string}} Seleccion */

/** @type {any} */
const S = {
  /** C106: el cuestionario abierto ({id, nombre, versiones, usado_en}), o null si el estudio todavía no tiene */ base: null,
  yo: null, estudio: null, /** C70: código, nombre y cliente del estudio abierto */ estudioInfo: null, def: null, /** @type {Seleccion|null} */ sel: null, versiones: [], catalogo: [],
  /** el borrador que se está editando, o null si todavía no hay (se partió de una publicada) */ cuestionarioId: null,
  /** C46: la revisión cargada; 0 si se partió de una versión publicada o de nada */ revision: 0,
  hist: new Historial(), comentarios: [], publicadas: new Map(),
  /** C97 (R97.1): hay cambios sin guardar. De solo lectura: sale de comparar, nunca se escribe. */
  get sucio() { return hayCambiosAhora(); },
  /** C97: la definición que tiene el servidor, normalizada; se fija al cargar y al guardar con éxito */ defGuardada: '',
  /** C97: hay un guardado en vuelo (el botón queda apagado con «Guardando…») */ guardando: false,
  /** C68: las disposiciones con que puede terminar una regla, de la versión del diccionario del estudio */ finales: [],
  previa: { r: {}, pantalla: null, pila: [], fin: null, semilla: 1, avisos: new Set(), /** @type {Record<string, string>} */ guia: {} },
  /** @type {Record<string, any>} los armadores del formulario abierto (C14) */ arm: {},
  /** el último campo de texto enfocado, para B/I/U y las referencias de C13 */ foco: null,
  /** C79: desde cuándo hay cambios sin guardar en el servidor */ sucioDesde: null,
  /** C79: el cambio del formulario que espera su turno (se escribe con una pausa) @type {(() => void)|null} */ pendiente: null,
  /** C72 */ relojPresencia: 0,
  /** C88 (R88.1): el último cuadro de la guía simulada, que se guarda con el borrador @type {import('./guia-simulada.js').CuadroGuardado|null} */ cuadroGuia: null,
  /** C88: el cuadro que tiene el servidor, para saber si el de pantalla ya está guardado */ cuadroGuardado: null,
  /** C98: las cuotas del estudio con las preguntas que leen (una pregunta que usa una cuota no se oculta) @type {{nombre: string, activa: boolean, variables: string[]}[]} */ cuotasVars: [],
};

/**
 * Los diálogos del formulario (condición, columna, pegar opciones) cambian el elemento después de
 * cerrarse: al cerrar cualquiera se avisa, y el formulario abierto vuelca lo que tenga (C79).
 * @type {typeof modalBase}
 */
const modal = (o, alAbrir) => modalBase(o, alAbrir).finally(() => { setTimeout(() => document.dispatchEvent(new Event('ed-dialogo')), 0); });

S.yo = await exigir(['administrador', 'investigador']);
// C13: las propiedades activas del catálogo, para «Insertar propiedad de guía» y la vista previa.
S.catalogo = await api('GET', '/api/propiedades?activas=1');
pintarMarco();
// R97.5: el aviso al salir no depende del botón: vuelca lo escrito y compara.
addEventListener('beforeunload', (e) => { volcar(); if (hayCambiosAhora()) { e.preventDefault(); e.returnValue = ''; } });
// C72: al irse, deja de figurar para los demás enseguida (si no llega, vence solo a los 45 segundos).
addEventListener('pagehide', () => { volcar(); dejarPresencia(presente()); });
addEventListener('pageshow', (e) => { if (e.persisted && (S.estudio || S.base)) empezarPresencia(); });

function nuevoCuestionario() {
  return { formato: 1, id: 'cuestionario', nombre: 'Nuevo cuestionario', presentacion: { texto: 'Buenas tardes, le llamo de Equipos Consultores…' },
    bloques: [{ id: 'B1', pantallas: [{ id: 'S1', preguntas: [{ id: 'P1', tipo: 'simple', texto: 'Pregunta', opciones: [{ codigo: '1', texto: 'Sí' }, { codigo: '2', texto: 'No' }] }] }] }] };
}

// ───────────────────────────── documento e historial (C35, R35.3) ─────────────────────────────

/**
 * Todo cambio del documento pasa por acá: queda en el historial para deshacerlo.
 * @param {any} def @param {Seleccion|null} [sel]
 */
function cambiar(def, sel) {
  def = sinAvancesInvalidos(def);
  if (normalizado(def) === normalizado(S.def)) { if (sel !== undefined) S.sel = sel; pintarEditor(); return; }
  S.hist.registrar(S.def);
  S.def = def;
  alCambiar();
  if (sel !== undefined) S.sel = sel;
  if (!existe(S.sel)) S.sel = { tipo: 'cuestionario' };
  pintarEditor();
  validarLocal();
}

/**
 * C79, R79.1: lo que se edita en el formulario entra al borrador en el momento, sin volver a pintar
 * el formulario (no se pierde el foco ni lo que se está escribiendo). Se repintan la estructura y la
 * vista previa.
 * @param {any} def
 */
function cambiarEnVivo(def) {
  def = sinAvancesInvalidos(def);
  sincronizarAvance(def);
  if (normalizado(def) === normalizado(S.def)) return;
  S.hist.registrar(S.def);
  S.def = def;
  alCambiar();
  pintarArbol();
  pintarPrevia();
  botones();
  validarLocal();
}

/**
 * C95 (R95.2, párrafo 2): una pantalla que dejó de calificar (otra pregunta, otro tipo, una regla que
 * termina) pierde el avance automático en el mismo cambio, con un aviso. Deshacer vuelve al estado anterior.
 * @param {any} def
 */
function sinAvancesInvalidos(def) {
  const r = apagarAvances(def);
  for (const a of r.avisos) toast(a, 'err');
  return r.def;
}

/**
 * C95: el formulario de la pantalla no se repinta en vivo (C79): si lo que se editó cambió si califica (una
 * regla que termina, por ejemplo), la casilla se pone al día acá, apagada y con el motivo.
 * @param {any} def
 */
function sincronizarAvance(def) {
  if (S.sel?.tipo !== 'pantalla') return;
  const e = /** @type {HTMLInputElement|null} */ (document.querySelector('#props [data-k="avance_automatico"]'));
  const p = ubicarPantalla(def, S.sel.pantalla ?? '')?.p;
  if (!e || !p) return;
  const campo = campoAvance(p);
  e.disabled = !!campo.deshabilitado;
  if (campo.deshabilitado) e.checked = false;
  const pista = document.querySelector('#props [data-pista="avance_automatico"]');
  if (pista) pista.textContent = campo.deshabilitado ?? campo.ayuda ?? '';
}

/** @type {{def: any, cuadro: any, base: string, conBorrador: boolean, cuadroBase: any, valor: boolean}|null} */
let cacheCambios = null;

/**
 * C97 (R97.1, R97.2): lo de pantalla difiere de lo guardado, comparando normalizado. El cuadro de C88 cuenta
 * solo si hay borrador (DI-208). Caché de una entrada por referencia: vale porque nada muta `S.def` ni
 * `S.cuadroGuia` en el lugar (toda edición pasa por `structuredClone` y `cambiar`/`cambiarEnVivo`).
 * @returns {boolean}
 */
function hayCambiosAhora() {
  if (!S.def) return false;
  const conBorrador = !!S.cuestionarioId;
  const k = cacheCambios;
  if (k && k.def === S.def && k.cuadro === S.cuadroGuia && k.base === S.defGuardada && k.conBorrador === conBorrador
    && (!conBorrador || k.cuadroBase === S.cuadroGuardado)) return k.valor;
  const valor = hayCambios({ def: S.def, cuadro: S.cuadroGuia, conBorrador }, { def: S.defGuardada, cuadro: S.cuadroGuardado });
  cacheCambios = { def: S.def, cuadro: S.cuadroGuia, base: S.defGuardada, conBorrador, cuadroBase: S.cuadroGuardado, valor };
  return valor;
}

/**
 * C79 (R79.3, R79.4) y C97: después de cualquier cambio, se calcula. Si difiere de lo guardado, queda en el
 * navegador con desde cuándo; si volvió a ser igual (R97.3), se borra la copia y se apaga todo.
 */
function alCambiar() {
  const p = hayCambiosAhora();
  S.sucioDesde = p ? (S.sucioDesde || new Date().toISOString()) : null;
  if (p) guardarLocal(); else borrarLocal();
  pintarGuardar();
}

/** Lo que el formulario tenga a medio escribir entra ya (antes de cambiar de elemento, guardar o irse). */
function volcar() {
  const f = S.pendiente;
  S.pendiente = null;
  if (f) f();
}

/** @param {Seleccion|null} s */
function existe(s) {
  if (!s || !S.def) return false;
  if (s.tipo === 'cuestionario') return true;
  if (s.tipo === 'bloque') return S.def.bloques.some((/** @type {any} */ b) => b.id === s.bloque);
  if (s.tipo === 'pantalla') return !!ubicarPantalla(S.def, s.pantalla);
  return !!ubicarPregunta(S.def, s.pregunta);
}

function deshacer() {
  volcar();
  const d = S.hist.deshacer(S.def);
  if (!d) return;
  S.def = d; alCambiar();
  if (!existe(S.sel)) S.sel = { tipo: 'cuestionario' };
  pintarEditor(); validarLocal();
}

function rehacer() {
  volcar();
  const d = S.hist.rehacer(S.def);
  if (!d) return;
  S.def = d; alCambiar();
  if (!existe(S.sel)) S.sel = { tipo: 'cuestionario' };
  pintarEditor(); validarLocal();
}

// Ctrl+Z y Ctrl+Shift+Z fuera de un campo: dentro de uno, deshace el navegador lo que se escribe.
addEventListener('keydown', (e) => {
  if (!S.def || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'z' && e.key.toLowerCase() !== 'y') return;
  const t = /** @type {HTMLElement} */ (e.target);
  if (t.closest?.('input, textarea, select, .modal-box')) return;
  e.preventDefault();
  if (e.shiftKey || e.key.toLowerCase() === 'y') rehacer(); else deshacer();
});

// ───────────────────────────── marco ─────────────────────────────

function pintarMarco() {
  $('#app').innerHTML = barraLateral(S.yo, [{ id: 'editor', icono: '✏️', texto: 'Editor', seccion: 'Cuestionario' }], 'editor') + '<main class="main" id="main"></main>';
  $('#salir').onclick = salir;
  // C71: la estructura va a la barra lateral, debajo de la navegación; el editor se queda con el resto.
  const app = $('#app');
  app.classList.add('con-estructura');
  if (matchMedia('(max-width: 1100px)').matches) app.classList.add('estructura-plegada');
  $('.sidebar-footer', app).insertAdjacentHTML('beforebegin', '<div class="ed-estructura" id="estructura"><div class="small ed-vacia">Elegí un estudio para ver su estructura.</div></div>');
  $('.sidebar-top', app).insertAdjacentHTML('beforeend', '<button class="ed-plegar-lateral" id="plegar-lateral" title="Plegar la barra lateral">«</button>');
  $('#plegar-lateral').onclick = () => app.classList.add('estructura-plegada');
  const b = (/** @type {string} */ id, /** @type {string} */ t, /** @type {string} */ titulo = '', clase = 'btn-outline') =>
    `<button class="btn ${clase} btn-sm" id="${id}" title="${esc(titulo)}" disabled>${t}</button>`;
  // R97.6: la explicación va también en una envoltura, porque hay navegadores que no muestran el title de un botón apagado.
  const bGuardar = `<span class="ed-guardar" id="guardar-env" title="${esc(SIN_CAMBIOS)}">${b('guardar', 'Guardar', SIN_CAMBIOS, 'btn-dark')}</span>`;
  $('#main').innerHTML = encabezado('Editor', 'de cuestionario', 'El JSON que se guarda acá es la fuente de verdad y el formato de ejecución.') +
    `<div class="card mb"><div class="card-body">
      <div class="row between"><div class="row"><button class="btn btn-outline btn-sm" id="plegar" title="C71: mostrar u ocultar la estructura en la barra lateral">☰ Estructura</button>
          <div class="ed-buscador"><input type="search" class="finput" id="estudio-buscar" autocomplete="off" placeholder="Buscar cuestionario o estudio por nombre, código o cliente"
            title="C70: escribí parte del código, del nombre o del cliente. Sin escribir, tus estudios recientes. C106: también busca cuestionarios por su nombre."><div class="ed-resultados" id="estudio-resultados" hidden></div></div>
          <span id="version" class="small muted"></span></div>
        <div class="row"><span class="badge badge-warn ed-sin-guardar" id="sin-guardar" hidden></span>${b('deshacer', '↶ Deshacer', 'Ctrl+Z')}${b('rehacer', '↷ Rehacer', 'Ctrl+Shift+Z')}
          ${bGuardar}${b('publicar', 'Publicar', '', 'btn-orange')}</div></div>
      <div class="row ed-usado-en mt" id="usado-en" hidden></div>
      <div class="row ed-barra mt">
        ${b('importar', 'Importar JSON')}${b('exportar', 'Exportar JSON')}${b('json', 'Ver JSON')}
        <span class="ed-sep"></span>${b('traer', 'Traer de otro estudio', 'C41: copiar bloques, pantallas o preguntas de una versión publicada')}
        ${b('libreria', 'Librería', 'C41: insertar piezas guardadas')}${b('word', 'Armar desde Word', 'C47: un borrador nuevo a partir de un .docx')}
        <span class="ed-sep"></span>${b('comparar', 'Comparar con…', 'C45: qué cambió entre dos versiones')}${b('comentarios', 'Comentarios', 'C45: observaciones de revisión')}
        ${b('simular', 'Simular', 'C40: entrevistas al azar antes de publicar')}${b('links', 'Links de prueba', 'C59: compartir el borrador para que lo recorran sin usuario')}${b('docx', 'Documento Word', 'C39')}${b('pdf', 'Descargar PDF', 'C39: se abre para imprimir')}${b('anexo', 'Con cambios…', 'C82: el documento con un anexo de lo que cambió desde otra versión')}
      </div></div></div>
    <div id="presencia"></div><div id="errores"></div><div class="editor" id="editor"></div>`;
  montarBuscador();
  $('#plegar').onclick = () => app.classList.toggle('estructura-plegada');
  $('#guardar').onclick = () => guardar();
  $('#publicar').onclick = publicar;
  $('#json').onclick = verJson;
  $('#deshacer').onclick = deshacer;
  $('#rehacer').onclick = rehacer;
  $('#exportar').onclick = () => H.bajarJson(S.def);
  $('#importar').onclick = () => {
    const i = document.createElement('input');
    i.type = 'file'; i.accept = '.json,application/json';
    i.onchange = async () => { try { cambiar(JSON.parse(await /** @type {any} */ (i.files)[0].text()), { tipo: 'cuestionario' }); } catch { toast('JSON inválido.', 'err'); } };
    i.click();
  };
  const ctx = contexto();
  $('#traer').onclick = () => H.traerDeOtroEstudio(ctx);
  $('#libreria').onclick = () => H.insertarDeLibreria(ctx);
  $('#word').onclick = () => H.armarDesdeWord(ctx);
  $('#comparar').onclick = () => H.compararCon(ctx);
  $('#comentarios').onclick = () => H.verComentarios(ctx);
  $('#simular').onclick = () => H.simular(ctx);
  $('#links').onclick = () => H.linksPrueba(ctx);
  $('#docx').onclick = () => H.documento(ctx, 'docx');
  $('#pdf').onclick = () => H.documento(ctx, 'html');
  $('#anexo').onclick = () => H.documentoConCambios(ctx);
}

/** Lo que las herramientas necesitan del editor. @returns {H.Ctx} */
function contexto() {
  return {
    S, cambiar, operandos: () => operandosEditor(), leerCond,
    recargar: async (o) => { await recargar(o); }, guardar: () => guardar(),
    pintar: () => pintarEditor(),
    elemento: () => elementoSel(),
    cuadroUsado,
  };
}

/**
 * C88, R88.2: el cuadro con que se simuló reemplaza al anterior, o null lo borra. Entra al borrador como
 * cualquier cambio («Cambios sin guardar», la copia del navegador) y viaja con el próximo Guardar (R88.3),
 * sin pasar por deshacer. Si lo abierto es una versión publicada sin cambios, no hay borrador al que
 * sumarlo: queda en memoria y va con el primer guardado, que abre la versión nueva.
 * @param {import('./guia-simulada.js').CuadroGuardado|null} c
 */
function cuadroUsado(c) {
  if (mismoCuadro(c, S.cuadroGuia)) return;
  S.cuadroGuia = c;
  // C97: en una publicada sin borrador el cuadro solo no es un cambio (DI-208): lo resuelve la comparación.
  alCambiar();
}

function botones() {
  const hay = !!S.def;
  for (const id of ['publicar', 'importar', 'exportar', 'json', 'traer', 'libreria', 'word', 'comparar', 'comentarios', 'simular', 'links', 'docx', 'pdf', 'anexo']) $(`#${id}`).disabled = !hay;
  $('#deshacer').disabled = !S.hist.puedeDeshacer;
  $('#rehacer').disabled = !S.hist.puedeRehacer;
  const n = S.comentarios.filter((/** @type {any} */ c) => !c.resuelto).length;
  $('#comentarios').textContent = n ? `Comentarios (${n})` : 'Comentarios';
  pintarGuardar();
}

/**
 * Abre el cuestionario que usa un estudio (C106: si no tiene, el primer Guardar le crea uno).
 * @param {number} estudioId
 * @param {any} [info] código, nombre y cliente, si viene del buscador
 * @param {{descartar?: boolean}} [o] descartar: lo de pantalla se tira sin preguntar (recargar tras un conflicto, publicar, Word)
 * @returns {Promise<boolean>} false si la persona eligió quedarse con sus cambios sin guardar
 */
async function cargar(estudioId, info, o = {}) {
  if (!estudioId) return abrir(null, null, info, o);
  const base = await api('GET', `/api/estudios/${estudioId}/cuestionario-base`).catch(() => null);
  return abrir(estudioId, base, info, o);
}

/**
 * C106: abre un cuestionario por sí mismo. El estudio de referencia (disposiciones de fin, Word, links) es el primero
 * que lo usa, si alguno lo usa.
 * @param {number} baseId @param {{descartar?: boolean}} [o]
 */
async function cargarBase(baseId, o = {}) {
  const base = await api('GET', `/api/cuestionarios-base/${baseId}`).catch((e) => { toast(e.message, 'err'); return null; });
  if (!base) return false;
  const e = base.usado_en[0] ?? null;
  return abrir(e ? e.id : null, base, e, o);
}

/** Vuelve a leer lo abierto del servidor (después de publicar, de un conflicto o de un Word). @param {{descartar?: boolean}} [o] */
function recargar(o = {}) {
  return S.base ? cargarBase(S.base.id, o) : cargar(S.estudio, undefined, o);
}

/** C72 y C106: la presencia es del cuestionario (o del estudio, mientras no tenga uno). */
const presente = () => (S.base ? { base: S.base.id } : S.estudio ? { estudio: S.estudio } : null);

/**
 * @param {number|null} estudioId @param {any} base @param {any} [info] @param {{descartar?: boolean}} [o]
 * @returns {Promise<boolean>}
 */
async function abrir(estudioId, base, info, o = {}) {
  volcar();
  // R70.4 y R79.5: cambiar de estudio con cambios pendientes pregunta antes.
  if (!o.descartar && hayCambiosAhora() && !confirm('Hay cambios sin guardar. ¿Los descartás?')) { pintarEstudioElegido(); return false; }
  if (o.descartar || hayCambiosAhora()) borrarLocal();
  dejarPresencia(presente());
  S.estudio = estudioId;
  S.base = base;
  S.estudioInfo = info ?? (estudioId ? S.estudioInfo : null);
  if (!estudioId && !base) return true;
  S.versiones = base ? base.versiones : [];
  await cargarDeLosEstudios(estudioId, base);
  S.publicadas = new Map();
  const ultima = S.versiones[0];
  const c = ultima ? await api('GET', `/api/cuestionarios/${ultima.id}`) : null;
  S.def = c ? c.definicion : nuevoCuestionario();
  // C97 (R97.1): la base es lo del servidor, antes de recuperar la copia del navegador.
  S.defGuardada = normalizado(S.def);
  // C46: si lo último es un borrador, se edita ese con su revisión; si es una publicada, se abre uno nuevo.
  S.cuestionarioId = c && !c.publicado_en ? c.id : null;
  S.revision = c && !c.publicado_en ? c.revision : 0;
  S.versionVista = c;
  S.hist = new Historial();
  S.sucioDesde = null;
  // C88 (R88.1): el cuadro viene con el borrador (o el congelado de la publicada, que la versión nueva hereda).
  // Antes de recuperar la copia del navegador, que puede traer uno sin guardar.
  S.cuadroGuia = S.cuadroGuardado = c?.cuadro_guia ?? null;
  await recuperarLocal();
  S.sel = { tipo: 'cuestionario' };
  S.previa = { r: {}, pantalla: null, pila: [], fin: null, semilla: 1, avisos: new Set(), guia: {} };
  pintarVersion();
  pintarUsadoEn();
  pintarEstudioElegido();
  pintarGuardar();
  empezarPresencia();
  await cargarComentarios();
  pintarEditor();
  validarLocal();
  contarLinks();
  return true;
}

/**
 * Lo que sale de los estudios que usan el cuestionario: las disposiciones de fin y las cuotas.
 * @param {number|null} estudioId @param {any} base
 */
async function cargarDeLosEstudios(estudioId, base) {
  // C68, R68.2: la lista sale de la versión del diccionario que fijó el estudio, no de la última. DI-267: con varios
  // estudios, la unión de sus diccionarios, y la que falta en alguno dice en cuál; sin estudios, ninguna todavía.
  const deFin = base?.usado_en?.length ? base.usado_en : estudioId ? [{ id: estudioId, codigo: '' }] : [];
  S.finales = unirFinales(await Promise.all(deFin.map(async (/** @type {any} */ e) => ({
    codigo: e.codigo, disposiciones: (await api('GET', `/api/estudios/${e.id}/disposiciones-fin`)).disposiciones }))));
  // C98 (R98.4): si falla, el editor no avisa de las cuotas; el guardado igual lo controla. C106: las de todos los
  // estudios que usan el cuestionario.
  S.cuotasVars = await api('GET', base ? `/api/cuestionarios-base/${base.id}/cuotas/variables` : `/api/estudios/${estudioId}/cuotas/variables`).catch(() => []);
}

// ───────────────────────────── C106: «Usado en» ─────────────────────────────

const esAdmin = () => (S.yo?.roles ?? []).includes('administrador');

/** R106.1: arriba, el cuestionario y los estudios que lo usan; R106.2: agregar o quitar estudios (administración). */
function pintarUsadoEn() {
  const c = $('#usado-en');
  if (!c) return;
  const b = S.base;
  c.hidden = !b && !S.estudio;
  if (!b) {
    c.innerHTML = S.estudio ? '<span class="small muted">Este estudio todavía no tiene cuestionario: el primer Guardar le crea uno con su código.</span>' : '';
    return;
  }
  const admin = esAdmin();
  c.innerHTML = `<span class="small"><b>Cuestionario «${esc(b.nombre)}»</b></span>
    <button class="btn btn-outline btn-sm" id="renombrar" title="C106: el nombre del cuestionario, único">✎ Renombrar</button>
    <span class="small" id="usado-en-texto">${esc(textoUsadoEn(b.usado_en))}</span>
    ${b.usado_en.map((/** @type {any} */ e) => `<span class="badge ${e.en_campo ? 'badge-ok' : 'badge-user'}" title="${esc(e.nombre)} · ${esc(e.estado)}">${esc(e.codigo)}${e.en_campo ? ' · en campo' : ''}${
      admin ? ` <button type="button" class="ed-quitar-estudio" data-quitar="${e.id}" title="Quitar este estudio" aria-label="Quitar ${esc(e.codigo)}">×</button>` : ''}</span>`).join(' ')}
    ${admin ? '<button class="btn btn-outline btn-sm" id="agregar-estudio" title="R106.2: el estudio pasa a usar este cuestionario (con aviso y confirmación)">+ Agregar estudio</button>' : ''}`;
  $('#renombrar').onclick = renombrarBase;
  const ag = $('#agregar-estudio');
  if (ag) ag.onclick = agregarEstudio;
  c.querySelectorAll('[data-quitar]').forEach((x) => {
    /** @type {HTMLElement} */ (x).onclick = () => quitarEstudio(Number(/** @type {HTMLElement} */ (x).dataset.quitar));
  });
}

async function renombrarBase() {
  const nombre = prompt('Nombre del cuestionario', S.base.nombre);
  if (nombre == null || !nombre.trim() || nombre.trim() === S.base.nombre) return;
  try { S.base = await api('PATCH', `/api/cuestionarios-base/${S.base.id}`, { nombre }); pintarUsadoEn(); toast('Cuestionario renombrado.', 'ok'); }
  catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

async function refrescarBase() {
  if (!S.base) return;
  const b = await api('GET', `/api/cuestionarios-base/${S.base.id}`).catch(() => null);
  if (!b) return;
  S.base = { ...S.base, usado_en: b.usado_en, nombre: b.nombre };
  // El estudio de referencia (Word, links) es el primero que lo usa; si ya no lo usa ninguno, ninguno.
  const ref = b.usado_en[0] ?? null;
  if (!b.usado_en.some((/** @type {any} */ e) => e.id === S.estudio)) { S.estudio = ref ? ref.id : null; S.estudioInfo = ref; }
  await cargarDeLosEstudios(S.estudio, S.base);
  pintarUsadoEn();
  pintarEditor();
}

async function agregarEstudio() {
  const e = await buscarEstudio({ titulo: `Agregar un estudio a «${S.base.nombre}»`, excluir: S.base.usado_en.map((/** @type {any} */ x) => x.id) });
  if (e && await confirmarCambio(e, S.base.id)) await refrescarBase();
}

/** @param {number} id */
async function quitarEstudio(id) {
  const e = S.base.usado_en.find((/** @type {any} */ x) => x.id === id);
  if (!e) return;
  // DI-267: un estudio en campo no queda sin cuestionario: se elige el que pasa a usar.
  const ok = quitarPideReemplazo(e) ? await cambiarCuestionario(e, S.base.id) : await confirmarCambio(e, null);
  if (ok) await refrescarBase();
}

// ───────────────────────────── C70: buscar el estudio ─────────────────────────────

/** @param {any[]} l @param {string} titulo */
const htmlEstudios = (l, titulo) => (titulo ? `<div class="ed-res-titulo">${esc(titulo)}</div>` : '') +
  l.map((/** @type {any} */ e) => `<button type="button" class="ed-res" data-estudio="${e.id}">${esc(etiquetaEstudio(e))}${e.estado === 'cerrado' ? ' <span class="badge badge-user">cerrado</span>' : ''}</button>`).join('');

function montarBuscador() {
  const campo = /** @type {HTMLInputElement} */ ($('#estudio-buscar'));
  const caja = $('#estudio-resultados');
  let reloj = 0;
  /** @type {any[]} */ let vistos = [];
  const buscar = async () => {
    const q = campo.value.trim();
    // R70.2: va contra el servidor, con tope; abrir el editor no depende de cuántos estudios hay.
    const r = await api('GET', `/api/editor/estudios?${new URLSearchParams({ q })}`).catch((e) => { toast(e.message, 'err'); return null; });
    if (!r || campo.value.trim() !== q) return;
    vistos = [...r.recientes, ...r.estudios];
    const recientes = new Set(r.recientes.map((/** @type {any} */ e) => e.id));
    const resto = r.estudios.filter((/** @type {any} */ e) => !recientes.has(e.id));
    // C106: los cuestionarios, por su nombre o por los estudios que los usan; y uno nuevo con lo escrito.
    const cqs = r.cuestionarios ?? [];
    caja.innerHTML = (r.recientes.length ? htmlEstudios(r.recientes, 'Tus recientes') : '') +
      (resto.length ? htmlEstudios(resto, q ? 'Estudios' : 'Los demás') : '') +
      (cqs.length ? '<div class="ed-res-titulo">Cuestionarios</div>' + cqs.map((/** @type {any} */ c) => `<button type="button" class="ed-res" data-base="${c.id}">📋 ${esc(c.nombre)}
        <span class="small muted">· ${esc(textoUsadoEn(c.usado_en))}</span></button>`).join('') : '') +
      (q ? `<button type="button" class="ed-res" data-nuevo="1">＋ Nuevo cuestionario «${esc(q)}»</button>` : '') +
      (!vistos.length && !cqs.length ? '<div class="ed-res-titulo">Ningún estudio ni cuestionario con ese nombre, código o cliente.</div>' : '') +
      (r.hay_mas ? '<div class="ed-res-titulo">Hay más: escribí un poco más para acotar.</div>' : '');
    caja.hidden = false;
  };
  campo.onfocus = () => { campo.select(); buscar(); };
  campo.oninput = () => { clearTimeout(reloj); reloj = window.setTimeout(buscar, 200); };
  campo.onkeydown = (e) => {
    if (e.key === 'Escape') { caja.hidden = true; pintarEstudioElegido(); campo.blur(); }
    if (e.key === 'Enter') { const b = /** @type {HTMLElement|null} */ ($('[data-estudio]', caja)); b?.click(); }
  };
  caja.onmousedown = (e) => e.preventDefault();
  caja.onclick = async (e) => {
    const t = /** @type {HTMLElement} */ (e.target);
    const bb = /** @type {HTMLElement|null} */ (t.closest('[data-base]'));
    const nuevo = t.closest('[data-nuevo]');
    const b = /** @type {HTMLElement|null} */ (t.closest('[data-estudio]'));
    if (!b && !bb && !nuevo) return;
    caja.hidden = true;
    campo.blur();
    if (bb) { await cargarBase(Number(bb.dataset.base)); return; }
    if (nuevo) {
      try { const c = await api('POST', '/api/cuestionarios-base', { nombre: campo.value.trim() }); await cargarBase(c.id); }
      catch (x) { toast(/** @type {any} */ (x).message, 'err'); }
      return;
    }
    const id = Number(/** @type {HTMLElement} */ (b).dataset.estudio);
    await cargar(id, vistos.find((x) => x.id === id));
  };
  campo.onblur = () => { setTimeout(() => { caja.hidden = true; pintarEstudioElegido(); }, 150); };
}

/** Sin estudio abierto, el buscador arranca abierto con los recientes (R70.3). */
function abrirBuscador() { if (!S.estudio && !S.base) /** @type {HTMLInputElement} */ ($('#estudio-buscar')).focus(); }

function pintarEstudioElegido() {
  const campo = /** @type {HTMLInputElement|null} */ ($('#estudio-buscar'));
  if (campo && document.activeElement !== campo) campo.value = S.base ? S.base.nombre : S.estudioInfo ? etiquetaEstudio(S.estudioInfo) : '';
}

// ───────────────────────────── C72: quién más lo tiene abierto ─────────────────────────────

const LATIDO_MS = 15000;

/** @param {{base?: number, estudio?: number}} p */
const rutaPresencia = (p) => (p.base ? `/api/editor/cuestionarios-base/${p.base}/presencia` : `/api/editor/estudios/${p.estudio}/presencia`);

async function latir() {
  const p = presente();
  if (!p) return;
  const r = await api('POST', rutaPresencia(p)).catch(() => null);
  if (r && JSON.stringify(p) === JSON.stringify(presente())) pintarPresencia(r.otros);
}

function empezarPresencia() {
  clearInterval(S.relojPresencia);
  latir();
  S.relojPresencia = window.setInterval(latir, LATIDO_MS);
}

/** @param {{base?: number, estudio?: number}|null} p */
function dejarPresencia(p) {
  clearInterval(S.relojPresencia);
  if (p) api('DELETE', rutaPresencia(p)).catch(() => null);
  pintarPresencia([]);
}

/** R72.1 a R72.3: avisa, no bloquea. @param {any[]} otros */
function pintarPresencia(otros) {
  const c = $('#presencia');
  if (c) c.innerHTML = otros.length ? `<div class="alert alert-warn ed-presencia">👥 <b>${esc(textoPresencia(otros, hora))}</b>
    No se bloquea nada: si los dos guardan, al segundo le aparece el aviso de que alguien guardó en el medio.</div>` : '';
}

// ───────────────────────────── C79: el borrador en el navegador ─────────────────────────────

// C106: la copia es del cuestionario; la de un estudio que todavía no tiene, del estudio (como antes).
const claveLocal = () => claveBorradorLocal(S.yo.uid, S.base ? `cuestionario-${S.base.id}` : S.estudio);

function guardarLocal() {
  if (!(S.estudio || S.base) || !S.def) return;
  try {
    localStorage.setItem(claveLocal(), JSON.stringify({ def: S.def, cuadro: S.cuadroGuia, cuestionarioId: S.cuestionarioId, revision: S.revision,
      version: S.versionVista?.version ?? null, desde: S.sucioDesde, escrito: new Date().toISOString() }));
  } catch { /* sin lugar o sin almacenamiento: queda en memoria, como antes */ }
}

function borrarLocal() { try { if (S.estudio || S.base) localStorage.removeItem(claveLocal()); } catch { /* sin almacenamiento */ } }

/** R79.3 y R79.7: al abrir, lo que quedó en el navegador. Si mientras tanto guardó otro, se pregunta. */
async function recuperarLocal() {
  /** @type {any} */ let local = null;
  try { local = JSON.parse(localStorage.getItem(claveLocal()) ?? 'null'); } catch { local = null; }
  const que = recuperacionLocal(local, { def: S.def, cuadro: S.cuadroGuia, cuestionarioId: S.cuestionarioId, revision: S.revision });
  if (que === 'descartar') borrarLocal();
  if (que === 'restaurar') {
    S.def = local.def; S.sucioDesde = local.desde;
    if ('cuadro' in local) S.cuadroGuia = local.cuadro ?? null;
    toast(`Se recuperaron tus cambios sin guardar de este navegador (desde ${fechaHora(local.desde)}).`, 'ok');
  }
  if (que !== 'preguntar') return;
  const base = local.cuestionarioId ? `la revisión ${local.revision} del borrador` : `la versión ${local.version ?? ''} publicada`;
  const c = S.versionVista;
  const ahora = !c ? 'ya no hay cuestionario guardado'
    : c.publicado_en ? `lo último es la versión ${c.version}, publicada el ${fechaHora(c.publicado_en)}`
    : `se guardó la revisión ${c.revision} del borrador (${fechaHora(c.guardado_en)})`;
  const que2 = await modal({ titulo: 'Quedaron cambios tuyos en este navegador', ancho: 640, sinCerrar: true,
    cuerpo: `<div class="alert alert-warn">Tenés cambios sin guardar desde el ${esc(fechaHora(local.desde))}, hechos sobre ${esc(base)}.
        Mientras tanto ${esc(ahora)}: lo que está guardado es más nuevo que tu copia.</div>
      <p>Si recuperás lo tuyo, se ve en pantalla en lugar de lo guardado. Al guardar, si otra persona guardó en el medio, vas a recibir el aviso de siempre
        y vas a poder ver la diferencia: no se pisa nada sin avisar.</p>`,
    pie: '<button class="btn btn-outline" data-x="servidor">Quedarme con lo guardado</button><button class="btn btn-orange" data-x="mio">Recuperar lo mío</button>' },
  (caja, cerrar) => { $$('[data-x]', caja).forEach((b) => { b.onclick = () => cerrar(b.dataset.x); }); });
  if (que2 === 'mio') {
    S.def = local.def; S.sucioDesde = local.desde;
    if ('cuadro' in local) S.cuadroGuia = local.cuadro ?? null;
    // R79.6: se guarda contra la revisión sobre la que se trabajó (0 si se partió de una publicada):
    // si otro guardó el borrador en el medio, el 409 de C46 lo frena y ofrece ver la diferencia.
    S.revision = local.revision ?? 0;
  } else borrarLocal();
}

/**
 * R79.4: que se note, con desde cuándo. C97: el badge y el botón salen de la misma comparación; el botón
 * además cuenta lo que el formulario está por volcar (C79) y se apaga mientras se guarda.
 */
function pintarGuardar() {
  const p = hayCambiosAhora();
  const b = $('#sin-guardar');
  if (b) {
    b.hidden = !p;
    b.textContent = p ? `Cambios sin guardar desde ${S.sucioDesde ? fechaHora(S.sucioDesde) : 'recién'}` : '';
    b.title = 'Están en este navegador; Guardar los manda al servidor.';
  }
  const g = /** @type {HTMLButtonElement|null} */ ($('#guardar'));
  if (!g) return;
  const e = S.def ? estadoBoton({ pendiente: p, porVolcar: !!S.pendiente, nuevo: !S.cuestionarioId && !S.versionVista, guardando: S.guardando })
    : { activo: false, titulo: SIN_CAMBIOS };
  g.disabled = !e.activo;
  g.title = e.titulo;
  const env = $('#guardar-env');
  if (env) env.title = e.titulo;
  g.classList.toggle('ed-pendiente', p);
}

/** C78: cuántos links de prueba activos tiene el cuestionario, en el botón. */
async function contarLinks() {
  const id = S.cuestionarioId ?? S.versionVista?.id;
  const b = $('#links');
  if (!b) return;
  const l = id ? await api('GET', `/api/cuestionarios/${id}/links-prueba`).catch(() => []) : [];
  const n = l.filter((/** @type {any} */ x) => x.estado === 'activo').length;
  b.textContent = n ? `Links de prueba (${n} ${n === 1 ? 'activo' : 'activos'})` : 'Links de prueba';
}

function pintarVersion() {
  const c = S.versionVista;
  $('#version').textContent = !c ? 'sin versiones' : c.publicado_en
    ? `v${c.version} · publicada ${fechaHora(c.publicado_en)} · al guardar se abre la versión ${c.version + 1}`
    : `v${c.version} · borrador · revisión ${S.revision}`;
}

async function cargarComentarios() {
  const id = S.cuestionarioId ?? S.versionVista?.id;
  S.comentarios = id ? await api('GET', `/api/cuestionarios/${id}/comentarios`).catch(() => []) : [];
}

// ───────────────────────────── estructura ─────────────────────────────

function pintarEditor() {
  botones();
  if (!S.def) return;
  // C71, R71.1: en la barra lateral, con todo lo que tenía: el filtro, el árbol con sus marcas y «+ Bloque».
  $('#estructura').innerHTML = `<div class="ed-est-cab"><span class="sidebar-section-label">Estructura</span>
      <button class="btn btn-sm ed-mas-bloque" id="mas-bloque">+ Bloque</button></div>
    <div class="filtro-arbol">${filtroArbol().barra()}</div><div class="arbol" id="arbol"></div>`;
  $('#editor').innerHTML = `<div class="card"><div class="card-body" id="props"></div></div>
    <div class="card ed-preview"><div class="card-header"><span class="card-header-title">Vista previa</span><button class="btn btn-outline btn-sm" id="reiniciar">Reiniciar</button></div>
      <div class="card-body" id="previa"></div></div>`;
  pintarArbol();
  $('#mas-bloque').onclick = () => {
    const d = structuredClone(S.def);
    const u = idsUsados(d);
    const id = idNuevo('B', u); u.add(id);
    d.bloques.push({ id, pantallas: [{ id: idNuevo('S', u), preguntas: [] }] });
    cambiar(d, { tipo: 'bloque', bloque: id });
  };
  $('#reiniciar').onclick = () => { reiniciarPrevia(); pintarPrevia(); };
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

/** Los comentarios sin resolver de un elemento. @param {string} id */
const pendientes = (id) => S.comentarios.filter((/** @type {any} */ c) => c.elemento === id && !c.resuelto).length;
/** @param {string} id */
const marcaComentario = (id) => { const n = pendientes(id); return n ? ` <span class="badge-coment" title="${n} comentario${n > 1 ? 's' : ''} sin resolver">💬${n}</span>` : ''; };

function pintarArbol() {
  const d = S.def, f = filtroArbol(), buscado = f.estado.texto;
  const todas = d.bloques.flatMap((/** @type {any} */ b) => b.pantallas.flatMap((/** @type {any} */ p) => p.preguntas.map((/** @type {any} */ q) => ({ q }))));
  const halladas = new Set(f.aplicar(todas).map((x) => x.q));
  const activo = f.activo();
  const marca = (/** @type {unknown} */ t) => activo ? resaltar(String(t ?? ''), buscado, esc) : esc(t);
  const s = S.sel;
  const bloques = d.bloques.map((/** @type {any} */ b) => ({ b,
    ps: b.pantallas.filter((/** @type {any} */ p) => !activo || p.preguntas.some((/** @type {any} */ q) => halladas.has(q))) }))
    .filter((/** @type {any} */ x) => !activo || x.ps.length);
  const pregunta = (/** @type {any} */ q) => {
    const fuera = activo && !halladas.has(q);
    const texto = activo && !fuera && q.texto ? `<span class="preg-texto">${marca(q.texto)}</span>` : '';
    // C98: la oculta se ve atenuada y con su marca.
    const oculta = q.oculta ? ' <span class="badge badge-user" title="Oculta: no se le muestra al encuestador (C98)">oculta</span>' : '';
    return `<button class="item preg ${s?.tipo === 'pregunta' && s.pregunta === q.id ? 'activo' : ''} ${fuera ? 'fuera' : ''} ${q.oculta ? 'oculta' : ''}" data-pregunta="${esc(q.id)}">${fuera ? esc(q.id) : marca(q.id)} · ${esc(q.tipo)}${q.mostrar_si ? ' ⓘ' : ''}${oculta}${marcaComentario(q.id)}${texto}</button>`;
  };
  // C84: 🔀 aleatoriza, 🔄 rota.
  const marcaOrden = (/** @type {unknown} */ v) => (v === 'rotar' ? '🔄' : v ? '🔀' : '');
  const marcasBloque = (/** @type {any} */ b) => [marcaOrden(b.aleatorizar), b.repetir ? '🔁' : '', b.mostrar_al_azar ? `🎲${b.mostrar_al_azar}` : '', b.mostrar_si ? 'ⓘ' : ''].filter(Boolean).join(' ');
  $('#arbol').innerHTML = `<button class="item ${s?.tipo === 'cuestionario' ? 'activo' : ''}" data-sel="cuestionario">📄 ${esc(d.nombre)}</button>` +
    (activo && !bloques.length ? f.vacio() : bloques.map(({ b, ps }) => `<div class="bloque">
      <button class="item b-item ${s?.tipo === 'bloque' && s.bloque === b.id ? 'activo' : ''}" data-bloque="${esc(b.id)}">Bloque ${esc(b.id)} ${marcasBloque(b)}${marcaComentario(b.id)}</button>
      ${ps.map((/** @type {any} */ p) => `<button class="item ${s?.tipo === 'pantalla' && s.pantalla === p.id ? 'activo' : ''}" data-pantalla="${esc(p.id)}">▸ ${esc(p.id)}${p.mostrar_si ? ' ⓘ' : ''}${p.aleatorizar ? ` ${marcaOrden(p.aleatorizar)}` : ''}${marcaComentario(p.id)}</button>
        ${p.preguntas.map(pregunta).join('')}`).join('')}</div>`).join(''));
  const arbol = $('#arbol');
  $('[data-sel=cuestionario]', arbol).onclick = () => seleccionar({ tipo: 'cuestionario' });
  $$('[data-bloque]', arbol).forEach((x) => { x.onclick = () => seleccionar({ tipo: 'bloque', bloque: x.dataset.bloque ?? '' }); });
  $$('[data-pantalla]', arbol).forEach((x) => { x.onclick = () => seleccionar({ tipo: 'pantalla', pantalla: x.dataset.pantalla ?? '' }); });
  $$('[data-pregunta]', arbol).forEach((x) => { x.onclick = () => seleccionar({ tipo: 'pregunta', pregunta: x.dataset.pregunta ?? '' }); });
}

/** @param {Seleccion} s */
function seleccionar(s) {
  volcar();
  S.sel = s;
  pintarArbol();
  pintarPropiedades();
  // La vista previa salta a la pantalla elegida si ya pasó por ella o si es la primera.
  const pid = s.tipo === 'pantalla' ? s.pantalla : s.tipo === 'pregunta' ? ubicarPregunta(S.def, s.pregunta)?.p.id : null;
  if (pid && S.previa.pantalla !== pid && S.previa.pila.includes(pid)) {
    S.previa.pila = S.previa.pila.slice(0, S.previa.pila.indexOf(pid));
    S.previa.pantalla = pid;
    pintarPrevia();
  }
}

/**
 * El elemento seleccionado: su tipo, su id y su definición.
 * @returns {{tipo: 'bloque'|'pantalla'|'pregunta', id: string, definicion: any} | null}
 */
function elementoSel() {
  const s = S.sel;
  if (!s || s.tipo === 'cuestionario') return null;
  if (s.tipo === 'bloque') return { tipo: 'bloque', id: s.bloque, definicion: S.def.bloques.find((/** @type {any} */ b) => b.id === s.bloque) };
  if (s.tipo === 'pantalla') return { tipo: 'pantalla', id: s.pantalla, definicion: ubicarPantalla(S.def, s.pantalla)?.p };
  return { tipo: 'pregunta', id: s.pregunta, definicion: ubicarPregunta(S.def, s.pregunta)?.q };
}

// ───────────────────────────── acciones sobre el elemento (C35) ─────────────────────────────

/** La barra de acciones del elemento seleccionado. @param {'bloque'|'pantalla'|'pregunta'} tipo */
function htmlAcciones(tipo) {
  return `<div class="row ed-acciones">
    <button type="button" class="btn btn-ghost btn-sm" data-acc="subir" title="Antes">↑</button>
    <button type="button" class="btn btn-ghost btn-sm" data-acc="bajar" title="Después">↓</button>
    <button type="button" class="btn btn-ghost btn-sm" data-acc="duplicar">Duplicar</button>
    ${tipo !== 'bloque' ? '<button type="button" class="btn btn-ghost btn-sm" data-acc="mover">Mover a…</button>' : ''}
    <button type="button" class="btn btn-ghost btn-sm" data-acc="comentar">Comentar</button>
    <button type="button" class="btn btn-ghost btn-sm" data-acc="libreria" title="C41">A la librería</button>
    <button type="button" class="btn btn-ghost btn-sm btn-del" data-acc="borrar">Borrar</button></div>`;
}

/** @param {HTMLElement} c @param {'bloque'|'pantalla'|'pregunta'} tipo @param {string} id */
function enlazarAcciones(c, tipo, id) {
  /** @type {Seleccion} */ const sel = tipo === 'bloque' ? { tipo, bloque: id } : tipo === 'pantalla' ? { tipo, pantalla: id } : { tipo, pregunta: id };
  /** @param {string} a @param {() => void} f */
  const en = (a, f) => { const b = $(`[data-acc=${a}]`, c); if (b) b.onclick = () => intentar(f); };
  en('subir', () => cambiar(mover(S.def, tipo, id, { delta: -1 }), sel));
  en('bajar', () => cambiar(mover(S.def, tipo, id, { delta: 1 }), sel));
  en('duplicar', () => {
    const r = duplicar(S.def, tipo, id);
    cambiar(r.def, tipo === 'bloque' ? { tipo, bloque: r.id } : tipo === 'pantalla' ? { tipo, pantalla: r.id } : { tipo, pregunta: r.id });
    toast(`Copia: ${r.id}.`, 'ok');
  });
  en('mover', () => { moverA(tipo, id); });
  en('borrar', () => { borrar(tipo, id); });
  en('comentar', () => { H.comentar(contexto(), id); });
  en('libreria', () => { const e = elementoSel(); if (e) H.guardarEnLibreria(contexto(), e.tipo, e.definicion); });
}

/** R35.1: una pregunta a otra pantalla o una pantalla a otro bloque. @param {'bloque'|'pantalla'|'pregunta'} tipo @param {string} id */
async function moverA(tipo, id) {
  const destinos = tipo === 'pregunta'
    ? S.def.bloques.flatMap((/** @type {any} */ b) => b.pantallas.map((/** @type {any} */ p) => [p.id, `Bloque ${b.id} · pantalla ${p.id}`]))
    : S.def.bloques.map((/** @type {any} */ b) => [b.id, `Bloque ${b.id}`]);
  const destino = await modal({ titulo: `Mover ${id}`, cuerpo: `<div class="form-group"><label>${tipo === 'pregunta' ? 'A la pantalla' : 'Al bloque'}</label>
      <select class="fselect" id="destino">${destinos.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('')}</select></div>
      <div class="field-hint">Queda al final. Después se acomoda con ↑ y ↓. Si una condición queda usando una respuesta que ahora se pregunta después, se avisa al guardar.</div>`,
  pie: '<button class="btn btn-dark" data-ok>Mover</button>' }, (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar($('#destino', caja).value); });
  if (!destino) return;
  intentar(() => cambiar(mover(S.def, tipo, id, { destino }), tipo === 'pregunta' ? { tipo, pregunta: id } : { tipo: 'pantalla', pantalla: id }));
}

/**
 * R35.5: borrar algo que otro cita muestra quién y pide confirmación. Para una pantalla o un bloque
 * cuenta lo que se cita de adentro desde afuera.
 * @param {'bloque'|'pantalla'|'pregunta'} tipo @param {string} id
 */
async function borrar(tipo, id) {
  const d = structuredClone(S.def);
  /** @type {Set<string>} */ const adentro = new Set([id]);
  /** @type {{variable?: string, pantalla?: string, bloque?: string}[]} */ const que = [];
  if (tipo === 'pregunta') que.push({ variable: id });
  else if (tipo === 'pantalla') { const p = ubicarPantalla(d, id)?.p; que.push({ pantalla: id }); for (const q of p.preguntas) { adentro.add(q.id); que.push({ variable: q.id }); } }
  else {
    const b = d.bloques.find((/** @type {any} */ x) => x.id === id);
    que.push({ bloque: id });
    for (const p of b.pantallas) { adentro.add(p.id); que.push({ pantalla: p.id }); for (const q of p.preguntas) { adentro.add(q.id); que.push({ variable: q.id }); } }
  }
  const citas = que.flatMap((x) => quienCita(d, x).map((c) => ({ ...c, a: x.variable ?? x.pantalla ?? x.bloque })))
    .filter((c) => { const m = /^(?:Bloque|Pantalla|Pregunta) ([^,]+)/.exec(c.lugar); return !m || !adentro.has(m[1]); });
  if (tipo === 'bloque' && d.bloques.length === 1) { toast('El cuestionario necesita al menos un bloque.', 'err'); return; }
  if (tipo === 'pantalla' && ubicarPantalla(d, id)?.b.pantallas.length === 1) { toast('Un bloque necesita al menos una pantalla: borrá el bloque.', 'err'); return; }
  const ok = await modal({ titulo: `Borrar ${id}`, ancho: 620, cuerpo: citas.length
    ? `<div class="alert alert-warn"><b>${citas.length} lugar${citas.length > 1 ? 'es' : ''} lo cita${citas.length > 1 ? 'n' : ''}.</b> Si lo borrás, quedan como referencias rotas y el borrador no se va a poder publicar hasta corregirlas.</div>
       <table class="tabla-mini"><tbody>${citas.map((c) => `<tr><td>${esc(c.lugar)}</td><td>${esc(c.campo)}</td><td class="mono">${esc(c.a)}</td></tr>`).join('')}</tbody></table>`
    : '<p>Nadie lo cita. Se puede deshacer con Ctrl+Z.</p>',
  pie: '<button class="btn btn-orange" data-ok>Borrar</button>' }, (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar(true); });
  if (!ok) return;
  /** @type {Seleccion} */ let sel = { tipo: 'cuestionario' };
  if (tipo === 'pregunta') { const l = /** @type {any} */ (ubicarPregunta(d, id)); l.p.preguntas.splice(l.qi, 1); sel = { tipo: 'pantalla', pantalla: l.p.id }; }
  else if (tipo === 'pantalla') { const l = /** @type {any} */ (ubicarPantalla(d, id)); l.b.pantallas.splice(l.pi, 1); sel = { tipo: 'bloque', bloque: l.b.id }; }
  else d.bloques.splice(d.bloques.findIndex((/** @type {any} */ b) => b.id === id), 1);
  cambiar(d, sel);
}

// ───────────────────────────── campos (C34, C51) ─────────────────────────────

/** Barra de formato (C51) y de referencias (C13) de un campo de texto. @param {string} destino selector, o «foco» para el último enfocado */
const barraTexto = (destino) => `<span class="fmt"><button type="button" class="btn btn-ghost btn-sm" data-fmt="**" data-para="${esc(destino)}" title="Negrita: **texto**"><b>B</b></button><button
  type="button" class="btn btn-ghost btn-sm" data-fmt="*" data-para="${esc(destino)}" title="Cursiva: *texto*"><i>I</i></button><button type="button" class="btn btn-ghost btn-sm"
  data-fmt="__" data-para="${esc(destino)}" title="Subrayado: __texto__"><u>U</u></button></span><span class="ins-ref"><button type="button" class="btn btn-ghost btn-sm" data-ins="guia"
  data-para="${esc(destino)}" title="Elegí una propiedad del catálogo: se pega {guia.clave} donde está el cursor">+ Propiedad de guía</button><button type="button"
  class="btn btn-ghost btn-sm" data-ins="var" data-para="${esc(destino)}" title="Elegí una variable del cuestionario: se pega {VARIABLE} o {VARIABLE.texto}">+ Respuesta</button></span>`;

/** @param {Campo} x */
function htmlCampo(x) {
  const d = `data-k="${esc(x.k)}"`;
  // C95 (R95.4): una casilla que no se puede prender se pinta apagada y dice por qué.
  if (x.tipo === 'check') {
    const pista = x.deshabilitado ?? x.ayuda;
    return `<label class="check-inline mb"${x.ayuda ? ` title="${esc(x.ayuda)}"` : ''}><input type="checkbox" ${d}${x.deshabilitado ? ' disabled' : ''} /> ${esc(x.etiqueta)}</label>${
      x.k === 'avance_automatico' ? `<div class="field-hint" data-pista="${esc(x.k)}">${esc(pista ?? '')}</div>` : ''} `;
  }
  let control;
  if (x.tipo === 'select' || x.tipo === 'tri' || x.tipo === 'orden') control = `<select class="fselect" ${d}>${(x.opciones ?? []).map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('')}</select>`;
  else if (x.tipo === 'area' || x.tipo === 'json') control = `<textarea class="finput${x.tipo === 'json' ? ' json-area' : ''}" ${d}></textarea>`;
  else if (x.tipo === 'numero') control = `<input type="number" step="any" ${d} />`;
  else control = `<input type="text" ${d} />`;
  if (x.rico) {
    return `<div class="form-group"><div class="row between"><label>${esc(x.etiqueta)}</label>${barraTexto(`[data-k="${x.k}"]`)}</div>${control}
      <div class="vista-fmt" data-vista="${esc(x.k)}"></div></div>`;
  }
  return `<div class="form-group"><label>${esc(x.etiqueta)}</label>${control}${x.ayuda ? `<div class="field-hint">${esc(x.ayuda)}</div>` : ''}</div>`;
}

/** Los campos en una grilla de a dos los cortos y de a uno los largos. @param {Campo[]} campos */
function htmlCampos(campos) {
  const largos = campos.filter((x) => x.tipo === 'area' || x.tipo === 'json' || x.rico);
  const checks = campos.filter((x) => x.tipo === 'check');
  const cortos = campos.filter((x) => !largos.includes(x) && !checks.includes(x));
  return `<div class="form-row form-row-auto">${cortos.map(htmlCampo).join('')}</div>${largos.map(htmlCampo).join('')}<div>${checks.map(htmlCampo).join('')}</div>`;
}

/** Carga los valores después de pintar (un textarea pierde el salto inicial si va en el HTML). @param {HTMLElement} c @param {Campo[]} campos @param {any} obj */
function cargarCampos(c, campos, obj) {
  const crudos = crudosDe(campos, obj);
  for (const x of campos) {
    const e = /** @type {any} */ ($(`[data-k="${x.k}"]`, c));
    if (!e) continue;
    if (x.tipo === 'check') e.checked = !!crudos[x.k]; else e.value = String(crudos[x.k]);
  }
  for (const v of $$('[data-vista]', c)) {
    const campo = /** @type {HTMLTextAreaElement} */ ($(`[data-k="${v.dataset.vista}"]`, c));
    const pintar = () => { v.innerHTML = campo.value ? marcar(campo.value) : ''; v.hidden = !/[*_\n]/.test(campo.value); };
    campo.addEventListener('input', pintar);
    pintar();
  }
}

/** @param {HTMLElement} c @param {Campo[]} campos @returns {Record<string, string|boolean>} */
function leerCrudos(c, campos) {
  /** @type {Record<string, string|boolean>} */ const r = {};
  for (const x of campos) {
    const e = /** @type {any} */ ($(`[data-k="${x.k}"]`, c));
    if (e) r[x.k] = x.tipo === 'check' ? e.checked : e.value;
  }
  return r;
}

/** Lo que muestra el formulario aplicado al objeto, salvo el id, que se renombra aparte (R35.4). @param {HTMLElement} c @param {Campo[]} campos @param {any} obj */
function aplicarFormulario(c, campos, obj) {
  const sinId = campos.filter((x) => x.k !== 'id');
  return aplicarCampos(obj, sinId, leerCrudos(c, sinId));
}

/** @type {WeakMap<HTMLElement, AbortController>} Los oyentes de enVivo del formulario que está en cada contenedor. */
const oyentesVivos = new WeakMap();

/**
 * C79, R79.1: el formulario del elemento sin «Aplicar». Lo que se escribe entra al borrador con una
 * pausa corta; lo que se elige (una casilla, una lista, un botón del formulario, un diálogo que se
 * cierra) entra enseguida. El identificador entra al salir del campo, porque renombrar reescribe las
 * referencias de todo el cuestionario. Si lo escrito todavía no vale, se dice al pie y no entra.
 * @param {HTMLElement} c el formulario
 * @param {() => {def: any, sel?: Seleccion, despues?: () => void}} aplicar lo que antes hacía el botón
 * @param {{repintar?: (t: HTMLElement) => boolean}} [o] qué cambios vuelven a pintar el formulario (por omisión, el id)
 */
function enVivo(c, aplicar, o = {}) {
  // #props es el mismo nodo para todos los paneles: los oyentes del formulario anterior se sacan acá. Si no, cada
  // elemento elegido sumaba los suyos y una tecla corría el `aplicar` de todos, con su pregunta vieja.
  oyentesVivos.get(c)?.abort();
  const fin = new AbortController();
  oyentesVivos.set(c, fin);
  const { signal } = fin;
  c.insertAdjacentHTML('beforeend', '<div class="ed-no-aplicado" hidden></div>');
  const aviso = /** @type {HTMLElement} */ ($('.ed-no-aplicado', c));
  // El formulario sigue armado mientras su pie está en `c`. Si se repintó la página entera, `c` sale de ella con su
  // formulario intacto y lo escrito igual se vuelca; si otro panel lo reemplazó en el lugar, ya no se puede leer.
  const intacto = () => aviso.parentNode === c;
  let reloj = 0;
  // Un formulario que quien lo armó descartó (cancelar) y que ya no está en la página no vuelca nada: un 'change'
  // que el navegador dispara al sacarlo (el campo con foco) no pisa lo que lo reemplazó.
  let descartado = false;
  const correr = (/** @type {boolean} */ repintar) => {
    clearTimeout(reloj);
    if (S.pendiente === pendiente) S.pendiente = null;
    if (!intacto() || (descartado && !c.isConnected)) { pintarGuardar(); return; }
    try {
      const r = aplicar();
      // C98 (R98.4 y R98.5): no entra un cambio que oculta algo que se usa, o que usa algo oculto. Un solo
      // punto para todos los formularios (la casilla, el armador, el flujo, el origen, la precarga, la fórmula).
      const nuevas = ocultasNuevas(S.def, r.def, S.cuotasVars);
      if (nuevas.length) throw new Error(textoOcultas(nuevas));
      aviso.hidden = true;
      if (repintar) cambiar(r.def, r.sel); else cambiarEnVivo(r.def);
      r.despues?.();
    } catch (e) {
      aviso.hidden = false;
      aviso.textContent = `Todavía no entra al borrador: ${/** @type {Error} */ (e).message}`;
    } finally {
      // C97 (R97.1): lo por volcar ya no cuenta. Si el volcado no cambió nada (escribir y borrar) o no entró
      // (un rechazo de C98), cambiarEnVivo no repinta: el botón se recalcula acá, en toda salida.
      pintarGuardar();
    }
  };
  const pendiente = () => correr(false);
  const repinta = (/** @type {HTMLElement} */ t) => (o.repintar ? o.repintar(t) : t.matches?.('[data-k="id"]'));
  // C97: el botón se prende con la primera tecla, no a los 350 ms.
  const esperar = (/** @type {number} */ ms) => { clearTimeout(reloj); S.pendiente = pendiente; reloj = window.setTimeout(pendiente, ms); pintarGuardar(); };
  c.addEventListener('input', (e) => {
    const t = /** @type {HTMLElement} */ (e.target);
    if (!intacto()) return;
    // Como en 'change': cambiar el tipo vuelve a pintar el formulario con lo leído; un volcado del formulario viejo
    // después escribiría el tipo nuevo sobre los campos viejos (C91: una pregunta que pasa a enunciado y vuelve).
    if (repinta(t) || t.matches('[data-k="tipo"]')) return;
    esperar(t.matches('select, input[type=checkbox], input[type=radio]') ? 0 : 350);
  }, { signal });
  c.addEventListener('change', (e) => {
    const t = /** @type {HTMLElement} */ (e.target);
    if (!intacto() || t.matches('[data-k="tipo"]')) return; // cambiar el tipo ya vuelve a pintar el formulario
    if (repinta(t)) { correr(true); return; }
    esperar(0);
  }, { signal });
  // Los botones del formulario (agregar una opción, subir, quitar una regla…) cambian después de pintar.
  c.addEventListener('click', (e) => {
    const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('button'));
    if (!b || !intacto()) return;
    if (b.dataset.acc || /^mas-(bloque|pantalla|preg|enunciado)/.test(b.id)) { volcar(); return; }
    esperar(0);
  }, { capture: true, signal });
  const alCerrarDialogo = () => {
    if (!c.isConnected || !intacto()) { document.removeEventListener('ed-dialogo', alCerrarDialogo); return; }
    esperar(0);
  };
  document.addEventListener('ed-dialogo', alCerrarDialogo);
  return {
    /** Descarta lo que este formulario tenía por volcar (lo que se escribió ya lo leyó quien llama). */
    cancelar() { descartado = true; clearTimeout(reloj); if (S.pendiente === pendiente) S.pendiente = null; },
  };
}

/** @param {HTMLElement} c */
function idNuevoDe(c) { return /** @type {HTMLInputElement} */ ($('[data-k="id"]', c)).value.trim(); }

// ───────────────────────────── condiciones (C14) ─────────────────────────────

/** @param {string} [bloque] el bloque del elemento: dentro de uno que se repite se ofrece la vuelta */
const operandosEditor = (bloque) => operandos(S.def, S.catalogo, bloque ? { bloque } : {});
/** Lo que el armador haría con una condición: para saber si no se tocó. @param {unknown} e */
const normalizar = (e) => { const t = desdeArbol(e); return t ? aArbol(t) : e; };
/** La lectura en castellano (R39.2) de una condición. @param {unknown} e */
function leerCond(e) {
  return lectorCondiciones(operandosEditor())(e);
}

/** Lugar para un armador. @param {string} k @param {string} etq */
const condicion = (k, etq = 'Mostrar solo si') => `<div class="form-group"><label>${etq}</label><div data-armador="${k}"></div></div>`;

/** @param {HTMLElement} c @param {Record<string, unknown>} exprs @param {string} [bloque] */
function montarCondiciones(c, exprs, bloque) {
  const ops = operandosEditor(bloque);
  for (const [k, expr] of Object.entries(exprs)) {
    const caja = $(`[data-armador="${k}"]`, c);
    if (caja) S.arm[k] = montarArmador(caja, { expr, operandos: ops, vacio: 'Sin condición: se muestra siempre.' });
  }
}

/** La condición del armador `k`, o la original si equivale. @param {string} k @param {unknown} original */
function condicionDe(k, original) {
  const r = S.arm[k]?.valor();
  if (!r) return original;
  if (!r.ok) throw new Error(r.error);
  return condicionAplicada(original, r.expr ?? undefined, normalizar);
}

/** Escribe o borra una clave. @param {any} obj @param {string} k @param {unknown} v */
function fijar(obj, k, v) { if (v === undefined) delete obj[k]; else obj[k] = v; }

// ───────────────────────────── editor de filas: opciones y filas (C34, C48) ─────────────────────────────

/**
 * R34.2, R34.3, R34.4, R48.3: el editor de una lista de opciones o filas. Trabaja sobre una copia de
 * los objetos: cada cambio toca solo el atributo que se cambió, y lo que la fila no muestra queda.
 * @param {HTMLElement} caja
 * @param {{items: any[], nombre: string, exclusiva?: boolean, salto?: boolean, padres?: Set<string>|null, bloque?: string, libreria?: string}} o
 *   libreria: la variable de la pregunta, para guardar o insertar su lista en la librería (C73)
 * @returns {{valor: () => any[]}}
 */
function montarLista(caja, o) {
  /** @type {any[]} */ let items = structuredClone(o.items ?? []);
  const pantallas = S.def.bloques.flatMap((/** @type {any} */ b) => b.pantallas.map((/** @type {any} */ p) => p.id));
  const marcas = [['otro', 'O', 'Otro: pide especificar'], ...(o.exclusiva ? [['exclusiva', 'E', 'Exclusiva: no se combina con otras']] : []), ['fija', 'F', 'Fija: no se aleatoriza y siempre se muestra']];
  const pintar = () => {
    caja.innerHTML = `<table class="tabla-ed"><thead><tr><th>Código</th><th>Texto</th><th title="Otro, exclusiva, fija">Marcas</th>${o.padres ? '<th>Padre</th>' : ''}
        ${o.salto ? '<th>Saltar a</th>' : ''}<th></th></tr></thead><tbody>${items.map((x, i) => `<tr data-i="${i}">
        <td><input type="text" class="cod" data-f="codigo" /></td><td><input type="text" data-f="texto" /></td>
        <td class="nowrap">${marcas.map(([k, l, t]) => `<label class="check-inline" title="${esc(t)}"><input type="checkbox" data-m="${k}" ${x[k] ? 'checked' : ''} />${l}</label>`).join('')}</td>
        ${o.padres ? '<td><input type="text" class="cod" data-f="padre" /></td>' : ''}
        ${o.salto ? `<td><select class="fselect" data-f="ir_a"><option value="">—</option>${pantallas.map((p) => `<option ${p === x.ir_a ? 'selected' : ''}>${esc(p)}</option>`).join('')}
          ${x.ir_a && !pantallas.includes(x.ir_a) ? `<option selected>${esc(x.ir_a)}</option>` : ''}</select></td>` : ''}
        <td class="nowrap"><button type="button" class="btn btn-ghost btn-sm${x.mostrar_si ? ' con-cond' : ''}" data-cond="${i}" title="${esc(x.mostrar_si ? `Se muestra si ${leerCond(x.mostrar_si)}` : 'Agregar una condición para mostrarla')}">${x.mostrar_si ? 'ⓘ Condición' : 'Condición'}</button><button
          type="button" class="btn btn-ghost btn-sm" data-sube="${i}" title="Antes">↑</button><button type="button" class="btn btn-ghost btn-sm" data-baja="${i}" title="Después">↓</button><button
          type="button" class="btn btn-ghost btn-sm btn-del" data-quita="${i}" title="Quitar">×</button></td></tr>`).join('')}</tbody></table>
      ${items.length ? '' : `<div class="muted small">Sin ${esc(o.nombre)}s propias.</div>`}
      <div class="row mt"><button type="button" class="btn btn-outline btn-sm" data-mas>+ ${esc(o.nombre[0].toUpperCase() + o.nombre.slice(1))}</button>
        <button type="button" class="btn btn-outline btn-sm" data-pegar title="Líneas código;texto o código;texto;padre, de Excel o de un CSV">Pegar ${esc(o.nombre)}es</button>
        <button type="button" class="btn btn-outline btn-sm" data-csv>Importar CSV</button>
        ${o.libreria ? `<button type="button" class="btn btn-outline btn-sm" data-lib-guardar title="C73: con sus códigos y la marca de fija; sin condiciones ni saltos">Guardar la lista en la librería</button>
          <button type="button" class="btn btn-outline btn-sm" data-lib-insertar title="C73: una lista guardada; por omisión se agrega al final">Insertar lista de la librería</button>` : ''}${barraTexto('foco')}</div>`;
    $$('tbody tr', caja).forEach((tr) => {
      const x = items[Number(tr.dataset.i)];
      for (const e of $$('input[data-f]', tr)) /** @type {HTMLInputElement} */ (e).value = x[e.dataset.f ?? ''] ?? '';
    });
  };
  caja.oninput = (e) => {
    const t = /** @type {HTMLInputElement} */ (e.target);
    const tr = t.closest('tr');
    if (!tr || !t.dataset.f || t.tagName === 'SELECT') return;
    const x = items[Number(tr.dataset.i)];
    if (t.dataset.f === 'padre') fijar(x, 'padre', t.value.trim() || undefined); else x[t.dataset.f] = t.dataset.f === 'codigo' ? t.value.trim() : t.value;
  };
  caja.onchange = (e) => {
    const t = /** @type {HTMLInputElement} */ (e.target);
    const tr = t.closest('tr');
    if (!tr) return;
    const x = items[Number(tr.dataset.i)];
    if (t.dataset.m) fijar(x, t.dataset.m, t.checked ? true : undefined);
    if (t.dataset.f === 'ir_a') fijar(x, 'ir_a', t.value || undefined);
  };
  caja.onclick = async (e) => {
    const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('button'));
    if (!b) return;
    if (b.dataset.sube !== undefined) { items = moverEn(items, Number(b.dataset.sube), -1); pintar(); }
    else if (b.dataset.baja !== undefined) { items = moverEn(items, Number(b.dataset.baja), 1); pintar(); }
    else if (b.dataset.quita !== undefined) { items.splice(Number(b.dataset.quita), 1); pintar(); }
    else if (b.dataset.mas !== undefined) {
      const usados = new Set(items.map((x) => String(x.codigo)));
      let n = items.length + 1; while (usados.has(String(n))) n++;
      items.push({ codigo: String(n), texto: '' }); pintar();
      /** @type {HTMLInputElement|null} */ ($('tbody tr:last-child [data-f=texto]', caja))?.focus();
    } else if (b.dataset.cond !== undefined) {
      const i = Number(b.dataset.cond);
      const nueva = await editarCondicion(`Mostrar ${o.nombre} ${items[i].codigo} solo si`, items[i].mostrar_si, o.bloque);
      if (nueva !== null) { fijar(items[i], 'mostrar_si', nueva.expr); pintar(); }
    } else if (b.dataset.libGuardar !== undefined) {
      if (!items.length) { toast('La pregunta no tiene opciones para guardar.', 'err'); return; }
      H.guardarEnLibreria(contexto(), 'opciones', { id: o.libreria, opciones: items });
    } else if (b.dataset.libInsertar !== undefined) {
      const r = await H.elegirListaDeOpciones(items, insertarOpciones, anuncioInsertarOpciones);
      if (!r) return;
      items = r.opciones;
      pintar();
      // El formulario en vivo (C79) se entera de que la lista cambió.
      caja.dispatchEvent(new Event('change', { bubbles: true }));
      toast(`${r.agregadas} ${r.agregadas === 1 ? 'opción insertada' : 'opciones insertadas'}${r.repetidas.length ? `; ${r.repetidas.length} con un código que ya estaba no se tocaron` : ''}.`, 'ok');
    } else if (b.dataset.pegar !== undefined) pegar('');
    else if (b.dataset.csv !== undefined) {
      const f = document.createElement('input');
      f.type = 'file'; f.accept = '.csv,.txt,text/csv,text/plain';
      f.onchange = async () => { const a = /** @type {any} */ (f.files)[0]; if (a) pegar(await a.text()); };
      f.click();
    }
  };
  /** R48.3: antes de aplicar, cuántas se agregan, cuántas se reemplazan y qué líneas tienen error. @param {string} inicial */
  const pegar = async (inicial) => {
    const r = await modal({ titulo: `Pegar ${o.nombre}es`, ancho: 680, cuerpo: `<div class="field-hint">Una por línea: <span class="mono">código;texto</span>${o.padres ? ' o <span class="mono">código;texto;padre</span>' : ''}.
        Sirve copiar dos o tres columnas de Excel. Un código que ya existe reemplaza su texto y conserva lo demás.</div>
        <textarea class="finput json-area" id="pegado" style="min-height:220px !important"></textarea><div id="resumen" class="mt"></div>`,
    pie: '<button class="btn btn-dark" data-ok disabled>Cargar en la lista</button>' }, (m, cerrar) => {
      const area = /** @type {HTMLTextAreaElement} */ ($('#pegado', m));
      area.value = inicial;
      const ver = () => {
        const x = importarOpciones(items, area.value, { padres: o.padres ?? null });
        $('#resumen', m).innerHTML = `<div class="small"><b>${x.agregadas}</b> se agregan · <b>${x.reemplazadas}</b> se reemplazan${x.errores.length ? ` · <b class="txt-err">${x.errores.length} con error</b> (no se aplican)` : ''}</div>
          ${x.errores.length ? `<table class="tabla-mini mt"><tbody>${x.errores.slice(0, 50).map((y) => `<tr><td>línea ${y.linea}</td><td class="mono">${esc(y.texto)}</td><td>${esc(y.error)}</td></tr>`).join('')}</tbody></table>` : ''}`;
        /** @type {HTMLButtonElement} */ ($('[data-ok]', m)).disabled = !(x.agregadas + x.reemplazadas);
        return x;
      };
      area.oninput = ver;
      ver();
      $('[data-ok]', m).onclick = () => cerrar(ver());
      area.focus();
    });
    if (!r) return;
    items = r.opciones;
    pintar();
    toast(`${r.agregadas} agregadas, ${r.reemplazadas} reemplazadas.`, 'ok');
  };
  pintar();
  enlazarTexto(caja);
  return {
    valor: () => {
      const vistos = new Set();
      items.forEach((x, i) => {
        if (!String(x.codigo ?? '').trim()) throw new Error(`${o.nombre} ${i + 1}: falta el código`);
        if (vistos.has(String(x.codigo))) throw new Error(`el código ${x.codigo} está repetido en las ${o.nombre}es`);
        vistos.add(String(x.codigo));
      });
      return items;
    },
  };
}

/**
 * El armador en un diálogo, para la condición de una opción, una fila o una columna.
 * @param {string} titulo @param {unknown} expr @param {string} [bloque]
 * @returns {Promise<{expr: unknown}|null>} null si se cancela
 */
function editarCondicion(titulo, expr, bloque) {
  return modal({ titulo, ancho: 760, cuerpo: '<div id="arm-modal"></div>',
    pie: '<button class="btn btn-outline" data-quitar>Quitar la condición</button><button class="btn btn-dark" data-ok>Usar esta condición</button>' }, (caja, cerrar) => {
    const a = montarArmador($('#arm-modal', caja), { expr, operandos: operandosEditor(bloque), vacio: 'Sin condición: se muestra siempre.' });
    $('[data-quitar]', caja).onclick = () => cerrar({ expr: undefined });
    $('[data-ok]', caja).onclick = () => {
      const r = a.valor();
      if (!r.ok) { toast(r.error, 'err'); return; }
      cerrar({ expr: condicionAplicada(expr, r.expr ?? undefined, normalizar) });
    };
  });
}

// ───────────────────────────── columnas de una tabla (C49) ─────────────────────────────

/** R49.5: las columnas, cada una con su detalle y, si es categórica, sus opciones. @param {HTMLElement} caja @param {any[]} cols @param {string} [bloque] */
function montarColumnas(caja, cols, bloque) {
  let items = structuredClone(cols ?? []);
  const pintar = () => {
    caja.innerHTML = `<table class="tabla-ed"><thead><tr><th>Id</th><th>Encabezado</th><th>Tipo</th><th></th></tr></thead><tbody>${items.map((x, i) => `<tr data-i="${i}">
        <td class="mono">${esc(x.id)}</td><td>${esc(x.texto ?? '')}</td><td>${esc(x.tipo)}${x.opciones ? ` · ${x.opciones.length} opciones` : ''}${x.total !== undefined ? ` · suman ${esc(x.total)}` : ''}${x.mostrar_si ? ' ⓘ' : ''}</td>
        <td class="nowrap"><button type="button" class="btn btn-ghost btn-sm" data-edita="${i}">Editar…</button><button type="button" class="btn btn-ghost btn-sm" data-sube="${i}">↑</button><button
          type="button" class="btn btn-ghost btn-sm" data-baja="${i}">↓</button><button type="button" class="btn btn-ghost btn-sm btn-del" data-quita="${i}">×</button></td></tr>`).join('')}</tbody></table>
      <button type="button" class="btn btn-outline btn-sm mt" data-mas>+ Columna</button>`;
  };
  caja.onclick = async (e) => {
    const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('button'));
    if (!b) return;
    if (b.dataset.sube !== undefined) { items = moverEn(items, Number(b.dataset.sube), -1); pintar(); }
    else if (b.dataset.baja !== undefined) { items = moverEn(items, Number(b.dataset.baja), 1); pintar(); }
    else if (b.dataset.quita !== undefined) { items.splice(Number(b.dataset.quita), 1); pintar(); }
    else if (b.dataset.mas !== undefined) {
      const usados = new Set(items.map((x) => x.id));
      let n = items.length + 1; while (usados.has(`c${n}`)) n++;
      items.push({ id: `c${n}`, texto: `Columna ${n}`, tipo: 'texto' }); pintar();
    } else if (b.dataset.edita !== undefined) {
      const i = Number(b.dataset.edita);
      const x = await editarColumna(items[i], items.filter((_, j) => j !== i).map((y) => y.id), bloque);
      if (x) { items[i] = x; pintar(); }
    }
  };
  pintar();
  return { valor: () => items };
}

/** @param {any} col @param {string[]} otros los ids de las demás columnas @param {string} [bloque] @returns {Promise<any|null>} */
function editarColumna(col, otros, bloque) {
  return modal({ titulo: `Columna ${col.id}`, ancho: 820, cuerpo: '<div id="col"></div>', pie: '<button class="btn btn-dark" data-ok>Listo</button>' }, (caja, cerrar) => {
    let actual = col;
    /** @type {{valor: () => any[]}|null} */ let lista = null;
    const pintar = () => {
      const campos = camposDe('columna', actual);
      $('#col', caja).innerHTML = htmlCampos(campos) + (['simple', 'multiple'].includes(actual.tipo) ? '<div class="form-group"><label>Opciones</label><div id="col-ops"></div></div>' : '')
        + condicion('col-mostrar', 'Mostrar la columna solo si');
      cargarCampos(caja, campos, actual);
      lista = ['simple', 'multiple'].includes(actual.tipo) ? montarLista($('#col-ops', caja), { items: actual.opciones ?? [], nombre: 'opción', exclusiva: actual.tipo === 'multiple', bloque }) : null;
      S.arm['col-mostrar'] = montarArmador($('[data-armador="col-mostrar"]', caja), { expr: actual.mostrar_si, operandos: operandosEditor(bloque), vacio: 'Sin condición: se muestra siempre.' });
      $('[data-k="tipo"]', caja).onchange = () => { try { actual = leerColumna(); if (['simple', 'multiple'].includes(actual.tipo) && !actual.opciones) actual.opciones = [{ codigo: '1', texto: 'Opción 1' }]; if (actual.tipo !== 'numero') delete actual.total; pintar(); } catch (e) { toast(/** @type {any} */ (e).message, 'err'); } };
    };
    const leerColumna = () => {
      const campos = camposDe('columna', actual);
      const out = aplicarCampos(actual, campos, leerCrudos(caja, campos));
      if (out.id !== actual.id && otros.includes(out.id)) throw new Error(`ya hay una columna ${out.id}`);
      if (!/^[A-Za-z0-9_]+$/.test(out.id)) throw new Error('el id de la columna lleva letras, números o guión bajo');
      if (lista) { const v = lista.valor(); if (JSON.stringify(v) !== JSON.stringify(actual.opciones ?? [])) out.opciones = v; }
      fijar(out, 'mostrar_si', condicionDe('col-mostrar', actual.mostrar_si));
      return out;
    };
    pintar();
    $('[data-ok]', caja).onclick = () => { try { cerrar(leerColumna()); } catch (e) { toast(/** @type {any} */ (e).message, 'err'); } };
  });
}

// ───────────────────────────── origen de opciones y filas (C37), repetir (C38) ─────────────────────────────

const TOMAR = [['elegidas', 'las elegidas'], ['no_elegidas', 'las no elegidas'], ['todas', 'todas']];

/**
 * R37.4: «Propias» o «De otra pregunta», con uno o varios orígenes (R37.7) y la lista heredada en
 * solo lectura. Devuelve la declaración, o la original si no cambió.
 * @param {HTMLElement} caja @param {any} q @param {'opciones_desde'|'filas_desde'} campo @param {any[]} posibles
 */
function montarOrigen(caja, q, campo, posibles) {
  const original = q[campo];
  let lista = origenes(original).map((x) => ({ ...x }));
  const pintar = () => {
    const filas = lista.map((x, i) => `<div class="row origen" data-i="${i}"><select class="fselect" data-o="pregunta">${posibles.map((p) =>
        `<option value="${esc(p.id)}" ${p.id === x.pregunta ? 'selected' : ''}>${esc(p.id)} · ${esc((p.texto ?? '').slice(0, 50))}</option>`).join('')}
        ${posibles.some((p) => p.id === x.pregunta) ? '' : `<option selected value="${esc(x.pregunta)}">${esc(x.pregunta)} (no es un origen válido)</option>`}</select>
      <span class="small muted">tomar</span><select class="fselect" data-o="tomar" style="width:auto">${TOMAR.map(([v, t]) => `<option value="${v}" ${v === (x.tomar ?? 'elegidas') ? 'selected' : ''}>${t}</option>`).join('')}</select>
      <button type="button" class="btn btn-ghost btn-sm btn-del" data-quita="${i}">×</button></div>`).join('');
    const prueba = { ...q, [campo]: valor() };
    const heredadas = campo === 'opciones_desde' ? opcionesEstaticas({ ...S.def, bloques: reemplazarPregunta(S.def, prueba).bloques }, q.id).filter((/** @type {any} */ o) => o.heredada) : [];
    caja.innerHTML = `${filas || `<div class="muted small">Sin origen: ${campo === 'opciones_desde' ? 'las opciones son las propias' : 'las filas son las propias'}.</div>`}
      <button type="button" class="btn btn-outline btn-sm" data-mas ${posibles.length ? '' : 'disabled title="No hay una pregunta simple o múltiple anterior"'}>+ Origen</button>
      ${heredadas.length ? `<div class="heredadas"><div class="small muted">Lo heredado (solo lectura; en el puesto se arma con lo que se respondió):</div>
        ${heredadas.map((/** @type {any} */ o) => `<span class="chip">${esc(o.codigo)} · ${esc(o.texto)}</span>`).join('')}</div>` : ''}`;
  };
  const valor = () => {
    if (!lista.length) return undefined;
    const norm = lista.map((x) => ({ ...x, tomar: x.tomar ?? 'elegidas' }));
    const orig = origenes(original).map((x) => ({ ...x, tomar: x.tomar ?? 'elegidas' }));
    if (JSON.stringify(norm) === JSON.stringify(orig)) return original;
    const limpia = lista.map((x) => { const y = { ...x }; if (!y.tomar) y.tomar = 'elegidas'; return y; });
    return limpia.length === 1 && !Array.isArray(original) ? limpia[0] : limpia;
  };
  caja.onchange = (e) => {
    const t = /** @type {HTMLSelectElement} */ (e.target);
    const fila = t.closest('[data-i]');
    if (!fila || !t.dataset.o) return;
    lista[Number(/** @type {HTMLElement} */ (fila).dataset.i)][t.dataset.o] = t.value;
    pintar();
  };
  caja.onclick = (e) => {
    const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('button'));
    if (!b) return;
    if (b.dataset.quita !== undefined) lista.splice(Number(b.dataset.quita), 1);
    else if (b.dataset.mas !== undefined && posibles.length) lista.push({ pregunta: posibles[posibles.length - 1].id, tomar: 'elegidas' });
    pintar();
  };
  pintar();
  return { valor };
}

/** Una copia de la definición con la pregunta reemplazada. @param {any} def @param {any} q */
function reemplazarPregunta(def, q) {
  const d = structuredClone(def);
  const l = ubicarPregunta(d, q.id);
  if (l) l.p.preguntas[l.qi] = q;
  return d;
}

/** Las simples y múltiples anteriores a un bloque, fuera de bloques que se repiten (C38). @param {any} b */
function origenesDeBloque(b) {
  const orden = preguntasEnOrden(S.def);
  const primero = orden.findIndex((x) => x.b === b || x.b.id === b.id);
  return orden.filter((x, i) => (primero < 0 || i < primero) && x.b.id !== b.id && !x.b.repetir && ['simple', 'multiple'].includes(x.q.tipo)).map((x) => x.q);
}

/** Un número o una expresión escrita como JSON («3», o {"var": "P2"}). @param {string} t @param {string} etq */
function numeroOExpr(t, etq) {
  const s = t.trim();
  if (!s) throw new Error(`${etq}: falta el valor`);
  if (/^-?\d+$/.test(s)) return Number(s);
  try { return JSON.parse(s); } catch { throw new Error(`${etq}: un número o una expresión JSON como {"var": "P2"}`); }
}
/** @param {unknown} v */
const mostrarNumeroOExpr = (v) => (v === undefined ? '' : typeof v === 'number' ? String(v) : JSON.stringify(v));

// ───────────────────────────── paneles ─────────────────────────────

function pintarPropiedades() {
  const c = $('#props');
  S.arm = {};
  const s = S.sel;
  if (!s) { c.innerHTML = '<div class="empty-state">Elegí un elemento de la estructura.</div>'; return; }
  if (s.tipo === 'cuestionario') return panelCuestionario(c);
  if (s.tipo === 'bloque') return panelBloque(c, s.bloque);
  if (s.tipo === 'pantalla') return panelPantalla(c, s.pantalla);
  return panelPregunta(c, s.pregunta);
}

/** Los comentarios del elemento, al pie de su panel (R45.2). @param {string} id */
function htmlComentarios(id) {
  const cs = S.comentarios.filter((/** @type {any} */ k) => k.elemento === id);
  if (!cs.length) return '';
  // C89 (R89.4): los de otra revisión u otra versión se distinguen de los de la que se mira.
  const actual = actualDe(S);
  return `<div class="coment-lista mt"><div class="small muted">Comentarios</div>${cs.map((/** @type {any} */ k) => {
    const c = cabeceraComentario(k, actual, esc, fechaHora);
    return `<div class="coment ${c.clase}"><div class="small">${c.cabecera}</div><div>${esc(k.texto)}</div></div>`;
  }).join('')}</div>`;
}

/** @param {HTMLElement} c */
function panelCuestionario(c) {
  const d = S.def;
  const campos = camposDe('cuestionario', d);
  c.innerHTML = `<div class="card-header-title mb">Cuestionario</div>${htmlCampos(campos)}
    <div class="form-group"><label>Ramas A/B (C42)</label><div id="ramas"></div><div class="field-hint">Cada caso cae en una rama según su semilla, en proporción al peso.
      La rama se usa en «Mostrar solo si» y se exporta como <span class="mono">_RAMA</span>.</div></div>
    <div class="form-group"><label>Aleatorizar bloques entre sí (C42)</label><textarea class="finput" id="aleatorizar-bloques" placeholder="B2, B3&#10;B5, B6, B7"></textarea>
      <div class="field-hint">Un grupo por línea; el orden de los bloques de un grupo se aleatoriza entre las posiciones que ocupan. Los que no están en ningún grupo quedan en su lugar.</div></div>
    <div class="form-group"><label>Rotar bloques entre sí (C84)</label><textarea class="finput" id="rotar-bloques" placeholder="B2, B3, B4"></textarea>
      <div class="field-hint">Un grupo por línea; los bloques de un grupo se corren un lugar de un caso al siguiente, así cada uno sale primero en uno de cada n casos. Un bloque va en un solo grupo, de Aleatorizar o de Rotar.</div></div>
    ${AYUDA_REF}<div class="row"><button class="btn btn-outline btn-sm" id="mas-bloque2">+ Bloque</button></div>`;
  cargarCampos(c, campos, d);
  enlazarTexto(c);
  const ramas = montarRamas($('#ramas', c), d.ramas);
  const textoGrupos = (/** @type {any} */ g) => (g ?? []).map((/** @type {string[]} */ x) => x.join(', ')).join('\n');
  /** @type {HTMLTextAreaElement} */ ($('#aleatorizar-bloques', c)).value = textoGrupos(d.aleatorizar_bloques);
  /** @type {HTMLTextAreaElement} */ ($('#rotar-bloques', c)).value = textoGrupos(d.rotar_bloques);
  $('#mas-bloque2', c).onclick = () => $('#mas-bloque').click();
  enVivo(c, () => {
    let nuevo = aplicarFormulario(c, campos, d);
    fijar(nuevo, 'ramas', ramas.valor());
    for (const [sel, clave, nombre] of [['#aleatorizar-bloques', 'aleatorizar_bloques', 'Aleatorizar bloques'], ['#rotar-bloques', 'rotar_bloques', 'Rotar bloques']]) {
      const t = /** @type {HTMLTextAreaElement} */ ($(sel, c)).value;
      if (t === textoGrupos(d[clave])) continue;
      const grupos = t.split('\n').map((l) => l.split(/[,;\s]+/).map((x) => x.trim()).filter(Boolean)).filter((g) => g.length);
      for (const g of grupos) for (const b of g) if (!d.bloques.some((/** @type {any} */ x) => x.id === b)) throw new Error(`${nombre}: no existe el bloque ${b}`);
      fijar(nuevo, clave, grupos.length ? grupos : undefined);
    }
    const id = idNuevoDe(c);
    if (!id) throw new Error('Identificador: no puede quedar vacío');
    if (id !== d.id) nuevo.id = id;
    return { def: nuevo };
  }, { repintar: () => false });
}

/** @param {HTMLElement} caja @param {any[]|undefined} original */
function montarRamas(caja, original) {
  let items = structuredClone(original ?? []);
  const pintar = () => {
    caja.innerHTML = `${items.map((x, i) => `<div class="row" data-i="${i}"><input type="text" class="cod" data-r="id" value="${esc(x.id)}" /><span class="small muted">peso</span>
      <input type="number" min="0" step="any" data-r="peso" value="${esc(x.peso)}" style="width:90px" /><button type="button" class="btn btn-ghost btn-sm btn-del" data-quita="${i}">×</button></div>`).join('')
      || '<div class="muted small">Sin ramas.</div>'}<button type="button" class="btn btn-outline btn-sm" data-mas>+ Rama</button>`;
  };
  caja.oninput = (e) => {
    const t = /** @type {HTMLInputElement} */ (e.target);
    const f = t.closest('[data-i]');
    if (!f || !t.dataset.r) return;
    const x = items[Number(/** @type {HTMLElement} */ (f).dataset.i)];
    x[t.dataset.r] = t.dataset.r === 'peso' ? Number(t.value) : t.value.trim();
  };
  caja.onclick = (e) => {
    const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('button'));
    if (!b) return;
    if (b.dataset.quita !== undefined) items.splice(Number(b.dataset.quita), 1);
    else if (b.dataset.mas !== undefined) items.push({ id: String.fromCharCode(65 + items.length), peso: 50 });
    pintar();
  };
  pintar();
  return {
    valor: () => {
      if (JSON.stringify(items) === JSON.stringify(original ?? [])) return original;
      const ids = new Set();
      for (const x of items) {
        if (!x.id) throw new Error('una rama no tiene id');
        if (ids.has(x.id)) throw new Error(`la rama ${x.id} está repetida`);
        if (!(x.peso > 0)) throw new Error(`la rama ${x.id} necesita un peso mayor que cero`);
        ids.add(x.id);
      }
      return items.length ? items : undefined;
    },
  };
}

/** @param {HTMLElement} c @param {string} id */
function panelBloque(c, id) {
  const b = S.def.bloques.find((/** @type {any} */ x) => x.id === id);
  const campos = camposDe('bloque', b);
  const posibles = origenesDeBloque(b);
  const rep = b.repetir;
  const modo = !rep ? '' : 'por' in rep ? 'por' : 'veces';
  c.innerHTML = `<div class="row between mb"><div class="card-header-title">Bloque ${esc(b.id)}</div>${htmlAcciones('bloque')}</div>${htmlCampos(campos)}
    ${condicion('mostrar_si')}
    <div class="form-group"><label>Repetir (C38)</label><div class="row"><select class="fselect" id="rep-modo" style="width:auto">
        <option value="">No se repite</option><option value="por">Por cada respuesta de…</option><option value="veces">Un número de veces</option></select>
      <span id="rep-por" class="row"><select class="fselect" id="rep-pregunta" style="width:auto">${posibles.map((q) => `<option value="${esc(q.id)}">${esc(q.id)} · ${esc((q.texto ?? '').slice(0, 40))}</option>`).join('')}
        ${rep?.por && !posibles.some((q) => q.id === rep.por) ? `<option value="${esc(rep.por)}">${esc(rep.por)} (no es un origen válido)</option>` : ''}</select>
        <span class="small muted">tomar</span><select class="fselect" id="rep-tomar" style="width:auto">${TOMAR.map(([v, t]) => `<option value="${v}">${t}</option>`).join('')}</select></span>
      <input type="text" id="rep-veces" placeholder='3, o {"var": "P2"}' style="width:200px" /></div>
      <div class="field-hint">Dentro del bloque, cada pregunta guarda una respuesta por vuelta (<span class="mono">P6[3]</span>) y los textos pueden usar
        <span class="mono">{iter.texto}</span> y <span class="mono">{iter.codigo}</span>. Un salto dentro del bloque queda en la vuelta.</div></div>
    <div class="row"><button class="btn btn-outline btn-sm" id="mas-pantalla">+ Pantalla</button></div>
    ${htmlComentarios(b.id)}`;
  cargarCampos(c, campos, b);
  enlazarAcciones(c, 'bloque', b.id);
  montarCondiciones(c, { mostrar_si: b.mostrar_si }, b.id);
  const sel = /** @type {HTMLSelectElement} */ ($('#rep-modo', c));
  sel.value = modo;
  /** @type {HTMLSelectElement} */ ($('#rep-pregunta', c)).value = rep?.por ?? posibles[posibles.length - 1]?.id ?? '';
  /** @type {HTMLSelectElement} */ ($('#rep-tomar', c)).value = rep?.tomar ?? 'elegidas';
  /** @type {HTMLInputElement} */ ($('#rep-veces', c)).value = mostrarNumeroOExpr(rep?.veces);
  const ver = () => { $('#rep-por', c).hidden = sel.value !== 'por'; $('#rep-veces', c).hidden = sel.value !== 'veces'; };
  sel.onchange = ver; ver();
  $('#mas-pantalla', c).onclick = () => {
    const d = structuredClone(S.def);
    const pid = idNuevo('S', idsUsados(d));
    d.bloques.find((/** @type {any} */ x) => x.id === b.id).pantallas.push({ id: pid, preguntas: [] });
    cambiar(d, { tipo: 'pantalla', pantalla: pid });
  };
  enVivo(c, () => {
    const nb = aplicarFormulario(c, campos, b);
    fijar(nb, 'mostrar_si', condicionDe('mostrar_si', b.mostrar_si));
    const m = sel.value;
    /** @type {any} */ let r;
    if (m === 'por') r = { por: /** @type {HTMLSelectElement} */ ($('#rep-pregunta', c)).value, tomar: /** @type {HTMLSelectElement} */ ($('#rep-tomar', c)).value };
    else if (m === 'veces') r = { veces: numeroOExpr(/** @type {HTMLInputElement} */ ($('#rep-veces', c)).value, 'Repetir') };
    if (m === modo && rep) {
      // Sin cambios en lo que se ve, queda el objeto original (con sus otros atributos).
      const igual = m === 'por' ? r.por === rep.por && r.tomar === (rep.tomar ?? 'elegidas') : JSON.stringify(r.veces) === JSON.stringify(rep.veces);
      r = igual ? rep : { ...rep, ...r };
    }
    if (m === 'por' && !r.por) throw new Error('Repetir: no hay una pregunta simple o múltiple antes del bloque');
    fijar(nb, 'repetir', r);
    const d = structuredClone(S.def);
    d.bloques[d.bloques.findIndex((/** @type {any} */ x) => x.id === b.id)] = nb;
    const nuevo = idNuevoDe(c);
    return { def: nuevo !== b.id ? renombrar(d, 'bloque', b.id, nuevo) : d, sel: { tipo: 'bloque', bloque: nuevo } };
  });
}

/** @param {HTMLElement} c @param {string} pid */
function panelPantalla(c, pid) {
  const loc = ubicarPantalla(S.def, pid);
  if (!loc) return;
  const p = loc.p;
  const campos = camposDe('pantalla', p);
  c.innerHTML = `<div class="row between mb"><div class="card-header-title">Pantalla ${esc(p.id)}</div>${htmlAcciones('pantalla')}</div>${htmlCampos(campos)}
    ${AYUDA_REF}${condicion('mostrar_si')}
    <div class="form-group"><label>Flujo (reglas en orden; la primera que aplica gana)</label>
      <div class="field-hint">Un «Saltar a» de una opción de pregunta simple se aplica <b>antes</b> que estas reglas: así lo hace el motor.</div>
      <div id="reglas"></div><button type="button" class="btn btn-outline btn-sm" id="mas-regla">+ Regla</button></div>
    <div class="form-group"><label>Validaciones de pantalla</label><div id="validaciones"></div>
      <button type="button" class="btn btn-outline btn-sm" id="mas-val">+ Validación</button></div>
    <div class="row"><button class="btn btn-outline btn-sm" id="mas-preg">+ Pregunta</button>
      <button class="btn btn-outline btn-sm" id="mas-enunciado" title="Un texto que se lee y no pregunta nada: no ocupa variable (C91)">+ Enunciado</button></div>
    ${htmlComentarios(p.id)}`;
  cargarCampos(c, campos, p);
  enlazarTexto(c);
  enlazarAcciones(c, 'pantalla', p.id);
  montarCondiciones(c, { mostrar_si: p.mostrar_si }, loc.b.id);
  const reglas = montarReglas($('#reglas', c), $('#mas-regla', c), p.siguiente, loc.b);
  const vals = montarValidaciones($('#validaciones', c), $('#mas-val', c), p.validaciones, loc.b.id);
  $('#mas-preg', c).onclick = () => {
    const d = structuredClone(S.def);
    const id = idNuevo('P', idsUsados(d));
    ubicarPantalla(d, p.id)?.p.preguntas.push({ id, tipo: 'simple', texto: '', opciones: [{ codigo: '1', texto: 'Opción 1' }] });
    cambiar(d, { tipo: 'pregunta', pregunta: id });
  };
  // C91: un enunciado comparte los identificadores con las preguntas (E1, E2…), aunque no sea variable.
  $('#mas-enunciado', c).onclick = () => {
    const d = structuredClone(S.def);
    const id = idNuevo('E', idsUsados(d));
    ubicarPantalla(d, p.id)?.p.preguntas.push({ id, tipo: 'enunciado', texto: '' });
    cambiar(d, { tipo: 'pregunta', pregunta: id });
  };
  enVivo(c, () => {
    const np = aplicarFormulario(c, campos, p);
    fijar(np, 'mostrar_si', condicionDe('mostrar_si', p.mostrar_si));
    fijar(np, 'siguiente', reglas.valor());
    fijar(np, 'validaciones', vals.valor());
    const d = structuredClone(S.def);
    const l = /** @type {any} */ (ubicarPantalla(d, p.id));
    l.b.pantallas[l.pi] = np;
    const nuevo = idNuevoDe(c);
    return { def: nuevo !== p.id ? renombrar(d, 'pantalla', p.id, nuevo) : d, sel: { tipo: 'pantalla', pantalla: nuevo } };
  });
}

/**
 * Las reglas del flujo, cada una con su armador: «si … ir a / terminar con». Trabaja sobre copias de
 * las reglas; lo que no se toca queda como estaba (C34).
 * @param {HTMLElement} caja @param {HTMLElement} mas @param {any[]|undefined} original @param {any} b el bloque
 */
function montarReglas(caja, mas, original, b) {
  /** @type {any[]} */ const items = structuredClone(original ?? []);
  // C38: dentro de un bloque que se repite, un salto solo va a pantallas del mismo bloque.
  const pantallas = (b.repetir ? [b] : S.def.bloques).flatMap((/** @type {any} */ x) => x.pantallas.map((/** @type {any} */ y) => y.id));
  /** @type {Record<number, any>} */ let arms = {};
  const sincronizar = () => { items.forEach((r, i) => { const e = arms[i]?.borrador(); fijar(r, 'si', e === null ? undefined : e); }); };
  const pintar = () => {
    caja.innerHTML = items.map((r, i) => `<div class="regla" data-regla="${i}"><div class="row between"><b class="small">Regla ${i + 1}</b>
        <span>${i ? `<button type="button" class="btn btn-ghost btn-sm" data-subir="${i}" title="Antes">↑</button>` : ''}<button type="button" class="btn btn-ghost btn-sm" data-quitar="${i}" title="Quitar la regla">×</button></span></div>
      <div class="small muted">Si se cumple</div><div data-arm-regla="${i}"></div>
      <div class="row mt"><span class="small muted">entonces</span><select class="fselect" data-destino="${i}" style="width:auto">
        <option value="ir_a" ${'fin' in r ? '' : 'selected'}>ir a la pantalla</option><option value="fin" ${'fin' in r ? 'selected' : ''}>terminar con la disposición</option></select>
        ${'fin' in r ? `<select class="fselect" data-fin="${i}" style="width:auto" title="Las disposiciones con que puede terminar el cuestionario, de la versión del diccionario de este estudio">${opcionesFin(S.finales, r.fin)}</select>
            ${fueraDeLista(S.finales, r.fin) ? '<span class="badge badge-warn" title="Este código no es una de las disposiciones con que puede terminar el cuestionario en la versión del diccionario de este estudio. Se conserva como está hasta que elijas otra.">fuera de lista</span>' : ''}`
          : `<select class="fselect" data-ir-a="${i}" style="width:auto">${pantallas.map((x) => `<option ${x === r.ir_a ? 'selected' : ''}>${esc(x)}</option>`).join('')}
            ${r.ir_a && !pantallas.includes(r.ir_a) ? `<option selected>${esc(r.ir_a)}</option>` : ''}</select>`}</div></div>`).join('')
      || '<div class="muted small">Sin reglas: después de esta pantalla viene la siguiente.</div>';
    const ops = operandosEditor(b.id);
    arms = {};
    items.forEach((r, i) => { arms[i] = montarArmador($(`[data-arm-regla="${i}"]`, caja), { expr: r.si, operandos: ops, vacio: 'Sin condición: la regla se aplica siempre.' }); });
  };
  caja.onclick = (e) => {
    const x = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('[data-quitar],[data-subir]'));
    if (!x) return;
    sincronizar();
    if (x.dataset.quitar !== undefined) items.splice(Number(x.dataset.quitar), 1);
    else { const i = Number(x.dataset.subir); [items[i - 1], items[i]] = [items[i], items[i - 1]]; }
    pintar();
  };
  caja.onchange = (e) => {
    const t = /** @type {HTMLInputElement} */ (e.target);
    if (t.dataset.destino !== undefined) {
      sincronizar();
      const r = items[Number(t.dataset.destino)];
      // C68, R68.5: se precarga la primera disposición válida de la versión del estudio, no un 20 fijo.
      if (t.value === 'fin') { delete r.ir_a; r.fin = finPrecargado(S.finales); } else { delete r.fin; r.ir_a = pantallas[0]; }
      pintar();
    } else if (t.dataset.irA !== undefined) items[Number(t.dataset.irA)].ir_a = t.value;
    else if (t.dataset.fin !== undefined) {
      // R68.4: elegir otra saca la marca de fuera de lista; el fuera de lista vuelve con su valor tal cual.
      const r = items[Number(t.dataset.fin)];
      const fuera = /** @type {HTMLSelectElement} */ (/** @type {unknown} */ (t)).selectedOptions[0]?.dataset.fueraDeLista !== undefined;
      if (!fuera) r.fin = leerFin(t.value);
      sincronizar();
      pintar();
    }
  };
  mas.onclick = () => { sincronizar(); items.push({ ir_a: pantallas[0] }); pintar(); };
  pintar();
  return {
    valor: () => {
      const orig = original ?? [];
      const out = items.map((r, i) => {
        const res = arms[i].valor();
        if (!res.ok) throw new Error(`regla ${i + 1}: ${res.error}`);
        const y = { ...r };
        const antes = orig.find((/** @type {any} */ o) => JSON.stringify({ ...o, si: undefined }) === JSON.stringify({ ...r, si: undefined }) && JSON.stringify(normalizar(o.si)) === JSON.stringify(res.expr ?? null));
        fijar(y, 'si', antes ? antes.si : condicionAplicada(r.si, res.expr ?? undefined, normalizar));
        if ('fin' in y && !Number.isInteger(y.fin)) throw new Error(`regla ${i + 1}: falta el código de disposición`);
        return y;
      });
      if (JSON.stringify(out) === JSON.stringify(orig)) return original;
      return out.length ? out : undefined;
    },
  };
}

/**
 * Las validaciones de la pantalla: «es un error si …», el mensaje y si bloquea o solo avisa (C36).
 * @param {HTMLElement} caja @param {HTMLElement} mas @param {any[]|undefined} original @param {string} bloque
 */
function montarValidaciones(caja, mas, original, bloque) {
  /** @type {any[]} */ const items = structuredClone(original ?? []);
  /** @type {Record<number, any>} */ let arms = {};
  const sincronizar = () => { items.forEach((v, i) => { const e = arms[i]?.borrador(); fijar(v, 'si', e === null ? undefined : e); }); };
  const pintar = () => {
    caja.innerHTML = items.map((v, i) => `<div class="regla"><div class="row between"><b class="small">Validación ${i + 1}</b>
        <span class="row"><select class="fselect" data-tipo="${i}" style="width:auto" title="C36"><option value="bloquea">Bloquea</option><option value="aviso" ${v.tipo === 'aviso' ? 'selected' : ''}>Aviso: se confirma y sigue</option></select>
        <button type="button" class="btn btn-ghost btn-sm" data-quitar="${i}" title="Quitar la validación">×</button></span></div>
      <div class="small muted">${v.tipo === 'aviso' ? 'Avisa si se cumple' : 'Es un error si se cumple'}</div><div data-arm-val="${i}"></div>
      <div class="form-group mt"><label>Mensaje para el encuestador</label><input type="text" data-error="${i}" /></div></div>`).join('')
      || '<div class="muted small">Sin validaciones de pantalla.</div>';
    items.forEach((v, i) => { /** @type {HTMLInputElement} */ ($(`[data-error="${i}"]`, caja)).value = v.error ?? ''; });
    const ops = operandosEditor(bloque);
    arms = {};
    items.forEach((v, i) => { arms[i] = montarArmador($(`[data-arm-val="${i}"]`, caja), { expr: v.si, operandos: ops, vacio: 'Armá la combinación de respuestas que no se acepta.' }); });
  };
  caja.onclick = (e) => {
    const x = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('[data-quitar]'));
    if (!x) return;
    sincronizar();
    items.splice(Number(x.dataset.quitar), 1);
    pintar();
  };
  caja.oninput = (e) => { const t = /** @type {HTMLInputElement} */ (e.target); if (t.dataset.error !== undefined) items[Number(t.dataset.error)].error = t.value; };
  caja.onchange = (e) => {
    const t = /** @type {HTMLSelectElement} */ (e.target);
    if (t.dataset.tipo === undefined) return;
    sincronizar();
    const v = items[Number(t.dataset.tipo)];
    // «bloquea» es el valor por defecto: una validación que no lo decía sigue sin decirlo.
    if (t.value === 'aviso') v.tipo = 'aviso'; else if (v.tipo === 'aviso') delete v.tipo;
    pintar();
  };
  mas.onclick = () => { sincronizar(); items.push({ error: '' }); pintar(); };
  pintar();
  return {
    valor: () => {
      const orig = original ?? [];
      const out = items.map((v, i) => {
        const res = arms[i].valor();
        if (!res.ok) throw new Error(`validación ${i + 1}: ${res.error}`);
        const y = { ...v };
        const previo = orig[i];
        fijar(y, 'si', previo && JSON.stringify(normalizar(previo.si)) === JSON.stringify(res.expr ?? null) ? previo.si : (res.expr ?? undefined));
        if (y.si === undefined) throw new Error(`validación ${i + 1}: falta la condición`);
        if (!String(y.error ?? '').trim()) throw new Error(`validación ${i + 1}: falta el mensaje`);
        return y;
      });
      if (JSON.stringify(out) === JSON.stringify(orig)) return original;
      return out.length ? out : undefined;
    },
  };
}

/** @param {HTMLElement} c @param {string} qid */
function panelPregunta(c, qid) {
  const loc = ubicarPregunta(S.def, qid);
  if (!loc) return;
  const q = loc.q;
  const bloque = loc.b.id;
  const t = q.tipo;
  const campos = camposDe('pregunta', q);
  const conOrigen = ['simple', 'multiple'].includes(t);
  // C91, R91.3: un enunciado no se ofrece para precargar (C98: una oculta tampoco).
  const anteriores = anterioresReferenciables(S.def, q.id);
  const simplesAnteriores = anteriores.filter((x) => x.q.tipo === 'simple').map((x) => x.q);
  const posibles = (/** @type {string[]} */ tipos) => anteriores.filter((x) => tipos.includes(x.q.tipo) && !x.b.repetir && x.p !== loc.p).map((x) => x.q);
  const pre = q.precargar;
  const modoPre = !pre ? '' : 'guia' in pre ? 'guia' : 'pregunta';
  c.innerHTML = `<div class="row between mb"><div class="card-header-title">${t === 'enunciado' ? 'Enunciado' : 'Pregunta'} ${esc(q.id)}</div>${htmlAcciones('pregunta')}</div>${htmlCampos(campos)}${AYUDA_REF}
    ${t === 'enunciado' ? '<div class="field-hint">Un enunciado se lee y no pregunta nada (C91): no ocupa variable, no sale en la exportación y nada lo puede nombrar. Sus palabras cuentan en la duración estimada.</div>' : ''}
    ${CON_OPCIONES.includes(t) ? `<div class="form-group"><label>${t === 'grilla' ? 'Opciones de cada fila' : 'Opciones'}</label>
      ${conOrigen ? '<div class="small muted">De otra pregunta (C37): las opciones salen de lo que se respondió en ella; las propias van al final.</div><div id="origen-op"></div>' : ''}
      ${t === 'simple' ? `<div class="row mt"><span class="small muted">En cascada de (C48)</span><select class="fselect" id="cascada" style="width:auto"><option value="">—</option>
        ${simplesAnteriores.map((x) => `<option value="${esc(x.id)}">${esc(x.id)}</option>`).join('')}${q.cascada_de && !simplesAnteriores.some((x) => x.id === q.cascada_de) ? `<option value="${esc(q.cascada_de)}">${esc(q.cascada_de)} (no es válida)</option>` : ''}</select>
        <span class="field-hint">Se muestran las opciones cuyo padre es la respuesta a esa pregunta.</span></div>` : ''}
      <div id="opciones" class="mt"></div></div>` : ''}
    ${CON_FILAS.includes(t) ? `<div class="form-group"><label>Filas</label>
      <div class="row"><span class="small muted">Las filas</span><select class="fselect" id="filas-modo" style="width:auto"><option value="">son propias</option><option value="desde">vienen de otra pregunta (C37)</option>
        ${t === 'tabla' ? '<option value="veces">son un número (C49)</option>' : ''}</select><input type="text" id="filas-veces" placeholder='3, o {"var": "P2"}' style="width:200px" /></div>
      <div id="origen-filas"></div><div id="filas" class="mt"></div></div>` : ''}
    ${t === 'tabla' ? '<div class="form-group"><label>Columnas (C49)</label><div id="columnas"></div></div>' : ''}
    ${t !== 'formula' && t !== 'enunciado' ? `<div class="form-group"><label>Precargar (C44)</label><div class="row"><select class="fselect" id="pre-modo" style="width:auto"><option value="">Sin precarga</option>
        <option value="guia">Con una propiedad de la guía</option><option value="pregunta">Con la respuesta a otra pregunta</option></select>
      <select class="fselect" id="pre-guia" style="width:auto">${S.catalogo.map((/** @type {any} */ x) => `<option value="${esc(x.clave)}">${esc(x.etiqueta)} (${esc(x.clave)})</option>`).join('')}
        ${pre?.guia && !S.catalogo.some((/** @type {any} */ x) => x.clave === pre.guia) ? `<option value="${esc(pre.guia)}">${esc(pre.guia)} (inactiva)</option>` : ''}</select>
      <select class="fselect" id="pre-pregunta" style="width:auto">${anteriores.map((x) => `<option value="${esc(x.q.id)}">${esc(x.q.id)}</option>`).join('')}
        ${pre?.pregunta && !anteriores.some((x) => x.q.id === pre.pregunta) ? `<option value="${esc(pre.pregunta)}">${esc(pre.pregunta)} (no es anterior)</option>` : ''}</select></div>
      <div class="field-hint">La respuesta aparece cargada y el encuestador la confirma o la cambia.</div></div>` : ''}
    ${condicion('mostrar_si')}
    ${htmlComentarios(q.id)}`;
  cargarCampos(c, campos, q);
  enlazarTexto(c);
  enlazarAcciones(c, 'pregunta', q.id);
  montarCondiciones(c, { mostrar_si: q.mostrar_si }, bloque);
  // Cambiar el tipo aplica lo que hay en el formulario con el tipo nuevo, para mostrar sus campos.
  $('[data-k="tipo"]', c).onchange = () => intentar(() => cambiar(leerPregunta2(true), { tipo: 'pregunta', pregunta: q.id }));

  const origenOp = conOrigen ? montarOrigen($('#origen-op', c), q, 'opciones_desde', posibles(['simple', 'multiple'])) : null;
  const casc = /** @type {HTMLSelectElement|null} */ ($('#cascada', c));
  if (casc) casc.value = q.cascada_de ?? '';
  const padresDe = (/** @type {string} */ id) => (id ? new Set(opcionesEstaticas(S.def, id).map((/** @type {any} */ o) => String(o.codigo))) : null);
  /** @type {{valor: () => any[]}|null} */ let opciones = null;
  if (CON_OPCIONES.includes(t)) {
    opciones = montarLista($('#opciones', c), { items: q.opciones ?? [], nombre: 'opción', exclusiva: t === 'multiple', salto: t === 'simple', padres: q.cascada_de ? padresDe(q.cascada_de) : null, bloque, libreria: q.id });
    // Elegir la pregunta de la cascada muestra la columna «padre», con lo que ya se cargó.
    if (casc) casc.onchange = () => {
      let actuales; try { actuales = /** @type {any} */ (opciones).valor(); } catch { actuales = q.opciones ?? []; }
      opciones = montarLista($('#opciones', c), { items: actuales, nombre: 'opción', salto: true, padres: casc.value ? padresDe(casc.value) : null, bloque, libreria: q.id });
    };
  }

  /** @type {{valor: () => any}|null} */ let origenFilas = null;
  /** @type {{valor: () => any[]}|null} */ let filas = null;
  const filasModo = /** @type {HTMLSelectElement|null} */ ($('#filas-modo', c));
  if (filasModo) {
    filasModo.value = q.filas_desde ? 'desde' : q.filas_veces !== undefined ? 'veces' : '';
    /** @type {HTMLInputElement} */ ($('#filas-veces', c)).value = mostrarNumeroOExpr(q.filas_veces);
    origenFilas = montarOrigen($('#origen-filas', c), q, 'filas_desde', posibles(['simple', 'multiple']));
    filas = montarLista($('#filas', c), { items: q.filas ?? [], nombre: 'fila', bloque });
    const ver = () => {
      $('#origen-filas', c).hidden = filasModo.value !== 'desde';
      $('#filas-veces', c).hidden = filasModo.value !== 'veces';
      $('#filas', c).hidden = filasModo.value === 'veces';
    };
    filasModo.onchange = ver; ver();
  }
  const columnas = t === 'tabla' ? montarColumnas($('#columnas', c), q.columnas ?? [], bloque) : null;

  const preModo = /** @type {HTMLSelectElement|null} */ ($('#pre-modo', c));
  if (preModo) {
    preModo.value = modoPre;
    if (pre?.guia) /** @type {HTMLSelectElement} */ ($('#pre-guia', c)).value = pre.guia;
    if (pre?.pregunta) /** @type {HTMLSelectElement} */ ($('#pre-pregunta', c)).value = pre.pregunta;
    const ver = () => { $('#pre-guia', c).hidden = preModo.value !== 'guia'; $('#pre-pregunta', c).hidden = preModo.value !== 'pregunta'; };
    preModo.onchange = ver; ver();
  }

  /** Todo el formulario sobre la pregunta original. @param {boolean} [cambioDeTipo] */
  function leerPregunta2(cambioDeTipo = false) {
    const nq = aplicarFormulario(c, campos, q);
    fijar(nq, 'mostrar_si', condicionDe('mostrar_si', q.mostrar_si));
    if (opciones) {
      const v = opciones.valor();
      if (JSON.stringify(v) !== JSON.stringify(q.opciones ?? [])) fijar(nq, 'opciones', v.length || !conOrigen ? v : (q.opciones ? [] : undefined));
    }
    if (origenOp) fijar(nq, 'opciones_desde', origenOp.valor());
    if (casc && (casc.value || undefined) !== q.cascada_de) fijar(nq, 'cascada_de', casc.value || undefined);
    if (filasModo && filas && origenFilas) {
      const m = filasModo.value;
      const v = filas.valor();
      if (JSON.stringify(v) !== JSON.stringify(q.filas ?? [])) fijar(nq, 'filas', v);
      fijar(nq, 'filas_desde', m === 'desde' ? origenFilas.valor() : undefined);
      if (m === 'desde' && !nq.filas_desde) throw new Error('Filas: elegí la pregunta de la que vienen (+ Origen)');
      if (m === 'veces') {
        const n = numeroOExpr(/** @type {HTMLInputElement} */ ($('#filas-veces', c)).value, 'Cantidad de filas');
        fijar(nq, 'filas_veces', JSON.stringify(n) === JSON.stringify(q.filas_veces) ? q.filas_veces : n);
      } else fijar(nq, 'filas_veces', undefined);
    }
    if (columnas) { const v = columnas.valor(); if (JSON.stringify(v) !== JSON.stringify(q.columnas ?? [])) nq.columnas = v; }
    if (preModo) {
      const m = preModo.value;
      const v = m === 'guia' ? { guia: /** @type {HTMLSelectElement} */ ($('#pre-guia', c)).value } : m === 'pregunta' ? { pregunta: /** @type {HTMLSelectElement} */ ($('#pre-pregunta', c)).value } : undefined;
      const igual = JSON.stringify(v) === JSON.stringify(pre === undefined ? undefined : 'guia' in pre ? { guia: pre.guia } : { pregunta: pre.pregunta });
      fijar(nq, 'precargar', igual ? pre : v);
    }
    if (cambioDeTipo) completarTipo(nq, /** @type {HTMLSelectElement} */ ($('[data-k="tipo"]', c)).value);
    const d = reemplazarPregunta(S.def, nq);
    const nuevo = idNuevoDe(c);
    return nuevo !== q.id ? renombrar(d, 'pregunta', q.id, nuevo) : d;
  }

  const vivo = enVivo(c, () => {
    const nuevo = idNuevoDe(c);
    return { def: leerPregunta2(), sel: { tipo: 'pregunta', pregunta: nuevo }, despues: nuevo !== q.id ? () => { avisarRenombre(q.id, nuevo); } : undefined };
  });
  // C91: una pregunta publicada que pasa a enunciado pierde su columna desde esta versión.
  const selTipo = /** @type {HTMLSelectElement} */ ($('[data-k="tipo"]', c));
  const alCambiarTipo = selTipo.onchange;
  selTipo.onchange = (e) => {
    // Lo escrito y todavía no volcado entra con el cambio de tipo (leerPregunta2 lee todo el formulario): el volcado
    // pendiente se descarta, porque correría sobre el formulario viejo con el tipo nuevo y pisaría completarTipo.
    vivo.cancelar();
    if (selTipo.value === 'enunciado' && t !== 'enunciado') avisarEnunciado(q.id);
    return alCambiarTipo?.call(selTipo, e);
  };
}

/** Lo que un tipo necesita para que el motor lo acepte, al cambiar de tipo. @param {any} q @param {string} tipo */
function completarTipo(q, tipo) {
  q.tipo = tipo;
  // C91: un enunciado lleva solo texto, ayuda y condición; el resto lo rechazaría el servidor.
  if (tipo === 'enunciado') {
    for (const k of Object.keys(q)) if (!CAMPOS_ENUNCIADO.includes(k)) delete q[k];
    if (q.texto === undefined) q.texto = '';
    return;
  }
  if (CON_OPCIONES.includes(tipo) && !q.opciones && !q.opciones_desde) q.opciones = [{ codigo: '1', texto: 'Opción 1' }];
  if (CON_FILAS.includes(tipo) && !q.filas && !q.filas_desde && q.filas_veces === undefined) q.filas = [{ codigo: 'a', texto: 'Fila a' }];
  if (tipo === 'tabla' && !q.columnas) q.columnas = [{ id: 'c1', texto: 'Columna 1', tipo: 'texto' }];
  if (tipo === 'suma' && q.total === undefined) q.total = 100;
  if (tipo === 'formula' && q.expresion === undefined) q.expresion = 0;
  if (tipo !== 'simple') { delete q.cascada_de; delete q.buscar; }
  if (!['simple', 'multiple'].includes(tipo)) delete q.opciones_desde;
}

/**
 * R35.4: si la variable está en una versión publicada, su columna de la exportación cambia de nombre
 * entre versiones. Las cuotas que la usen las avisa el servidor al guardar.
 * @param {string} viejo @param {string} nuevo
 */
async function avisarRenombre(viejo, nuevo) {
  const publicadas = S.versiones.filter((/** @type {any} */ v) => v.publicado_en);
  const con = [];
  for (const v of publicadas) {
    if (!S.publicadas.has(v.id)) S.publicadas.set(v.id, (await api('GET', `/api/cuestionarios/${v.id}`)).definicion);
    if (ubicarPregunta(S.publicadas.get(v.id), viejo)) con.push(v.version);
  }
  if (con.length) toast(`${viejo} existe en la versión publicada ${con.join(', ')}: en la exportación, la columna pasa a llamarse ${nuevo} desde esta versión.`, 'err');
}

/**
 * C91: si la pregunta está en una versión publicada, al volverla enunciado su columna deja de salir en la
 * exportación desde esta versión (lo ya respondido queda en la base). Las cuotas que la usen las avisa el
 * servidor al guardar y la base no las deja activar.
 * @param {string} qid
 */
async function avisarEnunciado(qid) {
  const publicadas = S.versiones.filter((/** @type {any} */ v) => v.publicado_en);
  const con = [];
  for (const v of publicadas) {
    if (!S.publicadas.has(v.id)) S.publicadas.set(v.id, (await api('GET', `/api/cuestionarios/${v.id}`)).definicion);
    const l = ubicarPregunta(S.publicadas.get(v.id), qid);
    if (l && l.q.tipo !== 'enunciado') con.push(v.version);
  }
  if (con.length) toast(`${qid} es una pregunta en la versión publicada ${con.join(', ')}: como enunciado no ocupa variable y su columna deja de salir en la exportación desde esta versión.`, 'err');
}

const AYUDA_REF = `<div class="field-hint">En los textos, {guia.clave} pone el dato de la guía (en una categórica, la etiqueta),
  {VARIABLE} el código respondido y {VARIABLE.texto} la etiqueta elegida; dentro de un bloque que se repite, {iter.texto} es la vuelta.
  **negrita**, *cursiva* y __subrayado__ se ven así en el puesto. Usá los botones para pegarlas: al guardar se verifica cada referencia.</div>`;

// ───────────────────────────── referencias (C13) y formato (C51) ─────────────────────────────

/** Enlaza B/I/U, «+ Propiedad de guía» y «+ Respuesta» de un formulario. @param {HTMLElement} c */
function enlazarTexto(c) {
  c.addEventListener('focusin', (e) => {
    const t = /** @type {HTMLElement} */ (e.target);
    if (t.matches?.('textarea, input[type=text]')) S.foco = t;
  });
  /** @param {string} para */
  const campoDe = (para) => /** @type {HTMLInputElement|HTMLTextAreaElement|null} */ (para === 'foco' ? (S.foco?.isConnected && c.contains(S.foco) ? S.foco : $('[data-f=texto]', c)) : $(para, c));
  $$('[data-fmt]', c).forEach((b) => {
    b.onclick = () => {
      const campo = campoDe(b.dataset.para ?? '');
      if (!campo) return;
      const m = b.dataset.fmt ?? '';
      const [i, f] = [campo.selectionStart ?? campo.value.length, campo.selectionEnd ?? campo.value.length];
      const sel = campo.value.slice(i, f) || 'texto';
      campo.value = campo.value.slice(0, i) + m + sel + m + campo.value.slice(f);
      campo.focus();
      campo.setSelectionRange(i + m.length, i + m.length + sel.length);
      campo.dispatchEvent(new Event('input', { bubbles: true }));
    };
  });
  $$('[data-ins]', c).forEach((b) => {
    b.onclick = async () => {
      const campo = campoDe(b.dataset.para ?? '');
      if (!campo) { toast('Agregá una opción primero.', 'err'); return; }
      const ref = b.dataset.ins === 'guia' ? await elegirPropiedad() : await elegirVariable();
      if (!ref) return;
      const r = insertar(campo.value, campo.selectionStart, campo.selectionEnd, ref);
      campo.value = r.texto;
      campo.focus();
      campo.setSelectionRange(r.cursor, r.cursor);
      campo.dispatchEvent(new Event('input', { bubbles: true }));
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

/** La lista de referencias rotas y los avisos, con dónde está cada uno. @param {any[]} refs @param {boolean} bloquea @param {string[]} [avisos] */
function pintarReferencias(refs, bloquea, avisos = []) {
  const n = refs?.length ?? 0;
  $('#errores').innerHTML = (n ? `<div class="alert ${bloquea ? 'alert-error' : 'alert-warn'}"><div><b>${n} referencia${n > 1 ? 's' : ''} rota${n > 1 ? 's' : ''}.</b>
    ${bloquea ? 'No se publicó.' : 'El borrador se guardó igual; no se va a poder publicar hasta corregirlas.'}
    <table class="tabla-mini mt" id="refs-rotas"><tbody>${refs.map((/** @type {any} */ r) => `<tr><td>${esc(r.ubicacion)}</td><td>${esc(r.campo)}</td>
      <td class="mono">${esc(r.referencia)}</td><td>${esc(r.error)}</td></tr>`).join('')}</tbody></table></div></div>` : '')
    + (avisos.length ? `<div class="alert alert-warn" id="avisos-guardado"><div><b>Para revisar (no impide guardar):</b><ul class="mt">${avisos.map((a) => `<li>${esc(a)}</li>`).join('')}</ul></div></div>` : '');
}

/**
 * C98 (R98.5): el rechazo del servidor por preguntas ocultas en uso, con quién usa cada una.
 * @param {{pregunta: string, ubicacion: string, campo: string}[]} usos @param {string} titulo
 */
function pintarOcultas(usos, titulo) {
  $('#errores').innerHTML = `<div class="alert alert-error" id="ocultas-en-uso"><div><b>${esc(titulo)} Hay preguntas ocultas que se usan.</b>
    Quitá esas referencias o volvé a mostrarlas.<table class="tabla-mini mt"><tbody>${usos.map((u) => `<tr><td class="mono">${esc(u.pregunta)}</td>
    <td>${esc(u.ubicacion)}</td><td>${esc(u.campo)}</td></tr>`).join('')}</tbody></table></div></div>`;
}

/**
 * @param {() => void} f
 */
function intentar(f) {
  try { f(); }
  catch (e) { toast(`No se aplicó: ${/** @type {any} */ (e).message}`, 'err'); }
}

/** Lo que el editor ve sin el servidor: variables repetidas, saltos a pantallas que no existen y R35.6. */
function validarLocal() {
  const errores = [];
  const vistos = new Set();
  for (const b of S.def.bloques) {
    if (vistos.has(b.id)) errores.push(`Id repetido: ${b.id}`);
    vistos.add(b.id);
    for (const p of b.pantallas) {
      if (vistos.has(p.id)) errores.push(`Id repetido: ${p.id}`);
      vistos.add(p.id);
      for (const q of p.preguntas) { if (vistos.has(q.id)) errores.push(`Id repetido: ${q.id}`); vistos.add(q.id); }
    }
  }
  try { new Motor(S.def, {}, 1); } catch (e) { errores.push(/** @type {any} */ (e).message); }
  const adelante = referenciasAdelante(S.def);
  // C98: lo que entró sin pasar por un formulario (el JSON, una copia recuperada) y el servidor va a rechazar.
  const ocultas = ocultasReferenciadas(S.def, S.cuotasVars);
  if (ocultas.length) errores.push(`${textoOcultas(ocultas)}.`);
  $('#errores').innerHTML = (errores.length ? `<div class="alert alert-error">${errores.map(esc).join('<br>')}</div>` : '')
    + (adelante.length ? `<div class="alert alert-warn" id="adelante"><div><b>Condiciones que usan una respuesta que se pregunta después</b> (R35.6; no impide guardar):<br>${adelante.map(esc).join('<br>')}</div></div>` : '');
}

// ───────────────────────────── vista previa ─────────────────────────────

function reiniciarPrevia() {
  const { semilla, guia, guiaAbierta } = S.previa;
  // C101: previas, fueraAntes y avisoFuera, como en el puesto (lo que cuenta en la pantalla y el aviso de P1).
  S.previa = { r: {}, pantalla: null, pila: [], fin: null, semilla, avisos: new Set(), guia, guiaAbierta, previas: {}, fueraAntes: [], avisoFuera: 0 };
}

function motorPrevia() {
  // Sin un caso real, cada {guia.clave} se muestra con la etiqueta de la propiedad entre corchetes;
  // C58, R58.5: con la guía elegida, las condiciones la evalúan y el texto muestra el valor elegido.
  /** @type {Record<string, string>} */ const ejemplo = {};
  for (const x of S.catalogo) ejemplo[x.clave] = `[${x.etiqueta}]`;
  const { guia, textos } = guiaElegida(S.previa.guia ?? {}, S.catalogo);
  return new Motor(S.def, guia, S.previa.semilla, { ...ejemplo, ...textos });
}

/** C42: la primera semilla que cae en la rama pedida. @param {string} rama */
function semillaDeRama(rama) {
  const { guia } = guiaElegida(S.previa.guia ?? {}, S.catalogo);
  for (let s = 1; s < 10000; s++) if (new Motor(S.def, guia, s).rama === rama) return s;
  return 1;
}

function pintarPrevia() {
  const caja = $('#previa');
  if (!caja) return;
  let m;
  try { m = motorPrevia(); }
  catch (e) { caja.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  const pr = S.previa;
  const ramas = S.def.ramas?.length ? `<div class="row mb small"><span class="muted">Rama</span><select class="fselect" id="pv-rama" style="width:auto">${S.def.ramas.map((/** @type {any} */ x) =>
    `<option ${x.id === m.rama ? 'selected' : ''}>${esc(x.id)}</option>`).join('')}</select><span class="muted">semilla ${pr.semilla}</span></div>` : '';
  const claves = clavesGuia(S.def);
  const elegidos = Object.values(pr.guia ?? {}).filter((v) => v !== '').length;
  const selector = claves.length ? `<details class="mb small" id="pv-guia" ${pr.guiaAbierta ? 'open' : ''}><summary>Guía del caso <span class="muted">· ${elegidos ? `${elegidos} de ${claves.length} con valor` : 'sin valores, como sin caso'}</span></summary>
    <div class="form-row form-row-auto">${htmlSelectorGuia(claves, S.catalogo, pr.guia ?? {})}</div></details>` : '';
  try {
    if (!pr.pantalla && pr.fin == null) { const r = m.primera(pr.r); pr.pantalla = r.pantalla ?? null; pr.fin = r.fin ?? null; }
    if (pr.pantalla && !m.pantalla(pr.pantalla)) { reiniciarPrevia(); const r = m.primera(pr.r); pr.pantalla = r.pantalla ?? null; pr.fin = r.fin ?? null; }
  } catch (e) { caja.innerHTML = `${selector}${ramas}<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  if (!pr.pantalla) {
    // P1 también al llegar a un fin (como terminarEntrevista en el puesto), y se borra: Atrás no lo vuelve a mostrar.
    const fueraFin = textoFueraDeRecorrido(pr.avisoFuera ?? 0);
    pr.avisoFuera = 0;
    caja.innerHTML = `${selector}${ramas}<div class="alert alert-success">Fin con disposición ${esc(((/** @type {any} */ d) => d ? textoFin(d) : pr.fin)(S.finales.find((/** @type {any} */ d) => d.codigo === pr.fin)))}.</div>${fueraFin ? `<p class="small muted" id="pv-fuera-recorrido">${esc(fueraFin)}</p>` : ''}${pr.pila.length ? '<button class="btn btn-outline btn-sm" id="pv-atras">Atrás</button>' : ''}`;
    enlazarPrevia(caja, m);
    return;
  }
  const pid = pr.pantalla;
  // C101 (R101.1, R101.2): como en el puesto, la lógica lee solo el recorrido actual; pr.r es el almacén y
  // conserva lo de una rama abandonada para cuando se vuelve a ella.
  pr.previas = previasDe(m, pid, pr.r);
  const it = m.iteracion(pid, cuentaPrevia(m));
  const cargada = cuentaPrevia(m);
  alAlmacen(m, pid, precargar(m, m.preguntas(pid, cargada), cargada), pr.r);
  pr.fueraAntes = fueraDelCamino(m, pr.r);
  const cuenta = cuentaPrevia(m);
  const fuera = textoFueraDeRecorrido(pr.avisoFuera ?? 0);
  pr.avisoFuera = 0;
  const p = m.pantalla(pid);
  const vuelta = rotuloVuelta(it);
  caja.innerHTML = `${selector}${ramas}<div class="small muted mb">${esc(pid)}</div>${fuera ? `<p class="small muted" id="pv-fuera-recorrido">${esc(fuera)}</p>` : ''}${vuelta ? `<div class="vuelta">${esc(vuelta)}</div>` : ''}
    ${p.texto ? `<div class="speech">${rico(m, p.texto, cuenta, it)}</div>` : ''}${p.ayuda ? `<div class="ayuda">${rico(m, p.ayuda, cuenta, it)}</div>` : ''}
    <div id="pv-preguntas">${m.preguntas(pid, cuenta).map((/** @type {any} */ q) => htmlPregunta(m, q, cuenta)).join('')}</div>
    <div id="pv-err"></div><div class="row between mt"><button class="btn btn-outline btn-sm" id="pv-atras" ${pr.pila.length ? '' : 'disabled'}>Atrás</button>
    <button class="btn btn-orange btn-sm" id="pv-sig">Siguiente</button></div>`;
  enlazarPrevia(caja, m);
}

/**
 * C101 (R101.1): lo que cuenta en la pantalla de la vista previa: las pantallas anteriores del recorrido, lo libre y
 * lo propio. Toda llamada de lógica del motor recibe esto, nunca pr.r (el almacén completo).
 * @param {any} m @returns {Record<string, any>}
 */
function cuentaPrevia(m) {
  const pr = S.previa;
  return queCuenta(m, pr.previas ?? {}, pr.pantalla, pr.r);
}

/** @param {HTMLElement} caja @param {any} m */
function enlazarPrevia(caja, m) {
  const pr = S.previa;
  const rama = /** @type {HTMLSelectElement|null} */ ($('#pv-rama', caja));
  if (rama) rama.onchange = () => { pr.semilla = semillaDeRama(rama.value); reiniciarPrevia(); pintarPrevia(); };
  // R58.5: cambiar la guía del caso vuelve a empezar la vista previa con esos valores.
  const guia = /** @type {HTMLDetailsElement|null} */ ($('#pv-guia', caja));
  if (guia) {
    guia.ontoggle = () => { pr.guiaAbierta = guia.open; };
    guia.onchange = (e) => {
      const t = /** @type {HTMLInputElement} */ (e.target);
      if (!t.dataset.guia) return;
      S.previa.guia = { ...S.previa.guia, [t.dataset.guia]: t.value };
      pr.guiaAbierta = true;
      reiniciarPrevia();
      pintarPrevia();
    };
  }
  const atras = $('#pv-atras', caja);
  if (atras) atras.onclick = () => { const x = pr.pila.pop(); if (x) { pr.pantalla = x; pr.fin = null; pr.avisos = new Set(); pr.avisoFuera = 0; pintarPrevia(); } };
  const sig = $('#pv-sig', caja);
  if (!sig) return;
  const zona = $('#pv-preguntas', caja);
  /** @type {import('./preguntas.js').Lector} */
  const lector = {
    marcado: (n) => /** @type {HTMLInputElement|null} */ ($(`input[name="${CSS.escape(n)}"]:checked`, zona))?.value ?? null,
    marcados: (n) => $$(`input[name="${CSS.escape(n)}"]:checked`, zona).map((x) => /** @type {HTMLInputElement} */ (x).value),
    valor: (n) => /** @type {HTMLInputElement|null} */ ($(`[name="${CSS.escape(n)}"]`, zona))?.value ?? null,
  };
  const ef = () => cuentaPrevia(m);
  const leerTodo = () => {
    const cuenta = ef();
    for (const q of m.preguntas(pr.pantalla, cuenta)) {
      const leidas = leerPregunta(m, q, cuenta, lector);
      Object.assign(pr.r, leidas);
      Object.assign(cuenta, leidas);
    }
    alAlmacen(m, pr.pantalla, m.calcularFormulas(pr.pantalla, cuenta), pr.r);
  };
  const repintar = () => { const c = ef(); zona.innerHTML = m.preguntas(pr.pantalla, c).map((/** @type {any} */ q) => htmlPregunta(m, q, c)).join(''); enlazarBuscadores(); };
  const enlazarBuscadores = () => {
    $$('input[data-buscar]', zona).forEach((b) => {
      const qid = b.dataset.buscar ?? '';
      const q = m.preguntas(pr.pantalla, ef()).find((/** @type {any} */ x) => x.id === qid);
      b.oninput = () => { $(`[data-resultados="${CSS.escape(qid)}"]`, zona).innerHTML = htmlResultados(m.opciones(q, ef()), /** @type {HTMLInputElement} */ (b).value, qid); };
    });
  };
  enlazarBuscadores();
  zona.onclick = (e) => {
    const b = /** @type {HTMLElement|null} */ (/** @type {HTMLElement} */ (e.target).closest('[data-elegir]'));
    if (!b) return;
    const oculto = /** @type {HTMLInputElement} */ ($(`input[type=hidden][name="${CSS.escape(b.dataset.elegir ?? '')}"]`, zona));
    oculto.value = b.dataset.codigo ?? '';
    leerTodo();
    // C95: la vista previa avanza igual que el puesto (mismo camino que Siguiente).
    if (debeAvanzar(m, pr.pantalla, ef(), b.dataset.elegir ?? '')) { sig.click(); return; }
    repintar();
  };
  const porFlecha = vigilarFlechas(zona);
  zona.oninput = (e) => {
    const t = /** @type {HTMLInputElement} */ (e.target);
    const q = m.preguntas(pr.pantalla, ef()).find((/** @type {any} */ x) => conTotales(x) && t.name?.startsWith(x.id + '.'));
    if (!q) return;
    leerTodo();
    pintarTotales(zona, m, q, ef());
  };
  zona.onchange = (e) => {
    const t = /** @type {HTMLInputElement} */ (e.target);
    if (t.dataset?.buscar) return;
    const firma = () => { const c = ef(); return m.preguntas(pr.pantalla, c).map((/** @type {any} */ q) => `${q.id}:${m.opciones(q, c).length}`).join(); };
    const antes = firma();
    leerTodo();
    if (!porFlecha() && debeAvanzar(m, pr.pantalla, ef(), t.name)) { sig.click(); return; }
    const cuenta = ef();
    const it = m.iteracion(pr.pantalla, cuenta);
    const cascadas = m.pantalla(pr.pantalla).preguntas.filter((/** @type {any} */ q) => q.cascada_de).map((/** @type {any} */ q) => m.instancia(q, it));
    const limpias = limpiarCascadas(m, cascadas, cuenta);
    for (const k of limpias) pr.r[k] = null;
    if (antes !== firma() || limpias.length) repintar();
  };
  sig.onclick = () => {
    leerTodo();
    $$('[data-err]', zona).forEach((x) => { x.textContent = ''; });
    $('#pv-err', caja).innerHTML = '';
    const cuenta = ef();
    const err = m.validarPantalla(pr.pantalla, cuenta);
    if (Object.keys(err).length) {
      for (const [k, v] of Object.entries(err)) {
        if (k === '*') $('#pv-err', caja).innerHTML = `<div class="alert alert-error mt">${esc(v)}</div>`;
        else { const x = $(`[data-err="${CSS.escape(k)}"]`, zona); if (x) x.textContent = String(v); }
      }
      return;
    }
    // C36: un aviso se muestra con «Confirmar y seguir»; en la vista previa no deja ningún hecho.
    const aviso = m.avisos(pr.pantalla, cuenta).find((/** @type {any} */ a) => !pr.avisos.has(a.indice));
    if (aviso) {
      $('#pv-err', caja).innerHTML = `<div class="alert alert-warn mt">${esc(aviso.error)} <button class="btn btn-outline btn-sm" id="pv-confirmar">Confirmar y seguir</button></div>`;
      $('#pv-confirmar', caja).onclick = () => { pr.avisos.add(aviso.indice); sig.click(); };
      return;
    }
    const r = m.siguiente(pr.pantalla, cuenta);
    // C101 (P1): como en el puesto, la pantalla que sigue dice si el cambio dejó respuestas fuera del recorrido.
    pr.avisoFuera = nuevasFuera(pr.fueraAntes ?? [], fueraDelCamino(m, pr.r));
    pr.pila.push(pr.pantalla);
    pr.pantalla = r.pantalla ?? null; pr.fin = r.fin ?? null; pr.avisos = new Set();
    pintarPrevia();
  };
}

// ───────────────────────────── guardar y publicar (C46) ─────────────────────────────

/** @returns {Promise<any|null>} */
async function guardar() {
  // C97: un guardado a la vez (dos PUT con la misma revisión darían el 409 de C46 contra uno mismo).
  if (S.guardando) return null;
  volcar();
  // C97 (R97.1): la foto que se manda es la base si sale bien; lo que se escriba mientras viaja sigue pendiente.
  const foto = { def: S.def, cuadro: S.cuadroGuia };
  S.guardando = true;
  pintarGuardar();
  try {
    // R79.2: un solo guardado manda todo lo que se cambió. R79.6: con la revisión de C46.
    // C88 (R88.3): el cuadro de la simulación va en el mismo guardado; si el 409 frena el documento, lo frena a él también.
    // C106: el borrador es del cuestionario; un estudio sin cuestionario lo crea con el primer guardado.
    const { r, base } = await guardarFoto(foto, (f) =>
      api('PUT', S.base ? `/api/cuestionarios-base/${S.base.id}/borrador?revision=${S.revision}` : `/api/estudios/${S.estudio}/cuestionario?revision=${S.revision}`,
        { definicion: f.def, cuadro_guia: f.cuadro }));
    S.defGuardada = base.def;
    S.cuadroGuardado = base.cuadro;
    S.cuestionarioId = r.id;
    S.revision = r.revision;
    S.versionVista = r;
    S.guardando = false;
    if (!S.base && r.base_id) {
      const local = S.yo && S.def ? claveLocal() : null;
      S.base = await api('GET', `/api/cuestionarios-base/${r.base_id}`).catch(() => null);
      try { if (local && S.base) localStorage.removeItem(local); } catch { /* sin almacenamiento */ }
      pintarUsadoEn();
      if (S.base) empezarPresencia();
    }
    // R79.3: salió bien: si no se escribió nada mientras viajaba, el navegador queda sin copia pendiente.
    alCambiar();
    if (!S.versiones.some((/** @type {any} */ v) => v.id === r.id)) S.versiones.unshift({ id: r.id, version: r.version, publicado_en: null, nombre: S.def.nombre });
    pintarVersion();
    const avisos = [...(r.avisos ?? []), ...referenciasAdelante(S.def)];
    pintarReferencias(r.referencias, false, avisos);
    toast(r.referencias?.length ? 'Borrador guardado, con referencias rotas.' : avisos.length ? 'Borrador guardado, con avisos.' : 'Borrador guardado.', r.referencias?.length ? 'err' : 'ok');
    return r;
  } catch (e) {
    S.guardando = false;
    pintarGuardar();
    const x = /** @type {any} */ (e);
    if (x.estado === 409 && x.detalle?.conflicto) { await conflicto(x.message, x.detalle.conflicto); return null; }
    if (x.detalle?.ocultas) { pintarOcultas(x.detalle.ocultas, 'No se guardó.'); return null; }
    $('#errores').innerHTML = `<div class="alert alert-error">${esc(x.message)}</div>`;
    return null;
  } finally {
    // C97 (R97.4): si falló, la base no se movió y el botón vuelve a quedar activo.
    S.guardando = false;
    pintarGuardar();
  }
}

/**
 * R46.2: otra persona guardó el borrador en el medio. El trabajo propio sigue en pantalla; se puede
 * ver la diferencia, recargar (y perderlo) o bajarlo como JSON.
 * @param {string} mensaje @param {{revision: number, guardado_por: string, guardado_en: string, cuestionario_id: number}} c
 */
async function conflicto(mensaje, c) {
  const que = await modal({ titulo: 'Alguien guardó este borrador mientras lo editabas', ancho: 620,
    cuerpo: `<div class="alert alert-warn">${esc(mensaje)}</div><p>No se guardó nada: tu trabajo sigue en pantalla. Elegí cómo seguir.</p>`,
    pie: `<button class="btn btn-outline" data-x="ver">Ver la diferencia</button><button class="btn btn-outline" data-x="json">Descargar mi JSON</button>
      <button class="btn btn-orange" data-x="recargar">Recargar y perder lo mío</button>` },
  (caja, cerrar) => { $$('[data-x]', caja).forEach((b) => { b.onclick = () => cerrar(b.dataset.x); }); });
  if (que === 'json') H.bajarJson(S.def, '-mio');
  else if (que === 'recargar') await recargar({ descartar: true });
  else if (que === 'ver') {
    const otro = await api('GET', `/api/cuestionarios/${c.cuestionario_id}`);
    await H.mostrarComparacion(contexto(), otro.definicion, S.def, `Lo de ${c.guardado_por} (revisión ${c.revision})`, 'lo tuyo');
  }
}

async function publicar() {
  const r = await guardar();
  if (!r) return;
  try {
    // C106, R106.3: el aviso dice en qué estudios rige (cuáles en campo) y las cuotas que quedan sin su variable; hay que
    // confirmar. Una versión publicada no se modifica: las entrevistas quedan atadas a ella.
    const p = await confirmarPublicar(r.id);
    if (!p) return;
    toast(`Versión ${r.version} publicada.`, 'ok');
    await recargar({ descartar: true });
  } catch (e) {
    const refs = /** @type {any} */ (e).detalle?.referencias;
    const ocultas = /** @type {any} */ (e).detalle?.ocultas;
    if (refs) pintarReferencias(refs, true);
    if (ocultas) pintarOcultas(ocultas, 'No se publicó.');
    toast(refs ? 'No se publicó: hay referencias rotas.' : ocultas ? 'No se publicó: hay preguntas ocultas en uso.' : /** @type {any} */ (e).message, 'err');
  }
}

async function verJson() {
  await modal({ titulo: 'JSON del cuestionario', ancho: 760, cuerpo: '<textarea class="finput json-area" id="j" style="min-height:420px !important"></textarea>',
    pie: '<button class="btn btn-dark" data-ok>Usar este JSON</button>' }, (caja, cerrar) => {
    const area = /** @type {HTMLTextAreaElement} */ ($('#j', caja));
    area.value = JSON.stringify(S.def, null, 2);
    $('[data-ok]', caja).onclick = () => { try { const d = JSON.parse(area.value); cerrar(true); cambiar(d); } catch { toast('JSON inválido.', 'err'); } };
  });
}

void TIPOS_COLUMNA;

// C106: el editor se abre por cuestionario (?cuestionario=ID) o por estudio (?estudio=ID, el que usa ese estudio). Va al
// final del módulo: antes, las constantes de más arriba todavía no existen.
{
  const q = new URLSearchParams(location.search);
  if (q.get('cuestionario')) await cargarBase(Number(q.get('cuestionario')));
  else if (q.get('estudio')) await cargar(Number(q.get('estudio')));
  // R70.3: los recientes de esa persona, sin escribir nada.
  else abrirBuscador();
}
