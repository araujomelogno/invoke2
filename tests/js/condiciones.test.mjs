// C14: el armador de condiciones sin DOM (web/js/condiciones.js).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  OPERADORES_ARMADOR, OPERADORES_POR_TIPO, aArbol, condicionNueva, desdeArbol, grupoVacio, incompletas, leer, momento, operandos,
} from '../../web/js/condiciones.js';
import { evaluar, verdadero } from '../../web/js/expresiones.js';

const DEF = {
  bloques: [{ id: 'B', pantallas: [{ id: 'S1', preguntas: [
    { id: 'SEXO', tipo: 'simple', opciones: [{ codigo: '1', texto: 'Hombre' }, { codigo: '2', texto: 'Mujer' }] },
    { id: 'CANALES', tipo: 'multiple', opciones: [{ codigo: '1', texto: 'Sucursal' }, { codigo: '2', texto: 'Web' }, { codigo: '9', texto: 'Otro', otro: true }] },
    { id: 'EDAD', tipo: 'numero' },
    { id: 'G', tipo: 'grilla', opciones: [{ codigo: '1', texto: 'Sí' }, { codigo: '2', texto: 'No' }], filas: [{ codigo: 'a', texto: 'Rápido' }] },
    { id: 'COMENT', tipo: 'texto' },
  ] }] }],
};
const CATALOGO = [
  { clave: 'segmento', etiqueta: 'Segmento', tipo: 'categorica', activa: true,
    categorias: [{ clave: 'premium', etiqueta: 'Premium' }, { clave: 'privado', etiqueta: 'Privado' }, { clave: 'viejo', etiqueta: 'Viejo', activa: false }] },
  { clave: 'departamento', etiqueta: 'departamento', tipo: 'categorica', activa: true,
    categorias: [{ clave: 'mvd', etiqueta: 'Montevideo' }, { clave: 'can', etiqueta: 'Canelones' }, { clave: 'mal', etiqueta: 'Maldonado' }] },
  { clave: 'edad', etiqueta: 'edad', tipo: 'numerica', activa: true, categorias: [] },
  { clave: 'apagada', etiqueta: 'Apagada', tipo: 'texto', activa: false, categorias: [] },
];
const OPS = operandos(DEF, CATALOGO);
const op = (/** @type {string} */ k) => OPS.find((o) => o.clave === k);

/** «mujeres de 18 a 29, y que no sean (de Montevideo o Canelones, o clientes por web)» */
function modeloEjemplo() {
  const raiz = grupoVacio(true);
  raiz.hijos.push({ ...condicionNueva(op('SEXO')), valores: ['2'] });
  raiz.hijos.push({ tipo: 'cond', operando: { guia: 'edad' }, op: 'entre', valores: [18, 29] });
  raiz.hijos.push({ tipo: 'grupo', conector: 'or', negado: true, hijos: [
    { tipo: 'cond', operando: { guia: 'departamento' }, op: 'in', valores: ['mvd', 'can'] },
    { tipo: 'cond', operando: { var: 'CANALES' }, op: 'contiene', valores: ['2'] },
  ] });
  return raiz;
}

test('operandos: preguntas, filas de grilla, «otro», catálogo activo y reservadas', () => {
  assert.deepEqual(OPS.map((o) => [o.clave, o.tipo, o.origen]), [
    ['SEXO', 'categorica', 'pregunta'], ['CANALES', 'multiple', 'pregunta'], ['CANALES.otro', 'texto', 'pregunta'],
    ['EDAD', 'numerica', 'pregunta'], ['G.a', 'categorica', 'pregunta'], ['COMENT', 'texto', 'pregunta'],
    ['segmento', 'categorica', 'guia'], ['departamento', 'categorica', 'guia'], ['edad', 'numerica', 'guia'],
    ['estrato', 'texto', 'reservada'], ['area', 'texto', 'reservada'],
  ]);
  assert.deepEqual(op('segmento').opciones, [{ valor: 'premium', etiqueta: 'Premium' }, { valor: 'privado', etiqueta: 'Privado' }],
    'una categoría desactivada no se ofrece');
  assert.deepEqual(op('SEXO').ref, { var: 'SEXO' });
  assert.deepEqual(op('segmento').ref, { guia: 'segmento' });
});

test('«mostrar solo si segmento es Privado» se arma eligiendo propiedad y categoría', () => {
  const raiz = grupoVacio(true);
  const c = condicionNueva(op('segmento'));
  assert.equal(c.op, '==');
  c.valores = ['privado'];
  raiz.hijos.push(c);
  const expr = aArbol(raiz);
  assert.deepEqual(expr, { op: '==', args: [{ guia: 'segmento' }, 'privado'] }, 'una sola condición se escribe sola, sin grupo');
  assert.equal(leer(raiz, OPS), 'Segmento es Privado');
  assert.equal(verdadero(evaluar(expr, {}, { segmento: 'privado' })), true);
  assert.equal(verdadero(evaluar(expr, {}, { segmento: 'premium' })), false);
});

