"""Prefiltro determinista: decide qué candidatos merecen gastar una evaluación.

Port de ranking/prefilter.ts sin Jev (TypeSafe): solo reglas verificables, cupos por fuente y repesca.
Los ensayos son dicts con `id, title, author, source_name, canonical_url, summary, published_at, discovered_at`."""
import re
import unicodedata
from datetime import datetime, timedelta

from text import parse_datetime

MAX_AGE_DAYS = 90
MAX_PER_SOURCE = 5
MAX_CANDIDATES = 55
MIN_CANDIDATES = 20  # = RANKING_LIMIT: sin material para un Top 20 completo, se completa con los dudosos

REASON_LABELS = {
    "older_than_90_days": "Tiene más de 90 días.",
    "video": "Es un video, no un ensayo.",
    "podcast_or_promotion": "Es un podcast o una publicación promocional.",
    "news_digest": "Es un boletín de noticias.",
    "legal_notice": "Es un aviso legal o institucional.",
    "news_roundup": "Agrupa varias noticias breves.",
    "non_essay_format": "Es una guía práctica, no un ensayo.",
    "promotion_or_event": "Es una lista, convocatoria o evento editorial.",
    "source_limit": "Quedó fuera del cupo de cinco entradas por fuente.",
    "pool_limit": "Quedó fuera del cupo diario de candidatos.",
}

# `hard` describe el formato: un video o un podcast nunca vuelve al pool, gastar IA en ellos no da buen resultado.
# `soft` describe oportunidad o duda: sirve de relleno cuando no alcanza para un Top 20.
REASON_TIERS = {
    "older_than_90_days": "soft",
    "video": "hard",
    "podcast_or_promotion": "hard",
    "news_digest": "hard",
    "legal_notice": "hard",
    "news_roundup": "soft",
    "non_essay_format": "soft",
    "promotion_or_event": "soft",
    "source_limit": "soft",
    "pool_limit": "soft",
}

# Un reproductor incrustado en el resumen delata un episodio aunque ni título ni URL digan «podcast».
_PODCAST_EMBED = re.compile(
    r"\[(buzzsprout|libsyn|megaphone|simplecast|podbean|spotify|soundcloud)\b|\b(buzzsprout|libsyn|megaphone|simplecast|podbean)\.(com|fm)\b",
    re.I,
)
_VIDEO_URL = re.compile(r"/videos?(?:/|$)")
_VIDEO_AUTHOR = re.compile(r"\b(v[ií]deo|video)$")
_LEGAL_URL = re.compile(r"(cumplimiento-de-sentencia|reiteracion-de-cumplimiento|cerosetenta-acudira-a-la-corte)")
_PSYCHE_GUIDE = re.compile(r"/guides(?:/|$)")
_PROMOTION_TITLE = re.compile(r"(book list|essay competition|roundtables:)")


def _normalized(value: str | None) -> str:
    return unicodedata.normalize("NFKC", value or "").lower()


def _candidate_time(essay: dict) -> float:
    parsed = parse_datetime(essay.get("published_at") or essay.get("discovered_at"))
    return parsed.timestamp() if parsed else 0.0


def _recency_key(item: dict) -> tuple[float, str]:
    """Más reciente primero; el empate cae en el id para que el orden sea siempre el mismo."""
    return (-_candidate_time(item["essay"]), item["essay"]["id"])


def _is_older_than(essay: dict, now: datetime) -> bool:
    published = parse_datetime(essay.get("published_at"))
    return published is not None and now - published > timedelta(days=MAX_AGE_DAYS)


def _reasons_for(essay: dict, now: datetime) -> list[str]:
    title, author = _normalized(essay.get("title")), _normalized(essay.get("author"))
    url, source = _normalized(essay.get("canonical_url")), _normalized(essay.get("source_name"))
    summary = _normalized(essay.get("summary"))
    checks = [
        ("older_than_90_days", _is_older_than(essay, now)),
        ("video", bool(_VIDEO_URL.search(url) or _VIDEO_AUTHOR.search(author))),
        ("podcast_or_promotion", "podcast" in title or "podcast" in url or bool(_PODCAST_EMBED.search(summary))),
        ("news_digest", title.startswith("the download:")),
        ("legal_notice", source == "cerosetenta" and bool(_LEGAL_URL.search(url))),
        ("news_roundup", source == "ciper chile" and ";" in title),
        # `/notes-to-self/` es la columna de ensayo personal de Psyche; solo `/guides/` publica instructivos.
        ("non_essay_format", source == "psyche" and bool(_PSYCHE_GUIDE.search(url))),
        ("promotion_or_event", bool(_PROMOTION_TITLE.search(title))),
    ]
    return [reason for reason, hit in checks if hit]


