// @ts-check
/**
 * Cómo el puesto pinta y lee cada tipo de pregunta (C36 a C51). Sin DOM: arma HTML y lee a través de
 * un lector, así el mismo código se prueba en node (tests/js/preguntas.test.mjs) y corre en el puesto.
 *
 * Los nombres de los campos son las variables: `P6[3]` en una vuelta (C38), `G.a` por fila de grilla,
 * `S.a` por ítem de suma (C43), `T.3.edad` por celda de tabla (C49). El ranking usa `RK#1`…`RK#k`, una
 * caja por posición, y guarda la lista ordenada en `RK`.
 */
import { escapar as esc, marcar } from './formato.js';

/** Más opciones que esto y la lista simple se reemplaza sola por el buscador (C48, R48.1). */
export const BUSCAR_DESDE = 30;
/** Coincidencias que muestra el buscador. */
export const MAX_COINCIDENCIAS = 50;

/** Sin tildes ni mayúsculas. @param {unknown} s */
export function normalizar(s) {
  return String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
}

/** C48, R48.1: si la pregunta simple usa el buscador. @param {any} q @param {number} n opciones */
export function usaBuscador(q, n) {
  return q.tipo === 'simple' && (q.buscar === true || (q.buscar !== false && n > BUSCAR_DESDE));
}

/**
 * C48, R48.1: filtra por texto o por código, sin tildes ni mayúsculas. Primero los códigos exactos,
 * después los que empiezan igual, después los que lo contienen.
 * @template {{codigo: string, texto: string}} T @param {T[]} opciones @param {string} texto @param {number} [max]
 * @returns {T[]}
 */
export function buscar(opciones, texto, max = MAX_COINCIDENCIAS) {
  const t = normalizar(texto);
  if (!t) return opciones.slice(0, max);
  /** @type {T[][]} */ const grupos = [[], [], []];
  for (const o of opciones) {
    const c = normalizar(o.codigo);
    const x = normalizar(o.texto);
    if (c === t) grupos[0].push(o);
    else if (x.startsWith(t) || c.startsWith(t)) grupos[1].push(o);
    else if (x.includes(t)) grupos[2].push(o);
    if (grupos[0].length + grupos[1].length >= max) break;
  }
  return grupos.flat().slice(0, max);
}

/** C51: el texto con formato y con las referencias reemplazadas, listo para innerHTML. @param {any} m @param {any} t @param {any} r @param {any} [it] */
export function rico(m, t, r, it = null) {
  return t ? m.texto(marcar(t), r, false, it, true) : '';
}

/** @param {unknown} v */
const lista = (v) => (Array.isArray(v) ? v.map(String) : v == null ? [] : [String(v)]);

/**
 * Total parcial de una suma (C43, R43.3) o, con `columna`, de esa columna de una tabla (C86, R86.2).
 * Solo cuenta las filas visibles (R86.4).
 * @param {any} m @param {any} q @param {any} r @param {string|null} [columna]
 */
export function totalSuma(m, q, r, columna = null) {
  let t = 0;
  for (const f of m.filas(q, r)) {
    const n = Number(String(r[columna === null ? `${q.id}.${f.codigo}` : `${q.id}.${f.codigo}.${columna}`] ?? '').replace(',', '.'));
    if (Number.isFinite(n)) t += n;
  }
  return Math.round(t * 1e6) / 1e6;
}

/** C86: una columna de tabla que tiene que sumar un total. @param {any} c */
const conTotal = (c) => c.tipo === 'numero' && 'total' in c;

/** C86: la pregunta muestra un total parcial que se actualiza mientras se carga (una suma, o una tabla con total por columna). @param {any} q */
export function conTotales(q) {
  return q.tipo === 'suma' || (q.tipo === 'tabla' && (q.columnas ?? []).some(conTotal));
}

