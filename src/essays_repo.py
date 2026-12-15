"""Colección essays = el radar. Adapter: traduce las preguntas del servicio («¿qué ensayos están en el radar?»)
a consultas de MongoDB. Si cambia la base, cambia este archivo y no el servicio."""
from pymongo import ASCENDING, DESCENDING

FIELDS = {"_id": 0}


class EssaysRepo:
    def __init__(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("slug", ASCENDING)], unique=True, name="slug_unique")

    def list_radar(self, threshold, limit):
        """Los ensayos con puntaje >= threshold, del más alto al más bajo, como máximo `limit`."""
        query = {"score": {"$gte": threshold}}
        return list(self.collection.find(query, FIELDS).sort([("score", DESCENDING), ("slug", ASCENDING)]).limit(limit))

    def find_by_slug(self, slug):
        return self.collection.find_one({"slug": slug}, FIELDS)
