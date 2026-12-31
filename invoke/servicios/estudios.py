"""Administración de estudios: parámetros, modo de discado, franjas y reintentos."""
from __future__ import annotations

from typing import Any

from .. import db
from ..dominio.cuestionario import claves_guia
from ..enrutador import ErrorHttp
from . import recalculo, sesiones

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
    "modo_suplentes",
    # C99, R99.1: minutos sin interacción, con un caso y sin llamada, antes del aviso y la pausa. Se cambia en
    # caliente; R99.2: rige para los tramos que empiezan después (cada tramo guarda la suya).
    "tolerancia_inactividad_min",
    # C100, R100.8: el control de franjas (prendido por defecto). Apagado, los reintentos solo respetan la espera.
    "control_franjas",
    # C105, R105.2: «Llamar automáticamente a los teléfonos secundarios». No mueve casos: no está en RECALCULABLES.
    "llamar_secundarios",
}
MODOS_SUPLENTES = ("uno_a_uno", "cuota", "libre")
ESTADOS = {"borrador", "activo", "pausado", "cerrado"}
TIPOS_DIA = ("semana", "sabado", "domingo")
ORDEN_TIPO_DIA = "array_position(ARRAY['semana', 'sabado', 'domingo'], tipo_dia)"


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


MAX_BUSQUEDA = 20
MAX_RECIENTES = 8
_CAMPOS_BUSQUEDA = "e.id, e.codigo, e.nombre, e.cliente, e.estado, e.creado_en"


def buscar(cur, texto: str | None, limite: int = MAX_BUSQUEDA) -> dict:
    """C70, R70.1 y R70.2: los estudios cuyo código, nombre o cliente contienen el texto, sin
    distinguir tildes, con tope. Los mismos que lista `listar` (sin filtro por persona), sin los
    conteos: el editor no espera a contar casos para abrir."""
    limite = max(1, min(int(limite or MAX_BUSQUEDA), 100))
    t = (texto or "").strip()
    filtro, params = "", []
    if t:
        filtro = """WHERE translate(lower(e.codigo || ' ' || e.nombre || ' ' || coalesce(e.cliente, '')), 'áéíóúüñ', 'aeiouun')
                    LIKE '%%' || translate(lower(%s), 'áéíóúüñ', 'aeiouun') || '%%'"""
        params.append(t)
    filas = db.todos(cur, f"""SELECT {_CAMPOS_BUSQUEDA} FROM invoke.estudio e {filtro}
                              ORDER BY lower(e.codigo) = lower(%s) DESC, e.estado = 'cerrado', e.creado_en DESC, e.id DESC
                              LIMIT %s""", (*params, t, limite + 1))
    return {"estudios": filas[:limite], "hay_mas": len(filas) > limite}


def recientes(cur, uid: str, limite: int = MAX_RECIENTES) -> list[dict]:
    """C70, R70.3: los estudios que esa persona abrió en el editor o cuyo borrador guardó, el último
    primero. Sale de la presencia del editor (C72) y de quién guardó cada borrador. C106: desde que el editor trabaja
    por cuestionario, abrir un estudio con cuestionario late en la presencia del cuestionario y el borrador es de un
    cuestionario: cuentan para cada estudio que usa ese cuestionario. La presencia por estudio queda para los que no
    tienen cuestionario."""
    return db.todos(cur, f"""
        SELECT {_CAMPOS_BUSQUEDA}, r.cuando FROM (
          SELECT estudio_id, max(cuando) AS cuando FROM (
            SELECT estudio_id, visto_en AS cuando FROM invoke.presencia_editor WHERE usuario_uid = %(u)s
            UNION ALL
            SELECT ec.estudio_id, p.visto_en FROM invoke.presencia_cuestionario p
            JOIN invoke.estudio_cuestionario_vigente ec ON ec.base_id = p.base_id
            WHERE p.usuario_uid = %(u)s
            UNION ALL
            SELECT ec.estudio_id, q.guardado_en FROM invoke.cuestionario q
            JOIN invoke.estudio_cuestionario_vigente ec ON ec.base_id = q.base_id
            WHERE q.creado_por = %(u)s
          ) x GROUP BY estudio_id
        ) r JOIN invoke.estudio e ON e.id = r.estudio_id
        ORDER BY r.cuando DESC LIMIT %(n)s""", {"u": uid, "n": limite})