test('un grupo O negado dentro de un grupo Y: ida y vuelta idéntica y lectura en castellano', () => {
  const m = modeloEjemplo();
  const expr = aArbol(m);
  assert.deepEqual(expr, { op: 'and', args: [
    { op: '==', args: [{ var: 'SEXO' }, '2'] },
    { op: 'entre', args: [{ guia: 'edad' }, 18, 29] },
    { op: 'not', args: [{ op: 'or', args: [
      { op: 'in', args: [{ guia: 'departamento' }, 'mvd', 'can'] },
      { op: 'contiene', args: [{ var: 'CANALES' }, '2'] }] }] }] });
  const vuelta = desdeArbol(JSON.parse(JSON.stringify(expr)));
  assert.deepEqual(vuelta, m, 'se reabre idéntico');
  assert.deepEqual(aArbol(/** @type {any} */ (vuelta)), expr);
  assert.equal(leer(m, OPS), 'SEXO es Mujer y edad entre 18 y 29 y no (departamento es alguna de Montevideo, Canelones o CANALES contiene Web)');
  assert.equal(leer(m, OPS, { html: true }),
    'SEXO es Mujer <b>y</b> edad entre 18 y 29 <b>y</b> <b>no</b> (departamento es alguna de Montevideo, Canelones <b>o</b> CANALES contiene Web)');
  // Y evalúa como se lee.
  assert.equal(verdadero(evaluar(expr, { SEXO: '2', CANALES: ['1'] }, { edad: 29, departamento: 'mal' })), true);
  assert.equal(verdadero(evaluar(expr, { SEXO: '2', CANALES: ['1'] }, { edad: 30, departamento: 'mal' })), false);
  assert.equal(verdadero(evaluar(expr, { SEXO: '2', CANALES: ['2'] }, { edad: 20, departamento: 'mal' })), false);
});

test('cada operador del armador va y vuelve', () => {
  const casos = [
    { operando: { var: 'SEXO' }, op: '!=', valores: ['1'] },
    { operando: { var: 'SEXO' }, op: 'nin', valores: ['1', '2'] },
    { operando: { var: 'EDAD' }, op: '<', valores: [18] },
    { operando: { var: 'EDAD' }, op: '<=', valores: [18] },
    { operando: { var: 'EDAD' }, op: '>', valores: [18] },
    { operando: { var: 'EDAD' }, op: '>=', valores: [18] },
    { operando: { var: 'EDAD' }, op: 'vacio', valores: [] },
    { operando: { var: 'CANALES' }, op: 'contiene', valores: ['1', '2'] },
    { operando: { var: 'CANALES' }, op: 'ncontiene', valores: ['9'] },
    { operando: { var: 'CANALES' }, op: 'ncontiene', valores: ['1', '9'] },
    { operando: { var: 'CANALES' }, op: 'cantidad', cmp: '>=', valores: [2] },
    { operando: { guia: 'area' }, op: 'in', valores: ['norte', 'sur'] },
    { operando: { var: 'COMENT' }, op: '==', valores: ['nada'] },
  ];
  const usados = new Set();
  for (const c of casos) {
    const m = { ...grupoVacio(true), hijos: [{ tipo: 'cond', ...c }] };
    const expr = aArbol(m);
    JSON.stringify(expr).replace(/"op":"([^"]+)"/g, (_, o) => { usados.add(o); return ''; });
    assert.deepEqual(desdeArbol(expr), m, JSON.stringify(expr));
  }
  const otros = aArbol(modeloEjemplo());
  JSON.stringify(otros).replace(/"op":"([^"]+)"/g, (_, o) => { usados.add(o); return ''; });
  JSON.stringify(aArbol({ ...grupoVacio(), conector: 'or', hijos: [{ tipo: 'cond', operando: { var: 'X' }, op: 'vacio', valores: [] }] }))
    .replace(/"op":"([^"]+)"/g, (_, o) => { usados.add(o); return ''; });
  assert.deepEqual([...usados].sort(), [...OPERADORES_ARMADOR].sort(), 'el armador produce exactamente OPERADORES_ARMADOR');
});

// C42 y C43: un cuestionario con ramas y un ranking, para los tipos de operando nuevos.
const DEF2 = { ...DEF, ramas: [{ id: 'A', peso: 1 }, { id: 'B', peso: 1 }], bloques: [...DEF.bloques, { id: 'B2', pantallas: [{ id: 'S2', preguntas: [
  { id: 'RK', tipo: 'ranking', posiciones: 2, opciones: [{ codigo: '1', texto: 'Web' }, { codigo: '2', texto: 'App' }] }] }] }] };
const OPS2 = operandos(DEF2, CATALOGO);

