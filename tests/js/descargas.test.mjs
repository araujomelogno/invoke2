// C20: reglas puras de la vista «Descargar grabaciones» (R20.1 a R20.4 de
// specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { avisoSinGrabacion, duracionTotal, estadoPedido, hayEnCurso, partesEstimadas, quedan, rangoPorDefecto, tamano, textoFiltro }
  from '../../web/js/descargas-reglas.js';

const ahora = new Date(2026, 11, 9, 12, 0);

test('el peso se lee en KB, MB o GB', () => {
  assert.equal(tamano(0), '0 KB');
  assert.equal(tamano(950_000), '950 KB');
  assert.equal(tamano(12_400_000), '12 MB');
  assert.equal(tamano(4_700_000_000), '4,7 GB');
});

test('la duración total', () => {
  assert.equal(duracionTotal(0), '0 min');
  assert.equal(duracionTotal(20), 'menos de un minuto');
  assert.equal(duracionTotal(45 * 60), '45 min');
  assert.equal(duracionTotal(3 * 3600 + 20 * 60), '3 h 20 min');
  assert.equal(duracionTotal(2 * 3600), '2 h');
});

test('el formulario abre con la última semana, hoy incluido', () => {
  assert.deepEqual(rangoPorDefecto(ahora), { desde: '2026-12-03', hasta: '2026-12-09' });
  assert.deepEqual(rangoPorDefecto(new Date(2026, 0, 2)), { desde: '2025-12-27', hasta: '2026-01-02' });
});

test('el filtro en una línea, con nombres en lugar de códigos', () => {
  const op = { telefono: [{ codigo: 4, etiqueta: 'Contestó' }], encuesta: [{ codigo: 3, etiqueta: 'Completa' }],
    encuestadores: [{ uid: 'a', nombre: 'Ana' }, { uid: 'b', nombre: 'Bruno' }, { uid: 'c', nombre: 'Carla' }, { uid: 'd', nombre: 'Dani' }] };
  assert.equal(textoFiltro({ desde: '2026-12-01', hasta: '2026-12-09' }, op), 'del 01/12/2026 al 09/12/2026');
  assert.equal(textoFiltro({ desde: '2026-12-09', hasta: '2026-12-09', disp_tel: [4], disp_enc: [3, 7], encuestadores: ['a', 'b'] }, op),
    'el 09/12/2026 · teléfono 4 Contestó · encuesta 3 Completa, 7 · Ana y Bruno');
  assert.equal(textoFiltro({ desde: '2026-12-09', hasta: '2026-12-09', encuestadores: ['a', 'b', 'c', 'd'] }, op),
    'el 09/12/2026 · Ana, Bruno y 2 más');
  assert.equal(textoFiltro({ desde: '2026-12-09', hasta: '2026-12-09', caso: 17, numero_llamado: '099 1', numero_original: '098' }),
    'el 09/12/2026 · caso 17 · llamado al 099 1 · número original 098');
});

test('el estado del pedido', () => {
  assert.equal(estadoPedido({ estado: 'en_cola' }, ahora).texto, 'en cola');
  assert.equal(estadoPedido({ estado: 'armando', progreso: 40 }, ahora).texto, 'armando · 40 %');
  const lista = { estado: 'lista', vence_en: new Date(2026, 11, 10, 9).toISOString() };
  assert.equal(estadoPedido(lista, ahora).clave, 'lista');
  assert.equal(estadoPedido(lista, new Date(2026, 11, 10, 9, 1)).clave, 'vencida', 'R20.4: a las 24 horas vence');
  assert.equal(estadoPedido({ ...lista, vencida: true }, ahora).clave, 'vencida');
  assert.equal(estadoPedido({ estado: 'fallo' }, ahora).texto, 'falló');
  assert.ok(hayEnCurso([{ estado: 'lista' }, { estado: 'armando' }]));
  assert.ok(!hayEnCurso([{ estado: 'lista' }, { estado: 'fallo' }]));
});

test('el aviso de las llamadas sin grabación dice por qué', () => {
  assert.deepEqual(avisoSinGrabacion({ sin_grabar: 0, por_subir: 0, modo_discado: 'preview', muestreo_grabacion: 0.1 }), []);
  const [a] = avisoSinGrabacion({ sin_grabar: 9, por_subir: 0, modo_discado: 'power', muestreo_grabacion: 0.1 });
  assert.match(a, /^9 llamadas del filtro no se grabaron: .*muestreo \(10 %/);
  const [b, c] = avisoSinGrabacion({ sin_grabar: 1, por_subir: 2, modo_discado: 'preview', muestreo_grabacion: 0.1 });
  assert.equal(b, '1 llamada del filtro no se grabó.');
  assert.match(c, /^2 grabaciones están todavía en el PBX/);
});

test('las partes y lo que le queda al enlace', () => {
  assert.equal(partesEstimadas(0), 1);
  assert.equal(partesEstimadas(4e9), 1);
  assert.equal(partesEstimadas(4e9 + 1), 2);
  assert.equal(quedan(new Date(2026, 11, 10, 9, 30).toISOString(), ahora), '21 h 30 min');
  assert.equal(quedan(new Date(2026, 11, 9, 12, 5).toISOString(), ahora), '5 min');
  assert.equal(quedan(new Date(2026, 11, 9, 11).toISOString(), ahora), '0 min');
});
