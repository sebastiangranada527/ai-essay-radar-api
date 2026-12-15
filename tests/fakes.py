"""Dobles en memoria con los mismos métodos que los repositorios de MongoDB (el «puerto» que espera el servicio).
Así se prueban las reglas sin servidor y sin base."""
import json
from pathlib import Path

from bson import ObjectId

from readings_repo import to_object_id

DATA = Path(__file__).parent.parent / "data"


class FakeEssays:
    def __init__(self, essays=None):
        self.essays = essays if essays is not None else json.loads((DATA / "seed_essays.json").read_text(encoding="utf-8"))

    def list_radar(self, threshold, limit):
        ranked = [e for e in self.essays if e["score"] >= threshold]
        return sorted(ranked, key=lambda e: (-e["score"], e["slug"]))[:limit]

    def find_by_slug(self, slug):
        return next((dict(e) for e in self.essays if e["slug"] == slug), None)


class FakeReadings:
    def __init__(self):
        self.docs = {}

    def create(self, data):
        doc = {**data, "_id": ObjectId()}
        self.docs[doc["_id"]] = doc
        return dict(doc)

    def get(self, reading_id):
        doc = self.docs.get(to_object_id(reading_id))
        return dict(doc) if doc else None

    def list_all(self):
        return [dict(d) for d in self.docs.values()]

    def list_by_owner(self, owner):
        return [dict(d) for d in self.docs.values() if d["owner"] == owner]

    def count_for(self, owner, kind, day):
        return sum(1 for d in self.docs.values() if (d["owner"], d["kind"], d["day"]) == (owner, kind, day))

    def has_open(self, owner, slug):
        return any(d["owner"] == owner and d["slug"] == slug and d["status"] == "reading" for d in self.docs.values())

    def set_status(self, reading_id, expected, new):
        doc = self.docs.get(to_object_id(reading_id))
        if doc is None or doc["status"] != expected:
            return None
        doc["status"] = new
        return dict(doc)

    def delete(self, reading_id):
        return self.docs.pop(to_object_id(reading_id), None)


class FakeUsers:
    def __init__(self):
        self.users = {}

    def create(self, email, password_hash, role):
        self.users[email] = {"email": email, "password_hash": password_hash, "role": role}

    def get_by_email(self, email):
        return self.users.get(email)
