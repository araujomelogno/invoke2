"""Genera la lista de destinos internacionales que carga la migración 0033 (C64).

No corre en el despliegue ni en CI: se corrió una vez para escribir la migración, y queda para
regenerarla si cambia el plan de numeración de algún país. Necesita dos paquetes que la aplicación
no usa:

    pip install phonenumbers babel
    python3 scripts/generar_destinos.py > /tmp/destinos.sql

Un tipo por código de país (E.164), porque los patrones del catálogo no se pueden solapar y varios
países comparten código (+1, +7, +44…). El patrón es el código y el largo nacional posible según
libphonenumber de Google (la misma fuente que usan Android y los navegadores):
`^54[0-9]{10,11}$`. Quedan afuera Uruguay (+598, son los tipos nacionales) y los códigos que no
son de un país (satelitales, +800 internacional, redes globales): un dedo mal puesto no debería
poder terminar discando un satelital.

Un número del exterior tiene que tener nueve dígitos o más, contando el código de país: un número
uruguayo normalizado tiene ocho o menos, así que uno uruguayo mal escrito (un dígito de menos, un
598 de más) no se lee como de otro país. Los largos que no llegan se sacan del patrón; un territorio
que no tiene ninguno que llegue no se carga. El script lo dice en un comentario del SQL.
"""
from __future__ import annotations

import re
import sys

import phonenumbers
from babel import Locale
from phonenumbers import PhoneNumberFormat

ES = Locale("es").territories


def nombre_region(r: str) -> str:
    return ES.get(r, r)


def largos(regiones: list[str]) -> list[int]:
    out: set[int] = set()
    for r in regiones:
        md = phonenumbers.PhoneMetadata.metadata_for_region(r)
        if md is None:
            continue
        out.update(x for x in md.general_desc.possible_length if x > 0)
    return sorted(out)


# Un número uruguayo normalizado tiene ocho dígitos o menos (fijo y celular 8, 0800 y 0900 7, cortos 3
# y 4), y uno mal escrito también. Uno del exterior, con el código, tiene que tener nueve o más.
MINIMO = 9


def ejemplo(regiones: list[str], codigo: str, patron: str) -> str:
    """El primer número de ejemplo de libphonenumber que cumple el patrón (el catálogo lo exige). Si
    ninguno lo cumple (su largo quedó afuera), uno armado con el largo mínimo del patrón."""
    tipos = [None, phonenumbers.PhoneNumberType.FIXED_LINE, phonenumbers.PhoneNumberType.MOBILE]
    for r in regiones:
        for tipo in tipos:
            n = phonenumbers.example_number(r) if tipo is None else phonenumbers.example_number_for_type(r, tipo)
            if n is not None and re.match(patron, codigo + str(n.national_number)):
                return phonenumbers.format_number(n, PhoneNumberFormat.INTERNATIONAL)
    largo = int(re.search(r"\{(\d+)", patron).group(1))
    return f"+{codigo} " + ("23456789" * 2)[:largo]


# Con un código compartido por muchos países, el nombre muestra el principal y los que más se llaman
# desde Uruguay; el resto se cuenta.
PREFERIDOS = {"1": ["US", "CA"], "44": ["GB"], "7": ["RU", "KZ"]}


def nombre_destino(regiones: list[str], codigo: str) -> str:
    pref = PREFERIDOS.get(codigo, [])
    regiones = [r for r in pref if r in regiones] + [r for r in regiones if r not in pref]
    nombres = [nombre_region(r) for r in regiones]
    if len(nombres) == 1:
        base = nombres[0]
    elif len(nombres) <= 3:
        base = ", ".join(nombres[:-1]) + " y " + nombres[-1]
    else:
        base = f"{nombres[0]}, {nombres[1]} y {len(nombres) - 2} más"
    return f"{base} (+{codigo})"


def sql(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def destinos() -> list[dict]:
    out = []
    for cc, regiones in sorted(phonenumbers.COUNTRY_CODE_TO_REGION_CODE.items()):
        regiones = [r for r in regiones if r != "001"]
        if not regiones or cc == 598:
            continue
        codigo = str(cc)
        ls = largos(regiones)
        if not ls:
            continue
        originales = list(ls)
        ls = [x for x in ls if len(codigo) + x >= MINIMO]
        if not ls:
            out.append({"codigo": codigo, "omitido": nombre_destino(regiones, codigo)})
            continue
        tope = 15 - len(codigo)             # E.164: quince dígitos en total, y el catálogo no acepta más
        lo, hi = ls[0], min(ls[-1], tope)
        rep = f"{{{lo}}}" if lo == hi else f"{{{lo},{hi}}}"
        ej = ejemplo(regiones, codigo, f"^{codigo}[0-9]{rep}$")
        out.append({
            "codigo": codigo,
            "clave": f"int_{regiones[0].lower()}",
            "nombre": nombre_destino(regiones, codigo),
            "patron": f"^{codigo}[0-9]{rep}$",
            "ejemplo": ej,
            "cortos": [x for x in originales if x < lo],
            "largos": [x for x in originales if x > hi],
        })
    return out


def main() -> int:
    import unicodedata

    def clave_orden(d: dict) -> str:
        return unicodedata.normalize("NFKD", d.get("nombre", "")).encode("ascii", "ignore").decode().lower()

    filas, notas = [], []
    for d in sorted(destinos(), key=clave_orden):
        if "omitido" in d:
            notas.append(f"--   {d['omitido']}: con el código, sus números tienen ocho dígitos o menos; "
                         "no se carga.")
            continue
        if d["cortos"]:
            notas.append(f"--   {d['nombre']}: sin los largos nacionales {', '.join(map(str, d['cortos']))} "
                         "(con el código, no llegan a nueve dígitos).")
        if d["largos"]:
            notas.append(f"--   {d['nombre']}: sin los largos nacionales {', '.join(map(str, d['largos']))} "
                         "(pasan los quince dígitos de E.164).")
        filas.append(f"  ({sql(d['clave'])}, {sql(d['nombre'])}, {sql(d['patron'])}, {sql(d['ejemplo'])}, {len(filas) + 1})")
    print(f"-- Generado con scripts/generar_destinos.py (phonenumbers {phonenumbers.__version__}).")
    print("\n".join(notas))
    print("    (VALUES")
    print(",\n".join(f"  {f}" for f in filas))
    print("    ) AS d(clave, nombre, patron, ejemplo, n)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
