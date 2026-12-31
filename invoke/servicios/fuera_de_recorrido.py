"""C101: las respuestas que quedan fuera del recorrido, del lado del servidor (casos de uso sobre SQL).

- `descartar` aplica el descarte de R101.4 a un caso: por cada variable que corresponde según la regla (cierre o
  tramo, invoke/dominio/fuera_de_recorrido.py) deja un nulo en invoke.respuesta y el hecho `respuesta_descartada`
  con el valor anterior. Lo usan el puesto al cerrar cualquier entrevista (estacion.finalizar) y la promoción de una
  parcial (supervision.promover_parcial).
- `cuotas_llenas` evalúa las cuotas de entrevista con las respuestas del recorrido actual (R101.3): lo que quedó fuera
  se manda como null y la base (invoke.evaluar_cuotas, 0019) lo saca con jsonb_strip_nulls, sin migración.
- `informe`, `excel`, `limpiar` y `pedir` son R101.5: el informe de los casos ya tomados (no completos con respuestas
  fuera del recorrido y completas inconsistentes), su Excel, la limpieza de los no completos (solo la administración)
  y el pedido en segundo plano cuando el informe no entra en el presupuesto de la API.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable
from typing import Any, NamedTuple

from .. import db
from ..dominio import fuera_de_recorrido as dominio
from ..dominio.cuestionario import COMPLETA, Motor
from ..dominio.expresiones import ErrorExpresion
from ..enrutador import ErrorHttp, Usuario
from . import cuestionarios, muestra

log = logging.getLogger("invoke.fuera_de_recorrido")


class Contexto(NamedTuple):
    """Lo que hace falta para recorrer un caso con el motor Python: el cuestionario vigente del estudio, el motor
    armado con la guía y la rotación del caso (las mismas que el puesto) y las respuestas vigentes."""
    cuestionario_id: int
    definicion: dict
    motor: Motor
    vigentes: dict[str, Any]

    @property
    def conservar(self) -> bool:
        """C52, R52.3: el cuestionario pide no descartar nunca (y marcarlo en la exportación)."""
        return self.definicion.get("fuera_de_recorrido", "descartar") == "conservar"


def vigentes(cur, caso_id: int) -> dict[str, Any]:
    """Las respuestas vigentes del caso, con los nulos de descartes anteriores."""
    return {r["variable"]: r["valor"] for r in db.todos(
        cur, "SELECT variable, valor FROM invoke.respuesta_vigente WHERE caso_id = %s", (caso_id,))}


def rotacion(cur, caso_id: int) -> int | None:
    """C84: el ordinal de rotación del caso (0041); None si nunca empezó una entrevista."""
    f = db.uno(cur, """SELECT (datos ->> 'rotacion')::int AS r FROM invoke.evento
                       WHERE caso_id = %s AND tipo = 'encuesta_iniciada' AND datos ? 'rotacion'
                       ORDER BY id LIMIT 1""", (caso_id,))
    return f["r"] if f else None


def contexto(cur, caso_id: int, respuestas: dict[str, Any] | None = None) -> Contexto | None:
    """El contexto del caso; None si el estudio no tiene cuestionario publicado. `respuestas` reemplaza a las
    vigentes (las cuotas en vivo suman las en curso). Armar el motor puede tirar ErrorExpresion: lo decide quien llama."""
    # C106, R106.2: la versión de la entrevista del caso (la empezada sigue con la suya), no la vigente del estudio.
    c = db.uno(cur, """SELECT c.id, c.estrato, c.area, q.id AS cuestionario_id, q.definicion FROM invoke.caso c
                       JOIN invoke.cuestionario q ON q.id = %s WHERE c.id = %s""",
               (cuestionarios.de_entrevista(cur, caso_id), caso_id))
    if not c:
        return None
    guia, guia_textos = muestra.guia_del_caso(muestra.propiedades_del_caso(cur, caso_id), c)
    m = Motor(c["definicion"], guia, caso_id, guia_textos, rotacion=rotacion(cur, caso_id))
    return Contexto(c["cuestionario_id"], c["definicion"], m, vigentes(cur, caso_id) if respuestas is None else respuestas)


# R101.5: la marca que el puesto deja en cada disposición de encuesta desde C101 (estacion.finalizar). Una completa
# cuya última disposición del puesto la lleva se tomó con el recorrido actual: no se diagnostica como inconsistente
# (_analizar la lee con «datos ->> 'recorrido' = 'actual'»).
MARCA_RECORRIDO = {"recorrido": "actual"}

# La última entrevista empezada y la última disposición que no es una corrección (C60): una corrección de un intento
# viejo no cierra la entrevista abierta. «En curso»: una entrevista empezada después de esa disposición (o sin ninguna).
_SQL_ESTADO = """
    SELECT caso_id, max(id) FILTER (WHERE tipo = 'encuesta_iniciada') AS ini,
           max(id) FILTER (WHERE tipo = 'disposicion_encuesta'
                             AND coalesce(datos ->> 'origen', '') <> 'reclasificacion') AS disp,
           max(id) FILTER (WHERE tipo = 'disposicion_encuesta'
                             AND coalesce(datos ->> 'origen', '') IN ('encuestador', 'sistema')) AS del_puesto
    FROM invoke.evento WHERE caso_id = ANY(%s) AND tipo IN ('encuesta_iniciada', 'disposicion_encuesta')
    GROUP BY caso_id"""


def _en_curso(ini: int | None, disp: int | None) -> bool:
    return ini is not None and (disp is None or ini > disp)


def en_curso(cur, caso_id: int) -> bool:
    """Si el caso tiene una entrevista empezada y todavía sin disposición (las correcciones no cuentan)."""
    f = db.uno(cur, _SQL_ESTADO, ([caso_id],))
    return bool(f) and _en_curso(f["ini"], f["disp"])


def efecto(cur, caso_id: int, codigo: int | None) -> str | None:
    """El efecto en el caso de una disposición de encuesta, en el diccionario del estudio."""
    if codigo is None:
        return None
    f = db.uno(cur, """SELECT d.efecto_caso FROM invoke.caso c JOIN invoke.estudio e ON e.id = c.estudio_id
                       JOIN invoke.disposicion_encuesta d ON d.version_diccionario = e.version_diccionario AND d.codigo = %s
                       WHERE c.id = %s""", (int(codigo), caso_id))
    return f["efecto_caso"] if f else None


def descartar(cur, caso_id: int, *, regla: str, participante_id: int | None = None, llamada_id: str | None = None,
              autor: str | None = None, datos_extra: dict | None = None, ctx: Contexto | None = None) -> list[str]:
    """R101.4: descarta lo que corresponde según la regla y devuelve las variables descartadas. Con `conservar`, o si
    el caso no tiene respuestas, no escribe nada. Es idempotente: un nulo ya descartado no vuelve a salir.

    Una fórmula del camino que se calculó con una respuesta que quedó afuera (dominio.formulas_desactualizadas) se
    reemplaza por su valor recalculado (o un nulo), con su `respuesta_descartada` (`valor_recalculado`): si no, en
    un final antes de volver a pasar por su pantalla quedaría en la base y en la exportación un valor que sale de
    una respuesta descartada. No está en lo que devuelve (no es una respuesta fuera del recorrido)."""
    if ctx is None:
        actuales = vigentes(cur, caso_id)
        if all(v is None for v in actuales.values()):
            return []
        ctx = contexto(cur, caso_id, actuales)
        if ctx is None:
            return []
    elif all(v is None for v in ctx.vigentes.values()):
        return []
    if ctx.conservar:
        return []
    variables, formulas = dominio.descarte(ctx.motor, ctx.vigentes, regla=regla)
    for var, nuevo in [*((v, None) for v in variables), *sorted(formulas.items())]:
        cur.execute("""INSERT INTO invoke.respuesta (caso_id, cuestionario_id, participante_id, llamada_id, variable, valor)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (caso_id, ctx.cuestionario_id, participante_id, llamada_id, var, None if nuevo is None else db.Jsonb(nuevo)))
        extra = {"valor_recalculado": nuevo} if var in formulas else {}
        db.evento(cur, "respuesta_descartada", caso_id=caso_id, participante_id=participante_id, llamada_id=llamada_id,
                  autor=autor, datos={"variable": var, "valor_anterior": ctx.vigentes[var], "regla": regla, **extra,
                                      **(datos_extra or {})})
    return variables


