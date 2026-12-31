// @ts-check
/**
 * Reglas puras del puesto, sin DOM, para probarlas con node --test.
 *
 * C11 (specs/INVOKE 2 — C11 clasificar sin llamada pierde el intento.md): una disposición de
 * teléfono es el resultado de una llamada. Sin llamada no hay intento, y sin intento no hay nada
 * que clasificar. La API lo garantiza; desde C29 el puesto lo hace visible con la fila de acciones
 * (acciones.js), que sin llamada no habilita nada.
 */

/** Motivo con el que la base empuja el caso y lo lista para la coordinación (migración 0017). */
export const NO_DISCABLE = 'telefono_no_discable';

/**
 * Cuerpo de «Devolver a la cola».
 * @param {boolean} noDiscable @param {string} texto
 * @returns {{motivo: string, detalle?: string}}
 */
export function cuerpoSalteo(noDiscable, texto) {
  const t = (texto || '').trim();
  if (noDiscable) return t ? { motivo: NO_DISCABLE, detalle: t } : { motivo: NO_DISCABLE };
  return { motivo: t };
}

/**
 * C16: lo que ve el encuestador cuando vuelve después de un cierre que no hizo él, o en el momento
 * en que la supervisión le cierra la sesión. `hora` ya viene formateada (HH:MM).
 * @param {{motivo: string, inactividad_min?: number, cerrada_por?: string | null}} cierre @param {string} hora
 */
export function textoCierre(cierre, hora) {
  const porque = {
    sin_latido: 'porque se perdió la conexión',
    inactividad: `porque no hubo actividad durante ${cierre.inactividad_min || 20} minutos`,
    supervisor: `porque la cerró la supervisión${cierre.cerrada_por ? ` (${cierre.cerrada_por})` : ''}`,
    estudio_pausado: 'porque el estudio se pausó',
    estudio_cerrado: 'porque el estudio se cerró',
    quitado_del_estudio: 'porque te quitaron de este estudio',
    desactivado: 'porque tu usuario fue desactivado',
  }[cierre.motivo];
  return porque ? `Tu sesión se cerró a las ${hora} ${porque}.` : `Tu sesión se cerró a las ${hora}.`;
}

/**
 * Qué hace el puesto con un `sesion_finalizada` que le llega por la sala.
 *   propio     lo cerró esta misma pestaña («Salir»): nada
 *   otra       se abrió una sesión en otra pestaña o dispositivo: esta deja de trabajar
 *   ajeno      la supervisión, la conexión, la inactividad, el estudio se pausó o se cerró (C19), o
 *              te quitaron del estudio (C56):
 *              se avisa y se vuelve a elegir estudio
 *   desactivado el usuario fue desactivado (C19): se avisa y el puesto no sigue, porque la API ya
 *              no le contesta
 * @param {string | undefined} motivo
 * @returns {'propio' | 'otra' | 'ajeno' | 'desactivado'}
 */
export function tipoDeCierre(motivo) {
  if (motivo === 'nueva_sesion') return 'otra';
  if (motivo === 'desactivado') return 'desactivado';
  if (['supervisor', 'sin_latido', 'inactividad', 'estudio_pausado', 'estudio_cerrado', 'quitado_del_estudio'].includes(motivo ?? '')) return 'ajeno';
  return 'propio';
}

/** Lo que dice el puesto en el momento del cierre, si lo dice. @param {string | undefined} motivo */
export function avisoCierre(motivo) {
  return /** @type {Record<string, string>} */ ({
    supervisor: 'La supervisión cerró tu sesión.',
    estudio_pausado: 'El estudio se pausó.',
    estudio_cerrado: 'El estudio se cerró.',
    quitado_del_estudio: 'Te quitaron de este estudio.',
  })[motivo ?? ''] ?? '';
}

export const DESACTIVADO = 'Tu usuario fue desactivado. Si es un error, avisale a la coordinación.';

/** El aviso de la pausa por una llamada que no se atendió a tiempo (power y predictivo). */
export const NO_ATENDIO = 'No interactuaste con la llamada a tiempo y el puesto pasó a pausa. Atendé a la persona: al clasificar, el puesto vuelve a disponible.';

