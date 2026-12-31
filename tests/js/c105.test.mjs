// C105: teléfonos principal y secundarios (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md).
// Las reglas puras del puesto, la sala y la administración; lo que es regla de la base está en tests/test_c105.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { TEXTOS_OTRO, cadenaEnPuesto, esperaFinDeLlamada, filasTelefonos, ordenarTelefonos, puedeAgregarTelefono, puedeLlamarOtro,
  rotuloTelefono, seguirEnPantalla, sigueLaCadena, textoSigueCadena, volverAEntrevista } from '../../web/js/telefonos-reglas.js';
import { despuesDeCerrar, estadoAlSoltarse, fila, momento, textoDisparo } from '../../web/js/acciones.js';
import { readFileSync } from 'node:fs';
import { columnaPrincipal, elegirPrincipal, mapeoInicial, textosPrincipal } from '../../web/js/guia-mapeo.js';
import { ESCALONES, ayudaSecundarios } from '../../web/js/escalera.js';
import { puedeLlamar } from '../../web/js/estacion-reglas.js';

const TELEFONOS = [
  { id: 1, numero: '099 333 444', orden: 1, principal: true, agregado_por: null, agregado_por_nombre: null, bloqueado: false },
  { id: 2, numero: '099 111 222', orden: 2, principal: false, agregado_por: null, agregado_por_nombre: null, bloqueado: false },
  { id: 3, numero: '099 123 456', orden: 3, principal: false, agregado_por: 'uid-ana', agregado_por_nombre: 'Ana', bloqueado: false },
];

test('R105.1: la ficha rotula Principal y Secundario y quién lo agregó', () => {
  assert.deepEqual(TELEFONOS.map(rotuloTelefono), ['Principal', 'Secundario', 'Secundario · agregado por Ana']);
  // Un principal que no vino en la guía (el de un caso derivado) también dice quién lo agregó.
  assert.equal(rotuloTelefono({ principal: true, agregado_por: 'uid-ana', agregado_por_nombre: 'Ana' }), 'Principal · agregado por Ana');
  assert.equal(rotuloTelefono({ principal: false, agregado_por: 'uid-x', agregado_por_nombre: null }), 'Secundario · agregado por uid-x');
  // El principal primero, después los secundarios por orden (un número que se suma en la pantalla va al final).
  assert.deepEqual(ordenarTelefonos([TELEFONOS[2], TELEFONOS[1], TELEFONOS[0]]).map((t) => t.id), [1, 2, 3]);
});

test('R105.1: en manual y preview sin disparo hay un Llamar por número, rotulado', () => {
  for (const modo of ['manual', 'preview']) {
    const conBoton = puedeLlamar(modo, false); // sin disparo automático
    const filas = filasTelefonos(TELEFONOS, { conBoton });
    assert.deepEqual(filas.map((f) => [f.numero, f.rotulo, f.llamar]), [
      ['099 333 444', 'Principal', true], ['099 111 222', 'Secundario', true], ['099 123 456', 'Secundario · agregado por Ana', true]], modo);
  }
  // Con disparo automático, o en power y predictivo con un caso que entregó el discador, no hay «Llamar», pero sí los rótulos.
  const sinBoton = filasTelefonos(TELEFONOS, { conBoton: puedeLlamar('power', false) });
  assert.deepEqual(sinBoton.map((f) => [f.rotulo, f.llamar]), [['Principal', false], ['Secundario', false], ['Secundario · agregado por Ana', false]]);
  // Un número en la lista de no volver a llamar no tiene «Llamar».
  const negra = filasTelefonos([{ ...TELEFONOS[0], bloqueado: true }], { conBoton: true });
  assert.deepEqual(negra.map((f) => [f.bloqueado, f.llamar]), [[true, false]]);
});

