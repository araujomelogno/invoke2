// C107 (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md, «C107 Tipos de pausa»): la parte del
// navegador que no necesita DOM. El puesto pide el tipo al pausar (R107.2), la card de la sala muestra el tipo y cuánto
// lleva (R107.3), el informe trae una columna por tipo y las horas trabajadas (R107.4) y la pantalla de Administración
// (R107.1).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SIN_TIPO_DE_PAUSA, cuerpoEstado, textoBotonPausaAlTerminar, textoEnPausa, tiposParaOfrecer } from '../../web/js/estacion-reglas.js';
import { filasInforme, pausaDePuesto, textoPausa } from '../../web/js/inactividad-reglas.js';
import { cuerpoTipo, textoCuenta, textoEstadoTipo, textoHistorial, textoMaximo } from '../../web/js/tipos-pausa-reglas.js';

// ───────────────────────────── R107.2 el encuestador elige el tipo al pausar ─────────────────────────────

test('R107.2: sin tipo no se pausa (el cuerpo de la pausa lleva el tipo)', () => {
  assert.equal(cuerpoEstado('pausa', null), null);
  assert.equal(cuerpoEstado('pausa'), null);
  assert.deepEqual(cuerpoEstado('pausa', { id: 1, nombre: 'Almuerzo' }), { estado: 'pausa', tipo_pausa_id: 1 });
  assert.deepEqual(cuerpoEstado('disponible'), { estado: 'disponible' });
  assert.match(SIN_TIPO_DE_PAUSA, /sin tipo no se pausa/);
});

test('R107.2: un tipo desactivado no se ofrece; los del sistema tampoco; en su orden', () => {
  const tipos = [
    { id: 2, nombre: 'Capacitación', orden: 20 },
    { id: 5, nombre: 'Merienda', orden: 15, activo: false },
    { id: 3, nombre: 'Inactividad', orden: 900, sistema: true },
    { id: 1, nombre: 'Almuerzo', orden: 10 },
  ];
  assert.deepEqual(tiposParaOfrecer(tipos).map((t) => t.nombre), ['Almuerzo', 'Capacitación']);
  assert.deepEqual(tiposParaOfrecer([]), []);
});

test('R107.2: «Pausa al terminar» pide el tipo al tocarlo: «Pausa al terminar ✓ · Almuerzo»', () => {
  assert.equal(textoBotonPausaAlTerminar('en_llamada', false), 'Pausa al terminar');
  assert.equal(textoBotonPausaAlTerminar('en_llamada', { nombre: 'Almuerzo' }), 'Pausa al terminar ✓ · Almuerzo');
  assert.equal(textoBotonPausaAlTerminar('pausa', { nombre: 'Almuerzo' }), 'Disponible');
  assert.equal(textoEnPausa('Almuerzo'), 'Estás en pausa · Almuerzo');
  assert.equal(textoEnPausa(null), 'Estás en pausa', 'la pausa del inicio de la sesión no tiene tipo');
});

// ───────────────────────────── R107.3 la sala ve el tipo y la duración ─────────────────────────────

test('R107.3: «Almuerzo · 18 min»', () => {
  assert.deepEqual(textoPausa({ tipo: 'Almuerzo', segundos: 18 * 60 + 40, max: null }), { texto: 'Almuerzo · 18 min', excedida: false });
});

test('R107.3: «Almuerzo · 42 min de 30» se marca; 30 de 30 no', () => {
  assert.deepEqual(textoPausa({ tipo: 'Almuerzo', segundos: 42 * 60, max: 30 }), { texto: 'Almuerzo · 42 min de 30', excedida: true });
  assert.deepEqual(textoPausa({ tipo: 'Almuerzo', segundos: 30 * 60 + 59, max: 30 }), { texto: 'Almuerzo · 30 min', excedida: false });
  assert.deepEqual(textoPausa({ tipo: 'Capacitación', segundos: 75 * 60, max: 60 }), { texto: 'Capacitación · 75 min de 60', excedida: true },
    'siempre en minutos: el máximo se configura en minutos');
  assert.deepEqual(textoPausa({ tipo: null, segundos: 600, max: null }), { texto: '', excedida: false }, 'sin tipo, nada');
});

