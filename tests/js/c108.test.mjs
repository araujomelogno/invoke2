// C108: fallas de red en el discado (specs/INVOKE 2 — C108 fallas de red en el discado.md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { CALIFICAR_LLAMADA } from '../../web/js/acciones.js';
import { htmlObservabilidad, resumenAlertaRed, textoAlertaRed } from '../../web/js/observabilidad.js';

// R108.1: «Visible para el encuestador: No, la pone solo el sistema».
test('R108.1 la 33 no aparece entre las disposiciones que el encuestador puede elegir', () => {
  assert.ok(!CALIFICAR_LLAMADA.includes(33));
  assert.deepEqual(CALIFICAR_LLAMADA, [4, 5, 9, 8]);
});

// ─────────────────────────── R108.6: la causa Q.850 de cada llamada, en detalle ───────────────────────────
const fuente = (/** @type {string} */ archivo) => readFileSync(new URL(`../../web/js/${archivo}`, import.meta.url), 'utf8');

// El servidor arma «causa 41, Falla temporaria» (muestra.ficha_caso, con la tabla única) y las dos fichas lo pintan
// en cada intento del historial, escapado, solo cuando viene (una llamada conectada no lo trae).
test('R108.6 la ficha del caso muestra «causa 41, Falla temporaria» en ese intento (puesto y sala)', () => {
  for (const archivo of ['estacion.js', 'supervision.js']) {
    const js = fuente(archivo);
    const i = js.indexOf('h.causa_descripcion ?');
    assert.ok(i > 0, archivo);
    assert.match(js.slice(i, i + 160), /esc\(h\.causa_descripcion\)/, archivo);
    // En la misma línea del intento: después de la disposición de teléfono.
    assert.ok(js.lastIndexOf("esc(h.disp_tel_etiqueta || 'en curso')", i) > i - 200, archivo);
  }
});

const periodoQ = { muestras: 0, degradadas: 0, degradadas_pct: null, jitter_p50: null, jitter_p95: null, perdida_p50: null,
  perdida_p95: null, rtt_p50: null, rtt_p95: null };
const periodoT = { originadas: 30, atendidas: 21, atendidas_pct: 0.7, contestador: 0, fallas_tronco: 9, administrativas: 0, abandono: null,
  causas: [{ causa: '16', etiqueta: 'Liberación normal', n: 21 }, { causa: '41', etiqueta: 'Falla temporaria', n: 9 }],
  fallas_por_causa: [{ causa: 41, etiqueta: 'Falla temporaria', n: 9 }] };

// Observabilidad deja sus textos propios («Falla temporal») y muestra los de la tabla única, que le manda el servidor.
test('R108.6 Observabilidad muestra las causas con el texto de la tabla única', () => {
  const h = htmlObservabilidad({
    ahora: '2026-12-31T21:00:00+00:00', zona: 'America/Montevideo', panel_infra: null,
    general: { semaforo: 'verde', motivos: [] },
    servicios: { semaforo: 'verde', regla: 'r', motivos: [], servicios: [] },
    base: { semaforo: 'verde', regla: 'r', motivos: [], tamano: 1024, tablas: [], conexiones: [], en_uso: 1, maximo: 100,
      uso_conexiones: 0.01, largas: [], disco: null, uso_disco: null, historia: [], dias_al_80: null },
    telefonia: { semaforo: 'verde', regla: 'r', motivos: [], en_curso: 0, hora: periodoT, hoy: periodoT },
    calidad: { semaforo: 'gris', regla: 'r', motivos: [], puesto: { hora: periodoQ, hoy: periodoQ, peores: [], por_turn: 0 },
      tronco: { hora: periodoQ, hoy: periodoQ } },
  });
  assert.match(h, /Falla temporaria \(41\): 9/);
  assert.match(h, /<td>41<\/td><td>Falla temporaria<\/td>/);
  assert.doesNotMatch(h, /Falla temporal\b(?!ia)/);
});

// ─────────────────────────── R108.5: aviso de caída del tronco ───────────────────────────
const AVISO = 'Más del 20 % de las llamadas de los últimos 10 minutos fallan por la red del operador. Revisá el tronco antes de seguir';

test('R108.5 el texto del aviso es el del pedido (30 llamadas en 10 minutos, 9 con causa 41)', () => {
  assert.equal(textoAlertaRed({ umbral_pct: 20, ventana_min: 10 }), `${AVISO}.`);
  // Con los parámetros con que se abrió: si la administración los cambia, el texto los dice.
  assert.equal(textoAlertaRed({ umbral_pct: 15, ventana_min: 5 }),
    'Más del 15 % de las llamadas de los últimos 5 minutos fallan por la red del operador. Revisá el tronco antes de seguir.');
  assert.equal(resumenAlertaRed({ fallas: 9, llamadas: 30, porcentaje: 30 }), '9 de 30 llamadas (30 %)');
  assert.equal(resumenAlertaRed({ fallas: 4, llamadas: 30, porcentaje: 13.3 }), '4 de 30 llamadas (13,3 %)');
});

