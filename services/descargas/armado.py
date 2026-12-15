"""C20: armar los ZIP de un pedido de descarga (R20.2, R20.3 y R20.7).

Sin base y sin Google Cloud: recibe las filas del pedido, un almacén de dónde leer las
grabaciones y otro donde escribir los ZIP, para probarlo con archivos locales. `main.py` lo
conecta con la base y con Cloud Storage.

* Una grabación por llamada, con un nombre que se entiende sin abrir nada:
  `<fecha>_<hora>_<caso>_<encuestador>_<disp-tel>-<disp-enc>.wav` (o `.mp3`).
* Si el ZIP pasaría de `LIMITE_PARTE` (4 GB), se cierra y sigue en otro: partes numeradas.
* Cada parte lleva su `indice.csv`, una fila por grabación de esa parte.
* WAV sin recomprimir (ZIP_STORED: el PCM casi no se comprime y así el armado no gasta CPU);
  MP3 a 32 kbps mono con ffmpeg.
"""
from __future__ import annotations

import csv
import io
import re
import subprocess
import sys
import time
import unicodedata
import zipfile
from dataclasses import dataclass, field
from typing import BinaryIO, Callable, ContextManager, Protocol

LIMITE_PARTE = 4 * 10**9
SOBRECARGA_ARCHIVO = 200          # encabezados del ZIP por archivo, con holgura
COLUMNAS = ["llamada", "caso", "identificador", "encuestador", "fecha", "hora", "duracion_s", "disp_tel", "disp_enc",
            "numero_llamado", "numero_original", "archivo", "parte", "nota"]


class Lector(Protocol):
    def leer(self, uri: str) -> bytes | None: ...           # None: ya no está en el bucket


class Destino(Protocol):
    bucket: str

    def escribir(self, objeto: str) -> ContextManager[BinaryIO]: ...
    def borrar(self, objeto: str) -> None: ...


def _limpio(texto: object, largo: int = 40) -> str:
    """Solo letras sin tilde, dígitos y guiones: el nombre se abre en cualquier sistema."""
    s = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")
    return s[:largo].strip("-") or "sin"


def nombre_archivo(f: dict, formato: str, usados: set[str]) -> str:
    local = f["local"]
    caso = f.get("identificador") or f["caso_id"]
    disp_tel = f["disp_tel"] if f.get("disp_tel") is not None else "sin"
    disp_enc = f["disp_enc"] if f.get("disp_enc") is not None else "sin"
    base = f"{local:%Y-%m-%d}_{local:%H%M%S}_{_limpio(caso)}_{_limpio(f.get('encuestador'))}_{disp_tel}-{disp_enc}"
    nombre, n = f"{base}.{formato}", 2
    while nombre in usados:           # dos llamadas del mismo caso en el mismo segundo
        nombre, n = f"{base}_{n}.{formato}", n + 1
    usados.add(nombre)
    return nombre