test('R105.1: mapeoInicial marca el principal sugerido; elegirPrincipal deja uno solo', () => {
  const analisis = {
    principal_sugerido: 'telefono',
    columnas: [
      { columna: 'identificador', sugerido: { destino: 'reservada', reservada: 'identificador' }, valores: [], categorias_sugeridas: {} },
      { columna: 'telefono', sugerido: { destino: 'telefono' }, valores: [], categorias_sugeridas: {} },
      { columna: 'telefono2', sugerido: { destino: 'telefono' }, valores: [], categorias_sugeridas: {} },
    ],
  };
  const m = mapeoInicial(analisis);
  assert.deepEqual(m, { identificador: { destino: 'reservada', reservada: 'identificador' },
    telefono: { destino: 'telefono', principal: true }, telefono2: { destino: 'telefono' } });
  assert.equal(columnaPrincipal(m), 'telefono');
  // Eligiendo telefono2 como principal, telefono pasa a secundario.
  const m2 = elegirPrincipal(m, 'telefono2');
  assert.deepEqual(m2, { identificador: { destino: 'reservada', reservada: 'identificador' },
    telefono: { destino: 'telefono' }, telefono2: { destino: 'telefono', principal: true } });
  assert.equal(Object.values(m2).filter((d) => d.principal).length, 1);
  assert.deepEqual(m.telefono, { destino: 'telefono', principal: true }, 'no cambia el mapeo de antes');
  // Una columna que no es de teléfono no puede ser la principal.
  assert.equal(elegirPrincipal(m2, 'identificador'), m2);
  // Sin sugerencia del servidor, ninguna marcada: la carga elige la primera de teléfono.
  assert.equal(columnaPrincipal(mapeoInicial({ columnas: analisis.columnas })), null);
  // Lo que dice la revisión: cuál es la principal y en cuántas líneas hace de principal un secundario.
  assert.deepEqual(textosPrincipal({ columna: 'telefono2', sin_principal: { total: 0 } }),
    ['Teléfono principal: «telefono2»; las demás columnas de teléfono son secundarias.']);
  assert.deepEqual(textosPrincipal({ columna: 'telefono2', sin_principal: { total: 2 } })[1],
    'En 2 líneas «telefono2» está vacío o no se carga: hace de principal el primer secundario que se carga.');
});

test('R105.5: sin caso asignado, el botón no aparece', () => {
  assert.equal(puedeAgregarTelefono({ caso: null }), false);
  assert.equal(puedeAgregarTelefono({}), false);
  assert.equal(puedeAgregarTelefono({ caso: { id: 7, telefonos: TELEFONOS } }), true);
});

test('R105.2: la cadena rige en preview con disparo, power y predictivo, no en manual ni preview', () => {
  assert.deepEqual(ESCALONES.filter((x) => x.cadena).map((x) => x.id), ['preview_auto', 'power', 'predictivo']);
  assert.match(ayudaSecundarios(ESCALONES.find((x) => x.id === 'power')), /Cada llamada cuenta como intento/);
  assert.match(ayudaSecundarios(ESCALONES.find((x) => x.id === 'manual')), /En este modo no aplica/);
});

test('R105.3: en preview con disparo, la cadena del puesto sigue sin soltar el caso', () => {
  // El sistema puso la disposición (6 No contesta): la ficha trae la cadena abierta por el puesto y el puesto pide el disparo.
  assert.equal(cadenaEnPuesto({ eslabon: { raiz: 'L1', n: 1, por: 'puesto' } }), true);
  // Con el pacer (power, predictivo) el que sigue es el discador; sin cadena abierta, el caso se fue.
  assert.equal(cadenaEnPuesto({ eslabon: { raiz: 'L1', n: 1, por: 'pacer' } }), false);
  assert.equal(cadenaEnPuesto({ eslabon: null }), false);
  assert.equal(cadenaEnPuesto(null), false);
  // El encuestador calificó 9 Contestador verificado: finalizar devuelve el caso con el disparo al siguiente número.
  assert.equal(sigueLaCadena({ caso: { id: 7, disparo: { ok: true, llamada_id: 'L2', numero: '099 101 002' } } }), true);
  assert.equal(sigueLaCadena({ caso: { id: 7 } }), false, 'la ficha de un intento cerrado no trae disparo');
  assert.equal(sigueLaCadena({ caso: null }), false);
  assert.equal(textoSigueCadena('No contesta'), 'No contesta: llamando al siguiente número del caso.');
  assert.equal(textoSigueCadena(null), 'llamando al siguiente número del caso.');
});

