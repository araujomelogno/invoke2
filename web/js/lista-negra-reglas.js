// @ts-check
/**
 * C77: lo que el puesto y la sala muestran de la lista negra reportada y validada. Sin DOM, para
 * probarlo con node --test. Las reglas (qué se puede reportar, validar o dar de baja) las vuelve a
 * mirar la base: esto solo arma los textos y las selecciones.
 */

/** R77.2: lo que el encuestador lee después de reportar. */
export const AVISO_REPORTE = 'El número sigue saliendo hasta que la supervisión lo valide. Si la persona pidió que no la llamen más, clasificá la llamada con «No volver a llamar»: eso bloquea en el acto.';

/** Los textos de cada hecho del historial (R77.8). */
export const TIPOS_HISTORIAL = /** @type {Record<string, string>} */ ({
  lista_negra_reporte: 'Reportado',
  lista_negra_validada: 'Validado',
  lista_negra_descartada: 'Descartado',
  lista_negra_baja: 'Dado de baja',
  no_volver_a_llamar: 'No volver a llamar',
});

/** De dónde viene un número de la lista. @param {string} origen */
export function textoOrigen(origen) {
  return origen === 'reporte' ? 'Reporte validado' : 'No volver a llamar';
}

/**
 * ¿Se puede reportar este teléfono? Uno bloqueado ya está; uno reportado espera a la supervisión.
 * @param {{bloqueado?: boolean, reportado?: boolean}} t
 * @returns {{ok: boolean, porque?: string}}
 */
export function reportable(t) {
  if (t.bloqueado) return { ok: false, porque: 'Ya está en la lista negra.' };
  if (t.reportado) return { ok: false, porque: 'Ya está reportado; lo valida la supervisión.' };
  return { ok: true };
}

/**
 * Los números que se validan o descartan juntos, sin repetir (un número puede estar en dos
 * grupos de motivo; se resuelve una vez y se resuelven todos sus reportes).
 * @param {Iterable<string>} marcados
 * @returns {string[]}
 */
export function numerosElegidos(marcados) {
  return [...new Set([...marcados].map((n) => String(n).trim()).filter(Boolean))];
}

/**
 * La pregunta antes de resolver varios a la vez.
 * @param {'validar'|'descartar'} accion @param {number} n
 */
export function confirmacionResolver(accion, n) {
  const cuantos = n === 1 ? 'el número elegido' : `los ${n} números elegidos`;
  return accion === 'validar'
    ? `Validar ${cuantos}: dejan de discarse en todos los estudios, presentes y futuros.`
    : `Descartar ${cuantos}: siguen saliendo y el reporte queda descartado con tu nombre.`;
}

/**
 * Cuántos reportes y números hay en un grupo, para el encabezado.
 * @param {{numeros: {reportes: any[]}[]}} g
 */
export function resumenGrupo(g) {
  const r = g.numeros.reduce((s, n) => s + n.reportes.length, 0);
  return `${g.numeros.length} ${g.numeros.length === 1 ? 'número' : 'números'} · ${r} ${r === 1 ? 'reporte' : 'reportes'}`;
}
