// C101: las respuestas que quedan fuera del recorrido. La batería compartida tests/compartidos/fuera_de_recorrido.json
// (la calcula Python, tests/compartidos/generar_motor.py) corre acá contra web/js/motor.js: la misma salida exacta.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Motor } from '../../web/js/motor.js';
import { htmlPregunta } from '../../web/js/preguntas.js';

const raiz = new URL('../../', import.meta.url);
const leer = (p) => JSON.parse(readFileSync(new URL(p, raiz), 'utf8'));

const c101 = leer('tests/compartidos/fuera_de_recorrido.json');
const defs = { ...leer(c101.definiciones), ...c101.derivadas };
const motor = (c) => new Motor(defs[c.def], {}, c.semilla);

for (const c of c101.casos) {
  test(`R101.1 fuera de recorrido: ${c.nombre}`, () => {
    const m = motor(c);
    const r = c.respuestas;
    const e = c.esperado;
    const res = m.recorrer(r);
    assert.deepEqual(res.visitadas, e.visitadas);
    assert.deepEqual(res.fin, e.fin);
    assert.deepEqual(res.errores, e.errores);
    assert.deepEqual(res.respuestas, e.respuestas);
    const sin = m.recorrer(r, { validar: false });
    assert.deepEqual({ visitadas: sin.visitadas, fin: sin.fin, errores: sin.errores }, e.sin_validar);
    assert.deepEqual(m.fueraDeRecorrido(r, res.visitadas), e.fuera_de_recorrido);
    /** @type {Record<string, any>} */ const ef = {};
    for (const pid of res.visitadas) ef[pid] = m.enRecorrido(pid, r);
    assert.deepEqual(ef, e.en_recorrido);
    assert.deepEqual(res.visitadas.map((pid) => m.describirPantalla(pid, ef[pid])), e.pantallas);
    /** @type {Record<string, any>} */ const avisos = {};
    for (const pid of res.visitadas) { const a = m.avisos(pid, ef[pid]); if (a.length) avisos[pid] = a; }
    assert.deepEqual(avisos, e.avisos);
    assert.deepEqual(Object.fromEntries(Object.keys(r).map((k) => [k, m.pantallaDe(k)])), e.pantalla_de);
    assert.equal(m.primera(r).pantalla ?? null, e.primera);
  });
}

test('R101.2: volver a la rama original muestra lo que se había contestado', () => {
  const nav = c101.navegacion;
  const m = motor(nav);
  const almacen = { ...nav.inicio };
  /** @type {string[]} */ const pila = [];
  /** @type {(string|null)[]} */ const pantallas = [];
  let pid = nav.pantalla;
  for (const paso of nav.pasos) {
    if (paso.atras) {
      pid = /** @type {string} */ (pila.pop());
    } else {
      Object.assign(almacen, paso.responder);
      const ef = m.calcularFormulas(pid, m.enRecorrido(pid, almacen));
      Object.assign(almacen, m.dePantalla(pid, ef));
      pila.push(pid);
      pid = m.siguiente(pid, ef).pantalla;
    }
    pantallas.push(pid);
  }
  assert.deepEqual(pantallas, nav.esperado.pantallas);
  assert.deepEqual(almacen, nav.esperado.almacen);
  const ef = m.enRecorrido(pid, almacen);
  assert.deepEqual(ef, nav.esperado.en_recorrido);
  // La pantalla de P_APP se pinta con la opción 1 marcada.
  const html = m.preguntas(pid, ef).map((q) => htmlPregunta(m, q, ef)).join('');
  assert.match(html, /value="1"[^>]*checked/);
});

test('R101.1: con P_APP = 1 guardada y P_WEB = 3 no se visita S_GRILLA (la prueba del pedido)', () => {
  const m = new Motor(defs.satisfaccion_grilla, {}, 11);
  const r = { F1: '1', EDAD: 40, P_SUC: '2', CANALES: ['2'], P_WEB: '3', P_APP: '1', 'G.a': '1', 'G.b': '2' };
  const res = m.recorrer(r);
  assert.deepEqual(res.visitadas, ['S_FILTRO', 'S_SUC', 'S_WEB', 'S_CANALES', 'S_CIERRE']);
  assert.equal(res.fin, 3);
  assert.deepEqual(m.fueraDeRecorrido(r, res.visitadas), ['G.a', 'G.b', 'P_APP']);
});

