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
});
