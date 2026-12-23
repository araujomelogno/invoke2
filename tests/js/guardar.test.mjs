// @ts-check
/**
 * C97: Guardar activo solo con cambios pendientes (criterios 35, 36 y 37; R97.1 a R97.6).
 *
 * La lógica es JS (web/js/guardar.js, sin DOM), así que las pruebas que la spec nombra
 * `test_c97_compara_normalizado` y `test_c97_el_error_reactiva` van acá, con ese nombre literal en el
 * título del test, y no en Python. Lo que vive en editor.js (que tiene DOM) se prueba leyendo el fuente,
 * como en c64_c69.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  CON_CAMBIOS, GUARDANDO, PRIMER_BORRADOR, SIN_CAMBIOS, estadoBoton, guardarFoto, hayCambios, normalizado,
} from '../../web/js/guardar.js';
import { Historial, aplicarCampos, camposDe, crudosDe, recuperacionLocal } from '../../web/js/editor_modelo.js';
import { mismoCuadro } from '../../web/js/guia-simulada.js';

const fuente = (/** @type {string} */ f) => readFileSync(new URL(`../../web/js/${f}`, import.meta.url), 'utf8');

/**
 * El editor en miniatura: lo que editor.js hace con S.def, S.defGuardada, S.pendiente y S.guardando,
 * con las mismas funciones de guardar.js.
 * @param {any} def0 lo que trae el servidor
 */
function editor(def0) {
  const e = {
    def: structuredClone(def0), base: { def: normalizado(def0), cuadro: null }, hist: new Historial(), porVolcar: false, guardando: false,
    get boton() { return estadoBoton({ pendiente: hayCambios({ def: e.def, conBorrador: true }, e.base), porVolcar: e.porVolcar, guardando: e.guardando }); },
    /** @param {any} d */
    cambiar(d) { if (normalizado(d) === normalizado(e.def)) return; e.hist.registrar(e.def); e.def = d; },
    deshacer() { const d = e.hist.deshacer(e.def); if (d) e.def = d; },
    rehacer() { const d = e.hist.rehacer(e.def); if (d) e.def = d; },
    /** @param {(f: any) => Promise<any>} enviar */
    async guardar(enviar) {
      const foto = { def: e.def, cuadro: null };
      e.guardando = true;
      try { const { base } = await guardarFoto(foto, enviar); e.base = base; return true; } catch { return false; } finally { e.guardando = false; }
    },
  };
  return e;
}

const def0 = () => ({ formato: 1, id: 'c', nombre: 'Prueba', bloques: [{ id: 'B1', pantallas: [{ id: 'S1', preguntas: [
  { id: 'P1', tipo: 'simple', texto: 'Hola', ayuda: 'Leer despacio', opciones: [{ codigo: '1', texto: 'Sí' }, { codigo: '2', texto: 'No' }] }] }] }] });

/** Cambia un campo de P1 como lo hace el formulario (aplicarCampos). @param {any} def @param {Record<string, any>} crudos */
function editarP1(def, crudos) {
  const d = structuredClone(def);
  const q = d.bloques[0].pantallas[0].preguntas[0];
  const campos = camposDe('pregunta', q);
  d.bloques[0].pantallas[0].preguntas[0] = aplicarCampos(q, campos, { ...crudosDe(campos, q), ...crudos });
  return d;
}

test('C97 criterio 35: recién abierto apagado, con un cambio activo, deshaciendo apagado', () => {
  const e = editor(def0());
  assert.deepEqual(e.boton, { activo: false, titulo: SIN_CAMBIOS }, 'recién abierto');
  e.cambiar(editarP1(e.def, { texto: 'Chau' }));
  assert.deepEqual(e.boton, { activo: true, titulo: CON_CAMBIOS }, 'con un cambio');
  e.deshacer();
  assert.deepEqual(e.boton, { activo: false, titulo: SIN_CAMBIOS }, 'R97.3: deshaciendo hasta lo guardado');
  e.rehacer();
  assert.equal(e.boton.activo, true, 'rehaciendo, otra vez activo');
  // Volver a escribir lo original a mano (sin deshacer) también lo apaga: sale de comparar, no de contar.
  e.cambiar(editarP1(e.def, { texto: 'Hola' }));
  assert.equal(e.boton.activo, false);
  assert.equal(e.hist.puedeDeshacer, true, 'el historial tiene pasos, pero no hay nada que guardar');
});

