// @ts-check
/**
 * La fila de acciones del puesto (C27 a C29), sin DOM, para probarla con node --test.
 *
 * R29.5: Interrumpir, Agendar, Calificar llamada, Calificar encuesta y Terminar encuesta son una
 * sola fila con un mecanismo compartido. Cada acción declara qué escribe, en qué momento del
 * intento se habilita y qué campos pide; qué está habilitado se calcula acá y en ningún otro lado.
 * La API vuelve a mirar cada regla (409): esto solo hace visible lo que la base y el servidor exigen.
 *
 * El momento sale de lo que el servidor sabe del intento (`GET /api/estacion/intento`, sobre los
 * eventos persistidos, ADR-003) y de lo que el cuestionario decidió en el navegador (`fin`).
 */

/**
 * R29.7: los pasos del intento, en orden, con el texto del indicador.
 * @type {{id: Momento, texto: string, ayuda: string}[]}
 */
export const MOMENTOS = [
  { id: 'sin_llamada', texto: 'Sin llamada', ayuda: 'Todavía no se llamó a este caso.' },
  { id: 'sonando', texto: 'Llamando', ayuda: 'La llamada salió y todavía no conectó. Si no atienden, el sistema la califica solo.' },
  { id: 'linea', texto: 'Calificar la línea', ayuda: 'Atendieron: decí qué pasó con la línea (Contesta, contestador, desconectado…).' },
  { id: 'contesta', texto: 'Calificar la encuesta', ayuda: 'Contestó: ¿acepta la entrevista, no es un hogar, la rechaza o no cumple la condición?' },
  { id: 'encuesta', texto: 'En encuesta', ayuda: 'La entrevista está en curso: se sale agendando, interrumpiendo o al terminar el cuestionario.' },
  { id: 'fin', texto: 'Fin del cuestionario', ayuda: 'El cuestionario terminó: confirmá con «Terminar como…».' },
];

/** @typedef {'sin_llamada'|'sonando'|'linea'|'contesta'|'encuesta'|'fin'} Momento */

/**
 * @typedef {{llamada_id?: string|null, en_curso?: boolean, conectada?: boolean, terminada?: boolean,
 *   disp_tel?: number|null, disp_tel_sistema?: boolean, encuesta_iniciada?: boolean, rotacion?: number|null}} Intento
 */

/**
 * C84, R84.3 y R84.5: el ordinal de rotación lo fija la base en el primer `encuesta_iniciada` del caso
 * y llega con el intento. Si el motor del puesto no lo tiene, hay que rearmarlo con ese ordinal: así
 * el puesto pinta el mismo orden que el servidor valida. Devuelve el ordinal nuevo, o null si no
 * hace falta rearmar.
 * @param {number|null|undefined} delMotor la rotación con la que está armado el motor
 * @param {Intento|null|undefined} intento
 * @returns {number|null}
 */
export function rotacionNueva(delMotor, intento) {
  const r = intento?.rotacion;
  return r != null && r !== delMotor ? r : null;
}

/** Disposición de teléfono 4: la puerta de la encuesta (estado `habilita_encuesta`). */
export const CONTESTA = 4;

/**
 * En qué paso está el intento.
 * @param {{llamada?: string|null, intento?: Intento|null, fin?: number|null}} s
 * @returns {Momento}
 */
export function momento({ llamada, intento, fin }) {
  if (!llamada) return 'sin_llamada';
  if (!intento || intento.llamada_id !== llamada || !intento.conectada) return 'sonando';
  if (intento.disp_tel == null) return 'linea';
  if (!intento.encuesta_iniciada) return 'contesta';
  return fin == null ? 'encuesta' : 'fin';
}

/**
 * Las acciones de la fila, en el orden en que se dibujan. `momentos` es dónde se habilita; `visible`
 * dónde se dibuja (Calificar encuesta desaparece después de Acepta, R29.2; Terminar aparece al final
 * del cuestionario, R29.3). `tecla` es el atajo con Alt (R28.4, R29.6). `sinCurso` es el aviso
 * de R27.1 al pasar por encima cuando no hay llamada en curso.
 */