/**
 * C18: en power y predictivo el discador entrega las llamadas atendidas, pero las reservas, las
 * agendas y las abandonadas previas llegan en preview (el encuestador ve la ficha y disca él). El
 * puesto las pide al quedar libre y, mientras espera, cada `ESPERA_AUTO_MS`.
 */
export const ESPERA_AUTO_MS = 60000;

/** @param {string} modo */
export function esAuto(modo) {
  return modo === 'power' || modo === 'predictivo';
}

/**
 * ¿El puesto muestra «Llamar»? En preview y manual siempre; en power y predictivo, solo con un caso
 * que llegó en preview (uno que entregó el discador ya está en llamada).
 * @param {string} modo @param {boolean} enPreview
 */
export function puedeLlamar(modo, enPreview) {
  return !esAuto(modo) || enPreview;
}

/**
 * C23, R23.2: las dos clases de agenda, con el texto que explica la diferencia (compromiso contra
 * preferencia), no con las palabras «hard» y «soft» solas. Ninguna viene elegida.
 */
export const CLASES_AGENDA = /** @type {const} */ ([
  { clave: 'hard', titulo: 'Se comprometió a esa hora',
    ayuda: '«Llamame el jueves a las 15 que ahí puedo hablar.» Si no se llama a esa hora, se rompe el acuerdo: va antes que las preferencias.' },
  { clave: 'soft', titulo: 'Es una preferencia',
    ayuda: '«Probá a la tarde», «en general estoy después de las 18». Llamar a otra hora no rompe nada; a esa hora rinde más.' },
]);

/** R23.6: el largo sugerido de la ventana, en minutos: angosta para un compromiso, ancha para una preferencia. */
export const VENTANA_SUGERIDA_MIN = { hard: 30, soft: 180 };

/**
 * R23.6: la hora «hasta» que se sugiere al elegir la clase, a partir de la hora «desde» («HH:MM»).
 * Es ayuda de carga: el encuestador la puede cambiar. No pasa de las 23:59 del mismo día.
 * @param {'hard'|'soft'} clase @param {string} desde @returns {string}
 */
export function hastaSugerido(clase, desde) {
  const [h, m] = desde.split(':').map(Number);
  const fin = Math.min(h * 60 + m + VENTANA_SUGERIDA_MIN[clase], 23 * 60 + 59);
  return `${String(Math.floor(fin / 60)).padStart(2, '0')}:${String(fin % 60).padStart(2, '0')}`;
}

/** R23.2: se puede confirmar una agenda recién cuando se eligió la clase. @param {string|null|undefined} clase */
export function agendaCompleta(clase) {
  return clase === 'hard' || clase === 'soft';
}

/**
 * C64, R64.4: por qué un número marcado a mano no se disca, según lo que contestó la base
 * (invoke.clasificar_numero). «No es un teléfono válido» y «este estudio no disca ese tipo» son
 * problemas distintos. Devuelve null si la situación no es de las que frenan el discado.
 * @param {{situacion: string, numero_normalizado?: string, tipo_nombre?: string, mensaje?: string}} c
 * @returns {string | null}
 */
export function textoNoSeDisca(c) {
  if (c.situacion === 'prohibido') return 'Este número no se puede discar.';
  if (c.situacion === 'no_discable') return `Ese número no se puede discar: ${c.numero_normalizado || 'sin dígitos'} no es de ningún tipo de número que el sistema conozca (fijo, celular, 0800, 0900, un corto de 3 o 4 dígitos o un destino internacional cargado).`;
  if (c.situacion === 'tipo_no_habilitado') return c.mensaje || `Este estudio no disca números de tipo «${c.tipo_nombre}» (${c.numero_normalizado}). Si hace falta llamarlo, pedile a un administrador que lo habilite en los parámetros del estudio.`;
  if (c.situacion === 'lista_negra') return 'Ese número pidió no ser llamado nunca más.';
  return null;
}

// ───────────────────────────── C66: cambiar de estudio ─────────────────────────────

/**
 * C66: qué pasa si el encuestador cambia de estudio ahora, según lo que el puesto tiene en mano.
 * El servidor (`iniciar_sesion`) ya rechaza con un caso `en_llamada` en otro estudio; la pantalla lo
 * ve antes y dice qué hacer (R66.5). Un caso asignado sin llamada se libera al cambiar: se avisa
 * antes de confirmar, nombrando el caso (R66.3). En pausa no hay caso y no hay aviso (R66.4).
 * @param {{caso?: any, llamada?: any, conectada?: boolean, estado?: string}} s el estado del puesto
 * @returns {{bloqueo: string | null, aviso: string | null}}
 */
