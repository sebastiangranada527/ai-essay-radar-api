"""Evaluador simulado y determinista (el `mock-provider.ts`): mismo ensayo y etapa, mismo resultado, siempre.

Es la única estrategia de evaluación del port; DeepSeek/CommandCode y su presupuesto quedan fuera. Los números salen de
un hash, no de un modelo, de modo que el ranking es reproducible y se puede probar sin red."""
import hashlib
import math

RADAR_TOPICS = [
    "Tecnología e IA",
    "Democracia y sociedad",
    "Ciencia y pensamiento crítico",
    "Cultura contemporánea",
    "Pensamiento latinoamericano",
    "Conciencia",
]


def js_round(value: float) -> int:
    """`Math.round` de JavaScript (la mitad sube). `round()` de Python es de banquero y daría otro resultado."""
    return math.floor(value + 0.5)


def _number_from(seed: str, offset: int) -> int:
    digest = hashlib.sha256(f"{seed}:{offset}".encode()).digest()
    return digest[offset % len(digest)]


def _score(seed: str, offset: int, floor: int, span: int) -> int:
    return floor + (_number_from(seed, offset) % span)


def _choose_topic(essay: dict, interests: list[dict], seed: str) -> str:
    names = {interest["name"] for interest in interests}
    known = next((topic for topic in essay.get("source_topics") or [] if topic in names), None)
    if known:
        return known
    pick = _number_from(seed, 7)
    return interests[pick % len(interests)]["name"] if interests else RADAR_TOPICS[pick % len(RADAR_TOPICS)]


class MockEvaluationProvider:
    name = "mock"

    def evaluate(self, stage: str, essay: dict, interests: list[dict]) -> dict:
        """`stage` es «triage» o «deep»; `interests` son los activos con su peso efectivo."""
        seed = f"{essay['id']}:{essay['title']}:{stage}"
        boost = 6 if stage == "deep" else 0
        editorial_merit = min(98, _score(seed, 1, 48 + boost, 47))
        personal_relevance = min(98, _score(seed, 2, 44 + boost, 51))
        editorial_signals = min(98, _score(seed, 3, 46, 50))
        topic = _choose_topic(essay, interests, seed)
        weight = next((i["weight"] for i in interests if i["name"] == topic), 100)
        weighted_relevance = max(0, min(100, personal_relevance + js_round((weight - 100) / 5)))
        sufficient = bool(essay.get("summary") and len(essay["summary"]) >= 40)
        return {
            "editorial_merit": editorial_merit,
            "personal_relevance": weighted_relevance,
            "editorial_signals": editorial_signals,
            "primary_topic": topic,
            "confidence": 0.82 if sufficient else 0.55,
            "rationale": (
                "La publicación combina una tesis reconocible, afinidad temática y señales editoriales suficientes "
                "para priorizar su lectura."
                if sufficient
                else "Los metadatos permiten una aproximación inicial, pero falta evidencia textual suficiente "
                "para una recomendación profunda."
            ),
            "strengths": ["Tema alineado con el radar personal.", "Propuesta editorial distinguible en los metadatos."],
            "concerns": [] if sufficient else ["El resumen disponible es demasiado breve para validar la tesis."],
            "evidence_sufficient": sufficient,
        }
