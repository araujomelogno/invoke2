"""Carga de guías (phonebook).

CSV con encabezado. Cada columna tiene exactamente un destino (C12):

    telefono      uno o más teléfonos del caso (telefono, telefono2…)
    reservada     identificador, estrato, area, sustituto o grupo_sustituto
    propiedad     una propiedad del catálogo de propiedades de guía (invoke.propiedad_guia);
                  en las categóricas, cada valor del archivo va a una categoría canónica o a
                  ninguna («no mapear»)
    ficha         solo para la ficha: se muestra al encuestador y nada más (caso.propiedades)
    ignorar       no entra

Todo lo que el cuestionario o una cuota vayan a usar tiene que estar en el catálogo. El sistema
propone el destino de cada columna (analizar_guia); quien carga lo confirma y recién entonces la
carga lo aplica. Sin mapeo explícito, cargar_guia hace lo de siempre: teléfonos y reservadas por
nombre, el resto solo para la ficha; nunca aplica una sugerencia del catálogo por su cuenta.
"""
from __future__ import annotations

import csv
import io
import re
import secrets
from collections import Counter

from .. import db
from ..dominio import telefonia
from ..dominio.cuestionario import RESERVADAS_GUIA
from ..enrutador import ErrorHttp
from . import propiedades

RESERVADAS = ("identificador", "estrato", "area", "sustituto", "grupo_sustituto")
DESTINOS = ("telefono", "reservada", "propiedad", "ficha", "ignorar")
MAX_VALORES = 300       # valores distintos que se ofrecen para mapear en una columna categórica
MAX_EJEMPLOS = 50       # líneas de ejemplo por problema en la revisión
_NUMERO = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")


# ───────────────────────────── el archivo ─────────────────────────────

def _leer_csv(contenido_csv: str, separador: str | None) -> tuple[str, list[str], list[tuple[int, dict[str, str]]]]:
    contenido_csv = contenido_csv.lstrip("﻿")
    if separador is None:
        primera = contenido_csv.split("\n", 1)[0]
        separador = ";" if primera.count(";") > primera.count(",") else ","
    lector = csv.DictReader(io.StringIO(contenido_csv), delimiter=separador)
    columnas = [(c or "").strip() for c in (lector.fieldnames or [])]
    if not columnas:
        raise ErrorHttp(400, "el archivo está vacío o no tiene encabezado")
    if len(set(columnas)) != len(columnas) or "" in columnas:
        raise ErrorHttp(400, "el encabezado tiene columnas sin nombre o repetidas")
    filas = [(n, {(k or "").strip(): (v or "").strip() for k, v in fila.items() if k is not None})
             for n, fila in enumerate(lector, start=2)]
    return separador, columnas, filas


def numero(valor: str) -> float | None:
    """Coma o punto decimal; nada de separadores de miles. Lo que no se lee, None."""
    v = valor.replace(" ", "")
    return float(v.replace(",", ".")) if _NUMERO.match(v) else None


# ───────────────────────────── la regla del teléfono ─────────────────────────────

def regla_telefono(cur, estudio_id: int | None = None) -> dict:
    """La regla de los teléfonos de la guía dicha en palabras: los tipos de número que se cargan
    en la guía (invoke.tipo_numero, C17), con sus largos y prefijos sacados del patrón, y ejemplos
    que pasan por las mismas funciones. No se escribe aparte: si un tipo cambia, el texto cambia.

    C64: con estudio, solo los tipos que ese estudio disca; `no_habilitados` nombra los nacionales que
    no disca y `exterior` cuenta los destinos del exterior que disca y los que no."""
    r = db.uno(cur, "SELECT invoke.regla_telefono(%s::bigint) AS r", (estudio_id,))["r"]
    ejemplos = db.todos(cur, "SELECT * FROM invoke.ejemplos_telefono(%s::bigint)", (estudio_id,))
    tipos = [{**t, "texto": tipo_en_palabras(t)} for t in r["tipos"]]
    texto = ("Después de quitar espacios, puntos, guiones, paréntesis, el prefijo del país (+598 o 00598) "
             "y el 0 inicial, el número tiene que ser de uno de estos tipos: "
             + "; ".join(t["texto"] for t in tipos) + ".")
    if r["no_se_cargan"]:
        texto += (f" {_y(r['no_se_cargan'])} no se {'carga' if len(r['no_se_cargan']) == 1 else 'cargan'} "
                  "en la guía: se discan a mano desde el puesto.")
    if estudio_id is not None:
        no = list(r["no_habilitados"])
        if r["exterior"]["no_habilitados"]:
            no.append("otros números del exterior" if r["exterior"]["habilitados"] else "números del exterior")
        if no:
            texto += (f" Este estudio no disca {_y(no)}: un administrador los habilita en los parámetros del "
                      "estudio.")
    return {"largos": r["largos"], "tipos": tipos, "no_se_cargan": r["no_se_cargan"],
            "no_habilitados": r["no_habilitados"], "exterior": r.get("exterior"), "texto": texto,
            "acepta": [e for e in ejemplos if e["discable"]], "rechaza": [e for e in ejemplos if not e["discable"]]}


def tipo_en_palabras(t: dict, con_ejemplo: bool = True) -> str:
    """«Fijo: 8 dígitos que empiezan con 2 o 4 (ej. 2400 1234)»; sin ejemplo ni nombre,
    «8 dígitos que empiezan con 2 o 4»."""
    pre = _prefijos(t["prefijos"])
    forma = f"{_o(t['largos'])} dígitos{f' que empiezan con {pre}' if pre else ''}"
    return f"{t['nombre']}: {forma} (ej. {t['ejemplo']})" if con_ejemplo else forma


def _prefijos(xs: list[str]) -> str:
    """Los prefijos en pocas palabras: 900 a 908 en vez de nueve números seguidos."""
    if len(xs) > 2 and all(len(x) == len(xs[0]) for x in xs):
        ns = sorted(int(x) for x in xs)
        if ns == list(range(ns[0], ns[-1] + 1)):
            return f"{xs[0]} a {xs[-1]}"
    return _o(xs)


def _o(xs: list) -> str:
    xs = [str(x) for x in xs]
    return " o ".join(xs) if len(xs) < 3 else ", ".join(xs[:-1]) + " o " + xs[-1]