def presencia(cur, estudio_id: int, uid: str) -> list[dict]:
    """C72: late (la persona tiene el editor abierto) y devuelve quién más lo tiene abierto, con
    nombre y desde cuándo. No es un hecho: no va al log (R72.4). No reserva nada (R72.3)."""
    if not db.uno(cur, "SELECT 1 FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    return db.todos(cur, "SELECT * FROM invoke.presencia_editor_latir(%s, %s)", (estudio_id, uid))


def presencia_cuestionario(cur, base_id: int, uid: str) -> list[dict]:
    """C106: la presencia del editor por cuestionario (C72): quien lo abre desde cualquier estudio lo ve."""
    if not db.uno(cur, "SELECT 1 FROM invoke.cuestionario_base WHERE id = %s", (base_id,)):
        raise ErrorHttp(404, "cuestionario inexistente")
    return db.todos(cur, "SELECT * FROM invoke.presencia_cuestionario_latir(%s, %s)", (base_id, uid))


def salir_del_cuestionario(cur, base_id: int, uid: str) -> None:
    cur.execute("""UPDATE invoke.presencia_cuestionario SET visto_en = now() - invoke.vencimiento_presencia_editor() - interval '1 second'
                   WHERE base_id = %s AND usuario_uid = %s""", (base_id, uid))


def salir_del_editor(cur, estudio_id: int, uid: str) -> None:
    """Al cerrar la pestaña o cambiar de estudio: deja de figurar para los demás enseguida. La fila
    queda (vencida) porque es lo que dice qué estudios abrió la persona (R70.3)."""
    cur.execute("""UPDATE invoke.presencia_editor SET visto_en = now() - invoke.vencimiento_presencia_editor() - interval '1 second'
                   WHERE estudio_id = %s AND usuario_uid = %s""", (estudio_id, uid))


def obtener_basico(cur, estudio_id: int) -> dict:
    """La fila del estudio, o 404."""
    e = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not e:
        raise ErrorHttp(404, "estudio inexistente")
    return e


def obtener(cur, estudio_id: int) -> dict:
    e = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not e:
        raise ErrorHttp(404, "estudio inexistente")
    e["franjas"] = db.todos(cur, f"""SELECT tipo_dia, nombre, desde, hasta FROM invoke.franja WHERE estudio_id = %s
                                     ORDER BY {ORDEN_TIPO_DIA}, desde""", (estudio_id,))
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
    # C93: cuántos casos de cada guía de suplentes no entraron todavía (del registro, regla 2).
    sin_usar = reserva_sin_usar(cur, estudio_id)
    for g in e["guias"]:
        g["sin_usar"] = sin_usar.get(g["id"], 0) if g["de_suplentes"] else None
    e["suplentes"] = suplentes(cur, e, sin_usar)
    e["encuestadores"] = db.todos(cur, """
        SELECT u.uid, u.nombre, u.email, u.activo FROM invoke.estudio_usuario eu JOIN invoke.usuario u ON u.uid = eu.usuario_uid
        WHERE eu.estudio_id = %s ORDER BY u.nombre""", (estudio_id,))
    # C100, P1: el último recálculo, para la línea de estado junto a Guardar.
    e["recalculo"] = recalculo.estado(cur, estudio_id)
    # C106, R106.2: el cuestionario que usa (sin columna en estudio: el pacer y la sala leen la fila con SELECT *).
    from .cuestionarios import resumen_de_estudio

    e["cuestionario"] = resumen_de_estudio(cur, estudio_id)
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
    # C100, R100.1: quién guardó, para el `recalculo_iniciado` que deja la base si cambia algo que recalcula.
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (autor,))
    actual = obtener(cur, estudio_id)
    cambios = {k: v for k, v in datos.items() if k in EDITABLES and actual.get(k) != v}
    desconocidos = set(datos) - EDITABLES - {"estado", "franjas", "reintentos", "condiciones_suplente"}
    if desconocidos:
        raise ErrorHttp(400, f"campos no editables: {', '.join(sorted(desconocidos))}")
    # C93, R93.2: el modo de suplentes queda fijo con la primera llamada. La base lo rechaza igual
    # (estudio_modo_suplentes_fijo); acá con las mismas palabras y un 409.
    if "modo_suplentes" in cambios:
        if cambios["modo_suplentes"] not in MODOS_SUPLENTES:
            raise ErrorHttp(400, "el modo de suplentes es uno a uno, por cuota o libre")
        primera = db.uno(cur, """SELECT to_char(invoke.estudio_primera_llamada(id) AT TIME ZONE zona_horaria, 'DD/MM/YYYY HH24:MI') AS t
                                FROM invoke.estudio WHERE id = %s""", (estudio_id,))["t"]
        if primera is not None:
            raise ErrorHttp(409, texto_modo_suplentes_fijo(primera))
    # C99, R99.1: la base lo rechaza con un CHECK (1 a 60); acá se dice con palabras.
    if "tolerancia_inactividad_min" in cambios:
        t = cambios["tolerancia_inactividad_min"]
        if isinstance(t, bool) or not isinstance(t, (int, float)) or t != int(t) or not 1 <= t <= 60:
            raise ErrorHttp(400, "la tolerancia de inactividad son minutos enteros, de 1 a 60")
        cambios["tolerancia_inactividad_min"] = int(t)
    if "llamar_secundarios" in cambios and not isinstance(cambios["llamar_secundarios"], bool):
        raise ErrorHttp(400, "llamar a los secundarios es prendido (true) o apagado (false)")
    _validar_recalculables(cambios)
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
        cambiadas = _franjas(cur, estudio_id, datos["franjas"])
        if cambiadas:
            cambios["franjas"] = cambiadas
    if "reintentos" in datos:
        # C100: solo las reglas que cambiaron (antes, cada Guardar dejaba todas en estudio_modificado).
        cambiadas = _reintentos(cur, estudio_id, datos["reintentos"])
        if cambiadas:
            cambios["reintentos"] = cambiadas
    if "condiciones_suplente" in datos:
        cambiadas = _condiciones_suplente(cur, estudio_id, datos["condiciones_suplente"])
        if cambiadas:
            cambios["condiciones_suplente"] = cambiadas
    # C93: pasar a uno a uno con una reserva cargada sin ranuras avisa; no bloquea (el modo todavía no rige).
    if cambios.get("modo_suplentes") == "uno_a_uno":
        n = db.uno(cur, """SELECT count(*)::int AS n FROM invoke.caso c JOIN invoke.guia g ON g.id = c.guia_id AND g.de_suplentes
                           WHERE c.estudio_id = %s AND c.sustituto IS NULL""", (estudio_id,))["n"]
        if n:
            avisos.append(f"{n} casos de las guías de suplentes no tienen ranura (sustituto): en uno a uno no van a entrar nunca. "
                          "Cargá la reserva otra vez con la ranura de cada titular.")
    if cambios:
        db.evento(cur, "estudio_modificado", estudio_id=estudio_id, autor=autor,
                  datos={"accion": "parametros", "cambios": {k: _json(v) for k, v in cambios.items()}})
    # C100, R100.1: si cambió algo de lo que usa el recálculo, la base deja un recálculo pendiente (uno por guardado).
    # La ruta lanza el trabajo después del commit.
    iniciados = recalculo.confirmar(cur)
    return {**obtener(cur, estudio_id), "avisos": avisos, "recalculo_iniciado": iniciados[0] if iniciados else None}