test('R107.3: la card corre sola entre foto y foto', () => {
  const p = { pausa_tipo: 'Almuerzo', pausa_s: 17 * 60, pausa_max_min: 30 };
  assert.equal(pausaDePuesto(p, 0).texto, 'Almuerzo · 17 min');
  assert.equal(pausaDePuesto(p, 60).texto, 'Almuerzo · 18 min');
  assert.deepEqual(pausaDePuesto(p, 25 * 60), { texto: 'Almuerzo · 42 min de 30', excedida: true });
  assert.deepEqual(pausaDePuesto({ pausa_tipo: null, pausa_s: null }, 100), { texto: '', excedida: false });
});

// ───────────────────────────── R107.4 el informe: por tipo y horas trabajadas ─────────────────────────────

test('R107.4: filasInforme con una columna por tipo y las horas trabajadas, y el total', () => {
  const columnas = ['dia', 'encuestador', 'estudios', 'logueado_s', 'asignado_s', 'inactivo_s', 'tramos', 'pausa_1_s', 'pausa_2_s', 'trabajado_s']
    .map((campo) => ({ campo }));
  const filas = [{ dia: '2026-11-12', encuestador: 'Ana', estudios: 'A', logueado_s: 18000, asignado_s: 3600, inactivo_s: 0, tramos: 0,
    pausa_1_s: 2700, pausa_2_s: 1800, trabajado_s: 15300 }];
  const totales = { logueado_s: 18000, asignado_s: 3600, inactivo_s: 0, tramos: 0, pausa_1_s: 2700, pausa_2_s: 1800, trabajado_s: 15300 };
  assert.deepEqual(filasInforme({ columnas, filas, totales }), [
    ['2026-11-12', 'Ana', 'A', '5:00:00', '1:00:00', '0:00:00', '0', '0:45:00', '0:30:00', '4:15:00'],
    ['', 'Total', '', '5:00:00', '1:00:00', '0:00:00', '0', '0:45:00', '0:30:00', '4:15:00'],
  ]);
  // Sin columnas (un informe de antes de C107): las siete de C99.
  assert.equal(filasInforme({ filas, totales })[0].length, 7);
});

// ───────────────────────────── R107.1 tipos de pausa en Administración ─────────────────────────────

test('R107.1: la lista y el historial', () => {
  assert.equal(textoCuenta(false), 'No');
  assert.equal(textoMaximo(null), '—');
  assert.equal(textoMaximo(30), '30 min');
  assert.equal(textoEstadoTipo({ sistema: true, activo: true }), 'del sistema');
  assert.equal(textoEstadoTipo({ sistema: false, activo: false }), 'desactivado');
  assert.equal(textoHistorial({ accion: 'creado', nombre: 'Almuerzo', activo: true, cuenta_trabajadas: false, minutos_maximos: null,
    orden: 10, quien: null }), 'Creado: «Almuerzo», no cuenta como horas trabajadas, sin máximo, orden 10 · de arranque');
  assert.equal(textoHistorial({ accion: 'desactivado', nombre: 'Merienda', activo: false, cuenta_trabajadas: true, minutos_maximos: 15,
    orden: 30, quien: 'Adm 1' }), 'Desactivado: «Merienda», cuenta como horas trabajadas, máximo 15 min, orden 30, desactivado · Adm 1');
});

test('R107.1: el formulario de un tipo', () => {
  assert.deepEqual(cuerpoTipo({ nombre: ' Baño ', cuenta: true, activo: true, minutos: '10', orden: '' }),
    { cuerpo: { nombre: 'Baño', cuenta_trabajadas: true, activo: true, minutos_maximos: 10 } });
  assert.deepEqual(cuerpoTipo({ nombre: 'Baño', cuenta: false, activo: false, minutos: '', orden: '30' }),
    { cuerpo: { nombre: 'Baño', cuenta_trabajadas: false, activo: false, minutos_maximos: null, orden: 30 } });
  assert.match(cuerpoTipo({ nombre: '', cuenta: true, activo: true, minutos: '', orden: '' }).error, /nombre/);
  assert.match(cuerpoTipo({ nombre: 'x', cuenta: true, activo: true, minutos: '0', orden: '' }).error, /1 a 1440/);
  assert.match(cuerpoTipo({ nombre: 'x', cuenta: true, activo: true, minutos: '2,5', orden: '' }).error, /entero/);
  assert.match(cuerpoTipo({ nombre: 'x'.repeat(41), cuenta: true, activo: true, minutos: '', orden: '' }).error, /40/);
});
