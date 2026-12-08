from __future__ import annotations

import os
from urllib.parse import parse_qs, urlparse

import pytest

os.environ.setdefault("SPOTIFY_CLIENT_ID", "test-client")
os.environ.setdefault("SPOTIFY_REDIRECT_URI", "http://testserver/auth/callback")
os.environ.setdefault("APP_SESSION_SECRET", "test-secret")

from fastapi.testclient import TestClient  # noqa: E402

from tests.fakes.spotify import FakeSpotify, make_track  # noqa: E402


@pytest.fixture
def fake() -> FakeSpotify:
    return FakeSpotify()


@pytest.fixture
def settings(tmp_path):
    from backend.app.config import Settings

    return Settings(data_dir=tmp_path, static_dir=tmp_path / "no-static", spotify_client_id="test-client",
                    spotify_redirect_uri="http://testserver/auth/callback", session_secret="test-secret")


@pytest.fixture
def client(settings, monkeypatch, fake):
    from backend.app import spotify_client
    from backend.app.main import create_app

    monkeypatch.setattr(spotify_client, "urlopen", fake.urlopen)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def login(client: TestClient, fake: FakeSpotify) -> None:
    response = client.get("/auth/login", follow_redirects=False)
    assert response.status_code in (302, 307)
    location = response.headers["location"]
    state = parse_qs(urlparse(location).query)["state"][0]
    code = fake.approve(location)
    done = client.get("/auth/callback", params={"code": code, "state": state}, follow_redirects=False)
    assert done.status_code in (302, 307), done.text


@pytest.fixture
def logged_in(client, fake):
    login(client, fake)
    return client


__all__ = ["make_track", "login"]
