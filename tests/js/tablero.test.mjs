// Tablero de operativos: gráficos SVG y piezas puras de la página
// (specs/INVOKE 2 — Tablero propio de operativos (Fase 2).md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { barrasTasa, completasContraObjetivo, diaCorto, escala, escalonesN, escapar, grillaAbandono, techo } from '../../web/js/graficos.js';
import { VISTAS, conFormato, consultaPeriodo, hoyEn, nombreExcel, sumarDias, vistasPara } from '../../web/js/tablero-vistas.js';

const N = {
  desde: '2026-12-01T03:00:00Z', hasta: '2026-12-02T03:00:00Z', inicial: 1.5,
  escalones: [
    { t: '2026-12-01T13:30:00Z', n: 1.75, n_anterior: 1.5, motivo: 'contacto observado bajo', origen: 'pacer' },
    { t: '2026-12-01T21:00:00Z', n: 1.25, n_anterior: 1.75, motivo: 'ajuste manual <desde la consola>', origen: 'supervisor' },
  ],
};

test('N es escalonado: el camino solo tiene tramos horizontales y verticales', () => {
  const svg = escalonesN(N);
  const d = /class="escalones" d="([^"]+)"/.exec(svg)?.[1];
  assert.ok(d, 'falta el camino');
  // Solo M (inicio), H y V: ninguna L ni curva, que serían una interpolación.
  assert.match(d, /^M[\d.]+ [\d.]+( [HV][\d.]+)+$/);
  assert.equal((d.match(/V/g) || []).length, N.escalones.length);
});

test('cada escalón de N lleva su motivo y su origen', () => {
  const svg = escalonesN(N);
  const marcas = svg.match(/<circle class="ajuste[^"]*"[^>]*><title>[^<]*<\/title><\/circle>/g) || [];
  assert.equal(marcas.length, 2);
  assert.match(marcas[0], /1\.5 → 1\.75 \(pacer\): contacto observado bajo/);
  assert.match(marcas[1], /\(supervisor\): ajuste manual &lt;desde la consola&gt;/);
});

test('N sin ajustes en el período es una recta horizontal en el valor vigente', () => {
  const svg = escalonesN({ ...N, escalones: [] });
  const d = /class="escalones" d="([^"]+)"/.exec(svg)?.[1] ?? '';
  assert.match(d, /^M[\d.]+ [\d.]+ H[\d.]+$/);
});

test('las barras respetan la regla de los 30 casos: sin base, texto «x de y» y sin barra', () => {
  const svg = barrasTasa([
    { etiqueta: 'manana', tasa: { valor: 0.42, texto: '42,0 %', porcentaje: true } },
    { etiqueta: 'tarde', tasa: { valor: 0.5, texto: '6 de 12', porcentaje: false } },
  ]);
  assert.equal((svg.match(/class="barra"/g) || []).length, 1);
  assert.match(svg, /class="sin-base"[^>]*>6 de 12</);
});

test('completas contra objetivo: línea acumulada, barras por día y objetivo punteado', () => {
  const serie = [{ dia: '2026-12-01', completas: 4, acumuladas: 4 }, { dia: '2026-12-02', completas: 0, acumuladas: 4 },
    { dia: '2026-12-03', completas: 6, acumuladas: 10 }];
  const svg = completasContraObjetivo(serie, 40);
  assert.equal((svg.match(/class="barra-dia"/g) || []).length, 3);
  assert.match(svg, /class="objetivo"[^>]*stroke-dasharray/);
  assert.equal((/points="([^"]+)"/.exec(svg)?.[1] ?? '').split(' ').length, 3);
  assert.match(completasContraObjetivo([], 40), /Sin días en el período/);
});

test('grilla de abandono: una celda por día y franja con datos', () => {
  const t = (v, txt, p = true) => ({ real: { valor: v, texto: txt, porcentaje: p } });
  const svg = grillaAbandono([
    { dia: '2026-12-01', franja: 'manana', abandono: t(0.01, '1,0 %') },
    { dia: '2026-12-01', franja: 'tarde', abandono: t(0.08, '8,0 %') },
    { dia: '2026-12-02', franja: 'manana', abandono: t(0.5, '1 de 2', false) },
  ], ['manana', 'tarde'], 0.03);
  assert.equal((svg.match(/<rect /g) || []).length, 3);
  assert.match(svg, /var\(--red-light\)/);
  assert.match(svg, /var\(--green-light\)/);
});

