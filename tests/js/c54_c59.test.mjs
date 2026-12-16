// C54 a C59 (specs/INVOKE 2 — C54 a C59 mis números, CDR general, asignación, observabilidad y
// pruebas del cuestionario.md): la parte del navegador que no necesita DOM.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { contador, cuentasMarcar, quitados, textoQuitar } from '../../web/js/asignacion.js';
import { avisoCierre, textoCierre, tipoDeCierre } from '../../web/js/estacion-reglas.js';
import { SIN_DATO, bytes, htmlObservabilidad, num, pct } from '../../web/js/observabilidad.js';

// ─────────────────────────── C56 ───────────────────────────

const casillas = [
  { uid: 'a', activo: true, visible: true, tildado: false },
  { uid: 'b', activo: true, visible: true, tildado: true },
  { uid: 'c', activo: false, visible: true, tildado: true },   // desactivado que ya estaba asignado
  { uid: 'd', activo: false, visible: true, tildado: false },  // desactivado sin asignar (no debería verse, pero por las dudas)
  { uid: 'e', activo: true, visible: false, tildado: false },  // lo esconde el filtro
  { uid: 'f', activo: true, visible: false, tildado: true },
];

test('R56.1: los botones actúan solo sobre lo visible; marcar saltea a los desactivados', () => {
  const { marcar, desmarcar } = cuentasMarcar(casillas);
  assert.deepEqual(marcar, ['a']);
  assert.deepEqual(desmarcar, ['b', 'c'], 'desmarcar sí quita a un desactivado asignado');
  assert.deepEqual(cuentasMarcar([]), { marcar: [], desmarcar: [] }, 'con N = 0 el botón se apaga');
});

test('R56.5: el contador cuenta lo tildado sobre el total', () => {
  assert.equal(contador(casillas), '3 de 6 asignados');
});

test('R56.2: quitados son los que estaban y ya no están tildados', () => {
  assert.deepEqual(quitados(new Set(['a', 'b', 'c']), ['b', 'z']), ['a', 'c']);
  assert.deepEqual(quitados(['a'], ['a', 'b']), [], 'si solo se suman, no hay aviso');
});

test('R56.2: el texto del aviso usa las cuentas de la base', () => {
  const c = { quitados: Array.from({ length: 12 }, (_, i) => ({ nombre: `E${i}` })), en_sesion: 3, reservas: 7 };
  assert.equal(textoQuitar(c, 'Satisfacción 2027'),
    'Vas a quitar a 12 encuestadores de «Satisfacción 2027». 3 están trabajando en este estudio ahora: terminan la llamada en curso y vuelven a la elección de estudio. Se liberan 7 reservas, que vuelven al pool como agendas generales.');
  assert.equal(textoQuitar({ quitados: [{ nombre: 'Ana' }], en_sesion: 0, reservas: 1 }, 'X'),
    'Vas a quitar a 1 encuestador de «X». Se libera 1 reserva, que vuelve al pool como agenda general.');
});

test('R56.4: el puesto dice «Te quitaron de este estudio» y vuelve a la elección', () => {
  assert.equal(tipoDeCierre('quitado_del_estudio'), 'ajeno');
  assert.equal(avisoCierre('quitado_del_estudio'), 'Te quitaron de este estudio.');
  assert.equal(textoCierre({ motivo: 'quitado_del_estudio' }, '15:42'),
    'Tu sesión se cerró a las 15:42 porque te quitaron de este estudio.');
});

// ─────────────────────────── C54 ───────────────────────────

import { hoyEn, htmlNumeros, porQueApagado, problemaRango, rangoAtajo, sumarDias, tasa } from '../../web/js/mis-numeros-reglas.js';

test('R54.2: los atajos y el día de hoy en la zona', () => {
  assert.deepEqual(rangoAtajo('hoy', '2027-03-10'), { desde: '2027-03-10', hasta: '2027-03-10' });
  assert.deepEqual(rangoAtajo('ayer', '2027-03-01'), { desde: '2027-02-28', hasta: '2027-02-28' });
  assert.deepEqual(rangoAtajo('semana', '2027-03-03'), { desde: '2027-02-25', hasta: '2027-03-03' });
  assert.deepEqual(rangoAtajo('mes', '2027-03-17'), { desde: '2027-03-01', hasta: '2027-03-17' });
  assert.equal(sumarDias('2027-12-31', 1), '2028-01-01');
  // 02:30 UTC del 11 son las 23:30 del 10 en Montevideo.
  assert.equal(hoyEn(new Date('2027-03-11T02:30:00Z'), 'America/Montevideo'), '2027-03-10');
});

