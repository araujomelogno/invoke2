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
