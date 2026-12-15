"""Fixtures compartidas: reloj fijo y servicios cableados a repositorios en memoria. Las pruebas HTTP las reutilizan."""
import os
import secrets

os.environ.setdefault("JWT_SECRET", secrets.token_hex(32))

from datetime import datetime, timezone  # noqa: E402
from pathlib import Path  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from evaluation import MockEvaluationProvider  # noqa: E402
from fakes import (  # noqa: E402
    FakeDecisionsRepo, FakeDraftsRepo, FakeEssaysRepo, FakeInterestsRepo, FakeRankingRepo, FakeRunsRepo, FakeSourcesRepo,
)
from feeds import FixtureFeedClient  # noqa: E402
from processing_service import ProcessingService  # noqa: E402
from ranking_service import RankingService  # noqa: E402
from reading_service import ReadingService  # noqa: E402
from sources_service import SourcesService  # noqa: E402

FIXTURE_FEEDS = Path(__file__).resolve().parent.parent / "data" / "fixture_feeds"


class FixedClock:
    """Reloj controlable: `clock()` devuelve `now`; `advance` lo mueve para ordenar decisiones y snapshots."""

    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, **delta):
        from datetime import timedelta
        self.now += timedelta(**delta)


@pytest.fixture
def clock():
    return FixedClock(datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc))


@pytest.fixture
def repos():
    return SimpleNamespace(sources=FakeSourcesRepo(), essays=FakeEssaysRepo(), runs=FakeRunsRepo(), ranking=FakeRankingRepo(),
                           decisions=FakeDecisionsRepo(), interests=FakeInterestsRepo(), drafts=FakeDraftsRepo())


@pytest.fixture
def feed_client():
    return FixtureFeedClient.from_directory(FIXTURE_FEEDS)


@pytest.fixture
def sources_service(repos, feed_client, clock):
    return SourcesService(repos.sources, repos.essays, repos.runs, feed_client, clock)


@pytest.fixture
def ranking_service(repos, clock):
    return RankingService(repos.essays, repos.ranking, repos.interests, MockEvaluationProvider(), clock)


@pytest.fixture
def reading_service(repos, clock):
    service = ReadingService(repos.essays, repos.ranking, repos.decisions, repos.interests, clock)
    service.ensure_default_interests()
    return service


@pytest.fixture
def processing_service(repos, clock):
    return ProcessingService(repos.essays, repos.drafts, repos.decisions, clock)


# --- HTTP: la app real con servicios y usuarios en memoria ------------------------------------------------------------
PASSWORD = "clave-de-prueba-123"


@pytest.fixture(scope="session")
def password_hash():
    from security import hash_password
    return hash_password(PASSWORD)  # argon2 es lento a propósito: una vez por sesión de pruebas


@pytest.fixture
def client(repos, clock, feed_client, sources_service, ranking_service, reading_service, processing_service, password_hash):
    from fakes import FakeUsersRepo
    from fastapi.testclient import TestClient
    import main

    users = FakeUsersRepo()
    users.create("dueno@radar.example", password_hash, "owner")
    users.create("invitado@radar.example", password_hash, "guest")
    main.app.dependency_overrides.update({
        main.get_users: lambda: users,
        main.get_sources_service: lambda: sources_service,
        main.get_ranking_service: lambda: ranking_service,
        main.get_reading_service: lambda: reading_service,
        main.get_processing_service: lambda: processing_service,
    })
    with TestClient(main.app) as test_client:
        yield test_client
    main.app.dependency_overrides.clear()


def _login(client, email):
    response = client.post("/token", data={"username": email, "password": PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def owner(client):
    return _login(client, "dueno@radar.example")


@pytest.fixture
def guest(client):
    return _login(client, "invitado@radar.example")