/**
 * C86: los totales parciales de una pregunta, como pares [clave de `data-total`, valor].
 * Una suma da uno; una tabla, uno por cada columna visible con total.
 * @param {any} m @param {any} q @param {any} r @returns {Array<[string, number]>}
 */
export function totales(m, q, r) {
  if (q.tipo === 'suma') return [[q.id, totalSuma(m, q, r)]];
  if (q.tipo !== 'tabla') return [];
  return m.columnas(q, r).filter(conTotal).map((/** @type {any} */ c) => /** @type {[string, number]} */ ([`${q.id}.${c.id}`, totalSuma(m, q, r, c.id)]));
}

/**
 * C86: escribe los totales parciales de una pregunta en su `data-total`, dentro de `zona`.
 * @param {ParentNode} zona @param {any} m @param {any} q @param {any} r
 */
export function pintarTotales(zona, m, q, r) {
  for (const [k, v] of totales(m, q, r)) {
    const el = zona.querySelector(`[data-total="${CSS.escape(k)}"]`);
    if (el) el.textContent = String(v);
  }
}

/** @param {any} m @param {any} q @param {any} r @param {any[]} ops @param {string} name @param {'radio'|'checkbox'} tipo */
function listaOpciones(m, q, r, ops, name, tipo) {
  const sel = lista(r[name]);
  const it = q.iteracion ?? null;
  return `<div class="opciones">${ops.map((o) => `<label class="opcion">
      <input type="${tipo}" name="${esc(name)}" value="${esc(o.codigo)}" ${sel.includes(o.codigo) ? 'checked' : ''} />
      <span>${rico(m, o.texto, r, it)}</span><span class="cod">${esc(o.codigo)}</span></label>
      ${o.otro ? `<input type="text" class="mt" data-otro="${esc(name)}.otro" placeholder="Especificar" value="${esc(r[name + '.otro'] ?? '')}" />` : ''}`).join('')}</div>`;
}

/** El buscador de una simple: caja, resultados y el valor elegido en un campo oculto. @param {any} q @param {any} r @param {any[]} ops */
function buscador(q, r, ops) {
  const v = r[q.id] == null ? '' : String(r[q.id]);
  const elegida = ops.find((o) => o.codigo === v);
  const otro = elegida?.otro;
  return `<div class="buscador" data-buscador="${esc(q.id)}">
      <input type="hidden" name="${esc(q.id)}" value="${esc(v)}" />
      <input type="search" class="finput" data-buscar="${esc(q.id)}" placeholder="Buscá por texto o código (${ops.length} opciones)" autocomplete="off" />
      <div class="small mt" data-elegida="${esc(q.id)}">${elegida ? `Elegida: <b>${esc(elegida.texto)}</b> <span class="cod">${esc(elegida.codigo)}</span>` : '<span class="muted">Sin elegir</span>'}</div>
      <div class="resultados" data-resultados="${esc(q.id)}"></div>
      ${ops.some((o) => o.otro) ? `<input type="text" class="mt" data-otro="${esc(q.id)}.otro" placeholder="Especificar" value="${esc(r[q.id + '.otro'] ?? '')}" ${otro ? '' : 'hidden'} />` : ''}
    </div>`;
}

/** Los resultados del buscador, como botones. @param {any[]} ops @param {string} texto @param {string} qid */
export function htmlResultados(ops, texto, qid) {
  const hallados = buscar(ops, texto);
  if (!hallados.length) return '<div class="muted small">Ninguna opción coincide.</div>';
  return hallados.map((o) => `<button type="button" class="resultado" data-elegir="${esc(qid)}" data-codigo="${esc(o.codigo)}">
      ${esc(o.texto)} <span class="cod">${esc(o.codigo)}</span></button>`).join('');
}

