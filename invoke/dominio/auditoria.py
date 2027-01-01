"""C102 y C103 (R102.1 y R102.2): cada evento del log, en palabras. Lógica pura, sin SQL.

Es la única traducción: la usan la auditoría de caso y la de estudio, en pantalla, en la descarga directa y en el
trabajo `descargas` (DI-227). Recibe una fila de `invoke.servicios.auditoria.ENRIQUECER`: las columnas de
`invoke.evento` más lo que hace falta para escribirla sin otra consulta:

- `identificador`: el de la muestra, del caso;
- `numero`: el número de la `llamada_originada` de su llamada (el de la muestra; si falta, el normalizado);
- `encuestador` y `encuestador_uid`: el participante del evento o, si no tiene, el de su llamada (conectada; si no,
  originada), como `invoke.llamada`;
- `autor_nombre`: el nombre del usuario autor, o el autor tal cual (`sistema`, `pacer`, `ari`);
- `reserva_origen` y `reserva_autor`: del `caso_reservado` que precede a un `caso_asignado` con `reserva`;
- `del_numero`: si la llamada del evento es al número buscado (C102).

Un tipo sin plantilla, o con datos que no alcanzan (los `{}` de la semilla, un historial viejo), se muestra con su
nombre técnico y nunca rompe. Las respuestas del cuestionario no salen nunca: ni en la descripción ni en el detalle
(no objetivo del pedido, que gana sobre «datos tal cual»).
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from . import telefonia

# ─────────────────────────── R102.2: operativos y técnicos ───────────────────────────

# La tabla del pedido, más los dos de R102.3. Un tipo que no está en ninguna de las dos es técnico (grupo()).
OPERATIVOS: frozenset[str] = frozenset({
    "muestra_cargada", "caso_creado", "telefono_agregado", "caso_asignado", "caso_liberado", "caso_reservado",
    "reserva_liberada", "reagendada", "llamada_originada", "llamada_atendida", "amd_resultado", "llamada_conectada",
    "llamada_abandonada", "llamada_descartada", "llamada_finalizada", "disposicion_telefono", "reclasificacion_amd",
    "encuesta_iniciada", "pantalla", "aviso_confirmado", "disposicion_encuesta", "respuesta_descartada",
    "cuota_excedida", "discado_prohibido", "caso_nota", "caso_cerrado", "suplente_activado", "lista_negra_reporte",
    "lista_negra_validada", "lista_negra_descartada", "lista_negra_baja", "sesion_iniciada", "sesion_finalizada",
    "inactividad_iniciada", "inactividad_terminada", "escucha_iniciada", "escucha_finalizada", "estudio_modificado",
    "guia_activada", "guia_desactivada", "cuestionario_importado", "limpieza_fuera_de_recorrido", "descarga_pedida",
    "descarga_enlace", "detalle_llamadas_descargado", "auditoria_consultada", "auditoria_descargada",
    "recalculo_iniciado", "caso_recalculado", "recalculo_terminado", "liquidacion_configurada", "liquidacion_cerrada",
    "liquidacion_reabierta", "liquidacion_descargada", "tipo_pausa_configurado",
})
TECNICOS: frozenset[str] = frozenset({
    "llamada_timbrando", "grabacion", "grabacion_subida", "estado_participante", "audio_conectado",
    "audio_desconectado", "prueba_audio", "pacer_ajuste", "prueba_discado", "prueba_discado_resultado",
    "descarga_reintentada", "descarga_lista", "descarga_fallida", "usuario_desactivado", "usuario_reactivado",
    # C108, R108.5: el aviso de caída del tronco, de todo el sistema (sin estudio: no sale en la auditoría de un estudio).
    "alerta_red_iniciada", "alerta_red_terminada",
})

# C103, filtro «por grupo»: cada tipo en exactamente una categoría. La API entrega este catálogo (no se repite en JS).
CATEGORIAS: dict[str, tuple[str, ...]] = {
    "Asignaciones": ("caso_asignado", "caso_liberado", "caso_reservado", "reserva_liberada"),
    "Llamadas": ("llamada_originada", "llamada_atendida", "amd_resultado", "llamada_conectada", "llamada_abandonada",
                 "llamada_descartada", "llamada_finalizada"),
    "Disposiciones": ("disposicion_telefono", "disposicion_encuesta", "reclasificacion_amd"),
    "Entrevista": ("encuesta_iniciada", "pantalla", "aviso_confirmado", "respuesta_descartada", "cuota_excedida"),
    "Agenda y cierres": ("reagendada", "caso_cerrado", "suplente_activado", "discado_prohibido"),
    "Sesiones e inactividad": ("sesion_iniciada", "sesion_finalizada", "inactividad_iniciada", "inactividad_terminada"),
    "Supervisión": ("escucha_iniciada", "escucha_finalizada", "caso_nota"),
    "Muestra": ("muestra_cargada", "caso_creado", "telefono_agregado"),
    "Configuración": ("estudio_modificado", "guia_activada", "guia_desactivada", "cuestionario_importado",
                      "limpieza_fuera_de_recorrido", "tipo_pausa_configurado"),
    "Lista negra": ("lista_negra_reporte", "lista_negra_validada", "lista_negra_descartada", "lista_negra_baja"),
    "Descargas y auditorías": ("descarga_pedida", "descarga_enlace", "detalle_llamadas_descargado",
                               "auditoria_consultada", "auditoria_descargada"),
    "Recálculos": ("recalculo_iniciado", "caso_recalculado", "recalculo_terminado"),
    "Liquidación": ("liquidacion_configurada", "liquidacion_cerrada", "liquidacion_reabierta", "liquidacion_descargada"),
    "Técnicos": tuple(sorted(TECNICOS)),
}

# R102.1: las columnas, en este orden, son el encabezado del CSV.
COLUMNAS: tuple[str, ...] = ("fecha", "hora", "caso", "identificador", "numero", "evento", "descripcion",
                             "encuestador", "autor", "llamada", "detalle")


@dataclass(frozen=True)
class Contexto:
    """Lo que la traducción necesita del estudio: su zona y las etiquetas de su versión del diccionario (regla 12)."""
    zona: str = "America/Montevideo"
    etiquetas_tel: dict[int, str] = field(default_factory=dict)
    etiquetas_enc: dict[int, str] = field(default_factory=dict)
    # C100 (R100.7): los nombres de las cuotas del estudio, para la 6 que las nombra y su reapertura.
    cuotas: dict[int, str] = field(default_factory=dict)


def grupo(tipo: str) -> str:
    """'operativo' o 'tecnico'. Un tipo desconocido es técnico: se ve con «Incluir técnicos», nunca se pierde."""
    return "operativo" if tipo in OPERATIVOS else "tecnico"


# ─────────────────────────── ayudas ───────────────────────────

class _Falta(ValueError):
    """Los datos del evento no alcanzan para su plantilla: se muestra el nombre técnico."""


def _datos(ev: Mapping) -> Mapping:
    d = ev.get("datos")
    return d if isinstance(d, Mapping) else {}


def _req(v: Any) -> Any:
    if v is None or (isinstance(v, str) and not v.strip()):
        raise _Falta()
    return v


def _num(v: Any) -> str:
    """42 → «42», 42.0 → «42», 4.25 → «4.25»; un texto queda como vino."""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (int, float)):
        return f"{v:g}"
    return str(_req(v))


def _plural(n: Any, uno: str, varios: str) -> str:
    n = _req(n)
    if isinstance(n, (list, tuple)):
        n = len(n)
    return f"{_num(n)} {uno if n == 1 else varios}"


def _codigo(etiquetas: Mapping[int, str], codigo: Any) -> str:
    c = int(_req(codigo))
    etiqueta = etiquetas.get(c)
    return f"{c} {etiqueta}" if etiqueta else str(c)


def _instante(v: Any) -> dt.datetime:
    if isinstance(v, dt.datetime):
        t = v
    else:
        t = dt.datetime.fromisoformat(str(_req(v)).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _local(v: Any, ctx: Contexto) -> dt.datetime:
    return _instante(v).astimezone(ZoneInfo(ctx.zona))


def _cuando(v: Any, ctx: Contexto) -> str:
    """Una hora de los datos (reserva, agenda) en la zona del estudio, sin segundos."""
    return _local(v, ctx).strftime("%Y-%m-%d %H:%M")


def _enc(ev: Mapping) -> str:
    return str(_req(ev.get("encuestador")))


def _quien(ev: Mapping) -> str:
    """El nombre del autor del evento (un supervisor o la administración)."""
    return str(_req(ev.get("autor_nombre") or ev.get("autor")))


def _numero_llamado(ev: Mapping) -> str:
    d = _datos(ev)
    return str(_req(d.get("numero") or d.get("numero_normalizado") or ev.get("numero")))


def _con(texto: str, extra: Any, forma: str) -> str:
    """Suma `forma` (con {} en el lugar del valor) si el valor está."""
    if extra is None or (isinstance(extra, str) and not extra.strip()):
        return texto
    return texto + forma.format(extra)


# ─────────────────────────── las plantillas, una por tipo ───────────────────────────

def _muestra_cargada(ev, ctx):
    d = _datos(ev)
    base = f"Muestra «{d['nombre']}» cargada" if d.get("nombre") else "Muestra cargada"
    texto = f"{base}: {_plural(d.get('casos'), 'caso', 'casos')}"
    if d.get("telefonos") is not None:
        texto += f", {_plural(d.get('telefonos'), 'teléfono', 'teléfonos')}"
    return texto + (" (suplentes)" if d.get("de_suplentes") else "")


_ORIGEN_CASO = {"derivado": "derivado", "reemplazo_manual": "reemplazo manual", "lista_externa": "lista externa"}


def _caso_creado(ev, ctx):
    d = _datos(ev)
    origen = _ORIGEN_CASO.get(d.get("origen"), d.get("origen"))
    texto = "Caso creado fuera de marco" + (f" ({origen})" if origen else "")
    texto = _con(texto, d.get("caso_origen"), " desde el caso {}")
    return _con(texto, d.get("motivo"), ": {}")


def _telefono_agregado(ev, ctx):
    return f"Teléfono agregado: {_req(_datos(ev).get('numero'))}"


def _caso_asignado(ev, ctx):
    # DI-228: de las claves de los datos, nunca del número de paso (cambió en 0010, 0024 y 0029).
    d = _datos(ev)
    if "poblacion" in d:
        return f"Seleccionado del estudio y asignado a {_enc(ev)}"
    if d.get("reserva"):
        if ev.get("reserva_origen") == "supervisor" and ev.get("reserva_autor"):
            return f"Asignado por el supervisor {ev['reserva_autor']}"
        return f"Asignado a {_enc(ev)} por su agenda"
    if d.get("paso") == "fuera_de_marco":
        return f"Caso fuera de marco asignado a {_enc(ev)}"
    return f"Asignado a {_enc(ev)}"


_LIBERADO_SESION = {
    "cierre": "Liberado al cerrar la sesión",
    "nueva_sesion": "Liberado al abrir otra sesión",
    "cierre_supervisor": "Liberado: el supervisor cerró la sesión",
    "sin_latido": "Liberado: el puesto dejó de responder",
    "inactividad": "Liberado por inactividad",
    "usuario_desactivado": "Liberado: usuario desactivado",
    "estudio_pausado": "Liberado: estudio pausado",
    "estudio_cerrado": "Liberado: estudio cerrado",
    "encuestador_fuera_del_estudio": "Liberado: encuestador quitado del estudio",
    "recalculo": "Liberado: con la configuración nueva ya no corresponde llamarlo",
}


def _caso_liberado(ev, ctx):
    d = _datos(ev)
    motivo = d.get("motivo")
    if motivo == "clasificado" or not motivo:
        return "Liberado"
    if d.get("automatica") and d.get("detalle"):
        return str(d["detalle"])          # ya viene en castellano (0033)
    if motivo == "telefono_no_discable":
        return _con("Devuelto a la cola: teléfono no discable", d.get("detalle"), " ({})")
    if d.get("salteo"):
        razon = d.get("detalle") or (motivo if motivo != "saltado" else None)
        return _con("Devuelto a la cola", razon, ": {}")
    return _LIBERADO_SESION.get(motivo) or f"Liberado: {motivo}"


def _caso_reservado(ev, ctx):
    d = _datos(ev)
    hasta = _cuando(d["hasta"], ctx) if d.get("hasta") else None
    if d.get("origen") == "supervisor":
        texto = _con(f"Reservado por el supervisor {_quien(ev)} para {_enc(ev)}", hasta, " hasta {}")
        return _con(texto, d.get("nota"), " — nota: {}")
    if d.get("origen") == "agenda_propia":
        return _con(f"Reservado para {_enc(ev)} por su agenda", hasta, ", hasta {}")
    return _con(f"Reservado para {_enc(ev)}", hasta, " hasta {}")


_RESERVA_LIBERADA = {
    "vencida": "venció", "encuestador_desactivado": "encuestador desactivado",
    "encuestador_fuera_del_estudio": "encuestador quitado del estudio", "supervisor": "la liberó el supervisor",
    "caso_cerrado": "caso cerrado", "agenda_general": "pasó a agenda general", "guia_desactivada": "muestra desactivada",
    "telefono_no_discable": "teléfono no discable",
}


def _reserva_liberada(ev, ctx):
    motivo = _datos(ev).get("motivo")
    return _con("Reserva liberada", _RESERVA_LIBERADA.get(motivo, motivo), ": {}")


# C105, P1: a qué teléfono del caso fue la llamada (`rol_telefono`, lo marca la base desde la 0050).
_ROL_TELEFONO = {"principal": "principal", "secundario": "secundario"}


def _llamada_originada(ev, ctx):
    d = _datos(ev)
    if d.get("tipo") == "administrativa":
        return f"Llamada administrativa al {_numero_llamado(ev)}"
    rol = _ROL_TELEFONO.get(d.get("rol_telefono"))
    if ev.get("participante_id") is None:
        # DI-228: la del pacer (predictivo o power) no tiene encuestador todavía.
        return _con(_con("Seleccionado del estudio por el discador", d.get("modo"), " {}"), rol, " ({})")
    # C105, R105.4: la llamada que retoma una entrevista cortada (`retoma`, «Llamar a otro número»).
    extras = [x for x in (rol, "disparo automático" if d.get("disparo") else None,
                          "retoma la entrevista" if d.get("retoma") else None) if x]
    return f"Llamada al {_numero_llamado(ev)}" + (f" ({', '.join(extras)})" if extras else "")


def _encuesta_iniciada(ev, ctx):
    # C105, R105.4: la entrevista que sigue en otra llamada después de un corte.
    return "Entrevista retomada en otra llamada" if _datos(ev).get("retoma") else "Encuesta iniciada"


_AMD = {"HUMAN": "persona", "MACHINE": "contestador", "NOTSURE": "sin certeza", "HANGUP": "cortó durante la detección"}


def _amd_resultado(ev, ctx):
    r = str(_req(_datos(ev).get("resultado")))
    return f"Detección de contestador: {_AMD.get(r.upper(), r)}"


def _llamada_descartada(ev, ctx):
    return _con("Descartada por el discador", _datos(ev).get("motivo"), ": {}")


def _causa(d: Mapping) -> str | None:
    """C108, R108.6: «causa 41, Falla temporaria», con el texto guardado en el hecho si lo trae (desde C108 ari lo
    guarda en la disposición automática) y, si no, el de la tabla única (`telefonia.TEXTOS_CAUSA`)."""
    causa = d.get("causa")
    if causa is None or (isinstance(causa, str) and not causa.strip()):
        return None
    return telefonia.describir_causa(causa, d.get("causa_texto"))


def _llamada_finalizada(ev, ctx):
    return _con("Llamada finalizada", _causa(_datos(ev)), " ({})")


def _disposicion_telefono(ev, ctx):
    # Quién la puso se ve en la columna autor (sistema). La automática con causa la suma (C108, R108.6): «Disposición
    # de teléfono: 33 Falla de red telefónica (causa 41, Falla temporaria)». La del encuestador no lleva agregado.
    d = _datos(ev)
    texto = f"Disposición de teléfono: {_codigo(ctx.etiquetas_tel, d.get('codigo'))}"
    return _con(texto, _causa(d), " ({})") if d.get("automatica") else texto


def _reclasificacion_amd(ev, ctx):
    d = _datos(ev)
    return (f"Reclasificada: {_codigo(ctx.etiquetas_tel, d.get('de'))} → "
            f"{_codigo(ctx.etiquetas_tel, d.get('a'))}")


def _pantalla(ev, ctx):
    d = _datos(ev)
    return _con(f"Pantalla {_req(d.get('pantalla'))}",
                _num(d["segundos"]) if d.get("segundos") is not None else None, ", {} s")


def _aviso_confirmado(ev, ctx):
    d = _datos(ev)
    # `error` es el texto fijo de la validación del cuestionario, no una respuesta.
    texto = _con("Aviso confirmado", d.get("pantalla"), " en la pantalla {}")
    return _con(texto, d.get("error"), ": «{}»")


_ORIGEN_DISP_ENC = {"promocion": None, "supervisor": " (estado extendido)", "no_discable": " (teléfono no discable)"}


def _cuotas(ids: Any, ctx: Contexto) -> str | None:
    """C100 (R100.7): «Mujeres 18–29, Norte» con los nombres de hoy; una cuota borrada, por su número."""
    if not isinstance(ids, list) or not ids:
        return None
    return ", ".join(ctx.cuotas.get(int(i), f"cuota {i}") if str(i).isdigit() else str(i) for i in ids)


def _disposicion_encuesta(ev, ctx):
    d = _datos(ev)
    codigo = _codigo(ctx.etiquetas_enc, d.get("codigo"))
    origen = d.get("origen")
    if origen == "reclasificacion":
        texto = f"Corrección de disposición de encuesta: {_codigo(ctx.etiquetas_enc, d.get('desde'))} → {codigo}"
    else:
        texto = f"Disposición de encuesta: {codigo}"
        if origen == "promocion":
            texto += f" (promovida desde {_codigo(ctx.etiquetas_enc, d.get('desde', 7))})"
        else:
            texto += _ORIGEN_DISP_ENC.get(origen) or ""
        if d.get("agenda_desde") and d.get("agenda_hasta"):
            texto += f", agendada del {_cuando(d['agenda_desde'], ctx)} al {_cuando(d['agenda_hasta'], ctx)}"
            texto = _con(texto, d.get("clase"), " ({})")
        texto = _con(texto, _cuotas(d.get("cuotas"), ctx), " (cuotas llenas: {})")
    return _con(texto, d.get("motivo"), ". Motivo: {}")


def _respuesta_descartada(ev, ctx):
    d = _datos(ev)
    variable = _req(d.get("variable"))
    if "valor_recalculado" in d:
        return f"Fórmula recalculada: {variable}"
    if d.get("regla") == "reapertura":
        return f"Respuesta descartada: {variable} (el caso volvió por cuota y la entrevista empieza de cero)"
    return _con(f"Respuesta descartada: {variable} (fuera del recorrido", d.get("regla"), ", regla {}") + ")"


def _discado_prohibido(ev, ctx):
    return (f"Discado bloqueado: {_numero_llamado(ev)} está en la lista de números que nunca se discan")


def _caso_nota(ev, ctx):
    return f"Nota: {_req(_datos(ev).get('texto'))}"


_CIERRE = {"tope_intentos": "Cerrado: tope de intentos",
           "tope_disposicion": "Cerrado: tope de intentos de la disposición",
           "tope_franjas": "Cerrado: no quedan franjas con intentos"}


def _caso_cerrado(ev, ctx):
    motivo = _datos(ev).get("motivo")
    return _CIERRE.get(motivo) or _con("Cerrado", motivo, ": {}")


# C100 (R100.4): el recálculo de casos. La línea de la ficha del caso es la de `caso_recalculado`.
_TOPE_RECALCULO = {"tope_intentos": "tope de intentos", "tope_disposicion": "tope de intentos de la disposición",
                   "tope_franjas": "no quedan franjas con intentos"}
_REABIERTO = {"tope": "ya no supera los topes", "fuera_de_cuota": "su cuota ya no está llena"}


def _accion_recalculo(d: Mapping, ctx: Contexto) -> str:
    accion, motivo = d.get("accion"), d.get("motivo")
    if accion == "reprogramado" and motivo == "franjas":
        return "intentos por franja recontados con las franjas nuevas (el próximo intento no cambia)"
    if accion == "reprogramado":
        return f"reprogramado para el {_cuando(d['disponible_desde'], ctx)}"
    if accion == "cerrado":
        return f"cerrado ({_TOPE_RECALCULO[motivo]})"
    if accion == "reabierto":
        texto = f"reabierto ({_REABIERTO[motivo]}"
        texto = _con(texto, _cuotas(d.get("cuotas"), ctx), ": {}") + ")"
        if d.get("estado") == "agendado":
            texto += f"; vuelve agendado para el {_cuando(d['agenda_desde'], ctx)}"
        return texto
    if accion == "sacado_de_pantalla":
        if motivo in _TOPE_RECALCULO:
            return f"sacado de la pantalla del encuestador y cerrado ({_TOPE_RECALCULO[motivo]})"
        return f"sacado de la pantalla del encuestador; próximo intento el {_cuando(d['disponible_desde'], ctx)}"
    raise _Falta()


def _caso_recalculado(ev, ctx):
    return f"Recalculado por cambio de configuración de {_quien(ev)}: {_accion_recalculo(_datos(ev), ctx)}"


_MOTIVO_RECALCULO = {"configuracion": "por cambio de configuración", "logradas": "porque bajaron las logradas de una cuota",
                     "reapertura": "por la reapertura del estudio", "pedido": "a pedido"}
_CAMBIO_RECALCULO = {"zona": "zona horaria", "tope_caso": "tope por caso", "tope_franja": "tope por franja",
                     "control_franjas": "control de franjas", "franjas": "franjas", "reglas": "reglas de reintento",
                     "cuotas": "cuotas"}


def _recalculo_iniciado(ev, ctx):
    d = _datos(ev)
    texto = f"Recálculo de casos iniciado {_MOTIVO_RECALCULO.get(d.get('motivo'), '')}".rstrip()
    cambios = d.get("cambios")
    if isinstance(cambios, Mapping) and cambios:
        texto += ": " + ", ".join(_CAMBIO_RECALCULO.get(k, k) for k in sorted(cambios))
    return _con(texto, d.get("total"), " ({} casos)")


def _recalculo_terminado(ev, ctx):
    d = _datos(ev)
    if d.get("resultado") == "abandonado":
        return _con("Recálculo de casos abandonado", d.get("reemplazado_por"), ": lo reemplazó el recálculo {}")
    t = d.get("totales")
    if not isinstance(t, Mapping):
        raise _Falta()
    cerrados = sum(int(v) for v in (t.get("cerrado") or {}).values())
    reabiertos = sum(int(v) for v in (t.get("reabierto") or {}).values())
    partes = [_plural(t.get("reprogramado", 0), "reprogramado", "reprogramados"),
              _plural(cerrados, "cerrado", "cerrados"), _plural(reabiertos, "reabierto", "reabiertos")]
    if t.get("sacado_de_pantalla"):
        partes.append(_plural(t["sacado_de_pantalla"], "sacado de la pantalla", "sacados de la pantalla"))
    if t.get("no_reabre_suplente"):
        partes.append(_plural(t["no_reabre_suplente"], "no se reabre por su suplente", "no se reabren por su suplente"))
    texto = "Recálculo de casos terminado: " + ", ".join(partes)
    seg = d.get("segundos")
    return texto + (f" en {str(seg).replace('.', ',')} s" if seg is not None else "")


def _suplente_activado(ev, ctx):
    d = _datos(ev)
    texto = f"Suplente activado: entra el caso {_req(d.get('entrante'))}"
    texto = _con(texto, d.get("caso_caido"), " en lugar del caso {}")
    return _con(texto, d.get("ranura"), " (ranura {})")


def _lista_negra_reporte(ev, ctx):
    d = _datos(ev)
    return _con(f"Número reportado para no volver a llamar: {_numero_llamado(ev)}", d.get("motivo"), " ({})")


def _lista_negra_validada(ev, ctx):
    return f"Reporte validado: {_numero_llamado(ev)} entra a la lista de no volver a llamar"


def _lista_negra_descartada(ev, ctx):
    return f"Reporte descartado: {_numero_llamado(ev)}"


def _lista_negra_baja(ev, ctx):
    return f"Número sacado de la lista de no volver a llamar: {_numero_llamado(ev)}"


def _sesion_iniciada(ev, ctx):
    return "Sesión de escucha iniciada" if _datos(ev).get("escucha") else "Sesión iniciada"


_SESION_FINALIZADA = {
    "cierre": "la cerró el encuestador", "nueva_sesion": "abrió otra sesión", "supervisor": "la cerró el supervisor",
    "sin_latido": "el puesto dejó de responder", "inactividad": "por inactividad", "desactivado": "usuario desactivado",
    "estudio_pausado": "estudio pausado", "estudio_cerrado": "estudio cerrado",
    "quitado_del_estudio": "encuestador quitado del estudio",
}


def _sesion_finalizada(ev, ctx):
    motivo = _datos(ev).get("motivo")
    return _con("Sesión cerrada", _SESION_FINALIZADA.get(motivo, motivo), ": {}")


def _inactividad_iniciada(ev, ctx):
    return _con("Inactivo con el caso abierto", _datos(ev).get("tolerancia_min"), " (tolerancia {} min)")


def _escucha_iniciada(ev, ctx):
    accion = "susurrar" if _datos(ev).get("susurro") else "escuchar"
    return f"El supervisor {_quien(ev)} empezó a {accion}"


def _escucha_finalizada(ev, ctx):
    return f"El supervisor {_quien(ev)} dejó de escuchar"


def _estudio_modificado(ev, ctx):
    d = _datos(ev)
    accion = d.get("accion")
    if accion == "creado":
        return "Estudio creado"
    if accion == "correcciones_revisadas":
        return "Correcciones revisadas"
    # C100, DI-244: las cuotas dejan rastro.
    if accion in ("cuota_creada", "cuota_modificada", "cuota_borrada"):
        q = d.get("despues") or d.get("antes")
        nombre = f" «{q['nombre']}»" if isinstance(q, Mapping) and q.get("nombre") else ""
        return {"cuota_creada": "Cuota creada", "cuota_modificada": "Cuota modificada",
                "cuota_borrada": "Cuota borrada"}[accion] + nombre
    # C106: el cambio de cuestionario (R106.2) y la publicación de una versión en cada estudio que lo usa (R106.3).
    if accion == "cuestionario":
        return _cuestionario_cambiado(d)
    if accion == "cuestionario_publicado":
        nombre = f" «{d['nombre']}»" if d.get("nombre") else ""
        return _con(f"Cuestionario{nombre} publicado", d.get("version"), ": versión {}")
    cambios = d.get("cambios")
    if accion == "parametros" and isinstance(cambios, Mapping) and cambios:
        return f"Parámetros cambiados: {', '.join(sorted(map(str, cambios)))}"
    return "Estudio modificado"


def _cuestionario_cambiado(d) -> str:
    def nombre(x):
        if not isinstance(x, Mapping):
            return "sin cuestionario"
        v = f" v{x['version']}" if x.get("version") else ""
        return f"«{x.get('nombre')}»{v}"
    if d.get("origen") == "primera_version":
        # El primer guardado de un estudio sin cuestionario le crea uno con su código (tg_cuestionario_base_compat).
        return f"Cuestionario {nombre(d.get('despues'))} creado para el estudio"
    texto = f"Cuestionario cambiado: {nombre(d.get('antes'))} → {nombre(d.get('despues'))}"
    n = d.get("entrevistas_con_anterior")
    if isinstance(n, int) and n:
        texto += f" ({n} entrevista{'s' if n != 1 else ''} con el anterior)"
    return texto


def _guia(estado):
    def plantilla(ev, ctx):
        nombre = _datos(ev).get("nombre")
        return (f"Muestra «{nombre}» {estado}" if nombre else f"Muestra {estado}")
    return plantilla


def _cuestionario_importado(ev, ctx):
    d = _datos(ev)
    texto = f"Cuestionario importado de «{d['archivo']}»" if d.get("archivo") else "Cuestionario importado"
    return _con(texto, d.get("version"), ": versión {}")


def _limpieza(ev, ctx):
    d = _datos(ev)
    return (f"Limpieza de respuestas fuera del recorrido: {_plural(d.get('casos'), 'caso', 'casos')}, "
            f"{_plural(d.get('variables'), 'variable', 'variables')}")


_QUE_DESCARGA = {"grabaciones": "grabaciones", "detalle_llamadas": "detalle de llamadas",
                 "fuera_de_recorrido": "respuestas fuera del recorrido", "auditoria": "auditoría de estudio"}


def _descarga_pedida(ev, ctx):
    d = _datos(ev)
    tipo = d.get("tipo") or "grabaciones"          # 0025 no escribía el tipo: son grabaciones
    return _con(f"Descarga pedida: {_QUE_DESCARGA.get(tipo, tipo)}", d.get("descarga_id"), " (pedido {})")


def _descarga_enlace(ev, ctx):
    d = _datos(ev)
    return f"Enlace de descarga usado (pedido {_req(d.get('descarga_id'))}, parte {_req(d.get('parte'))})"


def _detalle_llamadas_descargado(ev, ctx):
    d = _datos(ev)
    texto = f"Detalle de llamadas descargado: {_plural(d.get('llamadas'), 'llamada', 'llamadas')}"
    return _con(texto, d.get("formato"), " ({})")


def _auditoria_consultada(ev, ctx):
    d = _datos(ev)
    if d.get("origen") == "caso" or not d.get("telefono"):
        return f"Auditoría de caso consultada: {_plural(d.get('casos'), 'caso', 'casos')}"
    return f"Auditoría de caso consultada: {d['telefono']}, {_plural(d.get('casos'), 'caso', 'casos')}"


def _auditoria_descargada(ev, ctx):
    d = _datos(ev)
    alcance = {"caso": "caso", "estudio": "estudio"}[d.get("alcance")]
    texto = f"Auditoría de {alcance} descargada: {_plural(d.get('filas'), 'fila', 'filas')}"
    return texto + (" (por la cola)" if d.get("via") == "cola" else "")


# C104 (R104.1, DI-249): el hecho no lleva montos (invoke_lectura lee el log); los valores están en la pantalla de
# administración, con su historial.
_LIQUIDACION = {"estudio": "valor del caso", "sistema": "parámetros del sistema"}


def _liquidacion_configurada(ev, ctx):
    d = _datos(ev)
    ambito = d.get("ambito")
    if ambito == "encuestador":
        que = f"condición de {ev.get('encuestador') or _req(d.get('uid'))}"
    else:
        que = _LIQUIDACION[ambito]
    desde = dt.date.fromisoformat(str(_req(d.get("desde")))).strftime("%d/%m/%Y")
    texto = f"Liquidación: {que}, nueva vigencia desde el {desde}"
    return texto + (" (corrige la cargada para ese día)" if d.get("corrige") else "")


def _mes_liquidacion(d) -> str:
    m = dt.date.fromisoformat(str(_req(d.get("mes")))[:10])
    return f"{_MESES[m.month - 1]} de {m.year}"


_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
          "diciembre")


def _pesos(n) -> str:
    """«$4.240,00», «−$230,00» (el menos tipográfico, como en la pantalla)."""
    from decimal import Decimal

    x = Decimal(str(_req(n))).quantize(Decimal("0.01"))
    texto = "$" + f"{abs(x):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return ("\u2212" if x < 0 else "") + texto


# C104 (R104.4, DI-251 y DI-253): el cierre y la reapertura llevan solo agregados (el total del mes y los encuestadores).
def _liquidacion_cerrada(ev, ctx):
    d = _datos(ev)
    return (f"Liquidación de {_mes_liquidacion(d)} cerrada: {_pesos(d.get('total'))}, "
            f"{_plural(d.get('encuestadores'), 'encuestador', 'encuestadores')}")


def _liquidacion_reabierta(ev, ctx):
    d = _datos(ev)
    return (f"Liquidación de {_mes_liquidacion(d)} reabierta (el cierre era de {_pesos(d.get('total_cerrado'))}): "
            f"{_req(d.get('motivo'))}")


# C104 (R104.5, DI-254): quién bajó qué mes, en qué estado y en qué formato (sin montos).
_FORMATOS_LIQUIDACION = {"xlsx": "Excel", "csv": "CSV"}


def _liquidacion_descargada(ev, ctx):
    d = _datos(ev)
    estado = {"abierta": "abierta", "cerrada": "cerrada"}[d.get("estado")]
    if estado == "cerrada" and d.get("vigente") is False:
        estado = "un cierre anterior, ya reabierto"
    return (f"Liquidación de {_mes_liquidacion(d)} descargada en {_FORMATOS_LIQUIDACION[d.get('formato')]} "
            f"({estado})")


# C107 (R107.1): cada cambio de un tipo de pausa, con la foto de la versión que dejó.
_ACCIONES_PAUSA = {"creado": "creado", "editado": "editado", "desactivado": "desactivado", "reactivado": "reactivado"}


def _tipo_pausa_configurado(ev, ctx):
    d = _datos(ev)
    texto = f"Tipo de pausa «{_req(d.get('nombre'))}» {_ACCIONES_PAUSA[d.get('accion')]}"
    if d.get("accion") == "desactivado":
        return texto + ": ya no se ofrece en el puesto"
    cuenta = "cuenta como horas trabajadas" if d.get("cuenta_trabajadas") else "no cuenta como horas trabajadas"
    maximo = f"máximo {_num(d['minutos_maximos'])} min" if d.get("minutos_maximos") else "sin máximo"
    return f"{texto}: {cuenta}, {maximo}, orden {_num(d.get('orden'))}"


def _estado_participante(ev, ctx):
    d = _datos(ev)
    return _con(f"Estado: {_req(d.get('estado'))}", d.get("motivo"), " ({})")


def _pacer_ajuste(ev, ctx):
    d = _datos(ev)
    # El primer ajuste automático de un estudio con n_vigente nulo (el valor por defecto) no tiene N anterior.
    nuevo = _num(d.get("n_nuevo"))
    anterior = d.get("n_anterior")
    texto = f"Discador: N de {_num(anterior)} a {nuevo}" if anterior is not None else f"Discador: N a {nuevo}"
    return _con(texto, d.get("motivo"), " ({})")


def _prueba_discado(ev, ctx):
    return f"Prueba de discado a {_numero_llamado(ev)}"


def _prueba_discado_resultado(ev, ctx):
    d = _datos(ev)
    texto = "Prueba de discado: " + ("atendió" if d.get("atendio") else "no atendió")
    # C108: con el texto de la tabla única, no el de Asterisk (en inglés) que el diálogo Probar muestra.
    return _con(texto, _causa({"causa": d.get("causa")}), " ({})")


def _porcentaje(v: Any) -> str:
    """30.0 → «30 %», 13.3 → «13,3 %» (coma decimal, como la pantalla)."""
    n = float(_req(v))
    return (f"{n:g}" if n.is_integer() else f"{n:.1f}".replace(".", ",")) + " %"


# C108, R108.5: con la foto de la medición y de los parámetros que guardó el hecho (cambiar después el umbral no cambia
# el texto).
def _alerta_red_iniciada(ev, ctx):
    d = _datos(ev)
    return (f"Aviso de caída del tronco: {_porcentaje(d.get('porcentaje'))} de "
            f"{_plural(d.get('llamadas'), 'llamada', 'llamadas')} de los últimos {_num(d.get('ventana_min'))} minutos "
            f"fallaron por la red (umbral {_porcentaje(d.get('umbral_pct'))})")


def _alerta_red_terminada(ev, ctx):
    d = _datos(ev)
    return (f"Terminó el aviso de caída del tronco: {_porcentaje(d.get('porcentaje'))} de "
            f"{_plural(d.get('llamadas'), 'llamada', 'llamadas')}")


def _descarga_estado(estado):
    def plantilla(ev, ctx):
        d = _datos(ev)
        return _con(f"Descarga {estado} (pedido {_req(d.get('descarga_id'))})", d.get("error"), ": {}")
    return plantilla


def _usuario(estado):
    def plantilla(ev, ctx):
        nombre = _datos(ev).get("nombre")
        return f"Usuario {nombre} {estado}" if nombre else f"Usuario {estado}"
    return plantilla


def _fijo(texto: str) -> Callable[[Mapping, Contexto], str]:
    return lambda ev, ctx: texto


PLANTILLAS: dict[str, Callable[[Mapping, Contexto], str]] = {
    # operativos
    "muestra_cargada": _muestra_cargada,
    "caso_creado": _caso_creado,
    "telefono_agregado": _telefono_agregado,
    "caso_asignado": _caso_asignado,
    "caso_liberado": _caso_liberado,
    "caso_reservado": _caso_reservado,
    "reserva_liberada": _reserva_liberada,
    "reagendada": _fijo("Reagendado"),             # DI-228: ningún código lo escribe hoy
    "llamada_originada": _llamada_originada,
    "llamada_atendida": _fijo("Atendida"),
    "amd_resultado": _amd_resultado,
    "llamada_conectada": lambda ev, ctx: f"Conectado con {_enc(ev)}",
    "llamada_abandonada": _fijo("Abandonada: no había encuestador disponible"),
    "llamada_descartada": _llamada_descartada,
    "llamada_finalizada": _llamada_finalizada,
    "disposicion_telefono": _disposicion_telefono,
    "reclasificacion_amd": _reclasificacion_amd,
    "encuesta_iniciada": _encuesta_iniciada,
    "pantalla": _pantalla,
    "aviso_confirmado": _aviso_confirmado,
    "disposicion_encuesta": _disposicion_encuesta,
    "respuesta_descartada": _respuesta_descartada,
    "cuota_excedida": _fijo("Cuota excedida"),     # DI-228: ningún código lo escribe hoy
    "discado_prohibido": _discado_prohibido,
    "caso_nota": _caso_nota,
    "caso_cerrado": _caso_cerrado,
    "suplente_activado": _suplente_activado,
    "lista_negra_reporte": _lista_negra_reporte,
    "lista_negra_validada": _lista_negra_validada,
    "lista_negra_descartada": _lista_negra_descartada,
    "lista_negra_baja": _lista_negra_baja,
    "sesion_iniciada": _sesion_iniciada,
    "sesion_finalizada": _sesion_finalizada,
    "inactividad_iniciada": _inactividad_iniciada,
    "inactividad_terminada": _fijo("Fin de la inactividad"),
    "escucha_iniciada": _escucha_iniciada,
    "escucha_finalizada": _escucha_finalizada,
    "estudio_modificado": _estudio_modificado,
    "guia_activada": _guia("activada"),
    "guia_desactivada": _guia("desactivada"),
    "cuestionario_importado": _cuestionario_importado,
    "limpieza_fuera_de_recorrido": _limpieza,
    "descarga_pedida": _descarga_pedida,
    "descarga_enlace": _descarga_enlace,
    "detalle_llamadas_descargado": _detalle_llamadas_descargado,
    "auditoria_consultada": _auditoria_consultada,
    "auditoria_descargada": _auditoria_descargada,
    "recalculo_iniciado": _recalculo_iniciado,
    "caso_recalculado": _caso_recalculado,
    "recalculo_terminado": _recalculo_terminado,
    "liquidacion_configurada": _liquidacion_configurada,
    "liquidacion_cerrada": _liquidacion_cerrada,
    "liquidacion_reabierta": _liquidacion_reabierta,
    "liquidacion_descargada": _liquidacion_descargada,
    "tipo_pausa_configurado": _tipo_pausa_configurado,
    # técnicos
    "llamada_timbrando": _fijo("Timbrando"),
    "grabacion": _fijo("Grabación terminada"),
    "grabacion_subida": _fijo("Grabación subida"),
    "estado_participante": _estado_participante,
    "audio_conectado": _fijo("Audio del puesto conectado"),
    "audio_desconectado": _fijo("Audio del puesto desconectado"),
    "prueba_audio": _fijo("Prueba de audio"),
    "pacer_ajuste": _pacer_ajuste,
    "prueba_discado": _prueba_discado,
    "prueba_discado_resultado": _prueba_discado_resultado,
    "descarga_reintentada": _descarga_estado("reintentada"),
    "descarga_lista": _descarga_estado("lista"),
    "descarga_fallida": _descarga_estado("fallida"),
    "usuario_desactivado": _usuario("desactivado"),
    "usuario_reactivado": _usuario("reactivado"),
    "alerta_red_iniciada": _alerta_red_iniciada,
    "alerta_red_terminada": _alerta_red_terminada,
}


# ─────────────────────────── R102.1: la fila ───────────────────────────

def describir(ev: Mapping, ctx: Contexto) -> str:
    """El evento en palabras. Sin plantilla, o con datos que no alcanzan, su nombre técnico (R102.2)."""
    tipo = str(ev.get("tipo") or "")
    plantilla = PLANTILLAS.get(tipo)
    if plantilla is None:
        return tipo
    try:
        texto = plantilla(ev, ctx)
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError):
        return tipo
    return texto or tipo


def autor(ev: Mapping) -> str:
    """Quién lo hizo, si no fue el encuestador: un supervisor, la administración, `sistema` o `pacer` (DI-228)."""
    tipo, quien = ev.get("tipo"), ev.get("autor")
    if tipo == "caso_asignado" and _datos(ev).get("reserva") and ev.get("reserva_origen") == "supervisor" \
            and ev.get("reserva_autor"):
        return str(ev["reserva_autor"])            # la sala: el supervisor que lo reservó
    if tipo == "disposicion_telefono" and _datos(ev).get("automatica"):
        return "sistema"                           # la de ARI y la del puesto por el detector (P-C29), con participante
    if quien:
        if quien == ev.get("encuestador_uid"):
            return ""
        return str(ev.get("autor_nombre") or quien)
    if ev.get("participante_id") is None:
        if tipo in ("llamada_originada", "llamada_descartada"):
            return "pacer"
        return "sistema"
    return ""


# Lo que en los datos son valores de respuestas del cuestionario (no objetivo del pedido, DI-227).
_SIN_RESPUESTAS = {"respuesta_descartada": ("valor_anterior", "valor_recalculado")}


def _sin_respuestas(tipo: str, datos: Mapping) -> dict:
    d = {k: v for k, v in datos.items() if k not in _SIN_RESPUESTAS.get(tipo, ())}
    if tipo == "aviso_confirmado" and "respuestas" in d:
        r = d.pop("respuestas")
        d["variables"] = sorted(map(str, r)) if isinstance(r, Mapping) else []
    return d


def detalle(ev: Mapping) -> str:
    """Los datos del evento en JSON, para quien necesite el dato crudo, sin valores de respuestas."""
    datos = ev.get("datos")
    if datos is None:
        datos = {}
    if isinstance(datos, Mapping):
        datos = _sin_respuestas(str(ev.get("tipo") or ""), datos)
    return json.dumps(datos, ensure_ascii=False, sort_keys=True, default=str)


def fila(ev: Mapping, ctx: Contexto) -> dict:
    """Las columnas de R102.1 (COLUMNAS), más `id`, `grupo` y `del_numero` para la pantalla."""
    local = _local(ev["ocurrido_en"], ctx)
    tipo = str(ev.get("tipo") or "")
    llamada = ev.get("llamada_id")
    return {
        "fecha": local.strftime("%Y-%m-%d"),
        "hora": local.strftime("%H:%M:%S"),
        "caso": ev.get("caso_id"),
        "identificador": ev.get("identificador") or "",
        "numero": (ev.get("numero") or "") if llamada else "",
        "evento": tipo,
        "descripcion": describir(ev, ctx),
        "encuestador": ev.get("encuestador") or "",
        "autor": autor(ev),
        "llamada": str(llamada) if llamada else "",
        "detalle": detalle(ev),
        "id": ev.get("id"),
        "grupo": grupo(tipo),
        "del_numero": bool(ev.get("del_numero")),
    }


def visible(f: Mapping, *, tecnicos: bool, solo_numero: bool) -> bool:
    """Los filtros de la línea de tiempo (R102.6): «Incluir técnicos» y «Solo este número». Gemela de
    `filasVisibles` en web/js/auditoria-reglas.js."""
    return (tecnicos or f.get("grupo") == "operativo") and (not solo_numero or bool(f.get("del_numero")))


def _texto(v: Any) -> str:
    return "" if v is None else str(v)


def celdas(f: Mapping) -> list[str]:
    """Una fila de R102.1 como la escribe el CSV, en el orden de COLUMNAS. La usan `a_csv` y el trabajo `descargas`,
    que escribe por tramos: así el archivo de la cola es byte a byte el de la descarga directa."""
    return [_texto(f.get(c)) for c in COLUMNAS]


def escritor_csv(salida: io.TextIOBase):
    """El csv.writer del formato: punto y coma y fin de línea de Windows, como C32."""
    return csv.writer(salida, delimiter=";", lineterminator="\r\n")


def a_csv(filas: Iterable[Mapping], salida: io.TextIOBase | None = None) -> str | None:
    """Las columnas de R102.1, con punto y coma y fin de línea de Windows, como C32. Sin BOM: lo pone quien codifica."""
    buf = salida if salida is not None else io.StringIO()
    w = escritor_csv(buf)
    w.writerow(COLUMNAS)
    for f in filas:
        w.writerow(celdas(f))
    return None if salida is not None else buf.getvalue()
