// C90 a C99 (specs/INVOKE 2 — C90 tope global de llamadas simultáneas.md y specs/INVOKE 2 — C91 a C99
// editor, exportación, suplentes e inactividad.md): la parte del navegador que no necesita DOM. Cada
// pedido agrega su sección.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { textoDisparo } from '../../web/js/acciones.js';
import { esSinCanales } from '../../web/js/estacion-reglas.js';
import { htmlObservabilidad } from '../../web/js/observabilidad.js';
import { readFileSync } from 'node:fs';
import { Motor, esEnunciado } from '../../web/js/motor.js';
import { htmlPregunta, leerPregunta } from '../../web/js/preguntas.js';
import { operandos } from '../../web/js/condiciones.js';
import { variablesDelCuestionario } from '../../web/js/referencias.js';
import { referenciable } from '../../web/js/estructura.js';
import { CAMPOS_ENUNCIADO, TIPOS_PREGUNTA, anterioresReferenciables, camposDe, origenesPosibles } from '../../web/js/editor_modelo.js';
import { NOTA_INTERVENCIONES, NOTA_MAYUSCULAS, TEXTO_INTERVENCIONES, TEXTO_MAYUSCULAS, rutaExportar } from '../../web/js/exportar-reglas.js';

// ─────────────────────────── C90 ───────────────────────────

const SIN_CANALES = 'No hay canales libres en este momento: todas las líneas están ocupadas. Volvé a intentar en unos segundos.';
const periodoT = { originadas: 0, atendidas: 0, atendidas_pct: null, contestador: 0, fallas_tronco: 0, administrativas: 0,
  abandono: null, causas: [], fallas_por_causa: [] };
const periodoQ = { muestras: 0, degradadas: 0, degradadas_pct: null, jitter_p50: null, jitter_p95: null,
  perdida_p50: null, perdida_p95: null, rtt_p50: null, rtt_p95: null, tx_jitter_p50: null, tx_perdida_p50: null };
/** @param {any} telefonia */
const estado = (telefonia) => ({
  ahora: '2026-12-23T21:00:00+00:00', zona: 'America/Montevideo', panel_infra: null,
  general: { semaforo: 'verde', motivos: [] },
  servicios: { semaforo: 'verde', regla: 'r', motivos: [], servicios: [] },
  base: { semaforo: 'verde', regla: 'r', motivos: [], tamano: 1024, tablas: [], conexiones: [], en_uso: 1, maximo: 100,
    uso_conexiones: 0.01, largas: [], disco: null, uso_disco: null, historia: [], dias_al_80: null },
  telefonia: { semaforo: 'verde', regla: 'r', motivos: [], hora: periodoT, hoy: periodoT, ...telefonia },
  calidad: { semaforo: 'gris', regla: 'r', motivos: [], puesto: { hora: periodoQ, hoy: periodoQ, peores: [], por_turn: 0 },
    tronco: { hora: periodoQ, hoy: periodoQ } },
});

test('R90.8, R90.10 y R90.11: observabilidad muestra en curso / tope, las ignoradas y los rechazos por origen', () => {
  const h = htmlObservabilidad(estado({ en_curso: 18, tope: 30, umbral_min: 120, huerfanas: 0, rechazos_hora: { pacer: 4, manual: 1 } }));
  assert.match(h, /18 \/ 30/);
  assert.match(h, /Llamadas en curso \/ tope/);
  assert.match(h, /<div class="stat-num">0<\/div><div class="stat-label">Ignoradas por antigüedad \(más de 120 min\)/);
  assert.match(h, /4 · 1<\/div><div class="stat-label">Rechazadas por el tope \(última hora\): automático · manual/);
  const con = htmlObservabilidad(estado({ en_curso: 2, tope: 30, umbral_min: 120, huerfanas: 3, rechazos_hora: { pacer: 0, manual: 0 } }));
  assert.match(con, /class="stat s-warn"[^>]*><div class="stat-num">3<\/div>/);
  // Una API vieja que todavía no manda el tope: solo las llamadas en curso, como antes.
  const vieja = htmlObservabilidad(estado({ en_curso: 2 }));
  assert.match(vieja, /<div class="stat-num">2<\/div><div class="stat-label">Llamadas en curso<\/div>/);
  assert.doesNotMatch(vieja, /Ignoradas/);
});

