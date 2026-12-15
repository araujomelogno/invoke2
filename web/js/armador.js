// @ts-check
/**
 * El armador visual de condiciones (C14): el mismo componente en los cinco lugares que aceptan una
 * condición (mostrar si de bloque, pantalla y pregunta; flujo; validaciones) y en las cuotas. La
 * lógica —modelo, ida y vuelta al JSON, lectura en castellano— está en condiciones.js.
 *
 * Lo que el armador no puede representar (una fórmula, un `si`) se muestra como JSON en solo
 * lectura, con la opción de editarlo como texto. El JSON de una condición armada se ve con «Ver
 * JSON»; no se muestra por defecto.
 */
import { $, $$, esc, modal } from './comun.js';
import {
  COMPARADORES, OPERADORES_POR_TIPO, aArbol, buscarOperando, condicionNueva, desdeArbol, filtrarOperandos,
  grupoVacio, incompletas, leer, momento, nombreRef, valoresIniciales,
} from './condiciones.js';

/** @typedef {import('./condiciones.js').Grupo} Grupo @typedef {import('./condiciones.js').Cond} Cond
 *  @typedef {import('./condiciones.js').Operando} Operando */

const ETIQUETA_OP = Object.fromEntries(Object.values(OPERADORES_POR_TIPO).flat().map((x) => [x.op, x.etiqueta]));
const CON_CASILLAS = ['in', 'nin', 'contiene', 'ncontiene'];
/** @type {Record<string, string>} */
const TIPO_ETQ = { categorica: 'categórica', numerica: 'numérica', multiple: 'múltiple', texto: 'texto', ranking: 'ranking', rama: 'rama A/B' };
const ORIGEN = { pregunta: 'Preguntas', guia: 'Propiedades de guía', reservada: 'Columnas reservadas de la guía' };

/**
 * Monta un armador en `caja`.
 * @param {HTMLElement} caja
 * @param {{expr: unknown, operandos: Operando[], cuota?: boolean, alCambiar?: (expr: unknown) => void, vacio?: string}} o
 * @returns {{valor: () => {ok: true, expr: unknown} | {ok: false, error: string}, borrador: () => unknown}}
 */
