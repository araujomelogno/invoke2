// @ts-check
/**
 * C104 (specs/INVOKE 2 — C104 liquidación de los encuestadores.md): lo que la administración muestra de la
 * configuración de la liquidación, sin DOM, para probarlo con node --test.
 *
 * R104.1: el valor del caso de cada estudio, la condición de cada encuestador y los parámetros del sistema, cada uno
 * con su vigente y su historial (desde, valor, quién), y el formulario de una vigencia nueva. Qué fechas valen, los
 * rangos y quién puede lo decide la base (`invoke.configurar_*`): acá solo se escribe y se lee lo que se ve.
 * Los montos en pesos uruguayos, «$1.200,00», con el menos tipográfico (U+2212) si son negativos.
 */
import { escapar as esc } from './formato.js';

/** El menos de los montos negativos (U+2212), como en el pedido: «−$230,00». */
export const MENOS = '\u2212';

/**
 * Un número que viene de la base (número o texto) a número. null si no lo es.
 * @param {number|string|null|undefined} n
 */
const aNumero = (n) => {
  if (n === null || n === undefined || n === '') return null;
  const x = typeof n === 'number' ? n : Number(String(n).trim().replace(',', '.'));
  return Number.isFinite(x) ? x : null;
};

/** Con separador de miles (es-UY): 1200 → «1.200». @param {number} n entero no negativo */
const miles = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.');

/**
 * En pesos, con dos decimales: 1200 → «$1.200,00», -230 → «−$230,00». Los montos ya vienen redondeados al centavo
 * de la base: acá no se suma nada (los totales los calcula la base).
 * @param {number|string|null|undefined} n
 */
export function pesos(n) {
  const x = aNumero(n);
  if (x === null) return '—';
  const centavos = Math.round(Math.abs(x) * 100);
  const texto = `$${miles(Math.floor(centavos / 100))},${String(centavos % 100).padStart(2, '0')}`;
  return x < 0 && centavos > 0 ? MENOS + texto : texto;
}

/** Un porcentaje sin ceros de más: 10 → «10», 10.5 → «10,5», 10.25 → «10,25». @param {number|string|null|undefined} n */
export function porcentaje(n) {
  const x = aNumero(n);
  if (x === null) return '—';
  return String(Math.round(x * 100) / 100).replace('.', ',');
}

/**
 * Un número escrito con hasta dos decimales (con coma o con punto), entre 0 y `maximo`.
 * @param {string|number|null|undefined} texto @param {number} [maximo]
 */
function dosDecimales(texto, maximo = Infinity) {
  const t = String(texto ?? '').trim().replace(',', '.');
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return false;
  return Number(t) <= maximo;
}

/** R104.1: los porcentajes van de 0 a 100 con hasta dos decimales. @param {string|number|null|undefined} texto */
export const porcentajeValido = (texto) => dosDecimales(texto, 100);

/** El tope de un monto, el mismo de la base y de la API: 12 cifras enteras. */
export const MONTO_MAXIMO = 999999999999.99;

/** R104.1: los montos, en pesos con dos decimales (0 vale: un estudio de prueba). @param {string|number|null|undefined} texto */
export const montoValido = (texto) => dosDecimales(texto, MONTO_MAXIMO);

/** «10,5» → «10.5», para mandarlo a la API como texto (sin pasar por un float). @param {string|number} texto */
export const normalizar = (texto) => String(texto).trim().replace(',', '.');

/** Segundos a horas: 18000 → «5 h», 12600 → «3 h 30 min», 2700 → «45 min». @param {number|null|undefined} s */
export function horas(s) {
  const min = Math.round(Math.max(0, Number(s) || 0) / 60);
  const h = Math.floor(min / 60), m = min % 60;
  if (!h && m) return `${m} min`;
  return m ? `${h} h ${m} min` : `${h} h`;
}

