"""Gateway de WebSocket de la sala (Cloud Run, mínimo de instancias ≥ 1).

Empuja a los navegadores lo que pasa en la base, sin que pregunten:
  * al encuestador: su caso asignado y su llamada conectada (camino H del PRD:
    pantalla lista en menos de un segundo desde que el respondente atiende),
    timbre, fin de llamada;
  * al supervisor: la foto de la sala y los indicadores del discador.

Fuente: LISTEN invoke_eventos (pg_notify del trigger de eventos). No hay estado
propio: si el proceso reinicia, los navegadores se reconectan y piden la foto.
El espejo a Firebase (ADR-001, excepción) es opcional: INVOKE_ESPEJO_FIREBASE=1.

Protocolo: el cliente abre /sala y manda {"token": "<id token de Firebase>",
"estudio": <id opcional, supervisores>}. Después solo recibe mensajes
{"tipo": ..., ...}. Envía {"tipo": "ping"} para mantener viva la conexión.

C16: el puesto (y la consola con audio de escucha) manda cada 30 s
{"tipo": "latido", "sin_interaccion_s": n}, que se guarda en invoke.latido. Con eso
el pacer cierra las sesiones que se fueron, y la base detecta la inactividad de C99
(invoke.registrar_latido): la pausa automática le llega al puesto como estado_participante.
Un cierre o una pausa que el encuestador no pidió le llega con su motivo, para que la
pantalla diga qué pasó. Al supervisor, el tramo que se abre o se cierra le rehace la foto:
la card muestra lo inactivo de hoy y quién está inactivo ahora (R99.7, R99.8).

C108, R108.5: el aviso de caída del tronco es de todo el sistema (sus hechos no tienen estudio). Cuando empieza o
termina se rehace la foto de todos los supervisores, con o sin estudio elegido, y la foto trae el aviso abierto.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from starlette.applications import Starlette  # noqa: E402
from starlette.responses import PlainTextResponse  # noqa: E402
from starlette.routing import Route, WebSocketRoute  # noqa: E402
from starlette.websockets import WebSocket, WebSocketDisconnect  # noqa: E402

from invoke import db  # noqa: E402
from invoke.auth import uid_de_token, usuario_por_uid  # noqa: E402
from invoke.config import config  # noqa: E402
from invoke.enrutador import ErrorHttp, _serializar  # noqa: E402
from invoke.servicios import latidos, muestra, observabilidad, sesiones, supervision  # noqa: E402

log = logging.getLogger("invoke.sala")

PARA_ENCUESTADOR = {"caso_asignado", "llamada_originada", "llamada_timbrando", "llamada_conectada",
                    "llamada_finalizada", "disposicion_telefono", "audio_conectado", "audio_desconectado",
                    "escucha_iniciada", "escucha_finalizada", "estado_participante", "sesion_finalizada",
                    # C100, R100.6: un recálculo le saca el caso de la pantalla (el puesto mira datos.motivo).
                    "caso_liberado"}
# Avisos que llegan al puesto con los datos del evento (el NOTIFY de la base no los trae).
CON_DATOS = {"sesion_finalizada", "estado_participante", "caso_liberado"}
# C99, R99.7 y R99.8: un tramo inactivo que se abre o se cierra cambia la card aunque el estado no cambie
# (quien ya estaba en pausa, o el tramo que cierra la vuelta al caso), así que también rehace la foto.
PARA_SUPERVISOR = PARA_ENCUESTADOR | {"sesion_iniciada", "disposicion_encuesta",
                                      "llamada_abandonada", "pacer_ajuste", "llamada_descartada",
                                      "inactividad_iniciada", "inactividad_terminada"}
# C108, R108.5: hechos de todo el sistema que cambian la foto de todos los supervisores.
PARA_TODOS = {"alerta_red_iniciada", "alerta_red_terminada"}


class Sala:
    def __init__(self) -> None:
        self.encuestadores: dict[int, set[WebSocket]] = defaultdict(set)
        self.supervisores: dict[WebSocket, int | None] = {}
        self._pendiente_foto: set[int | None] = set()
        self._pendiente_todos = False

    async def enviar(self, ws: WebSocket, datos: dict) -> None:
        try:
            await ws.send_text(json.dumps(datos, default=_serializar, ensure_ascii=False))
        except Exception:  # noqa: BLE001 - el socket se limpia al desconectar
            pass

    async def al_evento(self, aviso: dict) -> None:
        tipo = aviso["tipo"]
        pid = aviso.get("participante_id")
        if pid and tipo in PARA_ENCUESTADOR and self.encuestadores.get(pid):
            mensaje = {"tipo": tipo, **aviso}
            if tipo in ("llamada_conectada", "caso_asignado") and aviso.get("caso_id"):
                # La ficha viaja con el aviso: la estación no hace un segundo viaje.
                mensaje["caso"] = await asyncio.to_thread(self._ficha, aviso["caso_id"])
            if tipo in CON_DATOS and aviso.get("id"):
                mensaje.update(await asyncio.to_thread(self._datos, aviso["id"]))
            for ws in list(self.encuestadores[pid]):
                await self.enviar(ws, mensaje)
        if tipo in PARA_SUPERVISOR and self.supervisores:
            self._pendiente_foto.add(aviso.get("estudio_id"))
        if tipo in PARA_TODOS and self.supervisores:
            self._pendiente_todos = True

    @staticmethod
    def _ficha(caso_id: int) -> dict:
        with db.transaccion() as cur:
            return muestra.ficha_caso(cur, caso_id)

    @staticmethod
    def _datos(evento_id: int) -> dict:
        with db.transaccion() as cur:
            return sesiones.datos_evento(cur, evento_id)

    @staticmethod
    def _latido(participante_id: int, sin_interaccion_s) -> str | None:
        with db.transaccion() as cur:
            r = sesiones.latir(cur, participante_id, sin_interaccion_s)
        if r:
            log.info("participante %s: %s", participante_id, r)
        return r

    @staticmethod
    def _foto(estudio_id: int | None) -> dict:
        with db.transaccion() as cur:
            foto = {"tipo": "sala", "puestos": supervision.sala(cur, estudio_id)}
            # C108, R108.5: el cartel de la sala; quien entra o cambia de estudio también lo ve.
            foto["alerta_red"] = observabilidad.alerta_red(cur)
            if estudio_id:
                foto["discador"] = supervision.indicadores_discador(cur, estudio_id)
                foto["reparto"] = supervision.reparto_del_dia(cur, estudio_id)
            return foto

    def destinatarios(self, cambiados: set, todos: bool = False) -> dict:
        """Encargo M4: solo se recalcula la foto de los estudios que cambiaron. Un
        supervisor sin estudio elegido (None) ve toda la sala y se actualiza siempre.
        Con `todos` (C108, el aviso de caída del tronco), todos los supervisores."""
        por_estudio: dict = defaultdict(list)
        for ws, est in self.supervisores.items():
            if todos or est is None or est in cambiados:
                por_estudio[est].append(ws)
        return por_estudio

    async def difundir_fotos(self) -> None:
        """Como mucho una foto por segundo por estudio: la consola no necesita más."""
        while True:
            await asyncio.sleep(1)
            await self.difundir_pendientes()

    async def difundir_pendientes(self) -> None:
        """Las fotos de lo que cambió desde la vuelta anterior, a quienes corresponde."""
        if not self._pendiente_foto and not self._pendiente_todos:
            return
        cambiados = set(self._pendiente_foto)
        todos = self._pendiente_todos
        self._pendiente_foto.clear()
        self._pendiente_todos = False
        por_estudio = self.destinatarios(cambiados, todos)
        for est, sockets in por_estudio.items():
            try:
                foto = await asyncio.to_thread(self._foto, est)
            except Exception:  # noqa: BLE001
                log.exception("no se pudo armar la foto de la sala")
                continue
            for ws in sockets:
                await self.enviar(ws, foto)


sala = Sala()


async def escuchar_base() -> None:
    import psycopg

    cfg = config()
    while True:
        try:
            async with await psycopg.AsyncConnection.connect(cfg.database_url, autocommit=True,
                                                             application_name=db.nombre_aplicacion()) as conn:
                await conn.execute("LISTEN invoke_eventos")
                log.info("escuchando invoke_eventos")
                async for n in conn.notifies():
                    try:
                        aviso = json.loads(n.payload)
                        await sala.al_evento(aviso)
                        if cfg.espejo_firebase and aviso.get("participante_id"):
                            asyncio.create_task(asyncio.to_thread(espejar_firebase, aviso))
                    except Exception:  # noqa: BLE001
                        log.exception("aviso no procesado")
        except Exception:  # noqa: BLE001
            log.exception("LISTEN caído; reintento en 2 s")
            await asyncio.sleep(2)


def espejar_firebase(aviso: dict) -> None:
    """Pinta presencia en Firestore. Nunca es fuente de verdad (ADR-001)."""
    from firebase_admin import firestore

    from invoke.auth import _firebase

    _firebase()
    with db.transaccion() as cur:
        pe = db.uno(cur, "SELECT estado, estudio_id, desde, caso_id FROM invoke.participante_estado WHERE participante_id = %s",
                    (aviso["participante_id"],))
    if pe:
        firestore.client().collection("presencia").document(str(aviso["participante_id"])).set(
            {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in pe.items()})


async def ws_sala(ws: WebSocket) -> None:
    await ws.accept()
    try:
        hola = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10))
        if config().auth_dev and hola.get("dev_uid"):
            uid = hola["dev_uid"]
        else:
            uid = await asyncio.to_thread(uid_de_token, hola.get("token", ""))
        usuario = await asyncio.to_thread(usuario_por_uid, uid)
    except (ErrorHttp, ValueError, asyncio.TimeoutError, KeyError):
        await ws.close(code=4401)
        return
    es_supervisor = usuario.tiene("supervisor", "administrador") and hola.get("rol") == "supervisor"
    if es_supervisor:
        sala.supervisores[ws] = hola.get("estudio")
        await sala.enviar(ws, await asyncio.to_thread(sala._foto, hola.get("estudio")))
    elif usuario.participante_id:
        sala.encuestadores[usuario.participante_id].add(ws)
    await sala.enviar(ws, {"tipo": "bienvenida", "participante_id": usuario.participante_id, "supervisor": es_supervisor})
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if msg.get("tipo") == "ping":
                await sala.enviar(ws, {"tipo": "pong"})
            elif msg.get("tipo") == "latido" and usuario.participante_id:
                try:
                    await asyncio.to_thread(sala._latido, usuario.participante_id, msg.get("sin_interaccion_s"))
                except Exception:  # noqa: BLE001 - un latido perdido no corta la conexión
                    log.exception("latido no registrado")
            elif msg.get("tipo") == "estudio" and es_supervisor:
                sala.supervisores[ws] = msg.get("estudio")
                await sala.enviar(ws, await asyncio.to_thread(sala._foto, msg.get("estudio")))
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        sala.supervisores.pop(ws, None)
        if usuario.participante_id:
            sala.encuestadores[usuario.participante_id].discard(ws)


async def salud(_request):
    return PlainTextResponse("ok")


async def latir() -> None:
    """C57, R57.1: cada 30 s, por instancia, con cuántos puestos y supervisores tiene conectados."""
    while True:
        datos = {"puestos": sum(1 for v in sala.encuestadores.values() if v), "supervisores": len(sala.supervisores)}
        await asyncio.to_thread(latidos.latir, "sala", datos)
        await asyncio.sleep(30)


@contextlib.asynccontextmanager
async def ciclo_de_vida(_app):
    tareas = [asyncio.create_task(escuchar_base()), asyncio.create_task(sala.difundir_fotos())]
    if os.environ.get("INVOKE_SERVICIO") == "sala":   # en el servidor local de desarrollo no late
        tareas.append(asyncio.create_task(latir()))
    yield
    for t in tareas:
        t.cancel()


app = Starlette(routes=[Route("/salud", salud), WebSocketRoute("/sala", ws_sala)], lifespan=ciclo_de_vida)

if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