def classify_candidate(essay: dict, now: datetime) -> dict:
    """No hay regla por resumen ausente a propósito: la evaluación marca `evidence_sufficient=False` y el puntaje se
    descuenta; descartar aquí duplicaría esa decisión y perdería ensayos cuyo título y temáticas sí informan."""
    reasons = _reasons_for(essay, now)
    if any(REASON_TIERS[r] == "hard" for r in reasons):
        disposition = "excluded"
    else:
        disposition = "review" if reasons else "eligible"
    return {"essay": essay, "disposition": disposition, "reasons": reasons}


def _take_by_rounds(eligible: list[dict], max_per_source: int, limit: int) -> tuple[list[dict], list[dict]]:
    """Paso 1: devuelve (seleccionados, sobrantes) repartiendo por rondas entre fuentes."""
    by_source: dict[str, list[dict]] = {}
    for candidate in eligible:  # ya ordenados: cada cubeta conserva el orden de recencia
        by_source.setdefault(_normalized(candidate["essay"].get("source_name")), []).append(candidate)
    source_order = sorted(by_source, key=lambda s: _recency_key(by_source[s][0]))
    selected: list[dict] = []
    overflow: list[dict] = []
    for round_index in range(max_per_source):
        for source in source_order:
            bucket = by_source[source]
            if round_index >= len(bucket):
                continue
            if len(selected) >= limit:
                overflow.append(bucket[round_index])
            else:
                selected.append(bucket[round_index]["essay"])
    for bucket in by_source.values():  # lo que cada fuente tenía más allá de su cupo nunca entró en una ronda
        overflow.extend(bucket[max_per_source:])
    return selected, overflow


def build_candidate_pool(
    candidates: list[dict], now: datetime, max_per_source: int = MAX_PER_SOURCE, limit: int = MAX_CANDIDATES,
    minimum: int = MIN_CANDIDATES,
) -> dict:
    """Arma el pool del triaje en tres pasos.

    1. Elegibles por rondas: en la ronda N entra el N-ésimo más reciente de cada fuente (la fuente con el ensayo más
       reciente primero), hasta `max_per_source`. Un listado global con tope por fuente premiaba a las fuentes
       rápidas y dejaba en cero a las lentas; por rondas, cada fuente compite en su propio orden de recencia.
    2. Repesca de lo que dejó fuera el cupo por fuente o el diario, por recencia global, hasta llenar el cupo diario.
       Ambos cupos son blandos: prefieren diversidad, pero no a cambio de un Top 20 incompleto.
    3. Si aún no hay para veinte, completa con los apartados por duda. Los descartados por formato nunca vuelven."""
    minimum = min(minimum, limit)
    classified = [classify_candidate(c, now) for c in candidates]
    excluded = [c for c in classified if c["disposition"] == "excluded"]
    review = sorted((c for c in classified if c["disposition"] == "review"), key=_recency_key)
    eligible = sorted((c for c in classified if c["disposition"] == "eligible"), key=_recency_key)

    selected, overflow = _take_by_rounds(eligible, max_per_source, limit)
    overflow.sort(key=_recency_key)

    deferred: list[dict] = []
    for candidate in overflow:
        if len(selected) >= limit:
            deferred.append({**candidate, "disposition": "review", "reasons": ["pool_limit"]})
        else:
            selected.append(candidate["essay"])

    recovered: list[dict] = []
    for candidate in review:
        if len(selected) >= minimum:
            break
        selected.append(candidate["essay"])
        recovered.append(candidate)
    return {"selected": selected, "excluded": excluded, "review": review, "deferred": deferred, "recovered": recovered}
