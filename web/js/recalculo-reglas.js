// @ts-check
/**
 * C100 (specs/INVOKE 2 — C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md): lo que la
 * administración muestra del recálculo, sin DOM, para probarlo con node --test.
 *
 * - R100.2: el aviso antes de guardar (las cuentas las hace la base, con la misma función que la corrida; acá solo
 *   se arman las filas).
 * - P1: la línea de estado junto a Guardar («Recalculando: 4.200 de 12.000 casos» / «Recalculado el 25/12 a las
 *   14:32 por …: 1.240 reprogramados, 35 cerrados, 12 reabiertos») y el bloque de Observabilidad con Reintentar.
 */
import { escapar as esc } from './formato.js';

/** P1: cada cuánto se vuelve a mirar el estado mientras el recálculo está pendiente o corriendo. */
export const CONSULTA_MS = 3000;

/** Con separador de miles, como en la pantalla (es-UY): 12.000. @param {number|null|undefined} n */
export const numero = (n) => String(Math.trunc(Number(n) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, '.');

/** @param {number} n @param {string} uno @param {string} varios */
const plural = (n, uno, varios) => `${numero(n)} ${n === 1 ? uno : varios}`;

/** @param {Record<string, number>|null|undefined} o */
const suma = (o) => Object.values(o || {}).reduce((a, b) => a + (Number(b) || 0), 0);

/**
 * R100.2: las filas del aviso, en el orden del criterio: reprogramados; cerrados por tope de intentos, de
 * disposición y de franjas; reabiertos por tope y por Fuera de Cuota; sacados de la pantalla; cerrados que no se
 * reabren por su suplente. Sin las que dan cero.
 * @param {any} t los `totales` del aviso
 * @returns {[string, number][]}
 */
export function filasConsecuencias(t) {
  if (!t) return [];
  const c = t.cerrado || {};
  const r = t.reabierto || {};
  /** @type {[string, number][]} */
  const filas = [
    ['Se reprograman', t.reprogramado],
    ['Se cierran por tope de intentos', c.tope_intentos],
    ['Se cierran por tope de disposición', c.tope_disposicion],
    ['Se cierran por tope de franjas', c.tope_franjas],
    ['Se reabren por tope', r.tope],
    ['Se reabren por Fuera de Cuota', r.fuera_de_cuota],
    ['Salen de la pantalla de un encuestador', t.sacado_de_pantalla],
    ['Cerrados que no se reabren porque ya activaron un suplente', t.no_reabre_suplente],
  ];
  return filas.filter(([, n]) => Number(n) > 0).map(([k, n]) => [k, Number(n)]);
}

/** Si el aviso tiene algo que mostrar: dispara y algún caso cambia. @param {any} c lo que devuelve …/consecuencias */
export const hayConsecuencias = (c) => !!c?.dispara && filasConsecuencias(c.totales).length > 0;

/** R100.2: el cuerpo del aviso. @param {any} c lo que devuelve …/consecuencias */
export function htmlConsecuencias(c) {
  const filas = filasConsecuencias(c.totales).map(([k, n]) => `<tr><td>${esc(k)}</td><td class="num">${esc(numero(n))}</td></tr>`).join('');
  return `<div class="alert alert-warn" id="recalculo-aviso">${esc(c.texto)}</div>
    <div class="table-wrap"><table id="recalculo-filas"><tbody>${filas}</tbody></table></div>
    <p class="small muted mt">Se calcula con la misma función que el recálculo, sobre los ${esc(numero(c.casos))} casos del estudio. `
    + 'El recálculo corre en segundo plano después de guardar: el pool y el discador siguen entregando mientras tanto. '
    + '«Volver» no guarda nada.</p>';
}

/** Mientras está pendiente o corriendo, la pantalla vuelve a mirar. @param {any} r */
export const enCurso = (r) => !!r && (r.estado === 'pendiente' || r.estado === 'corriendo');

/** «25/12 a las 14:32» en la zona del estudio. @param {string} t @param {string} [zona] */
export function cuando(t, zona) {
  const d = new Date(t);
  try {
    const dia = d.toLocaleDateString('es-UY', { timeZone: zona, day: '2-digit', month: '2-digit' });
    const hora = d.toLocaleTimeString('es-UY', { timeZone: zona, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    return `${dia} a las ${hora}`;
  } catch {
    return String(t);
  }
}

/**
 * P1: la línea de estado del recálculo junto a Guardar.
 * @param {any} r el último recálculo del estudio (`GET /api/estudios/{id}/recalculo`), o null
 * @param {string} [zona] la del estudio
 */
export function textoEstadoRecalculo(r, zona) {
  if (!r) return '';
  if (enCurso(r)) {
    const demora = r.trabado ? ' (demorado: se volvió a lanzar)' : '';
    return `Recalculando: ${numero(r.hechos)} de ${plural(r.total ?? 0, 'caso', 'casos')}${demora}`;
  }
  if (r.estado === 'fallido') {
    return `El recálculo del ${cuando(r.pedido_en, zona)} falló${r.error ? `: ${r.error}` : ''}. Se reintenta desde Observabilidad.`;
  }
  if (r.estado === 'abandonado') {
    return r.reemplazado_por
      ? `El recálculo del ${cuando(r.pedido_en, zona)} se reemplazó por uno más nuevo.`
      : `El recálculo del ${cuando(r.pedido_en, zona)} quedó sin terminar: el estudio se cerró.`;
  }
  const t = r.totales || {};
  const quien = r.pedido_por_nombre || r.pedido_por || 'sistema';
  return `Recalculado el ${cuando(r.terminado_en, zona)} por ${quien}: ${plural(t.reprogramado ?? 0, 'reprogramado', 'reprogramados')}, `
    + `${plural(suma(t.cerrado), 'cerrado', 'cerrados')}, ${plural(suma(t.reabierto), 'reabierto', 'reabiertos')}`;
}

/** P1: «2 min 5 s». @param {number|null|undefined} s */
export function duracion(s) {
  if (s == null) return '—';
  const n = Math.max(0, Math.round(s));
  return n < 60 ? `${n} s` : `${Math.floor(n / 60)} min ${n % 60} s`;
}

const ESTADOS = /** @type {Record<string, string>} */ ({
  pendiente: 'pendiente', corriendo: 'corriendo', terminado: 'terminado', abandonado: 'reemplazado', fallido: 'falló',
});

/**
 * P1, Observabilidad: la tabla de recálculos (últimas 24 h y los vivos o fallidos), con su duración, el error y el
 * botón Reintentar en los fallidos.
 * @param {any} b el bloque `recalculos` de `GET /api/observabilidad`
 * @param {string} zona
 */
export function htmlRecalculos(b, zona) {
  const filas = b.recalculos || [];
  if (!filas.length) return '<p class="small muted">Ningún recálculo en las últimas 24 h.</p>';
  return `<div class="table-wrap"><table id="obs-recalculos"><thead><tr><th>Estudio</th><th>Pedido</th><th>Por</th><th>Estado</th>
    <th class="num">Casos</th><th class="num">Duración</th><th>Error</th><th></th></tr></thead><tbody>${filas.map((/** @type {any} */ r) => `<tr data-recalculo="${esc(r.id)}">
      <td class="td-strong">${esc(r.estudio)}</td><td>${esc(cuando(r.pedido_en, zona))}</td><td>${esc(r.pedido_por_nombre || r.pedido_por)}</td>
      <td>${esc(ESTADOS[r.estado] || r.estado)}${r.trabado ? ' <span class="badge">trabado</span>' : ''}</td>
      <td class="num">${esc(numero(r.hechos))} / ${esc(numero(r.total))}</td><td class="num">${esc(duracion(r.duracion_s))}</td>
      <td class="small">${esc(r.error || '')}</td>
      <td>${r.estado === 'fallido' ? `<button class="btn btn-outline btn-sm" data-reintentar-recalculo="${esc(r.id)}">Reintentar</button>` : ''}</td></tr>`).join('')}
    </tbody></table></div>`;
}
