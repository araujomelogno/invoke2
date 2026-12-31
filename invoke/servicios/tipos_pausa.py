"""C107, R107.1 y R107.2: los tipos de pausa
(specs/INVOKE 2 — C105 a C 107 teléfonos principal y secundarios.md, «C107 Tipos de pausa»).

La regla vive en la base (migración 0052): `invoke.configurar_tipo_pausa` (solo la administración, nombres únicos y
reservados, una versión nueva y el hecho `tipo_pausa_configurado` con quién), `invoke.tipos_pausa_admin` (la lista con
su historial) e `invoke.tipos_pausa_ofrecidos` (lo que el puesto ofrece al pausar). Acá solo se valida la forma del
pedido para contestar un 400 en castellano antes de llamar a la base.

No hay borrado: «un tipo usado no se borra, se desactiva». Los tipos del sistema (Inactividad y No atendió) se ven en
la lista y no se editan ni se ofrecen.
"""
from __future__ import annotations

from .. import db
from ..enrutador import ErrorHttp, Usuario

NOMBRE_MAX = 40


def listar(cur, u: Usuario) -> list[dict]:
    """Todos los tipos, con su versión vigente, si son del sistema, si se ofrecen y su historial (quién y cuándo)."""
    return db.uno(cur, "SELECT invoke.tipos_pausa_admin(%s) AS t", (u.uid,))["t"]


def ofrecidos(cur) -> list[dict]:
    """Los que el puesto ofrece al tocar «Pausa» o «Pausa al terminar»: activos y no del sistema, en su orden."""
    return db.todos(cur, "SELECT * FROM invoke.tipos_pausa_ofrecidos()")


def _bool(datos: dict, clave: str, defecto: bool | None = None) -> bool:
    v = datos.get(clave, defecto)
    if not isinstance(v, bool):
        raise ErrorHttp(400, {"activo": "activo: sí o no",
                              "cuenta_trabajadas": "cuenta como horas trabajadas: sí o no"}[clave])
    return v


def _entero(v, texto: str, minimo: int, maximo: int | None = None) -> int:
    if isinstance(v, bool):
        raise ErrorHttp(400, texto)
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ErrorHttp(400, texto) from None
    if str(v).strip() != str(n) or n < minimo or (maximo is not None and n > maximo):
        raise ErrorHttp(400, texto)
    return n


def configurar(cur, u: Usuario, datos: dict, tipo_id: int | None = None) -> dict:
    """Crea (sin `tipo_id`) o edita un tipo: nombre, activo, cuenta como horas trabajadas, minutos máximos (vacío: sin
    máximo) y orden. Desactivar y reactivar son una edición con `activo`. Devuelve el tipo y la lista entera."""
    datos = datos or {}
    nombre = str(datos.get("nombre") or "").strip()
    if not nombre:
        raise ErrorHttp(400, "el tipo de pausa necesita un nombre")
    if len(nombre) > NOMBRE_MAX:
        raise ErrorHttp(400, f"el nombre del tipo de pausa tiene hasta {NOMBRE_MAX} caracteres")
    minutos = datos.get("minutos_maximos")
    minutos = None if minutos in (None, "") else _entero(minutos, "los minutos máximos van de 1 a 1440, o vacío", 1, 1440)
    previo = None
    if tipo_id is not None:
        previo = next((t for t in listar(cur, u) if t["id"] == tipo_id), None)
        if previo is None:
            raise ErrorHttp(404, "no existe ese tipo de pausa")
        if previo["sistema"]:
            raise ErrorHttp(409, "los tipos del sistema no se editan")
    orden = datos.get("orden")
    if orden in (None, ""):
        orden = previo["orden"] if previo else _orden_al_final(cur)
    orden = _entero(orden, "el orden es un número entero desde 0", 0, 100000)
    r = db.uno(cur, "SELECT invoke.configurar_tipo_pausa(%s, %s, %s, %s, %s, %s, %s) AS id",
               (u.uid, tipo_id, nombre, _bool(datos, "activo", previo["activo"] if previo else True),
                _bool(datos, "cuenta_trabajadas", previo["cuenta_trabajadas"] if previo else None), minutos, orden))
    tipos = listar(cur, u)
    return {"id": r["id"], "tipo": next(t for t in tipos if t["id"] == r["id"]), "tipos": tipos}


def _orden_al_final(cur) -> int:
    """Un tipo nuevo sin orden va después de los que el puesto ofrece hoy, de diez en diez (como los de arranque)."""
    r = db.uno(cur, "SELECT COALESCE(max(orden), 0) AS m FROM invoke.tipos_pausa_ofrecidos()")
    return (r["m"] // 10 + 1) * 10
