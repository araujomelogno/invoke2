// C34, C35, C45 y C48: el editor de cuestionarios sin DOM (web/js/editor_modelo.js).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  Historial, aplicarCampos, camposDe, comparar, condicionAplicada, crudosDe, duplicar, importarOpciones, mover, origenesPosibles,
  propiedadesUsadas, quienCita, referenciasAdelante, renombrar, traer, ubicarPantalla, ubicarPregunta,
} from '../../web/js/editor_modelo.js';
import { aArbol, desdeArbol, leer, operandos } from '../../web/js/condiciones.js';

const leerJson = (/** @type {string} */ f) => JSON.parse(readFileSync(new URL(`../compartidos/${f}`, import.meta.url), 'utf8'));
const DEFS = leerJson('definiciones_c34_c53.json');
/** Todos los cuestionarios de tests/compartidos/ (R34.5). */
const ejemplo = leerJson('cuestionario.json').definicion;
const TODOS = { cuestionario: typeof ejemplo === 'string' ? JSON.parse(readFileSync(new URL(`../../${ejemplo}`, import.meta.url), 'utf8')) : ejemplo,
  avanzado: DEFS.avanzado, azar: DEFS.azar, total_columna: DEFS.total_columna };

/** Lo que el armador haría con una condición sin tocarla. @param {unknown} e */
const normalizar = (e) => { const m = desdeArbol(e); return m ? aArbol(m) : e; };

/**
 * R34.5: abre cada elemento, «pulsa Aplicar» sin tocar nada y devuelve el documento resultante. Los
 * campos simples pasan por lo que mostraría el formulario; las condiciones por el armador; las
 * listas (opciones, filas, columnas, reglas, validaciones) por su editor, que edita copias de los
 * objetos originales.
 * @param {any} def
 */
function aplicarTodo(def) {
  const d = structuredClone(def);
  const cond = (/** @type {any} */ obj, /** @type {string} */ k) => {
    const nueva = condicionAplicada(obj[k], normalizar(obj[k]) ?? undefined, normalizar);
    if (nueva === undefined) delete obj[k]; else obj[k] = nueva;
  };
  const lista = (/** @type {any} */ obj, /** @type {string} */ k) => { if (obj[k]) obj[k] = obj[k].map((/** @type {any} */ x) => { const y = { ...x }; if ('mostrar_si' in y) cond(y, 'mostrar_si'); if ('si' in y) cond(y, 'si'); return y; }); };
  const raiz = aplicarCampos(d, camposDe('cuestionario', d), crudosDe(camposDe('cuestionario', d), d));
  raiz.bloques = raiz.bloques.map((/** @type {any} */ b0) => {
    const b = aplicarCampos(b0, camposDe('bloque', b0), crudosDe(camposDe('bloque', b0), b0));
    cond(b, 'mostrar_si');
    b.pantallas = b.pantallas.map((/** @type {any} */ p0) => {
      const p = aplicarCampos(p0, camposDe('pantalla', p0), crudosDe(camposDe('pantalla', p0), p0));
      cond(p, 'mostrar_si'); lista(p, 'siguiente'); lista(p, 'validaciones');
      p.preguntas = p.preguntas.map((/** @type {any} */ q0) => {
        const q = aplicarCampos(q0, camposDe('pregunta', q0), crudosDe(camposDe('pregunta', q0), q0));
        cond(q, 'mostrar_si'); lista(q, 'opciones'); lista(q, 'filas');
        if (q.columnas) q.columnas = q.columnas.map((/** @type {any} */ c0) => { const c = aplicarCampos(c0, camposDe('columna', c0), crudosDe(camposDe('columna', c0), c0)); cond(c, 'mostrar_si'); lista(c, 'opciones'); return c; });
        return q;
      });
      return p;
    });
    return b;
  });
  return raiz;
}

for (const [nombre, def] of Object.entries(TODOS)) {
  test(`R34.5: Aplicar en cada elemento de «${nombre}» sin tocar nada deja el JSON idéntico`, () => {
    assert.deepEqual(aplicarTodo(def), def);
    assert.equal(JSON.stringify(aplicarTodo(def)), JSON.stringify(def), 'también el orden de las claves');
  });
}

