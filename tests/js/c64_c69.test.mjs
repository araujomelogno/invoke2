// C64 a C69 (specs/C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md): la
// parte del navegador que no necesita DOM. Lo que es regla vive en la base: tests/test_c64_c69.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { CAMBIO_SIN_PRUEBA, cambioDeEstudio, estudiosParaCambiar, textoNoSeDisca } from '../../web/js/estacion-reglas.js';
import { coincideBusqueda, destinoPorTexto, htmlTiposEstudio, internacionalesNuevos, textoAvisoInternacional } from '../../web/js/tipos-estudio.js';
import { AVISO_ANTES, TIPOS_DIA, avisoFijas, franjasParaGuardar, htmlFranjas } from '../../web/js/franjas.js';
import { finPrecargado, fueraDeLista, leerFin, opcionesFin, textoFin } from '../../web/js/disposiciones-fin.js';

const fuente = (/** @type {string} */ f) => readFileSync(new URL(`../../web/${f}`, import.meta.url), 'utf8');

// ─────────────────────────── C64 ───────────────────────────

const tipos = [
  { clave: 'fijo', nombre: 'Fijo', ejemplo: '2 412 3456', en_palabras: 'fijo', carga_en_guia: true, pacer: true, internacional: false, predeterminado: true, habilitado: true },
  { clave: 'int_ar', nombre: 'Argentina (+54)', ejemplo: '+54 11 4123 4567', en_palabras: 'Argentina', carga_en_guia: true, pacer: false, internacional: true, predeterminado: false, habilitado: false },
];

test('R64.1: una casilla por tipo, marcada si el estudio lo disca; solo el administrador la cambia', () => {
  const h = htmlTiposEstudio({ tipos, historial: [] }, true);
  assert.match(h, /data-tipo-estudio="fijo" checked/);
  assert.doesNotMatch(h, /data-tipo-estudio="int_ar" checked/);
  assert.match(h, /Destinos del exterior/);
  assert.match(h, /id="guardar-tipos"/);
  const ver = htmlTiposEstudio({ tipos, historial: [] }, false);
  assert.match(ver, /disabled/);
  assert.doesNotMatch(ver, /guardar-tipos/);
});

// El catálogo trae un destino por código de país: la tarjeta no los lista todos.
const muchos = [
  ...tipos,
  { clave: 'int_br', nombre: 'Brasil (+55)', ejemplo: '+55 11 2345 6789', en_palabras: 'Brasil', carga_en_guia: true, pacer: false, internacional: true, predeterminado: false, habilitado: true },
  { clave: 'int_pe', nombre: 'Perú (+51)', ejemplo: '+51 1 1234567', en_palabras: 'Perú', carga_en_guia: true, pacer: false, internacional: true, predeterminado: false, habilitado: false },
  { clave: 'int_py', nombre: 'Paraguay (+595)', ejemplo: '+595 21 234 5678', en_palabras: 'Paraguay', carga_en_guia: true, pacer: false, internacional: true, predeterminado: false, habilitado: false },
];

