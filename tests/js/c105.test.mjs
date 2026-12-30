// C105: teléfonos principal y secundarios (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md).
// Las reglas puras del puesto, la sala y la administración; lo que es regla de la base está en tests/test_c105.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cadenaEnPuesto, esperaFinDeLlamada, filasTelefonos, ordenarTelefonos, puedeAgregarTelefono, rotuloTelefono, sigueLaCadena,
  textoSigueCadena } from '../../web/js/telefonos-reglas.js';
import { textoDisparo } from '../../web/js/acciones.js';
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
