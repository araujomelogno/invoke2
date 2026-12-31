// C108: fallas de red en el discado (specs/INVOKE 2 — C108 fallas de red en el discado.md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { CALIFICAR_LLAMADA } from '../../web/js/acciones.js';
import { htmlObservabilidad } from '../../web/js/observabilidad.js';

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