test('R34.1: cambiar el texto de una opción conserva su mostrar_si y su ir_a; un campo desconocido queda', () => {
  const q = { id: 'P1', tipo: 'simple', texto: 'Hola', raro: { x: 1 }, opciones: [{ codigo: '1', texto: 'Sí', mostrar_si: { var: 'X' }, ir_a: 'S9' }] };
  const campos = camposDe('pregunta', q);
  const nuevo = aplicarCampos(q, campos, { ...crudosDe(campos, q), texto: 'Chau' });
  assert.equal(nuevo.texto, 'Chau');
  assert.deepEqual(nuevo.raro, { x: 1 });
  assert.deepEqual(nuevo.opciones, q.opciones);
  // Vaciar un campo opcional lo saca; desmarcar «obligatoria» escribe false; volver a marcarla, nada.
  const sinAyuda = aplicarCampos({ ...q, ayuda: 'x' }, campos, { ...crudosDe(campos, { ...q, ayuda: 'x' }), ayuda: '' });
  assert.equal('ayuda' in sinAyuda, false);
  const opcional = aplicarCampos(q, campos, { ...crudosDe(campos, q), obligatoria: false });
  assert.equal(opcional.obligatoria, false);
  assert.equal('obligatoria' in aplicarCampos(opcional, campos, { ...crudosDe(campos, opcional), obligatoria: true }), false);
  assert.throws(() => aplicarCampos(q, campos, { ...crudosDe(campos, q), id: ' ' }), /no puede quedar vacío/);
});

test('R35.4: renombrar una pregunta reescribe condiciones, flujos, validaciones, fórmulas, textos y orígenes', () => {
  const d = renombrar(DEFS.avanzado, 'pregunta', 'P4', 'MARCAS');
  const s = JSON.stringify(d);
  assert.doesNotMatch(s, /"P4"|\{P4[.}]|"var":"P4"/);
  assert.equal(ubicarPregunta(d, 'MARCAS')?.q.tipo, 'multiple');
  assert.equal(ubicarPregunta(d, 'P5')?.q.opciones_desde.pregunta, 'MARCAS');
  assert.equal(d.bloques[1].repetir.por, 'MARCAS');
  assert.equal(ubicarPantalla(d, 'S3')?.p.texto, 'Prefiere entre {MARCAS.texto}');
  assert.equal(ubicarPregunta(d, 'G')?.q.filas_desde.pregunta, 'MARCAS');
  // Las vueltas: {P6[1]} pasa a {SAT[1]}.
  const d2 = renombrar(DEFS.avanzado, 'pregunta', 'P6', 'SAT');
  assert.match(ubicarPantalla(d2, 'S9')?.p.texto, /A=\{SAT\[1\]\} \(\{SAT\[1\]\.texto\}\), C=\{SAT\[3\]\}/);
  assert.deepEqual(ubicarPregunta(d2, 'F6')?.q.expresion, { op: '*', args: [{ var: 'SAT' }, 10] });
  // Una pantalla: los saltos que la nombran.
  const d3 = renombrar(DEFS.avanzado, 'pantalla', 'S8', 'S_FINAL');
  assert.equal(ubicarPantalla(d3, 'S6')?.p.siguiente[0].ir_a, 'S_FINAL');
  assert.throws(() => renombrar(DEFS.avanzado, 'pregunta', 'P4', 'P5'), /ya existe/);
  assert.throws(() => renombrar(DEFS.avanzado, 'pregunta', 'P4', '1X'), /identificador/);
});

test('R35.2: duplicar una pantalla con una validación que cruza dos de sus preguntas cruza las copias', () => {
  const def = { formato: 1, id: 'x', nombre: 'x', bloques: [{ id: 'B1', pantallas: [{ id: 'S1', preguntas: [
    { id: 'P5', tipo: 'numero' }, { id: 'P6', tipo: 'numero', texto: 'Antes dijo {P5} y {EXT}' }],
  validaciones: [{ si: { op: '>', args: [{ var: 'P6' }, { var: 'P5' }] }, error: 'P6 no puede superar P5' }, { si: { op: '>', args: [{ var: 'EXT' }, 1] }, error: 'x' }] },
  { id: 'S2', preguntas: [{ id: 'EXT', tipo: 'numero' }] }] }] };
  const r = duplicar(def, 'pantalla', 'S1');
  assert.equal(r.id, 'S1_2');
  const copia = ubicarPantalla(r.def, 'S1_2')?.p;
  assert.deepEqual(copia.preguntas.map((/** @type {any} */ q) => q.id), ['P5_2', 'P6_2']);
  assert.deepEqual(copia.validaciones[0].si, { op: '>', args: [{ var: 'P6_2' }, { var: 'P5_2' }] });
  // Lo que apunta afuera queda como está.
  assert.deepEqual(copia.validaciones[1].si, { op: '>', args: [{ var: 'EXT' }, 1] });
  assert.equal(copia.preguntas[1].texto, 'Antes dijo {P5_2} y {EXT}');
  // El original no cambió y la copia va justo después.
  assert.deepEqual(r.def.bloques[0].pantallas.map((/** @type {any} */ p) => p.id), ['S1', 'S1_2', 'S2']);
  assert.deepEqual(ubicarPantalla(r.def, 'S1')?.p, def.bloques[0].pantallas[0]);
  // Duplicar otra vez: el siguiente libre.
  assert.equal(duplicar(r.def, 'pregunta', 'P5').id, 'P5_3');
  assert.equal(duplicar(def, 'bloque', 'B1').id, 'B1_2');
});

