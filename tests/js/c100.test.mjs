// C100 (specs/INVOKE 2 — C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md): la parte del
// navegador que no necesita DOM. Lo que es regla vive en la base: tests/test_c100.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { AVISO_EN_CAMPO, LEYENDA_CONTROL_FRANJAS, NOTA_SIN_FRANJAS, htmlControlFranjas, htmlFranjas } from '../../web/js/franjas.js';

const fuente = (/** @type {string} */ f) => readFileSync(new URL(`../../web/${f}`, import.meta.url), 'utf8');

// ─────────────────────────── R100.5 ───────────────────────────

const franjas = [
  { tipo_dia: 'semana', nombre: 'manana', desde: '09:00:00', hasta: '16:30:00' },
  { tipo_dia: 'semana', nombre: 'tarde', desde: '16:30:00', hasta: '21:00:00' },
];

test('R100.5: las franjas se editan con el estudio en campo', () => {
  const h = htmlFranjas({ franjas }, true);
  assert.ok(h.includes(AVISO_EN_CAMPO));
  assert.match(AVISO_EN_CAMPO, /en campo/);
  assert.doesNotMatch(h, /disabled/);
  assert.doesNotMatch(h, /quedaron fijas|quedan fijas/);
  assert.match(h, /data-franja-mas="semana"/);
  assert.equal((h.match(/data-quitar-franja/g) || []).length, 2);
  // Quien no es administrador las ve sin poder cambiarlas.
  const lectura = htmlFranjas({ franjas }, false);
  assert.doesNotMatch(lectura, /data-franja-mas|data-quitar-franja/);
  assert.match(lectura, /disabled/);
  // La pantalla ya no mira la primera llamada: las franjas viajan con cada Guardar.
  const admin = fuente('js/admin.js');
  assert.doesNotMatch(admin, /franjas_fijas_desde/);
  assert.doesNotMatch(fuente('js/franjas.js'), /franjas_fijas_desde|avisoFijas|AVISO_ANTES/);
});

// ─────────────────────────── R100.8 ───────────────────────────

test('R100.8: el interruptor junto a las franjas, con su leyenda', () => {
  assert.equal(LEYENDA_CONTROL_FRANJAS,
    'Apagado: los reintentos solo respetan la espera; las franjas se usan para reportes y para el cierre del día.');
  const prendido = htmlControlFranjas({ franjas, control_franjas: true }, true);
  assert.match(prendido, /<input type="checkbox" id="p-control_franjas" checked {2}\/> Control de franjas/);
  assert.ok(prendido.includes(LEYENDA_CONTROL_FRANJAS));
  assert.ok(!prendido.includes(NOTA_SIN_FRANJAS));
  // Apagado, sin marcar; sin el dato (una respuesta vieja), prendido como el valor por defecto.
  assert.doesNotMatch(htmlControlFranjas({ franjas, control_franjas: false }, true), /checked/);
  assert.match(htmlControlFranjas({ franjas }, true), /checked/);
  // Solo lo cambia un administrador.
  assert.match(htmlControlFranjas({ franjas, control_franjas: true }, false), /id="p-control_franjas" checked disabled/);
  // Sin franjas no hay control.
  const sin = htmlControlFranjas({ franjas: [], control_franjas: true }, true);
  assert.ok(sin.includes(NOTA_SIN_FRANJAS));
  assert.match(NOTA_SIN_FRANJAS, /sin franjas no hay control/);
  // En la tarjeta «Franjas horarias», arriba de los bloques por tipo de día; viaja con los demás `p-`.
  const admin = fuente('js/admin.js');
  assert.match(admin, /Franjas horarias[\s\S]{0,200}htmlControlFranjas\(e, ADMIN\)[\s\S]{0,80}htmlFranjas\(e, ADMIN\)/);
  assert.match(admin, /\$\$\('\[id\^="p-"\]'\)/);
});
