// C24 a C33: la fila de acciones del puesto, la salida única después de cerrar, las notas, el
// disparo automático y la escalera de modos (specs/INVOKE 2 — C24 el cuestionario queda en pantalla
// cuando no hay más casos.md).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { ACCIONES, AVISO_NOTAS, CALIFICAR_LLAMADA, MOMENTOS, NOTA_MAX, SALIDAS_ENCUESTA, atajo, contadorNota, cuerpoInterrupcion,
  despuesDeCerrar, fila, momento, pideMotivo, textoDisparo, textoLiberados, tituloNotas } from '../../web/js/acciones.js';
import { ESCALONES, escalonDe, guardarEscalon, textoModo } from '../../web/js/escalera.js';

const L = 'll-1';
const it = (/** @type {any} */ x = {}) => ({ llamada_id: L, en_curso: true, conectada: true, terminada: false, disp_tel: null,
  disp_tel_sistema: false, encuesta_iniciada: false, ...x });
const estado = (/** @type {any[]} */ a) => a.filter((x) => x.visible).map((x) => `${x.id}:${x.habilitada ? 'on' : 'off'}`).join(' ');

test('R29.7: el momento del intento sale de lo que sabe el servidor y del final del cuestionario', () => {
  assert.equal(momento({ llamada: null }), 'sin_llamada');
  assert.equal(momento({ llamada: L, intento: null }), 'sonando');
  assert.equal(momento({ llamada: L, intento: it({ conectada: false }) }), 'sonando');
  // Un intento de otra llamada (llegó tarde) no cuenta.
  assert.equal(momento({ llamada: L, intento: it({ llamada_id: 'otra' }) }), 'sonando');
  assert.equal(momento({ llamada: L, intento: it() }), 'linea');
  assert.equal(momento({ llamada: L, intento: it({ disp_tel: 4 }) }), 'contesta');
  assert.equal(momento({ llamada: L, intento: it({ disp_tel: 4, encuesta_iniciada: true }) }), 'encuesta');
  assert.equal(momento({ llamada: L, intento: it({ disp_tel: 4, encuesta_iniciada: true }), fin: 3 }), 'fin');
  assert.deepEqual(MOMENTOS.map((m) => m.id), ['sin_llamada', 'sonando', 'linea', 'contesta', 'encuesta', 'fin']);
});

test('R29.5: qué se habilita en cada momento se calcula en un solo lugar', () => {
  assert.equal(estado(fila('sin_llamada', null)), 'calificar_llamada:off calificar_encuesta:off agendar:off interrumpir:off');
  assert.equal(estado(fila('sonando', it({ conectada: false, en_curso: false }))), 'calificar_llamada:off calificar_encuesta:off agendar:off interrumpir:off');
  // R27.1 y R28.1: Interrumpir y Agendar también con la llamada conectada y el cuestionario sin abrir.
  assert.equal(estado(fila('linea', it())), 'calificar_llamada:on calificar_encuesta:off agendar:on interrumpir:on');
  assert.equal(estado(fila('contesta', it({ disp_tel: 4 }))), 'calificar_encuesta:on agendar:on interrumpir:on');
  // R29.2: después de Acepta, Calificar encuesta desaparece.
  assert.equal(estado(fila('encuesta', it({ disp_tel: 4, encuesta_iniciada: true }))), 'agendar:on interrumpir:on');
  assert.equal(estado(fila('fin', it({ disp_tel: 4, encuesta_iniciada: true }), { finEtiqueta: 'Filtrada' })), 'agendar:on interrumpir:on terminar:on');
  // R29.3: el botón dice con qué termina.
  assert.equal(fila('fin', it(), { finEtiqueta: 'Filtrada' }).find((a) => a.id === 'terminar')?.texto, 'Terminar como Filtrada');
  // Sin llamada en curso (otro encuestador, ya hay disposición de encuesta), nada se habilita.
  assert.equal(estado(fila('encuesta', it({ en_curso: false, disp_tel: 4, encuesta_iniciada: true }))), 'agendar:off interrumpir:off');
});

test('R27.1: el aviso al pasar por encima, con la llamada sin estar en curso', () => {
  const f = fila('sin_llamada', null);
  assert.equal(f.find((a) => a.id === 'interrumpir')?.porque, 'Solo se puede interrumpir una entrevista en curso');
  assert.equal(f.find((a) => a.id === 'agendar')?.porque, 'Solo se puede agendar con una llamada en curso');
  assert.match(fila('linea', it()).find((a) => a.id === 'calificar_encuesta')?.porque ?? '', /Primero calificá la llamada/);
});

