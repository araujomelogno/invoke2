// @ts-check
/**
 * C107, R107.1: la pantalla «Tipos de pausa» de Administración, sin DOM (se prueba con node --test).
 *
 * La regla vive en la base (0052): solo la administración crea, edita y desactiva; cada cambio queda como hecho, con
 * quién. Acá, los textos de la lista y del historial y el cuerpo del pedido. Los tipos del sistema (Inactividad y No
 * atendió) se ven y no se editan ni se ofrecen. No hay borrar: un tipo usado no se borra, se desactiva.
 */

/** «Sí» / «No», como en la tabla del pedido. @param {boolean} cuenta */
export const textoCuenta = (cuenta) => (cuenta ? 'Sí' : 'No');

/** «30 min» o «—» (sin máximo). @param {number|null|undefined} min */
export const textoMaximo = (min) => (min ? `${min} min` : '—');

/** El estado en la lista: del sistema, se ofrece o desactivado. @param {{sistema: boolean, activo: boolean}} t */
export function textoEstadoTipo(t) {
  if (t.sistema) return 'del sistema';
  return t.activo ? 'se ofrece' : 'desactivado';
}

const ACCIONES = /** @type {Record<string, string>} */ ({ creado: 'Creado', editado: 'Editado', desactivado: 'Desactivado',
  reactivado: 'Reactivado' });

/**
 * Una línea del historial: qué pasó, con qué valores y quién (lo de arranque, sin quién).
 * @param {{accion: string, nombre: string, activo: boolean, cuenta_trabajadas: boolean, minutos_maximos: number|null,
 *   orden: number, quien: string|null}} h
 */
export function textoHistorial(h) {
  const que = `${ACCIONES[h.accion] || h.accion}: «${h.nombre}», ${h.cuenta_trabajadas ? 'cuenta' : 'no cuenta'} como horas trabajadas, `
    + `${h.minutos_maximos ? `máximo ${h.minutos_maximos} min` : 'sin máximo'}, orden ${h.orden}${h.activo ? '' : ', desactivado'}`;
  return `${que} · ${h.quien || 'de arranque'}`;
}

/**
 * El cuerpo de POST /api/tipos-pausa o PUT /api/tipos-pausa/{id}, desde el formulario, o el error a mostrar.
 * @param {{nombre: string, cuenta: boolean, activo: boolean, minutos: string, orden: string}} f
 * @returns {{cuerpo?: {nombre: string, cuenta_trabajadas: boolean, activo: boolean, minutos_maximos: number|null, orden?: number}, error?: string}}
 */
export function cuerpoTipo(f) {
  const nombre = (f.nombre || '').trim();
  if (!nombre) return { error: 'El tipo de pausa necesita un nombre.' };
  if (nombre.length > 40) return { error: 'El nombre tiene hasta 40 caracteres.' };
  const m = (f.minutos || '').trim();
  if (m && !/^\d+$/.test(m)) return { error: 'Los minutos máximos son un número entero, o vacío.' };
  const minutos = m ? Number(m) : null;
  if (minutos != null && (minutos < 1 || minutos > 1440)) return { error: 'Los minutos máximos van de 1 a 1440, o vacío.' };
  const o = (f.orden || '').trim();
  if (o && !/^\d+$/.test(o)) return { error: 'El orden es un número entero desde 0.' };
  /** @type {{nombre: string, cuenta_trabajadas: boolean, activo: boolean, minutos_maximos: number|null, orden?: number}} */
  const cuerpo = { nombre, cuenta_trabajadas: !!f.cuenta, activo: !!f.activo, minutos_maximos: minutos };
  if (o) cuerpo.orden = Number(o);
  return { cuerpo };
}