/** Una celda de tabla según el tipo de su columna. @param {any} c @param {string} name @param {any} r */
function celda(c, name, r) {
  const v = r[name];
  if (c.tipo === 'simple') {
    return `<select name="${esc(name)}"><option value=""></option>${(c.opciones ?? []).map((/** @type {any} */ o) =>
      `<option value="${esc(o.codigo)}" ${String(v ?? '') === o.codigo ? 'selected' : ''}>${esc(o.codigo)} · ${esc(o.texto)}</option>`).join('')}</select>`;
  }
  if (c.tipo === 'multiple') {
    const sel = lista(v);
    return (c.opciones ?? []).map((/** @type {any} */ o) => `<label class="opcion-chica"><input type="checkbox" name="${esc(name)}" value="${esc(o.codigo)}"
      ${sel.includes(o.codigo) ? 'checked' : ''} /> ${esc(o.texto)}</label>`).join('');
  }
  const tipo = c.tipo === 'fecha' ? 'date' : 'text';
  const modo = c.tipo === 'numero' ? 'inputmode="decimal" size="5"' : '';
  return `<input type="${tipo}" ${modo} name="${esc(name)}" value="${esc(v ?? '')}" />`;
}

/**
 * El HTML de una pregunta (ya instanciada por el motor: en una vuelta, `q.id` es `P6[3]`).
 * @param {any} m el Motor @param {any} q @param {Record<string, any>} r
 */