test('P-C29: con el detector diciendo persona, Calificar llamada no se habilita y la encuesta sí', () => {
  const amd = it({ disp_tel: 4, disp_tel_sistema: true });
  assert.equal(momento({ llamada: L, intento: amd }), 'contesta');
  const f = fila('contesta', amd);
  const cl = f.find((a) => a.id === 'calificar_llamada');
  assert.equal(cl?.habilitada, false);
  assert.match(cl?.porque ?? '', /detector/);
  assert.equal(f.find((a) => a.id === 'calificar_encuesta')?.habilitada, true);
});

test('R28.4 y R29.6: atajos Alt + letra, solo para lo habilitado', () => {
  const f = fila('encuesta', it({ disp_tel: 4, encuesta_iniciada: true }));
  assert.equal(atajo({ altKey: true, code: 'KeyI', key: 'i' }, f), 'interrumpir');
  assert.equal(atajo({ altKey: true, code: 'KeyA', key: 'å' }, f), 'agendar');   // Alt cambia `key` en algunos teclados
  assert.equal(atajo({ altKey: true, code: 'KeyL', key: 'l' }, f), null);         // no visible en este momento
  assert.equal(atajo({ altKey: false, code: 'KeyI', key: 'i' }, f), null);
  assert.equal(atajo({ altKey: true, ctrlKey: true, code: 'KeyI', key: 'i' }, f), null);
  assert.equal(atajo({ altKey: true, code: 'KeyI', key: 'i' }, fila('sin_llamada', null)), null);
  assert.equal(new Set(ACCIONES.map((a) => a.tecla)).size, ACCIONES.length, 'cada acción con su tecla');
});

test('R29.1 y R29.2: las opciones de cada diálogo', () => {
  assert.deepEqual(CALIFICAR_LLAMADA, [4, 5, 9, 8]);
  assert.deepEqual(SALIDAS_ENCUESTA.map((s) => s.salida), ['acepta', '22', '4', '8']);
  assert.equal(SALIDAS_ENCUESTA[0].codigo, null, 'Acepta no es una disposición');
  const cat = [{ codigo: 4, comportamiento: 20 }, { codigo: 8, comportamiento: 21 }, { codigo: 20, comportamiento: 21 }];
  assert.equal(pideMotivo(cat, 4), false);
  assert.equal(pideMotivo(cat, 8), true);
  assert.equal(pideMotivo(cat, 20), true);
  assert.equal(pideMotivo(cat, null), false);
});

test('R27.2: «otro» exige observaciones; los demás motivos no', () => {
  const motivos = [{ clave: 'corto', exige_observaciones: false }, { clave: 'otro', exige_observaciones: true }];
  assert.deepEqual(cuerpoInterrupcion(motivos, null, ''), { ok: false, error: 'Elegí el motivo.' });
  assert.equal(cuerpoInterrupcion(motivos, 'otro', '  ').ok, false);
  assert.deepEqual(cuerpoInterrupcion(motivos, 'otro', ' se cortó la luz '), { ok: true, cuerpo: { motivo_frecuente: 'otro', observaciones: 'se cortó la luz' } });
  assert.deepEqual(cuerpoInterrupcion(motivos, 'corto', ''), { ok: true, cuerpo: { motivo_frecuente: 'corto' } });
});

test('R24.3 y R24.5: después de cerrar siempre se repinta primero; el pedido viene después', () => {
  for (const modo of ['manual', 'preview', 'power', 'predictivo']) {
    for (const est of ['disponible', 'pausa']) assert.equal(despuesDeCerrar({ estado: est, modo }).repintar, true, `${modo}/${est}`);
  }
  assert.equal(despuesDeCerrar({ estado: 'disponible', modo: 'preview' }).pedir, 'preview');
  assert.equal(despuesDeCerrar({ estado: 'disponible', modo: 'power' }).pedir, 'auto');
  assert.equal(despuesDeCerrar({ estado: 'pausa', modo: 'preview' }).pedir, null);
  assert.equal(despuesDeCerrar({ estado: 'disponible', modo: 'manual' }).pedir, null);
});

