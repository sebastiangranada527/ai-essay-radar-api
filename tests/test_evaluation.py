from evaluation import RADAR_TOPICS, MockEvaluationProvider, js_round

PROVIDER = MockEvaluationProvider()


def essay(**over):
    return {"id": "essay-1", "title": "Citizens of the Feed", "summary": None, "source_topics": [], **over}


def test_matches_the_typescript_mock_byte_for_byte():
    """Valores calculados con el mock-provider.ts original (Node) para la misma semilla."""
    triage = PROVIDER.evaluate("triage", essay(), [])
    assert (triage["editorial_merit"], triage["personal_relevance"], triage["editorial_signals"]) == (75, 58, 77)
    assert triage["primary_topic"] == RADAR_TOPICS[5]
    deep = PROVIDER.evaluate("deep", essay(), [])
    assert (deep["editorial_merit"], deep["personal_relevance"], deep["editorial_signals"]) == (73, 62, 68)
    assert deep["primary_topic"] == RADAR_TOPICS[4]
    other = PROVIDER.evaluate("deep", {"id": "abc", "title": "La ciudad", "summary": None, "source_topics": []}, [])
    assert (other["editorial_merit"], other["personal_relevance"], other["editorial_signals"]) == (90, 93, 85)


def test_is_deterministic_and_stage_changes_the_seed():
    assert PROVIDER.evaluate("deep", essay(), []) == PROVIDER.evaluate("deep", essay(), [])
    assert PROVIDER.evaluate("deep", essay(), []) != PROVIDER.evaluate("triage", essay(), [])


def test_evidence_depends_on_summary_length():
    short = PROVIDER.evaluate("triage", essay(summary="corto"), [])
    assert short["evidence_sufficient"] is False and short["concerns"] and short["confidence"] == 0.55
    long = PROVIDER.evaluate("triage", essay(summary="x" * 40), [])
    assert long["evidence_sufficient"] is True and long["concerns"] == [] and long["confidence"] == 0.82


def test_source_topic_that_is_an_active_interest_wins_and_weight_shifts_relevance():
    base = PROVIDER.evaluate("triage", essay(source_topics=["Conciencia"]), [{"name": "Conciencia", "weight": 100}])
    heavy = PROVIDER.evaluate("triage", essay(source_topics=["Conciencia"]), [{"name": "Conciencia", "weight": 150}])
    light = PROVIDER.evaluate("triage", essay(source_topics=["Conciencia"]), [{"name": "Conciencia", "weight": 50}])
    assert base["primary_topic"] == "Conciencia"
    assert heavy["personal_relevance"] - base["personal_relevance"] == 10
    assert light["personal_relevance"] - base["personal_relevance"] == -10


def test_without_matching_source_topic_it_picks_among_active_interests_only():
    interests = [{"name": "Solo esta", "weight": 100}]
    assert PROVIDER.evaluate("triage", essay(source_topics=["Otra"]), interests)["primary_topic"] == "Solo esta"


def test_scores_stay_in_range():
    for i in range(200):
        p = PROVIDER.evaluate("deep", essay(id=f"e{i}"), [{"name": "Conciencia", "weight": 150}])
        assert 54 <= p["editorial_merit"] <= 98 and 0 <= p["personal_relevance"] <= 100 and 46 <= p["editorial_signals"] <= 98


def test_js_round_rounds_half_up_unlike_python():
    assert [js_round(x) for x in (0.5, 1.5, 2.5, -2.5, 2.4)] == [1, 2, 3, -2, 2]
