// C95: avance automático de pantalla (specs/INVOKE 2 — C91 a C99 editor, exportación, suplentes e inactividad.md).
// Criterio 28 y los gemelos JS de los criterios 29 a 31 (los de Python están en tests/test_c91_c99.py).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Motor } from '../../web/js/motor.js';
import { MOTIVOS, apagarAvances, cuentan, debeAvanzar, motivoSinAvance } from '../../web/js/avance.js';
import { camposDe, aplicarCampos, crudosDe } from '../../web/js/editor_modelo.js';

const raiz = new URL('../../', import.meta.url);
const fuente = (/** @type {string} */ p) => readFileSync(new URL(p, raiz), 'utf8');

/** @param {string} id @param {Record<string, any>} [x] */
const simple = (id, x = {}) => ({ id, tipo: 'simple', texto: '¿?', opciones: [{ codigo: '1', texto: 'Sí' }, { codigo: '2', texto: 'No' }, { codigo: '9', texto: 'Otro', otro: true }], ...x });

/** S1 (con avance) → S2 → S3. @param {Record<string, any>} [s1] */
const def = (s1 = {}) => ({ formato: 1, id: 'c95', nombre: 'C95', bloques: [{ id: 'B1', pantallas: [
  { id: 'S1', avance_automatico: true, preguntas: [simple('P1')], ...s1 },
  { id: 'S2', preguntas: [{ id: 'P2', tipo: 'numero', texto: 'Edad' }] },
  { id: 'S3', avance_automatico: true, preguntas: [simple('P3')] }] }] });

test('C95 criterio 28: una pantalla con una simple avanza al responder', () => {
  const m = new Motor(def(), {}, 1);
  // Síncrono: devuelve un booleano, no una promesa ni un temporizador (R95.3, sin retardo).
  const r = debeAvanzar(m, 'S1', { P1: '1' }, 'P1');
  assert.equal(r, true);
  assert.equal(typeof r, 'boolean');
  // Y avanza adonde iría Siguiente: el motor no cambia (R95.5).
  assert.deepEqual(m.siguiente('S1', { P1: '1' }), { pantalla: 'S2' });
});

test('C95 criterio 28: lo que no avanza', () => {
  const sin = def({ avance_automatico: undefined });
  assert.equal(debeAvanzar(new Motor(sin, {}, 1), 'S1', { P1: '1' }, 'P1'), false, 'sin la casilla');
  const m = new Motor(def(), {}, 1);
  assert.equal(debeAvanzar(m, 'S1', { P1: '9' }, 'P1'), false, 'la opción «otro» pide especificar');
  assert.equal(debeAvanzar(m, 'S1', { P1: '' }, 'P1'), false, 'sin valor');
  assert.equal(debeAvanzar(m, 'S1', {}, 'P1'), false, 'sin valor');
  assert.equal(debeAvanzar(m, 'S1', { P1: '1', 'P1.otro': 'x' }, 'P1.otro'), false, 'otra variable (lo que se especifica)');
  assert.equal(debeAvanzar(m, 'S1', { P1: '7' }, 'P1'), false, 'un código que no es opción');
  // R95.4 en ejecución: la última pantalla termina; después del fin no hay Volver en el link de prueba.
  assert.deepEqual(m.siguiente('S3', { P1: '1', P2: 3, P3: '1' }), { fin: 3 });
  assert.equal(debeAvanzar(m, 'S3', { P1: '1', P2: 3, P3: '1' }, 'P3'), false, 'lo que sigue es el fin');
  // Las pantallas que siguen no se muestran: también es el fin.
  const d = def();
  d.bloques[0].pantallas[1].mostrar_si = { op: '==', args: [{ var: 'P1' }, '1'] };
  d.bloques[0].pantallas.pop();
  const m2 = new Motor(d, {}, 1);
  assert.equal(debeAvanzar(m2, 'S1', { P1: '2' }, 'P1'), false);
  assert.equal(debeAvanzar(m2, 'S1', { P1: '1' }, 'P1'), true);
  // Un salto de la opción sí avanza (hay Atrás).
  const d3 = def();
  d3.bloques[0].pantallas[0].preguntas[0].opciones[1].ir_a = 'S3';
  assert.equal(debeAvanzar(new Motor(d3, {}, 1), 'S1', { P1: '2' }, 'P1'), true);
  // Una definición que no califica (la cargó alguien a mano) no avanza aunque tenga la casilla.
  assert.equal(debeAvanzar(new Motor(def({ preguntas: [simple('P1'), simple('P4')] }), {}, 1), 'S1', { P1: '1' }, 'P1'), false);
  // Una expresión que no se puede evaluar: no avanza (confirma Siguiente, que dice el error).
  const d4 = def({ siguiente: [{ si: { op: '>', args: [{ var: 'P1' }, { var: 'NO_EXISTE' }] }, ir_a: 'S3' }] });
  assert.equal(typeof debeAvanzar(new Motor(d4, {}, 1), 'S1', { P1: '1' }, 'P1'), 'boolean');
});

