"""Administración de estudios: parámetros, modo de discado, franjas y reintentos."""
from __future__ import annotations

from typing import Any

from .. import db
from ..dominio.cuestionario import claves_guia
from ..enrutador import ErrorHttp
from . import sesiones

# Campos que el administrador puede editar. Las versiones de diccionario y
# fórmulas se fijan al activar (trigger estudio_versiones_fijas).
EDITABLES = {
    "nombre", "cliente", "es_estudio", "tipo_marco", "objetivo_completas",
    "modo_discado", "n_inicial", "n_maximo", "abandono_objetivo", "ajuste_automatico",
    "ventana_abandono_min", "min_agentes_predictivo",
    "fuera_marco_habilitado", "umbral_alerta_derivados", "sustitutos_habilitados",
    "ignorar_agendados", "preservar_encuestador", "disparo_automatico", "permite_devolver",
    "tope_intentos_caso", "tope_intentos_franja", "zona_horaria", "proporcion_frescos",
    "version_diccionario", "version_formulas",
    "impedir_telefonos_repetidos",
}
ESTADOS = {"borrador", "activo", "pausado", "cerrado"}


def listar(cur, solo_activos: bool = False) -> list[dict]:
    return db.todos(cur, f"""
        SELECT e.*, (SELECT count(*) FROM invoke.caso c WHERE c.estudio_id = e.id) AS casos,
               (SELECT count(*) FROM invoke.caso_ultima_disp_enc u JOIN invoke.caso c ON c.id = u.caso_id
                 WHERE c.estudio_id = e.id AND u.codigo = 3) AS completas,
               -- C60, R60.4: los números cambiaron después del cierre y nadie lo dio por revisado.
               k.tras_cierre AS corregido_tras_cierre, k.ultima_tras_cierre AS ultima_correccion_tras_cierre
        FROM invoke.estudio e
        CROSS JOIN LATERAL invoke.estudio_correcciones(e.id) k {"WHERE e.estado = 'activo'" if solo_activos else ""}
        ORDER BY e.estado = 'cerrado', e.creado_en DESC""")


def obtener(cur, estudio_id: int) -> dict:
    e = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not e:
        raise ErrorHttp(404, "estudio inexistente")
    e["franjas"] = db.todos(cur, "SELECT nombre, desde, hasta FROM invoke.franja WHERE estudio_id = %s ORDER BY desde", (estudio_id,))
    e["reintentos"] = db.todos(cur, """
        SELECT r.codigo_telefono, d.etiqueta, r.espera_min, r.tope, r.ventana
        FROM invoke.regla_reintento r
        JOIN invoke.estudio e ON e.id = r.estudio_id
        JOIN invoke.disposicion_telefono d ON d.version_diccionario = e.version_diccionario AND d.codigo = r.codigo_telefono
        WHERE r.estudio_id = %s ORDER BY r.codigo_telefono""", (estudio_id,))
    e["guias"] = db.todos(cur, """
        SELECT g.*, (SELECT count(*) FROM invoke.caso c WHERE c.guia_id = g.id) AS casos,
               (SELECT count(*) FROM invoke.caso c WHERE c.guia_id = g.id AND c.origen <> 'marco') AS fuera_marco
        FROM invoke.guia g WHERE g.estudio_id = %s ORDER BY g.prioridad DESC, g.id""", (estudio_id,))
    e["encuestadores"] = db.todos(cur, """
        SELECT u.uid, u.nombre, u.email, u.activo FROM invoke.estudio_usuario eu JOIN invoke.usuario u ON u.uid = eu.usuario_uid
        WHERE eu.estudio_id = %s ORDER BY u.nombre""", (estudio_id,))
    return e


def crear(cur, datos: dict[str, Any], autor: str) -> dict:
    if not datos.get("codigo") or not datos.get("nombre"):
        raise ErrorHttp(400, "el estudio necesita código y nombre")
    campos = {k: v for k, v in datos.items() if k in EDITABLES | {"codigo"}}
    cols = ", ".join(campos)
    marcas = ", ".join(["%s"] * len(campos))
    e = db.uno(cur, f"INSERT INTO invoke.estudio ({cols}) VALUES ({marcas}) RETURNING *", tuple(campos.values()))
    db.evento(cur, "estudio_modificado", estudio_id=e["id"], autor=autor, datos={"accion": "creado", "campos": campos})
    return e


