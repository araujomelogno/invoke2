"""Tabla de rutas de la superficie HTTP (Cloud Functions, ADR-010).

Un único punto de entrada; cada ruta declara qué roles la habilitan. Toda
escritura pasa por invoke.evento o por las funciones de la base.
"""
from __future__ import annotations

import logging

from . import db
from .auth import autenticar
from .config import config
from .enrutador import Enrutador, ErrorHttp, Peticion, Respuesta
from .servicios import (agendas, auditoria, cuestionarios, cuotas, descargas, desde_word, detalle_llamadas, diccionario, documento, estacion, estudios, exportacion, fuera_de_recorrido, grabaciones, inactividad, libreria, liquidacion, lista_negra,
                        mis_numeros, muestra, observabilidad, parametros, plantilla_documento, propiedades, pruebas, recalculo, reclasificar, simulacion,
                        reportes, sesiones, supervision, tablero, tablero_excel, telefonia, tipos_pausa, usuarios)

log = logging.getLogger("invoke.api")

app = Enrutador()
app.autenticar = autenticar

ADMIN = ("administrador",)
GESTION = ("administrador", "supervisor", "investigador")
SUPERV = ("supervisor", "administrador")
ENC = ("encuestador", "supervisor")
INVEST = ("investigador", "administrador")


@app.ruta("GET", "/api/salud", publica=True)
def salud(p: Peticion):
    with db.transaccion() as cur:
        cur.execute("SELECT 1")
    return {"ok": True}


# C57, R57.2: la consulta Cloud Monitoring cada minuto, sin sesión. El cuerpo es solo «ok» o
# «degradado»: no nombra servicios, versiones ni direcciones.
@app.ruta("GET", "/api/salud/sistema", publica=True)
def salud_sistema(p: Peticion):
    try:
        with db.transaccion() as cur:
            ok = observabilidad.salud(cur)
    except Exception:  # noqa: BLE001 — sin base, el sistema está degradado; el detalle va al log
        log.exception("salud del sistema")
        ok = False
    return Respuesta(200 if ok else 503, b"ok" if ok else b"degradado", "text/plain; charset=utf-8",
                     {"Cache-Control": "no-store"})


# C57, R57.4: la pantalla de Observabilidad, solo administrador.
@app.ruta("GET", "/api/observabilidad", *ADMIN)
def ver_observabilidad(p: Peticion):
    with db.transaccion() as cur:
        r = observabilidad.estado(cur)
    # C100, P1: un recálculo trabado (el trabajo no arrancó o se cortó) se vuelve a lanzar al mirarlo.
    if any(x["trabado"] for x in r["recalculos"]["recalculos"]):
        recalculo.lanzar_si_hay(solo_trabados=True)
    return r


@app.ruta("GET", "/api/yo")
def yo(p: Peticion):
    u = p.usuario
    return {"uid": u.uid, "email": u.email, "nombre": u.nombre, "roles": u.roles, "participante_id": u.participante_id}


# ───────────────────────────── administración ─────────────────────────────

@app.ruta("GET", "/api/usuarios", *ADMIN)
def usuarios_listar(p):
    with db.transaccion() as cur:
        return usuarios.listar(cur)


@app.ruta("GET", "/api/usuarios/requisitos", *ADMIN)
def usuarios_requisitos(p):
    return usuarios.requisitos()


@app.ruta("POST", "/api/usuarios", *ADMIN)
def usuarios_guardar(p):
    with db.transaccion() as cur:
        return usuarios.guardar(cur, p.json(), p.usuario.uid)


@app.ruta("GET", "/api/usuarios/{uid}/consecuencias", *ADMIN)
def usuarios_consecuencias(p):
    with db.transaccion() as cur:
        return usuarios.consecuencias(cur, p.params["uid"])


@app.ruta("GET", "/api/estudios", *GESTION)
def estudios_listar(p):
    with db.transaccion() as cur:
        return estudios.listar(cur)


@app.ruta("POST", "/api/estudios", *ADMIN)
def estudios_crear(p):
    with db.transaccion() as cur:
        return estudios.crear(cur, p.json(), p.usuario.uid)


@app.ruta("GET", "/api/estudios/{id}", *GESTION)
def estudios_obtener(p):
    with db.transaccion() as cur:
        return estudios.obtener(cur, p.entero("id"))


@app.ruta("PATCH", "/api/estudios/{id}", *ADMIN)
def estudios_actualizar(p):
    with db.transaccion() as cur:
        r = estudios.actualizar(cur, p.entero("id"), p.json(), p.usuario.uid)
    recalculo.lanzar_si_hay()           # C100: después del commit, el trabajo tiene que ver el recálculo
    return r


# ─────────────── C104: la configuración de la liquidación, con vigencia (R104.1) ───────────────
# Solo administración (R104.6): el valor del caso va en una ruta propia y no en GET /api/estudios/{id}, que la
# investigación ve. Cada POST agrega una vigencia y devuelve el historial; la base decide si el desde vale.

@app.ruta("GET", "/api/estudios/{id}/liquidacion", *ADMIN)
def estudios_liquidacion(p):
    with db.transaccion() as cur:
        return liquidacion.configuracion_estudio(cur, p.usuario, p.entero("id"))


@app.ruta("POST", "/api/estudios/{id}/liquidacion", *ADMIN)
def estudios_liquidacion_configurar(p):
    with db.transaccion() as cur:
        return liquidacion.configurar_estudio(cur, p.usuario, p.entero("id"), p.json())


@app.ruta("GET", "/api/usuarios/{uid}/liquidacion", *ADMIN)
def usuarios_liquidacion(p):
    with db.transaccion() as cur:
        return liquidacion.configuracion_encuestador(cur, p.usuario, p.params["uid"])


@app.ruta("POST", "/api/usuarios/{uid}/liquidacion", *ADMIN)
def usuarios_liquidacion_configurar(p):
    with db.transaccion() as cur:
        return liquidacion.configurar_encuestador(cur, p.usuario, p.params["uid"], p.json())


@app.ruta("GET", "/api/liquidacion/condiciones", *ADMIN)
def liquidacion_condiciones(p):
    with db.transaccion() as cur:
        return liquidacion.condiciones(cur, p.usuario)


@app.ruta("GET", "/api/liquidacion/parametros", *ADMIN)
def liquidacion_parametros(p):
    with db.transaccion() as cur:
        return liquidacion.parametros(cur, p.usuario)


@app.ruta("POST", "/api/liquidacion/parametros", *ADMIN)
def liquidacion_parametros_configurar(p):
    with db.transaccion() as cur:
        return liquidacion.configurar_parametros(cur, p.usuario, p.json())


# ─────────────── C107: los tipos de pausa (R107.1) ───────────────
# Solo administración; la base vuelve a mirar el rol. No hay DELETE: un tipo usado no se borra, se desactiva (PUT con
# activo false).

@app.ruta("GET", "/api/tipos-pausa", *ADMIN)
def tipos_pausa_listar(p):
    with db.transaccion() as cur:
        return tipos_pausa.listar(cur, p.usuario)


@app.ruta("POST", "/api/tipos-pausa", *ADMIN)
def tipos_pausa_crear(p):
    with db.transaccion() as cur:
        return tipos_pausa.configurar(cur, p.usuario, p.json())


@app.ruta("PUT", "/api/tipos-pausa/{id}", *ADMIN)
def tipos_pausa_editar(p):
    with db.transaccion() as cur:
        return tipos_pausa.configurar(cur, p.usuario, p.json(), p.entero("id"))


# ─────────────── C104: la liquidación del mes en la sala (R104.2, R104.3, R104.4) ───────────────
# Supervisión y administración (R104.6); la base vuelve a mirar el rol en cada función.

@app.ruta("GET", "/api/liquidacion", *SUPERV)
def liquidacion_resumen(p):
    with db.transaccion() as cur:
        return liquidacion.resumen(cur, p.usuario, p.query.get("mes"))


@app.ruta("GET", "/api/liquidacion/encuestadores/{participante}", *SUPERV)
def liquidacion_encuestador(p):
    with db.transaccion() as cur:
        return liquidacion.encuestador(cur, p.usuario, p.entero("participante"), p.query.get("mes"))


# P1: lo cobrado en el mes en la card de cada puesto (?mes=AAAA-MM, sin él el actual; ?participantes=1,2).
@app.ruta("GET", "/api/liquidacion/totales", *SUPERV)
def liquidacion_totales(p):
    with db.transaccion() as cur:
        return liquidacion.totales(cur, p.usuario, p.query.get("mes"), p.query.get("participantes"))


# R104.5: el Excel o el CSV de un mes (o de un cierre del historial), directo, sin la cola. Cada descarga deja su hecho
# en la misma transacción que la arma.
@app.ruta("POST", "/api/liquidacion/descargar", *SUPERV)
def liquidacion_descargar(p):
    with db.transaccion() as cur:
        contenido, tipo, nombre = liquidacion.descargar(cur, p.usuario, p.json())
    return Respuesta(200, contenido, tipo, {"Content-Disposition": f'attachment; filename="{nombre}"'})


# R104.4: cerrar y reabrir el mes, solo administración (la base lo vuelve a mirar). El cuerpo trae lo que se confirmó:
# el total y los encuestadores al cerrar; el motivo y el total cerrado al reabrir. 409 con el porqué si no se puede.
@app.ruta("POST", "/api/liquidacion/cerrar", *ADMIN)
def liquidacion_cerrar(p):
    with db.transaccion() as cur:
        return liquidacion.cerrar(cur, p.usuario, p.json())


@app.ruta("POST", "/api/liquidacion/reabrir", *ADMIN)
def liquidacion_reabrir(p):
    with db.transaccion() as cur:
        return liquidacion.reabrir(cur, p.usuario, p.json())


