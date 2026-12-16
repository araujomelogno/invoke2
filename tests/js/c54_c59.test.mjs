// C54 a C59 (specs/INVOKE 2 — C54 a C59 mis números, CDR general, asignación, observabilidad y
// pruebas del cuestionario.md): la parte del navegador que no necesita DOM.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { contador, cuentasMarcar, quitados, textoQuitar } from '../../web/js/asignacion.js';
import { avisoCierre, textoCierre, tipoDeCierre } from '../../web/js/estacion-reglas.js';

// ─────────────────────────── C56 ───────────────────────────

const casillas = [
  { uid: 'a', activo: true, visible: true, tildado: false },
  { uid: 'b', activo: true, visible: true, tildado: true },
  { uid: 'c', activo: false, visible: true, tildado: true },   // desactivado que ya estaba asignado
  { uid: 'd', activo: false, visible: true, tildado: false },  // desactivado sin asignar (no debería verse, pero por las dudas)
  { uid: 'e', activo: true, visible: false, tildado: false },  // lo esconde el filtro
  { uid: 'f', activo: true, visible: false, tildado: true },
];

test('R56.1: los botones actúan solo sobre lo visible; marcar saltea a los desactivados', () => {
  const { marcar, desmarcar } = cuentasMarcar(casillas);
  assert.deepEqual(marcar, ['a']);
  assert.deepEqual(desmarcar, ['b', 'c'], 'desmarcar sí quita a un desactivado asignado');
  assert.deepEqual(cuentasMarcar([]), { marcar: [], desmarcar: [] }, 'con N = 0 el botón se apaga');
});

test('R56.5: el contador cuenta lo tildado sobre el total', () => {
  assert.equal(contador(casillas), '3 de 6 asignados');
});

test('R56.2: quitados son los que estaban y ya no están tildados', () => {
  assert.deepEqual(quitados(new Set(['a', 'b', 'c']), ['b', 'z']), ['a', 'c']);
  assert.deepEqual(quitados(['a'], ['a', 'b']), [], 'si solo se suman, no hay aviso');
});

test('R56.2: el texto del aviso usa las cuentas de la base', () => {
  const c = { quitados: Array.from({ length: 12 }, (_, i) => ({ nombre: `E${i}` })), en_sesion: 3, reservas: 7 };
  assert.equal(textoQuitar(c, 'Satisfacción 2027'),
    'Vas a quitar a 12 encuestadores de «Satisfacción 2027». 3 están trabajando en este estudio ahora: terminan la llamada en curso y vuelven a la elección de estudio. Se liberan 7 reservas, que vuelven al pool como agendas generales.');
  assert.equal(textoQuitar({ quitados: [{ nombre: 'Ana' }], en_sesion: 0, reservas: 1 }, 'X'),
    'Vas a quitar a 1 encuestador de «X». Se libera 1 reserva, que vuelve al pool como agenda general.');
});

test('R56.4: el puesto dice «Te quitaron de este estudio» y vuelve a la elección', () => {
  assert.equal(tipoDeCierre('quitado_del_estudio'), 'ajeno');
  assert.equal(avisoCierre('quitado_del_estudio'), 'Te quitaron de este estudio.');
  assert.equal(textoCierre({ motivo: 'quitado_del_estudio' }, '15:42'),
    'Tu sesión se cerró a las 15:42 porque te quitaron de este estudio.');
});

// ─────────────────────────── C54 ───────────────────────────

import { hoyEn, htmlNumeros, porQueApagado, problemaRango, rangoAtajo, sumarDias, tasa } from '../../web/js/mis-numeros-reglas.js';

test('R54.2: los atajos y el día de hoy en la zona', () => {
  assert.deepEqual(rangoAtajo('hoy', '2027-03-10'), { desde: '2027-03-10', hasta: '2027-03-10' });
  assert.deepEqual(rangoAtajo('ayer', '2027-03-01'), { desde: '2027-02-28', hasta: '2027-02-28' });
  assert.deepEqual(rangoAtajo('semana', '2027-03-03'), { desde: '2027-02-25', hasta: '2027-03-03' });
  assert.deepEqual(rangoAtajo('mes', '2027-03-17'), { desde: '2027-03-01', hasta: '2027-03-17' });
  assert.equal(sumarDias('2027-12-31', 1), '2028-01-01');
  // 02:30 UTC del 11 son las 23:30 del 10 en Montevideo.
  assert.equal(hoyEn(new Date('2027-03-11T02:30:00Z'), 'America/Montevideo'), '2027-03-10');
});

test('R54.2: rango libre de hasta 92 días', () => {
  assert.equal(problemaRango('2027-01-01', '2027-04-02'), '');
  assert.match(problemaRango('2027-01-01', '2027-04-03'), /92/);
  assert.match(problemaRango('2027-01-02', '2027-01-01'), /anterior/);
});

test('R54.1: con llamada o caso abierto el acceso dice por qué', () => {
  assert.equal(porQueApagado({ caso: null, llamada: null }), '');
  assert.match(porQueApagado({ caso: { id: 1 }, llamada: null }), /caso/);
  assert.match(porQueApagado({ caso: { id: 1 }, llamada: 'x' }), /llamada/);
});

test('R54.3 y R54.4: la tabla, «—» sin horas y las administrativas aparte', () => {
  assert.equal(tasa(null), '—');
  assert.equal(tasa(1.5), '1,5');
  const h = htmlNumeros({ estudios: [{ nombre: 'A <b>', codigo: 'A1', completas: 2, horas_sesion: '1.50', completas_por_hora: 1.33 }],
    total: { completas: 2, horas_sesion: 1.5, completas_por_hora: 1.33 },
    telefono: [{ codigo: 6, etiqueta: 'No contesta', encuestador: 2, sistema: 1, total: 3 }], encuesta: [], administrativas: 2 });
  assert.match(h, /A &lt;b&gt;/);
  assert.match(h, /No contesta<\/td><td class="num">2<\/td><td class="num">1<\/td><td class="num">3/);
  assert.match(h, /Además, 2 llamadas administrativas/);
  assert.match(htmlNumeros({ estudios: [], total: {}, telefono: [], encuesta: [], administrativas: 0 }), /No trabajaste/);
});