test('R101.1: enRecorrido sin pantalla devuelve solo lo libre; dePantalla solo lo propio', () => {
  const m = new Motor(defs.satisfaccion_grilla, {}, 11);
  const r = { F1: '1', EDAD: 40, P_SUC: '2', P_WEB: '3', P_APP: '1', __nota: 'libre', CANALES: ['2'] };
  assert.deepEqual(m.enRecorrido(null, r), { __nota: 'libre' });
  assert.deepEqual(m.enRecorrido('S_WEB', r), { __nota: 'libre', F1: '1', EDAD: 40, P_SUC: '2', P_WEB: '3' });
  assert.deepEqual(m.dePantalla('S_GRILLA', { 'G.a': '1', 'G.b': '2', P_APP: '1' }), { 'G.a': '1', 'G.b': '2' });
  assert.equal(m.pantallaDe('__nota'), null);
  assert.equal(m.pantallaDe('CANALES.otro'), 'S_CANALES');
});

// ───────────── Paso del puesto: el puesto, el link de prueba y la vista previa del editor (R101.2, P1) ─────────────

import { alAlmacen, fueraDelCamino, nuevasFuera, paraGuardar, previasDe, queCuenta } from '../../web/js/preguntas.js';
import { textoFueraDeRecorrido } from '../../web/js/estacion-reglas.js';

const codigo = (f) => readFileSync(new URL(`web/js/${f}`, raiz), 'utf8');
// Lo que lee la lógica del motor. Recibir el almacén entero (S.respuestas en el puesto, S.r en el link, pr.r en la
// vista previa) reabriría el hueco 2 en esa superficie. Se admiten primera (filtra adentro), enRecorrido,
// paraGuardar y los ayudantes de C101 (previasDe, queCuenta, alAlmacen, fueraDelCamino).
const LOGICA = ['siguiente', 'validarPantalla', 'avisos', 'preguntas', 'iteracion', 'secuenciaDe', 'opciones', 'calcularFormulas',
  'htmlPregunta', 'rico', 'debeAvanzar', 'pintarTotales', 'leerPregunta', 'limpiarCascadas', 'precargar', 'texto'];
const ALMACEN = { 'estacion.js': 'S\\.respuestas', 'prueba.js': 'S\\.r', 'editor.js': 'pr\\.r' };