export const ACCIONES = /** @type {const} */ ([
  { id: 'calificar_llamada', texto: 'Calificar llamada', tecla: 'l', escribe: 'Disposición de teléfono 4, 5, 8 o 9',
    momentos: ['linea'], visible: ['sin_llamada', 'sonando', 'linea'],
    sinCurso: 'Solo se puede calificar la llamada cuando conecta' },
  { id: 'calificar_encuesta', texto: 'Calificar encuesta', tecla: 'e', escribe: 'Acepta (abre el cuestionario) o 22, 4 u 8',
    momentos: ['contesta'], visible: ['sin_llamada', 'sonando', 'linea', 'contesta'],
    sinCurso: 'La encuesta se califica cuando la línea quedó como Contesta' },
  { id: 'agendar', texto: 'Agendar', tecla: 'a', escribe: 'Disposición de encuesta 5 (Agendada)',
    momentos: ['linea', 'contesta', 'encuesta', 'fin'], visible: null,
    sinCurso: 'Solo se puede agendar con una llamada en curso' },
  { id: 'interrumpir', texto: 'Interrumpir', tecla: 'i', escribe: 'Disposición de encuesta 7 (Interrumpida)',
    momentos: ['linea', 'contesta', 'encuesta', 'fin'], visible: null,
    sinCurso: 'Solo se puede interrumpir una entrevista en curso' },
  { id: 'terminar', texto: 'Terminar', tecla: 't', escribe: 'La disposición con que terminó el cuestionario',
    momentos: ['fin'], visible: ['fin'], sinCurso: 'Se termina al final del cuestionario' },
]);

/**
 * Qué muestra la fila en este momento: cada acción con si se dibuja, si se puede usar y, si no,
 * por qué (el `title` del botón).
 * @param {Momento} m @param {Intento|null|undefined} intento @param {{finEtiqueta?: string}} [extra]
 * @returns {{id: string, texto: string, tecla: string, visible: boolean, habilitada: boolean, porque: string}[]}
 */
export function fila(m, intento, extra = {}) {
  const enCurso = !!intento?.en_curso;
  return ACCIONES.map((a) => {
    const visible = !a.visible || /** @type {readonly string[]} */ (a.visible).includes(m);
    let habilitada = enCurso && /** @type {readonly string[]} */ (a.momentos).includes(m);
    let porque = habilitada ? '' : a.sinCurso;
    // P-C29: con el detector diciendo que atendió una persona, la línea ya es Contesta.
    if (a.id === 'calificar_llamada' && intento?.disp_tel_sistema) {
      habilitada = false;
      porque = 'El detector de contestador determinó que atendió una persona: la llamada queda como Contesta.';
    } else if (a.id === 'calificar_llamada' && enCurso && intento?.disp_tel != null) {
      porque = 'La llamada ya está calificada.';
    } else if (a.id === 'calificar_encuesta' && enCurso && m === 'linea') {
      porque = 'Primero calificá la llamada: la encuesta se califica cuando contestó.';
    }
    const texto = a.id === 'terminar' && extra.finEtiqueta ? `Terminar como ${extra.finEtiqueta}` : a.texto;
    return { id: a.id, texto, tecla: a.tecla, visible, habilitada, porque };
  });
}

/**
 * La acción que dispara un atajo de teclado (Alt + letra), si está habilitada.
 * @param {{altKey?: boolean, ctrlKey?: boolean, metaKey?: boolean, key?: string, code?: string}} ev
 * @param {ReturnType<typeof fila>} acciones
 * @returns {string|null}
 */
export function atajo(ev, acciones) {
  if (!ev.altKey || ev.ctrlKey || ev.metaKey) return null;
  // Con Alt, algunas distribuciones cambian `key` (Alt+L = «¬» en Mac): se mira también `code`.
  const letra = (ev.code?.startsWith('Key') ? ev.code.slice(3) : ev.key || '').toLowerCase();
  const a = acciones.find((x) => x.tecla === letra);
  return a && a.visible && a.habilitada ? a.id : null;
}

