// C100 (specs/INVOKE 2 — C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md): la parte del
// navegador que no necesita DOM. Lo que es regla vive en la base: tests/test_c100.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { AVISO_EN_CAMPO, AYUDA_FRANJAS, LEYENDA_CONTROL_FRANJAS, NOTA_SIN_FRANJAS, htmlControlFranjas, htmlFranjas } from '../../web/js/franjas.js';
import { NO_CORRESPONDE, esNoElegible, liberadoPorRecalculo, textoNoCorresponde } from '../../web/js/estacion-reglas.js';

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

test('R100.8: la ayuda de las franjas no contradice al interruptor', () => {
  // «Un día sin franjas no se llama» vale solo con el control prendido: apagado, el reintento solo respeta la espera.
  assert.match(AYUDA_FRANJAS, /Con el control de franjas prendido, un día sin franjas no se llama: el reintento lo saltea/);
  assert.match(AYUDA_FRANJAS, /apagado, el reintento solo respeta la espera/);
  assert.ok(htmlFranjas({ franjas }, true).includes(AYUDA_FRANJAS));
});

test('R100.8: un estudio sin franjas guarda sus parámetros (no manda la lista vacía)', () => {
  // Sin franjas en la pantalla ni en el estudio, el Guardar no manda `franjas` (el servidor tampoco la rechaza).
  const admin = fuente('js/admin.js');
  assert.match(admin, /if \(franjas\.length \|\| \(S\.estudio\?\.franjas \|\| \[\]\)\.length\) d\.franjas = franjas;/);
});

// ─────────────────────────── R100.2 y P1: aviso previo, estado y Observabilidad ───────────────────────────

import { CONSULTA_MS, enCurso, filasConsecuencias, hayConsecuencias, htmlConsecuencias, htmlRecalculos, numero, textoEstadoRecalculo }
  from '../../web/js/recalculo-reglas.js';

const TOTALES = { reprogramado: 1240, cerrado: { tope_intentos: 30, tope_disposicion: 0, tope_franjas: 5 },
  reabierto: { tope: 10, fuera_de_cuota: 2 }, sacado_de_pantalla: 3, no_reabre_suplente: 0 };
const ZONA = 'America/Montevideo';

test('R100.2: las filas del aviso, en orden y sin las que dan cero', () => {
  assert.deepEqual(filasConsecuencias(TOTALES), [
    ['Se reprograman', 1240], ['Se cierran por tope de intentos', 30], ['Se cierran por tope de franjas', 5],
    ['Se reabren por tope', 10], ['Se reabren por Fuera de Cuota', 2], ['Salen de la pantalla de un encuestador', 3]]);
  assert.deepEqual(filasConsecuencias(null), []);
  assert.equal(numero(12000), '12.000');
  assert.equal(numero(1240), '1.240');
  assert.equal(numero(999), '999');
});

test('R100.2: el aviso se muestra solo si dispara y algún caso cambia', () => {
  assert.equal(hayConsecuencias({ dispara: true, totales: TOTALES }), true);
  const cero = { reprogramado: 0, cerrado: {}, reabierto: {}, sacado_de_pantalla: 0, no_reabre_suplente: 0 };
  assert.equal(hayConsecuencias({ dispara: true, totales: cero }), false);       // recalcula, pero ningún caso cambia
  assert.equal(hayConsecuencias({ dispara: false, no_dispara: 'sin_cambios', totales: null }), false);
  const h = htmlConsecuencias({ dispara: true, totales: TOTALES, casos: 12000, texto: 'Al guardar se recalcula el estudio: <x>' });
  assert.match(h, /id="recalculo-aviso"/);
  assert.match(h, /&lt;x&gt;/);
  assert.match(h, /<td>Se reprograman<\/td><td class="num">1\.240<\/td>/);
  assert.match(h, /los 12\.000 casos del estudio/);
  assert.match(h, /«Volver» no guarda nada/);
});

