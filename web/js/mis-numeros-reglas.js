// @ts-check
/**
 * C54: las reglas de «Mis números» sin DOM (rangos, textos, la tabla), para probarlas con node
 * (tests/js/c54_c59.test.mjs). La ventana está en mis-numeros.js.
 */

/** @param {unknown} s */
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => /** @type {Record<string,string>} */ ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

export const MAX_DIAS = 92;

/** @param {Date} d */
const iso = (d) => d.toISOString().slice(0, 10);

/**
 * El día de hoy en una zona horaria, como AAAA-MM-DD.
 * @param {Date} ahora @param {string} [zona]
 */
export function hoyEn(ahora, zona) {
  return new Intl.DateTimeFormat('en-CA', { timeZone: zona || undefined, year: 'numeric', month: '2-digit', day: '2-digit' }).format(ahora);
}

/** @param {string} dia @param {number} n */
export function sumarDias(dia, n) {
  const d = new Date(`${dia}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return iso(d);
}

/**
 * R54.2: los atajos. Las fechas son días de campo; el servidor las cuenta en la zona de cada estudio.
 * @param {'hoy' | 'ayer' | 'semana' | 'mes'} atajo @param {string} hoy
 * @returns {{desde: string, hasta: string}}
 */
export function rangoAtajo(atajo, hoy) {
  if (atajo === 'ayer') { const a = sumarDias(hoy, -1); return { desde: a, hasta: a }; }
  if (atajo === 'semana') return { desde: sumarDias(hoy, -6), hasta: hoy };
  if (atajo === 'mes') return { desde: `${hoy.slice(0, 8)}01`, hasta: hoy };
  return { desde: hoy, hasta: hoy };
}

/** R54.2: un rango libre de hasta 92 días. Devuelve el problema, o '' si está bien. @param {string} desde @param {string} hasta */
export function problemaRango(desde, hasta) {
  if (!desde || !hasta) return 'Elegí las dos fechas.';
  if (hasta < desde) return 'La fecha final es anterior a la inicial.';
  const dias = Math.round((Date.parse(`${hasta}T00:00:00Z`) - Date.parse(`${desde}T00:00:00Z`)) / 86_400_000) + 1;
  return dias > MAX_DIAS ? `El rango es de hasta ${MAX_DIAS} días.` : '';
}

/** R54.3: «—» sin horas de sesión, como el tablero. @param {number | null | undefined} v */
export function tasa(v) {
  return v === null || v === undefined ? '—' : String(v).replace('.', ',');
}

/** @param {number | string} h */
const horas = (h) => Number(h).toFixed(2).replace('.', ',');

/** R54.1: por qué el acceso está apagado, o '' si se puede abrir. @param {{caso: any, llamada: any}} s */
export function porQueApagado(s) {
  if (s.llamada) return 'Con una llamada en curso no se abren tus números.';
  if (s.caso) return 'Terminá el caso que tenés abierto para ver tus números.';
  return '';
}

/**
 * El cuerpo de la ventana con los datos de la API. C62: con `o.de` (el nombre del encuestador) es la
 * misma tabla vista por el supervisor desde la tarjeta de la sala, en tercera persona y, con `o.sala`,
 * con el promedio de la sala en el turno al lado (R62.4).
 * @param {any} d @param {{de?: string, sala?: any}} [o]
 */
export function htmlNumeros(d, o = {}) {
  const otro = Boolean(o.de);
  const filas = d.estudios.map((/** @type {any} */ f) => `<tr><td>${esc(f.nombre)} <span class="small muted">${esc(f.codigo)}</span></td>
    <td class="num">${f.completas}</td><td class="num">${horas(f.horas_sesion)}</td><td class="num">${tasa(f.completas_por_hora)}</td></tr>`).join('');
  const t = d.total;
  const s = o.sala;
  const filaSala = s ? (s.encuestadores
    ? `<tr class="fila-sala"><td>Promedio de la sala <span class="small muted">${s.encuestadores} ${s.encuestadores === 1 ? 'encuestador' : 'encuestadores'} hoy</span></td>
      <td class="num">${String(s.completas).replace('.', ',')}</td><td class="num">${horas(s.horas_sesion)}</td><td class="num">${tasa(s.completas_por_hora)}</td></tr>`
    : '<tr class="fila-sala"><td colspan="4" class="small muted">Nadie trabajó hoy en este estudio: no hay promedio de la sala.</td></tr>') : '';
  const rend = d.estudios.length
    ? `<table class="tbl"><thead><tr><th>Estudio</th><th class="num">Completas</th><th class="num">Horas de sesión</th><th class="num">Completas por hora</th></tr></thead>
      <tbody>${filas}<tr class="fila-total"><td><b>Total</b></td><td class="num"><b>${t.completas}</b></td><td class="num"><b>${horas(t.horas_sesion)}</b></td><td class="num"><b>${tasa(t.completas_por_hora)}</b></td></tr>${filaSala}</tbody></table>`
    : `<div class="empty-state">${otro ? `${esc(o.de)} todavía no trabajó hoy en este estudio.` : 'No trabajaste en ese rango.'}</div>`;
  const tel = d.telefono.length
    ? `<table class="tbl"><thead><tr><th>Resultado de la línea</th><th class="num">${otro ? 'Las puso el encuestador' : 'Las puse yo'}</th><th class="num">Las puso el sistema</th><th class="num">Total</th></tr></thead><tbody>
      ${d.telefono.map((/** @type {any} */ f) => `<tr><td>${esc(f.etiqueta || String(f.codigo))}</td><td class="num">${f.encuestador}</td><td class="num">${f.sistema}</td><td class="num">${f.total}</td></tr>`).join('')}</tbody></table>`
    : '<div class="small muted">Sin llamadas clasificadas.</div>';
  const enc = d.encuesta.length
    ? `<table class="tbl"><thead><tr><th>Resultado de la encuesta</th><th class="num">Llamadas</th></tr></thead><tbody>
      ${d.encuesta.map((/** @type {any} */ f) => `<tr><td>${esc(f.etiqueta || String(f.codigo))}</td><td class="num">${f.total}</td></tr>`).join('')}</tbody></table>`
    : '<div class="small muted">Ninguna llamada llegó a la encuesta.</div>';
  const adm = d.administrativas ? `<p class="small muted">Además, ${d.administrativas} llamada${d.administrativas === 1 ? '' : 's'} administrativa${d.administrativas === 1 ? '' : 's'}.</p>` : '';
  return `${rend}<p class="small muted mt">Completas, horas y completas por hora van juntas: ninguna sola dice ${otro ? 'cómo trabajó' : 'cómo trabajaste'}.</p>
    <h4 class="mt">${otro ? 'Sus llamadas, por cómo las clasificó' : 'Mis llamadas, por cómo las clasifiqué'}</h4>${tel}<div class="mt">${enc}</div>${adm}`;
}
