"""Exportación de respuestas: .sav (SPSS), CSV y Excel, con el origen del caso en
cada registro (para poder excluir los fuera de marco del análisis ponderado)."""
from __future__ import annotations

import csv
import io
import os
import re
import tempfile
import unicodedata
import zipfile
from functools import cached_property
from typing import Any

from .. import db
from ..dominio import cuestionario as cq
from ..dominio import expresiones as ex
from ..dominio import fuera_de_recorrido as fdr
from ..enrutador import ErrorHttp
from . import cuestionarios, muestra

# C106, R106.4: `cuestionario` (el nombre del que usó el caso) va justo antes de `version_cuestionario`.
COLUMNAS_FIJAS = ["caso_id", "identificador", "origen", "caso_origen", "estrato", "area", "guia",
                  "grupo_calculo", "disposicion_encuesta", "disposicion_telefono", "intentos",
                  "encuestador_cierre", "duracion_neta_s", "cuestionario", "version_cuestionario", "ponderable",
                  "notas"]

# C94, R94.3: la duración neta del caso va en segundos enteros (se promedia y se filtra sin parsear nada). Sale del
# reloj compartido (invoke.reloj_caso), no de un contador. Vacía si nadie trabajó el caso (R94.4).
META_DURACION_NETA = {"texto": "Duración neta del caso, en segundos: tiempo asignado menos inactividad (C94)",
                      "etiquetas": {}, "numerica": True}

# C31, R31.6: las notas del caso salen en la exportación, una debajo de la otra, con fecha y autor. Son
# texto libre que escribe el encuestador: la pantalla de exportación lo advierte.
AVISO_NOTAS = ("La exportación incluye las notas del caso (columna «notas»): son texto libre de los encuestadores "
               "y pueden tener datos personales. Revisalas antes de compartir el archivo.")

# C92, R92.4: solo las marcas del bloque «Combining Diacritical Marks» (tilde, diéresis, cedilla, …). No se quitan
# todas las de categoría Mn: romperían otros alfabetos.
_MARCAS = re.compile("[\u0300-\u036f]")


def mayuscula_sin_tildes(texto: str) -> str:
    """C92, R92.4: mayúscula, sin tildes ni diéresis, pero con Ñ. «José Muñoz» → «JOSE MUÑOZ».

    Primero NFC, para que una ñ escrita como n + tilde combinante (U+0303, la que manda un teclado Mac) se junte
    en una sola letra; después la mayúscula; la Ñ se aparta y del resto se quitan las marcas combinantes. No se
    translitera nada: «Øresund» → «ØRESUND», «¿qué? €» → «¿QUE? €». No es lo de `propiedades.normalizar`
    (NFKD + ASCII), que convierte la Ñ en N y borra lo que no es ASCII."""
    partes = unicodedata.normalize("NFC", texto).upper().split("Ñ")
    return unicodedata.normalize("NFC", "Ñ".join(_MARCAS.sub("", unicodedata.normalize("NFD", x)) for x in partes))


def abiertas_en_mayuscula(filas: list[dict], meta: dict[str, dict]) -> None:
    """C92, R92.2 y R92.3: pasa a mayúscula solo las columnas abiertas (las marcadas `abierta` en la meta) de las
    filas que van al archivo. Etiquetas, nombres de variable, códigos y propiedades del caso no se tocan; el valor
    que no es texto (vacío, número) queda como está."""
    abiertas = [v for v, m in meta.items() if m.get("abierta")]
    for f in filas:
        for v in abiertas:
            if isinstance(f.get(v), str):
                f[v] = mayuscula_sin_tildes(f[v])


def _columnas_pregunta(definicion: dict, q: dict, filas_vistas: dict[str, list[str]]) -> list[tuple[str, dict]]:
    if q["tipo"] == cq.ENUNCIADO:
        return []                                   # C91, R91.2: no ocupa variable, ni columna ni diccionario
    qid, rotulo = q["id"], q.get("texto") or q["id"]
    opciones = cq.opciones_estaticas(definicion, qid)
    etiquetas = {o["codigo"]: o["texto"] for o in opciones}
    out: list[tuple[str, dict]] = []
    tipo = q["tipo"]
    if tipo in ("grilla", "suma", "tabla"):
        filas = cq.filas_estaticas(definicion, q)
        if filas is None:                          # filas_veces con una expresión: las que aparecen en los datos
            filas = [{"codigo": c, "texto": c} for c in filas_vistas.get(qid, [])]
    if tipo == "grilla":
        for f in filas:
            v = f"{qid}.{f['codigo']}"
            if q.get("tipo_celda") == "multiple":   # C43, R43.1: G.a_k, 0 o 1
                for o in q.get("opciones", []):
                    out.append((f"{v}_{o['codigo']}", {"texto": f"{rotulo} — {f['texto']} — {o['texto']}", "etiquetas": {"0": "No", "1": "Sí"},
                                                       "multiple_de": v, "codigo": o["codigo"]}))
            else:
                m = {"texto": f"{rotulo} — {f['texto']}", "etiquetas": etiquetas if q.get("tipo_celda", "simple") == "simple" else {}}
                if q.get("tipo_celda") == "texto":  # C92: la celda de texto libre es abierta
                    m["abierta"] = True
                out.append((v, m))
    elif tipo == "suma":
        out += [(f"{qid}.{f['codigo']}", {"texto": f"{rotulo} — {f['texto']}", "etiquetas": {}}) for f in filas]
    elif tipo == "tabla":                           # C49, R49.2: T.3.edad, y T.3.columna_k si es múltiple
        for f in filas:
            for c in q.get("columnas", []):
                v = f"{qid}.{f['codigo']}.{c['id']}"
                texto = f"{rotulo} — Fila {f['texto']} — {c.get('texto') or c['id']}"
                if c["tipo"] == "multiple":
                    for o in c.get("opciones", []):
                        out.append((f"{v}_{o['codigo']}", {"texto": f"{texto} — {o['texto']}", "etiquetas": {"0": "No", "1": "Sí"},
                                                           "multiple_de": v, "codigo": o["codigo"]}))
                else:
                    m = {"texto": texto, "etiquetas": {o["codigo"]: o["texto"] for o in c.get("opciones", [])}}
                    if c["tipo"] == "texto":        # C92: la columna de texto libre es abierta
                        m["abierta"] = True
                    out.append((v, m))
                if any(o.get("otro") for o in c.get("opciones", [])):
                    out.append((f"{v}.otro", {"texto": f"{texto} — otro (especificar)", "etiquetas": {}, "abierta": True}))
    elif tipo == "multiple":
        for o in opciones:
            out.append((f"{qid}_{o['codigo']}", {"texto": f"{rotulo} — {o['texto']}", "etiquetas": {"0": "No", "1": "Sí"},
                                                  "multiple_de": qid, "codigo": o["codigo"]}))
    elif tipo == "ranking":                         # C43, R43.2: R_1 a R_k, el código en cada posición
        k = min(q.get("posiciones", len(opciones)), len(opciones))
        out += [(f"{qid}_{i}", {"texto": f"{rotulo} — posición {i}", "etiquetas": etiquetas, "posicion_de": qid, "posicion": i})
                for i in range(1, k + 1)]
    else:
        # C92: «abierta» es la pregunta de texto libre (tipo texto, el tipo «abierta» no existe); fecha, hora,
        # código y fórmula no lo son.
        out.append((qid, {"texto": rotulo, "etiquetas": etiquetas, **({"abierta": True} if tipo == "texto" else {})}))
    if tipo != "tabla" and any(o.get("otro") for o in opciones):
        out.append((f"{qid}.otro", {"texto": f"{rotulo} — otro (especificar)", "etiquetas": {}, "abierta": True}))
    if q.get("precargar") and tipo in PRECARGABLES:
        # C85, R85.1: al lado de la pregunta, si la respuesta final difiere de la precarga. En el .sav el
        # «no se vio» es valor perdido declarado: la media de la columna es la tasa de corrección.
        out.append((f"{qid}.corregida", {"texto": f"{rotulo} — ¿se corrigió la precarga? (C85)",
                                         "etiquetas": dict(cq.ETIQUETAS_CORREGIDA), "precarga_de": qid,
                                         "faltantes": [cq.NO_VISTA]}))
    return out