test('R54.2: rango libre de hasta 92 días', () => {
  assert.equal(problemaRango('2027-01-01', '2027-04-02'), '');
  assert.match(problemaRango('2027-01-01', '2027-04-03'), /92/);
  assert.match(problemaRango('2027-01-02', '2027-01-01'), /anterior/);
});

test('R54.1: con llamada o caso abierto el acceso dice por qué', () => {
  assert.equal(porQueApagado({ caso: null, llamada: null }), '');
  assert.match(porQueApagado({ caso: { id: 1 }, llamada: null }), /caso/);
  assert.match(porQueApagado({ caso: { id: 1 }, llamada: 'x' }), /llamada/);
});

test('R54.3 y R54.4: la tabla, «—» sin horas y las administrativas aparte', () => {
  assert.equal(tasa(null), '—');
  assert.equal(tasa(1.5), '1,5');
  const h = htmlNumeros({ estudios: [{ nombre: 'A <b>', codigo: 'A1', completas: 2, horas_sesion: '1.50', completas_por_hora: 1.33 }],
    total: { completas: 2, horas_sesion: 1.5, completas_por_hora: 1.33 },
    telefono: [{ codigo: 6, etiqueta: 'No contesta', encuestador: 2, sistema: 1, total: 3 }], encuesta: [], administrativas: 2 });
  assert.match(h, /A &lt;b&gt;/);
  assert.match(h, /No contesta<\/td><td class="num">2<\/td><td class="num">1<\/td><td class="num">3/);
  assert.match(h, /Además, 2 llamadas administrativas/);
  assert.match(htmlNumeros({ estudios: [], total: {}, telefono: [], encuesta: [], administrativas: 0 }), /No trabajaste/);
});

// ─────────────────────────── C58 ───────────────────────────
import { readFileSync } from 'node:fs';
import { cuadroInicial, desdeReal, guiaElegida, htmlSelectorGuia, paraSimular, problemaPropiedad, proporcional, reescalar } from '../../web/js/guia-simulada.js';
import { Motor } from '../../web/js/motor.js';
import { simular } from '../../web/js/simulador.js';

const DEF_GUIA = JSON.parse(readFileSync(new URL('../compartidos/definiciones_c58.json', import.meta.url), 'utf8')).guia;
const CATALOGO = [
  { clave: 'zona', etiqueta: 'Zona', tipo: 'categorica', categorias: [{ clave: 'mvd', etiqueta: 'Montevideo' }, { clave: 'int', etiqueta: 'Interior' }, { clave: 'vieja', etiqueta: 'Vieja', activa: false }] },
  { clave: 'edad', etiqueta: 'Edad', tipo: 'numerica', categorias: [] },
];

test('R58.1: el reparto proporcional suma exactamente el total, por el resto mayor', () => {
  assert.deepEqual(proporcional([1, 1, 1], 10), [4, 3, 3]);
  assert.deepEqual(proporcional([3, 1], 7), [5, 2]);
  assert.deepEqual(proporcional([0, 0], 5), [0, 5], 'sin pesos, todo a la última fila («sin valor»)');
  assert.deepEqual(proporcional([], 5), []);
});

test('R58.1: al cambiar N se reescala manteniendo proporciones', () => {
  const cuadro = { zona: { tipo: /** @type {const} */ ('categorica'), filas: [{ valor: 'mvd', n: 60 }, { valor: 'int', n: 40 }, { sin_valor: true, n: 0 }] } };
  const r = reescalar(cuadro, 25);
  assert.deepEqual(r.zona.filas.map((f) => f.n), [15, 10, 0]);
  assert.equal(problemaPropiedad(r.zona, 25), '');
});

test('R58.1: el cuadro inicial sigue el catálogo y avisa lo que no está', () => {
  const c = cuadroInicial(['zona', 'edad', 'nombre'], CATALOGO, 50);
  assert.deepEqual(c.zona.filas.map((f) => f.valor ?? '(sin)'), ['mvd', 'int', '(sin)'], 'la categoría desactivada no aparece');
  assert.equal(c.zona.filas.at(-1)?.n, 50, 'todo empieza en «sin valor»');
  assert.equal(c.edad.tipo, 'numerica');
  assert.match(c.nombre.aviso ?? '', /no existe en el catálogo/);
});

