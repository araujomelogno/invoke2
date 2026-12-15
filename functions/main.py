"""Superficie administrativa en Cloud Functions for Firebase (ADR-010).

Único punto de entrada HTTP con ruteo propio (invoke.enrutador), igual que paneles.
Firebase Hosting reescribe /api/** a esta función (ver firebase.json).
El paquete invoke/ y schemas/ se copian acá antes de desplegar
(scripts/preparar_functions.sh, predeploy de firebase.json).
"""
import re

from firebase_functions import https_fn, options

from invoke.api import despachar
from invoke.enrutador import Peticion

# Encargo M3: la concurrencia por instancia coincide con el pool de conexiones
# (INVOKE_DB_POOL, 10 por defecto). Más peticiones simultáneas solo esperarían una
# conexión; así Cloud Functions abre otra instancia en lugar de encolarlas.
options.set_global_options(region="southamerica-east1", memory=options.MemoryOption.MB_512,
                           max_instances=10, concurrency=10, cpu=1)


# ANTHROPIC_API_KEY (C47) existe siempre, con un valor de relleno mientras armar desde Word esté apagado
# (INVOKE_CLAUDE_MODELO vacío): un secreto declarado que no existe frena el despliegue
# (scripts/desplegar_web.sh lo controla antes de empezar).
SECRETOS = ["DATABASE_URL", "TURN_SECRETO", "ANTHROPIC_API_KEY"]

# Solo las páginas de Hosting del proyecto llaman directo a armar_desde_word (CORS). La autorización es
# la de siempre: el token de Firebase y el rol, que controla invoke.api.
ORIGENES = re.compile(r"^https://[a-z0-9-]+\.(web\.app|firebaseapp\.com)$")


def _peticion(req: https_fn.Request, ruta: str) -> Peticion:
    return Peticion(
        metodo=req.method,
        ruta=ruta,
        query={k: v for k, v in req.args.items()},
        cuerpo=req.get_data(),
        cabeceras={k: v for k, v in req.headers.items()},
    )


def _respuesta(r) -> https_fn.Response:
    return https_fn.Response(r.cuerpo, status=r.estado, content_type=r.tipo, headers=r.cabeceras)


@https_fn.on_request(secrets=SECRETOS, vpc_connector="invoke-vpc",
                     vpc_connector_egress_settings=options.VpcEgressSetting.PRIVATE_RANGES_ONLY)
def api(req: https_fn.Request) -> https_fn.Response:
    return _respuesta(despachar(_peticion(req, req.path)))


# C47: armar un borrador desde un Word tarda minutos (la API de Claude lee el documento y escribe el
# cuestionario), y Hosting corta toda petición a Functions a los 60 segundos. Por eso esta ruta, y solo
# esta, tiene su propia función con 30 minutos de plazo, y el editor la llama directo
# (web/js/editor_herramientas.js, urlArmarDesdeWord). Adentro es la misma ruta de invoke.api.
@https_fn.on_request(secrets=SECRETOS, vpc_connector="invoke-vpc", timeout_sec=1800, concurrency=4,
                     vpc_connector_egress_settings=options.VpcEgressSetting.PRIVATE_RANGES_ONLY,
                     cors=options.CorsOptions(cors_origins=ORIGENES, cors_methods=["post"]))
def armar_desde_word(req: https_fn.Request) -> https_fn.Response:
    estudio = req.args.get("estudio", "")
    if req.method != "POST" or not estudio.isdigit():
        return https_fn.Response('{"error": "se usa POST ?estudio=N"}', status=400, content_type="application/json")
    return _respuesta(despachar(_peticion(req, f"/api/estudios/{estudio}/cuestionario/desde-word")))
