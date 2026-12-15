"""Strategy: cada tipo de lectura con su regla, probado sin servicio, sin HTTP y sin base."""
import pytest

from errors import BusinessRuleError
from policies import POLICIES, DeepReading, SkimReading, policy_for


def test_each_kind_has_its_own_strategy():
    assert isinstance(policy_for("deep"), DeepReading)
    assert isinstance(policy_for("skim"), SkimReading)
    assert set(POLICIES) == {"deep", "skim"}


def test_deep_allows_two_per_day():
    DeepReading().check(0)
    DeepReading().check(1)
    with pytest.raises(BusinessRuleError, match="Máximo 2 lecturas profundas por persona al día"):
        DeepReading().check(2)


def test_skim_allows_five_per_day():
    SkimReading().check(4)
    with pytest.raises(BusinessRuleError):
        SkimReading().check(5)


def test_unknown_kind_is_a_rule_error():
    with pytest.raises(BusinessRuleError):
        policy_for("brunch")