test('R58.1: la fila dice cuánto falta o sobra y Simular se apaga', () => {
  const p = { tipo: /** @type {const} */ ('numerica'), filas: [{ desde: 18, hasta: 40, n: 30 }, { sin_valor: true, n: 10 }] };
  assert.equal(problemaPropiedad(p, 50), 'Faltan 10 para llegar a 50.');
  assert.equal(problemaPropiedad(p, 35), 'Sobran 5: tienen que sumar 35.');
  assert.match(problemaPropiedad({ ...p, filas: [{ desde: 40, hasta: 18, n: 40 }] }, 40), /mayor o igual/);
  assert.match(problemaPropiedad({ tipo: 'texto', filas: [{ valor: ' ', n: 40 }] }, 40), /Escribí el valor/);
});

test('R58.2: copiar la guía real la escala a N', () => {
  const cuadro = cuadroInicial(['zona'], CATALOGO, 10);
  const real = { zona: { tipo: 'categorica', filas: [{ valor: 'mvd', texto: 'Montevideo', n: 300 }, { valor: 'int', texto: 'Interior', n: 100 }, { sin_valor: true, n: 100 }] } };
  assert.deepEqual(desdeReal(real, cuadro, 10).zona.filas.map((f) => f.n), [6, 2, 2]);
});

test('R58.3: el cuadro de la interfaz llega al simulador y la rama del Interior se recorre', () => {
  const cuadro = { zona: { tipo: /** @type {const} */ ('categorica'), filas: [{ valor: 'mvd', texto: 'Montevideo', n: 0 }, { valor: 'int', texto: 'Interior', n: 20 }, { sin_valor: true, n: 0 }] },
    edad: { tipo: /** @type {const} */ ('numerica'), filas: [{ desde: 61, hasta: 90, n: 20 }, { sin_valor: true, n: 0 }] } };
  const res = simular(DEF_GUIA, { n: 20, semilla: 3, guia: paraSimular(cuadro) });
  assert.equal(res.alcanzadas.P4, 20);
  assert.deepEqual(res.guia.zona, [{ valor: 'Interior', entrevistas: 20, con_fin: 20 }]);
});

test('R58.5: con zona = Interior, la vista previa recorre la rama del Interior', () => {
  const { guia, textos } = guiaElegida({ zona: 'int', edad: '' }, CATALOGO);
  assert.deepEqual(guia, { zona: 'int' }, '«sin valor» no entra en la guía');
  assert.equal(textos.zona, 'Interior', 'el texto muestra la etiqueta');
  const m = new Motor(DEF_GUIA, guia, 1, textos);
  const r = m.siguiente('P1', { EDAD: 40 });
  assert.equal(r.pantalla, 'P3');
  const sin = new Motor(DEF_GUIA, {}, 1, {});
  assert.equal(sin.siguiente('P1', { EDAD: 40 }).pantalla, 'P2', 'sin elegir nada, como hoy');
  const html = htmlSelectorGuia(['zona', 'edad'], CATALOGO, { zona: 'int' });
  assert.match(html, /<option value="int" selected>Interior<\/option>/);
  assert.doesNotMatch(html, /Vieja/);
});

// ─────────────────────────── C59 ───────────────────────────
import { MOTIVOS, cabecera, llaveEntrevista, motivoDe, tokenDeHash } from '../../web/js/prueba-reglas.js';

test('R59.3: el token sale de lo que va después del #, y nada más', () => {
  const t = 'FxTur8zBS89avtXEit7G3rQWXkFqp5Is8FfHpRqrEhM';
  assert.equal(tokenDeHash(`#${t}`), t);
  assert.equal(tokenDeHash(''), '');
  assert.equal(tokenDeHash('#corto'), '');
  assert.equal(tokenDeHash('#<script>alert(1)</script>xxxxxxxxxxxxxxxx'), '');
  assert.equal(llaveEntrevista(t), `invoke-prueba:${t.slice(0, 16)}`);
});

test('R59.3: arriba dice de qué estudio, qué borrador y que no son datos de campo', () => {
  const c = cabecera({ estudio: 'Satisfacción', borrador_en: '2026-12-16T15:00:00Z', revision: 7 }, 'America/Montevideo');
  assert.equal(c, 'Prueba del cuestionario de Satisfacción · borrador del 16/12/2026, revisión 7. Las respuestas no son datos de campo.');
});