def actualizar(cur, estudio_id: int, datos: dict[str, Any], autor: str) -> dict:
    actual = obtener(cur, estudio_id)
    cambios = {k: v for k, v in datos.items() if k in EDITABLES and actual.get(k) != v}
    desconocidos = set(datos) - EDITABLES - {"estado", "franjas", "reintentos"}
    if desconocidos:
        raise ErrorHttp(400, f"campos no editables: {', '.join(sorted(desconocidos))}")
    # C25, R25.1: el disparo automático es solo de preview. La base lo rechaza con un CHECK; acá se
    # dice con palabras. Pasar a otro modo sin tocar el disparo lo apaga solo (tg_estudio_disparo).
    modo = datos.get("modo_discado", actual["modo_discado"])
    if datos.get("disparo_automatico") and modo != "preview":
        raise ErrorHttp(400, "el disparo automático es solo para preview: «Preview con disparo automático»")
    if cambios:
        sets = ", ".join(f"{k} = %s" for k in cambios)
        cur.execute(f"UPDATE invoke.estudio SET {sets} WHERE id = %s", (*cambios.values(), estudio_id))
    avisos: list[str] = []
    if "estado" in datos and datos["estado"] != actual["estado"]:
        avisos = cambiar_estado(cur, estudio_id, datos["estado"], autor)
        cambios["estado"] = datos["estado"]
    # C61, R61.6: prender el parámetro con repetidos ya cargados avisa cuántos hay; no borra ni fusiona nada.
    if cambios.get("impedir_telefonos_repetidos") is True:
        n = len(telefonos_repetidos(cur, estudio_id))
        if n:
            avisos.append(aviso_repetidos(n))
    if "franjas" in datos:
        _franjas(cur, estudio_id, datos["franjas"])
        cambios["franjas"] = datos["franjas"]
    if "reintentos" in datos:
        _reintentos(cur, estudio_id, datos["reintentos"])
        cambios["reintentos"] = datos["reintentos"]
    if cambios:
        db.evento(cur, "estudio_modificado", estudio_id=estudio_id, autor=autor,
                  datos={"accion": "parametros", "cambios": {k: _json(v) for k, v in cambios.items()}})
    return {**obtener(cur, estudio_id), "avisos": avisos}


def _json(v):
    import decimal

    return float(v) if isinstance(v, decimal.Decimal) else v


def cambiar_estado(cur, estudio_id: int, estado: str, autor: str) -> list[str]:
    """Cambia el estado. Devuelve los avisos que no bloquean el cambio."""
    if estado not in ESTADOS:
        raise ErrorHttp(400, "estado inválido")
    avisos: list[str] = []
    if estado == "activo":
        vig = db.uno(cur, "SELECT definicion FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (estudio_id,))
        if not vig:
            raise ErrorHttp(409, "no se activa un estudio sin cuestionario publicado")
        avisos = propiedades_sin_cargar(cur, estudio_id, vig["definicion"])
    # La base libera las reservas al cerrar, con quién lo hizo (0022).
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (autor,))
    cur.execute(
        """UPDATE invoke.estudio SET estado = %s,
               cerrado_en = CASE WHEN %s = 'cerrado' THEN now() ELSE NULL END
           WHERE id = %s""", (estado, estado, estudio_id))
    if estado in sesiones.POR_ESTADO:
        # C19, R19.3: quien trabajaba en el estudio vuelve a elegir estudio; una llamada en curso
        # termina y se clasifica.
        r = sesiones.cerrar_por_estudio(cur, estudio_id, estado, autor)
        if r["en_llamada"]:
            n = len(r["en_llamada"])
            avisos.append(f"{n} encuestador{'es' if n > 1 else ''} en llamada: la terminan, la clasifican y "
                          "recién ahí salen del estudio.")
    return avisos


def propiedades_sin_cargar(cur, estudio_id: int, definicion: dict) -> list[str]:
    """C13, P1: propiedades que el cuestionario cita y ninguna guía del estudio carga.

    Avisa y no bloquea: puede ser una guía que todavía no se cargó.
    """
    claves = claves_guia(definicion)
    if not claves:
        return []
    faltan = db.todos(cur, """
        SELECT k.clave FROM unnest(%s::text[]) WITH ORDINALITY AS k(clave, n)
        WHERE NOT EXISTS (SELECT 1 FROM invoke.caso_propiedad v
                          JOIN invoke.propiedad_guia p ON p.id = v.propiedad_id
                          JOIN invoke.caso c ON c.id = v.caso_id
                          WHERE p.clave = k.clave AND c.estudio_id = %s)
        ORDER BY k.n""", (claves, estudio_id))
    return [f"El cuestionario usa {{guia.{f['clave']}}} y ninguna guía del estudio carga esa propiedad: "
            "el speech la va a mostrar vacía hasta que se cargue." for f in faltan]


