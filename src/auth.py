"""Registrar y autenticar usuarios. La clave entra por aquí y sale como hash: no se guarda ni se devuelve."""
from security import hash_password, verify_password

ROLES = ("curator", "reader")  # curator: ve y gestiona todas las lecturas; reader: solo las suyas
_DUMMY_HASH = hash_password("clave-que-nadie-usa")  # para que correo inexistente y clave mala tarden parecido


def register_user(users, email, password, role="reader"):
    if role not in ROLES:
        raise ValueError(f"Rol desconocido: {role}")
    users.create(email, hash_password(password), role)


def authenticate_user(users, email, password):
    """El usuario si el correo existe y la clave coincide; si no, None (sin decir cuál falló)."""
    user = users.get_by_email(email)
    if user is None:
        verify_password(password, _DUMMY_HASH)
        return None
    return user if verify_password(password, user["password_hash"]) else None