test('P1: «Recalculando: 4.200 de 12.000 casos» y «Recalculado el 25/12 a las 14:32 por …»', () => {
  assert.equal(textoEstadoRecalculo(null, ZONA), '');
  const corriendo = { estado: 'corriendo', hechos: 4200, total: 12000, trabado: false };
  assert.equal(textoEstadoRecalculo(corriendo, ZONA), 'Recalculando: 4.200 de 12.000 casos');
  assert.equal(textoEstadoRecalculo({ ...corriendo, estado: 'pendiente', hechos: 0 }, ZONA), 'Recalculando: 0 de 12.000 casos');
  assert.match(textoEstadoRecalculo({ ...corriendo, trabado: true }, ZONA), /demorado: se volvió a lanzar/);
  assert.equal(enCurso(corriendo), true);
  assert.equal(CONSULTA_MS, 3000);
  const fin = { estado: 'terminado', terminado_en: '2026-12-25T17:32:00Z', pedido_por: 'uid-ana', pedido_por_nombre: 'Ana',
    totales: { reprogramado: 1240, cerrado: { tope_intentos: 30, tope_disposicion: 0, tope_franjas: 5 }, reabierto: { tope: 10, fuera_de_cuota: 2 } } };
  assert.equal(textoEstadoRecalculo(fin, ZONA), 'Recalculado el 25/12 a las 14:32 por Ana: 1.240 reprogramados, 35 cerrados, 12 reabiertos');
  assert.equal(enCurso(fin), false);
  const uno = { ...fin, totales: { reprogramado: 1, cerrado: { tope_intentos: 1 }, reabierto: {} } };
  assert.match(textoEstadoRecalculo(uno, ZONA), /: 1 reprogramado, 1 cerrado, 0 reabiertos$/);
  assert.match(textoEstadoRecalculo({ estado: 'fallido', pedido_en: '2026-12-25T17:32:00Z', error: 'se cayó' }, ZONA),
    /falló: se cayó\. Se reintenta desde Observabilidad\./);
  assert.match(textoEstadoRecalculo({ estado: 'abandonado', pedido_en: '2026-12-25T17:32:00Z', reemplazado_por: 9 }, ZONA),
    /se reemplazó por uno más nuevo/);
});

test('P1: Observabilidad lista los recálculos con su duración, el error y Reintentar en el fallido', () => {
  const b = { semaforo: 'amarillo', regla: 'r', motivos: ['E1: el recálculo 8 falló'], recalculos: [
    { id: 8, estudio: 'E1', estado: 'fallido', pedido_en: '2026-12-25T17:32:00Z', pedido_por: 'u', pedido_por_nombre: 'Ana',
      hechos: 500, total: 12000, duracion_s: 125, error: 'la base no respondió', trabado: false },
    { id: 7, estudio: 'E1', estado: 'terminado', pedido_en: '2026-12-25T16:00:00Z', pedido_por: 'u', pedido_por_nombre: 'Ana',
      hechos: 12000, total: 12000, duracion_s: 40, error: null, trabado: false },
    { id: 6, estudio: 'E2', estado: 'corriendo', pedido_en: '2026-12-25T16:00:00Z', pedido_por: 'u', hechos: 1, total: 3,
      duracion_s: 300, error: null, trabado: true }] };
  const h = htmlRecalculos(b, ZONA);
  assert.equal((h.match(/data-reintentar-recalculo=/g) || []).length, 1);
  assert.match(h, /data-reintentar-recalculo="8">Reintentar</);
  assert.match(h, /la base no respondió/);
  assert.match(h, /2 min 5 s/);
  assert.match(h, /500 \/ 12\.000/);
  assert.match(h, /trabado/);
  assert.match(htmlRecalculos({ recalculos: [] }, ZONA), /Ningún recálculo/);
  // La pantalla de Observabilidad suma el bloque (el resto de la pantalla lo prueba tests/js/c54_c59.test.mjs).
  assert.match(fuente('js/observabilidad.js'), /bloque\('Recálculos de casos', e\.recalculos, htmlRecalculos\(e\.recalculos, e\.zona\)\)/);
});

