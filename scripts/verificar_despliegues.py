"""Qué guías de despliegue de docs/ están aplicadas en un entorno, y qué falta.

Uso, en tu máquina, desde la raíz del repositorio y con `main` al día:

    source ~/invoke-despliegue.env
    python3 scripts/verificar_despliegues.py              # todo
    python3 scripts/verificar_despliegues.py --sin-base   # sin entrar a la VM pbx

Nadie anota cuándo termina una guía, pero cada una deja marcas que se pueden consultar. Este script
mira esas marcas y no escribe nada en ningún lado:

- **Base.** Las migraciones aplicadas (`invoke_meta.migracion`). La base solo se alcanza desde la VPC,
  así que la consulta corre en la VM `pbx` por `gcloud compute ssh`. La clave de `postgres` sale de
  Secret Manager en tu máquina y viaja por la entrada estándar: no queda en ningún argumento ni archivo.
- **PBX.** La imagen del PBX se construye en la VM y no lleva el commit: se mira lo que el Asterisk que
  corre tiene cargado, con una orden de su CLI (`docker exec invoke-pbx asterisk -rx …`, por la misma
  `gcloud compute ssh`).
- **Cloud Run.** Las imágenes llevan como etiqueta el commit con el que se construyeron. Cada guía pide
  que la imagen de un servicio contenga cierto commit (`git merge-base --is-ancestor`).
- **Functions y Hosting.** Una ruta propia de cada guía responde 401 sin sesión, en lugar de 404, y un
  archivo de la web tiene una marca de esa versión.
- **Lo que se crea una sola vez.** Buckets, trabajos, secretos y variables de Functions.
- **Restricciones validadas aparte.** Un `CHECK` que la migración agrega `NOT VALID` y la guía valida
  fuera de horario: se mira `pg_constraint.convalidated`, por la misma consulta en la VM `pbx`.

Las guías que cambian sobre todo la VM del PBX (`aplicar-correcciones-*`) se comprueban a mano: el
script dice dónde.

Cada guía nueva se suma a GUIAS, abajo. `tests/test_verificar_despliegues.py` falla si una guía de
docs/ no está, o si una marca ya no existe en el código.

Sale con 0 si todo está aplicado, 1 si falta algo y 2 si algo no se pudo comprobar.
"""
from __future__ import annotations

import argparse
import dataclasses
import ipaddress
import os
import pathlib
import re
import shlex
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

RAIZ = pathlib.Path(__file__).resolve().parent.parent
REGION_FUNCIONES = "southamerica-east1"   # functions/main.py

# Cómo dice gcloud que algo no existe (servicio, trabajo, bucket, secreto). Cualquier otro error, como
# la falta de sesión o de permisos, es «no se pudo comprobar», no «falta».
NO_EXISTE = re.compile(r"NOT_FOUND|not found|Cannot find|\b404\b")

# Lo único que entra en la consulta de Validada: nombres de Postgres, sin comillas.
IDENTIFICADOR = re.compile(r"[a-z_][a-z0-9_]*")
IDENTIFICADOR_CALIFICADO = re.compile(r"[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*")

OK, FALTA, ERROR, A_MANO = "aplicada", "FALTA", "no se pudo comprobar", "a mano"


# ─────────────────────────── controles ───────────────────────────

@dataclasses.dataclass(frozen=True)
class Migraciones:
    nombres: tuple[str, ...]

    def describir(self) -> str:
        return "migraciones " + ", ".join(n[:4] for n in self.nombres)


@dataclasses.dataclass(frozen=True)
class Imagen:
    """La imagen desplegada de un servicio (o trabajo) de Cloud Run contiene `commit`."""
    nombre: str
    commit: str
    trabajo: bool = False

    def describir(self) -> str:
        return f"imagen de {self.nombre} con {self.commit[:7]}"


@dataclasses.dataclass(frozen=True)
class Ruta:
    """Una ruta de la API que existe: sin sesión responde 401 (o 403), no 404."""
    ruta: str
    metodo: str = "GET"

    def describir(self) -> str:
        return f"{self.metodo} {self.ruta}"


@dataclasses.dataclass(frozen=True)
class Funcion:
    """Una función de Cloud Functions aparte de `api`, llamada directo (no por Hosting)."""
    nombre: str

    def describir(self) -> str:
        return f"función {self.nombre}"


@dataclasses.dataclass(frozen=True)
class Web:
    """Un archivo de web/js publicado en Hosting con una marca de la versión."""
    archivo: str
    marca: str

    def describir(self) -> str:
        return f"web/js/{self.archivo} con «{self.marca}»"


@dataclasses.dataclass(frozen=True)
class Recurso:
    """Algo que se crea una sola vez: bucket, trabajo, secreto, variable de Functions o métrica de logs."""
    tipo: str      # bucket | trabajo | secreto | variable | metrica (de logs, en Cloud Logging)
    nombre: str    # {proyecto} se reemplaza

    def describir(self) -> str:
        return f"{self.tipo} {self.nombre}"


@dataclasses.dataclass(frozen=True)
class Pbx:
    """Lo que tiene cargado el Asterisk que corre en la VM `pbx`: la salida de `orden` (de su CLI) contiene
    `marca`. La imagen del PBX se construye en la VM sin el commit en la etiqueta: se mira su efecto."""
    orden: str
    marca: str

    def describir(self) -> str:
        return f"PBX con «{self.marca}» en `{self.orden}`"