test('R35.1: mover preguntas, pantallas y bloques', () => {
  let d = mover(DEFS.avanzado, 'pregunta', 'LOC', { delta: -1 });
  assert.deepEqual(ubicarPantalla(d, 'S1')?.p.preguntas.map((/** @type {any} */ q) => q.id), ['CIUDAD', 'LOC', 'DEPTO']);
  d = mover(DEFS.avanzado, 'pregunta', 'EDAD', { destino: 'S2', indice: 0 });
  assert.deepEqual(ubicarPantalla(d, 'S2')?.p.preguntas.map((/** @type {any} */ q) => q.id), ['EDAD', 'P4']);
  d = mover(DEFS.avanzado, 'pantalla', 'S9', { destino: 'B1' });
  assert.equal(ubicarPantalla(d, 'S9')?.b.id, 'B1');
  d = mover(DEFS.avanzado, 'bloque', 'B3', { delta: -1 });
  assert.deepEqual(d.bloques.map((/** @type {any} */ b) => b.id), ['B1', 'B3', 'B2']);
  // Subir el primero no hace nada.
  assert.deepEqual(mover(DEFS.avanzado, 'bloque', 'B1', { delta: -1 }), DEFS.avanzado);
});

test('R35.5: borrar algo citado muestra quién lo cita', () => {
  const quien = quienCita(DEFS.avanzado, { variable: 'P4' });
  const lugares = quien.map((x) => `${x.lugar} · ${x.campo}`);
  assert.ok(lugares.includes('Pantalla S3 · Texto'), lugares.join(' | '));
  assert.ok(lugares.includes('Pregunta P5 · Opciones de otra pregunta'));
  assert.ok(lugares.includes('Bloque B2 · Repetir'));
  assert.ok(lugares.includes('Pregunta G · Filas de otra pregunta'));
  assert.deepEqual(quienCita(DEFS.avanzado, { pantalla: 'S8' }).map((x) => x.lugar), ['Pantalla S6, regla 1']);
  assert.deepEqual(quienCita(DEFS.avanzado, { variable: 'APODO' }), []);
});

test('R35.6: una condición que usa una respuesta posterior se avisa', () => {
  const d = mover(DEFS.avanzado, 'pantalla', 'S4', { destino: 'B3' });
  const avisos = referenciasAdelante(d);
  assert.deepEqual(avisos, ['Pregunta T, columna trab usa EDAD, que se pregunta después', 'Pregunta T (cantidad de filas) usa NPERS, que se pregunta después']);
  assert.deepEqual(referenciasAdelante(TODOS.cuestionario), []);
});

test('R35.3: deshacer y rehacer, con más de 50 pasos', () => {
  const h = new Historial();
  let doc = { n: 0 };
  for (let i = 1; i <= 60; i++) { h.registrar(doc); doc = { n: i }; }
  for (let i = 0; i < 55; i++) doc = h.deshacer(doc);
  assert.deepEqual(doc, { n: 5 });
  doc = h.rehacer(doc);
  assert.deepEqual(doc, { n: 6 });
  h.registrar(doc); doc = { n: 99 };
  assert.equal(h.puedeRehacer, false, 'un cambio nuevo corta lo que se podía rehacer');
});

test('R37.3: el origen es una simple o múltiple anterior, fuera de un bloque que se repite', () => {
  assert.deepEqual(origenesPosibles(DEFS.avanzado, 'P5').map((q) => q.id), ['CIUDAD', 'DEPTO', 'LOC', 'P4']);
  assert.deepEqual(origenesPosibles(DEFS.avanzado, 'LOC', { mismaPantalla: true, tipos: ['simple'] }).map((q) => q.id), ['CIUDAD', 'DEPTO']);
  assert.ok(!origenesPosibles(DEFS.avanzado, 'RK').some((q) => q.id === 'P6'));
});

test('R48.3: pegar opciones desde Excel o un CSV', () => {
  const actuales = [{ codigo: '1', texto: 'Montevideo', mostrar_si: { var: 'X' } }];
  const r = importarOpciones(actuales, 'codigo;texto;padre\n1;Montevideo (capital);A\n2\tCanelones\tA\n3;Paysandú;Z\n2;Repetida\n;sin código\n4;\n', { padres: new Set(['A', 'B']) });
  assert.equal(r.agregadas, 1);
  assert.equal(r.reemplazadas, 1);
  assert.deepEqual(r.errores.map((e) => e.linea), [4, 5, 6, 7]);
  assert.match(r.errores[0].error, /padre Z/);
  assert.match(r.errores[1].error, /repetido/);
  assert.deepEqual(r.opciones, [{ codigo: '1', texto: 'Montevideo (capital)', mostrar_si: { var: 'X' }, padre: 'A' }, { codigo: '2', texto: 'Canelones', padre: 'A' }]);
  assert.equal(importarOpciones([], 'a,Uno\nb,Dos').agregadas, 2);
});

