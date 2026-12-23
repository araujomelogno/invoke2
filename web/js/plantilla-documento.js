// @ts-check
/**
 * C81 (specs/INVOKE 2 — C81 a C89 lo que quedó pendiente del editor y el simulador.md, R39.5 → R81.1 a
 * R81.3): Administración → Plantilla del documento. El logo, la tipografía, el color y el pie con que sale
 * el documento Word/PDF del cuestionario. Sin DOM, para probarlo con node --test; la vista está en admin.js.
 *
 * «Plantilla» a secas es la del discado (Telefonía): esta es la del documento. Las mismas reglas las
 * comprueba la base (0038); acá se avisan antes de mandar.
 */
import { escapar as esc } from './formato.js';

/** Las tipografías que el sistema ya usa (web/css/equipos.css). Marca del verificador de despliegues. */
export const TIPOGRAFIAS = ['Montserrat', 'Arial'];
export const MAX_LOGO_BYTES = 1024 * 1024;
export const TIPOS_LOGO = ['image/png', 'image/jpeg'];
export const PIE_DEFECTO = 'Equipos Consultores';
export const COLOR_DEFECTO = '#E96436';
export const MARCA_BORRADOR = 'BORRADOR — no es la versión que se aplica';
export const AVISO_SIN_DESPLIEGUE = 'Se aplica a la próxima exportación de cualquier cuestionario; no hace falta desplegar.';

/**
 * Por qué no sirve el archivo elegido como logo, o null si sirve.
 * @param {{type: string, size: number}} f
 * @returns {string|null}
 */
export function problemaLogo(f) {
  if (!TIPOS_LOGO.includes(f.type)) return 'El logo tiene que ser PNG o JPEG.';
  if (f.size > MAX_LOGO_BYTES) return 'El logo pesa más de 1 MB.';
  if (f.size === 0) return 'El archivo está vacío.';
  return null;
}

/**
 * Por qué no sirve el pie, o null.
 * @param {string} pie
 * @returns {string|null}
 */
export function problemaPie(pie) {
  const t = pie.trim();
  if (!t) return 'El pie no puede quedar vacío.';
  if (t.length > 200) return 'El pie tiene más de 200 caracteres.';
  if (/[\r\n]/.test(t)) return 'El pie va en una sola línea.';
  // Los mismos que rechaza el CHECK de 0038: el Word no admite caracteres de control.
  if (/[\u0001-\u001f\u007f-\u009f\ufffe\uffff]/.test(t)) return 'El pie no puede tener caracteres de control.';
  return null;
}

/**
 * El cuerpo del PUT /api/plantilla-documento. Sin la clave «logo» si el logo no cambió (la API conserva el
 * que estaba); con «logo»: null si se marcó «Sin logo».
 * @param {{pie: string, tipografia: string, color: string}} form
 * @param {string|null} logoNuevo el logo nuevo en base64, sin el prefijo data:, o null si no se eligió otro
 * @param {boolean} sinLogo
 * @returns {{pie: string, tipografia: string, color: string, logo?: string|null}}
 */
export function cuerpoPlantilla(form, logoNuevo, sinLogo) {
  /** @type {{pie: string, tipografia: string, color: string, logo?: string|null}} */
  const c = { pie: form.pie.trim(), tipografia: form.tipografia, color: form.color.toUpperCase() };
  if (sinLogo) c.logo = null;
  else if (logoNuevo) c.logo = logoNuevo;
  return c;
}

/** @param {string} t */
const familia = (t) => (t === 'Arial' ? 'Arial,sans-serif' : `'${t}',Arial,sans-serif`);

/**
 * La vista previa: la portada y el pie del documento, como salen con esta plantilla.
 * @param {{logo: string|null, tipografia: string, color: string, pie: string}} p logo como data URI
 * @param {boolean} [borrador]
 */