test('C97 criterio 36: test_c97_compara_normalizado (reordenar claves no enciende el botón)', () => {
  const base = { def: normalizado({ a: 1, b: { c: 2, d: [1, 2] } }) };
  assert.equal(hayCambios({ def: { b: { d: [1, 2], c: 2 }, a: 1 } }, base), false, 'claves reordenadas, recursivo');
  assert.equal(hayCambios({ def: JSON.parse('{ "a" : 1.0,\n  "b": {"c":2,   "d":[ 1 , 2 ]} }') }, base), false, 'otros espacios y 1.0');
  assert.equal(hayCambios({ def: { a: 1, b: { c: 2, d: [2, 1] } } }, base), true, 'el orden de un array sí es contenido');
  assert.equal(hayCambios({ def: { a: 1, b: { c: 3, d: [1, 2] } } }, base), true, 'un valor distinto');
  assert.equal(normalizado(undefined), 'null');
  // El caso real: borrar la ayuda y volver a escribirla la deja al final del objeto.
  const e = editor(def0());
  e.cambiar(editarP1(e.def, { ayuda: '' }));
  assert.equal(e.boton.activo, true);
  e.cambiar(editarP1(e.def, { ayuda: 'Leer despacio' }));
  const q = e.def.bloques[0].pantallas[0].preguntas[0];
  assert.notEqual(Object.keys(q).at(-1), Object.keys(def0().bloques[0].pantallas[0].preguntas[0]).at(-1), 'la clave quedó en otro lugar');
  assert.notEqual(JSON.stringify(e.def), JSON.stringify(def0()), 'el texto crudo difiere');
  assert.deepEqual(e.boton, { activo: false, titulo: SIN_CAMBIOS }, 'pero no hay cambios');
  // Lo que vuelve de jsonb (claves reordenadas) tampoco cuenta como cambio.
  const deJsonb = JSON.parse(normalizado(def0()));
  assert.equal(hayCambios({ def: deJsonb }, { def: normalizado(def0()) }), false);
});

test('C97 criterio 37: test_c97_el_error_reactiva (un guardado que falla deja el botón activo)', async () => {
  const e = editor(def0());
  e.cambiar(editarP1(e.def, { texto: 'Chau' }));
  let enVuelo = /** @type {any} */ (null);
  const falla = (/** @type {any} */ f) => new Promise((_, rechazar) => { enVuelo = e.boton; rechazar(Object.assign(new Error('sin red'), { estado: 0 })); });
  const ok = await e.guardar(falla);
  assert.equal(ok, false);
  assert.deepEqual(enVuelo, { activo: false, titulo: GUARDANDO }, 'mientras viaja, apagado con «Guardando…»');
  assert.deepEqual(e.boton, { activo: true, titulo: CON_CAMBIOS }, 'R97.4: falló, la base no se movió y vuelve a estar activo');
  await assert.rejects(guardarFoto({ def: e.def }, async () => { throw new Error('500'); }), /500/, 'guardarFoto propaga el error');
  // Y si sale bien, la base es la foto que se mandó.
  assert.equal(await e.guardar(async (f) => ({ id: 1, revision: 2, cuadro_guia: null, mandado: f })), true);
  assert.deepEqual(e.boton, { activo: false, titulo: SIN_CAMBIOS });
});

test('C97 R97.1: lo escrito mientras el guardado viaja sigue pendiente', async () => {
  const e = editor(def0());
  e.cambiar(editarP1(e.def, { texto: 'Uno' }));
  const ok = await e.guardar(async (f) => {
    e.cambiar(editarP1(e.def, { texto: 'Dos' })); // se escribe con el PUT en vuelo
    return { id: 1, revision: 1, definicion: f.def };
  });
  assert.equal(ok, true);
  assert.equal(e.base.def, normalizado(editarP1(def0(), { texto: 'Uno' })), 'la base es la foto mandada');
  assert.deepEqual(e.boton, { activo: true, titulo: CON_CAMBIOS }, '«Dos» no está en el servidor');
});

test('C97: lo que el formulario está por volcar (C79) ya prende el botón; mientras se guarda, apagado', () => {
  assert.deepEqual(estadoBoton({ pendiente: false, porVolcar: true }), { activo: true, titulo: CON_CAMBIOS });
  assert.deepEqual(estadoBoton({ pendiente: true, porVolcar: true, guardando: true }), { activo: false, titulo: GUARDANDO });
});