# Los tipos que se pueden precargar (C44): una tabla, suma, grilla, ranking o fórmula no se precarga.
PRECARGABLES = tuple(cq.PRECARGA_GUIA)


def _codigos_vistos(respuestas: list[dict[str, Any]]) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Las vueltas (P6[k]) y las filas (T.k.…) que aparecen en los datos: para los bloques y tablas cuya
    cantidad sale de una expresión, que no se pueden enumerar desde la definición."""
    vueltas: dict[str, set[str]] = {}
    filas: dict[str, set[str]] = {}
    for r in respuestas:
        for k in r:
            base, cod = cq.partir(k)
            if cod is not None:
                vueltas.setdefault(base, set()).add(cod)
            partes = k.split(".")
            if len(partes) >= 2 and partes[1] != "otro":
                filas.setdefault(base.split(".")[0], set()).add(partes[1])
    orden = lambda xs: sorted(xs, key=lambda c: (0, int(c), "") if c.lstrip("-").isdigit() else (1, 0, c))  # noqa: E731
    return {k: orden(v) for k, v in vueltas.items()}, {k: orden(v) for k, v in filas.items()}


def _lista_vueltas(definicion: dict, b: dict, vueltas_vistas: dict[str, list[str]]) -> list[dict]:
    """Las vueltas de un bloque que se repite que tienen columna: las de la definición o, si `veces` es una
    expresión, las que aparecen en los datos."""
    vueltas = cq.vueltas_estaticas(definicion, b)
    if vueltas is not None:
        return vueltas
    vistas = sorted({c for p2 in b["pantallas"] for q2 in p2["preguntas"] for c in vueltas_vistas.get(q2["id"], [])},
                    key=lambda c: (0, int(c), "") if c.isdigit() else (1, 0, c))
    return [{"codigo": c, "texto": c} for c in vistas]


def _modo(valor: Any) -> str:
    return "rotar" if valor == cq.ROTAR else "aleatorizar"


def _variables_de_orden(definicion: dict, vueltas_vistas: dict[str, list[str]]) -> list[tuple[str, dict]]:
    """C84, R84.4: una variable por elemento aleatorizado, cualquiera sea el modo, con el orden en que se
    mostró. El prefijo dice qué se ordena (los espacios de ids de bloques, pantallas y preguntas no chocan);
    dentro de un bloque que se repite, una columna por vuelta, como las preguntas (C38)."""
    out: list[tuple[str, dict]] = []

    def agregar(tipo: str, x: str, texto: str, b: dict | None = None, **od: Any) -> None:
        vueltas = _lista_vueltas(definicion, b, vueltas_vistas) if b is not None and b.get("repetir") else None
        for v in (vueltas if vueltas is not None else [None]):
            cod = v["codigo"] if v else None
            nombre = f"_ORDEN_{tipo.upper()}_{x}" + (f"[{cod}]" if v else "")
            out.append((nombre, {"texto": texto + (f" — {v['texto']}" if v else ""), "etiquetas": {},
                                 "orden_de": {"tipo": tipo, "id": x, "vuelta": cod, **od}}))

    for clave in ("aleatorizar_bloques", "rotar_bloques"):
        for grupo in definicion.get(clave, []):
            modo = "rotar" if clave == "rotar_bloques" else "aleatorizar"
            agregar("bloques", grupo[0], f"Orden en que se mostraron los bloques {', '.join(grupo)} (C84, {modo})",
                    grupo=list(grupo))
    for b in definicion["bloques"]:
        if b.get("aleatorizar") or b.get("mostrar_al_azar"):
            modo = _modo(b.get("aleatorizar")) if b.get("aleatorizar") else f"{b['mostrar_al_azar']} al azar"
            agregar("pantallas", b["id"], f"Orden en que se mostraron las pantallas del bloque {b['id']} (C84, {modo})")
        if b.get("repetir") and b.get("aleatorizar"):
            agregar("vueltas", b["id"], f"Orden de las vueltas del bloque {b['id']} (C84, {_modo(b['aleatorizar'])})")
        for p in b["pantallas"]:
            if p.get("aleatorizar"):
                agregar("preguntas", p["id"], f"Orden en que se mostraron las preguntas de {p['id']} (C84, {_modo(p['aleatorizar'])})",
                        b, pantalla=p["id"])
            for q in p["preguntas"]:
                if q.get("aleatorizar_opciones") or q.get("opciones_al_azar"):
                    modo = _modo(q.get("aleatorizar_opciones")) if q.get("aleatorizar_opciones") else f"{q['opciones_al_azar']} al azar"
                    agregar("opciones", q["id"], f"Orden en que se mostraron las opciones de {q['id']} (C84, {modo})",
                            b, pantalla=p["id"])
                if q.get("aleatorizar_filas"):
                    agregar("filas", q["id"], f"Orden en que se mostraron las filas de {q['id']} (C84, {_modo(q['aleatorizar_filas'])})",
                            b, pantalla=p["id"])
    return out


def _orden_mostrado(m: cq.Motor, recorrido: dict[str, Any], r: dict[str, Any], od: dict) -> str | None:
    """C84: el orden que vio el caso, códigos o ids separados por coma (como una múltiple en el CSV). Vacío
    si el elemento no se mostró: la pantalla no se visitó o la pregunta no estaba visible."""
    visitadas = recorrido["visitadas"]
    r = recorrido.get("respuestas", r)
    tipo, x, cod = od["tipo"], od["id"], od.get("vuelta")
    bloques = {b["id"]: b for b in m.definicion["bloques"]}
    bases = {cq.partir(pid)[0]: pid for pid in visitadas}
    if tipo == "bloques":
        de_grupo = {p["id"] for b in od["grupo"] if b in bloques for p in bloques[b]["pantallas"]}
        if not de_grupo & set(bases):
            return None
        ids = [b for b in m.orden_bloques if b in set(od["grupo"])]
    elif tipo == "pantallas":
        if not {p["id"] for p in bloques[x]["pantallas"]} & set(bases):
            return None
        ids = m.pantallas_de(x)
    elif tipo == "vueltas":
        if not any(cq.partir(pid)[1] is not None and cq.partir(pid)[0] in {p["id"] for p in bloques[x]["pantallas"]}
                   for pid in visitadas):
            return None
        ids = [v["codigo"] for v in m.vueltas(bloques[x], r)]
    else:
        pid = od["pantalla"] + (f"[{cod}]" if cod is not None else "")
        if pid not in visitadas:
            return None
        qs = m.preguntas(pid, r)
        if tipo == "preguntas":
            # El puesto no muestra una fórmula (htmlPregunta devuelve ''): no ocupa lugar en el orden que vio el
            # encuestador, igual que en el simulador. Un enunciado sí se ve, pero no es variable y queda fijo
            # al aleatorizar (C91): tampoco se lista.
            ids = [cq.partir(q["id"])[0] for q in qs if q["tipo"] not in ("formula", cq.ENUNCIADO)]
        else:
            qi = next((q for q in qs if cq.partir(q["id"])[0] == x), None)
            if qi is None:
                return None
            ids = [o["codigo"] for o in (m.opciones(qi, r) if tipo == "opciones" else m.filas(qi, r))]
    return ",".join(ids)


def _variables(definicion: dict, respuestas: list[dict[str, Any]] | None = None) -> tuple[list[str], dict[str, dict]]:
    """Variables en el orden del cuestionario, con su metadato para etiquetas SPSS.

    C38: una pregunta de un bloque que se repite exporta una columna por vuelta, P6[3] (P6_3 en SPSS),
    con la etiqueta de la pregunta y la de la vuelta («… — Marca C»)."""
    orden, meta, _ = _variables_y_tipos(definicion, respuestas)
    return orden, meta


def _clase(v: str, m: dict) -> str:
    """Qué es la columna dentro de su pregunta: el valor, una opción de múltiple, una posición, la marca de precarga,
    el «otro (especificar)»."""
    if v.endswith(".otro"):
        return "otro"
    return next((k for k in ("multiple_de", "posicion_de", "precarga_de") if k in m), "valor")


def _tipo_columna(q: dict, v: str, m: dict) -> tuple[str, ...]:
    """C106, R106.4: el tipo de una columna de pregunta, para decidir si dos cuestionarios la comparten: el tipo de la
    pregunta, el de la celda (grilla) o el de la columna (tabla), y la clase de la columna."""
    sub = ""
    if q["tipo"] == "grilla":
        sub = q.get("tipo_celda") or "simple"
    elif q["tipo"] == "tabla":
        partes = (m.get("multiple_de") or v).split(".")
        cid = partes[2] if len(partes) > 2 else ""
        sub = next((c["tipo"] for c in q.get("columnas", []) if c["id"] == cid), "")
    return (q["tipo"], sub, _clase(v, m))


def _variables_y_tipos(definicion: dict, respuestas: list[dict[str, Any]] | None = None
                       ) -> tuple[list[str], dict[str, dict], dict[str, tuple[str, ...]]]:
    """Lo de `_variables`, más el tipo de cada columna (C106, R106.4: la unión de dos cuestionarios)."""
    vueltas_vistas, filas_vistas = _codigos_vistos(respuestas or [])
    orden: list[str] = []
    meta: dict[str, dict] = {}
    tipos: dict[str, tuple[str, ...]] = {}
    for b in definicion["bloques"]:
        vueltas = cq.vueltas_estaticas(definicion, b) if b.get("repetir") else None
        for p in b["pantallas"]:
            for q in p["preguntas"]:
                cols = _columnas_pregunta(definicion, q, filas_vistas)
                if not b.get("repetir"):
                    for v, m in cols:
                        orden.append(v)
                        meta[v] = m
                        tipos[v] = _tipo_columna(q, v, m)
                    continue
                for x in (vueltas if vueltas is not None else _lista_vueltas(definicion, b, vueltas_vistas)):
                    for v, m in cols:
                        vv = f"{q['id']}[{x['codigo']}]{v[len(q['id']):]}"
                        m2 = {**m, "texto": f"{m['texto']} — {x['texto']}"}
                        for k in ("multiple_de", "posicion_de", "precarga_de"):
                            if k in m2:
                                m2[k] = f"{q['id']}[{x['codigo']}]{m[k][len(q['id']):]}"
                        orden.append(vv)
                        meta[vv] = m2
                        tipos[vv] = _tipo_columna(q, v, m)
    if definicion.get("ramas"):
        orden.append("_RAMA")
        meta["_RAMA"] = {"texto": "Rama del cuestionario (C42)", "etiquetas": {}}
        tipos["_RAMA"] = ("rama",)
    for v, m in _variables_de_orden(definicion, vueltas_vistas):
        orden.append(v)
        meta[v] = m
        tipos[v] = ("orden", m["orden_de"]["tipo"])
    return orden, meta, tipos


class _Caso:
    """Lo que el motor dice de un caso para su fila: un solo Motor (con la guía del caso y el caso como
    semilla) y un solo recorrido, que se calculan la primera vez que una columna los pide."""

    def __init__(self, definicion: dict, r: dict[str, Any], caso_id: int, guia: dict | None,
                 rotacion: int | None = None) -> None:
        self.definicion, self.r, self.caso_id, self.guia = definicion, r, caso_id, guia or {}
        self.rotacion = rotacion

    @cached_property
    def motor(self) -> cq.Motor:
        # C84: con el ordinal de rotación del caso (el de su encuesta_iniciada), el mismo orden que vio.
        return cq.Motor(self.definicion, self.guia, self.caso_id, rotacion=self.rotacion)

    @cached_property
    def recorrido(self) -> dict[str, Any]:
        return self.motor.recorrer(self.r)

    def fuera_de_recorrido(self, disposicion: int | None, efecto: str | None) -> str | None:
        """C52, R52.3 con C101, R101.4: con `conservar`, las variables que el descarte habría sacado con la regla de la
        disposición del caso (en una no completa, lo salteado antes del corte; lo posterior se conserva para retomar).
        Vacío si no hay ninguna o si una expresión no se puede evaluar con este caso."""
        try:
            return " ".join(fdr.descartables(self.motor, self.r, regla=fdr.regla_de(disposicion, efecto))) or None
        except ex.ErrorExpresion:
            return None

    @cached_property
    def precargas(self) -> dict[str, int | None] | None:
        """C85: la marca de cada precarga vista; None si una expresión del cuestionario no se puede evaluar
        con este caso (la columna queda vacía en vez de tirar abajo toda la exportación)."""
        try:
            return self.motor.precargas_vistas(self.r, self.recorrido)
        except ex.ErrorExpresion:
            return None

    def orden(self, od: dict) -> str | None:
        """C84: el orden mostrado de un elemento; vacío si una expresión no se puede evaluar con este caso."""
        try:
            return _orden_mostrado(self.motor, self.recorrido, self.r, od)
        except ex.ErrorExpresion:
            return None


def valores(variables: list[str], meta: dict[str, dict], r: dict[str, Any], definicion: dict, caso_id: int, *,
            guia: dict | None = None, rotacion: int | None = None) -> dict[str, Any]:
    """Las columnas del cuestionario de un caso, con sus respuestas vigentes `r`, los valores de su guía
    (los de muestra.guia_del_caso; hacen falta para la marca de precarga de C85 y para el orden de las
    opciones con condición de guía) y su ordinal de rotación (C84; None usa el caso como índice)."""
    return _valores(variables, meta, _Caso(definicion, r, caso_id, guia, rotacion))


def _valores(variables: list[str], meta: dict[str, dict], caso: _Caso) -> dict[str, Any]:
    r = caso.r
    fila: dict[str, Any] = {}
    for v in variables:
        m = meta[v]
        if v == "_RAMA":
            fila[v] = caso.motor.rama
        elif "orden_de" in m:                       # C84, R84.4
            fila[v] = caso.orden(m["orden_de"])
        elif "precarga_de" in m:                    # C85: 1 corregida, 0 no, 2 no se vio, vacío sin dato
            marcas = caso.precargas
            fila[v] = None if marcas is None else marcas.get(m["precarga_de"], cq.NO_VISTA)
        elif "multiple_de" in m:
            # 1 la marcó, 0 contestó sin marcarla (también [] : la vio y no marcó nada). Sin valor (no se le
            # mostró, o se ocultó después, R98.6) queda vacía: un 0 se leería como un «No» válido (DI-221).
            elegidas = r.get(m["multiple_de"])
            if elegidas is None or elegidas == "":
                fila[v] = None
            else:
                fila[v] = 1 if m["codigo"] in [str(x) for x in (elegidas if isinstance(elegidas, list) else [elegidas])] else 0
        elif "posicion_de" in m:
            orden = r.get(m["posicion_de"]) or []
            fila[v] = orden[m["posicion"] - 1] if isinstance(orden, list) and len(orden) >= m["posicion"] else None
        else:
            val = r.get(v)
            fila[v] = ",".join(map(str, val)) if isinstance(val, list) else val
    return fila


def _sufijo(nombre: str) -> str:
    """C106, R106.4: el nombre del cuestionario como sufijo de una variable: letras y números, lo demás «_»."""
    return re.sub(r"[^A-Za-z0-9]", "_", nombre or "") or "Q"


def _union(partes: list[dict]) -> tuple[list[str], dict[str, dict], dict[Any, dict[str, str]]]:
    """C106, R106.4: las columnas de varios cuestionarios en un archivo. `partes` va en orden (primero el que usa hoy
    el estudio) y cada una trae `clave`, `nombre`, `variables`, `meta` y `tipos`.

    - El orden es el del primero; después, las variables que solo tienen los otros, en su orden.
    - Mismo nombre y mismo tipo: una sola columna. La etiqueta y el texto son los del primero que la tiene; los códigos
      que solo tiene otro se suman.
    - Mismo nombre y distinto tipo: una columna por tipo, `{variable}_{cuestionario}` (el nombre saneado del primero que
      la tiene con ese tipo), al lado de la otra. El texto dice de qué cuestionario es y la ficha de variables (la hoja
      «diccionario») suma una fila que explica la división.

    Devuelve las columnas, su meta y, por cuestionario, el nombre final de cada una de sus variables. Con un solo
    cuestionario, las columnas y la meta son las suyas, sin cambios."""
    if len(partes) == 1:
        p = partes[0]
        return list(p["variables"]), p["meta"], {p["clave"]: {v: v for v in p["variables"]}}
    variantes: dict[str, list[dict]] = {}       # variable → [{tipo, meta, partes}]
    orden: list[tuple[str, int]] = []
    for p in partes:
        for v in p["variables"]:
            m, t = p["meta"][v], p["tipos"].get(v)
            lista = variantes.setdefault(v, [])
            x = next((k for k, w in enumerate(lista) if w["tipo"] == t), None)
            if x is None:
                lista.append({"tipo": t, "meta": {**m, "etiquetas": dict(m.get("etiquetas") or {})}, "partes": [p]})
                x = len(lista) - 1
                donde = max((k for k, (n, _) in enumerate(orden) if n == v), default=None)
                if donde is None:
                    orden.append((v, x))
                else:
                    orden.insert(donde + 1, (v, x))
            else:
                w = lista[x]
                w["partes"].append(p)
                for cod, et in (m.get("etiquetas") or {}).items():
                    w["meta"]["etiquetas"].setdefault(cod, et)
    usados = {v for v, lista in variantes.items() if len(lista) == 1}
    finales: dict[tuple[str, int], str] = {}
    for v, x in orden:
        lista = variantes[v]
        if len(lista) == 1:
            finales[(v, x)] = v
            continue
        nombre = f"{v}_{_sufijo(lista[x]['partes'][0]['nombre'])}"
        base, n = nombre, 1
        while nombre in usados:
            n += 1
            nombre = f"{base}_{n}"
        usados.add(nombre)
        finales[(v, x)] = nombre
    columnas = [finales[k] for k in orden]
    meta: dict[str, dict] = {}
    renombres: dict[Any, dict[str, str]] = {p["clave"]: {} for p in partes}
    for (v, x), final in finales.items():
        lista = variantes[v]
        w = lista[x]
        m = dict(w["meta"])
        if len(lista) > 1:
            m["texto"] = f"{m['texto']} (cuestionario {_nombres(w['partes'])})"
            cada = "; ".join(f"{finales[(v, k)]}, {_describir_tipo(o['tipo'])} en {_nombres(o['partes'])}"
                             for k, o in enumerate(lista))
            m["nota"] = (f"C106: {v} tiene distinto tipo según el cuestionario y va en {len(lista)} columnas ({cada}). "
                         f"Cada caso deja vacía la del cuestionario que no usó.")
        meta[final] = m
        for q in w["partes"]:
            renombres[q["clave"]][v] = final
    return columnas, meta, renombres


def _nombres(partes: list[dict]) -> str:
    return ", ".join(f"«{p['nombre']}»" for p in partes)


_CLASES = {"multiple_de": "opción de múltiple", "posicion_de": "posición", "precarga_de": "marca de precarga",
           "otro": "otro (especificar)"}


def _describir_tipo(tipo: tuple[str, ...] | None) -> str:
    """«simple», «numero», «grilla de texto», «tabla de multiple, opción de múltiple»: para la ficha de variables."""
    if not tipo or tipo[0] in ("rama", "orden"):
        return " ".join(tipo or ("sin tipo",))
    texto = tipo[0] + (f" de {tipo[1]}" if tipo[1] else "")
    return texto + (f", {_CLASES[tipo[2]]}" if tipo[2] in _CLASES else "")


def _cuestionarios_de_casos(cur, estudio_id: int, ids: list[int]) -> tuple[dict | None, dict[int, int | None], dict[int, dict]]:
    """C106, R106.4: la versión vigente del estudio, la versión con que se tomó cada caso (invoke.cuestionarios_de_entrevista:
    la de su encuesta_iniciada, la de su última respuesta si es de antes de C106, o la vigente si no tuvo entrevista) y,
    por versión, {id, version, base_id, nombre}.

    En un esquema anterior a la 0051 (los tests de migración), todos los casos van con la vigente y sin nombre, como antes."""
    vig = db.uno(cur, "SELECT id, version FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (estudio_id,))
    if not cuestionarios._con_c106(cur):
        if not vig:
            return None, {}, {}
        return vig, {i: vig["id"] for i in ids}, {vig["id"]: {"id": vig["id"], "version": vig["version"],
                                                               "base_id": None, "nombre": None}}
    de_caso: dict[int, int | None] = {i: None for i in ids}
    if ids:
        for f in db.todos(cur, "SELECT caso_id, cuestionario_id FROM invoke.cuestionarios_de_entrevista(%s) WHERE caso_id = ANY(%s)",
                          (estudio_id, ids)):
            de_caso[f["caso_id"]] = f["cuestionario_id"]
    usadas = {q for q in de_caso.values() if q is not None} | ({vig["id"]} if vig else set())
    versiones = {f["id"]: f for f in db.todos(cur, """
        SELECT q.id, q.version, q.base_id, b.nombre FROM invoke.cuestionario q
        JOIN invoke.cuestionario_base b ON b.id = q.base_id WHERE q.id = ANY(%s)""", (list(usadas),))}
    return vig, de_caso, versiones


def datos(cur, estudio_id: int, solo_completas: bool = True, con_avisos: bool = False) -> tuple[list[str], list[dict], dict]:
    casos = db.todos(cur, """
        SELECT k.caso_id, c.identificador, c.origen, c.caso_origen, c.estrato, c.area, g.nombre AS guia,
               k.simbolo AS grupo_calculo, k.ultima_disp_enc AS disposicion_encuesta,
               k.ultima_disp_tel AS disposicion_telefono, k.intentos, p.nombre AS encuestador_cierre
        FROM invoke.clasificar_casos(%s, 'parcial', clock_timestamp()) k
        JOIN invoke.caso c ON c.id = k.caso_id
        JOIN invoke.guia g ON g.id = c.guia_id
        LEFT JOIN invoke.participante p ON p.id = k.participante_cierre
        WHERE (NOT %s OR k.simbolo = 'C')
        ORDER BY k.caso_id""", (estudio_id, solo_completas))
    ids = [c["caso_id"] for c in casos]
    # C106, R106.4: cada caso con el cuestionario y la versión con que se tomó. Los cuestionarios del archivo son el que
    # usa hoy el estudio (primero, da el orden) y los de las filas. Un estudio sin vigente y sin casos con cuestionario
    # no tiene qué exportar, como antes.
    vig, de_caso, versiones = _cuestionarios_de_casos(cur, estudio_id, ids)
    if not vig and not any(q is not None for q in de_caso.values()):
        raise ErrorHttp(409, "el estudio no tiene cuestionario publicado")
    claves: list[Any] = []                      # la base de cada cuestionario (el id de la vigente en un esquema viejo)

    def clave_de(q: int) -> Any:
        return versiones[q]["base_id"] or q

    for q in ([vig["id"]] if vig else []) + [de_caso[i] for i in ids if de_caso[i] is not None]:
        if clave_de(q) not in claves:
            claves.append(clave_de(q))
    # Cada cuestionario se calcula con su última versión publicada (el Motor, las vueltas, las precargas, el orden): la
    # misma limitación de DI-205, ahora por cuestionario (DI-268). La columna version_cuestionario sí dice la exacta.
    if vig and versiones[vig["id"]]["base_id"] is None:
        definiciones = {vig["id"]: db.uno(cur, "SELECT definicion FROM invoke.cuestionario WHERE id = %s", (vig["id"],))["definicion"]}
    else:
        definiciones = {f["base_id"]: f["definicion"] for f in db.todos(cur, """
            SELECT DISTINCT ON (base_id) base_id, definicion FROM invoke.cuestionario
            WHERE base_id = ANY(%s) AND publicado_en IS NOT NULL ORDER BY base_id, version DESC""", (claves,))}
    for q in versiones:                          # una base sin publicada no debería estar: su versión, entonces
        if clave_de(q) not in definiciones:
            definiciones[clave_de(q)] = db.uno(cur, "SELECT definicion FROM invoke.cuestionario WHERE id = %s", (q,))["definicion"]
    nombres = {clave_de(q): v["nombre"] for q, v in versiones.items()}
    clave_caso = {i: (clave_de(de_caso[i]) if de_caso[i] is not None else None) for i in ids}
    respuestas: dict[int, dict[str, Any]] = {}
    if ids:
        for r in db.todos(cur, "SELECT caso_id, variable, valor FROM invoke.respuesta_vigente WHERE caso_id = ANY(%s)", (ids,)):
            respuestas.setdefault(r["caso_id"], {})[r["variable"]] = r["valor"]
    partes = []
    for k in claves:
        vs, ms, ts = _variables_y_tipos(definiciones[k], [respuestas[i] for i in ids if clave_caso[i] == k and i in respuestas])
        partes.append({"clave": k, "nombre": nombres.get(k), "variables": vs, "meta": ms, "tipos": ts})
    variables, meta, renombres = _union(partes)
    meta_de = {p["clave"]: p["meta"] for p in partes}
    vars_de = {p["clave"]: p["variables"] for p in partes}
    meta["duracion_neta_s"] = META_DURACION_NETA
    # C94: la vida entera del caso hasta ahora, sumando a todos los que lo trabajaron. Un caso sin fila en el reloj
    # no lo trabajó nadie: queda None (la celda vacía), no 0 (R94.4).
    netas: dict[int, int] = {}
    if ids:
        for f in db.todos(cur, """SELECT caso_id, sum(neta_s)::bigint AS s FROM invoke.reloj_caso(%s)
                                  WHERE caso_id = ANY(%s) GROUP BY caso_id""", (estudio_id, ids)):
            netas[f["caso_id"]] = int(f["s"])
    notas: dict[int, list[str]] = {}
    if ids:
        for n in db.todos(cur, """
                SELECT e.caso_id, e.ocurrido_en, COALESCE(u.nombre, e.autor) AS autor, e.datos ->> 'texto' AS texto
                FROM invoke.evento e JOIN invoke.estudio es ON es.id = e.estudio_id
                LEFT JOIN invoke.usuario u ON u.uid = e.autor
                WHERE e.tipo = 'caso_nota' AND e.caso_id = ANY(%s) ORDER BY e.caso_id, e.id""", (ids,)):
            notas.setdefault(n["caso_id"], []).append(f"[{n['ocurrido_en']:%Y-%m-%d %H:%M} {n['autor']}] {n['texto']}")
    extra: list[str] = []
    avisos: dict[int, list[dict]] = {}
    if con_avisos:                                   # C36, R36.4
        extra.append("avisos_confirmados")
        meta["avisos_confirmados"] = {"texto": "Avisos confirmados por el encuestador (C36)", "etiquetas": {}}
        if ids:
            for a in db.todos(cur, """SELECT e.caso_id, e.ocurrido_en, COALESCE(u.nombre, e.autor) AS encuestador, e.datos
                                      FROM invoke.evento e
                                      LEFT JOIN invoke.usuario u ON u.uid = e.autor
                                      WHERE e.tipo = 'aviso_confirmado' AND e.caso_id = ANY(%s) ORDER BY e.caso_id, e.id""", (ids,)):
                avisos.setdefault(a["caso_id"], []).append(a)
    # C52, R52.3: la columna, si algún cuestionario del archivo conserva; se llena en las filas del que conserva.
    conserva = {k: definiciones[k].get("fuera_de_recorrido") == "conservar" for k in claves}
    conservar = any(conserva.values())
    if conservar:
        extra.append("fuera_de_recorrido")
        meta["fuera_de_recorrido"] = {"texto": "Variables respondidas que quedaron fuera del recorrido (C52)", "etiquetas": {}}
    # C101: el efecto de cada disposición del diccionario del estudio decide la regla (cierre o tramo) de la columna.
    efectos = {f["codigo"]: f["efecto_caso"] for f in db.todos(cur, """
        SELECT d.codigo, d.efecto_caso FROM invoke.disposicion_encuesta d
        JOIN invoke.estudio e ON e.version_diccionario = d.version_diccionario WHERE e.id = %s""", (estudio_id,))} if conservar else {}
    # La guía de cada caso, en una sola consulta, solo si el motor la va a leer: para la marca de precarga
    # (C85) y para el recorrido de `conservar`, que así sigue las mismas condiciones de guía que el puesto.
    con_guia = conservar or any("precarga_de" in m or "orden_de" in m for ms in meta_de.values() for m in ms.values())
    props = muestra.propiedades_de_casos(cur, ids) if con_guia else {}
    # C84: el ordinal de rotación de cada caso, el de su primer encuesta_iniciada (lo fija la 0041).
    rotaciones: dict[int, int] = {}
    if ids:
        for f in db.todos(cur, """SELECT DISTINCT ON (caso_id) caso_id, (datos ->> 'rotacion')::int AS rotacion
                                  FROM invoke.evento
                                  WHERE tipo = 'encuesta_iniciada' AND caso_id = ANY(%s) AND datos ? 'rotacion'
                                  ORDER BY caso_id, id""", (ids,)):
            rotaciones[f["caso_id"]] = f["rotacion"]
    filas = []
    for c in casos:
        r = respuestas.get(c["caso_id"], {})
        guia = muestra.guia_del_caso(props.get(c["caso_id"], []), c)[0] if con_guia else None
        q, k = de_caso[c["caso_id"]], clave_caso[c["caso_id"]]
        fila = dict(c)
        fila["notas"] = "\n".join(notas.get(c["caso_id"], [])) or None
        fila["duracion_neta_s"] = netas.get(c["caso_id"])
        # C106, R106.4: el cuestionario y la versión con que se tomó el caso (el que no tuvo entrevista, la vigente).
        fila["cuestionario"] = versiones[q]["nombre"] if q is not None else None
        fila["version_cuestionario"] = versiones[q]["version"] if q is not None else None
        # Política: un caso fuera de marco no tiene peso de diseño y queda fuera del análisis ponderado.
        fila["ponderable"] = 1 if c["origen"] == "marco" else 0
        # Las variables de su cuestionario, con su nombre en el archivo; las de los otros quedan vacías.
        fila.update(dict.fromkeys(variables))
        caso = None
        if k is not None:
            caso = _Caso(definiciones[k], r, c["caso_id"], guia, rotaciones.get(c["caso_id"]))
            nombre = renombres[k]
            fila.update({nombre[v]: x for v, x in _valores(vars_de[k], meta_de[k], caso).items()})
        if con_avisos:
            fila["avisos_confirmados"] = len(avisos.get(c["caso_id"], []))
            fila["_avisos"] = avisos.get(c["caso_id"], [])
        if conservar:
            disp = c["disposicion_encuesta"]
            fila["fuera_de_recorrido"] = caso.fuera_de_recorrido(disp, efectos.get(disp)) if caso and conserva[k] else None
        filas.append(fila)
    return COLUMNAS_FIJAS + variables + extra, filas, meta


def a_csv(columnas: list[str], filas: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columnas, extrasaction="ignore")
    w.writeheader()
    w.writerows(filas)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def a_xlsx(columnas: list[str], filas: list[dict], meta: dict, *, hoja: str = "datos") -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = hoja
    ws.append(columnas)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="E96436")
    for f in filas:
        ws.append([f.get(c) for c in columnas])
    ws.freeze_panes = "B2"
    if "avisos_confirmados" in columnas:              # C36, R36.4: el detalle, para control de calidad
        av = wb.create_sheet("avisos")
        av.append(["caso_id", "fecha", "encuestador", "pantalla", "aviso", "respuestas"])
        for f in filas:
            for a in f.get("_avisos", []):
                d = a["datos"]
                av.append([f["caso_id"], a["ocurrido_en"].replace(tzinfo=None), a["encuestador"], d.get("pantalla"), d.get("error"),
                           ", ".join(f"{k}={v}" for k, v in (d.get("respuestas") or {}).items())])
    dic = wb.create_sheet("diccionario")
    dic.append(["variable", "texto", "código", "etiqueta"])
    for v in columnas:
        m = meta.get(v)
        if not m:
            continue
        if m["etiquetas"]:
            for cod, et in m["etiquetas"].items():
                dic.append([v, m["texto"], cod, et])
        else:
            dic.append([v, m["texto"], None, None])
        if m.get("nota"):                             # C106, R106.4: por qué la variable va en dos columnas
            dic.append([v, m["nota"], None, None])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _nombre_spss(v: str, usados: set[str]) -> str:
    # C38 y C49: P6[3] → P6_3, T.3.edad → T_3_edad, P6[3]_1 → P6_3_1.
    v = re.sub(r"\[([^\]]*)\]", r"_\1", v)
    base = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in v)
    if not base[0].isalpha():
        base = "V" + base
    base = base[:60]
    nombre, i = base, 1
    while nombre.lower() in usados:
        i += 1
        nombre = f"{base[:56]}_{i}"
    usados.add(nombre.lower())
    return nombre


def a_sav(columnas: list[str], filas: list[dict], meta: dict) -> bytes:
    import pandas as pd
    import pyreadstat

    usados: set[str] = set()
    nombres = {c: _nombre_spss(c, usados) for c in columnas}
    df = pd.DataFrame([{nombres[c]: f.get(c) for c in columnas} for f in filas], columns=list(nombres.values()))
    etiquetas_var = {nombres[c]: (meta.get(c, {}).get("texto") or c)[:255] for c in columnas}
    etiquetas_val = {}
    faltantes = {}
    for c in columnas:
        m = meta.get(c)
        if m and m["etiquetas"] and all(str(k).lstrip("-").isdigit() for k in m["etiquetas"]):
            col = nombres[c]
            df[col] = pd.to_numeric(df[col], errors="coerce")
            etiquetas_val[col] = {int(k): v[:120] for k, v in m["etiquetas"].items()}
            if m.get("faltantes"):                    # C85: el «no se vio» es perdido declarado por el usuario
                faltantes[col] = list(m["faltantes"])
        elif m and m.get("numerica"):                 # C94: numérica aunque esté toda vacía (sin trabajo = perdido)
            df[nombres[c]] = pd.to_numeric(df[nombres[c]], errors="coerce")
    if df.empty:     # pyreadstat no deduce el tipo de una columna de texto sin filas (IndexError): sin datos, numérica
        df = df.astype({c: "float64" for c in df.columns if df[c].dtype == object})
    with tempfile.TemporaryDirectory() as d:
        ruta = os.path.join(d, "datos.sav")
        pyreadstat.write_sav(df, ruta, column_labels=etiquetas_var, variable_value_labels=etiquetas_val,
                             missing_ranges=faltantes or None)
        with open(ruta, "rb") as fh:
            return fh.read()


TIPOS = {
    "csv": ("text/csv; charset=utf-8", "csv"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "sav": ("application/x-spss-sav", "sav"),
}


def exportar(cur, estudio_id: int, formato: str, solo_completas: bool = True, con_avisos: bool = False, *,
             mayusculas: bool = False, intervenciones: bool = False) -> tuple[bytes, str, str]:
    """El archivo de respuestas del estudio. Con `mayusculas` (C92, R92.1: opción de cada exportación, no del
    estudio) las abiertas salen en mayúscula sin tildes y con Ñ; solo cambia el archivo, nunca el dato.

    Con `intervenciones` (C96, R96.1) baja un .zip con el archivo de siempre y el de intervenciones, en el mismo
    formato, calculados en la misma transacción y sobre los mismos casos. Sin la opción, la salida es la de siempre."""
    if formato not in TIPOS:
        raise ErrorHttp(400, "formato: csv, xlsx o sav")
    columnas, filas, meta = datos(cur, estudio_id, solo_completas, con_avisos)
    if mayusculas:
        abiertas_en_mayuscula(filas, meta)
    codigo = db.uno(cur, "SELECT codigo FROM invoke.estudio WHERE id = %s", (estudio_id,))["codigo"]
    contenido = _escribir(formato, columnas, filas, meta)
    tipo, ext = TIPOS[formato]
    if not intervenciones:
        return contenido, tipo, f"{codigo}.{ext}"
    adicional = _escribir(formato, COLUMNAS_INTERVENCIONES,
                          intervenciones_de(cur, estudio_id, [f["caso_id"] for f in filas]), META_INTERVENCIONES,
                          hoja="intervenciones")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{codigo}.{ext}", contenido)
        z.writestr(f"{codigo}_intervenciones.{ext}", adicional)
    return buf.getvalue(), "application/zip", f"{codigo}.zip"


def _escribir(formato: str, columnas: list[str], filas: list[dict], meta: dict, *, hoja: str = "datos") -> bytes:
    if formato == "csv":
        return a_csv(columnas, filas)
    if formato == "xlsx":
        return a_xlsx(columnas, filas, meta, hoja=hoja)
    return a_sav(columnas, filas, meta)


# ─────────────────────────── C96: intervenciones ───────────────────────────
# Una fila por caso y encuestador (R96.2): quién respondió qué en cada caso, con la duración neta de sus tramos en
# ese caso. Es una consulta sobre hechos: invoke.respuesta (inmutable, cada fila con su participante y su hora) y
# el reloj compartido de C94 (invoke.reloj_caso). No hay columna ni contador nuevo en la base.

COLUMNAS_INTERVENCIONES = ["caso_id", "identificador", "participante_id", "encuestador", "preguntas_respondidas",
                           "primera_respuesta", "ultima_respuesta", "duracion_neta_s"]

META_INTERVENCIONES: dict[str, dict] = {
    "caso_id": {"texto": "Caso", "etiquetas": {}, "numerica": True},
    "identificador": {"texto": "Identificador del caso", "etiquetas": {}},
    "participante_id": {"texto": "Encuestador (número de participante)", "etiquetas": {}, "numerica": True},
    "encuestador": {"texto": "Encuestador", "etiquetas": {}},
    "preguntas_respondidas": {"texto": "Variables distintas que respondió en el caso (C96)", "etiquetas": {},
                              "numerica": True},
    "primera_respuesta": {"texto": "Su primera respuesta en el caso (hora del estudio)", "etiquetas": {}},
    "ultima_respuesta": {"texto": "Su última respuesta en el caso (hora del estudio)", "etiquetas": {}},
    "duracion_neta_s": {"texto": "Duración neta de sus tramos en el caso, en segundos (C94)", "etiquetas": {},
                        "numerica": True},
}


def intervenciones_de(cur, estudio_id: int, caso_ids: list[int]) -> list[dict]:
    """Las filas del archivo de intervenciones de esos casos (C96), ordenadas por caso y, dentro del caso, por la
    primera respuesta de cada uno, que es el orden en que intervinieron (R96.5).

    - Cuenta variables distintas, no filas (R96.3): una corrección es otra fila de invoke.respuesta y la misma variable.
    - Cada uno cuenta lo suyo (R96.4): si dos contestaron la misma variable, le suma a los dos.
    - «Respondió» es un valor no vacío, como _vacio del motor: no cuentan el null que el puesto guarda al pasar una
      pantalla sin contestar (DI-205), la lista vacía de una múltiple (o de una celda múltiple de grilla) que se pasó
      sin marcar nada, el texto vacío ni el descarte de C52 (valor SQL NULL).
    - Las fórmulas no cuentan: las calcula el puesto, no las responde nadie. Se buscan en la versión del cuestionario
      con que se guardó cada fila.
    - Tiene fila quien respondió algo. Quien tuvo el caso sin responder nada (llamó y no atendieron) no la tiene, así
      que la suma de duracion_neta_s del caso puede quedar por debajo de la del archivo principal.
    - duracion_neta_s sale del reloj compartido (invoke.reloj_caso, C94): vacía si no tuvo tramo, no 0 (R94.4).
    - Las horas van en la zona del estudio, al segundo y sin zona (como el detalle de llamadas)."""
    if not caso_ids:
        return []
    return db.todos(cur, r"""
        WITH formulas AS (
          SELECT q.id AS cuestionario_id, x ->> 'id' AS pregunta
          FROM invoke.cuestionario q,
               jsonb_path_query(q.definicion,
                                'strict $.bloques[*].pantallas[*].preguntas[*] ? (@.tipo == "formula")') x
          WHERE q.id IN (SELECT DISTINCT cuestionario_id FROM invoke.respuesta WHERE caso_id = ANY(%(ids)s))
        ), r AS (
          SELECT r.caso_id, r.participante_id, count(DISTINCT r.variable)::int AS preguntas,
                 min(r.registrada_en) AS primera, max(r.registrada_en) AS ultima
          FROM invoke.respuesta r
          WHERE r.caso_id = ANY(%(ids)s) AND r.participante_id IS NOT NULL
            AND r.valor IS NOT NULL AND r.valor NOT IN ('null'::jsonb, '[]'::jsonb, '""'::jsonb)
            AND NOT EXISTS (SELECT 1 FROM formulas f WHERE f.cuestionario_id = r.cuestionario_id
                            AND f.pregunta = split_part(regexp_replace(r.variable, '\[[^]]*\]', '', 'g'), '.', 1))
          GROUP BY r.caso_id, r.participante_id
        ), t AS (
          SELECT rc.caso_id, rc.participante_id, rc.neta_s
          FROM invoke.reloj_caso(%(estudio)s) rc WHERE rc.caso_id = ANY(%(ids)s)
        )
        SELECT r.caso_id, c.identificador, r.participante_id, p.nombre AS encuestador,
               r.preguntas AS preguntas_respondidas,
               date_trunc('second', r.primera AT TIME ZONE es.zona_horaria) AS primera_respuesta,
               date_trunc('second', r.ultima AT TIME ZONE es.zona_horaria) AS ultima_respuesta,
               t.neta_s::int AS duracion_neta_s
        FROM r
        JOIN invoke.caso c ON c.id = r.caso_id
        JOIN invoke.estudio es ON es.id = c.estudio_id
        JOIN invoke.participante p ON p.id = r.participante_id
        LEFT JOIN t ON t.caso_id = r.caso_id AND t.participante_id = r.participante_id
        ORDER BY r.caso_id, r.primera, r.participante_id""", {"ids": caso_ids, "estudio": estudio_id})