def _validar_recalculables(cambios: dict) -> None:
    """Lo que la base rechazaría de los parámetros que recalculan, dicho con palabras. Lo usan el guardado y el aviso
    (R100.2: el aviso valida lo mismo que va a validar el guardado)."""
    # C100, R100.8: el control de franjas es prendido o apagado.
    if "control_franjas" in cambios and not isinstance(cambios["control_franjas"], bool):
        raise ErrorHttp(400, "el control de franjas es prendido (true) o apagado (false)")
    for k, texto in (("tope_intentos_caso", "el tope de intentos por caso"), ("tope_intentos_franja", "el tope por franja")):
        if k in cambios:
            v = cambios[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or v < 1:
                raise ErrorHttp(400, f"{texto} es un número entero mayor que cero")
            cambios[k] = int(v)
    if "objetivo_completas" in cambios and cambios["objetivo_completas"] is not None:
        v = cambios["objetivo_completas"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or v < 1:
            raise ErrorHttp(400, "el objetivo de completas es un número entero mayor que cero")
        cambios["objetivo_completas"] = int(v)
    if "zona_horaria" in cambios and not (isinstance(cambios["zona_horaria"], str) and cambios["zona_horaria"].strip()):
        raise ErrorHttp(400, "la zona horaria es un nombre como America/Montevideo")


# R100.1: lo que del cuerpo del PATCH cambia la foto del recálculo (`invoke.config_recalculo`).
RECALCULABLES = ("tope_intentos_caso", "tope_intentos_franja", "control_franjas", "zona_horaria", "objetivo_completas")


def consecuencias(cur, estudio_id: int, datos: dict[str, Any]) -> dict:
    """C100, R100.2: lo que haría el recálculo si se guardara `datos` (el mismo cuerpo que el PATCH; solo cuenta lo
    que recalcula), con la misma función que la corrida y sin escribir nada ni tomar candados del estudio.
    `dispara` es falso si no cambia nada de lo que usa el recálculo, si el estudio está cerrado o si todavía no
    llamó (R100.1)."""
    actual = db.uno(cur, f"SELECT {', '.join(RECALCULABLES)} FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not actual:
        raise ErrorHttp(404, "estudio inexistente")
    propuesta: dict[str, Any] = {k: datos[k] for k in RECALCULABLES if k in datos and datos[k] != actual[k]}
    _validar_recalculables(propuesta)
    if "franjas" in datos and not _sin_franjas_y_sigue_sin(cur, estudio_id, datos["franjas"]):
        if not datos["franjas"]:
            raise ErrorHttp(400, "el estudio necesita al menos una franja")
        propuesta["franjas"] = [{"tipo_dia": t, "nombre": n, "desde": d, "hasta": h}
                                for t, n, d, h in normalizar_franjas(datos["franjas"])]
    if "reintentos" in datos:
        propuesta["reglas"] = _validar_reglas(datos["reintentos"])
    return recalculo.consecuencias_de(cur, estudio_id, propuesta)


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


def _hhmm(v) -> str:
    """«09:00», «09:00:00» o un time, como «09:00:00»: para comparar lo que llega con lo guardado."""
    t = str(v or "").strip()
    return t if len(t) == 8 else f"{t}:00" if len(t) == 5 else t


def normalizar_franjas(franjas: list[dict]) -> list[tuple[str, str, str, str]]:
    """C67, R67.1: cada franja con su tipo de día. Una sin tipo de día vale para los tres (como las
    de antes de C67). Ordenadas, para comparar con lo guardado."""
    salida: set[tuple[str, str, str, str]] = set()
    for f in franjas:
        nombre = str(f.get("nombre") or "").strip()
        if not nombre:
            raise ErrorHttp(400, "cada franja necesita un nombre")
        tipos = [f["tipo_dia"]] if f.get("tipo_dia") else list(TIPOS_DIA)
        for t in tipos:
            if t not in TIPOS_DIA:
                raise ErrorHttp(400, f"tipo de día inválido: {t} (semana, sabado o domingo)")
            if _hhmm(f.get("hasta")) <= _hhmm(f.get("desde")):
                raise ErrorHttp(400, f"la franja «{nombre}» ({t}) termina antes de empezar")
            clave = (t, nombre)
            if any((x[0], x[1]) == clave for x in salida):
                raise ErrorHttp(400, f"la franja «{nombre}» está dos veces en {t}")
            salida.add((t, nombre, _hhmm(f.get("desde")), _hhmm(f.get("hasta"))))
    return sorted(salida)


def _sin_franjas_y_sigue_sin(cur, estudio_id: int, franjas) -> bool:
    """C100, R100.8: un estudio sin franjas (heredado o armado por SQL) guarda sus parámetros como cualquier otro: la
    pantalla manda las franjas con cada «Guardar» y, si no tiene ninguna, manda la lista vacía. Eso no es borrarlas."""
    return not franjas and db.uno(cur, "SELECT NOT EXISTS (SELECT 1 FROM invoke.franja WHERE estudio_id = %s) AS sin",
                                  (estudio_id,))["sin"]


def _franjas(cur, estudio_id: int, franjas: list[dict]) -> dict | None:
    """Reescribe las franjas si cambiaron. Devuelve {antes, despues} (cada franja como {tipo_dia, nombre, desde,
    hasta}) para el hecho estudio_modificado, o None si no cambiaron. Sin cambios no toca la tabla: la pantalla
    manda las franjas con cada «Guardar». C100, R100.5: se pueden cambiar con el estudio en campo; cada llamada ya
    hecha conserva en los reportes la franja en que se hizo (la guardó al originarse). Borrarlas todas no se puede;
    un estudio que ya no tenía ninguna y manda la lista vacía no cambia (R100.8)."""
    if _sin_franjas_y_sigue_sin(cur, estudio_id, franjas):
        return None
    if not franjas:
        raise ErrorHttp(400, "el estudio necesita al menos una franja")
    nuevas = normalizar_franjas(franjas)
    actuales = sorted((f["tipo_dia"], f["nombre"], _hhmm(f["desde"]), _hhmm(f["hasta"])) for f in db.todos(
        cur, "SELECT tipo_dia, nombre, desde::text AS desde, hasta::text AS hasta FROM invoke.franja WHERE estudio_id = %s",
        (estudio_id,)))
    if nuevas == actuales:
        return None
    cur.execute("DELETE FROM invoke.franja WHERE estudio_id = %s", (estudio_id,))
    for t, nombre, desde, hasta in nuevas:
        cur.execute("INSERT INTO invoke.franja (estudio_id, tipo_dia, nombre, desde, hasta) VALUES (%s, %s, %s, %s, %s)",
                    (estudio_id, t, nombre, desde, hasta))
    como_dict = lambda fs: [{"tipo_dia": t, "nombre": n, "desde": d, "hasta": h} for t, n, d, h in fs]  # noqa: E731
    return {"antes": como_dict(actuales), "despues": como_dict(nuevas)}


def texto_modo_suplentes_fijo(primera: str) -> str:
    """R93.2: el mismo texto que la base (estudio_modo_suplentes_fijo). `primera`, en la zona del estudio."""
    return ("El modo de suplentes de este estudio ya no se puede cambiar: quedó fijo con la primera llamada "
            f"({primera}). Cambiarlo dejaría parte de la muestra reemplazada con un criterio y parte con otro.")


def _condiciones_suplente(cur, estudio_id: int, condiciones: list[dict]) -> list[dict]:
    """C93, R93.10: la anulación por estudio de `activa_sustituto`. Cada una es {tabla, codigo,
    levanta}: true o false anula el diccionario para este estudio; null vuelve a lo que dice el
    diccionario. Solo valen las disposiciones de `condiciones_suplente` (las que cierran el caso, de la
    versión del diccionario del estudio). Devuelve las que cambiaron, para el hecho estudio_modificado."""
    if not isinstance(condiciones, list):
        raise ErrorHttp(400, "condiciones_suplente es una lista de {tabla, codigo, levanta}")
    actuales = {(r["tabla"], r["codigo"]): r for r in db.todos(
        cur, "SELECT * FROM invoke.condiciones_suplente(%s)", (estudio_id,))}
    cambiadas = []
    for x in condiciones:
        try:
            clave = (str(x["tabla"]), int(x["codigo"]))
        except (KeyError, TypeError, ValueError):
            raise ErrorHttp(400, "cada condición lleva tabla (telefono o encuesta), codigo y levanta") from None
        levanta = x.get("levanta")
        if levanta not in (True, False, None):
            raise ErrorHttp(400, "levanta es sí, no o vacío (lo que diga el diccionario)")
        actual = actuales.get(clave)
        if actual is None:
            raise ErrorHttp(400, f"la disposición {clave[1]} de {clave[0]} no cierra el caso en el diccionario del estudio")
        if actual["anulacion"] == levanta:
            continue
        if levanta is None:
            cur.execute("DELETE FROM invoke.estudio_condicion_suplente WHERE estudio_id = %s AND tabla = %s AND codigo = %s",
                        (estudio_id, *clave))
        else:
            cur.execute("""INSERT INTO invoke.estudio_condicion_suplente (estudio_id, tabla, codigo, levanta)
                           VALUES (%s, %s, %s, %s)
                           ON CONFLICT (estudio_id, tabla, codigo) DO UPDATE SET levanta = EXCLUDED.levanta""",
                        (estudio_id, *clave, levanta))
        cambiadas.append({"tabla": clave[0], "codigo": clave[1], "levanta": levanta})
    return cambiadas


def reserva_sin_usar(cur, estudio_id: int) -> dict[int, int]:
    """C93: por guía de suplentes, los casos que ningún `suplente_activado` hizo entrar (sobre el
    registro, regla 2: no lee caso_estado)."""
    return {r["guia_id"]: r["n"] for r in db.todos(cur, """
        SELECT c.guia_id, count(*)::int AS n
        FROM invoke.caso c JOIN invoke.guia g ON g.id = c.guia_id AND g.de_suplentes
        WHERE c.estudio_id = %s AND c.id NOT IN (
          SELECT (x.datos ->> 'entrante')::bigint FROM invoke.evento x
          WHERE x.estudio_id = %s AND x.tipo = 'suplente_activado' AND x.datos ->> 'entrante' IS NOT NULL)
        GROUP BY c.guia_id""", (estudio_id, estudio_id))}


def suplentes(cur, e: dict, sin_usar: dict[int, int] | None = None) -> dict:
    """C93: lo que la pantalla necesita del modo de suplentes. `modo_fijo_desde` es la primera llamada
    (R93.2); `condiciones`, una fila por disposición que cierra con lo que dice el diccionario, la
    anulación del estudio y lo que vale (R93.10); `solo_cuotas_por_pregunta` es el aviso de R93.7."""
    if sin_usar is None:
        sin_usar = reserva_sin_usar(cur, e["id"])
    q = db.uno(cur, """SELECT count(*) FILTER (WHERE momento = 'pool')::int AS pool,
                              count(*) FILTER (WHERE momento = 'entrevista')::int AS pregunta
                       FROM invoke.cuota WHERE estudio_id = %s AND activa""", (e["id"],))
    r = db.uno(cur, """SELECT count(DISTINCT g.id)::int AS guias, count(c.id)::int AS casos
                       FROM invoke.guia g LEFT JOIN invoke.caso c ON c.guia_id = g.id
                       WHERE g.estudio_id = %s AND g.de_suplentes""", (e["id"],))
    return {"modo": e["modo_suplentes"],
            "modo_fijo_desde": db.uno(cur, "SELECT invoke.estudio_primera_llamada(%s) AS t", (e["id"],))["t"],
            "condiciones": db.todos(cur, "SELECT * FROM invoke.condiciones_suplente(%s)", (e["id"],)),
            "cuotas_de_pool": q["pool"],
            "solo_cuotas_por_pregunta": q["pool"] == 0 and q["pregunta"] > 0,
            "reserva": {"guias": r["guias"], "casos": r["casos"], "sin_usar": sum(sin_usar.values())}}


VENTANAS = ("misma", "rotar", "cualquiera")


def _entero(v, texto: str, minimo: int = 0, nulo: bool = False):
    if v is None and nulo:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or v < minimo:
        raise ErrorHttp(400, texto)
    return int(v)


def _validar_reglas(reglas) -> list[dict]:
    """Cada regla de reintento: código de disposición, espera en minutos, tope (vacío = sin tope) y ventana. Las
    mismas para el guardado y para el aviso (R100.2)."""
    if not isinstance(reglas, list):
        raise ErrorHttp(400, "reintentos es una lista de reglas")
    salida = []
    for r in reglas:
        if not isinstance(r, dict):
            raise ErrorHttp(400, "cada regla de reintento lleva codigo_telefono, espera_min, tope y ventana")
        cod = _entero(r.get("codigo_telefono"), "cada regla de reintento lleva el código de la disposición")
        if r.get("ventana") not in VENTANAS:
            raise ErrorHttp(400, f"la ventana de la disposición {cod} es misma, rotar o cualquiera")
        salida.append({"codigo_telefono": cod,
                       "espera_min": _entero(r.get("espera_min"), f"la espera de la disposición {cod} son minutos enteros"),
                       "tope": _entero(r.get("tope"), f"el tope de la disposición {cod} es un número entero mayor que cero",
                                       minimo=1, nulo=True),
                       "ventana": r["ventana"]})
    return salida


def _reintentos(cur, estudio_id: int, reglas: list[dict]) -> list[dict]:
    """Guarda solo las reglas que cambiaron (sin cambios no toca la tabla: la pantalla manda todas con cada Guardar)
    y las devuelve con antes y después, para el hecho estudio_modificado."""
    actuales = {r["codigo_telefono"]: r for r in db.todos(cur, """
        SELECT codigo_telefono, espera_min, tope, ventana FROM invoke.regla_reintento WHERE estudio_id = %s""", (estudio_id,))}
    cambiadas = []
    for r in _validar_reglas(reglas):
        a = actuales.get(r["codigo_telefono"])
        despues = {k: r[k] for k in ("espera_min", "tope", "ventana")}
        antes = {k: a[k] for k in ("espera_min", "tope", "ventana")} if a else None
        if antes == despues:
            continue
        cur.execute(
            """INSERT INTO invoke.regla_reintento (estudio_id, codigo_telefono, espera_min, tope, ventana)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (estudio_id, codigo_telefono)
               DO UPDATE SET espera_min = EXCLUDED.espera_min, tope = EXCLUDED.tope, ventana = EXCLUDED.ventana""",
            (estudio_id, r["codigo_telefono"], r["espera_min"], r["tope"], r["ventana"]))
        cambiadas.append({"codigo_telefono": r["codigo_telefono"], "antes": antes, "despues": despues})
    return cambiadas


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


# C68, R68.3: con qué disposiciones puede terminar una regla de flujo del cuestionario. El criterio sale
# del diccionario (docs/Diccionario de disposiciones — INVOKE 2.md) y de lo que la base ya exige, no se
# inventa acá (decisión P-C68a en docs/decisiones.md):
#   - Los códigos 1 y 2 son estados internos, no disposiciones (nota de implementación del diccionario):
#     afuera. La base ya los rechaza como disposición de encuesta.
#   - Las de revisión entran (lo confirmó Equipos): los estados extendidos 13 a 18, aunque el encuestador
#     no los elija en la fila de acciones.
#   - Comportamiento 22, «Termina y agenda» (5 Agendada): cierra el intento y abre un reagendamiento, que
#     necesita la ventana de la agenda. Un cuestionario no la tiene, y la base rechaza una Agendada sin
#     ventana: ofrecerla sería ofrecer un final que nunca se puede confirmar.
_FIN_DE_CUESTIONARIO = """
    SELECT codigo, etiqueta, comportamiento, extendido, comportamiento = 21 AS pide_motivo
    FROM invoke.disposicion_encuesta
    WHERE version_diccionario = %s AND NOT es_estado_interno AND comportamiento <> 22
    ORDER BY extendido, codigo"""


def disposiciones_de_fin(cur, estudio_id: int) -> dict:
    """C68, R68.2: de la versión del diccionario que fijó el estudio, no de la última. El editor las
    ofrece en el desplegable de «terminar con la disposición» y precarga la primera (R68.5)."""
    v = db.uno(cur, "SELECT version_diccionario FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not v:
        raise ErrorHttp(404, "estudio inexistente")
    ver = v["version_diccionario"]
    return {"version": ver, "disposiciones": db.todos(cur, _FIN_DE_CUESTIONARIO, (ver,))}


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