test('R105.3: con la línea todavía abierta, el disparo al siguiente número espera a que termine', () => {
  const disparo = { ok: false, motivo: 'ya hay una llamada en curso', reintentar: true, llamada_en_curso: true };
  assert.equal(esperaFinDeLlamada(disparo), true);
  assert.equal(esperaFinDeLlamada({ message: 'ya hay una llamada en curso', detalle: { motivo: 'llamada_en_curso' } }), true);
  assert.equal(esperaFinDeLlamada({ detalle: { motivo: 'sin_canales' } }), false);
  assert.equal(esperaFinDeLlamada({ ok: false, motivo: 'el audio del puesto no está conectado', reintentar: true }), false);
  assert.equal(textoDisparo(disparo), 'Cortando la llamada anterior: enseguida sale la llamada al siguiente número.');
  assert.equal(textoDisparo({ ok: false, motivo: 'el audio del puesto no está conectado', reintentar: true }),
    'La llamada no salió: el audio del puesto no está conectado. Revisá el audio y reintentá.');
});

// ─────────────────────────── R105.4 «Llamar a otro número» ───────────────────────────

const L1 = 'llamada-al-principal';
const L2 = 'llamada-al-secundario';
const SECUNDARIO = { id: 2, numero: '099 111 222', principal: false };
// La llamada al principal se cortó en la pantalla 5: conectó, contestó (4), la entrevista estaba en curso.
const CORTADA = { llamada_id: L1, conectada: true, terminada: true, disp_tel: 4, encuesta_iniciada: true, en_curso: true,
  retoma: null, entrevista: L1, otros_numeros: [SECUNDARIO] };

test('R105.4: el botón está en manual, preview, power y predictivo', () => {
  for (const modo of ['manual', 'preview', 'power', 'predictivo']) {
    assert.equal(puedeLlamarOtro({ modo, caso: { id: 7 }, llamada: L1, intento: CORTADA }), true, modo);
  }
  assert.equal(TEXTOS_OTRO.boton, 'Llamar a otro número');
  // Solo cuando la llamada terminó: con la llamada en curso no está.
  assert.equal(puedeLlamarOtro({ modo: 'power', caso: { id: 7 }, llamada: L1, intento: { ...CORTADA, terminada: false } }), false);
  // Conectó y se cortó sin calificar la línea: primero se califica.
  assert.equal(puedeLlamarOtro({ modo: 'manual', caso: { id: 7 }, llamada: L1, intento: { ...CORTADA, disp_tel: null } }), false);
  // Sin caso en pantalla, o con una llamada administrativa, no.
  assert.equal(puedeLlamarOtro({ modo: 'manual', caso: null, llamada: L1, intento: CORTADA }), false);
  assert.equal(puedeLlamarOtro({ modo: 'manual', caso: { id: 7 }, llamada: L1, intento: CORTADA, administrativa: true }), false);
});

test('R105.4: Llamar a otro número no aparece sin otro número discable', () => {
  // El servidor manda la lista vacía si el caso no tiene otro número discable (o ya no le quedan intentos).
  assert.equal(puedeLlamarOtro({ modo: 'power', caso: { id: 7 }, llamada: L1, intento: { ...CORTADA, otros_numeros: [] } }), false);
  assert.equal(puedeLlamarOtro({ modo: 'power', caso: { id: 7 }, llamada: L1, intento: { ...CORTADA, otros_numeros: undefined } }), false);
});

test('R105.4: la entrevista sigue en la pantalla 5', () => {
  // Ejemplo: en power, la llamada al principal se corta en la pantalla 5; «Llamar a otro número», el secundario atiende.
  const S = { modo: 'power', caso: { id: 7 }, llamada: L1, intento: CORTADA, fin: null, pantalla: 'P5', respuestas: { Q1: 1, Q2: 2, Q3: 3, Q4: 4 } };
  assert.equal(momento(S), 'encuesta');
  // Llama al secundario: suena, conecta y el encuestador califica la línea (4).
  Object.assign(S, { llamada: L2, intento: { llamada_id: L2, conectada: false, terminada: false, disp_tel: null } });
  assert.equal(momento(S), 'sonando');
  S.intento = { llamada_id: L2, conectada: true, terminada: false, disp_tel: null, en_curso: true };
  assert.equal(momento(S), 'linea');
  // El servidor deja la entrevista iniciada en la llamada nueva, con la que retoma: sigue en la misma pantalla.
  S.intento = { llamada_id: L2, conectada: true, terminada: false, disp_tel: 4, en_curso: true, encuesta_iniciada: true, retoma: L1 };
  assert.equal(seguirEnPantalla(S.intento), true);
  assert.equal(momento(S), 'encuesta', 'sin «Calificar encuesta»');
  const acciones = fila(momento(S), S.intento);
  assert.deepEqual(acciones.filter((a) => a.visible && a.habilitada).map((a) => a.id), ['agendar', 'interrumpir']);
  assert.equal(acciones.find((a) => a.id === 'calificar_encuesta')?.visible, false);
  assert.equal(S.pantalla, 'P5');
  assert.deepEqual(S.respuestas, { Q1: 1, Q2: 2, Q3: 3, Q4: 4 });
  // Una entrevista que empieza de cero no «sigue en la pantalla».
  assert.equal(seguirEnPantalla({ encuesta_iniciada: true, retoma: null }), false);
});

