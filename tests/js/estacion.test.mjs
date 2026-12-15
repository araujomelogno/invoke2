// Puesto del encuestador: reglas puras de C11 (con la fila de acciones de C29)
// (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { NO_DISCABLE, cuerpoSalteo } from '../../web/js/estacion-reglas.js';

// C11 sigue valiendo con C29 (la fila de acciones reemplazó a «Clasificar»): sin llamada no se
// habilita ninguna acción, y la API lo vuelve a mirar con un 409.
test('sin llamada no se clasifica nada; con la llamada conectada, sí', async () => {
  const { fila, momento } = await import('../../web/js/acciones.js');
  assert.ok(fila(momento({ llamada: null }), null).every((a) => !a.habilitada));
  const conectada = { llamada_id: 'l', en_curso: true, conectada: true, disp_tel: null };
  assert.ok(fila(momento({ llamada: 'l', intento: conectada }), conectada).some((a) => a.habilitada));
});

test('cuerpo de «Devolver a la cola»', () => {
  assert.deepEqual(cuerpoSalteo(true, ''), { motivo: NO_DISCABLE });
  assert.deepEqual(cuerpoSalteo(true, '  le falta un dígito '), { motivo: 'telefono_no_discable', detalle: 'le falta un dígito' });
  assert.deepEqual(cuerpoSalteo(false, ' no es momento '), { motivo: 'no es momento' });
});

test('«Devolver a la cola» nunca se deshabilita, y la fila se repinta con cada cambio del intento', () => {
  const js = readFileSync(new URL('../../web/js/estacion.js', import.meta.url), 'utf8');
  assert.doesNotMatch(js, /#saltar'\)\.disabled/);
  for (const f of ['pintarPrevia', 'pintarEspera', 'refrescarIntento', 'accion', 'terminarEntrevista']) {
    const cuerpo = new RegExp(`function ${f}\\([^)]*\\) \\{([\\s\\S]*?)\\n\\}`).exec(js)?.[1] ?? '';
    assert.match(cuerpo, /pintarAcciones\(\)/, f);
  }
});

// C18: en power y predictivo, las reservas y las agendas llegan en preview.
test('en power y predictivo el puesto pide las reservas al quedar libre y las disca él', async () => {
  const { ESPERA_AUTO_MS, esAuto, puedeLlamar } = await import('../../web/js/estacion-reglas.js');
  assert.deepEqual(['manual', 'preview', 'power', 'predictivo'].map(esAuto), [false, false, true, true]);
  assert.equal(puedeLlamar('preview', false), true);
  assert.equal(puedeLlamar('manual', false), true);
  assert.equal(puedeLlamar('power', false), false, 'una llamada que entregó el discador ya está conectada');
  assert.equal(puedeLlamar('power', true), true, 'una reserva que llegó en preview la disca el encuestador');
  assert.equal(puedeLlamar('predictivo', true), true);
  assert.ok(ESPERA_AUTO_MS <= 60000);
});
