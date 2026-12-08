// Carga de guía con mapeo de columnas y catálogo de propiedades: reglas puras de C12
// (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C12).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { CLAVE_VALIDA, claveSugerida, destinoDe, hayProblemas, mapeoInicial, opcionDe, valoresPropuestos } from '../../web/js/guia-mapeo.js';

const ANALISIS = {
  columnas: [
    { columna: 'telefono', sugerido: { destino: 'telefono' }, valores: [], categorias_sugeridas: {} },
    { columna: 'Departamento', sugerido: { destino: 'propiedad', propiedad: 'departamento' },
      valores: [{ valor: 'Montevideo', filas: 2 }, { valor: 'NS/NC', filas: 1 }],
      categorias_sugeridas: { departamento: { Montevideo: 'montevideo' } } },
    { columna: 'ID', sugerido: { destino: 'reservada', reservada: 'identificador' }, valores: [], categorias_sugeridas: {} },
    { columna: 'Notas', sugerido: { destino: 'ficha' }, valores: [], categorias_sugeridas: {} },
  ],
};

test('el mapeo inicial es lo propuesto, con la categoría propuesta de cada valor y «no mapear» para el resto', () => {
  assert.deepEqual(mapeoInicial(ANALISIS), {
    telefono: { destino: 'telefono' },
    Departamento: { destino: 'propiedad', propiedad: 'departamento', valores: { Montevideo: 'montevideo', 'NS/NC': null } },
    ID: { destino: 'reservada', reservada: 'identificador' },
    Notas: { destino: 'ficha' },
  });
  assert.deepEqual(valoresPropuestos(ANALISIS.columnas[1], 'otra'), { Montevideo: null, 'NS/NC': null },
    'mandada a otra propiedad, ninguna sugerencia de la anterior');
});

test('cada destino ida y vuelta por la opción del desplegable', () => {
  for (const d of [{ destino: 'telefono' }, { destino: 'reservada', reservada: 'estrato' },
    { destino: 'propiedad', propiedad: 'edad' }, { destino: 'ficha' }, { destino: 'ignorar' }]) {
    assert.deepEqual(destinoDe(opcionDe(d)), d);
  }
});

test('la revisión limpia no pide confirmar a sabiendas; cualquier problema sí', () => {
  const limpia = { telefonos_no_discables: { total: 0 }, lineas_que_no_entran: { total: 0 }, categoricas_sin_mapear: [],
    numericas_ilegibles: [], columnas_ignoradas: [] };
  assert.equal(hayProblemas(limpia), false);
  assert.equal(hayProblemas({ ...limpia, columnas_ignoradas: ['x'] }), true);
  assert.equal(hayProblemas({ ...limpia, telefonos_no_discables: { total: 1 } }), true);
  assert.equal(hayProblemas({ ...limpia, categoricas_sin_mapear: [{}] }), true);
});

test('la clave propuesta es la misma que en Python y la que la base acepta', () => {
  assert.equal(claveSugerida('Nivel educativo'), 'nivel_educativo');
  assert.equal(claveSugerida(' Género / Sexo '), 'genero_sexo');
  assert.equal(claveSugerida('Año de nacimiento'), 'ano_de_nacimiento');
  assert.equal(claveSugerida('18 a 29'), 'p_18_a_29');
  for (const c of ['nivel_educativo', 'genero_sexo', 'p_18_a_29']) assert.match(c, CLAVE_VALIDA);
  for (const c of ['Departamento', 'género', 'nivel educativo', '1tramo']) assert.doesNotMatch(c, CLAVE_VALIDA);
});
