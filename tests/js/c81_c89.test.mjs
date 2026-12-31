// C81 a C89 (specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md): lo que las
// pantallas deciden sin DOM. Una sección por pedido; C87 no tiene pantalla.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// ─────────────── C81: la plantilla institucional en la exportación (R39.5 → R81.1 a R81.3) ───────────────
import {
  AVISO_SIN_DESPLIEGUE, COLOR_DEFECTO, MARCA_BORRADOR, MAX_LOGO_BYTES, PIE_DEFECTO, TIPOGRAFIAS, cuerpoPlantilla, htmlPlantilla,
  htmlVistaPrevia, problemaLogo, problemaPie,
} from '../../web/js/plantilla-documento.js';

const VIGENTE = {
  activa: true, pie: 'Equipos Consultores', tipografia: 'Montserrat', color: '#E96436', logo: 'data:image/png;base64,iVBORw0KGgo=',
  logo_tipo: 'image/png', logo_ancho_px: 450, logo_alto_px: 149, creado_por: 'Ana Admin', creado_en: '2026-12-22T10:00:00Z',
  tipografias: ['Montserrat', 'Arial'],
};
const NUNCA = { ...VIGENTE, activa: false, logo: null, logo_tipo: null, logo_ancho_px: null, logo_alto_px: null, creado_por: null, creado_en: null };

test('C81 R81.1: los valores por defecto son los que el sistema ya usa', () => {
  assert.deepEqual(TIPOGRAFIAS, ['Montserrat', 'Arial']);
  assert.equal(PIE_DEFECTO, 'Equipos Consultores');
  assert.equal(COLOR_DEFECTO, '#E96436');
  assert.equal(MARCA_BORRADOR, 'BORRADOR — no es la versión que se aplica');
});

test('C81 R81.2: problemaLogo acepta PNG y JPEG de hasta 1 MB y rechaza GIF, SVG y lo más pesado', () => {
  assert.equal(problemaLogo({ type: 'image/png', size: 31162 }), null);
  assert.equal(problemaLogo({ type: 'image/jpeg', size: MAX_LOGO_BYTES }), null);
  assert.match(String(problemaLogo({ type: 'image/gif', size: 10 })), /PNG o JPEG/);
  assert.match(String(problemaLogo({ type: 'image/svg+xml', size: 10 })), /PNG o JPEG/);
  assert.match(String(problemaLogo({ type: 'image/png', size: MAX_LOGO_BYTES + 1 })), /1 MB/);
  assert.match(String(problemaLogo({ type: 'image/png', size: 0 })), /vacío/);
});

test('C81 R81.2: problemaPie pide una línea de 1 a 200 caracteres', () => {
  assert.equal(problemaPie('  Equipos Consultores '), null);
  assert.match(String(problemaPie('   ')), /vacío/);
  assert.match(String(problemaPie('x'.repeat(201))), /200/);
  assert.match(String(problemaPie('a\nb')), /una sola línea/);
  // Los mismos que rechaza 0038: el Word no admite caracteres de control.
  for (const c of ['\u000c', '\u0001', '\t', '\u001f', '\u007f', '\u0085', '\uffff']) {
    assert.match(String(problemaPie(`Equipos${c}Consultores`)), /caracteres de control/, JSON.stringify(c));
  }
  assert.equal(problemaPie('Equipos Consultores · Montevideo\u00a0— Año'), null);
});

test('C81 R81.2: cuerpoPlantilla no manda el logo si no cambió', () => {
  const c = cuerpoPlantilla({ pie: ' Equipos Consultores ', tipografia: 'Arial', color: '#e96436' }, null, false);
  assert.deepEqual(c, { pie: 'Equipos Consultores', tipografia: 'Arial', color: '#E96436' });
  assert.equal('logo' in c, false);
});

test('C81 R81.2: cuerpoPlantilla manda el logo nuevo, o null con «Sin logo»', () => {
  const f = { pie: 'P', tipografia: 'Montserrat', color: '#3a3838' };
  assert.equal(cuerpoPlantilla(f, 'iVBORw0KGgo=', false).logo, 'iVBORw0KGgo=');
  assert.equal(cuerpoPlantilla(f, null, true).logo, null);
  assert.equal(cuerpoPlantilla(f, 'iVBORw0KGgo=', true).logo, null);   // «Sin logo» gana
});

test('C81 R81.2: htmlPlantilla sin permiso no muestra Guardar ni la subida y deja todo en lectura', () => {
  const h = htmlPlantilla(VIGENTE, false);
  assert.doesNotMatch(h, /id="pl-guardar"|id="pl-quitar"|id="pl-logo"|id="pl-sin-logo"/);
  assert.match(h, /id="pl-pie"[^>]*disabled/);
  assert.match(h, /id="pl-tipografia" disabled/);
  assert.match(h, /Solo administración cambia la plantilla/);
  assert.match(h, /450 × 149 px/);
});

test('C81 R81.2: con permiso hay subida, «Sin logo», Guardar y Quitar; el aviso dice que no hace falta desplegar', () => {
  const h = htmlPlantilla(VIGENTE, true, () => '22/12 10:00');
  assert.match(h, /id="pl-logo" accept="image\/png,image\/jpeg"/);
  assert.match(h, /id="pl-sin-logo"/);
  assert.match(h, /id="pl-guardar"/);
  assert.match(h, /id="pl-quitar"/);
  assert.match(h, /Vigente desde 22\/12 10:00 · Ana Admin/);
  assert.ok(h.includes(AVISO_SIN_DESPLIEGUE));
  assert.match(h, /<option selected>Montserrat<\/option><option>Arial<\/option>/);
  assert.match(h, /type="color" id="pl-color" value="#e96436"/);
});

test('C81 R81.3: sin plantilla cargada la pantalla avisa que sale el formato de siempre y no ofrece quitarla', () => {
  const h = htmlPlantilla(NUNCA, true);
  assert.match(h, /Todavía no se cargó una plantilla/);
  assert.doesNotMatch(h, /id="pl-quitar"/);
  assert.match(h, /plantilla-sin-logo/);
  const quitada = htmlPlantilla({ ...VIGENTE, activa: false }, true);
  assert.match(quitada, /Sin plantilla desde/);
  assert.doesNotMatch(quitada, /id="pl-quitar"/);
});

