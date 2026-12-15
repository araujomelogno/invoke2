// C36 a C51 en el puesto: cómo se pinta y se lee cada tipo de pregunta (web/js/preguntas.js).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Motor } from '../../web/js/motor.js';
import {
  buscar, htmlPregunta, leerPregunta, limpiarCascadas, normalizar, paraGuardar, precargar, rico, rotuloVuelta, totalSuma, usaBuscador,
} from '../../web/js/preguntas.js';

const DEFS = JSON.parse(readFileSync(new URL('../compartidos/definiciones_c34_c53.json', import.meta.url), 'utf8'));
const GUIA = { ciudad: 'mvd', nombre: 'Pepe' };

/** Un lector de mentira: lo que el encuestador «cargó» en cada campo. @param {Record<string, any>} campos */
function lector(campos) {
  return {
    marcado: (/** @type {string} */ n) => (campos[n] == null ? null : String(campos[n])),
    marcados: (/** @type {string} */ n) => (campos[n] ?? []).map(String),
    valor: (/** @type {string} */ n) => (campos[n] == null ? null : String(campos[n])),
  };
}

/** @param {string} id */
function q(m, id) {
  for (const p of Object.values(m.pantallas)) for (const x of /** @type {any} */ (p).preguntas) if (x.id === id) return x;
  throw new Error(id);
}

test('R48.1: el buscador no distingue tildes ni mayúsculas y encuentra por código', () => {
  const ops = [{ codigo: '1', texto: 'Montevideo' }, { codigo: '11', texto: 'Paysandú' }, { codigo: '412', texto: 'Treinta y Tres' }];
  assert.deepEqual(buscar(ops, 'paysandu').map((o) => o.codigo), ['11']);
  assert.deepEqual(buscar(ops, 'PAYSANDÚ').map((o) => o.codigo), ['11']);
  assert.deepEqual(buscar(ops, '412').map((o) => o.codigo), ['412']);
  // Un código exacto va primero; después los que empiezan igual.
  assert.deepEqual(buscar(ops, '1').map((o) => o.codigo), ['1', '11']);
  assert.equal(normalizar('  Ñandú '), 'nandu');
});

test('R48.1: con 2.000 opciones, cada tecla filtra en menos de 100 ms y muestra 50', () => {
  const ops = Array.from({ length: 2000 }, (_, i) => ({ codigo: String(i + 1), texto: `Localidad número ${i + 1} de Paysandú` }));
  const t0 = performance.now();
  for (const t of ['l', 'lo', 'loc', 'paysandu', '19', '199']) buscar(ops, t);
  const ms = (performance.now() - t0) / 6;
  assert.ok(ms < 100, `${ms} ms`);
  assert.equal(buscar(ops, 'paysandu').length, 50);
});

test('R48.1: más de 30 opciones activan el buscador; el investigador lo puede apagar', () => {
  assert.equal(usaBuscador({ tipo: 'simple' }, 31), true);
  assert.equal(usaBuscador({ tipo: 'simple' }, 30), false);
  assert.equal(usaBuscador({ tipo: 'simple', buscar: false }, 300), false);
  assert.equal(usaBuscador({ tipo: 'simple', buscar: true }, 3), true);
  assert.equal(usaBuscador({ tipo: 'multiple' }, 300), false);
});

test('R48.2: cambiar el departamento deja la localidad sin responder si ya no corresponde', () => {
  const m = new Motor(DEFS.avanzado, GUIA, 1);
  const r = { DEPTO: '2', LOC: '11' };
  assert.deepEqual(limpiarCascadas(m, [q(m, 'LOC')], r), ['LOC']);
  assert.equal(r.LOC, null);
  const r2 = { DEPTO: '1', LOC: '11' };
  assert.deepEqual(limpiarCascadas(m, [q(m, 'LOC')], r2), []);
  assert.equal(r2.LOC, '11');
});

test('R44.1: la ciudad aparece con Montevideo elegida y dice que vino precargada', () => {
  const m = new Motor(DEFS.avanzado, GUIA, 1);
  const r = precargar(m, m.preguntas('S1', {}), {});
  assert.equal(r.CIUDAD, 'mvd');
  const html = htmlPregunta(m, m.preguntas('S1', r)[0], r);
  assert.match(html, /value="mvd" checked/);
  assert.match(html, /precargada/);
  // Lo que viaja al servidor no lleva la marca interna.
  assert.deepEqual(Object.keys(paraGuardar(r)), ['CIUDAD']);
  // Un caso sin el dato: vacía, como hoy. Una respuesta ya dada no se pisa.
  assert.equal(precargar(new Motor(DEFS.avanzado, {}, 1), m.preguntas('S1', {}), {}).CIUDAD, undefined);
  assert.equal(precargar(m, m.preguntas('S1', {}), { CIUDAD: 'can' }).CIUDAD, 'can');
});

