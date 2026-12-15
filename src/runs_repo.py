from pymongo import DESCENDING

NO_ID = {"_id": 0}


class RunsRepo:
    """Colección ingestion_runs: una fila por sincronización, con contadores y el detalle por fuente."""

    def __init__(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("started_at", DESCENDING)], name="started_at")

    def create(self, doc):
        self.collection.insert_one(dict(doc))
        return doc

    def update(self, run_id, fields):
        self.collection.update_one({"id": run_id}, {"$set": fields})

    def recent(self, limit=10):
        return list(self.collection.find({}, NO_ID).sort("started_at", DESCENDING).limit(limit))
