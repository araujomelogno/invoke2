// C104 (specs/INVOKE 2 — C104 liquidación de los encuestadores.md): la parte del navegador que no necesita DOM. Lo
// que es regla vive en la base: tests/test_c104.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  LEYENDA, MENOS, SIN_VIGENTE, avisoJornales, avisosLiquidacion, ayudaDesde, claseMonto, estadoVigencia, horas,
  horasDeMinutos, htmlFormulario, htmlHistorial, htmlVigente, leerFormulario, mesDeRuta, minutosDeHoras, montoValido, pesos,
  porcentaje, porcentajeValido, rutaEncuestador, rutaLiquidacion, textoCompletasPorEstudio, textoCondicion, textoCondicionMes,
  textoConfirmar, textoDia, textoEstadoMes, textoFecha, textoJornal, textoMes, textoMinimo, textoValores,
  RUTA_CERRAR, RUTA_REABRIR, cuerpoCierre, cuerpoReapertura, motivoValido, textoConfirmarCierre, textoConfirmarReapertura,
  textoEncuestadores, textoHistorial, textoPorQueNo,
  COBRADO_CADA_MS, RUTA_DESCARGAR, cuerpoDescarga, nombreDeDisposicion, rutaTotales, seLiquida, textoCobrado,
} from '../../web/js/liquidacion-reglas.js';

const fuente = (/** @type {string} */ f) => readFileSync(new URL(`../../web/${f}`, import.meta.url), 'utf8');
const fh = (/** @type {string} */ t) => `cuando ${t}`;

// ─────────────────────────── R104.1: montos, porcentajes y horas ───────────────────────────

test('R104.1: los montos en pesos con dos decimales, como en el ejemplo de Ana', () => {
  assert.equal(pesos(1200), '$1.200,00');
  assert.equal(pesos('862.50'), '$862,50');
  assert.equal(pesos(337.5), '$337,50');
  assert.equal(pesos(0), '$0,00');
  assert.equal(pesos(4240), '$4.240,00');
  assert.equal(pesos(1234567.8), '$1.234.567,80');
  // R104.4: un ajuste negativo lleva el menos tipográfico (U+2212), no el guion.
  assert.equal(pesos(-230), '\u2212$230,00');
  assert.equal(MENOS.codePointAt(0), 0x2212);
  assert.equal(pesos(null), '—');
});

test('R104.1: los porcentajes van de 0 a 100 con hasta dos decimales', () => {
  for (const ok of ['0', '100', '10', '5', '10.5', '10,25', '99.99']) assert.ok(porcentajeValido(ok), ok);
  for (const mal of ['10.555', '100.01', '-0.01', '101', '', 'diez', '1e2']) assert.ok(!porcentajeValido(mal), mal);
  assert.equal(porcentaje(10), '10');
  assert.equal(porcentaje('10.50'), '10,5');
  assert.equal(porcentaje(10.25), '10,25');
});

test('R104.1: los montos, en pesos con dos decimales (0 vale)', () => {
  for (const ok of ['0', '200', '1200.5', '1200,50', '150', '999999999999.99']) assert.ok(montoValido(ok), ok);
  for (const mal of ['1200.123', '-1', '', 'mil']) assert.ok(!montoValido(mal), mal);
  // El mismo tope que la base y la API: sin él, un monto de 27 cifras llegaba a la API y salía un error interno.
  for (const mal of ['1000000000000', '1'.repeat(27), '1e30', 'Infinity', 'NaN']) assert.ok(!montoValido(mal), mal);
});

test('R104.1: las horas mínimas se cargan en h:mm y se guardan en minutos', () => {
  assert.equal(minutosDeHoras('4:00'), 240);
  assert.equal(minutosDeHoras('3:30'), 210);
  assert.equal(minutosDeHoras('3'), 180);
  assert.equal(minutosDeHoras('24:00'), 1440);
  assert.equal(minutosDeHoras('0:00'), 0);
  for (const mal of ['24:01', '3:60', '3,5', '', 'cuatro', '-1']) assert.equal(minutosDeHoras(mal), null, mal);
  assert.equal(horasDeMinutos(210), '3:30');
  assert.equal(horasDeMinutos(240), '4:00');
  // Las horas del ejemplo de Ana, en segundos.
  assert.equal(horas(5 * 3600), '5 h');
  assert.equal(horas(3.5 * 3600), '3 h 30 min');
  assert.equal(horas(45 * 60), '45 min');
  assert.equal(horas(0), '0 h');
});

