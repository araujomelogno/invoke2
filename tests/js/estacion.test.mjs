// Puesto del encuestador: reglas puras de C11
// (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { NO_DISCABLE, SIN_LLAMADA, cuerpoSalteo, puedeClasificar } from '../../web/js/estacion-reglas.js';

test('sin llamada no se clasifica; con la llamada (en curso o terminada) sí', () => {
  assert.equal(puedeClasificar(null), false);
  assert.equal(puedeClasificar(undefined), false);
  assert.equal(puedeClasificar(''), false);
  // S.llamada conserva el id después de colgar: el flujo normal no cambia.
  assert.equal(puedeClasificar('6d1c0b2e-0000-4000-8000-000000000001'), true);
});

test('la explicación nombra la salida', () => {
  assert.match(SIN_LLAMADA, /hay que haber llamado/);
  assert.match(SIN_LLAMADA, /«Devolver a la cola»/);
});

test('cuerpo de «Devolver a la cola»', () => {
  assert.deepEqual(cuerpoSalteo(true, ''), { motivo: NO_DISCABLE });
  assert.deepEqual(cuerpoSalteo(true, '  le falta un dígito '), { motivo: 'telefono_no_discable', detalle: 'le falta un dígito' });
  assert.deepEqual(cuerpoSalteo(false, ' no es momento '), { motivo: 'no es momento' });
});

test('el puesto bloquea «Clasificar» y «Empezar encuesta» sin llamada, nunca «Devolver a la cola»', () => {
  const js = readFileSync(new URL('../../web/js/estacion.js', import.meta.url), 'utf8');
  const habilitar = /function habilitarClasificar\(\) \{([\s\S]*?)\n\}/.exec(js)?.[1] ?? '';
  assert.match(habilitar, /puedeClasificar\(S\.llamada\)/);
  assert.match(habilitar, /'#clasificar', '#empezar'/);
  assert.doesNotMatch(habilitar, /saltar/);
  assert.doesNotMatch(js, /#saltar'\)\.disabled/);
  // Se reevalúa cada vez que cambia la llamada (pintarLlamada) y al pintar el caso.
  for (const f of ['pintarPrevia', 'pintarLlamada']) {
    const cuerpo = new RegExp(`function ${f}\\([^)]*\\) \\{([\\s\\S]*?)\\n\\}`).exec(js)?.[1] ?? '';
    assert.match(cuerpo, /habilitarClasificar\(\)/, f);
  }
});