const VIGENTE = { evento_id: 7, iniciada_en: '2026-12-31T20:50:00+00:00', llamadas: 30, fallas: 9, porcentaje: 30, por_causa: { 41: 9 },
  ventana_min: 10, minimo: 20, umbral_pct: 20 };
const MEDICION = { llamadas: 30, fallas: 4, porcentaje: 13.3, ventana_min: 10, minimo: 20, umbral_pct: 20 };
/** @param {any} alerta */
const pantalla = (alerta) => htmlObservabilidad({
  ahora: '2026-12-31T21:00:00+00:00', zona: 'America/Montevideo', panel_infra: null,
  general: { semaforo: alerta?.vigente ? 'rojo' : 'verde', motivos: alerta?.vigente ? [`Telefonía: ${AVISO}.`] : [] },
  servicios: { semaforo: 'verde', regla: 'r', motivos: [], servicios: [] },
  base: { semaforo: 'verde', regla: 'r', motivos: [], tamano: 1024, tablas: [], conexiones: [], en_uso: 1, maximo: 100,
    uso_conexiones: 0.01, largas: [], disco: null, uso_disco: null, historia: [], dias_al_80: null },
  telefonia: { semaforo: 'verde', regla: 'r', motivos: [], en_curso: 0, hora: periodoT, hoy: periodoT },
  calidad: { semaforo: 'gris', regla: 'r', motivos: [], puesto: { hora: periodoQ, hoy: periodoQ, peores: [], por_turn: 0 },
    tronco: { hora: periodoQ, hoy: periodoQ } },
  alerta_red: alerta,
});

test('R108.5 aparece el aviso en Observabilidad mientras está abierto, y se va cuando baja del umbral', () => {
  const abierto = pantalla({ vigente: VIGENTE, medicion: { ...MEDICION, fallas: 9, porcentaje: 30 }, regla: 'regla',
    episodios: [{ id: 7, inicio: VIGENTE.iniciada_en, porcentaje_inicio: 30, llamadas_inicio: 30, fin: null, porcentaje_fin: null, llamadas_fin: null }] });
  assert.match(abierto, /id="obs-alerta-red" role="alert"/);
  assert.ok(abierto.indexOf('id="obs-alerta-red"') < abierto.indexOf('id="obs-general"'), 'arriba de todo');
  assert.ok(abierto.includes(`${AVISO}.`));
  assert.match(abierto, /Desde las 17:50 · 9 de 30 llamadas \(30 %\)/);
  assert.match(abierto, /sigue abierto/);
  const cerrado = pantalla({ vigente: null, medicion: MEDICION, regla: 'regla',
    episodios: [{ id: 7, inicio: VIGENTE.iniciada_en, porcentaje_inicio: 30, llamadas_inicio: 30, fin: '2026-12-31T21:00:00+00:00', porcentaje_fin: 13.3, llamadas_fin: 30 }] });
  assert.doesNotMatch(cerrado, /obs-alerta-red/);
  // Para verlo después: los episodios, con el porcentaje al empezar y al terminar.
  assert.match(cerrado, /id="obs-episodios-red"/);
  assert.match(cerrado, /30 % de 30/);
  assert.match(cerrado, /13,3 % de 30/);
  assert.match(cerrado, /Ahora: <b>4 de 30 llamadas<\/b> \(13,3 %\)/);
  // Sin el bloque (una API vieja), la pantalla no se rompe.
  assert.doesNotMatch(pantalla(undefined), /obs-alerta-red|obs-aviso-red/);
});

test('R108.5 el cartel de la sala, arriba del reparto, con el texto del pedido y sin pausar el discador', () => {
  const js = fuente('supervision.js');
  assert.match(js, /import \{ resumenAlertaRed, textoAlertaRed \} from '\.\/observabilidad\.js';/);
  assert.match(js, /<div id="alerta-red"><\/div><div id="reparto"/);
  const i = js.indexOf("$('#alerta-red').innerHTML");
  assert.ok(i > 0);
  assert.match(js.slice(i, i + 400), /alert alert-error mb" role="alert".*esc\(textoAlertaRed\(av\)\)/s);
  assert.match(js.slice(i, i + 400), /No pausa el discador: lo decide la supervisión\./);
});

test('R108.5 los tres parámetros en Administración → Telefonía, con su rango', () => {
  const js = fuente('admin.js');
  for (const [clave, rotulo, max] of [['alerta_red_ventana_min', 'Ventana del aviso (minutos)', '120'],
    ['alerta_red_minimo_llamadas', 'Mínimo de llamadas en la ventana', ''], ['alerta_red_umbral_pct', 'Umbral de fallas de red (%)', '99']]) {
    assert.ok(js.includes(`${clave}: '${rotulo}'`), clave);
    assert.ok(js.includes(`campo('${clave}', `) && js.includes(`'${max}')}`), clave);
  }
  assert.match(js, /El aviso no pausa el discador: lo decide la supervisión\./);
  assert.match(js, /htmlTopeLlamadas\(pg\) \+ htmlAvisoRed\(pg\)/);
  // El botón mira también el máximo antes de mandarlo (lo hace cumplir la base).
  assert.match(js, /maximo != null && valor > maximo/);
});