test('R38.6: en una vuelta los campos se llaman P6[3] y el rótulo dice «Marca C (2 de 2)»', () => {
  const m = new Motor(DEFS.avanzado, GUIA, 1);
  const r = { P4: ['1', '3'] };
  const it = m.iteracion('S6[3]', r);
  assert.equal(rotuloVuelta(it), 'Marca C (2 de 2)');
  const [p6] = m.preguntas('S6[3]', r);
  assert.equal(p6.id, 'P6[3]');
  assert.match(htmlPregunta(m, p6, r), /name="P6\[3\]"/);
  assert.match(htmlPregunta(m, p6, r), /satisfecho está con Marca C/);
  assert.deepEqual(leerPregunta(m, p6, r, lector({ 'P6[3]': '4' })), { 'P6[3]': '4' });
});

test('R43.2: el ranking se carga eligiendo la opción de cada posición', () => {
  const m = new Motor(DEFS.avanzado, GUIA, 1);
  const rk = q(m, 'RK');
  const html = htmlPregunta(m, rk, { RK: ['2', '1'] });
  assert.match(html, /name="RK#1"/);
  assert.match(html, /name="RK#2"/);
  assert.doesNotMatch(html, /name="RK#3"/);
  assert.match(html, /<option value="2" selected>/);
  assert.deepEqual(leerPregunta(m, rk, {}, lector({ 'RK#1': '3', 'RK#2': '1' })), { RK: ['3', '1'] });
  assert.deepEqual(leerPregunta(m, rk, {}, lector({})), { RK: null });
});

test('R43.1: la grilla múltiple lee una lista por fila', () => {
  const m = new Motor(DEFS.avanzado, GUIA, 1);
  const r = { P4: ['1', '3'] };
  const g = q(m, 'G');
  assert.match(htmlPregunta(m, g, r), /type="checkbox" name="G\.1"/);
  assert.deepEqual(leerPregunta(m, g, r, lector({ 'G.1': ['1', '2'] })), { 'G.1': ['1', '2'], 'G.3': [] });
});

test('R43.3: la suma muestra el total parcial', () => {
  const m = new Motor(DEFS.avanzado, GUIA, 1);
  const s = q(m, 'SUMA');
  const r = { 'SUMA.a': '60', 'SUMA.b': '25,5' };
  assert.equal(totalSuma(m, s, r), 85.5);
  assert.match(htmlPregunta(m, s, r), /data-total="SUMA">85\.5<\/b> de 100/);
  assert.deepEqual(leerPregunta(m, s, r, lector({ 'SUMA.a': ' 40 ', 'SUMA.b': '' })), { 'SUMA.a': '40', 'SUMA.b': null });
});

test('R49.4: la tabla se carga fila por fila; cada celda es T.fila.columna', () => {
  const m = new Motor(DEFS.avanzado, GUIA, 1);
  const t = q(m, 'T');
  const r = { NPERS: 2, EDAD: 40 };
  const html = htmlPregunta(m, t, r);
  const orden = [...html.matchAll(/name="(T\.[^"]+)"/g)].map((x) => x[1]);
  // El orden del DOM es el del Tab: toda la fila 1 antes que la fila 2.
  const filas = [...new Set(orden)].map((n) => n.split('.')[1]);
  assert.deepEqual(filas, [...filas].sort());
  const leido = leerPregunta(m, t, r, lector({ 'T.1.edad': '40', 'T.1.sexo': '2', 'T.1.trab': ['1'], 'T.2.edad': '8' }));
  assert.equal(leido['T.1.edad'], '40');
  assert.deepEqual(leido['T.1.trab'], ['1']);
  assert.equal(leido['T.2.trab'], null);
});

test('R51.1: el texto se escapa antes de las marcas y las referencias también', () => {
  const m = new Motor({ formato: 1, bloques: [{ id: 'B', pantallas: [{ id: 'S', preguntas: [{ id: 'N', tipo: 'texto' }] }] }] }, {}, 1);
  assert.equal(rico(m, '**Hola** {N}', { N: '<script>' }), '<b>Hola</b> &lt;script&gt;');
  assert.equal(rico(m, '<i>no</i>', {}), '&lt;i&gt;no&lt;/i&gt;');
});