def descartar_sin_frenar(cur, caso_id: int, *, regla: str, **kw) -> list[str]:
    """`descartar` para los finales que no son Completa: una expresión inválida del cuestionario no frena el cierre
    (interrumpir una llamada tiene que poder hacerse siempre). Queda en el log y el caso lo levanta el informe de
    R101.5."""
    try:
        return descartar(cur, caso_id, regla=regla, **kw)
    except ErrorExpresion as e:
        log.warning("caso %s: no se descartó lo que quedó fuera del recorrido (regla %s): %s", caso_id, regla, e)
        return []


def descartar_al_corregir(cur, caso_id: int, evento_id: int, codigo: int, *, autor: str,
                          origen: str = "reclasificacion") -> list[str]:
    """C60 con C101 (R101.4): una corrección que queda como disposición vigente del caso (caso_ultima_disp_enc) con
    regla de cierre (por ejemplo, una Interrumpida corregida a Completa) descarta como un cierre lo que la regla de
    tramo había conservado. Si corrige un intento viejo (la vigente es otra) o hay una entrevista abierta, no toca
    nada: el caso lo cierra su disposición y lo levanta el informe de R101.5.

    Lo usan también los cierres de la supervisión (`origen` «supervisor» o «no_discable»): un estado extendido que
    cierra (en el diccionario v1, 13, 14 y 17) y la 20 «Filtrada» de la lista de no discables."""
    f = db.uno(cur, "SELECT evento_id FROM invoke.caso_ultima_disp_enc WHERE caso_id = %s", (caso_id,))
    if not f or f["evento_id"] != evento_id or en_curso(cur, caso_id):
        return []
    if dominio.regla_de(codigo, efecto(cur, caso_id, codigo)) != dominio.CIERRE:
        return []
    return descartar_sin_frenar(cur, caso_id, regla=dominio.CIERRE, autor=autor,
                                datos_extra={"origen": origen, "disposicion_evento": evento_id})


