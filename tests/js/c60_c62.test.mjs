// C60 a C62 (specs/INVOKE 2 — C60 a C62 reclasificar, duplicados y el atajo de la sala.md): la parte
// del navegador que no necesita DOM.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { htmlNumeros } from '../../web/js/mis-numeros-reglas.js';
import { hayProblemas, textoRepetidos, textoRevisionRepetidos } from '../../web/js/guia-mapeo.js';

// ─────────────────────────── C62 ───────────────────────────

const datos = {
  estudios: [{ nombre: 'Satisfacción', codigo: 'S27', completas: 3, horas_sesion: 2, completas_por_hora: 1.5 }],
  total: { completas: 3, horas_sesion: 2, completas_por_hora: 1.5 },
  telefono: [{ codigo: 4, etiqueta: 'Contesta', encuestador: 3, sistema: 0, total: 3 }],
  encuesta: [{ codigo: 3, etiqueta: 'Completa', total: 3 }],
  administrativas: 0,
};

test('R62.1: la misma tabla que el encuestador ve de sí, en tercera persona', () => {
  const propio = htmlNumeros(datos);
  assert.match(propio, /Mis llamadas, por cómo las clasifiqué/);
  assert.match(propio, /Las puse yo/);
  const otro = htmlNumeros(datos, { de: 'Ana' });
  assert.match(otro, /Sus llamadas, por cómo las clasificó/);
  assert.match(otro, /Las puso el encuestador/);
  assert.doesNotMatch(otro, /clasifiqué|Las puse yo|trabajaste/);
  assert.equal((otro.match(/<td class="num">3<\/td>/g) || []).length, (propio.match(/<td class="num">3<\/td>/g) || []).length,
    'los mismos números');
});

test('R62.4: al lado, el promedio de la sala en el turno', () => {
  const h = htmlNumeros(datos, { de: 'Ana', sala: { encuestadores: 4, completas: 2.5, horas_sesion: 1.75, completas_por_hora: 1.43 } });
  assert.match(h, /Promedio de la sala/);
  assert.match(h, /4 encuestadores hoy/);
  assert.match(h, /<td class="num">2,5<\/td><td class="num">1,75<\/td><td class="num">1,43<\/td>/);
  const vacio = htmlNumeros(datos, { de: 'Ana', sala: { encuestadores: 0 } });
  assert.match(vacio, /no hay promedio de la sala/);
  assert.doesNotMatch(htmlNumeros(datos), /Promedio de la sala/, 'el encuestador no ve el de la sala');
});

test('R62.1: sin trabajo hoy lo dice con el nombre', () => {
  const h = htmlNumeros({ ...datos, estudios: [], telefono: [], encuesta: [] }, { de: 'Ana' });
  assert.match(h, /Ana todavía no trabajó hoy en este estudio/);
});

// ─────────────────────────── C61 ───────────────────────────

const limpia = { telefonos_no_discables: { total: 0 }, lineas_que_no_entran: { total: 0 }, columnas_ignoradas: [], categoricas_sin_mapear: [], numericas_ilegibles: [] };

test('R61.3: con el parámetro prendido, una línea repetida es un problema que se ve antes de confirmar', () => {
  assert.equal(hayProblemas({ ...limpia, telefonos_repetidos: { impedidos: true, filas: 2, ejemplos: [] } }), true);
  assert.equal(hayProblemas({ ...limpia, telefonos_repetidos: { impedidos: false, filas: 2, ejemplos: [] } }), false);
  assert.equal(hayProblemas({ ...limpia, telefonos_repetidos: { impedidos: true, filas: 0, ejemplos: [] } }), false);
  assert.equal(hayProblemas(limpia), false);
  assert.match(textoRevisionRepetidos({ impedidos: true, filas: 3 }), /^3 líneas repiten .* se van a rechazar\.$/);
  assert.match(textoRevisionRepetidos({ impedidos: true, filas: 1 }), /^1 línea repite .* se va a rechazar\.$/);
  assert.match(textoRevisionRepetidos({ impedidos: false, filas: 1 }), /admite repetidos: entra igual/);
});

test('R61.6: el aviso dice cuántos hay y que no toca lo cargado', () => {
  assert.match(textoRepetidos(1), /ya tiene 1 número repetido en más de un caso/);
  assert.match(textoRepetidos(4), /ya tiene 4 números repetidos .* no borra ni fusiona/);
});