export function htmlPregunta(m, q, r) {
  if (q.tipo === 'formula') return '';
  const it = q.iteracion ?? null;
  // C91: un enunciado se lee y no pregunta nada: sin identificador, sin controles y sin lugar para un error.
  if (q.tipo === 'enunciado') {
    return `<div class="pregunta enunciado" data-q="${esc(q.id)}"><div class="q-texto">${rico(m, q.texto, r, it)}</div>${q.ayuda ? `<div class="ayuda">${rico(m, q.ayuda, r, it)}</div>` : ''}</div>`;
  }
  const cab = `<div class="q-id">${esc(q.id)}</div><div class="q-texto">${rico(m, q.texto, r, it)}</div>${q.ayuda ? `<div class="ayuda">${rico(m, q.ayuda, r, it)}</div>` : ''}`;
  const v = r[q.id];
  let cuerpo = '';
  if (q.tipo === 'simple' || q.tipo === 'multiple') {
    const ops = m.opciones(q, r);
    cuerpo = usaBuscador(q, ops.length) ? buscador(q, r, ops) : listaOpciones(m, q, r, ops, q.id, q.tipo === 'simple' ? 'radio' : 'checkbox');
  } else if (q.tipo === 'grilla') {
    const ops = m.opciones(q, r);
    const celdaTipo = q.tipo_celda ?? 'simple';
    cuerpo = `<div class="grilla table-wrap"><table><thead><tr><th></th>${ops.map((/** @type {any} */ o) => `<th>${rico(m, o.texto, r, it)}</th>`).join('')}</tr></thead><tbody>
      ${m.filas(q, r).map((/** @type {any} */ f) => {
        const name = `${q.id}.${f.codigo}`;
        if (celdaTipo === 'numero' || celdaTipo === 'texto') {
          return `<tr><td>${rico(m, f.texto, r, it)}</td><td colspan="${ops.length || 1}"><input type="text" ${celdaTipo === 'numero' ? 'inputmode="decimal"' : ''} name="${esc(name)}" value="${esc(r[name] ?? '')}" /></td></tr>`;
        }
        const tipo = celdaTipo === 'multiple' ? 'checkbox' : 'radio';
        const sel = lista(r[name]);
        return `<tr><td>${rico(m, f.texto, r, it)}</td>${ops.map((/** @type {any} */ o) => `<td><input type="${tipo}" name="${esc(name)}" value="${esc(o.codigo)}"
          ${sel.includes(o.codigo) ? 'checked' : ''} style="accent-color:var(--orange)" /></td>`).join('')}</tr>`;
      }).join('')}</tbody></table></div>`;
  } else if (q.tipo === 'ranking') {
    // C43, R43.2: por teléfono se pregunta «¿cuál va primero?», así que se elige la opción de cada posición.
    const ops = m.opciones(q, r);
    const k = Math.min(q.posiciones ?? ops.length, ops.length);
    const orden = lista(v);
    cuerpo = `<div class="ranking">${Array.from({ length: k }, (_, i) => `<div class="row mt"><span class="posicion">${i + 1}.º</span>
      <select name="${esc(q.id)}#${i + 1}"><option value=""></option>${ops.map((/** @type {any} */ o) =>
        `<option value="${esc(o.codigo)}" ${orden[i] === o.codigo ? 'selected' : ''}>${esc(o.texto)} (${esc(o.codigo)})</option>`).join('')}</select></div>`).join('')}</div>`;
  } else if (q.tipo === 'suma') {
    const fs = m.filas(q, r);
    cuerpo = `<div class="suma table-wrap"><table><tbody>${fs.map((/** @type {any} */ f) => `<tr><td>${rico(m, f.texto, r, it)}</td>
        <td><input type="text" inputmode="decimal" size="6" name="${esc(q.id)}.${esc(f.codigo)}" value="${esc(r[`${q.id}.${f.codigo}`] ?? '')}" /></td></tr>`).join('')}</tbody>
      <tfoot><tr><td><b>Total</b></td><td><b data-total="${esc(q.id)}">${totalSuma(m, q, r)}</b>${'total' in q ? ` de ${esc(q.total)}` : ''}</td></tr></tfoot></table></div>`;
  } else if (q.tipo === 'tabla') {
    // C49, R49.4: fila por fila; el orden del DOM es el del teclado (Tab entre celdas de la misma fila).
    const cols = m.columnas(q, r);
    // C86, R86.2: si alguna columna tiene total, el parcial de las filas visibles queda al pie. Sin total, igual que antes (R86.1).
    const pie = cols.some(conTotal) ? `<tfoot><tr><td><b>Total</b></td>${cols.map((/** @type {any} */ c) => conTotal(c)
      ? `<td><b data-total="${esc(q.id)}.${esc(c.id)}">${totalSuma(m, q, r, c.id)}</b> de ${esc(c.total)}</td>` : '<td></td>').join('')}</tr></tfoot>` : '';
    cuerpo = `<div class="tabla table-wrap"><table><thead><tr><th></th>${cols.map((/** @type {any} */ c) => `<th>${rico(m, c.texto || c.id, r, it)}</th>`).join('')}</tr></thead><tbody>
      ${m.filas(q, r).map((/** @type {any} */ f) => `<tr><td>${rico(m, f.texto, r, it)}</td>${cols.map((/** @type {any} */ c) =>
        `<td>${celda(c, `${q.id}.${f.codigo}.${c.id}`, r)}</td>`).join('')}</tr>`).join('')}</tbody>${pie}</table></div>`;
  } else {
    const tipo = q.tipo === 'fecha' ? 'date' : q.tipo === 'hora' ? 'time' : 'text';
    const modo = q.tipo === 'numero' || q.tipo === 'codigo' ? 'inputmode="decimal"' : '';
    cuerpo = q.tipo === 'texto' && (q.largo_maximo ?? 0) > 120
      ? `<textarea class="finput" name="${esc(q.id)}" maxlength="${q.largo_maximo}">${esc(v ?? '')}</textarea>`
      : `<input type="${tipo}" ${modo} name="${esc(q.id)}" value="${esc(v ?? '')}" />`;
  }
  const pre = r[`__precargada:${q.id}`] ? '<span class="badge-precarga" title="El dato vino precargado: confirmalo o cambialo">precargada</span>' : '';
  return `<div class="pregunta" data-q="${esc(q.id)}">${pre}${cab}${cuerpo}<div class="q-error" data-err="${esc(q.id)}"></div></div>`;
}

