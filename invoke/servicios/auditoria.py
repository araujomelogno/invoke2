"""C102 y C103: la auditoría de caso y la de estudio, sobre la base (R102.1, R102.3, R102.4).

Este módulo trae los eventos y los enriquece en una sola consulta (`ENRIQUECER`); la traducción a palabras es la de
`invoke.dominio.auditoria`, la única. Las *fuentes* son funciones SQL inlinables de la 0047, así el filtro tiene una
sola definición y la expresión de cada índice coincide con la de la consulta:

- `invoke.auditoria_casos_por_numero(estudio, numero)`: los casos de un número, por la muestra y por las llamadas
  (C102, R102.5);
- `invoke.auditoria_eventos_caso(caso)`: la historia de un caso (C102, R102.6);
- `invoke.auditoria_estudio_eventos(estudio, filtro)`: el registro filtrado de un estudio (C103).

El acceso lo vuelve a mirar la base (`invoke.puede_auditar`, regla 3), y el registro de uso (`auditoria_consultada`,
`auditoria_descargada`) lo valida un disparador: se escribe con `db.evento`.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .. import db
from ..dominio import auditoria as dominio
from ..enrutador import ErrorHttp, Usuario
from .agendas import LIMITE_BUSQUEDA
from .detalle_llamadas import TIPO_CSV

SIN_ACCESO = "solo la supervisión y la administración ven la auditoría"
# R102.5: el texto exacto del criterio.
SIN_CASOS = "Ese número no tiene casos ni llamadas en este estudio"
# La búsqueda trae de una vez la línea de tiempo de hasta tantos casos, como la búsqueda de la sala (C18b).
LIMITE_CASOS = LIMITE_BUSQUEDA
FUENTE_CASO = "SELECT * FROM invoke.auditoria_eventos_caso(%s)"

# El único enriquecimiento de los eventos, para la pantalla, la descarga directa y el trabajo `descargas`:
#   numero          el de la llamada_originada de su llamada (el de la muestra; si falta, el normalizado);
#   encuestador     el participante del evento o, si no tiene, el de su llamada (conectada; si no, originada),
#                   como invoke.llamada (0007): así la disposición automática y lo de ARI dicen de quién son;
#   autor_nombre    el nombre del usuario, o el autor tal cual (sistema, pacer, ari);
#   reserva_*       el caso_reservado que precede a un caso_asignado con reserva (la sala o la agenda propia). La
#                   condición sobre e va adentro: el plan la hace One-Time Filter y solo cuesta en esos eventos;
#   del_numero      si la llamada es al número buscado (C102; con %s nulo, nunca).
# Lleva un %s (el número buscado) antes de los de la fuente. El orden es el del pedido: fecha y hora, y el id para
# lo simultáneo (un caso_cerrado comparte la hora de su disposición; la inactividad se fecha hacia atrás).
ENRIQUECER = """
SELECT e.id, e.tipo, e.ocurrido_en, e.estudio_id, e.caso_id, e.llamada_id, e.participante_id, e.autor, e.datos,
       c.identificador,
       COALESCE(o.datos ->> 'numero', o.datos ->> 'numero_normalizado') AS numero,
       COALESCE(pe.nombre, pl.nombre) AS encuestador,
       COALESCE(pe.usuario_uid, pl.usuario_uid) AS encuestador_uid,
       COALESCE(u.nombre, e.autor) AS autor_nombre,
       r.origen AS reserva_origen, r.autor AS reserva_autor,
       COALESCE(COALESCE(o.datos ->> 'numero_normalizado', invoke.normalizar_telefono(o.datos ->> 'numero'))
                = invoke.normalizar_telefono(%s::text), false) AS del_numero
FROM ({fuente}) e
LEFT JOIN invoke.caso c ON c.id = e.caso_id
LEFT JOIN LATERAL (SELECT x.datos, x.participante_id FROM invoke.evento x
                   WHERE e.llamada_id IS NOT NULL AND x.llamada_id = e.llamada_id AND x.tipo = 'llamada_originada'
                   ORDER BY x.id LIMIT 1) o ON true
LEFT JOIN LATERAL (SELECT x.participante_id FROM invoke.evento x
                   WHERE e.participante_id IS NULL AND e.llamada_id IS NOT NULL
                     AND x.llamada_id = e.llamada_id AND x.tipo = 'llamada_conectada'
                   ORDER BY x.id DESC LIMIT 1) k ON true
