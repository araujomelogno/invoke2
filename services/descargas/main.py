"""C20: trabajo de Cloud Run (Job) que arma los pedidos de descarga de grabaciones.

También arma el detalle de llamadas grande (C32), el informe de respuestas fuera del recorrido que no entró en el
presupuesto de la API (C101, R101.5) y la auditoría de estudio grande (C103, R103.2).

Lo lanza la API cada vez que alguien pide o reintenta una descarga (y «Mis descargas» si ve un
pedido trabado). Toma pedidos de la cola (`invoke.tomar_descarga`, con SKIP LOCKED: dos
ejecuciones a la vez no se pisan) hasta vaciarla y termina. Lee las grabaciones del bucket de
grabaciones y deja los ZIP en `DESCARGAS_BUCKET`, cuya regla de ciclo de vida los borra al día.

C100 (DI-236): antes que las descargas vacía la cola de recálculos de casos (`invoke.tomar_recalculo`), de a tandas
de 500 casos, cada una en su transacción (`invoke.recalcular_tanda`): el pool y el discador siguen entregando, y si
la ejecución se corta las tandas hechas quedan y la siguiente retoma desde el cursor. La API lo lanza después de
cada guardado que deja un recálculo. El cliente de Cloud Storage y `DESCARGAS_BUCKET` se usan recién al armar la
primera descarga: un recálculo no los necesita (y así corre en local y en los tests).

Variables: DATABASE_URL (como los demás servicios) y DESCARGAS_BUCKET.
"""
from __future__ import annotations

import contextlib
import io
import logging
import os
import secrets
import sys
import time
from typing import BinaryIO, Iterator

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from invoke import db  # noqa: E402
from invoke.servicios import latidos  # noqa: E402
from services.descargas import armado  # noqa: E402

log = logging.getLogger("invoke.descargas")


class ClientePerezoso:
    """El cliente de Cloud Storage, creado la primera vez que se lo usa (un recálculo no lo necesita)."""

    def __init__(self):
        self._cliente = None

    def bucket(self, nombre: str):
        if self._cliente is None:
            from google.cloud import storage

            self._cliente = storage.Client()
        return self._cliente.bucket(nombre)


class LectorGcs:
    def __init__(self, cliente):
        self.cliente = cliente

    def leer(self, uri: str) -> bytes | None:
        from google.api_core.exceptions import NotFound

        nombre_bucket, objeto = uri[5:].split("/", 1)
        try:
            return self.cliente.bucket(nombre_bucket).blob(objeto).download_as_bytes()
        except NotFound:
            return None


class DestinoGcs:
    def __init__(self, cliente, bucket: str | None = None):
        self.cliente, self._bucket = cliente, bucket

    @property
    def bucket(self) -> str:
        """El de la variable si no se dio uno: se lee al armar la primera descarga, no al arrancar."""
        return self._bucket or os.environ["DESCARGAS_BUCKET"]

    @contextlib.contextmanager
    def escribir(self, objeto: str, tipo: str = "application/zip") -> Iterator[BinaryIO]:
        blob = self.cliente.bucket(self.bucket).blob(objeto)
        # C53, R53.1: zipfile llama a flush() al cerrar el ZIP y el BlobWriter de Cloud Storage lo rechaza
        # («Cannot flush without finalizing upload») salvo con ignore_flush=True. Sin esto, ninguna
        # descarga de grabaciones terminaba: el error saltaba en el último paso, al cerrar la parte.
        with blob.open("wb", content_type=tipo, chunk_size=32 * 1024 * 1024, ignore_flush=True) as fp:
            yield fp

    def borrar(self, objeto: str) -> None:
        from google.api_core.exceptions import NotFound

        try:
            self.cliente.bucket(self.bucket).blob(objeto).delete()
        except NotFound:  # una parte que no llegó a subirse: no hay nada que limpiar
            pass