for (const [f, almacen] of Object.entries(ALMACEN)) {
  test(`R101.1: ${f} no le pasa el almacén entero a la lógica del motor`, () => {
    const s = codigo(f);
    for (const fn of LOGICA) {
      // La llamada, con un nivel de paréntesis adentro, que nombra el almacén como argumento.
      const re = new RegExp(`\\b${fn}\\((?:[^()]|\\([^()]*\\))*\\b${almacen}\\b(?![.\\[])`);
      assert.doesNotMatch(s, re, `${f}: ${fn}(…) recibe el almacén`);
    }
    assert.match(s, /previasDe\(/, `${f} calcula las previas de la pantalla`);
    assert.match(s, /queCuenta\(/, `${f} arma lo que cuenta`);
    assert.match(s, /alAlmacen\(/, `${f} vuelca al almacén lo que calcula la pantalla`);
    assert.match(s, /textoFueraDeRecorrido\(/, `${f} muestra el aviso de P1`);
  });
}

test('R101.2: el puesto sigue guardando el almacén entero, también lo de afuera', () => {
  const s = codigo('estacion.js');
  assert.match(s, /const visibles = paraGuardar\(S\.respuestas\);/);
  // El aviso confirmado (C36) no: registra lo que cuenta en la pantalla, con lo que se evaluó (R101.1).
  assert.doesNotMatch(s, /respuestas: paraGuardar\(S\.respuestas\), llamada_id/);
  assert.match(s, /S\.motor\.avisos\(S\.pantalla, cuenta\)[\s\S]*?confirmarAviso\(a, cuenta\)/);
  assert.match(s, /respuestas: paraGuardar\(cuenta\), llamada_id: S\.llamada/);
  assert.match(s, /const ef = \(\) => queCuenta\(S\.motor, S\.previas, S\.pantalla, S\.respuestas\);/);
  assert.match(s, /S\.motor\.siguiente\(S\.pantalla, cuenta\)/);
  // El link de prueba manda su almacén entero; el servidor toma solo lo de la pantalla (pruebas.pantalla).
  assert.match(codigo('prueba.js'), /const respuestas = Object\.fromEntries\(Object\.entries\(S\.r\)/);
});

test('P1: el texto del aviso al encuestador', () => {
  assert.equal(textoFueraDeRecorrido(4), 'Este cambio deja 4 respuestas fuera del recorrido. Si volvés a la opción anterior, se recuperan.');
  assert.equal(textoFueraDeRecorrido(1), 'Este cambio deja 1 respuesta fuera del recorrido. Si volvés a la opción anterior, se recupera.');
  assert.equal(textoFueraDeRecorrido(0), '');
  assert.equal(nuevasFuera(['P_APP'], ['G.a', 'P_APP']), 1);
  assert.equal(nuevasFuera(['P_APP'], []), 0);
});

test('R101.2 y P1: la navegación del puesto con sus ayudantes (previasDe, queCuenta, alAlmacen, fueraDelCamino)', () => {
  // Lo mismo que hace estacion.js: al entrar a una pantalla, previas y lo que el camino deja afuera; al avanzar,
  // leer en el almacén, decidir con lo que cuenta y contar lo que el cambio dejó afuera.
  const m = new Motor(defs.satisfaccion_grilla, {}, 11);
  const almacen = { F1: '1', EDAD: 40, P_SUC: '2', __nota: 'libre' };
  /** @type {string[]} */ const pila = [];
  let pid = 'S_WEB', previas = previasDe(m, pid, almacen), fueraAntes = fueraDelCamino(m, almacen);
  /** @type {number[]} */ const avisos = [];
  const entrar = (/** @type {string} */ p) => { pid = p; previas = previasDe(m, pid, almacen); fueraAntes = fueraDelCamino(m, almacen); };
  const responder = (/** @type {Record<string, any>} */ r) => {
    Object.assign(almacen, r);
    const cuenta = queCuenta(m, previas, pid, almacen);
    assert.deepEqual(cuenta, m.enRecorrido(pid, almacen), 'queCuenta es enRecorrido sin volver a caminar');
    alAlmacen(m, pid, m.calcularFormulas(pid, cuenta), almacen);
    const sig = m.siguiente(pid, cuenta);
    avisos.push(nuevasFuera(fueraAntes, fueraDelCamino(m, almacen)));
    pila.push(pid);
    entrar(/** @type {string} */ (sig.pantalla));
  };
  const atras = () => entrar(/** @type {string} */ (pila.pop()));
  responder({ P_WEB: '1' });
  assert.equal(pid, 'S_APP');
  responder({ P_APP: '1' });
  assert.equal(pid, 'S_CANALES');
  atras(); atras();
  responder({ P_WEB: '3' });
  assert.equal(pid, 'S_CANALES');
  assert.equal(almacen.P_APP, '1', 'lo de afuera sigue en el almacén');
  assert.equal(queCuenta(m, previas, pid, almacen).P_APP, undefined, 'y no cuenta');
  assert.deepEqual(avisos, [0, 0, 1], 'P1: el cambio a «No la usa» deja P_APP afuera');
  responder({ CANALES: ['2'] });
  assert.equal(pid, 'S_CIERRE', 'S_GRILLA pide P_APP = 1 y no se visita');
  assert.equal(almacen.N_CANALES, 1, 'la fórmula de S_CANALES se vuelca al almacén');
  atras(); atras();
  responder({ P_WEB: '1' });
  assert.equal(pid, 'S_APP');
  const cuenta = queCuenta(m, previas, pid, almacen);
  assert.equal(cuenta.P_APP, '1');
  assert.equal(cuenta.__nota, 'libre', 'lo libre cuenta siempre');
  assert.match(m.preguntas(pid, cuenta).map((q) => htmlPregunta(m, q, cuenta)).join(''), /value="1"[^>]*checked/);
  assert.equal(avisos.at(-1), 0, 'volver a la rama original no avisa');
  assert.deepEqual(paraGuardar(almacen).P_APP, '1');
});

// ───────────────── R101.5: la tarjeta «Respuestas fuera del recorrido» (paso del informe) ─────────────────

import { cuerpoLimpiar, estadoPedido, pasoASegundoPlano, puedeLimpiar, rutaInforme, textoBotonLimpiar, textoConfirmacion, textoValor } from '../../web/js/fuera-recorrido-reglas.js';

test('R101.5 solo la administración limpia, nunca con conservar ni sin nada para limpiar', () => {
  const d = { conservar: false, totales: { casos: 2, variables: 7 } };
  assert.equal(puedeLimpiar(true, d), true);
  assert.equal(puedeLimpiar(false, d), false, 'el investigador ve el informe pero no limpia');
  assert.equal(puedeLimpiar(true, { ...d, conservar: true }), false);
  assert.equal(puedeLimpiar(true, { ...d, totales: { casos: 0, variables: 0 } }), false);
});

test('R101.5 la limpieza se confirma con el total de casos y variables', () => {
  assert.match(textoConfirmacion({ casos: 12, variables: 31 }), /^Se van a limpiar 12 casos y 31 respuestas fuera del recorrido\. Cada una queda/);
  assert.match(textoConfirmacion({ casos: 1, variables: 1 }), /^Se van a limpiar 1 caso y 1 respuesta fuera del recorrido\. Queda en blanco/);
  assert.match(textoConfirmacion({ casos: 2, variables: 7 }), /Las completas y las entrevistas en curso no se tocan\.$/);
  assert.equal(textoBotonLimpiar({ casos: 1 }), 'Limpiar 1 caso');
  assert.equal(textoBotonLimpiar({ casos: 12 }), 'Limpiar 12 casos');
});

test('R101.5 la ruta del informe y el nombre del Excel', () => {
  assert.deepEqual(rutaInforme(7, 'ABC-1'), { ruta: '/api/estudios/7/fuera-de-recorrido?formato=json', nombre: 'ABC-1-fuera-de-recorrido.xlsx' });
  assert.equal(rutaInforme(7, 'ABC-1', 'xlsx').ruta, '/api/estudios/7/fuera-de-recorrido?formato=xlsx');
});

test('R101.5 lo que se manda al limpiar es lo confirmado: huella, totales y solo los casos que se limpian', () => {
  const d = { huella: 'abc', totales: { casos: 1, variables: 3 },
    no_completos: [{ caso_id: 4, limpiable: true }, { caso_id: 9, limpiable: false }] };
  assert.deepEqual(cuerpoLimpiar(d), { huella: 'abc', casos: 1, variables: 3, caso_ids: [4] });
});

test('R101.5 los valores de la tabla y el pedido en segundo plano', () => {
  assert.equal(textoValor(['1', '3']), '1,3');
  assert.equal(textoValor(null), '');
  assert.equal(textoValor(7), '7');
  assert.equal(textoValor({ a: 1 }), '{"a":1}');
  assert.deepEqual(estadoPedido([{ id: 3, estado: 'armando' }], 3), { listo: false, fallo: null });
  assert.deepEqual(estadoPedido([{ id: 3, estado: 'lista' }], 3), { listo: true, fallo: null });
  assert.deepEqual(estadoPedido([{ id: 3, estado: 'fallo', error: 'x' }], 3), { listo: false, fallo: 'x' });
  assert.equal(estadoPedido([], 3).fallo, 'el pedido ya no está en tu lista');
});

test('R101.5 la tarjeta está en Administración → Exportar y limpia solo con puedeLimpiar', () => {
  const admin = readFileSync(new URL('web/js/admin.js', raiz), 'utf8');
  assert.match(admin, /id="fuera-recorrido"/);
  assert.match(admin, /puedeLimpiar\(ADMIN, d\)/);
  assert.match(admin, /fuera-de-recorrido\/limpiar`, cuerpoLimpiar\(d\)/);
  assert.match(admin, /fuera-de-recorrido\/pedido`/);
});

test('R101.5 el Excel que no entra en el tiempo pasa a segundo plano en vez de fallar', () => {
  // La ruta xlsx rehace el informe: si esta vez pasa el presupuesto, contesta 202 con JSON y no con el archivo.
  assert.equal(pasoASegundoPlano({ segundo_plano: true, mensaje: 'x' }), true);
  assert.equal(pasoASegundoPlano(new Blob(['x'])), false);
  assert.equal(pasoASegundoPlano(null), false);
  assert.equal(pasoASegundoPlano({ no_completos: [] }), false);
  const admin = codigo('admin.js');
  const excel = admin.slice(admin.indexOf("$('#fr-excel', caja).onclick"));
  assert.match(excel.slice(0, 600), /const r = await api\('GET', ruta\);\s*if \(pasoASegundoPlano\(r\)\) \{ await esperarInformeEnSegundoPlano\(caja\); return; \}\s*guardarArchivo\(r, nombre\);/);
  // Y ninguna descarga intenta hacer un archivo de un JSON: guardarArchivo lo dice con el mensaje de la API.
  assert.match(codigo('comun.js'), /if \(!\(blob instanceof Blob\)\) \{[\s\S]{0,200}throw new ErrorApi\(d\.mensaje/);
});

test('P1: el aviso de respuestas fuera del recorrido no queda colgado al llegar a un fin', () => {
  // Vista previa: el fin muestra el aviso y lo borra, y Atrás no lo vuelve a mostrar (DI-224).
  const editor = codigo('editor.js');
  const fin = editor.slice(editor.indexOf('  if (!pr.pantalla) {'), editor.indexOf('  const pid = pr.pantalla;'));
  assert.match(fin, /textoFueraDeRecorrido\(pr\.avisoFuera \?\? 0\);\s*pr\.avisoFuera = 0;/);
  assert.match(editor, /atras\.onclick = \(\) => \{[^\n]*pr\.avisoFuera = 0;/);
  // Link de prueba: «Listo» lo muestra y lo borra; «Empezar otra» no lo hereda.
  const prueba = codigo('prueba.js');
  const final = prueba.slice(prueba.indexOf('function final()'), prueba.indexOf('function enlazar()'));
  assert.match(final, /textoFueraDeRecorrido\(S\.avisoFuera\);\s*S\.avisoFuera = 0;/);
});

// R101.1 en el puesto: el cuestionario de 150 preguntas con vueltas de tests/test_c101.py (_definicion_150), con la forma
// más pesada: 20 marcas × 10 pantallas por vuelta y el texto de cada marca citando otra respuesta.
function definicion150(marcas, porVuelta, textoMarca) {
  const ops = (n) => Array.from({ length: n }, (_, i) => ({ codigo: String(i + 1), texto: `Opción ${i + 1}` }));
  const b1 = [{ id: 'S0', preguntas: [{ id: 'P0', tipo: 'simple', texto: 'P0', opciones: ops(5) }] }];
  for (let i = 1; i < 80; i++) {
    const q = { id: `P${i}`, tipo: 'simple', texto: `Pregunta ${i} {P${i - 1}.texto}`, opciones: ops(5) };
    const p = { id: `S${i}`, preguntas: [q] };
    if (i % 5 === 0) p.mostrar_si = { op: '!=', args: [{ var: `P${i - 1}` }, '5'] };
    if (i % 7 === 0) q.opciones[4].ir_a = `S${Math.min(i + 3, 79)}`;
    b1.push(p);
  }
  b1.push({ id: 'SM', preguntas: [
    { id: 'MARCAS', tipo: 'multiple', texto: 'Marcas', opciones: Array.from({ length: marcas }, (_, i) => ({ codigo: String(i + 1), texto: textoMarca(i + 1) })) },
    { id: 'NM', tipo: 'formula', expresion: { op: 'cantidad', args: [{ var: 'MARCAS' }] } }] });
  const vueltas = Array.from({ length: porVuelta }, (_, j) => ({ id: `V${j}`, texto: 'Sobre {iter.texto}',
    preguntas: [{ id: `VQ${j}`, tipo: 'simple', texto: `{iter.texto} ${j}`, opciones: ops(4) }] }));
  const b3 = [];
  for (let i = 80; i < 141; i++) {
    const grilla = i % 10 === 0;
    const q = { id: `P${i}`, tipo: grilla ? 'grilla' : 'simple', texto: `P${i}`, opciones: ops(5) };
    if (grilla) q.filas = [...'abcdef'].map((c) => ({ codigo: c, texto: c }));
    const p = { id: `S${i}`, preguntas: [q] };
    if (i % 4 === 0) p.mostrar_si = { op: 'contiene', args: [{ var: 'MARCAS' }, String((i % 8) + 1)] };
    b3.push(p);
  }
  b3.push({ id: 'SF', preguntas: [{ id: 'TOT', tipo: 'formula', expresion: { op: '+', args: [{ var: 'NM' }, 1] } }] });
  const d = { formato: 1, id: 'perf', nombre: '150 preguntas', bloques: [
    { id: 'B1', pantallas: b1 }, { id: 'BV', repetir: { por: 'MARCAS' }, pantallas: vueltas }, { id: 'B3', pantallas: b3 }] };
  /** @type {Record<string, any>} */ const r = {};
  for (let i = 0; i < 80; i++) r[`P${i}`] = '1';
  r.MARCAS = Array.from({ length: marcas }, (_, i) => String(i + 1));
  for (let c = 1; c <= marcas; c++) for (let j = 0; j < porVuelta; j++) r[`VQ${j}[${c}]`] = '1';
  for (let i = 80; i < 141; i++) {
    if (i % 10 === 0) for (const x of 'abcdef') r[`P${i}.${x}`] = '1';
    else r[`P${i}`] = '1';
  }
  r[`VQ0[${marcas + 1}]`] = '2';
  r.P200 = 'x';
  return { d, r };
}

test('R101.1: entrar a la última pantalla de 150 preguntas con 20 × 10 vueltas tarda menos de 100 ms', () => {
  const { d, r } = definicion150(20, 10, (i) => `Marca ${i} ({P1.texto})`);
  const res = new Motor(d, {}, 1).recorrer(r);
  assert.equal(res.fin, 3);
  const ultima = res.visitadas.at(-1);
  const mediana = (fn) => {
    const t = [];
    for (let i = 0; i < 7; i++) { const a = performance.now(); fn(); t.push(performance.now() - a); }
    return t.sort((x, y) => x - y)[3];
  };
  const tiempos = {
    recorrer: mediana(() => new Motor(d, {}, 1).recorrer(r)),
    entrar: mediana(() => { const m = new Motor(d, {}, 1); previasDe(m, ultima, r); fueraDelCamino(m, r); }),
  };
  assert.ok(Math.max(...Object.values(tiempos)) < 100, JSON.stringify(tiempos));
});

test('C101: las vueltas memorizadas no cambian el resultado (gemelo del test de Python)', () => {
  const { d, r } = definicion150(4, 3, (i) => `Marca ${i} ({P1.texto})`);
  const m = new Motor(d, {}, 1);
  for (const x of [{}, { MARCAS: ['2', '4'] }, { P1: '3' }, { MARCAS: ['2', '4'], P1: '3' }, { P1: 3 }, { MARCAS: [] }, {}]) {
    const rr = { ...r, ...x };
    assert.deepEqual(m.recorrer(rr), new Motor(d, {}, 1).recorrer(rr), JSON.stringify(x));
    assert.deepEqual(m.iteracion('V0[2]', rr), new Motor(d, {}, 1).iteracion('V0[2]', rr), JSON.stringify(x));
  }
  assert.equal(m.iteracion('V0[2]', { ...r, P1: '3' })?.texto, 'Marca 2 (Opción 3)');
  const v = new Motor(defs.vueltas, {}, 1);
  const it = v.iteracion('S_R[3]', { MM: ['3'] });
  assert.equal(v.texto('{RV} {RV.texto} {iter.texto}', { MM: ['3'], 'RV[3]': '1', RV: 'x' }, false, it), '1 Sí Marca C');
  assert.equal(v.texto('{RV}', { MM: ['3'], RV: 'x' }, false, it), 'x');
});
