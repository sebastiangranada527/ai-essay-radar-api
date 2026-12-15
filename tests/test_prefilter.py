from datetime import datetime, timezone

from fakes import make_essay
from prefilter import build_candidate_pool, classify_candidate

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def reasons(**over):
    return classify_candidate(make_essay(**over), NOW)


def test_clean_essay_is_eligible():
    result = reasons()
    assert result["disposition"] == "eligible" and result["reasons"] == []


def test_podcast_is_excluded_by_title_url_or_embedded_player():
    assert reasons(title="Podcast: algo")["disposition"] == "excluded"
    assert reasons(canonical_url="https://x.com/podcast/ep1")["reasons"] == ["podcast_or_promotion"]
    assert reasons(summary="Escucha [buzzsprout 123]")["disposition"] == "excluded"


def test_video_is_excluded_by_url_or_author():
    assert reasons(canonical_url="https://x.com/video/a")["reasons"] == ["video"]
    assert reasons(canonical_url="https://x.com/videos")["reasons"] == ["video"]
    assert reasons(author="Equipo Vídeo")["reasons"] == ["video"]
    assert reasons(canonical_url="https://x.com/videoconferencia/a")["disposition"] == "eligible"


def test_older_than_90_days_goes_to_review_not_excluded():
    old = reasons(published_at="2026-08-01T00:00:00.000Z")
    assert old["disposition"] == "review" and old["reasons"] == ["older_than_90_days"]
    assert reasons(published_at="2026-09-20T00:00:00.000Z")["disposition"] == "eligible"


def test_source_specific_rules_are_soft_or_hard():
    assert reasons(source_name="Cerosetenta", canonical_url="https://c.co/cumplimiento-de-sentencia-1")["disposition"] == "excluded"
    assert reasons(source_name="CIPER Chile", title="Uno; dos")["reasons"] == ["news_roundup"]
    assert reasons(source_name="Psyche", canonical_url="https://psyche.co/guides/x")["reasons"] == ["non_essay_format"]
    assert reasons(source_name="Psyche", canonical_url="https://psyche.co/notes-to-self/x")["disposition"] == "eligible"
    assert reasons(title="The Download: lo de hoy")["reasons"] == ["news_digest"]
    assert reasons(title="Essay competition 2027")["reasons"] == ["promotion_or_event"]


def test_missing_summary_is_not_a_prefilter_reason():
    assert reasons(summary=None)["disposition"] == "eligible"


def make_many(source, count, start_day=1):
    return [make_essay(f"{source}-{i}", source_name=source, published_at=f"2026-12-{start_day + i:02d}T10:00:00.000Z",
                       canonical_url=f"https://{source}.com/{i}") for i in range(count)]


def test_per_source_quota_caps_at_five_and_rest_is_recovered_until_the_limit():
    pool = build_candidate_pool(make_many("a", 8), NOW, max_per_source=5, limit=55)
    assert len(pool["selected"]) == 8  # el cupo por fuente es blando: sin rivales, el sobrante entra por repesca
    pool = build_candidate_pool(make_many("a", 8) + make_many("b", 8), NOW, max_per_source=5, limit=10)
    names = [e["source_name"] for e in pool["selected"]]
    assert names.count("a") == 5 and names.count("b") == 5  # con cupo diario justo, manda el reparto por rondas
    assert len(pool["deferred"]) == 6 and all(d["reasons"] == ["pool_limit"] for d in pool["deferred"])


def test_rounds_interleave_sources_so_a_slow_source_is_not_starved():
    fast = make_many("fast", 5, start_day=10)
    slow = make_many("slow", 2, start_day=1)
    pool = build_candidate_pool(fast + slow, NOW, max_per_source=5, limit=4)
    assert {e["source_name"] for e in pool["selected"]} == {"fast", "slow"}
    assert [e["id"] for e in pool["selected"]] == ["fast-4", "slow-1", "fast-3", "slow-0"]


def test_excluded_never_come_back_but_review_fills_up_to_the_minimum():
    items = make_many("a", 3) + [make_essay("pod", title="Podcast X"), make_essay("old", published_at="2026-06-01T00:00:00.000Z")]
    pool = build_candidate_pool(items, NOW, minimum=20)
    ids = [e["id"] for e in pool["selected"]]
    assert "pod" not in ids and [c["essay"]["id"] for c in pool["excluded"]] == ["pod"]
    assert "old" in ids and [c["essay"]["id"] for c in pool["recovered"]] == ["old"]


def test_review_is_not_recovered_when_the_pool_already_has_the_minimum():
    items = make_many("a", 3) + [make_essay("old", published_at="2026-06-01T00:00:00.000Z")]
    pool = build_candidate_pool(items, NOW, minimum=3)
    assert "old" not in [e["id"] for e in pool["selected"]] and pool["recovered"] == []
