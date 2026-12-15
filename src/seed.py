"""Siembra el radar (ensayos) y los usuarios de práctica en MONGO_DB (por defecto radar_dev).
  SEED_PASSWORD=… python src/seed.py
Los puntajes son de ejemplo, fijos, para que la API se pueda probar sin llamar a la IA.
La clave de los usuarios no está en el repositorio: la define quien siembra (SEED_PASSWORD, en tu .env).
Borra y vuelve a crear essays, readings y users: solo se puede correr en una base _dev."""
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from auth import register_user
from connection import get_db
from essays_repo import EssaysRepo
from readings_repo import ReadingsRepo
from users_repo import UsersRepo

DATA = Path(__file__).parent.parent / "data"
USERS = json.loads((DATA / "seed_users.json").read_text(encoding="utf-8"))
ESSAYS = json.loads((DATA / "seed_essays.json").read_text(encoding="utf-8"))


def seed_essays(db):
    db["essays"].drop()
    EssaysRepo(db["essays"]).ensure_indexes()
    db["essays"].insert_many([dict(item) for item in ESSAYS])


def seed_users(db, password):
    db["users"].drop()
    repo = UsersRepo(db["users"])
    repo.ensure_indexes()
    for user in USERS:
        register_user(repo, user["email"], password, user["role"])


def seed(db, password):
    seed_essays(db)
    seed_users(db, password)
    db["readings"].drop()
    ReadingsRepo(db["readings"]).ensure_indexes()


def main():
    load_dotenv()
    password = os.environ.get("SEED_PASSWORD")
    if not password:
        sys.exit("Define SEED_PASSWORD (en tu .env) con la clave de los usuarios de práctica")
    db = get_db()
    seed(db, password)
    print(f"Base {db.name}: {db['essays'].count_documents({})} ensayos, {db['users'].count_documents({})} usuarios")


if __name__ == "__main__":
    main()
