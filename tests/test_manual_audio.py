"""Manual source validation, lifecycle, migration and reuse of the analysis pipeline."""
from __future__ import annotations

import sqlite3

import pytest

from backend.app import sync
from backend.app.audio import analyzer, streamer, worker
from backend.app.db import Database, migrations, now
from tests.conftest import make_track
from tests.test_audio import fake_result

VIDEO = "abcdefghijk"
REPLACEMENT = "zYXwvUTsrQp"
PATH = "/api/tracks/manual-track/audio-source"
DETAIL = "/api/tracks/manual-track"


@pytest.mark.parametrize("value", [
    VIDEO, f"https://youtube.com/watch?v={VIDEO}", f"https://www.youtube.com/watch?list=xyz&v={VIDEO}",
    f"https://youtu.be/{VIDEO}?si=xyz", f"http://m.youtube.com/watch?v={VIDEO}",
])
def test_normalizes_youtube_input(value):
    assert streamer.youtube_video_id(value) == VIDEO


@pytest.mark.parametrize("value", [
    "https://example.com/watch?v=abcdefghijk", "file:///etc/passwd", "https://127.0.0.1/watch?v=abcdefghijk",
    "https://youtube.com.example/watch?v=abcdefghijk", "https://test@youtube.com/watch?v=abcdefghijk",
    "https://youtube.com:123/watch?v=abcdefghijk", "https://youtu.be/abcdefghijk/extra", "too-short",
    "https://youtube.com/watch?v=abcdefghijk&v=zYXwvUTsrQp", "ht\ttps://youtu.be/abcdefghijk",
])
def test_rejects_non_video_input(value):
    with pytest.raises(streamer.ManualVideoError):
        streamer.youtube_video_id(value)


@pytest.fixture
def library(logged_in, fake):
    fake.add_saved(make_track("manual-track", "Levels", ["Avicii"], duration_ms=200_000))
    assert logged_in.post("/api/sync").is_success
    return logged_in


def info(video_id):
    return {"id": video_id, "title": f"Different song {video_id}", "channel": "Other artist", "duration": 230,
            "url": "https://media.example/signed?secret=fixture", "http_headers": {"Cookie": "secret=fixture"},
            "acodec": "opus", "thumbnail": "https://example.com/unsafe"}


def preview(client, video=VIDEO):
    response = client.post(f"{PATH}/preview", json={"link": f"https://youtu.be/{video}"})
    assert response.is_success, response.text
    return response.json()


def test_preview_only_returns_metadata_and_warns_on_mismatch(library, monkeypatch):
    commands = []

    def yt_dlp(args, timeout):
        import json

        commands.append(args)
        return json.dumps(info(VIDEO))

    monkeypatch.setattr(streamer, "_run", yt_dlp)
    data = preview(library)
    assert len(data["warnings"]) == 3
    assert data["thumbnail"] == f"https://i.ytimg.com/vi/{VIDEO}/hqdefault.jpg"
    assert "secret" not in str(data) and "example.com" not in str(data)
    assert commands[0][-1] == f"https://www.youtube.com/watch?v={VIDEO}"
    assert "--simulate" in commands[0] and "--ignore-config" in commands[0] and "--no-cache-dir" in commands[0]
    assert library.get(DETAIL).json()["track"]["manual_video_id"] is None
    assert library.put(PATH, json={"preview": "made up"}).status_code == 422


@pytest.mark.parametrize("failure", [
    streamer.StreamError("Video is private; internal detail"), streamer.StreamError("Video removed; internal detail"),
    streamer.StreamTimeout("internal detail"),
])
def test_unavailable_video_errors_are_safe(library, monkeypatch, failure):
    def unavailable(video_id):
        raise failure

    monkeypatch.setattr(streamer, "_youtube_info", unavailable)
    response = library.post(f"{PATH}/preview", json={"link": VIDEO})
    assert response.status_code == 422 and "internal detail" not in response.text
    assert library.get(DETAIL).json()["track"]["manual_video_id"] is None


@pytest.mark.parametrize("invalid", [{"acodec": "none"}, {"is_live": True}, {"duration": 3}, {"id": REPLACEMENT}])
def test_preview_rejects_incompatible_audio(library, monkeypatch, invalid):
    metadata = info(VIDEO)
    monkeypatch.setattr(streamer, "_youtube_info", lambda video_id: metadata | invalid)
    assert library.post(f"{PATH}/preview", json={"link": VIDEO}).status_code == 422


def test_preview_requires_library_membership_and_mutations_require_csrf(library, database, monkeypatch):
    monkeypatch.setattr(streamer, "_youtube_info", lambda video_id: info(video_id))
    data = preview(library)
    assert library.post(f"{PATH}/preview", json={"link": VIDEO}, headers={"X-Curator-CSRF": "0"}).status_code == 403
    with database.session() as db:
        db.execute("DELETE FROM playlist_items WHERE track_id='manual-track'")
    assert library.post(f"{PATH}/preview", json={"link": VIDEO}).status_code == 404
    assert library.put(PATH, json={"preview": data["preview"]}).status_code == 404


