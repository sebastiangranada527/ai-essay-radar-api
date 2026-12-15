from pymongo import ASCENDING


class UsersRepo:
    """Colección users: {email, password_hash, role}. Nunca guarda la clave, solo su hash."""

    def __init__(self, collection):
        self.collection = collection

    def ensure_indexes(self):
        self.collection.create_index([("email", ASCENDING)], unique=True, name="email_unique")

    def create(self, email, password_hash, role):
        self.collection.insert_one({"email": email, "password_hash": password_hash, "role": role})

    def get_by_email(self, email):
        return self.collection.find_one({"email": email}, {"_id": 0})