test('fechas y meses en palabras', () => {
  assert.equal(textoFecha('2026-12-01'), '01/12/2026');
  assert.equal(textoMes('2026-11-01'), 'noviembre de 2026');
});

// ─────────────────────────── R104.1: vigente e historial ───────────────────────────

const historialEstudio = {
  ambito: 'estudio', hoy: '2026-12-28', primera: '2026-12-01', ultimo_cerrado: null,
  vigente: { id: 1, desde: '2026-12-01', valor_caso: 200, calificado: false },
  historial: [
    { id: 3, desde: '2027-01-01', valor_caso: 210, calificado: true, quien: 'Adm 1', creado_en: 't3', estado: 'programada' },
    { id: 2, desde: '2027-01-01', valor_caso: 205, calificado: true, quien: 'Adm 1', creado_en: 't2', estado: 'corregida' },
    { id: 1, desde: '2026-12-01', valor_caso: 200, calificado: false, quien: 'Adm 1', creado_en: 't1', estado: 'vigente' },
  ],
};

test('R104.1: cada pantalla muestra el valor vigente y el historial (desde, valor, quién)', () => {
  assert.match(htmlVigente('estudio', historialEstudio), /\$200,00 por caso · no calificado/);
  assert.match(htmlVigente('estudio', historialEstudio), /desde el 01\/12\/2026/);
  const h = htmlHistorial('estudio', historialEstudio, fh);
  assert.equal((h.match(/data-vigencia=/g) || []).length, 3);
  for (const t of ['Desde', 'Valor', 'Quién', '01/01/2027', '$210,00 por caso · calificado', 'Adm 1', 'cuando t3', 'programada', 'corregida', 'vigente']) {
    assert.ok(h.includes(t), t);
  }
  assert.equal(htmlHistorial('estudio', { historial: [] }, fh), '<p class="small muted">Todavía no se cargó ninguna vigencia.</p>');
});

test('R104.1: sin vigente, el aviso de cada ámbito', () => {
  const vacio = { hoy: '2026-12-28', vigente: null, historial: [] };
  assert.match(htmlVigente('estudio', vacio), /Sin valor cargado/);
  assert.match(htmlVigente('encuestador', vacio), /Sin condición cargada/);
  assert.match(htmlVigente('sistema', vacio), /Parámetros del sistema sin cargar/);
  const programada = { ...vacio, historial: [{ id: 1, desde: '2027-01-01', estado: 'programada' }] };
  assert.match(htmlVigente('estudio', programada), /programada desde el 01\/01\/2027/);
});

test('R104.1: un encuestador sin configurar se marca «Sin condición cargada»', () => {
  assert.equal(SIN_VIGENTE.encuestador, 'Sin condición cargada');
  assert.equal(textoCondicion({ condicion: 'variable', pct_antiguedad: 0, pct_idiomas: 0, configurada: false }), 'Sin condición cargada');
  assert.equal(textoCondicion(null), 'Sin condición cargada');
  // Ana: fija, con 10 % de antigüedad y 5 % de idiomas.
  assert.equal(textoCondicion({ condicion: 'fijo', pct_antiguedad: 10, pct_idiomas: 5, configurada: true }), 'fijo · 10 % antig. · 5 % idiomas');
  assert.equal(textoCondicion({ condicion: 'variable', pct_antiguedad: 0, pct_idiomas: 0, configurada: true }), 'variable');
  assert.equal(textoCondicion({ condicion: 'variable', pct_antiguedad: '2.50', pct_idiomas: 0 }), 'variable · 2,5 % antig.');
});