export function cambioDeEstudio(s) {
  const nombre = s.caso ? `el caso ${s.caso.identificador || s.caso.id}` : 'un caso';
  if (s.conectada) return { bloqueo: `Estás en una llamada: terminala y clasificá ${nombre} antes de cambiar de estudio.`, aviso: null };
  if (s.llamada || s.estado === 'en_llamada' || s.estado === 'clasificando') {
    return { bloqueo: `Tenés ${nombre} sin clasificar: clasificalo primero y después cambiá de estudio.`, aviso: null };
  }
  if (s.caso) {
    return { bloqueo: null, aviso: `Tenés ${nombre} en mano. Al cambiar de estudio se libera y vuelve a la cola: lo puede tomar otro encuestador.` };
  }
  return { bloqueo: null, aviso: null };
}

/**
 * R66.1: los estudios a los que puede pasar: los mismos que ve al entrar (`/api/estacion/estudios`),
 * menos el que tiene abierto.
 * @template {{id: number}} T @param {T[]} estudios @param {number | undefined} actual @returns {T[]}
 */
export function estudiosParaCambiar(estudios, actual) {
  return estudios.filter((e) => e.id !== actual);
}

/** R66.2: lo que dice el diálogo sobre el audio: la prueba no se repite. */
export const CAMBIO_SIN_PRUEBA = 'No se repite la prueba de audio: el audio del puesto se reconecta solo con el estudio nuevo.';

/**
 * C90, R90.6: el discado no salió porque el tope global de llamadas simultáneas está lleno. No es un error
 * ni culpa del número: nunca hubo llamada, el caso sigue igual y se reintenta sin recargar.
 * @param {any} e lo que lanzó `api` (un ErrorApi con `detalle`) @returns {boolean}
 */
export function esSinCanales(e) {
  return e?.detalle?.motivo === 'sin_canales';
}

/** C99: el motivo de la pausa automática por inactividad, y el de su vuelta (invoke.registrar_latido). */
export const MOTIVO_INACTIVIDAD = 'inactividad';
export const FIN_INACTIVIDAD = 'fin_inactividad';

/**
 * C99, R99.3: la advertencia del puesto, visible pero no modal. Dice cuánto pasó, que quedó en pausa, que el caso
 * sigue siendo suyo (R99.5) y cómo se sale (R99.6).
 * @param {{tolerancia_min?: number} | null | undefined} datos los del estado_participante de la pausa automática
 * @returns {string}
 */
export function textoInactividad(datos) {
  const n = Number(datos?.tolerancia_min);
  const cuanto = Number.isFinite(n) && n > 0 ? `${n} minuto${n === 1 ? '' : 's'}` : 'un rato';
  return `Pasaron ${cuanto} sin actividad con el caso abierto y el puesto quedó en pausa. ` +
    'El caso sigue siendo tuyo: tocá cualquier cosa (mouse o teclado) para seguir.';
}

/**
 * C99: qué hace el puesto con un estado_participante que le llega de la sala.
 * 'pausa_automatica' muestra la advertencia; 'fin' la saca (la vuelta automática o cualquier cambio de estado que
 * no sea la pausa automática: una pausa pedida reemplaza a la automática); 'nada' no toca el aviso.
 * @param {{motivo?: string, estado?: string} | null | undefined} datos @returns {'pausa_automatica' | 'fin' | 'nada'}
 */
export function efectoInactividad(datos) {
  if (!datos) return 'nada';
  if (datos.motivo === MOTIVO_INACTIVIDAD) return 'pausa_automatica';
  return 'fin';
}

/**
 * C101 (P1): la línea discreta que el puesto (y la vista previa y el link de prueba) muestran cuando un cambio deja
 * respuestas fuera del recorrido. No frena el avance. Vacía si no quedó ninguna.
 * @param {number} n cuántas quedaron afuera con el cambio
 */
