from pymongo import ASCENDING, DESCENDING

NO_ID = {"_id": 0}


class DecisionsRepo:
    """Colección decisions: bitácora inmutable de lo que se hizo con cada ensayo (transiciones y valoraciones)."""

    def __init__(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("essay_id", ASCENDING), ("decided_at", DESCENDING)], name="essay_decided")

    def add(self, doc):
        self.collection.insert_one(dict(doc))
        return doc

    def last_with_topic(self, essay_id):
        """La decisión más reciente que conserva tema: de ahí se hereda cuando el ensayo ya salió del Top."""
        return self.collection.find_one(
            {"essay_id": essay_id, "topic": {"$ne": None}}, NO_ID, sort=[("decided_at", DESCENDING)]
        )

    def by_essay(self, essay_id):
        return list(self.collection.find({"essay_id": essay_id}, NO_ID).sort("decided_at", ASCENDING))
