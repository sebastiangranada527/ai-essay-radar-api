import pytest
from errors import BusinessRuleError, NotFoundError
from fakes import make_essay
from reading_rules import ACTIONS, RATING_DELTAS, action_for, adjust_interest

TOPIC = "Conciencia"


def entry_for(essay, position, score):
    return {"essay": {k: v for k, v in essay.items() if k != "status"}, "evaluation": {}, "score": score, "freshness_factor": 1.0,
            "primary_topic": TOPIC, "explanation": "", "position": position, "previous_position": None, "movement": None}


@pytest.fixture
def ranked(repos):
    """Top de 3 (ranked) y reserva de 2 (candidate) con un snapshot ya guardado."""
    essays = {f"t{i}": make_essay(f"t{i}", status="ranked") for i in (1, 2, 3)}
    essays.update({f"r{i}": make_essay(f"r{i}", status="candidate") for i in (1, 2)})
    repos.essays.docs.update(essays)
    repos.ranking.save_snapshot({
        "id": "snap", "run_id": "run", "day_key": "2026-12-14", "threshold": 65, "created_at": "2026-12-14T12:00:00.000Z",
        "entries": [entry_for(essays[f"t{i}"], i, 100 - i) for i in (1, 2, 3)],
        "reserve": [entry_for(essays[f"r{i}"], 0, 70 - i) for i in (1, 2)],
    })
    return repos


def statuses(repos):
    return {k: v["status"] for k, v in repos.essays.docs.items()}


def top_ids(repos):
    return [e["essay"]["id"] for e in repos.ranking.latest_snapshot()["entries"]]


def weight(repos, name=TOPIC):
    return repos.interests.find_by_name(name)


# --- tabla de la máquina de estados -----------------------------------------------------------------------------------
TABLE = [
    ("started_reading", "ranked", "reading"), ("marked_read", "ranked", "read"), ("marked_read", "reading", "read"),
    ("dismissed", "candidate", "dismissed"), ("dismissed", "ranked", "dismissed"), ("dismissed", "reading", "dismissed"),
    ("restored", "dismissed", "candidate"),
]


@pytest.mark.parametrize("action,start,end", TABLE)
def test_every_allowed_transition(repos, reading_service, action, start, end):
    repos.essays.docs["x"] = make_essay("x", status=start)
    assert reading_service.transition("x", action) == {"essay_id": "x", "status": end, "replacement_title": None}
    assert repos.essays.docs["x"]["status"] == end


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_every_other_status_is_a_409(repos, reading_service, action):
    allowed = ACTIONS[action].allowed_from
    for status in {"candidate", "ranked", "reading", "read", "dismissed"} - allowed:
        repos.essays.docs["x"] = make_essay("x", status=status)
        with pytest.raises(BusinessRuleError, match="La transición de lectura no es válida."):
            reading_service.transition("x", action)
        assert repos.essays.docs["x"]["status"] == status
        assert repos.decisions.docs == []


def test_unknown_action_and_missing_essay(repos, reading_service):
    repos.essays.docs["x"] = make_essay("x", status="ranked")
    with pytest.raises(BusinessRuleError):
        reading_service.transition("x", "teleport")
    with pytest.raises(NotFoundError):
        reading_service.transition("nope", "dismissed")
    assert action_for("restored").next_status == "candidate"


# --- reemplazo en el Top ------------------------------------------------------------------------------------------------
def test_marking_read_removes_from_top_renumbers_and_promotes_first_reserve(ranked, reading_service):
    result = reading_service.transition("t1", "marked_read")
    assert result == {"essay_id": "t1", "status": "read", "replacement_title": "Ensayo r1"}
    snapshot = ranked.ranking.latest_snapshot()
    assert [(e["essay"]["id"], e["position"]) for e in snapshot["entries"]] == [("t2", 1), ("t3", 2), ("r1", 3)]
    assert [e["essay"]["id"] for e in snapshot["reserve"]] == ["r2"]
    assert statuses(ranked) == {"t1": "read", "t2": "ranked", "t3": "ranked", "r1": "ranked", "r2": "candidate"}