def _y(xs: list) -> str:
    xs = [str(x) for x in xs]
    return " y ".join(xs) if len(xs) < 3 else ", ".join(xs[:-1]) + " y " + xs[-1]


def _discables(cur, tels: list[str], regla: dict | None = None,
               estudio_id: int | None = None) -> tuple[list[str], list[dict]]:
    """Separa los teléfonos de una fila en los que se cargan (sin repetir el mismo número escrito
    de dos formas) y los que no, con el motivo. Decide la base, no Python (regla 3). C64: en ese
    estudio, que puede no discar algún tipo."""
    regla = regla or regla_telefono(cur, estudio_id)
    filas = db.todos(cur, _CLASIFICAR_TELEFONOS, {"tels": tels, "estudio": estudio_id})
    buenos: dict[str, str] = {}
    malos: list[dict] = []
    for f in filas:
        if f["cargable"]:
            buenos.setdefault(f["normalizado"], f["numero"])
            continue
        malos.append({"numero": f["numero"], "motivo": _motivo(f, regla)})
    return list(buenos.values()), malos


# Cada teléfono con lo que hace falta para decidir y explicar: lo decide la base.
_CLASIFICAR_TELEFONOS = """
    SELECT t.numero, n.normalizado, invoke.telefono_cargable(n.normalizado, %(estudio)s::bigint) AS cargable,
           tn.nombre AS tipo, tn.carga_en_guia, invoke.tipo_en_regla(%(estudio)s::bigint, tn.clave) AS habilitado,
           invoke.numero_es_prohibido(n.normalizado) AS prohibido
    FROM unnest(%(tels)s::text[]) WITH ORDINALITY AS t(numero, i)
    CROSS JOIN LATERAL (SELECT invoke.normalizar_telefono(t.numero) AS normalizado) n
    LEFT JOIN invoke.tipo_numero tn ON tn.clave = invoke.tipo_de_numero(n.normalizado)
    ORDER BY t.i"""


def _motivo(f: dict, regla: dict) -> str:
    """Por qué un teléfono no entra en la guía, en palabras de quien la carga."""
    norm = f["normalizado"]
    if not norm:
        return "no tiene dígitos"
    if f["prohibido"]:
        return f"{norm} está en la lista de números que nunca se discan"
    if f["tipo"] and not f["habilitado"]:
        # R64.3: no es un teléfono inválido; es de un tipo que este estudio no disca.
        return (f"{norm} es de tipo «{f['tipo']}», que este estudio no disca: un administrador lo habilita "
                "en los parámetros del estudio")
    if f["tipo"]:
        return f"{norm} es de tipo «{f['tipo']}»: se puede discar a mano desde el puesto, no cargar en la guía"
    if len(norm) not in regla["largos"]:
        return f"queda en {len(norm)} dígitos ({norm}); un número de la guía tiene {_o(regla['largos'])}"
    return f"{norm} no es de ningún tipo de la guía ({'; '.join(t['texto'] for t in regla['tipos'])})"


# ───────────────────────────── el mapeo ─────────────────────────────

def _sugerir(columna: str, catalogo: list[dict]) -> dict:
    """Destino propuesto para una columna. Coincidencia sin mayúsculas, tildes ni espacios."""
    p = propiedades.plano(columna)
    if p.startswith("telefono"):
        return {"destino": "telefono"}
    for r in RESERVADAS:
        if p == propiedades.plano(r):
            return {"destino": "reservada", "reservada": r}
    for prop in catalogo:
        if p in (propiedades.plano(prop["clave"]), propiedades.plano(prop["etiqueta"])):
            return {"destino": "propiedad", "propiedad": prop["clave"]}
    return {"destino": "ficha"}


def _sugerir_categoria(valor: str, prop: dict) -> str | None:
    p = propiedades.plano(valor)
    return next((c["clave"] for c in prop["categorias"]
                 if p and p in (propiedades.plano(c["clave"]), propiedades.plano(c["etiqueta"]))), None)


def _mapeo_por_defecto(columnas: list[str]) -> dict:
    """Lo de siempre, sin catálogo: teléfonos y reservadas por nombre, el resto a la ficha. C105: la principal es la
    primera columna de teléfono."""
    return _marcar_principal({c: _sugerir(c, []) for c in columnas})


def _marcar_principal(mapa: dict) -> dict:
    """C105, R105.1 (DI-258): sin una columna elegida, la principal es la primera columna de teléfono en el orden de la
    carga (`_columnas_telefono`), la que hasta C105 quedaba con orden 1."""
    cols = _columnas_telefono(mapa)
    if cols and not any(mapa[c].get("principal") for c in cols):
        mapa[cols[0]]["principal"] = True
    return mapa