def cuotas_llenas(cur, caso_id: int, extra: dict[str, Any] | None = None) -> list[dict]:
    """R101.3: las cuotas llenas en las que cae el caso con las respuestas del recorrido actual (las vigentes más las
    en curso `extra`, que el puesto manda enteras). Primero se evalúa sin filtrar: si no hay ninguna, no hace falta
    armar el motor, porque filtrar solo saca respuestas y una cuota que no se cumple con todas tampoco se cumple con
    menos. Vale también con `conservar`: lo conservado no cuenta para las cuotas (R101.4).

    Una fórmula del camino que se calculó con una respuesta que quedó afuera cuenta con su valor recalculado
    (dominio.formulas_desactualizadas): su valor viejo no saca a nadie Fuera de Cuota. Si con el valor recalculado
    entrara en una cuota en la que no caía, la salida temprana no lo ve: lo ve la evaluación siguiente, cuando el
    puesto vuelve a pasar por la pantalla de la fórmula y la guarda recalculada."""
    from . import cuotas

    extra = dict(extra or {})
    llenas = cuotas.evaluar(cur, caso_id, extra)
    if not llenas:
        return []
    actuales = vigentes(cur, caso_id)
    try:
        ctx = contexto(cur, caso_id, {**actuales, **extra})
        if ctx is None:
            return llenas
        afuera, formulas = dominio.fuera_y_formulas(ctx.motor, ctx.vigentes)
    except ErrorExpresion as e:
        log.warning("caso %s: las cuotas se evalúan con todas las respuestas (expresión inválida): %s", caso_id, e)
        return llenas
    if not afuera and not formulas:
        return llenas
    # Un None pisa la vigente y la base lo saca (jsonb_strip_nulls); una fórmula del camino calculada con una respuesta
    # que quedó afuera cuenta con su valor recalculado.
    return cuotas.evaluar(cur, caso_id, {**extra, **{k: None for k in afuera}, **formulas})


# ─────────────────────────── R101.5: el informe de los casos ya tomados ───────────────────────────