export function htmlVistaPrevia(p, borrador = false) {
  const color = /^#[0-9A-Fa-f]{6}$/.test(p.color) ? p.color : COLOR_DEFECTO;
  const tipo = TIPOGRAFIAS.includes(p.tipografia) ? p.tipografia : TIPOGRAFIAS[0];
  return `<div class="plantilla-hoja" style="background:#fff;color:#3a3838;border:1px solid var(--line,#ddd);border-radius:6px;padding:1.2rem 1.4rem;font-family:${familia(tipo)}">
    ${p.logo ? `<img class="plantilla-logo" src="${esc(p.logo)}" alt="Logo" style="display:block;max-width:6cm;max-height:2.5cm;margin-bottom:.8rem" />` : '<div class="small muted plantilla-sin-logo">(sin logo)</div>'}
    <div class="plantilla-titulo" style="color:${color};font-size:1.6rem;font-weight:700;margin-bottom:.2rem">Nombre del cuestionario</div>
    <div class="small">EST-01 · Estudio · Versión 3 · publicada el 01/12/2026</div>
    <div style="border-bottom:2px solid ${color};font-weight:700;margin:1rem 0 .4rem;padding-bottom:.2rem">Bloque B1</div>
    <div class="small muted">P1 · una respuesta…</div>
    <div class="plantilla-pie" style="text-align:center;font-size:.75rem;margin-top:1.4rem;border-top:1px dashed #ccc;padding-top:.4rem">${esc(p.pie.trim())}${borrador ? `<br><b style="color:#c0392b">${esc(MARCA_BORRADOR)}</b>` : ''}</div>
  </div>`;
}

/**
 * La pantalla: el formulario (administración) o la lectura (investigación), con la vista previa.
 * @param {any} p lo que devuelve GET /api/plantilla-documento
 * @param {boolean} puedeEditar
 * @param {(t: any) => string} [fecha] cómo se escribe la fecha (fechaHora de comun.js)
 */
export function htmlPlantilla(p, puedeEditar, fecha = (t) => String(t ?? '')) {
  const estado = !p.creado_en
    ? '<div class="alert alert-info">Todavía no se cargó una plantilla: los documentos salen con el formato de siempre, sin logo.</div>'
    : p.activa
      ? `<div class="alert alert-success">Vigente desde ${esc(fecha(p.creado_en))} · ${esc(p.creado_por)}. ${esc(AVISO_SIN_DESPLIEGUE)}</div>`
      : `<div class="alert alert-warn">Sin plantilla desde ${esc(fecha(p.creado_en))} · ${esc(p.creado_por)}: los documentos salen con el formato de siempre. Guardar la vuelve a aplicar.</div>`;
  const dis = puedeEditar ? '' : ' disabled';
  const logo = p.logo ? `${esc(p.logo_tipo === 'image/jpeg' ? 'JPEG' : 'PNG')}, ${p.logo_ancho_px} × ${p.logo_alto_px} px` : 'Sin logo';
  return `${estado}
  <div class="grid-2" style="align-items:start">
    <div class="card"><div class="card-header"><span class="card-header-title">Plantilla</span></div><div class="card-body">
      <div class="form-group"><label>Logo</label>
        <div class="small muted" id="pl-logo-actual">${logo}</div>
        ${puedeEditar ? `<input type="file" id="pl-logo" accept="${TIPOS_LOGO.join(',')}" />
        <label class="small" style="display:flex;gap:.4rem;align-items:center;margin-top:.3rem"><input type="checkbox" id="pl-sin-logo" /> Sin logo</label>
        <div class="field-hint">PNG o JPEG de hasta 1 MB, mejor con fondo transparente. Reemplaza el actual al guardar.</div>` : ''}
      </div>
      <div class="form-group"><label for="pl-tipografia">Tipografía</label>
        <select class="fselect" id="pl-tipografia"${dis}>${TIPOGRAFIAS.map((t) => `<option${t === p.tipografia ? ' selected' : ''}>${esc(t)}</option>`).join('')}</select></div>
      <div class="form-group"><label for="pl-color">Color de los títulos</label>
        <input type="color" id="pl-color" value="${esc(String(p.color || COLOR_DEFECTO).toLowerCase())}"${dis} /></div>
      <div class="form-group"><label for="pl-pie">Pie de página</label>
        <input type="text" id="pl-pie" maxlength="200" value="${esc(p.pie)}"${dis} />
        <div class="field-hint">Va al pie de cada página. En un borrador, debajo, la marca «BORRADOR».</div></div>
      ${puedeEditar ? `<div class="row"><button class="btn btn-orange" id="pl-guardar">Guardar</button>
        ${p.activa ? '<button class="btn btn-outline" id="pl-quitar">Quitar la plantilla</button>' : ''}</div>` : '<p class="small muted">Solo administración cambia la plantilla.</p>'}
    </div></div>
    <div class="card"><div class="card-header"><span class="card-header-title">Vista previa</span>
      <label class="small" style="display:flex;gap:.4rem;align-items:center"><input type="checkbox" id="pl-previa-borrador" /> como borrador</label></div>
      <div class="card-body" id="pl-previa">${htmlVistaPrevia(p)}</div></div>
  </div>`;
}