def test_replacement_skips_reserve_entries_that_are_no_longer_candidates(ranked, reading_service):
    reading_service.transition("r1", "dismissed")  # estaba en la reserva: no toca el Top
    assert top_ids(ranked) == ["t1", "t2", "t3"]
    assert reading_service.transition("t2", "dismissed")["replacement_title"] == "Ensayo r2"
    assert top_ids(ranked) == ["t1", "t3", "r2"]


def test_no_replacement_when_reserve_is_empty_but_top_is_renumbered(ranked, reading_service):
    reading_service.transition("t1", "marked_read")
    reading_service.transition("t2", "marked_read")
    assert reading_service.transition("t3", "dismissed")["replacement_title"] is None
    assert [(e["essay"]["id"], e["position"]) for e in ranked.ranking.latest_snapshot()["entries"]] == [("r1", 1), ("r2", 2)]


def test_started_reading_keeps_the_entry_and_a_read_one_can_be_marked_from_reading(ranked, reading_service):
    assert reading_service.transition("t1", "started_reading")["replacement_title"] is None
    assert top_ids(ranked) == ["t1", "t2", "t3"] and statuses(ranked)["t1"] == "reading"
    assert reading_service.transition("t1", "marked_read")["replacement_title"] == "Ensayo r1"


def test_restoring_returns_the_entry_to_the_reserve_not_to_the_top(ranked, reading_service):
    reading_service.transition("t1", "dismissed")
    assert top_ids(ranked) == ["t2", "t3", "r1"]
    result = reading_service.transition("t1", "restored")
    assert result == {"essay_id": "t1", "status": "candidate", "replacement_title": None}
    snapshot = ranked.ranking.latest_snapshot()
    assert "t1" not in top_ids(ranked)
    assert [e["essay"]["id"] for e in snapshot["reserve"]] == ["t1", "r2"]  # el reserva se mantiene ordenado por puntaje
    assert statuses(ranked)["t1"] == "candidate"


# --- decisiones y preferencias ---------------------------------------------------------------------------------------
def test_decision_records_topic_position_and_score_and_inherits_them_afterwards(ranked, reading_service, clock):
    reading_service.transition("t2", "started_reading")
    clock.advance(minutes=1)
    reading_service.transition("t2", "marked_read")  # ya no está en el Top en la siguiente: hereda de la decisión previa
    clock.advance(minutes=1)
    reading_service.rate("t2", 5, "Muy bueno")
    first, second, third = ranked.decisions.by_essay("t2")
    assert (first["action"], first["topic"], first["ranking_position"], first["ranking_score"]) == ("started_reading", TOPIC, 2, 98)
    assert (second["action"], second["previous_status"], second["topic"]) == ("marked_read", "reading", TOPIC)
    assert (third["action"], third["rating"], third["note"], third["topic"], third["ranking_score"]) == ("rated", 5, "Muy bueno", TOPIC, 98)


def test_preference_deltas_follow_the_table_and_clamp_at_twenty(ranked, reading_service):
    reading_service.transition("t1", "marked_read")
    assert weight(ranked)["learned_adjustment"] == 3 and weight(ranked)["effective_weight"] == 103
    reading_service.transition("t2", "dismissed")
    assert weight(ranked)["learned_adjustment"] == 1
    reading_service.transition("t2", "restored")
    assert weight(ranked)["learned_adjustment"] == 1  # restaurar no mueve la preferencia
    reading_service.transition("t3", "started_reading")
    assert weight(ranked)["learned_adjustment"] == 1