LEFT JOIN invoke.participante pe ON pe.id = e.participante_id
LEFT JOIN invoke.participante pl ON pl.id = COALESCE(k.participante_id, o.participante_id)
LEFT JOIN invoke.usuario u ON u.uid = e.autor
LEFT JOIN LATERAL (SELECT x.datos ->> 'origen' AS origen, COALESCE(ux.nombre, x.autor) AS autor
                   FROM invoke.evento x LEFT JOIN invoke.usuario ux ON ux.uid = x.autor
                   WHERE e.tipo = 'caso_asignado' AND e.datos ? 'reserva'
                     AND x.caso_id = e.caso_id AND x.tipo = 'caso_reservado'
                     AND x.participante_id = e.participante_id AND x.id < e.id
                   ORDER BY x.id DESC LIMIT 1) r ON true
ORDER BY e.ocurrido_en, e.id
"""


def consulta(fuente: str) -> str:
    """ENRIQUECER sobre una fuente (una consulta que devuelve filas de invoke.evento)."""
    return ENRIQUECER.replace("{fuente}", fuente)


def contexto(cur, estudio_id: int) -> dominio.Contexto:
    """La zona del estudio y las etiquetas de su versión del diccionario (regla 12), en una sola consulta."""
    r = db.uno(cur, """
        SELECT e.zona_horaria,
               COALESCE((SELECT jsonb_object_agg(d.codigo, d.etiqueta) FROM invoke.disposicion_telefono d
                         WHERE d.version_diccionario = e.version_diccionario), '{}') AS tel,
               COALESCE((SELECT jsonb_object_agg(d.codigo, d.etiqueta) FROM invoke.disposicion_encuesta d
                         WHERE d.version_diccionario = e.version_diccionario), '{}') AS enc
        FROM invoke.estudio e WHERE e.id = %s""", (estudio_id,))
    if not r:
        raise ErrorHttp(404, "estudio inexistente")
    return dominio.Contexto(zona=r["zona_horaria"], etiquetas_tel={int(k): v for k, v in r["tel"].items()},
                            etiquetas_enc={int(k): v for k, v in r["enc"].items()})


def _estudio(cur, u: Usuario, estudio_id: int) -> dict:
    """El estudio, si existe (404) y quien pide puede auditarlo (403). La base lo vuelve a mirar al registrar."""
    e = db.uno(cur, "SELECT id, codigo, nombre, zona_horaria, version_diccionario FROM invoke.estudio WHERE id = %s",
               (estudio_id,))
    if not e:
        raise ErrorHttp(404, "estudio inexistente")
    if not db.uno(cur, "SELECT invoke.puede_auditar(%s, %s) AS ok", (u.uid, estudio_id))["ok"]:
        raise ErrorHttp(403, SIN_ACCESO)
    return e


def eventos(cur, fuente: str, params: Sequence[Any], numero: str | None = None) -> list[dict]:
    """Los eventos enriquecidos de una fuente, en orden de fecha y hora."""
    return db.todos(cur, consulta(fuente), (numero, *params))


def filas(cur, fuente: str, params: Sequence[Any], ctx: dominio.Contexto, numero: str | None = None) -> list[dict]:
    """Las filas de R102.1 de una fuente: `[dominio.fila(ev, ctx) for ev in …]`."""
    return [dominio.fila(ev, ctx) for ev in eventos(cur, fuente, params, numero)]


def csv_bytes(filas_: Iterable[Mapping]) -> bytes:
    """R102.4: UTF-8 con BOM y punto y coma, como C32."""
    return ("\ufeff" + dominio.a_csv(filas_)).encode("utf-8")


# ─────────────────────────── C102: auditoría de caso ───────────────────────────

# R102.5: el listado cuando el número está en más de un caso. Identificador, muestra, estado y última disposición
# salen de caso_estado, como en la ficha del caso y en la búsqueda de la sala: es una pantalla operativa, y el
# archivo no lleva nada de esto (regla 2, DI-229). LEFT JOIN: sin proyección, el caso igual se lista.
_LISTADO = """
SELECT c.id AS caso_id, c.identificador, g.nombre AS muestra, ce.estado, ce.motivo_cierre,
       ce.ultima_disp_tel, dt.etiqueta AS ultima_disp_tel_etiqueta,
       ce.ultima_disp_enc, de.etiqueta AS ultima_disp_enc_etiqueta
