"""C54: «Mis números» en el puesto. Lo del propio encuestador, nunca de otro.

El participante sale de la sesión (R54.5), nunca de un parámetro. Las filas por estudio son las de
`invoke.productividad` (la misma función que el tablero), y las llamadas, las del detalle de C32;
las dos en la base (`invoke.mis_numeros`, `invoke.mis_llamadas`). Acá solo se suman y se agrupan.
"""
from __future__ import annotations

import datetime as dt

from .. import db
from ..dominio import formulas
from ..enrutador import ErrorHttp, Usuario

MAX_DIAS = 92
# Estados, no disposiciones (diccionario): nunca se muestran.
ESTADOS_TEL = {1, 2}


def _fecha(valor: str | None, nombre: str) -> dt.date:
    if not valor:
        raise ErrorHttp(400, f"falta {nombre}")
    try:
        return dt.date.fromisoformat(valor)
    except ValueError:
        raise ErrorHttp(400, f"{nombre} no es una fecha (AAAA-MM-DD)") from None


def rango(desde: str | None, hasta: str | None) -> tuple[dt.date, dt.date]:
    """R54.2: un rango de hasta 92 días."""
    d, h = _fecha(desde, "desde"), _fecha(hasta, "hasta")
    if h < d:
        raise ErrorHttp(400, "la fecha final es anterior a la inicial")
    if (h - d).days + 1 > MAX_DIAS:
        raise ErrorHttp(400, f"el rango es de hasta {MAX_DIAS} días")
    return d, h


def _con_tasa(f: dict) -> dict:
    return {**f, **formulas.productividad(int(f["completas"]), float(f["horas_sesion"]), float(f["horas_en_llamada"]))}


def calcular(cur, participante_id: int, desde: str | None, hasta: str | None, estudio: int | None = None) -> dict:
    d, h = rango(desde, hasta)
    filas = [_con_tasa(f) for f in db.todos(cur, "SELECT * FROM invoke.mis_numeros(%s, %s, %s, %s)",
                                            (participante_id, d, h, estudio))]
    # R54.3: el total suma y calcula la tasa sobre las sumas, no promedia las tasas.
    total = _con_tasa({"completas": sum(f["completas"] for f in filas),
                       "horas_sesion": sum(float(f["horas_sesion"]) for f in filas),
                       "horas_en_llamada": sum(float(f["horas_en_llamada"]) for f in filas)})
    total["horas_sesion"] = round(total["horas_sesion"], 2)
    total["horas_en_llamada"] = round(total["horas_en_llamada"], 2)
    llamadas = db.todos(cur, "SELECT * FROM invoke.mis_llamadas(%s, %s, %s, %s)", (participante_id, d, h, estudio))
    return {"desde": d.isoformat(), "hasta": h.isoformat(), "estudio": estudio, "estudios": filas, "total": total,
            **agrupar(llamadas)}


def agrupar(llamadas: list[dict]) -> dict:
    """R54.4: por código; la etiqueta es la de la versión del diccionario más nueva entre los estudios.
    Las administrativas se cuentan aparte; los códigos 1 y 2 no aparecen."""
    tel: dict[int, dict] = {}
    enc: dict[int, dict] = {}
    administrativas = 0

    def sumar(tabla: dict, codigo: int, etiqueta: str | None, version: int, campo: str) -> None:
        f = tabla.setdefault(codigo, {"codigo": codigo, "etiqueta": etiqueta, "version": version,
                                      "encuestador": 0, "sistema": 0, "total": 0})
        if version > f["version"] and etiqueta:
            f["etiqueta"], f["version"] = etiqueta, version
        f[campo] += 1
        f["total"] += 1

    for ll in llamadas:
        if ll["tipo"] == "administrativa":
            administrativas += 1
            continue
        if ll["disp_tel"] is not None and int(ll["disp_tel"]) not in ESTADOS_TEL:
            sumar(tel, int(ll["disp_tel"]), ll["disp_tel_etiqueta"], ll["version_diccionario"],
                  "sistema" if ll["disp_tel_automatica"] else "encuestador")
        if ll["disp_enc"] is not None:
            sumar(enc, int(ll["disp_enc"]), ll["disp_enc_etiqueta"], ll["version_diccionario"], "encuestador")

    def lista(t: dict) -> list[dict]:
        return [{k: v for k, v in f.items() if k != "version"} for _, f in sorted(t.items())]

    return {"telefono": lista(tel), "encuesta": lista(enc), "administrativas": administrativas}