/**
 * @typedef {object} Lector
 * @property {(name: string) => string|null} marcado el valor del radio marcado
 * @property {(name: string) => string[]} marcados los valores de las casillas marcadas
 * @property {(name: string) => string|null} valor el valor de un campo (input, select, textarea)
 */

/** @param {string|null} x */
const limpio = (x) => (x == null || x.trim() === '' ? null : x.trim());

/**
 * Lee lo que el encuestador cargó en una pregunta y lo devuelve como {variable: valor}.
 * @param {any} m @param {any} q @param {Record<string, any>} r @param {Lector} dom
 * @returns {Record<string, any>}
 */
export function leerPregunta(m, q, r, dom) {
  /** @type {Record<string, any>} */ const out = {};
  if (q.tipo === 'enunciado') return out; // C91: no ocupa variable, no se guarda nada
  if (q.tipo === 'simple') {
    out[q.id] = usaBuscador(q, m.opciones(q, r).length) ? limpio(dom.valor(q.id)) : dom.marcado(q.id);
  } else if (q.tipo === 'multiple') {
    out[q.id] = dom.marcados(q.id);
  } else if (q.tipo === 'grilla') {
    const celda = q.tipo_celda ?? 'simple';
    for (const f of m.filas(q, r)) {
      const name = `${q.id}.${f.codigo}`;
      out[name] = celda === 'multiple' ? dom.marcados(name) : celda === 'simple' ? dom.marcado(name) : limpio(dom.valor(name));
    }
  } else if (q.tipo === 'ranking') {
    const k = Math.min(q.posiciones ?? m.opciones(q, r).length, m.opciones(q, r).length);
    const orden = [];
    for (let i = 1; i <= k; i++) { const x = limpio(dom.valor(`${q.id}#${i}`)); if (x != null) orden.push(x); }
    out[q.id] = orden.length ? orden : null;
  } else if (q.tipo === 'suma') {
    for (const f of m.filas(q, r)) out[`${q.id}.${f.codigo}`] = limpio(dom.valor(`${q.id}.${f.codigo}`));
  } else if (q.tipo === 'tabla') {
    const cols = m.columnas(q, r);
    for (const f of m.filas(q, r)) {
      for (const c of cols) {
        const name = `${q.id}.${f.codigo}.${c.id}`;
        if (c.tipo === 'multiple') { const l = dom.marcados(name); out[name] = l.length ? l : null; }
        else out[name] = limpio(dom.valor(name));
      }
    }
  } else if (q.tipo !== 'formula') {
    out[q.id] = limpio(dom.valor(q.id));
  }
  return out;
}

/**
 * C44: carga lo precargado en las preguntas que el encuestador todavía no tocó. Devuelve las
 * respuestas nuevas; marca `__precargada:<id>` para que la pregunta lo diga (no viaja al servidor).
 * @param {any} m @param {any[]} preguntas @param {Record<string, any>} r
 */
export function precargar(m, preguntas, r) {
  const res = { ...r };
  for (const q of preguntas) {
    if (!q.precargar || res[q.id] !== undefined) continue;
    const v = m.precarga(q, res);
    if (v !== null) { res[q.id] = v; res[`__precargada:${q.id}`] = true; }
  }
  return res;
}

// ── C101 (R101.1, R101.2): la lógica de una pantalla lee solo el recorrido actual ──
// El puesto, el link de prueba y la vista previa del editor guardan todo en un almacén (lo de una rama
// abandonada no se borra: vuelve si se vuelve a esa rama), pero lo que se les pasa a preguntas, siguiente,
// validarPantalla, avisos, textos y fórmulas es «lo que cuenta»: lo de las pantallas anteriores del
// recorrido actual (previasDe, una vez por pantalla), lo libre y lo propio de la pantalla (queCuenta, en cada
// momento). Las escrituras siguen yendo al almacén (alAlmacen).

