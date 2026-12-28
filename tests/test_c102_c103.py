"""C102 y C103: auditoría de caso y de estudio (specs/INVOKE 2 — C102 y C103 auditoría de caso y de estudio.md).

Paso de la base (R102.1 a R102.4): la traducción de cada evento (invoke/dominio/auditoria.py, la única), el
enriquecimiento (invoke/servicios/auditoria.py), el registro de uso que valida la base, el acceso, la 0047 (forma,
índices y su guarda) y el arreglo de escucha_finalizada.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
import uuid

import psycopg
import pytest

from invoke import db
from invoke.dominio import auditoria as dom
from invoke.dominio.auditoria import Contexto

RAIZ = pathlib.Path(__file__).resolve().parent.parent
M0046 = RAIZ / "db" / "migrations" / "0046_limpieza_fuera_de_recorrido.sql"
M0047 = RAIZ / "db" / "migrations" / "0047_auditoria_de_caso_y_de_estudio.sql"

# Las etiquetas de la versión 2 del diccionario (las que usa un estudio nuevo).
CTX = Contexto(zona="America/Montevideo",
               etiquetas_tel={4: "Contesta", 6: "No contesta", 31: "Contestador telefónico detectado por el sistema",
                              32: "Falso positivo de contestador"},
               etiquetas_enc={3: "Completa", 5: "Agendada", 7: "Interrumpida"})
T0 = dt.datetime(2026, 12, 28, 15, 4, 5, tzinfo=dt.timezone.utc)
LLAMADA = "5b0c8f4e-0000-4000-8000-000000000001"


def _ev(tipo, datos=None, **kw):
    """Una fila como la trae servicios.auditoria.ENRIQUECER."""
    return {"id": 1, "tipo": tipo, "ocurrido_en": T0, "estudio_id": 1, "caso_id": None, "llamada_id": None,
            "participante_id": None, "autor": None, "datos": datos if datos is not None else {}, "identificador": None,
            "numero": None, "encuestador": None, "encuestador_uid": None, "autor_nombre": None,
            "reserva_origen": None, "reserva_autor": None, "del_numero": False, **kw}


ANA = {"participante_id": 3, "encuestador": "Ana Pérez", "encuestador_uid": "uid-ana"}
JUAN = {"autor": "uid-juan", "autor_nombre": "Juan Gómez"}
DE_LLAMADA = {"caso_id": 10, "llamada_id": LLAMADA, "numero": "099123456"}

# Un ejemplo por tipo, con las claves que deja su escritor real (el mapa de la lectura, en CRUZADO §3).
EJEMPLOS = {
    "muestra_cargada": _ev("muestra_cargada", {"guia_id": 3, "nombre": "Base", "casos": 1200, "telefonos": 1500,
                                               "origen": "archivo", "de_suplentes": False, "semilla": 7}, **JUAN),
    "caso_creado": _ev("caso_creado", {"origen": "derivado", "caso_origen": 9, "motivo": "otro integrante del hogar",
                                       "telefono_id": 5}, caso_id=10, **ANA, autor="uid-ana"),
    "telefono_agregado": _ev("telefono_agregado", {"telefono_id": 9, "numero": "099111222"}, caso_id=10,
                             autor="uid-ana", **{k: v for k, v in ANA.items() if k != "participante_id"}),
    "caso_asignado": _ev("caso_asignado", {"paso": 7, "modo": "preview", "poblacion": "fresco", "sorteo": "fresco"},
                         caso_id=10, **ANA),
    "caso_liberado": _ev("caso_liberado", {"motivo": "clasificado"}, caso_id=10, **ANA),
    "caso_reservado": _ev("caso_reservado", {"origen": "supervisor", "hasta": "2026-12-29T02:59:59+00:00",
                                             "nota": "llamalo a la tarde"}, caso_id=10, **ANA, **JUAN),
    "reserva_liberada": _ev("reserva_liberada", {"motivo": "vencida"}, caso_id=10, **ANA),
    "reagendada": _ev("reagendada", caso_id=10),
    "llamada_originada": _ev("llamada_originada", {"telefono_id": 1, "numero": "099123456",
                                                   "numero_normalizado": "99123456", "modo": "preview",
                                                   "tipo": "encuesta", "grabar": True}, **DE_LLAMADA, **ANA),
    "llamada_atendida": _ev("llamada_atendida", **DE_LLAMADA),
    "amd_resultado": _ev("amd_resultado", {"resultado": "MACHINE"}, **DE_LLAMADA),
    "llamada_conectada": _ev("llamada_conectada", **DE_LLAMADA, **ANA),
    "llamada_abandonada": _ev("llamada_abandonada", **DE_LLAMADA),
    "llamada_descartada": _ev("llamada_descartada", {"motivo": "sin encuestadores disponibles"}, **DE_LLAMADA),
    "llamada_finalizada": _ev("llamada_finalizada", {"causa": 16}, **DE_LLAMADA, **ANA),
    "disposicion_telefono": _ev("disposicion_telefono", {"codigo": 6, "automatica": False}, **DE_LLAMADA, **ANA),
    "reclasificacion_amd": _ev("reclasificacion_amd", {"de": 31, "a": 32}, **DE_LLAMADA, **JUAN),
    "encuesta_iniciada": _ev("encuesta_iniciada", **DE_LLAMADA, **ANA),
    "pantalla": _ev("pantalla", {"pantalla": "S_SUC", "segundos": 42}, **DE_LLAMADA, **ANA),
    "aviso_confirmado": _ev("aviso_confirmado", {"pantalla": "S_EDAD", "validacion": 0, "error": "La edad parece alta",
                                                 "respuestas": {"EDAD": "99"}}, **DE_LLAMADA, **ANA),
    "disposicion_encuesta": _ev("disposicion_encuesta", {"codigo": 5, "motivo": "vuelve el lunes",
                                                         "agenda_desde": "2026-12-30T13:00:00+00:00",
                                                         "agenda_hasta": "2026-12-30T15:00:00+00:00", "clase": "soft",
                                                         "preservar_encuestador": True, "recorrido": "actual"},
                                **DE_LLAMADA, **ANA),
    "respuesta_descartada": _ev("respuesta_descartada", {"variable": "P3", "valor_anterior": "2", "regla": "cierre",
                                                         "origen": "puesto"}, caso_id=10, **ANA),
    "cuota_excedida": _ev("cuota_excedida", caso_id=10),
    "discado_prohibido": _ev("discado_prohibido", {"numero": "099123456", "numero_normalizado": "99123456"},
                             **ANA, autor="uid-ana"),
    "caso_nota": _ev("caso_nota", {"texto": "pidió que lo llamen de tarde", "origen": "puesto"}, **DE_LLAMADA, **ANA,
                     autor="uid-ana"),
    "caso_cerrado": _ev("caso_cerrado", {"motivo": "tope_intentos"}, caso_id=10, autor="sistema",
                        autor_nombre="sistema"),
    "suplente_activado": _ev("suplente_activado", {"caso_caido": 10, "entrante": 11, "modo": "uno_a_uno", "ranura": 1,
                                                   "como_libre": False}, caso_id=10, autor="sistema",
                             autor_nombre="sistema"),
    "lista_negra_reporte": _ev("lista_negra_reporte", {"numero": "099123456", "motivo_id": 1,
                                                       "motivo": "Pidió no ser llamado"}, **DE_LLAMADA, **ANA,
                               autor="uid-ana"),
    "lista_negra_validada": _ev("lista_negra_validada", {"numero": "099123456", "numero_normalizado": "99123456",
                                                         "nota": "", "reportes": 1}, estudio_id=None, **JUAN),
    "lista_negra_descartada": _ev("lista_negra_descartada", {"numero": "099123456", "numero_normalizado": "99123456"},
                                  estudio_id=None, **JUAN),
    "lista_negra_baja": _ev("lista_negra_baja", {"numero": "099123456", "numero_normalizado": "99123456"},
                            estudio_id=None, **JUAN),
    "sesion_iniciada": _ev("sesion_iniciada", {"sesion_id": str(uuid.uuid4())}, **ANA),
    "sesion_finalizada": _ev("sesion_finalizada", {"motivo": "cierre"}, **ANA),
    "inactividad_iniciada": _ev("inactividad_iniciada", {"tolerancia_min": 5, "estado_previo": "en_caso"},
                                caso_id=10, **ANA, autor="sistema", autor_nombre="sistema"),
    "inactividad_terminada": _ev("inactividad_terminada", {"motivo": "interaccion"}, caso_id=10, **ANA),
    "escucha_iniciada": _ev("escucha_iniciada", {"susurro": False}, **DE_LLAMADA, **ANA, **JUAN),
    "escucha_finalizada": _ev("escucha_finalizada", {}, **DE_LLAMADA, **ANA, **JUAN),
    "estudio_modificado": _ev("estudio_modificado", {"accion": "parametros", "cambios": {"n_inicial": 2}}, **JUAN),
    "guia_activada": _ev("guia_activada", {"guia_id": 3, "nombre": "Base"}, **JUAN),
    "guia_desactivada": _ev("guia_desactivada", {"guia_id": 3, "nombre": "Base"}, **JUAN),
    "cuestionario_importado": _ev("cuestionario_importado", {"archivo": "cuestionario.docx", "tokens_entrada": 10},
                                  **JUAN),
    "limpieza_fuera_de_recorrido": _ev("limpieza_fuera_de_recorrido", {"casos": 3, "variables": 5,
                                                                       "caso_ids": [1, 2, 3]}, **JUAN),
    "descarga_pedida": _ev("descarga_pedida", {"descarga_id": 4, "tipo": "detalle_llamadas", "formato": "invoke"},
                           **JUAN),
    "descarga_enlace": _ev("descarga_enlace", {"descarga_id": 4, "parte": 1, "objeto": "1/4.csv"}, **JUAN),
    "detalle_llamadas_descargado": _ev("detalle_llamadas_descargado", {"filtro": {}, "formato": "invoke",
                                                                       "llamadas": 120}, **JUAN),
    "auditoria_consultada": _ev("auditoria_consultada", {"telefono": "99123456", "casos": 1, "caso_ids": [10],
                                                         "origen": "busqueda"}, **JUAN),
    "auditoria_descargada": _ev("auditoria_descargada", {"alcance": "caso", "via": "directa", "filtro": {},
                                                         "filas": 12}, **JUAN),
    "llamada_timbrando": _ev("llamada_timbrando", llamada_id=LLAMADA, estudio_id=None),
    "grabacion": _ev("grabacion", {"archivo": "llamada.wav"}, **DE_LLAMADA),
    "grabacion_subida": _ev("grabacion_subida", {"uri": "gs://b/o", "bytes": 10}, llamada_id=LLAMADA, autor="ari",
                            autor_nombre="ari", estudio_id=None),
    "estado_participante": _ev("estado_participante", {"estado": "pausa", "motivo": "no_atendio"}, **ANA,
                               autor="pacer", autor_nombre="pacer"),
    "audio_conectado": _ev("audio_conectado", {"canal": "c-1"}, **ANA, estudio_id=None),
    "audio_desconectado": _ev("audio_desconectado", {"canal": "c-1"}, **ANA, estudio_id=None),
    "prueba_audio": _ev("prueba_audio", {"ok": True}, **ANA, estudio_id=None),
    "pacer_ajuste": _ev("pacer_ajuste", {"n_anterior": 2.0, "n_nuevo": 1.5, "motivo": "abandono alto",
                                         "origen": "pacer"}, autor="pacer", autor_nombre="pacer"),
    "prueba_discado": _ev("prueba_discado", {"prueba": "p1", "numero": "099123456"}, estudio_id=None, **JUAN),
    "prueba_discado_resultado": _ev("prueba_discado_resultado", {"prueba": "p1", "atendio": True, "causa": 16},
                                    estudio_id=None),
    "descarga_reintentada": _ev("descarga_reintentada", {"descarga_id": 4, "error": "se cortó"}, **JUAN),
    "descarga_lista": _ev("descarga_lista", {"descarga_id": 4, "partes": [], "grabaciones": 3}, autor="sistema",
                          autor_nombre="sistema"),
    "descarga_fallida": _ev("descarga_fallida", {"descarga_id": 4, "error": "el armado se interrumpió tres veces"},
                            autor="sistema", autor_nombre="sistema"),
    "usuario_desactivado": _ev("usuario_desactivado", {"uid": "uid-ana", "nombre": "Ana Pérez",
                                                       "reservas_liberadas": 0}, **ANA, **JUAN, estudio_id=None),
    "usuario_reactivado": _ev("usuario_reactivado", {"uid": "uid-ana", "nombre": "Ana Pérez"}, **ANA, **JUAN,
                              estudio_id=None),
}


def _tipos_del_check(cur):
    from tests.test_c91_c99 import _tipos_del_check as t

    return t(cur)


# ─────────────────────────── R102.2: operativos y técnicos ───────────────────────────

@pytest.mark.usefixtures("dsn_base")
def test_r102_2_cada_tipo_del_check_tiene_traduccion_y_grupo(cur):
    """Igualdad, no inclusión: un tipo que agregue un pedido futuro hace fallar este test hasta que se traduce y se
    clasifica (criterio 1 de R102.2), y un sobrante (una errata) también."""
    tipos, _ = _tipos_del_check(cur)
    assert len(tipos) == 62
    assert tipos == dom.OPERATIVOS | dom.TECNICOS == set(dom.PLANTILLAS)
    assert not dom.OPERATIVOS & dom.TECNICOS
    # C103 «por grupo»: cada tipo en exactamente una categoría; los técnicos son la suya.
    en_categorias = [t for ts in dom.CATEGORIAS.values() for t in ts]
    assert len(en_categorias) == len(set(en_categorias)) and set(en_categorias) == tipos
    assert set(dom.CATEGORIAS["Técnicos"]) == dom.TECNICOS


def test_r102_2_grupos_como_la_tabla_del_pedido():
    """La tabla de R102.2, copiada del pedido, más los dos de R102.3 como operativos."""
    operativos = """muestra_cargada caso_creado telefono_agregado caso_asignado caso_liberado caso_reservado
        reserva_liberada reagendada llamada_originada llamada_atendida amd_resultado llamada_conectada
        llamada_abandonada llamada_descartada llamada_finalizada disposicion_telefono reclasificacion_amd
        encuesta_iniciada pantalla aviso_confirmado disposicion_encuesta respuesta_descartada cuota_excedida
        discado_prohibido caso_nota caso_cerrado suplente_activado lista_negra_reporte lista_negra_validada
        lista_negra_descartada lista_negra_baja sesion_iniciada sesion_finalizada inactividad_iniciada
        inactividad_terminada escucha_iniciada escucha_finalizada estudio_modificado guia_activada guia_desactivada
        cuestionario_importado limpieza_fuera_de_recorrido descarga_pedida descarga_enlace
        detalle_llamadas_descargado""".split()
    tecnicos = """llamada_timbrando grabacion grabacion_subida estado_participante audio_conectado audio_desconectado
        prueba_audio pacer_ajuste prueba_discado prueba_discado_resultado descarga_reintentada descarga_lista
        descarga_fallida usuario_desactivado usuario_reactivado""".split()
    assert len(operativos) == 45 and len(tecnicos) == 15
    assert dom.OPERATIVOS == set(operativos) | {"auditoria_consultada", "auditoria_descargada"}
    assert dom.TECNICOS == set(tecnicos)
    assert all(dom.grupo(t) == "operativo" for t in operativos) and all(dom.grupo(t) == "tecnico" for t in tecnicos)


def test_r102_2_tipo_sin_traduccion_se_muestra_con_su_nombre_y_como_tecnico():
    """Criterio 2 de R102.2: nunca se pierde. Y un tipo conocido con datos que no alcanzan (los {} de la semilla, un
    historial viejo, datos mal formados) cae a su nombre técnico sin romper."""
    f = dom.fila(_ev("tipo_inventado", {"x": 1}), CTX)
    assert (f["descripcion"], f["evento"], f["grupo"]) == ("tipo_inventado", "tipo_inventado", "tecnico")
    assert json.loads(f["detalle"]) == {"x": 1}
    assert dom.visible(f, tecnicos=True, solo_numero=False) and not dom.visible(f, tecnicos=False, solo_numero=False)
    raros = [
        _ev("disposicion_telefono", {}), _ev("disposicion_telefono", {"codigo": "seis"}),
        _ev("pantalla", {"segundos": 3}), _ev("caso_asignado", {}), _ev("llamada_conectada"),
        _ev("auditoria_descargada", {"alcance": "otro", "filas": 1}), _ev("muestra_cargada", {"nombre": "x"}),
        _ev("caso_reservado", {"origen": "supervisor", "hasta": "ayer"}, **ANA, **JUAN),
        _ev("disposicion_encuesta", {"codigo": None}), _ev("caso_nota", {"texto": None}),
        _ev("llamada_originada", ["no", "es", "un", "objeto"], participante_id=3), _ev("pantalla", None),
        _ev("respuesta_descartada", "texto suelto"), _ev("pacer_ajuste", {"n_anterior": None, "n_nuevo": 2}),
    ]
    for ev in raros:
        f = dom.fila(ev, CTX)
        assert f["descripcion"] == ev["tipo"], (ev, f["descripcion"])
        assert f["grupo"] == dom.grupo(ev["tipo"])
    # Con encuestador, el caso_asignado de la semilla (datos {}) se lee igual: «Asignado a …».
    assert dom.describir(_ev("caso_asignado", {}, **ANA), CTX) == "Asignado a Ana Pérez"


def test_r102_1_hay_un_ejemplo_por_tipo():
    assert set(EJEMPLOS) == dom.OPERATIVOS | dom.TECNICOS


@pytest.mark.parametrize("tipo", sorted(EJEMPLOS))
def test_r102_1_cada_tipo_se_traduce_con_un_ejemplo_real(tipo):
    f = dom.fila(EJEMPLOS[tipo], CTX)
    texto = f["descripcion"]
    assert texto and texto != tipo, texto
    assert "None" not in texto and "{" not in texto and "}" not in texto, texto
    assert f["evento"] == tipo and f["grupo"] == dom.grupo(tipo)
    assert list(f)[:len(dom.COLUMNAS)] == list(dom.COLUMNAS)
    assert all(isinstance(f[c], str) for c in dom.COLUMNAS if c != "caso")
    json.loads(f["detalle"])


# ─────────────────────────── R102.1: los textos del pedido ───────────────────────────

def test_r102_1_ejemplos_del_pedido():
    d = lambda ev: dom.describir(ev, CTX)  # noqa: E731
    assert d(EJEMPLOS["caso_asignado"]) == "Seleccionado del estudio y asignado a Ana Pérez"
    sala = _ev("caso_asignado", {"paso": 1, "modo": "preview", "clase": "hard", "reserva": True}, caso_id=10, **ANA,
               reserva_origen="supervisor", reserva_autor="Juan Gómez")
    assert d(sala) == "Asignado por el supervisor Juan Gómez" and dom.autor(sala) == "Juan Gómez"
    agenda = {**sala, "reserva_origen": "agenda_propia", "reserva_autor": "Ana Pérez"}
    assert d(agenda) == "Asignado a Ana Pérez por su agenda" and dom.autor(agenda) == ""
    pacer = _ev("llamada_originada", {"numero": "099123456", "numero_normalizado": "99123456", "modo": "predictivo",
                                      "tipo": "encuesta"}, **DE_LLAMADA)
    assert d(pacer) == "Seleccionado del estudio por el discador predictivo" and dom.autor(pacer) == "pacer"
    power = {**pacer, "datos": {**pacer["datos"], "modo": "power"}}
    assert d(power) == "Seleccionado del estudio por el discador power"
    assert d(EJEMPLOS["llamada_originada"]) == "Llamada al 099123456"
    disparo = {**EJEMPLOS["llamada_originada"], "datos": {**EJEMPLOS["llamada_originada"]["datos"],
                                                          "disparo": "automatico"}}
    assert d(disparo) == "Llamada al 099123456 (disparo automático)"
    assert d(EJEMPLOS["disposicion_telefono"]) == "Disposición de teléfono: 6 No contesta"
    automatica = _ev("disposicion_telefono", {"codigo": 6, "automatica": True, "causa": 19}, **DE_LLAMADA)
    assert d(automatica) == "Disposición de teléfono: 6 No contesta" and dom.autor(automatica) == "sistema"
    assert d(EJEMPLOS["caso_liberado"]) == "Liberado"
    assert d(EJEMPLOS["caso_cerrado"]) == "Cerrado: tope de intentos"
    assert d(EJEMPLOS["pantalla"]) == "Pantalla S_SUC, 42 s"
    assert d(EJEMPLOS["llamada_conectada"]) == "Conectado con Ana Pérez"
    assert d(_ev("caso_asignado", {"paso": "fuera_de_marco"}, **ANA)) == "Caso fuera de marco asignado a Ana Pérez"
    assert d(EJEMPLOS["reclasificacion_amd"]) == (
        "Reclasificada: 31 Contestador telefónico detectado por el sistema → 32 Falso positivo de contestador")
    assert d(EJEMPLOS["disposicion_encuesta"]) == (
        "Disposición de encuesta: 5 Agendada, agendada del 2026-12-30 10:00 al 2026-12-30 12:00 (soft). "
        "Motivo: vuelve el lunes")
    correccion = _ev("disposicion_encuesta", {"codigo": 3, "origen": "reclasificacion", "desde": 7, "motivo": "error"},
                     caso_id=10, **JUAN)
    assert d(correccion) == "Corrección de disposición de encuesta: 7 Interrumpida → 3 Completa. Motivo: error"
    assert d(EJEMPLOS["caso_reservado"]) == (
        "Reservado por el supervisor Juan Gómez para Ana Pérez hasta 2026-12-28 23:59 — nota: llamalo a la tarde")


def test_r102_1_fecha_y_hora_en_la_zona_del_estudio_con_segundos():
    f = dom.fila(EJEMPLOS["pantalla"], CTX)
    assert (f["fecha"], f["hora"]) == ("2026-12-28", "12:04:05")
    madrid = dom.fila(EJEMPLOS["pantalla"], Contexto(zona="Europe/Madrid"))
    assert (madrid["fecha"], madrid["hora"]) == ("2026-12-28", "16:04:05")
    # 01:30 en UTC todavía es el día anterior en Montevideo.
    tarde = dom.fila({**EJEMPLOS["pantalla"], "ocurrido_en": dt.datetime(2026, 12, 29, 1, 30, tzinfo=dt.timezone.utc)},
                     CTX)
    assert (tarde["fecha"], tarde["hora"]) == ("2026-12-28", "22:30:00")


def test_r102_1_autor_solo_si_no_fue_el_encuestador():
    a = dom.autor
    assert a(EJEMPLOS["discado_prohibido"]) == "" and a(EJEMPLOS["lista_negra_reporte"]) == ""
    assert a(EJEMPLOS["caso_nota"]) == "" and a(EJEMPLOS["caso_asignado"]) == "" and a(EJEMPLOS["pantalla"]) == ""
    assert a(EJEMPLOS["escucha_iniciada"]) == "Juan Gómez" and a(EJEMPLOS["reclasificacion_amd"]) == "Juan Gómez"
    assert a(_ev("disposicion_telefono", {"codigo": 6, "automatica": True}, **DE_LLAMADA)) == "sistema"
    assert a(EJEMPLOS["llamada_atendida"]) == "sistema" and a(EJEMPLOS["caso_cerrado"]) == "sistema"
    assert a(EJEMPLOS["pacer_ajuste"]) == "pacer" and a(EJEMPLOS["llamada_descartada"]) == "pacer"
    assert a(EJEMPLOS["grabacion_subida"]) == "ari"
    # Un autor sin usuario (un uid que ya no está) sale tal cual.
    assert a(_ev("caso_nota", {"texto": "x"}, autor="uid-viejo", **ANA)) == "uid-viejo"


def test_r102_1_sin_respuestas_ni_en_descripcion_ni_en_detalle():
    """No objetivo del pedido (DI-227): ni los valores de respuesta_descartada ni las respuestas del aviso."""
    eventos = [_ev("respuesta_descartada", {"variable": "P3", "valor_anterior": "SECRETO", "valor_recalculado": 99,
                                            "regla": "cierre", "origen": "puesto"}, caso_id=10),
               _ev("respuesta_descartada", {"variable": "P4", "valor_anterior": "SECRETO", "regla": "tramo"}),
               _ev("aviso_confirmado", {"pantalla": "S_EDAD", "error": "Revisá", "respuestas": {"P1": "SECRETO",
                                                                                               "EDAD": 99}})]
    filas = [dom.fila(ev, CTX) for ev in eventos]
    texto = dom.a_csv(filas)
    assert "SECRETO" not in texto and "99" not in texto.replace("2026", "")
    assert json.loads(filas[2]["detalle"]) == {"pantalla": "S_EDAD", "error": "Revisá", "variables": ["EDAD", "P1"]}
    assert filas[0]["descripcion"] == "Fórmula recalculada: P3"
    assert filas[1]["descripcion"] == "Respuesta descartada: P4 (fuera del recorrido, regla tramo)"
    # Lo demás va tal cual (ordenado), para quien necesite el dato crudo.
    assert json.loads(dom.fila(EJEMPLOS["disposicion_telefono"], CTX)["detalle"]) == {"automatica": False, "codigo": 6}


def test_r102_1_csv_con_las_once_columnas_punto_y_coma_y_fin_de_linea_de_windows():
    from invoke.servicios import auditoria

    filas = [dom.fila(EJEMPLOS[t], CTX) for t in ("caso_asignado", "llamada_originada", "caso_nota")]
    datos = auditoria.csv_bytes(filas)
    assert datos.startswith("\ufeff".encode())
    lineas = datos.decode("utf-8-sig").split("\r\n")
    assert lineas[0] == ";".join(dom.COLUMNAS) and len(dom.COLUMNAS) == 11
    assert lineas[2].split(";")[:6] == ["2026-12-28", "12:04:05", "10", "", "099123456", "llamada_originada"]
    assert dom.visible(filas[1], tecnicos=False, solo_numero=False)
    assert not dom.visible(filas[1], tecnicos=True, solo_numero=True)
    assert dom.visible({**filas[1], "del_numero": True}, tecnicos=False, solo_numero=True)


# ─────────────────────────── con la base ───────────────────────────

FUENTE_CASO = "SELECT * FROM invoke.auditoria_eventos_caso(%s)"


def _linea(cur, caso_id, numero=None):
    from invoke.servicios import auditoria

    c = db.uno(cur, "SELECT estudio_id FROM invoke.caso WHERE id = %s", (caso_id,))
    return auditoria.filas(cur, FUENTE_CASO, (caso_id,), auditoria.contexto(cur, c["estudio_id"]), numero)


@pytest.mark.usefixtures("dsn_base")
def test_r102_1_etiquetas_de_la_version_del_estudio(cur, esc):
    """Regla 12: un estudio lee las etiquetas de su versión del diccionario, no de la última publicada (C80)."""
    from invoke.servicios import auditoria, diccionario, estacion

    viejo = esc.estudio()
    adm = esc.usuario("Adm", roles=("administrador",))
    diccionario.clonar(cur, adm)
    diccionario.editar(cur, adm, {"tabla": "telefono", "codigo": 6, "cambios": {"etiqueta": "No atiende"}})
    diccionario.publicar(cur, adm, "prueba de C102")
    nuevo = esc.estudio()
    assert nuevo["version_diccionario"] != viejo["version_diccionario"]
    assert auditoria.contexto(cur, viejo["id"]).etiquetas_tel[6] == "No contesta"
    assert auditoria.contexto(cur, nuevo["id"]).etiquetas_tel[6] == "No atiende"
    for e, etiqueta in ((viejo, "No contesta"), (nuevo, "No atiende")):
        a = esc.usuario("Ana")
        esc.sesion(a, e)
        caso = esc.caso(e)
        estacion.siguiente_caso(cur, a)
        esc.intento(a, caso, 6)
        textos = [f["descripcion"] for f in _linea(cur, caso["id"])]
        assert f"Disposición de teléfono: 6 {etiqueta}" in textos


@pytest.mark.usefixtures("dsn_base")
def test_r102_1_asignacion_de_la_sala_contra_agenda_propia(cur, esc):
    """Las tres asignaciones reales: del pool, de la sala (reservar_caso del supervisor) y de la agenda propia. Se
    distinguen por las claves de los datos y el caso_reservado anterior, no por el número de paso (DI-228)."""
    from invoke.servicios import estacion
    from tests.test_c18a import _agendar, _estudio_al_mediodia, _pedir

    e = _estudio_al_mediodia(esc)
    ana, juan = esc.usuario("Ana"), esc.usuario("Juan", roles=("supervisor",))
    # Del pool.
    del_pool = esc.caso(e)
    esc.sesion(ana, e)
    assert estacion.siguiente_caso(cur, ana)["id"] == del_pool["id"]
    esc.intento(ana, del_pool, 6)
    # De la sala: el supervisor lo reserva para Ana y el asignador se lo entrega.
    de_sala = esc.caso(e)
    db.uno(cur, "SELECT invoke.reservar_caso(%s, %s, %s, %s)", (de_sala["id"], ana.participante_id, juan.uid, "urgente"))
    assert _pedir(esc, ana, e)["id"] == de_sala["id"]
    esc.intento(ana, de_sala, 6)
    # De su agenda (en otro estudio: la reserva de la sala sigue hasta el cierre del día y va primero).
    e2, ana2 = _estudio_al_mediodia(esc), esc.usuario("Ana")
    de_agenda = _agendar(esc, ana2, e2, -5, 25)
    assert _pedir(esc, ana2, e2)["id"] == de_agenda["id"]

    def asignaciones(caso):
        return [f for f in _linea(cur, caso["id"]) if f["evento"] == "caso_asignado"]

    (pool,) = asignaciones(del_pool)
    assert pool["descripcion"] == "Seleccionado del estudio y asignado a Ana"
    assert pool["autor"] == "" and pool["encuestador"] == "Ana"
    (sala,) = asignaciones(de_sala)
    assert (sala["descripcion"], sala["autor"]) == (f"Asignado por el supervisor {juan.nombre}", juan.nombre)
    reservado = next(f for f in _linea(cur, de_sala["id"]) if f["evento"] == "caso_reservado")
    assert reservado["descripcion"].startswith(f"Reservado por el supervisor {juan.nombre} para Ana hasta ")
    assert reservado["descripcion"].endswith(" — nota: urgente") and reservado["autor"] == juan.nombre
    agenda = asignaciones(de_agenda)
    assert agenda[-1]["descripcion"] == "Asignado a Ana por su agenda" and agenda[-1]["autor"] == ""
    # El orden y las columnas de llamada: la llamada lleva su número; lo que no es de una llamada, no.
    linea = _linea(cur, del_pool["id"], numero=del_pool["numero"])
    assert [f["evento"] for f in linea if f["grupo"] == "operativo"] == [
        "caso_asignado", "llamada_originada", "llamada_finalizada", "disposicion_telefono"]
    assert [(f["fecha"], f["hora"]) for f in linea] == sorted((f["fecha"], f["hora"]) for f in linea)
    originada = next(f for f in linea if f["evento"] == "llamada_originada")
    assert originada["numero"] == del_pool["numero"] and originada["del_numero"] and originada["llamada"]
    assert originada["descripcion"] == f"Llamada al {del_pool['numero']}"
    assert next(f for f in linea if f["evento"] == "caso_asignado")["numero"] == ""


@pytest.mark.usefixtures("dsn_base")
def test_r102_1_sin_respuestas_tambien_desde_la_base(cur, esc):
    from invoke.servicios import auditoria

    e, a = esc.estudio(), esc.usuario("Ana")
    esc.sesion(a, e)
    caso = esc.caso(e)
    db.evento(cur, "respuesta_descartada", caso_id=caso["id"], participante_id=a.participante_id,
              datos={"variable": "P3", "valor_anterior": "SECRETO", "regla": "cierre", "origen": "puesto"})
    filas = _linea(cur, caso["id"])
    assert any(f["descripcion"] == "Respuesta descartada: P3 (fuera del recorrido, regla cierre)" for f in filas)
    assert b"SECRETO" not in auditoria.csv_bytes(filas)


@pytest.mark.usefixtures("dsn_base")
def test_r102_3_evento_de_auditoria_lo_valida_la_base(cur, esc):
    """Regla 3: un INSERT directo como invoke_app (la aplicación tiene INSERT sobre evento) sin autor, con un
    investigador, con caso o sin estudio lo rechaza el disparador de la 0047."""
    e = esc.estudio()
    sup = esc.usuario("Sup", roles=("supervisor",))
    adm = esc.usuario("Adm", roles=("administrador",))
    inv = esc.usuario("Inv", roles=("investigador",))
    enc = esc.usuario("Enc")
    caso = esc.caso(e)
    consultada = {"telefono": "99123456", "casos": 1, "caso_ids": [caso["id"]], "origen": "busqueda"}
    descargada = {"alcance": "caso", "via": "directa", "filtro": {}, "filas": 3}

    def falla(error, tipo, **kw):
        with pytest.raises(error), cur.connection.transaction():
            db.evento(cur, tipo, **kw)

    for tipo, datos in (("auditoria_consultada", consultada), ("auditoria_descargada", descargada)):
        falla(psycopg.errors.InsufficientPrivilege, tipo, estudio_id=e["id"], datos=datos)
        for quien in (inv, enc):
            falla(psycopg.errors.InsufficientPrivilege, tipo, estudio_id=e["id"], autor=quien.uid, datos=datos)
        falla(psycopg.errors.CheckViolation, tipo, caso_id=caso["id"], autor=sup.uid, datos=datos)
        falla(psycopg.errors.CheckViolation, tipo, estudio_id=e["id"], caso_id=caso["id"], autor=sup.uid, datos=datos)
        falla(psycopg.errors.CheckViolation, tipo, autor=sup.uid, datos=datos)
        falla(psycopg.errors.InsufficientPrivilege, tipo, estudio_id=e["id"] + 10_000, autor=sup.uid, datos=datos)
        for quien in (sup, adm):
            db.evento(cur, tipo, estudio_id=e["id"], autor=quien.uid, datos=datos)
    falla(psycopg.errors.CheckViolation, "auditoria_consultada", estudio_id=e["id"], autor=sup.uid,
          datos={"telefono": "99123456"})
    for malo in ({"alcance": "todo", "filas": 1}, {"alcance": "estudio"}, {"filas": 2}):
        falla(psycopg.errors.CheckViolation, "auditoria_descargada", estudio_id=e["id"], autor=sup.uid, datos=malo)
    # Un supervisor desactivado ya no audita.
    cur.execute("UPDATE invoke.usuario SET activo = false WHERE uid = %s", (sup.uid,))
    falla(psycopg.errors.InsufficientPrivilege, "auditoria_consultada", estudio_id=e["id"], autor=sup.uid,
          datos=consultada)
    n = db.uno(cur, """SELECT count(*) AS n FROM invoke.evento WHERE estudio_id = %s
                       AND tipo IN ('auditoria_consultada', 'auditoria_descargada')""", (e["id"],))["n"]
    assert n == 4


@pytest.mark.usefixtures("dsn_base")
def test_r102_4_puede_auditar_supervisor_y_admin_no_investigador(cur, esc):
    from invoke.enrutador import ErrorHttp
    from invoke.servicios import auditoria

    e = esc.estudio()
    cerrado = esc.estudio()
    cur.execute("UPDATE invoke.estudio SET estado = 'cerrado', cerrado_en = now() WHERE id = %s", (cerrado["id"],))
    sup = esc.usuario("Sup", roles=("supervisor",))
    adm = esc.usuario("Adm", roles=("administrador",))
    inv = esc.usuario("Inv", roles=("investigador",))
    enc = esc.usuario("Enc")
    puede = lambda u, est: db.uno(cur, "SELECT invoke.puede_auditar(%s, %s) AS ok", (u, est))["ok"]  # noqa: E731
    for est in (e["id"], cerrado["id"]):
        assert puede(sup.uid, est) and puede(adm.uid, est)
        assert not puede(inv.uid, est) and not puede(enc.uid, est) and not puede(None, est)
    assert not puede(sup.uid, e["id"] + 10_000)
    assert auditoria._estudio(cur, sup, cerrado["id"])["codigo"] == cerrado["codigo"]
    with pytest.raises(ErrorHttp) as x:
        auditoria._estudio(cur, inv, e["id"])
    assert x.value.estado == 403 and x.value.mensaje == auditoria.SIN_ACCESO
    with pytest.raises(ErrorHttp) as x:
        auditoria._estudio(cur, sup, e["id"] + 10_000)
    assert x.value.estado == 404
    cur.execute("UPDATE invoke.usuario SET activo = false WHERE uid = %s", (sup.uid,))
    assert not puede(sup.uid, e["id"])


# ─────────────────────────── la 0047 ───────────────────────────

def _tipos_en(sql):
    return set(re.findall(r"'([a-z_]+)'", re.search(
        r"ADD CONSTRAINT evento_tipo_check CHECK \(tipo IN \((.*?)\)\) NOT VALID", sql, re.S).group(1)))


def _guarda():
    """El bloque DO de la guarda de índices, tal cual está en la 0047."""
    return re.findall(r"DO \$\$.*?\$\$;", M0047.read_text(), flags=re.S)[1]


def test_0047_forma():
    """Candados primero (evento esperando, descarga NOWAIT), la guarda, los índices con IF NOT EXISTS (en producción
    ya los armó la guía, CONCURRENTLY), las fuentes inlinables, los GRANT exactos y el CHECK al final NOT VALID con la
    lista de 0046 más los dos tipos de R102.3, sin VALIDATE."""
    from tests.test_c91_c99 import _sentencias

    sentencias, bloques = _sentencias(M0047)
    assert sentencias[:3] == ["SET LOCAL lock_timeout = '5s'", "DO_CANDADOS", "DO_CANDADOS"] and len(bloques) == 2
    locks = re.findall(r"LOCK TABLE ([^;]*?) IN ([A-Z ]+?) MODE( NOWAIT)?;", bloques[0])
    assert locks == [("invoke.evento", "ACCESS EXCLUSIVE", ""), ("invoke.descarga", "ACCESS EXCLUSIVE", " NOWAIT")]
    assert "EXCEPTION WHEN lock_not_available" in bloques[0]
    assert "indisvalid" in bloques[1] and "reltuples" in bloques[1] and "1e6" in bloques[1]
    assert sentencias[3].startswith("CREATE INDEX IF NOT EXISTS evento_auditoria_idx ON invoke.evento")
    assert sentencias[4].startswith("CREATE INDEX IF NOT EXISTS evento_auditoria_numero_idx ON invoke.evento")
    assert sentencias[-2] == "ALTER TABLE invoke.evento DROP CONSTRAINT evento_tipo_check"
    assert sentencias[-1].startswith("ALTER TABLE invoke.evento ADD CONSTRAINT evento_tipo_check")
    assert sentencias[-1].endswith("NOT VALID")
    texto = "\n".join(sentencias)
    assert not re.search(r"\bVALIDATE\b|\bCONCURRENTLY\b", texto)
    assert re.findall(r"GRANT [^\n]*", texto) == [
        "GRANT EXECUTE ON FUNCTION invoke.puede_auditar(text, bigint) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.auditoria_casos_por_numero(bigint, text) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.auditoria_eventos_caso(bigint) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.auditoria_estudio_eventos(bigint, jsonb) TO invoke_app",
        "GRANT EXECUTE ON FUNCTION invoke.pedir_auditoria(bigint, text, jsonb, bigint) TO invoke_app"]
    definer = re.findall(r"ALTER FUNCTION (invoke\.\w+)\([^)]*\) SECURITY DEFINER", texto)
    assert definer == ["invoke.puede_auditar", "invoke.tg_evento_auditoria", "invoke.pedir_auditoria",
                       "invoke.enlace_descarga"]
    assert _tipos_en(M0047.read_text()) == _tipos_en(M0046.read_text()) | {"auditoria_consultada",
                                                                          "auditoria_descargada"}
    tipo_descarga = re.search(r"ADD CONSTRAINT descarga_tipo_check\s+CHECK \(tipo IN \(([^)]*)\)\)", texto).group(1)
    assert "'auditoria'" in tipo_descarga and "(tipo = 'auditoria' AND formato = 'csv')" in texto


@pytest.mark.usefixtures("dsn_base")
def test_0047_el_check_queda_not_valid_y_validarlo_pasa(cur, esc):
    tipos, validada = _tipos_del_check(cur)
    assert {"auditoria_consultada", "auditoria_descargada"} <= tipos and validada is False
    e = esc.estudio()
    with pytest.raises(psycopg.errors.CheckViolation), cur.connection.transaction():
        db.evento(cur, "auditoria_inventada", estudio_id=e["id"], autor="sistema")
    cur.execute("RESET ROLE")
    try:
        with cur.connection.transaction():
            cur.execute("ALTER TABLE invoke.evento VALIDATE CONSTRAINT evento_tipo_check")
            assert _tipos_del_check(cur)[1] is True
            raise psycopg.Rollback()
    finally:
        cur.execute("SET ROLE invoke_app")


@pytest.mark.usefixtures("dsn_base")
def test_0047_indices_validos_y_con_la_definicion_esperada(cur):
    """Los dos índices quedan válidos y su definición es la que espera la guarda (la misma que arma la guía con
    CONCURRENTLY). Las tres fuentes no son SECURITY DEFINER, ni STRICT, ni tienen SET: así el planner las inlina."""
    # Los literales de la guarda, tal cual: que los lea Postgres (las comillas dobladas y los cortes de línea).
    literales = dict(re.findall(r"\('(evento_auditoria\w*)',\s*('CREATE INDEX.*?')\)", _guarda(), re.S))
    esperados = {k: db.uno(cur, f"SELECT {v} AS d")["d"] for k, v in literales.items()}
    assert set(esperados) == {"evento_auditoria_idx", "evento_auditoria_numero_idx"}
    cur.execute("SET LOCAL search_path = pg_catalog")
    try:
        for nombre, definicion in esperados.items():
            r = db.uno(cur, """SELECT i.indisvalid, pg_get_indexdef(i.indexrelid) AS d FROM pg_index i
                               WHERE i.indexrelid = to_regclass(%s)""", (f"invoke.{nombre}",))
            assert r and r["indisvalid"] and r["d"] == definicion, (nombre, r)
    finally:
        cur.execute("SET LOCAL search_path = DEFAULT")
    fuentes = db.todos(cur, """SELECT proname, prosecdef, proisstrict, proconfig, provolatile FROM pg_proc
                               WHERE pronamespace = 'invoke'::regnamespace AND proname IN
                                 ('auditoria_casos_por_numero', 'auditoria_eventos_caso', 'auditoria_estudio_eventos')""")
    assert len(fuentes) == 3
    assert all(not f["prosecdef"] and not f["proisstrict"] and f["proconfig"] is None and f["provolatile"] == "s"
               for f in fuentes), fuentes
    plan = "\n".join(r["QUERY PLAN"] for r in db.todos(cur, """EXPLAIN SELECT count(*)
        FROM invoke.auditoria_estudio_eventos(1, '{"desde": "2026-12-01", "hasta": "2026-12-28"}')"""))
    assert "Function Scan" not in plan, plan


@pytest.mark.usefixtures("dsn_base")
def test_0047_la_guarda_rechaza_un_indice_invalido(cur):
    """La guarda corre antes de los CREATE INDEX IF NOT EXISTS: un índice que un CONCURRENTLY dejó inválido, uno con
    otra definición o uno que falta en una base grande hacen fallar la migración sin cambiar nada."""
    guarda = _guarda()
    cur.execute("RESET ROLE")
    try:
        cur.execute(guarda)   # con los dos índices como deben, pasa

        def rechaza(preparar, patron):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState, match=patron), \
                    cur.connection.transaction():
                for sql in preparar:
                    cur.execute(sql)
                cur.execute(guarda)

        rechaza(["UPDATE pg_index SET indisvalid = false WHERE indexrelid = 'invoke.evento_auditoria_idx'::regclass"],
                "quedó inválido")
        rechaza(["DROP INDEX invoke.evento_auditoria_numero_idx",
                 "CREATE INDEX evento_auditoria_numero_idx ON invoke.evento (estudio_id)"], "no es el esperado")
        rechaza(["DROP INDEX invoke.evento_auditoria_idx",
                 "UPDATE pg_class SET reltuples = 2e6 WHERE oid = 'invoke.evento'::regclass"], "falta el índice")
        with cur.connection.transaction():
            cur.execute("DROP INDEX invoke.evento_auditoria_idx")
            cur.execute("UPDATE pg_class SET reltuples = 100 WHERE oid = 'invoke.evento'::regclass")
            cur.execute(guarda)      # base chica: lo arma la migración misma
            raise psycopg.Rollback()
        assert db.uno(cur, "SELECT to_regclass('invoke.evento_auditoria_idx') IS NOT NULL AS hay")["hay"]
        assert db.uno(cur, "SHOW search_path")["search_path"] != "pg_catalog"
    finally:
        cur.execute("SET ROLE invoke_app")


# ─────────────────────────── escucha_finalizada (DI-232) ───────────────────────────

@pytest.mark.usefixtures("dsn_base")
def test_escucha_finalizada_lleva_estudio(cur, esc):
    """Desde C102 y C103, escucha_finalizada lleva el estudio y la llamada de su escucha_iniciada: entra en la
    auditoría de estudio."""
    from invoke.servicios import estacion, supervision

    e, a = esc.estudio(), esc.usuario("Ana")
    sup = esc.usuario("Sup", roles=("supervisor",))
    esc.sesion(a, e)
    caso = esc.caso(e)
    estacion.siguiente_caso(cur, a)
    r = estacion.llamar(cur, a, {"caso_id": caso["id"], "telefono_id": caso["telefono_id"]})
    db.evento(cur, "audio_conectado", participante_id=sup.participante_id, datos={"canal": "canal-sup"})
    supervision.escuchar(cur, sup, a.participante_id)
    supervision.dejar_de_escuchar(cur, sup, a.participante_id)
    ini, fin = db.todos(cur, """SELECT tipo, estudio_id, llamada_id::text AS llamada_id, participante_id, autor
                                FROM invoke.evento WHERE tipo IN ('escucha_iniciada', 'escucha_finalizada')
                                  AND participante_id = %s ORDER BY id""", (a.participante_id,))
    assert (fin["estudio_id"], fin["llamada_id"]) == (ini["estudio_id"], ini["llamada_id"]) == (e["id"], str(r["llamada_id"]))
    assert fin["autor"] == sup.uid
    hoy = db.uno(cur, "SELECT (now() AT TIME ZONE %s)::date::text AS d", (e["zona_horaria"],))["d"]
    tipos = [x["tipo"] for x in db.todos(cur, "SELECT tipo FROM invoke.auditoria_estudio_eventos(%s, %s)",
                                         (e["id"], db.Jsonb({"desde": hoy, "hasta": hoy})))]
    assert "escucha_iniciada" in tipos and "escucha_finalizada" in tipos
