"""C63: el orden de códecs, medido en el cable contra un Asterisk de verdad (laboratorio).

La documentación de Asterisk no dice cómo se arma la oferta de un canal originado por ARI, así que esto
no se da por sentado leyendo la configuración: se mira el SDP.

1. **Tronco.** Origina por ARI como `services/ari` (endpoint, channelId, app, appArgs, variables y
   `formats`) hacia un tronco que apunta a un UA falso. El UA lee la línea `m=` del INVITE.
   Se mide con y sin `formats`, para dejar a la vista por qué `ari` lo manda (DI-171).
2. **Proveedor que contesta.** El UA contesta 200 OK con PCMA, y después con PCMU solamente: la llamada
   se tiene que establecer en los dos casos (R63.1: un proveedor que solo hable ulaw sigue conectando).
3. **Puestos.** Un UA manda la oferta de Chrome (Opus primero, PCMU antes que PCMA) a un puesto sin Opus y
   a uno con Opus, y se lee la línea `m=` del 200 OK y el formato del canal (R63.2, R63.3).
   Con `--dsn`, los puestos se leen por realtime de `asterisk.ps_endpoints` de esa base (que tiene que
   tener la 0032 aplicada), como en la VM; sin `--dsn`, van en pjsip.conf con el valor de la 0032.

Los valores salen del repositorio: `allow` y `codec_prefs_outgoing_offer` del `[trunk]` de
`infra/asterisk/pjsip.conf`, el valor por omisión de la 0032 y `INVOKE_TRUNK_FORMATOS` de
`invoke/config.py`. Así se prueba lo que se despliega.

Requisitos: el paquete `asterisk` (`apt-get install asterisk asterisk-modules`) y, para `--dsn`, una base
con las migraciones. No usa Docker ni toca /etc/asterisk: arma su configuración en un directorio temporal
y arranca su propio Asterisk en 127.0.0.1, que para al terminar.

    python3 scripts/laboratorio_codecs.py
    python3 scripts/laboratorio_codecs.py --dsn postgresql://postgres@localhost:5432/lab

Sale con 0 si todo da lo esperado y con 1 si no.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

PUERTO_SIP, PUERTO_UA, PUERTO_HTTP = 25060, 25070, 28088
# Lo que ofrece Chrome en WebRTC: Opus, G722, PCMU antes que PCMA, CN y DTMF.
OFERTA_CHROME = ["111", "9", "0", "8", "13", "126"]
RTPMAP = {"111": "opus/48000/2", "9": "G722/8000", "0": "PCMU/8000", "8": "PCMA/8000", "13": "CN/8000",
          "126": "telephone-event/8000", "101": "telephone-event/8000"}


# ───────────────────────── lo que dice el repositorio ─────────────────────────

def del_repositorio() -> dict:
    pjsip = (RAIZ / "infra/asterisk/pjsip.conf").read_text()
    trunk = re.search(r"^\[trunk\]\ntype=endpoint\n(.*?)(?=^\[)", pjsip, re.M | re.S).group(1)
    opciones = dict(l.split("=", 1) for l in trunk.splitlines() if l and not l.startswith(";") and "=" in l)
    migracion = (RAIZ / "db/migrations/0032_orden_de_codecs.sql").read_text()
    from invoke.config import config
    return {"allow": opciones["allow"], "outgoing": opciones.get("codec_prefs_outgoing_offer", ""),
            "incoming": re.search(r"DEFAULT '([^']+)'", migracion).group(1), "formats": config().trunk_formatos}


# ───────────────────────── el Asterisk del laboratorio ─────────────────────────

class Laboratorio:
    def __init__(self, dir_: pathlib.Path, repo: dict, dsn: str | None):
        self.dir, self.repo, self.dsn = dir_, repo, dsn
        self.etc = dir_ / "etc"

    def cli(self, orden: str) -> str:
        return subprocess.run(["asterisk", "-C", str(self.etc / "asterisk.conf"), "-rx", orden],
                              capture_output=True, text=True, timeout=20).stdout

    def escribir(self) -> None:
        for d in ("etc", "run", "log", "spool", "db", "lib"):
            (self.dir / d).mkdir(parents=True, exist_ok=True)
        dirs = {"astetcdir": "etc", "astdbdir": "db", "astkeydir": "lib", "astspooldir": "spool",
                "astrundir": "run", "astlogdir": "log"}
        moddir = next(p for p in ("/usr/lib/x86_64-linux-gnu/asterisk/modules", "/usr/lib/asterisk/modules",
                                  "/usr/lib64/asterisk/modules") if pathlib.Path(p).is_dir())
        archivos = {
            "asterisk.conf": "[directories]\n" + "".join(f"{k} => {self.dir / v}\n" for k, v in dirs.items())
            + f"astmoddir => {moddir}\nastvarlibdir => /var/lib/asterisk\nastdatadir => /usr/share/asterisk\n[options]\n",
            "modules.conf": "[modules]\nautoload=yes\n" + "".join(
                f"noload => {m}\n" for m in ("chan_dahdi.so", "chan_sip.so", "res_hep.so", "cdr_pgsql.so", "cel_pgsql.so")
                + (() if self.dsn else ("res_config_pgsql.so",))),
            "http.conf": f"[general]\nenabled=yes\nbindaddr=127.0.0.1\nbindport={PUERTO_HTTP}\n",
            "ari.conf": "[general]\nenabled=yes\n[lab]\ntype=user\nread_only=no\npassword=lab\n",
            "extensions.conf": "[lab-puesto]\nexten => _X.,1,Answer()\n same => n,Echo()\n",
            "logger.conf": "[logfiles]\nmessages => notice,warning,error\n",
            "rtp.conf": "[general]\nrtpstart=31000\nrtpend=31200\n",
            "pjsip.conf": self._pjsip(con_puestos=not self.dsn),
        }
        if self.dsn:
            u = urllib.parse.urlsplit(self.dsn)
            base = u.path.lstrip("/")
            archivos["res_pgsql.conf"] = (f"[general]\ndbhost={u.hostname or '127.0.0.1'}\ndbport={u.port or 5432}\n"
                                          f"dbname={base}\ndbuser={u.username or 'postgres'}\ndbpass={u.password or 'x'}\n"
                                          "requirements=warn\n")
            archivos["extconfig.conf"] = f"[settings]\nps_endpoints => pgsql,{base},asterisk.ps_endpoints\n"
            archivos["sorcery.conf"] = ("[res_pjsip]\nendpoint=config,pjsip.conf,criteria=type=endpoint\n"
                                        "endpoint=realtime,ps_endpoints\n")
        for nombre, texto in archivos.items():
            (self.etc / nombre).write_text(texto)

    def _pjsip(self, con_puestos: bool) -> str:
        r = self.repo
        texto = (f"[transport-udp]\ntype=transport\nprotocol=udp\nbind=127.0.0.1:{PUERTO_SIP}\n\n"
                 f"[trunk]\ntype=endpoint\ntransport=transport-udp\ncontext=lab-puesto\ndisallow=all\n"
                 f"allow={r['allow']}\naors=trunk\ndirect_media=no\n"
                 + (f"codec_prefs_outgoing_offer={r['outgoing']}\n" if r["outgoing"] else "")
                 + f"\n[trunk]\ntype=aor\ncontact=sip:127.0.0.1:{PUERTO_UA}\n")
        if con_puestos:
            for nombre, allow in (("lab-p1", "alaw,ulaw"), ("lab-p2", "opus,alaw,ulaw")):
                texto += (f"\n[{nombre}]\ntype=endpoint\ntransport=transport-udp\ncontext=lab-puesto\ndisallow=all\n"
                          f"allow={allow}\ndirect_media=no\ncodec_prefs_incoming_offer={r['incoming']}\n")
        return texto

    def arrancar(self) -> None:
        self.proc = subprocess.Popen(["asterisk", "-C", str(self.etc / "asterisk.conf"), "-f"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            time.sleep(0.5)
            if "Objects found" in self.cli("pjsip show endpoints") and self._ari_listo():
                return
        raise RuntimeError("Asterisk no arrancó (mirá " + str(self.dir / "log/messages") + ")")

    def _ari_listo(self) -> bool:
        import httpx
        try:
            return httpx.get(f"http://127.0.0.1:{PUERTO_HTTP}/ari/channels", auth=("lab", "lab"), timeout=2).status_code == 200
        except httpx.HTTPError:
            return False

    def parar(self) -> None:
        self.cli("core stop now")
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def formatos_del_canal(self) -> str:
        canales = self.cli("core show channels concise").strip().splitlines()
        if not canales:
            return ""
        info = self.cli(f"core show channel {canales[0].split('!')[0]}")
        return " ".join(l.strip() for l in info.splitlines() if re.search(r"(NativeFormats|WriteFormat|ReadFormat):", l))


# ───────────────────────── SIP mínimo ─────────────────────────

def linea_m(msg: str) -> str | None:
    m = re.search(r"^m=audio \d+ RTP/AVP ([0-9 ]+)\r?$", msg, re.M)
    return m.group(1).strip() if m else None


def _cabeceras(msg: str) -> dict:
    cab: dict = {"via": []}
    for linea in msg.split("\r\n")[1:]:
        if not linea:
            break
        k, _, v = linea.partition(":")
        k = k.strip().lower()
        if k in ("via", "v"):
            cab["via"].append(v.strip())
        else:
            cab[k] = v.strip()
    return cab


def _respuesta(codigo: str, cab: dict, extra: str = "", cuerpo: str = "") -> bytes:
    to = cab.get("to", "")
    if "tag=" not in to and not codigo.startswith("100"):
        to += ";tag=lab"
    lineas = [f"SIP/2.0 {codigo}", *[f"Via: {v}" for v in cab["via"]], f"From: {cab['from']}", f"To: {to}",
              f"Call-ID: {cab['call-id']}", f"CSeq: {cab['cseq']}", *([extra] if extra else []), f"Content-Length: {len(cuerpo)}"]
    return ("\r\n".join(lineas) + "\r\n\r\n" + cuerpo).encode()


def _sdp(puerto: int, pts: list[str]) -> str:
    return "\r\n".join(["v=0", "o=- 1 1 IN IP4 127.0.0.1", "s=-", "c=IN IP4 127.0.0.1", "t=0 0",
                        f"m=audio {puerto} RTP/AVP {' '.join(pts)}", *[f"a=rtpmap:{p} {RTPMAP[p]}" for p in pts],
                        "a=sendrecv", ""])


def _ua_tronco(lab: Laboratorio, res: dict, listo: threading.Event, contesta: str | None) -> None:
    """El proveedor: lee la oferta. Sin `contesta`, 486; con «8» o «0», 200 OK con ese solo códec."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", PUERTO_UA))
    s.settimeout(10)
    listo.set()
    try:
        while True:
            data, addr = s.recvfrom(65535)
            msg = data.decode(errors="replace")
            if msg.startswith("INVITE"):
                res["oferta"] = linea_m(msg)
                cab = _cabeceras(msg)
                if contesta is None:
                    s.sendto(_respuesta("486 Busy Here", cab), addr)
                else:
                    s.sendto(_respuesta("200 OK", cab, f"Contact: <sip:099@127.0.0.1:{PUERTO_UA}>\r\nContent-Type: application/sdp",
                                        _sdp(41000, [contesta, "101"])), addr)
            elif msg.startswith("ACK"):
                if contesta is None:
                    return
                time.sleep(0.5)
                res["formatos"] = lab.formatos_del_canal()   # con canal después del ACK: establecida
                lab.cli("channel request hangup all")
            elif msg.startswith("BYE"):
                s.sendto(_respuesta("200 OK", _cabeceras(msg)), addr)
                return
    except socket.timeout:
        pass
    finally:
        s.close()


