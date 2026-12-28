// C102: las reglas de la auditoría de caso que corren en la consola (web/js/auditoria-reglas.js). La traducción la hace
// el servidor; acá, los filtros de la línea de tiempo (gemelos de `visible` en invoke/dominio/auditoria.py) y el
// pedido de la descarga.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SIN_CASOS, filasVisibles, formularioDePedido, pedidoDeFormulario, pedidoDescargaCaso, textoCuantos, textoEstadoCaso, textoEventos,
  textoFiltroAuditoria, textoPorQue } from '../../web/js/auditoria-reglas.js';

const FILAS = [
  { id: 1, evento: 'caso_asignado', grupo: 'operativo', del_numero: false },
  { id: 2, evento: 'llamada_originada', grupo: 'operativo', del_numero: true },
  { id: 3, evento: 'llamada_timbrando', grupo: 'tecnico', del_numero: true },
  { id: 4, evento: 'disposicion_telefono', grupo: 'operativo', del_numero: true },
  { id: 5, evento: 'llamada_originada', grupo: 'operativo', del_numero: false },
  { id: 6, evento: 'grabacion_subida', grupo: 'tecnico', del_numero: false },
];
const ids = (/** @type {any[]} */ f) => f.map((x) => x.id);

test('R102.6 técnicos ocultos por defecto; la casilla los suma en su lugar', () => {
  assert.deepEqual(ids(filasVisibles(FILAS)), [1, 2, 4, 5]);
  assert.deepEqual(ids(filasVisibles(FILAS, { tecnicos: false, soloNumero: false })), [1, 2, 4, 5]);
  assert.deepEqual(ids(filasVisibles(FILAS, { tecnicos: true })), [1, 2, 3, 4, 5, 6]);
});

test('R102.6 «Solo este número» deja solo los eventos de llamadas a ese número', () => {
  assert.deepEqual(ids(filasVisibles(FILAS, { soloNumero: true })), [2, 4]);
});

test('R102.6 los dos filtros juntos', () => {
  assert.deepEqual(ids(filasVisibles(FILAS, { tecnicos: true, soloNumero: true })), [2, 3, 4]);
  assert.deepEqual(filasVisibles([], { tecnicos: true, soloNumero: true }), []);
  // Un grupo desconocido no es operativo: solo se ve con los técnicos (como un tipo sin traducción, R102.2).
  assert.deepEqual(ids(filasVisibles([{ id: 9, grupo: 'otro' }])), []);
  assert.deepEqual(ids(filasVisibles([{ id: 9, grupo: 'otro' }], { tecnicos: true })), [9]);
});

test('R102.5 el texto exacto del criterio, igual al del servidor', () => {
  assert.equal(SIN_CASOS, 'Ese número no tiene casos ni llamadas en este estudio');
});

test('R102.7 el pedido de la descarga: teléfono o caso, cuál y los mismos filtros', () => {
  const busqueda = { telefono: '099 123 456', casos: [{ caso_id: 7 }, { caso_id: 8 }] };
  assert.deepEqual(pedidoDescargaCaso(busqueda, { caso: 8, tecnicos: true, soloNumero: true }),
    { telefono: '099 123 456', caso: 8, tecnicos: true, solo_numero: true });
  assert.deepEqual(pedidoDescargaCaso(busqueda, { caso: 'todos' }),
    { telefono: '099 123 456', caso: 'todos', tecnicos: false, solo_numero: false });
  // Abierta por caso (desde la ficha o la auditoría de estudio): sin número buscado, el filtro no aplica.
  assert.deepEqual(pedidoDescargaCaso({ telefono: null, casos: [{ caso_id: 7 }] }, { caso: 7, soloNumero: true }),
    { caso_id: 7, caso: 7, tecnicos: false, solo_numero: false });
});

test('el listado de varios casos: estado con su motivo y por qué aparece', () => {
  assert.equal(textoEstadoCaso({ estado: 'cerrado', motivo_cierre: 'tope_intentos' }), 'cerrado (tope intentos)');
  assert.equal(textoEstadoCaso({ estado: 'disponible' }), 'disponible');
  assert.equal(textoEstadoCaso({}), '—');
  assert.equal(textoPorQue({ por_muestra: true, por_llamada: false }), 'en la muestra');
  assert.equal(textoPorQue({ por_muestra: false, por_llamada: true }), 'llamado desde el caso');
  assert.equal(textoPorQue({ por_muestra: true, por_llamada: true }), 'en la muestra y llamado');
  assert.equal(textoCuantos(3, 3), '3 eventos');
  assert.equal(textoCuantos(1, 1), '1 evento');
  assert.equal(textoCuantos(2, 5), '2 de 5 eventos');
});

