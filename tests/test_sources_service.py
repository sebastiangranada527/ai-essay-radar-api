import pytest
from errors import BusinessRuleError, NotFoundError
from feeds import FixtureFeedClient
from sources_service import SourcesService, safe_error

NOEMA = {"name": "Noema", "feed_url": "https://www.noemamag.com/feed/", "language": "en", "topics": ["Tecnología e IA"]}
ANFIBIA = {"name": "Revista Anfibia", "feed_url": "https://www.revistaanfibia.com/feed/", "language": "es", "topics": ["Conciencia"]}
QUANTA = {"name": "Quanta Magazine", "feed_url": "https://www.quantamagazine.org/feed/", "language": "en", "topics": []}


def test_create_source_canonicalizes_the_url(sources_service):
    source = sources_service.create_source({**NOEMA, "feed_url": "HTTPS://www.NoemaMag.com/feed/?utm_source=x"})
    assert source["feed_url"] == "https://www.noemamag.com/feed" and source["status"] == "active" and source["etag"] is None


@pytest.mark.parametrize("url", ["", "no-es-url", "ftp://x.com/feed", "javascript:alert(1)"])
def test_invalid_feed_url_is_a_409(sources_service, url):
    with pytest.raises(BusinessRuleError, match="La URL del feed no es válida."):
        sources_service.create_source({**NOEMA, "feed_url": url})


def test_duplicate_url_is_a_409_even_with_different_spelling(sources_service):
    sources_service.create_source(NOEMA)
    with pytest.raises(BusinessRuleError, match="Ya existe una fuente con esa URL."):
        sources_service.create_source({**NOEMA, "name": "Otra", "feed_url": "https://WWW.noemamag.com/feed?utm_campaign=y"})


def test_archived_source_disappears_and_a_second_archive_is_404(sources_service):
    source = sources_service.create_source(NOEMA)
    sources_service.archive_source(source["id"])
    assert sources_service.list_sources() == []
    for call in (sources_service.archive_source, sources_service.get_source):
        with pytest.raises(NotFoundError):
            call(source["id"])
    with pytest.raises(NotFoundError):
        sources_service.update_source(source["id"], {"name": "x"})


def test_recreating_an_archived_url_reactivates_it_instead_of_failing(sources_service):
    source = sources_service.create_source(NOEMA)
    sources_service.archive_source(source["id"])
    again = sources_service.create_source({**NOEMA, "name": "Noema 2"})
    assert again["id"] == source["id"] and again["status"] == "active" and again["name"] == "Noema 2"


def test_update_and_status(sources_service):
    a, b = sources_service.create_source(NOEMA), sources_service.create_source(ANFIBIA)
    updated = sources_service.update_source(a["id"], {"name": "Noema Mag", "topics": ["Conciencia"]})
    assert updated["name"] == "Noema Mag" and updated["topics"] == ["Conciencia"] and updated["feed_url"] == a["feed_url"]
    with pytest.raises(BusinessRuleError, match="Ya existe"):
        sources_service.update_source(a["id"], {"feed_url": b["feed_url"]})
    with pytest.raises(BusinessRuleError, match="no es válida"):
        sources_service.update_source(a["id"], {"feed_url": "nope"})
    assert sources_service.set_status(a["id"], "paused")["status"] == "paused"
    with pytest.raises(BusinessRuleError):
        sources_service.set_status(a["id"], "archived")


def test_ingestion_without_active_sources_is_a_409(sources_service):
    with pytest.raises(BusinessRuleError, match="No hay fuentes activas para sincronizar."):
        sources_service.run_ingestion()
    source = sources_service.create_source(NOEMA)
    sources_service.set_status(source["id"], "paused")
    with pytest.raises(BusinessRuleError, match="No hay fuentes activas"):
        sources_service.run_ingestion()


def test_ingestion_stores_candidates_with_source_data_and_counts(repos, sources_service):
    for data in (NOEMA, ANFIBIA, QUANTA):
        sources_service.create_source(data)
    run = sources_service.run_ingestion()
    assert run["status"] == "completed" and run["sources_attempted"] == 3 and run["sources_succeeded"] == 3
    assert run["items_found"] == 8 and run["essays_created"] == 8 and run["duplicates"] == 0 and run["completed_at"]
    essays = list(repos.essays.docs.values())
    assert len(essays) == 8 and {e["status"] for e in essays} == {"candidate"}
    noema = next(e for e in essays if "doubt" in e["canonical_url"])
    assert noema["source_name"] == "Noema" and noema["source_topics"] == ["Tecnología e IA"]
    assert noema["discovered_at"] == "2026-12-14T12:00:00.000Z"
    assert sources_service.list_runs()[0]["id"] == run["id"]
    assert all(s["last_successful_at"] and s["last_error"] is None for s in sources_service.list_sources())


