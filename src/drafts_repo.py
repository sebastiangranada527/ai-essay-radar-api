from pymongo import ASCENDING

NO_ID = {"_id": 0}


class DraftsRepo:
    """Colección drafts: un borrador por ensayo. Finalizar es atómico y de un solo sentido."""

    def __init__(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("essay_id", ASCENDING)], unique=True, name="essay_id_unique")

    def get(self, essay_id):
        return self.collection.find_one({"essay_id": essay_id}, NO_ID)

    def save(self, doc):
        """Crea o reemplaza el borrador, pero solo mientras siga en `draft`: un finalizado nunca se sobrescribe."""
        self.collection.replace_one({"essay_id": doc["essay_id"], "status": "draft"}, dict(doc), upsert=True)
        return doc

    def finalize(self, essay_id, fields):
        # update_one condicionado es atómico; la lectura posterior solo devuelve el resultado
        result = self.collection.update_one({"essay_id": essay_id, "status": "draft"}, {"$set": {**fields, "status": "finalized"}})
        return self.get(essay_id) if result.matched_count else None
