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


@pytest.fixture
def library(logged_in, fake):
    """'dup' waits in two Inboxes; its artist is at home in three Targets, most of all in Alpha."""
    for key, name, share in (("ta", "Alpha", 30), ("tb", "Beta", 12), ("tc", "Gamma", 4)):
        fake.add_playlist(key, name, [make_track(f"{key}{i}", artists=["T" if i < share else f"other-{key}"]) for i in range(35)])
    fake.add_playlist("inbox", "Inbox", [make_track("dup", artists=["T"]), make_track("solo", artists=["T"])])
    fake.add_playlist("inbox2", "Second inbox", [make_track("dup", artists=["T"])])
    logged_in.post("/api/sync")
    return Library(logged_in, fake)


class Library:
    def __init__(self, client, fake):
        self.client, self.fake = client, fake
        self.ids = {p["name"]: p["id"] for p in client.get("/api/playlists").json()["playlists"]}
        self.names = {v: k for k, v in self.ids.items()}

    def cards(self, status="pending", **params):
        return self.client.get("/api/proposals", params={"status": status, **params}).json()["proposals"]

    def card(self, track, source, target):
        return next(c for c in self.cards("all") if (c["track_id"], self.names[c["source_playlist_id"]],
                                                     self.names[c["target_playlist_id"]]) == (track, source, target))

    def state(self, track=None):
        return {(c["track_id"], self.names[c["source_playlist_id"]], self.names[c["target_playlist_id"]]): c["status"]
                for c in self.cards("all") if track in (None, c["track_id"])}

    def patch(self, card, **body):
        return self.client.patch(f"/api/proposals/{card['id']}", json=body)

    def decide(self, track, source, target, **body):
        response = self.patch(self.card(track, source, target), **body)
        assert response.status_code == 200, response.text
        return response.json()

    def apply(self):
        return self.client.post("/api/proposals/apply").json()

    def preview(self):
        return self.client.get("/api/proposals/apply/preview").json()
