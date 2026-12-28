// @ts-check
/**
 * C102 y C103: las reglas de la auditoría que corren en la consola, sin DOM (se prueban con node --test).
 *
 * La traducción de cada evento a palabras no está acá: la hace el servidor (invoke/dominio/auditoria.py, la única,
 * DI-227) y cada fila llega con su `grupo` (operativo o técnico) y `del_numero` (si es de una llamada al número
 * buscado). Acá solo se filtra lo que ya llegó: la búsqueda deja un solo `auditoria_consultada` y los filtros no
 * vuelven a pedir (DI-229).
 */

/** R102.5: el texto exacto del criterio, cuando el número no está en ningún caso del estudio. */
export const SIN_CASOS = 'Ese número no tiene casos ni llamadas en este estudio';

/**
 * @typedef {{grupo?: string, del_numero?: boolean}} FilaAuditoria
 * @typedef {{tecnicos?: boolean, soloNumero?: boolean}} FiltroLinea
 */

/**
 * R102.6: «Incluir técnicos» (apagada, solo los operativos) y «Solo este número» (solo los eventos de llamadas al
 * número buscado). Gemela de `visible` en invoke/dominio/auditoria.py: la descarga aplica la misma regla.
 * @template {FilaAuditoria} T
 * @param {T[]} filas @param {FiltroLinea} [filtro]
 * @returns {T[]}
 */
export function filasVisibles(filas, { tecnicos = false, soloNumero = false } = {}) {
  return (filas || []).filter((f) => (tecnicos || f.grupo === 'operativo') && (!soloNumero || !!f.del_numero));
}

/**
 * R102.7: el cuerpo de la descarga de lo que se está viendo. El servidor rehace la consulta con el teléfono (o el
 * caso, si se abrió por caso) y aplica los mismos filtros: no se manda ninguna fila.
 * @param {{telefono?: string|null, casos?: {caso_id: number}[]}} r la respuesta de la búsqueda
 * @param {{caso: number|'todos', tecnicos?: boolean, soloNumero?: boolean}} o
 */
export function pedidoDescargaCaso(r, o) {
  const conNumero = !!(r.telefono && String(r.telefono).trim());
  return {
    ...(conNumero ? { telefono: r.telefono } : { caso_id: r.casos?.[0]?.caso_id ?? null }),
    caso: o.caso,
    tecnicos: !!o.tecnicos,
    // Abierta por caso no hay número buscado: el filtro no aplica.
    solo_numero: conNumero && !!o.soloNumero,
  };
}

/**
 * El estado del caso en el listado de varios casos, con el motivo si está cerrado.
 * @param {{estado?: string|null, motivo_cierre?: string|null}} c
 */
export function textoEstadoCaso(c) {
  if (!c.estado) return '—';
  return c.motivo_cierre ? `${c.estado} (${String(c.motivo_cierre).replace(/_/g, ' ')})` : c.estado;
}

/**
 * Por qué aparece el caso: el número está en su muestra, se lo llamó desde el caso, o las dos.
 * @param {{por_muestra?: boolean, por_llamada?: boolean}} c
 */
export function textoPorQue(c) {
  if (c.por_muestra && c.por_llamada) return 'en la muestra y llamado';
  if (c.por_muestra) return 'en la muestra';
  if (c.por_llamada) return 'llamado desde el caso';
  return '';
}

/**
 * Cuántos eventos se ven de cuántos.
 * @param {number} vistos @param {number} total
 */
export function textoCuantos(vistos, total) {
  const ev = (/** @type {number} */ n) => `${n} ${n === 1 ? 'evento' : 'eventos'}`;
  return vistos === total ? ev(total) : `${vistos} de ${ev(total)}`;
}
