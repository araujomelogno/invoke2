// C106: un cuestionario en varios estudios (specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md).
// Las reglas puras del editor, la pantalla del estudio y el puesto; lo que es regla de la base está en tests/test_c106.py.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { nombreCuestionario, quitarPideReemplazo, textoAvisoCambio, textoAvisoPublicar, textoCuotaSinVariable, textoUsadoEn,
  unirFinales, versionAPedir } from '../../web/js/cuestionarios-reglas.js';
import { opcionesFin } from '../../web/js/disposiciones-fin.js';

const BCO = { id: 1, codigo: 'BCO-2026', nombre: 'Banco', estado: 'activo', en_campo: true };
const SOC = { id: 2, codigo: 'SOC-2026', nombre: 'Sociedad', estado: 'activo', en_campo: true };
const USA_LA_APP = { cuota_id: 7, nombre: 'Usa la app', variable: 'P_APP', motivo: /** @type {const} */ ('no_esta') };

test('R106.1: el editor muestra «Usado en: BCO-2026, SOC-2026»', () => {
  assert.equal(textoUsadoEn([BCO, SOC]), 'Usado en: BCO-2026, SOC-2026');
  assert.equal(textoUsadoEn([BCO]), 'Usado en: BCO-2026');
  assert.equal(textoUsadoEn([]), 'Sin estudios: no lo usa ningún estudio todavía');
});

test('R106.1: el nombre y la versión de un cuestionario', () => {
  assert.equal(nombreCuestionario({ base_id: 3, nombre: 'Satisfacción 2026', version: 3, publicada: true }), '«Satisfacción 2026» v3');
  assert.equal(nombreCuestionario({ base_id: 3, nombre: 'Nuevo', version: 1, publicada: false }), '«Nuevo» v1 (borrador)');
  assert.equal(nombreCuestionario({ base_id: 3, nombre: 'Vacío', version: null }), '«Vacío» (sin versiones)');
  assert.equal(nombreCuestionario(null), 'sin cuestionario');
});

test('R106.2: el aviso lista la cuota «Usa la app» si su variable P_APP no existe en el cuestionario nuevo', () => {
  const aviso = {
    antes: { base_id: 1, nombre: 'BCO-2026', version: 2, publicada: true },
    despues: { base_id: 9, nombre: 'Nuevo 2026', version: 1, publicada: true },
    entrevistas_con_anterior: 50, mezcla: true, cuotas_sin_variable: [USA_LA_APP], huella: 'x',
  };
  const l = textoAvisoCambio(aviso, 'BCO-2026');
  assert.equal(l[0], 'BCO-2026 pasa de «BCO-2026» v2 a «Nuevo 2026» v1.');
  assert.equal(l[1], 'Tiene 50 entrevistas con el cuestionario anterior: conservan sus respuestas y su versión, y las parciales se retoman con el anterior.');
  assert.ok(l.includes('La base del estudio va a mezclar dos estructuras: la exportación trae las variables de los dos cuestionarios.'));
  assert.ok(l.includes('Las entrevistas nuevas usan el cuestionario nuevo desde que confirmes.'));
  assert.equal(l.at(-1), 'Cuotas de entrevista que quedan sin su variable: «Usa la app» (P_APP no existe en el cuestionario). No se bloquea: revisalas.');
  // Una sola entrevista, en singular; sin entrevistas ni cuotas, solo el cambio.
  assert.ok(textoAvisoCambio({ ...aviso, entrevistas_con_anterior: 1 }).some((x) => x.startsWith('Tiene 1 entrevista con')));
  assert.deepEqual(textoAvisoCambio({ ...aviso, entrevistas_con_anterior: 0, mezcla: false, cuotas_sin_variable: [] }, 'SOC-2026'),
    ['SOC-2026 pasa de «BCO-2026» v2 a «Nuevo 2026» v1.', 'Las entrevistas nuevas usan el cuestionario nuevo desde que confirmes.']);
  // Quitar el cuestionario (un estudio en borrador o cerrado).
  assert.equal(textoAvisoCambio({ ...aviso, despues: null, entrevistas_con_anterior: 0, mezcla: false })[0],
    'El estudio se queda sin cuestionario (antes: «BCO-2026» v2).');
});

test('R106.2: una cuota que queda sin su variable, por qué', () => {
  assert.equal(textoCuotaSinVariable(USA_LA_APP), '«Usa la app» (P_APP no existe en el cuestionario)');
  assert.equal(textoCuotaSinVariable({ ...USA_LA_APP, motivo: 'enunciado' }), '«Usa la app» (P_APP es un enunciado (no tiene valor))');
  assert.equal(textoCuotaSinVariable({ ...USA_LA_APP, motivo: 'oculta' }), '«Usa la app» (P_APP está oculta (la cuota no se llenaría nunca))');
});

