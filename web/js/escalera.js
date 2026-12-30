// @ts-check
/**
 * C25, R25.2: la escalera de modos de discado, de menos a más agresiva, como una sola lista de
 * opciones excluyentes. Los escalones 2 y 3 guardan el mismo `modo_discado` ('preview') y difieren
 * solo en `disparo_automatico`; el coordinador no ve esa distinción. No se agrega un quinto valor a
 * `modo_discado` (R25.1): ese campo se compara por igualdad en el asignador, el pacer y la estación.
 * Sin DOM, para probarla con node --test.
 */

/**
 * `cadena` (C105, R105.2): en ese escalón rige «Llamar automáticamente a los teléfonos secundarios»; en manual y en
 * preview el encuestador elige a qué número llamar.
 * @type {{id: string, modo: string, disparo: boolean, titulo: string, ayuda: string, pacer: boolean, cadena: boolean}[]}
 */
export const ESCALONES = [
  { id: 'manual', modo: 'manual', disparo: false, titulo: 'Manual', ayuda: 'El encuestador marca los números con el teclado.', pacer: false, cadena: false },
  { id: 'preview', modo: 'preview', disparo: false, titulo: 'Preview', ayuda: 'Le llega el caso y él decide cuándo llamar.', pacer: false, cadena: false },
  { id: 'preview_auto', modo: 'preview', disparo: true, titulo: 'Preview con disparo automático',
    ayuda: 'Le llega el caso y la llamada sale sola. Una por encuestador, sin abandono posible.', pacer: false, cadena: true },
  { id: 'power', modo: 'power', disparo: false, titulo: 'Power',
    ayuda: 'El sistema mantiene n llamadas por encuestador disponible y le pasa la que atiendan.', pacer: true, cadena: true },
  { id: 'predictivo', modo: 'predictivo', disparo: false, titulo: 'Predictivo',
    ayuda: 'Lo mismo, con el lazo que ajusta n contra el abandono real.', pacer: true, cadena: true },
];

/** C105, R105.2: la ayuda del parámetro, según el escalón elegido. @param {{cadena: boolean} | undefined} x */
export function ayudaSecundarios(x) {
  return x?.cadena
    ? 'Si el principal da ocupado, no contesta, fuera de servicio, desconectado o contestador, el discador sigue con los secundarios en la misma asignación. Cada llamada cuenta como intento: revisá el tope por caso.'
    : 'En este modo no aplica: el encuestador elige a qué número llamar. El valor se guarda igual.';
}

/**
 * El escalón de un estudio. @param {{modo_discado: string, disparo_automatico?: boolean}} e
 */
export function escalonDe(e) {
  return ESCALONES.find((x) => x.modo === e.modo_discado && x.disparo === !!(e.disparo_automatico && e.modo_discado === 'preview'))
    ?? ESCALONES[1];
}

/**
 * Lo que se guarda para un escalón. @param {string} id
 * @returns {{modo_discado: string, disparo_automatico: boolean}}
 */
export function guardarEscalon(id) {
  const x = ESCALONES.find((e) => e.id === id) ?? ESCALONES[1];
  return { modo_discado: x.modo, disparo_automatico: x.disparo };
}

/** El texto corto del modo en listados y en la cabecera. @param {{modo_discado: string, disparo_automatico?: boolean}} e */
export function textoModo(e) {
  return escalonDe(e).id === 'preview_auto' ? 'preview automático' : e.modo_discado;
}
