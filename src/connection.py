"""Conexión a MongoDB. La URI vive en MONGO_URI; la base se elige con MONGO_DB y solo se aceptan
bases <proyecto>_dev o test_<12 hex> (las de las pruebas). A diferencia del esqueleto del curso, aquí no se usa
sys.exit: en Vercel eso mataría la función. Se lanza DatabaseUnavailable y main.py responde 503."""
import os
import re

from pymongo import MongoClient
from pymongo.errors import PyMongoError

TEST_NAME = re.compile(r"^test_[0-9a-f]{12}$")
DEFAULT_DB = "radar_dev"


class DatabaseUnavailable(Exception):
    """Falta configuración o MongoDB no responde. Lleva un diagnóstico sin secretos."""


def is_safe_name(name):
    return bool(name) and (name.endswith("_dev") or bool(TEST_NAME.match(name)))


def check_name(name):
    if not is_safe_name(name):
        raise DatabaseUnavailable(f"Solo se usan bases <proyecto>_dev o test_<uuid>; recibí {name!r}")
    return name


def db_name():
    return check_name(os.environ.get("MONGO_DB") or DEFAULT_DB)


def new_client(uri=None):
    uri = uri or os.environ.get("MONGO_URI")
    if not uri:
        raise DatabaseUnavailable("Falta la variable MONGO_URI")
    return MongoClient(uri, serverSelectionTimeoutMS=3000)


def get_db(name=None):
    """Devuelve la base validada después de comprobar que el servidor responde."""
    name = check_name(name) if name else db_name()
    client = new_client()
    try:
        client.admin.command("ping")
    except PyMongoError as exc:
        raise DatabaseUnavailable(f"No conecta con MongoDB ({type(exc).__name__})") from None
    return client[name]
