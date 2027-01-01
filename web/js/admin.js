// @ts-check
/**
 * Administración: estudios (modo de discado y sus parámetros, reintentos,
 * franjas, fuera de marco), muestra (carga de guía con mapeo de columnas),
 * cuotas, encuestadores, reportes del piloto, exportación, usuarios, el
 * catálogo de propiedades de guía, la telefonía (tipos de número, C17) y la
 * plantilla del documento del cuestionario (logo, tipografía y pie, C81) y la configuración de la liquidación de
 * los encuestadores, con vigencia (C104): valor del caso del estudio, condición del encuestador y parámetros del
 * sistema, solo para administración. Los tipos de pausa (C107): qué elige el encuestador al pausar y si cuenta como horas
 * trabajadas, solo para administración.
 */
import { $, $$, api, barraLateral, base64DeArchivo, crearFiltro, descargar, encabezado, esc, exigir, fechaHora, guardarArchivo, modal, salir, toast } from './comun.js';
import { contador, cuentasMarcar, quitados, textoQuitar } from './asignacion.js';
import { CLAVE_VALIDA, claveSugerida, destinoDe, elegirPrincipal, hayProblemas, mapeoInicial, opcionDe, textoRepetidos, textoRevisionRepetidos, textosPrincipal,
  valoresPropuestos } from './guia-mapeo.js';
import { montarArmador } from './armador.js';
import { ESCALONES, ayudaSecundarios, escalonDe, guardarEscalon, textoModo } from './escalera.js';
import { AVISO_NOTAS } from './acciones.js';
import { desdeArbol, leer, operandos } from './condiciones.js';
import { REFRESCO_MS, htmlObservabilidad } from './observabilidad.js';
import { textoMarca } from './reclasificar-reglas.js';
import { coincideBusqueda, destinoPorTexto, htmlTiposEstudio, internacionalesNuevos, textoAvisoInternacional } from './tipos-estudio.js';
import { filaFranja, franjasParaGuardar, htmlControlFranjas, htmlFranjas } from './franjas.js';
import { NOTA_INTERVENCIONES, NOTA_MAYUSCULAS, TEXTO_INTERVENCIONES, TEXTO_MAYUSCULAS, rutaExportar } from './exportar-reglas.js';
import { TEXTO_SEGUNDO_PLANO, TEXTO_TARJETA, cuerpoLimpiar, estadoPedido, pasoASegundoPlano, puedeLimpiar, rutaInforme, textoBotonLimpiar, textoConfirmacion, textoValor } from './fuera-recorrido-reglas.js';
import { montarDiccionario } from './diccionario.js';
import { cuerpoPlantilla, htmlPlantilla, htmlVistaPrevia, problemaLogo, problemaPie } from './plantilla-documento.js';
import { MODOS_SUPLENTES, ayudaModo, htmlCondiciones, leerCondicion, marcaGuia, textoModoFijo } from './suplentes.js';
import { CONSULTA_MS, enCurso, hayConsecuencias, htmlConsecuencias, textoEstadoRecalculo } from './recalculo-reglas.js';
import { cambiarCuestionario } from './elegir-cuestionario.js';
import { SIN_VIGENTE, avisoJornales, ayudaDesde, htmlFormulario, htmlHistorial, htmlVigente, leerFormulario, textoCondicion, textoConfirmar } from './liquidacion-reglas.js';
import { cuerpoTipo, textoCuenta, textoEstadoTipo, textoHistorial, textoMaximo } from './tipos-pausa-reglas.js';

/** @type {any} */
const S = { yo: null, vista: 'estudios', estudio: null };
S.yo = await exigir(['administrador', 'investigador']);
const ADMIN = S.yo.roles.includes('administrador');
pintar();

function pintar() {
  const items = [
    { id: 'estudios', icono: '📋', texto: 'Estudios', seccion: 'Estudios' },
    ...(S.estudio ? [
      { id: 'parametros', icono: '⚙️', texto: 'Parámetros' },
      { id: 'muestra', icono: '📇', texto: 'Muestra' },
      { id: 'cuotas', icono: '🎯', texto: 'Cuotas' },
      { id: 'reportes', icono: '📊', texto: 'Reportes', seccion: 'Resultados' },
      { id: 'exportar', icono: '⬇️', texto: 'Exportar' },
    ] : []),
    { id: 'propiedades', icono: '🏷️', texto: 'Propiedades de guía', seccion: 'Casa' },
    { id: 'disposiciones', icono: '🗂️', texto: 'Disposiciones' },
    { id: 'plantillaDocumento', icono: '🖨️', texto: 'Plantilla del documento' },
    ...(ADMIN ? [{ id: 'usuarios', icono: '👥', texto: 'Usuarios' }, { id: 'telefonia', icono: '☎️', texto: 'Telefonía' },
      { id: 'motivosListaNegra', icono: '⛔', texto: 'Motivos de lista negra' },
      { id: 'tiposPausa', icono: '☕', texto: 'Tipos de pausa' },
      { id: 'parametrosSistema', icono: '💲', texto: 'Parámetros del sistema' },
      { id: 'observabilidad', icono: '🩺', texto: 'Observabilidad' }] : []),
  ];
  clearTimeout(S.refresco);
  $('#app').innerHTML = barraLateral(S.yo, items, S.vista) + '<main class="main" id="main"></main>';
  $$('[data-nav]').forEach((b) => { b.onclick = () => { S.vista = b.dataset.nav; pintar(); }; });
  $('#salir').onclick = salir;
  const f = /** @type {Record<string, () => Promise<void>>} */ ({ estudios, parametros, muestra, cuotas, reportes, exportar, usuarios, propiedades, telefonia, observabilidad, motivosListaNegra, tiposPausa, disposiciones, plantillaDocumento, parametrosSistema })[S.vista];
  f().catch((e) => { $('#main').innerHTML += `<div class="alert alert-error">${esc(e.message)}</div>`; });
}

const nombreEstudio = () => S.estudio ? `${S.estudio.codigo} · ${S.estudio.nombre}` : '';
/** @type {[string, string][]} */
const ESTADOS_ESTUDIO = [['activo', 'activo'], ['borrador', 'borrador'], ['pausado', 'pausado'], ['cerrado', 'cerrado']];
/** @type {[string, string][]} */
const MODOS = [['preview', 'preview'], ['manual', 'manual'], ['power', 'power'], ['predictivo', 'predictivo']];
/** @param {string} estado */
const badgeEstado = (estado) => `<span class="est est-${{ activo: 'completa', borrador: 'no_correspondia', pausado: 'sin_salida', cerrado: 'inactivo' }[estado] || 'inactivo'}">${esc(estado)}</span>`;

// ───────────────────────────── estudios ─────────────────────────────

async function estudios() {
  const lista = await api('GET', '/api/estudios');
  const f = crearFiltro({ id: 'admin-estudios', placeholder: 'Buscar por código, nombre o cliente', buscarEn: (e) => [e.codigo, e.nombre, e.cliente],
    // C19: por defecto, los no cerrados; «Estado: todos» o «cerrado» muestran el resto.
    desplegables: [{ clave: 'estado', etiqueta: 'Estado', valor: (e) => (e.estado === 'cerrado' ? ['cerrado'] : [e.estado, 'abiertos']),
      opciones: [['abiertos', 'no cerrados'], ...ESTADOS_ESTUDIO], inicial: 'abiertos' },
      { clave: 'modo', etiqueta: 'Modo', valor: (e) => e.modo_discado, opciones: MODOS }],
    alCambiar: () => filas() });
  $('#main').innerHTML = encabezado('Estudios', '', 'Elegí un estudio para configurarlo, cargar muestra o ver sus reportes.') +
    `<div class="card"><div class="card-header">${f.barra()}</div><div class="card-body tight"><div class="table-wrap"><table><thead><tr><th>Código</th><th>Nombre</th><th>Estado</th><th>Modo</th><th>Casos</th><th>Completas</th><th>Marco</th><th></th></tr></thead>
    <tbody id="t-estudios"></tbody></table></div></div></div>`;
  function filas() {
    const vis = f.aplicar(lista);
    $('#t-estudios').innerHTML = !lista.length ? '<tr><td colspan="8" class="empty-state">Todavía no hay estudios.</td></tr>' : !vis.length ? f.vacio(8)
      : vis.map((/** @type {any} */ e) => `<tr><td class="td-strong">${esc(e.codigo)}</td><td>${esc(e.nombre)}${e.es_estudio ? '' : ' <span class="badge badge-user">prueba</span>'}${e.cliente ? `<div class="small muted">${esc(e.cliente)}</div>` : ''}</td>
      <td>${badgeEstado(e.estado)}${e.corregido_tras_cierre ? ` <span class="badge badge-warn" title="${esc(textoMarca(e.corregido_tras_cierre, fechaHora(e.ultima_correccion_tras_cierre)))}">números cambiados tras el cierre</span>` : ''}</td><td><span class="badge badge-modo">${esc(textoModo(e))}</span></td><td>${e.casos}</td>
      <td>${e.completas}${e.objetivo_completas ? ` / ${e.objetivo_completas}` : ''}</td><td class="td-muted">${esc(e.tipo_marco)}</td>
      <td><button class="btn btn-outline btn-sm" data-abrir="${e.id}">Abrir</button></td></tr>`).join('');
    $$('[data-abrir]').forEach((b) => { b.onclick = async () => { S.estudio = await api('GET', `/api/estudios/${b.dataset.abrir}`); S.vista = 'parametros'; pintar(); }; });
  }
  filas();
  if (ADMIN) {
    $('#ph-acciones').innerHTML = '<button class="btn btn-orange" id="nuevo">Nuevo estudio</button>';
    $('#nuevo').onclick = nuevoEstudio;
  }
}