def _resolver_mapeo(cur, columnas: list[str], mapeo: dict) -> tuple[dict, dict]:
    """Valida el mapeo contra el archivo y el catálogo activo. Devuelve el mapeo por columna y
    las propiedades usadas, por clave."""
    catalogo = {p["clave"]: p for p in propiedades.listar(cur, solo_activas=True)}
    sobran = set(mapeo) - set(columnas)
    if sobran:
        raise ErrorHttp(400, f"el mapeo nombra columnas que el archivo no tiene: {', '.join(sorted(sobran))}")
    faltan = [c for c in columnas if c not in mapeo]
    if faltan:
        raise ErrorHttp(400, f"cada columna necesita un destino; faltan: {', '.join(faltan)}")
    usadas: dict[str, dict] = {}
    reservadas: set[str] = set()
    resuelto: dict[str, dict] = {}
    for col in columnas:
        m = mapeo[col] or {}
        destino = m.get("destino")
        if destino not in DESTINOS:
            raise ErrorHttp(400, f"la columna «{col}» tiene un destino desconocido")
        r = {"destino": destino}
        # C105, R105.1: la columna de teléfono que es la principal. Solo una, y solo de teléfono.
        if m.get("principal"):
            if destino != "telefono":
                raise ErrorHttp(400, f"la columna «{col}» no es de teléfono: no puede ser la principal")
            r["principal"] = True
        if destino == "reservada":
            if m.get("reservada") not in RESERVADAS:
                raise ErrorHttp(400, f"la columna «{col}» va a una columna reservada que no existe")
            if m["reservada"] in reservadas:
                raise ErrorHttp(400, f"dos columnas van a «{m['reservada']}»")
            reservadas.add(m["reservada"])
            r["reservada"] = m["reservada"]
        elif destino == "propiedad":
            prop = catalogo.get(m.get("propiedad") or "")
            if not prop:
                raise ErrorHttp(400, f"la columna «{col}» va a una propiedad que no está en el catálogo o está desactivada")
            if prop["clave"] in usadas:
                raise ErrorHttp(400, f"dos columnas van a la propiedad «{prop['etiqueta']}»")
            usadas[prop["clave"]] = prop
            r["propiedad"] = prop["clave"]
            if prop["tipo"] == "categorica":
                cats = {c["clave"]: c["id"] for c in prop["categorias"]}
                valores: dict[str, int | None] = {}
                for valor, clave in (m.get("valores") or {}).items():
                    if clave in (None, ""):
                        valores[valor] = None
                    elif clave in cats:
                        valores[valor] = cats[clave]
                    else:
                        raise ErrorHttp(400, f"«{valor}» de la columna «{col}» va a una categoría que «{prop['etiqueta']}» no tiene o está desactivada")
                r["valores"] = valores
        resuelto[col] = r
    if not any(r["destino"] == "telefono" for r in resuelto.values()):
        raise ErrorHttp(400, "el CSV necesita al menos una columna de teléfono")
    principales = [c for c, r in resuelto.items() if r.get("principal")]
    if len(principales) > 1:
        raise ErrorHttp(400, f"solo una columna de teléfono es la principal: se marcaron {_y([f'«{c}»' for c in principales])}")
    return _marcar_principal(resuelto), usadas


def _columnas_telefono(mapa: dict) -> list[str]:
    return sorted((c for c, m in mapa.items() if m["destino"] == "telefono"), key=lambda k: (len(k), k.lower()))


def _columna_principal(mapa: dict) -> str | None:
    return next((c for c in _columnas_telefono(mapa) if mapa[c].get("principal")), None)


def _columnas_telefono_en_orden(mapa: dict) -> list[str]:
    """C105, R105.1 (DI-258): la principal primero (queda con orden 1 y la base la marca principal: es el primer
    teléfono del caso) y las secundarias en el orden de siempre."""
    p = _columna_principal(mapa)
    return ([p] if p else []) + [c for c in _columnas_telefono(mapa) if c != p]


def _valor_propiedad(prop: dict, m: dict, crudo: str) -> dict:
    """La fila de caso_propiedad para un valor del archivo. Sin mapear o ilegible: solo el crudo."""
    v = {"categoria_id": None, "valor_num": None, "valor_texto": None, "valor_crudo": crudo}
    if prop["tipo"] == "categorica":
        v["categoria_id"] = m["valores"].get(crudo)
    elif prop["tipo"] == "numerica":
        v["valor_num"] = numero(crudo)
    else:
        v["valor_texto"] = crudo
    return v


# ───────────────────────────── la revisión ─────────────────────────────

def _revision(cur, filas: list[tuple[int, dict[str, str]]], mapa: dict, usadas: dict, regla: dict,
              estudio_id: int | None = None) -> dict:
    """Todo lo que va a quedar mal, antes de ingestar: teléfonos no discables, líneas que no
    entran, teléfonos repetidos (C61), valores categóricos sin mapear, numéricos ilegibles y
    columnas ignoradas."""
    cols_tel = _columnas_telefono_en_orden(mapa)
    principal = _columna_principal(mapa)
    todos = sorted({f[c] for _, f in filas for c in cols_tel if f.get(c)})
    estado = {x["numero"]: x for x in db.todos(cur, _CLASIFICAR_TELEFONOS, {"tels": todos, "estudio": estudio_id})}
    malos: list[dict] = []
    sin_tel: list[dict] = []
    for n, f in filas:
        tels = [f[c] for c in cols_tel if f.get(c)]
        if not tels:
            sin_tel.append({"linea": n, "motivo": "sin teléfono"})
            continue
        m = [{"linea": n, "numero": t, "motivo": _motivo(estado[t], regla)}
             for t in tels if not estado[t]["cargable"]]
        malos.extend(m)
        if len(m) == len(tels):
            sin_tel.append({"linea": n, "motivo": "ningún teléfono discable"})
    # Los valores se cuentan sobre las líneas que van a ser un caso: los de una línea que no
    # entra no le faltan a nadie.
    no_entran = {x["linea"] for x in sin_tel}
    filas = [(n, f) for n, f in filas if n not in no_entran]
    # C105 (DI-258): las líneas que entran sin su teléfono principal (vacío o que no se carga): hace de principal el
    # primer secundario que se carga. Es un dato, no un problema.
    sin_principal = [{"linea": n, "numero": f.get(principal, "")} for n, f in filas
                     if not f.get(principal) or not estado[f[principal]]["cargable"]]
    repetidos = _repetidos(cur, estudio_id, [(n, t) for n, f in filas for c in cols_tel
                                             if (t := f.get(c)) and estado[t]["cargable"]])
    categoricas, numericas = [], []
    for col, m in mapa.items():
        if m["destino"] != "propiedad":
            continue
        prop = usadas[m["propiedad"]]
        if prop["tipo"] == "categorica":
            sin = Counter()
            lineas: dict[str, list[int]] = {}
            for n, f in filas:
                v = f.get(col, "")
                if v and m["valores"].get(v) is None:
                    sin[v] += 1
                    lineas.setdefault(v, []).append(n)
            if sin:
                categoricas.append({"columna": col, "propiedad": prop["clave"], "etiqueta": prop["etiqueta"],
                                    "filas": sum(sin.values()),
                                    "valores": [{"valor": v, "filas": k, "lineas": lineas[v][:5]} for v, k in sin.most_common()]})
        elif prop["tipo"] == "numerica":
            ilegibles = [{"linea": n, "valor": f[col]} for n, f in filas if f.get(col) and numero(f[col]) is None]
            if ilegibles:
                numericas.append({"columna": col, "propiedad": prop["clave"], "etiqueta": prop["etiqueta"],
                                  "filas": len(ilegibles), "ejemplos": ilegibles[:MAX_EJEMPLOS]})
    return {
        "filas": len(filas) + len(no_entran),
        "telefonos_no_discables": {"total": len(malos), "filas": len({x["linea"] for x in malos}), "ejemplos": malos[:MAX_EJEMPLOS]},
        "lineas_que_no_entran": {"total": len(sin_tel), "ejemplos": sin_tel[:MAX_EJEMPLOS]},
        "telefonos_repetidos": repetidos,
        "categoricas_sin_mapear": categoricas,
        "numericas_ilegibles": numericas,
        "columnas_ignoradas": [c for c, m in mapa.items() if m["destino"] == "ignorar"],
        "principal": {"columna": principal, "sin_principal": {"total": len(sin_principal), "ejemplos": sin_principal[:MAX_EJEMPLOS]}},
    }