/** Minutos a h:mm, como se cargan: 210 → «3:30», 240 → «4:00». @param {number|null|undefined} min */
export function horasDeMinutos(min) {
  const n = Math.max(0, Math.round(Number(min) || 0));
  return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`;
}

/**
 * h:mm (o solo horas) a minutos: «3:30» → 210, «4» → 240, «24:00» → 1440. null si no es una hora entre 0:00 y 24:00.
 * @param {string|null|undefined} texto
 */
export function minutosDeHoras(texto) {
  const m = /^(\d{1,2})(?::([0-5]\d))?$/.exec(String(texto ?? '').trim());
  if (!m) return null;
  const total = Number(m[1]) * 60 + Number(m[2] || 0);
  return total <= 1440 ? total : null;
}

/** «2026-12-01» → «01/12/2026». @param {string|null|undefined} iso */
export function textoFecha(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso ?? ''));
  return m ? `${m[3]}/${m[2]}/${m[1]}` : '—';
}

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
  'noviembre', 'diciembre'];

/** «2026-11-01» → «noviembre de 2026». @param {string|null|undefined} iso */
export function textoMes(iso) {
  const m = /^(\d{4})-(\d{2})/.exec(String(iso ?? ''));
  return m ? `${MESES[Number(m[2]) - 1]} de ${m[1]}` : '—';
}

/**
 * Una vigencia frente a hoy (los dos AAAA-MM-DD, el hoy que da el servidor en la zona del sistema).
 * @param {string} desde @param {string} hoy
 * @returns {'pasada'|'hoy'|'futura'}
 */
export function estadoVigencia(desde, hoy) {
  return desde < hoy ? 'pasada' : desde === hoy ? 'hoy' : 'futura';
}

/** Lo que dice el formulario bajo la fecha. La base decide al guardar. @param {string} desde @param {any} h el historial */
export function ayudaDesde(desde, h) {
  if (!desde) return 'Elegí desde qué día rige.';
  const e = estadoVigencia(desde, h.hoy);
  if (e === 'hoy') return 'Rige desde hoy. Los días anteriores no cambian.';
  if (e === 'futura') return `Queda programada: rige desde el ${textoFecha(desde)}. Hasta entonces sigue la vigente.`;
  return h.primera
    ? `Una vigencia nueva empieza hoy o después. Antes del ${textoFecha(h.primera)} (la primera) solo vale para cargar lo que nunca tuvo valor.`
    : 'Es la primera: puede empezar antes de hoy, para cubrir el mes que se quiere liquidar, salvo un mes cerrado.';
}

/** Sin vigente, según el ámbito (R104.1 y R104.3). */
export const SIN_VIGENTE = {
  estudio: 'Sin valor cargado',
  encuestador: 'Sin condición cargada',
  sistema: 'Parámetros del sistema sin cargar',
};

/**
 * La condición en una línea: «fijo · 10 % antig. · 5 % idiomas», «variable». Sin ninguna vigente,
 * «Sin condición cargada» (se liquida como variable, sin sobreprecios).
 * @param {any} c `{condicion, pct_antiguedad, pct_idiomas, configurada?}`
 */
export function textoCondicion(c) {
  if (!c || c.configurada === false || !c.condicion) return SIN_VIGENTE.encuestador;
  const partes = [c.condicion];
  if (Number(c.pct_antiguedad)) partes.push(`${porcentaje(c.pct_antiguedad)} % antig.`);
  if (Number(c.pct_idiomas)) partes.push(`${porcentaje(c.pct_idiomas)} % idiomas`);
  return partes.join(' · ');
}

/**
 * Los valores de una vigencia, en palabras.
 * @param {'estudio'|'encuestador'|'sistema'} ambito @param {any} v
 */
export function textoValores(ambito, v) {
  if (ambito === 'estudio') return `${pesos(v.valor_caso)} por caso · ${v.calificado ? 'calificado' : 'no calificado'}`;
  if (ambito === 'encuestador') return textoCondicion(v);
  return `Jornal ${pesos(v.jornal_minimo)} · calificado ${pesos(v.jornal_calificado)} · mínimo ${horas(v.minimo_semana_min * 60)} de lunes a viernes y ${horas(v.minimo_finde_min * 60)} sábado y domingo`;
}

/** El estado de cada fila del historial, como lo da la base. */
export const ESTADOS = {
  vigente: ['vigente', 'badge-on'],
  programada: ['programada', 'badge-warn'],
  anterior: ['anterior', 'badge-off'],
  corregida: ['corregida', 'badge-off'],
};

/**
 * La vigente hoy, o el aviso de que falta.
 * @param {'estudio'|'encuestador'|'sistema'} ambito @param {any} h el historial de la base
 */
export function htmlVigente(ambito, h) {
  if (!h.vigente) {
    const programada = (h.historial || []).find((/** @type {any} */ x) => x.estado === 'programada');
    return `<p class="liq-vigente"><span class="badge badge-warn">${esc(SIN_VIGENTE[ambito])}</span>${
      programada ? ` <span class="small muted">programada desde el ${esc(textoFecha(programada.desde))}</span>` : ''}</p>`;
  }
  return `<p class="liq-vigente"><b>${esc(textoValores(ambito, h.vigente))}</b> <span class="small muted">desde el ${esc(textoFecha(h.vigente.desde))}</span></p>`;
}

/**
 * El historial: Desde, Valor, Estado, Quién y Cargado (lo más nuevo arriba, como lo ordena la base).
 * @param {'estudio'|'encuestador'|'sistema'} ambito @param {any} h @param {(t: string) => string} fechaHora
 */
export function htmlHistorial(ambito, h, fechaHora) {
  const filas = h.historial || [];
  if (!filas.length) return '<p class="small muted">Todavía no se cargó ninguna vigencia.</p>';
  return `<div class="table-wrap"><table class="liq-historial"><thead><tr><th>Desde</th><th>Valor</th><th>Estado</th><th>Quién</th><th>Cargado</th></tr></thead><tbody>${
    filas.map((/** @type {any} */ x) => {
      const [texto, clase] = ESTADOS[/** @type {keyof typeof ESTADOS} */ (x.estado)] || [x.estado, 'badge-off'];
      return `<tr data-vigencia="${x.id}"><td>${esc(textoFecha(x.desde))}</td><td>${esc(textoValores(ambito, x))}</td>
        <td><span class="badge ${clase}">${esc(texto)}</span></td><td>${esc(x.quien)}</td><td class="td-muted">${esc(fechaHora(x.creado_en))}</td></tr>`;
    }).join('')}</tbody></table></div>`;
}

/**
 * El formulario de una vigencia nueva, precargado con la vigente (o vacío) y con el hoy del servidor como desde.
 * @param {'estudio'|'encuestador'|'sistema'} ambito @param {any} h
 */
export function htmlFormulario(ambito, h) {
  const v = h.vigente || {};
  const num = (/** @type {string} */ id, /** @type {string} */ etiqueta, /** @type {any} */ valor, /** @type {string} */ ayuda = '', extra = '') => `<div class="form-group">
    <label for="${id}">${etiqueta}</label><input type="text" inputmode="decimal" id="${id}" value="${esc(valor ?? '')}" ${extra} />
    ${ayuda ? `<div class="field-hint">${ayuda}</div>` : ''}</div>`;
  let campos = '';
  if (ambito === 'estudio') {
    campos = `<div class="form-row">${num('liq-valor', 'Valor del caso completo ($)', v.valor_caso, 'En pesos, con hasta dos decimales.')}
      <div class="form-group"><label>&nbsp;</label><label class="check-inline"><input type="checkbox" id="liq-calificado" ${v.calificado ? 'checked' : ''} /> Estudio calificado</label>
      <div class="field-hint">Un fijo que trabaja en él ese día cobra el jornal mínimo calificado.</div></div></div>`;
  } else if (ambito === 'encuestador') {
    campos = `<div class="form-group"><label for="liq-condicion">Condición</label><select class="fselect" id="liq-condicion">
      ${['fijo', 'variable'].map((c) => `<option value="${c}" ${c === (v.condicion || 'variable') ? 'selected' : ''}>${c}</option>`).join('')}</select>
      <div class="field-hint">El fijo tiene el jornal mínimo de los días en que llega a las horas mínimas; el variable cobra solo por casos.</div></div>
      <div class="form-row">${num('liq-antiguedad', 'Sobreprecio por antigüedad (%)', v.pct_antiguedad ?? 0)}${num('liq-idiomas', 'Sobreprecio por idiomas (%)', v.pct_idiomas ?? 0)}</div>
      <div class="field-hint">De 0 a 100, con hasta dos decimales. Se suman entre sí y se aplican al valor del caso.</div>`;
  } else {
    campos = `<div class="form-row">${num('liq-jornal', 'Jornal mínimo ($)', v.jornal_minimo)}${num('liq-jornal-calificado', 'Jornal mínimo calificado ($)', v.jornal_calificado)}</div>
      <div class="form-row">${num('liq-semana', 'Horas mínimas de lunes a viernes (h:mm)', v.minimo_semana_min == null ? '' : horasDeMinutos(v.minimo_semana_min), '', 'inputmode="numeric" placeholder="4:00"')}
      ${num('liq-finde', 'Horas mínimas sábado y domingo (h:mm)', v.minimo_finde_min == null ? '' : horasDeMinutos(v.minimo_finde_min), '', 'inputmode="numeric" placeholder="3:00"')}</div>
      <div class="field-hint">Los feriados siguen el día en que caen.</div>`;
  }
  return `<div class="liq-form"><div class="form-group"><label for="liq-desde">Rige desde</label><input type="date" id="liq-desde" value="${esc(h.hoy)}" />
    <div class="field-hint" id="liq-desde-ayuda">${esc(ayudaDesde(h.hoy, h))}</div></div>
    ${campos}<div class="field-hint field-error" id="liq-error" role="alert"></div>
    <button class="btn btn-orange btn-sm" id="liq-guardar">Agregar vigencia</button></div>`;
}

/**
 * Lo que se manda a la API desde lo escrito en el formulario, o el primer error, en palabras.
 * @param {'estudio'|'encuestador'|'sistema'} ambito
 * @param {Record<string, any>} f los valores tal cual: desde, valor, calificado, condicion, antiguedad, idiomas,
 *   jornal, jornal_calificado, semana, finde
 * @returns {{cuerpo: Record<string, any>} | {error: string}}
 */
export function leerFormulario(ambito, f) {
  if (!f.desde) return { error: 'Elegí desde qué día rige.' };
  if (ambito === 'estudio') {
    if (!montoValido(f.valor)) return { error: 'El valor del caso va en pesos, de 0 en adelante y con hasta dos decimales.' };
    return { cuerpo: { desde: f.desde, valor_caso: normalizar(f.valor), calificado: !!f.calificado } };
  }
  if (ambito === 'encuestador') {
    if (!['fijo', 'variable'].includes(f.condicion)) return { error: 'La condición es fijo o variable.' };
    if (!porcentajeValido(f.antiguedad) || !porcentajeValido(f.idiomas)) return { error: 'Los porcentajes van de 0 a 100, con hasta dos decimales.' };
    return { cuerpo: { desde: f.desde, condicion: f.condicion, pct_antiguedad: normalizar(f.antiguedad), pct_idiomas: normalizar(f.idiomas) } };
  }
  if (!montoValido(f.jornal) || !montoValido(f.jornal_calificado)) return { error: 'Los jornales van en pesos, de 0 en adelante y con hasta dos decimales.' };
  const semana = minutosDeHoras(f.semana), finde = minutosDeHoras(f.finde);
  if (semana === null || finde === null) return { error: 'Las horas mínimas van como h:mm, de 0:00 a 24:00 (por ejemplo 3:30).' };
  return { cuerpo: { desde: f.desde, jornal_minimo: normalizar(f.jornal), jornal_calificado: normalizar(f.jornal_calificado), minimo_semana_min: semana, minimo_finde_min: finde } };
}

/**
 * Un aviso que no bloquea: el jornal calificado menor que el común (DI-248).
 * @param {Record<string, any>} cuerpo lo que devolvió leerFormulario para el sistema
 */
export function avisoJornales(cuerpo) {
  return Number(cuerpo.jornal_calificado) < Number(cuerpo.jornal_minimo)
    ? 'El jornal calificado es menor que el común: un día en un estudio calificado pagaría menos.' : '';
}

/** La confirmación antes de guardar. @param {string} desde @param {string} hoy */
export function textoConfirmar(desde, hoy) {
  const e = estadoVigencia(desde, hoy);
  const correccion = 'No se borra: mientras esa fecha no haya pasado, se corrige cargando otra con la misma fecha.';
  return e === 'futura'
    ? `Rige desde el ${textoFecha(desde)}. Hasta entonces sigue la vigente; los días anteriores no cambian. ${correccion}`
    : `Rige desde el ${textoFecha(desde)}. Los días anteriores no cambian. ${correccion}`;
}

// ─────────────────────────── R104.3: la pantalla de la sala ───────────────────────────
// Lo que muestra la sección «Liquidación» de la consola de supervisión. Los montos y los totales vienen de la base
// (`invoke.liquidacion_resumen` y `invoke.liquidacion_mes`): acá solo se escriben.

/** R104.3 y R104.5: la leyenda del pedido, tal cual, arriba de la pantalla y en la primera hoja del Excel. */
export const LEYENDA = 'Liquidación de producción: no incluye aportes ni impuestos y no es un recibo de sueldo';

/** «2026-11-01» → «2026-11», como lo pide la ruta. @param {string|null|undefined} iso */
export const mesDeRuta = (iso) => String(iso ?? '').slice(0, 7);

/** La ruta del resumen de un mes (sin mes, el actual en la zona del sistema: lo decide la base). @param {string|null} [mes] */
export const rutaLiquidacion = (mes) => (mes ? `/api/liquidacion?mes=${mesDeRuta(mes)}` : '/api/liquidacion');

/** La ruta del detalle de un encuestador. @param {number} participante @param {string} mes */
export const rutaEncuestador = (participante, mes) => `/api/liquidacion/encuestadores/${participante}?mes=${mesDeRuta(mes)}`;

const DIAS = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];

/** «2026-11-02» → «lun 02/11». @param {string|null|undefined} iso */
export function textoDia(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso ?? ''));
  if (!m) return '—';
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return `${DIAS[d.getUTCDay()]} ${m[3]}/${m[2]}`;
}

/**
 * La condición de una fila en el mes: «fijo», «variable» o «fijo y variable» (cambió en el mes). Sin condición
 * ningún día, «Sin condición cargada»; algunos días sin condición, lo dice al lado. Sin días (solo ajustes de un
 * mes cerrado), «Solo ajustes».
 * @param {any} f una fila del resumen
 */
export function textoCondicionMes(f) {
  if (!f.condicion && !f.sin_condicion) return 'Solo ajustes';   // R104.4: sin días en el mes, solo lo que trae de un mes cerrado
  if (!f.condicion) return SIN_VIGENTE.encuestador;
  return f.sin_condicion ? `${f.condicion} · algunos días sin condición` : f.condicion;
}

/**
 * Las completas de un día por estudio: «3 en A, 1 en B»; un estudio sin valor lo dice. Sin completas, «—».
 * @param {any[]} estudios las líneas por estudio del día
 */
export function textoCompletasPorEstudio(estudios) {
  const con = (estudios || []).filter((e) => Number(e.completas) > 0);
  if (!con.length) return '—';
  return con.map((e) => `${e.completas} en ${e.codigo ?? e.estudio_id}${e.valor_caso === null || e.valor_caso === undefined ? ' (sin valor)' : ''}`).join(', ');
}

/**
 * El jornal que aplicó ese día: «común $1.200,00» o «calificado $1.500,00». Un variable no tiene jornal («—»); un
 * fijo sin parámetros del sistema vigentes, lo dice.
 * @param {any} d el día
 */
export function textoJornal(d) {
  if (d.jornal === null || d.jornal === undefined) return d.condicion === 'fijo' ? 'Parámetros del sistema sin cargar' : '—';
  return `${d.jornal_tipo === 'calificado' ? 'calificado' : 'común'} ${pesos(d.jornal)}`;
}

/** El mínimo de horas que aplicó ese día («4 h», «3 h 30 min»); «—» si no aplica (un variable). @param {any} d */
export const textoMinimo = (d) => (d.minimo_horas_s === null || d.minimo_horas_s === undefined ? '—' : horas(d.minimo_horas_s));

/** La clase de un monto: negativo en rojo (un ajuste o un total que da negativo se muestra así). @param {number|string|null|undefined} n */
export const claseMonto = (n) => ((aNumero(n) ?? 0) < 0 ? 'liq-negativo' : '');

/**
 * El estado del mes, arriba: abierto (se recalcula al abrir, con la hora del cálculo) o cerrado.
 * @param {any} d el resumen @param {(t: string) => string} fechaHora
 */
export function textoEstadoMes(d, fechaHora) {
  if (d.estado === 'cerrado' && d.cierre) {
    return `${textoMes(d.mes)}: cerrado el ${fechaHora(d.cierre.cerrado_en)} por ${d.cierre.nombre}, con ${pesos(d.cierre.total)} para ${
      textoEncuestadores(d.cierre.encuestadores)}. No cambia salvo que la administración lo reabra.`;
  }
  if (d.estado === 'cerrado') return `${textoMes(d.mes)}: cerrado. No cambia salvo que la administración lo reabra.`;
  return `${textoMes(d.mes)}: abierto. Se recalcula cada vez que se abre: cifras al ${fechaHora(d.calculado_en)}.`;
}

/**
 * Los avisos del mes, en palabras: estudios con completas y sin valor (no dejan cerrar el mes), encuestadores sin
 * condición y fijos sin parámetros del sistema.
 * @param {any} av `avisos` del resumen
 * @returns {string[]}
 */
export function avisosLiquidacion(av) {
  const r = [];
  const sv = av?.estudios_sin_valor || [];
  if (sv.length) {
    r.push(`Estudios con completas y sin valor del caso (suman $0 hasta que se cargue el valor y el mes no se puede cerrar): ${
      sv.map((/** @type {any} */ e) => `${e.codigo} (${e.completas} ${e.completas === 1 ? 'completa' : 'completas'})`).join(', ')}`);
  }
  const sc = av?.sin_condicion || [];
  if (sc.length) {
    r.push(`Sin condición cargada (se liquidan como variables, sin sobreprecios): ${sc.map((/** @type {any} */ e) => e.nombre).join(', ')}`);
  }
  const fp = av?.fijos_sin_parametros || [];
  if (fp.length) {
    r.push(`Fijos con días sin parámetros del sistema (esos días no tienen complemento y el mes no se puede cerrar): ${
      fp.map((/** @type {any} */ e) => e.nombre).join(', ')}`);
  }
  return r;
}

// ─────────────────────────── R104.4: el cierre y la reapertura ───────────────────────────
// Qué mes se puede cerrar o reabrir, y por qué no, lo dice la base (`puede_cerrar`, `por_que_no_cerrar`, …): acá solo
// se escriben las confirmaciones y lo que se manda de vuelta, que es lo que se vio (la base no cierra si cambió).

export const RUTA_CERRAR = '/api/liquidacion/cerrar';
export const RUTA_REABRIR = '/api/liquidacion/reabrir';

/** «1 encuestador», «3 encuestadores». @param {number|string|null|undefined} n */
export const textoEncuestadores = (n) => `${Number(n) || 0} ${Number(n) === 1 ? 'encuestador' : 'encuestadores'}`;

/**
 * La confirmación del cierre, con el total del mes y la cantidad de encuestadores (criterio de R104.4).
 * @param {any} d el resumen del mes
 */
export function textoConfirmarCierre(d) {
  return `Vas a cerrar ${textoMes(d.mes)} con un total de ${pesos(d.totales.total)} para ${textoEncuestadores(d.totales.encuestadores)}. `
    + 'Después no cambia: lo que se corrija entra como ajuste en el mes siguiente, con su motivo.';
}

/** Lo que se manda al cerrar: el mes y lo que se confirmó. @param {any} d el resumen */
export const cuerpoCierre = (d) => ({ mes: mesDeRuta(d.mes), total: d.totales.total, encuestadores: d.totales.encuestadores });

/** Reabrir pide un motivo. @param {string|null|undefined} texto */
export const motivoValido = (texto) => String(texto ?? '').trim().length > 0;

/**
 * La confirmación de la reapertura, con el total cerrado que se va a reabrir (criterio de R104.4).
 * @param {any} d el resumen de un mes cerrado @param {(t: string) => string} fechaHora
 */
export function textoConfirmarReapertura(d, fechaHora) {
  const c = d.cierre || {};
  return `Vas a reabrir ${textoMes(d.mes)}, cerrado el ${fechaHora(c.cerrado_en)} por ${c.nombre} con un total de ${pesos(c.total)} para ${
    textoEncuestadores(c.encuestadores)}. Vuelve a calcularse en vivo, como un mes abierto, y los ajustes que generó en el mes `
    + 'siguiente desaparecen. El cierre anterior no se borra: queda en el historial.';
}

/** Lo que se manda al reabrir. @param {any} d el resumen @param {string} motivo */
export const cuerpoReapertura = (d, motivo) => ({ mes: mesDeRuta(d.mes), motivo: String(motivo).trim(), total: d.cierre?.total });

/** Por qué un botón está deshabilitado (los textos de la base). @param {string[]|null|undefined} lista */
export const textoPorQueNo = (lista) => (lista || []).join(' · ');

/**
 * Una línea del historial del mes: cierres y reaperturas, con quién, cuándo, total y motivo.
 * @param {any} h @param {(t: string) => string} fechaHora
 */
export function textoHistorial(h, fechaHora) {
  if (h.tipo === 'cerrado') {
    return `Cerrado el ${fechaHora(h.cuando)} por ${h.quien}: ${pesos(h.total)} para ${textoEncuestadores(h.encuestadores)}${h.vigente ? ' (vigente)' : ''}`;
  }
  return `Reabierto el ${fechaHora(h.cuando)} por ${h.quien} (el cierre era de ${pesos(h.total)}): «${h.motivo}»`;
}

// ─────────────────────────── R104.5: la descarga ───────────────────────────
// El Excel (tres hojas, la leyenda primero) y el CSV del detalle los arma el servidor, que deja el hecho de cada
// descarga y da el nombre del archivo (`nombre` del resumen y de cada cierre del historial): acá solo se pide.

export const RUTA_DESCARGAR = '/api/liquidacion/descargar';

/**
 * El nombre del archivo que dio el servidor en el Content-Disposition (`attachment; filename="x.xlsx"`), o null. Lo
 * arma al descargar, con el estado del mes en ese momento: manda sobre el de la pantalla, que puede haber quedado
 * viejo si el mes se cerró o se reabrió mientras tanto.
 * @param {string|null|undefined} cabecera
 */
export function nombreDeDisposicion(cabecera) {
  const m = /filename="([^"]+)"/.exec(cabecera || '') || /filename=([^;\s]+)/.exec(cabecera || '');
  return m ? m[1] : null;
}

/**
 * Lo que se manda para bajar el mes como está (sin cierre) o un cierre del historial.
 * @param {any} d el resumen @param {'xlsx'|'csv'} formato @param {number|null} [cierre]
 */
export const cuerpoDescarga = (d, formato, cierre) => ({ mes: mesDeRuta(d.mes), formato, ...(cierre ? { cierre } : {}) });

// ─────────────────────────── P1: lo cobrado en la card del puesto ───────────────────────────

/** Cada cuánto se vuelve a pedir lo cobrado de la sala (y al entrar a la Sala). */
export const COBRADO_CADA_MS = 5 * 60 * 1000;

/** Lo cobrado de los puestos de la sala en el mes actual (lo decide la base en la zona del sistema). @param {number[]} [participantes] */
export const rutaTotales = (participantes) =>
  `/api/liquidacion/totales${participantes?.length ? `?participantes=${participantes.join(',')}` : ''}`;

/** Un agente no se liquida: su card no dice nada de lo cobrado. @param {any} p el puesto */
export const seLiquida = (p) => p?.tipo !== 'agente_ia';

/**
 * «cobrado en diciembre $1.200,00»: lo que lleva cobrado en el mes, el total de su fila en la liquidación. Sin fila
 * todavía (ni completas ni horas en el mes), $0,00.
 * @param {string} mes AAAA-MM-DD @param {number|string|null|undefined} total
 */
export function textoCobrado(mes, total) {
  const m = /^\d{4}-(\d{2})/.exec(String(mes ?? ''));
  return `cobrado en ${m ? MESES[Number(m[1]) - 1] : 'el mes'} ${pesos(total ?? 0)}`;
}
