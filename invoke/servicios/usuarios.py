"""Usuarios y roles. Firebase Auth autentica; los roles viven en Postgres."""
from __future__ import annotations

from .. import db
from ..enrutador import ErrorHttp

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


def guardar(cur, datos: dict) -> dict:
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