async function nuevoEstudio() {
  const d = await modal({ titulo: 'Nuevo estudio', cuerpo: `<div class="form-row"><div class="form-group"><label>Código</label><input type="text" id="n-cod" placeholder="BCO-2026-11" /></div>
      <div class="form-group"><label>Cliente</label><input type="text" id="n-cli" /></div></div>
      <div class="form-group"><label>Nombre</label><input type="text" id="n-nom" /></div>
      <div class="form-row"><div class="form-group"><label>Tipo de marco</label><select class="fselect" id="n-marco">
        <option value="probabilistico">Muestra probabilística de población general</option><option value="base_cliente">Base de clientes del cliente</option>
        <option value="empresas">Empresas o instituciones</option><option value="dificil">Población difícil de alcanzar</option><option value="otro">Otro</option></select></div>
      <div class="form-group"><label>Modo de discado</label><select class="fselect" id="n-modo"><option>preview</option><option>manual</option><option>power</option><option>predictivo</option></select></div></div>
      <label class="check-inline"><input type="checkbox" id="n-prueba" /> Es una prueba o capacitación (no sale en reportes)</label>`,
  pie: '<button class="btn btn-orange" data-ok>Crear</button>' }, (caja, cerrar) => {
    $('[data-ok]', caja).onclick = () => cerrar({ codigo: $('#n-cod', caja).value.trim(), nombre: $('#n-nom', caja).value.trim(), cliente: $('#n-cli', caja).value.trim() || null,
      tipo_marco: $('#n-marco', caja).value, modo_discado: $('#n-modo', caja).value, es_estudio: !$('#n-prueba', caja).checked,
      // Política de fuera de marco: prendido solo para empresas y poblaciones difíciles.
      fuera_marco_habilitado: ['empresas', 'dificil'].includes($('#n-marco', caja).value) });
  });
  if (!d) return;
  try { const e = await api('POST', '/api/estudios', d); S.estudio = await api('GET', `/api/estudios/${e.id}`); S.vista = 'parametros'; pintar(); }
  catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

// ───────────────────────────── parámetros ─────────────────────────────

/** @param {string} id @param {string} etiqueta @param {any} valor @param {string} [ayuda] @param {string} [tipo] */
const campo = (id, etiqueta, valor, ayuda = '', tipo = 'number') => `<div class="form-group"><label for="${id}">${etiqueta}</label>
  <input type="${tipo}" id="${id}" value="${esc(valor ?? '')}" ${tipo === 'number' ? 'step="any"' : ''} ${ADMIN ? '' : 'disabled'} />${ayuda ? `<div class="field-hint">${ayuda}</div>` : ''}</div>`;
/** @param {string} id @param {string} etiqueta @param {boolean} valor */
const check = (id, etiqueta, valor) => `<label class="check-inline mb"><input type="checkbox" id="${id}" ${valor ? 'checked' : ''} ${ADMIN ? '' : 'disabled'} /> ${etiqueta}</label><br>`;

async function parametros() {
  const e = S.estudio = await api('GET', `/api/estudios/${S.estudio.id}`);
  const usuarios = ADMIN ? await api('GET', '/api/usuarios') : [];
  const asignados = new Set(e.encuestadores.map((/** @type {any} */ u) => u.uid));
  // C19: un encuestador desactivado no se puede elegir; si ya estaba asignado se ve atenuado.
  const encuestadores = usuarios.filter((/** @type {any} */ u) => u.roles.includes('encuestador') && (u.activo || asignados.has(u.uid)));
  // Lo asignado es lo tildado ahora, no lo guardado: el filtro mira la casilla.
  const tildado = (/** @type {any} */ u) => !!$(`[data-uid="${CSS.escape(u.uid)}"]`)?.checked;
  const fEnc = crearFiltro({ id: 'admin-encuestadores', placeholder: 'Buscar encuestador', buscarEn: (u) => [u.nombre, u.email],
    desplegables: [{ clave: 'asignado', etiqueta: 'Asignación', valor: (u) => (tildado(u) ? 'si' : 'no'), opciones: [['si', 'asignados'], ['no', 'sin asignar']] }],
    alCambiar: () => {
      const vis = new Set(fEnc.aplicar(encuestadores).map((/** @type {any} */ u) => u.uid));
      $$('[data-pick]').forEach((l) => { l.hidden = !vis.has(l.dataset.pick); });
      $('#enc-vacio').innerHTML = encuestadores.length && !vis.size ? fEnc.vacio() : '';
      botonesMarcar();
    } });
  // C56: las casillas como las ve el filtro ahora, para los dos botones y el contador.
  const casillas = () => encuestadores.map((/** @type {any} */ u) => ({ uid: u.uid, activo: !!u.activo, tildado: tildado(u),
    visible: !$(`[data-pick="${CSS.escape(u.uid)}"]`)?.hidden }));
  const botonesMarcar = () => {
    if (!$('#enc-marcar')) return;
    const c = casillas();
    const { marcar, desmarcar } = cuentasMarcar(c);
    $('#enc-marcar').textContent = `Marcar todos (${marcar.length})`;
    $('#enc-marcar').disabled = !marcar.length;
    $('#enc-desmarcar').textContent = `Desmarcar todos (${desmarcar.length})`;
    $('#enc-desmarcar').disabled = !desmarcar.length;
    $('#enc-contador').textContent = contador(c);
  };
  $('#main').innerHTML = encabezado(e.nombre, '', `${e.codigo} · creado ${fechaHora(e.creado_en)} · diccionario v${e.version_diccionario} · fórmulas v${e.version_formulas}`) +
    `<div class="grid-2">
      <div class="card"><div class="card-header"><span class="card-header-title">Discado</span></div><div class="card-body">
        <div class="form-group"><label>Modo de discado</label>
          <div class="escalera" id="escalera">${ESCALONES.map((x, i) => `<label class="escalon">
            <input type="radio" name="escalon" value="${x.id}" ${x.id === escalonDe(e).id ? 'checked' : ''} ${ADMIN ? '' : 'disabled'} />
            <span class="escalon-n">${i + 1}</span><span><b>${esc(x.titulo)}</b><br><span class="small muted">${esc(x.ayuda)}</span></span></label>`).join('')}</div>
          <div class="field-hint">De menos a más agresivo. En manual y preview los parámetros del discador no aplican.</div></div>
        ${check('p-llamar_secundarios', 'Llamar automáticamente a los teléfonos secundarios', e.llamar_secundarios)}
        <div class="field-hint mb" id="ayuda-secundarios">${esc(ayudaSecundarios(escalonDe(e)))}</div>
        <div id="params-pacer">
        <div class="form-row">${campo('p-n_inicial', 'N inicial', e.n_inicial, 'Llamadas por encuestador disponible al arrancar')}${campo('p-n_maximo', 'N máximo', e.n_maximo, 'Techo duro, no superable por el ajuste')}</div>
        <div class="form-row">${campo('p-abandono_objetivo', 'Abandono objetivo', e.abandono_objetivo, 'Proporción: 0,03 = 3 %')}${campo('p-ventana_abandono_min', 'Ventana (min)', e.ventana_abandono_min, 'Ventana deslizante, entre 30 y 60')}</div>
        <div class="form-row">${campo('p-min_agentes_predictivo', 'Mínimo de agentes para predictivo', e.min_agentes_predictivo, 'Por debajo cae a power')}</div>
        ${check('p-ajuste_automatico', 'Ajuste automático de N', e.ajuste_automatico)}
        </div>
        ${campo('p-proporcion_frescos', 'Proporción de casos frescos', e.proporcion_frescos, 'Probabilidad de sortear un caso nunca llamado en cada pedido: 0,5 = mitad y mitad')}
        <p class="field-hint">Se graban todas las llamadas de encuesta conectadas.</p>
        ${check('p-permite_devolver', 'El encuestador puede devolver casos a la cola', e.permite_devolver)}
        <div class="field-hint">Apagado, el botón «Devolver a la cola» no aparece. Los casos sin un número que se pueda discar vuelven solos a la cola igual.</div>
      </div></div>
      <div class="card"><div class="card-header"><span class="card-header-title">Estudio y muestra</span><span>${badgeEstado(e.estado)}</span></div><div class="card-body">
        ${campo('p-nombre', 'Nombre', e.nombre, '', 'text')}
        <div class="form-group" id="cuestionario-estudio"><label>Cuestionario</label>${htmlCuestionarioEstudio(e.cuestionario, ADMIN)}</div>
        <div class="form-row">${campo('p-objetivo_completas', 'Objetivo de completas', e.objetivo_completas)}${campo('p-cliente', 'Cliente', e.cliente, '', 'text')}</div>
        <div class="form-row">${campo('p-tope_intentos_caso', 'Tope de intentos por caso', e.tope_intentos_caso)}${campo('p-tope_intentos_franja', 'Tope por franja', e.tope_intentos_franja)}</div>
        ${campo('p-tolerancia_inactividad_min', 'Tolerancia de inactividad (min)', e.tolerancia_inactividad_min,
    'C99: con un caso abierto y sin llamada, pasado este tiempo sin tocar nada el puesto avisa y queda en pausa (el caso sigue siendo suyo). De 1 a 60. Rige para los tramos que empiezan después del cambio.')}
        ${check('p-fuera_marco_habilitado', 'Admite casos fuera de marco (derivados)', e.fuera_marco_habilitado)}
        ${campo('p-umbral_alerta_derivados', 'Alerta de composición derivada por estrato', e.umbral_alerta_derivados, 'Proporción; vacío = sin alerta')}
        ${check('p-sustitutos_habilitados', 'Usa grupos de sustitutos', e.sustitutos_habilitados)}
        <div id="suplentes-modo" class="${e.sustitutos_habilitados ? '' : 'hidden'}">
          <div class="form-group"><label for="p-modo_suplentes">Modo de suplentes</label>
            <select class="fselect" id="p-modo_suplentes" ${ADMIN && !e.suplentes.modo_fijo_desde ? '' : 'disabled'}>
              ${MODOS_SUPLENTES.map(([v, t]) => `<option value="${v}" ${v === e.modo_suplentes ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select>
            <div class="field-hint" id="suplentes-ayuda">${esc(ayudaModo(e.modo_suplentes, e.suplentes))}</div>
            ${e.suplentes.modo_fijo_desde ? `<div class="field-hint">${esc(textoModoFijo(fechaHora(e.suplentes.modo_fijo_desde)))}</div>` : ''}
            <div class="field-hint">Los suplentes salen de una guía marcada como de suplentes al cargarla (Muestra).
              ${e.suplentes.reserva.guias ? `Hoy: ${e.suplentes.reserva.casos} en la reserva, ${e.suplentes.reserva.sin_usar} sin usar.` : 'Todavía no hay ninguna.'}</div></div></div>
        ${check('p-preservar_encuestador', 'Las agendas vuelven al mismo encuestador', e.preservar_encuestador)}
        ${check('p-ignorar_agendados', 'Ignorar agendados en la asignación', e.ignorar_agendados)}
        ${check('p-es_estudio', 'Es un estudio (desmarcado = prueba o capacitación)', e.es_estudio)}
        ${check('p-impedir_telefonos_repetidos', 'Impedir teléfonos repetidos en este estudio', e.impedir_telefonos_repetidos)}
        <div class="field-hint">C61: la carga rechaza la línea cuyo teléfono ya está en otro caso del estudio (de este archivo o de una guía
          anterior), y también el número que se agrega en una llamada. En una muestra de hogares un repetido casi siempre es un error; en una de
          empresas, la misma central puede atender a varios contactos. Rige de ahí en adelante: no borra ni fusiona lo que ya está.</div>
      </div></div>
    </div>
    <div class="grid-2 mt">
      <div class="card"><div class="card-header"><span class="card-header-title">Reintentos por disposición</span></div><div class="card-body tight"><div class="table-wrap"><table>
        <thead><tr><th>Disposición</th><th>Espera (min)</th><th>Tope</th><th>Ventana</th></tr></thead><tbody>
        ${e.reintentos.map((/** @type {any} */ r) => `<tr data-regla="${r.codigo_telefono}"><td><b>${r.codigo_telefono}</b> ${esc(r.etiqueta)}</td>
          <td><input type="number" data-k="espera_min" value="${r.espera_min}" style="width:90px" ${ADMIN ? '' : 'disabled'} /></td>
          <td><input type="number" data-k="tope" value="${r.tope ?? ''}" style="width:70px" ${ADMIN ? '' : 'disabled'} /></td>
          <td><select class="fselect" data-k="ventana" ${ADMIN ? '' : 'disabled'}>${['misma', 'rotar', 'cualquiera'].map((v) => `<option ${v === r.ventana ? 'selected' : ''}>${v}</option>`).join('')}</select></td></tr>`).join('')}
        </tbody></table></div></div></div>
      <div class="card"><div class="card-header"><span class="card-header-title">Franjas horarias</span></div>
        <div class="card-body"><div id="control-franjas">${htmlControlFranjas(e, ADMIN)}</div><div id="franjas">${htmlFranjas(e, ADMIN)}</div></div></div>
    </div>
    <div class="card mt${e.sustitutos_habilitados ? '' : ' hidden'}" id="suplentes-condiciones"><div class="card-header"><span class="card-header-title">Cuándo se pasa a suplente</span>
      <span class="small muted">Por estudio: sin elegir, vale lo que dice el diccionario</span></div><div class="card-body tight">
      ${htmlCondiciones(e.suplentes.condiciones, ADMIN)}
      <p class="field-hint" style="padding:0 16px 12px">El relevo se evalúa cuando el caso queda cerrado. Una disposición reintentable cuenta cuando con ella se agotan los intentos (por ejemplo, «Fuera de servicio» o «Desconectado» como último intento).</p></div></div>
    <div class="card mt"><div class="card-header"><span class="card-header-title">Tipos de número que disca</span></div>
      <div class="card-body" id="tipos-estudio"></div></div>
    ${ADMIN ? `<div class="card mt"><div class="card-header"><span class="card-header-title">Liquidación</span>
      <span class="small muted">Valor del caso completo, con vigencia: un cambio no altera los días anteriores</span></div>
      <div class="card-body" id="liq-estudio"></div></div>` : ''}
    ${ADMIN ? `<div class="card mt"><div class="card-header"><span class="card-header-title">Encuestadores asignados</span></div><div class="card-body">
      ${encuestadores.length ? fEnc.barra() : ''}<div id="enc-vacio"></div>
      ${encuestadores.length ? `<div class="row mb"><span class="small muted" id="enc-contador"></span>
        <button class="btn btn-ghost btn-sm" id="enc-marcar" title="Tilda a los que el filtro deja ver, salvo los desactivados"></button>
        <button class="btn btn-ghost btn-sm" id="enc-desmarcar" title="Destilda a los que el filtro deja ver"></button></div>` : ''}
      <div class="pick-list">${encuestadores.map((/** @type {any} */ u) => `<label class="pick${u.activo ? '' : ' pick-inactivo'}" data-pick="${esc(u.uid)}"${u.activo ? '' : ' title="Usuario desactivado: no se puede asignar. Si ya estaba asignado, sigue asignado para cuando lo reactiven."'}>
        <input type="checkbox" data-uid="${esc(u.uid)}" ${asignados.has(u.uid) ? 'checked' : ''} ${u.activo ? '' : 'disabled'} /><div class="pick-avatar">${esc(u.nombre[0])}</div>
        <div><div class="pick-name">${esc(u.nombre)}${u.activo ? '' : ' <span class="badge badge-off">inactivo</span>'}</div><div class="pick-email">${esc(u.email)}</div></div></label>`).join('') || '<div class="empty-state">No hay encuestadores dados de alta.</div>'}</div>
      <button class="btn btn-outline btn-sm mt" id="guardar-enc">Guardar asignación</button></div></div>` : ''}`;
  // C106, R106.2: elegir el cuestionario de una lista con buscador, con el aviso y la confirmación (solo administración).
  const cambiarCq = $('#cambiar-cuestionario');
  if (cambiarCq) cambiarCq.onclick = async () => { if (await cambiarCuestionario(e, e.cuestionario?.id ?? null)) parametros(); };
  await tiposEstudio(e);
  // C104, R104.1: solo administración (la investigación no ve la liquidación, R104.6).
  if (ADMIN) await montarLiquidacion($('#liq-estudio'), 'estudio', `/api/estudios/${e.id}/liquidacion`);
  // C100, P1: el estado del último recálculo, junto a Guardar (también para quien solo mira).
  const lineaRecalculo = '<span class="small muted" id="recalculo-estado" aria-live="polite"></span>';
  if (!ADMIN) $('#ph-acciones').innerHTML = lineaRecalculo;
  if (ADMIN) {
    $('#ph-acciones').innerHTML = `${lineaRecalculo}${e.estado !== 'activo' ? '<button class="btn btn-green" data-estado="activo">Activar</button>' : '<button class="btn btn-outline" data-estado="pausado">Pausar</button>'}
      ${e.estado !== 'cerrado' ? '<button class="btn btn-outline btn-del" data-estado="cerrado">Cerrar</button>' : ''}<button class="btn btn-orange" id="guardar">Guardar</button>`;
    $$('[data-estado]').forEach((b) => { b.onclick = async () => {
      if (b.dataset.estado !== 'activo' && e.estado === 'activo' && !(await confirmarPausa(b.dataset.estado))) return;
      guardarParametros({ estado: b.dataset.estado });
    }; });
    $('#guardar').onclick = async () => {
      const d = leerParametros();
      // C61, R61.6: prender el parámetro con repetidos ya cargados avisa cuántos hay, antes de guardar.
      if (d.impedir_telefonos_repetidos && !e.impedir_telefonos_repetidos) {
        const rep = await api('GET', `/api/estudios/${e.id}/telefonos-repetidos`);
        if (rep.length && !(await confirmarRepetidos(rep.length))) return;
      }
      // C100, R100.2: si el cambio recalcula casos, primero lo que va a pasar (lo cuenta la base, sin escribir).
      // «Volver» no guarda nada.
      if (!(await confirmarRecalculo(`/api/estudios/${e.id}/recalculo/consecuencias`, d))) return;
      guardarParametros(d);
    };
    // R25.2: los parámetros del discador, solo en los escalones 4 y 5.
    const verPacer = () => {
      const x = ESCALONES.find((y) => y.id === $('input[name="escalon"]:checked')?.value);
      $('#params-pacer').classList.toggle('hidden', !x?.pacer);
      // C105, R105.2: el parámetro rige en preview con disparo, power y predictivo; en los otros se guarda igual.
      $('#ayuda-secundarios').textContent = ayudaSecundarios(x);
    };
    $$('input[name="escalon"]').forEach((/** @type {any} */ r) => { r.onchange = verPacer; });
    verPacer();
    // C93: el modo y las condiciones de suplentes, solo con «Usa grupos de sustitutos» prendido (R93.1).
    $('#p-sustitutos_habilitados').onchange = () => {
      const si = $('#p-sustitutos_habilitados').checked;
      $('#suplentes-modo').classList.toggle('hidden', !si);
      $('#suplentes-condiciones').classList.toggle('hidden', !si);
    };
    $('#p-modo_suplentes').onchange = () => { $('#suplentes-ayuda').textContent = ayudaModo($('#p-modo_suplentes').value, e.suplentes); };
    // C67: franjas por tipo de día; agregar y quitar filas no guarda hasta «Guardar».
    $('#franjas').onclick = (/** @type {any} */ ev) => {
      const mas = ev.target.closest('[data-franja-mas]');
      if (mas) {
        const caja = $(`[data-franjas-de="${mas.dataset.franjaMas}"]`);
        $('[data-sin-franjas]', caja)?.remove();
        caja.insertAdjacentHTML('beforeend', filaFranja({ nombre: '', desde: '', hasta: '' }, mas.dataset.franjaMas, true));
      }
      if (ev.target.closest('[data-quitar-franja]')) ev.target.closest('[data-franja]').remove();
    };
    // El filtro que quedó de antes se aplica al abrir; al tildar no se vuelve a filtrar, para que
    // la casilla no desaparezca bajo el cursor.
    fEnc.refrescar();
    // C56, R56.1: los dos botones cambian solo las casillas; guarda «Guardar asignación».
    /** @param {string[]} uids @param {boolean} valor */
    const poner = (uids, valor) => {
      for (const uid of uids) { const x = $(`[data-uid="${CSS.escape(uid)}"]`); if (x) x.checked = valor; }
      botonesMarcar();
    };
    if ($('#enc-marcar')) {
      $('#enc-marcar').onclick = () => poner(cuentasMarcar(casillas()).marcar, true);
      $('#enc-desmarcar').onclick = () => poner(cuentasMarcar(casillas()).desmarcar, false);
      $$('[data-uid]').forEach((x) => { x.addEventListener('change', botonesMarcar); });
      botonesMarcar();
    }
    $('#guardar-enc').onclick = async () => {
      const uids = $$('[data-uid]').filter((x) => x.checked).map((x) => x.dataset.uid);
      // R56.2: si se quita a alguien, primero el aviso con las cuentas de la base.
      const fuera = quitados(asignados, uids);
      if (fuera.length) {
        const c = await api('POST', `/api/estudios/${e.id}/encuestadores/consecuencias`, { uids: fuera });
        if (c.quitados.length && !(await confirmarQuitar(c, e.nombre))) return;
      }
      const r = await api('PUT', `/api/estudios/${e.id}/encuestadores`, { uids });
      toast('Asignación guardada.', 'ok');
      if (r.sesiones_cerradas?.en_llamada?.length) {
        toast(`${r.sesiones_cerradas.en_llamada.length} en llamada: salen del estudio al clasificarla.`, '');
      }
      parametros();
    };
  }
  pintarEstadoRecalculo(e, e.recalculo);
}

/**
 * C106: el cuestionario que usa el estudio, su versión vigente, cuántos estudios más lo usan, el editor y «Cambiar».
 * @param {any} c {id, nombre, vigente, estudios} o null @param {boolean} admin
 */
function htmlCuestionarioEstudio(c, admin) {
  const texto = c
    ? `<b>«${esc(c.nombre)}»</b> ${c.vigente ? `v${c.vigente.version}` : '<span class="badge badge-warn">sin versión publicada</span>'}
       ${c.estudios > 1 ? `<span class="small muted">· lo usan ${c.estudios} estudios</span>` : ''}`
    : '<span class="muted">Sin cuestionario</span>';
  return `<div class="row" id="cuestionario-actual">${texto}
    ${c ? `<a class="btn btn-ghost btn-sm" href="editor.html?cuestionario=${c.id}" title="Abrir el cuestionario en el editor">Abrir en el editor</a>` : ''}
    ${admin ? '<button class="btn btn-outline btn-sm" id="cambiar-cuestionario" title="R106.2: elegir de la lista, con aviso y confirmación">Cambiar…</button>' : ''}</div>
    <div class="field-hint">Se puede cambiar en cualquier momento: lo empezado sigue con su cuestionario y las entrevistas nuevas usan el nuevo.</div>`;
}

/**
 * C100, P1: «Recalculando: 4.200 de 12.000 casos» mientras corre (se vuelve a mirar cada 3 s, solo con la pantalla a
 * la vista) y «Recalculado el … por …» al terminar.
 * @param {any} e @param {any} r
 */
function pintarEstadoRecalculo(e, r) {
  const el = $('#recalculo-estado');
  if (!el) return;
  el.textContent = textoEstadoRecalculo(r, e.zona_horaria);
  clearTimeout(S.refresco);
  if (!enCurso(r)) return;
  S.refresco = setTimeout(async () => {
    if (S.vista !== 'parametros' || !$('#recalculo-estado')) return;
    try {
      pintarEstadoRecalculo(e, (await api('GET', `/api/estudios/${e.id}/recalculo`)).recalculo);
    } catch { pintarEstadoRecalculo(e, r); }
  }, CONSULTA_MS);
}

/**
 * C100, R100.2: pregunta a la base qué haría el recálculo con este guardado y, si algún caso cambia, lo muestra
 * con «Volver» (no guarda nada) y «Guardar y recalcular». Devuelve si se sigue con el guardado.
 * @param {string} ruta @param {any} cuerpo
 */
async function confirmarRecalculo(ruta, cuerpo) {
  let c;
  try { c = await api('POST', ruta, cuerpo); } catch (err) { toast(/** @type {any} */ (err).message, 'err'); return false; }
  if (!hayConsecuencias(c)) return true;
  return modal({ titulo: 'Este cambio recalcula los casos del estudio', ancho: 640, cuerpo: htmlConsecuencias(c),
    pie: '<button class="btn btn-ghost" data-no>Volver</button><button class="btn btn-orange" data-si>Guardar y recalcular</button>' },
  (caja, fin) => { $('[data-no]', caja).onclick = () => fin(false); $('[data-si]', caja).onclick = () => fin(true); }).then(Boolean);
}

/** C64: qué tipos de número disca el estudio. Lo cambia solo el administrador. @param {any} e */
async function tiposEstudio(e) {
  const d = await api('GET', `/api/estudios/${e.id}/tipos-numero`);
  /** @type {string[]} */ const agregados = [];
  const marcados = () => $$('[data-tipo-estudio]').filter((x) => x.checked).map((x) => x.dataset.tipoEstudio || '');
  const pintar = (/** @type {string[] | undefined} */ m) => {
    $('#tipos-estudio').innerHTML = htmlTiposEstudio(d, ADMIN, fechaHora, { marcados: m, agregados });
    if (!ADMIN) return;
    // Un país se agrega marcado, sin guardar: lo que ya estaba marcado o desmarcado se respeta.
    const agregar = () => {
      const t = destinoPorTexto(d.tipos, $('#agregar-destino').value);
      if (!t) { toast('No encuentro ese país. Escribí el nombre o el código, por ejemplo +54.', 'err'); return; }
      const antes = marcados();
      if (!agregados.includes(t.clave)) agregados.push(t.clave);
      pintar([...antes, t.clave]);
    };
    if ($('#agregar-destino')) {
      $('#agregar-destino-btn').onclick = agregar;
      $('#agregar-destino').onkeydown = (/** @type {KeyboardEvent} */ ev) => { if (ev.key === 'Enter') { ev.preventDefault(); agregar(); } };
    }
    $('#guardar-tipos').onclick = async () => {
      const tipos = marcados();
      // Habilitar un internacional es una decisión con costo: se confirma con la advertencia.
      const nuevos = internacionalesNuevos(d.tipos, tipos);
      if (nuevos.length) {
        const ok = await modal({ titulo: 'Habilitar un destino internacional', cuerpo: `<div class="alert alert-warn">${esc(textoAvisoInternacional(nuevos, d.aviso_internacional))}</div>`,
          pie: '<button class="btn btn-ghost" data-no>Volver</button><button class="btn btn-orange" data-si>Habilitar y guardar</button>' },
        (caja, fin) => { $('[data-no]', caja).onclick = () => fin(false); $('[data-si]', caja).onclick = () => fin(true); });
        if (!ok) return;
      }
      try {
        await api('PUT', `/api/estudios/${e.id}/tipos-numero`, { tipos });
        toast('Tipos de número guardados.', 'ok');
        await tiposEstudio(e);
      } catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
    };
  };
  pintar(undefined);
}

function leerParametros() {
  /** @type {any} */ const d = {};
  $$('[id^="p-"]').forEach((el) => {
    const k = el.id.slice(2);
    if (el.type === 'checkbox') d[k] = el.checked;
    else if (el.type === 'number') d[k] = el.value === '' ? null : Number(el.value);
    else d[k] = el.value || null;
  });
  const escalon = $('input[name="escalon"]:checked');
  if (escalon) Object.assign(d, guardarEscalon(escalon.value));
  d.reintentos = $$('[data-regla]').map((tr) => ({ codigo_telefono: Number(tr.dataset.regla), espera_min: Number($('[data-k=espera_min]', tr).value),
    tope: $('[data-k=tope]', tr).value === '' ? null : Number($('[data-k=tope]', tr).value), ventana: $('[data-k=ventana]', tr).value }));
  // C93, R93.10: la anulación por estudio; las que no cambiaron no se tocan (estudios._condiciones_suplente).
  const conds = $$('[data-cond]');
  if (conds.length) d.condiciones_suplente = conds.map((sel) => leerCondicion(sel.dataset.cond, sel.value));
  // C67 y C100 (R100.5): las franjas van siempre; si no cambiaron, el servidor no toca la tabla. El control de franjas
  // (R100.8) viaja con los demás `p-`. Un estudio sin franjas que sigue sin ninguna no las manda (R100.8: guarda igual).
  const franjas = franjasParaGuardar($$('[data-franja]').map((r) => ({ tipo_dia: r.dataset.tipoDia, nombre: $('[data-k=nombre]', r).value,
    desde: $('[data-k=desde]', r).value, hasta: $('[data-k=hasta]', r).value })));
  if (franjas.length || (S.estudio?.franjas || []).length) d.franjas = franjas;
  return d;
}

/** C56, R56.2: el aviso antes de quitar encuestadores. @param {any} c @param {string} estudio */
function confirmarQuitar(c, estudio) {
  const nombres = c.quitados.map((/** @type {any} */ q) => `<li>${esc(q.nombre)}${q.en_sesion ? ' <span class="badge">trabajando ahora</span>' : ''}${q.reservas ? ` <span class="small muted">· ${q.reservas} reserva${q.reservas === 1 ? '' : 's'}</span>` : ''}</li>`).join('');
  return modal({ titulo: 'Quitar encuestadores', cuerpo: `<p>${esc(textoQuitar(c, estudio))}</p><ul class="small">${nombres}</ul>`,
    pie: '<button class="btn btn-ghost" data-no>Volver</button><button class="btn btn-orange btn-del" data-si>Quitar y guardar</button>' },
  (caja, fin) => { $('[data-no]', caja).onclick = () => fin(false); $('[data-si]', caja).onclick = () => fin(true); }).then(Boolean);
}

/** C61, R61.6: el aviso antes de prender el parámetro con repetidos ya cargados. @param {number} n */
function confirmarRepetidos(n) {
  return modal({ titulo: 'Impedir teléfonos repetidos', cuerpo: `<div class="alert alert-warn">${esc(textoRepetidos(n))}</div>
    <p class="small muted">Los podés ver en Muestra → Teléfonos repetidos.</p>`,
  pie: '<button class="btn btn-ghost" data-no>Volver</button><button class="btn btn-orange" data-si>Prender y guardar</button>' },
  (caja, fin) => { $('[data-no]', caja).onclick = () => fin(false); $('[data-si]', caja).onclick = () => fin(true); }).then(Boolean);
}

/** @param {any} d */
/** C19, R19.3: pausar o cerrar saca del estudio a quien está trabajando en él. @param {string} estado */
function confirmarPausa(estado) {
  const cerrar = estado === 'cerrado';
  return modal({ titulo: cerrar ? 'Cerrar el estudio' : 'Pausar el estudio', cuerpo: `<p>Los encuestadores que están trabajando en él vuelven a la elección de estudio, con el aviso «El estudio se ${cerrar ? 'cerró' : 'pausó'}», y el discador deja de llamar en segundos. Quien está en una llamada la termina y la clasifica antes de salir.</p>
    ${cerrar ? '<p>Las agendas personales del estudio quedan libres.</p>' : '<p>Las agendas personales se conservan: vuelven a valer si se lo reactiva.</p>'}`,
  pie: `<button class="btn btn-ghost" data-no>Cancelar</button><button class="btn btn-orange${cerrar ? ' btn-del' : ''}" data-si>${cerrar ? 'Cerrar' : 'Pausar'}</button>` },
  (caja, fin) => { $('[data-no]', caja).onclick = () => fin(false); $('[data-si]', caja).onclick = () => fin(true); }).then(Boolean);
}

async function guardarParametros(d) {
  const antes = S.estudio.estado;
  try {
    S.estudio = await api('PATCH', `/api/estudios/${S.estudio.id}`, d);
    toast(S.estudio.recalculo_iniciado ? 'Estudio actualizado. Los casos se recalculan en segundo plano.' : 'Estudio actualizado.', 'ok');
    parametros();
    if (d.estado !== 'activo' || antes === 'activo') {
      // C19: quién quedó en llamada y sale al clasificar. C61: cuántos repetidos ya había.
      for (const a of S.estudio.avisos || []) toast(a, '');
      return;
    }
    // C13, P1: avisos que no bloquean, como una propiedad de guía que ninguna guía cargó todavía.
    if (S.estudio.avisos?.length) {
      await modal({ titulo: 'Se activó, con avisos', cuerpo: `<div class="alert alert-warn"><div>${S.estudio.avisos.map((/** @type {string} */ a) => esc(a)).join('<br>')}</div></div>
        <p class="small muted">No bloquea la activación: puede ser una guía que todavía no se cargó.</p>`, pie: '<button class="btn btn-dark" data-ok>Entendido</button>' },
      (caja, cerrar) => { $('[data-ok]', caja).onclick = () => cerrar(true); });
    }
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

// ───────────────────────────── muestra ─────────────────────────────

async function muestra() {
  const e = S.estudio = await api('GET', `/api/estudios/${S.estudio.id}`);
  // La guía no tiene un «origen»: el campo cerrado que tiene es si está activa (decisiones, C15).
  const fGuias = crearFiltro({ id: 'admin-guias', placeholder: 'Buscar guía', buscarEn: (g) => [g.nombre],
    desplegables: [{ clave: 'activa', etiqueta: 'Activa', valor: (g) => (g.activa ? 'si' : 'no'), opciones: [['si', 'activas'], ['no', 'desactivadas']] }],
    alCambiar: () => filasGuias() });
  $('#main').innerHTML = encabezado('Muestra', nombreEstudio(), 'Guías cargadas (phonebooks). Al cargar, cada columna va a un teléfono, a una columna reservada, a una propiedad de guía, solo a la ficha o se ignora.') +
    `<div class="card"><div class="card-header">${fGuias.barra()}</div><div class="card-body tight"><div class="table-wrap"><table><thead><tr><th>Guía</th><th>Casos</th><th>Fuera de marco</th><th>Tope fuera de marco</th><th>Prioridad</th><th>Semilla</th><th>Activa</th><th>Cargada</th></tr></thead>
    <tbody id="t-guias"></tbody></table></div></div></div>
    <div class="card mt"><div class="card-header"><span class="card-header-title">Teléfonos repetidos</span>
      <span class="row"><span class="small muted">${e.impedir_telefonos_repetidos ? 'Este estudio no admite repetidos nuevos' : 'Este estudio admite repetidos'}</span>
      <button class="btn btn-outline btn-sm" id="ver-repetidos">Ver los que ya hay</button></span></div>
      <div class="card-body tight" id="t-repetidos"></div></div>
    ${ADMIN ? `<div class="card mt"><div class="card-header"><span class="card-header-title">Cargar guía</span></div><div class="card-body">
      <div id="g-regla" class="mb"></div>
      <div class="form-row"><div class="form-group"><label>Nombre</label><input type="text" id="g-nombre" /></div>
        <div class="form-group"><label>Origen</label><select class="fselect" id="g-origen"><option value="marco">Marco (muestra del diseño)</option>
          <option value="lista_externa">Lista externa (agregado, fuera de marco)</option></select></div></div>
      <div class="form-row"><div class="form-group"><label>Prioridad</label><input type="number" id="g-prio" value="0" /></div>
        <div class="form-group"><label>Tope de fuera de marco</label><input type="number" id="g-tope" step="0.01" placeholder="vacío = sin tope" /></div></div>
      <div class="form-group"><label>Semilla del orden aleatorio</label><input type="number" id="g-semilla" placeholder="vacío = se genera una" />
        <div class="field-hint">El orden en que se trabajan los casos sale de la semilla y la fila del archivo: con la misma semilla, el mismo orden.</div></div>
      ${e.sustitutos_habilitados ? `<label class="check-inline"><input type="checkbox" id="g-de-suplentes" /> Es una guía de suplentes (reserva)</label>
        <div class="field-hint mb">Sus casos no se llaman hasta que cae un titular. ${e.modo_suplentes === 'uno_a_uno'
    ? 'En uno a uno cada fila trae la ranura del titular (columna sustituto, con su identificador) y el orden (grupo_sustituto); la carga rechaza la fila cuyo titular no existe.'
    : 'En este modo no hace falta ranura: se toma de la reserva por orden aleatorio.'}</div>` : ''}
      <div class="form-group"><label>Archivo CSV</label><input type="file" id="g-archivo" accept=".csv,text/csv" /></div>
      <button class="btn btn-orange" id="g-analizar">Siguiente: mapear columnas</button>
      <div id="g-mapeo" class="mt"></div><div id="g-res" class="mt"></div></div></div>` : ''}`;
  $('#ver-repetidos').onclick = () => verRepetidos(e);
  function filasGuias() {
    const vis = fGuias.aplicar(e.guias);
    $('#t-guias').innerHTML = !e.guias.length ? '<tr><td colspan="8" class="empty-state">Sin guías cargadas.</td></tr>' : !vis.length ? fGuias.vacio(8)
      : vis.map((/** @type {any} */ g) => `<tr><td class="td-strong">${esc(g.nombre)}${marcaGuia(g)}</td><td>${g.casos}</td><td>${g.fuera_marco}</td>
      <td>${g.tope_fuera_marco != null ? `${(g.tope_fuera_marco * 100).toFixed(0)}%` : 'sin tope'}</td><td>${g.prioridad}</td><td class="td-muted mono">${esc(g.semilla)}</td>
      <td>${ADMIN ? `<button class="btn btn-outline btn-sm" data-guia="${g.id}" data-activa="${g.activa}">${g.activa ? 'Desactivar' : 'Activar'}</button>` : g.activa ? 'sí' : 'no'}</td>
      <td class="td-muted">${fechaHora(g.cargada_en)}</td></tr>`).join('');
    $$('[data-guia]').forEach((b) => {
      b.onclick = async () => {
        const activar = b.dataset.activa !== 'true';
        try {
          /** @type {any} */ const cambio = { activa: activar };
          if (!activar) {
            // C22, R22.1: antes de desactivar, lo que se lleva puesto, calculado en el momento. Sin
            // agendas vivas se desactiva sin diálogo. R22.5: liberar las reservas es opcional.
            const c = await api('GET', `/api/guias/${b.dataset.guia}/consecuencias`);
            if (c.texto) {
              const r = await modal({ titulo: `Desactivar «${c.nombre}»`,
                cuerpo: `<p>${esc(c.texto)}</p>
                  ${c.reservados ? `<label class="check-inline"><input type="checkbox" id="g-liberar" /> Liberar también las reservas de esta guía</label>
                  <div class="field-hint">Para una guía que estaba mal cargada y no va a volver. Si no las liberás y la reactivás en el día, las agendas siguen siendo de quien las tenía.</div>` : ''}
                  <p class="small muted">Queda registrado que la desactivaste vos, con cuántos casos agendados tenía.</p>`,
                pie: '<button class="btn btn-outline" data-no>Cancelar</button><button class="btn btn-danger" data-ok>Desactivar</button>' },
              (caja, cerrar) => {
                $('[data-ok]', caja).onclick = () => cerrar({ liberar: !!$('#g-liberar', caja)?.checked });
                $('[data-no]', caja).onclick = () => cerrar(null);
              });
              if (!r) return;
              if (r.liberar) cambio.liberar_reservas = true;
            }
          }
          const g = await api('PATCH', `/api/guias/${b.dataset.guia}`, cambio);
          if (g.reservas_liberadas) toast(`${g.reservas_liberadas === 1 ? 'Una reserva liberada' : `${g.reservas_liberadas} reservas liberadas`}.`, 'ok');
          muestra();
        } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
      };
    });
  }
  filasGuias();
  if (!ADMIN) return;
  // El formato del teléfono, antes de elegir el archivo. Sale de invoke.telefono_discable.
  const regla = await api('GET', `/api/regla-telefono?estudio=${e.id}`);
  $('#g-regla').innerHTML = reglaTelefono(regla);
  $('#g-analizar').onclick = async () => {
    const archivo = $('#g-archivo').files[0];
    if (!archivo || !$('#g-nombre').value.trim()) return toast('Nombre y archivo.', 'err');
    $('#g-analizar').disabled = true;
    try {
      const csv = await archivo.text();
      const an = await api('POST', `/api/estudios/${e.id}/guias/analizar`, { csv });
      $('#g-res').innerHTML = '';
      pasoMapeo(e, csv, an);
    } catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
    $('#g-analizar').disabled = false;
  };
}

/** La regla del teléfono, en palabras y con ejemplos que pasaron por la función de la base. @param {any} r */
function reglaTelefono(r) {
  const fila = (/** @type {any} */ x) => `<tr><td class="mono">${esc(x.numero)}</td><td class="td-muted">→</td><td class="mono">${esc(x.normalizado || 'sin dígitos')}</td>
    <td>${x.discable ? '<span class="badge badge-ok">se acepta</span>' : '<span class="badge badge-err">se rechaza</span>'}</td>
    <td class="small muted">${x.prohibido ? 'nunca se disca' : x.tipo && !x.discable ? 'se disca a mano' : ''}</td></tr>`;
  return `<div class="alert alert-info"><div><b>Formato de los teléfonos.</b> ${esc(r.texto)}
    <table class="tabla-mini mt"><tbody>${r.acepta.map(fila).join('')}${r.rechaza.map(fila).join('')}</tbody></table>
    <div class="small mt">Un número que no cumple se muestra en la revisión, antes de confirmar la carga; una línea sin ningún teléfono discable no entra.</div></div></div>`;
}

/** «1 fila», «2 filas». @param {number} n @param {string} uno @param {string} [varios] */
const pl = (n, uno, varios = `${uno}s`) => `${n} ${n === 1 ? uno : varios}`;

const NOMBRE_DESTINO = /** @type {Record<string, string>} */ ({ telefono: 'Teléfono', ficha: 'Solo para la ficha', ignorar: 'Ignorar' });
const TIPO_PROP = /** @type {Record<string, string>} */ ({ categorica: 'categórica', numerica: 'numérica', texto: 'texto' });

/**
 * Paso de mapeo: cada columna con exactamente un destino, propuesto y no aplicado; las
 * categóricas valor por valor; la revisión antes de confirmar (C12).
 * @param {any} e @param {string} csv @param {any} an
 */
function pasoMapeo(e, csv, an) {
  let mapeo = mapeoInicial(an);
  const props = /** @type {Record<string, any>} */ (Object.fromEntries(an.catalogo.map((/** @type {any} */ p) => [p.clave, p])));
  /** @type {any} */
  let revision = null;
  const opciones = (/** @type {any} */ col) => {
    const actual = opcionDe(mapeo[col.columna]);
    const op = (/** @type {string} */ v, /** @type {string} */ t) => `<option value="${esc(v)}" ${v === actual ? 'selected' : ''}>${esc(t)}${v === opcionDe(col.sugerido) ? ' · propuesto' : ''}</option>`;
    return `${op('telefono', 'Teléfono')}
      <optgroup label="Columna reservada">${an.reservadas.map((/** @type {string} */ r) => op(`reservada:${r}`, r)).join('')}</optgroup>
      <optgroup label="Propiedad del catálogo">${an.catalogo.map((/** @type {any} */ p) => op(`propiedad:${p.clave}`, `${p.etiqueta} (${p.clave}, ${TIPO_PROP[p.tipo]})`)).join('')
        || '<option disabled>El catálogo está vacío</option>'}</optgroup>
      ${op('ficha', 'Solo para la ficha')}${op('ignorar', 'Ignorar')}`;
  };
  const pintarValores = (/** @type {any} */ col) => {
    const m = mapeo[col.columna];
    const p = m.destino === 'propiedad' ? props[m.propiedad || ''] : null;
    if (!p || p.tipo !== 'categorica') return '';
    m.valores = m.valores || valoresPropuestos(col, p.clave);
    const sug = col.categorias_sugeridas?.[p.clave] || {};
    return `<div class="mapeo-valores"><div class="small muted mb">Cada valor de «${esc(col.columna)}» va a una categoría de «${esc(p.etiqueta)}» o a ninguna.
        Un valor sin mapear deja al caso sin valor en esa propiedad.${col.distintos > col.valores.length ? ` Se muestran los ${col.valores.length} más frecuentes de ${col.distintos}; el resto queda sin mapear.` : ''}</div>
      <table class="tabla-mini"><tbody>${col.valores.map((/** @type {any} */ v) => `<tr><td class="mono">${esc(v.valor)}</td><td class="td-muted">${pl(v.filas, 'fila')}</td>
        <td><select class="fselect" data-valor="${esc(col.columna)}" data-v="${esc(v.valor)}">
          <option value="">— no mapear —</option>${p.categorias.map((/** @type {any} */ c) => `<option value="${esc(c.clave)}" ${m.valores?.[v.valor] === c.clave ? 'selected' : ''}>${esc(c.etiqueta)}${sug[v.valor] === c.clave ? ' · propuesto' : ''}</option>`).join('')}
        </select></td></tr>`).join('')}</tbody></table></div>`;
  };
  const pintar = () => {
    $('#g-mapeo').innerHTML = `<div class="card"><div class="card-header"><span class="card-header-title">Mapeo de columnas</span>
        <span class="muted small">${an.filas} líneas · separador «${esc(an.separador)}»</span></div><div class="card-body">
      <div class="alert alert-info mb">Todo lo que el cuestionario o una cuota vayan a usar tiene que estar en el catálogo de propiedades de guía. Lo demás, si se quiere ver, es «solo para la ficha»: el encuestador lo ve y nada más.
        El sistema propone un destino cuando el encabezado coincide con una propiedad; no se aplica hasta que confirmás la carga.</div>
      <div class="table-wrap"><table><thead><tr><th>Columna</th><th>Ejemplo</th><th>Valores distintos</th><th>Destino</th>
        <th title="C105: el teléfono principal del caso; las demás columnas de teléfono son secundarias">Principal</th></tr></thead><tbody>
      ${an.columnas.map((/** @type {any} */ c) => `<tr><td class="td-strong">${esc(c.columna)}</td><td class="td-muted mono">${esc(c.ejemplo)}</td>
        <td class="td-muted">${c.distintos}${c.vacios ? ` · ${c.vacios} vacías` : ''}</td>
        <td>${an.catalogo.length > 8 ? `<input type="search" class="buscar-destino" data-buscar="${esc(c.columna)}" placeholder="Buscar propiedad…" />` : ''}
          <select class="fselect" data-col="${esc(c.columna)}">${opciones(c)}</select></td>
        <td>${mapeo[c.columna].destino === 'telefono' ? `<label class="check-inline"><input type="radio" name="g-principal" data-principal="${esc(c.columna)}"
          ${mapeo[c.columna].principal ? 'checked' : ''} /> Principal</label>` : ''}</td></tr>
        ${pintarValores(c) ? `<tr><td colspan="5">${pintarValores(c)}</td></tr>` : ''}`).join('')}
      </tbody></table></div>
      <div class="field-hint">Por defecto el principal es la primera columna de teléfono. Las demás columnas de teléfono son secundarias, en su orden.</div>
      <button class="btn btn-orange mt" id="g-revisar">Siguiente: revisar</button><div id="g-revision" class="mt"></div></div></div>`;
    $$('[data-col]').forEach((sel) => {
      sel.onchange = () => {
        const col = an.columnas.find((/** @type {any} */ c) => c.columna === sel.dataset.col);
        mapeo[col.columna] = destinoDe(sel.value);
        revision = null;
        pintar();
      };
    });
    // C105, R105.1: una sola columna de teléfono es la principal.
    $$('[data-principal]').forEach((r) => {
      r.onchange = () => {
        mapeo = elegirPrincipal(mapeo, r.dataset.principal);
        revision = null;
        $('#g-revision').innerHTML = '';
      };
    });
    $$('[data-buscar]').forEach((inp) => {
      inp.oninput = () => {
        const q = inp.value.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase();
        $$('optgroup[label="Propiedad del catálogo"] option', /** @type {HTMLElement} */ (inp.parentElement)).forEach((o) => {
          /** @type {HTMLOptionElement} */ (o).hidden = !!q && !o.textContent?.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().includes(q);
        });
      };
    });
    $$('[data-valor]').forEach((sel) => {
      sel.onchange = () => {
        const m = mapeo[sel.dataset.valor];
        m.valores = { ...m.valores, [sel.dataset.v]: sel.value || null };
        revision = null;
        $('#g-revision').innerHTML = '';
      };
    });
    $('#g-revisar').onclick = revisar;
  };
  const revisar = async () => {
    try {
      revision = (await api('POST', `/api/estudios/${e.id}/guias/analizar`, { csv, mapeo })).revision;
    } catch (err) { return toast(/** @type {any} */ (err).message, 'err'); }
    const malos = hayProblemas(revision);
    $('#g-revision').innerHTML = `<div class="card"><div class="card-header"><span class="card-header-title">Revisión antes de confirmar</span></div><div class="card-body">
      ${pintarRevision(revision)}
      ${malos ? `<label class="check-inline mt"><input type="checkbox" id="g-consciente" /> Revisé lo que va a quedar mal y quiero cargar igual</label><br>` : ''}
      <button class="btn btn-orange mt" id="g-cargar" ${malos ? 'disabled' : ''}>Confirmar carga</button></div></div>`;
    if (malos) $('#g-consciente').onchange = () => { $('#g-cargar').disabled = !$('#g-consciente').checked; };
    $('#g-cargar').onclick = cargar;
  };
  const cargar = async () => {
    if (!revision) return;
    $('#g-cargar').disabled = true;
    try {
      const r = await api('POST', `/api/estudios/${e.id}/guias`, { nombre: $('#g-nombre').value.trim(), csv, mapeo,
        origen: $('#g-origen').value, prioridad: Number($('#g-prio').value || 0), semilla: $('#g-semilla').value || null, tope_fuera_marco: $('#g-tope').value === '' ? null : Number($('#g-tope').value),
        de_suplentes: !!$('#g-de-suplentes')?.checked });
      $('#g-mapeo').innerHTML = '';
      $('#g-res').innerHTML = `<div class="alert alert-success">${r.casos} casos y ${r.telefonos} teléfonos cargados (semilla ${r.semilla}); ${r.valores_de_propiedades} valores de propiedades de guía.
        ${r.total_rechazadas ? ` ${pl(r.total_rechazadas, 'línea rechazada', 'líneas rechazadas')}${r.rechazadas_por_repetido ? ` (${r.rechazadas_por_repetido} por teléfono repetido)` : ''}.` : ''}${r.total_telefonos_invalidos ? ` ${r.total_telefonos_invalidos} teléfonos no discables quedaron afuera.` : ''}${r.casos_con_numero_en_lista_negra ? ` ${r.casos_con_numero_en_lista_negra} casos tienen un número en la lista de no llamar.` : ''}</div>
        ${resumenCuentas(r.revision)}
        ${r.rechazadas.length ? `<div class="small muted">${r.rechazadas.slice(0, 20).map((/** @type {any} */ x) => `línea ${x.linea}: ${esc(x.motivo)}`).join('<br>')}</div>` : ''}
        <button class="btn btn-outline btn-sm mt" id="g-listo">Ver las guías</button>`;
      $('#g-listo').onclick = muestra;
    } catch (err) { toast(/** @type {any} */ (err).message, 'err'); $('#g-cargar').disabled = false; }
  };
  pintar();
}

/** C61, R61.5: los números que ya están en más de un caso. Solo para ver y decidir. @param {any} e */
async function verRepetidos(e) {
  const caja = $('#t-repetidos');
  caja.innerHTML = '<div class="spinner"></div>';
  /** @type {any[]} */
  let filas;
  try { filas = await api('GET', `/api/estudios/${e.id}/telefonos-repetidos`); }
  catch (err) { caja.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (err).message)}</div>`; return; }
  caja.innerHTML = !filas.length ? '<div class="empty-state">Ningún teléfono está en más de un caso de este estudio.</div>'
    : `<div class="card-body small muted">${esc(textoRepetidos(filas.length))}</div>
    <div class="table-wrap"><table><thead><tr><th>Número</th><th>Casos</th><th>Cuáles</th></tr></thead><tbody>
    ${filas.map((f) => `<tr><td class="mono td-strong">${esc(f.normalizado)}</td><td>${f.casos}</td>
      <td class="small">${f.detalle.map((/** @type {any} */ c) => `caso ${c.caso_id}${c.identificador ? ` «${esc(c.identificador)}»` : ''} · ${esc(c.guia)}${c.linea ? `, línea ${c.linea}` : ''}${c.estado ? ` · ${esc(c.estado)}` : ''}`).join('<br>')}</td></tr>`).join('')}
    </tbody></table></div>`;
}

/** Lo que va a quedar mal, con cantidades y líneas de ejemplo. @param {any} rev */
function pintarRevision(rev) {
  const lineas = (/** @type {number[]} */ xs) => xs.length ? ` (línea${xs.length > 1 ? 's' : ''} ${xs.join(', ')}${xs.length >= 5 ? '…' : ''})` : '';
  const bloques = [];
  if (rev.telefonos_no_discables.total) {
    bloques.push(`<div class="revision-item"><b>${pl(rev.telefonos_no_discables.total, 'teléfono no discable', 'teléfonos no discables')}</b> en ${pl(rev.telefonos_no_discables.filas, 'línea')}.
      <div class="small muted">${rev.telefonos_no_discables.ejemplos.slice(0, 15).map((/** @type {any} */ x) => `línea ${x.linea}: ${esc(x.numero)}, ${esc(x.motivo)}`).join('<br>')}</div></div>`);
  }
  // C61, R61.3: cuántas líneas se van a rechazar por un teléfono repetido, antes de confirmar.
  const rep = rev.telefonos_repetidos;
  if (rep?.filas && rep.impedidos) {
    bloques.push(`<div class="revision-item"><b>${esc(textoRevisionRepetidos(rep))}</b>
      <div class="small muted">${rep.ejemplos.slice(0, 15).map((/** @type {any} */ x) => `línea ${x.linea}: ${esc(x.motivo)}`).join('<br>')}</div></div>`);
  }
  if (rev.lineas_que_no_entran.total) {
    bloques.push(`<div class="revision-item"><b>${rev.lineas_que_no_entran.total === 1 ? '1 línea no va a entrar' : `${rev.lineas_que_no_entran.total} líneas no van a entrar`}</b>: sin ningún teléfono discable.
      <div class="small muted">${rev.lineas_que_no_entran.ejemplos.slice(0, 15).map((/** @type {any} */ x) => `línea ${x.linea}: ${esc(x.motivo)}`).join('<br>')}</div></div>`);
  }
  for (const c of rev.categoricas_sin_mapear) {
    bloques.push(`<div class="revision-item"><b>${pl(c.filas, 'fila')} sin valor en «${esc(c.etiqueta)}»</b>: valores de «${esc(c.columna)}» sin mapear.
      <div class="small muted">${c.valores.slice(0, 15).map((/** @type {any} */ v) => `«${esc(v.valor)}»: ${pl(v.filas, 'fila')}${lineas(v.lineas)}`).join('<br>')}</div></div>`);
  }
  for (const n of rev.numericas_ilegibles) {
    bloques.push(`<div class="revision-item"><b>${pl(n.filas, 'valor ilegible', 'valores ilegibles')} en «${esc(n.etiqueta)}»</b> (se acepta coma o punto decimal, sin separador de miles).
      <div class="small muted">${n.ejemplos.slice(0, 15).map((/** @type {any} */ x) => `línea ${x.linea}: «${esc(x.valor)}»`).join('<br>')}</div></div>`);
  }
  if (rev.columnas_ignoradas.length) {
    bloques.push(`<div class="revision-item"><b>Columnas ignoradas</b>: ${rev.columnas_ignoradas.map((/** @type {string} */ c) => `«${esc(c)}»`).join(', ')}.</div>`);
  }
  const dato = (rep?.filas && !rep.impedidos ? `<div class="alert alert-info mt">${esc(textoRevisionRepetidos(rep))}</div>` : '')
    // C105: qué columna es la principal y en cuántas líneas hace de principal un secundario (un dato, no un problema).
    + textosPrincipal(rev.principal).map((t) => `<div class="alert alert-info mt" data-revision-principal>${esc(t)}</div>`).join('');
  return bloques.length ? `<div class="alert alert-warn">Esto va a quedar mal si confirmás. Podés volver al mapeo y corregirlo, o cargar igual a sabiendas.</div>${bloques.join('')}${dato}`
    : `<div class="alert alert-success">${rev.filas} líneas sin problemas: todos los teléfonos son discables, todos los valores están mapeados y no se ignora ninguna columna.</div>${dato}`;
}

/** Las cuentas de la revisión repetidas en el resumen de la carga. @param {any} c */
function resumenCuentas(c) {
  const partes = [];
  for (const [p, n] of Object.entries(c.categoricas_sin_mapear)) partes.push(`${pl(Number(n), 'fila')} sin valor en «${esc(p)}» (sin mapear)`);
  for (const [p, n] of Object.entries(c.numericas_ilegibles)) partes.push(`${pl(Number(n), 'valor ilegible', 'valores ilegibles')} en «${esc(p)}»`);
  if (c.columnas_ignoradas.length) partes.push(`columnas ignoradas: ${c.columnas_ignoradas.map((/** @type {string} */ x) => `«${esc(x)}»`).join(', ')}`);
  return partes.length ? `<div class="small mt">${partes.join(' · ')}</div>` : '';
}

// ───────────────────────────── propiedades de guía ─────────────────────────────

async function propiedades() {
  const lista = await api('GET', '/api/propiedades');
  const f = crearFiltro({ id: 'admin-propiedades', placeholder: 'Buscar por clave o etiqueta', buscarEn: (p) => [p.clave, p.etiqueta],
    desplegables: [{ clave: 'tipo', etiqueta: 'Tipo', valor: (p) => p.tipo, opciones: /** @type {[string, string][]} */ (Object.entries(TIPO_PROP)) },
      { clave: 'activa', etiqueta: 'Estado', valor: (p) => (p.activa ? 'si' : 'no'), opciones: [['si', 'activas'], ['no', 'desactivadas']] }],
    alCambiar: () => filas() });
  $('#main').innerHTML = encabezado('Propiedades de guía', '', 'El vocabulario de los datos de la muestra, común a todos los estudios. Lo que el cuestionario o una cuota usen tiene que estar acá.') +
    `${ADMIN ? '' : '<div class="alert alert-info mb">Modo lectura: el catálogo lo administra el rol administrador.</div>'}
    <div class="card"><div class="card-header">${f.barra()}</div><div class="card-body tight"><div class="table-wrap"><table><thead><tr>${ADMIN ? '<th></th>' : ''}<th>Propiedad</th><th>Tipo</th><th>Categorías</th><th>Valores</th><th>Estado</th><th>Último cambio</th><th></th></tr></thead>
    <tbody id="t-propiedades"></tbody></table></div></div></div>`;
  function filas() {
    const vis = f.aplicar(lista);
    // Con un filtro puesto no se reordena: subir o bajar movería contra una fila que no se ve.
    const ordenar = ADMIN && !f.activo();
    $('#t-propiedades').innerHTML = !lista.length ? `<tr><td colspan="8" class="empty-state">El catálogo está vacío.${ADMIN ? ' Creá la primera propiedad con «Nueva propiedad».' : ''}</td></tr>`
      : !vis.length ? f.vacio(8) : vis.map((/** @type {any} */ p) => { const i = lista.indexOf(p); return `<tr class="${p.activa ? '' : 'fila-inactiva'}">
      ${ADMIN ? `<td class="nowrap">${ordenar ? `<button class="btn btn-ghost btn-sm" data-subir="${i}" ${i ? '' : 'disabled'} aria-label="Subir">↑</button><button class="btn btn-ghost btn-sm" data-bajar="${i}" ${i < lista.length - 1 ? '' : 'disabled'} aria-label="Bajar">↓</button>` : ''}</td>` : ''}
      <td><span class="td-strong">${esc(p.etiqueta)}</span><div class="small"><span class="kbd" data-clave>${esc(p.clave)}</span></div>${p.descripcion ? `<div class="small muted">${esc(p.descripcion)}</div>` : ''}</td>
      <td>${TIPO_PROP[p.tipo]}</td>
      <td class="small">${p.tipo === 'categorica' ? p.categorias.map((/** @type {any} */ c) => `<span class="badge ${c.activa ? 'badge-user' : 'badge-off'}">${esc(c.etiqueta)}</span>`).join(' ') || '<span class="muted">ninguna</span>' : '—'}</td>
      <td>${p.valores}</td><td><span class="badge ${p.activa ? 'badge-on' : 'badge-off'}">${p.activa ? 'activa' : 'desactivada'}</span></td>
      <td class="td-muted small">${esc(p.modificada_por_nombre || p.creada_por)}<br><span class="nowrap">${fechaHora(p.modificada_en || p.creada_en)}</span>
        <br><a href="#" data-historial="${p.id}">Ver historial</a></td>
      <td><button class="btn btn-outline btn-sm" data-ver="${p.id}">${ADMIN ? 'Editar' : 'Ver'}</button></td></tr>`; }).join('');
    enlazarFilas();
  }
  if (ADMIN) {
    $('#ph-acciones').innerHTML = '<button class="btn btn-orange" id="nueva-prop">Nueva propiedad</button>';
    $('#nueva-prop').onclick = () => editarPropiedad(null);
  }
  const mover = async (/** @type {number} */ i, /** @type {number} */ j) => {
    // Reordenar es reescribir el orden de toda la lista: queda consecutivo y sin empates.
    const orden = lista.map((/** @type {any} */ p) => p.id);
    [orden[i], orden[j]] = [orden[j], orden[i]];
    try {
      for (const [k, id] of orden.entries()) {
        if (lista.find((/** @type {any} */ p) => p.id === id).orden !== k + 1) await api('PATCH', `/api/propiedades/${id}`, { orden: k + 1 });
      }
    } catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
    propiedades();
  };
  function enlazarFilas() {
    $$('[data-subir]').forEach((b) => { b.onclick = () => mover(Number(b.dataset.subir), Number(b.dataset.subir) - 1); });
    $$('[data-bajar]').forEach((b) => { b.onclick = () => mover(Number(b.dataset.bajar), Number(b.dataset.bajar) + 1); });
    $$('[data-ver]').forEach((b) => { b.onclick = () => editarPropiedad(lista.find((/** @type {any} */ p) => p.id === Number(b.dataset.ver))); });
    $$('[data-historial]').forEach((b) => {
      b.onclick = (/** @type {Event} */ ev) => { ev.preventDefault(); historialPropiedad(lista.find((/** @type {any} */ p) => p.id === Number(b.dataset.historial))); };
    });
  }
  filas();
}

/** Alta o edición de una propiedad, con sus categorías. @param {any} p */
async function editarPropiedad(p) {
  const fija = p && p.valores > 0;
  const lectura = !ADMIN;
  const dis = lectura ? 'disabled' : '';
  const cuerpo = `<div class="form-group"><label>Etiqueta</label><input type="text" id="p-etq" value="${esc(p?.etiqueta ?? '')}" ${dis} /></div>
    <div class="form-row"><div class="form-group"><label>Clave</label><input type="text" id="p-clave" class="mono" value="${esc(p?.clave ?? '')}" ${fija || lectura ? 'disabled' : ''} />
      <div class="field-hint" id="p-clave-ayuda">${fija ? 'Tiene valores cargados: la clave ya no cambia, porque es lo que referencian cuestionarios y cuotas.' : 'Minúsculas, números y guión bajo; empieza con una letra. Es lo que va a referenciar el cuestionario.'}</div></div>
      <div class="form-group"><label>Tipo</label><select class="fselect" id="p-tipo" ${fija || lectura || (p?.categorias?.length) ? 'disabled' : ''}>
        ${Object.entries(TIPO_PROP).map(([v, t]) => `<option value="${v}" ${p?.tipo === v ? 'selected' : ''}>${t}</option>`).join('')}</select>
        ${fija ? '<div class="field-hint">Con valores cargados, el tipo tampoco cambia.</div>' : ''}</div></div>
    <div class="form-group"><label>Descripción</label><textarea id="p-desc" rows="2" style="width:100%" ${dis}>${esc(p?.descripcion ?? '')}</textarea></div>
    ${p ? `<label class="check-inline"><input type="checkbox" id="p-activa" ${p.activa ? 'checked' : ''} ${dis} /> Activa: se ofrece en cargas, selectores y condiciones</label>` : ''}
    <div id="p-cats" class="mt"></div>`;
  const pie = lectura ? '' : `${p && !fija ? '<button class="btn btn-ghost" data-borrar>Borrar</button>' : ''}<button class="btn btn-orange" data-ok>${p ? 'Guardar' : 'Crear'}</button>`;
  const r = await modal({ titulo: p ? `Propiedad «${p.etiqueta}»` : 'Nueva propiedad', ancho: 720, cuerpo, pie }, (caja, cerrar) => {
    const tipo = () => $('#p-tipo', caja).value;
    /** @type {{etiqueta: string}[]} */
    const nuevas = [];
    const pintarCats = () => {
      if (tipo() !== 'categorica') { $('#p-cats', caja).innerHTML = ''; return; }
      const cats = p?.categorias || [];
      $('#p-cats', caja).innerHTML = `<label>Categorías</label>
        <table class="tabla-mini"><tbody>${cats.map((/** @type {any} */ c) => `<tr class="${c.activa ? '' : 'fila-inactiva'}">
          <td><input type="text" value="${esc(c.etiqueta)}" data-cat-etq="${c.id}" ${dis} /></td><td class="mono small">${esc(c.clave)}</td>
          <td class="td-muted small">${c.valores} valores</td>
          <td class="nowrap">${lectura ? (c.activa ? '' : 'desactivada') : `<button class="btn btn-ghost btn-sm" data-cat-act="${c.id}">${c.activa ? 'Desactivar' : 'Activar'}</button>
            ${c.valores ? '' : `<button class="btn btn-ghost btn-sm" data-cat-borrar="${c.id}">Borrar</button>`}`}</td></tr>`).join('')}
          ${nuevas.map((n, i) => `<tr><td><input type="text" value="${esc(n.etiqueta)}" data-nueva="${i}" /></td><td class="mono small">${esc(claveSugerida(n.etiqueta).replace(/^p_/, ''))}</td><td class="td-muted small">nueva</td><td></td></tr>`).join('')}
        </tbody></table>
        ${lectura ? '' : '<div class="cat-nueva mt"><input type="text" id="p-cat-nueva" placeholder="Etiqueta de la categoría nueva" /><button class="btn btn-outline btn-sm" id="p-cat-agregar">Agregar</button></div>'}`;
      $$('[data-nueva]', caja).forEach((i) => { i.oninput = () => { nuevas[Number(i.dataset.nueva)].etiqueta = i.value; }; });
      if (lectura) return;
      $('#p-cat-agregar', caja).onclick = () => {
        const v = $('#p-cat-nueva', caja).value.trim();
        if (v) { nuevas.push({ etiqueta: v }); pintarCats(); $('#p-cat-nueva', caja).focus(); }
      };
      $('#p-cat-nueva', caja).onkeydown = (/** @type {KeyboardEvent} */ ev) => { if (ev.key === 'Enter') $('#p-cat-agregar', caja).click(); };
      $$('[data-cat-act]', caja).forEach((b) => {
        b.onclick = async () => {
          const c = cats.find((/** @type {any} */ x) => x.id === Number(b.dataset.catAct));
          try { Object.assign(c, await api('PATCH', `/api/categorias/${c.id}`, { activa: !c.activa })); pintarCats(); } catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
        };
      });
      $$('[data-cat-borrar]', caja).forEach((b) => {
        b.onclick = async () => {
          try { await api('DELETE', `/api/categorias/${b.dataset.catBorrar}`); p.categorias = cats.filter((/** @type {any} */ x) => x.id !== Number(b.dataset.catBorrar)); pintarCats(); }
          catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
        };
      });
    };
    pintarCats();
    if (lectura) return;
    $('#p-tipo', caja).onchange = pintarCats;
    if (!p) {
      // La clave se propone desde la etiqueta mientras nadie la toque.
      let tocada = false;
      $('#p-clave', caja).oninput = () => { tocada = true; };
      $('#p-etq', caja).oninput = () => { if (!tocada) $('#p-clave', caja).value = claveSugerida($('#p-etq', caja).value); };
    }
    $('[data-borrar]', caja)?.addEventListener('click', () => cerrar({ borrar: true }));
    $('[data-ok]', caja).onclick = () => {
      const clave = $('#p-clave', caja).value.trim();
      if (!fija && !CLAVE_VALIDA.test(clave)) {
        const ayuda = $('#p-clave-ayuda', caja);
        ayuda.textContent = `«${clave}» no sirve como clave: minúsculas sin tildes, números y guión bajo, empezando con una letra.`;
        ayuda.classList.add('field-error');
        return;
      }
      const etiquetas = Object.fromEntries($$('[data-cat-etq]', caja).map((i) => [i.dataset.catEtq, i.value.trim()]));
      cerrar({ etiqueta: $('#p-etq', caja).value.trim(), descripcion: $('#p-desc', caja).value.trim(),
        ...(fija ? {} : { clave, tipo: tipo() }), ...(p ? { activa: $('#p-activa', caja).checked } : {}),
        nuevas: nuevas.filter((n) => n.etiqueta.trim()), etiquetas });
    };
  });
  if (!r) return propiedades();
  try {
    if (r.borrar) {
      await api('DELETE', `/api/propiedades/${p.id}`);
      toast('Propiedad borrada.', 'ok');
      return propiedades();
    }
    const { nuevas, etiquetas, ...datos } = r;
    if (p) {
      await api('PATCH', `/api/propiedades/${p.id}`, datos);
      for (const c of p.categorias || []) {
        if (etiquetas[c.id] && etiquetas[c.id] !== c.etiqueta) await api('PATCH', `/api/categorias/${c.id}`, { etiqueta: etiquetas[c.id] });
      }
      for (const n of nuevas) await api('POST', `/api/propiedades/${p.id}/categorias`, n);
    } else {
      await api('POST', '/api/propiedades', { ...datos, categorias: nuevas });
    }
    toast('Propiedad guardada.', 'ok');
  } catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
  propiedades();
}

/** Quién cambió qué y cuándo. @param {any} p */
async function historialPropiedad(p) {
  const h = await api('GET', `/api/propiedades/${p.id}/historial`);
  const ACCION = /** @type {Record<string, string>} */ ({ alta: 'Alta', cambio: 'Cambio', desactivacion: 'Desactivación', reactivacion: 'Reactivación', baja: 'Baja' });
  const que = (/** @type {any} */ x) => {
    const sujeto = x.categoria_id ? `categoría «${esc((x.despues || x.antes).etiqueta)}»` : 'propiedad';
    if (x.accion !== 'cambio') return sujeto;
    const campos = Object.keys(x.despues).filter((k) => JSON.stringify(x.despues[k]) !== JSON.stringify(x.antes[k]));
    return `${sujeto}: ${campos.map((k) => `${esc(k)} «${esc(x.antes[k])}» → «${esc(x.despues[k])}»`).join(', ')}`;
  };
  await modal({ titulo: `Historial de «${p.etiqueta}»`, ancho: 720, cuerpo: `<div class="table-wrap"><table><thead><tr><th>Cuándo</th><th>Quién</th><th>Qué</th><th></th></tr></thead><tbody>
    ${h.map((/** @type {any} */ x) => `<tr><td class="td-muted nowrap">${fechaHora(x.en)}</td><td>${esc(x.autor_nombre || x.autor)}</td><td>${ACCION[x.accion]}</td><td class="small">${que(x)}</td></tr>`).join('')}
    </tbody></table></div>` });
}

// ───────────────────────────── telefonía (C17) ─────────────────────────────

const ACCION_TEL = /** @type {Record<string, string>} */ ({ alta: 'Alta', cambio: 'Cambio', baja: 'Baja' });

/** Tipos de número discables, sus plantillas, la prueba de discado y los números que nunca se discan. */
async function telefonia() {
  const [d, pg] = await Promise.all([api('GET', '/api/telefonia'), api('GET', '/api/parametros-globales')]);
  const si = (/** @type {boolean} */ v) => (v ? '<span class="badge badge-on">sí</span>' : '<span class="badge badge-off">no</span>');
  const fila = (/** @type {any} */ t) => `<tr data-busca="${esc(`${t.nombre} ${t.clave}`)}"><td style="min-width:200px"><span class="td-strong">${esc(t.nombre)}</span> <span class="kbd small">${esc(t.clave)}</span><div class="small muted">${esc(t.en_palabras)}</div></td>
      <td class="mono small nowrap">${esc(t.patron)}</td><td class="small"><span class="mono">${esc(t.ejemplo)}</span><div class="muted mono">→ ${esc(t.cadena_ejemplo).replace('@', '<wbr>@')}</div></td>
      <td class="small nowrap"><div>guía ${si(t.carga_en_guia)}</div><div class="mt">pacer ${si(t.pacer)}</div>${t.internacional ? '<div class="mt"><span class="badge badge-warn">internacional</span></div>' : ''}<div class="mt">estudios nuevos ${si(t.predeterminado)}</div></td><td class="nowrap"><span class="mono small">${esc(t.plantilla)}</span>
        <div class="mt"><button class="btn btn-outline btn-sm" data-tipo="${esc(t.clave)}">Editar</button> <button class="btn btn-outline btn-sm" data-probar="${esc(t.clave)}">Probar</button></div></td></tr>`;
  const cabeza = '<thead><tr><th>Tipo</th><th>Patrón</th><th>Ejemplo y cadena</th><th>Se usa en</th><th>Plantilla</th></tr></thead>';
  // C64: el catálogo trae un destino por código de país; van aparte, plegados y con buscador.
  const externos = d.tipos.filter((/** @type {any} */ t) => t.internacional);
  $('#main').innerHTML = encabezado('Telefonía', '', 'Qué números se pueden discar, con qué cadena sale cada tipo hacia el tronco y qué números no se discan nunca.') +
    htmlTopeLlamadas(pg) + htmlAvisoRed(pg) +
    `<div class="card mb"><div class="card-header"><b>Tipos de número</b><div class="small muted">Un número se disca si es de algún tipo. La plantilla arma la cadena que recibe Asterisk; {numero} es el número normalizado (sin 0 ni 598). Cambiar una plantilla afecta solo a las llamadas que empiezan después.</div></div>
    <div class="card-body tight"><div class="table-wrap"><table>${cabeza}<tbody>
    ${d.tipos.filter((/** @type {any} */ t) => !t.internacional).map(fila).join('')}
    </tbody></table></div>
    ${externos.length ? `<details style="padding:12px"><summary><b>Destinos del exterior</b> <span class="small muted">(${externos.length}, uno por código de país; cada estudio habilita en Parámetros los que disca)</span></summary>
      <input type="text" id="buscar-tipo" class="mt" placeholder="Buscar: nombre o +código" autocomplete="off" style="max-width:320px" />
      <div class="table-wrap mt"><table>${cabeza}<tbody>${externos.map(fila).join('')}</tbody></table></div></details>` : ''}</div></div>
    <div class="card mb"><div class="card-header"><b>Números que nunca se discan</b><div class="small muted">Ninguna llamada, a mano o del discador automático, sale hacia uno de estos números. Un intento queda registrado con quién lo hizo. Para discar uno hay que sacarlo de la lista, y eso también queda registrado.</div></div>
    <div class="card-body tight"><div class="table-wrap"><table><thead><tr><th>Número</th><th>Por qué</th><th>Lo agregó</th><th></th></tr></thead><tbody>
    ${d.prohibidos.length ? d.prohibidos.map((/** @type {any} */ n) => `<tr><td class="mono td-strong">${esc(n.numero_normalizado)}</td><td>${esc(n.motivo)}</td>
      <td class="td-muted small">${esc(n.creado_por_nombre)} · ${fechaHora(n.creado_en)}</td>
      <td><button class="btn btn-outline btn-sm btn-del" data-quitar="${esc(n.numero_normalizado)}">Sacar de la lista</button></td></tr>`).join('')
      : '<tr><td colspan="4" class="empty-state">La lista está vacía.</td></tr>'}
    </tbody></table></div>
    <div class="row mt" style="padding:0 12px 12px;gap:8px;flex-wrap:wrap"><input type="text" id="np-numero" placeholder="Número (ej. 911)" style="max-width:160px" />
      <input type="text" id="np-motivo" placeholder="Por qué (ej. Emergencias)" style="flex:1;min-width:200px" /><button class="btn btn-orange" id="np-agregar">Agregar</button></div></div></div>
    <div class="card"><div class="card-header"><b>Historial</b></div><div class="card-body tight"><div class="table-wrap"><table><thead><tr><th>Cuándo</th><th>Quién</th><th>Qué</th></tr></thead><tbody>
    ${d.historial.map((/** @type {any} */ h) => `<tr><td class="td-muted nowrap">${fechaHora(h.en)}</td><td>${esc(h.autor_nombre)}</td><td class="small">${queTelefonia(h)}</td></tr>`).join('')
      || '<tr><td colspan="3" class="empty-state">Sin cambios.</td></tr>'}
    </tbody></table></div></div></div>`;
  $('#ph-acciones').innerHTML = '<button class="btn btn-orange" id="nuevo-tipo">Nuevo tipo</button>';
  $('#nuevo-tipo').onclick = () => editarTipo(null);
  $$('[data-parametro]').forEach((b) => {
    b.onclick = async () => {
      const clave = b.dataset.parametro || '';
      const campo = /** @type {HTMLInputElement} */ ($(`#${b.dataset.campo}`));
      const valor = Number(campo.value);
      const minimo = Number(campo.min || 1);
      const maximo = campo.max ? Number(campo.max) : null;
      // Lo hace cumplir la base (0042 y, para el aviso de caída del tronco, 0053); acá solo para decirlo en palabras
      // antes de mandarlo.
      if (!Number.isInteger(valor) || valor < minimo || (maximo != null && valor > maximo)) {
        toast(maximo != null ? `Poné un número entero entre ${minimo} y ${maximo}.` : `Poné un número entero, ${minimo} o más.`, 'err');
        return;
      }
      try {
        await api('PUT', `/api/parametros-globales/${encodeURIComponent(clave)}`, { valor });
        toast(b.dataset.rige || 'Guardado. Rige desde la próxima llamada, sin reiniciar nada.', 'ok');
        telefonia();
      } catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
    };
  });
  const buscar = $('#buscar-tipo');
  if (buscar) {
    buscar.oninput = () => $$('details [data-busca]').forEach((tr) => { tr.hidden = !coincideBusqueda(tr.dataset.busca || '', buscar.value); });
  }
  $$('[data-tipo]').forEach((b) => { b.onclick = () => editarTipo(d.tipos.find((/** @type {any} */ t) => t.clave === b.dataset.tipo)); });
  $$('[data-probar]').forEach((b) => { b.onclick = () => probarDiscado(d.tipos.find((/** @type {any} */ t) => t.clave === b.dataset.probar)); });
  $$('[data-quitar]').forEach((b) => {
    b.onclick = async () => {
      const ok = await modal({ titulo: `Sacar ${b.dataset.quitar} de la lista`, cuerpo: `<p>Desde ahora se va a poder discar <b class="mono">${esc(b.dataset.quitar)}</b>. Queda registrado quién lo sacó.</p>`,
        pie: '<button class="btn btn-ghost" data-no>Cancelar</button><button class="btn btn-orange" data-si>Sacar de la lista</button>' },
      (caja, cerrar) => { $('[data-no]', caja).onclick = () => cerrar(false); $('[data-si]', caja).onclick = () => cerrar(true); });
      if (!ok) return;
      try { await api('DELETE', `/api/telefonia/prohibidos/${encodeURIComponent(b.dataset.quitar)}`); toast('Sacado de la lista.', 'ok'); }
      catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
      telefonia();
    };
  });
  $('#np-agregar').onclick = async () => {
    try {
      await api('POST', '/api/telefonia/prohibidos', { numero: $('#np-numero').value, motivo: $('#np-motivo').value });
      toast('Agregado a la lista.', 'ok');
      telefonia();
    } catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
  };
}

const NOMBRE_PARAMETRO = /** @type {Record<string, string>} */ ({ max_llamadas_simultaneas: 'Llamadas simultáneas', umbral_huerfanas_min: 'Umbral de huérfanas (min)',
  alerta_red_ventana_min: 'Ventana del aviso (minutos)', alerta_red_minimo_llamadas: 'Mínimo de llamadas en la ventana',
  alerta_red_umbral_pct: 'Umbral de fallas de red (%)' });

/**
 * C108 (R108.5): los tres parámetros del aviso de caída del tronco. Los rangos los controla la base (0053); el
 * historial es el de la tarjeta de llamadas simultáneas. @param {any} pg lo que devuelve GET /api/parametros-globales
 */
function htmlAvisoRed(pg) {
  const p = (/** @type {string} */ k) => pg.parametros.find((/** @type {any} */ x) => x.clave === k) || {};
  const rige = 'Guardado. Rige desde la próxima evaluación del aviso (cada 30 s), sin reiniciar nada.';
  const campo = (/** @type {string} */ clave, /** @type {string} */ id, /** @type {string} */ max) => `<div class="form-group" style="margin:0">
      <label for="${id}">${esc(NOMBRE_PARAMETRO[clave])}</label>
      <div class="row" style="gap:8px"><input type="number" id="${id}" min="1"${max ? ` max="${max}"` : ''} step="1" value="${esc(p(clave).valor)}" style="max-width:120px" />
      <button class="btn btn-outline" data-parametro="${clave}" data-campo="${id}" data-rige="${esc(rige)}">Guardar</button></div></div>`;
  return `<div class="card mb" id="card-aviso-red"><div class="card-header"><b>Aviso de caída del tronco</b><div class="small muted">Si en la ventana hay al menos el mínimo de llamadas originadas, de todos los estudios, y más del umbral terminó por una causa de red del operador (34, 38, 41 o 42), aparece un aviso en Observabilidad y un cartel en la Sala. Se va solo cuando el porcentaje baja del umbral; con menos llamadas que el mínimo no aparece ni se va.</div></div>
    <div class="card-body"><div class="row" style="gap:16px;align-items:flex-end;flex-wrap:wrap">
      ${campo('alerta_red_ventana_min', 'aviso-ventana', '120')}
      ${campo('alerta_red_minimo_llamadas', 'aviso-minimo', '')}
      ${campo('alerta_red_umbral_pct', 'aviso-umbral', '99')}</div>
      <p class="small muted mt">El aviso no pausa el discador: lo decide la supervisión. La ventana va de 1 a 120 minutos y el umbral de 1 a 99 %.</p></div></div>`;
}

/**
 * C90 (R90.2): el tope global de llamadas simultáneas, con lo que está en uso y el historial. La sección
 * Telefonía es solo del administrador. @param {any} pg lo que devuelve GET /api/parametros-globales
 */
function htmlTopeLlamadas(pg) {
  const p = (/** @type {string} */ k) => pg.parametros.find((/** @type {any} */ x) => x.clave === k) || {};
  const tope = p('max_llamadas_simultaneas');
  const umbral = p('umbral_huerfanas_min');
  const u = pg.uso || {};
  const hist = pg.historial.length
    ? pg.historial.map((/** @type {any} */ h) => `<tr><td class="td-muted nowrap">${fechaHora(h.en)}</td><td>${esc(h.autor_nombre)}</td><td class="small">${esc(NOMBRE_PARAMETRO[h.clave] || h.clave)}: ${h.antes == null ? 'alta' : esc(h.antes)} → ${esc(h.despues)}</td></tr>`).join('')
    : '<tr><td colspan="3" class="empty-state">Sin cambios.</td></tr>';
  return `<div class="card mb" id="card-tope"><div class="card-header"><b>Llamadas simultáneas</b><div class="small muted">La cantidad de canales que da el tronco contratado (Antel: 30). Ninguna llamada nueva sale, ni del discador ni a mano, mientras haya esa cantidad en curso en todos los estudios juntos. Bajarlo no corta las llamadas que están en curso: solo frena las nuevas hasta que bajen. Rige al instante, sin reiniciar nada.</div></div>
    <div class="card-body"><div class="row" style="gap:8px;align-items:flex-end;flex-wrap:wrap">
      <div class="form-group" style="margin:0"><label for="tope-llamadas">Tope</label><input type="number" id="tope-llamadas" min="1" step="1" value="${esc(tope.valor)}" style="max-width:120px" /></div>
      <button class="btn btn-orange" data-parametro="max_llamadas_simultaneas" data-campo="tope-llamadas">Guardar</button>
      <span class="small muted">En curso ahora: <b>${esc(u.en_curso)} / ${esc(u.tope)}</b>${tope.modificado_por_nombre ? ` · último cambio: ${esc(tope.modificado_por_nombre)}, ${fechaHora(tope.modificado_en)}` : ''}</span></div>
    <details class="mt"><summary class="small">Avanzado: llamadas huérfanas</summary>
      <p class="small muted mt">Una llamada que empezó hace más de estos minutos y nunca terminó (por ejemplo, porque ari se cayó en medio) deja de contar para el tope: si no, el contador subiría y no bajaría nunca. Observabilidad las muestra aparte. Mínimo 10: más corto arriesga descontar llamadas vivas.</p>
      <div class="row" style="gap:8px;align-items:flex-end"><div class="form-group" style="margin:0"><label for="umbral-huerfanas">Minutos</label><input type="number" id="umbral-huerfanas" min="10" step="1" value="${esc(umbral.valor)}" style="max-width:120px" /></div>
      <button class="btn btn-outline" data-parametro="umbral_huerfanas_min" data-campo="umbral-huerfanas">Guardar</button></div></details>
    <details class="mt"><summary class="small">Historial</summary><div class="table-wrap mt"><table><thead><tr><th>Cuándo</th><th>Quién</th><th>Qué</th></tr></thead><tbody>${hist}</tbody></table></div></details></div></div>`;
}

/** Una línea del historial de telefonía, en palabras. @param {any} h */
function queTelefonia(h) {
  const sujeto = h.tabla === 'tipo_numero' ? `tipo «${esc((h.despues || h.antes).nombre)}»` : `número <span class="mono">${esc(h.clave)}</span> en la lista de los que nunca se discan`;
  if (h.accion !== 'cambio') return `${ACCION_TEL[h.accion]} del ${sujeto}${h.tabla === 'numero_prohibido' ? ` (${esc((h.despues || h.antes).motivo)})` : ''}`;
  const campos = Object.keys(h.despues).filter((k) => !['modificado_en', 'modificado_por'].includes(k) && JSON.stringify(h.despues[k]) !== JSON.stringify(h.antes[k]));
  return `Cambio del ${sujeto}: ${campos.map((k) => `${esc(k)} «${esc(h.antes[k])}» → «${esc(h.despues[k])}»`).join(', ')}`;
}

/** Alta o edición de un tipo de número. @param {any} t */
async function editarTipo(t) {
  const v = (/** @type {string} */ k, /** @type {any} */ x = '') => esc(t ? t[k] : x);
  const cuerpo = `<div class="form-row"><div class="form-group"><label>Nombre</label><input type="text" id="t-nombre" value="${v('nombre')}" /></div>
      <div class="form-group"><label>Clave</label><input type="text" id="t-clave" class="mono" value="${v('clave')}" ${t ? 'disabled' : ''} /></div></div>
    <div class="form-row"><div class="form-group"><label>Patrón</label><input type="text" id="t-patron" class="mono" value="${v('patron', '^[0-9]{8}$')}" />
      <div class="field-hint">Sobre el número normalizado: ^ … $ con dígitos, clases como [24] o [0-8] y repeticiones {n} o {n,m}. No puede solaparse con otro tipo.</div></div>
      <div class="form-group"><label>Ejemplo</label><input type="text" id="t-ejemplo" class="mono" value="${v('ejemplo')}" /><div class="field-hint">Como lo escribiría quien carga la guía; tiene que cumplir el patrón.</div></div></div>
    <div class="form-group"><label>Plantilla de discado</label><input type="text" id="t-plantilla" class="mono" value="${v('plantilla', 'PJSIP/{numero}@trunk')}" />
      <div class="field-hint">Lo que recibe Asterisk. {numero} una sola vez; fijos y celulares usan PJSIP/+598{numero}@trunk.</div></div>
    <label class="check-inline"><input type="checkbox" id="t-carga" ${t?.carga_en_guia ? 'checked' : ''} /> Se puede cargar en la guía</label>
    <label class="check-inline"><input type="checkbox" id="t-pacer" ${t?.pacer ? 'checked' : ''} /> Lo puede discar el discador automático (power y predictivo)</label>
    <label class="check-inline"><input type="checkbox" id="t-internacional" ${t?.internacional ? 'checked' : ''} /> Es internacional (al habilitarlo en un estudio se advierte el costo)</label>
    <label class="check-inline"><input type="checkbox" id="t-predeterminado" ${(t ? t.predeterminado : true) ? 'checked' : ''} /> Lo disca todo estudio nuevo</label>
    <div class="field-hint">C64: cada estudio elige en sus parámetros qué tipos disca. Cambiar esto no toca los estudios que ya existen.</div>`;
  const pie = `${t ? '<button class="btn btn-ghost" data-borrar>Borrar</button>' : ''}<button class="btn btn-orange" data-ok>${t ? 'Guardar' : 'Crear'}</button>`;
  const r = await modal({ titulo: t ? `Tipo «${t.nombre}»` : 'Nuevo tipo de número', ancho: 720, cuerpo, pie }, (caja, cerrar) => {
    $('[data-borrar]', caja)?.addEventListener('click', () => cerrar({ borrar: true }));
    $('[data-ok]', caja).onclick = () => cerrar({ nombre: $('#t-nombre', caja).value, clave: $('#t-clave', caja).value, patron: $('#t-patron', caja).value,
      ejemplo: $('#t-ejemplo', caja).value, plantilla: $('#t-plantilla', caja).value, carga_en_guia: $('#t-carga', caja).checked, pacer: $('#t-pacer', caja).checked,
      internacional: $('#t-internacional', caja).checked, predeterminado: $('#t-predeterminado', caja).checked });
    // Un internacional nuevo arranca sin ser predeterminado: marcarlo saca la marca de «todo estudio nuevo».
    $('#t-internacional', caja).onchange = () => { if ($('#t-internacional', caja).checked && !t) $('#t-predeterminado', caja).checked = false; };
  });
  if (!r) return;
  try {
    if (r.borrar) await api('DELETE', `/api/telefonia/tipos/${encodeURIComponent(t.clave)}`);
    else if (t) { const { clave: _c, ...datos } = r; await api('PATCH', `/api/telefonia/tipos/${encodeURIComponent(t.clave)}`, datos); }
    else await api('POST', '/api/telefonia/tipos', r);
    toast(r.borrar ? 'Tipo borrado.' : 'Tipo guardado.', 'ok');
  } catch (err) { toast(/** @type {any} */ (err).message, 'err'); }
  telefonia();
}

/** R17.6: una llamada de prueba desde el PBX, con la plantilla del tipo o con otra antes de guardarla. @param {any} t */
async function probarDiscado(t) {
  const cuerpo = `<p class="small">El PBX llama al número con la plantilla y muestra cómo terminó. No es una llamada de un caso ni un intento. Si atienden, se corta enseguida.</p>
    <div class="form-row"><div class="form-group"><label>Número</label><input type="text" id="pr-numero" class="mono" value="${esc(t.ejemplo)}" /></div>
      <div class="form-group"><label>Plantilla</label><input type="text" id="pr-plantilla" class="mono" value="${esc(t.plantilla)}" /></div></div>
    <div id="pr-res" class="mt"></div>`;
  await modal({ titulo: `Probar el discado de «${t.nombre}»`, ancho: 640, cuerpo, pie: '<button class="btn btn-orange" data-ok>Llamar</button>' }, (caja) => {
    $('[data-ok]', caja).onclick = async () => {
      const res = $('#pr-res', caja);
      $('[data-ok]', caja).disabled = true;
      try {
        const plantilla = $('#pr-plantilla', caja).value.trim();
        const p = await api('POST', '/api/telefonia/probar', { numero: $('#pr-numero', caja).value, ...(plantilla !== t.plantilla ? { plantilla } : {}) });
        res.innerHTML = `<div class="alert alert-info">Llamando a <span class="mono">${esc(p.cadena)}</span>…</div>`;
        for (let i = 0; i < 45; i++) {
          await new Promise((ok) => setTimeout(ok, 1000));
          const r = await api('GET', `/api/telefonia/probar/${p.prueba}`);
          if (!r.terminada) continue;
          res.innerHTML = r.comando === 'error'
            ? `<div class="alert alert-error">Asterisk no originó la llamada: ${esc(r.detalle)}</div>`
            : `<div class="alert ${r.atendio ? 'alert-success' : 'alert-error'}"><b>${r.atendio ? 'Atendieron' : 'No atendieron'}.</b>
                Causa ${esc(r.causa)}${r.causa_texto ? ` (${esc(r.causa_texto)})` : ''} hacia <span class="mono">${esc(r.cadena)}</span>.</div>`;
          break;
        }
      } catch (err) { res.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (err).message)}</div>`; }
      $('[data-ok]', caja).disabled = false;
    };
  });
}

// ───────────────────────────── cuotas ─────────────────────────────

async function cuotas() {
  const [lista, ops] = await Promise.all([api('GET', `/api/estudios/${S.estudio.id}/cuotas`), operandosCuota()]);
  /** @param {any} q */
  const lectura = (q) => { const m = desdeArbol(q.condicion); return m ? leer(m, ops, { html: true }) : `<span class="mono small">${esc(JSON.stringify(q.condicion))}</span>`; };
  const f = crearFiltro({ id: 'admin-cuotas', placeholder: 'Buscar cuota', buscarEn: (q) => [q.nombre],
    desplegables: [{ clave: 'momento', etiqueta: 'Se controla', valor: (q) => q.momento, opciones: [['pool', 'antes de discar'], ['entrevista', 'en la entrevista']] }],
    alCambiar: () => filas() });
  $('#main').innerHTML = encabezado('Cuotas', nombreEstudio(), 'Avance calculado sobre completas, incluidas las de origen fuera de marco (cuentan para cuota, no para la tasa de respuesta).') +
    `<div class="card"><div class="card-header">${f.barra()}</div><div class="card-body tight"><div class="table-wrap"><table id="tabla-cuotas"><thead><tr><th>Cuota</th><th>Condición</th><th>Se controla</th><th>Avance</th><th>Fuera de marco</th><th></th></tr></thead>
    <tbody id="t-cuotas"></tbody></table></div></div></div>`;
  function filas() {
    const vis = f.aplicar(lista);
    $('#t-cuotas').innerHTML = !lista.length ? '<tr><td colspan="6" class="empty-state">Sin cuotas.</td></tr>' : !vis.length ? f.vacio(6) : vis.map((/** @type {any} */ q) => {
      const pct = q.objetivo ? Math.min(100, (q.logradas / q.objetivo) * 100) : 0;
      return `<tr><td class="td-strong">${esc(q.nombre)}${q.activa ? '' : ' <span class="badge badge-user">inactiva</span>'}</td><td class="small">${lectura(q)}</td>
        <td class="small">${q.momento === 'pool' ? 'antes de discar' : 'en la entrevista'}</td>
        <td style="min-width:180px">${q.logradas} / ${q.objetivo ?? '—'}<div class="medidor ${pct >= 100 ? 'alto' : ''}"><div style="width:${pct}%"></div></div></td>
        <td>${q.logradas_fuera_marco}</td><td style="white-space:nowrap">${ADMIN ? `<button class="btn btn-outline btn-sm" data-editar="${q.cuota_id}">Editar</button>
          <button class="btn btn-outline btn-sm btn-del" data-borrar="${q.cuota_id}">Borrar</button>` : ''}</td></tr>`;
    }).join('');
    $$('[data-borrar]').forEach((b) => { b.onclick = async () => {
      // C100, R100.2: borrar una cuota de entrevista puede reabrir casos: primero el aviso.
      if (!(await confirmarRecalculo(`/api/estudios/${S.estudio.id}/cuotas/consecuencias`, { cuota_id: Number(b.dataset.borrar), borrar: true }))) return;
      try { await api('DELETE', `/api/cuotas/${b.dataset.borrar}`); } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
      cuotas();
    }; });
    $$('[data-editar]').forEach((b) => { b.onclick = () => editarCuota(lista.find((/** @type {any} */ q) => String(q.cuota_id) === b.dataset.editar), ops); });
  }
  filas();
  if (!ADMIN) return;
  $('#ph-acciones').innerHTML = '<button class="btn btn-orange" id="nueva">Nueva cuota</button>';
  $('#nueva').onclick = () => editarCuota(null, ops);
}

/** Lo que una cuota puede usar: las preguntas del cuestionario del estudio, el catálogo y las reservadas. */
async function operandosCuota() {
  const [catalogo, versiones] = await Promise.all([
    api('GET', '/api/propiedades?activas=1').catch(() => []),
    api('GET', `/api/estudios/${S.estudio.id}/cuestionarios`).catch(() => []),
  ]);
  const v = versiones.find((/** @type {any} */ x) => x.publicado_en) ?? versiones[0];
  const def = v ? (await api('GET', `/api/cuestionarios/${v.id}`).catch(() => null))?.definicion : null;
  // C43, C49: una cuota no usa ranking, suma, tabla ni grilla múltiple (la base también lo rechaza).
  return operandos(def, catalogo, { cuota: true });
}

/** Alta o edición de una cuota: nombre, objetivo y la condición armada, con su vista previa (P1). @param {any} q @param {any[]} ops */
async function editarCuota(q, ops) {
  /** @type {any} */ let arm = null;
  /** @type {any} */ let reloj = null;
  const d = await modal({ titulo: q ? `Cuota «${q.nombre}»` : 'Nueva cuota', ancho: 820, cuerpo: `<div class="form-group"><label>Nombre</label><input type="text" id="q-nom" value="${esc(q?.nombre ?? '')}" /></div>
      <div class="form-row"><div class="form-group"><label>Objetivo absoluto</label><input type="number" id="q-obj" value="${esc(q?.objetivo_absoluto ?? '')}" /></div>
      <div class="form-group"><label>o % del objetivo del estudio</label><input type="number" id="q-pct" value="${esc(q?.porcentaje ?? '')}" /></div></div>
      ${q ? `<label class="check-inline mb"><input type="checkbox" id="q-activa" ${q.activa ? 'checked' : ''} /> Activa</label>` : ''}
      <div class="form-group"><label>Qué casos caen en la cuota</label><div id="q-arm"></div></div>
      <div id="q-previa" class="small"></div>`,
  pie: `<button class="btn btn-orange" data-ok>${q ? 'Guardar' : 'Crear'}</button>` }, (caja, cerrar) => {
    const datos = () => ({ nombre: $('#q-nom', caja).value.trim(), objetivo: $('#q-obj', caja).value ? Number($('#q-obj', caja).value) : null,
      porcentaje: $('#q-pct', caja).value ? Number($('#q-pct', caja).value) : null, ...(q ? { activa: $('#q-activa', caja).checked } : {}) });
    const previa = async () => {
      const r = arm.valor();
      const caj = $('#q-previa', caja);
      if (!r.ok || !r.expr) { caj.innerHTML = ''; return; }
      try {
        const v = await api('POST', `/api/estudios/${S.estudio.id}/cuotas/vista-previa`, { ...datos(), condicion: r.expr });
        caj.innerHTML = v.momento === 'pool'
          ? `<div class="alert ${v.aviso ? 'alert-warn' : 'alert-info'}" id="q-previa-n"><div><b>${v.casos}</b> de ${v.muestra} casos de la muestra cargada caen en esta cuota.${v.aviso ? `<br>${esc(v.aviso)}` : ''}</div></div>`
          : '<div class="muted">La vista previa cuenta casos de la muestra en las cuotas por propiedades de guía; esta se controla durante la entrevista.</div>';
      } catch (e) { caj.innerHTML = `<div class="alert alert-error">${esc(/** @type {any} */ (e).message)}</div>`; }
    };
    const programar = () => { clearTimeout(reloj); reloj = setTimeout(previa, 350); };
    arm = montarArmador($('#q-arm', caja), { expr: q?.condicion, operandos: ops, cuota: true, alCambiar: programar, vacio: 'Agregá al menos una condición.' });
    $('#q-obj', caja).oninput = programar;
    $('#q-pct', caja).oninput = programar;
    $('[data-ok]', caja).onclick = () => {
      const r = arm.valor();
      if (!r.ok) { toast(`La condición está incompleta: ${r.error}`, 'err'); return; }
      if (!r.expr) { toast('Agregá al menos una condición.', 'err'); return; }
      cerrar({ ...datos(), condicion: r.expr });
    };
  });
  clearTimeout(reloj);
  if (!d) return;
  // C100, R100.2: una cuota de entrevista recalcula; antes de guardar, lo que va a pasar.
  if (!(await confirmarRecalculo(`/api/estudios/${S.estudio.id}/cuotas/consecuencias`, { ...d, cuota_id: q?.cuota_id ?? null }))) return;
  try {
    if (q) await api('PATCH', `/api/cuotas/${q.cuota_id}`, d);
    else await api('POST', `/api/estudios/${S.estudio.id}/cuotas`, d);
    cuotas();
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

// ───────────────────────────── reportes ─────────────────────────────

/**
 * C60, R60.4: un estudio cuyos números cambiaron después del cierre lo dice arriba de la ficha técnica
 * hasta que alguien lo da por revisado (P-C60b: investigación), y queda quién.
 * @param {any} m
 */
function marcaCorrecciones(m) {
  if (!m) return '';
  if (m.pendiente) {
    return `<div class="alert alert-warn row between" id="marca-correcciones"><span>${esc(textoMarca(m.tras_cierre, fechaHora(m.ultima_tras_cierre)))}</span>
      <button class="btn btn-outline btn-sm" id="marca-revisada">Dar por revisado</button></div>`;
  }
  return m.revisadas_en ? `<div class="small muted mb">Correcciones posteriores al cierre revisadas por ${esc(m.revisadas_por_nombre || m.revisadas_por)} el ${fechaHora(m.revisadas_en)}.</div>` : '';
}

async function revisarCorrecciones() {
  const ok = await modal({ titulo: 'Dar por revisado', cuerpo: '<p>La marca se quita y queda registrado que la revisaste vos, ahora. Si después se corrige otro intento, el estudio vuelve a quedar marcado.</p>',
    pie: '<button class="btn btn-ghost" data-no>Volver</button><button class="btn btn-orange" data-si>Dar por revisado</button>' },
  (caja, fin) => { $('[data-no]', caja).onclick = () => fin(false); $('[data-si]', caja).onclick = () => fin(true); });
  if (!ok) return;
  try { await api('POST', `/api/estudios/${S.estudio.id}/correcciones/revisadas`); toast('Marcado como revisado.', 'ok'); reportes(); }
  catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

async function reportes() {
  const corte = S.corte || 'parcial';
  $('#main').innerHTML = encabezado('Reportes', nombreEstudio(), 'Cada número sale del log de eventos con las fórmulas v1 escritas y su denominador al lado.') + '<div id="rep"><div class="spinner"></div></div>';
  $('#ph-acciones').innerHTML = `<div class="seg">${['parcial', 'cierre'].map((c) => `<label><input type="radio" name="corte" value="${c}" ${c === corte ? 'checked' : ''}/><span>${c === 'parcial' ? 'Parcial' : 'De cierre'}</span></label>`).join('')}</div>`;
  $$('[name=corte]').forEach((r) => { r.onchange = () => { S.corte = r.value; reportes(); }; });
  let ficha;
  try { ficha = await api('GET', `/api/estudios/${S.estudio.id}/reportes/ficha?corte=${corte}`); }
  catch (e) { $('#rep').innerHTML = `<div class="alert alert-warn">${esc(/** @type {any} */ (e).message)}</div>`; return; }
  const [prod, fuera] = await Promise.all([
    api('GET', `/api/estudios/${S.estudio.id}/reportes/productividad?desde=${new Date(Date.now() - 30 * 864e5).toISOString()}`),
    api('GET', `/api/estudios/${S.estudio.id}/reportes/fuera-de-marco`)]);
  const t = ficha.tasas;
  const g = ficha.conteos_por_grupo;
  const fProd = crearFiltro({ id: 'admin-productividad', placeholder: 'Buscar encuestador', buscarEn: (p) => [p.nombre], alCambiar: () => filasProd() });
  const filasProd = () => {
    const vis = fProd.aplicar(prod);
    $('#t-prod').innerHTML = !prod.length ? '<tr><td colspan="9" class="empty-state">Sin actividad en el período.</td></tr>' : !vis.length ? fProd.vacio(9)
      : vis.map((/** @type {any} */ p) => `<tr><td class="td-strong">${esc(p.nombre)}</td><td>${p.horas_sesion}</td><td>${p.intentos}</td><td>${p.contactos}</td><td>${p.completas}</td>
        <td class="td-strong">${p.completas_por_hora ?? '—'}</td><td>${esc(p.cooperacion.texto)}</td><td>${p.ocupacion != null ? (p.ocupacion * 100).toFixed(1) + '%' : '—'}</td><td>${p.fuera_marco_creados}</td></tr>`).join('');
  };
  $('#rep').innerHTML = `${ficha.aviso_corte ? `<div class="alert alert-info">${esc(ficha.aviso_corte)}</div>` : ''}
    ${ficha.advertencia_comparabilidad ? `<div class="alert alert-warn">${esc(ficha.advertencia_comparabilidad)}</div>` : ''}
    ${marcaCorrecciones(ficha.correcciones)}
    <div class="stat-grid">
      ${[['respuesta', 's-ok'], ['cooperacion', 's-free'], ['contacto', 's-total'], ['rechazo', 's-bad']].map(([k, c]) =>
        `<div class="stat ${c}"><div class="stat-num" style="font-size:1.35rem">${esc(t[k].texto)}</div><div class="stat-label">${esc(t[k].nombre)}</div></div>`).join('')}
      <div class="stat s-warn"><div class="stat-num" style="font-size:1.35rem">${esc(ficha.proporcion_fuera_de_marco.texto)}</div><div class="stat-label">Completas fuera de marco</div></div>
    </div>
    <div class="grid-2">
      <div class="card"><div class="card-header"><span class="card-header-title">Ficha técnica</span></div><div class="card-body small"><dl class="ficha" style="display:grid;grid-template-columns:max-content 1fr;gap:.4rem .9rem">
        <dt>Variante</dt><dd>${esc(ficha.variante)}</dd><dt>Marco</dt><dd>${ficha.tamano_marco} casos · ${ficha.casos_trabajados} trabajados</dd>
        <dt>Completas entregadas</dt><dd>${ficha.completas_entregadas} (${ficha.completas_fuera_de_marco} fuera de marco)</dd>
        <dt>Diccionario</dt><dd>v${ficha.version_diccionario}</dd><dt>Fórmulas</dt><dd>v${ficha.version_formulas}</dd><dt>Corte</dt><dd>${esc(ficha.corte)} · ${fechaHora(ficha.hasta)}</dd>
        ${ficha.abandono ? `<dt>Abandono real</dt><dd>${esc(ficha.abandono.abandono_real.texto)}</dd>` : ''}
        ${ficha.correcciones?.correcciones ? `<dt>Correcciones</dt><dd>${ficha.correcciones.correcciones} intento${ficha.correcciones.correcciones === 1 ? '' : 's'} corregido${ficha.correcciones.correcciones === 1 ? '' : 's'} (C60)</dd>` : ''}</dl></div></div>
      <div class="card"><div class="card-header"><span class="card-header-title">Casos del marco por grupo</span></div><div class="card-body tight"><table><tbody>
        ${[['C', 'Entrevistas completas'], ['I', 'Interrumpidas no promovidas'], ['R', 'Rechazos'], ['NC', 'Elegibles sin contacto o sin cierre'], ['AB', 'Abandonadas por el sistema'],
          ['NE', 'No elegibles'], ['UD', 'Elegibilidad desconocida'], ['EP', 'En proceso (fuera de las tasas)'], ['SC', 'Estado extendido sin clasificar']]
          .map(([k, n]) => `<tr><td><span class="kbd">${k}</span> ${n}</td><td class="right td-strong">${g[k] ?? 0}</td></tr>`).join('')}</tbody></table></div></div>
    </div>
    <div class="card mt"><div class="card-header"><span class="card-header-title">Productividad · últimos 30 días</span></div><div class="card-header">${fProd.barra()}</div><div class="card-body tight"><div class="table-wrap"><table>
      <thead><tr><th>Encuestador</th><th>Horas de sesión</th><th>Intentos</th><th>Contactos</th><th>Completas</th><th>Completas/hora</th><th>Cooperación</th><th>Ocupación</th><th>Derivados creados</th></tr></thead>
      <tbody id="t-prod"></tbody></table></div>
      <div class="card-body small muted">Los encuestadores se evalúan con cooperación y completas por hora juntas, nunca con la tasa de respuesta (documento de fórmulas).</div></div>
    <div class="card mt"><div class="card-header"><span class="card-header-title">Fuera de marco</span></div><div class="card-body tight"><table><tbody>
      ${fuera.por_origen.map((/** @type {any} */ o) => `<tr><td>${esc(o.origen)}</td><td>${o.casos} casos</td><td>${o.completas} completas</td></tr>`).join('')}
      ${fuera.alertas_por_estrato.filter((/** @type {any} */ a) => a.en_alerta).map((/** @type {any} */ a) => `<tr><td colspan="3"><span class="badge badge-err">Alerta</span> estrato ${esc(a.estrato || '—')}: ${(a.proporcion * 100).toFixed(1)}% de completas derivadas (umbral ${(a.umbral * 100).toFixed(0)}%)</td></tr>`).join('')}
    </tbody></table></div></div>`;
  filasProd();
  $('#marca-revisada')?.addEventListener('click', revisarCorrecciones);
}

// ───────────────────────────── exportar ─────────────────────────────

async function exportar() {
  $('#main').innerHTML = encabezado('Exportar', nombreEstudio(), 'Respuestas con el origen del caso en cada registro y la marca «ponderable» (los fuera de marco quedan fuera del análisis ponderado).') +
    `<div class="card"><div class="card-body"><label class="check-inline mb"><input type="checkbox" id="x-todas" /> Incluir casos no completos</label>
      <label class="check-inline mb"><input type="checkbox" id="x-mayusculas" /> ${esc(TEXTO_MAYUSCULAS)}</label>
      <p class="ficha-note">${esc(NOTA_MAYUSCULAS)}</p>
      <label class="check-inline mb"><input type="checkbox" id="x-intervenciones" /> ${esc(TEXTO_INTERVENCIONES)}</label>
      <p class="ficha-note">${esc(NOTA_INTERVENCIONES)}</p><div class="big-actions">
      ${[['sav', 'SPSS (.sav)', '📊'], ['xlsx', 'Excel', '📗'], ['csv', 'CSV', '📄']].map(([f, t, i]) => `<button class="big-btn big-btn-out" data-fmt="${f}"><span class="bi">${i}</span>${t}</button>`).join('')}</div>
      <p class="ficha-note">Las variables de respuesta múltiple salen como una variable 0/1 por opción; las grillas, una variable por fila.</p>
      <div class="alert alert-warn mt" id="aviso-notas">${esc(AVISO_NOTAS)}</div></div></div>
    <div class="card mt" id="fuera-recorrido"><div class="card-header"><span class="card-header-title">Respuestas fuera del recorrido</span></div>
      <div class="card-body"><p class="ficha-note">${esc(TEXTO_TARJETA)}</p>
      <div class="row"><button class="btn btn-outline" id="fr-revisar">Revisar casos</button></div>
      <div id="fr-resultado"></div></div></div>`;
  $('#fr-revisar').onclick = () => revisarFueraDeRecorrido();
  $$('[data-fmt]').forEach((b) => {
    b.onclick = async () => {
      // C92: la casilla de mayúsculas va en la ruta (&mayusculas=1), elegida en cada exportación. C96: con la de
      // intervenciones (&intervenciones=1) baja un .zip con los dos archivos.
      const { ruta, nombre } = rutaExportar(S.estudio.id, S.estudio.codigo, {
        formato: b.dataset.fmt, todas: $('#x-todas').checked, mayusculas: $('#x-mayusculas').checked,
        intervenciones: $('#x-intervenciones').checked });
      try { await descargar(ruta, nombre); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  });
}

// C101, R101.5: el informe de los casos ya tomados, a pedido (no al abrir la vista). Si no entra en el tiempo de una
// petición, se pide en segundo plano y se espera acá; limpiar es solo de la administración y sin `conservar`.
async function revisarFueraDeRecorrido() {
  const caja = $('#fr-resultado');
  const boton = $('#fr-revisar');
  boton.disabled = true;
  caja.innerHTML = '<p class="small muted mt">Revisando los casos…</p>';
  try {
    const d = await api('GET', rutaInforme(S.estudio.id, S.estudio.codigo).ruta);
    if (d.segundo_plano) { await esperarInformeEnSegundoPlano(caja); return; }
    pintarFueraDeRecorrido(caja, d);
  } catch (e) {
    caja.innerHTML = `<div class="alert alert-error mt">${esc(/** @type {any} */ (e).message)}</div>`;
  } finally { boton.disabled = false; }
}

/** @param {HTMLElement} caja @param {any} d el informe */
function pintarFueraDeRecorrido(caja, d) {
  const nc = d.no_completos;
  const ci = d.completas_inconsistentes;
  const vars = (/** @type {any[]} */ l) => l.map((v) => `<code>${esc(v.variable)}</code> = ${esc(textoValor(v.valor))}`).join('<br>');
  caja.innerHTML = `<p class="small muted mt">${d.revisados} ${d.revisados === 1 ? 'caso revisado' : 'casos revisados'} (los que cambiaron alguna respuesta o tienen respuestas de otra versión).</p>
    ${d.conservar ? '<div class="alert alert-warn mt">El cuestionario conserva las respuestas fuera del recorrido (marcadas en la exportación): se informan pero no se limpian.</div>' : ''}
    ${d.sin_revisar.length ? `<div class="alert alert-warn mt">${d.sin_revisar.map((/** @type {any} */ x) => `Caso ${esc(x.identificador || `#${x.caso_id}`)} sin revisar: ${esc(x.error)}`).join('<br>')}</div>` : ''}
    <h4 class="mt">No completos (${nc.length})</h4>
    ${!nc.length ? '<p class="small muted">Ninguno con respuestas fuera del recorrido.</p>' : `<div class="table-wrap"><table><thead><tr><th>Caso</th><th>Disposición</th><th>Respuestas fuera del recorrido</th><th></th></tr></thead><tbody>
      ${nc.map((/** @type {any} */ f) => `<tr><td class="td-strong">${esc(f.identificador || `#${f.caso_id}`)}</td><td>${f.disposicion === null ? '—' : `${f.disposicion} ${esc(f.etiqueta || '')}`}</td>
        <td>${vars(f.variables)}</td><td class="small muted">${f.nota ? esc(f.nota) : ''}</td></tr>`).join('')}</tbody></table></div>`}
    <h4 class="mt">Completas inconsistentes (${ci.length}) <span class="small muted">solo se señalan</span></h4>
    ${!ci.length ? '<p class="small muted">Ninguna.</p>' : `<div class="table-wrap"><table><thead><tr><th>Caso</th><th>Pantalla de más</th><th>Respuesta salteada que la habilitó</th></tr></thead><tbody>
      ${ci.map((/** @type {any} */ f) => `<tr><td class="td-strong">${esc(f.identificador || `#${f.caso_id}`)}</td><td><code>${esc(f.pantalla)}</code></td><td>${vars(f.habilitada_por)}</td></tr>`).join('')}</tbody></table></div>`}
    <div class="row mt"><button class="btn btn-outline" id="fr-excel">📗 Excel</button>
      ${puedeLimpiar(ADMIN, d) ? `<button class="btn btn-danger" id="fr-limpiar">${esc(textoBotonLimpiar(d.totales))}</button>` : ''}</div>`;
  $('#fr-excel', caja).onclick = async () => {
    const { ruta, nombre } = rutaInforme(S.estudio.id, S.estudio.codigo, 'xlsx');
    try {
      // El Excel rehace el informe: si esta vez no entra en el tiempo, la API contesta 202 y se pide en segundo plano.
      const r = await api('GET', ruta);
      if (pasoASegundoPlano(r)) { await esperarInformeEnSegundoPlano(caja); return; }
      guardarArchivo(r, nombre);
    } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  };
  const limpiar = $('#fr-limpiar', caja);
  if (limpiar) limpiar.onclick = () => limpiarFueraDeRecorrido(d);
}

/** @param {any} d el informe que se confirma */
async function limpiarFueraDeRecorrido(d) {
  const ok = await modal({ titulo: 'Limpiar respuestas fuera del recorrido', cuerpo: `<p>${esc(textoConfirmacion(d.totales))}</p>`,
    pie: `<button class="btn btn-ghost" data-no>Cancelar</button><button class="btn btn-danger" data-si>${esc(textoBotonLimpiar(d.totales))}</button>` },
  (caja, fin) => { $('[data-no]', caja).onclick = () => fin(false); $('[data-si]', caja).onclick = () => fin(true); });
  if (!ok) return;
  try {
    const r = await api('POST', `/api/estudios/${S.estudio.id}/fuera-de-recorrido/limpiar`, cuerpoLimpiar(d));
    toast(`Limpieza hecha: ${r.casos} ${r.casos === 1 ? 'caso' : 'casos'}, ${r.variables} ${r.variables === 1 ? 'respuesta' : 'respuestas'}.`, 'ok');
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  await revisarFueraDeRecorrido();
}

/** @param {HTMLElement} caja */
async function esperarInformeEnSegundoPlano(caja) {
  const pedido = await api('POST', `/api/estudios/${S.estudio.id}/fuera-de-recorrido/pedido`);
  caja.innerHTML = `<div class="alert alert-info mt" id="fr-espera">${esc(TEXTO_SEGUNDO_PLANO)}</div>`;
  const mirar = async () => {
    if (!document.body.contains(caja)) return;
    try {
      const st = estadoPedido(await api('GET', '/api/supervision/descargas'), pedido.id);
      if (st.fallo) { caja.innerHTML = `<div class="alert alert-error mt">No se armó el informe: ${esc(st.fallo)}</div>`; return; }
      if (st.listo) {
        toast('El informe de respuestas fuera del recorrido está listo.', 'ok');
        caja.innerHTML = '<div class="alert alert-success mt">El informe está listo. <button class="btn btn-orange btn-sm" id="fr-bajar">📗 Descargar Excel</button></div>';
        $('#fr-bajar', caja).onclick = () => bajarPedido(pedido.id);
        return;
      }
    } catch { /* se vuelve a mirar */ }
    S.refresco = setTimeout(mirar, 10000);
  };
  S.refresco = setTimeout(mirar, 5000);
}

/** El enlace firmado del pedido listo (cada uno queda registrado, R20.5). @param {number} id */
async function bajarPedido(id) {
  try {
    const r = await api('GET', `/api/supervision/descargas/${id}/enlace?parte=1`);
    const a = document.createElement('a');
    a.href = r.url; a.download = r.nombre; a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

// ───────────────────────────── usuarios ─────────────────────────────

async function usuarios() {
  // C104, R104.1: la condición de liquidación vigente hoy de cada uno que encuesta.
  const [lista, condiciones] = await Promise.all([api('GET', '/api/usuarios'), api('GET', '/api/liquidacion/condiciones')]);
  const condicion = new Map(condiciones.map((/** @type {any} */ c) => [c.usuario_uid, c]));
  const f = crearFiltro({ id: 'admin-usuarios', placeholder: 'Buscar por nombre o correo', buscarEn: (u) => [u.nombre, u.email],
    desplegables: [{ clave: 'rol', etiqueta: 'Rol', valor: (u) => u.roles,
      opciones: [['encuestador', 'encuestador'], ['supervisor', 'supervisor'], ['administrador', 'administrador'], ['investigador', 'investigador']] },
    // C19: por defecto, solo los activos.
    { clave: 'activo', etiqueta: 'Estado', valor: (u) => (u.activo ? 'activo' : 'inactivo'),
      opciones: [['activo', 'activos'], ['inactivo', 'inactivos']], inicial: 'activo' }],
    alCambiar: () => filas() });
  $('#main').innerHTML = encabezado('Usuarios', '', 'Firebase Auth autentica; los roles viven en INVOKE 2. Alta de encuestador: usuario, URL, auricular y prueba de audio automatizada.') +
    `<div class="card"><div class="card-header">${f.barra()}</div><div class="card-body tight"><div class="table-wrap"><table><thead><tr><th>Nombre</th><th>Correo</th><th>Roles</th><th>Estado</th><th>Liquidación</th><th></th></tr></thead>
    <tbody id="t-usuarios"></tbody></table></div></div></div>`;
  function filas() {
    const vis = f.aplicar(lista);
    $('#t-usuarios').innerHTML = !vis.length ? f.vacio(6) : vis.map((/** @type {any} */ u) => `<tr><td class="td-strong">${esc(u.nombre)}</td><td class="td-muted">${esc(u.email)}</td>
      <td>${u.roles.map((/** @type {string} */ r) => `<span class="badge ${r === 'administrador' ? 'badge-admin' : 'badge-user'}">${esc(r)}</span>`).join(' ')}</td>
      <td><span class="badge ${u.activo ? 'badge-on' : 'badge-off'}">${u.activo ? 'activo' : 'inactivo'}</span>${u.opus_habilitado ? ' <span class="badge badge-warn">Opus</span>' : ''}</td>
      <td>${htmlCondicionUsuario(condicion.get(u.uid))}</td>
      <td><button class="btn btn-outline btn-sm" data-u="${esc(u.uid)}">Editar</button>${condicion.has(u.uid) ? ` <button class="btn btn-ghost btn-sm" data-liq="${esc(u.uid)}">Liquidación</button>` : ''}</td></tr>`).join('');
    $$('[data-u]').forEach((b) => { b.onclick = () => editarUsuario(lista.find((/** @type {any} */ u) => u.uid === b.dataset.u)); });
    $$('[data-liq]').forEach((b) => { b.onclick = () => condicionLiquidacion(lista.find((/** @type {any} */ u) => u.uid === b.dataset.liq)); });
  }
  filas();
  $('#ph-acciones').innerHTML = '<button class="btn btn-orange" id="nuevo">Nuevo usuario</button>';
  $('#nuevo').onclick = () => editarUsuario(null);
}

/** @param {any} u */
async function editarUsuario(u) {
  const roles = ['encuestador', 'supervisor', 'administrador', 'investigador'];
  // El mínimo vive en la API (usuarios.CLAVE_MINIMA): acá solo se lee (C7).
  const { clave_minima: minima } = u ? { clave_minima: 0 } : await api('GET', '/api/usuarios/requisitos');
  const d = await modal({ titulo: u ? 'Editar usuario' : 'Nuevo usuario', cuerpo: `<div class="form-group"><label>Nombre</label><input type="text" id="u-nom" value="${esc(u?.nombre ?? '')}" /></div>
      <div class="form-group"><label>Correo</label><input type="email" id="u-mail" value="${esc(u?.email ?? '')}" /></div>
      ${u ? '' : `<div class="form-group"><label>Clave inicial</label><input type="text" id="u-clave" minlength="${minima}" autocomplete="new-password" /><div class="field-hint" id="u-clave-ayuda">Al menos ${minima} caracteres. Si el correo ya existe en Firebase, se usa esa cuenta y la clave se ignora.</div></div>`}
      <div class="form-group"><label>Roles</label><div class="seg">${roles.map((r) => `<label><input type="checkbox" value="${r}" ${u?.roles.includes(r) ? 'checked' : ''} /><span>${r}</span></label>`).join('')}</div></div>
      <label class="check-inline"><input type="checkbox" id="u-activo" ${u?.activo === false ? '' : 'checked'} /> Activo</label><br>
      <label class="check-inline mt"><input type="checkbox" id="u-opus" ${u?.opus_habilitado ? 'checked' : ''} /> Habilitar Opus en su puesto</label>
      <div class="field-hint">Por defecto el puesto habla G.711 y Asterisk solo puentea. Opus es para conexiones domésticas que lo justifiquen: cada puesto con Opus obliga a transcodificar. Toma efecto en el próximo inicio de turno.</div>`,
  pie: '<button class="btn btn-orange" data-ok>Guardar</button>' }, (caja, cerrar) => {
    $('[data-ok]', caja).onclick = () => {
      const clave = $('#u-clave', caja)?.value ?? '';
      if (clave && clave.length < minima) {
        const ayuda = $('#u-clave-ayuda', caja);
        ayuda.textContent = `La clave inicial tiene que tener al menos ${minima} caracteres (tiene ${clave.length}).`;
        ayuda.classList.add('field-error');
        $('#u-clave', caja).focus();
        return;
      }
      cerrar({ uid: u?.uid, nombre: $('#u-nom', caja).value.trim(), email: $('#u-mail', caja).value.trim(),
      clave_inicial: $('#u-clave', caja)?.value || undefined, activo: $('#u-activo', caja).checked,
      opus_habilitado: $('#u-opus', caja).checked,
      roles: $$('.seg input', caja).filter((x) => x.checked).map((x) => x.value) });
    };
  });
  if (!d) return;
  if (u?.activo && !d.activo && !(await confirmarDesactivar(u))) return;
  try { await api('POST', '/api/usuarios', d); toast(u?.activo && !d.activo ? 'Usuario desactivado.' : 'Usuario guardado.', 'ok'); usuarios(); }
  catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
}

/** C19, R19.4: antes de desactivar, qué se va a cerrar. @param {any} u @returns {Promise<boolean>} */
async function confirmarDesactivar(u) {
  const c = await api('GET', `/api/usuarios/${encodeURIComponent(u.uid)}/consecuencias`);
  return modal({ titulo: `Desactivar a ${u.nombre}`, cuerpo: `<p id="desactivar-texto">${esc(c.texto)}</p>
    <p class="small muted">No va a poder entrar. Sigue asignado a sus estudios (si se lo reactiva, vuelve a ellos), y reportes, tablero y grabaciones lo siguen mostrando. Las agendas liberadas no vuelven al reactivarlo.</p>`,
  pie: '<button class="btn btn-ghost" data-no>Cancelar</button><button class="btn btn-orange btn-del" data-si>Desactivar</button>' },
  (caja, cerrar) => { $('[data-no]', caja).onclick = () => cerrar(false); $('[data-si]', caja).onclick = () => cerrar(true); }).then(Boolean);
}

// ───────────────────────────── C104: liquidación, la configuración con vigencia ─────────────────────────────

/**
 * La columna «Liquidación» de Usuarios: la condición vigente hoy, o el aviso. Sin participante (investigación o
 * administración que no encuesta), nada: no se liquida.
 * @param {any} c
 */
function htmlCondicionUsuario(c) {
  if (!c) return '<span class="td-muted">—</span>';
  return c.configurada ? esc(textoCondicion(c))
    : `<span class="badge badge-warn" title="Se liquida como variable, sin sobreprecios">${esc(SIN_VIGENTE.encuestador)}</span>`;
}

/** R104.1: el modal «Condición de liquidación» de un usuario que encuesta. @param {any} u */
async function condicionLiquidacion(u) {
  await modal({ titulo: 'Condición de liquidación', ancho: 820, cuerpo: `<p class="small muted">${esc(u.nombre)} · ${esc(u.email)}</p><div id="liq-usuario"></div>` },
    (caja) => {
      montarLiquidacion($('#liq-usuario', caja), 'encuestador', `/api/usuarios/${encodeURIComponent(u.uid)}/liquidacion`).catch((err) => {
        $('#liq-usuario', caja).innerHTML = `<div class="alert alert-error">${esc(err.message)}</div>`;
      });
    });
  usuarios();
}

/** R104.1: el jornal mínimo, el calificado y las horas mínimas de semana y de fin de semana, con vigencia. */
async function parametrosSistema() {
  $('#main').innerHTML = encabezado('Parámetros', 'del sistema', 'Liquidación de los encuestadores: lo que vale para todos los estudios. Cada cambio rige desde la fecha que se elige; los días anteriores no cambian.') +
    '<div class="card"><div class="card-header"><span class="card-header-title">Jornal y horas mínimas</span></div><div class="card-body" id="liq-sistema"></div></div>';
  await montarLiquidacion($('#liq-sistema'), 'sistema', '/api/liquidacion/parametros');
}

/**
 * La vigente, el historial (desde, valor, quién) y el formulario de una vigencia nueva de un ámbito. La base decide si
 * la fecha vale (hoy o después; antes de la primera, la carga inicial; nunca en un mes cerrado) y valida los valores.
 * @param {HTMLElement} caja @param {'estudio'|'encuestador'|'sistema'} ambito @param {string} ruta
 */
async function montarLiquidacion(caja, ambito, ruta) {
  /** @param {any} h */
  const pintarLiq = (h) => {
    caja.innerHTML = `${htmlVigente(ambito, h)}<div class="grid-2"><div>${htmlFormulario(ambito, h)}</div>
      <div><div class="small muted mb">Historial</div>${htmlHistorial(ambito, h, fechaHora)}</div></div>`;
    $('#liq-desde', caja).onchange = () => { $('#liq-desde-ayuda', caja).textContent = ayudaDesde($('#liq-desde', caja).value, h); };
    $('#liq-guardar', caja).onclick = async () => {
      const valor = (/** @type {string} */ id) => $(`#${id}`, caja)?.value ?? '';
      const r = leerFormulario(ambito, { desde: valor('liq-desde'), valor: valor('liq-valor'), calificado: $('#liq-calificado', caja)?.checked,
        condicion: valor('liq-condicion'), antiguedad: valor('liq-antiguedad'), idiomas: valor('liq-idiomas'), jornal: valor('liq-jornal'),
        jornal_calificado: valor('liq-jornal-calificado'), semana: valor('liq-semana'), finde: valor('liq-finde') });
      const error = $('#liq-error', caja);
      if ('error' in r) { error.textContent = r.error; return; }
      error.textContent = '';
      const aviso = ambito === 'sistema' ? avisoJornales(r.cuerpo) : '';
      const ok = await modal({ titulo: 'Agregar vigencia', cuerpo: `<p>${esc(textoConfirmar(r.cuerpo.desde, h.hoy))}</p>${aviso ? `<div class="alert alert-warn">${esc(aviso)}</div>` : ''}`,
        pie: '<button class="btn btn-ghost" data-no>Cancelar</button><button class="btn btn-orange" data-ok>Agregar</button>' },
      (k, cerrar) => { $('[data-no]', k).onclick = () => cerrar(false); $('[data-ok]', k).onclick = () => cerrar(true); });
      if (!ok) return;
      try { pintarLiq(await api('POST', ruta, r.cuerpo)); toast('Vigencia agregada.', 'ok'); }
      catch (err) { $('#liq-error', caja).textContent = /** @type {any} */ (err).message; }
    };
  };
  pintarLiq(await api('GET', ruta));
}

// ───────────────────────────── observabilidad (C57) ─────────────────────────────

/** R57.4: se refresca sola cada 30 s mientras está a la vista (otra vista o la pestaña oculta la frenan). */
// ───────────────────────────── C80: disposiciones ─────────────────────────────

/** C80: el diccionario de disposiciones. La administración clona, edita y publica; investigación mira (R80.7). */
async function disposiciones() {
  await montarDiccionario($('#main'), { puedeEditar: ADMIN });
}

// ───────────────────────────── C77: motivos de lista negra ─────────────────────────────

/**
 * R77.10: el catálogo de motivos con que el encuestador reporta un número. Se dan de alta y de baja;
 * no se renombran (los reportes guardan el nombre). Dar de baja uno no toca los reportes hechos.
 */
async function motivosListaNegra() {
  const lista = await api('GET', '/api/lista-negra/motivos?todos=1');
  $('#main').innerHTML = encabezado('Motivos', 'de lista negra', 'Lo que el encuestador elige al reportar un número desde el puesto. La supervisión ve la cola agrupada por motivo.') +
    `<div class="card"><div class="card-body tight"><div class="table-wrap"><table><thead><tr><th>Motivo</th><th>Reportes</th><th>Alta</th><th>Estado</th><th></th></tr></thead>
    <tbody>${!lista.length ? '<tr><td colspan="5" class="td-muted">Todavía no hay motivos.</td></tr>' : lista.map((/** @type {any} */ m) => `<tr>
      <td class="td-strong">${esc(m.nombre)}</td><td>${m.reportes}</td><td class="td-muted">${esc(m.creado_por)} · ${fechaHora(m.creado_en)}</td>
      <td>${m.activo ? '<span class="badge badge-on">se ofrece</span>' : `<span class="badge badge-off">de baja</span> <span class="small muted">${esc(m.baja_por || '')} · ${fechaHora(m.baja_en)}</span>`}</td>
      <td>${m.activo ? `<button class="btn btn-outline btn-sm" data-baja-motivo="${m.id}">Dar de baja</button>` : ''}</td></tr>`).join('')}</tbody></table></div></div></div>`;
  $('#ph-acciones').innerHTML = '<button class="btn btn-orange" id="nuevo-motivo">Nuevo motivo</button>';
  $('#nuevo-motivo').onclick = async () => {
    const nombre = await modal({ titulo: 'Nuevo motivo', cuerpo: `<div class="form-group"><label>Nombre</label><input class="finput" id="m-nombre" maxlength="80" />
        <div class="field-hint">Corto y claro: es lo que lee el encuestador. Después no se renombra; se da de baja y se carga otro.</div></div>`,
      pie: '<button class="btn btn-orange" data-ok>Agregar</button>' }, (k, cerrar) => { $('[data-ok]', k).onclick = () => cerrar($('#m-nombre', k).value.trim()); });
    if (!nombre) return;
    try { await api('POST', '/api/lista-negra/motivos', { nombre }); toast('Motivo agregado.', 'ok'); motivosListaNegra(); }
    catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  };
  $$('[data-baja-motivo]').forEach((b) => {
    b.onclick = async () => {
      const m = lista.find((/** @type {any} */ x) => String(x.id) === b.dataset.bajaMotivo);
      const ok = await modal({ titulo: `Dar de baja «${m.nombre}»`, cuerpo: '<p>Deja de ofrecerse en el puesto. Los reportes ya hechos con este motivo no cambian y siguen en la cola de la supervisión.</p>',
        pie: '<button class="btn btn-orange" data-ok>Dar de baja</button>' }, (k, cerrar) => { $('[data-ok]', k).onclick = () => cerrar(true); });
      if (!ok) return;
      try { await api('DELETE', `/api/lista-negra/motivos/${m.id}`); toast('Motivo dado de baja.', 'ok'); motivosListaNegra(); }
      catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  });
}

// ───────────────────────────── C107: tipos de pausa ─────────────────────────────

/**
 * R107.1: lo que el encuestador elige al tocar «Pausa» o «Pausa al terminar», si cuenta como horas trabajadas para el
 * jornal (C104), los minutos máximos (pasarlos solo marca la card de la sala) y el orden en la lista del puesto. Los
 * del sistema se ven y no se editan. No hay borrar: un tipo usado no se borra, se desactiva.
 */
async function tiposPausa() {
  const lista = await api('GET', '/api/tipos-pausa');
  $('#main').innerHTML = encabezado('Tipos', 'de pausa', 'Lo que el encuestador elige al pausar. Si un tipo no cuenta como horas trabajadas, su tiempo se resta del logueado para el mínimo de horas del jornal.') +
    `<div class="card"><div class="card-body tight"><div class="table-wrap"><table id="t-tipos-pausa"><thead><tr><th>Nombre</th><th title="Cuenta como horas trabajadas">Cuenta</th>
      <th title="Minutos máximos">Máximo</th><th>Orden</th><th>Estado</th><th>Último cambio</th><th></th></tr></thead>
    <tbody>${lista.map((/** @type {any} */ t) => `<tr data-tipo-pausa="${t.id}">
      <td class="td-strong">${esc(t.nombre)}</td><td>${textoCuenta(t.cuenta_trabajadas)}</td><td>${esc(textoMaximo(t.minutos_maximos))}</td>
      <td>${t.sistema ? '—' : t.orden}</td>
      <td><span class="badge ${t.sistema ? 'badge-user' : t.activo ? 'badge-on' : 'badge-off'}">${textoEstadoTipo(t)}</span></td>
      <td class="td-muted small">${esc(t.historial[0].quien || 'de arranque')} · ${fechaHora(t.historial[0].cuando)}</td>
      <td style="white-space:nowrap">${t.editable ? `<button class="btn btn-outline btn-sm" data-editar-pausa="${t.id}">Editar</button>
        <button class="btn btn-outline btn-sm" data-activar-pausa="${t.id}">${t.activo ? 'Desactivar' : 'Reactivar'}</button>` : ''}
        <button class="btn btn-outline btn-sm" data-historial-pausa="${t.id}">Historial</button></td></tr>`).join('')}</tbody></table></div></div></div>
    <p class="small muted mt">Los tipos del sistema son las pausas automáticas: Inactividad (C99) y No atendió (el discador). Se ven acá pero no se editan ni se ofrecen al encuestador. Cambiar si un tipo cuenta no cambia las pausas ya hechas.</p>`;
  $('#ph-acciones').innerHTML = '<button class="btn btn-orange" id="nuevo-tipo-pausa">Nuevo tipo</button>';
  /** @param {string} id */
  const tipo = (id) => lista.find((/** @type {any} */ x) => String(x.id) === id);
  /** @param {any} [t] */
  const guardar = async (t) => {
    const cuerpo = await modal({ titulo: t ? `Editar «${t.nombre}»` : 'Nuevo tipo de pausa', ancho: 480,
      cuerpo: `<div class="form-group"><label>Nombre</label><input class="finput" id="tp-nombre" maxlength="40" value="${esc(t?.nombre || '')}" />
        <div class="field-hint">Lo que ve el encuestador.</div></div>
        <label class="check-inline"><input type="checkbox" id="tp-cuenta" ${t?.cuenta_trabajadas ? 'checked' : ''} /> Cuenta como horas trabajadas</label>
        <div class="form-row mt"><div class="form-group"><label>Minutos máximos</label><input class="finput" id="tp-minutos" inputmode="numeric" placeholder="sin máximo" value="${t?.minutos_maximos ?? ''}" />
          <div class="field-hint">Opcional. Pasarlos marca la card en la sala; no corta la pausa.</div></div>
        <div class="form-group"><label>Orden</label><input class="finput" id="tp-orden" inputmode="numeric" placeholder="al final" value="${t?.orden ?? ''}" />
          <div class="field-hint">El orden en la lista del puesto.</div></div></div>
        <label class="check-inline"><input type="checkbox" id="tp-activo" ${!t || t.activo ? 'checked' : ''} /> Activo (se ofrece en el puesto)</label>
        <div class="alert alert-error small hidden mt" id="tp-error"></div>`,
      pie: `<button class="btn btn-orange" data-ok>${t ? 'Guardar' : 'Crear'}</button>` }, (k, cerrar) => {
      $('[data-ok]', k).onclick = () => {
        const r = cuerpoTipo({ nombre: $('#tp-nombre', k).value, cuenta: $('#tp-cuenta', k).checked, activo: $('#tp-activo', k).checked,
          minutos: $('#tp-minutos', k).value, orden: $('#tp-orden', k).value });
        if (r.error) { const e = $('#tp-error', k); e.textContent = r.error; e.classList.remove('hidden'); return; }
        cerrar(r.cuerpo);
      };
    });
    if (!cuerpo) return;
    try {
      await (t ? api('PUT', `/api/tipos-pausa/${t.id}`, cuerpo) : api('POST', '/api/tipos-pausa', cuerpo));
      toast(t ? 'Tipo de pausa guardado.' : 'Tipo de pausa creado.', 'ok');
      tiposPausa();
    } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  };
  $('#nuevo-tipo-pausa').onclick = () => guardar();
  $$('[data-editar-pausa]').forEach((b) => { b.onclick = () => guardar(tipo(b.dataset.editarPausa)); });
  $$('[data-activar-pausa]').forEach((b) => {
    b.onclick = async () => {
      const t = tipo(b.dataset.activarPausa);
      const ok = await modal({ titulo: `${t.activo ? 'Desactivar' : 'Reactivar'} «${t.nombre}»`,
        cuerpo: t.activo ? '<p>Deja de ofrecerse en el puesto. Las pausas ya hechas con este tipo lo siguen mostrando y siguen contando como antes.</p>'
          : '<p>Vuelve a ofrecerse en el puesto.</p>',
        pie: `<button class="btn btn-orange" data-ok>${t.activo ? 'Desactivar' : 'Reactivar'}</button>` }, (k, cerrar) => { $('[data-ok]', k).onclick = () => cerrar(true); });
      if (!ok) return;
      try {
        await api('PUT', `/api/tipos-pausa/${t.id}`, { nombre: t.nombre, cuenta_trabajadas: t.cuenta_trabajadas, minutos_maximos: t.minutos_maximos,
          orden: t.orden, activo: !t.activo });
        toast(t.activo ? 'Tipo de pausa desactivado.' : 'Tipo de pausa reactivado.', 'ok');
        tiposPausa();
      } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    };
  });
  $$('[data-historial-pausa]').forEach((b) => {
    b.onclick = () => {
      const t = tipo(b.dataset.historialPausa);
      modal({ titulo: `Historial de «${t.nombre}»`, ancho: 620, cuerpo: `<div class="historial-pausa">${t.historial.map((/** @type {any} */ h) =>
        `<p class="mb"><span class="small muted">${fechaHora(h.cuando)}</span><br>${esc(textoHistorial(h))}</p>`).join('')}</div>` });
    };
  });
}

// ───────────────────────────── C81: plantilla del documento ─────────────────────────────

/** R81.2: el logo, la tipografía, el color y el pie del documento del cuestionario, sin desplegar. */
async function plantillaDocumento() {
  const p = await api('GET', '/api/plantilla-documento');
  $('#main').innerHTML = encabezado('Plantilla', 'del documento', 'El logo, la tipografía y el pie con que sale el documento Word o PDF de un cuestionario (Editor → Documento).') +
    htmlPlantilla(p, ADMIN, fechaHora);
  /** @type {{logo: string|null, nuevo: string|null}} logo: el data URI que se ve; nuevo: el base64 que se manda */
  const L = { logo: p.logo, nuevo: null };
  const form = () => ({ pie: $('#pl-pie').value, tipografia: $('#pl-tipografia').value, color: $('#pl-color').value });
  const previa = () => {
    const sinLogo = $('#pl-sin-logo')?.checked;
    $('#pl-previa').innerHTML = htmlVistaPrevia({ ...form(), logo: sinLogo ? null : L.logo }, $('#pl-previa-borrador').checked);
  };
  ['#pl-pie', '#pl-tipografia', '#pl-color', '#pl-previa-borrador'].forEach((s) => { $(s).oninput = previa; $(s).onchange = previa; });
  if (!ADMIN) return;
  $('#pl-sin-logo').onchange = previa;
  $('#pl-logo').onchange = async () => {
    const f = /** @type {FileList} */ ($('#pl-logo').files)[0];
    if (!f) return;
    const problema = problemaLogo(f);
    if (problema) { toast(problema, 'err'); $('#pl-logo').value = ''; return; }
    L.nuevo = await base64DeArchivo(f);
    L.logo = `data:${f.type};base64,${L.nuevo}`;
    $('#pl-sin-logo').checked = false;
    $('#pl-logo-actual').textContent = `${f.name} (nuevo, se guarda con Guardar)`;
    previa();
  };
  $('#pl-guardar').onclick = async () => {
    const problema = problemaPie(form().pie);
    if (problema) { toast(problema, 'err'); return; }
    try {
      await api('PUT', '/api/plantilla-documento', cuerpoPlantilla(form(), L.nuevo, $('#pl-sin-logo').checked));
      toast('Plantilla guardada: se aplica a la próxima exportación.', 'ok');
      plantillaDocumento();
    } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  };
  const quitar = $('#pl-quitar');
  if (quitar) quitar.onclick = async () => {
    const ok = await modal({ titulo: 'Quitar la plantilla', cuerpo: '<p>Los documentos vuelven a salir con el formato de siempre, sin logo y sin este pie. El logo y el pie quedan guardados: con «Guardar» se vuelven a aplicar.</p>',
      pie: '<button class="btn btn-orange" data-ok>Quitar la plantilla</button>' }, (k, cerrar) => { $('[data-ok]', k).onclick = () => cerrar(true); });
    if (!ok) return;
    try { await api('DELETE', '/api/plantilla-documento'); toast('Plantilla quitada.', 'ok'); plantillaDocumento(); }
    catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
  };
}

async function observabilidad() {
  $('#main').innerHTML = encabezado('Observabilidad', '', 'Si el sistema está sano: servicios, base, telefonía y calidad del audio. Lo que la base sabe; la infraestructura está en Google Cloud.') +
    '<div id="obs"><div class="center-screen"><div class="spinner"></div></div></div>';
  const refrescar = async () => {
    clearTimeout(S.refresco);
    if (S.vista !== 'observabilidad' || !$('#obs')) return;
    if (document.visibilityState === 'visible') {
      try {
        $('#obs').innerHTML = htmlObservabilidad(await api('GET', '/api/observabilidad'));
      } catch (e) {
        $('#obs').innerHTML = `<div class="alert alert-error">No se pudo leer el estado: ${esc(/** @type {Error} */ (e).message)}</div>`;
      }
    }
    S.refresco = setTimeout(refrescar, REFRESCO_MS);
  };
  // C100, P1: Reintentar un recálculo fallido (vuelve a pendiente y retoma desde donde quedó).
  $('#obs').onclick = async (/** @type {any} */ ev) => {
    const b = ev.target.closest('[data-reintentar-recalculo]');
    if (!b) return;
    b.disabled = true;
    try {
      await api('POST', `/api/recalculos/${b.dataset.reintentarRecalculo}/reintentar`);
      toast('Recálculo reintentado: retoma desde donde quedó.', 'ok');
    } catch (e) { toast(/** @type {any} */ (e).message, 'err'); }
    refrescar();
  };
  if (!S.visibilidad) {
    S.visibilidad = true;
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && S.vista === 'observabilidad') refrescar(); });
  }
  await refrescar();
}
