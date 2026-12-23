// C90 a C99 (specs/INVOKE 2 — C90 tope global de llamadas simultáneas.md y specs/INVOKE 2 — C91 a C99
// editor, exportación, suplentes e inactividad.md): la parte del navegador que no necesita DOM. Cada
// pedido agrega su sección.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { textoDisparo } from '../../web/js/acciones.js';
import { esSinCanales } from '../../web/js/estacion-reglas.js';
import { htmlObservabilidad } from '../../web/js/observabilidad.js';

// ─────────────────────────── C90 ───────────────────────────

const SIN_CANALES = 'No hay canales libres en este momento: todas las líneas están ocupadas. Volvé a intentar en unos segundos.';
const periodoT = { originadas: 0, atendidas: 0, atendidas_pct: null, contestador: 0, fallas_tronco: 0, administrativas: 0,
  abandono: null, causas: [], fallas_por_causa: [] };
const periodoQ = { muestras: 0, degradadas: 0, degradadas_pct: null, jitter_p50: null, jitter_p95: null,
  perdida_p50: null, perdida_p95: null, rtt_p50: null, rtt_p95: null, tx_jitter_p50: null, tx_perdida_p50: null };
/** @param {any} telefonia */
const estado = (telefonia) => ({
  ahora: '2026-12-23T21:00:00+00:00', zona: 'America/Montevideo', panel_infra: null,
  general: { semaforo: 'verde', motivos: [] },
  servicios: { semaforo: 'verde', regla: 'r', motivos: [], servicios: [] },
  base: { semaforo: 'verde', regla: 'r', motivos: [], tamano: 1024, tablas: [], conexiones: [], en_uso: 1, maximo: 100,
    uso_conexiones: 0.01, largas: [], disco: null, uso_disco: null, historia: [], dias_al_80: null },
  telefonia: { semaforo: 'verde', regla: 'r', motivos: [], hora: periodoT, hoy: periodoT, ...telefonia },
  calidad: { semaforo: 'gris', regla: 'r', motivos: [], puesto: { hora: periodoQ, hoy: periodoQ, peores: [], por_turn: 0 },
    tronco: { hora: periodoQ, hoy: periodoQ } },
});

test('R90.8, R90.10 y R90.11: observabilidad muestra en curso / tope, las ignoradas y los rechazos por origen', () => {
  const h = htmlObservabilidad(estado({ en_curso: 18, tope: 30, umbral_min: 120, huerfanas: 0, rechazos_hora: { pacer: 4, manual: 1 } }));
  assert.match(h, /18 \/ 30/);
  assert.match(h, /Llamadas en curso \/ tope/);
  assert.match(h, /<div class="stat-num">0<\/div><div class="stat-label">Ignoradas por antigüedad \(más de 120 min\)/);
  assert.match(h, /4 · 1<\/div><div class="stat-label">Rechazadas por el tope \(última hora\): automático · manual/);
  const con = htmlObservabilidad(estado({ en_curso: 2, tope: 30, umbral_min: 120, huerfanas: 3, rechazos_hora: { pacer: 0, manual: 0 } }));
  assert.match(con, /class="stat s-warn"[^>]*><div class="stat-num">3<\/div>/);
  // Una API vieja que todavía no manda el tope: solo las llamadas en curso, como antes.
  const vieja = htmlObservabilidad(estado({ en_curso: 2 }));
  assert.match(vieja, /<div class="stat-num">2<\/div><div class="stat-label">Llamadas en curso<\/div>/);
  assert.doesNotMatch(vieja, /Ignoradas/);
});

test('R90.6: el rechazo del tope se reconoce por su detalle, no por el texto', () => {
  assert.equal(esSinCanales({ message: SIN_CANALES, estado: 409, detalle: { motivo: 'sin_canales' } }), true);
  assert.equal(esSinCanales({ message: 'ese caso no está asignado a vos', estado: 409 }), false);
  assert.equal(esSinCanales(null), false);
  assert.equal(esSinCanales(new Error('x')), false);
});

test('R90.6: el disparo que no salió por el tope no culpa al audio y ofrece reintentar', () => {
  const t = textoDisparo({ ok: false, motivo: SIN_CANALES, reintentar: true, sin_canales: true });
  assert.equal(t, `La llamada no salió: ${SIN_CANALES}`);
  assert.doesNotMatch(t, /audio/i);
  assert.doesNotMatch(t, /error/i);
  assert.match(textoDisparo({ ok: false, motivo: 'el audio del puesto no está conectado', reintentar: true }), /Revisá el audio/);
});
