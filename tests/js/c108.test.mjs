// C108: fallas de red en el discado (specs/INVOKE 2 — C108 fallas de red en el discado.md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { CALIFICAR_LLAMADA } from '../../web/js/acciones.js';

// R108.1: «Visible para el encuestador: No, la pone solo el sistema».
test('R108.1 la 33 no aparece entre las disposiciones que el encuestador puede elegir', () => {
  assert.ok(!CALIFICAR_LLAMADA.includes(33));
  assert.deepEqual(CALIFICAR_LLAMADA, [4, 5, 9, 8]);
});
