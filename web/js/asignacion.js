// @ts-check
/**
 * C56: las reglas de «Marcar todos / Desmarcar todos» y el aviso antes de quitar encuestadores de
 * un estudio. Sin DOM, para probarlas con node (tests/js/asignacion.test.mjs).
 */

/**
 * @typedef {{ uid: string, activo: boolean, visible: boolean, tildado: boolean }} Casilla
 */

/**
 * R56.1: cuántas casillas cambia cada botón. Solo cuentan las que el filtro deja ver; marcar
 * saltea a los desactivados (no se pueden asignar) y desmarcar no (quitarlos está permitido).
 * @param {Casilla[]} casillas
 */
export function cuentasMarcar(casillas) {
  const vis = casillas.filter((c) => c.visible);
  return {
    marcar: vis.filter((c) => c.activo && !c.tildado).map((c) => c.uid),
    desmarcar: vis.filter((c) => c.tildado).map((c) => c.uid),
  };
}

/** R56.5: «18 de 40 asignados». @param {Casilla[]} casillas */
export function contador(casillas) {
  return `${casillas.filter((c) => c.tildado).length} de ${casillas.length} asignados`;
}

/** Los que estaban asignados y ya no están tildados. @param {Iterable<string>} antes @param {string[]} ahora */
export function quitados(antes, ahora) {
  const quedan = new Set(ahora);
  return [...antes].filter((u) => !quedan.has(u));
}

/** @param {number} n @param {string} uno @param {string} varios */
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;

/**
 * R56.2: el texto del aviso, con las cuentas que hizo la base
 * (`invoke.consecuencias_quitar_encuestadores`).
 * @param {{quitados: {nombre: string}[], en_sesion: number, reservas: number}} c @param {string} estudio
 */
export function textoQuitar(c, estudio) {
  const n = c.quitados.length;
  let t = `Vas a quitar a ${plural(n, 'encuestador', 'encuestadores')} de «${estudio}».`;
  if (c.en_sesion) {
    t += c.en_sesion === 1
      ? ' 1 está trabajando en este estudio ahora: termina la llamada en curso y vuelve a la elección de estudio.'
      : ` ${c.en_sesion} están trabajando en este estudio ahora: terminan la llamada en curso y vuelven a la elección de estudio.`;
  }
  if (c.reservas) {
    t += c.reservas === 1
      ? ' Se libera 1 reserva, que vuelve al pool como agenda general.'
      : ` Se liberan ${c.reservas} reservas, que vuelven al pool como agendas generales.`;
  }
  return t;
}