test('R90.6: el rechazo del tope se reconoce por su detalle, no por el texto', () => {
  assert.equal(esSinCanales({ message: SIN_CANALES, estado: 409, detalle: { motivo: 'sin_canales' } }), true);
  assert.equal(esSinCanales({ message: 'ese caso no está asignado a vos', estado: 409 }), false);
  assert.equal(esSinCanales(null), false);
  assert.equal(esSinCanales(new Error('x')), false);
});

test('R90.6: el disparo que no salió por el tope no culpa al audio y ofrece reintentar', () => {
  const t = textoDisparo({ ok: false, motivo: SIN_CANALES, reintentar: true, sin_canales: true });
  assert.equal(t, `La llamada no salió: ${SIN_CANALES}`);
  assert.doesNotMatch(t, /audio/i);
  assert.doesNotMatch(t, /error/i);
  assert.match(textoDisparo({ ok: false, motivo: 'el audio del puesto no está conectado', reintentar: true }), /Revisá el audio/);
});

// ─────────────────────────── C91 ───────────────────────────

const leerJson = (/** @type {string} */ r) => JSON.parse(readFileSync(new URL(r, import.meta.url), 'utf8'));
/** La definición «enunciados» de la batería compartida (la misma que usa el motor de Python). */
const defEnunciados = () => structuredClone(leerJson('../compartidos/definiciones_c34_c53.json').enunciados);
const ENUNCIADOS = ['E1', 'E2', 'E3', 'E4'];

test('C91: los tipos del editor son los del esquema, con enunciado', () => {
  const esquema = leerJson('../../schemas/cuestionario.schema.json');
  assert.deepEqual([...TIPOS_PREGUNTA].sort(), [...esquema.$defs.pregunta.properties.tipo.enum].sort());
  assert.ok(TIPOS_PREGUNTA.includes('enunciado'));
});

test('C91: un enunciado solo muestra identificador, tipo, texto y ayuda (ni obligatoria, ni error, ni simulador)', () => {
  // Y la casilla de oculta (C98): un enunciado también se puede ocultar.
  assert.deepEqual(camposDe('pregunta', { tipo: 'enunciado' }).map((c) => c.k), ['id', 'tipo', 'texto', 'ayuda', 'oculta']);
  assert.equal(camposDe('pregunta', { tipo: 'enunciado' })[0].etiqueta, 'Identificador');
  // Lo mismo que acepta el servidor (CAMPOS_ENUNCIADO de cuestionario.py), con la condición y oculta (C98).
  assert.deepEqual([...CAMPOS_ENUNCIADO].sort(), ['ayuda', 'id', 'mostrar_si', 'oculta', 'texto', 'tipo']);
});

test('C91: el puesto lo muestra sin identificador ni controles, y no lee nada de él', () => {
  const d = defEnunciados();
  const m = new Motor(d, { nombre: 'Pepe' }, 1, { nombre: 'Pepe' });
  const e1 = m.preguntas('N_S2', {})[0];
  assert.ok(esEnunciado(e1));
  const html = htmlPregunta(m, e1, {});
  assert.match(html, /class="pregunta enunciado"/);
  assert.match(html, /Ahora, Pepe, le leo unas preguntas\./);
  assert.match(html, /class="ayuda"/);
  assert.doesNotMatch(html, /q-id|<input|<select|<textarea|q-error/);
  const dom = { valor: () => 'x', marcado: () => 'x', marcados: () => ['x'] };
  assert.deepEqual(leerPregunta(m, e1, {}, dom), {});
});