test('C81 R81.1: la vista previa lleva el logo, la tipografía, el color y el pie, y en un borrador la marca', () => {
  const p = htmlVistaPrevia({ logo: VIGENTE.logo, tipografia: 'Montserrat', color: '#123456', pie: '<b>Equipos</b> ' });
  assert.match(p, /<img class="plantilla-logo" src="data:image\/png;base64,iVBORw0KGgo="/);
  assert.match(p, /font-family:'Montserrat',Arial,sans-serif/);
  assert.match(p, /color:#123456/);
  assert.match(p, /&lt;b&gt;Equipos&lt;\/b&gt;<\/div>/);           // el pie se escapa
  assert.doesNotMatch(p, /BORRADOR/);
  assert.ok(htmlVistaPrevia({ logo: null, tipografia: 'Arial', color: 'x', pie: 'P' }, true).includes(MARCA_BORRADOR));
  assert.match(htmlVistaPrevia({ logo: null, tipografia: 'Arial', color: 'nada', pie: 'P' }), /font-family:Arial,sans-serif[\s\S]*color:#E96436/);
});

test('C81 R81.2: Administración tiene «Plantilla del documento» para administración e investigación', () => {
  const js = readFileSync(new URL('../../web/js/admin.js', import.meta.url), 'utf8');
  const items = js.split('function pintar()')[1].split('clearTimeout')[0];
  const soloAdmin = items.split('...(ADMIN ?')[1];
  assert.match(items, /\{ id: 'plantillaDocumento', icono: '[^']+', texto: 'Plantilla del documento' \}/);
  assert.doesNotMatch(soloAdmin, /plantillaDocumento/);
  assert.match(js, /api\('PUT', '\/api\/plantilla-documento'/);
  assert.match(js, /api\('DELETE', '\/api\/plantilla-documento'\)/);
});

// ─────────────── C82: el anexo de cambios en la exportación (R39.6 → R82.1 a R82.4) ───────────────
import { lectorCondiciones } from '../../web/js/condiciones.js';
import { encabezadoCambio, pedidoDocumento, textoDiferencias, versionesParaAnexo } from '../../web/js/editor_modelo.js';

const fuenteWeb = (f) => readFileSync(new URL(`../../web/${f}`, import.meta.url), 'utf8');

test('C82 R82.1: sin desde, la ruta y el nombre del documento son los de siempre', () => {
  assert.deepEqual(pedidoDocumento(7, 'docx', 'ABC', 3), { url: '/api/cuestionarios/7/documento?formato=docx', nombre: 'ABC-v3.docx' });
  assert.deepEqual(pedidoDocumento(7, 'html', 'ABC', 3), { url: '/api/cuestionarios/7/documento?formato=html', nombre: 'ABC-v3.html' });
});

test('C82 R82.1: con desde, la ruta lleva el parámetro y el nombre dice desde qué versión', () => {
  assert.deepEqual(pedidoDocumento(7, 'docx', 'ABC', 3, 1),
    { url: '/api/cuestionarios/7/documento?formato=docx&desde=1', nombre: 'ABC-v3-cambios-desde-v1.docx' });
  assert.equal(pedidoDocumento(7, 'html', 'ABC', 3, 2).url, '/api/cuestionarios/7/documento?formato=html&desde=2');
});

test('C82 R82.1: el modal ofrece todas las versiones del estudio menos la que se exporta', () => {
  const vs = [{ id: 30, version: 3, publicado_en: null }, { id: 20, version: 2, publicado_en: '2026-12-01' }, { id: 10, version: 1, publicado_en: '2026-11-01' }];
  assert.deepEqual(versionesParaAnexo(vs, 30).map((v) => v.version), [2, 1]);
  assert.deepEqual(versionesParaAnexo(vs, 20).map((v) => v.version), [3, 1]);   // también una posterior, como «Comparar con…»
  assert.deepEqual(versionesParaAnexo([vs[0]], 30), []);
});

test('C82 R82.2: las palabras de cada cambio son las de «Comparar con…»', () => {
  assert.deepEqual(encabezadoCambio({ tipo: 'cambiado', elemento: 'pregunta', id: 'P3', donde: 'S2', cambios: [] }),
    { elemento: 'Pregunta', id: 'P3', detalle: 'cambiado · en S2' });
  assert.deepEqual(encabezadoCambio({ tipo: 'movido', elemento: 'pantalla', id: 'S2', donde: 'de B1 a B3' }),
    { elemento: 'Pantalla', id: 'S2', detalle: 'movido · de B1 a B3' });
  assert.deepEqual(encabezadoCambio({ tipo: 'cambiado', elemento: 'cuestionario', id: 'x', donde: '' }),
    { elemento: 'Cuestionario', id: 'x', detalle: 'cambiado' });
  assert.equal(textoDiferencias(1), '1 diferencia');
  assert.equal(textoDiferencias(4), '4 diferencias');
});

test('C82 R82.2: el lector de condiciones es el del editor: sin condición «siempre», lo no representable en JSON', () => {
  const leer = lectorCondiciones([]);
  assert.equal(leer(undefined), 'siempre');
  assert.equal(leer(null), 'siempre');
  assert.equal(leer({ op: '+', args: [{ var: 'A' }, 1] }), '{"op":"+","args":[{"var":"A"},1]}');
  assert.equal(leer({ op: '==', args: [{ var: 'A' }, '1'] }), 'A es 1');
});

test('C82 R82.2: la pantalla y el editor usan esas mismas funciones (no una copia)', () => {
  const ed = fuenteWeb('js/editor.js'), her = fuenteWeb('js/editor_herramientas.js');
  assert.match(ed, /function leerCond\(e\) \{\s*return lectorCondiciones\(operandosEditor\(\)\)\(e\);\s*\}/);
  const mostrar = her.split('export async function mostrarComparacion')[1].split('\n}\n')[0];
  assert.match(mostrar, /comparar\(a, b, ctx\.leerCond\)/);
  assert.match(mostrar, /encabezadoCambio\(c\)/);
  assert.match(mostrar, /textoDiferencias\(cambios\.length\)/);
  assert.doesNotMatch(her, /const NOMBRE_ELEMENTO =/);
});

test('C82 R82.1: el editor tiene «Con cambios…» junto al Word y el PDF, y se habilita con ellos', () => {
  const ed = fuenteWeb('js/editor.js');
  assert.match(ed, /b\('pdf', [^)]*\)\}\$\{b\('anexo', 'Con cambios…'/);
  assert.match(ed, /\$\('#anexo'\)\.onclick = \(\) => H\.documentoConCambios\(ctx\);/);
  assert.match(ed, /'docx', 'pdf', 'anexo'\]\) \$\(`#\$\{id\}`\)\.disabled = !hay;/);
  const her = fuenteWeb('js/editor_herramientas.js');
  const fn = her.split('export async function documentoConCambios')[1].split('\n}\n')[0];
  assert.match(fn, /versionesParaAnexo\(/);
  assert.match(fn, /El estudio no tiene otra versión para comparar\./);
  assert.match(fn, /await documento\(ctx, r\.formato, r\.desde\)/);
  // Con cambios sin guardar, primero se guarda y después se arma la lista: si lo abierto es una publicada vN,
  // el guardado abre vN+1 y vN tiene que quedar en la lista (antes quedaba afuera, o no había con qué comparar).
  const guardar = fn.search(/if \(S\.sucio\) \{\s*if \(!confirm\([^)]*\)\) return;\s*if \(!\(await ctx\.guardar\(\)\)\) return;\s*\}/);
  assert.ok(guardar >= 0, 'documentoConCambios guarda si hay cambios sin guardar');
  assert.ok(guardar < fn.indexOf('const id = S.cuestionarioId ?? S.versionVista?.id;'), 'guarda antes de calcular la versión abierta');
  assert.ok(guardar < fn.indexOf('versionesParaAnexo('), 'guarda antes de armar la lista');
});

// ─────────────── C86: total por columna en una tabla (R49.6 → R86.1 a R86.4) ───────────────
// La «grilla» del pedido es la `tabla` de C49. La validación gemela se prueba con la batería compartida
// (casos «C86: …» de motor_c34_c53.json); acá, lo que se ve en el puesto, el link y la vista previa.
import { Motor as MotorC86 } from '../../web/js/motor.js';
import { conTotales, htmlPregunta as htmlPreguntaC86, pintarTotales, totales, totalSuma as totalSumaC86 } from '../../web/js/preguntas.js';
import { camposDe as camposDeC86 } from '../../web/js/editor_modelo.js';
import { simular as simularC86 } from '../../web/js/simulador.js';

const DEFS_C86 = JSON.parse(readFileSync(new URL('../compartidos/definiciones_c34_c53.json', import.meta.url), 'utf8'));
/** @param {any} m @param {string} id */
const preguntaC86 = (m, id) => {
  for (const p of Object.values(m.pantallas)) for (const x of /** @type {any} */ (p).preguntas) if (x.id === id) return x;
  throw new Error(id);
};

test('R86.2: la tabla muestra el total parcial de la columna, y con 90 no avanza', () => {
  const m = new MotorC86(DEFS_C86.total_columna, {}, 1);
  const g = preguntaC86(m, 'GASTO');
  const r = { AUTO: '2', 'GASTO.a.pct': '50', 'GASTO.b.pct': '40' };
  const html = htmlPreguntaC86(m, g, r);
  assert.match(html, /<tfoot><tr><td><b>Total<\/b><\/td><td><b data-total="GASTO\.pct">90<\/b> de 100<\/td><td><\/td><\/tr><\/tfoot>/);
  assert.doesNotMatch(html, /data-total="GASTO\.veces"/);
  assert.equal(m.validarPregunta(g, r), 'Columna «Porcentaje»: La suma tiene que dar 100 (da 90)');
  assert.equal(m.validarPregunta(g, { ...r, 'GASTO.a.pct': '60' }), null);
  // Coma decimal: el parcial la acepta, como el de la suma (R43.3).
  assert.equal(totalSumaC86(m, g, { ...r, 'GASTO.a.pct': '49,5' }, 'pct'), 89.5);
});

test('R86.2: mientras se carga, el parcial se reescribe en su data-total', () => {
  const m = new MotorC86(DEFS_C86.total_columna, {}, 1);
  const g = preguntaC86(m, 'GASTO');
  /** @type {Record<string, {textContent: string}>} */ const els = { 'GASTO.pct': { textContent: '0' } };
  const zona = /** @type {any} */ ({ querySelector: (/** @type {string} */ s) => els[/data-total="(.*)"/.exec(s)?.[1] ?? ''] ?? null });
  const css = globalThis.CSS;
  /** @type {any} */ (globalThis).CSS = { escape: (/** @type {string} */ x) => x };
  try {
    pintarTotales(zona, m, g, { AUTO: '2', 'GASTO.a.pct': '70', 'GASTO.b.pct': '5' });
  } finally {
    /** @type {any} */ (globalThis).CSS = css;
  }
  assert.equal(els['GASTO.pct'].textContent, '75');
  // Los tres puestos que pintan una pregunta (puesto, link de prueba y vista previa) usan lo mismo.
  for (const f of ['js/estacion.js', 'js/prueba.js', 'js/editor.js']) {
    const fuente = fuenteWeb(f);
    assert.match(fuente, /conTotales\(x\) && t\.name\?\.startsWith\(x\.id \+ '\.'\)/, f);
    assert.match(fuente, /pintarTotales\(/, f);
    assert.doesNotMatch(fuente, /x\.tipo === 'suma' && t\.name/, f);
  }
});

test('R86.4: el parcial no cuenta la fila oculta', () => {
  const m = new MotorC86(DEFS_C86.total_columna, {}, 1);
  const g = preguntaC86(m, 'GASTO');
  const r = { AUTO: '2', 'GASTO.a.pct': '60', 'GASTO.b.pct': '40', 'GASTO.c.pct': '30' };
  assert.deepEqual(totales(m, g, r), [['GASTO.pct', 100]]);
  assert.equal(m.validarPregunta(g, r), null);
  assert.deepEqual(totales(m, g, { ...r, AUTO: '1' }), [['GASTO.pct', 130]]);
  assert.match(m.validarPregunta(g, { ...r, AUTO: '1' }) ?? '', /\(da 130\)$/);
  // Una columna oculta tampoco muestra ni exige su total.
  const d = structuredClone(DEFS_C86.total_columna);
  d.bloques[0].pantallas[1].preguntas[0].columnas[0].mostrar_si = { op: '==', args: [{ var: 'AUTO' }, '1'] };
  const m2 = new MotorC86(d, {}, 1);
  const g2 = preguntaC86(m2, 'GASTO');
  assert.deepEqual(totales(m2, g2, { AUTO: '2' }), []);
  assert.doesNotMatch(htmlPreguntaC86(m2, g2, { AUTO: '2' }), /<tfoot>/);
  assert.equal(m2.validarPregunta(g2, { AUTO: '2' }), null);
});

test('R86.1: sin total, la tabla se pinta y se valida igual', () => {
  const m = new MotorC86(DEFS_C86.avanzado, { ciudad: 'mvd' }, 1);
  const t = preguntaC86(m, 'T');
  const r = { NPERS: 2, 'T.1.edad': '40', 'T.1.sexo': '1', 'T.2.edad': '8', 'T.2.sexo': '2' };
  const html = htmlPreguntaC86(m, t, r);
  assert.doesNotMatch(html, /<tfoot>|data-total/);
  assert.ok(html.includes('</tbody></table></div>'), 'el cuerpo cierra como antes, sin pie');
  assert.equal(conTotales(t), false);
  assert.deepEqual(totales(m, t, r), []);
  assert.equal(conTotales(preguntaC86(m, 'SUMA')), true);
  assert.equal(conTotales(preguntaC86(new MotorC86(DEFS_C86.total_columna, {}, 1), 'GASTO')), true);
  // Sin total, una columna numérica no exige suma ni mínimo 0.
  const d = structuredClone(DEFS_C86.total_columna);
  delete d.bloques[0].pantallas[1].preguntas[0].columnas[0].total;
  const m2 = new MotorC86(d, {}, 1);
  assert.equal(m2.validarPregunta(preguntaC86(m2, 'GASTO'), { AUTO: '2', 'GASTO.a.pct': '-5', 'GASTO.b.pct': '1' }), null);
});

test('R86.3: la columna usa la validación de la suma (una sola función)', () => {
  const fuente = fuenteWeb('js/motor.js');
  assert.equal(fuente.split('La suma tiene que dar').length - 1, 1);
  assert.equal(fuente.split('Motor.sumaConstante(').length - 1, 2);
  const items = /** @type {Array<[string, unknown]>} */ ([['Comida', '-10'], ['Vivienda', '110']]);
  assert.equal(MotorC86.sumaConstante({ total: 100 }, items, null), 'Valor inválido en «Comida»');
  assert.equal(MotorC86.sumaConstante({ total: 100 }, [['Comida', '50'], ['Vivienda', '40']], null), 'La suma tiene que dar 100 (da 90)');
  assert.equal(MotorC86.sumaConstante({ total: 100 }, [['Comida', '50'], ['Vivienda', '40']], 'propio'), 'propio');
});

test('C86: el editor ofrece el total solo en columnas numéricas', () => {
  assert.ok(camposDeC86('columna', { id: 'c', tipo: 'numero' }).some((c) => c.k === 'total'));
  assert.ok(!camposDeC86('columna', { id: 'c', tipo: 'texto' }).some((c) => c.k === 'total'));
  const ed = fuenteWeb('js/editor.js');
  assert.match(ed, /if \(actual\.tipo !== 'numero'\) delete actual\.total;/);
  assert.match(ed, / · suman \$\{esc\(x\.total\)\}/);
});

test('C86: el simulador reparte el total de la columna entre las filas visibles', () => {
  const res = simularC86(DEFS_C86.total_columna, { n: 20, semilla: 4 });
  assert.equal(res.sin_fin, 0);
  assert.equal(res.entrevistas.length, 20);
  assert.ok(res.entrevistas.some((/** @type {any} */ e) => e.respuestas.AUTO === '1') && res.entrevistas.some((/** @type {any} */ e) => e.respuestas.AUTO === '2'));
  for (const e of res.entrevistas) {
    const r = e.respuestas;
    const filas = r.AUTO === '1' ? ['a', 'b', 'c'] : ['a', 'b'];
    assert.equal(filas.reduce((s, f) => s + Number(r[`GASTO.${f}.pct`]), 0), 100);
  }
});

// ─────────────── C84: rotar órdenes y exportar el orden mostrado (R42.5, R42.6 → R84.1 a R84.5) ───────────────
// P-C84: «Aleatorizar» (true) es el modo de siempre y «Rotar» ('rotar') el nuevo. La paridad exacta con Python
// está en la batería compartida (tests/js/compartidos.test.mjs: «rotar …», «motor C34-C53: C84: …» y la
// simulación «C84: …»).
import { Motor as MotorC84, rotar as rotarC84, barajar as barajarC84 } from '../../web/js/motor.js';
import { simular as simularC84 } from '../../web/js/simulador.js';
import { AYUDA_ORDEN, MODOS_ORDEN, camposDe as camposDeC84, leerCampo as leerCampoC84, mostrar as mostrarC84,
  quienCita as quienCitaC84, renombrar as renombrarC84 } from '../../web/js/editor_modelo.js';
import { rotacionNueva } from '../../web/js/acciones.js';

const DEF_ROTAR_JS = DEFS_C86.rotar;
/** @param {unknown} modo */
const cuatroOpciones = (modo) => ({ formato: 1, id: 'c84', nombre: 'C84', bloques: [{ id: 'B1', pantallas: [{ id: 'S1', preguntas: [
  { id: 'P1', tipo: 'simple', texto: '¿Cuál?', aleatorizar_opciones: modo,
    opciones: [...'1234'].map((c) => ({ codigo: c, texto: c })).concat([{ codigo: '99', texto: 'Ns/Nc', fija: true }]) }] }] }] });

test('R84.1 (criterio 1): cien simuladas en el navegador, cada opción sale primera 25 veces', () => {
  const d = cuatroOpciones('rotar');
  const res = simularC84(d, { n: 100, semilla: 2026 });
  /** @type {Record<string, number>} */ const primeras = {};
  for (const e of res.entrevistas) {
    assert.equal(e.rotacion, e.numero - 1);
    const ops = new MotorC84(d, {}, e.semilla, {}, e.rotacion).opciones(d.bloques[0].pantallas[0].preguntas[0], {}).map((o) => o.codigo);
    primeras[ops[0]] = (primeras[ops[0]] ?? 0) + 1;
    assert.equal(ops.at(-1), '99');
  }
  assert.deepEqual(primeras, { 1: 25, 2: 25, 3: 25, 4: 25 });
});

test('R84.1: el corrimiento cíclico deja las fijas en su lugar', () => {
  const fija = (/** @type {string} */ x) => x === 'F' || x === 'G';
  assert.deepEqual([0, 1, 2, 3].map((k) => rotarC84(['a', 'F', 'b', 'c', 'G'], k, fija)),
    [['a', 'F', 'b', 'c', 'G'], ['b', 'F', 'c', 'a', 'G'], ['c', 'F', 'a', 'b', 'G'], ['a', 'F', 'b', 'c', 'G']]);
  assert.deepEqual(rotarC84(['a', 'b', 'c'], -1), ['c', 'a', 'b']);
  assert.deepEqual(rotarC84(['x'], 5), ['x']);
});

test('R84.2: el modo es de cada elemento: P1 rota y P2 sigue al azar con la semilla', () => {
  for (const [k, semilla] of [[0, 7], [1, 7], [2, 12345]]) {
    const m = new MotorC84(DEF_ROTAR_JS, {}, semilla, {}, k);
    const [, p1, p2] = m.preguntas('T0', {});
    assert.deepEqual(m.opciones(p1, {}).map((o) => o.codigo), rotarC84(['1', '2', '3', '4', '99'], k, (c) => c === '99'));
    assert.deepEqual(m.opciones(p2, {}).map((o) => o.codigo), barajarC84(['1', '2', '3', '4'], semilla, 'P2:opciones'));
  }
  // Sin ordinal (link de prueba, previa del editor) la semilla hace de índice, como en Python.
  const m = new MotorC84(DEF_ROTAR_JS, {}, 6);
  assert.deepEqual(m.opciones(m.preguntas('T0', {})[1], {}).map((o) => o.codigo), ['3', '4', '1', '2', '99']);
  assert.deepEqual(new MotorC84(DEF_ROTAR_JS, {}, 6, {}, 1).ordenBloques, ['R0', 'R2', 'R3', 'R1', 'R4']);
  assert.deepEqual(new MotorC84(DEF_ROTAR_JS, {}, 6, {}, 1).pantallasDe('R1'), ['T2', 'T3', 'T1']);
});

test('R84.3: el puesto rearma el motor con la rotación que fijó la base, una sola vez', () => {
  assert.equal(rotacionNueva(null, { rotacion: 4 }), 4);              // «Acepta» o recarga: llega el ordinal
  assert.equal(rotacionNueva(4, { rotacion: 4 }), null);              // ya está armado con ese
  assert.equal(rotacionNueva(null, { rotacion: null }), null);        // sin entrevista empezada no cambia nada
  assert.equal(rotacionNueva(null, null), null);
  assert.equal(rotacionNueva(null, { rotacion: 0 }), 0);              // el 0 también es un ordinal
  const fuente = fuenteWeb('js/estacion.js');
  assert.match(fuente, /fijarIntento\(it\);/);
  assert.match(fuente, /if \(r\.intento\) \{ fijarIntento\(r\.intento\); return r; \}/);
  assert.match(fuente, /new Motor\(S\.cuestionario\.definicion, caso\.guia \|\| \{\}, caso\.id, caso\.guia_textos \|\| \{\}, r\)/);
});

test('P-C84: el editor ofrece «Aleatorizar» y «Rotar» en cada elemento que se ordena', () => {
  assert.deepEqual(MODOS_ORDEN.map(([, t]) => t), ['Como está escrito', 'Aleatorizar', 'Rotar']);
  const campos = [...camposDeC84('bloque', {}), ...camposDeC84('pantalla', {}), ...camposDeC84('pregunta', { tipo: 'grilla' }),
    ...camposDeC84('pregunta', { tipo: 'simple' })];
  const orden = campos.filter((c) => c.tipo === 'orden').map((c) => c.k);
  assert.deepEqual(orden, ['aleatorizar', 'aleatorizar', 'aleatorizar_filas', 'aleatorizar_opciones']);
  assert.ok(campos.filter((c) => c.tipo === 'orden').every((c) => c.ayuda === AYUDA_ORDEN && c.opciones === MODOS_ORDEN));
});

test('R84.1: el campo de orden va y vuelve: true ↔ Aleatorizar, "rotar" ↔ Rotar, sin el campo ↔ como está escrito', () => {
  const campo = camposDeC84('pregunta', { tipo: 'simple' }).find((c) => c.k === 'aleatorizar_opciones');
  assert.ok(campo);
  if (!campo) return;
  assert.equal(mostrarC84(campo, { aleatorizar_opciones: true }), 'aleatorizar');
  assert.equal(mostrarC84(campo, { aleatorizar_opciones: 'rotar' }), 'rotar');
  assert.equal(mostrarC84(campo, {}), '');
  assert.equal(leerCampoC84(campo, 'aleatorizar'), true);
  assert.equal(leerCampoC84(campo, 'rotar'), 'rotar');
  assert.equal(leerCampoC84(campo, ''), undefined);
});

test('C84: renombrar un bloque actualiza rotar_bloques, y borrarlo avisa que lo cita', () => {
  const d = renombrarC84(DEF_ROTAR_JS, 'bloque', 'R2', 'R2B');
  assert.deepEqual(d.rotar_bloques, [['R1', 'R2B', 'R3']]);
  assert.deepEqual(quienCitaC84(DEF_ROTAR_JS, { bloque: 'R2' }), [{ lugar: 'Cuestionario', campo: 'Rotar bloques' }]);
});

test('C84: el editor tiene el grupo de bloques que rotan y marca 🔄 lo que rota', () => {
  const ed = fuenteWeb('js/editor.js');
  assert.match(ed, /<label>Rotar bloques entre sí \(C84\)<\/label><textarea class="finput" id="rotar-bloques"/);
  assert.match(ed, /\['#rotar-bloques', 'rotar_bloques', 'Rotar bloques'\]/);
  assert.match(ed, /const marcaOrden = \(\/\*\* @type \{unknown\} \*\/ v\) => \(v === 'rotar' \? '🔄' : v \? '🔀' : ''\);/);
});

// ─────────────── C83: duración estimada y avisos de fatiga (R40.5 → R83.1 a R83.5) ───────────────
// El simulador gemelo cuenta palabras y respuestas (batería compartida, corrida «C83: duración y fatiga»);
// acá, lo que hace el informe con eso: segundos, mediana y p90, el ajuste sin volver a simular y los avisos.
import { simular as simularC83 } from '../../web/js/simulador.js';
import {
  MAX_MINUTOS, PALABRAS_POR_MINUTO, SEGUNDOS_POR_RESPUESTA, avisosFatiga, cuantil, htmlAvisos, htmlDuracion, largas, leerValores,
  minSeg, resumen, segundos,
} from '../../web/js/duracion-simulada.js';

const DEF_DURACION = JSON.parse(readFileSync(new URL('../compartidos/definiciones_c58.json', import.meta.url), 'utf8')).duracion;
const RES_C83 = simularC83(DEF_DURACION, { n: 50, semilla: 9 });

test('C83 R83.1: mediana y percentil 90 de la duración estimada, en el informe', () => {
  const r = resumen(RES_C83.entrevistas);
  assert.equal(r.todas.n, 50);
  assert.ok(r.todas.mediana > 0 && r.todas.p90 >= r.todas.mediana);
  const xs = RES_C83.entrevistas.map((/** @type {any} */ e) => segundos(e));
  assert.equal(r.todas.mediana, cuantil(xs, 0.5));
  assert.equal(r.todas.p90, cuantil(xs, 0.9));
  const h = htmlDuracion(RES_C83, null);
  assert.match(h, /<th>Mediana<\/th>/);
  assert.match(h, /<th>Percentil 90<\/th>/);
  assert.ok(h.includes(minSeg(r.todas.mediana)) && h.includes(minSeg(r.todas.p90)));
});

test('C83 R83.2: palabras a 150 por minuto más 5 s por respuesta; percentil lineal como percentile_cont', () => {
  assert.equal(PALABRAS_POR_MINUTO, 150);
  assert.equal(SEGUNDOS_POR_RESPUESTA, 5);
  assert.equal(segundos({ numero: 1, fin: 3, duracion: { palabras: 300, respuestas: 4 } }), 140);
  assert.equal(segundos({ numero: 1, fin: 3, duracion: { palabras: 300, respuestas: 4 } }, 100, 0), 180);
  assert.equal(cuantil([600, 720, 1200], 0.5), 720);
  assert.equal(cuantil([1200, 600, 720], 0.9), 1104);
  assert.equal(cuantil([], 0.5), null);
  assert.equal(cuantil([42], 0.9), 42);
  assert.equal(minSeg(1104), '18:24');
});

test('C83 R83.3: cambiar las palabras por minuto recalcula las dos cifras sin volver a simular', () => {
  const lento = resumen(RES_C83.entrevistas, 130, 5), rapido = resumen(RES_C83.entrevistas, 170, 5);
  assert.ok(lento.todas.mediana > rapido.todas.mediana && lento.todas.p90 > rapido.todas.p90);
  const xs = RES_C83.entrevistas.map((/** @type {any} */ e) => e.duracion.palabras * 60 / 130 + e.duracion.respuestas * 5);
  assert.equal(lento.todas.mediana, cuantil(xs, 0.5));
  assert.notEqual(htmlDuracion(RES_C83, null, 130, 5), htmlDuracion(RES_C83, null, 170, 5));
  // Los valores que no sirven no repintan.
  assert.deepEqual(leerValores('130', '5'), { ppm: 130, spr: 5 });
  assert.deepEqual(leerValores('170', '0'), { ppm: 170, spr: 0 });
  assert.equal(leerValores('0', '5'), null);
  assert.equal(leerValores('', '5'), null);
  assert.equal(leerValores('150', '-1'), null);
});

test('C83 R83.3: en el editor, los dos campos repintan la duración y nunca vuelven a simular', () => {
  const her = fuenteWeb('js/editor_herramientas.js');
  assert.match(her, /id="s-ppm"/);
  assert.match(her, /id="s-spr"/);
  const repintar = her.slice(her.indexOf('const repintarDuracion'), her.indexOf("api('GET', `/api/cuestionarios/${idGuardado}/duracion-real`)"));
  assert.ok(repintar.includes('htmlDuracion(informe, real') && repintar.includes("'s-ppm'"));
  assert.ok(!repintar.includes('correrSimulacion'), 'el ajuste no vuelve a simular');
});

test('C83 R83.4: la grilla de doce filas aparece en los avisos con su nombre; la de diez no', () => {
  const avisos = avisosFatiga(RES_C83);
  const grillas = avisos.filter((a) => a.tipo === 'grilla');
  assert.equal(grillas.length, 1);
  assert.match(grillas[0].texto, /La grilla G12 \(pantalla S2\) muestra 12 filas/);
  assert.ok(!avisos.some((a) => a.texto.includes('G10')));
  const abiertas = avisos.filter((a) => a.tipo === 'abiertas');
  assert.equal(abiertas.length, 1);
  assert.match(abiertas[0].texto, /^4 abiertas seguidas, más de 3: de A1 a A4 \(desde la pantalla S4\)/);
  assert.match(htmlAvisos(avisos), /data-aviso="grilla"/);
  assert.equal(htmlAvisos([]), '<p class="muted">Ninguno.</p>');
});

test('C83 R83.4: los recorridos de más de 20 minutos se avisan con la entrevista y las pantallas que más pesan', () => {
  assert.equal(MAX_MINUTOS, 20);
  assert.ok(!avisosFatiga(RES_C83, 150, 5).some((a) => a.tipo === 'largo'), 'a 150 por minuto ninguna pasa de 20 min');
  const l = largas(RES_C83, 10, 30);
  assert.ok(l.entrevistas.length > 0);
  assert.deepEqual(l.entrevistas.map((e) => e.minutos), [...l.entrevistas.map((e) => e.minutos)].sort((a, b) => b - a));
  assert.equal(l.pantallas[0].pantalla, 'S2');                                  // la grilla de 12 filas
  const largo = avisosFatiga(RES_C83, 10, 30).find((a) => a.tipo === 'largo');
  assert.ok(largo);
  assert.ok(largo.texto.includes(`el más largo es la entrevista ${l.entrevistas[0].numero}`));
  assert.ok(largo.texto.includes('Lo que más pesa: S2'));
});

test('C83 R83.5: la duración real va al lado de la estimada, en la fila de completas', () => {
  const h = htmlDuracion(RES_C83, { disponible: true, version: 1, completas: 3, mediana_s: 720, p90_s: 1104 });
  assert.match(h, /<th>Real \(v1, 3 completas\)<\/th>/);
  assert.match(h, /Completas \(fin 3\).*mediana 12:00 · p90 18:24/s);
});

test('C83 R83.5: sin completas no hay columna real y no falla', () => {
  for (const real of [null, { disponible: false, motivo: 'Todavía no hay completas de la versión publicada (v1) que se puedan medir.' },
    { disponible: false, motivo: 'El estudio todavía no tiene una versión publicada.' }]) {
    const h = htmlDuracion(RES_C83, real);
    assert.ok(!/<th>Real/.test(h));
    assert.match(h, /<th>Mediana<\/th>/);
  }
  assert.match(htmlDuracion(RES_C83, { disponible: false, motivo: 'Sin <completas>' }), /Duración real: Sin &lt;completas&gt;/);
  // Una simulación sin completas tampoco falla: la fila de completas queda en blanco.
  const sinFin = { ...RES_C83, entrevistas: RES_C83.entrevistas.map((/** @type {any} */ e) => ({ ...e, fin: null })) };
  assert.match(htmlDuracion(sinFin, null), /Completas \(fin 3\)<\/td><td>0<\/td><td>—<\/td><td>—/);
});

// ─────────────── C88: guardar el cuadro de la simulación (R58.6 → R88.1 a R88.3) ───────────────
import {
  MAX_BYTES_CUADRO as MAX_BYTES_CUADRO_C88, MAX_FILAS_CUADRO as MAX_FILAS_CUADRO_C88,
  cuadroDesdeGuardado, cuadroInicial as cuadroInicialC88, cuadroParaGuardar, mismoCuadro, paraSimular as paraSimularC88, problemaCuadroGuardado,
  problemaPropiedad as problemaC88,
} from '../../web/js/guia-simulada.js';
import { recuperacionLocal as recuperacionC88 } from '../../web/js/editor_modelo.js';

const CAT_C88 = [
  { clave: 'zona', etiqueta: 'Zona', tipo: 'categorica', categorias: [{ clave: 'mvd', etiqueta: 'Montevideo' }, { clave: 'int', etiqueta: 'Interior' }] },
  { clave: 'edad', etiqueta: 'Edad', tipo: 'numerica', categorias: [] },
  { clave: 'nombre', etiqueta: 'Nombre', tipo: 'texto', categorias: [] },
];
/** Un cuadro cargado a mano en el diálogo, con N 200. */
const cuadroC88 = () => {
  const c = cuadroInicialC88(['zona', 'edad', 'nombre'], CAT_C88, 200);
  c.zona.filas = [{ valor: 'mvd', texto: 'Montevideo', n: 120 }, { valor: 'int', texto: 'Interior', n: 80 }, { sin_valor: true, n: 0 }];
  c.edad.filas = [{ desde: 18, hasta: 40, n: 100 }, { desde: 41, hasta: 90, n: 90 }, { sin_valor: true, n: 10 }];
  c.nombre.filas = [{ valor: 'Ana', n: 150 }, { sin_valor: true, n: 50 }];
  return c;
};

test('C88 R88.1 (criterio 1): el cuadro guardado vuelve tal cual, con su N', () => {
  const guardado = JSON.parse(JSON.stringify(cuadroParaGuardar(cuadroC88(), 200)));   // ida y vuelta por el servidor
  assert.equal(guardado.n, 200);
  const vuelto = cuadroDesdeGuardado(guardado, ['zona', 'edad', 'nombre'], CAT_C88, 200);
  const sinIndefinidos = (/** @type {any} */ x) => JSON.parse(JSON.stringify(x));
  assert.deepEqual(sinIndefinidos(vuelto), sinIndefinidos(cuadroC88()));
  for (const p of Object.values(vuelto)) assert.equal(problemaC88(p, 200), '');
  assert.deepEqual(paraSimularC88(vuelto), paraSimularC88(cuadroC88()), 'el simulador recibe lo mismo que en la sesión en que se cargó');
});

test('C88 R88.2: lo que se guarda no lleva las categorías en cero (vuelven del catálogo) ni avisos', () => {
  const c = cuadroC88();
  c.zona.filas[1].n = 0; c.zona.filas[2].n = 80;
  c.zona.aviso = 'la propiedad de guía «zona» está desactivada';
  const g = cuadroParaGuardar(c, 200);
  assert.deepEqual(g.propiedades.zona, { tipo: 'categorica', filas: [{ valor: 'mvd', texto: 'Montevideo', n: 120 }, { sin_valor: true, n: 80 }] });
  assert.ok(!('aviso' in g.propiedades.zona));
  // La categoría en cero vuelve al abrir, en su lugar y con 0.
  assert.deepEqual(cuadroDesdeGuardado(JSON.parse(JSON.stringify(g)), ['zona'], CAT_C88, 200).zona.filas,
    [{ valor: 'mvd', texto: 'Montevideo', n: 120 }, { valor: 'int', texto: 'Interior', n: 0 }, { sin_valor: true, n: 80 }]);
  // «Sin valor» va aunque esté en cero, y las filas de una numérica o de un texto, también.
  const z = cuadroC88(); z.edad.filas[1].n = 0; z.edad.filas[2].n = 100;
  assert.deepEqual(cuadroParaGuardar(z, 200).propiedades.zona.filas.at(-1), { sin_valor: true, n: 0 });
  assert.deepEqual(cuadroParaGuardar(z, 200).propiedades.edad.filas[1], { desde: 41, hasta: 90, n: 0 });
  // Lo que viene del formulario como texto se guarda como número.
  c.edad.filas[0] = { desde: /** @type {any} */ ('18'), hasta: /** @type {any} */ ('40'), n: /** @type {any} */ ('100') };
  assert.deepEqual(cuadroParaGuardar(c, 200).propiedades.edad.filas[0], { desde: 18, hasta: 40, n: 100 });
});

test('C88: con 600 categorías el editor no arma un cuadro que el servidor rechace', () => {
  const cats = Array.from({ length: 600 }, (_, i) => ({ clave: `l${i}`, etiqueta: `Localidad ${i}` }));
  const cat = [{ clave: 'localidad', etiqueta: 'Localidad', tipo: 'categorica', categorias: cats }];
  const c = cuadroInicialC88(['localidad'], cat, 500);
  assert.equal(c.localidad.filas.length, 601);
  // Lo de siempre: unas pocas localidades con cantidad y el resto en cero. Se guardan solo esas.
  c.localidad.filas[0].n = 300; c.localidad.filas[599].n = 150; c.localidad.filas[600].n = 50;
  const g = cuadroParaGuardar(c, 500);
  assert.equal(g.propiedades.localidad.filas.length, 3);
  assert.ok(g.propiedades.localidad.filas.length <= MAX_FILAS_CUADRO_C88);
  assert.equal(problemaCuadroGuardado(g), '');
  const vuelto = cuadroDesdeGuardado(JSON.parse(JSON.stringify(g)), ['localidad'], cat, 500);
  assert.equal(vuelto.localidad.filas.length, 601, 'al abrir vuelven las 600 categorías');
  assert.deepEqual([vuelto.localidad.filas[0].n, vuelto.localidad.filas[1].n, vuelto.localidad.filas[599].n, vuelto.localidad.filas[600].n], [300, 0, 150, 50]);
  assert.equal(problemaC88(vuelto.localidad, 500), '');
  // Las 600 con cantidad: el cuadro pasa el tope del servidor, se dice por qué y el editor no lo guarda.
  const todas = cuadroInicialC88(['localidad'], cat, 600);
  todas.localidad.filas.forEach((f) => { f.n = f.sin_valor ? 0 : 1; });
  const grande = cuadroParaGuardar(todas, 600);
  assert.equal(grande.propiedades.localidad.filas.length, 601);
  assert.match(problemaCuadroGuardado(grande), /«localidad» tiene más de 500 filas/);
  // Muchas propiedades, o etiquetas muy largas: también se avisa.
  const muchas = { n: 10, propiedades: Object.fromEntries(Array.from({ length: 201 }, (_, i) => [`p${i}`, { tipo: /** @type {'texto'} */ ('texto'), filas: [{ sin_valor: true, n: 10 }] }])) };
  assert.match(problemaCuadroGuardado(muchas), /más de 200 propiedades/);
  const largas = { n: 400, propiedades: { x: { tipo: /** @type {'categorica'} */ ('categorica'), filas: Array.from({ length: 400 }, (_, i) => ({ valor: `v${i}`, texto: 'é'.repeat(300), n: 1 })) } } };
  assert.match(problemaCuadroGuardado(largas), /pesa más de 200 KB/);
  // El tamaño se mide como json.dumps de Python, con «, » y «: »: 204.800 bytes justos pasan, uno más no.
  const justo = (/** @type {number} */ largo) => ({ n: 10, propiedades: { x: { tipo: /** @type {'texto'} */ ('texto'), filas: [{ valor: 'a'.repeat(largo), n: 10 }] } } });
  const base = '{"n": 10, "propiedades": {"x": {"tipo": "texto", "filas": [{"valor": "", "n": 10}]}}}'.length;
  assert.equal(problemaCuadroGuardado(justo(MAX_BYTES_CUADRO_C88 - base)), '');
  assert.match(problemaCuadroGuardado(justo(MAX_BYTES_CUADRO_C88 - base + 1)), /200 KB/);
});

test('C88: el editor no guarda con el borrador un cuadro que el servidor rechazaría, y avisa', () => {
  const h = readFileSync(new URL('../../web/js/editor_herramientas.js', import.meta.url), 'utf8');
  assert.match(h, /const g = cuadroParaGuardar\(cuadro, n\);\s*const problema = problemaCuadroGuardado\(g\);\s*if \(problema\) toast\([^\n]*no se guarda con el borrador[^\n]*'err'\);\s*else ctx\.cuadroUsado\(g\);/);
});

test('C88 R88.2 (criterio 2): otro cuadro reemplaza al anterior; mismoCuadro no mira el orden de las claves', () => {
  const a = cuadroParaGuardar(cuadroC88(), 200);
  const otro = cuadroC88(); otro.zona.filas[0].n = 100; otro.zona.filas[1].n = 100;
  const b = cuadroParaGuardar(otro, 200);
  assert.ok(!mismoCuadro(a, b));
  assert.ok(mismoCuadro(a, JSON.parse(JSON.stringify({ propiedades: a.propiedades, n: a.n }))));
  assert.ok(mismoCuadro(null, undefined));
  assert.ok(!mismoCuadro(a, null));
  assert.deepEqual(cuadroDesdeGuardado(b, ['zona'], CAT_C88, 200).zona.filas.map((f) => f.n), [100, 100, 0]);
});

test('C88 R88.1: una propiedad nueva entra con su cuadro inicial y la que ya no se usa se ignora', () => {
  const g = cuadroParaGuardar(cuadroC88(), 200);
  const c = cuadroDesdeGuardado(g, ['zona', 'region'], CAT_C88, 200);
  assert.deepEqual(Object.keys(c), ['zona', 'region']);
  assert.deepEqual(c.zona.filas.map((f) => f.n), [120, 80, 0], 'la zona se conserva aunque haya una clave nueva (antes se perdía todo)');
  assert.deepEqual(c.region, cuadroInicialC88(['region'], CAT_C88, 200).region);
  // Una propiedad que cambió de tipo en el catálogo arranca de cero.
  const cat = CAT_C88.map((p) => (p.clave === 'edad' ? { ...p, tipo: 'texto' } : p));
  assert.deepEqual(cuadroDesdeGuardado(g, ['edad'], cat, 200).edad, cuadroInicialC88(['edad'], cat, 200).edad);
});

test('C88 R88.1: una categoría desactivada sale con aviso y la fila dice cuánto falta; una nueva entra en 0', () => {
  const g = cuadroParaGuardar(cuadroC88(), 200);
  const cat = [{ ...CAT_C88[0], categorias: [{ clave: 'mvd', etiqueta: 'Montevideo' }, { clave: 'int', etiqueta: 'Interior', activa: false }, { clave: 'can', etiqueta: 'Canelones' }] }];
  const z = cuadroDesdeGuardado(g, ['zona'], cat, 200).zona;
  assert.deepEqual(z.filas, [{ valor: 'mvd', texto: 'Montevideo', n: 120 }, { valor: 'can', texto: 'Canelones', n: 0 }, { sin_valor: true, n: 0 }]);
  assert.match(z.aviso ?? '', /la categoría «Interior» ya no está activa: se sacó del cuadro/);
  assert.equal(problemaC88(z, 200), 'Faltan 80 para llegar a 200.');
});

test('C88 R88.1: con otra N se reescala manteniendo las proporciones', () => {
  const g = cuadroParaGuardar(cuadroC88(), 200);
  const c = cuadroDesdeGuardado(g, ['zona', 'region'], CAT_C88, 50);
  assert.deepEqual(c.zona.filas.map((f) => f.n), [30, 20, 0]);
  assert.deepEqual(c.region.filas.map((f) => f.n), [50], 'lo que arranca de cero ya está en la N nueva');
});

test('C88 (criterio 3): sin cuadro guardado se comporta como hoy', () => {
  for (const g of [null, undefined, /** @type {any} */ ({})]) {
    assert.deepEqual(cuadroDesdeGuardado(g, ['zona', 'edad', 'nombre'], CAT_C88, 500), cuadroInicialC88(['zona', 'edad', 'nombre'], CAT_C88, 500));
  }
});

test('C88 R88.3: la copia del navegador lleva el cuadro', () => {
  const srv = { def: { a: 1 }, cuadro: { n: 10, propiedades: {} }, cuestionarioId: 5, revision: 3 };
  assert.equal(recuperacionC88({ def: { a: 1 }, cuadro: { n: 10, propiedades: {} }, cuestionarioId: 5, revision: 3 }, srv), 'descartar');
  assert.equal(recuperacionC88({ def: { a: 1 }, cuadro: { n: 20, propiedades: {} }, cuestionarioId: 5, revision: 3 }, srv), 'restaurar',
    'solo cambió el cuadro: no se tira');
  assert.equal(recuperacionC88({ def: { a: 1 }, cuadro: null, cuestionarioId: 5, revision: 3 }, srv), 'restaurar', 'se borró y no se guardó');
  assert.equal(recuperacionC88({ def: { a: 1 }, cuadro: { n: 20, propiedades: {} }, cuestionarioId: 5, revision: 2 }, srv), 'preguntar');
  assert.equal(recuperacionC88({ def: { a: 1 }, cuestionarioId: 5, revision: 3 }, srv), 'descartar', 'una copia de antes de C88 no tiene cuadro: no cuenta');
  assert.equal(recuperacionC88({ def: { a: 1 }, cuadro: null, cuestionarioId: 5, revision: 3 }, { def: { a: 1 }, cuestionarioId: 5, revision: 3 }), 'descartar');
});

test('C88 R88.3: el editor manda el cuadro en el mismo guardado y en la copia del navegador', () => {
  const ed = readFileSync(new URL('../../web/js/editor.js', import.meta.url), 'utf8');
  // C97: el PUT manda la foto de la definición y el cuadro, sacada junta antes de enviar.
  assert.match(ed, /const foto = \{ def: S\.def, cuadro: S\.cuadroGuia \};/);
  // C106: el borrador es del cuestionario (la ruta por estudio queda para el estudio que todavía no tiene uno).
  assert.match(ed, /api\('PUT', S\.base \? `\/api\/cuestionarios-base\/\$\{S\.base\.id\}\/borrador\?revision=\$\{S\.revision\}` : `\/api\/estudios\/\$\{S\.estudio\}\/cuestionario\?revision=\$\{S\.revision\}`,\s+\{ definicion: f\.def, cuadro_guia: f\.cuadro \}\)/);
  assert.match(ed, /JSON\.stringify\(\{ def: S\.def, cuadro: S\.cuadroGuia,/);
  // Al abrir: el cuadro del servidor antes de recuperar la copia del navegador, y nada lo pisa después.
  const cargar = ed.slice(ed.indexOf('async function cargar('), ed.indexOf('// ───────────────────────────── C70: buscar el estudio'));
  assert.ok(cargar.indexOf('S.cuadroGuia = S.cuadroGuardado = c?.cuadro_guia ?? null') < cargar.indexOf('await recuperarLocal()'));
  assert.equal(cargar.match(/S\.cuadroGuia =/g)?.length, 1);
  const h = readFileSync(new URL('../../web/js/editor_herramientas.js', import.meta.url), 'utf8');
  assert.match(h, /cuadroDesdeGuardado\(S\.cuadroGuia, claves, S\.catalogo, n0\)/);
  assert.match(h, /const g = cuadroParaGuardar\(cuadro, n\);[\s\S]{0,200}ctx\.cuadroUsado\(g\)/, 'correr con otro cuadro lo reemplaza');
  assert.match(h, /ctx\.cuadroUsado\(null\)/, 'borrarlo');
  assert.match(h, /Borrar el cuadro guardado/);
  assert.match(h, /Empezar de cero/);
});

// ─────────────── C89: comentar desde el link de prueba (R59.8 → R89.1 a R89.5) ───────────────
// El servidor y la base están en tests/test_c81_c89.py; acá, qué se ofrece comentar en la página del link y
// cómo se lee en el editor el comentario de una revisión anterior (criterio 3).
import { MAX_COMENTARIO, preguntaBase, preguntasComentables } from '../../web/js/prueba-reglas.js';
import { actualDe, cabeceraComentario, comentarioAnterior, rotuloRevision } from '../../web/js/editor_modelo.js';

const escC89 = (/** @type {any} */ s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

test('C89 R89.1: preguntaBase saca la vuelta para que el editor ubique la pregunta', () => {
  assert.equal(preguntaBase('P5[3]'), 'P5');
  assert.equal(preguntaBase('EDAD'), 'EDAD');
  assert.equal(MAX_COMENTARIO, 2000);
});

test('C89 R89.1: preguntasComentables deduplica las vueltas, saca las fórmulas y deja el texto plano y corto', () => {
  const qs = preguntasComentables([
    { id: 'P5[1]', tipo: 'simple', texto: 'Hola **{guia.nombre}**, ¿cómo está?' },
    { id: 'P5[2]', tipo: 'simple', texto: 'otra vuelta' },
    { id: 'F1', tipo: 'formula', texto: '' },
    { id: 'P6', tipo: 'texto', texto: 'x'.repeat(80) },
  ]);
  assert.deepEqual(qs.map((q) => q.id), ['P5', 'P6']);
  assert.equal(qs[0].texto, 'Hola …, ¿cómo está?');
  assert.equal(qs[1].texto.length, 60);
  assert.ok(qs[1].texto.endsWith('…'));
  assert.deepEqual(preguntasComentables([]), []);
});

test('C89 R89.4: comentarioAnterior marca otra revisión u otra versión, y no marca uno sin revisión de la misma', () => {
  const actual = { id: 10, revision: 4 };
  assert.equal(comentarioAnterior({ cuestionario_id: 10, revision: 4 }, actual), false);
  assert.equal(comentarioAnterior({ cuestionario_id: 10, revision: 3 }, actual), true, 'el borrador se guardó después');
  assert.equal(comentarioAnterior({ cuestionario_id: 9, revision: 4 }, actual), true, 'otra versión');
  assert.equal(comentarioAnterior({ cuestionario_id: null, revision: null }, actual), true);
  assert.equal(comentarioAnterior({ cuestionario_id: 10, revision: null }, actual), false, 'de antes de C89: no se sabe');
});

test('C89 R89.4: actualDe es el borrador abierto, o la versión publicada que se mira', () => {
  assert.deepEqual(actualDe({ cuestionarioId: 10, revision: 4, versionVista: { id: 10, revision: 4 } }), { id: 10, revision: 4 });
  assert.deepEqual(actualDe({ cuestionarioId: null, revision: 0, versionVista: { id: 7, revision: 12 } }), { id: 7, revision: 12 });
  assert.deepEqual(actualDe({ cuestionarioId: null, revision: 0 }), { id: null, revision: null });
});

test('C89 R89.3 y R89.4 (criterios 2 y 3): la cabecera dice el nombre del link y distingue la revisión anterior', () => {
  const k = { autor: 'Cliente: revisión 1', creado_en: '2026-12-23T10:00:00Z', version: 2, revision: 3, cuestionario_id: 10,
    resuelto: false, link_prueba_id: 5 };
  const vieja = cabeceraComentario(k, { id: 10, revision: 4 }, escC89, () => '23/12 10:00');
  assert.equal(vieja.clase, 'anterior');
  assert.match(vieja.cabecera, /<b>Cliente: revisión 1<\/b>/);
  assert.match(vieja.cabecera, / · v2 rev\. 3/);
  assert.match(vieja.cabecera, /sobre una revisión anterior/);
  const actual = cabeceraComentario(k, { id: 10, revision: 3 }, escC89, () => '');
  assert.equal(actual.clase, '');
  assert.doesNotMatch(actual.cabecera, /anterior/);
  assert.doesNotMatch(actual.cabecera, /link/i, 'sin marca aparte (P-C89)');
  assert.equal(cabeceraComentario({ ...k, resuelto: true, resuelto_por: 'Ana' }, { id: 10, revision: 3 }, escC89, () => '').clase, 'resuelto');
  assert.match(cabeceraComentario({ ...k, autor: '<i>x</i>' }, { id: 10, revision: 3 }, escC89, () => '').cabecera, /&#60;i&#62;/, 'el autor se escapa');
});

test('C89: rotuloRevision da la versión y la revisión, o solo la versión', () => {
  assert.equal(rotuloRevision({ version: 3, revision: 5 }), ' · v3 rev. 5');
  assert.equal(rotuloRevision({ version: 3, revision: null }), ' · v3');
  assert.equal(rotuloRevision({ version: null, revision: 2 }), '');
});

test('C89 R89.1: la página del link ofrece comentar fuera de la zona que se repinta, y el editor usa la misma cabecera', () => {
  const p = readFileSync(new URL('../../web/js/prueba.js', import.meta.url), 'utf8');
  assert.match(p, /<div id="pr-preguntas">[^]*<\/div>[^]*\$\{htmlComentar\(/);
  // C101: la lista lee lo que cuenta en la pantalla (ef()), no el almacén entero.
  assert.match(p, /const qs = preguntasComentables\(S\.m\.preguntas\(S\.e\.pantalla, ef\(\)\)\)/);
  assert.match(p, /enlazarBuscadores\(\); refrescarComentables\(\); \};/, 'la lista se rearma cuando la pantalla se repinta');
  assert.match(p, /pedir\('comentar', \{ entrevista: S\.e\.entrevista, elemento, texto \}\)/);
  assert.match(p, /maxlength="\$\{MAX_COMENTARIO\}"/);
  for (const f of ['editor.js', 'editor_herramientas.js']) {
    const s = readFileSync(new URL(`../../web/js/${f}`, import.meta.url), 'utf8');
    assert.match(s, /cabeceraComentario\(k, actual, esc, fechaHora\)/, f);
    assert.match(s, /const actual = actualDe\(S\)/, f);
  }
});