def filas_del_pedido(d: dict) -> list[dict]:
    with db.transaccion() as cur:
        return db.todos(cur, """
            SELECT l.*, e.codigo AS estudio FROM invoke.llamadas_para_descarga(%s, %s) l
            JOIN invoke.estudio e ON e.id = %s
            WHERE l.uri IS NOT NULL ORDER BY l.originada_en""", (d["estudio_id"], db.Jsonb(d["filtro"]), d["estudio_id"]))


def tomar() -> dict | None:
    with db.transaccion() as cur:
        d = db.uno(cur, "SELECT * FROM invoke.tomar_descarga()")
        if d:
            # C55: un detalle de todo el sistema no tiene estudio.
            d["estudio"] = "sistema" if d["estudio_id"] is None else db.uno(
                cur, "SELECT codigo FROM invoke.estudio WHERE id = %s", (d["estudio_id"],))["codigo"]
        return d


def avance(did: int, pct: int) -> None:
    with db.transaccion() as cur:
        cur.execute("SELECT invoke.avance_descarga(%s, %s)", (did, pct))


def armar_detalle(d: dict, destino) -> tuple[list[dict], int]:
    """C32, R32.3: un detalle de llamadas grande. Un solo CSV (unos pocos megabytes por mes de
    operativo), escrito de a tramos a medida que sale de la base: no se arma entero en memoria."""
    import csv

    from invoke.servicios import detalle_llamadas as dl

    sistema = d["estudio_id"] is None
    with db.transaccion() as cur:
        if sistema:
            # C55, R55.4: todo el sistema, con la función que vuelve a mirar que lo pidió administración.
            cur.execute(dl.CONSULTA_SISTEMA, (d["pedido_por"], db.Jsonb(d["filtro"])))
            nombre, cabeza = dl.nombre_sistema(d["filtro"]), dl.encabezados_sistema()
            fila = dl.fila_sistema
        else:
            e = db.uno(cur, "SELECT codigo, zona_horaria FROM invoke.estudio WHERE id = %s", (d["estudio_id"],))
            cur.execute(dl._consulta(d["formato"]), (d["estudio_id"], db.Jsonb(d["filtro"])))
            nombre, cabeza = dl.nombre_archivo(e["codigo"], d["filtro"], d["formato"]), dl.encabezados(d["formato"])

            def fila(f: dict) -> list[str]:
                return dl.fila_texto(f, d["formato"], e["zona_horaria"])
        objeto = f"{d['estudio']}/{d['id']}-{secrets.token_hex(4)}.csv"
        n = total = 0
        with destino.escribir(objeto, dl.TIPO_CSV) as fp:
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
            buf.write("\ufeff")
            w.writerow(cabeza)
            for f in cur:
                w.writerow(fila(f))
                n += 1
                if buf.tell() > 1 << 20:
                    datos = buf.getvalue().encode("utf-8")
                    fp.write(datos)
                    total += len(datos)
                    buf.seek(0)
                    buf.truncate()
            datos = buf.getvalue().encode("utf-8")
            fp.write(datos)
            total += len(datos)
    return [{"bucket": destino.bucket, "objeto": objeto, "nombre": nombre, "grabaciones": n, "bytes": total}], n


def armar_fuera_de_recorrido(d: dict, destino) -> tuple[list[dict], int]:
    """C101, R101.5: el informe de respuestas fuera del recorrido de un estudio, sin el presupuesto de la API. Un
    solo .xlsx; `grabaciones` lleva los casos que nombra."""
    from invoke.servicios import fuera_de_recorrido as fdr

    with db.transaccion() as cur:
        contenido, nombre, n = fdr.excel(cur, d["estudio_id"], presupuesto_s=None)
    objeto = f"{d['estudio']}/{d['id']}-{secrets.token_hex(4)}.xlsx"
    with destino.escribir(objeto, fdr.TIPO_XLSX) as fp:
        fp.write(contenido)
    return [{"bucket": destino.bucket, "objeto": objeto, "nombre": nombre, "grabaciones": n, "bytes": len(contenido)}], n