test('C91: el motor no le exige respuesta, lo deja en su lugar y no sostiene una lista vacía', () => {
  const m = new Motor(defEnunciados(), {}, 1);
  assert.equal(m.validarPregunta(m.preguntas('N_S2', {})[0], {}), null);
  assert.deepEqual(m.validarPantalla('N_S3', { F: '1' }), {});
  for (let s = 0; s < 20; s++) assert.equal(new Motor(defEnunciados(), {}, s).preguntas('N_S2', {})[0].id, 'E1');
  for (let k = 0; k < 4; k++) assert.equal(new Motor(defEnunciados(), {}, 1, {}, k).preguntas('N_S5', {})[1].id, 'E4');
  assert.equal(m.pantallaVisible('N_S4', { M: ['1'] }), true);
  assert.equal(m.pantallaVisible('N_S4', { M: [] }), false);
  assert.equal(m.pantallaVisible('N_S3', { F: '1' }), true);
  assert.equal(m.pantallaVisible('N_S3', { F: '2' }), false);
});

test('C91 no es referenciable: ni en el armador, ni en las cuotas, ni en {VAR}, ni para precargar u originar', () => {
  const d = defEnunciados();
  const vars = (/** @type {any[]} */ ops) => new Set(ops.map((o) => o.ref?.var).filter(Boolean));
  const todos = vars(operandos(d, []));
  assert.ok(['F', 'M', 'A', 'C', 'G'].every((v) => todos.has(v)));
  assert.ok(ENUNCIADOS.every((v) => !todos.has(v)));
  const deCuota = vars(operandos(d, [], { cuota: true }));
  assert.ok(deCuota.has('F') && ENUNCIADOS.every((v) => !deCuota.has(v)));
  const nombres = variablesDelCuestionario(d).map((v) => v.variable);
  assert.ok(nombres.includes('A') && ENUNCIADOS.every((v) => !nombres.includes(v)));
  const previas = anterioresReferenciables(d, 'G').map((x) => x.q.id);
  assert.deepEqual(previas, ['F', 'M', 'A', 'B', 'C']);
  assert.deepEqual(anterioresReferenciables(d, 'NO_EXISTE'), []);
  // Aun si se pidiera el tipo, un enunciado no es origen.
  assert.ok(!origenesPosibles(d, 'G', { tipos: ['simple', 'multiple', 'enunciado'] }).some((q) => esEnunciado(q)));
  assert.equal(referenciable({ id: 'E', tipo: 'enunciado' }), false);
  assert.equal(referenciable({ id: 'P', tipo: 'simple', oculta: true }), false);
  assert.equal(referenciable({ id: 'P', tipo: 'simple' }), true);
});

// ─────────────────────────── C98 ───────────────────────────

import { AYUDA_OCULTA, ocultasNuevas, ocultasReferenciadas, quienCita, textoOcultas } from '../../web/js/editor_modelo.js';
import { limpiarCascadas } from '../../web/js/preguntas.js';
import { simular } from '../../web/js/simulador.js';

const OCULTA = leerJson('../compartidos/oculta.json');
/** @param {string} nombre */
const defRef = (nombre) => structuredClone(OCULTA.referencias.find((/** @type {any} */ r) => r.nombre === nombre).definicion);

test('R98.1: la casilla Oculta está en toda pregunta, apagada por omisión, con su ayuda', () => {
  for (const tipo of ['simple', 'texto', 'formula', 'grilla', 'enunciado']) {
    const c = camposDe('pregunta', { tipo }).find((x) => x.k === 'oculta');
    assert.ok(c && c.tipo === 'check' && c.porDefecto === false, tipo);
    assert.equal(c.ayuda, AYUDA_OCULTA);
  }
  const esquema = leerJson('../../schemas/cuestionario.schema.json');
  assert.deepEqual(esquema.$defs.pregunta.properties.oculta.type, 'boolean');
});

test('criterio 39: el editor nombra quién usa la oculta, la cuota incluida (R98.4 y R98.5)', () => {
  const d = defRef('condición de una pregunta');
  const usos = ocultasReferenciadas(d, [{ nombre: 'Jóvenes', activa: true, variables: ['P5'] },
    { nombre: 'Apagada', activa: false, variables: ['P5'] }, { nombre: 'Otra', activa: true, variables: ['P50'] }]);
  assert.deepEqual(usos.map((u) => [u.pregunta, u.fuente, u.lugar, u.campo, u.desde]), [
    ['P5', 'condicion', 'Pregunta P12', 'Mostrar solo si', 'P12'],
    ['P5', 'cuota', 'Cuota «Jóvenes»', 'Condición', null]]);
  assert.equal(textoOcultas(usos),
    'P5 está oculta y la usan: Pregunta P12 (Mostrar solo si); Cuota «Jóvenes» (Condición). Quitá esas referencias o volvé a mostrarla');
  // Una variable de cuota con vuelta o campo nombra la misma pregunta.
  assert.equal(ocultasReferenciadas(defRef('nadie la usa'), [{ nombre: 'q', variables: ['P5[2].otro'] }])[0].pregunta, 'P5');
});

