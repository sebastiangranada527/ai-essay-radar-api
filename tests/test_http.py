"""El recorrido del criterio 2 por HTTP: login -> 201 -> 201 -> 409 -> 204, y los códigos de error."""
import pytest

NEW = {"slug": "how-to-do-great-work", "kind": "deep"}


def test_health_needs_no_database_and_no_token(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["x-request-id"]


def test_the_radar_is_public(client):
    r = client.get("/essays")
    assert r.status_code == 200 and r.json()[0]["slug"] == "how-to-do-great-work"
    assert set(r.json()[0]) == {"slug", "title", "author", "source", "url", "language", "score", "summary"}
    assert client.get("/essays/no-existe").status_code == 404


def test_full_task_login_201_201_409_then_cancel_204(client, juan):
    ids = []
    for slug in ("how-to-do-great-work", "you-and-your-research"):
        r = client.post("/readings", json={"slug": slug, "kind": "deep"}, headers=juan)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    r = client.post("/readings", json={"slug": "politics-and-the-english-language"}, headers=juan)
    assert r.status_code == 409 and r.json()["detail"] == "Máximo 2 lecturas profundas por persona al día"
    for rid in ids:
        assert client.delete(f"/readings/{rid}", headers=juan).status_code == 204
    assert client.get("/readings", headers=juan).json() == []


def test_401_without_or_with_a_bad_token(client):
    assert client.post("/readings", json=NEW).status_code == 401
    assert client.get("/readings", headers={"Authorization": "Bearer no.es.token"}).status_code == 401
    assert client.post("/token", data={"username": "lector.juan@radar.example", "password": "mala"}).status_code == 401


@pytest.mark.parametrize("bad", [{"slug": ""}, {"slug": "x", "kind": "brunch"}, {"kind": "deep"}, {**NEW, "extra": 1}])
def test_422_for_bad_shapes(client, ana, bad):
    assert client.post("/readings", json=bad, headers=ana).status_code == 422


def test_403_another_persons_reading(client, ana, juan, curator):
    rid = client.post("/readings", json=NEW, headers=ana).json()["id"]
    assert client.get(f"/readings/{rid}", headers=juan).status_code == 403
    assert client.delete(f"/readings/{rid}", headers=juan).status_code == 403
    assert client.get(f"/readings/{rid}", headers=curator).status_code == 200


def test_editorial_rule_over_http(client, ana):
    rid = client.post("/readings", json=NEW, headers=ana).json()["id"]
    r = client.post(f"/readings/{rid}/promote", headers=ana)
    assert r.status_code == 409 and "efectivamente leído" in r.json()["detail"]
    assert client.post(f"/readings/{rid}/finish", headers=ana).json()["status"] == "read"
    assert client.post(f"/readings/{rid}/promote", headers=ana).json()["status"] == "promoted"
    assert client.delete(f"/readings/{rid}", headers=ana).status_code == 409


def test_unknown_and_malformed_ids_are_404(client, ana):
    assert client.get("/readings/64b7f0c2a1b2c3d4e5f60718", headers=ana).status_code == 404
    assert client.get("/readings/no-es-un-id", headers=ana).status_code == 404


def test_a_missing_database_is_a_503_not_a_crash(monkeypatch):
    from fastapi.testclient import TestClient

    import main

    main._database.cache_clear()
    monkeypatch.delenv("MONGO_URI", raising=False)
    r = TestClient(main.app, raise_server_exceptions=False).get("/essays")
    assert r.status_code == 503 and "MONGO" not in r.text