def armar_auditoria(d: dict, destino, *, tamano: int | None = None) -> tuple[list[dict], int]:
    """C103, R103.2: la auditoría de un estudio por encima del umbral. Un solo CSV con las columnas de R102.1, en orden
    de fecha y hora, con el filtro y el corte que se contaron al pedir. Lee por tramos (`auditoria.paginas`): cada uno
    en su transacción corta, así no frena la sala ni el discador ni retiene un candado mientras escribe; escribe de a
    1 MB y avisa el avance por tramo. `grabaciones` lleva los eventos."""
    from invoke.dominio import auditoria as dominio
    from invoke.servicios import auditoria

    with db.transaccion() as cur:
        e = db.uno(cur, "SELECT codigo FROM invoke.estudio WHERE id = %s", (d["estudio_id"],))
    nombre = auditoria.nombre_estudio(e["codigo"], d["filtro"])
    objeto = f"{d['estudio']}/{d['id']}-{secrets.token_hex(4)}.csv"
    esperados = max(int(d.get("grabaciones") or 0), 1)
    n = total = 0
    with destino.escribir(objeto, auditoria.TIPO_CSV) as fp:
        buf = io.StringIO()
        w = dominio.escritor_csv(buf)
        buf.write("\ufeff")
        w.writerow(dominio.COLUMNAS)
        for tramo in auditoria.paginas(d["estudio_id"], d["filtro"], tamano=tamano or auditoria.TRAMO):
            for f in tramo:
                w.writerow(dominio.celdas(f))
            n += len(tramo)
            if buf.tell() > 1 << 20:
                datos = buf.getvalue().encode("utf-8")
                fp.write(datos)
                total += len(datos)
                buf.seek(0)
                buf.truncate()
            avance(d["id"], min(99, n * 100 // esperados))
        datos = buf.getvalue().encode("utf-8")
        fp.write(datos)
        total += len(datos)
    return [{"bucket": destino.bucket, "objeto": objeto, "nombre": nombre, "grabaciones": n, "bytes": total}], n


def procesar(d: dict, lector: armado.Lector, destino: armado.Destino, *, limite_parte: int = armado.LIMITE_PARTE) -> None:
    """Arma un pedido ya tomado y deja el resultado (lista o fallo) en la base."""
    try:
        if d.get("tipo") == "detalle_llamadas":
            partes, n = armar_detalle(d, destino)
            with db.transaccion() as cur:
                cur.execute("SELECT invoke.descarga_lista(%s, %s, %s)", (d["id"], db.Jsonb(partes), n))
            log.info("detalle de llamadas %s listo: %s llamadas", d["id"], n)
            return
        if d.get("tipo") == "auditoria":
            partes, n = armar_auditoria(d, destino)
            with db.transaccion() as cur:
                cur.execute("SELECT invoke.descarga_lista(%s, %s, %s)", (d["id"], db.Jsonb(partes), n))
            log.info("auditoría de estudio %s lista: %s eventos", d["id"], n)
            return
        if d.get("tipo") == "fuera_de_recorrido":
            partes, n = armar_fuera_de_recorrido(d, destino)
            with db.transaccion() as cur:
                cur.execute("SELECT invoke.descarga_lista(%s, %s, %s)", (d["id"], db.Jsonb(partes), n))
            log.info("informe fuera del recorrido %s listo: %s casos", d["id"], n)
            return
        filas = filas_del_pedido(d)
        if not filas:
            raise RuntimeError("ninguna grabación del pedido está en el bucket")
        partes, n = armado.armar(d, filas, lector, destino, prefijo=f"{d['estudio']}/{d['id']}-{secrets.token_hex(4)}",
                                 avance=lambda p: avance(d["id"], p), limite_parte=limite_parte)
        with db.transaccion() as cur:
            cur.execute("SELECT invoke.descarga_lista(%s, %s, %s)", (d["id"], db.Jsonb(partes), n))
        log.info("descarga %s lista: %s grabaciones en %s partes", d["id"], n, len(partes))
    except Exception as e:  # noqa: BLE001 - el pedido queda en fallo y se puede reintentar
        log.exception("descarga %s falló", d["id"])
        with db.transaccion() as cur:
            cur.execute("SELECT invoke.descarga_fallida(%s, %s)", (d["id"], mensaje_de_fallo(e)))


def mensaje_de_fallo(e: Exception) -> str:
    """C53, R53.4: lo que ve quien pidió la descarga, en castellano y con qué hacer. El detalle técnico
    queda en los registros del trabajo (log.exception de procesar), que es donde sirve."""
    if isinstance(e, RuntimeError) and "bucket" in str(e):
        return f"No se armó la descarga: {e}."
    return ("No se pudo armar el archivo. Tocá «Reintentar»; si vuelve a fallar, avisá a soporte: "
            "el detalle quedó en los registros del trabajo «descargas».")


def vaciar_cola(lector: armado.Lector, destino: armado.Destino, **kw) -> int:
    n = 0
    while (d := tomar()) is not None:
        procesar(d, lector, destino, **kw)
        n += 1
    return n


# ─────────────────────────── C100: recálculos de casos ───────────────────────────

def _transitorios() -> tuple[type[BaseException], ...]:
    import psycopg

    return (psycopg.errors.DeadlockDetected, psycopg.errors.SerializationFailure, psycopg.errors.LockNotAvailable,
            psycopg.OperationalError)


def tomar_recalculo() -> dict | None:
    with db.transaccion() as cur:
        return db.uno(cur, "SELECT * FROM invoke.tomar_recalculo()")


def correr_recalculo(r: dict, *, limite: int = 500, intentos: int = 3, espera_s: float = 0.5) -> dict:
    """Las tandas de un recálculo ya tomado, cada una en su transacción, hasta que termina (o se abandona: otro más
    nuevo del mismo estudio ganó, o el estudio se cerró). Una tanda que choca con otra transacción (deadlock, el
    candado de 2 s de un caso, la conexión) se reintenta hasta `intentos` veces; lo demás sube."""
    from invoke.servicios import recalculo

    while True:
        for i in range(intentos):
            try:
                with db.transaccion() as cur:
                    res = recalculo.tanda(cur, r["id"], limite)
                break
            except _transitorios():
                if i == intentos - 1:
                    raise
                log.warning("recálculo %s: tanda con un choque transitorio, se reintenta", r["id"], exc_info=True)
                time.sleep(espera_s * (i + 1))
        if res["estado"] != "corriendo" and res["estado"] != "pendiente":
            return res


def vaciar_recalculos(**kw) -> int:
    """C100, DI-236: corre los recálculos de la cola hasta vaciarla. Uno que falla queda fallido con el error (lo
    muestra Observabilidad, con Reintentar); las tandas hechas quedan."""
    n = 0
    while (r := tomar_recalculo()) is not None:
        try:
            res = correr_recalculo(r, **kw)
            log.info("recálculo %s del estudio %s: %s, %s casos revisados", r["id"], r["estudio_id"], res["estado"],
                     res.get("hechos"))
        except Exception as e:  # noqa: BLE001 - queda fallido y se puede reintentar
            log.exception("recálculo %s falló", r["id"])
            with db.transaccion() as cur:
                cur.execute("SELECT invoke.fallar_recalculo(%s, %s)", (r["id"], f"{type(e).__name__}: {e}"[:500]))
        n += 1
    return n


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cliente = ClientePerezoso()
    # C57, R57.1: el trabajo late al empezar y al terminar cada ejecución, con el resultado.
    latidos.latir("descargas", {"fase": "empezo"})
    try:
        # C100: primero los recálculos (son cortos y un caso no tiene que esperar a un ZIP de 3 h), después las
        # descargas y otra vez los recálculos que hayan llegado mientras tanto.
        r = vaciar_recalculos()
        n = vaciar_cola(LectorGcs(cliente), DestinoGcs(cliente))
        r += vaciar_recalculos()
    except Exception as e:
        latidos.latir("descargas", {"fase": "termino", "resultado": "error", "error": str(e)[:200]})
        raise
    latidos.latir("descargas", {"fase": "termino", "resultado": "ok", "pedidos": n, "recalculos": r})
    log.info("colas vacías: %s pedidos armados, %s recálculos", n, r)


if __name__ == "__main__":
    main()
