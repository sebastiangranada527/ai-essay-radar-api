from datetime import datetime, timedelta, timezone

import pytest
from errors import BusinessRuleError, NotFoundError
from fakes import make_essay
from ranking import (
    EVIDENCE_DISCOUNT, RANKING_LIMIT, RANKING_THRESHOLD, build_top_ranking, freshness_factor, score_essay, triage_score,
)

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def payload(merit=80, relevance=80, signals=80, topic="Conciencia", sufficient=True):
    return {"editorial_merit": merit, "personal_relevance": relevance, "editorial_signals": signals, "primary_topic": topic,
            "confidence": 0.8, "rationale": "Porque sí.", "strengths": [], "concerns": [], "evidence_sufficient": sufficient}


def scored_item(essay_id, score, topic="Conciencia", merit=80):
    return {"essay": make_essay(essay_id), "evaluation": payload(merit=merit, topic=topic), "score": score, "freshness_factor": 1.0,
            "primary_topic": topic, "explanation": ""}


def days_ago(days):
    return (NOW - timedelta(days=days)).isoformat()


@pytest.mark.parametrize("age,expected", [(0, 1.0), (7, 1.0), (48.5, 0.925), (90, 0.85), (135, 0.775), (180, 0.7), (400, 0.7)])
def test_freshness_factor_curve(age, expected):
    assert freshness_factor(days_ago(age), days_ago(0), NOW) == pytest.approx(expected)


def test_freshness_uses_discovery_date_without_publication_and_never_goes_negative():
    assert freshness_factor(None, days_ago(100), NOW) == pytest.approx(0.85 - (10 / 90) * 0.15)
    assert freshness_factor(days_ago(-3), days_ago(0), NOW) == 1.0


def test_triage_score_rounds_half_up():
    assert triage_score(payload(merit=70, relevance=70, signals=70)) == 70
    assert triage_score(payload(merit=50, relevance=50, signals=51)) == 50  # 50.15
    assert triage_score(payload(merit=1, relevance=1, signals=1)) == 1


def test_score_applies_weights_freshness_and_evidence_discount():
    essay = make_essay(published_at=days_ago(0))
    full = score_essay(essay, payload(merit=90, relevance=70, signals=50), NOW)
    assert full["score"] == 79  # 90*.6 + 70*.25 + 50*.15 = 79
    assert full["freshness_factor"] == 1.0 and "Mérito 90/100" in full["explanation"] and "factor de actualidad 1.00" in full["explanation"]
    blind = score_essay(essay, payload(merit=90, relevance=70, signals=50, sufficient=False), NOW)
    assert blind["score"] == 67 and blind["score"] == int(79 * EVIDENCE_DISCOUNT + 0.5)
    old = score_essay(make_essay(published_at=days_ago(300)), payload(merit=100, relevance=100, signals=100), NOW)
    assert old["score"] == 70


def test_evidence_discount_weighs_uncertainty_without_sentencing():
    strong = score_essay(make_essay(published_at=days_ago(0)), payload(95, 95, 95, sufficient=False), NOW)
    weak = score_essay(make_essay(published_at=days_ago(0)), payload(70, 70, 70, sufficient=False), NOW)
    assert strong["score"] >= RANKING_THRESHOLD > weak["score"]


def test_top_applies_threshold_orders_by_score_and_breaks_ties_by_merit_then_title():
    items = [scored_item("low", RANKING_THRESHOLD - 1), scored_item("b", 80, merit=70), scored_item("a", 80, merit=90),
             scored_item("top", 95)]
    entries = build_top_ranking(items)
    assert [e["essay"]["id"] for e in entries] == ["top", "a", "b"]
    assert [e["position"] for e in entries] == [1, 2, 3]


def test_top_is_capped_at_twenty():
    topics = ["Conciencia", "Tecnología e IA", "Cultura contemporánea"]
    items = [scored_item(f"e{i}", 90 - i % 20, topic=topics[i % 3]) for i in range(40)]
    assert len(build_top_ranking(items)) == RANKING_LIMIT


