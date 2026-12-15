"""Repositorios en memoria con los mismos métodos que los de MongoDB (puertos y adaptadores): los servicios se
prueban sin base de datos. Copian al entrar y al salir, como lo hace Mongo al serializar."""
from copy import deepcopy


def _copy(value):
    return deepcopy(value)


class FakeSourcesRepo:
    def __init__(self):
        self.docs = {}

    def list(self, include_archived=False):
        docs = [d for d in self.docs.values() if include_archived or d["status"] != "archived"]
        return _copy(sorted(docs, key=lambda d: d["name"]))

    def get(self, source_id):
        return _copy(self.docs.get(source_id))

    def find_by_feed_url(self, feed_url):
        return _copy(next((d for d in self.docs.values() if d["feed_url"] == feed_url), None))

    def create(self, doc):
        self.docs[doc["id"]] = _copy(doc)
        return doc

    def update(self, source_id, fields):
        if source_id not in self.docs:
            return None
        self.docs[source_id].update(_copy(fields))
        return _copy(self.docs[source_id])

    def list_active(self, ids=None):
        docs = [d for d in self.docs.values() if d["status"] in ("active", "error") and (not ids or d["id"] in ids)]
        return _copy(sorted(docs, key=lambda d: d["name"]))


class FakeEssaysRepo:
    def __init__(self):
        self.docs = {}

    def insert_new(self, docs):
        created = duplicates = 0
        for doc in docs:
            taken = any(d["canonical_url"] == doc["canonical_url"] or d["fingerprint"] == doc["fingerprint"] for d in self.docs.values())
            if taken:
                duplicates += 1
            else:
                self.docs[doc["id"]] = _copy(doc)
                created += 1
        return created, duplicates

    def get(self, essay_id):
        return _copy(self.docs.get(essay_id))

    def list_by_status(self, statuses):
        docs = [d for d in self.docs.values() if d["status"] in statuses]
        return _copy(sorted(docs, key=lambda d: d.get("published_at") or "", reverse=True))

    def candidates(self, limit=500):
        return self.list_by_status(["candidate", "ranked"])[:limit]

    def set_status(self, essay_id, expected, new):
        doc = self.docs.get(essay_id)
        if doc is None or doc["status"] not in expected:
            return None
        doc["status"] = new
        return _copy(doc)

    def set_many_status(self, ids, new):
        for essay_id in ids:
            self.docs[essay_id]["status"] = new


class FakeRunsRepo:
    def __init__(self):
        self.docs = []

    def create(self, doc):
        self.docs.append(_copy(doc))
        return doc

    def update(self, run_id, fields):
        next(d for d in self.docs if d["id"] == run_id).update(_copy(fields))

    def recent(self, limit=10):
        return _copy(sorted(self.docs, key=lambda d: d["started_at"], reverse=True)[:limit])


class FakeRankingRepo:
    def __init__(self):
        self.runs = []
        self.snapshots = []

    def create_run(self, doc):
        self.runs.append(_copy(doc))
        return doc

    def update_run(self, run_id, fields):
        next(d for d in self.runs if d["id"] == run_id).update(_copy(fields))

    def recent_runs(self, limit=10):
        return _copy(sorted(self.runs, key=lambda d: d["started_at"], reverse=True)[:limit])

    def save_snapshot(self, doc):
        self.snapshots.append(_copy(doc))
        return doc

    def latest_snapshot(self):
        return _copy(max(self.snapshots, key=lambda d: d["created_at"])) if self.snapshots else None

    def replace_snapshot_entries(self, snapshot_id, entries, reserve):
        snapshot = next(d for d in self.snapshots if d["id"] == snapshot_id)
        snapshot["entries"], snapshot["reserve"] = _copy(entries), _copy(reserve)


class FakeDecisionsRepo:
    def __init__(self):
        self.docs = []

    def add(self, doc):
        self.docs.append(_copy(doc))
        return doc

    def last_with_topic(self, essay_id):
        found = [d for d in self.by_essay(essay_id) if d.get("topic")]
        return found[-1] if found else None

    def by_essay(self, essay_id):
        return _copy(sorted((d for d in self.docs if d["essay_id"] == essay_id), key=lambda d: d["decided_at"]))


class FakeInterestsRepo:
    def __init__(self):
        self.docs = {}

    def list(self, active_only=False):
        docs = [d for d in self.docs.values() if not active_only or d["status"] == "active"]
        return _copy(sorted(docs, key=lambda d: d["name"]))

    def get(self, interest_id):
        return _copy(self.docs.get(interest_id))

    def find_by_name(self, name):
        return _copy(next((d for d in self.docs.values() if d["name"] == name), None))

    def upsert(self, doc):
        self.docs[doc["id"]] = _copy(doc)
        return doc

    def update(self, interest_id, fields):
        if interest_id not in self.docs:
            return None
        self.docs[interest_id].update(_copy(fields))
        return _copy(self.docs[interest_id])


class FakeDraftsRepo:
    def __init__(self):
        self.docs = {}

    def get(self, essay_id):
        return _copy(self.docs.get(essay_id))

    def save(self, doc):
        current = self.docs.get(doc["essay_id"])
        if current and current["status"] != "draft":
            raise RuntimeError("Un borrador finalizado no se sobrescribe.")
        self.docs[doc["essay_id"]] = _copy(doc)
        return doc

    def finalize(self, essay_id, fields):
        doc = self.docs.get(essay_id)
        if doc is None or doc["status"] != "draft":
            return None
        doc.update(_copy(fields), status="finalized")
        return _copy(doc)


def make_essay(essay_id="e1", **over):
    """Un ensayo candidato mínimo pero completo; cada prueba cambia solo lo que le importa."""
    essay = {
        "id": essay_id, "title": f"Ensayo {essay_id}", "author": "Ana Pérez", "source_id": "s1", "source_name": "Fuente A",
        "source_topics": ["Conciencia"], "canonical_url": f"https://example.com/{essay_id}", "guid": None,
        "fingerprint": f"fp-{essay_id}", "language": "en", "published_at": "2026-12-10T10:00:00.000Z",
        "summary": "Un resumen suficientemente largo para que la evidencia cuente como suficiente.",
        "discovered_at": "2026-12-11T10:00:00.000Z", "status": "candidate",
    }
    essay.update(over)
    return essay


class FakeUsersRepo:
    """Usuarios en memoria: {email, password_hash, role}."""

    def __init__(self):
        self.docs = {}

    def create(self, email, password_hash, role):
        self.docs[email] = {"email": email, "password_hash": password_hash, "role": role}

    def get_by_email(self, email):
        return _copy(self.docs.get(email))
