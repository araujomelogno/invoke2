// C13: lo que el editor usa para pegar referencias escritas bien.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buscarPropiedades, buscarVariables, insertar, refGuia, refVariable, variablesDelCuestionario } from '../../web/js/referencias.js';

test('insertar pega en la posición del cursor y deja el cursor después', () => {
  assert.deepEqual(insertar('Hola , ¿cómo está?', 5, 5, refGuia('nombre')), { texto: 'Hola {guia.nombre}, ¿cómo está?', cursor: 18 });
  // Con texto seleccionado, lo reemplaza.
  assert.deepEqual(insertar('Hola XXX.', 5, 8, '{P1}'), { texto: 'Hola {P1}.', cursor: 9 });
  // Sin posición conocida, al final; y posiciones fuera de rango se acotan.
  assert.deepEqual(insertar('Hola ', null, null, '{P1}'), { texto: 'Hola {P1}', cursor: 9 });
  assert.deepEqual(insertar('ab', 99, 120, '{P1}'), { texto: 'ab{P1}', cursor: 6 });
  assert.deepEqual(insertar('', 0, 0, '{P1}'), { texto: '{P1}', cursor: 4 });
});

test('referencias armadas', () => {
  assert.equal(refGuia('ciudad'), '{guia.ciudad}');
  assert.equal(refVariable('P1'), '{P1}');
  assert.equal(refVariable('P1', true), '{P1.texto}');
});

test('buscar propiedades por clave o etiqueta, sin tildes ni mayúsculas', () => {
  const cat = [{ clave: 'nivel_educativo', etiqueta: 'Nivel educativo' }, { clave: 'departamento', etiqueta: 'Departamento' },
    { clave: 'region', etiqueta: 'Región', activa: false }];
  assert.deepEqual(buscarPropiedades(cat, 'EDUCATIVO').map((p) => p.clave), ['nivel_educativo']);
  assert.deepEqual(buscarPropiedades(cat, 'nivel_').map((p) => p.clave), ['nivel_educativo']);
  assert.deepEqual(buscarPropiedades(cat, 'depárt').map((p) => p.clave), ['departamento']);
  assert.deepEqual(buscarPropiedades(cat, '').map((p) => p.clave), ['nivel_educativo', 'departamento'], 'nunca ofrece una desactivada');
});

test('las variables que se ofrecen son las que el servidor acepta', () => {
  const def = { bloques: [{ id: 'B', pantallas: [{ id: 'S', preguntas: [
    { id: 'SEXO', tipo: 'simple', texto: 'Sexo', opciones: [{ codigo: '1', texto: 'H' }] },
    { id: 'EDAD', tipo: 'numero', texto: '' },
    { id: 'CAN', tipo: 'multiple', texto: 'Canales', opciones: [{ codigo: '9', texto: 'Otro', otro: true }] },
    { id: 'G', tipo: 'grilla', texto: 'Acuerdo', opciones: [{ codigo: '1', texto: 'Sí' }], filas: [{ codigo: 'a', texto: 'Rápido' }] },
  ] }] }] };
  const vars = variablesDelCuestionario(def);
  assert.deepEqual(vars.map((v) => [v.variable, v.etiqueta]),
    [['SEXO', true], ['EDAD', false], ['CAN', true], ['CAN.otro', false], ['G', false], ['G.a', false]]);
  assert.deepEqual(buscarVariables(vars, 'rapido').map((v) => v.variable), ['G.a']);
  assert.deepEqual(buscarVariables(vars, 'can').map((v) => v.variable), ['CAN', 'CAN.otro']);
});
