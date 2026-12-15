"""Colección readings: {_id, owner, slug, title, kind, day, status}. Solo guarda y lee; las reglas viven en el servicio."""
from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, ReturnDocument


def to_object_id(reading_id):
    """Un id mal formado no es un error del servidor: es una lectura que no existe (None)."""
    try:
        return ObjectId(reading_id)
    except (InvalidId, TypeError):
        return None


class ReadingsRepo:
    def __init__(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("owner", ASCENDING), ("day", ASCENDING), ("kind", ASCENDING)], name="owner_day_kind")

    def create(self, data):
        doc = dict(data)
        doc["_id"] = self.collection.insert_one(doc).inserted_id
        return doc

    def get(self, reading_id):
        oid = to_object_id(reading_id)
        return None if oid is None else self.collection.find_one({"_id": oid})

    def list_all(self):
        return list(self.collection.find({}).sort("_id", ASCENDING))

    def list_by_owner(self, owner):
        return list(self.collection.find({"owner": owner}).sort("_id", ASCENDING))

    def count_for(self, owner, kind, day):
        """Cuántas lecturas de ese tipo abrió esa persona ese día."""
        return self.collection.count_documents({"owner": owner, "kind": kind, "day": day})

    def has_open(self, owner, slug):
        return self.collection.count_documents({"owner": owner, "slug": slug, "status": "reading"}, limit=1) > 0

    def set_status(self, reading_id, expected, new):
        """Cambia el estado solo si sigue siendo `expected`, en una sola operación. Devuelve la lectura o None."""
        return self.collection.find_one_and_update(
            {"_id": to_object_id(reading_id), "status": expected},
            {"$set": {"status": new}},
            return_document=ReturnDocument.AFTER,
        )

    def delete(self, reading_id):
        return self.collection.find_one_and_delete({"_id": to_object_id(reading_id)})