# ─────────────── C100: recálculo de casos al cambiar reintentos, franjas, topes y cuota ───────────────
# La configuración del estudio y las cuotas siguen siendo de administración (DI-237); el estado lo ve la gestión.

@app.ruta("POST", "/api/estudios/{id}/recalculo/consecuencias", *ADMIN)
def estudios_recalculo_consecuencias(p):
    """R100.2: el aviso antes de guardar, con el mismo cuerpo que el PATCH. No escribe nada."""
    with db.transaccion() as cur:
        return estudios.consecuencias(cur, p.entero("id"), p.json() or {})


@app.ruta("GET", "/api/estudios/{id}/recalculo", *GESTION)
def estudios_recalculo(p):
    """P1: el último recálculo del estudio (la línea de estado junto a Guardar). Si está trabado, relanza el trabajo."""
    with db.transaccion() as cur:
        estudios.obtener_basico(cur, p.entero("id"))
        r = recalculo.estado(cur, p.entero("id"))
    if r and r["trabado"]:
        recalculo.lanzar_si_hay(solo_trabados=True)
    return {"recalculo": r}


@app.ruta("POST", "/api/recalculos/{id}/reintentar", *ADMIN)
def recalculos_reintentar(p):
    """P1: Reintentar, desde Observabilidad. 409 si no es un fallido que sigue vigente."""
    with db.transaccion() as cur:
        r = recalculo.reintentar(cur, p.usuario.uid, p.entero("id"))
    recalculo.lanzar_si_hay()
    return r


@app.ruta("PUT", "/api/estudios/{id}/encuestadores", *ADMIN)
def estudios_encuestadores(p):
    with db.transaccion() as cur:
        salida = estudios.asignar_encuestadores(cur, p.entero("id"), p.json().get("uids", []), p.usuario.uid)
        return {**estudios.obtener(cur, p.entero("id")), "sesiones_cerradas": salida}


@app.ruta("POST", "/api/estudios/{id}/encuestadores/consecuencias", *ADMIN)
def estudios_encuestadores_consecuencias(p):
    """C56, R56.3: el aviso antes de quitar. `uids` son los que se quitarían."""
    with db.transaccion() as cur:
        return estudios.consecuencias_quitar(cur, p.entero("id"), p.json().get("uids", []))


@app.ruta("GET", "/api/estudios/{id}/catalogo")
def estudios_catalogo(p):
    with db.transaccion() as cur:
        return estudios.catalogo(cur, p.entero("id"))


@app.ruta("POST", "/api/estudios/{id}/guias", *ADMIN)
def guias_cargar(p):
    d = p.json()
    with db.transaccion() as cur:
        return muestra.cargar_guia(cur, p.entero("id"), d["nombre"], d["csv"], p.usuario.uid,
                                   prioridad=int(d.get("prioridad", 0)), tope_fuera_marco=d.get("tope_fuera_marco"),
                                   origen=d.get("origen", "marco"), mapeo=d.get("mapeo"),
                                   semilla=int(d["semilla"]) if d.get("semilla") not in (None, "") else None,
                                   de_suplentes=bool(d.get("de_suplentes")))


@app.ruta("POST", "/api/estudios/{id}/guias/analizar", *ADMIN)
def guias_analizar(p):
    """C12: el paso de mapeo y la revisión, sin escribir nada."""
    d = p.json()
    with db.transaccion() as cur:
        return muestra.analizar_guia(cur, d["csv"], d.get("mapeo"), estudio_id=p.entero("id"))


@app.ruta("GET", "/api/estudios/{id}/telefonos-repetidos", *GESTION)
def estudios_telefonos_repetidos(p):
    """C61, R61.5: los números que ya están en más de un caso del estudio."""
    with db.transaccion() as cur:
        return estudios.telefonos_repetidos(cur, p.entero("id"))


@app.ruta("GET", "/api/regla-telefono", *GESTION)
def regla_telefono(p):
    # C64: con ?estudio=, la regla de ese estudio (los tipos que disca).
    estudio = p.query.get("estudio")
    if estudio is not None and not estudio.isdigit():
        raise ErrorHttp(400, "parámetro estudio inválido")
    with db.transaccion() as cur:
        return muestra.regla_telefono(cur, int(estudio) if estudio else None)


# ── catálogo de propiedades de guía (C12): lo administra el administrador; el investigador lo lee ──

@app.ruta("GET", "/api/propiedades", *INVEST)
def propiedades_listar(p):
    with db.transaccion() as cur:
        return propiedades.listar(cur, solo_activas=p.query.get("activas") == "1")


@app.ruta("GET", "/api/propiedades/{id}/historial", *INVEST)
def propiedades_historial(p):
    with db.transaccion() as cur:
        return propiedades.historial(cur, p.entero("id"))


@app.ruta("POST", "/api/propiedades", *ADMIN)
def propiedades_crear(p):
    with db.transaccion() as cur:
        return propiedades.crear(cur, p.usuario, p.json())


@app.ruta("PATCH", "/api/propiedades/{id}", *ADMIN)
def propiedades_actualizar(p):
    with db.transaccion() as cur:
        return propiedades.actualizar(cur, p.usuario, p.entero("id"), p.json())


@app.ruta("DELETE", "/api/propiedades/{id}", *ADMIN)
def propiedades_borrar(p):
    with db.transaccion() as cur:
        return propiedades.borrar(cur, p.usuario, p.entero("id"))


@app.ruta("POST", "/api/propiedades/{id}/categorias", *ADMIN)
def categorias_crear(p):
    with db.transaccion() as cur:
        return propiedades.crear_categoria(cur, p.usuario, p.entero("id"), p.json())


@app.ruta("PATCH", "/api/categorias/{id}", *ADMIN)
def categorias_actualizar(p):
    with db.transaccion() as cur:
        return propiedades.actualizar_categoria(cur, p.usuario, p.entero("id"), p.json())


@app.ruta("DELETE", "/api/categorias/{id}", *ADMIN)
def categorias_borrar(p):
    with db.transaccion() as cur:
        return propiedades.borrar_categoria(cur, p.usuario, p.entero("id"))


# ── tipos de número y números que nunca se discan (C17): solo el administrador ──

@app.ruta("GET", "/api/telefonia", *ADMIN)
def telefonia_listar(p):
    with db.transaccion() as cur:
        return telefonia.listar(cur)


# C90, R90.1 y R90.2: los parámetros globales del sistema (el tope de llamadas simultáneas y el umbral de
# las huérfanas). Solo el administrador los ve y los cambia; cada cambio queda con quién y cuándo.
@app.ruta("GET", "/api/parametros-globales", *ADMIN)
def parametros_globales(p):
    with db.transaccion() as cur:
        return parametros.listar(cur)


@app.ruta("PUT", "/api/parametros-globales/{clave}", *ADMIN)
def parametro_global_fijar(p):
    with db.transaccion() as cur:
        return parametros.fijar(cur, p.usuario, p.params["clave"], p.json().get("valor"))


@app.ruta("POST", "/api/telefonia/tipos", *ADMIN)
def telefonia_tipo_crear(p):
    with db.transaccion() as cur:
        return telefonia.crear_tipo(cur, p.usuario, p.json())


@app.ruta("PATCH", "/api/telefonia/tipos/{clave}", *ADMIN)
def telefonia_tipo_actualizar(p):
    with db.transaccion() as cur:
        return telefonia.actualizar_tipo(cur, p.usuario, p.params["clave"], p.json())


@app.ruta("DELETE", "/api/telefonia/tipos/{clave}", *ADMIN)
def telefonia_tipo_borrar(p):
    with db.transaccion() as cur:
        telefonia.borrar_tipo(cur, p.usuario, p.params["clave"])


@app.ruta("POST", "/api/telefonia/prohibidos", *ADMIN)
def telefonia_prohibido_agregar(p):
    with db.transaccion() as cur:
        return telefonia.agregar_prohibido(cur, p.usuario, p.json())


@app.ruta("DELETE", "/api/telefonia/prohibidos/{numero}", *ADMIN)
def telefonia_prohibido_quitar(p):
    with db.transaccion() as cur:
        telefonia.quitar_prohibido(cur, p.usuario, p.params["numero"])


@app.ruta("POST", "/api/telefonia/probar", *ADMIN)
def telefonia_probar(p):
    with db.transaccion() as cur:
        return telefonia.probar(cur, p.usuario, p.json())


@app.ruta("GET", "/api/telefonia/probar/{prueba}", *ADMIN)
def telefonia_prueba(p):
    with db.transaccion() as cur:
        return telefonia.resultado_prueba(cur, p.params["prueba"])


# ── C64: qué tipos de número disca cada estudio. Lo ve quien gestiona; lo cambia solo el
# administrador (P-C64b: habilitar un destino caro es una decisión con consecuencia económica) ──

@app.ruta("GET", "/api/estudios/{id}/tipos-numero", *GESTION)
def estudios_tipos_numero(p):
    with db.transaccion() as cur:
        return telefonia.tipos_de_estudio(cur, p.entero("id"))


@app.ruta("PUT", "/api/estudios/{id}/tipos-numero", *ADMIN)
def estudios_tipos_numero_fijar(p):
    with db.transaccion() as cur:
        return telefonia.fijar_tipos_de_estudio(cur, p.usuario, p.entero("id"), p.json().get("tipos"))


@app.ruta("PATCH", "/api/guias/{id}", *ADMIN)
def guias_actualizar(p):
    with db.transaccion() as cur:
        return muestra.actualizar_guia(cur, p.entero("id"), p.json(), p.usuario.uid)