test('R104.1: los parámetros del sistema del ejemplo, en palabras', () => {
  assert.equal(textoValores('sistema', { jornal_minimo: 1200, jornal_calificado: 1500, minimo_semana_min: 240, minimo_finde_min: 180 }),
    'Jornal $1.200,00 · calificado $1.500,00 · mínimo 4 h de lunes a viernes y 3 h sábado y domingo');
});

test('R104.1: una vigencia nueva puede empezar hoy o en una fecha futura (el hoy es el del servidor)', () => {
  assert.equal(estadoVigencia('2026-12-28', '2026-12-28'), 'hoy');
  assert.equal(estadoVigencia('2027-01-15', '2026-12-28'), 'futura');
  assert.equal(estadoVigencia('2026-12-01', '2026-12-28'), 'pasada');
  assert.match(ayudaDesde('2026-12-28', historialEstudio), /Rige desde hoy/);
  assert.match(ayudaDesde('2027-01-15', historialEstudio), /programada: rige desde el 15\/01\/2027/);
  assert.match(ayudaDesde('2026-12-10', historialEstudio), /empieza hoy o después/);
  // La carga inicial: sin vigencias, puede empezar el primer día del mes que se quiere liquidar.
  assert.match(ayudaDesde('2026-12-01', { hoy: '2026-12-28', primera: null }), /Es la primera/);
  assert.match(textoConfirmar('2026-12-28', '2026-12-28'), /los días anteriores no cambian/i);
  assert.match(textoConfirmar('2027-01-15', '2026-12-28'), /Hasta entonces sigue la vigente/);
});

test('R104.1: el formulario precarga la vigente y el hoy del servidor', () => {
  const f = htmlFormulario('estudio', historialEstudio);
  assert.match(f, /id="liq-desde" value="2026-12-28"/);
  assert.match(f, /id="liq-valor" value="200"/);
  assert.doesNotMatch(f, /id="liq-calificado" checked/);
  const s = htmlFormulario('sistema', { hoy: '2026-12-28', vigente: { jornal_minimo: 1200, jornal_calificado: 1500, minimo_semana_min: 240, minimo_finde_min: 180 } });
  assert.match(s, /id="liq-semana" value="4:00"/);
  assert.match(s, /id="liq-finde" value="3:00"/);
  const e = htmlFormulario('encuestador', { hoy: '2026-12-28', vigente: null });
  assert.match(e, /<option value="variable" selected>/);
});

test('R104.1: lo que se manda a la API, o el error en palabras', () => {
  assert.deepEqual(leerFormulario('estudio', { desde: '2026-12-28', valor: '200', calificado: true }),
    { cuerpo: { desde: '2026-12-28', valor_caso: '200', calificado: true } });
  assert.deepEqual(leerFormulario('encuestador', { desde: '2026-12-28', condicion: 'fijo', antiguedad: '10', idiomas: '5' }),
    { cuerpo: { desde: '2026-12-28', condicion: 'fijo', pct_antiguedad: '10', pct_idiomas: '5' } });
  const r = leerFormulario('encuestador', { desde: '2026-12-28', condicion: 'fijo', antiguedad: '10.555', idiomas: '5' });
  assert.ok('error' in r && /de 0 a 100, con hasta dos decimales/.test(r.error));
  assert.deepEqual(leerFormulario('sistema', { desde: '2026-12-28', jornal: '1200', jornal_calificado: '1500', semana: '4:00', finde: '3:00' }),
    { cuerpo: { desde: '2026-12-28', jornal_minimo: '1200', jornal_calificado: '1500', minimo_semana_min: 240, minimo_finde_min: 180 } });
  assert.ok('error' in leerFormulario('sistema', { desde: '2026-12-28', jornal: '1200', jornal_calificado: '1500', semana: '25:00', finde: '3:00' }));
  assert.ok('error' in leerFormulario('estudio', { desde: '', valor: '200' }));
  assert.ok('error' in leerFormulario('estudio', { desde: '2026-12-28', valor: '1200.123' }));
  assert.match(avisoJornales({ jornal_minimo: '1500', jornal_calificado: '1200' }), /menor que el común/);
  assert.equal(avisoJornales({ jornal_minimo: '1200', jornal_calificado: '1500' }), '');
});

