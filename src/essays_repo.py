from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

NO_ID = {"_id": 0}


class EssaysRepo:
    """Colección essays: candidatos que salen de los feeds. Solo guarda y lee; el estado lo decide el servicio."""

    def __init__(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("canonical_url", ASCENDING)], unique=True, name="canonical_url_unique")
        self.collection.create_index([("id", ASCENDING)], unique=True, name="id_unique")
        self.collection.create_index([("fingerprint", ASCENDING)], name="fingerprint")
        self.collection.create_index([("status", ASCENDING), ("published_at", DESCENDING)], name="status_published")

    def insert_new(self, docs):
        """Inserta los que no existen y devuelve (creados, duplicados). Duplicado = misma URL canónica o misma huella."""
        created = duplicates = 0
        for doc in docs:
            if self.collection.find_one({"$or": [{"canonical_url": doc["canonical_url"]}, {"fingerprint": doc["fingerprint"]}]}, {"id": 1}):
                duplicates += 1
                continue
            try:
                self.collection.insert_one(dict(doc))
                created += 1
            except DuplicateKeyError:  # otra ingesta ganó la carrera entre la consulta y la inserción
                duplicates += 1
        return created, duplicates

    def get(self, essay_id):
        return self.collection.find_one({"id": essay_id}, NO_ID)

    def list_by_status(self, statuses):
        return list(self.collection.find({"status": {"$in": list(statuses)}}, NO_ID).sort("published_at", DESCENDING))

    def candidates(self, limit=500):
        cursor = self.collection.find({"status": {"$in": ["candidate", "ranked"]}}, NO_ID)
        return list(cursor.sort("published_at", DESCENDING).limit(limit))

    def set_status(self, essay_id, expected, new):
        """Cambio atómico: solo si el estado actual es uno de `expected`; así dos clics a la vez no se pisan."""
        result = self.collection.update_one({"id": essay_id, "status": {"$in": list(expected)}}, {"$set": {"status": new}})
        return self.get(essay_id) if result.matched_count else None

    def set_many_status(self, ids, new):
        if ids:
            self.collection.update_many({"id": {"$in": list(ids)}}, {"$set": {"status": new}})
