// C101: las respuestas que quedan fuera del recorrido. La batería compartida tests/compartidos/fuera_de_recorrido.json
// (la calcula Python, tests/compartidos/generar_motor.py) corre acá contra web/js/motor.js: la misma salida exacta.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Motor } from '../../web/js/motor.js';
import { htmlPregunta } from '../../web/js/preguntas.js';

const raiz = new URL('../../', import.meta.url);
const leer = (p) => JSON.parse(readFileSync(new URL(p, raiz), 'utf8'));

const c101 = leer('tests/compartidos/fuera_de_recorrido.json');
const defs = { ...leer(c101.definiciones), ...c101.derivadas };
const motor = (c) => new Motor(defs[c.def], {}, c.semilla);

for (const c of c101.casos) {
  test(`R101.1 fuera de recorrido: ${c.nombre}`, () => {
    const m = motor(c);
    const r = c.respuestas;
    const e = c.esperado;
    const res = m.recorrer(r);
    assert.deepEqual(res.visitadas, e.visitadas);
    assert.deepEqual(res.fin, e.fin);
    assert.deepEqual(res.errores, e.errores);
    assert.deepEqual(res.respuestas, e.respuestas);
    const sin = m.recorrer(r, { validar: false });
    assert.deepEqual({ visitadas: sin.visitadas, fin: sin.fin, errores: sin.errores }, e.sin_validar);
    assert.deepEqual(m.fueraDeRecorrido(r, res.visitadas), e.fuera_de_recorrido);
    /** @type {Record<string, any>} */ const ef = {};
    for (const pid of res.visitadas) ef[pid] = m.enRecorrido(pid, r);
    assert.deepEqual(ef, e.en_recorrido);
    assert.deepEqual(res.visitadas.map((pid) => m.describirPantalla(pid, ef[pid])), e.pantallas);
    /** @type {Record<string, any>} */ const avisos = {};
    for (const pid of res.visitadas) { const a = m.avisos(pid, ef[pid]); if (a.length) avisos[pid] = a; }
    assert.deepEqual(avisos, e.avisos);
    assert.deepEqual(Object.fromEntries(Object.keys(r).map((k) => [k, m.pantallaDe(k)])), e.pantalla_de);
    assert.equal(m.primera(r).pantalla ?? null, e.primera);
  });
}

test('R101.2: volver a la rama original muestra lo que se había contestado', () => {
  const nav = c101.navegacion;
  const m = motor(nav);
  const almacen = { ...nav.inicio };
  /** @type {string[]} */ const pila = [];
  /** @type {(string|null)[]} */ const pantallas = [];
  let pid = nav.pantalla;
  for (const paso of nav.pasos) {
    if (paso.atras) {
      pid = /** @type {string} */ (pila.pop());
    } else {
      Object.assign(almacen, paso.responder);
      const ef = m.calcularFormulas(pid, m.enRecorrido(pid, almacen));
      Object.assign(almacen, m.dePantalla(pid, ef));
      pila.push(pid);
      pid = m.siguiente(pid, ef).pantalla;
    }
    pantallas.push(pid);
  }
  assert.deepEqual(pantallas, nav.esperado.pantallas);
  assert.deepEqual(almacen, nav.esperado.almacen);
  const ef = m.enRecorrido(pid, almacen);
  assert.deepEqual(ef, nav.esperado.en_recorrido);
  // La pantalla de P_APP se pinta con la opción 1 marcada.
  const html = m.preguntas(pid, ef).map((q) => htmlPregunta(m, q, ef)).join('');
  assert.match(html, /value="1"[^>]*checked/);
});

test('R101.1: con P_APP = 1 guardada y P_WEB = 3 no se visita S_GRILLA (la prueba del pedido)', () => {
  const m = new Motor(defs.satisfaccion_grilla, {}, 11);
  const r = { F1: '1', EDAD: 40, P_SUC: '2', CANALES: ['2'], P_WEB: '3', P_APP: '1', 'G.a': '1', 'G.b': '2' };
  const res = m.recorrer(r);
  assert.deepEqual(res.visitadas, ['S_FILTRO', 'S_SUC', 'S_WEB', 'S_CANALES', 'S_CIERRE']);
  assert.equal(res.fin, 3);
  assert.deepEqual(m.fueraDeRecorrido(r, res.visitadas), ['G.a', 'G.b', 'P_APP']);
});

test('R101.1: enRecorrido sin pantalla devuelve solo lo libre; dePantalla solo lo propio', () => {
  const m = new Motor(defs.satisfaccion_grilla, {}, 11);
  const r = { F1: '1', EDAD: 40, P_SUC: '2', P_WEB: '3', P_APP: '1', __nota: 'libre', CANALES: ['2'] };
  assert.deepEqual(m.enRecorrido(null, r), { __nota: 'libre' });
  assert.deepEqual(m.enRecorrido('S_WEB', r), { __nota: 'libre', F1: '1', EDAD: 40, P_SUC: '2', P_WEB: '3' });
  assert.deepEqual(m.dePantalla('S_GRILLA', { 'G.a': '1', 'G.b': '2', P_APP: '1' }), { 'G.a': '1', 'G.b': '2' });
  assert.equal(m.pantallaDe('__nota'), null);
  assert.equal(m.pantallaDe('CANALES.otro'), 'S_CANALES');
});