test('R105.4: si el otro número no contesta, el puesto vuelve a la llamada de la entrevista', () => {
  // La base no soltó el caso: la ficha trae la llamada de la entrevista abierta.
  assert.equal(volverAEntrevista({ entrevista: L1 }, L2), L1);
  assert.equal(volverAEntrevista({ entrevista: null }, L2), null);
  assert.equal(volverAEntrevista(null, L2), null);
  assert.equal(volverAEntrevista({ entrevista: L1 }, L1), null);
  assert.equal(TEXTOS_OTRO.noContesto('No contesta'),
    'No contesta: la entrevista sigue abierta. Podés llamar a otro número o cerrarla con Agendar o Interrumpir.');
});

const estacionJs = readFileSync(new URL('../../web/js/estacion.js', import.meta.url), 'utf8');
/** El cuerpo de una función de web/js/estacion.js, hasta la próxima función de primer nivel. */
const funcion = (/** @type {string} */ nombre) => {
  const i = estacionJs.indexOf(`async function ${nombre}(`);
  assert.ok(i >= 0, nombre);
  const j = estacionJs.indexOf('\n}\n', i);
  return estacionJs.slice(i, j);
};

test('R105.5: un número agregado después del corte queda enseguida en «Llamar a otro número»', () => {
  // Un caso con un solo teléfono (099 477 001): la llamada se cortó y no hay otro número, así que no está el botón.
  const S = { caso: { id: 41 }, llamada: L1, intento: { llamada_id: L1, terminada: true, disp_tel: 4, otros_numeros: [] } };
  assert.equal(puedeLlamarOtro(S), false);
  // «Agregar teléfono» con 099 477 002: el intento que vuelve a pedir el puesto ya lo trae, y el botón aparece.
  S.intento = { ...S.intento, otros_numeros: [{ id: 107, numero: '099 477 002', principal: false }] };
  assert.equal(puedeLlamarOtro(S), true);
  // El puesto vuelve a pedir el intento después de agregar (la lista de «Llamar a otro número» sale de ahí).
  const agregar = funcion('agregarTelefono');
  assert.ok(agregar.indexOf('await refrescarIntento()') > agregar.indexOf('S.caso.telefonos = r.telefonos'), agregar);
});

test('R105.4: si «Llamar a otro número» no da resultado y el caso se va, el puesto vuelve a disponible', () => {
  // En power, la llamada conectada que se cortó dejó al puesto clasificando; la llamada nueva no contesta (6) y la
  // disposición del sistema suelta el caso: vuelve al discador, como después de cerrar cualquier intento.
  assert.equal(estadoAlSoltarse({ estado: 'clasificando', pausaAlTerminar: false }), 'disponible');
  assert.deepEqual(despuesDeCerrar({ estado: 'disponible', modo: 'power' }), { repintar: true, pedir: 'auto' });
  assert.equal(estadoAlSoltarse({ estado: 'preview', pausaAlTerminar: null }), 'disponible');
  // Con «Pausa al terminar», a la pausa; en pausa o ya disponible, nada.
  assert.equal(estadoAlSoltarse({ estado: 'clasificando', pausaAlTerminar: { id: 1, nombre: 'Almuerzo' } }), 'pausa');
  assert.equal(estadoAlSoltarse({ estado: 'pausa' }), null);
  assert.equal(estadoAlSoltarse({ estado: 'disponible' }), null);
  const esperar = funcion('esperarDisposicionAutomatica');
  assert.ok(/estadoAlSoltarse\(/.test(esperar) && esperar.includes('volverADisponible()'), esperar);
  assert.ok(esperar.indexOf('volverADisponible()') < esperar.indexOf('siguienteOEsperar()'));
});
