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

// ───────────────────────────── C103: auditoría de estudio ─────────────────────────────

/**
 * @typedef {{desde: string, hasta: string, encuestadores?: string[], categorias?: string[], elegidos?: string[],
 *   incluirTecnicos?: boolean, corte?: number|null}} FormularioAuditoria
 */

/** @param {string[]|undefined} xs */
const ordenados = (xs) => [...new Set((xs || []).map(String).filter((x) => x.trim()))].sort();

/**
 * R103.1: el cuerpo del resumen, la descarga y el pedido. Encuestadores vacío es todos; sin grupos ni tipos elegidos,
 * el servidor trae solo los operativos (o todo, con «Incluir técnicos»). El `corte` de la vista previa viaja al bajar
 * o pedir: el archivo trae exactamente lo que se vio (R103.2).
 * @param {FormularioAuditoria} f
 */
export function pedidoDeFormulario(f) {
  return {
    desde: f.desde,
    hasta: f.hasta,
    encuestadores: ordenados(f.encuestadores),
    categorias: ordenados(f.categorias),
    tipos: ordenados(f.elegidos),
    incluir_tecnicos: !!f.incluirTecnicos,
    ...(f.corte != null ? { corte: f.corte } : {}),
  };
}

/**
 * «Pedir de nuevo» en Mis descargas: el formulario armado con el filtro guardado de un pedido de auditoría. El
 * filtro guardado trae lo elegido (`categorias`, `elegidos`, `incluir_tecnicos`) además de la lista que usa la base;
 * el corte no se copia: un pedido nuevo cuenta lo que haya ahora.
 * @param {any} filtro
 * @returns {FormularioAuditoria}
 */
export function formularioDePedido(filtro) {
  const f = filtro || {};
  return {
    desde: f.desde,
    hasta: f.hasta,
    encuestadores: ordenados(f.encuestadores),
    categorias: ordenados(f.categorias),
    elegidos: ordenados(f.elegidos),
    incluirTecnicos: !!f.incluir_tecnicos,
    corte: null,
  };
}

/** DD/MM/AAAA de un AAAA-MM-DD, sin pasar por zonas horarias. @param {string} iso */
const ddmmaaaa = (iso) => String(iso || '').split('-').reverse().join('/');

/**
 * El filtro de una auditoría de estudio en una línea, para «Mis descargas» y la pantalla.
 * @param {any} f el filtro guardado o un pedido (`pedidoDeFormulario`)
 * @param {{encuestadores?: {uid: string, nombre: string}[]}} [op] para poner nombres en lugar de uids
 */
export function textoFiltroAuditoria(f, op = {}) {
  const partes = [f.desde === f.hasta ? `el ${ddmmaaaa(f.desde)}` : `del ${ddmmaaaa(f.desde)} al ${ddmmaaaa(f.hasta)}`];
  const quienes = ordenados(f.encuestadores).map((u) => (op.encuestadores || []).find((x) => x.uid === u)?.nombre || u);
  partes.push(!quienes.length ? 'todos los encuestadores'
    : quienes.length > 2 ? `${quienes.slice(0, 2).join(', ')} y ${quienes.length - 2} más` : quienes.join(' y '));
  const grupos = ordenados(f.categorias);
  // Guardado, lo elegido está en `elegidos` (`tipos` es la lista que usa la base); en un pedido, en `tipos`.
  const sueltos = ordenados(f.elegidos ?? f.tipos);
  if (!grupos.length && !sueltos.length) partes.push(f.incluir_tecnicos ? 'todos los eventos' : 'solo operativos');
  else {
    const que = [...grupos];
    if (sueltos.length) que.push(sueltos.length === 1 ? sueltos[0] : `${sueltos.length} tipos`);
    partes.push(que.join(', ') + (f.incluir_tecnicos ? ', con técnicos' : ''));
  }
  return partes.join(' · ');
}

/**
 * Cuántos eventos, con separador de miles: «1 evento», «857.142 eventos».
 * @param {number} n
 */
export function textoEventos(n) {
  return `${Number(n || 0).toLocaleString('es-UY')} ${n === 1 ? 'evento' : 'eventos'}`;
}