@app.ruta("GET", "/api/guias/{id}/consecuencias", *ADMIN)
def guias_consecuencias(p):
    with db.transaccion() as cur:
        return muestra.consecuencias_desactivar_guia(cur, p.entero("id"))


@app.ruta("GET", "/api/casos/{id}", *GESTION)
def caso_ficha(p):
    with db.transaccion() as cur:
        return muestra.ficha_caso(cur, p.entero("id"))


@app.ruta("GET", "/api/estudios/{id}/cuotas", *GESTION)
def cuotas_avance(p):
    with db.transaccion() as cur:
        return cuotas.avance(cur, p.entero("id"))


@app.ruta("POST", "/api/estudios/{id}/cuotas", *ADMIN)
def cuotas_crear(p):
    with db.transaccion() as cur:
        r = cuotas.crear(cur, p.entero("id"), p.json(), p.usuario.uid)
    recalculo.lanzar_si_hay()           # C100: una cuota de entrevista puede dejar un recálculo
    return r


@app.ruta("POST", "/api/estudios/{id}/cuotas/consecuencias", *ADMIN)
def cuotas_consecuencias(p):
    """C100, R100.2: el aviso antes de guardar o borrar una cuota. `{cuota_id?, borrar?, …datos de la cuota}`."""
    d = p.json() or {}
    with db.transaccion() as cur:
        return cuotas.consecuencias(cur, p.entero("id"), d.get("cuota_id"), d, borrar=bool(d.get("borrar")))


@app.ruta("POST", "/api/estudios/{id}/cuotas/vista-previa", *ADMIN)
def cuotas_vista_previa(p):
    with db.transaccion() as cur:
        return cuotas.vista_previa(cur, p.entero("id"), p.json())


@app.ruta("PATCH", "/api/cuotas/{id}", *ADMIN)
def cuotas_actualizar(p):
    with db.transaccion() as cur:
        r = cuotas.actualizar(cur, p.entero("id"), p.json(), p.usuario.uid)
    recalculo.lanzar_si_hay()
    return r


@app.ruta("DELETE", "/api/cuotas/{id}", *ADMIN)
def cuotas_borrar(p):
    with db.transaccion() as cur:
        r = cuotas.borrar(cur, p.entero("id"), p.usuario.uid)
    recalculo.lanzar_si_hay()
    return r


@app.ruta("GET", "/api/estudios/{id}/disposiciones-fin", "administrador", "investigador")
def estudios_disposiciones_fin(p):
    """C68: las disposiciones con que puede terminar una regla de flujo, de la versión del estudio."""
    with db.transaccion() as cur:
        return estudios.disposiciones_de_fin(cur, p.entero("id"))


@app.ruta("GET", "/api/estudios/{id}/cuestionarios", "administrador", "investigador")
def cq_versiones(p):
    with db.transaccion() as cur:
        return cuestionarios.versiones(cur, p.entero("id"))


# C98: las cuotas del estudio con las preguntas que leen. El editor no deja ocultar una pregunta que una cuota
# usa (R98.4); el guardado y la publicación lo vuelven a controlar.
@app.ruta("GET", "/api/estudios/{id}/cuotas/variables", "administrador", "investigador")
def cq_cuotas_variables(p):
    with db.transaccion() as cur:
        return cuestionarios.cuotas_variables(cur, p.entero("id"))


@app.ruta("GET", "/api/cuestionarios/{id}", "administrador", "investigador")
def cq_obtener(p):
    with db.transaccion() as cur:
        return cuestionarios.obtener(cur, p.entero("id"))


def _cuerpo_guardado(cuerpo):
    """{definicion, cuadro_guia} o la definición sola (C88); devuelve (definición, cuadro o SIN_CAMBIO)."""
    cuadro = cuestionarios.SIN_CAMBIO
    if isinstance(cuerpo, dict) and "definicion" in cuerpo and "bloques" not in cuerpo:
        sobran = set(cuerpo) - {"definicion", "cuadro_guia"}
        if sobran:
            raise ErrorHttp(422, "el guardado lleva solo definicion y cuadro_guia; sobra " + ", ".join(sorted(sobran)))
        cuadro = cuerpo.get("cuadro_guia", cuestionarios.SIN_CAMBIO)
        cuerpo = cuerpo["definicion"]
    return cuerpo, cuadro


@app.ruta("PUT", "/api/estudios/{id}/cuestionario", "administrador", "investigador")
def cq_guardar(p):
    # C88 (R88.3): el editor manda {definicion, cuadro_guia} en el mismo guardado. El cuerpo de siempre,
    # la definición sola, se sigue aceptando y no toca el cuadro. No se confunden: una definición siempre
    # trae «bloques» y el esquema no admite «definicion» en la raíz.
    cuerpo, cuadro = _cuerpo_guardado(p.json())
    with db.transaccion() as cur:
        rev = p.query.get("revision")
        return cuestionarios.guardar(cur, p.entero("id"), cuerpo, p.usuario.uid, int(rev) if rev not in (None, "") else None,
                                     cuadro_guia=cuadro)


# C47: armar un borrador desde un Word con la API de Claude. Entra siempre como borrador (R47.2).
@app.ruta("POST", "/api/estudios/{id}/cuestionario/desde-word", "administrador", "investigador")
def cq_desde_word(p):
    # La API de Claude tarda minutos: no se tiene una conexión de la base tomada mientras tanto. En el
    # despliegue esta ruta se llama por la función armar_desde_word (functions/main.py), no por Hosting,
    # que corta a los 60 segundos.
    return desde_word.importar_en_tres_pasos(db.transaccion, p.entero("id"), p.json(), p.usuario.uid)


@app.ruta("POST", "/api/cuestionarios/{id}/publicar", "administrador", "investigador")
def cq_publicar(p):
    """C106, R106.3: publicar rige en todos los estudios que usan el cuestionario. Hay que confirmar el aviso: sin
    `huella` (o con una vieja) responde 409 con el aviso de ahora. Lo que no se puede publicar (422) se dice antes."""
    huella = (p.json() or {}).get("huella")
    with db.transaccion() as cur:
        if not huella:
            c = cuestionarios.obtener(cur, p.entero("id"))
            if c["publicado_en"] is not None:
                raise ErrorHttp(409, "esa versión ya está publicada")
            cuestionarios.validar_para_publicar(cur, c)
            raise ErrorHttp(409, "confirmá la publicación después de leer el aviso",
                            {"aviso": cuestionarios.aviso_publicar(cur, c["id"])})
        return cuestionarios.publicar(cur, p.entero("id"), p.usuario.uid, str(huella))


@app.ruta("GET", "/api/cuestionarios/{id}/aviso-publicar", *INVEST)
def cq_aviso_publicar(p):
    """C106, R106.3: los estudios que usan el cuestionario, cuáles están en campo y sus cuotas sin variable."""
    with db.transaccion() as cur:
        return cuestionarios.aviso_publicar(cur, p.entero("id"))


# ───────────────────────────── C106: el cuestionario, independiente del estudio ─────────────────────────────
# /api/cuestionarios/{id} es una versión; el cuestionario (con nombre, versiones y estudios) va por otra ruta.

@app.ruta("GET", "/api/cuestionarios-base", *INVEST)
def cqb_listar(p):
    with db.transaccion() as cur:
        return cuestionarios.listar_bases(cur, p.query.get("q"), int(p.query.get("limite") or cuestionarios.MAX_LISTA))


@app.ruta("POST", "/api/cuestionarios-base", *INVEST)
def cqb_crear(p):
    with db.transaccion() as cur:
        return cuestionarios.crear_base(cur, (p.json() or {}).get("nombre"), p.usuario.uid)


@app.ruta("GET", "/api/cuestionarios-base/{id}", *INVEST)
def cqb_obtener(p):
    with db.transaccion() as cur:
        return cuestionarios.base(cur, p.entero("id"))


@app.ruta("PATCH", "/api/cuestionarios-base/{id}", *INVEST)
def cqb_renombrar(p):
    with db.transaccion() as cur:
        return cuestionarios.renombrar(cur, p.entero("id"), (p.json() or {}).get("nombre"))


@app.ruta("PUT", "/api/cuestionarios-base/{id}/borrador", *INVEST)
def cqb_guardar(p):
    cuerpo, cuadro = _cuerpo_guardado(p.json())
    with db.transaccion() as cur:
        rev = p.query.get("revision")
        return cuestionarios.guardar_base(cur, p.entero("id"), cuerpo, p.usuario.uid,
                                          int(rev) if rev not in (None, "") else None, cuadro_guia=cuadro)


@app.ruta("GET", "/api/cuestionarios-base/{id}/cuotas/variables", *INVEST)
def cqb_cuotas_variables(p):
    with db.transaccion() as cur:
        return cuestionarios.cuotas_variables_base(cur, p.entero("id"))


@app.ruta("GET", "/api/estudios/{id}/cuestionario-base", *GESTION)
def cqb_de_estudio(p):
    """El cuestionario que usa el estudio (con versiones y «Usado en»), o null."""
    with db.transaccion() as cur:
        return cuestionarios.de_estudio(cur, p.entero("id"))


@app.ruta("GET", "/api/estudios/{id}/aviso-cuestionario", *ADMIN)
def cqb_aviso_usar(p):
    """C106, R106.2: el aviso antes de cambiar el cuestionario del estudio. ?cuestionario=ID (vacío: quitarlo)."""
    q = p.query.get("cuestionario")
    with db.transaccion() as cur:
        return cuestionarios.aviso_usar(cur, p.entero("id"), int(q) if q not in (None, "", "null") else None)