test('C95 criterio 28: una mostrar_si dinámica deja la pantalla con una simple visible', () => {
  // Estático, dos simples no califican aunque una sea condicional (no se ofrece la casilla).
  const d = def({ preguntas: [simple('P1'), simple('P4', { mostrar_si: { op: '==', args: [{ guia: 'zona' }, 'x'] } })] });
  assert.equal(motivoSinAvance(d.bloques[0].pantallas[0]), 'preguntas');
});

test('C95 criterio 28: en un bloque que se repite avanza con el id de la vuelta', () => {
  const d = { formato: 1, id: 'c95', nombre: 'C95', bloques: [
    { id: 'B0', pantallas: [{ id: 'S0', preguntas: [{ id: 'N', tipo: 'numero', texto: '¿Cuántos?' }] }] },
    { id: 'B1', repetir: { veces: { var: 'N' } }, pantallas: [{ id: 'S1', avance_automatico: true, preguntas: [simple('P1')] }] },
    { id: 'B2', pantallas: [{ id: 'S9', preguntas: [{ id: 'P9', tipo: 'numero', texto: 'Fin' }] }] }] };
  const m = new Motor(d, {}, 1);
  const r = { N: 2, 'P1[1]': '1', 'P1[2]': '2' };
  const seq = m.secuenciaDe(r);
  const vuelta = seq.find((/** @type {string} */ x) => x.startsWith('S1['));
  assert.ok(vuelta, seq.join());
  const otra = seq[seq.indexOf(vuelta) + 1];
  const nombre = m.preguntas(otra, r)[0].id;
  assert.match(nombre, /^P1\[/);
  assert.equal(debeAvanzar(m, otra, r, nombre), true);
  assert.equal(debeAvanzar(m, otra, r, 'P1'), false, 'el nombre es el de la instancia');
});

test('C95 criterio 29: agregar una segunda pregunta apaga la casilla y avisa', () => {
  const d = def();
  assert.deepEqual(apagarAvances(d), { def: d, avisos: [] });
  assert.equal(apagarAvances(d).def, d, 'sin nada que apagar no copia');
  const d2 = structuredClone(d);
  d2.bloques[0].pantallas[0].preguntas.push(simple('P4'));
  const r = apagarAvances(d2);
  assert.equal('avance_automatico' in r.def.bloques[0].pantallas[0], false);
  assert.equal(r.def.bloques[0].pantallas[2].avance_automatico, true, 'la otra pantalla no se toca');
  assert.deepEqual(r.avisos, [`Pantalla S1: se apagó el avance automático: ${MOTIVOS.preguntas}.`]);
  assert.equal(d2.bloques[0].pantallas[0].avance_automatico, true, 'no muta la entrada');
  // Cambiar el tipo a múltiple, también.
  const d3 = structuredClone(d);
  d3.bloques[0].pantallas[2].preguntas[0].tipo = 'multiple';
  assert.deepEqual(apagarAvances(d3).avisos, [`Pantalla S3: se apagó el avance automático: ${MOTIVOS.tipo}.`]);
  // El editor lo hace en cambiar y cambiarEnVivo, antes del historial.
  const ed = fuente('web/js/editor.js');
  const cuerpo = (/** @type {string} */ f) => ed.slice(ed.indexOf(`function ${f}(`), ed.indexOf('\n}\n', ed.indexOf(`function ${f}(`)));
  for (const f of ['cambiar', 'cambiarEnVivo']) {
    const c = cuerpo(f);
    assert.ok(c.indexOf('sinAvancesInvalidos(def)') >= 0 && c.indexOf('sinAvancesInvalidos(def)') < c.indexOf('S.hist.registrar'), f);
  }
});

test('C95 criterio 30: una pantalla con un enunciado y una simple sí califica', () => {
  const e = { id: 'E1', tipo: 'enunciado', texto: 'Le voy a leer.' };
  assert.equal(motivoSinAvance({ id: 'S', preguntas: [e, simple('P1')] }), null);
  assert.equal(motivoSinAvance({ id: 'S', preguntas: [e, simple('P1'), simple('P2')] }), 'preguntas');
  assert.equal(cuentan(e), false);
  assert.equal(cuentan({ id: 'F', tipo: 'formula' }), false);
  assert.equal(cuentan(simple('P', { oculta: true })), false);
  const d = def({ preguntas: [e, simple('P1')] });
  const m = new Motor(d, {}, 1);
  assert.equal(debeAvanzar(m, 'S1', { P1: '1' }, 'P1'), true);
  assert.deepEqual(apagarAvances(d).avisos, []);
});

test('C95 criterio 31: si después no hay Volver, el editor no ofrece la casilla', () => {
  const fin = { id: 'S1', preguntas: [simple('P1')], siguiente: [{ si: { op: '==', args: [{ var: 'P1' }, '2'] }, fin: 7 }] };
  assert.equal(motivoSinAvance(fin), 'fin');
  const campo = camposDe('pantalla', fin).find((c) => c.k === 'avance_automatico');
  assert.ok(campo?.deshabilitado?.includes('después del fin no hay Volver'), JSON.stringify(campo));
  const ok = camposDe('pantalla', { id: 'S1', preguntas: [simple('P1')] }).find((c) => c.k === 'avance_automatico');
  assert.equal(ok?.deshabilitado, undefined);
  assert.equal(ok?.tipo, 'check');
  // Si se agrega la regla, se apaga sola.
  const d = def({ siguiente: fin.siguiente });
  assert.deepEqual(apagarAvances(d).avisos, [`Pantalla S1: se apagó el avance automático: ${MOTIVOS.fin}.`]);
  // La casilla pintada apagada (htmlCampo) y puesta al día en vivo (sincronizarAvance).
  const ed = fuente('web/js/editor.js');
  assert.match(ed, /x\.deshabilitado \? ' disabled' : ''/);
  assert.match(ed, /function sincronizarAvance/);
});

test('C95: el ida y vuelta del formulario de la pantalla no escribe la casilla (R34.5)', () => {
  const p = { id: 'S1', preguntas: [simple('P1')] };
  const campos = camposDe('pantalla', p);
  assert.deepEqual(aplicarCampos(p, campos, crudosDe(campos, p)), p);
  const prendida = aplicarCampos(p, campos, { ...crudosDe(campos, p), avance_automatico: true });
  assert.equal(prendida.avance_automatico, true);
  const apagada = aplicarCampos(prendida, campos, { ...crudosDe(campos, prendida), avance_automatico: false });
  assert.notEqual(apagada.avance_automatico, true);
});

test('C95 criterio 28: el puesto, el link de prueba y la vista previa usan debeAvanzar, sin retardo', () => {
  for (const f of ['web/js/estacion.js', 'web/js/prueba.js', 'web/js/editor.js']) {
    const s = fuente(f);
    assert.match(s, /import \{[^}]*\bdebeAvanzar\b[^}]*\} from '\.\/avance\.js'/, f);
    assert.match(s, /debeAvanzar\(m, /, f);
  }
  const av = fuente('web/js/avance.js');
  assert.doesNotMatch(av, /setTimeout|setInterval|requestAnimationFrame/);
  // El puesto no manda dos veces la misma pantalla (el avance y Siguiente pueden llegar juntos).
  const est = fuente('web/js/estacion.js');
  assert.ok(est.includes('if (sinCaso() || S.avanzando) return;'));
  assert.match(est, /finally \{ S\.avanzando = false; \}/);
});