test('criterio 39: «Pregunta P50» no es P5 (ni al ocultar ni al borrar)', () => {
  assert.deepEqual(ocultasReferenciadas(defRef('P50 no es P5')), []);
  // R35.5: antes un startsWith confundía las citas que salen de P50 con las de P5 al borrar P5.
  const d = defRef('nadie la usa');
  d.bloques[0].pantallas[0].preguntas[1].mostrar_si = { op: '==', args: [{ var: 'P5' }, '1'] };
  assert.deepEqual(quienCita(d, { variable: 'P5' }), [{ lugar: 'Pregunta P50', campo: 'Mostrar solo si' }]);
  d.bloques[0].pantallas[0].preguntas[0].opciones[0].mostrar_si = { op: '==', args: [{ var: 'P5' }, '2'] };
  assert.equal(quienCita(d, { variable: 'P5' }).length, 1, 'lo de adentro de la propia P5 no cuenta');
});

test('C98: solo frena lo que el cambio agrega (enVivo): ocultar algo usado y usar algo oculto', () => {
  const usada = defRef('condición de una pregunta');
  const visible = structuredClone(usada);
  delete visible.bloques[0].pantallas[0].preguntas[0].oculta;
  assert.equal(ocultasNuevas(visible, usada).length, 1, 'ocultar una pregunta usada');
  assert.equal(ocultasNuevas(defRef('nadie la usa'), usada).length, 1, 'usar una oculta');
  assert.equal(ocultasNuevas(usada, usada).length, 0, 'lo que ya estaba no frena otra edición');
  assert.equal(ocultasNuevas(usada, visible).length, 0, 'mostrarla de nuevo arregla');
  const cuotas = [{ nombre: 'Jóvenes', activa: true, variables: ['P5'] }];
  assert.equal(ocultasNuevas(visible, defRef('nadie la usa'), cuotas)[0].fuente, 'cuota');
});

test('C98: una oculta no se ofrece como origen, ni para precargar, ni como operando', () => {
  const d = defRef('nadie la usa');
  assert.ok(!origenesPosibles(d, 'P12', { tipos: ['simple'] }).some((q) => q.id === 'P5'));
  assert.ok(origenesPosibles(d, 'P12', { tipos: ['simple'] }).some((q) => q.id === 'P50'));
  assert.ok(!anterioresReferenciables(d, 'P12').some((x) => x.q.id === 'P5'));
  assert.ok(!variablesDelCuestionario(d).some((v) => v.variable === 'P5'));
});

test('R98.6: limpiarCascadas no toca lo contestado de una cascada oculta', () => {
  const d = defRef('cascada_de');
  const p6 = d.bloques[0].pantallas[0].preguntas[2];
  const m = new Motor(d, {}, 1);
  const r = { P5: '2', P6: '1' };
  assert.deepEqual(limpiarCascadas(m, [p6], { ...r }), ['P6'], 'visible, el padre cambió: se limpia');
  p6.oculta = true;
  const r2 = { ...r };
  assert.deepEqual(limpiarCascadas(m, [p6], r2), []);
  assert.equal(r2.P6, '1');
});

