"""API surface: security, health, browser, vocabulary, jobs."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from fastapi.testclient import TestClient

from backend.app.main import create_app
from tests.fakes.spotify import make_track


def test_mutations_require_csrf_header(app):
    with TestClient(app) as bare:
        assert bare.post("/auth/logout").status_code == 403
        assert bare.post("/api/sync").status_code == 403
        assert bare.get("/api/health").status_code == 200


def test_untrusted_host_is_rejected(settings, fake, monkeypatch):
    from backend.app import spotify_client

    monkeypatch.setattr(spotify_client, "urlopen", fake.urlopen)
    app = create_app(replace(settings, allowed_hosts=("curator.your-tailnet.ts.net", "127.0.0.1")))
    with TestClient(app, base_url="https://curator.your-tailnet.ts.net") as ok:
        assert ok.get("/api/health").status_code == 200
    with TestClient(app, base_url="http://evil.example") as bad:
        assert bad.get("/api/health").status_code == 400


def test_session_cookie_flags(settings, fake, monkeypatch):
    from backend.app import spotify_client

    monkeypatch.setattr(spotify_client, "urlopen", fake.urlopen)
    app = create_app(replace(settings, secure_cookies=True))
    with TestClient(app, base_url="https://testserver", headers={"X-Curator-CSRF": "1"}) as client:
        cookie = client.get("/auth/login", follow_redirects=False).headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie


def test_health_reports_db_token_sync_queue(logged_in, fake):
    fake.add_saved(make_track("a"))
    logged_in.post("/api/sync")
    body = logged_in.get("/api/health").json()
    assert body["status"] == "ok" and body["db"]["ok"] and body["db"]["schema_version"] >= 2
    assert body["token"]["profiles"] == 1 and body["token"]["refreshable"] is True
    assert body["last_sync"]["status"] == "completed"
    assert body["audio_queue"] == {"queued": 1}


def _seed_features(database):
    with database.session() as db:
        for i, (tid, bpm, key) in enumerate([("a0", 126.0, "8A"), ("a1", 128.0, "9A"), ("a2", 90.0, "3B")]):
            db.execute("""INSERT INTO track_audio_features(track_id, bpm, camelot_key, genres_json, analyzer_version, analyzed_at)
                          VALUES (?, ?, ?, '[{"label":"House","score":0.7}]', 'test', '2026')""", (tid, bpm, key))
            db.execute("INSERT INTO track_tags(track_id, tag_name, category, confidence, model_source, created_at) VALUES (?, 'groove', 'sensation', 0.6, 'clap_zero_shot', '2026')", (tid,))
            vec = np.zeros(8, dtype="<f4")
            vec[i] = 1.0
            vec[(i + 1) % 8] = 0.2
            vec /= np.linalg.norm(vec)
            db.execute("INSERT INTO track_embeddings VALUES (?, 'clap-laion-music', 8, ?, '2026')", (tid, vec.tobytes()))


def test_tracks_browser_filters_and_detail(logged_in, fake, database):
    fake.add_playlist("p", "p", [make_track(f"a{i}", f"Song {i}", ["Art"]) for i in range(3)])
    logged_in.post("/api/sync")
    _seed_features(database)
    assert logged_in.get("/api/tracks").json()["total"] == 3
    assert [t["id"] for t in logged_in.get("/api/tracks?bpm_min=120&sort=bpm").json()["tracks"]] == ["a0", "a1"]
    assert [t["id"] for t in logged_in.get("/api/tracks?camelot=3B").json()["tracks"]] == ["a2"]
    assert logged_in.get("/api/tracks?tag=groove").json()["total"] == 3
    assert logged_in.get("/api/tracks?q=Song%201").json()["tracks"][0]["id"] == "a1"
    assert logged_in.get("/api/tracks?analysis=queued").json()["total"] == 3
    detail = logged_in.get("/api/tracks/a0").json()
    assert detail["track"]["bpm"] == 126.0 and detail["tags"][0]["tag_name"] == "groove"
    assert detail["similar"][0]["id"] in {"a1", "a2"} and len(detail["similar"]) == 2
    assert logged_in.get("/api/tracks/zzz").status_code == 404


def test_vocabulary_crud(client):
    tags = client.get("/api/vocabulary").json()["tags"]
    assert any(t["tag_name"] == "melodic-techno" for t in tags)
    assert client.put("/api/vocabulary", json={"tag_name": "Hard Dance", "category": "genre"}).json()["tag_name"] == "hard-dance"
    assert client.put("/api/vocabulary", json={"tag_name": " "}).status_code == 422


def test_overview_jobs_and_playlist_override(logged_in, fake):
    fake.add_playlist("tgt", "tgt", [make_track(f"t{i}") for i in range(31)])
    logged_in.post("/api/sync")
    overview = logged_in.get("/api/overview").json()
    assert overview["tracks"] == 31 and overview["last_sync"]["status"] == "completed"
    jobs = logged_in.get("/api/jobs").json()
    assert jobs["syncs"][0]["trigger"] == "manual"
    pl = next(p for p in logged_in.get("/api/playlists").json()["playlists"] if p["name"] == "tgt")
    assert logged_in.patch(f"/api/playlists/{pl['id']}", json={"profile_override": {"bpm_min": 120, "bpm_max": 128}}).status_code == 200
    pl = next(p for p in logged_in.get("/api/playlists").json()["playlists"] if p["name"] == "tgt")
    assert pl["profile_override"] == {"bpm_min": 120, "bpm_max": 128}
    liked = next(p for p in logged_in.get("/api/playlists").json()["playlists"] if p["kind"] == "liked")
    assert logged_in.patch(f"/api/playlists/{liked['id']}", json={"role": "target"}).status_code == 422
    assert logged_in.patch("/api/playlists/999", json={"role": "target"}).status_code == 404


def test_single_profile_is_implied_without_session(logged_in, fake):
    logged_in.cookies.clear()
    assert logged_in.get("/api/overview").status_code == 200


def test_targets_summary(logged_in, fake, database):
    fake.add_playlist("tgt", "tgt", [make_track(f"a{i}", artists=["Art"]) for i in range(31)])
    logged_in.post("/api/sync")
    _seed_features(database)
    body = logged_in.get("/api/targets").json()["targets"]
    assert body[0]["name"] == "tgt" and body[0]["tracks"] == 31
    assert body[0]["bpm_band"] and "8A" in body[0]["keys"] and body[0]["tags"] == ["groove"]
    assert body[0]["analyzed"] == 3
