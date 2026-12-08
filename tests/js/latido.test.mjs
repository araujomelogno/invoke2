// C16: el latido del navegador y el aviso del cierre
// (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md, sección C16).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { INTERVALO_MS, crearLatido } from '../../web/js/latido.js';
import { NO_ATENDIO, textoCierre, tipoDeCierre } from '../../web/js/estacion-reglas.js';

function reloj(t = 1_000_000) {
  return { ahora: () => t, pasar: (/** @type {number} */ ms) => { t += ms; } };
}

test('el latido es cada 30 s y lleva los segundos desde la última interacción', () => {
  assert.equal(INTERVALO_MS, 30000);
  const r = reloj();
  /** @type {any[]} */ const enviados = [];
  const l = crearLatido({ enviar: (m) => enviados.push(m), ahora: r.ahora });
  r.pasar(12_340);
  l.latir();
  assert.deepEqual(enviados, [{ tipo: 'latido', sin_interaccion_s: 12.3 }]);
  l.interaccion();
  r.pasar(30_000);
  l.latir();
  assert.deepEqual(enviados[1], { tipo: 'latido', sin_interaccion_s: 30 });
});

test('una interacción común no manda nada: espera al próximo latido', () => {
  const r = reloj();
  /** @type {any[]} */ const enviados = [];
  const l = crearLatido({ enviar: (m) => enviados.push(m), ahora: r.ahora });
  for (let i = 0; i < 50; i++) { r.pasar(100); l.interaccion(); }
  assert.equal(enviados.length, 0);
});

test('con una llamada recién entregada, la primera interacción se informa en el momento y una sola vez', () => {
  const r = reloj();
  /** @type {any[]} */ const enviados = [];
  const l = crearLatido({ enviar: (m) => enviados.push(m), ahora: r.ahora });
  r.pasar(60_000);
  l.urgente();
  r.pasar(4_000);
  l.interaccion();
  assert.deepEqual(enviados, [{ tipo: 'latido', sin_interaccion_s: 0 }], 'la base ve la interacción antes de los 15 s');
  l.interaccion();
  assert.equal(enviados.length, 1);
});

test('el texto del cierre dice por qué y a qué hora, como en la especificación', () => {
  assert.equal(textoCierre({ motivo: 'sin_latido' }, '15:42'), 'Tu sesión se cerró a las 15:42 porque se perdió la conexión.');
  assert.equal(textoCierre({ motivo: 'inactividad', inactividad_min: 20 }, '15:42'),
    'Tu sesión se cerró a las 15:42 porque no hubo actividad durante 20 minutos.');
  assert.equal(textoCierre({ motivo: 'inactividad', inactividad_min: 30 }, '09:05'),
    'Tu sesión se cerró a las 09:05 porque no hubo actividad durante 30 minutos.', 'el umbral viene de la configuración');
  assert.equal(textoCierre({ motivo: 'supervisor', cerrada_por: 'Ana Pérez' }, '15:42'),
    'Tu sesión se cerró a las 15:42 porque la cerró la supervisión (Ana Pérez).');
  assert.equal(textoCierre({ motivo: 'supervisor', cerrada_por: null }, '15:42'),
    'Tu sesión se cerró a las 15:42 porque la cerró la supervisión.');
});

test('qué hace el puesto con cada cierre', () => {
  assert.equal(tipoDeCierre('cierre'), 'propio');
  assert.equal(tipoDeCierre(undefined), 'propio');
  assert.equal(tipoDeCierre('nueva_sesion'), 'otra');
  for (const m of ['supervisor', 'sin_latido', 'inactividad']) assert.equal(tipoDeCierre(m), 'ajeno', m);
});

test('el aviso de la pausa por no atender dice qué hacer', () => {
  assert.match(NO_ATENDIO, /pausa/);
  assert.match(NO_ATENDIO, /clasificar/);
});
