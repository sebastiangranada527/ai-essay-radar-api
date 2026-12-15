"""RadarService: TODAS las reglas del radar. No sabe de HTTP (lanza NotFoundError, BusinessRuleError o ForbiddenError
y main.py decide el código) ni de MongoDB (pasa por los repositorios, que llegan por el constructor)."""
from datetime import datetime, timedelta, timezone

from errors import BusinessRuleError, ForbiddenError, NotFoundError
from policies import policy_for

RANKING_THRESHOLD = 65  # el mismo umbral del radar en Next.js: por debajo, no entra al Top
RANKING_LIMIT = 20
BOGOTA = timezone(timedelta(hours=-5))  # Colombia no tiene horario de verano


def bogota_day(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(BOGOTA).date().isoformat()


def public(doc):
    """El documento de Mongo hacia el contrato: _id (ObjectId) se vuelve id (texto)."""
    return {"id": str(doc["_id"]), "slug": doc["slug"], "title": doc["title"], "kind": doc["kind"],
            "day": doc["day"], "status": doc["status"], "owner": doc["owner"]}


def is_curator(user):
    return user["role"] == "curator"


def authorize(user, reading):
    """La curadora puede con cualquier lectura; una lectora, solo con las suyas."""
    if not (is_curator(user) or reading["owner"] == user["email"]):
        raise ForbiddenError("Esa lectura no es tuya")


class RadarService:
    def __init__(self, essays, readings, today=bogota_day):
        self.essays = essays
        self.readings = readings
        self.today = today  # se inyecta para poder probar el cambio de día sin esperar

    # ---- el radar (público) ----
    def list_radar(self):
        return self.essays.list_radar(RANKING_THRESHOLD, RANKING_LIMIT)

    def get_essay(self, slug):
        essay = self.essays.find_by_slug(slug)
        if essay is None:
            raise NotFoundError(f"No existe el ensayo '{slug}'")
        return essay

    # ---- las lecturas ----
    def start_reading(self, data, user):
        essay = self.get_essay(data.slug)
        if essay["score"] < RANKING_THRESHOLD:
            raise BusinessRuleError(f"'{essay['title']}' no está en el radar (puntaje {essay['score']} < {RANKING_THRESHOLD})")
        if self.readings.has_open(user["email"], data.slug):
            raise BusinessRuleError("Ya tienes una lectura abierta de ese ensayo")
        day = self.today()
        policy_for(data.kind).check(self.readings.count_for(user["email"], data.kind, day))
        created = self.readings.create({"owner": user["email"], "slug": essay["slug"], "title": essay["title"],
                                        "kind": data.kind, "day": day, "status": "reading"})
        return public(created)

    def get_reading(self, reading_id):
        doc = self.readings.get(reading_id)
        if doc is None:
            raise NotFoundError(f"No existe la lectura '{reading_id}'")
        return doc

    def list_readings(self, user):
        docs = self.readings.list_all() if is_curator(user) else self.readings.list_by_owner(user["email"])
        return [public(doc) for doc in docs]

    def read_reading(self, reading_id, user):
        doc = self.get_reading(reading_id)
        authorize(user, doc)
        return public(doc)

    def finish(self, reading_id, user):
        """Marca la lectura como terminada: reading -> read."""
        return self._move(reading_id, user, "reading", "read", "Esa lectura ya no está abierta")

    def promote(self, reading_id, user):
        """La regla editorial del radar: solo un ensayo efectivamente leído (y en lectura profunda) pasa a la wiki."""
        doc = self.get_reading(reading_id)
        authorize(user, doc)
        if doc["kind"] != "deep":
            raise BusinessRuleError("Solo una lectura profunda puede pasar a la wiki")
        return self._move(reading_id, user, "read", "promoted",
                          "Solo un ensayo efectivamente leído puede pasar a la wiki")

    def cancel(self, reading_id, user):
        doc = self.get_reading(reading_id)
        authorize(user, doc)
        if doc["status"] == "promoted":
            raise BusinessRuleError("Una lectura que ya pasó a la wiki no se cancela")
        if self.readings.delete(reading_id) is None:
            raise NotFoundError(f"No existe la lectura '{reading_id}'")

    def _move(self, reading_id, user, expected, new, conflict_message):
        authorize(user, self.get_reading(reading_id))
        updated = self.readings.set_status(reading_id, expected, new)
        if updated is None:
            self.get_reading(reading_id)  # si ya no existe, 404
            raise BusinessRuleError(conflict_message)
        return public(updated)