// R24.5: la regresión del defecto. El pedido que no trae caso tiene que encontrar la pantalla ya
// repintada; se mira el código del puesto, porque el defecto fue un camino que se saltaba el repintado.
test('R24.1 a R24.4: el puesto repinta antes de pedir, guarda los botones y atrapa lo que se escapa', () => {
  const src = readFileSync(new URL('../../web/js/estacion.js', import.meta.url), 'utf8');
  const cuerpo = (/** @type {string} */ nombre) => {
    const i = src.indexOf(`function ${nombre}(`);
    assert.ok(i >= 0, nombre);
    return src.slice(i, src.indexOf('\n}\n', i));
  };
  const soe = cuerpo('siguienteOEsperar');
  assert.ok(soe.indexOf('pintarEspera()') < soe.indexOf('pedirCaso()'), 'R24.3: repinta antes de pedir');
  assert.equal((soe.match(/return/g) || []).length, 0, 'R24.3: una sola puerta, sin retornos tempranos');
  const pc = cuerpo('pedirCaso');
  const sinCasoRama = pc.slice(pc.indexOf('if (!r.caso)'));
  assert.ok(sinCasoRama.indexOf('pintarEspera()') >= 0 && sinCasoRama.indexOf('pintarEspera()') < sinCasoRama.indexOf('return'), 'R24.1');
  // R24.2: cada manejador que arma una URL con el caso empieza preguntando si el caso sigue.
  for (const f of ['avanzar', 'devolverALaCola', 'llamar', 'guardarNota', 'reintentarDisparo', 'ejecutar', 'accion', 'confirmarFin', 'terminarEntrevista', 'mostrarPantalla', 'iniciarEntrevista']) {
    assert.match(cuerpo(f), /sinCaso\(\)/, `${f} sin guarda`);
  }
  // R29.4: el diálogo genérico no existe más.
  assert.doesNotMatch(src, /Terminar y clasificar|function clasificar\(|[^`]prompt\(/);
  // R24.4: un manejador global.
  assert.match(src, /addEventListener\('unhandledrejection'/);
  assert.match(src, /addEventListener\('error'/);
});

test('C26: el puesto cuenta los casos que el sistema liberó solo', () => {
  assert.equal(textoLiberados([]), '');
  assert.equal(textoLiberados([{ caso_id: 7, identificador: 'CLI-7', texto: 'no tiene teléfonos' }]),
    'El caso CLI-7 volvió a la cola solo: no tiene teléfonos. Te llega el siguiente.');
  assert.match(textoLiberados([{ caso_id: 1, texto: 'a' }, { caso_id: 2, texto: 'b' }]), /^2 casos volvieron a la cola solos/);
});

test('R25.4: sin audio se ofrece reintentar; sin número, no', () => {
  assert.equal(textoDisparo({ ok: true }), '');
  assert.equal(textoDisparo(null), '');
  assert.match(textoDisparo({ ok: false, motivo: 'el audio del puesto no está conectado', reintentar: true }), /reintentá/);
  assert.doesNotMatch(textoDisparo({ ok: false, motivo: 'El caso no tiene un teléfono que se pueda discar.', reintentar: false }), /reintentá/);
});

test('C31: el panel de notas y su contador', () => {
  assert.equal(tituloNotas([]), 'Notas del caso');
  assert.equal(tituloNotas([{}, {}]), 'Notas del caso (2)');
  assert.equal(NOTA_MAX, 500);
  assert.deepEqual(contadorNota(''), { quedan: 500, ok: false, texto: '500 caracteres' });
  assert.equal(contadorNota('   ').ok, false);
  assert.equal(contadorNota('x'.repeat(500)).ok, true);
  assert.deepEqual(contadorNota('x'.repeat(503)), { quedan: -3, ok: false, texto: '3 de más' });
});

test('R31.5: el aviso de Exportar es el mismo texto que el del servidor', () => {
  const py = readFileSync(new URL('../../invoke/servicios/exportacion.py', import.meta.url), 'utf8');
  const m = py.match(/AVISO_NOTAS = \(((?:"[^"]*"\s*)+)\)/);
  assert.ok(m);
  const texto = [...m[1].matchAll(/"([^"]*)"/g)].map((x) => x[1]).join('');
  assert.equal(AVISO_NOTAS, texto);
});

test('R25.1 y R25.2: la escalera de cinco escalones sobre modo_discado + disparo_automatico', () => {
  assert.deepEqual(ESCALONES.map((e) => e.titulo), ['Manual', 'Preview', 'Preview con disparo automático', 'Power', 'Predictivo']);
  assert.deepEqual(ESCALONES.map((e) => e.modo), ['manual', 'preview', 'preview', 'power', 'predictivo'], 'ningún quinto valor de modo_discado');
  assert.deepEqual(ESCALONES.filter((e) => e.pacer).map((e) => e.id), ['power', 'predictivo'], 'parámetros del discador solo en 4 y 5');
  assert.equal(escalonDe({ modo_discado: 'preview', disparo_automatico: true }).id, 'preview_auto');
  assert.equal(escalonDe({ modo_discado: 'preview', disparo_automatico: false }).id, 'preview');
  assert.equal(escalonDe({ modo_discado: 'power', disparo_automatico: true }).id, 'power', 'un disparo fuera de preview no cambia el escalón');
  for (const e of ESCALONES) assert.equal(escalonDe({ modo_discado: guardarEscalon(e.id).modo_discado, disparo_automatico: guardarEscalon(e.id).disparo_automatico }).id, e.id);
  assert.deepEqual(guardarEscalon('preview_auto'), { modo_discado: 'preview', disparo_automatico: true });
  assert.deepEqual(guardarEscalon('power'), { modo_discado: 'power', disparo_automatico: false });
  assert.equal(textoModo({ modo_discado: 'preview', disparo_automatico: true }), 'preview automático');
  assert.equal(textoModo({ modo_discado: 'manual' }), 'manual');
});
