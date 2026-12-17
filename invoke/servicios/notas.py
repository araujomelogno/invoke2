"""C31: notas del caso.

Una nota es un hecho (`caso_nota`): texto, quién, cuándo y, si la hay, la llamada en la que se
escribió. No se edita ni se borra; la base rechaza la vacía y la que pasa de 500 caracteres
(`invoke.nota_largo_maximo`, P-C31). La ven todos los encuestadores que reciben el caso y la
supervisión.

El panel de notas del puesto mezcla tres cosas que hasta C31 estaban desparramadas, cada una con
quién y cuándo: las notas, los motivos que se escribieron al clasificar (una interrumpida, un «no
cumple condición») y la nota del supervisor al reservar el caso (C18).
"""
from __future__ import annotations

from .. import db
from ..enrutador import ErrorHttp, Usuario

LARGO_MAXIMO = 500


def escribir(cur, u: Usuario, caso_id: int, texto: str, *, participante_id: int | None,
             llamada_id: str | None = None, origen: str = "panel") -> dict:
    texto = (texto or "").strip()
    if not texto:
        raise ErrorHttp(400, "la nota está vacía")
    if len(texto) > LARGO_MAXIMO:
        raise ErrorHttp(400, f"la nota tiene {len(texto)} caracteres: el máximo es {LARGO_MAXIMO}")
    db.evento(cur, "caso_nota", caso_id=caso_id, participante_id=participante_id, llamada_id=llamada_id, autor=u.uid,
              datos={"texto": texto, "origen": origen})
    return {"notas": del_caso(cur, caso_id)}


def del_caso(cur, caso_id: int) -> list[dict]:
    """Lo último primero (R31.5: la última se ve sin abrir nada)."""
    return db.todos(cur, """
        SELECT x.tipo, x.texto, x.autor, x.ocurrido_en, x.llamada_id, x.detalle FROM (
          SELECT 'nota' AS tipo, e.datos ->> 'texto' AS texto, COALESCE(u.nombre, e.autor) AS autor, e.ocurrido_en,
                 e.llamada_id, e.id, NULL::text AS detalle
          FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor
          WHERE e.caso_id = %s AND e.tipo = 'caso_nota'
          UNION ALL
          -- C60: el motivo de una corrección, con lo que decía el intento y lo que dice ahora.
          SELECT CASE WHEN e.datos ->> 'origen' = 'reclasificacion' THEN 'correccion' ELSE 'motivo' END,
                 e.datos ->> 'motivo', COALESCE(u.nombre, p.nombre, e.autor), e.ocurrido_en, e.llamada_id, e.id,
                 CASE WHEN e.datos ->> 'origen' = 'reclasificacion'
                      THEN COALESCE(dd.etiqueta, e.datos ->> 'desde') || ' → ' || COALESCE(d.etiqueta, e.datos ->> 'codigo')
                      ELSE d.etiqueta END
          FROM invoke.evento e
          JOIN invoke.estudio es ON es.id = e.estudio_id
          LEFT JOIN invoke.disposicion_encuesta d ON d.version_diccionario = es.version_diccionario
           AND d.codigo = (e.datos ->> 'codigo')::smallint
          LEFT JOIN invoke.disposicion_encuesta dd ON dd.version_diccionario = es.version_diccionario
           AND dd.codigo = (e.datos ->> 'desde')::smallint
          LEFT JOIN invoke.participante p ON p.id = e.participante_id
          LEFT JOIN invoke.usuario u ON u.uid = COALESCE(e.autor, p.usuario_uid)
          WHERE e.caso_id = %s AND e.tipo = 'disposicion_encuesta' AND btrim(COALESCE(e.datos ->> 'motivo', '')) <> ''
          UNION ALL
          SELECT 'supervisor', e.datos ->> 'nota', COALESCE(u.nombre, e.autor), e.ocurrido_en, NULL, e.id, NULL
          FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor
          WHERE e.caso_id = %s AND e.tipo = 'caso_reservado' AND e.datos ->> 'origen' = 'supervisor'
            AND btrim(COALESCE(e.datos ->> 'nota', '')) <> ''
        ) x ORDER BY x.ocurrido_en DESC, x.id DESC""", (caso_id, caso_id, caso_id))


def ultima_por_caso(cur, casos: list[int]) -> dict[int, dict]:
    """R31.8: la última nota de cada caso, para los listados de agendas y parciales."""
    if not casos:
        return {}
    filas = db.todos(cur, """
        SELECT DISTINCT ON (e.caso_id) e.caso_id, e.datos ->> 'texto' AS texto, COALESCE(u.nombre, e.autor) AS autor,
               e.ocurrido_en, count(*) OVER (PARTITION BY e.caso_id) AS cuantas
        FROM invoke.evento e LEFT JOIN invoke.usuario u ON u.uid = e.autor
        WHERE e.tipo = 'caso_nota' AND e.caso_id = ANY (%s)
        ORDER BY e.caso_id, e.id DESC""", (list(casos),))
    return {f["caso_id"]: f for f in filas}