@app.ruta("POST", "/api/estudios/{id}/usar-cuestionario", *ADMIN)
def cqb_usar(p):
    """C106, R106.2: `{cuestionario_id, huella}` (cuestionario_id null: sin cuestionario, solo en borrador o cerrado)."""
    d = p.json() or {}
    q = d.get("cuestionario_id")
    try:
        base_id = int(q) if q is not None else None
    except (TypeError, ValueError):
        raise ErrorHttp(400, "cuestionario_id inválido") from None
    with db.transaccion() as cur:
        return cuestionarios.usar(cur, p.usuario.uid, p.entero("id"), base_id, d.get("huella"))


@app.ruta("POST", "/api/editor/cuestionarios-base/{id}/presencia", *INVEST)
def editor_presencia_cuestionario(p):
    with db.transaccion() as cur:
        return {"otros": estudios.presencia_cuestionario(cur, p.entero("id"), p.usuario.uid)}


@app.ruta("DELETE", "/api/editor/cuestionarios-base/{id}/presencia", *INVEST)
def editor_salir_cuestionario(p):
    with db.transaccion() as cur:
        estudios.salir_del_cuestionario(cur, p.entero("id"), p.usuario.uid)
        return {"ok": True}


# C39: el documento de una versión, borrador o publicada. Con html, una página lista para imprimir (PDF).
@app.ruta("GET", "/api/cuestionarios/{id}/documento", *INVEST)
def cq_documento(p):
    with db.transaccion() as cur:
        contenido, tipo, nombre = documento.documento(cur, p.entero("id"), p.query.get("formato", "docx"), desde=p.query.get("desde"))
    disposicion = "inline" if tipo.startswith("text/html") else "attachment"
    return Respuesta(200, contenido, tipo, {"Content-Disposition": f'{disposicion}; filename="{nombre}"'})


# C81: la plantilla institucional del documento (logo, tipografía, color y pie). La investigación la ve; solo
# administración la cambia. Cada cambio es una fila nueva y se aplica en la próxima exportación (R81.2).
@app.ruta("GET", "/api/plantilla-documento", *INVEST)
def plantilla_documento_ver(p):
    with db.transaccion() as cur:
        return plantilla_documento.ver(cur)


@app.ruta("PUT", "/api/plantilla-documento", *ADMIN)
def plantilla_documento_guardar(p):
    with db.transaccion() as cur:
        return plantilla_documento.guardar(cur, p.json(), p.usuario.uid)


# R81.3: sin plantilla, el documento vuelve al formato de C39.
@app.ruta("DELETE", "/api/plantilla-documento", *ADMIN)
def plantilla_documento_quitar(p):
    with db.transaccion() as cur:
        return plantilla_documento.quitar(cur, p.usuario.uid)


# C40, R40.3: la exportación de una simulación. No escribe nada.
@app.ruta("POST", "/api/cuestionarios/{id}/simulacion", *INVEST)
def cq_simulacion(p):
    with db.transaccion() as cur:
        contenido, tipo, nombre = simulacion.exportar(cur, p.entero("id"), p.json())
    return Respuesta(200, contenido, tipo, {"Content-Disposition": f'attachment; filename="{nombre}"'})


# C58, R58.2: la distribución real de la guía del estudio, para copiarla al cuadro de la simulación.
@app.ruta("GET", "/api/cuestionarios/{id}/guia-real", *INVEST)
def cq_guia_real(p):
    with db.transaccion() as cur:
        return simulacion.guia_real(cur, p.entero("id"))


# C83, R83.5: la duración real de las completas de la versión publicada, al lado de la estimada. Solo lee eventos.
@app.ruta("GET", "/api/cuestionarios/{id}/duracion-real", *INVEST)
def cq_duracion_real(p):
    with db.transaccion() as cur:
        return simulacion.duracion_real(cur, p.entero("id"))


# C59: links de prueba del cuestionario. La investigación los crea y los mira; las rutas públicas
# (/api/prueba/…) las usa la página prueba.html con el token, sin sesión.
@app.ruta("POST", "/api/cuestionarios/{id}/links-prueba", *INVEST)
def cq_link_prueba_crear(p):
    with db.transaccion() as cur:
        return pruebas.crear(cur, p.usuario, p.entero("id"), p.json())


@app.ruta("GET", "/api/cuestionarios/{id}/links-prueba", *INVEST)
def cuestionario_links_prueba(p):
    with db.transaccion() as cur:
        return pruebas.listar_cuestionario(cur, p.entero("id"))


@app.ruta("GET", "/api/estudios/{id}/links-prueba", *INVEST)
def links_prueba_listar(p):
    with db.transaccion() as cur:
        return pruebas.listar(cur, p.entero("id"))


@app.ruta("GET", "/api/links-prueba/{id}/entrevistas", *INVEST)
def link_prueba_entrevistas(p):
    with db.transaccion() as cur:
        return pruebas.entrevistas(cur, p.entero("id"))


@app.ruta("DELETE", "/api/links-prueba/{id}/entrevistas", *INVEST)
def link_prueba_borrar_entrevistas(p):
    with db.transaccion() as cur:
        return pruebas.borrar_entrevistas(cur, p.entero("id"))


@app.ruta("POST", "/api/links-prueba/{id}/revocar", *INVEST)
def link_prueba_revocar(p):
    with db.transaccion() as cur:
        return pruebas.revocar(cur, p.usuario, p.entero("id"))


@app.ruta("POST", "/api/links-prueba/{id}/duplicar", *INVEST)
def link_prueba_duplicar(p):
    with db.transaccion() as cur:
        return pruebas.duplicar(cur, p.usuario, p.entero("id"), p.json())