async def _originar(lab: Laboratorio, formats: str | None, contesta: str | None) -> dict:
    import httpx
    import websockets
    res: dict = {}
    listo = threading.Event()
    t = threading.Thread(target=_ua_tronco, args=(lab, res, listo, contesta))
    t.start()
    listo.wait()
    async with websockets.connect(f"ws://127.0.0.1:{PUERTO_HTTP}/ari/events?app=lab&api_key=lab:lab"):
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{PUERTO_HTTP}/ari", auth=("lab", "lab")) as h:
            canal = f"lab-{random.randint(0, 10**9)}"
            params = {"endpoint": "PJSIP/099@trunk", "channelId": canal, "timeout": 30, "app": "lab",
                      "appArgs": f"cliente,{canal}"}
            if formats:
                params["formats"] = formats
            (await h.post("/channels", params=params, json={"variables": {"LLAMADA": canal}})).raise_for_status()
        await asyncio.get_running_loop().run_in_executor(None, t.join)
    return res


def _invitar(lab: Laboratorio, usuario: str, oferta: list[str]) -> dict:
    """El navegador del puesto: manda la oferta y lee la respuesta de Asterisk."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", PUERTO_UA + 1))
    s.settimeout(5)
    callid = f"{random.randint(0, 10**12)}@lab"
    via = f"SIP/2.0/UDP 127.0.0.1:{PUERTO_UA + 1};branch=z9hG4bK{random.randint(0, 10**9)};rport"
    cuerpo = _sdp(40000, oferta)
    comun = [f"Via: {via}", "Max-Forwards: 70", f"From: <sip:{usuario}@127.0.0.1>;tag=uac", f"Call-ID: {callid}"]
    inv = "\r\n".join([f"INVITE sip:100@127.0.0.1:{PUERTO_SIP} SIP/2.0", *comun, "To: <sip:100@127.0.0.1>",
                       "CSeq: 1 INVITE", f"Contact: <sip:{usuario}@127.0.0.1:{PUERTO_UA + 1}>",
                       "Content-Type: application/sdp", f"Content-Length: {len(cuerpo)}", "", cuerpo])
    s.sendto(inv.encode(), ("127.0.0.1", PUERTO_SIP))
    try:
        while True:
            msg = s.recvfrom(65535)[0].decode(errors="replace")
            primera = msg.split("\r\n", 1)[0]
            if primera.startswith("SIP/2.0 200"):
                res = {"respuesta": linea_m(msg)}
                time.sleep(0.3)
                res["formatos"] = lab.formatos_del_canal()
                to = _cabeceras(msg)["to"]
                for metodo, cseq in (("ACK", "1 ACK"), ("BYE", "2 BYE")):
                    s.sendto("\r\n".join([f"{metodo} sip:100@127.0.0.1:{PUERTO_SIP} SIP/2.0", *comun, f"To: {to}",
                                          f"CSeq: {cseq}", "Content-Length: 0", "", ""]).encode(), ("127.0.0.1", PUERTO_SIP))
                time.sleep(0.3)
                return res
            if primera[8:9] in ("4", "5", "6"):
                return {"respuesta": primera}
    except socket.timeout:
        return {"respuesta": None}
    finally:
        s.close()


# ───────────────────────── las mediciones ─────────────────────────

def medir(lab: Laboratorio) -> dict:
    r = lab.repo
    puestos = ("p-lab-1", "p-lab-2") if lab.dsn else ("lab-p1", "lab-p2")
    return {
        "version": lab.cli("core show version").strip(),
        "tronco_cargado": [l.strip() for l in lab.cli("pjsip show endpoint trunk").splitlines() if "codec_prefs_outgoing_offer" in l],
        "tronco_sin_formats": asyncio.run(_originar(lab, None, None)),
        "tronco_como_ari": asyncio.run(_originar(lab, r["formats"], None)),
        "proveedor_contesta_pcma": asyncio.run(_originar(lab, r["formats"], "8")),
        "proveedor_contesta_solo_pcmu": asyncio.run(_originar(lab, r["formats"], "0")),
        "puesto_sin_opus": _invitar(lab, puestos[0], OFERTA_CHROME),
        "puesto_con_opus": _invitar(lab, puestos[1], OFERTA_CHROME),
        "navegador_solo_pcmu": _invitar(lab, puestos[0], ["0", "126"]),
    }


def esperado(m: dict) -> list[tuple[str, bool]]:
    return [
        ("el INVITE al tronco ofrece alaw primero (8 0 101)", m["tronco_como_ari"].get("oferta") == "8 0 101"),
        ("con PCMA, alaw de punta a punta", m["proveedor_contesta_pcma"].get("formatos", "").count("alaw") == 3),
        ("un proveedor que solo habla PCMU conecta", bool(m["proveedor_contesta_solo_pcmu"].get("formatos"))),
        ("el puesto sin Opus contesta alaw primero", (m["puesto_sin_opus"].get("respuesta") or "").startswith("8 0")
         and "NativeFormats: (alaw)" in m["puesto_sin_opus"].get("formatos", "")),
        ("el puesto con Opus sigue en Opus (R63.3)", (m["puesto_con_opus"].get("respuesta") or "").startswith("111 8 0")),
        ("un navegador que solo ofrece PCMU conecta (R63.4)", (m["navegador_solo_pcmu"].get("respuesta") or "").startswith("0")),
    ]


def _puestos_en_la_base(dsn: str, incoming: str) -> None:
    import psycopg
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("DELETE FROM asterisk.ps_endpoints WHERE id LIKE 'p-lab-%'")
        # Sin nombrar codec_prefs_incoming_offer, como credenciales.rotar_sip: entra el valor de la 0032.
        for id_, allow in (("p-lab-1", "alaw,ulaw"), ("p-lab-2", "opus,alaw,ulaw")):
            c.execute("""INSERT INTO asterisk.ps_endpoints (id, transport, context, allow, webrtc, dtls_auto_generate_cert, ice_support)
                         VALUES (%s, 'transport-udp', 'lab-puesto', %s, 'no', 'no', 'no')""", (id_, allow))
        v = c.execute("SELECT codec_prefs_incoming_offer FROM asterisk.ps_endpoints WHERE id = 'p-lab-1'").fetchone()[0]
        if v != incoming:
            raise RuntimeError(f"la columna de la 0032 trae {v!r}: ¿está aplicada?")


def _borrar_puestos(dsn: str) -> None:
    import psycopg
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("DELETE FROM asterisk.ps_endpoints WHERE id LIKE 'p-lab-%'")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dsn", help="base con la 0032: los puestos se leen por realtime, como en la VM")
    ap.add_argument("--json", action="store_true", help="imprime las mediciones completas")
    a = ap.parse_args(argv)
    if not shutil.which("asterisk"):
        print("falta Asterisk: apt-get install asterisk asterisk-modules", file=sys.stderr)
        return 2
    repo = del_repositorio()
    if a.dsn:
        _puestos_en_la_base(a.dsn, repo["incoming"])
    with tempfile.TemporaryDirectory(prefix="lab-codecs-") as tmp:
        lab = Laboratorio(pathlib.Path(tmp), repo, a.dsn)
        lab.escribir()
        lab.arrancar()
        try:
            m = medir(lab)
        finally:
            lab.parar()
            if a.dsn:
                _borrar_puestos(a.dsn)
    if a.json:
        print(json.dumps({"repositorio": repo, **m}, indent=1, ensure_ascii=False))
    print(f"{m['version']}\npuestos por {'realtime' if a.dsn else 'pjsip.conf'}\n")
    print(f"  INVITE al tronco sin formats (como antes de C63): {m['tronco_sin_formats'].get('oferta')}")
    print(f"  INVITE al tronco como lo origina ari (formats={repo['formats']}): {m['tronco_como_ari'].get('oferta')}\n")
    resultados = esperado(m)
    for texto, ok in resultados:
        print(f"  {'✔' if ok else '✘'} {texto}")
    return 0 if all(ok for _, ok in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
