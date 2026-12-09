"""Prueba de punta a punta contra un Asterisk real (PBX de laboratorio).

Recorre los flujos de telefonía con el servicio `services/ari` corriendo de verdad:
pata permanente del puesto, preview con humano (timbre, atención, puente,
grabación, escucha del supervisor, corte y clasificación), ocupado, no contesta,
número inexistente, power con humano, power sin encuestadores (abandono),
contestador (AMD) y subida de la grabación.

Como en producción, la base del laboratorio exige TLS y Asterisk llega a ella en
claro por un proxy local que pone el TLS (en la VM, el Cloud SQL Auth Proxy; acá,
scripts/proxy_tls_laboratorio.py). Las dos primeras comprobaciones lo verifican: un
laboratorio contra una base sin TLS no habría detectado C2 del primer despliegue.

La PSTN y el navegador se simulan con canales Local
(infra/asterisk/laboratorio/extensions_laboratorio.conf), así que no hace falta
trunk ni WebRTC. Lo que esta prueba NO cubre: el audio real del navegador
(SIP.js, ICE, TURN, códec negociado) y el trunk del proveedor; eso se verifica
con un puesto real (docs/despliegue.md, paso 14).

Segunda tanda de correcciones del despliegue:
- C8: el dialplan de [invoke-puesto] tiene que existir para puestos de uno, dos y tres
  dígitos, y rechazar con Hangup(21) a quien marca una sala ajena. La base del
  laboratorio tiene que ser nueva, para que la encuestadora sea el puesto 1.
- C9: la muestra trae los números como los escribe un cliente (espacios, +598, 00598)
  y la red simulada solo atiende en E.164: si el discado no usa el número normalizado
  con el +598 de la plantilla, ninguna llamada llega a destino.
- C10: una recarga del PBX no deja ningún ERROR en el log.
C17 (tipos de número): la cadena de discado sale de la plantilla del tipo, no de INVOKE_TRUNK.
La prueba copia INVOKE_TRUNK a las plantillas de fijos y celulares (y la misma sin el +598 a
los demás tipos), con autor, como hace la guía de despliegue. Prueba de discado de
administración: un celular que atiende y un corto que la red simulada no conoce.
Para leer el log, la prueba agrega un canal de log temporal (invoke-lab.log) por la CLI
y lo lee con `cat` por el mismo camino que la CLI (en el contenedor, con docker exec).

Requisitos: Asterisk con la configuración de infra/asterisk + el archivo de
laboratorio, `services/ari/main.py` corriendo con INVOKE_TRUNK=Local/+598{numero}@invoke-lab-pstn,
y las mismas variables de entorno (DATABASE_URL, ARI_URL, ARI_USUARIO, ARI_CLAVE).
Opcionales: LAB_ASTERISK_CLI (cómo llegar a la CLI de Asterisk; por defecto
`asterisk`) y LAB_REINICIO_ARI (comando que reinicia el servicio ari).

    python scripts/probar_pbx.py
"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import time
import uuid

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import httpx  # noqa: E402

from invoke import db  # noqa: E402
from invoke.config import config  # noqa: E402
from invoke.enrutador import Usuario  # noqa: E402
from invoke.servicios import estacion, muestra, supervision, telefonia  # noqa: E402

CUESTIONARIO = {"formato": 1, "id": "lab", "nombre": "Laboratorio", "bloques": [{"id": "B", "pantallas": [
    {"id": "S1", "preguntas": [{"id": "P1", "tipo": "simple", "texto": "¿Sí o no?",
                                "opciones": [{"codigo": "1", "texto": "Sí"}, {"codigo": "2", "texto": "No"}]}]}]}]}

# Como los escribe un cliente (C9). La red simulada atiende en +59899000001 a +59899000004.
HUMANO, OCUPADO, NO_CONTESTA, CONTESTADOR, INEXISTENTE = (
    "099 000 001", "+598 99 000 002", "0059899000003", "099000004", "099 009 999")
LOG_LAB = "/var/log/asterisk/invoke-lab.log"   # temporal, con VERBOSE; `core reload` lo quita
LOG_PBX = "/var/log/asterisk/messages.log"    # el del paquete: NOTICE, WARNING y ERROR

resultados: list[tuple[str, bool, str]] = []


def ari() -> httpx.Client:
    c = config()
    return httpx.Client(base_url=c.ari_url, auth=(c.ari_usuario, c.ari_clave), timeout=10)


def esperar(sql: str, params: tuple, segundos: float = 20) -> dict | None:
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        with db.transaccion() as cur:
            fila = db.uno(cur, sql, params)
        if fila:
            return fila
        time.sleep(0.3)
    return None


def evento(tipo: str, llamada: str | None = None, participante: int | None = None, segundos: float = 20) -> dict | None:
    if llamada:
        return esperar("SELECT * FROM invoke.evento WHERE tipo = %s AND llamada_id = %s ORDER BY id LIMIT 1",
                       (tipo, llamada), segundos)
    return esperar("SELECT * FROM invoke.evento WHERE tipo = %s AND participante_id = %s ORDER BY id DESC LIMIT 1",
                   (tipo, participante), segundos)


def comprobar(nombre: str, ok: bool, detalle: str = "") -> bool:
    resultados.append((nombre, ok, detalle))
    print(f"{'OK ' if ok else 'MAL'}  {nombre}{(' — ' + detalle) if detalle else ''}", flush=True)
    return ok


def usuario(nombre: str, roles: list[str]) -> Usuario:
    uid = f"lab-{uuid.uuid4().hex[:8]}"
    with db.transaccion() as cur:
        cur.execute("INSERT INTO invoke.usuario (uid, email, nombre, roles) VALUES (%s, %s, %s, %s)",
                    (uid, f"{uid}@lab.invoke", nombre, roles))
        pid = db.uno(cur, """INSERT INTO invoke.participante (tipo, usuario_uid, nombre) VALUES ('encuestador_webrtc', %s, %s)
                             RETURNING id""", (uid, nombre))["id"]
    return Usuario(uid, f"{uid}@lab.invoke", nombre, roles, pid)


def estudio(modo: str, numeros: list[str], encuestadores: list[Usuario]) -> dict:
    codigo = f"LAB-{uuid.uuid4().hex[:6]}"
    with db.transaccion() as cur:
        e = db.uno(cur, """INSERT INTO invoke.estudio (codigo, nombre, modo_discado, es_estudio, n_inicial, ajuste_automatico)
                           VALUES (%s, %s, %s, false, 1, false) RETURNING *""", (codigo, "Laboratorio PBX", modo))
        cur.execute("DELETE FROM invoke.franja WHERE estudio_id = %s", (e["id"],))
        cur.execute("INSERT INTO invoke.franja VALUES (%s, 'todo', '00:00', '23:59:59')", (e["id"],))
        cur.execute("""INSERT INTO invoke.cuestionario (estudio_id, version, definicion, publicado_en)
                       VALUES (%s, 1, %s, now())""", (e["id"], db.Jsonb(CUESTIONARIO)))
        cur.execute("UPDATE invoke.estudio SET estado = 'activo' WHERE id = %s", (e["id"],))
        # Por la carga de muestra real: la que normaliza y rechaza lo que no se puede discar.
        csv = "telefono;identificador\n" + "".join(f"{n};{n}\n" for n in numeros)
        r = muestra.cargar_guia(cur, e["id"], "lab", csv, "lab", semilla=1)
        assert r["casos"] == len(numeros), r
        for u in encuestadores:
            cur.execute("INSERT INTO invoke.estudio_usuario VALUES (%s, %s)", (e["id"], u.uid))
    return e


def conectar_puesto(u: Usuario, e: dict, disponible: bool = True) -> bool:
    """Inicia sesión (rota la credencial SIP en realtime) y levanta la pata permanente."""
    with db.transaccion() as cur:
        estacion.iniciar_sesion(cur, u, e["id"])
    # La credencial que escribió la API tiene que ser visible para Asterisk (realtime),
    # con los códecs que corresponden al puesto (D1 + H4). Se mira por la CLI del PBX.
    cli = cli_asterisk(f"pjsip show endpoint p{u.participante_id}")
    if cli is not None:
        esperado = "(opus|alaw|ulaw)" if u.nombre.endswith("Opus") else "(alaw|ulaw)"
        allow = next((l.split(":", 1)[1].strip() for l in cli.splitlines() if l.strip().startswith("allow ")), "")
        comprobar(f"realtime: Asterisk carga el puesto p{u.participante_id} con códecs {esperado}",
                  f"Endpoint:  p{u.participante_id}" in cli and allow == esperado, f"allow={allow or '—'}")
    with ari() as a:
        a.post("/channels", params={"endpoint": "Local/espera@invoke-lab-puesto", "app": "invoke",
                                    "appArgs": f"puesto,{u.participante_id}"}).raise_for_status()
    ok = esperar("SELECT 1 FROM invoke.participante_estado WHERE participante_id = %s AND canal_audio IS NOT NULL",
                 (u.participante_id,), 10) is not None
    comprobar(f"pata permanente de {u.nombre} conectada (audio_conectado)", ok)
    if disponible:
        with db.transaccion() as cur:
            estacion.cambiar_estado(cur, u, "disponible")
    return ok


def cli_asterisk(comando: str) -> str | None:
    """Salida de la CLI de Asterisk; None si no hay cómo llegar a ella.

    LAB_ASTERISK_CLI dice cómo invocarla: por defecto `asterisk` (el script corre en
    el PBX); con el PBX en un contenedor, `docker exec invoke-pbx-lab asterisk`."""
    import os
    import shlex
    import shutil
    import subprocess

    base = shlex.split(os.environ.get("LAB_ASTERISK_CLI", "asterisk"))
    if not shutil.which(base[0]):
        return None
    return subprocess.run([*base, "-rx", comando], capture_output=True, text=True, timeout=10).stdout


def abrir_log() -> int | None:
    """Canal de log temporal con VERBOSE (el messages.log del PBX no lo tiene). Devuelve
    cuántas líneas tiene ya, para leer solo lo nuevo; None si no hay CLI."""
    if cli_asterisk(f"logger add channel {LOG_LAB.rsplit('/', 1)[1]} verbose,notice,warning,error") is None:
        return None
    cli_asterisk("core set verbose 3")
    return len(leer_log() or [])


def leer_log(desde: int = 0, archivo: str = LOG_LAB) -> list[str] | None:
    """Líneas de un log del PBX, con `cat` por el mismo camino que la CLI."""
    import os
    import shlex
    import subprocess

    base = shlex.split(os.environ.get("LAB_ASTERISK_CLI", "asterisk"))[:-1]
    r = subprocess.run([*base, "cat", archivo], capture_output=True, text=True, timeout=10, check=False)
    return r.stdout.splitlines()[desde:] if r.returncode == 0 else None


def dialplan_de_puestos(enc: Usuario) -> None:
    """C8: _sala-X. rechazaba a los puestos 1 a 9. Se mira el dialplan cargado, no el archivo."""
    for puesto in ("1", "12", "123"):
        salida = cli_asterisk(f"dialplan show sala-{puesto}@invoke-puesto") or ""
        comprobar(f"dialplan: sala-{puesto}@invoke-puesto existe (puesto de {len(puesto)} dígito{'s' if len(puesto) > 1 else ''})",
                  "'_sala-.' =>" in salida and "Stasis(invoke,puesto," in salida,
                  "" if "'_sala-.'" in salida else salida.strip().splitlines()[-1] if salida.strip() else "sin salida")
    desde = len(leer_log() or [])
    # Un canal Local no tiene endpoint PJSIP: como un p7 que marca sala-9, tiene que caer en el rechazo.
    cli_asterisk("channel originate Local/sala-9@invoke-puesto application Wait 1")
    time.sleep(2)
    nuevas = [l for l in (leer_log(desde) or []) if "@invoke-puesto:" in l and "sala-9" in l]
    comprobar("dialplan: quien no es p9 y marca sala-9 cae en Hangup(21), sin entrar a Stasis",
              any('Hangup("' in l and '"21")' in l for l in nuevas) and not any("Stasis(" in l for l in nuevas),
              f"{len(nuevas)} pasos en el log")
    # La pata del laboratorio entra a Stasis por ARI, sin pasar por [invoke-puesto] (un Local no
    # tiene CHANNEL(endpoint)); el camino con un endpoint PJSIP real se verifica en el paso 14.
    comprobar(f"la encuestadora es un puesto de un dígito (p{enc.participante_id})", enc.participante_id < 10,
              "" if enc.participante_id < 10 else "la base del laboratorio no es nueva: recreala (apéndice A)")


def recarga_sin_errores() -> None:
    """C10: Asterisk consulta columnas de ps_aors en un WHERE (al enumerar contactos busca
    los AOR con `contact != ''`); si falta una, la consulta entera falla con un ERROR.
    Se lee el messages.log del PBX, que sobrevive a la recarga (el canal temporal no)."""
    log = leer_log(archivo=LOG_PBX)
    if log is None:
        comprobar("una recarga del PBX no deja ningún ERROR en el log", False, f"no se pudo leer {LOG_PBX}")
        return
    cli_asterisk("core reload")
    time.sleep(3)
    for comando in ("pjsip show aors", "pjsip show contacts", "pjsip show endpoints", "pjsip show auths"):
        cli_asterisk(comando)
    time.sleep(2)
    errores = [l for l in (leer_log(len(log), LOG_PBX) or []) if "ERROR[" in l]
    comprobar("una recarga y `pjsip show aors|contacts|endpoints|auths` no dejan ningún ERROR en el log",
              not errores, next((l for l in errores if "because" in l), errores[0]).split("] ", 1)[-1][:160] if errores else "")
    abrir_log()  # la recarga se llevó el canal temporal


def discado_normalizado(ll: str, numero: str, esperado: str, desde: int) -> None:
    """C9: el número de la muestra sale al trunk normalizado y con el +598 de la plantilla."""
    with db.transaccion() as cur:
        datos = db.uno(cur, "SELECT datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'", (ll,))["datos"]
    # C17: la cadena la arma la base con la plantilla del tipo y queda en el evento.
    destino = datos.get("cadena") or ""
    log = leer_log(desde) or []
    llego = any(f"Executing [{esperado}@invoke-lab-pstn:1]" in l for l in log)
    comprobar(f"discado: «{numero}» de la muestra sale como {esperado}",
              datos["numero"] == numero and " " not in destino and f"/{esperado}@" in destino and llego,
              f"destino {destino}{'' if llego else ', no llegó a la red simulada'}")


def plantillas_de_laboratorio() -> None:
    """C17: lo que hace la guía de despliegue con el INVOKE_TRUNK que tenía ari, acá con el del
    laboratorio: fijos y celulares con esa plantilla; los demás tipos, la misma sin el +598."""
    trunk = config().trunk
    with db.transaccion() as cur:
        cur.execute("SELECT set_config('invoke.autor', 'probar_pbx', true)")
        cur.execute("UPDATE invoke.tipo_numero SET plantilla = %s WHERE clave IN ('fijo', 'celular')", (trunk,))
        cur.execute("UPDATE invoke.tipo_numero SET plantilla = %s WHERE clave NOT IN ('fijo', 'celular')",
                    (trunk.replace("+598{numero}", "{numero}"),))
        filas = db.todos(cur, "SELECT clave, plantilla FROM invoke.tipo_numero ORDER BY orden")
    comprobar("plantillas de discado por tipo, con autor (C17)", all("{numero}" in f["plantilla"] for f in filas),
              ", ".join(f"{f['clave']}={f['plantilla']}" for f in filas))


def prueba_de_discado(admin: Usuario) -> None:
    """C17, R17.6: la prueba de administración origina desde el PBX y dice cómo terminó."""
    for numero, atiende in ((HUMANO, True), ("1930", False)):
        with db.transaccion() as cur:
            p = telefonia.probar(cur, admin, {"numero": numero})
        fin = esperar("""SELECT datos FROM invoke.evento WHERE tipo = 'prueba_discado_resultado'
                         AND datos ->> 'prueba' = %s""", (p["prueba"],), 30)
        d = (fin or {}).get("datos") or {}
        comprobar(f"prueba de discado a {numero} ({p['cadena']}): {'atiende' if atiende else 'no atiende'}",
                  fin is not None and d.get("atendio") is atiende,
                  f"causa {d.get('causa')} ({d.get('causa_texto')})" if fin else "sin resultado")
    with db.transaccion() as cur:
        try:
            telefonia.probar(cur, admin, {"numero": "911"})
            salio = True
        except Exception:  # noqa: BLE001
            salio = False
    comprobar("prueba de discado al 911: la base no la deja salir", not salio)


def base_como_produccion() -> None:
    """La base exige TLS (Cloud SQL con ENCRYPTED_ONLY) y Asterisk entra por el proxy local."""
    import psycopg

    try:
        psycopg.connect(config().database_url, sslmode="disable", connect_timeout=5).close()
        rechazada, detalle = False, "la base aceptó una conexión sin cifrar"
    except psycopg.OperationalError as e:
        rechazada, detalle = "no encryption" in str(e), str(e).strip().splitlines()[-1]
    comprobar("la base exige TLS: rechaza una conexión sin cifrar (como Cloud SQL)", rechazada,
              "" if rechazada else detalle)
    estado = cli_asterisk("realtime show pgsql status")
    if estado is not None:
        comprobar("Asterisk conectado a la base por el proxy local (127.0.0.1)",
                  "Connected to" in estado and "@127.0.0.1" in estado, estado.strip())


def llamar_preview(u: Usuario) -> tuple[dict, str]:
    with db.transaccion() as cur:
        caso = estacion.siguiente_caso(cur, u)
        r = estacion.llamar(cur, u, {"caso_id": caso["id"], "telefono_id": caso["telefonos"][0]["id"]})
    return caso, r["llamada_id"]


def disposicion(llamada: str, segundos: float = 45) -> int | None:
    d = evento("disposicion_telefono", llamada, segundos=segundos)
    return d and d["datos"]["codigo"]


# ───────────────────────────────── escenarios ─────────────────────────────────

def preview_humano_con_escucha_y_grabacion(enc: Usuario, sup: Usuario) -> None:
    e = estudio("preview", [HUMANO], [enc])
    conectar_puesto(enc, e)
    desde = len(leer_log() or [])
    caso, ll = llamar_preview(enc)
    comprobar("preview: el sistema origina", evento("llamada_originada", ll) is not None)
    comprobar("preview: «timbrando» llega (D3)", evento("llamada_timbrando", ll, segundos=10) is not None)
    comprobar("preview: el respondente atiende", evento("llamada_atendida", ll) is not None)
    con = evento("llamada_conectada", ll)
    comprobar("preview: se puentea con el puesto", con is not None and con["participante_id"] == enc.participante_id)
    discado_normalizado(ll, HUMANO, "+59899000001", desde)
    with ari() as a:
        puente = a.get(f"/bridges/puesto-{enc.participante_id}").json()
    comprobar("el puente del puesto tiene la pata del puesto y la del respondente", len(puente.get("channels", [])) == 2,
              f"canales: {len(puente.get('channels', []))}")
    # Escucha del supervisor
    conectar_puesto(sup, e, disponible=False)
    with db.transaccion() as cur:
        supervision.escuchar(cur, sup, enc.participante_id)
    snoop = esperar("SELECT 1 FROM invoke.comando_telefonia WHERE tipo = 'escuchar' AND estado = 'hecho' AND participante_id = %s",
                    (enc.participante_id,), 10)
    with ari() as a:
        canales = a.get(f"/bridges/puesto-{sup.participante_id}").json().get("channels", [])
    comprobar("escucha: el canal snoop entra al puente del supervisor",
              snoop is not None and f"snoop-{enc.participante_id}" in canales, f"canales del supervisor: {canales}")
    with db.transaccion() as cur:
        supervision.dejar_de_escuchar(cur, sup, enc.participante_id)
    time.sleep(1)
    # Corte y clasificación
    with db.transaccion() as cur:
        estacion.comando(cur, enc, "colgar")
    comprobar("colgar: la llamada termina", evento("llamada_finalizada", ll) is not None)
    time.sleep(1)
    with db.transaccion() as cur:
        auto = db.uno(cur, "SELECT 1 FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_telefono'", (ll,))
    comprobar("una llamada conectada no recibe disposición automática (la pone el encuestador)", auto is None)
    with db.transaccion() as cur:
        estacion.finalizar(cur, enc, {"caso_id": caso["id"], "llamada_id": ll, "disposicion_telefono": 4,
                                      "disposicion_encuesta": 4})
        estado = db.uno(cur, "SELECT estado FROM invoke.caso_estado WHERE caso_id = %s", (caso["id"],))["estado"]
    comprobar("clasificar: Contesta + Rechazada cierra el caso", estado == "cerrado")
    # Grabación: registrada por RecordingFinished y subida al bucket (doble local)
    g = evento("grabacion", ll, segundos=10)
    comprobar("grabación: Asterisk la termina y queda registrada", g is not None)
    if g:
        from services.ari.grabaciones import PbxAri
        from services.ari.main import ciclo_grabaciones

        class BucketLocal:
            nombre = "laboratorio"

            def __init__(self):
                self.dir = pathlib.Path(tempfile.mkdtemp())

            def subir(self, objeto, datos, md5):
                destino = self.dir / objeto
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(datos)

        bucket = BucketLocal()
        with ari() as a:
            r = ciclo_grabaciones(PbxAri(a), bucket)
            subida = esperar("SELECT * FROM invoke.grabacion_en_bucket WHERE llamada_id = %s", (ll,), 5)
            sigue = a.get(f"/recordings/stored/llamada-{ll}").status_code
        archivo = next(bucket.dir.rglob("*.wav"), None)
        comprobar("grabación: se baja por ARI, se sube y se borra del PBX",
                  r["subidas"] >= 1 and subida is not None and sigue == 404 and archivo is not None and archivo.stat().st_size > 44,
                  f"{r}, bytes={archivo.stat().st_size if archivo else 0}, en PBX: HTTP {sigue}")


def preview_sin_respuesta(enc: Usuario, numero: str, esperado: int, nombre: str) -> None:
    e = estudio("preview", [numero], [enc])
    conectar_puesto(enc, e)
    _caso, ll = llamar_preview(enc)
    codigo = disposicion(ll)
    comprobar(f"{nombre}: disposición automática {esperado}", codigo == esperado, f"obtenida {codigo}")


def clasificar_sin_llamada(enc: Usuario) -> None:
    """C11: sin llamada no hay intento. Clasificar se rechaza con 400 sin escribir nada, y
    «teléfono no discable» devuelve el caso empujado unas horas y listado para la coordinación."""
    from invoke.enrutador import ErrorHttp

    e = estudio("preview", [HUMANO, OCUPADO], [enc])
    conectar_puesto(enc, e)
    with db.transaccion() as cur:
        caso = estacion.siguiente_caso(cur, enc)
        antes = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s", (caso["id"],))["n"]
    try:
        with db.transaccion() as cur:
            estacion.finalizar(cur, enc, {"caso_id": caso["id"], "disposicion_telefono": 6})
        estado = None
    except ErrorHttp as err:
        estado = err.estado
    with db.transaccion() as cur:
        despues = db.uno(cur, "SELECT count(*) AS n FROM invoke.evento WHERE caso_id = %s", (caso["id"],))["n"]
        ce = db.uno(cur, "SELECT * FROM invoke.caso_estado WHERE caso_id = %s", (caso["id"],))
    comprobar("clasificar sin llamada: 400 y ningún evento (C11)",
              estado == 400 and despues == antes and ce["asignado_a"] == enc.participante_id,
              f"estado={estado}, eventos {antes}→{despues}")
    with db.transaccion() as cur:
        estacion.saltar_caso(cur, enc, caso["id"], estacion.NO_DISCABLE, "laboratorio")
        ce = db.uno(cur, """SELECT ce.intentos, ce.disponible_desde > clock_timestamp() + interval '3 hours' AS empujado
                            FROM invoke.caso_estado ce WHERE caso_id = %s""", (caso["id"],))
        listado = [f["caso_id"] for f in supervision.no_discables(cur, e["id"])]
        otro = estacion.siguiente_caso(cur, enc)
    comprobar("teléfono no discable: empujado, sin intento, en la lista y el pedido trae otro caso",
              ce["empujado"] and ce["intentos"] == 0 and listado == [caso["id"]] and otro and otro["id"] != caso["id"],
              f"{dict(ce)}, lista={listado}")
    with db.transaccion() as cur:
        estacion.saltar_caso(cur, enc, otro["id"], "fin de la prueba")


def power(enc: Usuario, numero: str, con_agente: bool, nombre: str, esperado: str) -> None:
    from services.pacer import main as pacer

    e = estudio("power", [numero], [enc])
    conectar_puesto(enc, e, disponible=con_agente)
    with db.transaccion() as cur:
        est = db.uno(cur, "SELECT * FROM invoke.estudio WHERE id = %s", (e["id"],))
    if not con_agente:
        # Sin nadie disponible el pacer no origina: se fuerza una reserva para probar el abandono.
        with db.transaccion() as cur:
            r = db.uno(cur, "SELECT * FROM invoke.reservar_casos_pacer(%s, 1)", (e["id"],))
            cur.execute("""INSERT INTO invoke.comando_telefonia (tipo, llamada_id, datos, autor) VALUES ('originar', %s, %s, 'lab')""",
                        (r["llamada_id"], db.Jsonb({"numero": r["numero"], "numero_normalizado": r["numero_normalizado"],
                                                    "amd": True, "timeout": 25})))
        ll = str(r["llamada_id"])
    else:
        pacer.ciclo_estudio(est)
        with db.transaccion() as cur:
            ll = str(db.uno(cur, "SELECT llamada_id FROM invoke.evento WHERE estudio_id = %s AND tipo = 'llamada_originada'",
                            (e["id"],))["llamada_id"])
    amd = evento("amd_resultado", ll, segundos=25)
    detalle = f"AMD={amd and amd['datos']['resultado']}"
    if esperado == "conectada":
        con = evento("llamada_conectada", ll, segundos=10)
        comprobar(f"{nombre}: atiende un humano y se conecta al encuestador disponible",
                  con is not None and con["participante_id"] == enc.participante_id, detalle)
        with ari() as a:
            a.delete(f"/channels/{ll}")
        comprobar(f"{nombre}: al cortar, el encuestador queda clasificando (D2: participante desde la base)",
                  esperar("SELECT 1 FROM invoke.participante_estado WHERE participante_id = %s AND estado = 'clasificando'",
                          (enc.participante_id,), 10) is not None)
        # Como en un turno real: el encuestador clasifica antes de seguir.
        with db.transaccion() as cur:
            caso = db.uno(cur, "SELECT caso_id FROM invoke.evento WHERE llamada_id = %s AND tipo = 'llamada_originada'", (ll,))
            estacion.finalizar(cur, enc, {"caso_id": caso["caso_id"], "llamada_id": ll, "disposicion_telefono": 4,
                                          "disposicion_encuesta": 4})
    else:
        codigo = disposicion(ll)
        comprobar(f"{nombre}: disposición {esperado}", str(codigo) == esperado, f"{detalle}, obtenida {codigo}")
        if esperado == "30":
            with db.transaccion() as cur:
                t = db.uno(cur, """SELECT EXTRACT(epoch FROM f.ocurrido_en - a.ocurrido_en) AS s
                                   FROM invoke.evento a JOIN invoke.evento f ON f.llamada_id = a.llamada_id
                                   WHERE a.llamada_id = %s AND a.tipo = 'llamada_abandonada' AND f.tipo = 'llamada_finalizada'""",
                           (ll,))
            comprobar(f"{nombre}: el mensaje de disculpas se escucha antes de cortar",
                      t is not None and float(t["s"]) >= 0.5, f"{t and round(float(t['s']), 2)} s entre abandono y corte")


def reinicio_con_llamada_en_curso(enc: Usuario) -> None:
    """D2 contra Asterisk: el servicio ari se reinicia con una llamada conectada; al
    cortar, no se inventa un no-contacto y el encuestador queda clasificando."""
    import os
    import subprocess

    comando = os.environ.get("LAB_REINICIO_ARI")
    if not comando:
        print("—    reinicio de ari con llamada en curso: se saltea (definí LAB_REINICIO_ARI)", flush=True)
        return
    e = estudio("preview", [HUMANO], [enc])
    conectar_puesto(enc, e)
    _caso, ll = llamar_preview(enc)
    comprobar("reinicio: la llamada está conectada antes de reiniciar", evento("llamada_conectada", ll) is not None)
    subprocess.run(comando, shell=True, check=True)
    time.sleep(5)
    with ari() as a:
        a.delete(f"/channels/{ll}")
    fin = evento("llamada_finalizada", ll, segundos=15)
    time.sleep(1)
    with db.transaccion() as cur:
        auto = db.uno(cur, "SELECT datos FROM invoke.evento WHERE llamada_id = %s AND tipo = 'disposicion_telefono'", (ll,))
    comprobar("reinicio: el fin de la llamada se registra con el ari nuevo", fin is not None)
    comprobar("reinicio: no se inventa una disposición de no-contacto (D2)", auto is None, f"disposición: {auto}")
    comprobar("reinicio: el encuestador queda clasificando",
              esperar("SELECT 1 FROM invoke.participante_estado WHERE participante_id = %s AND estado = 'clasificando'",
                      (enc.participante_id,), 10) is not None)


def main() -> None:
    print(f"Asterisk: {config().ari_url} · trunk: {config().trunk}\n", flush=True)
    base_como_produccion()
    plantillas_de_laboratorio()
    # La primera en crearse: en una base nueva es el participante 1 (C8).
    enc, sup = usuario("Encuestadora lab", ["encuestador"]), usuario("Supervisor lab", ["supervisor"])
    if abrir_log() is not None:
        dialplan_de_puestos(enc)
        recarga_sin_errores()
    con_opus = usuario("Encuestador con Opus", ["encuestador"])
    with db.transaccion() as cur:
        cur.execute("UPDATE invoke.participante SET opus_habilitado = true WHERE id = %s", (con_opus.participante_id,))
    if cli_asterisk("pjsip show endpoint trunk") is not None:
        comprobar("el trunk de pjsip.conf carga junto con los puestos de realtime",
                  "Endpoint:  trunk" in cli_asterisk("pjsip show endpoint trunk"))
    conectar_puesto(con_opus, estudio("preview", [], [con_opus]), disponible=False)
    preview_humano_con_escucha_y_grabacion(enc, sup)
    preview_sin_respuesta(enc, OCUPADO, 3, "ocupado")
    preview_sin_respuesta(enc, INEXISTENTE, 7, "número inexistente")
    preview_sin_respuesta(enc, NO_CONTESTA, 6, "no contesta")
    clasificar_sin_llamada(enc)
    power(enc, HUMANO, True, "power con humano", "conectada")
    power(enc, HUMANO, False, "power sin encuestadores", "30")
    power(enc, CONTESTADOR, True, "contestador", "31")
    prueba_de_discado(usuario("Administración lab", ["administrador"]))
    reinicio_con_llamada_en_curso(enc)
    cli_asterisk(f"logger remove channel {LOG_LAB.rsplit('/', 1)[1]}")
    malos = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(malos)} de {len(resultados)} comprobaciones bien")
    sys.exit(1 if malos else 0)


if __name__ == "__main__":
    main()