def de_usuario(cur, u: Usuario, desde: str | None, hasta: str | None, estudio: str | None) -> dict:
    """R54.5: el participante del usuario de la sesión. Si nunca trabajó, todo en cero."""
    p = db.uno(cur, "SELECT id FROM invoke.participante WHERE usuario_uid = %s", (u.uid,))
    est = None
    if estudio not in (None, "", "todos"):
        try:
            est = int(estudio)
        except ValueError:
            raise ErrorHttp(400, "estudio inválido") from None
    if not p:
        d, h = rango(desde, hasta)
        return {"desde": d.isoformat(), "hasta": h.isoformat(), "estudio": est, "estudios": [],
                "total": _con_tasa({"completas": 0, "horas_sesion": 0, "horas_en_llamada": 0}),
                "telefono": [], "encuesta": [], "administrativas": 0}
    return calcular(cur, p["id"], desde, hasta, est)


# ───────────────────────────── C62: desde la tarjeta de la sala ─────────────────────────────

def de_puesto(cur, estudio_id: int, participante_id: int) -> dict:
    """C62: lo mismo que el encuestador ve de sí mismo (R62.1), para el supervisor que toca su tarjeta.

    Las mismas funciones de C54 con otro participante: acotadas al estudio que se está mirando y al
    turno de hoy, en la zona del estudio (P-C62). Al lado, el promedio de la sala en ese turno
    (R62.4), de `invoke.productividad`: completas y horas por encuestador que trabajó hoy en el
    estudio, y la tasa sobre las sumas, no el promedio de las tasas. Quién puede lo dice la ruta
    (R62.3: supervisión y administración)."""
    est = db.uno(cur, """SELECT id, codigo, nombre, zona_horaria, (clock_timestamp() AT TIME ZONE zona_horaria)::date AS hoy
                         FROM invoke.estudio WHERE id = %s""", (estudio_id,))
    if not est:
        raise ErrorHttp(404, "estudio inexistente")
    p = db.uno(cur, "SELECT id, nombre FROM invoke.participante WHERE id = %s", (participante_id,))
    if not p:
        raise ErrorHttp(404, "ese puesto no existe")
    hoy = est["hoy"].isoformat()
    d = calcular(cur, participante_id, hoy, hoy, estudio_id)
    filas = db.todos(cur, """SELECT x.completas, x.horas_sesion FROM invoke.productividad(
                                 %(e)s, (%(d)s::date::timestamp AT TIME ZONE %(z)s), ((%(d)s::date + 1)::timestamp AT TIME ZONE %(z)s)) x""",
                     {"e": estudio_id, "d": hoy, "z": est["zona_horaria"]})
    d["sala"] = promedio_sala(filas)
    d["encuestador"] = {"participante_id": p["id"], "nombre": p["nombre"]}
    d["estudio_info"] = {"id": est["id"], "codigo": est["codigo"], "nombre": est["nombre"], "zona_horaria": est["zona_horaria"]}
    return d


def promedio_sala(filas: list[dict]) -> dict:
    """R62.4: por encuestador que trabajó en el turno. Sin nadie, todo en None."""
    n = len(filas)
    if not n:
        return {"encuestadores": 0, "completas": None, "horas_sesion": None, "completas_por_hora": None}
    completas = sum(int(f["completas"]) for f in filas)
    horas = sum(float(f["horas_sesion"]) for f in filas)
    return {"encuestadores": n, "completas": round(completas / n, 1), "horas_sesion": round(horas / n, 2),
            "completas_por_hora": formulas.productividad(completas, horas, 0)["completas_por_hora"]}
