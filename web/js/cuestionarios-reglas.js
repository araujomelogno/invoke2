// @ts-check
/**
 * C106: un cuestionario en varios estudios. Reglas puras del editor y de la pantalla del estudio, sin DOM, para que
 * node --test las pruebe. Qué estudio usa qué cuestionario, con qué versión sigue cada entrevista y qué cuotas quedan
 * sin su variable lo decide la base (migración 0051); acá solo se dice con palabras.
 */

/**
 * @typedef {{ id?: number, codigo: string, nombre?: string, estado?: string, en_campo?: boolean }} EstudioUso
 * @typedef {{ cuota_id?: number, nombre: string, variable: string, motivo: 'no_esta'|'enunciado'|'oculta' }} CuotaSinVariable
 * @typedef {{ base_id: number, nombre: string, cuestionario_id?: number|null, version?: number|null, publicada?: boolean }} Resumen
 * @typedef {{ antes: Resumen|null, despues: Resumen|null, entrevistas_con_anterior: number, mezcla: boolean,
 *             cuotas_sin_variable: CuotaSinVariable[], huella: string }} AvisoCambio
 * @typedef {{ nombre: string, version: number, estudios: (EstudioUso & { cuotas_sin_variable: CuotaSinVariable[] })[],
 *             huella: string }} AvisoPublicar
 */

/**
 * R106.1: la línea de arriba del editor, con los estudios que usan el cuestionario.
 * @param {EstudioUso[]} estudios
 */
export function textoUsadoEn(estudios) {
  return estudios.length ? `Usado en: ${estudios.map((e) => e.codigo).join(', ')}` : 'Sin estudios: no lo usa ningún estudio todavía';
}

/** @type {Record<CuotaSinVariable['motivo'], string>} */
const MOTIVOS = {
  no_esta: 'no existe en el cuestionario',
  enunciado: 'es un enunciado (no tiene valor)',
  oculta: 'está oculta (la cuota no se llenaría nunca)',
};

/**
 * Una cuota que queda sin su variable, en palabras: «Usa la app» (P_APP no existe en el cuestionario).
 * @param {CuotaSinVariable} q
 */
export function textoCuotaSinVariable(q) {
  return `«${q.nombre}» (${q.variable} ${MOTIVOS[q.motivo] ?? q.motivo})`;
}

/**
 * El nombre y la versión de un cuestionario: «Satisfacción 2026» v3, o «sin cuestionario».
 * @param {Resumen|null|undefined} r
 */
export function nombreCuestionario(r) {
  if (!r) return 'sin cuestionario';
  const v = r.version ? ` v${r.version}${r.publicada === false ? ' (borrador)' : ''}` : ' (sin versiones)';
  return `«${r.nombre}»${v}`;
}

/**
 * R106.2: lo que avisa antes de confirmar el cambio de cuestionario de un estudio, una línea por punto: qué cambia,
 * cuántas entrevistas tiene con el anterior, que la base va a mezclar dos estructuras y las cuotas que quedan sin su
 * variable. Lo empezado sigue con su cuestionario.
 * @param {AvisoCambio} a
 * @param {string} [codigo] el código del estudio
 * @returns {string[]}
 */
export function textoAvisoCambio(a, codigo = 'El estudio') {
  const out = [];
  if (!a.despues) out.push(`${codigo} se queda sin cuestionario (antes: ${nombreCuestionario(a.antes)}).`);
  else out.push(`${codigo} pasa de ${nombreCuestionario(a.antes)} a ${nombreCuestionario(a.despues)}.`);
  const n = a.entrevistas_con_anterior;
  if (n) {
    out.push(`Tiene ${n} entrevista${n === 1 ? '' : 's'} con el cuestionario anterior: conservan sus respuestas y su versión, y las parciales se retoman con el anterior.`);
  }
  if (a.mezcla) out.push('La base del estudio va a mezclar dos estructuras: la exportación trae las variables de los dos cuestionarios.');
  if (a.despues) out.push('Las entrevistas nuevas usan el cuestionario nuevo desde que confirmes.');
  if (a.cuotas_sin_variable.length) {
    out.push(`Cuotas de entrevista que quedan sin su variable: ${a.cuotas_sin_variable.map(textoCuotaSinVariable).join('; ')}. No se bloquea: revisalas.`);
  }
  return out;
}

