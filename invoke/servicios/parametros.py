"""C90: parámetros globales del sistema (R90.1, R90.2).

Hasta C90 toda la configuración colgaba de `invoke.estudio`. El tronco es uno solo y lo comparten todos
los estudios, así que su techo vive en `invoke.parametro_global` (migración 0042): el tope de llamadas
simultáneas y el umbral a partir del cual una llamada sin terminar deja de contar (huérfana, R90.9).

La aplicación solo los lee; los cambia `invoke.fijar_parametro_global`, que deja quién y cuándo en
`invoke.parametro_global_cambio`. Las reglas (positivo, umbral de al menos 10 min) son de la base: un
valor fuera de ellas vuelve como 422 con el nombre de la restricción.

C108 (R108.5): los tres del aviso de caída del tronco, la ventana (1 a 120 minutos), el mínimo de llamadas y el
umbral (1 a 99 %). Los rangos también los controla la base (`parametro_global_alerta_red_ventana` y `_umbral`).
"""
from __future__ import annotations

from .. import db
from ..enrutador import ErrorHttp, Usuario

CLAVES = ("max_llamadas_simultaneas", "umbral_huerfanas_min",
          "alerta_red_ventana_min", "alerta_red_minimo_llamadas", "alerta_red_umbral_pct")


def listar(cur) -> dict:
    parametros = db.todos(cur, """
        SELECT p.clave, p.valor, p.descripcion, p.modificado_en, COALESCE(u.nombre, p.modificado_por) AS modificado_por_nombre
        FROM invoke.parametro_global p LEFT JOIN invoke.usuario u ON u.uid = p.modificado_por
        ORDER BY p.clave""")
    historial = db.todos(cur, """
        SELECT c.clave, c.antes, c.despues, c.en, COALESCE(u.nombre, c.autor) AS autor_nombre
        FROM invoke.parametro_global_cambio c LEFT JOIN invoke.usuario u ON u.uid = c.autor
        ORDER BY c.id DESC LIMIT 20""")
    return {"parametros": parametros, "historial": historial, "uso": db.uno(cur, "SELECT * FROM invoke.uso_del_tronco()")}


def fijar(cur, u: Usuario, clave: str, valor) -> dict:
    if clave not in CLAVES:
        raise ErrorHttp(404, f"no hay un parámetro global «{clave}»")
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErrorHttp(400, "el valor tiene que ser un número entero")
    # La base no acepta un cambio sin autor (invoke.autor_catalogo): queda en el historial.
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (u.uid,))
    return db.uno(cur, "SELECT * FROM invoke.fijar_parametro_global(%s, %s)", (clave, valor))
