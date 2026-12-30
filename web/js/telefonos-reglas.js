// @ts-check
/**
 * C105: teléfonos principal y secundarios. Reglas puras del puesto y de la sala, sin DOM, para que node --test las
 * pruebe. Qué es principal lo decide la base (`invoke.telefono.principal`); acá solo se dice con palabras.
 */

/**
 * @typedef {{ principal?: boolean, agregado_por?: string|null, agregado_por_nombre?: string|null }} Telefono
 */

/**
 * R105.1: «Principal» o «Secundario» y, si no vino en la guía, quién lo agregó.
 * @param {Telefono} t
 */
export function rotuloTelefono(t) {
  const rol = t.principal ? 'Principal' : 'Secundario';
  return t.agregado_por ? `${rol} · agregado por ${t.agregado_por_nombre || t.agregado_por}` : rol;
}

/**
 * R105.5: «Agregar teléfono» está solo con un caso asignado (en pantalla).
 * @param {{ caso?: any }} s el estado del puesto
 */
export function puedeAgregarTelefono(s) {
  return !!s?.caso;
}

/** El texto de ayuda del modal de «Agregar teléfono». */
export const AYUDA_AGREGAR = 'Se agrega al caso como secundario, sin llamarlo. Queda para «Llamar» y para los intentos siguientes.';

/**
 * R105.1: los teléfonos en el orden de las fichas, el principal primero y después los secundarios por orden (el
 * servidor ya los manda así; esto sirve para un número que se suma en la pantalla).
 * @template {Telefono & { orden?: number, id?: number }} T
 * @param {T[]} telefonos
 * @returns {T[]}
 */
export function ordenarTelefonos(telefonos) {
  return [...telefonos].sort((a, b) => Number(!!b.principal) - Number(!!a.principal)
    || (a.orden ?? 0) - (b.orden ?? 0) || (a.id ?? 0) - (b.id ?? 0));
}

/**
 * R105.1: las filas de teléfonos de la ficha del puesto. En manual y en preview sin disparo automático (`conBoton`),
 * un «Llamar» por número que no esté en la lista de no volver a llamar; cada fila con su rótulo.
 * @param {Array<Telefono & { id: number, numero: string, bloqueado?: boolean }>} telefonos
 * @param {{ conBoton: boolean }} o
 * @returns {{ id: number, numero: string, rotulo: string, principal: boolean, bloqueado: boolean, llamar: boolean }[]}
 */
export function filasTelefonos(telefonos, o) {
  return telefonos.map((t) => ({ id: t.id, numero: t.numero, rotulo: rotuloTelefono(t), principal: !!t.principal,
    bloqueado: !!t.bloqueado, llamar: o.conBoton && !t.bloqueado }));
}

/**
 * R105.3: la cadena de discado sigue por el puesto (preview con disparo automático): la ficha trae la cadena abierta
 * con `por` 'puesto'. Cuando el sistema puso la disposición (sin respuesta, ocupado...), el puesto pide la llamada al
 * siguiente número sin soltar el caso.
 * @param {{ eslabon?: { por?: string } | null } | null | undefined} caso la ficha
 */
export function cadenaEnPuesto(caso) {
  return caso?.eslabon?.por === 'puesto';
}

/**
 * R105.3: después de clasificar (9 o 8 en preview con disparo automático), la respuesta trae el caso con el disparo
 * al siguiente número: el caso se queda en pantalla.
 * @param {{ caso?: { disparo?: any } | null } | null | undefined} res
 */
export function sigueLaCadena(res) {
  return !!res?.caso?.disparo;
}

/**
 * R105.3: lo que dice el puesto cuando la cadena sigue.
 * @param {string | null | undefined} etiqueta la disposición que puso el sistema o el encuestador
 */
export function textoSigueCadena(etiqueta) {
  return `${etiqueta ? `${etiqueta}: ` : ''}llamando al siguiente número del caso.`;
}

/** El motivo del 409 de un disparo con la llamada anterior todavía abierta (invoke/servicios/estacion.py). */
export const LLAMADA_EN_CURSO = 'llamada_en_curso';

/**
 * R105.3: el disparo al siguiente número espera a que termine la llamada anterior (el encuestador calificó 9 u 8 con
 * la línea abierta): el puesto la corta y vuelve a pedirlo. Sirve para el `disparo` de la ficha y para el error de la API.
 * @param {any} x
 */
export function esperaFinDeLlamada(x) {
  return x?.llamada_en_curso === true || x?.detalle?.motivo === LLAMADA_EN_CURSO;
}

/**
 * @typedef {{ llamada_id?: string|null, conectada?: boolean, terminada?: boolean, disp_tel?: number|null,
 *   encuesta_iniciada?: boolean, retoma?: string|null, entrevista?: string|null,
 *   otros_numeros?: Array<{ id: number, numero: string, principal?: boolean }> }} IntentoOtro
 */

/**
 * R105.4: «Llamar a otro número». Aparece cuando la llamada terminó y el caso sigue en la pantalla, en cualquier modo
 * (manual, preview, power o predictivo: no depende del modo), si el caso tiene otro número discable (`otros_numeros`,
 * que el servidor manda vacío también cuando ya no quedan intentos). La llamada que terminó tiene que tener su
 * disposición: si conectó y todavía no se calificó la línea, primero se califica.
 * @param {{ caso?: any, llamada?: string|null, intento?: IntentoOtro|null, administrativa?: boolean, modo?: string }} s
 */
export function puedeLlamarOtro(s) {
  const it = s?.intento;
  if (!s?.caso || s.administrativa || !s.llamada || !it || it.llamada_id !== s.llamada) return false;
  return !!it.terminada && it.disp_tel != null && (it.otros_numeros?.length ?? 0) > 0;
}

/**
 * R105.4: la llamada nueva retoma la entrevista que se cortó: al contestar sigue donde quedó (mismas respuestas, misma
 * pantalla), sin «Calificar encuesta».
 * @param {IntentoOtro | null | undefined} intento
 */
export function seguirEnPantalla(intento) {
  return !!intento?.encuesta_iniciada && !!intento?.retoma;
}

/**
 * R105.4: la llamada nueva no contestó y el caso sigue en la pantalla con la entrevista abierta: el puesto vuelve a la
 * llamada de la entrevista (Agendar, Interrumpir y «Llamar a otro número» quedan ahí). Devuelve esa llamada, o null.
 * @param {{ entrevista?: string|null } | null | undefined} caso la ficha
 * @param {string | null | undefined} llamada la que no contestó
 */
export function volverAEntrevista(caso, llamada) {
  const l = caso?.entrevista;
  return l && l !== llamada ? l : null;
}

/**
 * R105.4: lo que dice el puesto en cada paso.
 */
export const TEXTOS_OTRO = {
  boton: 'Llamar a otro número',
  titulo: 'Llamar a otro número',
  ayuda: 'Los otros teléfonos del caso que se pueden discar. La llamada nueva cuenta como intento.',
  sigue: 'La entrevista sigue donde quedó.',
  /** @param {string|null|undefined} etiqueta */
  noContesto: (etiqueta) => `${etiqueta ? `${etiqueta}: ` : ''}la entrevista sigue abierta. Podés llamar a otro número o cerrarla con Agendar o Interrumpir.`,
};