def test_topic_floor_reserves_two_slots_for_a_topic_with_good_enough_essays():
    dominant = [scored_item(f"d{i}", 95 - i, topic="Ciencia y pensamiento crítico") for i in range(20)]
    minority = [scored_item("m1", 82, topic="Conciencia"), scored_item("m2", 81, topic="Conciencia")]
    entries = build_top_ranking(dominant + minority)
    ids = [e["essay"]["id"] for e in entries]
    assert "m1" in ids and "m2" in ids  # sin piso, 20 dominantes de 76 a 95 ocuparían todo el Top


def test_topic_floor_does_not_hand_out_slots_below_the_minimum_topic_score():
    strong = [scored_item(f"s{t}{i}", 90 - i, topic=f"Tema {t}") for t in range(4) for i in range(5)]  # 20 sólidos, 5 por temática
    weak = scored_item("weak", 70, topic="Conciencia")
    ids = [e["essay"]["id"] for e in build_top_ranking(strong + [weak])]
    assert "weak" not in ids  # 70 < 80: el piso reserva sitio, no lo regala
    decent = scored_item("decent", 81, topic="Conciencia")
    ids = [e["essay"]["id"] for e in build_top_ranking(strong[:19] + [decent, weak])]
    assert "decent" in ids and "weak" not in ids


def test_topic_ceiling_caps_a_dominant_topic_while_there_are_alternatives():
    dominant = [scored_item(f"d{i}", 95 - i, topic="Ciencia y pensamiento crítico") for i in range(10)]
    others = [scored_item(f"o{i}", 70, topic=f"Otra {i % 4}") for i in range(14)]
    entries = build_top_ranking(dominant + others)
    assert sum(e["primary_topic"] == "Ciencia y pensamiento crítico" for e in entries) == 6
    assert len(entries) == RANKING_LIMIT


def test_topic_ceiling_yields_when_there_is_nobody_else_to_fill_the_top():
    only = [scored_item(f"d{i}", 90 - i, topic="Conciencia") for i in range(12)]
    assert len(build_top_ranking(only)) == 12  # un Top corto es peor que una temática sobrerrepresentada


def test_movement_is_previous_minus_current_position():
    items = [scored_item("a", 90), scored_item("b", 80), scored_item("c", 70)]
    entries = build_top_ranking(items, {"a": 3, "b": 2})
    by_id = {e["essay"]["id"]: e for e in entries}
    assert by_id["a"]["movement"] == 2 and by_id["a"]["previous_position"] == 3
    assert by_id["b"]["movement"] == 0
    assert by_id["c"]["previous_position"] is None and by_id["c"]["movement"] is None


# --- RankingService ---------------------------------------------------------------------------------------------------
def test_run_ranking_without_candidates_is_a_business_rule_error(ranking_service):
    with pytest.raises(BusinessRuleError, match="No hay ensayos candidatos para evaluar."):
        ranking_service.run_ranking()


def test_current_ranking_before_any_run_is_not_found(ranking_service):
    with pytest.raises(NotFoundError, match="Todavía no hay un ranking: ejecuta POST /ranking/runs."):
        ranking_service.current_ranking()


def seed_many(repos, count=40):
    topics = ["Conciencia", "Tecnología e IA", "Democracia y sociedad"]
    for i in range(count):
        essay = make_essay(f"e{i:02d}", source_name=f"Fuente {i % 8}", source_topics=[topics[i % 3]],
                           published_at=days_ago(i % 6), canonical_url=f"https://example.com/{i}")
        repos.essays.docs[essay["id"]] = essay