test('cada operador ofrecido por tipo se puede escribir', () => {
  for (const [tipo, lista] of Object.entries(OPERADORES_POR_TIPO)) {
    const o = OPS2.find((x) => x.tipo === tipo);
    assert.ok(o, tipo);
    for (const { op: k } of lista) {
      const valores = k === 'entre' ? [1, 2] : k === 'vacio' ? [] : ['en_posicion', 'entre_primeras'].includes(k) ? ['1', 2] : ['1'];
      const c = { ...condicionNueva(o), op: k, valores, ...(k === 'cantidad' ? { cmp: '==' } : {}) };
      const m = { ...grupoVacio(true), hijos: [c] };
      assert.deepEqual(desdeArbol(aArbol(m)), m, `${tipo} ${k}`);
    }
  }
});

test('las cuotas migradas se abren en el armador', () => {
  for (const e of [
    { op: 'contiene', args: [{ var: 'CANALES' }, '1'] },
    { op: 'or', args: [{ op: 'contiene', args: [{ var: 'NOTA' }, '9'] }, { op: 'contiene', args: [{ var: 'NOTA' }, '10'] }] },
    { op: 'in', args: [{ guia: 'area' }, 'norte'] },
    { op: 'in', args: [{ guia: 'segmento' }, 'premium', 'privado'] },
  ]) {
    const m = desdeArbol(e);
    assert.ok(m, JSON.stringify(e));
    assert.deepEqual(aArbol(/** @type {any} */ (m)), e);
  }
  assert.equal(leer(/** @type {any} */ (desdeArbol({ op: 'contiene', args: [{ var: 'CANALES' }, '1'] })), OPS), 'CANALES contiene Sucursal');
});

test('lo que el armador no representa queda como JSON', () => {
  for (const e of [
    { op: 'si', args: [true, 1, 2] },
    { op: '>', args: [{ op: '+', args: [{ var: 'A' }, 1] }, 3] },
    { op: '==', args: [{ var: 'A' }, { var: 'B' }] },
    { op: 'not', args: [{ op: '==', args: [{ var: 'A' }, 1] }] },
    { op: 'and', args: [{ op: '==', args: [{ var: 'A' }, 1] }, { op: 'concat', args: ['x'] }] },
    { op: '==', args: [{ var: 'A' }, 1], extra: true },
    true,
  ]) assert.equal(desdeArbol(e), null, JSON.stringify(e));
  assert.deepEqual(desdeArbol(undefined), grupoVacio(true), 'sin condición, un grupo vacío');
  assert.equal(aArbol(grupoVacio(true)), null);
});

test('una raíz explícita con una sola condición se conserva', () => {
  const e = { op: 'or', args: [{ op: '==', args: [{ var: 'A' }, '1'] }] };
  assert.deepEqual(aArbol(/** @type {any} */ (desdeArbol(e))), e);
  const n = { op: 'not', args: [{ op: 'and', args: [{ op: '==', args: [{ var: 'A' }, '1'] }] }] };
  assert.deepEqual(aArbol(/** @type {any} */ (desdeArbol(n))), n);
});

test('dónde se controla una cuota: solo guía, antes de discar; con una respuesta, en la entrevista', () => {
  assert.equal(momento({ op: 'and', args: [{ op: '==', args: [{ guia: 'segmento' }, 'premium'] }, { op: 'in', args: [{ guia: 'area' }, 'n'] }] }), 'pool');
  assert.equal(momento({ op: 'and', args: [{ op: '==', args: [{ guia: 'segmento' }, 'premium'] }, { op: '==', args: [{ var: 'SEXO' }, '2'] }] }), 'entrevista');
});

test('lo incompleto no se guarda', () => {
  const m = grupoVacio(true);
  m.hijos.push({ tipo: 'cond', operando: { guia: 'edad' }, op: 'entre', valores: [18, null] });
  m.hijos.push({ tipo: 'cond', operando: { var: 'CANALES' }, op: 'contiene', valores: [] });
  m.hijos.push({ tipo: 'cond', operando: { var: 'EDAD' }, op: '>=', valores: [null] });
  m.hijos.push({ ...grupoVacio(), conector: 'or' });
  assert.deepEqual(incompletas(m), ['edad: el rango necesita sus dos extremos', 'CANALES: elegí al menos un valor', 'EDAD: falta el valor', 'hay un grupo vacío']);
  assert.deepEqual(incompletas(modeloEjemplo()), []);
});

test('el subconjunto del armador es el mismo que declara Python', () => {
  const py = readFileSync(new URL('../../invoke/dominio/expresiones.py', import.meta.url), 'utf8');
  const m = py.match(/SUBCONJUNTO_CUOTAS = \(([^)]*)\)/);
  assert.ok(m);
  const sub = [...m[1].matchAll(/"([^"]+)"/g)].map((x) => x[1]);
  assert.deepEqual([...sub].sort(), [...OPERADORES_ARMADOR].sort());
});
