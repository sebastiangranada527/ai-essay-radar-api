"""Las reglas del radar en el servicio, sin HTTP: así se comprueba que no viven en la ruta."""
import pytest

from errors import BusinessRuleError, ForbiddenError, NotFoundError
from schemas import ReadingIn

ANA = {"email": "lectora.ana@radar.example", "role": "reader"}
JUAN = {"email": "lector.juan@radar.example", "role": "reader"}
CURATOR = {"email": "curadora@radar.example", "role": "curator"}


def start(service, slug, user=ANA, kind="deep"):
    return service.start_reading(ReadingIn(slug=slug, kind=kind), user)


def test_radar_only_shows_essays_above_threshold_sorted_by_score(service):
    radar = service.list_radar()
    assert [e["score"] for e in radar] == sorted((e["score"] for e in radar), reverse=True)
    assert all(e["score"] >= 65 for e in radar) and len(radar) == 6


def test_the_service_rejects_a_third_deep_reading_without_http(service):
    start(service, "how-to-do-great-work")
    start(service, "you-and-your-research")
    with pytest.raises(BusinessRuleError, match="Máximo 2"):
        start(service, "politics-and-the-english-language")


def test_the_limit_is_per_person_and_per_day(service, day):
    start(service, "how-to-do-great-work")
    start(service, "you-and-your-research")
    start(service, "politics-and-the-english-language", user=JUAN)  # otra persona: su propio cupo
    day["value"] = "2026-12-17"
    start(service, "politics-and-the-english-language")  # al día siguiente, cupo nuevo


def test_skim_readings_do_not_use_the_deep_quota(service):
    start(service, "how-to-do-great-work")
    start(service, "you-and-your-research")
    start(service, "learnable-programming", kind="skim")


def test_an_essay_outside_the_radar_cannot_be_read(service):
    with pytest.raises(BusinessRuleError, match="no está en el radar"):
        start(service, "boletin-semanal-ejemplo")
    with pytest.raises(NotFoundError):
        start(service, "no-existe")


def test_only_an_essay_actually_read_reaches_the_wiki(service):
    reading = start(service, "how-to-do-great-work")
    with pytest.raises(BusinessRuleError, match="efectivamente leído"):
        service.promote(reading["id"], ANA)
    service.finish(reading["id"], ANA)
    assert service.promote(reading["id"], ANA)["status"] == "promoted"


def test_a_skim_reading_never_reaches_the_wiki(service):
    reading = start(service, "learnable-programming", kind="skim")
    service.finish(reading["id"], ANA)
    with pytest.raises(BusinessRuleError, match="profunda"):
        service.promote(reading["id"], ANA)


def test_readers_only_touch_their_own_readings(service):
    reading = start(service, "how-to-do-great-work")
    with pytest.raises(ForbiddenError):
        service.read_reading(reading["id"], JUAN)
    assert service.read_reading(reading["id"], CURATOR)["id"] == reading["id"]
    assert service.list_readings(JUAN) == [] and len(service.list_readings(CURATOR)) == 1


def test_cancel_frees_the_daily_slot(service):
    first = start(service, "how-to-do-great-work")
    start(service, "you-and-your-research")
    service.cancel(first["id"], ANA)
    start(service, "politics-and-the-english-language")
