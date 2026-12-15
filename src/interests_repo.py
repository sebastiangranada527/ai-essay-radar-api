from pymongo import ASCENDING

NO_ID = {"_id": 0}


class InterestsRepo:
    """Colección interests: las temáticas del radar con su peso base y el ajuste aprendido."""

    def __init__(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("slug", ASCENDING)], unique=True, name="slug_unique")

    def list(self, active_only=False):
        query = {"status": "active"} if active_only else {}
        return list(self.collection.find(query, NO_ID).sort("name", ASCENDING))

    def get(self, interest_id):
        return self.collection.find_one({"id": interest_id}, NO_ID)

    def find_by_name(self, name):
        return self.collection.find_one({"name": name}, NO_ID)

    def upsert(self, doc):
        self.collection.replace_one({"id": doc["id"]}, dict(doc), upsert=True)
        return doc

    def update(self, interest_id, fields):
        result = self.collection.update_one({"id": interest_id}, {"$set": fields})
        return self.get(interest_id) if result.matched_count else None
