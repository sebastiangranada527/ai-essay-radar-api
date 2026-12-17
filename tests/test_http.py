"""Pruebas HTTP: la app real (rutas, validación, roles, errores) con servicios y usuarios en memoria."""
from datetime import timedelta

import jwt
import pytest
from security import ALGORITHM, create_access_token

import settings

FIXTURE_SOURCES = (("https://www.noemamag.com/feed/", "Noema"), ("https://www.revistaanfibia.com/feed/", "Anfibia"),
                   ("https://www.quantamagazine.org/feed/", "Quanta"))
FEED = "https://example.com/mi-feed/rss"
NEW_SOURCE = {"name": "Mi fuente", "feed_url": FEED, "language": "es", "topics": ["Conciencia"]}


def test_health_needs_neither_database_nor_token(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_responses_carry_a_request_id(client):
    assert len(client.get("/health").headers["X-Request-ID"]) == 12


def add_fixture_sources(client, owner):
    for url, name in FIXTURE_SOURCES:
        assert client.post("/sources", json={"name": name, "feed_url": url}, headers=owner).status_code == 201


def test_ranking_is_public_and_404_until_the_first_run(client, owner):
    assert client.get("/ranking").status_code == 404
    add_fixture_sources(client, owner)
    client.post("/ingestion/runs", headers=owner)
    run = client.post("/ranking/runs", headers=owner)
    assert run.status_code == 201 and run.json()["status"] == "completed"
    ranking = client.get("/ranking")  # sin token
    assert ranking.status_code == 200
    assert ranking.json()["entries"] and ranking.json()["entries"][0]["position"] == 1


def test_course_task_login_201_409_then_delete_204(client, owner):
    created = client.post("/sources", json=NEW_SOURCE, headers=owner)
    assert created.status_code == 201
    assert created.json()["feed_url"] == FEED and created.json()["status"] == "active"
    again = client.post("/sources", json=NEW_SOURCE, headers=owner)
    assert again.status_code == 409 and again.json()["detail"] == "Ya existe una fuente con esa URL."
    source_id = created.json()["id"]
    assert client.delete(f"/sources/{source_id}", headers=owner).status_code == 204
    assert client.get(f"/sources/{source_id}", headers=owner).status_code == 404
    assert FEED not in [s["feed_url"] for s in client.get("/sources").json()]


def test_sources_list_is_public_but_one_source_needs_a_token(client, owner):
    source_id = client.post("/sources", json=NEW_SOURCE, headers=owner).json()["id"]
    assert client.get("/sources").status_code == 200
    assert client.get(f"/sources/{source_id}").status_code == 401
    assert client.patch(f"/sources/{source_id}", json={"name": "Otra"}, headers=owner).json()["name"] == "Otra"
    assert client.post(f"/sources/{source_id}/pause", headers=owner).json()["status"] == "paused"
    assert client.post(f"/sources/{source_id}/activate", headers=owner).json()["status"] == "active"


def test_login_rejects_a_wrong_password(client):
    response = client.post("/token", data={"username": "dueno@radar.example", "password": "mala"})
    assert response.status_code == 401 and response.headers["WWW-Authenticate"] == "Bearer"


def test_401_without_malformed_expired_and_unknown_user_tokens(client):
    expired = create_access_token("dueno@radar.example", "owner", expires_delta=timedelta(seconds=-5))
    forged = jwt.encode({"sub": "dueno@radar.example", "exp": 9999999999}, "otra-clave", algorithm=ALGORITHM)
    stranger = create_access_token("nadie@radar.example", "owner")
    assert client.get("/reading").status_code == 401
    for token in ("basura", expired, forged, stranger):
        response = client.get("/reading", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, token
    assert client.post("/sources", json=NEW_SOURCE).status_code == 401


@pytest.mark.parametrize("method,path,body", [
    ("post", "/sources", NEW_SOURCE), ("patch", "/sources/x", {"name": "a"}), ("delete", "/sources/x", None),
    ("post", "/sources/x/pause", None), ("post", "/sources/x/activate", None), ("post", "/ingestion/runs", None),
    ("post", "/ranking/runs", None), ("post", "/essays/x/transitions", {"action": "dismissed"}),
    ("post", "/essays/x/rating", {"rating": 3}), ("post", "/interests", {"name": "Algo"}),
    ("post", "/essays/x/draft", None), ("post", "/essays/x/draft/finalize", None),
])
def test_guest_gets_403_on_every_mutation(client, guest, method, path, body):
    response = client.request(method, path, json=body, headers=guest)
    assert response.status_code == 403
    assert response.json() == {"detail": "Tu rol solo puede consultar"}


def test_guest_can_read(client, guest):
    for path in ("/reading", "/interests", "/ingestion/runs", "/ranking/runs", "/sources"):
        assert client.get(path, headers=guest).status_code == 200, path


def test_422_shapes(client, owner):
    bad_bodies = [
        {"name": "x", "feed_url": "ftp://example.com/feed"}, {"name": "x", "feed_url": FEED, "language": "fr"},
        {"name": "x", "feed_url": FEED, "topics": list("abcdefg")}, {"name": "x", "feed_url": FEED, "extra": 1}, {"name": "x"},
    ]
    for body in bad_bodies:
        response = client.post("/sources", json=body, headers=owner)
        assert response.status_code == 422, body
        assert isinstance(response.json()["detail"], list)
    assert client.post("/essays/x/transitions", json={"action": "volar"}, headers=owner).status_code == 422
    for rating in (0, 6, "3", 3.5):
        assert client.post("/essays/x/rating", json={"rating": rating}, headers=owner).status_code == 422, rating
    assert client.post("/essays/x/rating", json={"rating": 3, "note": "n" * 1501}, headers=owner).status_code == 422
    for weight in (49, 151):
        assert client.post("/interests", json={"name": "Tema", "base_weight": weight}, headers=owner).status_code == 422


def test_unknown_resources_are_404(client, owner):
    assert client.post("/essays/nope/transitions", json={"action": "dismissed"}, headers=owner).status_code == 404
    assert client.delete("/sources/nope", headers=owner).status_code == 404
    assert client.get("/essays/nope/draft", headers=owner).status_code == 404


def test_ingestion_without_active_sources_is_409(client, owner):
    response = client.post("/ingestion/runs", headers=owner)
    assert response.status_code == 409 and response.json()["detail"] == "No hay fuentes activas para sincronizar."


def test_interests_can_be_created_and_listed(client, owner, reading_service):
    created = client.post("/interests", json={"name": "Urbanismo", "base_weight": 120}, headers=owner)
    assert created.status_code == 200 and created.json()["effective_weight"] == 120
    assert "Urbanismo" in [i["name"] for i in client.get("/interests", headers=owner).json()]


def test_full_reading_flow_over_http(client, owner):
    add_fixture_sources(client, owner)
    ingestion = client.post("/ingestion/runs", json={}, headers=owner)
    assert ingestion.status_code == 201 and ingestion.json()["essays_created"] > 0
    assert client.get("/ingestion/runs", headers=owner).json()[0]["id"] == ingestion.json()["id"]
    assert client.post("/ranking/runs", headers=owner).status_code == 201
    assert client.get("/ranking/runs", headers=owner).json()[0]["status"] == "completed"

    essay_id = client.get("/ranking").json()["entries"][0]["essay"]["id"]
    draft_url = f"/essays/{essay_id}/draft"
    assert client.post(draft_url, headers=owner).status_code == 409  # todavía no está leído
    assert client.post(f"/essays/{essay_id}/rating", json={"rating": 5}, headers=owner).status_code == 409

    started = client.post(f"/essays/{essay_id}/transitions", json={"action": "started_reading"}, headers=owner)
    assert started.status_code == 200 and started.json()["status"] == "reading"
    invalid = client.post(f"/essays/{essay_id}/transitions", json={"action": "restored"}, headers=owner)
    assert invalid.status_code == 409 and invalid.json()["detail"] == "La transición de lectura no es válida."
    read = client.post(f"/essays/{essay_id}/transitions", json={"action": "marked_read"}, headers=owner)
    assert read.status_code == 200 and read.json()["status"] == "read"
    assert client.get("/reading", headers=owner).json()["totals"]["read"] == 1

    assert client.post(f"/essays/{essay_id}/rating", json={"rating": 5, "note": "Muy bueno"}, headers=owner).status_code == 204
    assert client.get(draft_url, headers=owner).status_code == 404
    draft = client.post(draft_url, headers=owner)
    assert draft.status_code == 201 and draft.json()["status"] == "draft"
    assert client.get(draft_url, headers=owner).status_code == 200
    final = client.post(f"{draft_url}/finalize", headers=owner)
    assert final.status_code == 200
    assert final.json()["target_path"].startswith("raw/articles/") and final.json()["markdown"].startswith("---")
    assert client.post(f"{draft_url}/finalize", headers=owner).status_code == 409  # el raw es inmutable
    assert client.post(draft_url, headers=owner).status_code == 409


def test_missing_mongo_uri_is_a_503_without_leaking_anything(monkeypatch, password_hash):
    import main
    from fastapi.testclient import TestClient

    monkeypatch.delenv("MONGO_URI", raising=False)
    main._database.cache_clear()
    main.app.dependency_overrides.clear()
    with TestClient(main.app, raise_server_exceptions=False) as test_client:
        assert test_client.get("/health").status_code == 200  # /health no toca la base
        response = test_client.get("/sources")
        assert response.status_code == 503
        assert "MONGO" not in response.text and "mongodb" not in response.text
        assert test_client.post("/token", data={"username": "a", "password": "b"}).status_code == 503
    main._database.cache_clear()


def test_cors_origins_come_from_settings():
    assert "http://localhost:3000" in settings.allowed_origins()


def test_interest_terms_are_deduped_and_capped(client, owner):
    terms = [f"t{i}" for i in range(15)] + ["t0", " "]
    r = client.post("/interests", json={"name": "Ecología", "search_terms": terms}, headers=owner)
    assert r.status_code in (200, 201), r.text
    assert r.json()["search_terms"] == [f"t{i}" for i in range(12)]
    assert client.post("/interests", json={"name": "A"}, headers=owner).status_code == 422


def test_root_serves_the_web_interface(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Radar de Ensayos" in r.text


def test_info_lists_the_main_routes(client):
    assert client.get("/info").json()["docs"] == "/docs"


def test_vector_routes_answer_503_without_the_microservice(client, monkeypatch):
    monkeypatch.delenv("VECTORS_ADDR", raising=False)
    r = client.get("/search", params={"q": "memoria"})
    assert r.status_code == 503 and "vectores" in r.json()["detail"]


def test_related_and_search_go_through_the_vectors_port(client):
    import main

    class FakeVectors:
        def related(self, essay_id, k):
            if essay_id == "nope":
                raise LookupError("no")
            return [{"essay_id": "b", "title": "B", "source_name": "S", "score": 0.5, "shared_terms": ["x"],
                     "excerpt": "...", "content_status": "completo"}]

        def search(self, text, k):
            return []

    main.app.dependency_overrides[main.get_vectors_client] = FakeVectors
    try:
        assert client.get("/essays/a/related").json()[0]["essay_id"] == "b"
        assert client.get("/essays/nope/related").status_code == 404
        assert client.get("/search", params={"q": "x"}).json() == []
    finally:
        main.app.dependency_overrides.pop(main.get_vectors_client, None)