test('R106.2: quitar un estudio en campo pide elegir el cuestionario que pasa a usar', () => {
  assert.equal(quitarPideReemplazo(BCO), true);
  assert.equal(quitarPideReemplazo({ ...BCO, estado: 'pausado' }), true);
  assert.equal(quitarPideReemplazo({ ...BCO, estado: 'borrador' }), false);
  assert.equal(quitarPideReemplazo({ ...BCO, estado: 'cerrado' }), false);
});

test('R106.2: una parcial empezada con el cuestionario anterior se retoma con ese: el puesto pide esa versión', () => {
  // La sesión trae la vigente (la 12, del nuevo); el caso dice la de su entrevista (la 5, del anterior).
  assert.equal(versionAPedir({ id: 12 }, { id: 5 }), 5);
  assert.equal(versionAPedir({ id: 12 }, { id: 12 }), null);
  // Un servidor viejo (sin la versión en la ficha) deja la de la sesión, como antes.
  assert.equal(versionAPedir({ id: 12 }, undefined), null);
  assert.equal(versionAPedir(null, { id: 5 }), 5);
});

test('R106.3: un cuestionario usado por dos estudios en campo: publicar pide confirmar con los dos nombres', () => {
  const t = textoAvisoPublicar({
    nombre: 'BCO-2026', version: 2, huella: 'h',
    estudios: [{ ...BCO, cuotas_sin_variable: [] }, { ...SOC, cuotas_sin_variable: [USA_LA_APP] }],
  });
  assert.equal(t.titulo, 'Publicar la versión 2 de «BCO-2026» rige desde ya en los 2 estudios que lo usan');
  assert.deepEqual(t.estudios, ['BCO-2026 · Banco (en campo)', 'SOC-2026 · Sociedad (en campo)']);
  // Si una pregunta usada por una cuota de otro estudio se borró o renombró, el aviso lo dice antes de confirmar.
  assert.equal(t.lineas[0], 'SOC-2026: cuotas de entrevista sin su variable: «Usa la app» (P_APP no existe en el cuestionario).');
  assert.ok(t.lineas.includes('Las entrevistas nuevas usan la versión nueva; las empezadas siguen con la suya.'));
  assert.ok(t.lineas.at(-1).startsWith('Una versión publicada no se modifica'));
  // Uno solo, no en campo, y ninguno.
  const uno = textoAvisoPublicar({ nombre: 'X', version: 1, huella: 'h', estudios: [{ ...BCO, estado: 'borrador', en_campo: false, cuotas_sin_variable: [] }] });
  assert.equal(uno.titulo, 'Publicar la versión 1 de «X» rige desde ya en el estudio que lo usa');
  assert.deepEqual(uno.estudios, ['BCO-2026 · Banco (borrador)']);
  assert.ok(!uno.lineas.some((l) => l.startsWith('Las entrevistas nuevas')));
  assert.equal(textoAvisoPublicar({ nombre: 'X', version: 1, huella: 'h', estudios: [] }).titulo,
    'Publicar la versión 1 de «X»: no lo usa ningún estudio todavía');
});

test('DI-267: las disposiciones de fin de dos estudios con diccionarios distintos: la unión, marcando dónde falta', () => {
  const v1 = [{ codigo: 3, etiqueta: 'Completa' }, { codigo: 20, etiqueta: 'Filtrada' }];
  const v2 = [{ codigo: 3, etiqueta: 'Completa' }, { codigo: 21, etiqueta: 'Cuota llena' }];
  const u = unirFinales([{ codigo: 'BCO-2026', disposiciones: v1 }, { codigo: 'SOC-2026', disposiciones: v2 }]);
  assert.deepEqual(u.map((d) => [d.codigo, d.etiqueta]), [
    [3, 'Completa'], [20, 'Filtrada (fuera de lista en SOC-2026)'], [21, 'Cuota llena (fuera de lista en BCO-2026)']]);
  // Se ofrece igual (avisa, no bloquea): la opción está en el desplegable del editor.
  assert.match(opcionesFin(u, 20), /<option value="20" selected>20 · Filtrada \(fuera de lista en SOC-2026\)<\/option>/);
  // Con un solo estudio, la lista tal cual.
  assert.deepEqual(unirFinales([{ codigo: 'BCO-2026', disposiciones: v1 }]), v1);
  assert.deepEqual(unirFinales([]), []);
});