@app.ruta("GET", "/api/links-prueba/{id}/exportar", *INVEST)
def link_prueba_exportar(p):
    with db.transaccion() as cur:
        contenido, tipo, nombre = pruebas.exportar(cur, p.entero("id"), p.query.get("formato", "xlsx"))
    return Respuesta(200, contenido, tipo, {"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.ruta("POST", "/api/prueba/abrir", publica=True)
def prueba_abrir(p):
    with db.transaccion() as cur:
        return pruebas.abrir(cur, p.json())


@app.ruta("POST", "/api/prueba/empezar", publica=True)
def prueba_empezar(p):
    with db.transaccion() as cur:
        return pruebas.empezar(cur, p.json())


@app.ruta("POST", "/api/prueba/retomar", publica=True)
def prueba_retomar(p):
    with db.transaccion() as cur:
        return pruebas.retomar(cur, p.json())


@app.ruta("POST", "/api/prueba/pantalla", publica=True)
def prueba_pantalla(p):
    with db.transaccion() as cur:
        return pruebas.pantalla(cur, p.json())


@app.ruta("POST", "/api/prueba/atras", publica=True)
def prueba_atras(p):
    with db.transaccion() as cur:
        return pruebas.atras(cur, p.json())


# C89 (R89.1, R89.5): comentar una pregunta desde el link. Pública como las demás: el token va en el cuerpo.
@app.ruta("POST", "/api/prueba/comentar", publica=True)
def prueba_comentar(p):
    with db.transaccion() as cur:
        return pruebas.comentar(cur, p.json())


# C41: la librería; insertar es copiar, lo hace el editor.
@app.ruta("GET", "/api/libreria", *INVEST)
def libreria_listar(p):
    with db.transaccion() as cur:
        return libreria.listar(cur, p.query.get("buscar"), p.query.get("tipo"), p.query.get("etiqueta"))


@app.ruta("POST", "/api/libreria", *INVEST)
def libreria_guardar(p):
    with db.transaccion() as cur:
        return libreria.guardar(cur, p.json(), p.usuario.uid)


@app.ruta("PATCH", "/api/libreria/{id}", *INVEST)
def libreria_editar(p):
    with db.transaccion() as cur:
        return libreria.editar(cur, p.entero("id"), p.json())


# C45, R45.2: comentarios del borrador.
@app.ruta("GET", "/api/cuestionarios/{id}/comentarios", *INVEST)
def cq_comentarios(p):
    with db.transaccion() as cur:
        return libreria.comentarios(cur, p.entero("id"))


@app.ruta("POST", "/api/cuestionarios/{id}/comentarios", *INVEST)
def cq_comentar(p):
    with db.transaccion() as cur:
        return libreria.comentar(cur, p.entero("id"), p.json(), p.usuario.uid)


@app.ruta("POST", "/api/comentarios/{id}/resolver", *INVEST)
def cq_resolver_comentario(p):
    with db.transaccion() as cur:
        return libreria.resolver(cur, p.entero("id"), p.usuario.uid, (p.json() or {}).get("resuelto", True) is not False)


# ───────────────────────────── reportes y exportación ─────────────────────────────

@app.ruta("GET", "/api/estudios/{id}/reportes/ficha", *GESTION)
def rep_ficha(p):
    with db.transaccion() as cur:
        return reportes.ficha_tecnica(cur, p.entero("id"), p.query.get("corte", "parcial"), p.query.get("hasta"))


@app.ruta("GET", "/api/estudios/{id}/reportes/productividad", *GESTION)
def rep_productividad(p):
    with db.transaccion() as cur:
        return reportes.productividad(cur, p.entero("id"), p.query.get("desde"), p.query.get("hasta"))


@app.ruta("GET", "/api/estudios/{id}/reportes/fuera-de-marco", *GESTION)
def rep_fuera(p):
    with db.transaccion() as cur:
        return reportes.fuera_de_marco(cur, p.entero("id"))


@app.ruta("GET", "/api/estudios/{id}/reportes/amd", *GESTION)
def rep_amd(p):
    with db.transaccion() as cur:
        return reportes.calibracion_amd(cur, p.entero("id"))


@app.ruta("GET", "/api/cdr", *GESTION)
def rep_cdr(p):
    estudio = p.query.get("estudio")
    with db.transaccion() as cur:
        return reportes.cdr(cur, int(estudio) if estudio else None, p.query.get("desde"), p.query.get("hasta"))


@app.ruta("GET", "/api/estudios/{id}/exportar", "administrador", "investigador")
def exportar(p):
    with db.transaccion() as cur:
        contenido, tipo, nombre = exportacion.exportar(
            cur, p.entero("id"), p.query.get("formato", "csv"), p.query.get("todas") != "1", p.query.get("avisos") == "1",
            mayusculas=p.query.get("mayusculas") == "1",       # C92, R92.1
            intervenciones=p.query.get("intervenciones") == "1")   # C96, R96.1: un .zip con el archivo adicional
    return Respuesta(200, contenido, tipo, {"Content-Disposition": f'attachment; filename="{nombre}"'})


# C101, R101.5: el informe de respuestas fuera del recorrido de los casos ya tomados. Lo ven quienes exportan; si no
# entra en el presupuesto, responde 202 y la pantalla lo pide en segundo plano (…/pedido). Limpia solo la
# administración (y la base lo vuelve a exigir, 0046).
@app.ruta("GET", "/api/estudios/{id}/fuera-de-recorrido", "administrador", "investigador")
def fuera_de_recorrido_informe(p):
    formato = p.query.get("formato", "json")
    if formato not in ("json", "xlsx"):
        raise ErrorHttp(400, "formato: json o xlsx")
    try:
        with db.transaccion() as cur:
            d = fuera_de_recorrido.informe(cur, p.entero("id"))
    except fuera_de_recorrido.SegundoPlano:
        return Respuesta.json({"segundo_plano": True,
                               "mensaje": "El informe tarda más de un minuto: se arma en segundo plano y te avisamos al terminar."}, 202)
    return _xlsx(fuera_de_recorrido.a_xlsx(d)) if formato == "xlsx" else d


@app.ruta("POST", "/api/estudios/{id}/fuera-de-recorrido/pedido", "administrador", "investigador")
def fuera_de_recorrido_pedido(p):
    with db.transaccion() as cur:
        r = fuera_de_recorrido.pedir(cur, p.usuario, p.entero("id"))
    descargas.lanzar_trabajo()          # después del commit: el trabajo tiene que ver el pedido
    return r


@app.ruta("POST", "/api/estudios/{id}/fuera-de-recorrido/limpiar", *ADMIN)
def fuera_de_recorrido_limpiar(p):
    with db.transaccion() as cur:
        return fuera_de_recorrido.limpiar(cur, p.usuario, p.entero("id"), p.json() or {})


# ───────────────────────────── tablero de operativos ─────────────────────────────
# Cada vista abre para los roles de su audiencia. El encuestador no entra a ninguna.
# Con ?formato=xlsx, la misma vista baja como libro de Excel (mismos roles, mismos números).

def _tablero_formato(p) -> bool:
    formato = p.query.get("formato", "json")
    if formato not in ("json", "xlsx"):
        raise ErrorHttp(400, "formato: json o xlsx")
    return formato == "xlsx"


def _xlsx(contenido_y_nombre) -> Respuesta:
    contenido, nombre = contenido_y_nombre
    return Respuesta(200, contenido, tablero_excel.TIPO_XLSX, {"Content-Disposition": f'attachment; filename="{nombre}"'})


def _ahora(cur):
    return db.uno(cur, "SELECT clock_timestamp() AS t")["t"]


@app.ruta("GET", "/api/estudios/{id}/tablero/operativo", *ADMIN)
def tab_operativo(p):
    excel = _tablero_formato(p)
    with db.transaccion() as cur:
        d = tablero.operativo(cur, p.entero("id"), p.query.get("desde"), p.query.get("hasta"))
        return _xlsx(tablero_excel.operativo(d, _ahora(cur))) if excel else d


@app.ruta("GET", "/api/estudios/{id}/tablero/sala", *SUPERV)
def tab_sala(p):
    excel = _tablero_formato(p)
    with db.transaccion() as cur:
        d = tablero.sala(cur, p.entero("id"), p.query.get("desde"), p.query.get("hasta"))
        return _xlsx(tablero_excel.sala(d, _ahora(cur))) if excel else d


@app.ruta("GET", "/api/estudios/{id}/tablero/muestra", *INVEST)
def tab_muestra(p):
    excel = _tablero_formato(p)
    with db.transaccion() as cur:
        d = tablero.muestra(cur, p.entero("id"))
        return _xlsx(tablero_excel.muestra(d)) if excel else d


@app.ruta("GET", "/api/tablero/resumen", *ADMIN)
def tab_resumen(p):
    excel = _tablero_formato(p)
    with db.transaccion() as cur:
        filas = tablero.resumen(cur)
        return _xlsx(tablero_excel.resumen(filas, _ahora(cur), config().zona_horaria)) if excel else filas


# ───────────────────────────── supervisión ─────────────────────────────

@app.ruta("GET", "/api/supervision/sala", *SUPERV)
def sup_sala(p):
    e = p.query.get("estudio")
    with db.transaccion() as cur:
        return supervision.sala(cur, int(e) if e else None)


@app.ruta("GET", "/api/supervision/inactividad", *SUPERV)
def sup_inactividad(p):
    """C99, R99.10: el informe de inactividad, una fila por encuestador y día, por fechas y por estudios
    (?estudios=1,2; vacío: todos). Lleva nombres: supervisión y administración, como la vista Sala del tablero.
    ?formato=json (por omisión), xlsx o csv, con los mismos números."""
    formato = p.query.get("formato", "json")
    if formato not in inactividad.FORMATOS:
        raise ErrorHttp(400, "formato: json, xlsx o csv")
    with db.transaccion() as cur:
        if formato == "json":
            return inactividad.informe(cur, p.query)
        contenido, tipo, nombre = inactividad.exportar(cur, p.query, formato)
        return Respuesta(200, contenido, tipo, {"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.ruta("GET", "/api/supervision/estudios/{id}/puestos/{participante}/numeros", *SUPERV)
def sup_numeros_puesto(p):
    """C62: los números de un encuestador desde su tarjeta, en el estudio que se mira y en el turno de
    hoy, junto al promedio de la sala. Solo supervisión y administración (R62.3)."""
    with db.transaccion() as cur:
        return mis_numeros.de_puesto(cur, p.entero("id"), p.entero("participante"))


@app.ruta("GET", "/api/supervision/estudios/{id}/discador", *SUPERV)
def sup_discador(p):
    with db.transaccion() as cur:
        return supervision.indicadores_discador(cur, p.entero("id"))


@app.ruta("GET", "/api/supervision/estudios/{id}/reparto", *SUPERV)
def sup_reparto(p):
    with db.transaccion() as cur:
        return supervision.reparto_del_dia(cur, p.entero("id"))


@app.ruta("POST", "/api/supervision/estudios/{id}/n", *SUPERV)
def sup_n(p):
    d = p.json()
    with db.transaccion() as cur:
        return supervision.fijar_n(cur, p.usuario, p.entero("id"), d["n"], d.get("ajuste_automatico"))


@app.ruta("POST", "/api/supervision/escuchar/{participante}", *SUPERV)
def sup_escuchar(p):
    with db.transaccion() as cur:
        return supervision.escuchar(cur, p.usuario, p.entero("participante"), bool(p.json().get("susurro")))


@app.ruta("POST", "/api/supervision/dejar-de-escuchar/{participante}", *SUPERV)
def sup_dejar(p):
    with db.transaccion() as cur:
        supervision.dejar_de_escuchar(cur, p.usuario, p.entero("participante"))


@app.ruta("POST", "/api/supervision/puestos/{participante}/cerrar", *SUPERV)
def sup_cerrar_puesto(p):
    with db.transaccion() as cur:
        return sesiones.cerrar_desde_sala(cur, p.usuario, p.entero("participante"))


@app.ruta("GET", "/api/supervision/estudios/{id}/parciales", *SUPERV)
def sup_parciales(p):
    with db.transaccion() as cur:
        return supervision.parciales(cur, p.entero("id"))


@app.ruta("POST", "/api/supervision/casos/{id}/promover", *SUPERV)
def sup_promover(p):
    with db.transaccion() as cur:
        return supervision.promover_parcial(cur, p.usuario, p.entero("id"), p.json().get("motivo", ""))


@app.ruta("POST", "/api/supervision/casos/{id}/cerrar-no-discable", *SUPERV)
def sup_cerrar_no_discable(p):
    with db.transaccion() as cur:
        r = supervision.cerrar_no_discable(cur, p.usuario, p.entero("id"), (p.json() or {}).get("motivo", ""))
    recalculo.lanzar_si_hay()           # C100: puede bajar las logradas de una cuota de entrevista
    return r


@app.ruta("POST", "/api/supervision/casos/{id}/estado-extendido", *SUPERV)
def sup_extendido(p):
    d = p.json()
    with db.transaccion() as cur:
        r = supervision.aplicar_estado_extendido(cur, p.usuario, p.entero("id"), d["codigo"], d.get("motivo", ""))
    recalculo.lanzar_si_hay()           # C100: puede bajar las logradas de una cuota de entrevista
    return r


# ─────────────── C60: corregir la disposición de encuesta de un intento ───────────────
# R60.5: supervisión y administración, como la promoción de parciales.

@app.ruta("GET", "/api/supervision/estudios/{id}/correcciones/opciones", *SUPERV)
def sup_corr_opciones(p):
    with db.transaccion() as cur:
        return reclasificar.opciones(cur, p.entero("id"))


@app.ruta("POST", "/api/supervision/estudios/{id}/intentos", *SUPERV)
def sup_corr_buscar(p):
    with db.transaccion() as cur:
        return reclasificar.buscar(cur, p.entero("id"), p.json())


@app.ruta("GET", "/api/supervision/llamadas/{id}/consecuencias", *SUPERV)
def sup_corr_consecuencias(p):
    with db.transaccion() as cur:
        return reclasificar.consecuencias(cur, p.params["id"], p.query.get("codigo", ""))


@app.ruta("POST", "/api/supervision/llamadas/{id}/corregir", *SUPERV)
def sup_corr_corregir(p):
    d = p.json()
    with db.transaccion() as cur:
        r = reclasificar.corregir(cur, p.usuario, p.params["id"], d.get("codigo"), d.get("motivo", ""), d.get("desde"))
    recalculo.lanzar_si_hay()           # C100: puede bajar las logradas de una cuota de entrevista
    return r


@app.ruta("POST", "/api/supervision/estudios/{id}/corregir", *SUPERV)
def sup_corr_varios(p):
    d = p.json()
    with db.transaccion() as cur:
        r = reclasificar.corregir_varios(cur, p.usuario, d.get("llamadas") or [], d.get("codigo"), d.get("motivo", ""))
    recalculo.lanzar_si_hay()
    return r


@app.ruta("GET", "/api/supervision/casos/{id}/correcciones", *SUPERV)
def sup_corr_caso(p):
    with db.transaccion() as cur:
        return reclasificar.del_caso(cur, p.entero("id"))


@app.ruta("GET", "/api/estudios/{id}/correcciones", *GESTION)
def est_correcciones(p):
    with db.transaccion() as cur:
        return reclasificar.resumen(cur, p.entero("id"), p.query.get("desde"), p.query.get("hasta"))


# R60.4, P-C60b: investigación da por revisada la marca del estudio corregido después del cierre.
@app.ruta("POST", "/api/estudios/{id}/correcciones/revisadas", *INVEST)
def est_correcciones_revisadas(p):
    with db.transaccion() as cur:
        return reclasificar.revisar_marca(cur, p.usuario, p.entero("id"))


@app.ruta("GET", "/api/supervision/estudios/{id}/amd", *SUPERV)
def sup_amd(p):
    with db.transaccion() as cur:
        return supervision.revision_amd(cur, p.entero("id"))


@app.ruta("POST", "/api/supervision/llamadas/{id}/falso-positivo", *SUPERV)
def sup_fp(p):
    with db.transaccion() as cur:
        return supervision.reclasificar_amd(cur, p.usuario, p.params["id"])


@app.ruta("GET", "/api/supervision/llamadas/{id}/grabacion", *SUPERV)
def sup_grabacion(p):
    with db.transaccion() as cur:
        return grabaciones.escuchar(cur, p.params["id"])


@app.ruta("GET", "/api/supervision/estudios/{id}/revision-fuera-de-marco", *SUPERV)
def sup_revision_fuera(p):
    with db.transaccion() as cur:
        return supervision.revision_fuera_de_marco(cur, p.entero("id"))


@app.ruta("GET", "/api/supervision/estudios/{id}/no-discables", *SUPERV)
def sup_no_discables(p):
    with db.transaccion() as cur:
        return supervision.no_discables(cur, p.entero("id"))


@app.ruta("POST", "/api/supervision/casos/{id}/telefono", *SUPERV)
def sup_corregir_telefono(p):
    with db.transaccion() as cur:
        return supervision.corregir_telefono(cur, p.usuario, p.entero("id"), p.json().get("numero", ""))


@app.ruta("GET", "/api/supervision/estudios/{id}/fuera-de-marco", *SUPERV)
def sup_fuera(p):
    with db.transaccion() as cur:
        return supervision.fuera_de_marco_por_encuestador(cur, p.entero("id"))


# C18b: asignar casos y administrar las agendas desde la sala.
@app.ruta("GET", "/api/supervision/estudios/{id}/casos", *SUPERV)
def sup_buscar_casos(p):
    with db.transaccion() as cur:
        return agendas.buscar(cur, p.entero("id"), p.query.get("q", ""))


@app.ruta("GET", "/api/supervision/estudios/{id}/encuestadores", *SUPERV)
def sup_encuestadores(p):
    with db.transaccion() as cur:
        return agendas.encuestadores(cur, p.entero("id"))


@app.ruta("GET", "/api/supervision/estudios/{id}/agendas", *SUPERV)
def sup_agendas(p):
    with db.transaccion() as cur:
        return agendas.listado(cur, p.entero("id"))


@app.ruta("POST", "/api/supervision/estudios/{id}/asignar", *SUPERV)
def sup_asignar(p):
    d = p.json()
    with db.transaccion() as cur:
        return agendas.asignar(cur, p.usuario, p.entero("id"), list(d.get("casos") or []), str(d.get("uid") or ""),
                               str(d.get("nota") or ""))


@app.ruta("POST", "/api/supervision/estudios/{id}/liberar", *SUPERV)
def sup_liberar(p):
    d = p.json()
    with db.transaccion() as cur:
        return agendas.liberar(cur, p.usuario, p.entero("id"), list(d.get("casos") or []))


# C20: descarga de grabaciones. El pedido se arma afuera (services/descargas, Cloud Run Job).
@app.ruta("GET", "/api/supervision/estudios/{id}/descargas/opciones", *SUPERV)
def sup_descargas_opciones(p):
    with db.transaccion() as cur:
        caso = p.query.get("caso")
        if caso is not None and not caso.isdigit():
            raise ErrorHttp(400, "caso inválido")
        return descargas.opciones(cur, p.entero("id"), int(caso) if caso else None)


@app.ruta("POST", "/api/supervision/estudios/{id}/descargas/resumen", *SUPERV)
def sup_descargas_resumen(p):
    with db.transaccion() as cur:
        return descargas.resumen(cur, p.entero("id"), p.json() or {})


@app.ruta("POST", "/api/supervision/estudios/{id}/descargas", *SUPERV)
def sup_descargas_pedir(p):
    with db.transaccion() as cur:
        r = descargas.pedir(cur, p.usuario, p.entero("id"), p.json() or {})
    descargas.lanzar_trabajo()          # después del commit: el trabajo tiene que ver el pedido
    return r


@app.ruta("GET", "/api/supervision/descargas", *GESTION)
def sup_descargas_mias(p):
    with db.transaccion() as cur:
        filas = descargas.mias(cur, p.usuario)
    if descargas.hay_trabado(filas):
        descargas.lanzar_trabajo()
    return filas


@app.ruta("POST", "/api/supervision/descargas/{did}/reintentar", *GESTION)
def sup_descargas_reintentar(p):
    with db.transaccion() as cur:
        r = descargas.reintentar(cur, p.usuario, p.entero("did"))
    descargas.lanzar_trabajo()
    return r


@app.ruta("GET", "/api/supervision/descargas/{did}/enlace", *GESTION)
def sup_descargas_enlace(p):
    try:
        parte = int(p.query.get("parte") or 1)
    except ValueError:
        raise ErrorHttp(400, "parte inválida") from None
    with db.transaccion() as cur:
        return descargas.enlace(cur, p.usuario, p.entero("did"), parte)


# C32: detalle de llamadas. Supervisión, administración e investigación (R32.4); la base lo vuelve a mirar.
# C55: el detalle de todo el sistema, solo administración (la base lo vuelve a mirar).
@app.ruta("GET", "/api/detalle-llamadas-sistema/opciones", *ADMIN)
def detalle_sistema_opciones(p):
    with db.transaccion() as cur:
        return detalle_llamadas.opciones_sistema(cur, p.usuario)


@app.ruta("POST", "/api/detalle-llamadas-sistema/resumen", *ADMIN)
def detalle_sistema_resumen(p):
    with db.transaccion() as cur:
        return detalle_llamadas.resumen_sistema(cur, p.usuario, p.json() or {})


@app.ruta("POST", "/api/detalle-llamadas-sistema/descargar", *ADMIN)
def detalle_sistema_descargar(p):
    with db.transaccion() as cur:
        contenido, tipo, nombre = detalle_llamadas.descargar_sistema(cur, p.usuario, p.json() or {})
    return Respuesta(200, contenido, tipo, {"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.ruta("POST", "/api/detalle-llamadas-sistema/pedir", *ADMIN)
def detalle_sistema_pedir(p):
    with db.transaccion() as cur:
        r = detalle_llamadas.pedir_sistema(cur, p.usuario, p.json() or {})
    descargas.lanzar_trabajo()
    return r


@app.ruta("GET", "/api/detalle-llamadas/{id}/opciones", *GESTION)
def detalle_opciones(p):
    with db.transaccion() as cur:
        return detalle_llamadas.opciones(cur, p.usuario, p.entero("id"))


@app.ruta("POST", "/api/detalle-llamadas/{id}/resumen", *GESTION)
def detalle_resumen(p):
    with db.transaccion() as cur:
        return detalle_llamadas.resumen(cur, p.usuario, p.entero("id"), p.json() or {})


@app.ruta("POST", "/api/detalle-llamadas/{id}/descargar", *GESTION)
def detalle_descargar(p):
    with db.transaccion() as cur:
        contenido, tipo, nombre = detalle_llamadas.descargar(cur, p.usuario, p.entero("id"), p.json() or {})
    return Respuesta(200, contenido, tipo, {"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.ruta("POST", "/api/detalle-llamadas/{id}/pedir", *GESTION)
def detalle_pedir(p):
    with db.transaccion() as cur:
        r = detalle_llamadas.pedir(cur, p.usuario, p.entero("id"), p.json() or {})
    descargas.lanzar_trabajo()          # después del commit: el trabajo tiene que ver el pedido
    return r



# ───────────────────────────── C102: auditoría de caso ─────────────────────────────
# Solo supervisión y administración (R102.4); la base lo vuelve a mirar (invoke.puede_auditar y el disparador del
# registro de uso). POST porque cada una deja un hecho (R102.3).

@app.ruta("POST", "/api/auditoria/estudios/{id}/caso", *SUPERV)
def auditoria_buscar_caso(p):
    with db.transaccion() as cur:
        return auditoria.buscar_caso(cur, p.usuario, p.entero("id"), (p.json() or {}).get("telefono"))


@app.ruta("POST", "/api/auditoria/casos/{id}", *SUPERV)
def auditoria_caso(p):
    with db.transaccion() as cur:
        return auditoria.caso(cur, p.usuario, p.entero("id"))


@app.ruta("POST", "/api/auditoria/estudios/{id}/caso/descargar", *SUPERV)
def auditoria_descargar_caso(p):
    with db.transaccion() as cur:
        contenido, tipo, nombre = auditoria.descargar_caso(cur, p.usuario, p.entero("id"), p.json() or {})
    return Respuesta(200, contenido, tipo, {"Content-Disposition": f'attachment; filename="{nombre}"'})


# ───────────────────────────── C103: auditoría de estudio ─────────────────────────────
# Como C32: opciones, resumen (el total y las primeras 50, sin registrar), descarga directa hasta el umbral y pedido a
# la cola de C20 por encima. La descarga y el pedido dejan auditoria_descargada (R102.3).

@app.ruta("GET", "/api/auditoria/estudios/{id}/eventos/opciones", *SUPERV)
def auditoria_estudio_opciones(p):
    with db.transaccion() as cur:
        return auditoria.opciones(cur, p.usuario, p.entero("id"))


@app.ruta("POST", "/api/auditoria/estudios/{id}/eventos/resumen", *SUPERV)
def auditoria_estudio_resumen(p):
    with db.transaccion() as cur:
        return auditoria.resumen(cur, p.usuario, p.entero("id"), p.json() or {})


@app.ruta("POST", "/api/auditoria/estudios/{id}/eventos/descargar", *SUPERV)
def auditoria_estudio_descargar(p):
    with db.transaccion() as cur:
        contenido, tipo, nombre = auditoria.descargar(cur, p.usuario, p.entero("id"), p.json() or {})
    return Respuesta(200, contenido, tipo, {"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.ruta("POST", "/api/auditoria/estudios/{id}/eventos/pedir", *SUPERV)
def auditoria_estudio_pedir(p):
    with db.transaccion() as cur:
        r = auditoria.pedir(cur, p.usuario, p.entero("id"), p.json() or {})
    descargas.lanzar_trabajo()          # después del commit: el trabajo tiene que ver el pedido
    return r

# ───────────────────────────── puesto del encuestador ─────────────────────────────

@app.ruta("GET", "/api/estacion/estudios", *ENC)
def est_estudios(p):
    with db.transaccion() as cur:
        return estacion.estudios_disponibles(cur, p.usuario)


@app.ruta("GET", "/api/estacion/mis-numeros", *ENC)
def est_mis_numeros(p):
    """C54: lo del propio encuestador. El participante sale de la sesión, nunca de la consulta (R54.5).
    Con ?formato=xlsx, el mismo cuadro en Excel (R54.6)."""
    excel = _tablero_formato(p)
    with db.transaccion() as cur:
        d = mis_numeros.de_usuario(cur, p.usuario, p.query.get("desde"), p.query.get("hasta"), p.query.get("estudio"))
        return _xlsx(tablero_excel.mis_numeros(d, p.usuario.nombre, _ahora(cur), config().zona_horaria)) if excel else d


@app.ruta("POST", "/api/estacion/sesion", *ENC)
def est_sesion(p):
    with db.transaccion() as cur:
        d = p.json()
        return estacion.iniciar_sesion(cur, p.usuario, int(d["estudio_id"]), bool(d.get("escucha")))


@app.ruta("DELETE", "/api/estacion/sesion", *ENC)
def est_cerrar(p):
    with db.transaccion() as cur:
        estacion.cerrar_sesion(cur, p.usuario)


@app.ruta("GET", "/api/estacion/ultimo-cierre", *ENC)
def est_ultimo_cierre(p):
    with db.transaccion() as cur:
        return estacion.ultimo_cierre(cur, p.usuario)


@app.ruta("POST", "/api/estacion/estado", *ENC)
def est_estado(p):
    with db.transaccion() as cur:
        d = p.json()
        # C107, R107.2: la pausa lleva su tipo.
        return estacion.cambiar_estado(cur, p.usuario, d.get("estado"), d.get("tipo_pausa_id"))


# C107, R107.2: los tipos que el puesto ofrece al pausar. Se piden cada vez que abre el selector: uno que la
# administración desactivó deja de ofrecerse enseguida.
@app.ruta("GET", "/api/estacion/tipos-pausa", *ENC)
def est_tipos_pausa(p):
    with db.transaccion() as cur:
        return tipos_pausa.ofrecidos(cur)


@app.ruta("POST", "/api/estacion/siguiente", *ENC)
def est_siguiente(p):
    with db.transaccion() as cur:
        cierre = estacion.cerrar_si_no_activo(cur, p.usuario)
        if cierre:
            return {"caso": None, "sesion_cerrada": cierre}
        # C26: `liberados`, los casos no discables que el sistema sacó de circulación en el camino.
        return estacion.siguiente(cur, p.usuario)


@app.ruta("GET", "/api/estacion/agendas-hoy", *ENC)
def est_agendas_hoy(p):
    with db.transaccion() as cur:
        return agendas.mis_agendas_hoy(cur, p.usuario)


@app.ruta("GET", "/api/estacion/caso", *ENC)
def est_caso(p):
    with db.transaccion() as cur:
        caso = estacion.caso_actual(cur, p.usuario)
        # C100, R100.6: sin caso porque un recálculo se lo sacó de la pantalla, el puesto dice por qué.
        return {"caso": caso, "respuestas": None,
                "liberado": None if caso else estacion.liberado_por_recalculo(cur, p.usuario)}


@app.ruta("GET", "/api/estacion/casos/{id}/respuestas", *ENC)
def est_respuestas(p):
    with db.transaccion() as cur:
        return estacion.respuestas_del_caso(cur, p.usuario, p.entero("id"))


@app.ruta("POST", "/api/estacion/casos/{id}/saltar", *ENC)
def est_saltar(p):
    with db.transaccion() as cur:
        d = p.json()
        estacion.saltar_caso(cur, p.usuario, p.entero("id"), d.get("motivo", ""), d.get("detalle", ""))
        return {"sesion_cerrada": estacion.cerrar_si_no_activo(cur, p.usuario)}


@app.ruta("POST", "/api/estacion/numero/clasificar", *ENC)
def est_clasificar(p):
    d = p.json()
    with db.transaccion() as cur:
        return estacion.clasificar_numero(cur, p.usuario, d["numero"], d.get("caso_actual"))


def _sin_prohibidos(p, hacer):
    """Lo que puede terminar en un discado: si el número está en la lista de los que nunca se
    discan, no queda nada de lo que se iba a hacer, pero sí el intento y quién (C17, R17.4).

    C90, R90.6: si el tope global de llamadas está lleno tampoco queda nada (ni evento, ni intento, ni
    disposición: el caso sigue como estaba), y el rechazo se cuenta aparte, para Observabilidad (R90.11).

    C100, R100.6: lo mismo si el caso ya no corresponde llamarlo (la base lo rechazó): se cuenta en
    `invoke.discado_rechazado` y el puesto recibe el 409 con el texto."""
    try:
        with db.transaccion() as cur:
            return hacer(cur)
    except estacion.DiscadoProhibido as e:
        with db.transaccion() as cur:
            estacion.registrar_prohibido(cur, p.usuario, e.numero, e.normalizado)
        raise
    except estacion.SinCanales as e:
        with db.transaccion() as cur:
            estacion.registrar_sin_canales(cur, e)
        raise
    except estacion.CasoNoElegible as e:
        with db.transaccion() as cur:
            estacion.registrar_no_elegible(cur, e)
        raise


@app.ruta("POST", "/api/estacion/numero/resolver", *ENC)
def est_resolver(p):
    return _sin_prohibidos(p, lambda cur: estacion.resolver_numero(cur, p.usuario, p.json()))


@app.ruta("POST", "/api/estacion/llamar", *ENC)
def est_llamar(p):
    return _sin_prohibidos(p, lambda cur: estacion.llamar(cur, p.usuario, p.json()))


@app.ruta("POST", "/api/estacion/llamada/{accion}", *ENC)
def est_comando(p):
    with db.transaccion() as cur:
        estacion.comando(cur, p.usuario, p.params["accion"], p.json())


@app.ruta("POST", "/api/estacion/casos/{id}/iniciar", *ENC)
def est_iniciar(p):
    with db.transaccion() as cur:
        estacion.iniciar_encuesta(cur, p.usuario, p.entero("id"), p.json().get("llamada_id"))


@app.ruta("POST", "/api/estacion/casos/{id}/respuestas", *ENC)
def est_guardar(p):
    d = p.json()
    with db.transaccion() as cur:
        return estacion.guardar_respuestas(cur, p.usuario, p.entero("id"), d.get("respuestas", {}),
                                           d.get("llamada_id"), d.get("pantalla"))


@app.ruta("POST", "/api/estacion/casos/{id}/avisos", *ENC)
def est_aviso(p):
    """C36, R36.2: «Confirmar y seguir» en un aviso."""
    with db.transaccion() as cur:
        estacion.confirmar_aviso(cur, p.usuario, p.entero("id"), p.json())


@app.ruta("POST", "/api/estacion/casos/{id}/cuotas", *ENC)
def est_cuotas(p):
    with db.transaccion() as cur:
        return estacion.evaluar_cuotas(cur, p.usuario, p.entero("id"), p.json().get("respuestas", {}))


@app.ruta("POST", "/api/estacion/finalizar", *ENC)
def est_finalizar(p):
    with db.transaccion() as cur:
        r = estacion.finalizar(cur, p.usuario, p.json())
        return {**r, "sesion_cerrada": estacion.cerrar_si_no_activo(cur, p.usuario)}


# C25, R25.4: reintentar el disparo automático (por ejemplo, cuando volvió el audio).
@app.ruta("POST", "/api/estacion/casos/{id}/disparar", *ENC)
def est_disparar(p):
    return _sin_prohibidos(p, lambda cur: estacion.disparar(cur, p.usuario, p.entero("id")))


@app.ruta("GET", "/api/estacion/intento", *ENC)
def est_intento(p):
    caso = p.query.get("caso")
    if not caso:
        raise ErrorHttp(400, "falta el caso")
    with db.transaccion() as cur:
        pid = estacion._participante(cur, p.usuario)
        return estacion.estado_intento(cur, pid, int(caso), p.query.get("llamada") or None)


def _accion(p, hacer):
    """C27 a C29: las acciones que cierran el intento devuelven lo mismo que `finalizar`."""
    with db.transaccion() as cur:
        r = hacer(cur, p.usuario, p.json() or {})
        return {**r, "sesion_cerrada": estacion.cerrar_si_no_activo(cur, p.usuario) if "caso" in r else None}


@app.ruta("POST", "/api/estacion/calificar-llamada", *ENC)
def est_calificar_llamada(p):
    return _accion(p, estacion.calificar_llamada)


@app.ruta("POST", "/api/estacion/calificar-encuesta", *ENC)
def est_calificar_encuesta(p):
    return _accion(p, estacion.calificar_encuesta)


@app.ruta("POST", "/api/estacion/interrumpir", *ENC)
def est_interrumpir(p):
    return _accion(p, estacion.interrumpir)


@app.ruta("POST", "/api/estacion/agendar", *ENC)
def est_agendar(p):
    return _accion(p, estacion.agendar)


@app.ruta("POST", "/api/estacion/terminar", *ENC)
def est_terminar(p):
    return _accion(p, estacion.terminar_encuesta)


@app.ruta("GET", "/api/estacion/cuestionarios/{id}", *ENC)
def est_cuestionario(p):
    """C106: la definición de una versión que el puesto necesita (la de la entrevista de un caso suyo, o la vigente)."""
    with db.transaccion() as cur:
        return estacion.definicion_para_puesto(cur, p.usuario, p.entero("id"))


@app.ruta("POST", "/api/estacion/casos/{id}/telefonos", *ENC)
def est_agregar_telefono(p):
    """C105, R105.5: «Agregar teléfono». No disca nada: no pasa por _sin_prohibidos."""
    with db.transaccion() as cur:
        return estacion.agregar_telefono(cur, p.usuario, p.entero("id"), (p.json() or {}).get("numero", ""))


@app.ruta("POST", "/api/estacion/casos/{id}/notas", *ENC)
def est_nota(p):
    d = p.json() or {}
    with db.transaccion() as cur:
        return estacion.escribir_nota(cur, p.usuario, p.entero("id"), d.get("texto", ""), d.get("llamada_id"))


# ───────────────────────────── C70 y C72: el editor ─────────────────────────────
# Rutas propias del editor: /api/estudios/{id} ya toma cualquier segundo tramo como un id.

@app.ruta("GET", "/api/editor/estudios", *INVEST)
def editor_buscar_estudios(p):
    with db.transaccion() as cur:
        texto = p.query.get("q") or ""
        r = estudios.buscar(cur, texto, int(p.query.get("limite") or estudios.MAX_BUSQUEDA))
        # R70.3: sin texto, primero los recientes de esa persona.
        r["recientes"] = [] if texto.strip() else estudios.recientes(cur, p.usuario.uid)
        # C106: también los cuestionarios, por su nombre o por los estudios que los usan.
        r["cuestionarios"] = cuestionarios.listar_bases(cur, texto, 8)["cuestionarios"]
        return r


@app.ruta("POST", "/api/editor/estudios/{id}/presencia", *INVEST)
def editor_presencia(p):
    with db.transaccion() as cur:
        return {"otros": estudios.presencia(cur, p.entero("id"), p.usuario.uid)}


@app.ruta("DELETE", "/api/editor/estudios/{id}/presencia", *INVEST)
def editor_salir(p):
    with db.transaccion() as cur:
        estudios.salir_del_editor(cur, p.entero("id"), p.usuario.uid)
        return {"ok": True}


# ───────────────────────────── C80: administración de disposiciones ─────────────────────────────
# R80.7: supervisión e investigación miran el diccionario; solo la administración lo cambia.

@app.ruta("GET", "/api/diccionario", *GESTION)
def dicc_resumen(p):
    with db.transaccion() as cur:
        return diccionario.resumen(cur)


@app.ruta("GET", "/api/diccionario/versiones/{id}", *GESTION)
def dicc_version(p):
    with db.transaccion() as cur:
        return diccionario.version(cur, p.entero("id"))


@app.ruta("POST", "/api/diccionario/borrador", *ADMIN)
def dicc_clonar(p):
    d = p.json() or {}
    with db.transaccion() as cur:
        return diccionario.clonar(cur, p.usuario, int(d["version"]) if d.get("version") else None)


@app.ruta("PATCH", "/api/diccionario/borrador", *ADMIN)
def dicc_editar(p):
    with db.transaccion() as cur:
        return diccionario.editar(cur, p.usuario, p.json() or {})


@app.ruta("DELETE", "/api/diccionario/borrador", *ADMIN)
def dicc_descartar(p):
    with db.transaccion() as cur:
        return diccionario.descartar(cur)


@app.ruta("POST", "/api/diccionario/borrador/publicar", *ADMIN)
def dicc_publicar(p):
    with db.transaccion() as cur:
        return diccionario.publicar(cur, p.usuario, (p.json() or {}).get("motivo", ""))


# ───────────────────────────── C77: lista negra reportada y validada ─────────────────────────────

@app.ruta("GET", "/api/lista-negra/motivos", "encuestador", "supervisor", "administrador")
def ln_motivos(p):
    with db.transaccion() as cur:
        return lista_negra.motivos(cur, todos=p.query.get("todos") == "1" and "administrador" in p.usuario.roles)


@app.ruta("POST", "/api/lista-negra/motivos", *ADMIN)
def ln_motivo_crear(p):
    with db.transaccion() as cur:
        return lista_negra.crear_motivo(cur, (p.json() or {}).get("nombre", ""), p.usuario.uid)


@app.ruta("DELETE", "/api/lista-negra/motivos/{id}", *ADMIN)
def ln_motivo_baja(p):
    with db.transaccion() as cur:
        return lista_negra.baja_motivo(cur, p.entero("id"), p.usuario.uid)


@app.ruta("POST", "/api/estacion/casos/{id}/lista-negra", *ENC)
def est_reportar_numero(p):
    with db.transaccion() as cur:
        return lista_negra.reportar(cur, p.usuario, p.entero("id"), p.json() or {})


@app.ruta("GET", "/api/supervision/lista-negra/pendientes", *SUPERV)
def sup_ln_pendientes(p):
    with db.transaccion() as cur:
        return lista_negra.pendientes(cur)


@app.ruta("POST", "/api/supervision/lista-negra/resolver", *SUPERV)
def sup_ln_resolver(p):
    d = p.json() or {}
    with db.transaccion() as cur:
        return lista_negra.resolver(cur, p.usuario, d.get("accion", ""), d.get("numeros") or [], d.get("nota"))


@app.ruta("GET", "/api/supervision/lista-negra", *SUPERV)
def sup_ln_listado(p):
    with db.transaccion() as cur:
        return lista_negra.listado(cur, p.query.get("buscar"))


@app.ruta("POST", "/api/supervision/lista-negra/baja", *SUPERV)
def sup_ln_baja(p):
    d = p.json() or {}
    with db.transaccion() as cur:
        return lista_negra.baja(cur, p.usuario, d.get("numero", ""), d.get("nota"))


@app.ruta("GET", "/api/supervision/lista-negra/historial", *SUPERV)
def sup_ln_historial(p):
    with db.transaccion() as cur:
        return lista_negra.historial(cur, p.query.get("numero") or "")


@app.ruta("POST", "/api/estacion/calidad", *ENC)
def est_calidad(p):
    with db.transaccion() as cur:
        estacion.calidad_red(cur, p.usuario, p.json().get("muestras", []))


@app.ruta("POST", "/api/estacion/prueba-audio", *ENC)
def est_prueba(p):
    with db.transaccion() as cur:
        estacion.prueba_audio(cur, p.usuario, p.json())


def despachar(p: Peticion) -> Respuesta:
    """Punto de entrada único. Nada se escapa sin convertirse en respuesta (encargo M2)."""
    from psycopg_pool import PoolTimeout

    try:
        return app.despachar(p)
    except KeyError as e:
        return Respuesta.json({"error": f"falta el campo {e.args[0]}"}, 400)
    except ErrorHttp as e:  # pragma: no cover - el enrutador ya las atrapa
        return Respuesta.json({"error": e.mensaje}, e.estado)
    except PoolTimeout:
        # Encargo M3: todas las conexiones ocupadas más allá del tiempo de espera.
        log.warning("pool de conexiones agotado: %s %s", p.metodo, p.ruta)
        return Respuesta.json({"error": "el servidor está ocupado; reintentá en unos segundos"}, 503)
    except Exception:  # noqa: BLE001 - lo inesperado se registra completo y se responde 500
        log.exception("error inesperado en %s %s", p.metodo, p.ruta)
        return Respuesta.json({"error": "error interno; quedó registrado"}, 500)
