// C60 a C62 (specs/INVOKE 2 — C60 a C62 reclasificar, duplicados y el atajo de la sala.md): la parte
// del navegador que no necesita DOM.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { htmlNumeros } from '../../web/js/mis-numeros-reglas.js';
import { hayProblemas, textoRepetidos, textoRevisionRepetidos } from '../../web/js/guia-mapeo.js';
import { AVISO_CERRADO, avisosCorreccion, disposicionDe, resumenLote, textoMarca } from '../../web/js/reclasificar-reglas.js';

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

// ─────────────────────────── C60 ───────────────────────────

const base = { a: 3, a_etiqueta: 'Completa', a_efecto: 'cerrar', a_simbolo: 'C', desde: 4, desde_etiqueta: 'Rechazada', desde_efecto: 'cerrar',
  desde_simbolo: 'R', decide_caso: true, caso_estado: 'cerrado', motivo_cierre: 'disposicion_final', estudio_estado: 'activo' };
const textos = (/** @type {any} */ c) => avisosCorreccion(c).map((a) => a.texto).join(' | ');

test('R60.2: si el efecto sobre el caso cambia, se avisa antes de confirmar', () => {
  assert.equal(textos({ ...base, a: 6, a_etiqueta: 'Fuera de Cuota', a_simbolo: 'NC' }), '', 'de cerrar a cerrar, sin completas: nada que avisar');
  assert.match(textos({ ...base, a: 15, a_etiqueta: 'Recall', a_efecto: 'reabrir', a_simbolo: null }), /«Recall» devuelve el caso a la cola: se va a volver a llamar/);
  assert.match(textos({ ...base, a: 15, a_etiqueta: 'Recall', a_efecto: 'reabrir', motivo_cierre: 'tope_intentos' }), /se cerró por el tope de intentos: sigue cerrado/);
  assert.match(textos({ ...base, desde: 5, desde_efecto: 'agendar', desde_simbolo: 'NC', caso_estado: 'agendado' }), /cierra el caso: sale de la cola y su agenda deja de valer/);
});

test('R60.2: las completas que suma o resta, y el intento que no decide el caso', () => {
  assert.match(textos(base), /Suma una completa/);
  assert.match(textos({ ...base, a: 4, a_simbolo: 'R', desde: 3, desde_simbolo: 'C' }), /Resta una completa/);
  const viejo = textos({ ...base, decide_caso: false, a_efecto: 'reabrir' });
  assert.match(viejo, /no es el que decide el caso/);
  assert.doesNotMatch(viejo, /completa|cola/, 'un intento viejo no mueve el caso ni las completas');
});

test('R60.4: con el estudio cerrado, avisa que el informe pudo haberse entregado', () => {
  const av = avisosCorreccion({ ...base, estudio_estado: 'cerrado' });
  assert.equal(av.at(-1)?.texto, AVISO_CERRADO);
  assert.equal(av.at(-1)?.nivel, 'warn');
  assert.match(AVISO_CERRADO, /pudo haberse entregado/);
  assert.match(textoMarca(2, '17/12 10:30'), /^Números cambiados después del cierre: 2 correcciones, la última el 17\/12 10:30/);
  assert.match(textoMarca(1, 'x'), /1 corrección,/);
  assert.equal(textoMarca(0, 'x'), '');
});

test('R60.3 y R60.7: la fila dice si fue corregida, y el lote dice qué pasó con cada uno', () => {
  assert.deepEqual(disposicionDe({ disp_enc: 3, disp_enc_etiqueta: 'Completa', correcciones: 0 }), { actual: '3 · Completa', original: null, veces: 0 });
  assert.deepEqual(disposicionDe({ disp_enc: 3, disp_enc_etiqueta: 'Completa', original: 4, original_etiqueta: 'Rechazada', correcciones: 2 }),
    { actual: '3 · Completa', original: '4 · Rechazada', veces: 2 });
  assert.equal(resumenLote({ corregidos: [1, 2], sin_cambio: [1], rechazados: [] }), '2 intentos corregidos, 1 ya decía eso.');
  assert.equal(resumenLote({ corregidos: [1], sin_cambio: [], rechazados: [1, 2] }), '1 intento corregido, 2 no se pudieron corregir.');
  assert.equal(resumenLote({ corregidos: [], sin_cambio: [], rechazados: [] }), 'No había nada que corregir.');
});
