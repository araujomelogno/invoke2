// C18b: reglas puras de la vista «Agendas» y del contador del puesto (R18.5 y R18.7 de
// specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { aplicarFiltro } from '../../web/js/filtro.js';
import { GENERAL, encuestadorDe, rangosDeFecha, situacion, textoAgendasHoy, ventana } from '../../web/js/agendas-reglas.js';

const ahora = new Date(2026, 11, 9, 12, 0);            // 9/12, mediodía local
const en = (/** @type {number} */ dias, h = 18, m = 0) => new Date(2026, 11, 9 + dias, h, m).toISOString();

test('el rango de fecha: hoy y mañana también son de los próximos 7 días', () => {
  assert.deepEqual(rangosDeFecha({ agenda_desde: en(0, 9) }, ahora), ['hoy', '7d']);
  assert.deepEqual(rangosDeFecha({ agenda_desde: en(0, 23, 30) }, ahora), ['hoy', '7d']);
  assert.deepEqual(rangosDeFecha({ agenda_desde: en(1, 0, 10) }, ahora), ['manana', '7d']);
  assert.deepEqual(rangosDeFecha({ agenda_desde: en(7) }, ahora), ['7d']);
  assert.deepEqual(rangosDeFecha({ agenda_desde: en(8) }, ahora), ['despues']);
  assert.deepEqual(rangosDeFecha({ agenda_desde: en(-1) }, ahora), ['antes']);
  // Una asignación sin agenda vale hasta el cierre de hoy.
  assert.deepEqual(rangosDeFecha({ agenda_desde: null }, ahora), ['hoy', '7d', 'sin_horario']);
});

test('el desplegable «Fecha» filtra por cualquiera de sus rangos', () => {
  const filas = [{ id: 1, agenda_desde: en(0) }, { id: 2, agenda_desde: en(1) }, { id: 3, agenda_desde: en(4) }, { id: 4, agenda_desde: en(30) }];
  const def = { buscarEn: () => [], desplegables: [{ clave: 'fecha', valor: (/** @type {any} */ x) => rangosDeFecha(x, ahora) }] };
  const con = (/** @type {string} */ v) => aplicarFiltro(filas, def, { texto: '', sel: { fecha: v } }).map((x) => x.id);
  assert.deepEqual(con('hoy'), [1]);
  assert.deepEqual(con('manana'), [2]);
  assert.deepEqual(con('7d'), [1, 2, 3]);
  assert.deepEqual(con('despues'), [4]);
});

test('situación, encuestador y ventana', () => {
  assert.equal(situacion({ vencida: true, huerfana: true }), 'vencida');
  assert.equal(situacion({ huerfana: true }), 'huerfana');
  assert.equal(situacion({}), 'vigente');
  assert.equal(encuestadorDe({ para_uid: 'uid-ana' }), 'uid-ana');
  assert.equal(encuestadorDe({ para_uid: null }), GENERAL);
  assert.equal(ventana({ agenda_desde: en(0, 9, 30), agenda_hasta: en(0, 10) }, ahora), '09:30–10:00');
  assert.equal(ventana({ agenda_desde: en(1, 18), agenda_hasta: en(1, 18, 30) }, ahora), 'mañana 18:00–18:30');
  assert.equal(ventana({ agenda_desde: en(3, 18), agenda_hasta: en(3, 18, 30) }, ahora), '12/12 18:00–18:30');
  assert.equal(ventana({ agenda_desde: null }, ahora), 'sin horario (hasta el cierre)');
  assert.equal(ventana({ agenda_desde: en(30, 9), agenda_hasta: en(30, 10) }, ahora), '08/01/2027 09:00–10:00');
});

test('R18.7: «Tus agendas de hoy: N · próxima HH:MM»; sin ninguna, nada', () => {
  assert.equal(textoAgendasHoy({ cantidad: 3, proxima: en(0, 18) }), 'Tus agendas de hoy: 3 · próxima 18:00');
  assert.equal(textoAgendasHoy({ cantidad: 1, proxima: null }), 'Tus agendas de hoy: 1');
  assert.equal(textoAgendasHoy({ cantidad: 0, proxima: null }), '');
  assert.equal(textoAgendasHoy(null), '');
});