/**
 * Lo que las pantallas anteriores del recorrido actual aportan a pid (con sus fórmulas recalculadas), sin lo libre
 * ni lo de pid, que queCuenta lee del almacén en cada momento.
 * @param {any} m @param {string} pid @param {Record<string, any>} almacen @returns {Record<string, any>}
 */
export function previasDe(m, pid, almacen) {
  /** @type {Record<string, any>} */ const out = {};
  for (const [k, v] of Object.entries(m.enRecorrido(pid, almacen))) {
    const p = m.pantallaDe(k);
    if (p !== null && p !== pid) out[k] = v;
  }
  return out;
}

/**
 * Lo que cuenta estando en pid: las previas, lo libre y lo propio de pid tal como está ahora en el almacén. Es
 * m.enRecorrido(pid, almacen) sin volver a caminar desde la primera pantalla en cada clic.
 * @param {any} m @param {Record<string, any>} previas @param {string} pid @param {Record<string, any>} almacen
 * @returns {Record<string, any>}
 */
export function queCuenta(m, previas, pid, almacen) {
  /** @type {Record<string, any>} */ const out = { ...previas };
  for (const [k, v] of Object.entries(almacen)) {
    const p = m.pantallaDe(k);
    if (p === null || p === pid) out[k] = v;
  }
  return out;
}

/**
 * Vuelca al almacén lo que se calculó sobre «lo que cuenta» de pid (fórmulas, precargas, cascadas limpiadas y sus
 * marcas libres). Lo de otras pantallas no se toca: en `cuenta` está recalculado, no contestado acá.
 * @param {any} m @param {string} pid @param {Record<string, any>} cuenta @param {Record<string, any>} almacen
 */
export function alAlmacen(m, pid, cuenta, almacen) {
  for (const [k, v] of Object.entries(cuenta)) {
    const p = m.pantallaDe(k);
    if (p === null || p === pid) almacen[k] = v;
  }
  return almacen;
}

/**
 * C101 (P1): las respuestas del almacén que el camino actual (desde la primera pantalla, sin cortar por errores)
 * deja afuera. Nunca frena: con un error del motor no avisa.
 * @param {any} m @param {Record<string, any>} almacen @returns {string[]}
 */
export function fueraDelCamino(m, almacen) {
  try { return m.fueraDeRecorrido(almacen, m.recorrer(almacen, { validar: false }).visitadas); } catch { return []; }
}

/** Cuántas respuestas quedaron afuera con el cambio (las que no estaban afuera antes). @param {string[]} antes @param {string[]} despues */
export function nuevasFuera(antes, despues) {
  const a = new Set(antes);
  return despues.filter((k) => !a.has(k)).length;
}

/** Las respuestas sin las marcas internas del puesto. @param {Record<string, any>} r */
export function paraGuardar(r) {
  return Object.fromEntries(Object.entries(r).filter(([k, v]) => v !== undefined && !k.startsWith('__')));
}

/**
 * C48, R48.2: al cambiar la pregunta padre, las hijas en cascada cuya respuesta ya no corresponde
 * quedan sin responder. Devuelve las variables que se limpiaron.
 * @param {any} m @param {any[]} preguntas @param {Record<string, any>} r
 */
export function limpiarCascadas(m, preguntas, r) {
  const limpias = [];
  for (const q of preguntas) {
    // C98 (R98.6): lo contestado de una oculta no se toca (no se muestra, así que tampoco se corrige).
    if (q.oculta || !q.cascada_de || r[q.id] == null) continue;
    if (!m.opciones(q, r).some((/** @type {any} */ o) => o.codigo === String(r[q.id]))) { r[q.id] = null; limpias.push(q.id); }
  }
  return limpias;
}

/** El rótulo de la vuelta en curso (C38, R38.6): «Marca C (2 de 3)». @param {any} it */
export function rotuloVuelta(it) {
  return it && it.n ? `${it.texto} (${it.n} de ${it.de})` : '';
}