def _franjas(cur, estudio_id: int, franjas: list[dict]) -> None:
    if not franjas:
        raise ErrorHttp(400, "el estudio necesita al menos una franja")
    cur.execute("DELETE FROM invoke.franja WHERE estudio_id = %s", (estudio_id,))
    for f in franjas:
        cur.execute("INSERT INTO invoke.franja (estudio_id, nombre, desde, hasta) VALUES (%s, %s, %s, %s)",
                    (estudio_id, f["nombre"], f["desde"], f["hasta"]))


def _reintentos(cur, estudio_id: int, reglas: list[dict]) -> None:
    for r in reglas:
        cur.execute(
            """INSERT INTO invoke.regla_reintento (estudio_id, codigo_telefono, espera_min, tope, ventana)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (estudio_id, codigo_telefono)
               DO UPDATE SET espera_min = EXCLUDED.espera_min, tope = EXCLUDED.tope, ventana = EXCLUDED.ventana""",
            (estudio_id, r["codigo_telefono"], r["espera_min"], r.get("tope"), r["ventana"]))


def asignar_encuestadores(cur, estudio_id: int, uids: list[str], autor: str | None = None) -> dict:
    """Deja asignados exactamente estos. Solo se tocan los que cambian: sacar a alguien libera sus
    reservas en el estudio, y a un usuario desactivado no se lo puede sumar (los dos en la base,
    0022); uno desactivado que ya estaba asignado se queda, para cuando lo reactiven. Sacar a alguien
    que está trabajando en el estudio lo saca de él (C56): devuelve qué sesiones se cerraron y cuáles
    se cierran al clasificar la llamada que tienen."""
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (autor or "sistema",))
    quitados = [f["usuario_uid"] for f in db.todos(cur, """
        DELETE FROM invoke.estudio_usuario WHERE estudio_id = %s AND NOT (usuario_uid = ANY(%s))
        RETURNING usuario_uid""", (estudio_id, list(uids)))]
    nuevos = db.todos(cur, """SELECT u.uid, u.nombre, u.activo FROM unnest(%s::text[]) AS x(uid)
                              JOIN invoke.usuario u ON u.uid = x.uid
                              WHERE NOT EXISTS (SELECT 1 FROM invoke.estudio_usuario eu
                                                WHERE eu.estudio_id = %s AND eu.usuario_uid = x.uid)""",
                      (list(uids), estudio_id))
    inactivos = [n["nombre"] for n in nuevos if not n["activo"]]
    if inactivos:
        raise ErrorHttp(409, f"un usuario desactivado no se puede asignar a un estudio: {', '.join(inactivos)}")
    for n in nuevos:
        cur.execute("INSERT INTO invoke.estudio_usuario (estudio_id, usuario_uid) VALUES (%s, %s)", (estudio_id, n["uid"]))
    # C56, R56.4: quien estaba trabajando en el estudio sale de él.
    if not quitados:
        return {"cerradas": [], "en_llamada": []}
    return sesiones.cerrar_quitados(cur, estudio_id, quitados, autor or "sistema")


def consecuencias_quitar(cur, estudio_id: int, uids: list[str]) -> dict:
    """C56, R56.3: lo que pasa si se quita a estos del estudio. Las cuentas las hace la base."""
    if not db.uno(cur, "SELECT 1 FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    return db.uno(cur, "SELECT invoke.consecuencias_quitar_encuestadores(%s, %s) AS c", (estudio_id, list(uids)))["c"]


def catalogo(cur, estudio_id: int) -> dict:
    """Diccionario vigente del estudio (con su versión), para la estación y la administración."""
    v = db.uno(cur, "SELECT version_diccionario FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not v:
        raise ErrorHttp(404, "estudio inexistente")
    ver = v["version_diccionario"]
    return {
        "version": ver,
        "telefono": db.todos(cur, "SELECT * FROM invoke.disposicion_telefono WHERE version_diccionario = %s ORDER BY codigo", (ver,)),
        "encuesta": db.todos(cur, "SELECT * FROM invoke.disposicion_encuesta WHERE version_diccionario = %s ORDER BY codigo", (ver,)),
    }


def telefonos_repetidos(cur, estudio_id: int) -> list[dict]:
    """C61, R61.5: los números que ya están en más de un caso del estudio, con sus casos. Solo para ver
    y decidir: no se corrige nada desde acá (no-objetivo de C61)."""
    if not db.uno(cur, "SELECT 1 FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    return db.todos(cur, "SELECT * FROM invoke.telefonos_repetidos(%s)", (estudio_id,))


def aviso_repetidos(n: int) -> str:
    """R61.6: el mismo texto antes de confirmar (en la pantalla) y después de guardar."""
    return (f"Este estudio ya tiene {n} {'número repetido' if n == 1 else 'números repetidos'} en más de un caso. "
            "El parámetro rige de acá en adelante: no borra ni fusiona los que ya están.")
