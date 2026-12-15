"""Los contratos de entrada y salida (la «vista» de la API es este JSON)."""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

ReadingKind = Literal["deep", "skim"]


class EssayOut(BaseModel):
    slug: str
    title: str
    author: Optional[str] = None
    source: str
    url: str
    language: str
    score: int
    summary: str


class ReadingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str = Field(min_length=1, max_length=120)
    kind: ReadingKind = "deep"


class ReadingOut(BaseModel):
    id: str
    slug: str
    title: str
    kind: ReadingKind
    day: str
    status: Literal["reading", "read", "promoted"]
    owner: str


class ErrorOut(BaseModel):
    detail: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