// ─────────────────────────── R104.6: solo administración configura ───────────────────────────

test('R104.6: la tarjeta del estudio y «Parámetros del sistema» son solo de administración', () => {
  const admin = fuente('js/admin.js');
  assert.match(admin, /\.\.\.\(ADMIN \? \[[^\]]*\{ id: 'parametrosSistema', icono: '💲', texto: 'Parámetros del sistema' \}/s);
  assert.match(admin, /if \(ADMIN\) await montarLiquidacion\(\$\('#liq-estudio'\), 'estudio'/);
  assert.match(admin, /\$\{ADMIN \? `<div class="card mt"><div class="card-header"><span class="card-header-title">Liquidación<\/span>/);
  // Usuarios (solo administración) trae la columna y el modal «Condición de liquidación».
  assert.match(admin, /<th>Liquidación<\/th>/);
  assert.match(admin, /titulo: 'Condición de liquidación'/);
});

// ─────────────────────────── R104.3: la pantalla de la sala ───────────────────────────

test('R104.3: la leyenda literal del pedido, arriba de la pantalla de la sala', () => {
  assert.equal(LEYENDA, 'Liquidación de producción: no incluye aportes ni impuestos y no es un recibo de sueldo');
  const spec = readFileSync(new URL('../../specs/INVOKE 2 — C104 liquidación de los encuestadores.md', import.meta.url), 'utf8');
  assert.ok(spec.includes(`«${LEYENDA}»`));
  const sup = fuente('js/supervision.js');
  assert.match(sup, /id: 'liquidacion', icono: '💲', texto: 'Liquidación'/);
  assert.match(sup, /id="liq-leyenda">\$\{esc\(LEYENDA\)\}/);
  assert.match(sup, /liquidacion: pintarLiquidacion/);
});

test('R104.3: el mes por omisión lo decide la base; con mes, la ruta lleva AAAA-MM', () => {
  assert.equal(rutaLiquidacion(null), '/api/liquidacion');
  assert.equal(rutaLiquidacion('2026-11-01'), '/api/liquidacion?mes=2026-11');
  assert.equal(rutaEncuestador(7, '2026-12-01'), '/api/liquidacion/encuestadores/7?mes=2026-12');
  assert.equal(mesDeRuta('2026-12-01'), '2026-12');
});

test('R104.3: el detalle día por día del ejemplo de Ana (lunes con B calificado)', () => {
  const lunes = {
    dia: '2026-11-02', condicion: 'fijo', completas: 4, por_casos: 862.5, logueado_s: 18000, minimo_horas_s: 14400,
    jornal_tipo: 'calificado', jornal: 1500, complemento: 637.5, total: 1500,
    estudios: [{ codigo: 'A', completas: 3, valor_caso: 200 }, { codigo: 'B', completas: 1, valor_caso: 150 }],
  };
  assert.equal(textoDia(lunes.dia), 'lun 02/11');
  assert.equal(textoDia('2026-11-08'), 'dom 08/11');
  assert.equal(textoCompletasPorEstudio(lunes.estudios), '3 en A, 1 en B');
  assert.equal(pesos(lunes.por_casos), '$862,50');
  assert.equal(horas(lunes.logueado_s), '5 h');
  assert.equal(textoMinimo(lunes), '4 h');
  assert.equal(textoJornal(lunes), 'calificado $1.500,00');
  assert.equal(pesos(lunes.complemento), '$637,50');
  assert.equal(pesos(lunes.total), '$1.500,00');
  // Martes: 3 h 30 min, no llegó a 4 h; jornal común.
  assert.equal(horas(12600), '3 h 30 min');
  assert.equal(textoJornal({ condicion: 'fijo', jornal_tipo: 'comun', jornal: 1200 }), 'común $1.200,00');
  // Sábado sin completas: «—»; un variable no tiene jornal ni mínimo.
  assert.equal(textoCompletasPorEstudio([{ codigo: 'A', completas: 0, valor_caso: 200 }]), '—');
  assert.equal(textoJornal({ condicion: 'variable', jornal: null }), '—');
  assert.equal(textoMinimo({ minimo_horas_s: null }), '—');
  // Un fijo sin parámetros del sistema y un estudio sin valor lo dicen.
  assert.equal(textoJornal({ condicion: 'fijo', jornal: null }), 'Parámetros del sistema sin cargar');
  assert.equal(textoCompletasPorEstudio([{ codigo: 'C', completas: 2, valor_caso: null }]), '2 en C (sin valor)');
});

test('R104.3: la condición del mes y quien no tiene condición cargada', () => {
  assert.equal(textoCondicionMes({ condicion: 'fijo', sin_condicion: false }), 'fijo');
  assert.equal(textoCondicionMes({ condicion: 'fijo y variable', sin_condicion: false }), 'fijo y variable');
  assert.equal(textoCondicionMes({ condicion: null, sin_condicion: true }), 'Sin condición cargada');
  assert.equal(textoCondicionMes({ condicion: 'variable', sin_condicion: true }), 'variable · algunos días sin condición');
  assert.equal(textoCondicionMes({ condicion: null, sin_condicion: false }), 'Solo ajustes');   // R104.4
});

test('R104.3: el estado del mes y los avisos (estudios sin valor, sin condición, fijos sin parámetros)', () => {
  const d = { mes: '2026-12-01', estado: 'abierto', calculado_en: '2026-12-29T14:03:00Z' };
  assert.equal(textoEstadoMes(d, fh), 'diciembre de 2026: abierto. Se recalcula cada vez que se abre: cifras al cuando 2026-12-29T14:03:00Z.');
  assert.match(textoEstadoMes({ ...d, mes: '2026-11-01', estado: 'cerrado' }, fh), /^noviembre de 2026: cerrado\./);
  assert.deepEqual(avisosLiquidacion({ estudios_sin_valor: [], sin_condicion: [], fijos_sin_parametros: [] }), []);
  const av = avisosLiquidacion({
    estudios_sin_valor: [{ codigo: 'A', completas: 1 }, { codigo: 'B', completas: 3 }],
    sin_condicion: [{ nombre: 'Beto' }], fijos_sin_parametros: [{ nombre: 'Ana' }],
  });
  assert.equal(av.length, 3);
  assert.equal(av[0], 'Estudios con completas y sin valor del caso (suman $0 hasta que se cargue el valor y el mes no se puede cerrar): A (1 completa), B (3 completas)');
  // El nombre va al final: «Emilia B.» no deja dos puntos seguidos.
  assert.equal(av[1], 'Sin condición cargada (se liquidan como variables, sin sobreprecios): Beto');
  assert.match(av[2], /^Fijos con días sin parámetros del sistema \(.*\): Ana$/);
});

test('R104.4: un monto negativo se muestra así, en rojo y con el menos tipográfico', () => {
  assert.equal(claseMonto(-230), 'liq-negativo');
  assert.equal(claseMonto('0'), '');
  assert.equal(claseMonto(4240), '');
  assert.equal(pesos(-230), '\u2212$230,00');
});

// ─────────────────────────── R104.4: el cierre y la reapertura ───────────────────────────

const noviembre = {
  mes: '2026-11-01', estado: 'abierto', totales: { total: 1430, encuestadores: 2 },
  cierre: { id: 7, nombre: 'Adm 1', cerrado_en: '2026-12-01T12:00:00Z', total: 1430, encuestadores: 2 },
};

test('R104.4: el cierre pide confirmación con el total del mes y la cantidad de encuestadores', () => {
  assert.equal(textoConfirmarCierre(noviembre),
    'Vas a cerrar noviembre de 2026 con un total de $1.430,00 para 2 encuestadores. Después no cambia: lo que se corrija entra como ajuste en el mes siguiente, con su motivo.');
  assert.match(textoConfirmarCierre({ ...noviembre, totales: { total: -230, encuestadores: 1 } }), /un total de \u2212\$230,00 para 1 encuestador\./);
  // Se manda lo que se vio: la base no cierra si cambió.
  assert.deepEqual(cuerpoCierre(noviembre), { mes: '2026-11', total: 1430, encuestadores: 2 });
  assert.equal(RUTA_CERRAR, '/api/liquidacion/cerrar');
  assert.equal(textoEncuestadores(1), '1 encuestador');
  assert.equal(textoEncuestadores(0), '0 encuestadores');
});

test('R104.4: reabrir pide el motivo y muestra el total cerrado que se va a reabrir', () => {
  const d = { ...noviembre, estado: 'cerrado' };
  assert.equal(textoConfirmarReapertura(d, fh),
    'Vas a reabrir noviembre de 2026, cerrado el cuando 2026-12-01T12:00:00Z por Adm 1 con un total de $1.430,00 para 2 encuestadores. '
    + 'Vuelve a calcularse en vivo, como un mes abierto, y los ajustes que generó en el mes siguiente desaparecen. El cierre anterior no se borra: queda en el historial.');
  assert.equal(motivoValido(''), false);
  assert.equal(motivoValido('   '), false);
  assert.equal(motivoValido(null), false);
  assert.equal(motivoValido('faltaba una corrección'), true);
  assert.deepEqual(cuerpoReapertura(d, '  faltaba una corrección '), { mes: '2026-11', motivo: 'faltaba una corrección', total: 1430 });
  assert.equal(RUTA_REABRIR, '/api/liquidacion/reabrir');
});

test('R104.4: el mes cerrado dice quién y cuándo lo cerró, y con qué total', () => {
  assert.equal(textoEstadoMes({ ...noviembre, estado: 'cerrado' }, fh),
    'noviembre de 2026: cerrado el cuando 2026-12-01T12:00:00Z por Adm 1, con $1.430,00 para 2 encuestadores. No cambia salvo que la administración lo reabra.');
});

test('R104.4: no se puede reabrir si el siguiente está cerrado; el botón lo explica', () => {
  assert.equal(textoPorQueNo(['Para reabrir octubre de 2026, primero se reabre noviembre de 2026']),
    'Para reabrir octubre de 2026, primero se reabre noviembre de 2026');
  assert.equal(textoPorQueNo(['Solo la administración cierra el mes', 'Diciembre de 2026 todavía no terminó: se puede cerrar desde el 01/01/2027']),
    'Solo la administración cierra el mes · Diciembre de 2026 todavía no terminó: se puede cerrar desde el 01/01/2027');
  assert.equal(textoPorQueNo(null), '');
  // La pantalla: botones solo para la administración, deshabilitados con el porqué.
  const js = fuente('js/supervision.js');
  assert.match(js, /S\.admin \? botonesCierre\(d\)/);
  assert.match(js, /disabled title="\$\{esc\(textoPorQueNo\(porque\)\)\}"/);
});

test('R104.4: la pantalla del mes muestra su historial de cierres y reaperturas', () => {
  assert.equal(textoHistorial({ tipo: 'cerrado', cuando: 't1', quien: 'Adm 1', total: 1430, encuestadores: 2, vigente: false }, fh),
    'Cerrado el cuando t1 por Adm 1: $1.430,00 para 2 encuestadores');
  assert.equal(textoHistorial({ tipo: 'reabierto', cuando: 't2', quien: 'Otra 2', total: 1430, motivo: 'faltaba una corrección' }, fh),
    'Reabierto el cuando t2 por Otra 2 (el cierre era de $1.430,00): «faltaba una corrección»');
  assert.equal(textoHistorial({ tipo: 'cerrado', cuando: 't3', quien: 'Otra 2', total: 1200, encuestadores: 1, vigente: true }, fh),
    'Cerrado el cuando t3 por Otra 2: $1.200,00 para 1 encuestador (vigente)');
});

// ─────────────────────────── R104.5: la descarga ───────────────────────────

test('R104.5: se baja el mes como está o un cierre del historial; el nombre y el hecho los pone el servidor', () => {
  const diciembre = { mes: '2026-12-01', nombre: { xlsx: 'liquidacion_2026-12_abierta.xlsx', csv: 'liquidacion_2026-12_abierta.csv' } };
  assert.equal(RUTA_DESCARGAR, '/api/liquidacion/descargar');
  assert.deepEqual(cuerpoDescarga(diciembre, 'xlsx'), { mes: '2026-12', formato: 'xlsx' });
  assert.deepEqual(cuerpoDescarga({ mes: '2026-11-01' }, 'csv', 7), { mes: '2026-11', formato: 'csv', cierre: 7 });
  const js = fuente('js/supervision.js');
  assert.match(js, /id="liq-csv"[^>]*>Descargar CSV</);
  assert.match(js, /id="liq-xlsx"[^>]*>Descargar Excel</);
  assert.match(js, /const \{ blob, disposicion \} = await apiArchivo\('POST', RUTA_DESCARGAR, cuerpoDescarga\(d, formato, cierre\)\)/);
  assert.match(js, /data-liq-cierre="\$\{h\.cierre_id\}"/);
});

test('R104.5: el nombre dice el mes y si está cerrado aunque la pantalla haya quedado vieja: manda el del servidor', () => {
  assert.equal(nombreDeDisposicion('attachment; filename="liquidacion_2026-11_cerrada.xlsx"'), 'liquidacion_2026-11_cerrada.xlsx');
  assert.equal(nombreDeDisposicion('attachment; filename="liquidacion_2026-11_cierre-2.csv"'), 'liquidacion_2026-11_cierre-2.csv');
  assert.equal(nombreDeDisposicion('attachment; filename=liquidacion_2026-12_abierta.csv'), 'liquidacion_2026-12_abierta.csv');
  assert.equal(nombreDeDisposicion('attachment'), null);
  assert.equal(nombreDeDisposicion(null), null);
  // La pantalla cargó noviembre abierto y se cerró antes de bajar: el archivo se guarda con el nombre del servidor (el
  // de la pantalla, solo si no vino ninguno), la pantalla se pone al día y no se baja dos veces con un doble clic.
  const js = fuente('js/supervision.js');
  assert.match(js, /guardarArchivo\(blob, nombre \|\| local \|\| `liquidacion\.\$\{formato\}`\)/);
  assert.match(js, /const nombre = nombreDeDisposicion\(disposicion\);/);
  assert.match(js, /if \(nombre && local && nombre !== local\) cargarLiquidacion\(\);/);
  assert.match(js, /if \(!d \|\| S\.liqBajando\) return;/);
});

// ─────────────────────────── P1: lo cobrado en la card del puesto ───────────────────────────

test('P1: la card del encuestador dice lo que lleva cobrado en el mes, como la liquidación', () => {
  assert.equal(textoCobrado('2026-12-01', 4240), 'cobrado en diciembre $4.240,00');
  assert.equal(textoCobrado('2026-11-01', '1200.0'), 'cobrado en noviembre $1.200,00');
  assert.equal(textoCobrado('2026-12-01', -230), `cobrado en diciembre ${MENOS}$230,00`);
  assert.equal(textoCobrado('2026-12-01', undefined), 'cobrado en diciembre $0,00');   // sin fila: todavía nada
  assert.equal(rutaTotales(), '/api/liquidacion/totales');
  assert.equal(rutaTotales([3, 9]), '/api/liquidacion/totales?participantes=3,9');
  assert.equal(seLiquida({ tipo: 'encuestador_webrtc' }), true);
  assert.equal(seLiquida({ tipo: 'agente_ia' }), false);
  assert.equal(COBRADO_CADA_MS, 300000);
  // Solo en la consola de supervisión (supervisión y administración), cada 5 minutos y al entrar a la Sala; si falla,
  // no aparece.
  const js = fuente('js/supervision.js');
  assert.match(js, /S\.cobrado && seLiquida\(p\) \? `<span class="p-cobrado"/);
  assert.match(js, /if \(!S\.superv \|\| S\.cobradoPidiendo/);
  assert.match(js, /\.catch\(\(\) => \{ S\.cobrado = null; \}\)/);
  assert.match(fuente('css/equipos.css'), /\.puesto \.p-cobrado \{/);
});
