"""Configuración desde el entorno. Nada de esto vive en el código ni en el repositorio:
en tu máquina sale de .env (ignorado por git) y en Vercel, de Settings → Environment Variables."""
import os

DEFAULT_ORIGINS = "http://localhost:3000,http://127.0.0.1:5500,http://localhost:5500"


def jwt_secret():
    secret = os.environ.get("JWT_SECRET")
    if not secret:
        raise RuntimeError("Falta JWT_SECRET: defínela en tu .env o en las variables del servidor")
    return secret


def jwt_expire_minutes():
    return int(os.environ.get("JWT_EXPIRE_MINUTES") or 30)


def allowed_origins():
    raw = os.environ.get("ALLOWED_ORIGINS") or DEFAULT_ORIGINS
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def allowed_origin_regex():
    return os.environ.get("ALLOWED_ORIGIN_REGEX") or None