export function montarArmador(caja, o) {
  const original = o.expr;
  const st = {
    /** @type {Grupo|null} */ modelo: desdeArbol(o.expr),
    texto: /** @type {string|null} */ (null),
    verJson: false,
  };
  caja.classList.add('armador');

  /** @param {string} ruta @returns {any} */
  const nodo = (ruta) => {
    /** @type {any} */ let n = st.modelo;
    for (const i of ruta ? ruta.split('.') : []) n = n.hijos[Number(i)];
    return n;
  };
  /** @param {string} ruta */
  const padre = (ruta) => { const p = ruta.split('.'); const i = Number(p.pop()); return { g: nodo(p.join('.')), i }; };

  const actual = () => (st.modelo ? aArbol(st.modelo) : original);
  const avisar = () => o.alCambiar?.(actual());

  function pintar() {
    if (st.texto !== null) {
      caja.innerHTML = `<textarea class="finput json-area" data-arm="texto" style="min-height:90px !important">${esc(st.texto)}</textarea>
        <div class="row mt"><button type="button" class="btn btn-outline btn-sm" data-arm="al-armador">Volver al armador</button>
        <span class="field-hint" data-arm="error-texto"></span></div>`;
      return;
    }
    if (!st.modelo) {
      caja.innerHTML = `<div class="field-hint">El armador no puede mostrar esta condición: está escrita a mano (por ejemplo, con una fórmula).</div>
        <pre class="arm-json">${esc(JSON.stringify(original, null, 1))}</pre>
        <button type="button" class="btn btn-outline btn-sm" data-arm="editar-texto">Editar como texto</button>`;
      return;
    }
    const expr = aArbol(st.modelo);
    caja.innerHTML = grupoHtml(st.modelo, '') +
      `<div class="arm-lectura" data-arm="lectura"></div>
       <div class="row arm-pie">${o.cuota ? '<span class="arm-momento" data-arm="momento"></span>' : ''}
         <button type="button" class="btn btn-ghost btn-sm" data-arm="ver-json">${st.verJson ? 'Ocultar JSON' : 'Ver JSON'}</button></div>
       ${st.verJson ? `<pre class="arm-json">${esc(JSON.stringify(expr, null, 1) ?? 'null')}</pre>
         <button type="button" class="btn btn-outline btn-sm" data-arm="editar-texto">Editar como texto</button>` : ''}`;
    refrescar();
  }

  /** La lectura en castellano y, en una cuota, dónde se controla; sin volver a pintar los campos. */
  function refrescar() {
    if (!st.modelo) return;
    const l = $('[data-arm=lectura]', caja);
    if (l) l.innerHTML = st.modelo.hijos.length ? leer(st.modelo, o.operandos, { html: true }) : esc(o.vacio ?? 'Sin condición: siempre.');
    const m = $('[data-arm=momento]', caja);
    if (m) {
      m.innerHTML = !st.modelo.hijos.length ? '' : momento(aArbol(st.modelo)) === 'pool'
        ? '🧭 Se controla <b>antes de discar</b>: cuando se llena, los casos que la cumplen salen del pool.'
        : '🗣️ Esta cuota se controla <b>durante la entrevista</b>: cuando se llena, quien la cumple termina como «Fuera de cuota». No saca a nadie del pool.';
    }
    const j = $('.arm-json', caja);
    if (j && st.verJson) j.textContent = JSON.stringify(aArbol(st.modelo), null, 1) ?? 'null';
    avisar();
  }

  /** @param {Grupo} g @param {string} ruta @returns {string} */
  function grupoHtml(g, ruta) {
    const hijos = g.hijos.map((h, i) => {
      const r = ruta === '' ? String(i) : `${ruta}.${i}`;
      return h.tipo === 'grupo' ? grupoHtml(h, r) : condHtml(h, r);
    }).join('');
    return `<div class="arm-grupo${g.negado ? ' arm-neg' : ''}${ruta === '' ? ' arm-raiz' : ''}" data-ruta="${ruta}">
      <div class="arm-cab"><select class="fselect" data-arm="conector" data-ruta="${ruta}" aria-label="Cómo se combinan">
        <option value="and" ${g.conector === 'and' ? 'selected' : ''}>Se cumplen todas (Y)</option>
        <option value="or" ${g.conector === 'or' ? 'selected' : ''}>Se cumple alguna (O)</option></select>
        <label class="check-inline"><input type="checkbox" data-arm="negar" data-ruta="${ruta}" ${g.negado ? 'checked' : ''} /> Negar (NO)</label>
        ${ruta !== '' ? `<button type="button" class="btn btn-ghost btn-sm arm-quitar" data-arm="quitar" data-ruta="${ruta}" title="Quitar el grupo">× grupo</button>` : ''}</div>
      <div class="arm-hijos">${hijos || (ruta === '' ? '' : '<div class="muted small">Grupo vacío: agregale una condición.</div>')}</div>
      <div class="arm-acc"><button type="button" class="btn btn-outline btn-sm" data-arm="mas-cond" data-ruta="${ruta}">+ Condición</button>
        <button type="button" class="btn btn-outline btn-sm" data-arm="mas-grupo" data-ruta="${ruta}">+ Grupo</button></div></div>`;
  }

  /** @param {Cond} c @param {string} ruta @returns {string} */
  function condHtml(c, ruta) {
    const opd = buscarOperando(o.operandos, c.operando);
    const nombre = opd ? opd.etiqueta : nombreRef(c.operando);
    const tipo = opd?.tipo ?? 'texto';
    const ops = OPERADORES_POR_TIPO[tipo].slice();
    if (!ops.some((x) => x.op === c.op)) ops.push({ op: c.op, etiqueta: ETIQUETA_OP[c.op] ?? c.op });
    const d = `data-ruta="${ruta}"`;
    return `<div class="arm-cond${opd ? '' : ' arm-huerfana'}" ${d}>
      <button type="button" class="btn btn-outline btn-sm arm-operando" data-arm="operando" ${d} title="${opd ? 'Cambiar el operando' : 'Ya no existe en el cuestionario ni en el catálogo'}">${esc(nombre)} ▾</button>
      <select class="fselect arm-op" data-arm="op" ${d} aria-label="Operador">${ops.map((x) =>
        `<option value="${x.op}" ${x.op === c.op ? 'selected' : ''}>${esc(x.etiqueta)}</option>`).join('')}</select>
      ${valorHtml(c, opd, d)}
      <button type="button" class="btn btn-ghost btn-sm arm-quitar" data-arm="quitar" ${d} title="Quitar la condición">×</button></div>`;
  }

  /** @param {Cond} c @param {Operando|undefined} opd @param {string} d */
  function valorHtml(c, opd, d) {
    const v = c.valores ?? [];
    const num = (/** @type {any} */ x, i, ph = '') => `<input type="number" step="any" class="arm-num" data-arm="valor" data-i="${i}" ${d} value="${esc(x ?? '')}" placeholder="${ph}" />`;
    if (c.op === 'vacio') return '';
    /** La opción de un ranking o la rama: un selector con las de la pregunta. @param {number} i */
    const selector = (i) => {
      const ops = opd?.opciones ?? [];
      const conocido = ops.some((p) => String(p.valor) === String(v[i]));
      return `<select class="fselect arm-valor" data-arm="valor" data-i="${i}" ${d}>${conocido ? '' : `<option value="${esc(v[i] ?? '')}" selected>${esc(v[i] ?? '')}${v[i] == null ? '' : ' ⚠'}</option>`}${
        ops.map((p) => `<option value="${esc(p.valor)}" ${String(p.valor) === String(v[i]) ? 'selected' : ''}>${esc(p.etiqueta)}</option>`).join('')}</select>`;
    };
    if (c.op === 'rama') return selector(0);
    if (c.op === 'en_posicion' || c.op === 'entre_primeras') return `${selector(0)}<span class="muted">${c.op === 'en_posicion' ? 'en la' : 'entre las'}</span>${num(v[1], 1, 'k')}`;
    if (c.op === 'entre') return `${num(v[0], 0, 'desde')}<span class="muted">y</span>${num(v[1], 1, 'hasta')}`;
    if (c.op === 'cantidad') {
      return `<select class="fselect arm-op" data-arm="cmp" ${d}>${COMPARADORES.map(([k, s]) => `<option value="${k}" ${k === (c.cmp ?? '>=') ? 'selected' : ''}>${s}</option>`).join('')}</select>${num(v[0], 0)}`;
    }
    if (CON_CASILLAS.includes(c.op)) {
      if (opd?.opciones?.length) {
        const marcados = new Set(v.map(String));
        const extra = v.filter((x) => !opd.opciones.some((p) => String(p.valor) === String(x)));
        return `<div class="arm-casillas">${opd.opciones.map((p) => `<label class="check-inline"><input type="checkbox" data-arm="casilla" ${d}
          value="${esc(p.valor)}" ${marcados.has(String(p.valor)) ? 'checked' : ''} /> ${esc(p.etiqueta)}</label>`).join('')}${extra.map((x) =>
          `<label class="check-inline" title="No es una opción vigente"><input type="checkbox" data-arm="casilla" ${d} value="${esc(x)}" checked /> ${esc(x)} ⚠</label>`).join('')}</div>`;
      }
      return `<input type="text" class="arm-texto" data-arm="lista" ${d} value="${esc(v.join(', '))}" placeholder="valores separados por coma" />`;
    }
    if (opd?.opciones?.length && ['==', '!='].includes(c.op)) {
      const conocido = opd.opciones.some((p) => String(p.valor) === String(v[0]));
      return `<select class="fselect arm-valor" data-arm="valor" data-i="0" ${d}>${conocido ? '' : `<option value="${esc(v[0] ?? '')}" selected>${esc(v[0] ?? '')} ⚠</option>`}${
        opd.opciones.map((p) => `<option value="${esc(p.valor)}" ${String(p.valor) === String(v[0]) ? 'selected' : ''}>${esc(p.etiqueta)}</option>`).join('')}</select>`;
    }
    if (opd?.tipo === 'numerica' || ['<', '<=', '>', '>='].includes(c.op)) return num(v[0], 0);
    return `<input type="text" class="arm-texto" data-arm="valor" data-i="0" ${d} value="${esc(v[0] ?? '')}" />`;
  }

  /** @param {Cond} c @param {string} crudo @param {number} [i] el lugar del valor */
  const convertir = (c, crudo, i = 0) => {
    const opd = buscarOperando(o.operandos, c.operando);
    const posicion = ['en_posicion', 'entre_primeras'].includes(c.op);
    if (posicion && i === 0) return crudo;
    const numerico = posicion || opd?.tipo === 'numerica' || ['entre', 'cantidad', '<', '<=', '>', '>='].includes(c.op);
    if (!numerico) return crudo;
    if (crudo.trim() === '') return null;
    const n = Number(crudo);
    return Number.isFinite(n) ? n : null;
  };

  /** Elegí un operando: las preguntas, el catálogo y las reservadas, con buscador. @returns {Promise<Operando|null>} */
  function elegirOperando() {
    const fila = (/** @type {Operando} */ x, /** @type {number} */ i) => `<button type="button" class="item-ref" data-i="${i}"><b>${esc(x.etiqueta)}</b>
      <span class="kbd">${esc('guia' in x.ref ? `guia.${x.ref.guia}` : nombreRef(x.ref))}</span><span class="muted small">${esc(TIPO_ETQ[x.tipo] ?? 'texto')}${
        x.opciones.length ? ` · ${esc(x.opciones.slice(0, 5).map((p) => p.etiqueta).join(', '))}` : ''}</span></button>`;
    return modal({ titulo: 'Elegí qué se compara', ancho: 600, cuerpo: `<input type="search" id="buscar-operando" placeholder="Buscar pregunta o propiedad" />
      <div class="lista-ref" id="lista-operandos"></div>` }, (m, cerrar) => {
      const lista = $('#lista-operandos', m);
      const pintarLista = () => {
        const hay = filtrarOperandos(o.operandos, $('#buscar-operando', m).value);
        lista.innerHTML = /** @type {const} */ (['pregunta', 'guia', 'reservada']).map((k) => {
          const xs = hay.filter((x) => x.origen === k);
          return xs.length ? `<div class="arm-origen">${ORIGEN[k]}</div>${xs.map((x) => fila(x, o.operandos.indexOf(x))).join('')}` : '';
        }).join('') || '<div class="muted small">Nada coincide.</div>';
        $$('[data-i]', lista).forEach((b) => { b.onclick = () => cerrar(o.operandos[Number(b.dataset.i)]); });
      };
      $('#buscar-operando', m).oninput = pintarLista;
      $('#buscar-operando', m).onkeydown = (/** @type {KeyboardEvent} */ e) => { if (e.key === 'Enter') /** @type {HTMLElement|null} */ ($('[data-i]', lista))?.click(); };
      pintarLista();
      $('#buscar-operando', m).focus();
    });
  }

  caja.addEventListener('click', async (ev) => {
    const b = /** @type {HTMLElement} */ (ev.target).closest('[data-arm]');
    if (!b || !(b instanceof HTMLButtonElement)) return;
    const acc = b.dataset.arm, ruta = b.dataset.ruta ?? '';
    if (acc === 'mas-cond' || acc === 'operando') {
      const x = await elegirOperando();
      if (!x) return;
      if (acc === 'mas-cond') nodo(ruta).hijos.push(condicionNueva(x));
      else { const { g, i } = padre(ruta); g.hijos[i] = condicionNueva(x); }
    } else if (acc === 'mas-grupo') {
      nodo(ruta).hijos.push({ ...grupoVacio(), conector: nodo(ruta).conector === 'and' ? 'or' : 'and' });
    } else if (acc === 'quitar') {
      const { g, i } = padre(ruta); g.hijos.splice(i, 1);
    } else if (acc === 'ver-json') {
      st.verJson = !st.verJson;
    } else if (acc === 'editar-texto') {
      st.texto = JSON.stringify(actual(), null, 1) ?? '';
    } else if (acc === 'al-armador') {
      let e;
      try { e = JSON.parse(/** @type {HTMLTextAreaElement} */ ($('[data-arm=texto]', caja)).value || 'null'); } catch {
        $('[data-arm=error-texto]', caja).textContent = 'No es JSON válido.'; return;
      }
      const m = desdeArbol(e);
      if (!m) { $('[data-arm=error-texto]', caja).textContent = 'El armador no puede representar esta condición: queda como texto.'; return; }
      st.modelo = m; st.texto = null;
    } else return;
    pintar();
  });

  caja.addEventListener('change', (ev) => {
    const t = /** @type {HTMLInputElement} */ (ev.target);
    const acc = t.dataset.arm, ruta = t.dataset.ruta ?? '';
    if (!acc || !st.modelo) return;
    if (acc === 'conector') { nodo(ruta).conector = t.value; refrescar(); return; }
    if (acc === 'negar') { nodo(ruta).negado = t.checked; t.closest('.arm-grupo')?.classList.toggle('arm-neg', t.checked); refrescar(); return; }
    /** @type {Cond} */ const c = nodo(ruta);
    if (acc === 'op') {
      c.op = t.value;
      c.valores = valoresIniciales(buscarOperando(o.operandos, c.operando), c.op);
      if (c.op === 'cantidad') c.cmp = '>='; else delete c.cmp;
      pintar();
    } else if (acc === 'cmp') { c.cmp = t.value; refrescar(); }
    else if (acc === 'casilla') {
      c.valores = $$(`[data-arm=casilla][data-ruta="${ruta}"]`, caja).filter((x) => x.checked).map((x) => x.value);
      refrescar();
    } else if (acc === 'valor' && t.tagName === 'SELECT') { c.valores[Number(t.dataset.i)] = t.value; refrescar(); }
  });

  caja.addEventListener('input', (ev) => {
    const t = /** @type {HTMLInputElement} */ (ev.target);
    const acc = t.dataset.arm, ruta = t.dataset.ruta ?? '';
    if (acc === 'texto') { st.texto = t.value; return; }
    if (!st.modelo || !acc || t.tagName === 'SELECT') return;
    /** @type {Cond} */ const c = nodo(ruta);
    if (acc === 'valor') c.valores[Number(t.dataset.i)] = convertir(c, t.value, Number(t.dataset.i));
    else if (acc === 'lista') c.valores = t.value.split(',').map((x) => x.trim()).filter(Boolean).map((x) => convertir(c, x));
    else return;
    refrescar();
  });

  pintar();
  return {
    /** Lo que hay ahora, aunque esté incompleto: para no perderlo al volver a pintar el formulario. */
    borrador() {
      if (st.texto !== null) { try { return JSON.parse(st.texto); } catch { return original; } }
      return actual() ?? undefined;
    },
    valor() {
      if (st.texto !== null) {
        const txt = /** @type {HTMLTextAreaElement} */ ($('[data-arm=texto]', caja)).value.trim();
        if (!txt) return { ok: true, expr: undefined };
        try { return { ok: true, expr: JSON.parse(txt) }; } catch { return { ok: false, error: 'la condición escrita como texto no es JSON válido' }; }
      }
      if (!st.modelo) return { ok: true, expr: original };
      const faltan = incompletas(st.modelo);
      if (faltan.length) return { ok: false, error: faltan.join('; ') };
      return { ok: true, expr: aArbol(st.modelo) ?? undefined };
    },
  };
}
