"""Contraseñas con hash y tokens JWT: se guarda un hash, nunca la clave; y se verifica firma, algoritmo y expiración."""
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

import settings

ALGORITHM = "HS256"  # explícito al firmar y al verificar
hasher = PasswordHash.recommended()  # argon2 con sal propia en cada hash


class TokenAbsent(Exception):
    """No llegó token."""


class TokenInvalid(Exception):
    """Firma mala, algoritmo no permitido, formato roto o datos que faltan."""


class TokenExpired(Exception):
    """Firma buena, pero el exp ya pasó."""


def hash_password(password):
    return hasher.hash(password)


def verify_password(password, password_hash):
    return hasher.verify(password, password_hash)


def create_access_token(email, role, expires_delta=None):
    now = datetime.now(timezone.utc)
    delta = expires_delta if expires_delta is not None else timedelta(minutes=settings.jwt_expire_minutes())
    payload = {"sub": email, "role": role, "iat": now, "exp": now + delta}
    return jwt.encode(payload, settings.jwt_secret(), algorithm=ALGORITHM)


def decode_token(token):
    """Devuelve el payload si el token es válido; si no, TokenAbsent, TokenExpired o TokenInvalid."""
    if not token:
        raise TokenAbsent()
    try:
        return jwt.decode(token, settings.jwt_secret(), algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.ExpiredSignatureError:  # va antes: es un caso particular de InvalidTokenError
        raise TokenExpired() from None
    except jwt.InvalidTokenError:
        raise TokenInvalid() from None