/**
 * R29.1: las disposiciones de teléfono que el encuestador determina con la llamada conectada, en
 * el orden en que se ofrecen. Las que el sistema registra por su cuenta (ocupado, no contesta,
 * fuera de servicio, contestador detectado) no están.
 */
export const CALIFICAR_LLAMADA = [4, 5, 9, 8];

/**
 * R29.2: las cuatro salidas de «Calificar encuesta». `acepta` no es una disposición: abre el
 * cuestionario. La tecla elige la salida dentro del diálogo.
 */
export const SALIDAS_ENCUESTA = /** @type {const} */ ([
  { salida: 'acepta', codigo: null, texto: 'Acepta', ayuda: 'Abre el cuestionario. No cierra nada.', tecla: 'a' },
  { salida: '22', codigo: 22, texto: 'No es un hogar', ayuda: 'Cierra el caso.', tecla: 'h' },
  { salida: '4', codigo: 4, texto: 'Rechazada', ayuda: 'Cierra el caso.', tecla: 'r' },
  { salida: '8', codigo: 8, texto: 'No cumple condición', ayuda: 'Cierra el caso.', tecla: 'n' },
]);

/**
 * ¿La disposición pide motivo? Comportamiento 21 en el diccionario (la base lo vuelve a exigir).
 * @param {{codigo: number, comportamiento?: number}[]} catalogo @param {number|null} codigo
 */
export function pideMotivo(catalogo, codigo) {
  return codigo != null && catalogo.find((d) => d.codigo === codigo)?.comportamiento === 21;
}

/**
 * C27, R27.2: el motivo de Interrumpir. «otro» (o cualquiera marcado así en la base) exige
 * observaciones. Devuelve el cuerpo o el error que va en el diálogo.
 * @param {{clave: string, exige_observaciones: boolean}[]} motivos @param {string|null|undefined} clave
 * @param {string} observaciones
 * @returns {{ok: true, cuerpo: {motivo_frecuente: string, observaciones?: string}} | {ok: false, error: string}}
 */
export function cuerpoInterrupcion(motivos, clave, observaciones) {
  const m = motivos.find((x) => x.clave === clave);
  if (!m) return { ok: false, error: 'Elegí el motivo.' };
  const obs = (observaciones || '').trim();
  if (m.exige_observaciones && !obs) return { ok: false, error: 'Con «Otro» hay que escribir las observaciones.' };
  return { ok: true, cuerpo: obs ? { motivo_frecuente: m.clave, observaciones: obs } : { motivo_frecuente: m.clave } };
}

// ───────────────────────────── C31: notas ─────────────────────────────

/** P-C31: el largo máximo de una nota (la base lo hace cumplir: `invoke.nota_largo_maximo`). */
export const NOTA_MAX = 500;

/**
 * R31.5: el aviso de la pantalla de exportación. El mismo texto que `AVISO_NOTAS` en
 * invoke/servicios/exportacion.py (un test los compara).
 */
export const AVISO_NOTAS = 'La exportación incluye las notas del caso (columna «notas»): son texto libre de los encuestadores '
  + 'y pueden tener datos personales. Revisalas antes de compartir el archivo.';

/** R31.3: lo que dice el panel debajo del título, para que se sepa qué es. */
export const NOTAS_AYUDA = 'Lo que hay que saber de este caso: notas de quienes lo llamaron, motivos al clasificar y la nota de la supervisión.';

/**
 * El título del panel: cuántas hay. @param {any[]|null|undefined} notas
 */
export function tituloNotas(notas) {
  const n = notas?.length ?? 0;
  return n ? `Notas del caso (${n})` : 'Notas del caso';
}

/** Cómo se dice de dónde viene cada entrada del panel. */
export const TIPO_NOTA = /** @type {Record<string, string>} */ ({ nota: 'Nota', motivo: 'Motivo', supervisor: 'Supervisión', correccion: 'Corrección' });

/**
 * Estado del contador del campo de nota. @param {string} texto
 * @returns {{quedan: number, ok: boolean, texto: string}}
 */
