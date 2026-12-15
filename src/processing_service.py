"""Del ensayo leído al raw finalizado: borrador simulado → validación → markdown inmutable (processing/*)."""
import uuid
from collections.abc import Callable
from datetime import datetime

from errors import BusinessRuleError, NotFoundError
from processing import build_mock_draft, render_markdown, target_path_for, validate_draft
from text import bogota_day, parse_datetime, to_iso, utc_now

NOT_READ = "Solo un ensayo confirmado como leído puede procesarse."
ALREADY_FINALIZED = "El raw ya fue finalizado y no puede regenerarse."
NO_DRAFT = "Primero genera el borrador."


class ProcessingService:
    def __init__(self, essays, drafts, decisions, clock: Callable[[], datetime] = utc_now):
        self.essays = essays
        self.drafts = drafts
        self.decisions = decisions
        self.clock = clock

    def _essay(self, essay_id: str) -> dict:
        essay = self.essays.get(essay_id)
        if essay is None:
            raise NotFoundError("El ensayo no existe.")
        return essay

    def _read_day(self, essay_id: str) -> str:
        """Día en que se confirmó la lectura; si no hay decisión (datos importados), hoy."""
        marked = [d for d in self.decisions.by_essay(essay_id) if d["action"] == "marked_read"]
        moment = parse_datetime(marked[-1]["decided_at"]) if marked else None
        return bogota_day(moment or self.clock())

    def create_draft(self, essay_id: str) -> dict:
        essay = self._essay(essay_id)
        if essay["status"] != "read":
            raise BusinessRuleError(NOT_READ)
        existing = self.drafts.get(essay_id)
        if existing:
            if existing["status"] == "finalized":
                raise BusinessRuleError(ALREADY_FINALIZED)
            return existing
        now = to_iso(self.clock())
        return self.drafts.save({
            "id": uuid.uuid4().hex, "essay_id": essay_id, "status": "draft",
            "payload": build_mock_draft(essay, self._read_day(essay_id)), "target_path": None,
            "rendered_markdown": None, "sha256": None, "finalized_at": None, "created_at": now, "updated_at": now,
        })

    def get_draft(self, essay_id: str) -> dict:
        self._essay(essay_id)
        draft = self.drafts.get(essay_id)
        if draft is None:
            raise NotFoundError("Todavía no hay un borrador para este ensayo.")
        return draft

    def finalize(self, essay_id: str) -> dict:
        self._essay(essay_id)
        draft = self.drafts.get(essay_id)
        if draft is None:
            raise BusinessRuleError(NO_DRAFT)
        if draft["status"] == "finalized":
            raise BusinessRuleError(ALREADY_FINALIZED)
        errors = validate_draft(draft["payload"])
        if errors:
            raise BusinessRuleError(" ".join(errors))
        now = self.clock()
        markdown = render_markdown(draft["payload"], bogota_day(now))
        fields = {"target_path": target_path_for(draft["payload"]), "rendered_markdown": markdown,
                  "finalized_at": to_iso(now), "updated_at": to_iso(now)}
        # El borrador solo cierra si sigue en `draft`: dos finalizaciones a la vez no producen dos raws.
        done = self.drafts.finalize(essay_id, fields)
        if done is None:
            raise BusinessRuleError(ALREADY_FINALIZED)
        return {"target_path": done["target_path"], "markdown": done["rendered_markdown"], "finalized_at": done["finalized_at"]}