def _repetidos(cur, estudio_id: int | None, telefonos: list[tuple[int, str]]) -> dict:
    """C61, R61.3: cuántas líneas chocan con un teléfono que ya está en el estudio o en una línea
    anterior del archivo. La cuenta la hace la base, en el mismo orden que la carga
    (invoke.revisar_repetidos). Con el parámetro apagado es un dato: esas líneas entran igual."""
    vacio = {"impedidos": False, "filas": 0, "ejemplos": []}
    if estudio_id is None:
        return vacio
    est = db.uno(cur, "SELECT impedir_telefonos_repetidos FROM invoke.estudio WHERE id = %s", (estudio_id,))
    if not est:
        raise ErrorHttp(404, "estudio inexistente")
    choques = db.todos(cur, "SELECT * FROM invoke.revisar_repetidos(%s, %s, %s)",
                       (estudio_id, [n for n, _ in telefonos], [t for _, t in telefonos])) if telefonos else []
    return {"impedidos": est["impedir_telefonos_repetidos"], "filas": len(choques),
            "ejemplos": [{"linea": c["linea"], "numero": c["numero"], "caso_id": c["caso_id"], "linea_previa": c["linea_previa"],
                          "motivo": c["motivo"]} for c in choques[:MAX_EJEMPLOS]]}


def _cuentas(rev: dict) -> dict:
    """Las cuentas de la revisión, para el resumen de la carga y el evento muestra_cargada."""
    return {"telefonos_no_discables": rev["telefonos_no_discables"]["total"],
            "lineas_que_no_entran": rev["lineas_que_no_entran"]["total"],
            "telefonos_repetidos": rev["telefonos_repetidos"]["filas"],
            "repetidos_impedidos": rev["telefonos_repetidos"]["impedidos"],
            "categoricas_sin_mapear": {x["propiedad"]: x["filas"] for x in rev["categoricas_sin_mapear"]},
            "numericas_ilegibles": {x["propiedad"]: x["filas"] for x in rev["numericas_ilegibles"]},
            "columnas_ignoradas": rev["columnas_ignoradas"],
            "principal": rev["principal"]["columna"], "sin_principal": rev["principal"]["sin_principal"]["total"]}


def analizar_guia(cur, contenido_csv: str, mapeo: dict | None = None, *, separador: str | None = None,
                  estudio_id: int | None = None) -> dict:
    """El paso de mapeo y la revisión. No escribe nada.

    Sin mapeo devuelve las columnas con el destino propuesto y, en cada una, los valores distintos
    con su cantidad y la categoría propuesta para cada propiedad categórica del catálogo: la
    pantalla preselecciona, quien carga confirma. Con mapeo devuelve además la revisión."""
    separador, columnas, filas = _leer_csv(contenido_csv, separador)
    catalogo = propiedades.listar(cur, solo_activas=True)
    salida_cols = []
    for col in columnas:
        cuenta = Counter(f.get(col, "") for _, f in filas if f.get(col))
        valores = [{"valor": v, "filas": k} for v, k in cuenta.most_common(MAX_VALORES)]
        salida_cols.append({
            "columna": col, "sugerido": _sugerir(col, catalogo), "distintos": len(cuenta), "vacios": len(filas) - sum(cuenta.values()),
            "valores": valores,
            # Para cada propiedad categórica, la categoría propuesta de cada valor (si coincide).
            "categorias_sugeridas": {p["clave"]: {v["valor"]: s for v in valores if (s := _sugerir_categoria(v["valor"], p))}
                                     for p in catalogo if p["tipo"] == "categorica"},
            "ejemplo": next((f[col] for _, f in filas if f.get(col)), ""),
        })
    regla = regla_telefono(cur, estudio_id)
    # C105, R105.1: la columna de teléfono que viene marcada como principal (la primera en el orden de la carga).
    sugeridas = {c["columna"]: c["sugerido"] for c in salida_cols}
    r = {"separador": separador, "filas": len(filas), "columnas": salida_cols, "catalogo": catalogo,
         "reservadas": list(RESERVADAS), "regla_telefono": regla,
         "principal_sugerido": next(iter(_columnas_telefono(sugeridas)), None)}
    if mapeo is not None:
        mapa, usadas = _resolver_mapeo(cur, columnas, mapeo)
        r["revision"] = _revision(cur, filas, mapa, usadas, regla, estudio_id)
    return r


# ───────────────────────────── la carga ─────────────────────────────