test('R98.8: en el simulador una oculta no suma a la duración ni corta la racha de abiertas', () => {
  /** @param {boolean} oculta */
  const con = (oculta) => {
    const qs = [1, 2, 3, 4, 5].map((i) => ({ id: `A${i}`, tipo: 'texto', texto: `Abierta número ${i}` }));
    const extra = oculta ? [{ id: 'H', tipo: 'texto', texto: 'Una pregunta larga que nadie lee en voz alta', oculta: true }] : [];
    return { formato: 1, id: 'd', nombre: 'd', bloques: [{ id: 'B', pantallas: [{ id: 'S', preguntas: [...qs.slice(0, 2), ...extra, ...qs.slice(2)] }] }] };
  };
  const a = simular(con(true), { n: 12, semilla: 4 });
  const b = simular(con(false), { n: 12, semilla: 4 });
  assert.deepEqual(a.fatiga, b.fatiga);
  assert.ok(a.fatiga.abiertas.length);
  assert.deepEqual(a.entrevistas.map((/** @type {any} */ e) => e.duracion), b.entrevistas.map((/** @type {any} */ e) => e.duracion));
  assert.ok(a.entrevistas.every((/** @type {any} */ e) => !('H' in e.respuestas)));
});

// ─────────────────────────── C92 ───────────────────────────

test('R92.1: sin la casilla, la ruta y el nombre son los de siempre', () => {
  assert.deepEqual(rutaExportar(7, 'EST1', { formato: 'sav' }), { ruta: '/api/estudios/7/exportar?formato=sav', nombre: 'EST1.sav' });
  assert.deepEqual(rutaExportar(7, 'EST1', { formato: 'csv', todas: true }),
    { ruta: '/api/estudios/7/exportar?formato=csv&todas=1', nombre: 'EST1.csv' });
});

test('R92.1: la casilla de mayúsculas va en cada exportación como &mayusculas=1', () => {
  assert.deepEqual(rutaExportar(7, 'EST1', { formato: 'xlsx', todas: true, mayusculas: true }),
    { ruta: '/api/estudios/7/exportar?formato=xlsx&todas=1&mayusculas=1', nombre: 'EST1.xlsx' });
  assert.equal(rutaExportar(7, 'EST1', { formato: 'csv', mayusculas: false }).ruta, '/api/estudios/7/exportar?formato=csv');
  // C96 comparte la función: con intervenciones baja un .zip.
  assert.deepEqual(rutaExportar(7, 'EST1', { formato: 'csv', mayusculas: true, intervenciones: true }),
    { ruta: '/api/estudios/7/exportar?formato=csv&mayusculas=1&intervenciones=1', nombre: 'EST1.zip' });
});

test('R92.2 a R92.4: el diálogo dice que la Ñ se conserva y que el dato no cambia', () => {
  assert.match(TEXTO_MAYUSCULAS, /Ñ se conserva/);
  assert.match(NOTA_MAYUSCULAS, /el dato guardado no se toca/);
  assert.match(NOTA_MAYUSCULAS, /JOSE MUÑOZ/);
  const admin = readFileSync(new URL('../../web/js/admin.js', import.meta.url), 'utf8');
  assert.match(admin, /id="x-mayusculas"/);
  assert.match(admin, /mayusculas: \$\('#x-mayusculas'\)\.checked/);
});

// ─────────────────────────── C93 ───────────────────────────

import { AVISO_SOLO_PREGUNTA, MODOS_SUPLENTES, ayudaModo, cuentasTablero, htmlCondiciones, leerCondicion, marcaGuia, textoCuando, valorCondicion } from '../../web/js/suplentes.js';

test('R93.1: tres modos, y por cuota con solo cuotas por pregunta lo dice (R93.7)', () => {
  assert.deepEqual(MODOS_SUPLENTES.map(([v]) => v), ['uno_a_uno', 'cuota', 'libre']);
  assert.equal(ayudaModo('cuota', { solo_cuotas_por_pregunta: true }), AVISO_SOLO_PREGUNTA);
  assert.match(ayudaModo('cuota', { solo_cuotas_por_pregunta: false }), /mismas celdas/);
  assert.match(ayudaModo('uno_a_uno', {}), /grupo_sustituto/);
});

