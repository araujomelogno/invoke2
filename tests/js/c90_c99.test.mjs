// C90 a C99 (specs/INVOKE 2 — C90 tope global de llamadas simultáneas.md y specs/INVOKE 2 — C91 a C99
// editor, exportación, suplentes e inactividad.md): la parte del navegador que no necesita DOM. Cada
// pedido agrega su sección.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { textoDisparo } from '../../web/js/acciones.js';
import { esSinCanales } from '../../web/js/estacion-reglas.js';
import { htmlObservabilidad } from '../../web/js/observabilidad.js';
import { readFileSync } from 'node:fs';
import { Motor, esEnunciado } from '../../web/js/motor.js';
import { htmlPregunta, leerPregunta } from '../../web/js/preguntas.js';
import { operandos } from '../../web/js/condiciones.js';
import { variablesDelCuestionario } from '../../web/js/referencias.js';
import { referenciable } from '../../web/js/estructura.js';
import { CAMPOS_ENUNCIADO, TIPOS_PREGUNTA, anterioresReferenciables, camposDe, origenesPosibles } from '../../web/js/editor_modelo.js';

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

// ─────────────────────────── C91 ───────────────────────────

const leerJson = (/** @type {string} */ r) => JSON.parse(readFileSync(new URL(r, import.meta.url), 'utf8'));
/** La definición «enunciados» de la batería compartida (la misma que usa el motor de Python). */
const defEnunciados = () => structuredClone(leerJson('../compartidos/definiciones_c34_c53.json').enunciados);
const ENUNCIADOS = ['E1', 'E2', 'E3', 'E4'];

test('C91: los tipos del editor son los del esquema, con enunciado', () => {
  const esquema = leerJson('../../schemas/cuestionario.schema.json');
  assert.deepEqual([...TIPOS_PREGUNTA].sort(), [...esquema.$defs.pregunta.properties.tipo.enum].sort());
  assert.ok(TIPOS_PREGUNTA.includes('enunciado'));
});

test('C91: un enunciado solo muestra identificador, tipo, texto y ayuda (ni obligatoria, ni error, ni simulador)', () => {
  assert.deepEqual(camposDe('pregunta', { tipo: 'enunciado' }).map((c) => c.k), ['id', 'tipo', 'texto', 'ayuda']);
  assert.equal(camposDe('pregunta', { tipo: 'enunciado' })[0].etiqueta, 'Identificador');
  // Lo mismo que acepta el servidor (CAMPOS_ENUNCIADO de cuestionario.py), con la condición y oculta (C98).
  assert.deepEqual([...CAMPOS_ENUNCIADO].sort(), ['ayuda', 'id', 'mostrar_si', 'oculta', 'texto', 'tipo']);
});

test('C91: el puesto lo muestra sin identificador ni controles, y no lee nada de él', () => {
  const d = defEnunciados();
  const m = new Motor(d, { nombre: 'Pepe' }, 1, { nombre: 'Pepe' });
  const e1 = m.preguntas('N_S2', {})[0];
  assert.ok(esEnunciado(e1));
  const html = htmlPregunta(m, e1, {});
  assert.match(html, /class="pregunta enunciado"/);
  assert.match(html, /Ahora, Pepe, le leo unas preguntas\./);
  assert.match(html, /class="ayuda"/);
  assert.doesNotMatch(html, /q-id|<input|<select|<textarea|q-error/);
  const dom = { valor: () => 'x', marcado: () => 'x', marcados: () => ['x'] };
  assert.deepEqual(leerPregunta(m, e1, {}, dom), {});
});

test('C91: el motor no le exige respuesta, lo deja en su lugar y no sostiene una lista vacía', () => {
  const m = new Motor(defEnunciados(), {}, 1);
  assert.equal(m.validarPregunta(m.preguntas('N_S2', {})[0], {}), null);
  assert.deepEqual(m.validarPantalla('N_S3', { F: '1' }), {});
  for (let s = 0; s < 20; s++) assert.equal(new Motor(defEnunciados(), {}, s).preguntas('N_S2', {})[0].id, 'E1');
  for (let k = 0; k < 4; k++) assert.equal(new Motor(defEnunciados(), {}, 1, {}, k).preguntas('N_S5', {})[1].id, 'E4');
  assert.equal(m.pantallaVisible('N_S4', { M: ['1'] }), true);
  assert.equal(m.pantallaVisible('N_S4', { M: [] }), false);
  assert.equal(m.pantallaVisible('N_S3', { F: '1' }), true);
  assert.equal(m.pantallaVisible('N_S3', { F: '2' }), false);
});

test('C91 no es referenciable: ni en el armador, ni en las cuotas, ni en {VAR}, ni para precargar u originar', () => {
  const d = defEnunciados();
  const vars = (/** @type {any[]} */ ops) => new Set(ops.map((o) => o.ref?.var).filter(Boolean));
  const todos = vars(operandos(d, []));
  assert.ok(['F', 'M', 'A', 'C', 'G'].every((v) => todos.has(v)));
  assert.ok(ENUNCIADOS.every((v) => !todos.has(v)));
  const deCuota = vars(operandos(d, [], { cuota: true }));
  assert.ok(deCuota.has('F') && ENUNCIADOS.every((v) => !deCuota.has(v)));
  const nombres = variablesDelCuestionario(d).map((v) => v.variable);
  assert.ok(nombres.includes('A') && ENUNCIADOS.every((v) => !nombres.includes(v)));
  const previas = anterioresReferenciables(d, 'G').map((x) => x.q.id);
  assert.deepEqual(previas, ['F', 'M', 'A', 'B', 'C']);
  assert.deepEqual(anterioresReferenciables(d, 'NO_EXISTE'), []);
  // Aun si se pidiera el tipo, un enunciado no es origen.
  assert.ok(!origenesPosibles(d, 'G', { tipos: ['simple', 'multiple', 'enunciado'] }).some((q) => esEnunciado(q)));
  assert.equal(referenciable({ id: 'E', tipo: 'enunciado' }), false);
  assert.equal(referenciable({ id: 'P', tipo: 'simple', oculta: true }), false);
  assert.equal(referenciable({ id: 'P', tipo: 'simple' }), true);
});