test('C97 R97.6: apagado dice «No hay cambios para guardar»; un estudio sin cuestionario puede crear el primero', () => {
  assert.equal(SIN_CAMBIOS, 'No hay cambios para guardar');
  assert.deepEqual(estadoBoton({ pendiente: false }), { activo: false, titulo: 'No hay cambios para guardar' });
  assert.deepEqual(estadoBoton({ pendiente: false, nuevo: true }), { activo: true, titulo: PRIMER_BORRADOR });
  const ed = fuente('editor.js');
  const pintar = ed.slice(ed.indexOf('function pintarGuardar()'), ed.indexOf('/** C78:'));
  assert.match(pintar, /g\.disabled = !e\.activo;/);
  assert.match(pintar, /g\.title = e\.titulo;/);
  assert.match(pintar, /env\.title = e\.titulo;/, 'la envoltura lleva la misma explicación');
  assert.match(ed, /<span class="ed-guardar" id="guardar-env" title="\$\{esc\(SIN_CAMBIOS\)\}">/);
  assert.match(readFileSync(new URL('../../web/css/equipos.css', import.meta.url), 'utf8'), /\.ed-guardar \{ display: inline-block; \}/);
});

test('C97 y C88: el cuadro de la simulación cuenta solo si hay borrador (DI-208), comparado normalizado', () => {
  const cuadro = { n: 100, propiedades: { area: { tipo: 'categorica', filas: [{ valor: '1', n: 100 }] } } };
  const def = def0();
  const base = { def: normalizado(def), cuadro: null };
  assert.equal(hayCambios({ def, cuadro, conBorrador: true }, base), true, 'borrador: un cuadro nuevo es un cambio');
  assert.equal(hayCambios({ def, cuadro, conBorrador: false }, base), false, 'publicada sin borrador: el cuadro solo no prende Guardar');
  const reordenado = { propiedades: { area: { filas: [{ n: 100, valor: '1' }], tipo: 'categorica' } }, n: 100 };
  assert.equal(hayCambios({ def, cuadro: reordenado, conBorrador: true }, { ...base, cuadro }), false);
  assert.ok(mismoCuadro(cuadro, reordenado), 'mismoCuadro usa la misma normalización');
});

test('C97 R97.2: la copia del navegador igual a lo guardado, con las claves en el orden de jsonb, se descarta', () => {
  const def = def0();
  const srv = { def: JSON.parse(normalizado(def)), cuadro: { n: 10, propiedades: {} }, cuestionarioId: 5, revision: 2 };
  assert.equal(recuperacionLocal({ def, cuadro: { propiedades: {}, n: 10 }, cuestionarioId: 5, revision: 2 }, srv), 'descartar');
  assert.equal(recuperacionLocal({ def: editarP1(def, { texto: 'X' }), cuestionarioId: 5, revision: 2 }, srv), 'restaurar');
});

test('C97 R97.1: el editor no marca «sucio» a mano: S.sucio es un getter que compara', () => {
  const ed = fuente('editor.js'), her = fuente('editor_herramientas.js');
  for (const [n, f] of [['editor.js', ed], ['editor_herramientas.js', her]]) {
    assert.doesNotMatch(f, /S\.sucio\s*=(?!=)/, `${n} no escribe S.sucio`);
    assert.doesNotMatch(f, /marcarSucio/, `${n} no tiene marcarSucio`);
  }
  assert.match(ed, /get sucio\(\) \{ return hayCambiosAhora\(\); \}/);
  // La base se fija solo al cargar (lo del servidor, antes de la copia local) y al guardar con éxito (la foto).
  assert.equal([...ed.matchAll(/S\.defGuardada = /g)].length, 2);
  const cargar = ed.slice(ed.indexOf('async function cargar('), ed.indexOf('// ───────────────────────────── C70'));
  assert.ok(cargar.indexOf('S.defGuardada = normalizado(S.def)') < cargar.indexOf('await recuperarLocal()'));
  const guardar = ed.slice(ed.indexOf('async function guardar()'), ed.indexOf('async function conflicto('));
  assert.match(guardar, /if \(S\.guardando\) return null;/, 'sin doble PUT');
  assert.match(guardar, /const foto = \{ def: S\.def, cuadro: S\.cuadroGuia \};/);
  assert.match(guardar, /S\.defGuardada = base\.def;/);
  assert.match(guardar, /finally \{[\s\S]*S\.guardando = false;[\s\S]*pintarGuardar\(\);/, 'R97.4: el botón se repinta también si falla');
  assert.match(her, /await ctx\.recargar\(\{ descartar: true \}\);/);
});

test('C97 R97.5: el aviso al salir se mantiene y no depende del botón', () => {
  const ed = fuente('editor.js');
  const l = ed.split('\n').find((x) => x.startsWith("addEventListener('beforeunload'"));
  assert.ok(l);
  assert.match(l, /volcar\(\); if \(hayCambiosAhora\(\)\) \{ e\.preventDefault\(\); e\.returnValue = ''; \}/);
});
