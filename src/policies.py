"""Strategy: cada tipo de lectura es una clase con su regla. El servicio pide policy_for(kind) y le dice «valida»,
sin saber cuál es. Tipo nuevo = clase nueva + una línea en POLICIES + ampliar `kind` en schemas.py."""
from errors import BusinessRuleError


class ReadingPolicy:
    kind = ""
    label = ""
    max_per_day = 0

    def check(self, already_today):
        """Lanza BusinessRuleError si abrir una lectura más supera el tope diario de este tipo."""
        if already_today + 1 > self.max_per_day:
            raise BusinessRuleError(f"Máximo {self.max_per_day} {self.label} por persona al día")


class DeepReading(ReadingPolicy):
    """Lectura profunda: la que puede terminar en la wiki. Es cara en atención, por eso son pocas."""
    kind = "deep"
    label = "lecturas profundas"
    max_per_day = 2


class SkimReading(ReadingPolicy):
    """Lectura rápida: para decidir si un ensayo merece una lectura profunda."""
    kind = "skim"
    label = "lecturas rápidas"
    max_per_day = 5


POLICIES = {policy.kind: policy for policy in (DeepReading(), SkimReading())}


def policy_for(kind):
    try:
        return POLICIES[kind]
    except KeyError:
        raise BusinessRuleError(f"Tipo de lectura desconocido: {kind}") from None