test('R64.5: del exterior se listan los que el estudio disca; los demás se agregan con el buscador', () => {
  const h = htmlTiposEstudio({ tipos: muchos, historial: [] }, true);
  assert.match(h, /data-tipo-estudio="int_br" checked/);
  for (const c of ['int_ar', 'int_pe', 'int_py']) assert.doesNotMatch(h, new RegExp(`data-tipo-estudio="${c}"`));
  assert.match(h, /<datalist id="destinos-exterior"><option value="Argentina \(\+54\)"><\/option><option value="Perú \(\+51\)">/);
  assert.doesNotMatch(h, /<option value="Brasil/);
  // Uno agregado sin guardar aparece marcado; lo que se desmarcó sigue desmarcado.
  const b = htmlTiposEstudio({ tipos: muchos, historial: [] }, true, undefined, { marcados: ['int_pe'], agregados: ['int_pe'] });
  assert.match(b, /data-tipo-estudio="int_pe" checked/);
  assert.doesNotMatch(b, /data-tipo-estudio="fijo" checked/);
  assert.match(b, /data-tipo-estudio="int_br" (?!checked)/);
  // Sin ninguno, se dice; quien no es administrador no tiene buscador.
  const nada = htmlTiposEstudio({ tipos, historial: [] }, false);
  assert.match(nada, /Este estudio no disca al exterior/);
  assert.doesNotMatch(nada, /agregar-destino/);
});

test('R64.5: el buscador encuentra el país por nombre, sin tildes, o por código', () => {
  assert.equal(destinoPorTexto(muchos, 'Perú (+51)')?.clave, 'int_pe');
  assert.equal(destinoPorTexto(muchos, 'peru')?.clave, 'int_pe');
  assert.equal(destinoPorTexto(muchos, '+595')?.clave, 'int_py');
  assert.equal(destinoPorTexto(muchos, '54')?.clave, 'int_ar');
  assert.equal(destinoPorTexto(muchos, 'parag')?.clave, 'int_py', 'un pedazo que es de uno solo');
  assert.equal(destinoPorTexto(muchos, 'a'), null, 'un pedazo que es de varios no elige');
  assert.equal(destinoPorTexto(muchos, 'Fijo'), null, 'un tipo nacional no es un destino');
  assert.equal(destinoPorTexto(muchos, '+99'), null);
  assert.ok(coincideBusqueda('Perú (+51) int_pe', 'PERU'));
  assert.ok(coincideBusqueda('Perú (+51) int_pe', '+51'));
  assert.ok(!coincideBusqueda('Perú (+51) int_pe', 'brasil'));
});

test('R64.6: el historial dice quién habilitó qué y cuándo', () => {
  const h = htmlTiposEstudio({ tipos, historial: [{ tipo: 'int_ar', tipo_nombre: 'Argentina (+54)', accion: 'habilita', en: '2026-12-01T10:00', autor_nombre: 'Ana' }] },
    true, (t) => `«${t}»`);
  assert.match(h, /«2026-12-01T10:00» · Ana habilitó Argentina \(\+54\)/);
});

test('Costo: habilitar un internacional pide confirmación, sin inventar una cifra', () => {
  assert.deepEqual(internacionalesNuevos(tipos, ['fijo', 'int_ar']).map((t) => t.clave), ['int_ar']);
  assert.deepEqual(internacionalesNuevos(tipos, ['fijo']), []);
  const t = textoAvisoInternacional(internacionalesNuevos(tipos, ['int_ar']), 'Cada llamada cuesta más.');
  assert.match(t, /Vas a habilitar el tipo «Argentina \(\+54\)» en este estudio\. Cada llamada cuesta más\./);
  assert.doesNotMatch(t, /\$|USD|\d+ ?(pesos|dólares)/);
});

test('R64.4: el discado manual dice si el número no es válido o si el estudio no disca ese tipo', () => {
  assert.match(textoNoSeDisca({ situacion: 'no_discable', numero_normalizado: '123' }), /no es de ningún tipo/);
  const t = textoNoSeDisca({ situacion: 'tipo_no_habilitado', tipo_nombre: 'Argentina (+54)', numero_normalizado: '541141234567' });
  assert.match(t, /Este estudio no disca números de tipo «Argentina \(\+54\)» \(541141234567\)/);
  assert.match(t, /administrador/);
  assert.equal(textoNoSeDisca({ situacion: 'tipo_no_habilitado', mensaje: 'del servidor' }), 'del servidor');
  assert.equal(textoNoSeDisca({ situacion: 'prohibido' }), 'Este número no se puede discar.');
  assert.equal(textoNoSeDisca({ situacion: 'discable' }), null);
});

// ─────────────────────────── C65 ───────────────────────────

test('R65.1: «Que la retome yo» arranca desmarcada', () => {
  const m = fuente('js/estacion.js').match(/<input type="checkbox" id="ag-mismo"[^>]*>/);
  assert.ok(m, 'la casilla existe');
  assert.doesNotMatch(m[0], /checked/);
});

// ─────────────────────────── C66 ───────────────────────────

test('R66.4: en pausa, sin caso, el cambio es directo: sin aviso ni bloqueo', () => {
  assert.deepEqual(cambioDeEstudio({ estado: 'pausa' }), { bloqueo: null, aviso: null });
});

test('R66.3: con un caso en mano, el aviso nombra el caso y dice que vuelve a la cola', () => {
  const c = cambioDeEstudio({ estado: 'preview', caso: { id: 812, identificador: 'H-0812' } });
  assert.equal(c.bloqueo, null);
  assert.match(c.aviso, /el caso H-0812/);
  assert.match(c.aviso, /vuelve a la cola/);
  assert.match(cambioDeEstudio({ caso: { id: 9 } }).aviso, /el caso 9/);
});

test('R66.5: un caso sin clasificar bloquea el cambio y dice que lo clasifique primero', () => {
  const sinClasificar = cambioDeEstudio({ estado: 'clasificando', caso: { id: 9 }, llamada: 'll-1' });
  assert.equal(sinClasificar.aviso, null);
  assert.match(sinClasificar.bloqueo, /el caso 9 sin clasificar: clasificalo primero/);
  assert.match(cambioDeEstudio({ estado: 'en_llamada', caso: { id: 9 }, llamada: 'll-1', conectada: true }).bloqueo, /Estás en una llamada/);
  assert.ok(cambioDeEstudio({ estado: 'en_llamada' }).bloqueo);
});

test('R66.1 y R66.2: los mismos estudios que al entrar, menos el actual, y sin prueba de audio', () => {
  const es = [{ id: 1, nombre: 'A' }, { id: 2, nombre: 'B' }, { id: 3, nombre: 'C' }];
  assert.deepEqual(estudiosParaCambiar(es, 2).map((e) => e.id), [1, 3]);
  assert.match(CAMBIO_SIN_PRUEBA, /No se repite la prueba de audio/);
  const js = fuente('js/estacion.js');
  assert.match(js, /\/api\/estacion\/estudios/);
  // El cambio monta el turno sin pasar por la prueba de audio.
  const cambiarA = js.slice(js.indexOf('async function cambiarA('), js.indexOf('// ───', js.indexOf('async function cambiarA(')));
  assert.match(cambiarA, /montarTurno\(\)/);
  assert.doesNotMatch(cambiarA, /pruebaAudio|prueba-audio/);
  assert.match(fuente('estacion.html'), /id="tb-cambiar"[^>]*>Cambiar de estudio</);
});

// ─────────────────────────── C67 ───────────────────────────

const franjas = [
  { tipo_dia: 'semana', nombre: 'mañana', desde: '09:00:00', hasta: '13:00:00' },
  { tipo_dia: 'semana', nombre: 'tarde', desde: '14:00:00', hasta: '20:00:00' },
  { tipo_dia: 'sabado', nombre: 'mañana', desde: '10:00:00', hasta: '13:00:00' },
];

test('R67.1: un bloque por tipo de día; el que no tiene franjas dice que ese día no se llama', () => {
  assert.deepEqual(TIPOS_DIA.map(([t]) => t), ['semana', 'sabado', 'domingo']);
  const h = htmlFranjas({ franjas, franjas_fijas_desde: null }, true);
  assert.equal((h.match(/data-tipo-dia="semana"/g) || []).length, 2);
  assert.equal((h.match(/data-tipo-dia="sabado"/g) || []).length, 1);
  assert.match(h, /data-franjas-de="domingo"><div class="small muted mb" data-sin-franjas>Sin franjas: ese día no se llama\./);
  assert.match(h, /value="09:00"/);
  assert.match(h, /data-franja-mas="domingo"/);
});

test('R67.5: antes de la primera llamada avisa que van a quedar fijas', () => {
  const h = htmlFranjas({ franjas, franjas_fijas_desde: null }, true);
  assert.ok(h.includes(AVISO_ANTES));
  assert.match(AVISO_ANTES, /primera llamada/);
});

test('R67.4: después de la primera llamada no se editan y dice desde cuándo', () => {
  const h = htmlFranjas({ franjas, franjas_fijas_desde: '2026-11-10T20:00:00Z' }, true, () => '10/11/2026 17:00');
  assert.ok(h.includes(avisoFijas('10/11/2026 17:00')));
  assert.doesNotMatch(h, /data-franja-mas|data-quitar-franja/);
  assert.match(h, /disabled/);
  assert.ok(!h.includes(AVISO_ANTES));
});

test('Guardar manda cada franja con su tipo de día y deja afuera las incompletas', () => {
  assert.deepEqual(franjasParaGuardar([
    { tipo_dia: 'domingo', nombre: ' tarde domingo ', desde: '15:00', hasta: '19:00' },
    { tipo_dia: 'semana', nombre: '', desde: '09:00', hasta: '10:00' },
  ]), [{ tipo_dia: 'domingo', nombre: 'tarde domingo', desde: '15:00', hasta: '19:00' }]);
});

// ─────────────────────────── C68 ───────────────────────────

const finales = [
  { codigo: 3, etiqueta: 'Completa' }, { codigo: 20, etiqueta: 'Filtrada', pide_motivo: true },
  { codigo: 18, etiqueta: 'Corregir', extendido: true },
];

test('R68.1: un desplegable con código y etiqueta, sin campo numérico libre', () => {
  assert.equal(textoFin(finales[1]), '20 · Filtrada');
  const h = opcionesFin(finales, 20);
  assert.match(h, /<option value="20" selected>20 · Filtrada \(pide motivo\)<\/option>/);
  assert.match(h, /<option value="3" >3 · Completa<\/option>/);
  assert.match(h, /<optgroup label="Revisión"><option value="18" >18 · Corregir/);
  const regla = fuente('js/editor.js');
  assert.doesNotMatch(regla, /type="number" data-fin/);
  assert.match(regla, /<select class="fselect" data-fin=/);
});

test('R68.4: un código guardado que no está en la lista se conserva, elegido y marcado', () => {
  assert.equal(fueraDeLista(finales, 5), true);
  assert.equal(fueraDeLista(finales, 3), false);
  const h = opcionesFin(finales, 5);
  assert.match(h, /^<option value="5" selected data-fuera-de-lista>5 · fuera de lista<\/option>/);
  assert.doesNotMatch(h, /value="3" selected/);
});

test('R68.5: se precarga la primera válida de la versión, no un 20 fijo', () => {
  assert.equal(finPrecargado(finales), 3);
  assert.equal(finPrecargado([{ codigo: 4, etiqueta: 'Rechazada' }]), 4);
  assert.equal(finPrecargado([]), undefined);
  assert.equal(leerFin('20'), 20);
  assert.doesNotMatch(fuente('js/editor.js'), /r\.fin = 20/);
});

// ─────────────────────────── C69 ───────────────────────────

test('R69 y P-C84: «Aleatorizar» es el modo de siempre y «Rotar» solo el modo cíclico de C84', () => {
  for (const f of ['js/editor.js', 'js/editor_modelo.js', 'js/editor_herramientas.js', 'editor.html']) {
    assert.doesNotMatch(fuente(f), /baraj|randomiz/i, f);
    // P-C84: «rotar» vuelve solo como el modo nuevo: el valor 'rotar', el rótulo «Rotar» y rotar_bloques.
    const sinElModo = fuente(f).replace(/'rotar'|"rotar"|\bRotar\b|rotar_bloques|rotar-bloques/g, '');
    assert.doesNotMatch(sinElModo, /rotar/i, f);
  }
  assert.match(fuente('js/editor_modelo.js'), /Aleatorizar opciones/);
  assert.match(fuente('js/editor_modelo.js'), /\['aleatorizar', 'Aleatorizar'\], \['rotar', 'Rotar'\]/);
  // P-C69a: la función interna del motor no cambia de nombre.
  assert.match(fuente('js/motor.js'), /export function barajar\(/);
});
