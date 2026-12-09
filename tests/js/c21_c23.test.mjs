// C21 a C23: reglas puras de la sala (lo que no se entrega, la clase, las hard a rescatar) y del
// diálogo de agenda del puesto (specs/INVOKE 2 — C21 y C22 cuota llena y guía desactivada en casos
// reservados y agenda.md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { aplicarFiltro } from '../../web/js/filtro.js';
import { entrega, motivosNoEntrega, textoAlertaHard, textoNoSeEntregan } from '../../web/js/agendas-reglas.js';
import { CLASES_AGENDA, VENTANA_SUGERIDA_MIN, agendaCompleta, hastaSugerido } from '../../web/js/estacion-reglas.js';

const fila = (/** @type {any} */ x = {}) => ({ caso_id: 1, fuera_de_cuota: null, guia_desactivada: false, guia: 'Guía A', clase: 'soft', alerta: null, ...x });

test('R21.4 y R22.3: por qué una fila no se entrega, con el nombre de la cuota y de la guía', () => {
  assert.deepEqual(motivosNoEntrega(fila()), []);
  assert.deepEqual(motivosNoEntrega(fila({ fuera_de_cuota: 'Mujeres 18-29' })), ['fuera de cuota («Mujeres 18-29»)']);
  assert.deepEqual(motivosNoEntrega(fila({ guia_desactivada: true })), ['guía desactivada («Guía A»)']);
  assert.deepEqual(motivosNoEntrega(fila({ fuera_de_cuota: 'Q', guia_desactivada: true })).length, 2);
  assert.equal(entrega(fila()), 'se_entrega');
  assert.equal(entrega(fila({ guia_desactivada: true })), 'no_se_entrega');
});

test('R21.6: el aviso cuenta las que no se van a entregar y por qué', () => {
  assert.equal(textoNoSeEntregan([fila()]), '');
  assert.equal(textoNoSeEntregan([fila({ fuera_de_cuota: 'Q' })]), 'Una agenda o reserva no se va a entregar: 1 fuera de cuota.');
  assert.equal(textoNoSeEntregan([fila({ fuera_de_cuota: 'Q' }), fila({ fuera_de_cuota: 'Q' }), fila({ guia_desactivada: true }), fila()]),
    '3 agendas o reservas no se van a entregar: 2 fuera de cuota, 1 por guía desactivada.');
});

test('R21.4: el filtro «Entrega» deja solo las que no se entregan', () => {
  const filas = [fila({ caso_id: 1 }), fila({ caso_id: 2, fuera_de_cuota: 'Q' }), fila({ caso_id: 3, guia_desactivada: true })];
  const vis = aplicarFiltro(filas, { buscarEn: () => [], desplegables: [{ clave: 'entrega', etiqueta: 'Entrega', valor: entrega }] },
    { texto: '', sel: { entrega: 'no_se_entrega' } });
  assert.deepEqual(vis.map((f) => f.caso_id), [2, 3]);
});

test('R23.4: la alerta distingue «por empezar» de «ya se pasó»', () => {
  assert.equal(textoAlertaHard(fila({ alerta: 'por_empezar' })), 'compromiso por empezar');
  assert.equal(textoAlertaHard(fila({ alerta: 'se_paso' })), 'compromiso: se pasó sin llamada');
  assert.equal(textoAlertaHard(fila()), '');
});

test('R23.2: dos opciones explicadas en palabras, sin «hard» ni «soft» solas, y ninguna elegida', () => {
  assert.deepEqual(CLASES_AGENDA.map((c) => c.clave), ['hard', 'soft']);
  for (const c of CLASES_AGENDA) assert.doesNotMatch(c.titulo, /hard|soft/i);
  assert.match(CLASES_AGENDA[0].titulo, /comprometió/);
  assert.match(CLASES_AGENDA[1].titulo, /preferencia/);
  assert.equal(agendaCompleta(undefined), false);
  assert.equal(agendaCompleta(''), false);
  assert.equal(agendaCompleta('hard'), true);
  assert.equal(agendaCompleta('soft'), true);
  // En el diálogo, ningún radio viene marcado y los botones esperan la elección.
  const js = readFileSync(new URL('../../web/js/estacion.js', import.meta.url), 'utf8');
  assert.match(js, /name="ag-clase" value="\$\{c\.clave\}" \/>/);
  assert.match(js, /\$\('\[data-ok\]', caja\)\.disabled = falta/);
});

test('R23.6: la ventana sugerida es angosta para un compromiso y ancha para una preferencia', () => {
  assert.ok(VENTANA_SUGERIDA_MIN.hard < 60 && VENTANA_SUGERIDA_MIN.soft > 60);
  assert.equal(hastaSugerido('hard', '15:00'), '15:30');
  assert.equal(hastaSugerido('soft', '15:00'), '18:00');
  assert.equal(hastaSugerido('soft', '22:30'), '23:59', 'no pasa al día siguiente');
});
