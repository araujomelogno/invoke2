"""Usuarios y roles. Firebase Auth autentica; los roles viven en Postgres."""
from __future__ import annotations

from .. import db
from ..enrutador import ErrorHttp
from . import sesiones

ROLES = ("encuestador", "supervisor", "administrador", "investigador")

# Largo mínimo de la clave inicial (C7 de la segunda tanda). Firebase Auth exige 6 y, si no
# se valida acá, su ValueError llega a la pantalla como «error interno». Se pide más porque
# esa clave la usa una persona real para entrar al sistema. Es el único lugar donde está el
# número: la web lo lee de GET /api/usuarios/requisitos.
CLAVE_MINIMA = 12
assert CLAVE_MINIMA >= 6, "Firebase Auth rechaza claves de menos de 6 caracteres"
MENSAJE_CLAVE = f"la clave inicial tiene que tener al menos {CLAVE_MINIMA} caracteres"


def requisitos() -> dict:
    return {"clave_minima": CLAVE_MINIMA}


def listar(cur) -> list[dict]:
    return db.todos(cur, """SELECT u.*, p.id AS participante_id, COALESCE(p.opus_habilitado, false) AS opus_habilitado
                            FROM invoke.usuario u
                            LEFT JOIN invoke.participante p ON p.usuario_uid = u.uid ORDER BY u.nombre""")


def _uid_firebase(email: str, nombre: str, clave: str | None) -> str:
    from firebase_admin import auth as fb

    from ..auth import _firebase

    _firebase()
    try:
        return fb.get_user_by_email(email).uid
    except fb.UserNotFoundError:
        if not clave:
            raise ErrorHttp(400, f"el usuario no existe en Firebase: indicá una clave inicial de al menos {CLAVE_MINIMA} caracteres") from None
        return fb.create_user(email=email, password=clave, display_name=nombre).uid


def consecuencias(cur, uid: str) -> dict:
    """C19, R19.4: lo que se cierra si se desactiva a este usuario, en una frase para confirmar."""
    u = db.uno(cur, "SELECT nombre, activo FROM invoke.usuario WHERE uid = %s", (uid,))
    if not u:
        raise ErrorHttp(404, "usuario inexistente")
    c = db.uno(cur, "SELECT * FROM invoke.consecuencias_desactivar(%s)", (uid,)) or {}
    return {**c, "nombre": u["nombre"], "activo": u["activo"], "texto": texto_consecuencias(u["nombre"], c)}


def texto_consecuencias(nombre: str, c: dict) -> str:
    """«Ana está en llamada en el estudio X y tiene 4 agendas para hoy, que van a quedar libres»."""
    primero = (nombre or "").split(" ")[0] or "El usuario"
    estado = c.get("estado") or "desconectado"
    partes = []
    if estado in ("en_llamada", "clasificando"):
        partes.append(f"está en llamada en el estudio {c.get('estudio')}: la llamada se corta y el caso vuelve a la cola")
    elif estado != "desconectado":
        partes.append(f"está trabajando en el estudio {c.get('estudio')}: se le cierra la sesión"
                      + (" y el caso que tiene abierto vuelve a la cola" if c.get("caso_id") else ""))
    reservas, hoy = c.get("reservas") or 0, c.get("reservas_hoy") or 0
    if reservas == 1:
        partes.append(f"tiene una agenda personal{' para hoy' if hoy else ''}, que va a quedar libre para cualquier encuestador")
    elif reservas:
        cuando = " para hoy" if hoy == reservas else (f", {hoy} para hoy," if hoy else "")
        partes.append(f"tiene {reservas} agendas personales{cuando} que van a quedar libres para cualquier encuestador")
    if not partes:
        return f"{primero} no está conectado ni tiene agendas personales: no se cierra nada."
    return f"{primero} " + " y ".join(partes) + "."


def guardar(cur, datos: dict, autor: str | None = None) -> dict:
    email = (datos.get("email") or "").strip().lower()
    nombre = (datos.get("nombre") or "").strip()
    roles = [r for r in datos.get("roles", []) if r in ROLES]
    if not email or not nombre or not roles:
        raise ErrorHttp(400, "email, nombre y al menos un rol")
    clave = datos.get("clave_inicial") or None
    if not datos.get("uid") and clave is not None and (not isinstance(clave, str) or len(clave) < CLAVE_MINIMA):
        # Antes de tocar Firebase: nada queda a medias.
        raise ErrorHttp(400, MENSAJE_CLAVE)
    uid = datos.get("uid") or _uid_firebase(email, nombre, clave)
    # La base deja el hecho con quién lo hizo (usuario_desactivado / usuario_reactivado, 0022).
    cur.execute("SELECT set_config('invoke.autor', %s, true)", (autor or "sistema",))
    antes = db.uno(cur, """SELECT u.activo, p.id AS participante_id FROM invoke.usuario u
                           LEFT JOIN invoke.participante p ON p.usuario_uid = u.uid WHERE u.uid = %s""", (uid,))
    if antes and antes["activo"] and not datos.get("activo", True) and antes["participante_id"]:
        # C19, R19.1: primero se cierra su sesión (con el cierre de C16: el caso vuelve a la cola, la
        # llamada se corta y el puesto se entera); la base libera las reservas al desactivarlo.
        sesiones.cerrar(cur, antes["participante_id"], "desactivado", autor=autor)
    u = db.uno(cur, """
        INSERT INTO invoke.usuario (uid, email, nombre, roles, activo) VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (uid) DO UPDATE SET email = EXCLUDED.email, nombre = EXCLUDED.nombre,
                                        roles = EXCLUDED.roles, activo = EXCLUDED.activo
        RETURNING *""", (uid, email, nombre, roles, datos.get("activo", True)))
    if "encuestador" in roles or "supervisor" in roles:
        # H4: Opus se habilita por puesto; toma efecto en el próximo inicio de sesión
        # (credenciales.rotar_sip reescribe ps_endpoints.allow).
        cur.execute("""INSERT INTO invoke.participante (tipo, usuario_uid, nombre, opus_habilitado)
                       VALUES ('encuestador_webrtc', %s, %s, %s)
                       ON CONFLICT (usuario_uid) DO UPDATE SET nombre = EXCLUDED.nombre,
                                                               opus_habilitado = EXCLUDED.opus_habilitado""",
                    (uid, nombre, bool(datos.get("opus_habilitado", False))))
    return u