test('R93.10: la anulación por estudio va y vuelve, con null para «según el diccionario»', () => {
  const c = { tabla: 'encuesta', codigo: 4, etiqueta: 'Rechazada', cuando: 'cierra', diccionario: true, anulacion: null, vale: true };
  assert.equal(valorCondicion(c), '');
  assert.equal(valorCondicion({ ...c, anulacion: false }), 'no');
  assert.deepEqual(leerCondicion('encuesta:4', ''), { tabla: 'encuesta', codigo: 4, levanta: null });
  assert.deepEqual(leerCondicion('telefono:7', 'si'), { tabla: 'telefono', codigo: 7, levanta: true });
  assert.deepEqual(leerCondicion('encuesta:8', 'no'), { tabla: 'encuesta', codigo: 8, levanta: false });
  assert.equal(textoCuando({ cuando: 'al_agotar_intentos' }), 'al agotar los intentos con esta disposición');
  const html = htmlCondiciones([c], true);
  assert.match(html, /data-cond="encuesta:4"/);
  assert.match(html, /Según el diccionario \(sí\)/);
  assert.match(htmlCondiciones([c], false), /disabled/);
});

test('R93.3 y R93.12: la guía de suplentes se marca con lo que queda; el tablero avisa lo no cubierto', () => {
  assert.equal(marcaGuia({ de_suplentes: false }), '');
  assert.match(marcaGuia({ de_suplentes: true, sin_usar: 7 }), /suplentes · 7 sin usar/);
  const c = cuentasTablero({ pedidos: 3, cubiertos: 2, no_cubiertos: 1, reserva: 5, reserva_sin_usar: 3 });
  assert.deepEqual(c.map((x) => x.n), [3, 2, 1, 3]);
  assert.equal(c[2].clase, 's-warn');
  const admin = readFileSync(new URL('../../web/js/admin.js', import.meta.url), 'utf8');
  assert.match(admin, /de_suplentes: !!\$\('#g-de-suplentes'\)\?\.checked/);
});

// ─────────────────────────── El reloj y C99 (R99.1 a R99.6) ───────────────────────────

import { FIN_INACTIVIDAD, MOTIVO_INACTIVIDAD, efectoInactividad, textoInactividad } from '../../web/js/estacion-reglas.js';
import { EVENTOS_INTERACCION, INTERVALO_MS, crearLatido } from '../../web/js/latido.js';

test('test_tipear_cuenta_como_actividad: tipear es interacción y ocho minutos tipeando nunca informan más de 30 s', () => {
  assert.ok(EVENTOS_INTERACCION.includes('keydown'), 'el teclado cuenta: una abierta larga no se vuelve inactividad');
  for (const t of ['pointerdown', 'pointermove', 'touchstart', 'wheel']) assert.ok(EVENTOS_INTERACCION.includes(/** @type {any} */ (t)));
  let reloj = 0;
  /** @type {number[]} */ const informados = [];
  const l = crearLatido({ enviar: (m) => informados.push(m.sin_interaccion_s), ahora: () => reloj });
  // Una tecla cada 7 s durante 8 minutos, sin cambiar de pantalla; el latido sale cada 30 s.
  for (let ms = 0; ms <= 8 * 60_000; ms += 1000) {
    reloj = ms;
    if (ms % 7000 === 0) l.interaccion();
    if (ms % INTERVALO_MS === 0) l.latir();
  }
  assert.equal(informados.length, 17);
  assert.ok(Math.max(...informados) <= 30, `informó ${Math.max(...informados)} s`);
  // Quieto los mismos 8 minutos, el latido sí lo dice: la base cruza la tolerancia con eso.
  const quieto = crearLatido({ enviar: (m) => informados.push(m.sin_interaccion_s), ahora: () => reloj });
  reloj += 8 * 60_000;
  quieto.latir();
  assert.equal(informados.at(-1), 480);
});

test('test_c99_avisa_y_pausa: la advertencia dice cuánto pasó, que el caso sigue siendo suyo y cómo seguir', () => {
  assert.equal(MOTIVO_INACTIVIDAD, 'inactividad');
  assert.equal(FIN_INACTIVIDAD, 'fin_inactividad');
  const t = textoInactividad({ tolerancia_min: 5 });
  assert.match(t, /^Pasaron 5 minutos sin actividad/);
  assert.match(t, /quedó en pausa/);
  assert.match(t, /El caso sigue siendo tuyo/);
  assert.match(t, /tocá cualquier cosa/);
  assert.match(textoInactividad({ tolerancia_min: 1 }), /^Pasaron 1 minuto sin/);
  assert.match(textoInactividad(null), /^Pasaron un rato sin/);
});

