"""Máquina de estados de la lectura como Strategy: cada acción es una clase que sabe de dónde parte, a dónde llega
y cuánto mueve la preferencia temática. El servicio no tiene un `if` por acción: busca la estrategia y la aplica."""
from errors import BusinessRuleError

INVALID_TRANSITION = "La transición de lectura no es válida."
MAX_LEARNED = 20  # el ajuste aprendido nunca pasa de ±20: el gusto matiza el peso base, no lo reemplaza
MIN_WEIGHT, MAX_WEIGHT = 50, 150
RATING_DELTAS = {1: -4, 2: -2, 3: 0, 4: 2, 5: 4}


class ReadingAction:
    name: str
    allowed_from: frozenset
    next_status: str
    preference_delta: int = 0
    removes_from_ranking: bool = False

    def check(self, current_status: str) -> None:
        if current_status not in self.allowed_from:
            raise BusinessRuleError(INVALID_TRANSITION)


class StartedReading(ReadingAction):
    name = "started_reading"
    allowed_from = frozenset({"ranked"})
    next_status = "reading"


class MarkedRead(ReadingAction):
    name = "marked_read"
    allowed_from = frozenset({"ranked", "reading"})
    next_status = "read"
    preference_delta = 3
    removes_from_ranking = True


class Dismissed(ReadingAction):
    name = "dismissed"
    allowed_from = frozenset({"candidate", "ranked", "reading"})
    next_status = "dismissed"
    preference_delta = -2
    removes_from_ranking = True


class Restored(ReadingAction):
    name = "restored"
    allowed_from = frozenset({"dismissed"})
    next_status = "candidate"  # vuelve a la reserva, no al Top


ACTIONS = {action.name: action for action in (StartedReading(), MarkedRead(), Dismissed(), Restored())}


def action_for(name: str) -> ReadingAction:
    action = ACTIONS.get(name)
    if action is None:
        raise BusinessRuleError(INVALID_TRANSITION)
    return action


def effective_weight(base_weight: int, learned_adjustment: int) -> int:
    return max(MIN_WEIGHT, min(MAX_WEIGHT, base_weight + learned_adjustment))


def adjust_interest(interest: dict, delta: int) -> dict:
    """Copia del interés con el ajuste aprendido en [−20, 20] y el peso efectivo (base + ajuste) en [50, 150]."""
    learned = max(-MAX_LEARNED, min(MAX_LEARNED, interest["learned_adjustment"] + delta))
    return {**interest, "learned_adjustment": learned, "effective_weight": effective_weight(interest["base_weight"], learned)}
