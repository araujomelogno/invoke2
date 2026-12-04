"""Reemplazo del Cloud SQL Auth Proxy para el PBX de laboratorio (docs/despliegue.md, apéndice A).

En producción, Asterisk no habla TLS con la base: se conecta en claro a 127.0.0.1:5432 y
el Cloud SQL Auth Proxy de la VM pone el TLS hacia Cloud SQL (ADR-013, DI-38). El proxy
real solo habla con Cloud SQL, así que el laboratorio usa este: escucha en claro en
loopback y abre cada conexión hacia el Postgres del laboratorio con TLS, como libpq con
sslmode=require (pide SSLRequest y negocia TLS antes de pasar los bytes del cliente).

Si el cliente pide TLS (SSLRequest) o GSSAPI, se le contesta «N» y sigue en claro: el tramo
cliente-proxy es local. Con --ca, verifica el certificado de la base contra esa CA.

    python scripts/proxy_tls_laboratorio.py --escuchar 127.0.0.1:6432 --base 127.0.0.1:5432
"""
from __future__ import annotations

import argparse
import asyncio
import ssl
import struct
import sys

SSL_REQUEST = 80877103
GSSENC_REQUEST = 80877104


def contexto_tls(ca: str | None) -> ssl.SSLContext:
    if ca:
        ctx = ssl.create_default_context(cafile=ca)
        ctx.check_hostname = False  # como sslmode=verify-ca
        return ctx
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # como sslmode=require: cifra sin verificar
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def copiar(origen: asyncio.StreamReader, destino: asyncio.StreamWriter) -> None:
    try:
        while datos := await origen.read(65536):
            destino.write(datos)
            await destino.drain()
    except (ConnectionError, ssl.SSLError):
        pass
    finally:
        destino.close()


async def primer_mensaje(cliente: asyncio.StreamReader, cliente_w: asyncio.StreamWriter) -> bytes:
    """Lee el primer mensaje del cliente; a los pedidos de TLS o GSSAPI les contesta que no."""
    while True:
        cabecera = await cliente.readexactly(8)
        largo, codigo = struct.unpack("!ii", cabecera)
        if largo == 8 and codigo in (SSL_REQUEST, GSSENC_REQUEST):
            cliente_w.write(b"N")
            await cliente_w.drain()
            continue
        return cabecera + await cliente.readexactly(largo - 8)


def atender(base_host: str, base_puerto: int, ctx: ssl.SSLContext):
    async def conexion(cliente: asyncio.StreamReader, cliente_w: asyncio.StreamWriter) -> None:
        try:
            inicio = await primer_mensaje(cliente, cliente_w)
            base, base_w = await asyncio.open_connection(base_host, base_puerto)
            base_w.write(struct.pack("!ii", 8, SSL_REQUEST))
            await base_w.drain()
            if await base.readexactly(1) != b"S":
                print("la base no acepta TLS: se corta la conexión", file=sys.stderr, flush=True)
                base_w.close()
                cliente_w.close()
                return
            await base_w.start_tls(ctx, server_hostname=base_host)
            base_w.write(inicio)
            await base_w.drain()
        except (OSError, asyncio.IncompleteReadError, ssl.SSLError) as e:
            print(f"no se pudo abrir la conexión con la base: {e!r}", file=sys.stderr, flush=True)
            cliente_w.close()
            return
        await asyncio.gather(copiar(cliente, base_w), copiar(base, cliente_w))

    return conexion


def separar(direccion: str) -> tuple[str, int]:
    host, _, puerto = direccion.rpartition(":")
    return host, int(puerto)


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--escuchar", default="127.0.0.1:6432", help="dirección local en claro")
    p.add_argument("--base", required=True, help="host:puerto del Postgres que exige TLS")
    p.add_argument("--ca", help="CA para verificar el certificado de la base")
    a = p.parse_args()
    host, puerto = separar(a.escuchar)
    if host not in ("127.0.0.1", "::1", "localhost"):
        p.error("el tramo en claro tiene que quedar en loopback")
    base_host, base_puerto = separar(a.base)
    servidor = await asyncio.start_server(atender(base_host, base_puerto, contexto_tls(a.ca)), host, puerto)
    print(f"proxy TLS de laboratorio: {a.escuchar} (claro) → {a.base} (TLS)", flush=True)
    async with servidor:
        await servidor.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
