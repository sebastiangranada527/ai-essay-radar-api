"""Puntuación y Top del ranking (engine.ts). Funciones puras: reciben ensayos y evaluaciones, devuelven datos.

Las constantes llevan su porqué: cada una salió de medir una corrida real del proyecto original."""
from datetime import datetime

from evaluation import js_round
from text import parse_datetime

RANKING_THRESHOLD = 65
RANKING_LIMIT = 20
# Descuento por evidencia insuficiente. Antes se capaba en 64, lo que confundía «no estoy seguro» con «esto no es
# bueno»: fuentes que solo publican 150 caracteres en el feed quedaban todas en 64 aunque el modelo las juzgara bien.
# Con descuento la incertidumbre pesa sin sentenciar: un ensayo fuerte evaluado a ciegas aún entra.
EVIDENCE_DISCOUNT = 0.85
# Piso y techo temáticos: el piso evita temáticas simbólicas; el techo, que una copie la lista. Con piso 2 y techo 6
# se conservan las seis temáticas en la corrida de referencia.
MIN_TOPIC_ENTRIES = 2
MAX_TOPIC_ENTRIES = 6
# Listón del piso: reserva sitio para una temática, no se lo regala; si no hay nada bueno, la plaza vuelve al mérito.
MIN_TOPIC_SCORE = 80
TRIAGE_DEEP_THRESHOLD = 55  # el triaje barato decide qué merece la evaluación profunda (91 % del costo)
MAX_DEEP_EVALUATIONS = 30
DAY_SECONDS = 86400


def freshness_factor(published_at: str | None, discovered_at: str, now: datetime) -> float:
    """1 hasta 7 días; baja a 0,85 a los 90; a 0,70 a los 180; luego se queda en 0,70."""
    date = parse_datetime(published_at or discovered_at) or now
    age_days = max(0.0, (now - date).total_seconds() / DAY_SECONDS)
    if age_days <= 7:
        return 1.0
    if age_days <= 90:
        return 1 - ((age_days - 7) / 83) * 0.15
    if age_days <= 180:
        return 0.85 - ((age_days - 90) / 90) * 0.15
    return 0.7


def _weighted(payload: dict) -> float:
    return payload["editorial_merit"] * 0.6 + payload["personal_relevance"] * 0.25 + payload["editorial_signals"] * 0.15


def triage_score(payload: dict) -> int:
    return js_round(_weighted(payload))


def score_essay(essay: dict, payload: dict, now: datetime) -> dict:
    factor = freshness_factor(essay.get("published_at"), essay["discovered_at"], now)
    calculated = js_round(_weighted(payload) * factor)
    score = calculated if payload["evidence_sufficient"] else js_round(calculated * EVIDENCE_DISCOUNT)
    return {
        "essay": essay,
        "evaluation": payload,
        "score": score,
        "freshness_factor": factor,
        "primary_topic": payload["primary_topic"],
        "explanation": (
            f"{payload['rationale']} Mérito {payload['editorial_merit']}/100, relevancia {payload['personal_relevance']}/100 "
            f"y señales {payload['editorial_signals']}/100; factor de actualidad {factor:.2f}."
        ),
    }


def _merit_order(item: dict) -> tuple:
    return (-item["score"], -item["evaluation"]["editorial_merit"], item["essay"]["title"])


class _Selection:
    """Los elegidos del Top y cuántos lleva cada temática."""

    def __init__(self, limit: int):
        self.limit = limit
        self.items: list[dict] = []
        self.taken: set[int] = set()
        self.counts: dict[str, int] = {}

    @property
    def full(self) -> bool:
        return len(self.items) >= self.limit

    def take(self, candidate: dict) -> None:
        self.items.append(candidate)
        self.taken.add(id(candidate))
        self.counts[candidate["primary_topic"]] = self.counts.get(candidate["primary_topic"], 0) + 1

    def free(self, candidate: dict) -> bool:
        return id(candidate) not in self.taken


def _topic_floor(eligible: list[dict], picked: _Selection) -> None:
    """Piso por temática, por rondas: si el cupo se agota, la temática más débil queda con una entrada, no el azar."""
    topics = list(dict.fromkeys(c["primary_topic"] for c in eligible))
    for _ in range(MIN_TOPIC_ENTRIES):
        for topic in topics:
            if picked.full:
                break
            nxt = next((c for c in eligible if c["primary_topic"] == topic and picked.free(c) and c["score"] >= MIN_TOPIC_SCORE), None)
            if nxt:
                picked.take(nxt)


def _select_for_top(eligible: list[dict], limit: int) -> list[dict]:
    picked = _Selection(limit)
    _topic_floor(eligible, picked)
    # El resto por mérito puro, respetando el techo.
    for candidate in eligible:
        if not picked.full and picked.free(candidate) and picked.counts.get(candidate["primary_topic"], 0) < MAX_TOPIC_ENTRIES:
            picked.take(candidate)
    # Si el techo dejó plazas vacías se llenan por mérito: un Top corto es peor que una temática algo sobrerrepresentada.
    for candidate in eligible:
        if not picked.full and picked.free(candidate):
            picked.take(candidate)
    return picked.items


def build_top_ranking(scored: list[dict], previous_positions: dict[str, int] | None = None) -> list[dict]:
    """Top de hasta 20 puntuados ≥ umbral, con posición, posición previa y movimiento (previa − actual)."""
    eligible = sorted((s for s in scored if s["score"] >= RANKING_THRESHOLD), key=_merit_order)
    selected = sorted(_select_for_top(eligible, RANKING_LIMIT), key=lambda s: -s["score"])  # estable: conserva el mérito
    entries = []
    for index, candidate in enumerate(selected):
        position = index + 1
        previous = (previous_positions or {}).get(candidate["essay"]["id"])
        entries.append({**candidate, "position": position, "previous_position": previous,
                        "movement": None if previous is None else previous - position})
    return entries