@dataclasses.dataclass(frozen=True)
class Validada:
    """Una restricción de la base que la migración agregó `NOT VALID` y la guía valida aparte, fuera de horario
    (`ALTER TABLE ... VALIDATE CONSTRAINT`): en `pg_constraint` tiene `convalidated` en verdadero."""
    tabla: str         # con esquema: invoke.evento
    restriccion: str

    def describir(self) -> str:
        return f"restricción {self.restriccion} de {self.tabla} validada"


@dataclasses.dataclass(frozen=True)
class AMano:
    donde: str

    def describir(self) -> str:
        return self.donde


@dataclasses.dataclass(frozen=True)
class Guia:
    archivo: str
    controles: tuple


def _migraciones(*numeros: str) -> Migraciones:
    todas = sorted(p.name for p in (RAIZ / "db" / "migrations").glob("*.sql"))
    return Migraciones(tuple(n for n in todas if n[:4] in numeros))


def _rango(desde: int, hasta: int) -> tuple[str, ...]:
    return tuple(f"{n:04d}" for n in range(desde, hasta + 1))


# El commit que cada imagen tiene que contener es el último que cambió ese servicio en el pedido de
# la guía (git log -- services/NOMBRE). Las etiquetas de las imágenes son commits de main.
GUIAS: tuple[Guia, ...] = (
    Guia("despliegue.md", (
        _migraciones(*_rango(1, 12)),
        Ruta("/api/salud"),
    )),
    Guia("aplicar-correcciones-primer-despliegue.md", (
        AMano("cambia la VM pbx (proxy de Cloud SQL, cifrado): sus «Comprobá» de la parte de la VM"),
    )),
    Guia("aplicar-correcciones-segunda-tanda.md", (
        _migraciones("0013", "0014"),
        Imagen("ari", "48ff2145ca860e10ed0fb7456f8f3cf0a97ac567"),
        Imagen("pacer", "48ff2145ca860e10ed0fb7456f8f3cf0a97ac567"),
        AMano("el dialplan de la VM pbx: el «Comprobá» de C8"),
    )),
    Guia("DESPLIEGUE - tablero de operativos.md", (
        _migraciones("0015", "0016"),
        Ruta("/api/tablero/resumen"),
        Web("graficos.js", "escala"),
    )),
    Guia("DESPLIEGUE - C11 clasificar sin llamada pierde el intento.md", (
        _migraciones(*_rango(17, 20)),
        Imagen("ari", "7c61bddd6a99008629bf8845a2196e40a301c523"),
        Imagen("pacer", "7c61bddd6a99008629bf8845a2196e40a301c523"),
        Imagen("sala", "7c61bddd6a99008629bf8845a2196e40a301c523"),
        Ruta("/api/propiedades"),
        Ruta("/api/estacion/ultimo-cierre"),
        Web("guia-mapeo.js", "mapeoInicial"),
    )),
    Guia("DESPLIEGUE - C17 a C20 números cortos, reservas de casos, desactivación y descarga.md", (
        _migraciones(*_rango(21, 25)),
        Imagen("ari", "b25a8cf05e246779dcaaae8d0217bc342a387e01"),
        Imagen("pacer", "7c61cf083231cbfcefd3060b7601be8b88f9aeb5"),
        Recurso("bucket", "{proyecto}-descargas"),
        Recurso("trabajo", "descargas"),
        Imagen("descargas", "8c7ff5ec5e2821b71156734c6015e6b0679d01e2", trabajo=True),
        Recurso("variable", "DESCARGAS_JOB"),
        Ruta("/api/telefonia"),
        Ruta("/api/supervision/descargas"),
        Web("descargas-reglas.js", "textoFiltro"),
        Web("estacion-reglas.js", "ESPERA_AUTO_MS"),
    )),
    Guia("DESPLIEGUE - C21 a C23 cuota llena, guía desactivada y agendas hard y soft.md", (
        _migraciones("0026"),
        Ruta("/api/guias/1/consecuencias"),
        Web("agendas-reglas.js", "textoNoSeEntregan"),
        Web("tablero.js", "cumplimiento_hard"),
    )),
    Guia("DESPLIEGUE - C24 a C33 pantalla del encuestador, descarga del CDR y documentación del asignador.md", (
        _migraciones("0027"),
        Imagen("descargas", "b59f285f9017890eb059d38fb3adf173495d143e", trabajo=True),
        Ruta("/api/estacion/intento"),
        Web("acciones.js", "CALIFICAR_LLAMADA"),
    )),
    Guia("DESPLIEGUE - pacer predictivo trabado al subir N.md", (
        Imagen("pacer", "8658be20809aa135efc5a60c220e044514a64e55"),
    )),
    Guia("DESPLIEGUE - C34 a C53 editor de cuestionarios y descarga de grabaciones.md", (
        _migraciones("0028"),
        Recurso("secreto", "ANTHROPIC_API_KEY"),
        Imagen("descargas", "5b0607b71f08f8ac479b5fc4484912c36c9f66bc", trabajo=True),
        Ruta("/api/libreria"),
        Funcion("armar_desde_word"),
        Web("editor_herramientas.js", "urlArmarDesdeWord"),
    )),
    Guia("DESPLIEGUE - C54 a C59 mis números, CDR general, asignación, observabilidad y pruebas del cuestionario.md", (
        _migraciones("0029"),
        Imagen("ari", "0230a82d75a0430720e2081ef171aafc7ff4491f"),
        Imagen("pacer", "0230a82d75a0430720e2081ef171aafc7ff4491f"),
        Imagen("sala", "0230a82d75a0430720e2081ef171aafc7ff4491f"),
        Imagen("descargas", "0230a82d75a0430720e2081ef171aafc7ff4491f", trabajo=True),
        Recurso("variable", "INVOKE_PANEL_MONITOREO_URL"),
        Recurso("metrica", "ari_websocket_caido"),
        Ruta("/api/observabilidad"),
        Ruta("/api/estacion/mis-numeros"),
        Web("observabilidad.js", "htmlObservabilidad"),
        Web("prueba-reglas.js", "tokenDeHash"),
    )),
    Guia("DESPLIEGUE - C60 a C62 reclasificar, duplicados y el atajo de la sala.md", (
        _migraciones("0030", "0031"),
        Ruta("/api/estudios/1/telefonos-repetidos"),
        Ruta("/api/supervision/estudios/1/intentos", "POST"),
        Ruta("/api/supervision/estudios/1/puestos/1/numeros"),
        Web("reclasificar-reglas.js", "avisosCorreccion"),
        Web("mis-numeros-reglas.js", "fila-sala"),
        Web("guia-mapeo.js", "textoRevisionRepetidos"),
    )),
    Guia("DESPLIEGUE - C63 orden de códecs alaw.md", (
        _migraciones("0032"),
        Imagen("ari", "060631c9916de5ee576b5c66edee1a29a5932b38"),
        Pbx("pjsip show endpoint trunk", "prefer:configured, operation:union"),
    )),
    Guia("DESPLIEGUE - C64 a C69 discado por estudio, franjas por día y vocabulario del editor.md", (
        _migraciones("0033", "0034"),
        Ruta("/api/estudios/1/tipos-numero"),
        Ruta("/api/estudios/1/disposiciones-fin"),
        Web("tipos-estudio.js", "destinoPorTexto"),
        Web("estacion-reglas.js", "cambioDeEstudio"),
        Web("disposiciones-fin.js", "finPrecargado"),
    )),
    Guia("DESPLIEGUE - C70 a C80 editor de cuestionarios, lista negra y diccionario.md", (
        _migraciones("0035", "0036", "0037"),
        Imagen("sala", "1a9ec1a69c94c4455fdb7855bedd6192bc46a715"),
        Ruta("/api/editor/estudios"),
        Ruta("/api/diccionario"),
        Ruta("/api/supervision/lista-negra/pendientes"),
        Web("editor_modelo.js", "recuperacionLocal"),
        Web("lista-negra-reglas.js", "AVISO_REPORTE"),
        Web("diccionario-reglas.js", "porQueObligatoria"),
    )),
    Guia("DESPLIEGUE - C81 a C89 lo que quedó pendiente del editor y el simulador.md", (
        _migraciones("0038", "0039", "0040", "0041"),
        Ruta("/api/plantilla-documento"),
        Ruta("/api/cuestionarios/1/duracion-real"),
        Web("plantilla-documento.js", "TIPOGRAFIAS"),
        Web("editor_herramientas.js", "documentoConCambios"),
        Web("duracion-simulada.js", "PALABRAS_POR_MINUTO"),
        Web("motor.js", "export function rotar"),
        Web("preguntas.js", "conTotales"),
        Web("guia-simulada.js", "cuadroDesdeGuardado"),
        Web("prueba-reglas.js", "preguntasComentables"),
        AMano("la plantilla de Equipos cargada una sola vez en Administración → Plantilla del documento: la parte E de la guía"),
    )),
    Guia("DESPLIEGUE - C90 a C99 tope de llamadas, editor, exportación, suplentes e inactividad.md", (
        _migraciones("0042", "0043", "0044", "0045"),
        Imagen("pacer", "3770da9fa716c099678b2db637a1053430b731f6"),
        Imagen("ari", "3770da9fa716c099678b2db637a1053430b731f6"),
        Imagen("sala", "101b6701ba6bda316088e2d2fda28010d4ef5c1c"),
        Ruta("/api/parametros-globales"),
        Web("observabilidad.js", "Ignoradas por antigüedad"),
        Web("admin.js", "tope-llamadas"),
        Web("estacion-reglas.js", "export function esSinCanales"),
        Web("acciones.js", "d.sin_canales"),
        Web("guardar.js", "No hay cambios para guardar"),
        Web("motor.js", "export const ENUNCIADO = 'enunciado'"),
        Web("editor.js", "mas-enunciado"),
        Ruta("/api/estudios/1/cuotas/variables"),
        Web("motor.js", "if (q.oculta) continue;"),
        Web("editor_modelo.js", "export function ocultasReferenciadas"),
        Web("avance.js", "export function debeAvanzar"),
        Web("admin.js", "x-mayusculas"),
        Web("exportar-reglas.js", "export function rutaExportar"),
        Web("admin.js", "x-intervenciones"),
        Web("suplentes.js", "export function cuentasTablero"),
        Web("admin.js", "g-de-suplentes"),
        Web("tablero.js", "cuentasTablero(sup)"),
        Web("estacion-reglas.js", "export function textoInactividad"),
        Web("estacion.js", "aviso-inactividad"),
        Web("admin.js", "p-tolerancia_inactividad_min"),
        Web("tablero.js", "duracion_neta_media_s"),
        Ruta("/api/supervision/inactividad"),
        Web("inactividad-reglas.js", "export function inactividadDePuesto"),
        Web("supervision.js", "pintarInactividad"),
        Web("tablero.js", "Tiempo asignado e inactividad"),
        Validada("invoke.evento", "evento_tipo_check"),
        AMano("el tope bajado de 200 a 30 en Administración → Telefonía → Llamadas simultáneas, con todo ya desplegado"),
    )),
    Guia("DESPLIEGUE - pasar el tronco de Twilio al de Antel.md", (
        AMano("no cambia ninguna versión, solo configuración: los «Comprobá» de B4 (tronco), B5 (identificador), C2 (plantillas) y E1 (firewall)"),
    )),
    Guia("DESPLIEGUE - C101 respuestas fuera del recorrido.md", (
        _migraciones("0046"),
        # El trabajo arma el informe en segundo plano (tipo fuera_de_recorrido): el último commit que toca lo que importa
        # (services/descargas, invoke/servicios/fuera_de_recorrido.py, invoke/dominio) es el de la revisión.
        Imagen("descargas", "de698b9b1f65fc0ad8a05534447f51fb5beeaed8", trabajo=True),
        Ruta("/api/estudios/1/fuera-de-recorrido"),
        Ruta("/api/estudios/1/fuera-de-recorrido/limpiar", "POST"),
        Ruta("/api/estudios/1/fuera-de-recorrido/pedido", "POST"),
        Web("motor.js", "fueraDeRecorrido(respuestas, visitadas)"),
        Web("estacion-reglas.js", "export function textoFueraDeRecorrido"),
        Web("preguntas.js", "export function queCuenta"),
        Web("estacion.js", 'id="fuera-recorrido"'),
        Web("editor.js", "pv-fuera-recorrido"),
        Web("prueba.js", "pr-fuera-recorrido"),
        Web("admin.js", "fuera-recorrido"),
        Web("fuera-recorrido-reglas.js", "export function textoConfirmacion"),
        Web("fuera-recorrido-reglas.js", "export function pasoASegundoPlano"),
        Validada("invoke.evento", "evento_tipo_check"),
    )),
    Guia("DESPLIEGUE - C102 y C103 auditoría de caso y de estudio.md", (
        _migraciones("0047"),
        # El trabajo arma la auditoría de estudio que pasa de 50.000 eventos (tipo auditoria): el último commit que toca
        # lo que copia su Dockerfile (invoke/, schemas/, services/descargas, requirements.txt) es el de la revisión.
        Imagen("descargas", "94c502fbfc58142c7c38e6f4eb81c2c1826a5536", trabajo=True),
        Ruta("/api/auditoria/estudios/1/caso", "POST"),
        Ruta("/api/auditoria/casos/1", "POST"),
        Ruta("/api/auditoria/estudios/1/caso/descargar", "POST"),
        Ruta("/api/auditoria/estudios/1/eventos/opciones"),
        Ruta("/api/auditoria/estudios/1/eventos/resumen", "POST"),
        Ruta("/api/auditoria/estudios/1/eventos/descargar", "POST"),
        Ruta("/api/auditoria/estudios/1/eventos/pedir", "POST"),
        Web("supervision.js", "pintarAuditoriaCaso"),
        Web("supervision.js", "pintarAuditoriaEstudio"),
        Web("supervision.js", "data-auditoria"),
        Web("auditoria-reglas.js", "export function filasVisibles"),
        Web("auditoria-reglas.js", "export function textoFiltroAuditoria"),
        Web("auditoria-reglas.js", "export function formularioDePedido"),
        Validada("invoke.evento", "evento_tipo_check"),
    )),
    Guia("DESPLIEGUE - C100 recálculo de casos al cambiar reintentos, franjas, topes y cuota.md", (
        _migraciones("0048"),
        # El trabajo vacía la cola de recálculos y la sala empuja la liberación al puesto: el último commit que toca lo
        # que copian sus Dockerfile (invoke/, schemas/, services/descargas o services/sala, requirements.txt) es el de la
        # revisión. El pacer conserva su imagen: solo una revisión nueva, que el verificador no distingue (a mano).
        Imagen("descargas", "3c6e20f2f1d36709fb5934a1d3b893e054e0b829", trabajo=True),
        Imagen("sala", "3c6e20f2f1d36709fb5934a1d3b893e054e0b829"),
        Ruta("/api/estudios/1/recalculo"),
        Ruta("/api/estudios/1/recalculo/consecuencias", "POST"),
        Ruta("/api/estudios/1/cuotas/consecuencias", "POST"),
        Ruta("/api/recalculos/1/reintentar", "POST"),
        Web("franjas.js", "LEYENDA_CONTROL_FRANJAS"),
        Web("franjas.js", "htmlControlFranjas"),
        Web("recalculo-reglas.js", "export function textoEstadoRecalculo"),
        Web("recalculo-reglas.js", "export function htmlRecalculos"),
        Web("admin.js", "recalculo-estado"),
        Web("admin.js", "/cuotas/consecuencias"),
        Web("admin.js", "data-reintentar-recalculo"),
        Web("observabilidad.js", "Recálculos de casos"),
        Web("estacion-reglas.js", "export function liberadoPorRecalculo"),
        Web("estacion.js", "casoSoltado"),
        Web("supervision.js", "c.recalculos"),
        Validada("invoke.evento", "evento_tipo_check"),
        AMano("la revisión nueva del pacer con INVOKE_RENOVADO=c100 (parte C2 de la guía)"),
    )),
    Guia("DESPLIEGUE - C104 liquidación de los encuestadores.md", (
        _migraciones("0049"),
        # El trabajo traduce la auditoría de estudio por la cola (invoke/dominio/auditoria.py, con los cuatro tipos
        # nuevos) y arma el informe de C101 con invoke/servicios/tablero_excel.py, que cambia: el último commit que toca
        # lo que copia su Dockerfile (invoke/, schemas/, services/descargas, requirements.txt) es el de la revisión. La
        # sala, el pacer y ari no usan nada de lo que cambia: conservan su imagen.
        Imagen("descargas", "3063f8951bf192e5121ea69cc0ded3265726b0b5", trabajo=True),
        Ruta("/api/estudios/1/liquidacion"),
        Ruta("/api/estudios/1/liquidacion", "POST"),
        Ruta("/api/usuarios/x/liquidacion"),
        Ruta("/api/usuarios/x/liquidacion", "POST"),
        Ruta("/api/liquidacion/condiciones"),
        Ruta("/api/liquidacion/parametros"),
        Ruta("/api/liquidacion/parametros", "POST"),
        Ruta("/api/liquidacion"),
        Ruta("/api/liquidacion/encuestadores/1"),
        Ruta("/api/liquidacion/cerrar", "POST"),
        Ruta("/api/liquidacion/reabrir", "POST"),
        Ruta("/api/liquidacion/descargar", "POST"),
        Ruta("/api/liquidacion/totales"),
        Web("admin.js", "parametrosSistema"),
        Web("admin.js", "/liquidacion"),
        Web("liquidacion-reglas.js", "export function textoCondicion"),
        Web("liquidacion-reglas.js", "export function pesos"),
        Web("liquidacion-reglas.js", "export const LEYENDA"),
        Web("supervision.js", "pintarLiquidacion"),
        Web("liquidacion-reglas.js", "export function textoConfirmarCierre"),
        Web("supervision.js", "botonesCierre"),
        Web("supervision.js", "p-cobrado"),
        Web("supervision.js", "bajarLiquidacion"),
        Web("liquidacion-reglas.js", "export function textoCobrado"),
        Web("comun.js", "export async function apiArchivo"),
        Validada("invoke.evento", "evento_tipo_check"),
    )),
    Guia("DESPLIEGUE - C105 a C107 teléfonos principal y secundarios.md", (
        _migraciones("0050", "0051", "0052"),
        # La sala muestra los rótulos de los teléfonos y el tipo de la pausa (invoke/servicios/muestra.py y
        # supervision.py) y el trabajo traduce los hechos nuevos en la auditoría por la cola (invoke/dominio/auditoria.py)
        # y lee la versión de cada caso en fuera de recorrido: el último commit que toca lo que copian sus Dockerfile
        # (invoke/, schemas/, services/sala o services/descargas, requirements.txt) es el de la revisión. El pacer
        # conserva su imagen: solo una revisión nueva, por la columna nueva de invoke.estudio (a mano). ari no cambia.
        Imagen("sala", "788d3e99ff5ec238ac8b6f38f4353503fda660b4"),
        Imagen("descargas", "788d3e99ff5ec238ac8b6f38f4353503fda660b4", trabajo=True),
        # C105: teléfonos principal y secundarios.
        Ruta("/api/estacion/casos/1/telefonos", "POST"),
        Web("telefonos-reglas.js", "export function rotuloTelefono"),
        Web("telefonos-reglas.js", "export function puedeLlamarOtro"),
        Web("telefonos-reglas.js", "export function textoSigueCadena"),
        Web("estacion.js", "agregar-telefono"),
        Web("estacion.js", "llamar-otro"),
        Web("acciones.js", "export function estadoAlSoltarse"),
        Web("admin.js", "p-llamar_secundarios"),
        Web("escalera.js", "export function ayudaSecundarios"),
        Web("guia-mapeo.js", "export function elegirPrincipal"),
        Web("guia-mapeo.js", "export function textosPrincipal"),
        Web("supervision.js", "caso-telefonos"),
        # C106: un cuestionario en varios estudios.
        Ruta("/api/cuestionarios-base"),
        Ruta("/api/cuestionarios-base", "POST"),
        Ruta("/api/cuestionarios-base/1"),
        Ruta("/api/cuestionarios-base/1", "PATCH"),
        Ruta("/api/cuestionarios-base/1/borrador", "PUT"),
        Ruta("/api/cuestionarios-base/1/cuotas/variables"),
        Ruta("/api/cuestionarios/1/aviso-publicar"),
        Ruta("/api/estudios/1/cuestionario-base"),
        Ruta("/api/estudios/1/aviso-cuestionario"),
        Ruta("/api/estudios/1/usar-cuestionario", "POST"),
        Ruta("/api/editor/cuestionarios-base/1/presencia", "POST"),
        Ruta("/api/editor/cuestionarios-base/1/presencia", "DELETE"),
        Ruta("/api/estacion/cuestionarios/1"),
        Web("cuestionarios-reglas.js", "export function textoUsadoEn"),
        Web("cuestionarios-reglas.js", "export function textoAvisoPublicar"),
        Web("cuestionarios-reglas.js", "export function versionAPedir"),
        Web("editor.js", "usado-en"),
        Web("editor.js", "agregar-estudio"),
        Web("elegir-cuestionario.js", "export async function cambiarCuestionario"),
        Web("admin.js", "cambiar-cuestionario"),
        Web("estacion.js", "/api/estacion/cuestionarios/"),
        # C107: tipos de pausa.
        Ruta("/api/tipos-pausa"),
        Ruta("/api/tipos-pausa", "POST"),
        Ruta("/api/tipos-pausa/1", "PUT"),
        Ruta("/api/estacion/tipos-pausa"),
        Web("admin.js", "tiposPausa"),
        Web("tipos-pausa-reglas.js", "export function cuerpoTipo"),
        Web("inactividad-reglas.js", "export function textoPausa"),
        Web("supervision.js", "pausaDePuesto"),
        Web("estacion.js", "tipo_pausa_id"),
        Web("estacion-reglas.js", "export function textoBotonPausaAlTerminar"),
        Web("estacion-reglas.js", "SIN_TIPO_DE_PAUSA"),
        Validada("invoke.evento", "evento_tipo_check"),
        AMano("la revisión nueva del pacer con INVOKE_RENOVADO=c105 (parte C2 de la guía)"),
    )),
    Guia("DESPLIEGUE - C108 fallas de red en el discado.md", (
        _migraciones("0053"),
        # ari: la 33 por la base, el texto de la causa, el código SIP y la evaluación del aviso en su latido (reiniciarlo
        # corta llamadas). sala: el cartel del aviso y la causa en la ficha. descargas: el detalle con causa_texto y
        # sip_fin, la auditoría por la cola y el Excel del tablero. Las tres, con el último commit que toca su imagen.
        Imagen("ari", "0b8e2a73cdc24e868f0e42c505315995500a1447"),
        Imagen("sala", "0b8e2a73cdc24e868f0e42c505315995500a1447"),
        Imagen("descargas", "0b8e2a73cdc24e868f0e42c505315995500a1447", trabajo=True),
        # El pacer no tiene imagen ni revisión: su código (dominio/pacer, latidos, sesiones) no cambia, la tasa de
        # contacto es una función SQL que la 0053 reemplaza con la misma forma, e invoke.estudio no tiene columnas
        # nuevas (su SELECT * no cambia de forma). Sin rutas nuevas: Functions va a mano (abajo).
        Web("observabilidad.js", "export function textoAlertaRed"),
        Web("observabilidad.js", "obs-aviso-red"),
        Web("supervision.js", "alerta-red"),
        Web("admin.js", "alerta_red_umbral_pct"),
        Web("tablero.js", "fallas_red"),
        Web("estacion.js", "causa_descripcion"), Web("supervision.js", "causa_descripcion"),
        Validada("invoke.evento", "evento_tipo_check"),
        AMano("las Functions de C108, sin rutas nuevas: la fecha de la función api y la tarjeta de Telefonía (partes E2 y F2 de la guía)"),
    )),
)