def cargar_guia(cur, estudio_id: int, nombre: str, contenido_csv: str, autor: str, *,
                prioridad: int = 0, tope_fuera_marco: float | None = None,
                origen: str = "marco", separador: str | None = None, semilla: int | None = None,
                mapeo: dict | None = None, de_suplentes: bool = False) -> dict:
    """Carga una guía. El orden aleatorio de cada caso se deriva de (semilla, número de
    línea) (encargo de cierre H3): la misma guía con la misma semilla da el mismo orden.
    Sin semilla se genera una, que queda en la guía y en el evento 'muestra_cargada'.

    `mapeo` es el que confirmó quien carga (C12): {columna: {destino, reservada?, propiedad?,
    valores?}}. Sin mapeo, el de siempre (_mapeo_por_defecto). El resumen repite las cuentas de
    la revisión.

    C93, R93.3: `de_suplentes` marca la guía como reserva de suplentes. Sus casos nacen inactivos y
    entran solo por un relevo. En uno a uno la base exige que cada fila traiga la ranura de un titular
    que existe (R93.6); el motivo vuelve en `rechazadas`, como el de cualquier fila mal formada."""
    if origen not in ("marco", "lista_externa"):
        raise ErrorHttp(400, "una guía cargada es del marco o una lista externa")
    if de_suplentes:
        est = db.uno(cur, "SELECT sustitutos_habilitados FROM invoke.estudio WHERE id = %s", (estudio_id,))
        if not est or not est["sustitutos_habilitados"]:
            raise ErrorHttp(400, "Este estudio no usa suplentes: prendé «Usa grupos de sustitutos» antes de cargar una guía de suplentes.")
        if origen != "marco":
            raise ErrorHttp(400, "una guía de suplentes es parte del marco: no puede ser una lista externa")
    separador, columnas, filas = _leer_csv(contenido_csv, separador)
    if mapeo is None:
        if not any(propiedades.plano(c).startswith("telefono") for c in columnas):
            raise ErrorHttp(400, "el CSV necesita al menos una columna telefono")
        mapa, usadas = _mapeo_por_defecto(columnas), {}
    else:
        mapa, usadas = _resolver_mapeo(cur, columnas, mapeo)
    if semilla is None:
        semilla = secrets.randbits(52)
    if not 0 <= int(semilla) < 2**63:
        raise ErrorHttp(400, "la semilla tiene que ser un entero no negativo")
    regla = regla_telefono(cur, estudio_id)
    revision = _revision(cur, filas, mapa, usadas, regla, estudio_id)
    guia = db.uno(cur, """INSERT INTO invoke.guia (estudio_id, nombre, prioridad, tope_fuera_marco, semilla, de_suplentes)
                          VALUES (%s, %s, %s, %s, %s, %s) RETURNING *""",
                  (estudio_id, nombre, prioridad, tope_fuera_marco, int(semilla), bool(de_suplentes)))
    cols_tel = _columnas_telefono_en_orden(mapa)
    principal = _columna_principal(mapa)
    sin_principal = 0
    reservada = {m["reservada"]: c for c, m in mapa.items() if m["destino"] == "reservada"}
    cols_ficha = [c for c, m in mapa.items() if m["destino"] == "ficha"]
    cols_prop = [(c, m, usadas[m["propiedad"]]) for c, m in mapa.items() if m["destino"] == "propiedad"]
    casos = telefonos = valores = repetidas = 0
    rechazadas: list[dict] = []
    invalidos: list[dict] = []
    for n, fila in filas:
        res = {r: fila.get(c, "") for r, c in reservada.items()}
        tels = [fila[c] for c in cols_tel if fila.get(c)]
        if not tels:
            rechazadas.append({"linea": n, "motivo": "sin teléfono"})
            continue
        if bool(res.get("sustituto")) != bool(res.get("grupo_sustituto")):
            rechazadas.append({"linea": n, "motivo": "sustituto sin grupo (o al revés)"})
            continue
        # C9: un teléfono que no normaliza a algo discable se informa acá, al cargar, y no
        # gasta un intento después. La regla es de la base (invoke.telefono_cargable, C17).
        tels, malos = _discables(cur, tels, regla, estudio_id)
        if not tels:
            rechazadas.append({"linea": n, "motivo": "ningún teléfono discable: "
                               + "; ".join(f"{m['numero']} ({m['motivo']})" for m in malos)})
            continue
        invalidos.extend({"linea": n, **m} for m in malos)
        # Solo para la ficha: con el nombre de la columna en minúsculas, como antes.
        ficha = {c.lower(): fila[c] for c in cols_ficha if fila.get(c)}
        cur.execute("SAVEPOINT fila")
        try:
            caso = db.uno(cur, """
                INSERT INTO invoke.caso (estudio_id, guia_id, origen, usuario_creador, identificador, propiedades,
                                         estrato, area, sustituto, grupo_sustituto, posicion)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (estudio_id, guia["id"], origen, autor if origen == "lista_externa" else None,
                 res.get("identificador") or None, db.Jsonb(ficha), res.get("estrato") or None,
                 res.get("area") or None, res.get("sustituto") or None,
                 int(res["grupo_sustituto"]) if res.get("grupo_sustituto") else None, n))
            for orden, t in enumerate(tels, start=1):
                cur.execute("""INSERT INTO invoke.telefono (caso_id, estudio_id, numero, orden)
                               VALUES (%s, %s, %s, %s)""", (caso["id"], estudio_id, t, orden))
            k = 0
            for col, m, prop in cols_prop:
                if not fila.get(col):
                    continue
                v = _valor_propiedad(prop, m, fila[col])
                cur.execute("""INSERT INTO invoke.caso_propiedad (caso_id, propiedad_id, categoria_id, valor_num, valor_texto, valor_crudo)
                               VALUES (%s, %s, %s, %s, %s, %s)""",
                            (caso["id"], prop["id"], v["categoria_id"], v["valor_num"], v["valor_texto"], v["valor_crudo"]))
                k += 1
            cur.execute("RELEASE SAVEPOINT fila")
            # C105 (DI-258): la principal no se cargó en esta línea; hace de principal el primer secundario.
            if not fila.get(principal) or tels[0] != fila[principal]:
                sin_principal += 1
            casos += 1
            telefonos += len(tels)
            valores += k
        except Exception as e:  # noqa: BLE001 - la fila se reporta y se sigue
            cur.execute("ROLLBACK TO SAVEPOINT fila")
            diag = getattr(e, "diag", None)
            motivo = getattr(diag, "message_primary", None) or str(e)
            # C61, R61.2: el teléfono que ya está en el estudio lo rechaza la base, y dice con qué caso choca.
            if getattr(diag, "sqlstate", None) == "23505" and "teléfonos repetidos" in motivo:
                repetidas += 1
            rechazadas.append({"linea": n, "motivo": motivo})
    en_lista_negra = db.uno(cur, """
        SELECT count(DISTINCT t.caso_id) AS n FROM invoke.telefono t
        JOIN invoke.caso c ON c.id = t.caso_id
        JOIN invoke.lista_negra l ON l.numero_normalizado = t.numero_normalizado
        WHERE c.guia_id = %s""", (guia["id"],))["n"]
    resumen = {"guia_id": guia["id"], "semilla": int(semilla), "casos": casos, "telefonos": telefonos,
               "valores_de_propiedades": valores,
               "rechazadas": rechazadas[:200], "total_rechazadas": len(rechazadas), "rechazadas_por_repetido": repetidas,
               "telefonos_invalidos": invalidos[:200], "total_telefonos_invalidos": len(invalidos),
               "casos_con_numero_en_lista_negra": en_lista_negra,
               "principal": principal, "sin_principal": sin_principal,
               "revision": _cuentas(revision),
               "mapeo": {c: {k: v for k, v in m.items() if k != "valores"} for c, m in mapa.items()}}
    db.evento(cur, "muestra_cargada", estudio_id=estudio_id, autor=autor,
              datos={k: v for k, v in resumen.items() if k not in ("rechazadas", "telefonos_invalidos")}
              | {"nombre": nombre, "origen": origen, "de_suplentes": bool(de_suplentes)})
    return resumen


def actualizar_guia(cur, guia_id: int, datos: dict, autor: str | None = None) -> dict:
    """Editar una guía. C22: activarla o desactivarla deja un hecho con quién (lo escribe la base,
    R22.2); al desactivarla, `liberar_reservas` libera además sus reservas (R22.5). Sin eso las
    reservas se conservan (R22.4, P-C22b): si se reactiva en el día, siguen siendo de quien las tenía."""
    campos = {k: v for k, v in datos.items() if k in ("nombre", "prioridad", "activa", "tope_fuera_marco", "agendar_por_grupo")}
    liberar = bool(datos.get("liberar_reservas"))
    if not campos:
        raise ErrorHttp(400, "nada para actualizar")
    if liberar and campos.get("activa") is not False:
        raise ErrorHttp(400, "las reservas de una guía se liberan solo al desactivarla")
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (autor or "sistema",))
    sets = ", ".join(f"{k} = %s" for k in campos)
    g = db.uno(cur, f"UPDATE invoke.guia SET {sets} WHERE id = %s RETURNING *", (*campos.values(), guia_id))
    if not g:
        raise ErrorHttp(404, "guía inexistente")
    if liberar:
        g["reservas_liberadas"] = db.uno(cur, "SELECT invoke.liberar_reservas_guia(%s, %s) AS n",
                                         (guia_id, autor or "sistema"))["n"]
    return g


def consecuencias_desactivar_guia(cur, guia_id: int) -> dict:
    """C22, R22.1: lo que deja de entregarse si se desactiva la guía, calculado en el momento."""
    g = db.uno(cur, "SELECT nombre, activa FROM invoke.guia WHERE id = %s", (guia_id,))
    if not g:
        raise ErrorHttp(404, "guía inexistente")
    c = db.uno(cur, "SELECT * FROM invoke.consecuencias_desactivar_guia(%s)", (guia_id,))
    return {**c, "nombre": g["nombre"], "activa": g["activa"], "texto": texto_consecuencias_guia(c)}


def texto_consecuencias_guia(c: dict) -> str:
    """«Esta guía tiene 12 casos agendados, 5 de ellos reservados para un encuestador. Mientras esté
    desactivada no se van a entregar.» Vacío si no tiene ninguno: se desactiva sin diálogo."""
    n, r = c.get("agendados") or 0, c.get("reservados") or 0
    if not n:
        return ""
    casos = "un caso agendado" if n == 1 else f"{n} casos agendados"
    if r == n:
        res = ", reservado para un encuestador" if n == 1 else ", todos reservados para un encuestador"
    elif r:
        res = f", {'uno' if r == 1 else r} de ellos {'reservado' if r == 1 else 'reservados'} para un encuestador"
    else:
        res = ""
    return f"Esta guía tiene {casos}{res}. Mientras esté desactivada no se {'va' if n == 1 else 'van'} a entregar."


def propiedades_del_caso(cur, caso_id: int) -> list[dict]:
    """Las filas de caso_propiedad de un caso, en la forma que usa guia_del_caso."""
    return propiedades_de_casos(cur, [caso_id]).get(caso_id, [])


def propiedades_de_casos(cur, ids: list[int]) -> dict[int, list[dict]]:
    """Lo mismo que propiedades_del_caso para muchos casos en una sola consulta (C85: la exportación)."""
    out: dict[int, list[dict]] = {}
    if not ids:
        return out
    for f in db.todos(cur, """
            SELECT v.caso_id, p.clave, p.tipo, v.valor_crudo AS crudo, c.clave AS categoria, c.etiqueta AS etiqueta_categoria,
                   v.valor_texto, v.valor_num
            FROM invoke.caso_propiedad v JOIN invoke.propiedad_guia p ON p.id = v.propiedad_id
            LEFT JOIN invoke.propiedad_categoria c ON c.id = v.categoria_id
            WHERE v.caso_id = ANY(%s)""", (list(ids),)):
        out.setdefault(f.pop("caso_id"), []).append(f)
    return out


def guia_del_caso(filas: list[dict], caso: dict | None = None) -> tuple[dict, dict]:
    """Lo que el motor del cuestionario recibe de la guía (C13), en sus dos formas.

    - valores, para las expresiones: la clave de la categoría, el número o el texto.
    - textos, para {guia.clave}: la etiqueta de la categoría, el número como vino, el texto.
    Un valor categórico sin mapear o un número ilegible no tienen valor: muestran vacío.

    Desde C14 suma las reservadas `estrato` y `area` del caso, como texto. Es lo mismo que arma
    invoke.caso_guia en la base para las cuotas: tests/test_c14.py verifica que coincidan.
    """
    valores: dict = {}
    textos: dict = {}
    for r in RESERVADAS_GUIA:
        if caso and caso.get(r) is not None:
            valores[r] = textos[r] = caso[r]
    for f in filas:
        if f["tipo"] == "categorica":
            if f.get("categoria") is None:
                continue
            valores[f["clave"]] = f["categoria"]
            textos[f["clave"]] = f.get("etiqueta_categoria") or f.get("valor") or f["categoria"]
        elif f["tipo"] == "numerica":
            n = f.get("valor_num")
            if n is None:
                continue
            valores[f["clave"]] = int(n) if n == int(n) else float(n)
            textos[f["clave"]] = f["crudo"]
        else:
            t = f.get("valor_texto")
            if t is None:
                continue
            valores[f["clave"]] = t
            textos[f["clave"]] = t
    return valores, textos


def telefonos_del_caso(cur, caso_id: int) -> list[dict]:
    """Los teléfonos del caso para las fichas del puesto y de la sala (C105, R105.1): el principal primero, después los
    secundarios por orden, cada uno con quién lo agregó si no vino en la guía y si hoy se puede discar
    (`invoke.telefonos_discables`, la misma regla que el discador).

    En una base anterior a la 0050 (los tests de migración, que corren este código sobre un esquema viejo, o una
    Function nueva antes de migrar) no hay `principal` ni `telefonos_discables`: hace de principal el de orden más bajo,
    que es el que marca la migración, y `discable` queda sin saber (None)."""
    con_0050 = db.uno(cur, "SELECT to_regprocedure('invoke.telefonos_discables(bigint,boolean)') IS NOT NULL AS si")["si"]
    principal = "t.principal" if con_0050 else "row_number() OVER (ORDER BY t.orden, t.id) = 1"
    discable = ("t.id IN (SELECT d.telefono_id FROM invoke.telefonos_discables(t.caso_id) d)" if con_0050
                else "NULL::boolean")
    return db.todos(cur, f"""
        SELECT t.id, t.numero, t.orden, {principal} AS principal, t.agregado_por, u.nombre AS agregado_por_nombre,
               {discable} AS discable,
               EXISTS (SELECT 1 FROM invoke.lista_negra l WHERE l.numero_normalizado = t.numero_normalizado) AS bloqueado,
               -- C77: reportado y sin validar todavía (sigue saliendo, R77.2). Es la vista
               -- invoke.lista_negra_pendientes escrita sobre el log.
               EXISTS (SELECT 1 FROM invoke.evento r
                       WHERE r.tipo = 'lista_negra_reporte' AND r.datos ->> 'numero_normalizado' = t.numero_normalizado
                         AND NOT EXISTS (SELECT 1 FROM invoke.evento x
                                         WHERE x.tipo IN ('lista_negra_validada', 'lista_negra_descartada')
                                           AND x.datos ->> 'numero_normalizado' = t.numero_normalizado AND x.id > r.id)) AS reportado
        FROM invoke.telefono t LEFT JOIN invoke.usuario u ON u.uid = t.agregado_por
        WHERE t.caso_id = %s ORDER BY 4 DESC, t.orden, t.id""", (caso_id,))


def eslabon_abierto(cur, caso_id: int) -> dict | None:
    """C105, R105.3: la cadena de discado abierta del caso ({raiz, n, por}) o None (`invoke.eslabon_abierto`). En una base
    anterior a la 0050 (los tests de migración o una Function nueva antes de migrar) no hay cadenas: None, sin fallar."""
    if not db.uno(cur, "SELECT to_regprocedure('invoke.eslabon_abierto(bigint)') IS NOT NULL AS si")["si"]:
        return None
    return db.uno(cur, "SELECT invoke.eslabon_abierto(%s::bigint) AS e", (caso_id,))["e"]


def _con_funcion(cur, firma: str) -> bool:
    """¿Existe la función? Los tests de migración corren este código sobre un esquema anterior a la 0050."""
    return db.uno(cur, "SELECT to_regprocedure(%s) IS NOT NULL AS si", (firma,))["si"]


def _con_columna(cur, relacion: str, columna: str) -> bool:
    """¿Tiene la columna? Como `_con_funcion`: los tests de migración corren este código sobre un esquema anterior (la
    vista `invoke.llamada` suma `causa_texto` en la 0053)."""
    return db.uno(cur, """SELECT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass(%s) AND attname = %s
                                         AND NOT attisdropped) AS si""", (relacion, columna))["si"]


def otros_numeros(cur, caso_id: int) -> list[dict]:
    """C105, R105.4: los números de «Llamar a otro número»: los teléfonos discables del caso menos el de su última
    llamada (los secundarios y, si fue a un secundario, también el principal), en el orden de las fichas
    (`invoke.otros_telefonos`). Ninguno si el caso está cerrado o llegó al tope de intentos."""
    if not _con_funcion(cur, "invoke.otros_telefonos(bigint,uuid)"):
        return []
    return db.todos(cur, """
        SELECT o.telefono_id AS id, o.numero, o.principal
        FROM invoke.otros_telefonos(%(c)s::bigint, (SELECT e.llamada_id FROM invoke.evento e
                                                    WHERE e.caso_id = %(c)s AND e.tipo = 'llamada_originada'
                                                      AND e.datos ->> 'tipo' = 'encuesta'
                                                    ORDER BY e.id DESC LIMIT 1)) o""", {"c": caso_id})


def entrevista_abierta(cur, caso_id: int, participante_id: int | None) -> str | None:
    """C105, R105.4: la llamada de la entrevista abierta del caso con ese encuestador (`invoke.entrevista_abierta`): la
    que retoma una llamada nueva. None si no hay."""
    if participante_id is None or not _con_funcion(cur, "invoke.entrevista_abierta(bigint,bigint)"):
        return None
    e = db.uno(cur, "SELECT invoke.entrevista_abierta(%s::bigint, %s::bigint)::text AS l", (caso_id, participante_id))["l"]
    return e


def cuestionario_del_caso(cur, caso_id: int) -> dict | None:
    """C106, R106.2: {id, version, nombre} de la versión con que sigue la entrevista del caso
    (invoke.cuestionario_de_entrevista): la de la entrevista empezada o, si no hay, la vigente del estudio."""
    if not _con_funcion(cur, "invoke.cuestionario_de_entrevista(bigint)"):
        return None
    return db.uno(cur, """SELECT q.id, q.version, b.nombre FROM invoke.cuestionario q
                          JOIN invoke.cuestionario_base b ON b.id = q.base_id
                          WHERE q.id = invoke.cuestionario_de_entrevista(%s::bigint)""", (caso_id,))


def ficha_caso(cur, caso_id: int) -> dict:
    caso = db.uno(cur, """
        SELECT c.*, ce.estado, ce.intentos, ce.ultima_disp_tel, ce.ultima_disp_enc, ce.agenda_desde, ce.agenda_hasta,
               ce.abandonada_previa, ce.disponible_desde,
               -- C30: el nombre de la muestra (la guía), en todos los modos. Un caso fuera de marco
               -- hereda la guía de su caso origen (crear_caso_fuera_de_marco), así que muestra la del origen.
               g.nombre AS muestra
        FROM invoke.caso c JOIN invoke.caso_estado ce ON ce.caso_id = c.id JOIN invoke.guia g ON g.id = c.guia_id
        WHERE c.id = %s""", (caso_id,))
    if not caso:
        raise ErrorHttp(404, "caso inexistente")
    # C12: las propiedades de guía del caso, en el orden del catálogo. En pantalla va la etiqueta
    # de la categoría; sin mapear o ilegible, el valor tal como vino.
    caso["propiedades_guia"] = db.todos(cur, """
        SELECT p.clave, p.etiqueta, p.tipo, v.valor_crudo AS crudo, c.clave AS categoria,
               COALESCE(c.etiqueta, v.valor_texto, v.valor_crudo) AS valor, v.valor_num, v.valor_texto
        FROM invoke.caso_propiedad v JOIN invoke.propiedad_guia p ON p.id = v.propiedad_id
        LEFT JOIN invoke.propiedad_categoria c ON c.id = v.categoria_id
        WHERE v.caso_id = %s ORDER BY p.orden, p.etiqueta""", (caso_id,))
    caso["guia"], caso["guia_textos"] = guia_del_caso(caso["propiedades_guia"], caso)
    caso["telefonos"] = telefonos_del_caso(cur, caso_id)
    # C105, R105.3: la cadena de discado abierta ({raiz, n, por}) o None. Con `por` 'puesto' (preview con disparo
    # automático) el puesto origina el eslabón siguiente cuando el sistema puso la disposición.
    caso["eslabon"] = eslabon_abierto(cur, caso_id)
    # C105, R105.4: «Llamar a otro número» (los otros teléfonos discables) y la entrevista abierta que retoma, si la hay.
    caso["otros_numeros"] = otros_numeros(cur, caso_id)
    caso["entrevista"] = entrevista_abierta(cur, caso_id, db.uno(
        cur, "SELECT asignado_a FROM invoke.caso_estado WHERE caso_id = %s", (caso_id,))["asignado_a"])
    # C106: la versión del cuestionario con que sigue (o empieza) la entrevista del caso; el puesto arma el motor con ella.
    caso["cuestionario"] = cuestionario_del_caso(cur, caso_id)
    # C108, R108.6: la causa Q.850 con su texto (de la tabla única), para los intentos que no se conectaron.
    causa_texto = "l.causa_texto" if _con_columna(cur, "invoke.llamada", "causa_texto") else "NULL::text AS causa_texto"
    caso["historial"] = db.todos(cur, f"""
        SELECT l.llamada_id, l.originada_en, l.numero, l.disp_tel, dt.etiqueta AS disp_tel_etiqueta, l.modo,
               (SELECT (x.datos ->> 'codigo')::int FROM invoke.evento x WHERE x.llamada_id = l.llamada_id
                  AND x.tipo = 'disposicion_encuesta' ORDER BY x.id DESC LIMIT 1) AS disp_enc,
               (SELECT d.etiqueta FROM invoke.evento x JOIN invoke.disposicion_encuesta d
                  ON d.version_diccionario = e.version_diccionario AND d.codigo = (x.datos ->> 'codigo')::smallint
                  WHERE x.llamada_id = l.llamada_id AND x.tipo = 'disposicion_encuesta' ORDER BY x.id DESC LIMIT 1) AS disp_enc_etiqueta,
               -- C60: el motivo es el que puso el encuestador; el de una corrección va en «correcciones».
               (SELECT x.datos ->> 'motivo' FROM invoke.evento x WHERE x.llamada_id = l.llamada_id
                  AND x.tipo = 'disposicion_encuesta' AND COALESCE(x.datos ->> 'origen', '') <> 'reclasificacion'
                  ORDER BY x.id DESC LIMIT 1) AS nota,
               p.nombre AS encuestador,
               l.causa_fin AS causa, {causa_texto}, l.conectada_en IS NOT NULL AS conectada
        FROM invoke.llamada l
        JOIN invoke.estudio e ON e.id = l.estudio_id
        LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = e.version_diccionario AND dt.codigo = l.disp_tel
        LEFT JOIN invoke.participante p ON p.id = l.participante_id
        WHERE l.caso_id = %s ORDER BY l.originada_en DESC LIMIT 30""", (caso_id,))
    # C18b, R18.4: la nota que dejó el supervisor al asignarlo, mientras siga reservado.
    from .agendas import nota_del_caso

    caso["nota_supervisor"] = nota_del_caso(cur, caso_id)
    # C31: las notas del caso, los motivos de clasificación y las notas del supervisor, lo último primero.
    from .notas import del_caso

    caso["notas"] = del_caso(cur, caso_id)
    # C60, R60.6: las correcciones, junto a los intentos: qué decía, qué dice, quién y por qué.
    from . import reclasificar

    caso["correcciones"] = reclasificar.del_caso(cur, caso_id)
    por_llamada: dict = {}
    for c in caso["correcciones"]:
        por_llamada.setdefault(str(c["llamada_id"]), []).append(c)
    for h in caso["historial"]:
        h["correcciones"] = por_llamada.get(str(h["llamada_id"]), [])
        # C108, R108.6: «causa 41, Falla temporaria» en el intento que no se conectó; el puesto y la sala lo pintan.
        h["causa_descripcion"] = (telefonia.describir_causa(h["causa"], h["causa_texto"])
                                  if not h["conectada"] and h["causa"] is not None else None)
    # C100, R100.4: «Recalculado por cambio de configuración», con la acción y quién hizo el cambio (lo último primero).
    from . import recalculo

    caso["recalculos"] = recalculo.del_caso(cur, caso_id, caso["estudio_id"])
    return caso