test('test_c99_solo_la_automatica_se_deshace: el puesto saca el aviso con la vuelta o con cualquier otro estado', () => {
  assert.equal(efectoInactividad({ estado: 'pausa', motivo: 'inactividad', estado_previo: 'preview' }), 'pausa_automatica');
  assert.equal(efectoInactividad({ estado: 'preview', motivo: 'fin_inactividad' }), 'fin');
  assert.equal(efectoInactividad({ estado: 'pausa' }), 'fin', 'una pausa pedida reemplaza a la automática');
  assert.equal(efectoInactividad({ estado: 'pausa', motivo: 'no_atendio' }), 'fin');
  assert.equal(efectoInactividad(null), 'nada');
});

test('R99.3: la advertencia no es modal: está en el flujo de la página, con role=status, fuera de la ficha', () => {
  const html = readFileSync(new URL('../../web/estacion.html', import.meta.url), 'utf8');
  const m = html.match(/<div id="aviso-inactividad"[^>]*>/);
  assert.ok(m, 'el aviso está en la página');
  assert.match(m[0], /role="status"/);
  assert.doesNotMatch(m[0], /modal|dialog/);
  assert.ok(html.indexOf('id="aviso-inactividad"') < html.indexOf('<main id="main">'), 'arriba del puesto, no encima del caso');
  const css = readFileSync(new URL('../../web/css/equipos.css', import.meta.url), 'utf8');
  assert.doesNotMatch(css.match(/\.aviso-inactividad \{[^}]*\}/)?.[0] || 'falta', /position:\s*(fixed|absolute)|falta/);
});

// ─────────────────────────── C96 ───────────────────────────

test('R96.1: con la casilla de intervenciones la ruta lleva &intervenciones=1 y baja un .zip, en cualquier formato', () => {
  for (const formato of ['csv', 'xlsx', 'sav']) {
    assert.deepEqual(rutaExportar(3, 'EST9', { formato, intervenciones: true }),
      { ruta: `/api/estudios/3/exportar?formato=${formato}&intervenciones=1`, nombre: 'EST9.zip' });
    assert.deepEqual(rutaExportar(3, 'EST9', { formato, intervenciones: false }),
      { ruta: `/api/estudios/3/exportar?formato=${formato}`, nombre: `EST9.${formato}` });
  }
  assert.equal(rutaExportar(3, 'EST9', { formato: 'csv', todas: true, intervenciones: true }).ruta,
    '/api/estudios/3/exportar?formato=csv&todas=1&intervenciones=1');
});

test('R96.2 y R96.4: el diálogo dice qué trae el archivo adicional y que la misma pregunta le cuenta a los dos', () => {
  assert.match(TEXTO_INTERVENCIONES, /una fila por caso y encuestador/);
  assert.match(TEXTO_INTERVENCIONES, /duración neta/);
  assert.match(NOTA_INTERVENCIONES, /\.zip/);
  assert.match(NOTA_INTERVENCIONES, /le cuenta a los dos/);
});

// ─────────────────────────── C99 lo que ve la supervisión (R99.7 a R99.10) ───────────────────────────

import * as inactividadSup from '../../web/js/inactividad-reglas.js';
import * as reglasPuesto from '../../web/js/estacion-reglas.js';

test('C99 R99.7: la card corre lo inactivo de hoy solo si el tramo está abierto', () => {
  const { inactividadDePuesto } = inactividadSup;
  assert.deepEqual(inactividadDePuesto({ inactivo_hoy_s: 300, tramos_hoy: 2, inactivo_hace_s: null }, 10), { hoy_s: 300, tramos: 2, hace_s: null });
  assert.deepEqual(inactividadDePuesto({ inactivo_hoy_s: 900, tramos_hoy: 2, inactivo_hace_s: 600 }, 10.7), { hoy_s: 910, tramos: 2, hace_s: 610 });
  assert.deepEqual(inactividadDePuesto({}, 5), { hoy_s: 0, tramos: 0, hace_s: null }, 'un puesto sin estudio no inventa nada');
});