export function contadorNota(texto) {
  const largo = (texto || '').trim().length;
  const quedan = NOTA_MAX - (texto || '').length;
  return { quedan, ok: largo > 0 && quedan >= 0, texto: quedan >= 0 ? `${quedan} caracteres` : `${-quedan} de más` };
}

// ───────────────────────────── C24 ─────────────────────────────

/** R24.2: lo que se dice cuando un botón quedó en pantalla con el caso ya cerrado. */
export const CASO_CERRADO = 'Ese caso ya se cerró.';

/** R24.4: el aviso de un error que nadie atrapó. */
export const ERROR_INESPERADO = 'Algo falló en esta pantalla. Tu trabajo ya guardado no se pierde: recargá para seguir.';

/**
 * R24.3: qué hace el puesto después de cerrar un intento. Siempre repinta primero (la espera, sin
 * botones del cuestionario) y recién después pide; el pedido que no trae caso deja la espera.
 * @param {{estado: string, modo: string}} s
 * @returns {{repintar: true, pedir: 'preview'|'auto'|null}}
 */
export function despuesDeCerrar({ estado, modo }) {
  if (estado !== 'disponible') return { repintar: true, pedir: null };
  if (modo === 'power' || modo === 'predictivo') return { repintar: true, pedir: 'auto' };
  if (modo === 'preview') return { repintar: true, pedir: 'preview' };
  return { repintar: true, pedir: null };
}

/**
 * C105, R105.4: el caso se fue con una disposición del sistema (la llamada no dio resultado y la base lo soltó), sin
 * pasar por la fila de acciones. El puesto puede haber quedado «clasificando» (lo deja así la llamada conectada que se
 * cortó antes de «Llamar a otro número»): como después de cerrar cualquier intento, vuelve a disponible, así el
 * discador lo cuenta y se pide el próximo caso. Con «Pausa al terminar», a la pausa; en pausa o disponible, nada.
 * @param {{estado: string, pausaAlTerminar?: any}} s
 * @returns {'pausa'|'disponible'|null}
 */
export function estadoAlSoltarse({ estado, pausaAlTerminar }) {
  if (pausaAlTerminar) return 'pausa';
  if (estado === 'pausa' || estado === 'disponible') return null;
  return 'disponible';
}

/**
 * C26: lo que el puesto cuenta de los casos que el sistema liberó por no tener número discable.
 * @param {{identificador?: string|null, caso_id: number, texto: string}[]} liberados
 */
export function textoLiberados(liberados) {
  if (!liberados?.length) return '';
  if (liberados.length === 1) {
    const l = liberados[0];
    return `El caso ${l.identificador || l.caso_id} volvió a la cola solo: ${l.texto}. Te llega el siguiente.`;
  }
  return `${liberados.length} casos volvieron a la cola solos porque no tenían un número que se pueda discar.`;
}

// ───────────────────────────── C25 ─────────────────────────────

/** R25.6: el aviso de la primera llamada que sale sola en el turno. */
export const AVISO_DISPARO = 'En este estudio la llamada sale sola al llegar el caso: no hace falta tocar «Llamar».';

/**
 * R25.4: qué dice la pantalla cuando el disparo no salió. C90, R90.6: si fue por el tope global
 * (`sin_canales`), el motivo ya dice que se reintente; no es el audio.
 * @param {{ok: boolean, motivo?: string, reintentar?: boolean, sin_canales?: boolean, llamada_en_curso?: boolean}|null|undefined} d
 */
export function textoDisparo(d) {
  if (!d || d.ok) return '';
  if (d.sin_canales) return `La llamada no salió: ${d.motivo}`;
  // C105, R105.3: la llamada al siguiente número sale cuando termina la anterior.
  if (d.llamada_en_curso) return 'Cortando la llamada anterior: enseguida sale la llamada al siguiente número.';
  return d.reintentar ? `La llamada no salió: ${d.motivo}. Revisá el audio y reintentá.` : `La llamada no salió: ${d.motivo}`;
}
