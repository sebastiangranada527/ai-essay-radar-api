from pymongo import ASCENDING

NO_ID = {"_id": 0}


class SourcesRepo:
    """Colección sources: una fila por feed. Archivar es un estado, no un borrado: el índice único sigue protegiendo la URL."""

    def __init__(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("feed_url", ASCENDING)], unique=True, name="feed_url_unique")
        self.collection.create_index([("id", ASCENDING)], unique=True, name="id_unique")

    def list(self, include_archived=False):
        query = {} if include_archived else {"status": {"$ne": "archived"}}
        return list(self.collection.find(query, NO_ID).sort("name", ASCENDING))

    def get(self, source_id):
        return self.collection.find_one({"id": source_id}, NO_ID)

    def find_by_feed_url(self, feed_url):
        return self.collection.find_one({"feed_url": feed_url}, NO_ID)

    def create(self, doc):
        self.collection.insert_one(dict(doc))
        return doc

    def update(self, source_id, fields):
        result = self.collection.update_one({"id": source_id}, {"$set": fields})
        return self.get(source_id) if result.matched_count else None

    def list_active(self, ids=None):
        query = {"status": {"$in": ["active", "error"]}}  # «error» se reintenta: una caída del feed no apaga la fuente
        if ids:
            query["id"] = {"$in": list(ids)}
        return list(self.collection.find(query, NO_ID).sort("name", ASCENDING))
