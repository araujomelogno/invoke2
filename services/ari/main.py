"""Escucha de ARI (Cloud Run, mínimo de instancias = 1, máximo = 1).

Consumidor único (ADR-010): mantiene el WebSocket de eventos contra Asterisk,
traduce cada evento a hechos en Postgres (traductor.py) y ejecuta la cola de
comandos de telefonía (invoke.comando_telefonia) que escriben la API y el pacer.

Variables: DATABASE_URL, ARI_URL, ARI_USUARIO, ARI_CLAVE, ARI_APP, INVOKE_TRUNK,
INVOKE_CALLER_ID, INVOKE_TRUNK_FORMATOS (C63: alaw,ulaw si no está). Expone /salud en PORT para el health check de Cloud Run.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import logging
import os
import sys
import urllib.parse
import uuid

import httpx
import websockets

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ.setdefault("INVOKE_SERVICIO", "ari")  # C57: application_name de sus conexiones

from invoke import db  # noqa: E402
from invoke.config import config  # noqa: E402
from invoke.servicios import latidos  # noqa: E402

from services.ari.grabaciones import BucketGcs, PbxAri, Pendiente, subir_pendientes  # noqa: E402
from services.ari.traductor import Traductor  # noqa: E402
from services.ari.tronco import VARIABLE as VARIABLE_RTCP  # noqa: E402
from services.ari.tronco import Medidor  # noqa: E402

log = logging.getLogger("invoke.ari")

# C57, R57.1: lo que el latido de ari cuenta del WebSocket con Asterisk.
CONEXION: dict = {"asterisk": False, "desde": None}


def es_llamada(canal: str | None) -> bool:
    """Las llamadas de INVOKE se originan con channelId = llamada_id (un UUID). Los demás
    canales (patas de puesto, snoop, mitades ";2" de los Local) no son llamadas y no se
    buscan en la base (verificado contra Asterisk 20.6 y 22.5: rompían la consulta)."""
    try:
        uuid.UUID(str(canal))
        return True
    except ValueError:
        return False


class PuertoReal:
    """Implementación del puerto del traductor contra Postgres y ARI REST."""

    def __init__(self, cliente: httpx.Client):
        self.http = cliente
        self.puentes: dict[int, str] = {}

    # ── base ──
    def evento(self, tipo, **campos):
        with db.transaccion() as cur:
            db.evento(cur, tipo, **campos)

    def llamada(self, llamada_id):
        if not es_llamada(llamada_id):
            return None
        with db.transaccion() as cur:
            # C108, R108.2: si la versión del diccionario del estudio tiene la 33 lo dice la base, en la misma consulta.
            o = db.uno(cur, """SELECT caso_id, participante_id, estudio_id, datos,
                                      CASE WHEN estudio_id IS NOT NULL
                                           THEN invoke.disposicion_falla_de_red(estudio_id) END AS falla_de_red
                               FROM invoke.evento
                               WHERE llamada_id = %s AND tipo = 'llamada_originada' LIMIT 1""", (llamada_id,))
        if not o:
            return None
        return {"caso_id": o["caso_id"], "participante_id": o["participante_id"], "estudio_id": o["estudio_id"],
                "grabar": o["datos"].get("grabar"), "tipo": o["datos"].get("tipo"), "falla_de_red": o["falla_de_red"]}

    def tomar_participante(self, llamada_id):
        with db.transaccion() as cur:
            # C16: un puesto sin latido no recibe la llamada.
            return db.uno(cur, "SELECT invoke.tomar_participante_para(%s, make_interval(secs => %s)) AS p",
                          (llamada_id, config().sesion_sin_latido_s))["p"]

    def canal_de(self, participante_id):
        with db.transaccion() as cur:
            r = db.uno(cur, "SELECT canal_audio FROM invoke.participante_estado WHERE participante_id = %s", (participante_id,))
        return r and r["canal_audio"]

    def estado_llamada(self, llamada_id):
        """Estado persistido de la llamada (encargo D2): la base es la fuente, no la memoria."""
        if not es_llamada(llamada_id):
            return {}
        with db.transaccion() as cur:
            fila = db.uno(cur, """
                SELECT l.atendida_en IS NOT NULL AS atendida, l.conectada_en IS NOT NULL AS conectada,
                       l.participante_id, l.amd,
                       EXISTS (SELECT 1 FROM invoke.evento a WHERE a.llamada_id = l.llamada_id
                               AND a.tipo = 'llamada_abandonada') AS abandonada
                FROM invoke.llamada l WHERE l.llamada_id = %s""", (llamada_id,))
        return fila or {}

    def tiene_disposicion(self, llamada_id):
        if not es_llamada(llamada_id):
            return False
        with db.transaccion() as cur:
            # Una llamada descartada por el pacer tampoco lleva disposición: no fue un intento.
            return db.uno(cur, "SELECT 1 FROM invoke.evento WHERE llamada_id = %s AND tipo IN ('disposicion_telefono', 'llamada_descartada') LIMIT 1",
                          (llamada_id,)) is not None

    # ── ARI ──
    def _post(self, ruta, **params):
        r = self.http.post(ruta, params=params)
        r.raise_for_status()
        return r.json() if r.content else None

    def responder(self, canal):
        self._post(f"/channels/{canal}/answer")

    def puente_de(self, participante_id):
        if participante_id not in self.puentes:
            bid = f"puesto-{participante_id}"
            r = self.http.post(f"/bridges/{bid}", params={"type": "mixing", "name": bid})
            # 409: el puente ya existe en Asterisk. Pasa cuando este proceso se reinició y el
            # puesto vuelve a conectar su pata: se reusa (sin esto, el puesto quedaba sin
            # audio_conectado hasta reiniciar Asterisk; lo encontró el laboratorio con C8).
            if r.status_code != 409:
                r.raise_for_status()
            self.puentes[participante_id] = bid
        return self.puentes[participante_id]

    def agregar_a_puente(self, puente, canal):
        self._post(f"/bridges/{puente}/addChannel", channel=canal)

    def colgar(self, canal):
        r = self.http.delete(f"/channels/{canal}")
        if r.status_code not in (204, 404):
            r.raise_for_status()

    def reproducir(self, canal, sonido, reproduccion_id):
        try:
            self._post(f"/channels/{canal}/play/{reproduccion_id}", media=f"sound:{sonido}", lang="es")
            return True
        except httpx.HTTPError:
            log.warning("no se pudo reproducir %s en %s", sonido, canal)
            return False

    def continuar_amd(self, canal):
        """Saca la llamada de Stasis hacia el dialplan invoke-amd, que corre AMD() y la
        devuelve a Stasis como "cliente" con el resultado."""
        self._post(f"/channels/{canal}/continue", context="invoke-amd", extension="s", priority=1)

    def grabar(self, puente, nombre):
        self._post(f"/bridges/{puente}/record", name=nombre, format="wav", ifExists="overwrite")


def ejecutar_comando(puerto: PuertoReal, cmd: dict, traductor: Traductor | None = None) -> str:
    """Ejecuta un comando de la cola contra ARI. Devuelve un texto de resultado."""
    cfg = config()
    d = cmd["datos"] or {}
    tipo = cmd["tipo"]
    if tipo == "originar":
        llamada = str(cmd["llamada_id"])
        # Se disca el número que normalizó la base (C9): solo dígitos, sin 0 ni 598. La cadena
        # la arma la base con la plantilla del tipo de número (C17: «cadena», que el disparador
        # del comando copia del evento de la llamada). INVOKE_TRUNK queda solo para un comando
        # encolado antes de la 0021. «numero» es el texto de la muestra y queda para mostrar:
        # con espacios ni siquiera se arma el INVITE.
        if not d.get("numero_normalizado"):
            raise ValueError(f"comando sin numero_normalizado (numero={d.get('numero')!r}): no se disca texto crudo")
        endpoint = d.get("cadena") or cfg.trunk.format(numero=d["numero_normalizado"])
        params = {"endpoint": endpoint, "channelId": llamada, "timeout": d.get("timeout", 30),
                  "formats": cfg.trunk_formatos}
        if cfg.caller_id:
            params["callerId"] = cfg.caller_id
        # Toda llamada se origina hacia la aplicación: así queda suscripta desde que nace y
        # su ChannelDestroyed llega siempre, también si nunca atienden. En power y
        # predictivo entra primero como "amd" y el traductor la manda al dialplan a
        # pasar por AMD() (verificado contra Asterisk 20.6 y 22.5: originada directo al dialplan,
        # su fin nunca llegaba y la llamada quedaba sin terminar ni clasificar).
        # C63 (ADR-004): `formats` fija el orden de la oferta al tronco, alaw primero. Sin él, ARI arma
        # el canal con todos los formatos de audio, ulaw primero, y el INVITE sale «0 8 101» aunque el
        # tronco diga allow=alaw,ulaw y prefer: configured (verificado en laboratorio, DI-171). La
        # prueba de discado de abajo lo pide igual, para que pruebe lo mismo que una llamada.
        rol = "amd" if d.get("amd") else "cliente"
        params.update({"app": cfg.ari_app, "appArgs": f"{rol},{llamada}"})
        r = puerto.http.post("/channels", params=params, json={"variables": {"LLAMADA": llamada}})
        r.raise_for_status()
        if traductor is not None:
            traductor.registrar_originada(llamada)
        return "originada"
    if tipo == "probar":
        # C17, R17.6: prueba de discado de administración. No es una llamada de un caso ni un
        # intento: un canal «prueba-…» hacia la cadena del tipo, que el traductor cuelga apenas
        # atienden y cuyo fin (con la causa) queda como prueba_discado_resultado.
        if not d.get("cadena") or not d.get("prueba"):
            raise ValueError("prueba de discado sin cadena o sin identificador")
        canal = f"prueba-{d['prueba']}"
        params = {"endpoint": d["cadena"], "channelId": canal, "timeout": d.get("timeout", 30),
                  "formats": cfg.trunk_formatos, "app": cfg.ari_app, "appArgs": f"prueba,{d['prueba']}"}
        if cfg.caller_id:
            params["callerId"] = cfg.caller_id
        r = puerto.http.post("/channels", params=params)
        r.raise_for_status()
        return f"originada hacia {d['cadena']}"
    if tipo == "colgar":
        puerto.colgar(d.get("canal") or str(cmd["llamada_id"]))
        return "colgada"
    if tipo == "mudo":
        canal = puerto.canal_de(cmd["participante_id"])
        accion = puerto.http.post if d.get("activar", True) else puerto.http.delete
        accion(f"/channels/{canal}/mute", params={"direction": "in"}).raise_for_status()
        return "mudo" if d.get("activar", True) else "con audio"
    if tipo == "dtmf":
        puerto._post(f"/channels/{cmd['llamada_id']}/dtmf", dtmf=d["digitos"])
        return "dtmf enviado"
    if tipo == "escuchar":
        # Snoop sobre la pata del encuestador (oye a las dos partes); el canal snoop
        # entra a Stasis y el traductor lo suma al puente del supervisor.
        canal_enc = puerto.canal_de(cmd["participante_id"])
        puerto._post(f"/channels/{canal_enc}/snoop", spy="both", whisper="out" if d.get("susurro") else "none",
                     app=cfg.ari_app, appArgs=f"snoop,{d['supervisor_participante']}",
                     snoopId=f"snoop-{cmd['participante_id']}")
        return "escuchando"
    if tipo == "dejar_escuchar":
        puerto.colgar(f"snoop-{cmd['participante_id']}")
        return "escucha terminada"
    raise ValueError(f"comando no soportado: {tipo}")


def tomar_comandos() -> list[dict]:
    with db.transaccion() as cur:
        return db.todos(cur, """
            UPDATE invoke.comando_telefonia SET estado = 'tomado', tomado_en = clock_timestamp()
            WHERE id IN (SELECT id FROM invoke.comando_telefonia WHERE estado = 'pendiente'
                         ORDER BY id LIMIT 20 FOR UPDATE SKIP LOCKED)
            RETURNING *""")


def cerrar_comando(cmd_id: int, ok: bool, resultado: str) -> None:
    with db.transaccion() as cur:
        cur.execute("UPDATE invoke.comando_telefonia SET estado = %s, resultado = %s WHERE id = %s",
                    ("hecho" if ok else "error", resultado[:500], cmd_id))


async def bucle_comandos(puerto: PuertoReal, traductor: Traductor) -> None:
    import psycopg

    cfg = config()
    while True:
        try:
            async with await psycopg.AsyncConnection.connect(cfg.database_url, autocommit=True,
                                                             application_name=db.nombre_aplicacion()) as conn:
                if cfg.rol_db:
                    await conn.execute(f'SET ROLE "{cfg.rol_db}"')
                await conn.execute("LISTEN invoke_comandos")
                while True:
                    for cmd in await asyncio.to_thread(tomar_comandos):
                        try:
                            res = await asyncio.to_thread(ejecutar_comando, puerto, cmd, traductor)
                            await asyncio.to_thread(cerrar_comando, cmd["id"], True, res)
                        except Exception as e:  # noqa: BLE001
                            log.exception("comando %s falló", cmd["id"])
                            await asyncio.to_thread(cerrar_comando, cmd["id"], False, str(e))
                    try:
                        async with asyncio.timeout(2):
                            async for _ in conn.notifies():
                                break
                    except TimeoutError:
                        pass
        except Exception:  # noqa: BLE001
            log.exception("bucle de comandos caído; reintento en 2 s")
            await asyncio.sleep(2)


def ciclo_grabaciones(pbx, bucket, lote: int = 20) -> dict:
    """Un ciclo de subida (encargo H2): pendientes del log → bucket → hecho → borrado del PBX."""
    with db.transaccion() as cur:
        filas = db.todos(cur, """
            SELECT g.llamada_id::text AS llamada_id, COALESCE(e.codigo, 'sin-estudio') AS estudio,
                   COALESCE(g.archivo, 'llamada-' || g.llamada_id) AS archivo, g.ocurrido_en
            FROM invoke.grabacion_pendiente g LEFT JOIN invoke.estudio e ON e.id = g.estudio_id
            ORDER BY g.ocurrido_en LIMIT %s""", (lote,))
    pendientes = [Pendiente(f["llamada_id"], f["estudio"], f["archivo"].removesuffix(".wav"), f["ocurrido_en"])
                  for f in filas]

    def registrar(p: Pendiente, datos: dict) -> None:
        with db.transaccion() as cur:
            db.evento(cur, "grabacion_subida", llamada_id=p.llamada_id, autor="ari",
                      caso_id=(db.uno(cur, "SELECT caso_id FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'",
                                      (p.llamada_id,)) or {}).get("caso_id"), datos=datos)

    return subir_pendientes(pendientes, pbx, bucket, registrar)


async def bucle_grabaciones(puerto: PuertoReal) -> None:
    cfg = config()
    if not cfg.grabaciones_bucket:
        # Sin bucket, las grabaciones se acumulan en el disco del PBX hasta llenarlo.
        log.error("GRABACIONES_BUCKET no está configurado: las grabaciones NO se suben y el disco del PBX se llena")
        return
    bucket = BucketGcs(cfg.grabaciones_bucket)
    pbx = PbxAri(puerto.http)
    while True:
        try:
            r = await asyncio.to_thread(ciclo_grabaciones, pbx, bucket)
            if any(r.values()):
                log.info("grabaciones: %s", r)
        except Exception:  # noqa: BLE001
            log.exception("ciclo de grabaciones falló")
        await asyncio.sleep(20)


async def bucle_eventos(traductor: Traductor) -> None:
    cfg = config()
    base = cfg.ari_url.replace("http", "ws", 1).rstrip("/")
    q = urllib.parse.urlencode({"app": cfg.ari_app, "api_key": f"{cfg.ari_usuario}:{cfg.ari_clave}"})
    url = f"{base}/events?{q}"
    while True:
        try:
            async with websockets.connect(url, ping_interval=20) as ws:
                log.info("conectado a ARI")
                CONEXION.update(asterisk=True, desde=datetime.datetime.now(datetime.timezone.utc).isoformat())
                async for mensaje in ws:
                    ev = json.loads(mensaje)
                    try:
                        await asyncio.to_thread(traductor.manejar, ev)
                    except Exception:  # noqa: BLE001
                        log.exception("evento ARI no procesado: %s", ev.get("type"))
        except Exception:  # noqa: BLE001
            # La alerta «Asterisk se desconecta» (R57.3) cuenta esta línea en el log: no cambiar el texto.
            log.exception("WebSocket ARI caído; reintento en 2 s")
        if CONEXION["asterisk"]:
            CONEXION.update(asterisk=False, desde=datetime.datetime.now(datetime.timezone.utc).isoformat())
        await asyncio.sleep(2)


def endpoint_tronco(cfg) -> tuple[str, str] | None:
    """El endpoint del tronco para preguntarle a ARI su estado: INVOKE_TRUNK_ENDPOINT («PJSIP/trunk»)
    o, si no está, lo que va después de la @ en la plantilla de INVOKE_TRUNK."""
    texto = os.environ.get("INVOKE_TRUNK_ENDPOINT", "")
    if not texto:
        tech, _, resto = cfg.trunk.partition("/")
        recurso = resto.rpartition("@")[2] if "@" in resto else ""
        texto = f"{tech}/{recurso}" if recurso and tech.upper() == "PJSIP" else ""
    tech, _, recurso = texto.partition("/")
    return (tech, recurso) if tech and recurso else None


def latido_ari(puerto: PuertoReal) -> dict:
    datos = dict(CONEXION)
    ep = endpoint_tronco(config())
    if ep and CONEXION["asterisk"]:
        try:
            r = puerto.http.get(f"/endpoints/{urllib.parse.quote(ep[0])}/{urllib.parse.quote(ep[1])}")
            datos["tronco"] = r.json().get("state") if r.status_code == 200 else None
        except Exception:  # noqa: BLE001
            datos["tronco"] = None
    return datos


def evaluar_alerta_red() -> str | None:
    """C108, R108.5: el aviso de caída del tronco. Lo decide la base (`invoke.evaluar_alerta_red`, sobre los eventos
    persistidos, ADR-003): deja el hecho de inicio o el de fin si corresponde y devuelve 'iniciada', 'terminada' o
    None. No pausa el discador: lo decide la supervisión."""
    with db.transaccion() as cur:
        return db.uno(cur, "SELECT invoke.evaluar_alerta_red() AS r")["r"]


async def bucle_latido(puerto: PuertoReal, traductor: Traductor) -> None:
    """C57, R57.1: cada 30 s, si el WebSocket con Asterisk está arriba, desde cuándo y el estado del
    endpoint del tronco según ARI. C108, R108.5: después, con su propio try, evalúa el aviso de caída del tronco
    (sin ari no hay llamadas que medir); si falla, queda en el log y el latido sigue."""
    while True:
        datos = await asyncio.to_thread(latido_ari, puerto)
        datos["llamadas"] = sum(1 for e in list(traductor.llamadas.values()) if e.conectada)
        await asyncio.to_thread(latidos.latir, "ari", datos)
        try:
            r = await asyncio.to_thread(evaluar_alerta_red)
            if r == "iniciada":
                log.warning("aviso de caída del tronco: iniciado")
            elif r == "terminada":
                log.info("aviso de caída del tronco: terminado")
        except Exception:  # noqa: BLE001
            log.exception("no se pudo evaluar el aviso de caída del tronco")
        await asyncio.sleep(30)


def leer_rtcp_canal(puerto: PuertoReal, llamada_id: str) -> str | None:
    try:
        r = puerto.http.get(f"/channels/{llamada_id}/variable", params={"variable": VARIABLE_RTCP})
    except Exception:  # noqa: BLE001
        return None
    return r.json().get("value") if r.status_code == 200 else None


def guardar_tronco(resumenes: dict[str, dict]) -> None:
    with db.transaccion() as cur:
        for lid, r in resumenes.items():
            cur.execute("""INSERT INTO invoke.calidad_tronco (llamada_id, muestras, rx_jitter_ms, rx_perdida_pct, rtt_ms,
                                                              tx_jitter_ms, tx_perdida_pct)
                           VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (llamada_id) DO NOTHING""",
                        (lid, r["muestras"], r["rx_jitter_ms"], r["rx_perdida_pct"], r["rtt_ms"], r["tx_jitter_ms"], r["tx_perdida_pct"]))


async def bucle_tronco(puerto: PuertoReal, traductor: Traductor) -> None:
    """C57, R57.5: cada 10 s, las estadísticas RTCP de cada llamada conectada; al terminar, el resumen."""
    medidor = Medidor()
    while True:
        try:
            conectadas = {lid for lid, e in list(traductor.llamadas.items()) if e.conectada}
            terminadas = await asyncio.to_thread(medidor.tomar, conectadas, lambda lid: leer_rtcp_canal(puerto, lid))
            if terminadas:
                await asyncio.to_thread(guardar_tronco, terminadas)
        except Exception:  # noqa: BLE001
            log.exception("medición del tronco falló")
        await asyncio.sleep(10)


async def salud(puerto_http: int) -> None:
    async def atender(reader, writer):
        await reader.read(1024)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        await writer.drain()
        writer.close()

    servidor = await asyncio.start_server(atender, "0.0.0.0", puerto_http)
    async with servidor:
        await servidor.serve_forever()


def reconstruir_puestos(traductor: Traductor) -> None:
    """Al reiniciar, recupera qué canal es de qué puesto desde la base (no desde Asterisk)."""
    with db.transaccion() as cur:
        for r in db.todos(cur, "SELECT participante_id, canal_audio FROM invoke.participante_estado WHERE canal_audio IS NOT NULL"):
            traductor.puestos[r["canal_audio"]] = r["participante_id"]


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cfg = config()
    cliente = httpx.Client(base_url=cfg.ari_url, auth=(cfg.ari_usuario, cfg.ari_clave), timeout=5)
    puerto = PuertoReal(cliente)
    traductor = Traductor(puerto)
    reconstruir_puestos(traductor)
    await asyncio.gather(bucle_eventos(traductor), bucle_comandos(puerto, traductor), bucle_grabaciones(puerto),
                         bucle_latido(puerto, traductor), bucle_tronco(puerto, traductor), salud(int(os.environ.get("PORT", "8080"))))


if __name__ == "__main__":
    asyncio.run(main())