// ───────────────────────────── C103: auditoría de estudio ─────────────────────────────

test('R103.1 pedidoDeFormulario: encuestadores vacío es todos, grupos y tipos ordenados, técnicos y corte', () => {
  assert.deepEqual(pedidoDeFormulario({ desde: '2026-03-01', hasta: '2026-03-07' }),
    { desde: '2026-03-01', hasta: '2026-03-07', encuestadores: [], categorias: [], tipos: [], incluir_tecnicos: false });
  assert.deepEqual(pedidoDeFormulario({ desde: '2026-03-01', hasta: '2026-03-07', encuestadores: ['u2', 'u1', 'u2', ''],
    categorias: ['Disposiciones', 'Asignaciones'], elegidos: ['caso_nota'], incluirTecnicos: true, corte: 991 }),
  { desde: '2026-03-01', hasta: '2026-03-07', encuestadores: ['u1', 'u2'], categorias: ['Asignaciones', 'Disposiciones'],
    tipos: ['caso_nota'], incluir_tecnicos: true, corte: 991 });
  // Sin corte (antes de «Ver») no va la clave: el servidor fija el de ahora.
  assert.ok(!('corte' in pedidoDeFormulario({ desde: 'a', hasta: 'b', corte: null })));
});

test('R103.2 «Pedir de nuevo»: el filtro guardado vuelve al formulario sin el corte', () => {
  const guardado = { desde: '2026-03-01', hasta: '2026-03-07', encuestadores: ['u1'], categorias: ['Asignaciones'],
    elegidos: ['caso_nota'], incluir_tecnicos: true, tipos: ['caso_asignado', 'caso_nota', 'llamada_timbrando'], corte: 991 };
  const f = formularioDePedido(guardado);
  assert.deepEqual(f, { desde: '2026-03-01', hasta: '2026-03-07', encuestadores: ['u1'], categorias: ['Asignaciones'],
    elegidos: ['caso_nota'], incluirTecnicos: true, corte: null });
  // Y vuelve a dar el mismo pedido (lo elegido, no la lista resuelta de la base).
  const p = pedidoDeFormulario(f);
  assert.deepEqual(p.tipos, ['caso_nota']);
  assert.deepEqual(p.categorias, ['Asignaciones']);
  assert.equal(p.incluir_tecnicos, true);
  assert.deepEqual(formularioDePedido(null).encuestadores, []);
});

test('R103.2 textoFiltroAuditoria: rango, encuestadores por nombre, grupos, tipos y técnicos', () => {
  const op = { encuestadores: [{ uid: 'u1', nombre: 'Ana Pérez' }, { uid: 'u2', nombre: 'Beto' }, { uid: 'u3', nombre: 'Carla' }] };
  assert.equal(textoFiltroAuditoria({ desde: '2026-03-01', hasta: '2026-03-07', categorias: [], elegidos: [] }, op),
    'del 01/03/2026 al 07/03/2026 · todos los encuestadores · solo operativos');
  assert.equal(textoFiltroAuditoria({ desde: '2026-03-07', hasta: '2026-03-07', encuestadores: ['u1'],
    categorias: ['Asignaciones', 'Disposiciones'], elegidos: [] }, op),
  'el 07/03/2026 · Ana Pérez · Asignaciones, Disposiciones');
  assert.equal(textoFiltroAuditoria({ desde: '2026-03-01', hasta: '2026-03-07', encuestadores: ['u3', 'u1', 'u2'],
    categorias: [], elegidos: ['caso_nota', 'pantalla'], incluir_tecnicos: true }, op),
  'del 01/03/2026 al 07/03/2026 · Ana Pérez, Beto y 1 más · 2 tipos, con técnicos');
  assert.equal(textoFiltroAuditoria({ desde: '2026-03-01', hasta: '2026-03-01', encuestadores: ['uid-x'], elegidos: [],
    incluir_tecnicos: true }), 'el 01/03/2026 · uid-x · todos los eventos');
  // Un pedido (de pedidoDeFormulario) trae lo elegido en `tipos`.
  assert.equal(textoFiltroAuditoria({ desde: '2026-03-01', hasta: '2026-03-01', tipos: ['caso_nota'] }),
    'el 01/03/2026 · todos los encuestadores · caso_nota');
});

test('textoEventos con singular y separador de miles', () => {
  assert.equal(textoEventos(1), '1 evento');
  assert.equal(textoEventos(0), '0 eventos');
  assert.match(textoEventos(857142), /^857.142 eventos$/);
});