# ─────────────────────────── el entorno ───────────────────────────

def _primera_frase(error: str) -> str:
    """«ERROR: (gcloud.run.services.describe) UNAUTHENTICATED: Request had ... . See ...» → hasta el primer punto."""
    linea = (error.strip().splitlines() or ["falló sin detalle"])[0]
    linea = re.sub(r"^ERROR: \([\w.-]+\) ", "", linea)
    return linea.split(". ")[0].rstrip(".")


class Entorno:
    """Lo que el script consulta afuera. Los tests lo reemplazan por uno falso."""

    def __init__(self, proyecto: str, region: str, zona: str, base: bool = True):
        self.proyecto, self.region, self.zona, self.base = proyecto, region, zona, base
        self._imagenes: dict[tuple[str, bool], str | None] = {}

    def correr(self, *args: str, entrada: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
        return subprocess.run(args, input=entrada, capture_output=True, text=True, timeout=timeout, check=False)

    def migraciones_aplicadas(self) -> set[str]:
        return set(self.consultar_base("SELECT nombre FROM invoke_meta.migracion ORDER BY nombre"))

    def validada(self, tabla: str, restriccion: str) -> bool | None:
        """`convalidated` de la restricción, o None si la tabla o la restricción no existen."""
        if not (IDENTIFICADOR_CALIFICADO.fullmatch(tabla) and IDENTIFICADOR.fullmatch(restriccion)):
            raise ValueError(f"nombre inválido: {tabla} {restriccion}")
        filas = self.consultar_base(
            "SELECT c.convalidated FROM pg_constraint c "
            f"WHERE c.conrelid = to_regclass('{tabla}') AND c.conname = '{restriccion}'")
        if not filas:
            return None
        return filas[0] == "t"

    def consultar_base(self, consulta: str) -> list[str]:
        """Las filas (texto, una columna) de una consulta a la base, corrida en la VM pbx."""
        if any(c in consulta for c in '"$`\\'):
            raise ValueError("la consulta va entre comillas dobles en el comando remoto")
        ip = self.correr("gcloud", "sql", "instances", "describe", "invoke", "--project", self.proyecto,
                         "--format=value(ipAddresses[0].ipAddress)").stdout.strip()
        ipaddress.ip_address(ip)   # si no es una IP, ValueError: no se sigue
        clave = self.correr("gcloud", "secrets", "versions", "access", "latest", "--secret=DB_CLAVE_POSTGRES",
                            "--project", self.proyecto)
        if clave.returncode != 0 or not clave.stdout:
            raise RuntimeError("no se pudo leer DB_CLAVE_POSTGRES de Secret Manager")
        adentro = ('IFS= read -r PGPASSWORD; export PGPASSWORD; '
                   f'exec psql "host=$1 user=postgres dbname=invoke connect_timeout=10" -Atc "{consulta}"')
        remoto = f"sudo docker run --rm -i --network host postgres:16 sh -c {shlex.quote(adentro)} sh {shlex.quote(ip)}"
        r = self.correr("gcloud", "compute", "ssh", "pbx", f"--zone={self.zona}", "--project", self.proyecto,
                        "--tunnel-through-iap", "--quiet", "--command", remoto, entrada=clave.stdout + "\n", timeout=300)
        if r.returncode != 0:
            raise RuntimeError("la consulta en la VM pbx falló: " + (r.stderr.strip().splitlines() or ["sin detalle"])[-1])
        return [x.strip() for x in r.stdout.splitlines() if x.strip()]

    def pbx(self, orden: str) -> str:
        """La salida de una orden de la CLI del Asterisk que corre en la VM `pbx` (el contenedor invoke-pbx)."""
        remoto = f"sudo docker exec invoke-pbx asterisk -rx {shlex.quote(orden)}"
        r = self.correr("gcloud", "compute", "ssh", "pbx", f"--zone={self.zona}", "--project", self.proyecto,
                        "--tunnel-through-iap", "--quiet", "--command", remoto, timeout=300)
        if r.returncode != 0:
            raise RuntimeError("la consulta al PBX falló: " + (r.stderr.strip().splitlines() or ["sin detalle"])[-1])
        return r.stdout

    def describir(self, *args: str) -> subprocess.CompletedProcess | None:
        """`gcloud ... describe`: la respuesta si existe, None si no existe; si gcloud falla por otra cosa, error."""
        r = self.correr(*args, "--project", self.proyecto)
        if r.returncode == 0:
            return r
        if NO_EXISTE.search(r.stderr):
            return None
        raise RuntimeError("gcloud: " + _primera_frase(r.stderr))

    def imagen(self, nombre: str, trabajo: bool) -> str | None:
        """La etiqueta de la imagen desplegada, o None si el servicio o trabajo no existe."""
        clave = (nombre, trabajo)
        if clave not in self._imagenes:
            if trabajo:
                args = ("gcloud", "run", "jobs", "describe", nombre,
                        "--format=value(spec.template.spec.template.spec.containers[0].image)")
            else:
                args = ("gcloud", "run", "services", "describe", nombre,
                        "--format=value(spec.template.spec.containers[0].image)")
            try:
                r = self.describir(*args, f"--region={self.region}")
            except Exception as e:  # noqa: BLE001 - se guarda para no repetir la consulta
                self._imagenes[clave] = e
            else:
                img = r.stdout.strip() if r else ""
                self._imagenes[clave] = img.rsplit(":", 1)[-1] if ":" in img else None
        v = self._imagenes[clave]
        if isinstance(v, Exception):
            raise v
        return v

    def es_commit(self, ref: str) -> bool:
        return self.correr("git", "-C", str(RAIZ), "cat-file", "-e", f"{ref}^{{commit}}").returncode == 0

    def contiene(self, etiqueta: str, commit: str) -> bool:
        return self.correr("git", "-C", str(RAIZ), "merge-base", "--is-ancestor", commit, etiqueta).returncode == 0

    def http(self, metodo: str, url: str) -> tuple[int, str]:
        pedido = urllib.request.Request(url, method=metodo, data=b"" if metodo == "POST" else None)
        try:
            with urllib.request.urlopen(pedido, timeout=30) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, ""
        except urllib.error.URLError as e:
            raise RuntimeError(f"sin respuesta de {urllib.parse.urlsplit(url).hostname}: {e.reason}") from None

    def existe(self, tipo: str, nombre: str) -> bool:
        if tipo == "variable":
            env = RAIZ / "functions" / f".env.{self.proyecto}"
            return env.exists() and any(l.startswith(f"{nombre}=") for l in env.read_text().splitlines())
        args = {
            "bucket": ("gcloud", "storage", "buckets", "describe", f"gs://{nombre}"),
            "trabajo": ("gcloud", "run", "jobs", "describe", nombre, f"--region={self.region}"),
            "secreto": ("gcloud", "secrets", "describe", nombre),
            "metrica": ("gcloud", "logging", "metrics", "describe", nombre),
        }[tipo]
        return self.describir(*args, "--format=value(name)") is not None

    def sesion(self) -> str | None:
        """None si gcloud tiene sesión; si no, por qué."""
        r = self.correr("gcloud", "auth", "print-access-token", "--quiet")
        if r.returncode == 0 and r.stdout.strip():
            return None
        return _primera_frase(r.stderr) if r.stderr.strip() else "sin sesión"


# ─────────────────────────── la verificación ───────────────────────────

@dataclasses.dataclass
class Resultado:
    control: str
    estado: str
    detalle: str = ""


def comprobar(c, ent: Entorno, cache: dict) -> Resultado:
    nombre = c.describir().format(proyecto=ent.proyecto)
    try:
        if isinstance(c, AMano):
            return Resultado(nombre, A_MANO)
        if isinstance(c, Migraciones):
            if not ent.base:
                return Resultado(nombre, ERROR, "--sin-base")
            if "migraciones" not in cache:
                try:
                    cache["migraciones"] = ent.migraciones_aplicadas()
                except Exception as e:  # noqa: BLE001 - se informa y se sigue con lo demás
                    cache["migraciones"] = e
            aplicadas = cache["migraciones"]
            if isinstance(aplicadas, Exception):
                return Resultado(nombre, ERROR, str(aplicadas))
            faltan = [n for n in c.nombres if n not in aplicadas]
            return Resultado(nombre, FALTA, "sin aplicar: " + ", ".join(faltan)) if faltan else Resultado(nombre, OK)
        if isinstance(c, Validada):
            if not ent.base:
                return Resultado(nombre, ERROR, "--sin-base")
            validada = ent.validada(c.tabla, c.restriccion)
            if validada:
                return Resultado(nombre, OK)
            if validada is None:
                return Resultado(nombre, FALTA, "la restricción no existe: falta la migración")
            return Resultado(nombre, FALTA, "sigue NOT VALID: falta el VALIDATE CONSTRAINT de la guía, fuera de horario")
        if isinstance(c, Pbx):
            if not ent.base:
                return Resultado(nombre, ERROR, "--sin-base")
            salida = ent.pbx(c.orden)
            if c.marca in salida:
                return Resultado(nombre, OK)
            if not salida.strip():
                return Resultado(nombre, ERROR, "el PBX no respondió: ¿está corriendo invoke-pbx?")
            return Resultado(nombre, FALTA, "el PBX corre una imagen anterior: reconstruila y reiniciá")
        if isinstance(c, Imagen):
            etiqueta = ent.imagen(c.nombre, c.trabajo)
            if etiqueta is None:
                return Resultado(nombre, FALTA, f"{'el trabajo' if c.trabajo else 'el servicio'} {c.nombre} no existe")
            if not ent.es_commit(etiqueta):
                return Resultado(nombre, ERROR, f"la etiqueta {etiqueta} no es un commit de este repositorio: corré git fetch")
            if not ent.es_commit(c.commit):
                return Resultado(nombre, ERROR, f"falta el commit {c.commit[:7]}: corré git fetch")
            if ent.contiene(etiqueta, c.commit):
                return Resultado(nombre, OK, f"etiqueta {etiqueta}")
            return Resultado(nombre, FALTA, f"la imagen es de {etiqueta}, anterior al cambio")
        if isinstance(c, (Ruta, Funcion)):
            if isinstance(c, Ruta):
                url = f"https://{ent.proyecto}.web.app{c.ruta}"
                metodo = c.metodo
            else:
                url = f"https://{REGION_FUNCIONES}-{ent.proyecto}.cloudfunctions.net/{c.nombre}?estudio=1"
                metodo = "POST"
            codigo, _ = ent.http(metodo, url)
            if c == Ruta("/api/salud"):
                return Resultado(nombre, OK) if codigo == 200 else Resultado(nombre, FALTA, f"respondió {codigo}")
            if codigo in (401, 403):
                return Resultado(nombre, OK)
            if codigo == 404:
                return Resultado(nombre, FALTA, "404: Functions está en una versión anterior")
            return Resultado(nombre, ERROR, f"respondió {codigo}")
        if isinstance(c, Web):
            codigo, cuerpo = ent.http("GET", f"https://{ent.proyecto}.web.app/js/{c.archivo}")
            if codigo == 200 and c.marca in cuerpo:
                return Resultado(nombre, OK)
            if codigo in (200, 404):
                return Resultado(nombre, FALTA, "Hosting está en una versión anterior")
            return Resultado(nombre, ERROR, f"respondió {codigo}")
        if isinstance(c, Recurso):
            real = c.nombre.format(proyecto=ent.proyecto)
            if ent.existe(c.tipo, real):
                return Resultado(nombre, OK)
            detalle = f"falta en functions/.env.{ent.proyecto}" if c.tipo == "variable" else "no existe"
            return Resultado(nombre, FALTA, detalle)
    except Exception as e:  # noqa: BLE001
        return Resultado(nombre, ERROR, str(e) if isinstance(e, RuntimeError) else f"{type(e).__name__}: {e}")
    raise TypeError(c)


def estado_de(resultados: list[Resultado]) -> str:
    estados = {r.estado for r in resultados}
    for e in (FALTA, ERROR):
        if e in estados:
            return e
    return A_MANO if estados == {A_MANO} else OK


def verificar(ent: Entorno, guias=GUIAS, salida=print) -> int:
    cache: dict = {}
    tabla = []
    for g in guias:
        rs = [comprobar(c, ent, cache) for c in g.controles]
        tabla.append((g, estado_de(rs), rs))
    ancho = max(len(g.archivo) for g, _, _ in tabla)
    salida(f"Entorno: {ent.proyecto}\n")
    for g, estado, rs in tabla:
        manual = [r for r in rs if r.estado == A_MANO]
        marca = {OK: "✔", FALTA: "✘", ERROR: "?", A_MANO: "·"}[estado]
        nota = f"  (+ a mano: {manual[0].control})" if manual and estado != A_MANO else ""
        salida(f"{marca} {g.archivo.ljust(ancho)}  {estado}{nota}")
        for r in rs:
            if r.estado in (FALTA, ERROR) or (estado == A_MANO):
                salida(f"      {r.estado}: {r.control}" + (f" — {r.detalle}" if r.detalle else ""))
    estados = {e for _, e, _ in tabla}
    salida("")
    if FALTA in estados:
        salida("Falta aplicar algo: seguí la guía de cada ✘ en docs/, en orden de arriba abajo.")
        return 1
    if ERROR in estados:
        salida("Algo no se pudo comprobar (?): mirá el detalle y repetí.")
        return 2
    salida("Todas las guías que se pueden comprobar desde acá están aplicadas.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sin-base", action="store_true", help="no entra a la VM pbx (ni a las migraciones ni a Asterisk)")
    a = ap.parse_args(argv)
    faltan = [v for v in ("PROYECTO", "REGION", "ZONA") if not os.environ.get(v)]
    if faltan:
        print(f"falta {', '.join(faltan)}: corré source ~/invoke-despliegue.env", file=sys.stderr)
        return 2
    ent = Entorno(os.environ["PROYECTO"], os.environ["REGION"], os.environ["ZONA"], base=not a.sin_base)
    sin_sesion = ent.sesion()
    if sin_sesion:
        print(f"gcloud no tiene sesión ({sin_sesion}): corré gcloud auth login", file=sys.stderr)
        return 2
    subprocess.run(["git", "-C", str(RAIZ), "fetch", "-q", "origin"], check=False)
    return verificar(ent)


if __name__ == "__main__":
    sys.exit(main())