test('C99 R99.7 y R99.8: los textos de la card', () => {
  const { textoInactivoHoy, textoInactivoAhora, tiempoInactivo } = inactividadSup;
  assert.equal(textoInactivoHoy(0, 0), 'inactivo hoy 00:00');
  assert.equal(textoInactivoHoy(750, 1), 'inactivo hoy 12:30 · 1 tramo');
  assert.equal(textoInactivoHoy(3900, 3), 'inactivo hoy 1h 05m · 3 tramos');
  assert.equal(textoInactivoAhora(372, '14:03'), 'Inactivo hace 06:12 (desde 14:03)');
  assert.equal(textoInactivoAhora(5), 'Inactivo hace 00:05');
  assert.equal(tiempoInactivo(-3), '00:00');
  // No pisa los nombres del puesto (estacion-reglas.js).
  assert.equal(Object.keys(inactividadSup).filter((k) => k in reglasPuesto).length, 0);
});

test('C99 R99.8: el filtro «inactivo ahora» deja solo a los que tienen el tramo abierto', () => {
  const { OPCIONES_INACTIVIDAD, inactivoAhora, resumenInactivos } = inactividadSup;
  const puestos = [{ n: 'a', inactivo_hace_s: 0 }, { n: 'b', inactivo_hace_s: null }, { n: 'c', inactivo_hace_s: 400 }, { n: 'd' }];
  assert.deepEqual(OPCIONES_INACTIVIDAD.map(([v]) => v), ['ahora', 'no']);
  assert.deepEqual(puestos.filter((p) => inactivoAhora(p) === 'ahora').map((p) => p.n), ['a', 'c']);
  assert.equal(resumenInactivos(puestos), '2 inactivos ahora');
  assert.equal(resumenInactivos(puestos.slice(0, 2)), '1 inactivo ahora');
  assert.equal(resumenInactivos([{ inactivo_hace_s: null }]), '');
});

test('C99 R99.10: la ruta, el rango y la vista previa del informe', () => {
  const { errorRango, filasInforme, hms, rutaInforme } = inactividadSup;
  assert.equal(rutaInforme({ desde: '2026-12-01', hasta: '2026-12-07', estudios: [] }), '/api/supervision/inactividad?desde=2026-12-01&hasta=2026-12-07');
  assert.equal(rutaInforme({ desde: '2026-12-01', hasta: '2026-12-07', estudios: [3, 1], formato: 'xlsx' }),
    '/api/supervision/inactividad?desde=2026-12-01&hasta=2026-12-07&estudios=3%2C1&formato=xlsx');
  assert.equal(rutaInforme({ desde: '2026-12-01', hasta: '2026-12-01', formato: 'json' }), '/api/supervision/inactividad?desde=2026-12-01&hasta=2026-12-01');
  assert.equal(errorRango('2026-12-01', '2026-12-01'), '');
  assert.equal(errorRango('2026-09-01', '2026-12-01'), '', '92 días, los dos incluidos');
  assert.match(errorRango('2026-08-31', '2026-12-01'), /92 días/);
  assert.match(errorRango('2026-12-02', '2026-12-01'), /antes de empezar/);
  assert.match(errorRango('', '2026-12-01'), /dos fechas/);
  assert.equal(hms(0), '0:00:00');
  assert.equal(hms(3725), '1:02:05');
  assert.equal(hms(null), '—');
  const filas = filasInforme({
    filas: [{ dia: '2026-12-01', encuestador: 'Ana', estudios: 'A, B', logueado_s: 7200, asignado_s: 3000, inactivo_s: 720, tramos: 2 }],
    totales: { logueado_s: 7200, asignado_s: 3000, inactivo_s: 720, tramos: 2 },
  });
  assert.deepEqual(filas, [['2026-12-01', 'Ana', 'A, B', '2:00:00', '0:50:00', '0:12:00', '2'], ['', 'Total', '', '2:00:00', '0:50:00', '0:12:00', '2']]);
  assert.deepEqual(filasInforme({ filas: [], totales: {} }), [], 'sin filas no hay total');
});