export function textoFueraDeRecorrido(n) {
  if (!(n > 0)) return '';
  return n === 1
    ? 'Este cambio deja 1 respuesta fuera del recorrido. Si volvés a la opción anterior, se recupera.'
    : `Este cambio deja ${n} respuestas fuera del recorrido. Si volvés a la opción anterior, se recuperan.`;
}

/** C100, R100.6: el comienzo de lo que lee el encuestador cuando un caso sale de su pantalla o no se deja discar. */
export const NO_CORRESPONDE = 'Este caso ya no corresponde llamarlo';
/** El motivo del `caso_liberado` que escribe el recálculo (invoke.recalcular_tanda). */
export const LIBERADO_POR_RECALCULO = 'recalculo';

/**
 * C100, R100.6: «Este caso ya no corresponde llamarlo: <motivo>». El servidor ya manda la frase entera (la arma la
 * base); si llega solo el motivo, se completa, y sin nada queda la frase sola.
 * @param {string | null | undefined} detalle @returns {string}
 */
export function textoNoCorresponde(detalle) {
  const d = String(detalle ?? '').trim();
  if (!d) return `${NO_CORRESPONDE}.`;
  return d.startsWith(NO_CORRESPONDE) ? d : `${NO_CORRESPONDE}: ${d}`;
}

/**
 * C100, R100.6: ¿este aviso de la sala es un recálculo que le saca al puesto el caso que tiene en pantalla? Solo si es
 * el mismo caso y todavía no salió la llamada (con la llamada originada o conectada el servidor no lo saca).
 * @param {any} m el mensaje de la sala
 * @param {{casoId: number | null | undefined, llamada: string | null | undefined}} pantalla lo que muestra el puesto
 * @returns {boolean}
 */
export function liberadoPorRecalculo(m, { casoId, llamada }) {
  return m?.tipo === 'caso_liberado' && m?.datos?.motivo === LIBERADO_POR_RECALCULO
    && casoId != null && m.caso_id === casoId && !llamada;
}

/**
 * C100, R100.6: el servidor rechazó el discado porque el caso ya no corresponde llamarlo (409 con ese detalle).
 * @param {any} e lo que lanzó `api` @returns {boolean}
 */
export function esNoElegible(e) {
  return e?.detalle?.motivo === 'no_elegible';
}

// ───────────────────────────── C107: tipos de pausa (R107.2) ─────────────────────────────

/** Lo que dice el puesto (y la API) cuando se intenta pausar sin tipo. */
export const SIN_TIPO_DE_PAUSA = 'Elegí el tipo de pausa: sin tipo no se pausa.';

/**
 * Los tipos que el selector ofrece: activos y no del sistema, en su orden (la API ya los manda así; un tipo
 * desactivado no se ofrece aunque haya quedado en memoria).
 * @param {{id: number, nombre: string, orden?: number, activo?: boolean, sistema?: boolean}[]} tipos
 */
export function tiposParaOfrecer(tipos) {
  return (tipos || []).filter((t) => t.activo !== false && !t.sistema)
    .sort((a, b) => (a.orden ?? 0) - (b.orden ?? 0) || a.nombre.localeCompare(b.nombre, 'es'));
}

/**
 * El cuerpo de POST /api/estacion/estado. Una pausa sin tipo no sale: null.
 * @param {'disponible'|'pausa'} estado @param {{id: number}|null} [tipo]
 * @returns {{estado: string, tipo_pausa_id?: number} | null}
 */
export function cuerpoEstado(estado, tipo) {
  if (estado !== 'pausa') return { estado };
  return tipo && tipo.id != null ? { estado, tipo_pausa_id: tipo.id } : null;
}

/**
 * El botón de la barra de la llamada: «Disponible» en pausa; si no, «Pausa al terminar» y, con el tipo elegido,
 * «Pausa al terminar ✓ · Almuerzo».
 * @param {string} estado @param {{nombre: string}|null|false|undefined} pendiente
 */
export function textoBotonPausaAlTerminar(estado, pendiente) {
  if (estado === 'pausa') return 'Disponible';
  return pendiente ? `Pausa al terminar ✓ · ${pendiente.nombre}` : 'Pausa al terminar';
}

/** El título de la pantalla de espera en pausa: «Estás en pausa · Almuerzo». @param {string|null|undefined} tipo */
export function textoEnPausa(tipo) {
  return tipo ? `Estás en pausa · ${tipo}` : 'Estás en pausa';
}