test('escalas y utilidades', () => {
  assert.equal(escala(0, 10, 0, 100)(5), 50);
  assert.equal(escala(3, 3, 0, 100)(3), 50);
  assert.deepEqual([techo(0), techo(7), techo(40), techo(260)], [1, 10, 50, 500]);
  assert.equal(diaCorto('2026-12-07'), '07/12');
  assert.equal(escapar('<a & "b">'), '&lt;a &amp; &quot;b&quot;&gt;');
});

test('cada rol ve sus vistas; el encuestador ninguna (la página pinta 403)', () => {
  const ids = (r) => vistasPara(r).map((v) => v.id);
  assert.deepEqual(ids(['administrador']), ['operativo', 'sala', 'muestra', 'resumen']);
  assert.deepEqual(ids(['supervisor']), ['sala']);
  assert.deepEqual(ids(['investigador']), ['muestra']);
  assert.deepEqual(ids(['encuestador']), []);
  assert.deepEqual(ids(['encuestador', 'supervisor']), ['sala']);
});

test('los roles de cada pestaña son los que habilita la API', () => {
  const api = readFileSync(new URL('../../invoke/api.py', import.meta.url), 'utf8');
  const grupos = Object.fromEntries([...api.matchAll(/^(\w+) = \(([^)]*)\)/gm)]
    .map(([, g, roles]) => [g, [...roles.matchAll(/"(\w+)"/g)].map((m) => m[1]).sort()]));
  const ruta = { operativo: '/api/estudios/{id}/tablero/operativo', sala: '/api/estudios/{id}/tablero/sala',
    muestra: '/api/estudios/{id}/tablero/muestra', resumen: '/api/tablero/resumen' };
  for (const v of VISTAS) {
    const m = new RegExp(`@app\\.ruta\\("GET", "${ruta[v.id].replace(/[{}]/g, '\\$&')}", \\*(\\w+)\\)`).exec(api);
    assert.ok(m, `falta la ruta de ${v.id}`);
    assert.deepEqual([...v.roles].sort(), grupos[m[1]], v.id);
  }
});

test('períodos: hoy, últimos 7 días, operativo completo y entre fechas', () => {
  assert.equal(consultaPeriodo('hoy', '2026-12-07'), '?desde=2026-12-07&hasta=2026-12-07');
  assert.equal(consultaPeriodo('7d', '2026-12-07'), '?desde=2026-12-01&hasta=2026-12-07');
  assert.equal(consultaPeriodo('operativo', '2026-12-07'), '');
  assert.equal(consultaPeriodo('fechas', '2026-12-07', { desde: '2026-11-30' }), '?desde=2026-11-30');
  assert.equal(sumarDias('2026-03-01', -1), '2026-02-28');
  // 02:00 UTC del 8 es todavía el 7 en Montevideo (UTC−3).
  assert.equal(hoyEn('America/Montevideo', new Date('2026-12-08T02:00:00Z')), '2026-12-07');
});

test('exportar a Excel: misma ruta con formato=xlsx y el nombre que arma el servidor', () => {
  assert.equal(conFormato('/api/estudios/3/tablero/muestra', 'xlsx'), '/api/estudios/3/tablero/muestra?formato=xlsx');
  assert.equal(conFormato('/api/estudios/3/tablero/sala?desde=2026-12-01&hasta=2026-12-07', 'xlsx'),
    '/api/estudios/3/tablero/sala?desde=2026-12-01&hasta=2026-12-07&formato=xlsx');
  const est = { codigo: 'E-1' };
  assert.equal(nombreExcel('operativo', { estudio: est, periodo: { desde: '2026-12-01', hasta: '2026-12-07' } }, '2026-12-07'),
    'tablero-E-1-operativo-2026-12-01_2026-12-07.xlsx');
  assert.equal(nombreExcel('sala', { estudio: est, periodo: { desde: '2026-12-07', hasta: '2026-12-07' } }, '2026-12-07'),
    'tablero-E-1-sala-2026-12-07.xlsx');
  assert.equal(nombreExcel('muestra', { estudio: est }, '2026-12-07'), 'tablero-E-1-muestra.xlsx');
  assert.equal(nombreExcel('resumen', [], '2026-12-07'), 'tablero-resumen-2026-12-07.xlsx');
});