def test_second_ingestion_deduplicates_by_canonical_url(repos, sources_service):
    sources_service.create_source(NOEMA)
    sources_service.run_ingestion()
    run = sources_service.run_ingestion()
    assert run["essays_created"] == 0 and run["duplicates"] == 3 and len(repos.essays.docs) == 3


def test_same_essay_under_another_url_is_a_duplicate_by_fingerprint(repos, clock):
    xml = """<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><item><title>Mismo Ensayo</title>
    <link>https://{host}/a</link><dc:creator>Ana</dc:creator><pubDate>Tue, 08 Dec 2026 14:00:00 GMT</pubDate></item></channel></rss>"""
    client = FixtureFeedClient({"https://uno.com/feed": xml.format(host="uno.com"), "https://dos.com/feed": xml.format(host="dos.com")})
    service = SourcesService(repos.sources, repos.essays, repos.runs, client, clock)
    service.create_source({"name": "Uno", "feed_url": "https://uno.com/feed", "language": "en", "topics": []})
    service.create_source({"name": "Dos", "feed_url": "https://dos.com/feed", "language": "en", "topics": []})
    run = service.run_ingestion()
    assert run["essays_created"] == 1 and run["duplicates"] == 1


def test_partial_failure_keeps_going_and_sanitizes_the_error(repos, sources_service):
    sources_service.create_source(NOEMA)
    broken = sources_service.create_source(
        {"name": "Rota", "feed_url": "https://rota.example.com/secreto?token=abc", "language": "en", "topics": []})
    run = sources_service.run_ingestion()
    assert run["status"] == "partial" and run["sources_succeeded"] == 1 and run["sources_failed"] == 1 and run["essays_created"] == 3
    failed = next(f for f in run["fetches"] if f["status"] == "failed")
    assert failed["source_name"] == "Rota" and "token" not in failed["error_message"] and "rota.example.com" not in failed["error_message"]
    stored = sources_service.get_source(broken["id"])
    assert stored["status"] == "error" and stored["last_error"] == failed["error_message"]
    assert sources_service.run_ingestion(source_ids=[broken["id"]])["status"] == "failed"  # una fuente en error se reintenta


def test_invalid_xml_from_one_source_does_not_stop_the_others(repos, clock):
    client = FixtureFeedClient({"https://a.com/feed": "<rss><channel>", "https://b.com/feed": "<html/>"})
    service = SourcesService(repos.sources, repos.essays, repos.runs, client, clock)
    service.create_source({"name": "A", "feed_url": "https://a.com/feed", "language": "en", "topics": []})
    service.create_source({"name": "B", "feed_url": "https://b.com/feed", "language": "en", "topics": []})
    run = service.run_ingestion()
    assert run["status"] == "failed" and {f["error_message"] for f in run["fetches"]} == {
        "El feed no contiene XML válido.", "El documento no es un feed RSS o Atom reconocido."}


def test_not_modified_and_etag_are_recorded(repos, clock):
    calls = []

    class Client:
        def fetch(self, source):
            calls.append(source.get("etag"))
            return {"status": "not_modified" if source.get("etag") else "ok", "http_status": 304 if source.get("etag") else 200,
                    "etag": '"v1"', "last_modified": None, "candidates": []}

    service = SourcesService(repos.sources, repos.essays, repos.runs, Client(), clock)
    service.create_source(NOEMA)
    assert service.run_ingestion()["fetches"][0]["status"] == "completed"
    second = service.run_ingestion()
    assert calls == [None, '"v1"'] and second["fetches"][0]["status"] == "not_modified" and second["status"] == "completed"


def test_processed_wiki_urls_are_excluded(repos, sources_service):
    sources_service.create_source(NOEMA)
    run = sources_service.run_ingestion(processed_wiki_urls=["https://www.noemamag.com/citizens-of-the-feed/?utm_source=x", "nope"])
    assert run["excluded_by_wiki"] == 1 and run["essays_created"] == 2


def test_seed_catalog_is_idempotent(sources_service):
    assert sources_service.seed_catalog() == 11 and sources_service.seed_catalog() == 0


def test_safe_error_strips_urls_and_truncates():
    assert safe_error(RuntimeError("falló https://x.com/a?t=1 y http://y.com")) == "falló [URL] y [URL]"
    assert len(safe_error(RuntimeError("x" * 900))) == 500
