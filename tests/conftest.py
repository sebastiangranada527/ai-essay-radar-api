import os
import secrets

import pytest
from fastapi.testclient import TestClient

# claves de prueba generadas en el momento: no hay ninguna escrita en el repositorio
os.environ["JWT_SECRET"] = secrets.token_hex(32)
TEST_PASSWORD = secrets.token_urlsafe(12)

from auth import register_user  # noqa: E402
from fakes import FakeEssays, FakeReadings, FakeUsers  # noqa: E402
from main import app, get_service, get_users  # noqa: E402
from service import RadarService  # noqa: E402

CURATOR = "curadora@radar.example"
ANA = "lectora.ana@radar.example"
JUAN = "lector.juan@radar.example"


@pytest.fixture(scope="session")
def users():
    repo = FakeUsers()
    register_user(repo, CURATOR, TEST_PASSWORD, "curator")
    register_user(repo, ANA, TEST_PASSWORD, "reader")
    register_user(repo, JUAN, TEST_PASSWORD, "reader")
    return repo


@pytest.fixture
def day():
    return {"value": "2026-12-16"}  # se puede mover para simular el día siguiente


@pytest.fixture
def service(day):
    return RadarService(FakeEssays(), FakeReadings(), today=lambda: day["value"])


@pytest.fixture
def client(service, users):
    app.dependency_overrides[get_service] = lambda: service
    app.dependency_overrides[get_users] = lambda: users
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def login(client, email):
    r = client.post("/token", data={"username": email, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def ana(client):
    return login(client, ANA)


@pytest.fixture
def juan(client):
    return login(client, JUAN)


@pytest.fixture
def curator(client):
    return login(client, CURATOR)
