"""Characterization tests: freeze the HTTP behaviour of the prototype before the split.

They describe what the endpoints did at commit 91b25ab. Later milestones change some
behaviours on purpose (D016-D018); those tests are updated in the same commit.
"""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from tests.conftest import login
from tests.fakes.spotify import make_track


def seed_library(fake):
    fake.add_saved(make_track("t1", "One", ["A"]))
    fake.add_saved(make_track("t2", "Two", ["B"]))
    fake.add_playlist("p-own", "groove club", [make_track("t3", "Three", ["C"])])
    fake.add_playlist("p-radar", "Release Radar", [make_track("t4", "Four", ["D"])], owner_id="spotify")


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["spotify"] == "configured"


def test_session_anonymous(client):
    assert client.get("/api/session").json() == {"configured": True, "user": None}


def test_login_redirect_uses_pkce(client):
    response = client.get("/auth/login", follow_redirects=False)
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["response_type"] == ["code"]
    assert query["redirect_uri"] == ["http://testserver/auth/callback"]
    assert len(query["state"][0]) >= 32


def test_callback_rejects_bad_state(client, fake):
    response = client.get("/auth/login", follow_redirects=False)
    code = fake.approve(response.headers["location"])
    bad = client.get("/auth/callback", params={"code": code, "state": "nope"}, follow_redirects=False)
    assert bad.status_code == 400


def test_callback_error_redirects(client):
    response = client.get("/auth/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert response.status_code in (302, 307)
    assert "spotify_error=access_denied" in response.headers["location"]


def test_login_creates_session_and_profile(logged_in):
    session = logged_in.get("/api/session").json()
    assert session["user"]["spotify_id"] == "user-1"
    profiles = logged_in.get("/api/profiles").json()
    assert profiles["active"] == "user-1"
    assert [p["spotify_id"] for p in profiles["profiles"]] == ["user-1"]


def test_activate_profile(logged_in):
    assert logged_in.post("/api/profiles/ghost/activate").status_code == 404
    assert logged_in.post("/api/profiles/user-1/activate").json() == {"ok": True}


def test_logout_clears_session(logged_in):
    assert logged_in.post("/auth/logout").json() == {"ok": True}
    assert logged_in.get("/api/session").json()["user"] is None


def test_inventory_requires_login(client):
    assert client.get("/api/inventory").status_code == 401
    assert client.post("/api/sync").status_code == 401
    assert client.post("/api/proposals/apply").status_code == 401


def test_sync_mirrors_library_and_playlists(logged_in, fake):
    seed_library(fake)
    result = logged_in.post("/api/sync").json()
    assert result["saved_tracks"] == 2
    assert result["playlists"] == 2
    assert result["playlist_items"] == 2
    inventory = logged_in.get("/api/inventory").json()
    assert inventory["playlists"] == 2
    assert inventory["last_sync"]["status"] == "completed"


def test_second_sync_skips_unchanged_snapshots(logged_in, fake):
    seed_library(fake)
    logged_in.post("/api/sync")
    fake.calls.clear()
    result = logged_in.post("/api/sync").json()
    assert result["playlist_items"] == 0
    assert not any(path.endswith("/items") for _, path in fake.calls)


def test_playlist_toggle_and_create(client):
    playlists = client.get("/api/bootstrap").json()["playlists"]
    assert client.patch(f"/api/playlists/{playlists[0]['id']}", json={"enabled": False}).json() == {"ok": True}
    assert client.patch("/api/playlists/9999", json={"enabled": False}).status_code == 404
    assert client.post("/api/playlists", json={"name": "  "}).status_code == 422
    created = client.post("/api/playlists", json={"name": "deep focus"})
    assert created.status_code == 200
    assert client.post("/api/playlists", json={"name": "deep focus"}).status_code == 409


def test_proposal_patch_validation(client):
    proposals = client.get("/api/bootstrap").json()["proposals"]
    pid = proposals[0]["id"]
    assert client.patch(f"/api/proposals/{pid}", json={"status": "weird"}).status_code == 422
    assert client.patch("/api/proposals/9999", json={"status": "approved"}).status_code == 404
    assert client.patch(f"/api/proposals/{pid}", json={"status": "approved"}).json() == {"ok": True}


def test_bootstrap_demo_mode(client):
    body = client.get("/api/bootstrap").json()
    assert body["mode"] == "demo"
    assert len(body["playlists"]) == 6
    assert all(p["reason"] == "seed" for p in body["proposals"])


def test_apply_appends_to_existing_and_new_playlists(logged_in, fake):
    seed_library(fake)
    logged_in.post("/api/sync")
    proposals = {p["spotify_track_id"]: p for p in logged_in.get("/api/bootstrap").json()["proposals"]}
    assert set(proposals) == {"t1", "t2"}
    logged_in.patch(f"/api/proposals/{proposals['t1']['id']}", json={"status": "approved", "destination": "groove club"})
    logged_in.patch(f"/api/proposals/{proposals['t2']['id']}", json={"status": "approved", "destination": "brand new"})
    result = logged_in.post("/api/proposals/apply").json()
    assert result == {"applied": 2, "mode": "spotify-append", "destinations": 2}
    assert "t1" in fake.playlist_track_ids("p-own")
    created = [p for p in fake.playlists.values() if p.name == "brand new"]
    assert created and fake.playlist_track_ids(created[0].id) == ["t2"]
    again = logged_in.post("/api/proposals/apply").json()
    assert again["applied"] == 0
