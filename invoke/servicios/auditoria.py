"""C102 y C103: la auditoría de caso y la de estudio, sobre la base (R102.1, R102.3, R102.4).

Este módulo trae los eventos y los enriquece en una sola consulta (`ENRIQUECER`); la traducción a palabras es la de
`invoke.dominio.auditoria`, la única. Las *fuentes* son funciones SQL inlinables de la 0047, así el filtro tiene una
sola definición y la expresión de cada índice coincide con la de la consulta:

- `invoke.auditoria_eventos_caso(caso)`: la historia de un caso (C102);
- `invoke.auditoria_estudio_eventos(estudio, filtro)`: el registro filtrado de un estudio (C103).

El acceso lo vuelve a mirar la base (`invoke.puede_auditar`, regla 3), y el registro de uso (`auditoria_consultada`,
`auditoria_descargada`) lo valida un disparador: se escribe con `db.evento`.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .. import db
from ..dominio import auditoria as dominio
from ..enrutador import ErrorHttp, Usuario
from .detalle_llamadas import TIPO_CSV  # noqa: F401 - el mismo tipo de archivo que C32

SIN_ACCESO = "solo la supervisión y la administración ven la auditoría"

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
