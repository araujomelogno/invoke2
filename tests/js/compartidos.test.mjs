// Corre las baterías compartidas contra la implementación JS del navegador.
// La misma batería corre contra Python en tests/test_compartidos.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { evaluar } from '../../web/js/expresiones.js';
import { Motor, barajar, rotar } from '../../web/js/motor.js';

const raiz = new URL('../../', import.meta.url);
const leer = (p) => JSON.parse(readFileSync(new URL(p, raiz), 'utf8'));

const expr = leer('tests/compartidos/expresiones.json');
for (const [i, c] of expr.casos.entries()) {
  test(`expresión #${i} ${c.nota ?? JSON.stringify(c.expr)}`, () => {
    const { guia } = expr.contexto;
    const respuestas = { ...expr.contexto.respuestas, ...(c.respuestas ?? {}) };
    if (c.error) {
      assert.throws(() => evaluar(c.expr, respuestas, guia, c.contexto));
    } else {
      assert.deepEqual(evaluar(c.expr, respuestas, guia, c.contexto), c.esperado);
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
// C84, R84.5: el corrimiento cíclico, igual que en Python.
for (const r of cq.rotar) {
  test(`rotar ${r.indice}`, () => {
    assert.deepEqual(rotar([...Array(10).keys()], r.indice, (x) => x === 0 || x === 9), r.orden);
  });
}

// C34 a C53: lo nuevo del motor (vueltas, listas desde otra pregunta, avisos, aleatorización, ranking,
// suma, tabla, precarga y cascada). La salida la calcula Python; JS tiene que dar exactamente lo mismo.
const c2 = leer('tests/compartidos/motor_c34_c53.json');
const defs2 = leer(c2.definiciones);
for (const c of c2.casos) {
  test(`motor C34-C53: ${c.nombre}`, () => {
    const m = new Motor(defs2[c.def], c2.guia, c.semilla, c2.guia_textos, c.rotacion ?? null);
    const res = m.recorrer(c.respuestas);
    const e = c.esperado;
    assert.deepEqual(res.visitadas, e.visitadas);
    assert.deepEqual(res.fin, e.fin);
    assert.deepEqual(res.errores, e.errores);
    assert.deepEqual(res.respuestas, e.respuestas);
    const r = res.respuestas;
    assert.deepEqual(m.secuencia, e.secuencia);
    assert.deepEqual(m.secuenciaDe(r), e.secuencia_de);
    assert.deepEqual(res.visitadas.map((pid) => m.describirPantalla(pid, r)), e.pantallas);
    /** @type {Record<string, any>} */ const avisos = {};
    for (const pid of res.visitadas) { const a = m.avisos(pid, r); if (a.length) avisos[pid] = a; }
    assert.deepEqual(avisos, e.avisos);
    assert.equal(m.rama, e.rama);
    assert.deepEqual(m.fueraDeRecorrido(c.respuestas, res.visitadas), e.fuera_de_recorrido);
  });
}
test('C42: la rama de cada semilla es la misma que en Python', () => {
  assert.deepEqual([...Array(c2.ramas.length).keys()].map((s) => new Motor(defs2.avanzado, {}, s).rama), c2.ramas);
});

// C51: el formato del texto, gemelo de invoke/dominio/formato.py.
import { contarPalabras, marcar, sinMarcas } from '../../web/js/formato.js';
for (const c of leer('tests/compartidos/formato.json').casos) {
  test(`formato: ${JSON.stringify(c.texto)}`, () => {
    assert.equal(marcar(c.texto), c.html);
    assert.equal(sinMarcas(c.texto), c.plano);
    // C83, R83.2: lo que cuenta la duración estimada.
    if ('palabras' in c) assert.equal(contarPalabras(sinMarcas(c.texto)), c.palabras);
  });
}

// C40: el simulador gemelo da exactamente la misma salida que Python (respuestas incluidas).
import { simular } from '../../web/js/simulador.js';
const sim = leer('tests/compartidos/simulacion.json');
const defsAvanzadas = leer('tests/compartidos/definiciones_c34_c53.json');
const defsSim = { ...defsAvanzadas, ...leer('tests/compartidos/definiciones_c58.json') };
for (const c of sim.casos) {
  test(`simulación: ${c.nombre}`, () => {
    const d = c.definicion.endsWith('.json') ? leer(c.definicion) : defsSim[c.definicion];
    const r = simular(d, { n: c.n, semilla: c.semilla, fijadas: c.fijadas, guia: c.guia });
    assert.deepEqual(JSON.parse(JSON.stringify(r)), c.esperado);
  });
}

// R39.2: la lectura en castellano del armador es la misma que la del documento (invoke/dominio/lectura.py).
import { desdeArbol, leer as leerCondicion, operandos as operandosDe } from '../../web/js/condiciones.js';
const lect = leer('tests/compartidos/lectura.json');
const defsLectura = { satisfaccion: leer('schemas/ejemplos/satisfaccion_clientes.json'), ...defsAvanzadas };
for (const [i, c] of lect.casos.entries()) {
  test(`lectura #${i} (${c.definicion}): ${c.esperado.slice(0, 60)}`, () => {
    const ops = operandosDe(defsLectura[c.definicion], lect.catalogo);
    const t = desdeArbol(c.expr);
    assert.equal(t ? leerCondicion(t, ops) : JSON.stringify(c.expr), c.esperado);
  });
}

// C82 (R82.2): «Comparar con…» y el anexo del documento (invoke/dominio/comparar.py) dicen lo mismo.
import { lectorCondiciones } from '../../web/js/condiciones.js';
import { comparar, encabezadoCambio, textoDiferencias } from '../../web/js/editor_modelo.js';
const cmp = leer('tests/compartidos/comparar.json');
for (const c of cmp.casos) {
  test(`comparar: ${c.nombre}`, () => {
    const r = comparar(defsLectura[c.a], c.b, lectorCondiciones(operandosDe(c.b, cmp.catalogo)));
    assert.deepEqual(JSON.parse(JSON.stringify(r)), c.esperado);
    assert.deepEqual(r.map(encabezadoCambio), c.encabezados);
    assert.equal(textoDiferencias(r.length), c.resumen);
  });
}

// C58: las propiedades de guía que usa un cuestionario, igual que claves_guia (Python).
import { clavesGuia } from '../../web/js/guia-simulada.js';
const claves = leer('tests/compartidos/claves_guia.json');
for (const c of claves.casos) {
  test(`claves de guía: ${c.definicion}`, () => {
    const d = c.definicion.endsWith('.json') ? leer(c.definicion) : defsSim[c.definicion];
    assert.deepEqual(clavesGuia(d), c.esperado);
  });
}

// C98 (criterio 38): la pregunta oculta no se muestra y no corre nada suyo; lo mismo que Python.
import { ocultasReferenciadas } from '../../web/js/editor_modelo.js';
const oculta = leer('tests/compartidos/oculta.json');
for (const c of oculta.casos) {
  test(`oculta: ${c.nombre}`, () => {
    const m = new Motor(oculta.definicion, {}, c.semilla);
    const res = m.recorrer(c.respuestas);
    const e = c.esperado;
    assert.deepEqual(res.visitadas, e.visitadas);
    assert.deepEqual(res.fin, e.fin);
    assert.deepEqual(res.errores, e.errores);
    assert.deepEqual(res.respuestas, e.respuestas);
    const r = res.respuestas;
    assert.deepEqual(m.secuencia, e.secuencia);
    assert.deepEqual(m.secuenciaDe(r), e.secuencia_de);
    assert.deepEqual(res.visitadas.map((pid) => m.describirPantalla(pid, r)), e.pantallas);
    assert.deepEqual(m.fueraDeRecorrido(c.respuestas, res.visitadas), e.fuera_de_recorrido);
  });
}
/** @param {{pregunta: string, fuente: string, desde: string|null}[]} usos */
const normalizarUsos = (usos) => [...new Set(usos.map((u) => JSON.stringify([u.pregunta, u.fuente, u.desde ?? ''])))].sort().map((x) => JSON.parse(x));
for (const c of oculta.referencias) {
  test(`oculta (referencias): ${c.nombre}`, () => {
    assert.deepEqual(normalizarUsos(ocultasReferenciadas(c.definicion)), c.esperado);
  });
}
test('oculta (referencias): las cuotas activas', () => {
  const c = oculta.cuotas;
  assert.deepEqual(normalizarUsos(ocultasReferenciadas(c.definicion, c.cuotas)), c.esperado);
});

// C95 (criterios 30 y 31): si una pantalla puede tener avance automático; lo mismo que motivo_sin_avance.
import { MOTIVOS as MOTIVOS_AVANCE, motivoSinAvance } from '../../web/js/avance.js';
const avance = leer('tests/compartidos/avance.json');
for (const c of avance.casos) {
  test(`avance: ${c.nombre}`, () => { assert.equal(motivoSinAvance(c.pantalla), c.motivo); });
}
test('avance: los textos de los motivos son los de Python', () => { assert.deepEqual({ ...MOTIVOS_AVANCE }, avance.motivos); });