test('R59.3: dice cuál de los cuatro motivos, y solo esos', () => {
  assert.deepEqual(Object.keys(MOTIVOS), ['invalido', 'vencido', 'revocado', 'tope']);
  assert.equal(motivoDe({ detalle: { motivo: 'vencido' } }), 'vencido');
  assert.equal(motivoDe({ detalle: { motivo: 'otro' } }), null);
  assert.equal(motivoDe(new Error('x')), null);
});

// ─────────────────────────── C57 ───────────────────────────

const periodoQ = (m, d, x = {}) => ({ muestras: m, degradadas: d, degradadas_pct: m ? d / m : null, jitter_p50: null, jitter_p95: null,
  perdida_p50: null, perdida_p95: null, rtt_p50: null, rtt_p95: null, ...x });
const periodoT = { originadas: 0, atendidas: 0, atendidas_pct: null, contestador: 0, fallas_tronco: 0, administrativas: 0,
  abandono: null, causas: [], fallas_por_causa: [] };
const ESTADO = {
  ahora: '2026-12-16T21:00:00+00:00', zona: 'America/Montevideo', panel_infra: null,
  general: { semaforo: 'rojo', motivos: ['Servicios: sala: último latido hace 10 min'] },
  servicios: { semaforo: 'rojo', regla: 'r', motivos: ['sala: último latido hace 10 min'], servicios: [
    { servicio: 'ari', semaforo: 'verde', motivo: null, instancias: [{ instancia: 'pbx', revision: 'ari-00012', hace: '5 s', segundos: 5,
      datos: { asterisk: true, tronco: null, llamadas: 3 }, semaforo: 'verde', reemplazada: false }] },
    { servicio: 'sala', semaforo: 'rojo', motivo: 'último latido hace 10 min', instancias: [{ instancia: 'x', revision: null, hace: '10 min',
      segundos: 600, datos: {}, semaforo: 'rojo', reemplazada: false }] },
    { servicio: 'descargas', semaforo: 'gris', motivo: 'sin ejecuciones', instancias: [] }] },
  base: { semaforo: 'verde', regla: 'r', motivos: [], tamano: 3 * 1024 ** 3, tablas: [{ tabla: 'evento', bytes: 2048 }], conexiones: [{ servicio: 'invoke-api', n: 4 }],
    en_uso: 4, maximo: 100, uso_conexiones: 0.04, largas: [], disco: null, uso_disco: null, historia: [], dias_al_80: null },
  telefonia: { semaforo: 'verde', regla: 'r', motivos: [], en_curso: 2, hora: periodoT, hoy: periodoT },
  calidad: { semaforo: 'gris', regla: 'r', motivos: [],
    puesto: { hora: periodoQ(0, 0), hoy: periodoQ(0, 0), peores: [], por_turn: 0 },
    tronco: { hora: periodoQ(1, 0, { jitter_p50: 4 }), hoy: periodoQ(1, 0, { tx_jitter_p50: null, tx_perdida_p50: null }) } },
};

test('R57.4: un servicio en rojo pinta la pantalla en rojo y dice cuál', () => {
  const h = htmlObservabilidad(ESTADO);
  assert.match(h, /id="obs-general"><span class="est est-no_ficho" data-semaforo="rojo">/);
  assert.match(h, /Servicios: sala: último latido hace 10 min/);
  assert.match(h, /Asterisk: conectado · tronco: sin dato · 3 en curso/);
  assert.match(h, /INVOKE_PANEL_MONITOREO_URL/);
  assert.match(htmlObservabilidad({ ...ESTADO, panel_infra: 'https://console.cloud.google.com/monitoring/dashboards/x' }),
    /href="https:\/\/console\.cloud\.google\.com\/monitoring\/dashboards\/x"[^>]*>Infraestructura en Google Cloud/);
});

test('R57.5: un dato que no llegó dice «sin dato», no 0', () => {
  assert.equal(pct(null), SIN_DATO);
  assert.equal(num(undefined, 'ms'), SIN_DATO);
  assert.equal(num(0, 'ms'), '0 ms');
  assert.equal(pct(0), '0 %');
  const h = htmlObservabilidad(ESTADO);
  assert.match(h, /RTCP\): jitter sin dato, pérdida sin dato/);
  assert.equal(bytes(3 * 1024 ** 3), '3 GB');
});
