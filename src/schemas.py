"""Los contratos de entrada y salida (la «vista» de la API es este JSON). Las entradas rechazan campos desconocidos
(`extra="forbid"`); las salidas coinciden con los diccionarios que devuelven los servicios (snake_case)."""
from typing import Any, Literal, Optional

from pydantic import field_validator, BaseModel, ConfigDict, Field, StrictInt

Language = Literal["es", "en"]
Action = Literal["started_reading", "marked_read", "dismissed", "restored"]
SourceStatus = Literal["active", "paused", "error", "archived"]


class StrictIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- entradas -------------------------------------------------------------------------------------------------------
class SourceIn(StrictIn):
    name: str = Field(min_length=1, max_length=120)
    feed_url: str = Field(pattern=r"^https?://\S+$", max_length=2000)
    language: Language = "en"
    topics: list[str] = Field(default_factory=list, max_length=6)


class SourcePatch(StrictIn):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    feed_url: Optional[str] = Field(default=None, pattern=r"^https?://\S+$", max_length=2000)
    language: Optional[Language] = None
    topics: Optional[list[str]] = Field(default=None, max_length=6)


class IngestionIn(StrictIn):
    source_ids: Optional[list[str]] = Field(default=None, max_length=50)


class TransitionIn(StrictIn):
    action: Action


class RatingIn(StrictIn):
    rating: StrictInt = Field(ge=1, le=5)
    note: Optional[str] = Field(default=None, max_length=1500)


class InterestIn(StrictIn):
    id: Optional[str] = None
    name: str = Field(min_length=2, max_length=100)
    description: str = Field(default="", max_length=500)
    search_terms: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("search_terms")
    @classmethod
    def _dedupe_terms(cls, terms: list[str]) -> list[str]:
        """Igual que validation.ts: sin vacíos ni repetidos, como máximo 12."""
        return list(dict.fromkeys(t.strip() for t in terms if t.strip()))[:12]
    base_weight: StrictInt = Field(default=100, ge=50, le=150)


# --- salidas --------------------------------------------------------------------------------------------------------
class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ErrorOut(BaseModel):
    detail: str


class SourceOut(BaseModel):
    id: str
    name: str
    feed_url: str
    language: str
    topics: list[str]
    status: SourceStatus
    last_fetched_at: Optional[str] = None
    last_successful_at: Optional[str] = None
    last_error: Optional[str] = None
    created_at: str
    updated_at: str


class RunOut(BaseModel):
    """Corrida de ingesta o de ranking: los contadores varían, así que se aceptan campos extra."""
    model_config = ConfigDict(extra="allow")
    id: str
    status: str
    started_at: str
    completed_at: Optional[str] = None


class RankingOut(BaseModel):
    id: str
    run_id: str
    day_key: str
    threshold: int
    entries: list[dict[str, Any]]
    reserve: list[dict[str, Any]]
    created_at: str


class TransitionOut(BaseModel):
    essay_id: str
    status: str
    replacement_title: Optional[str] = None


class ReadingOut(BaseModel):
    reading: list[dict[str, Any]]
    history: list[dict[str, Any]]
    dismissed: list[dict[str, Any]]
    totals: dict[str, int]


class InterestOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    slug: str
    name: str
    base_weight: int
    learned_adjustment: int
    effective_weight: int
    status: str


class DraftOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    essay_id: str
    status: str
    payload: dict[str, Any]
    target_path: Optional[str] = None
    rendered_markdown: Optional[str] = None
    finalized_at: Optional[str] = None


class FinalizedOut(BaseModel):
    target_path: str
    markdown: str
    finalized_at: str