def test_rating_clamps_the_learned_adjustment_at_both_ends(repos, reading_service):
    repos.essays.docs["x"] = make_essay("x", status="read")
    repos.decisions.add({"id": "d", "essay_id": "x", "action": "marked_read", "topic": TOPIC, "ranking_position": 1,
                         "ranking_score": 90, "decided_at": "2026-12-14T00:00:00.000Z"})
    for _ in range(8):
        reading_service.rate("x", 5, None)
    assert weight(repos)["learned_adjustment"] == 20 and weight(repos)["effective_weight"] == 120
    for _ in range(20):
        reading_service.rate("x", 1, None)
    assert weight(repos)["learned_adjustment"] == -20 and weight(repos)["effective_weight"] == 80
    reading_service.rate("x", 3, None)
    assert weight(repos)["learned_adjustment"] == -20


def test_effective_weight_is_clamped_to_50_150_even_with_extreme_base():
    interest = {"base_weight": 140, "learned_adjustment": 15, "effective_weight": 150}
    assert adjust_interest(interest, 10) == {"base_weight": 140, "learned_adjustment": 20, "effective_weight": 150}
    low = {"base_weight": 55, "learned_adjustment": -15, "effective_weight": 50}
    assert adjust_interest(low, -10)["effective_weight"] == 50


def test_rating_deltas_table():
    assert RATING_DELTAS == {1: -4, 2: -2, 3: 0, 4: 2, 5: 4}


def test_rating_only_applies_to_read_essays(repos, reading_service):
    repos.essays.docs["x"] = make_essay("x", status="ranked")
    with pytest.raises(BusinessRuleError, match="Solo se puede valorar un ensayo leído."):
        reading_service.rate("x", 4, None)
    repos.essays.docs["x"]["status"] = "read"
    with pytest.raises(BusinessRuleError):
        reading_service.rate("x", 6, None)
    with pytest.raises(NotFoundError):
        reading_service.rate("nope", 3, None)


def test_dashboard_groups_by_status_with_rating(ranked, reading_service):
    reading_service.transition("t1", "started_reading")
    reading_service.transition("t2", "marked_read")
    reading_service.rate("t2", 4, "ok")
    reading_service.transition("t3", "dismissed")
    board = reading_service.dashboard()
    assert board["totals"] == {"reading": 1, "read": 1, "dismissed": 1}
    assert board["reading"][0]["essay_id"] == "t1" and board["history"][0]["rating"] == 4 and board["history"][0]["note"] == "ok"
    assert board["dismissed"][0]["essay_id"] == "t3" and board["history"][0]["topic"] == TOPIC


# --- intereses ----------------------------------------------------------------------------------------------------------
def test_default_interests_are_six_and_idempotent(repos, reading_service):
    assert len(reading_service.list_interests()) == 6
    assert len(reading_service.ensure_default_interests()) == 6
    assert {i["base_weight"] for i in reading_service.list_interests()} == {100}


def test_save_interest_rules(repos, reading_service):
    created = reading_service.save_interest({"name": "Música y mente", "base_weight": 120})
    assert created["slug"] == "musica-y-mente" and created["effective_weight"] == 120 and created["status"] == "active"
    with pytest.raises(BusinessRuleError, match="Ya existe una temática con ese nombre."):
        reading_service.save_interest({"name": "musica Y mente!", "base_weight": 100})
    with pytest.raises(BusinessRuleError, match="entre 50 y 150"):
        reading_service.save_interest({"name": "Otra", "base_weight": 151})
    with pytest.raises(NotFoundError):
        reading_service.save_interest({"id": "nope", "name": "Otra", "base_weight": 100})
    repos.interests.update(created["id"], {"learned_adjustment": 10})
    edited = reading_service.save_interest({"id": created["id"], "name": "Música", "base_weight": 140})
    assert edited["slug"] == "musica" and edited["effective_weight"] == 150


def test_cannot_pause_the_last_active_interest(repos, reading_service):
    interests = reading_service.list_interests()
    for interest in interests[:-1]:
        assert reading_service.set_interest_status(interest["id"], "paused")["status"] == "paused"
    with pytest.raises(BusinessRuleError, match="al menos una temática activa"):
        reading_service.set_interest_status(interests[-1]["id"], "paused")
    assert reading_service.set_interest_status(interests[0]["id"], "active")["status"] == "active"