# Hosting corta una petición a los 60 s y Functions corre con una CPU compartida: el informe sincrónico tiene 40 s.
# Si no le alcanzan, la API lo manda al trabajo `descargas` (pedir), que lo arma sin límite.
PRESUPUESTO_S = 40.0
TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NOTA_EN_CURSO = "entrevista en curso: se limpia cuando termine (R101.4)"
NOTA_OTRA_VERSION = "tiene respuestas de otra versión del cuestionario: no se limpia"


class SegundoPlano(Exception):
    """El informe no entra en el presupuesto de la API: va a la cola de descargas."""


def casos_candidatos(cur, estudio_id: int, cuestionario_id: int, caso_ids: list[int] | None = None) -> dict[int, bool]:
    """El prefiltro del informe, en SQL: {caso: tiene respuestas de otra versión}. Solo puede tener respuestas fuera del
    recorrido un caso en que alguna variable cambió (el puesto guarda solo lo que cambió, así que tiene más de una
    fila; un descarte de C52 también deja dos: el valor y el nulo) o que se contestó con otra versión del
    cuestionario. No ve una propiedad de la guía editada después de la entrevista (limitación conocida)."""
    filtro = "AND r.caso_id = ANY(%s)" if caso_ids is not None else ""
    params: tuple = (cuestionario_id, estudio_id) + ((list(caso_ids),) if caso_ids is not None else ()) + (cuestionario_id,)
    return {f["caso_id"]: f["otra_version"] for f in db.todos(cur, f"""
        SELECT r.caso_id, bool_or(r.cuestionario_id <> %s) AS otra_version
        FROM invoke.respuesta r JOIN invoke.caso c ON c.id = r.caso_id
        WHERE c.estudio_id = %s {filtro}
        GROUP BY r.caso_id
        HAVING count(*) > count(DISTINCT r.variable) OR bool_or(r.cuestionario_id <> %s)""", params)}


