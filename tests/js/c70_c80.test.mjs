// C70 a C80: lo que el editor, la lista negra y el diccionario deciden sin DOM.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  anuncioInsertarOpciones, claveBorradorLocal, etiquetaEstudio, insertarOpciones, recuperacionLocal, textoPresencia,
} from '../../web/js/editor_modelo.js';
import { AVISO_REPORTE, confirmacionResolver, numerosElegidos, reportable, resumenGrupo, textoOrigen } from '../../web/js/lista-negra-reglas.js';
import { SIMBOLOS, cambios, porQueObligatoria, textoVersion } from '../../web/js/diccionario-reglas.js';

const OPS = [{ codigo: '1', texto: 'Sí' }, { codigo: '2', texto: 'No' }];
const LISTA = [{ codigo: '2', texto: 'No (otra)' }, { codigo: '99', texto: 'Ns/Nc', fija: true }];

test('R73.2: por omisión se agrega al final y un código que ya está no se toca', () => {
  const r = insertarOpciones(OPS, LISTA, 'agregar');
  assert.deepEqual(r.opciones, [...OPS, { codigo: '99', texto: 'Ns/Nc', fija: true }]);
  assert.deepEqual(r.repetidas, ['2']);
  assert.equal(r.agregadas, 1);
  assert.match(anuncioInsertarOpciones(OPS, LISTA, 'agregar'), /Se agrega 1 opción al final\. 1 código ya estaba en la pregunta \(2\)/);
});

test('R73.2: reemplazar deja solo la lista y lo anuncia', () => {
  const r = insertarOpciones(OPS, LISTA, 'reemplazar');
  assert.deepEqual(r.opciones, LISTA);
  assert.equal(r.reemplazadas, 2);
  assert.equal(anuncioInsertarOpciones(OPS, LISTA, 'reemplazar'), 'Se reemplazan 2 opciones actuales por 2 opciones de la lista.');
});

test('R73.5: es copia, no vínculo', () => {
  const r = insertarOpciones([], LISTA, 'agregar');
  r.opciones[0].texto = 'cambiado';
  assert.equal(LISTA[0].texto, 'No (otra)');
});

test('C70: la etiqueta del estudio lleva código, nombre y cliente', () => {
  assert.equal(etiquetaEstudio({ codigo: 'E1', nombre: 'Opinión', cliente: 'IM' }), 'E1 · Opinión · IM');
  assert.equal(etiquetaEstudio({ codigo: 'E1', nombre: 'Opinión', cliente: null }), 'E1 · Opinión');
});

test('R79.3 y R79.7: qué se hace con la copia del navegador', () => {
  const srv = { def: { a: 1 }, cuestionarioId: 5, revision: 3 };
  assert.equal(claveBorradorLocal('u1', 7), 'invoke.editor.borrador.u1.7');
  assert.equal(recuperacionLocal(null, srv), 'ninguna');
  assert.equal(recuperacionLocal({ def: { a: 1 }, cuestionarioId: 5, revision: 2 }, srv), 'descartar', 'igual a lo guardado: nada que recuperar');
  assert.equal(recuperacionLocal({ def: { a: 2 }, cuestionarioId: 5, revision: 3 }, srv), 'restaurar');
  assert.equal(recuperacionLocal({ def: { a: 2 }, cuestionarioId: 5, revision: 2 }, srv), 'preguntar', 'otro guardó en el medio: no se restaura solo');
  assert.equal(recuperacionLocal({ def: { a: 2 }, cuestionarioId: null, revision: 0 }, srv), 'preguntar');
});

test('R72.1: el aviso de presencia nombra a cada uno con desde cuándo', () => {
  const h = (/** @type {string} */ s) => s.slice(11, 16);
  assert.equal(textoPresencia([], h), '');
  assert.equal(textoPresencia([{ nombre: 'Ana', usuario_uid: 'a', desde: '2026-12-22T10:32:00' }], h), 'También lo tiene abierto Ana (desde 10:32).');
  assert.equal(textoPresencia([{ nombre: 'Ana', usuario_uid: 'a', desde: '2026-12-22T10:32:00' }, { nombre: null, usuario_uid: 'b', desde: '2026-12-22T11:00:00' }, { nombre: 'Eva', usuario_uid: 'e', desde: '2026-12-22T11:05:00' }], h),
    'También lo tienen abierto Ana (desde 10:32), b (desde 11:00) y Eva (desde 11:05).');
});

test('C77: reportar, elegir y resolver', () => {
  assert.match(AVISO_REPORTE, /sigue saliendo/);
  assert.deepEqual(reportable({}), { ok: true });
  assert.equal(reportable({ bloqueado: true }).ok, false);
  assert.equal(reportable({ reportado: true }).ok, false);
  assert.deepEqual(numerosElegidos(['099', ' 099 ', '', '098']), ['099', '098']);
  assert.match(confirmacionResolver('validar', 1), /^Validar el número elegido: dejan de discarse/);
  assert.match(confirmacionResolver('descartar', 3), /^Descartar los 3 números elegidos/);
  assert.equal(resumenGrupo({ numeros: [{ reportes: [1, 2] }, { reportes: [3] }] }), '2 números · 3 reportes');
  assert.equal(textoOrigen('reporte'), 'Reporte validado');
  assert.equal(textoOrigen('disposicion'), 'No volver a llamar');
});

test('C80: obligatorias, cambios y versiones', () => {
  assert.deepEqual(SIMBOLOS.telefono, ['', 'UD', 'AB']);
  const obl = [{ tabla: 'telefono', codigo: 4, porque: 'habilita la encuesta' }];
  assert.equal(porQueObligatoria(obl, 'telefono', 4), 'habilita la encuesta');
  assert.equal(porQueObligatoria(obl, 'encuesta', 4), null);
  assert.deepEqual(cambios({ etiqueta: 'X', simbolo: 'UD', incluida: false }, { etiqueta: 'Y', simbolo: 'UD' }), ['etiqueta', 'incluida']);
  assert.equal(textoVersion({ version: 2, vigente: true, estudios: 1 }), 'Versión 2 (vigente: la toman los estudios nuevos) · 1 estudio');
});