test('R100.2 y P1: la pantalla pregunta antes de guardar y muestra el estado junto a Guardar', () => {
  const admin = fuente('js/admin.js');
  assert.match(admin, /\/recalculo\/consecuencias/);
  assert.match(admin, /\/cuotas\/consecuencias/);
  assert.match(admin, /Guardar y recalcular/);
  assert.match(admin, /data-no>Volver</);
  assert.match(admin, /id="recalculo-estado"/);
  assert.match(admin, /\/api\/recalculos\/\$\{b\.dataset\.reintentarRecalculo\}\/reintentar/);
  // El aviso va antes del PATCH, en Guardar y en las cuotas (crear, editar y borrar).
  assert.ok(admin.indexOf('confirmarRecalculo(`/api/estudios/${e.id}/recalculo/consecuencias`') < admin.indexOf('guardarParametros(d);\n    };'));
  assert.equal((admin.match(/confirmarRecalculo\(`\/api\/estudios\/\$\{S\.estudio\.id\}\/cuotas\/consecuencias`/g) || []).length, 2);
});

// ─────────────────────────── R100.6 ───────────────────────────

const liberado = (/** @type {any} */ extra = {}) => ({
  tipo: 'caso_liberado', caso_id: 7, participante_id: 3,
  datos: { motivo: 'recalculo', automatica: true, recalculo: 12, por: 'proximo_intento',
           detalle: 'Este caso ya no corresponde llamarlo: su próximo intento es el 25/12 a las 16:30' },
  ...extra,
});

test('R100.6: el puesto suelta el caso que un recálculo le sacó de la pantalla, si todavía no llamó', () => {
  assert.equal(liberadoPorRecalculo(liberado(), { casoId: 7, llamada: null }), true);
  // Con la llamada originada o conectada el servidor no lo saca; un aviso de otro caso o de otra liberación, tampoco.
  assert.equal(liberadoPorRecalculo(liberado(), { casoId: 7, llamada: 'abc' }), false);
  assert.equal(liberadoPorRecalculo(liberado(), { casoId: 8, llamada: null }), false);
  assert.equal(liberadoPorRecalculo(liberado(), { casoId: null, llamada: null }), false);
  assert.equal(liberadoPorRecalculo(liberado({ datos: { motivo: 'saltado', salteo: true } }), { casoId: 7, llamada: null }), false);
  assert.equal(liberadoPorRecalculo(liberado({ datos: { motivo: 'telefono_no_discable' } }), { casoId: 7, llamada: null }), false);
  assert.equal(liberadoPorRecalculo({ ...liberado(), tipo: 'caso_asignado' }, { casoId: 7, llamada: null }), false);
});

test('R100.6: «Este caso ya no corresponde llamarlo: <motivo>»', () => {
  assert.equal(NO_CORRESPONDE, 'Este caso ya no corresponde llamarlo');
  assert.equal(textoNoCorresponde(liberado().datos.detalle), 'Este caso ya no corresponde llamarlo: su próximo intento es el 25/12 a las 16:30');
  assert.equal(textoNoCorresponde('está cerrado (llegó al tope de intentos)'),
    'Este caso ya no corresponde llamarlo: está cerrado (llegó al tope de intentos)');
  assert.equal(textoNoCorresponde(''), 'Este caso ya no corresponde llamarlo.');
  assert.equal(textoNoCorresponde(undefined), 'Este caso ya no corresponde llamarlo.');
});

test('R100.6: el rechazo del servidor se reconoce por su detalle, no por el texto', () => {
  assert.equal(esNoElegible({ message: 'Este caso ya no corresponde llamarlo: está cerrado', estado: 409,
                              detalle: { motivo: 'no_elegible', por: 'cerrado' } }), true);
  assert.equal(esNoElegible({ message: 'ese caso no está asignado a vos', estado: 409 }), false);
  assert.equal(esNoElegible({ message: 'No hay canales libres', detalle: { motivo: 'sin_canales' } }), false);
});

test('R100.6: el puesto escucha la liberación de la sala y, sin la sala, lo sabe en su próxima consulta', () => {
  const est = fuente('js/estacion.js');
  assert.match(est, /case 'caso_liberado':\n[^]*?liberadoPorRecalculo\(m, \{ casoId: S\.caso\?\.id, llamada: S\.llamada \}\)[^]*?casoSoltado\(textoNoCorresponde\(m\.datos\?\.detalle\)\)/);
  // Soltar el caso: lo dice, vuelve a disponible si no estaba en pausa y pide el siguiente.
  assert.match(est, /async function casoSoltado\(texto\) \{\n  toast\(texto, 'err'\);[^]*?'\/api\/estacion\/estado', \{ estado: 'disponible' \}[^]*?await siguienteOEsperar\(\);\n\}/);
  // Un 409 «no elegible» resincroniza con el texto del servidor; GET /api/estacion/caso trae `liberado`.
  assert.match(est, /esNoElegible\(e\) && S\.sesion\) \{ resincronizar\(String\(e\.message\)\)/);
  assert.match(est, /const \{ caso, liberado \} = await api\('GET', '\/api\/estacion\/caso'\);/);
});
