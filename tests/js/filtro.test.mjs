// C15: el filtro de los listados
// (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C15).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { aplicarFiltro, coincide, filtroActivo, normalizar, resaltar, textoCuenta, tramos } from '../../web/js/filtro.js';

const esc = (/** @type {string} */ s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const sin = { texto: '', sel: {} };

test('sin distinguir mayúsculas ni tildes: «montevideo» encuentra «Montevideo» y «nunez» a «Núñez»', () => {
  assert.equal(normalizar('  Núñez '), 'nunez');
  assert.ok(coincide(['Montevideo'], 'montevideo'));
  assert.ok(coincide(['Juan Núñez'], 'nunez'));
  assert.ok(coincide(['Juan Nunez'], 'NÚÑEZ'));
  assert.ok(!coincide(['Juan Pérez'], 'nunez'));
});

test('con varias palabras, cada una tiene que aparecer en alguna columna', () => {
  assert.ok(coincide(['BCO-24', 'Banco Central', 'BCU'], 'banco bco'));
  assert.ok(!coincide(['BCO-24', 'Banco Central', 'BCU'], 'banco salud'));
  assert.ok(coincide([null, undefined, 'x'], ''));
});

test('busca solo en las columnas que el listado declara, y los desplegables se suman', () => {
  const items = [
    { codigo: 'A1', nombre: 'Salud Montevideo', estado: 'activo', modo: 'preview' },
    { codigo: 'B2', nombre: 'Banco', estado: 'cerrado', modo: 'power' },
    { codigo: 'C3', nombre: 'Montevideo rural', estado: 'activo', modo: 'power', nota: 'banco' },
  ];
  const def = { buscarEn: (/** @type {any} */ x) => [x.codigo, x.nombre],
    desplegables: [{ clave: 'estado', etiqueta: 'Estado', valor: (/** @type {any} */ x) => x.estado, opciones: [] },
      { clave: 'modo', etiqueta: 'Modo', valor: (/** @type {any} */ x) => x.modo, opciones: [] }] };
  assert.equal(aplicarFiltro(items, def, sin).length, 3);
  assert.deepEqual(aplicarFiltro(items, def, { texto: 'montevideo', sel: {} }).map((x) => x.codigo), ['A1', 'C3']);
  assert.deepEqual(aplicarFiltro(items, def, { texto: 'banco', sel: {} }).map((x) => x.codigo), ['B2'], 'la nota no es una columna declarada');
  assert.deepEqual(aplicarFiltro(items, def, { texto: 'montevideo', sel: { modo: 'power' } }).map((x) => x.codigo), ['C3']);
  assert.deepEqual(aplicarFiltro(items, def, { texto: '', sel: { estado: 'activo', modo: '' } }).map((x) => x.codigo), ['A1', 'C3'], 'un desplegable en «todos» no filtra');
});

test('un desplegable sobre una lista (los roles de un usuario) coincide si la contiene', () => {
  const us = [{ n: 'Ana', roles: ['supervisor', 'encuestador'] }, { n: 'Beto', roles: ['administrador'] }];
  const def = { buscarEn: (/** @type {any} */ x) => [x.n], desplegables: [{ clave: 'rol', etiqueta: 'Rol', valor: (/** @type {any} */ x) => x.roles, opciones: [] }] };
  assert.deepEqual(aplicarFiltro(us, def, { texto: '', sel: { rol: 'encuestador' } }).map((x) => x.n), ['Ana']);
  assert.deepEqual(aplicarFiltro(us, def, { texto: '', sel: { rol: 'investigador' } }), []);
});

test('la cuenta dice cuántos se ven de cuántos hay', () => {
  assert.equal(textoCuenta(12, 48), '12 de 48');
  assert.equal(textoCuenta(0, 3), '0 de 3');
});

test('activo: texto con algo o algún desplegable elegido', () => {
  assert.equal(filtroActivo(sin), false);
  assert.equal(filtroActivo({ texto: '   ', sel: { estado: '' } }), false);
  assert.equal(filtroActivo({ texto: 'a', sel: {} }), true);
  assert.equal(filtroActivo({ texto: '', sel: { estado: 'activo' } }), true);
});

test('editor: el resaltado marca la coincidencia en las letras del original, con tildes', () => {
  assert.deepEqual(tramos('Señor Núñez', 'nunez'), [[6, 11]]);
  assert.equal(resaltar('Señor Núñez', 'nunez', esc), 'Señor <mark>Núñez</mark>');
  assert.equal(resaltar('¿Votó en Montevideo?', 'montevideo voto', esc), '¿<mark>Votó</mark> en <mark>Montevideo</mark>?');
  assert.equal(resaltar('<b> P1', 'p1', esc), '&lt;b&gt; <mark>P1</mark>', 'escapa lo que no resalta');
  assert.equal(resaltar('P1', '', esc), 'P1');
  assert.deepEqual(tramos('aaa', 'aa'), [[0, 2]], 'las coincidencias no se superponen');
  assert.deepEqual(tramos('abc', 'ab bc'), [[0, 3]], 'los tramos que se tocan se juntan');
});

// P1: la regla «todo listado que crece tiene el filtro», vigilada con la lista del pedido.
const LISTADOS = {
  'admin.js': ['admin-estudios', 'admin-encuestadores', 'admin-guias', 'admin-cuotas', 'admin-productividad', 'admin-usuarios', 'admin-propiedades'],
  'supervision.js': ['sup-puestos', 'sup-parciales', 'sup-amd', 'sup-fuera', 'sup-revision', 'sup-no-discables', 'sup-agendas', 'sup-descargas'],
  'estacion.js': ['puesto-estudios'],
  'tablero.js': ['tablero-resumen', 'tablero-sala'],
  'editor.js': ['editor-estructura'],
};

test('los dieciséis listados (y los no discables de C11 y las agendas de C18b) usan el mismo componente', () => {
  let n = 0;
  for (const [archivo, ids] of Object.entries(LISTADOS)) {
    const fuente = readFileSync(new URL(`../../web/js/${archivo}`, import.meta.url), 'utf8');
    assert.match(fuente, /import \{[^}]*\bcrearFiltro\b[^}]*\} from '\.\/comun\.js'/, `${archivo} importa crearFiltro de comun.js`);
    for (const id of ids) {
      assert.match(fuente, new RegExp(`crearFiltro\\(\\{\\s*id: '${id}'`), `${archivo}: el listado ${id} usa crearFiltro`);
      n++;
    }
    // Ningún listado se filtra por su cuenta: la búsqueda vive en filtro.js.
    assert.doesNotMatch(fuente, /aplicarFiltro|normalize\('NFD'\)/, `${archivo} no filtra por su cuenta`);
  }
  assert.equal(n, 19);
});
