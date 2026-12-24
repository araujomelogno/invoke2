// @ts-check
/**
 * C93 suplentes (specs/INVOKE 2 — C91 a C99 editor, exportación, suplentes e inactividad.md): lo que
 * Administración y el tablero muestran del modo, de las condiciones por estudio y de la reserva. Sin DOM:
 * lo prueba tests/js/c90_c99.test.mjs. La regla vive en la base (0044); esto solo la dice con palabras.
 */
import { escapar as esc } from './formato.js';

/** R93.1: los tres modos, en el orden de la pantalla. */
export const MODOS_SUPLENTES = /** @type {const} */ ([
  ['uno_a_uno', 'Uno a uno (la ranura del titular)'],
  ['cuota', 'Por cuota (mismas celdas de área y propiedades)'],
  ['libre', 'Libre (cualquiera de la reserva, en orden aleatorio)'],
]);

/** R93.7: con solo cuotas por pregunta, el modo por cuota no tiene con qué comparar. */
export const AVISO_SOLO_PREGUNTA = 'Este estudio solo tiene cuotas por pregunta: el modo por cuota elige como el libre. '
  + 'Una cuota por pregunta se resuelve con la respuesta, y un suplente sin entrevistar no tiene respuestas.';

/** R93.2, con la fecha de la primera llamada ya formateada. @param {string} cuando */
export const textoModoFijo = (cuando) => `Quedó fijo con la primera llamada (${cuando}): el modo no se cambia con el estudio empezado.`;

/** Qué dice el modo elegido, debajo del desplegable. @param {string} modo @param {any} s lo que trae GET /api/estudios/{id} en `suplentes` */
export function ayudaModo(modo, s) {
  if (modo === 'uno_a_uno') {
    return 'Cada suplente trae en la columna sustituto el identificador de su titular y en grupo_sustituto su orden: cuando cae el titular entra el 1; si cae el 1, el 2.';
  }
  if (modo === 'cuota') {
    return s?.solo_cuotas_por_pregunta ? AVISO_SOLO_PREGUNTA
      : 'Entra el primer suplente sin usar, en orden aleatorio, que cae en las mismas celdas que el titular en todas las cuotas activas de área y propiedades.';
  }
  return 'Entra el primer suplente sin usar de la reserva, en orden aleatorio, sin otro criterio.';
}

/** La fila de una disposición en «Cuándo se pasa a suplente». @param {any} c una fila de condiciones_suplente */
export function textoCuando(c) {
  return c.cuando === 'al_agotar_intentos' ? 'al agotar los intentos con esta disposición' : 'cierra el caso';
}

/** El valor del desplegable de una condición: '' según el diccionario, 'si' o 'no'. @param {any} c */
export const valorCondicion = (c) => (c.anulacion == null ? '' : c.anulacion ? 'si' : 'no');

/** Lo que va en el PATCH: {tabla, codigo, levanta}, con null para volver al diccionario. @param {string} clave tabla:codigo @param {string} valor */
export function leerCondicion(clave, valor) {
  const [tabla, codigo] = clave.split(':');
  return { tabla, codigo: Number(codigo), levanta: valor === '' ? null : valor === 'si' };
}

/** La tabla de condiciones (R93.10). @param {any[]} condiciones @param {boolean} editable */
export function htmlCondiciones(condiciones, editable) {
  if (!condiciones.length) return '<div class="empty-state">El diccionario del estudio no tiene disposiciones que cierren el caso.</div>';
  const nombre = { encuesta: 'Encuesta', telefono: 'Teléfono' };
  return `<div class="table-wrap"><table><thead><tr><th>Disposición</th><th>Cuándo</th><th>¿Levanta suplente?</th></tr></thead><tbody>
    ${condiciones.map((c) => `<tr><td><span class="small muted">${nombre[/** @type {'encuesta'|'telefono'} */ (c.tabla)] ?? esc(c.tabla)}</span> <b>${c.codigo}</b> ${esc(c.etiqueta)}</td>
      <td class="td-muted">${textoCuando(c)}</td>
      <td><select class="fselect" data-cond="${esc(c.tabla)}:${c.codigo}" ${editable ? '' : 'disabled'}>
        <option value="" ${valorCondicion(c) === '' ? 'selected' : ''}>Según el diccionario (${c.diccionario ? 'sí' : 'no'})</option>
        <option value="si" ${valorCondicion(c) === 'si' ? 'selected' : ''}>Sí, en este estudio</option>
        <option value="no" ${valorCondicion(c) === 'no' ? 'selected' : ''}>No, en este estudio</option></select></td></tr>`).join('')}
    </tbody></table></div>`;
}

/** La marca de una guía de suplentes en la tabla de guías. @param {any} g */
export function marcaGuia(g) {
  if (!g.de_suplentes) return '';
  return ` <span class="badge badge-user" title="Reserva: sus casos entran solo por un relevo">suplentes · ${g.sin_usar ?? 0} sin usar</span>`;
}

/** R93.12: el bloque del tablero, en números. @param {any} s `suplentes` de /tablero/muestra */
export function cuentasTablero(s) {
  return [
    { n: s.pedidos, etiqueta: 'Reemplazos pedidos', clase: 's-total' },
    { n: s.cubiertos, etiqueta: 'Cubiertos', clase: 's-ok' },
    { n: s.no_cubiertos, etiqueta: 'No cubiertos', clase: s.no_cubiertos ? 's-warn' : 's-ok' },
    { n: s.reserva_sin_usar, etiqueta: 'Suplentes sin usar', clase: 's-free', extra: `de ${s.reserva} en las guías de suplentes` },
  ];
}