def test_run_ranking_builds_snapshot_reserve_and_statuses(repos, ranking_service, reading_service):
    seed_many(repos)
    run = ranking_service.run_ranking()
    snapshot = ranking_service.current_ranking()
    entries, reserve = snapshot["entries"], snapshot["reserve"]
    assert run["status"] == "completed" and run["triaged"] == 40 and run["deeply_evaluated"] <= 30
    assert 0 < len(entries) <= RANKING_LIMIT and snapshot["threshold"] == RANKING_THRESHOLD
    assert [e["position"] for e in entries] == list(range(1, len(entries) + 1))
    assert all(e["score"] >= RANKING_THRESHOLD for e in entries + reserve)
    assert {e["essay"]["id"] for e in entries}.isdisjoint({e["essay"]["id"] for e in reserve})
    assert [e["score"] for e in reserve] == sorted((e["score"] for e in reserve), reverse=True)
    assert all("status" not in e["essay"] for e in entries)
    for entry in entries:
        assert repos.essays.docs[entry["essay"]["id"]]["status"] == "ranked"
    assert snapshot["day_key"] == "2026-12-14" and ranking_service.list_runs(1)[0]["id"] == run["id"]


def test_second_run_records_previous_positions_and_demotes_those_that_left(repos, ranking_service, clock):
    seed_many(repos)
    ranking_service.run_ranking()
    first = ranking_service.current_ranking()["entries"]
    leaving = first[0]["essay"]["id"]
    repos.essays.docs[leaving]["published_at"] = "2025-01-01T00:00:00.000Z"  # envejece: ya no pasa el prefiltro
    clock.advance(hours=1)
    ranking_service.run_ranking()
    second = ranking_service.current_ranking()["entries"]
    assert leaving not in [e["essay"]["id"] for e in second]
    assert repos.essays.docs[leaving]["status"] == "candidate"
    previous = {e["essay"]["id"]: e["position"] for e in first}
    for entry in second:
        assert entry["previous_position"] == previous.get(entry["essay"]["id"])


def test_prefilter_exclusions_never_reach_the_evaluator(repos, ranking_service):
    repos.essays.docs["pod"] = make_essay("pod", title="Podcast: hola", canonical_url="https://x.com/podcast/1")
    repos.essays.docs["ok"] = make_essay("ok")
    run = ranking_service.run_ranking()
    assert run["excluded"] == 1 and run["selected"] == 1 and run["triaged"] == 1


def test_run_ranking_fails_when_everything_is_excluded(repos, ranking_service):
    repos.essays.docs["pod"] = make_essay("pod", title="Podcast: hola")
    with pytest.raises(BusinessRuleError, match="No hay ensayos candidatos"):
        ranking_service.run_ranking()


def test_a_provider_failure_on_one_essay_is_counted_not_fatal(repos, clock):
    from ranking_service import RankingService

    class Flaky:
        name = "flaky"

        def evaluate(self, stage, essay, interests):
            if essay["id"] == "bad":
                raise RuntimeError("boom")
            return payload(95, 95, 95)

    repos.essays.docs["bad"] = make_essay("bad")
    repos.essays.docs["good"] = make_essay("good")
    run = RankingService(repos.essays, repos.ranking, repos.interests, Flaky(), clock).run_ranking()
    assert run["errors_count"] == 1 and run["triaged"] == 1


def test_fixture_feeds_flow_through_ingestion_and_ranking_without_podcast_or_video(repos, sources_service, ranking_service):
    sources_service.seed_catalog()
    run = sources_service.run_ingestion()
    assert run["essays_created"] == 8 and run["sources_failed"] == 8  # 3 fuentes con ejemplo; las otras 8 no tienen feed local
    ranked = ranking_service.run_ranking()
    assert ranked["excluded"] == 2 and ranked["selected"] == 6  # el podcast de Noema y el video de Anfibia
    urls = {e["essay"]["canonical_url"] for e in ranking_service.current_ranking()["entries"]}
    assert not any("podcast" in u or "/video/" in u for u in urls)


def test_a_run_with_evaluation_errors_is_partial_and_counts_ranked(ranking_service, sources_service):
    sources_service.seed_catalog()
    sources_service.run_ingestion()
    real = ranking_service.provider.evaluate
    calls = {"n": 0}

    def flaky(stage, essay, interests):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("fallo simulado")
        return real(stage, essay, interests)

    ranking_service.provider.evaluate = flaky
    run = ranking_service.run_ranking()
    assert run["status"] == "partial" and run["errors_count"] == 1
    assert run["ranked"] == len(ranking_service.current_ranking()["entries"])
