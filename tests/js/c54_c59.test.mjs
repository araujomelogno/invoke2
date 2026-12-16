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