def a_mp3(wav: bytes) -> bytes:
    """R20.7: 32 kbps mono; la voz telefónica ya viene a 8 kHz."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", "pipe:0", "-ac", "1", "-b:a", "32k", "-f", "mp3", "pipe:1"],
                       input=wav, capture_output=True, check=False)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError(f"ffmpeg no pudo convertir a MP3: {r.stderr.decode(errors='replace')[:200]}")
    return r.stdout


def fila_indice(f: dict, archivo: str, parte: int, segundos: int | None, nota: str = "") -> dict:
    local = f["local"]
    return {"llamada": f["llamada_id"], "caso": f["caso_id"], "identificador": f.get("identificador") or "",
            "encuestador": f.get("encuestador") or "", "fecha": f"{local:%Y-%m-%d}", "hora": f"{local:%H:%M:%S}",
            "duracion_s": "" if segundos is None else segundos, "disp_tel": "" if f.get("disp_tel") is None else f["disp_tel"],
            "disp_enc": "" if f.get("disp_enc") is None else f["disp_enc"], "numero_llamado": f.get("numero_llamado") or "",
            "numero_original": f.get("numero_original") or "", "archivo": archivo, "parte": parte, "nota": nota}


def indice_csv(filas: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNAS, lineterminator="\r\n")
    w.writeheader()
    w.writerows(filas)
    return ("﻿" + buf.getvalue()).encode("utf-8")     # con BOM: Excel lo abre con las tildes bien


@dataclass
class _Parte:
    numero: int
    objeto: str
    zf: zipfile.ZipFile
    cierre: ContextManager
    bytes: int = 0
    indice: list[dict] = field(default_factory=list)
    grabaciones: int = 0


def armar(descarga: dict, filas: list[dict], lector: Lector, destino: Destino, *, prefijo: str,
          avance: Callable[[int], None] = lambda _p: None, limite_parte: int = LIMITE_PARTE,
          convertir: Callable[[bytes], bytes] = a_mp3) -> tuple[list[dict], int]:
    """Arma las partes. Devuelve ([{bucket, objeto, nombre, bytes, grabaciones}], grabaciones)."""
    formato = descarga["formato"]
    usados: set[str] = set()
    partes: list[dict] = []
    actual: _Parte | None = None
    sin_parte: list[dict] = []            # las que ya no estaban en el bucket: van al índice de la parte en curso
    total, hechas, ultimo = len(filas), 0, time.monotonic()

    def abrir(n: int) -> _Parte:
        objeto = f"{prefijo}/parte-{n}.zip"
        cm = destino.escribir(objeto)
        fp = cm.__enter__()
        return _Parte(n, objeto, zipfile.ZipFile(fp, "w", compression=zipfile.ZIP_STORED, allowZip64=True), cm)

    def cerrar(p: _Parte) -> None:
        p.indice.extend(sin_parte)
        sin_parte.clear()
        p.zf.writestr("indice.csv", indice_csv(p.indice))
        p.zf.close()
        p.cierre.__exit__(None, None, None)
        partes.append({"bucket": destino.bucket, "objeto": p.objeto, "bytes": p.bytes, "grabaciones": p.grabaciones,
                       "numero": p.numero})

    try:
        for f in filas:
            datos = lector.leer(f["uri"])
            if datos is None:
                sin_parte.append(fila_indice(f, "", 0, None, "no se encontró en el bucket"))
            else:
                segundos = len(datos) // 16000
                if formato == "mp3":
                    datos = convertir(datos)
                nombre = nombre_archivo(f, formato, usados)
                tam = len(datos) + SOBRECARGA_ARCHIVO + 2 * len(nombre)
                if actual is not None and actual.grabaciones and actual.bytes + tam > limite_parte:
                    cerrar(actual)
                    actual = None
                if actual is None:
                    actual = abrir(len(partes) + 1)
                info = zipfile.ZipInfo(nombre, date_time=f["local"].timetuple()[:6])
                info.compress_type = zipfile.ZIP_STORED
                actual.zf.writestr(info, datos)
                actual.bytes += tam
                actual.grabaciones += 1
                actual.indice.append(fila_indice(f, nombre, actual.numero, segundos))
            hechas += 1
            if time.monotonic() - ultimo > 3 or hechas == total:
                avance(int(hechas * 100 / max(total, 1)))
                ultimo = time.monotonic()
        if actual is None:
            raise RuntimeError("ninguna grabación del pedido está en el bucket")
        cerrar(actual)
    except Exception:
        # C53, R53.3: la parte que se estaba escribiendo también se limpia. Cerrar el escritor con la
        # excepción puede dejar en el bucket un ZIP a medias; se borra para que no quede nada roto.
        if actual is not None and all(x["objeto"] != actual.objeto for x in partes):
            try:
                actual.cierre.__exit__(*sys.exc_info())
            except Exception:  # noqa: BLE001
                pass
            try:
                destino.borrar(actual.objeto)
            except Exception:  # noqa: BLE001 - el ciclo de vida del bucket lo borra igual
                pass
        for p in partes:
            try:
                destino.borrar(p["objeto"])
            except Exception:  # noqa: BLE001 - el ciclo de vida del bucket los borra igual
                pass
        raise
    nombre_base = f"{descarga['estudio']}-grabaciones-{descarga['id']}"
    for p in partes:
        n = p.pop("numero")
        p["nombre"] = f"{nombre_base}.zip" if len(partes) == 1 else f"{nombre_base}-parte-{n}-de-{len(partes)}.zip"
    return partes, sum(p["grabaciones"] for p in partes)