test('R45.1: cambiar una sola opción entre dos versiones muestra exactamente ese cambio', () => {
  const ops = operandos(DEFS.avanzado, []);
  const leerCond = (/** @type {unknown} */ e) => { const m = desdeArbol(e); return m ? leer(m, ops) : JSON.stringify(e); };
  const v4 = structuredClone(DEFS.avanzado);
  ubicarPregunta(v4, 'P4').q.opciones[1].texto = 'Marca Bis';
  const r = comparar(DEFS.avanzado, v4, leerCond);
  assert.deepEqual(r, [{ tipo: 'cambiado', elemento: 'pregunta', id: 'P4', donde: 'S2', cambios: [{ campo: 'opción 2: texto', antes: 'Marca B', despues: 'Marca Bis' }] }]);
  assert.deepEqual(comparar(DEFS.avanzado, DEFS.avanzado, leerCond), []);
  // Agregado, quitado, movido y una condición, leída en castellano.
  const v5 = mover(renombrar(DEFS.avanzado, 'pregunta', 'APODO', 'ALIAS'), 'pregunta', 'EDAD', { destino: 'S2' });
  ubicarPantalla(v5, 'S5').p.mostrar_si = { rama: 'A' };
  const tipos = comparar(DEFS.avanzado, v5, leerCond).map((x) => `${x.tipo} ${x.elemento} ${x.id}`);
  assert.ok(tipos.includes('quitado pregunta APODO') && tipos.includes('agregado pregunta ALIAS') && tipos.includes('movido pregunta EDAD'), tipos.join(' | '));
  const s5 = comparar(DEFS.avanzado, v5, leerCond).find((x) => x.id === 'S5');
  assert.deepEqual(s5?.cambios, [{ campo: 'mostrar_si', antes: 'la rama es B', despues: 'la rama es A' }]);
});

test('R41.1: traer el bloque sociodemográfico a un cuestionario que ya tiene EDAD deja EDAD_2 y sus condiciones apuntan a EDAD_2', () => {
  const socio = { id: 'SOCIO', pantallas: [{ id: 'S_EDAD', preguntas: [{ id: 'EDAD', tipo: 'numero', minimo: 0, maximo: 120 }] },
    { id: 'S_TRAB', mostrar_si: { op: '>=', args: [{ var: 'EDAD' }, 18] }, texto: 'Con {EDAD} años y {guia.nombre}', preguntas: [
      { id: 'TRABAJA', tipo: 'simple', opciones: [{ codigo: '1', texto: 'Sí' }, { codigo: '2', texto: 'No' }], mostrar_si: { op: '==', args: [{ var: 'SEXO' }, '1'] } }],
    siguiente: [{ si: { op: '==', args: [{ var: 'TRABAJA' }, '2'] }, ir_a: 'S_CIERRE' }] }] };
  const r = traer(DEFS.avanzado, [{ tipo: 'bloque', definicion: socio }]);
  const b = r.def.bloques[r.def.bloques.length - 1];
  assert.equal(b.id, 'SOCIO');
  assert.equal(b.pantallas[0].preguntas[0].id, 'EDAD_2');
  assert.deepEqual(b.pantallas[1].mostrar_si, { op: '>=', args: [{ var: 'EDAD_2' }, 18] });
  assert.equal(b.pantallas[1].texto, 'Con {EDAD_2} años y {guia.nombre}');
  assert.deepEqual(r.renombrados, { EDAD: 'EDAD_2' });
  // Lo que no se trajo queda roto y se lista: SEXO y la pantalla S_CIERRE.
  assert.deepEqual(r.rotas, ['SEXO', 'S_CIERRE']);
  assert.deepEqual(propiedadesUsadas(socio), ['nombre']);
  // El original no cambió (lo traído se copia, no se vincula).
  assert.equal(socio.pantallas[0].preguntas[0].id, 'EDAD');
  // Una pregunta suelta va a la pantalla elegida.
  const r2 = traer(DEFS.avanzado, [{ tipo: 'pregunta', definicion: { id: 'NUEVA', tipo: 'texto' } }], { pantalla: 'S2' });
  assert.deepEqual(ubicarPantalla(r2.def, 'S2')?.p.preguntas.map((/** @type {any} */ q) => q.id), ['P4', 'NUEVA']);
});
