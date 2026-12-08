// Corre las baterías compartidas contra la implementación JS del navegador.
// La misma batería corre contra Python en tests/test_compartidos.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { evaluar } from '../../web/js/expresiones.js';
import { Motor, barajar } from '../../web/js/motor.js';

const raiz = new URL('../../', import.meta.url);
const leer = (p) => JSON.parse(readFileSync(new URL(p, raiz), 'utf8'));

const expr = leer('tests/compartidos/expresiones.json');
for (const [i, c] of expr.casos.entries()) {
  test(`expresión #${i} ${c.nota ?? JSON.stringify(c.expr)}`, () => {
    const { respuestas, ficha } = expr.contexto;
    if (c.error) {
      assert.throws(() => evaluar(c.expr, respuestas, ficha));
    } else {
      assert.deepEqual(evaluar(c.expr, respuestas, ficha), c.esperado);
    }
  });
}

const cq = leer('tests/compartidos/cuestionario.json');
const def = leer(cq.definicion);
for (const c of cq.casos) {
  test(`motor: ${c.nombre}`, () => {
    const m = new Motor(def, cq.guia, c.semilla, cq.guia_textos);
    const sinTextos = new Motor(def, cq.guia, c.semilla);
    /** @param {string} id */
    const preg = (id) => def.bloques.flatMap((/** @type {any} */ b) => b.pantallas).flatMap((/** @type {any} */ p) => p.preguntas).find((/** @type {any} */ q) => q.id === id);
    const res = m.recorrer(c.respuestas);
    delete res.respuestas;
    assert.deepEqual(res.visitadas, c.esperado.visitadas);
    assert.deepEqual(res.fin, c.esperado.fin);
    assert.deepEqual(res.errores, c.esperado.errores);
    assert.deepEqual(m.secuencia, c.esperado.secuencia);
    assert.deepEqual(m.opciones(def.bloques[1].pantallas[0].preguntas[0], {}).map((o) => o.codigo), c.esperado.opciones_P_SUC);
    assert.equal(m.texto(cq.texto, c.respuestas), c.esperado.texto_canales);
    // C13: el reemplazo llega a todos los textos, igual que en Python.
    assert.equal(m.texto(def.presentacion.texto, c.respuestas), c.esperado.presentacion);
    assert.equal(m.texto(def.presentacion.ayuda, c.respuestas), c.esperado.ayuda);
    assert.deepEqual(m.opciones(preg('CANALES'), c.respuestas).map((/** @type {any} */ o) => o.texto), c.esperado.opciones_CANALES);
    assert.deepEqual(m.filas(preg('G'), c.respuestas).map((/** @type {any} */ f) => f.texto), c.esperado.filas_G);
    assert.equal(m.texto(cq.texto_raro, c.respuestas), c.esperado.texto_raro);
    assert.equal(sinTextos.texto(cq.texto_raro, c.respuestas), c.esperado.texto_raro_sin_textos);
    assert.equal(m.primera(c.respuestas).pantalla ?? null, c.esperado.primera);
  });
}
for (const b of cq.barajar) {
  test(`barajar ${b.semilla} ${b.clave}`, () => {
    assert.deepEqual(barajar([...Array(10).keys()], b.semilla, b.clave), b.orden);
  });
}