def _huella(filas: list[dict]) -> str:
    """Lo que la administración confirma al limpiar: cada caso, variable y valor que se va a descartar."""
    lista = sorted([f["caso_id"], v["variable"], json.dumps(v["valor"], sort_keys=True, ensure_ascii=False, default=str)]
                   for f in filas if f["limpiable"] for v in f["variables"])
    return hashlib.sha256(json.dumps(lista, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _analizar(cur, estudio_id: int, *, presupuesto_s: float | None, reloj: Callable[[], float],
              caso_ids: list[int] | None = None, contextos: dict[int, Contexto] | None = None) -> dict:
    t0 = reloj()
    e = db.uno(cur, """SELECT id, codigo, nombre, modo_discado, version_diccionario, zona_horaria
                       FROM invoke.estudio WHERE id = %s""", (estudio_id,))
    if not e:
        raise ErrorHttp(404, "estudio inexistente")
    q = db.uno(cur, "SELECT id, version, definicion FROM invoke.cuestionario_vigente WHERE estudio_id = %s", (estudio_id,))
    if not q:
        raise ErrorHttp(409, "el estudio no tiene cuestionario publicado")
    definicion = q["definicion"]
    conservar = definicion.get("fuera_de_recorrido", "descartar") == "conservar"
    disposiciones = {f["codigo"]: f for f in db.todos(cur, """
        SELECT codigo, etiqueta, efecto_caso FROM invoke.disposicion_encuesta WHERE version_diccionario = %s""",
        (e["version_diccionario"],))}
    candidatos = casos_candidatos(cur, estudio_id, q["id"], caso_ids)
    ids = sorted(candidatos)
    casos = {c["id"]: c for c in db.todos(cur, """SELECT id, identificador, estrato, area FROM invoke.caso
                                                  WHERE id = ANY(%s)""", (ids,))} if ids else {}
    respuestas: dict[int, dict[str, Any]] = {}
    anteriores: dict[int, dict[str, Any]] = {}
    estado: dict[int, dict] = {}
    rotaciones: dict[int, int] = {}
    if ids:
        for f in db.todos(cur, "SELECT caso_id, variable, valor FROM invoke.respuesta_vigente WHERE caso_id = ANY(%s)", (ids,)):
            respuestas.setdefault(f["caso_id"], {})[f["variable"]] = f["valor"]
        # Lo que C52 (o un descarte anterior) dejó en nulo, con su valor anterior: las respuestas con que se tomó.
        for f in db.todos(cur, """SELECT DISTINCT ON (caso_id, datos ->> 'variable') caso_id, datos ->> 'variable' AS variable,
                                         datos -> 'valor_anterior' AS valor
                                  FROM invoke.evento WHERE tipo = 'respuesta_descartada' AND caso_id = ANY(%s)
                                  ORDER BY caso_id, datos ->> 'variable', id DESC""", (ids,)):
            anteriores.setdefault(f["caso_id"], {})[f["variable"]] = f["valor"]
        # Regla 2: la disposición y «en curso» salen de los hechos, no de caso_estado. La disposición del caso es la
        # vigente de 0031 (caso_ultima_disp_enc: una corrección queda en el lugar del intento que corrige, como en la
        # exportación); «en curso» compara con la última que no es una corrección (_SQL_ESTADO).
        for f in db.todos(cur, f"""
                SELECT x.caso_id, x.ini, x.disp, u.codigo,
                       coalesce(p.datos ->> 'recorrido' = 'actual', false) AS con_recorrido
                FROM ({_SQL_ESTADO}) x
                LEFT JOIN invoke.caso_ultima_disp_enc u ON u.caso_id = x.caso_id
                LEFT JOIN invoke.evento p ON p.id = x.del_puesto""", (ids,)):
            estado[f["caso_id"]] = f
        for f in db.todos(cur, """SELECT DISTINCT ON (caso_id) caso_id, (datos ->> 'rotacion')::int AS rotacion
                                  FROM invoke.evento
                                  WHERE tipo = 'encuesta_iniciada' AND caso_id = ANY(%s) AND datos ? 'rotacion'
                                  ORDER BY caso_id, id""", (ids,)):
            rotaciones[f["caso_id"]] = f["rotacion"]
    props = muestra.propiedades_de_casos(cur, ids)
    no_completos: list[dict] = []
    inconsistentes: list[dict] = []
    sin_revisar: list[dict] = []
    for caso_id in ids:
        if presupuesto_s is not None and reloj() - t0 > presupuesto_s:
            raise SegundoPlano(f"el informe pasó los {presupuesto_s:.0f} s")
        c = casos[caso_id]
        vig = respuestas.get(caso_id, {})
        st = estado.get(caso_id) or {"ini": None, "disp": None, "codigo": None, "con_recorrido": False}
        codigo = st["codigo"]
        try:
            guia, textos = muestra.guia_del_caso(props.get(caso_id, []), c)
            m = Motor(definicion, guia, caso_id, textos, rotacion=rotaciones.get(caso_id))
            if codigo == COMPLETA:
                if st["con_recorrido"]:
                    # Tomada con C101: el puesto contó solo el recorrido actual y lo de afuera se descartó al cerrar
                    # o, con `conservar`, quedó marcado en la exportación. Una respuesta vigente en una pantalla de
                    # más no prueba que se haya visto con el motor viejo.
                    continue
                viejas = {**vig, **{k: v for k, v in anteriores.get(caso_id, {}).items() if vig.get(k) is None}}
                for x in dominio.completas_inconsistentes(m, viejas, vig):
                    inconsistentes.append({"caso_id": caso_id, "identificador": c["identificador"], **x})
                continue
            disp = disposiciones.get(codigo) or {}
            regla = dominio.regla_de(codigo, disp.get("efecto_caso"))
            variables = dominio.descartables(m, vig, regla=regla) if any(v is not None for v in vig.values()) else []
        except ErrorExpresion as ex:
            sin_revisar.append({"caso_id": caso_id, "identificador": c["identificador"], "error": str(ex)})
            continue
        if not variables:
            continue
        nota = NOTA_EN_CURSO if _en_curso(st["ini"], st["disp"]) else NOTA_OTRA_VERSION if candidatos[caso_id] else None
        fila = {"caso_id": caso_id, "identificador": c["identificador"], "disposicion": codigo,
                "etiqueta": disp.get("etiqueta"), "regla": regla, "variables": [{"variable": x, "valor": vig[x]} for x in variables],
                "limpiable": not conservar and nota is None, "nota": nota}
        no_completos.append(fila)
        if contextos is not None and fila["limpiable"]:
            contextos[caso_id] = Contexto(q["id"], definicion, m, vig)
    limpiables = [f for f in no_completos if f["limpiable"]]
    totales = {"casos": len(limpiables), "variables": sum(len(f["variables"]) for f in limpiables)}
    return {
        "estudio": {k: e[k] for k in ("id", "codigo", "nombre", "modo_discado", "zona_horaria")},
        "cuestionario_version": q["version"],
        "generado_en": db.uno(cur, "SELECT clock_timestamp() AS t")["t"],
        "conservar": conservar,
        "puede_limpiar": not conservar and totales["casos"] > 0,
        "revisados": len(ids),
        "no_completos": no_completos,
        "completas_inconsistentes": inconsistentes,
        "sin_revisar": sin_revisar,
        "totales": totales,
        "huella": _huella(no_completos),
    }


def informe(cur, estudio_id: int, *, presupuesto_s: float | None = PRESUPUESTO_S,
            reloj: Callable[[], float] = time.monotonic) -> dict:
    """R101.5: «Respuestas fuera del recorrido» de un estudio, con el motor nuevo.

    - No completos (cualquier disposición que no es Completa): las variables que el descarte de R101.4 sacaría con
      la regla de su disposición, con sus valores. Se pueden limpiar, salvo con `conservar`, en una entrevista en curso
      o si el caso tiene respuestas de otra versión del cuestionario (el motor de la vigente no sabe su recorrido).
    - Completas inconsistentes: la pantalla de más y la respuesta salteada que la habilitó. Solo se señalan.

    Pasa el prefiltro de SQL (casos_candidatos) y recorre solo esos casos. Con `presupuesto_s` (la API), si se pasa
    tira SegundoPlano; sin él (el trabajo descargas), no corta."""
    return _analizar(cur, estudio_id, presupuesto_s=presupuesto_s, reloj=reloj)


def _texto(v: Any) -> Any:
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, list) and all(isinstance(x, (str, int, float)) for x in v):
        return ",".join(map(str, v))
    return json.dumps(v, ensure_ascii=False)


def a_xlsx(d: dict) -> tuple[bytes, str]:
    """El informe como libro de Excel: Ficha, No completas (una fila por variable) y Completas inconsistentes (una fila
    por respuesta que habilitó una pantalla de más)."""
    from .tablero_excel import _Libro

    est = d["estudio"]
    libro = _Libro(est["zona_horaria"])
    notas = [f"Versión del cuestionario: {d['cuestionario_version']}",
             f"Casos revisados (con alguna respuesta cambiada o de otra versión): {d['revisados']}",
             f"Se pueden limpiar: {d['totales']['casos']} casos, {d['totales']['variables']} respuestas",
             "Las completas inconsistentes solo se señalan: no se pueden corregir sin volver a preguntar."]
    if d["conservar"]:
        notas.append("El cuestionario conserva las respuestas fuera del recorrido (marcadas en la exportación): no se limpia.")
    notas += [f"Caso {x['identificador']} sin revisar: {x['error']}" for x in d["sin_revisar"]]
    libro.ficha("Respuestas fuera del recorrido", est, "Casos ya tomados", d["generado_en"], notas)
    libro.hoja("No completas", ["Caso", "Identificador", "Disposición", "Variable", "Valor", "Se limpia", "Nota"],
               [[f["caso_id"], f["identificador"], f"{f['disposicion']} {f['etiqueta'] or ''}".strip() if f["disposicion"] is not None else "",
                 v["variable"], _texto(v["valor"]), "sí" if f["limpiable"] else "no", f["nota"] or ""]
                for f in d["no_completos"] for v in f["variables"]])
    libro.hoja("Completas inconsistentes", ["Caso", "Identificador", "Pantalla de más", "Respuesta que la habilitó", "Valor"],
               [[f["caso_id"], f["identificador"], f["pantalla"], h["variable"], _texto(h["valor"])]
                for f in d["completas_inconsistentes"] for h in (f["habilitada_por"] or [{"variable": "", "valor": None}])])
    return libro.bytes(), f"{est['codigo']}-fuera-de-recorrido.xlsx"


def casos_del_informe(d: dict) -> int:
    """Cuántos casos nombra el informe (no completos y completas inconsistentes)."""
    return len({f["caso_id"] for f in d["no_completos"]} | {f["caso_id"] for f in d["completas_inconsistentes"]})


def excel(cur, estudio_id: int, *, presupuesto_s: float | None = PRESUPUESTO_S) -> tuple[bytes, str, int]:
    """(contenido, nombre, casos): el Excel del informe. El trabajo descargas lo llama sin presupuesto."""
    d = informe(cur, estudio_id, presupuesto_s=presupuesto_s)
    contenido, nombre = a_xlsx(d)
    return contenido, nombre, casos_del_informe(d)


def pedir(cur, u: Usuario, estudio_id: int) -> dict:
    """El informe en segundo plano: lo encola la base (pedir_informe_fuera_de_recorrido) y lo arma el trabajo
    descargas; aparece en «Mis descargas» de quien lo pidió."""
    from . import descargas

    if not db.uno(cur, "SELECT 1 AS x FROM invoke.estudio WHERE id = %s", (estudio_id,)):
        raise ErrorHttp(404, "estudio inexistente")
    did = db.uno(cur, "SELECT invoke.pedir_informe_fuera_de_recorrido(%s, %s) AS id", (estudio_id, u.uid))["id"]
    return descargas.de(cur, u, did)


def _entero(v: Any, nombre: str) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        raise ErrorHttp(400, f"falta {nombre}") from None


def limpiar(cur, u: Usuario, estudio_id: int, esperado: dict, *, presupuesto_s: float | None = PRESUPUESTO_S,
            reloj: Callable[[], float] = time.monotonic) -> dict:
    """R101.5: limpia los no completos del informe con el descarte de R101.4 (la regla de su disposición), con su nulo
    y su evento `respuesta_descartada` (autor, origen «limpieza» y el id de la limpieza). Antes deja el hecho de estudio
    `limpieza_fuera_de_recorrido` con quién la hizo; la base exige que sea un administrador (0046).

    `esperado` es lo que se confirmó: {huella, casos, variables, caso_ids}. Se rehace el informe de esos casos dentro
    de la transacción y, si cambió algo (otra respuesta, un caso que se retomó), 409: hay que revisarlo de nuevo."""
    if not u.tiene("administrador"):
        raise ErrorHttp(403, "solo la administración limpia las respuestas fuera del recorrido")
    ids = esperado.get("caso_ids")
    if not isinstance(ids, list) or not ids:
        raise ErrorHttp(400, "falta la lista de casos del informe")
    ids = sorted({_entero(x, "el caso") for x in ids})
    casos, variables = _entero(esperado.get("casos"), "el total de casos"), _entero(esperado.get("variables"), "el total de variables")
    contextos: dict[int, Contexto] = {}
    try:
        d = _analizar(cur, estudio_id, presupuesto_s=presupuesto_s, reloj=reloj, caso_ids=ids, contextos=contextos)
    except SegundoPlano:
        raise ErrorHttp(409, "son demasiados casos para limpiarlos de una vez desde acá") from None
    if d["conservar"]:
        raise ErrorHttp(409, "el cuestionario conserva las respuestas fuera del recorrido: no se limpia")
    if (d["huella"], d["totales"]["casos"], d["totales"]["variables"]) != (esperado.get("huella"), casos, variables) \
            or sorted(contextos) != ids:
        raise ErrorHttp(409, "los casos cambiaron desde el informe: revisalos de nuevo antes de limpiar")
    ev = db.evento(cur, "limpieza_fuera_de_recorrido", estudio_id=estudio_id, autor=u.uid,
                   datos={"casos": casos, "variables": variables, "caso_ids": ids, "huella": d["huella"]})
    descartadas = 0
    for f in d["no_completos"]:
        if f["limpiable"]:
            descartadas += len(descartar(cur, f["caso_id"], regla=f["regla"], autor=u.uid, ctx=contextos[f["caso_id"]],
                                         datos_extra={"origen": "limpieza", "limpieza_evento": ev}))
    return {"evento": ev, "casos": casos, "variables": descartadas}
