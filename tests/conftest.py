from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from tests.fakes.spotify import FakeSpotify, make_track

CSRF = {"X-Curator-CSRF": "1"}


@pytest.fixture
def fake() -> FakeSpotify:
    return FakeSpotify()


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    from backend.app import spotify_client

    recorded: list[float] = []
    monkeypatch.setattr(spotify_client, "sleep", recorded.append)
    return recorded


@pytest.fixture
def settings(tmp_path):
    from backend.app.config import Settings

    return Settings(data_dir=tmp_path / "data", static_dir=tmp_path / "no-static", spotify_client_id="test-client",
                    spotify_redirect_uri="http://testserver/auth/callback",
                    manual_redirect_uri="http://127.0.0.1:8090/auth/callback", session_secret="test-secret")


@pytest.fixture
def app(settings, monkeypatch, fake, sleeps):
    from backend.app import spotify_client
    from backend.app.main import create_app

    monkeypatch.setattr(spotify_client, "urlopen", fake.urlopen)
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app, headers=CSRF) as test_client:
        yield test_client


@pytest.fixture
def database(app, client):
    return app.state.db


def login(client: TestClient, fake: FakeSpotify) -> None:
    response = client.get("/auth/login", follow_redirects=False)
    assert response.status_code in (302, 307), response.text
    location = response.headers["location"]
    state = parse_qs(urlparse(location).query)["state"][0]
    code = fake.approve(location)
    done = client.get("/auth/callback", params={"code": code, "state": state}, follow_redirects=False)
    assert done.status_code in (302, 307), done.text


@pytest.fixture
def logged_in(client, fake):
    login(client, fake)
    return client


__all__ = ["make_track", "login", "CSRF"]


@pytest.fixture(autouse=True)
def _no_rate_limit_carryover():
    from backend.app import sync

    sync.RATE_LIMITED_UNTIL.clear()
    yield
    sync.RATE_LIMITED_UNTIL.clear()