/**
 * R106.3: el aviso de publicar, para confirmar: los estudios que lo usan (con los nombres), cuáles están en campo y, por
 * estudio, las cuotas de entrevista que quedan sin su variable.
 * @param {AvisoPublicar} a
 * @returns {{ titulo: string, estudios: string[], lineas: string[] }}
 */
export function textoAvisoPublicar(a) {
  const n = a.estudios.length;
  const titulo = n
    ? `Publicar la versión ${a.version} de «${a.nombre}» rige desde ya en ${n === 1 ? 'el estudio que lo usa' : `los ${n} estudios que lo usan`}`
    : `Publicar la versión ${a.version} de «${a.nombre}»: no lo usa ningún estudio todavía`;
  const estudios = a.estudios.map((e) => `${e.codigo} · ${e.nombre ?? ''}${e.en_campo ? ' (en campo)' : e.estado ? ` (${e.estado})` : ''}`);
  const lineas = [];
  for (const e of a.estudios) {
    if (e.cuotas_sin_variable.length) {
      lineas.push(`${e.codigo}: cuotas de entrevista sin su variable: ${e.cuotas_sin_variable.map(textoCuotaSinVariable).join('; ')}.`);
    }
  }
  if (a.estudios.some((e) => e.en_campo)) lineas.push('Las entrevistas nuevas usan la versión nueva; las empezadas siguen con la suya.');
  lineas.push('Una versión publicada no se modifica: las entrevistas quedan atadas a ella. Los cambios posteriores abren una versión nueva.');
  return { titulo, estudios, lineas };
}

/**
 * R106.2: «Quitar» un estudio desde el editor. Uno en campo (activo o pausado) no puede quedar sin cuestionario: hay
 * que elegir el que pasa a usar.
 * @param {EstudioUso} e
 */
export function quitarPideReemplazo(e) {
  return e.estado === 'activo' || e.estado === 'pausado';
}

/**
 * DI-267: las disposiciones de fin (C68) de un cuestionario que usan varios estudios, que pueden tener versiones del
 * diccionario distintas. Se ofrece la unión, en el orden del primero; la que falta en algún estudio dice en cuál, para
 * que se vea antes de elegirla. Avisa y no bloquea.
 * @template {{ codigo: number, etiqueta: string }} D
 * @param {{ codigo: string, disposiciones: D[] }[]} porEstudio
 * @returns {(D & { falta_en?: string[] })[]}
 */
export function unirFinales(porEstudio) {
  /** @type {Map<number, D>} */
  const todas = new Map();
  for (const e of porEstudio) for (const d of e.disposiciones) if (!todas.has(d.codigo)) todas.set(d.codigo, d);
  if (porEstudio.length < 2) return [...todas.values()];
  return [...todas.values()].map((d) => {
    const falta = porEstudio.filter((e) => !e.disposiciones.some((x) => x.codigo === d.codigo)).map((e) => e.codigo);
    return falta.length ? { ...d, etiqueta: `${d.etiqueta} (fuera de lista en ${falta.join(', ')})`, falta_en: falta } : d;
  });
}

/**
 * C106, R106.2: el puesto arma el motor con la versión de la entrevista del caso (la dice el servidor en la ficha y en
 * el intento). Devuelve el id de la versión que hay que pedir, o null si ya es la que está en pantalla.
 * @param {{ id: number }|null|undefined} enPantalla @param {{ id: number }|null|undefined} delCaso
 */
export function versionAPedir(enPantalla, delCaso) {
  return delCaso?.id != null && delCaso.id !== enPantalla?.id ? delCaso.id : null;
}
