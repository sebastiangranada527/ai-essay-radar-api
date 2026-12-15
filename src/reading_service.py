"""Reglas de la lectura: transiciones (Strategy), valoración, reemplazo en el Top y preferencias temáticas aprendidas."""
import uuid
from collections.abc import Callable
from datetime import datetime

from errors import BusinessRuleError, NotFoundError
from evaluation import RADAR_TOPICS
from reading_rules import RATING_DELTAS, action_for, adjust_interest, effective_weight
from text import slugify, to_iso, utc_now

ESSAY_NOT_FOUND = "El ensayo no existe."
INTEREST_NOT_FOUND = "La temática no existe."
MIN_BASE, MAX_BASE = 50, 150


def _renumbered(entries: list[dict]) -> list[dict]:
    return [{**entry, "position": index + 1} for index, entry in enumerate(entries)]


class ReadingService:
    def __init__(self, essays, ranking, decisions, interests, clock: Callable[[], datetime] = utc_now):
        self.essays = essays
        self.ranking = ranking
        self.decisions = decisions
        self.interests = interests
        self.clock = clock

    def _essay(self, essay_id: str) -> dict:
        essay = self.essays.get(essay_id)
        if essay is None:
            raise NotFoundError(ESSAY_NOT_FOUND)
        return essay

    def _decision(self, essay: dict, **fields) -> dict:
        base = {"id": uuid.uuid4().hex, "essay_id": essay["id"], "rating": None, "note": None, "topic": None,
                "ranking_position": None, "ranking_score": None, "decided_at": to_iso(self.clock())}
        return self.decisions.add({**base, **fields})

    def _adjust_preference(self, topic: str | None, delta: int) -> None:
        interest = self.interests.find_by_name(topic) if topic else None
        if interest is None or delta == 0:
            return
        adjusted = adjust_interest(interest, delta)
        self.interests.update(interest["id"], {"learned_adjustment": adjusted["learned_adjustment"],
                                               "effective_weight": adjusted["effective_weight"]})

    def transition(self, essay_id: str, action: str) -> dict:
        essay = self._essay(essay_id)
        strategy = action_for(action)
        strategy.check(essay["status"])
        snapshot = self.ranking.latest_snapshot()
        entry = next((e for e in (snapshot or {}).get("entries", []) if e["essay"]["id"] == essay_id), None)
        inherited = self.decisions.last_with_topic(essay_id)
        # El cambio es atómico y condicionado al estado: si otra petición ganó la carrera, esta ya no es válida.
        if self.essays.set_status(essay_id, list(strategy.allowed_from), strategy.next_status) is None:
            raise BusinessRuleError("La transición de lectura no es válida.")
        entry, inherited = entry or {}, inherited or {}
        topic = entry.get("primary_topic") or inherited.get("topic")
        removed = entry if entry and strategy.removes_from_ranking else None
        self._decision(
            essay, action=strategy.name, previous_status=essay["status"], topic=topic,
            ranking_position=entry.get("position") or inherited.get("ranking_position"),
            ranking_score=entry.get("score") or inherited.get("ranking_score"), removed_entry=removed,
        )
        self._adjust_preference(topic, strategy.preference_delta)
        if strategy.name == "restored":
            self._return_to_reserve(snapshot, essay_id)
            return {"essay_id": essay_id, "status": strategy.next_status, "replacement_title": None}
        title = self._remove_and_replace(snapshot, essay_id) if removed else None
        return {"essay_id": essay_id, "status": strategy.next_status, "replacement_title": title}

    def _remove_and_replace(self, snapshot: dict, essay_id: str) -> str | None:
        """Quita la entrada, renumera y sube la primera de la reserva que siga siendo candidata: el Top no se encoge."""
        entries = _renumbered([e for e in snapshot["entries"] if e["essay"]["id"] != essay_id])
        reserve = list(snapshot.get("reserve", []))
        title = None
        for index, candidate in enumerate(reserve):
            current = self.essays.get(candidate["essay"]["id"])
            if current and current["status"] == "candidate":
                replacement = reserve.pop(index)
                entries.append({**replacement, "position": len(entries) + 1})
                self.essays.set_status(current["id"], ["candidate"], "ranked")
                title = replacement["essay"]["title"]
                break
        self.ranking.replace_snapshot_entries(snapshot["id"], entries, reserve)
        return title

    def _return_to_reserve(self, snapshot: dict | None, essay_id: str) -> None:
        """Restaurar devuelve el ensayo a la reserva (no al Top) con la entrada que tenía al salir."""
        if snapshot is None:
            return
        removed = next((d["removed_entry"] for d in reversed(self.decisions.by_essay(essay_id)) if d.get("removed_entry")), None)
        if removed is None or any(e["essay"]["id"] == essay_id for e in snapshot.get("reserve", [])):
            return
        reserve = sorted([*snapshot.get("reserve", []), {**removed, "position": 0, "previous_position": None, "movement": None}],
                         key=lambda e: -e["score"])
        self.ranking.replace_snapshot_entries(snapshot["id"], snapshot["entries"], reserve)

    def rate(self, essay_id: str, rating: int, note: str | None = None) -> None:
        essay = self._essay(essay_id)
        if essay["status"] != "read":
            raise BusinessRuleError("Solo se puede valorar un ensayo leído.")
        if rating not in RATING_DELTAS:
            raise BusinessRuleError("La valoración debe estar entre 1 y 5.")
        prior = self.decisions.last_with_topic(essay_id) or {}
        self._decision(essay, action="rated", rating=rating, note=note, previous_status="read", topic=prior.get("topic"),
                       ranking_position=prior.get("ranking_position"), ranking_score=prior.get("ranking_score"))
        self._adjust_preference(prior.get("topic"), RATING_DELTAS[rating])

    def _reading_item(self, essay: dict, action: str) -> dict:
        history = self.decisions.by_essay(essay["id"])
        main = next((d for d in reversed(history) if d["action"] == action), None) or {}
        rated = next((d for d in reversed(history) if d["action"] == "rated"), None) or {}
        topic = next((d["topic"] for d in reversed(history) if d.get("topic")), None)
        return {
            "essay_id": essay["id"], "title": essay["title"], "author": essay.get("author"), "source_name": essay["source_name"],
            "canonical_url": essay["canonical_url"], "topic": topic, "ranking_position": main.get("ranking_position"),
            "ranking_score": main.get("ranking_score"), "decided_at": main.get("decided_at"),
            "rating": rated.get("rating"), "note": rated.get("note"),
        }

    def dashboard(self) -> dict:
        reading = [self._reading_item(e, "started_reading") for e in self.essays.list_by_status(["reading"])]
        history = [self._reading_item(e, "marked_read") for e in self.essays.list_by_status(["read"])]
        dismissed = [self._reading_item(e, "dismissed") for e in self.essays.list_by_status(["dismissed"])]
        return {"reading": reading, "history": history, "dismissed": dismissed,
                "totals": {"reading": len(reading), "read": len(history), "dismissed": len(dismissed)}}

    def list_interests(self) -> list[dict]:
        return self.interests.list()

    def _slug_taken(self, slug: str, own_id: str | None) -> bool:
        return any(i["slug"] == slug and i["id"] != own_id for i in self.interests.list())

    def save_interest(self, data: dict) -> dict:
        name = (data.get("name") or "").strip()
        slug = slugify(name, 80)
        if not slug:
            raise BusinessRuleError("El nombre de la temática es obligatorio.")
        base = data.get("base_weight", 100)
        if not MIN_BASE <= base <= MAX_BASE:
            raise BusinessRuleError("El peso base debe estar entre 50 y 150.")
        current = self.interests.get(data["id"]) if data.get("id") else None
        if data.get("id") and current is None:
            raise NotFoundError(INTEREST_NOT_FOUND)
        if self._slug_taken(slug, data.get("id")):
            raise BusinessRuleError("Ya existe una temática con ese nombre.")
        fields = {"name": name, "slug": slug, "description": data.get("description") or "",
                  "search_terms": list(data.get("search_terms") or []), "base_weight": base}
        if current:
            weight = effective_weight(base, current["learned_adjustment"])
            return self.interests.update(current["id"], {**fields, "effective_weight": weight})
        return self.interests.upsert({"id": uuid.uuid4().hex, **fields, "learned_adjustment": 0, "effective_weight": base,
                                      "status": "active", "is_default": False})

    def set_interest_status(self, interest_id: str, status: str) -> dict:
        if status not in ("active", "paused"):
            raise BusinessRuleError("El estado debe ser active o paused.")
        interest = self.interests.get(interest_id)
        if interest is None:
            raise NotFoundError(INTEREST_NOT_FOUND)
        if status == "paused" and interest["status"] == "active" and len(self.interests.list(active_only=True)) == 1:
            raise BusinessRuleError("Debe permanecer al menos una temática activa.")
        return self.interests.update(interest_id, {"status": status})

    def ensure_default_interests(self) -> list[dict]:
        """Las seis temáticas del radar con peso 100; las que ya existen (aunque se hayan editado) no se tocan."""
        for name in RADAR_TOPICS:
            if self.interests.find_by_name(name) is None:
                self.interests.upsert({"id": uuid.uuid4().hex, "slug": slugify(name, 80), "name": name, "description": "",
                                       "search_terms": [], "base_weight": 100, "learned_adjustment": 0, "effective_weight": 100,
                                       "status": "active", "is_default": True})
        return self.interests.list()
