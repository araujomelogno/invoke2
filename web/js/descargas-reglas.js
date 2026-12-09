// C20: reglas puras de la vista «Descargar grabaciones» (R20.1 a R20.4 de
// specs/INVOKE 2 — C17 a C20 números cortos, reservas de casos, desactivación y descarga.md).
// Sin DOM, para probarlas con node --test.

/** El límite del bucket, para avisar antes de pedir que el pedido va a venir en partes (R20.2). */
export const LIMITE_PARTE = 4 * 10 ** 9;

/** @param {number} n */
const dec = (n) => n.toLocaleString('es-UY', { maximumFractionDigits: n < 10 ? 1 : 0 });

/** Peso legible: 950 KB, 12 MB, 4,7 GB. @param {number | null | undefined} bytes */
export function tamano(bytes) {
  const b = Number(bytes || 0);
  if (b < 1e6) return `${dec(Math.max(b, 0) / 1e3)} KB`;
  if (b < 1e9) return `${dec(b / 1e6)} MB`;
  return `${dec(b / 1e9)} GB`;
}

/** Duración legible de un pedido: 45 min, 3 h 20 min. @param {number} segundos */
export function duracionTotal(segundos) {
  const m = Math.round((segundos || 0) / 60);
  if (m < 1) return segundos > 0 ? 'menos de un minuto' : '0 min';
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`;
}

/** AAAA-MM-DD de una fecha local. @param {Date} d */
export function isoLocal(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** El rango con que abre el formulario: la última semana, hoy incluido. @param {Date} hoy */
export function rangoPorDefecto(hoy) {
  const desde = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate() - 6);
  return { desde: isoLocal(desde), hasta: isoLocal(hoy) };
}

/** DD/MM/AAAA de un AAAA-MM-DD, sin pasar por zonas horarias. @param {string} iso */
const ddmm = (iso) => iso.split('-').reverse().join('/');

/**
 * El filtro en una línea, para «Mis descargas» (R20.2: el pedido se ve con su filtro).
 * @param {any} f el filtro guardado
 * @param {{ telefono?: any[], encuesta?: any[], encuestadores?: any[] }} [op] para poner nombres en lugar de códigos
 */
export function textoFiltro(f, op = {}) {
  const nombre = (/** @type {any[] | undefined} */ lista, /** @type {string} */ clave, /** @type {any} */ v) =>
    (lista || []).find((x) => String(x[clave]) === String(v));
  const partes = [f.desde === f.hasta ? `el ${ddmm(f.desde)}` : `del ${ddmm(f.desde)} al ${ddmm(f.hasta)}`];
  if (f.caso) partes.push(`caso ${f.caso}`);
  if (f.disp_tel?.length) partes.push(`teléfono ${f.disp_tel.map((/** @type {number} */ c) => nombre(op.telefono, 'codigo', c)?.etiqueta ? `${c} ${nombre(op.telefono, 'codigo', c).etiqueta}` : c).join(', ')}`);
  if (f.disp_enc?.length) partes.push(`encuesta ${f.disp_enc.map((/** @type {number} */ c) => nombre(op.encuesta, 'codigo', c)?.etiqueta ? `${c} ${nombre(op.encuesta, 'codigo', c).etiqueta}` : c).join(', ')}`);
  if (f.encuestadores?.length) {
    const ns = f.encuestadores.map((/** @type {string} */ u) => nombre(op.encuestadores, 'uid', u)?.nombre || u);
    partes.push(ns.length > 2 ? `${ns.slice(0, 2).join(', ')} y ${ns.length - 2} más` : ns.join(' y '));
  }
  if (f.numero_llamado) partes.push(`llamado al ${f.numero_llamado}`);
  if (f.numero_original) partes.push(`número original ${f.numero_original}`);
  return partes.join(' · ');
}

/**
 * Estado de un pedido para la lista (R20.2 y R20.4).
 * @param {any} d @param {Date} ahora
 * @returns {{ clave: string, texto: string, clase: string }} clave: en_cola, armando, lista, vencida o fallo
 */
export function estadoPedido(d, ahora) {
  if (d.estado === 'lista' && (d.vencida || (d.vence_en && new Date(d.vence_en) <= ahora))) {
    return { clave: 'vencida', texto: 'vencida', clase: 'badge-off' };
  }
  return ({
    en_cola: { clave: 'en_cola', texto: 'en cola', clase: 'badge-off' },
    armando: { clave: 'armando', texto: `armando · ${d.progreso || 0} %`, clase: 'badge-warn' },
    lista: { clave: 'lista', texto: 'lista', clase: 'badge-ok' },
    fallo: { clave: 'fallo', texto: 'falló', clase: 'badge-err' },
  })[/** @type {'en_cola'} */ (d.estado)] || { clave: String(d.estado), texto: String(d.estado), clase: 'badge-off' };
}

/** Si hay algo moviéndose, la lista se mira más seguido. @param {any[]} pedidos */
export const hayEnCurso = (pedidos) => pedidos.some((d) => d.estado === 'en_cola' || d.estado === 'armando');

/**
 * R20.1: lo que se dice antes de confirmar sobre las llamadas sin grabación.
 * @param {{ sin_grabar: number, por_subir: number, modo_discado: string, muestreo_grabacion: number }} r
 */
export function avisoSinGrabacion(r) {
  const avisos = [];
  if (r.sin_grabar) {
    const pct = Math.round((r.muestreo_grabacion || 0) * 100);
    avisos.push(`${r.sin_grabar} ${r.sin_grabar === 1 ? 'llamada del filtro no se grabó' : 'llamadas del filtro no se grabaron'}` +
      (r.modo_discado !== 'preview' ? `: las que origina el discador se graban por muestreo (${pct} % en este estudio).` : '.'));
  }
  if (r.por_subir) {
    avisos.push(`${r.por_subir} ${r.por_subir === 1 ? 'grabación está' : 'grabaciones están'} todavía en el PBX: se suben en unos minutos y no entran en este pedido.`);
  }
  return avisos;
}

/** Cuántas partes va a tener, aproximado (R20.2). @param {number} bytes */
export const partesEstimadas = (bytes) => Math.max(1, Math.ceil((bytes || 0) / LIMITE_PARTE));

/** Horas y minutos que le quedan a un enlace. @param {string} vence @param {Date} ahora */
export function quedan(vence, ahora) {
  const m = Math.max(0, Math.floor((new Date(vence).getTime() - ahora.getTime()) / 60000));
  return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`;
}