@pytest.mark.parametrize("previous_status", ["unmatched", "failed", "none"])
def test_source_selection_retry_replacement_and_removal(library, database, monkeypatch, previous_status):
    monkeypatch.setattr(streamer, "_youtube_info", lambda video_id: info(video_id))
    with database.session() as db:
        if previous_status == "none":
            db.execute("DELETE FROM audio_analysis_runs")
        else:
            db.execute("UPDATE audio_analysis_runs SET status=?, attempts=4, error_message='previous'", (previous_status,))
    first = preview(library)
    selected = library.put(PATH, json={"preview": first["preview"]})
    assert selected.is_success
    assert library.put(PATH, json={"preview": first["preview"]}).status_code == 409
    assert library.post("/api/sync").is_success
    old = worker.next_job(database)
    assert old["track"]["manual_video_id"] == VIDEO and old["attempts"] == 1
    assert worker.store(database, old, {"status": "failed", "error": "Video unavailable"}) == "failed"
    track = library.get(DETAIL).json()["track"]
    assert track["analysis_error"] == "Video unavailable" and track["next_attempt_at"]
    # Sync's queue pass and automatic backoff keep the override.
    with database.session() as db:
        sync.enqueue_audio(db)
        db.execute("UPDATE audio_analysis_runs SET next_attempt_at='2000-01-01'")
    old = worker.next_job(database)
    assert old["track"]["manual_video_id"] == VIDEO and old["attempts"] == 2
    assert worker.store(database, old, {"status": "failed"}) == "failed"
    assert library.post(f"{PATH}/retry", json={"run_id": old["run_id"]}).is_success
    retry = worker.next_job(database)
    assert retry["track"]["manual_video_id"] == VIDEO and retry["attempts"] == 1
    new = preview(library, REPLACEMENT)
    assert library.put(PATH, json={"preview": new["preview"]}).is_success
    assert worker.store(database, retry, fake_result()) == "superseded"
    replacement = worker.next_job(database)
    assert replacement["track"]["manual_video_id"] == REPLACEMENT
    assert worker.store(database, replacement, fake_result() | {"video_id": REPLACEMENT}) == "analyzed"
    detail = library.get(DETAIL).json()
    assert detail["track"]["manual_video_id"] == detail["track"]["source_video_id"] == REPLACEMENT
    assert detail["track"]["manual_selected_at"]
    assert detail["track"]["source_mode"] == "manual" and detail["track"]["bpm"] == 124.0 and detail["tags"]
    assert library.post(f"{PATH}/remove", json={"run_id": replacement["run_id"]}).is_success
    automatic = worker.next_job(database)
    assert automatic["track"]["manual_video_id"] is None
    assert library.get(DETAIL).json()["track"]["source_mode"] == "manual"  # last successful result
    assert worker.store(database, automatic, fake_result()) == "analyzed"
    assert library.get(DETAIL).json()["track"]["source_mode"] == "automatic"


def test_recovery_keeps_saved_source_and_discards_interrupted_attempt(library, database, monkeypatch):
    monkeypatch.setattr(streamer, "_youtube_info", lambda video_id: info(video_id))
    assert library.put(PATH, json={"preview": preview(library)["preview"]}).is_success
    interrupted = worker.next_job(database)
    worker.recover_stale(database)
    resumed = worker.next_job(database)
    assert resumed["track"]["manual_video_id"] == VIDEO and resumed["attempts"] == interrupted["attempts"] + 1
    assert worker.store(database, interrupted, fake_result()) == "superseded"


def test_manual_analyzer_skips_search_and_runs_existing_pipeline(monkeypatch):
    def unexpected(*args):
        pytest.fail("manual source ran an automatic search")

    metadata = info(VIDEO)
    monkeypatch.setattr(streamer, "find_match", unexpected)
    monkeypatch.setattr(streamer, "_youtube_info", lambda video_id: metadata)
    pcm = object()

    def windows(url, headers, duration):
        assert (url, headers, duration) == (metadata["url"], metadata["http_headers"], metadata["duration"])
        return pcm

    def features(windows, vocabulary):
        assert windows is pcm
        return {"features": {"bpm": 120}}

    monkeypatch.setattr(streamer, "windows", windows)
    monkeypatch.setattr(analyzer, "analyze_pcm", features)
    result = analyzer.analyze({"manual_video_id": VIDEO}, [])
    assert result["status"] == "analyzed" and result["match_score"] is None
    assert result["video_id"] == VIDEO and result["features"]["bpm"] == 120


def test_migration_10_preserves_existing_analysis(tmp_path):
    path = tmp_path / "v9.db"
    with sqlite3.connect(path) as db:
        for version, migration in migrations():
            if version <= 9 and version != 2:
                db.executescript(migration.read_text())
        db.execute("PRAGMA user_version=9")
        stamp = now()
        db.execute("INSERT INTO tracks(id, title, artists, created_at, updated_at) VALUES ('old', 'Old', 'Artist', ?, ?)",
                   (stamp, stamp))
        db.execute("""INSERT INTO track_audio_features(track_id, bpm, analyzer_version, analyzed_at, source_video_id)
                      VALUES ('old', 120, 'v1', ?, ?)""", (stamp, VIDEO))
    database = Database(path)
    assert database.initialize() >= 10
    with database.session() as db:
        assert tuple(db.execute("SELECT bpm, source_video_id, source_mode FROM track_audio_features").fetchone()) == (120, VIDEO, "automatic")
        assert db.execute("SELECT COUNT(*) FROM track_manual_audio_sources").fetchone()[0] == 0
