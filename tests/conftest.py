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
def client(tmp_path, monkeypatch, fake):
    from backend.app import main

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "AUDIO_DIR", tmp_path / "audio")
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "curator.db")
    monkeypatch.setattr(main, "urlopen", fake.urlopen)
    with TestClient(main.app) as test_client:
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