FROM invoke.caso c
JOIN invoke.estudio e ON e.id = c.estudio_id
JOIN invoke.guia g ON g.id = c.guia_id
LEFT JOIN invoke.caso_estado ce ON ce.caso_id = c.id
LEFT JOIN invoke.disposicion_telefono dt ON dt.version_diccionario = e.version_diccionario AND dt.codigo = ce.ultima_disp_tel
LEFT JOIN invoke.disposicion_encuesta de ON de.version_diccionario = e.version_diccionario AND de.codigo = ce.ultima_disp_enc
WHERE c.id = ANY(%s)
ORDER BY c.id
"""


def _digitos(texto: Any) -> str:
    return re.sub(r"\D", "", str(texto or ""))


def _seguro(texto: Any) -> str:
    """Un pedazo de nombre de archivo sin caracteres raros (va en Content-Disposition)."""
    return re.sub(r"[^0-9A-Za-z._-]+", "_", str(texto or "")).strip("_.")


def nombre_caso(codigo: str, *, telefono: str | None = None, caso: Mapping | None = None) -> str:
    """R102.4: `{codigo}_auditoria_caso_{los dígitos tal como se escribieron}.csv`; abierta por caso (desde la ficha
    o desde la auditoría de estudio), con su identificador o su número de caso."""
    if telefono is not None:
        cola = _digitos(telefono)
    else:
        cola = _seguro((caso or {}).get("identificador")) or str((caso or {}).get("caso_id") or (caso or {}).get("id"))
    return f"{_seguro(codigo)}_auditoria_caso_{cola}.csv"


def _ultima(c: Mapping) -> str:
    partes = []
    for codigo, etiqueta in ((c.get("ultima_disp_tel"), c.get("ultima_disp_tel_etiqueta")),
                             (c.get("ultima_disp_enc"), c.get("ultima_disp_enc_etiqueta"))):
        if codigo is not None:
            partes.append(f"{codigo} {etiqueta}" if etiqueta else str(codigo))
    return " · ".join(partes)


def _listado(cur, ids: Sequence[int], marcas: Mapping[int, Mapping] | None = None) -> list[dict]:
    casos = db.todos(cur, _LISTADO, (list(ids),))
    for c in casos:
        c["ultima_disposicion"] = _ultima(c)
        m = (marcas or {}).get(c["caso_id"], {})
        c["por_muestra"], c["por_llamada"] = bool(m.get("por_muestra")), bool(m.get("por_llamada"))
    return casos


def _linea(cur, caso: Mapping, ctx: dominio.Contexto, numero: str | None) -> list[dict]:
    """La línea de tiempo de un caso (R102.6), completa y en orden. Lo que la fuente trae sin caso (la carga de su
    muestra, lo técnico de sus llamadas, la lista negra de sus números) lleva el caso auditado en las columnas caso e
    identificador: en un archivo con varios casos, cada fila dice de cuál es la historia."""
    filas_ = filas(cur, FUENTE_CASO, (caso["caso_id"],), ctx, numero)
    for f in filas_:
        if f["caso"] is None:
            f["caso"], f["identificador"] = caso["caso_id"], caso.get("identificador") or ""
    return filas_


def _casos_del_numero(cur, estudio_id: int, telefono: str) -> tuple[str, list[dict]]:
    """R102.5: el número normalizado como la muestra y los casos que lo tienen, en la muestra o en una llamada."""
    norm = db.uno(cur, "SELECT invoke.normalizar_telefono(%s) AS n", (telefono,))["n"] or ""
    encontrados = db.todos(cur, "SELECT * FROM invoke.auditoria_casos_por_numero(%s, %s)", (estudio_id, telefono))
    return norm, encontrados


def _telefono(telefono: Any) -> str:
    t = str(telefono or "").strip()
    if not _digitos(t):
        raise ErrorHttp(400, "escribí un teléfono, como sea: 099 123 456, 099123456 o +598 99 123 456")
    return t


def _respuesta(e: Mapping, casos: list[dict], lineas: dict, *, telefono: str | None, norm: str | None, total: int,
               nombre: str) -> dict:
    mensaje = None
    if not total:
        mensaje = SIN_CASOS
    elif total > len(casos):
        mensaje = f"El número está en {total} casos de este estudio: se muestran los primeros {len(casos)}."
    return {"estudio_id": e["id"], "codigo": e["codigo"], "telefono": telefono, "telefono_normalizado": norm,
            "casos": casos, "lineas": lineas, "total": total, "truncado": total > len(casos),
            "columnas": list(dominio.COLUMNAS), "nombre_archivo": nombre, "mensaje": mensaje}


def buscar_caso(cur, u: Usuario, estudio_id: int, telefono: Any) -> dict:
    """R102.5 y R102.6: los casos del estudio con ese número y la línea de tiempo de cada uno, de una vez (hasta
    LIMITE_CASOS): los filtros «Incluir técnicos» y «Solo este número» los aplica la pantalla sin volver a pedir, así
    cada búsqueda deja un solo `auditoria_consultada` (R102.3), también cuando no encuentra nada."""
    e = _estudio(cur, u, estudio_id)
    telefono = _telefono(telefono)
    norm, encontrados = _casos_del_numero(cur, estudio_id, telefono)
    marcas = {x["caso_id"]: x for x in encontrados}
    casos = _listado(cur, [x["caso_id"] for x in encontrados[:LIMITE_CASOS]], marcas)
    ctx = contexto(cur, estudio_id)
    lineas = {c["caso_id"]: _linea(cur, c, ctx, telefono) for c in casos}
    db.evento(cur, "auditoria_consultada", estudio_id=estudio_id, autor=u.uid,
              datos={"telefono": norm or _digitos(telefono), "casos": len(encontrados),
                     "caso_ids": [x["caso_id"] for x in encontrados], "origen": "busqueda"})
    return _respuesta(e, casos, lineas, telefono=telefono, norm=norm, total=len(encontrados),
                      nombre=nombre_caso(e["codigo"], telefono=telefono))


def _caso_de(cur, caso_id: int) -> dict:
    c = db.uno(cur, "SELECT id, estudio_id FROM invoke.caso WHERE id = %s", (caso_id,))
    if not c:
        raise ErrorHttp(404, "caso inexistente")
    return c


def caso(cur, u: Usuario, caso_id: int) -> dict:
    """La auditoría de un caso abierta por su número (P1 desde la ficha; C103 desde una fila): la misma forma que la
    búsqueda, sin número buscado. También deja `auditoria_consultada`, con origen `caso` (DI-231)."""
    c = _caso_de(cur, caso_id)
    e = _estudio(cur, u, c["estudio_id"])
    casos = _listado(cur, [caso_id])
    ctx = contexto(cur, e["id"])
    lineas = {x["caso_id"]: _linea(cur, x, ctx, None) for x in casos}
    db.evento(cur, "auditoria_consultada", estudio_id=e["id"], autor=u.uid,
              datos={"telefono": None, "casos": 1, "caso_ids": [caso_id], "origen": "caso"})
    return _respuesta(e, casos, lineas, telefono=None, norm=None, total=1, nombre=nombre_caso(e["codigo"], caso=casos[0]))


def _entero(v: Any, que: str) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        raise ErrorHttp(400, f"{que} tiene que ser un número") from None


def descargar_caso(cur, u: Usuario, estudio_id: int, d: Mapping) -> tuple[bytes, str, str]:
    """R102.7: baja lo que se está viendo, directo y sin cola. Rehace la consulta (no se fía de lo que manda la
    pantalla) y aplica los mismos filtros que ella (`dominio.visible`, gemela de `filasVisibles`). `caso` es un
    caso del listado o `todos`: varios casos van en el mismo archivo, uno detrás del otro, con la columna caso.
    Deja `auditoria_descargada` con el filtro y las filas (R102.3)."""
    e = _estudio(cur, u, estudio_id)
    tecnicos, solo_numero = bool(d.get("tecnicos")), bool(d.get("solo_numero"))
    if str(d.get("telefono") or "").strip():
        telefono = _telefono(d.get("telefono"))
        norm, encontrados = _casos_del_numero(cur, estudio_id, telefono)
        ids = [x["caso_id"] for x in encontrados[:LIMITE_CASOS]]
        numero, nombre = telefono, nombre_caso(e["codigo"], telefono=telefono)
    elif d.get("caso_id") is not None:
        c = _caso_de(cur, _entero(d.get("caso_id"), "el caso"))
        if c["estudio_id"] != estudio_id:
            raise ErrorHttp(404, "ese caso no es de este estudio")
        ids, norm, numero, nombre, solo_numero = [c["id"]], None, None, None, False
    else:
        raise ErrorHttp(400, "falta el teléfono o el caso")
    eleccion = d.get("caso", "todos")
    if eleccion != "todos":
        elegido = _entero(eleccion, "el caso")
        if elegido not in ids:
            raise ErrorHttp(404, "ese caso no está entre los de la búsqueda")
        ids = [elegido]
    casos = _listado(cur, ids)
    if nombre is None:
        nombre = nombre_caso(e["codigo"], caso=casos[0])
    ctx = contexto(cur, estudio_id)
    visibles = [f for c in casos for f in _linea(cur, c, ctx, numero)
                if dominio.visible(f, tecnicos=tecnicos, solo_numero=solo_numero)]
    if not visibles:
        raise ErrorHttp(409, "con estos filtros no hay ninguna fila: no hay nada que descargar")
    db.evento(cur, "auditoria_descargada", estudio_id=estudio_id, autor=u.uid,
              datos={"alcance": "caso", "via": "directa",
                     "filtro": {"telefono": norm, "caso_ids": [c["caso_id"] for c in casos], "tecnicos": tecnicos,
                                "solo_numero": solo_numero},
                     "filas": len(visibles)})
    return csv_bytes(visibles), TIPO_CSV, nombre
