"""Pipeline 1 pull (D016): incremental sync, roles, remote removals."""
from __future__ import annotations

from tests.fakes.spotify import make_track


def tracks(prefix: str, n: int, artist: str = "A") -> list[dict]:
    return [make_track(f"{prefix}{i}", f"{prefix} {i}", [artist]) for i in range(n)]


def items(database, name: str) -> list[str]:
    with database.session() as db:
        return [r[0] for r in db.execute(
            "SELECT i.track_id FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE p.name=? ORDER BY position", (name,))]


def playlist(database, name: str):
    with database.session() as db:
        return db.execute("SELECT * FROM playlists WHERE name=?", (name,)).fetchone()


def test_first_sync_mirrors_everything_and_paginates(logged_in, fake, database):
    fake.page_limit_cap = 7
    for t in tracks("s", 20):
        fake.add_saved(t)
    fake.add_playlist("pt", "big target", tracks("b", 40, "B"))
    fake.add_playlist("rr", "Release Radar", tracks("r", 5, "R"), owner_id="spotify")
    result = logged_in.post("/api/sync").json()
    assert result["saved_tracks"] == 20
    assert result["playlists"] == 2 and result["playlists_changed"] == 2
    assert len(items(database, "big target")) == 40
    assert len(items(database, "Brani piaciuti")) == 20
    assert result["new_tracks"] == 65


def test_default_roles(logged_in, fake, database):
    fake.add_playlist("own-big", "own big", tracks("o", 31))
    fake.add_playlist("own-small", "own small", tracks("m", 30))
    fake.add_playlist("third", "Discover Weekly", tracks("d", 50), owner_id="spotify")
    logged_in.post("/api/sync")
    assert playlist(database, "own big")["role"] == "target"
    assert playlist(database, "own small")["role"] == "intake"
    assert playlist(database, "Discover Weekly")["role"] == "intake"
    assert playlist(database, "Brani piaciuti")["role"] == "intake"


def test_manual_role_survives_sync(logged_in, fake, database):
    fake.add_playlist("own-small", "own small", tracks("m", 3))
    logged_in.post("/api/sync")
    pid = playlist(database, "own small")["id"]
    assert logged_in.patch(f"/api/playlists/{pid}", json={"role": "target"}).status_code == 200
    fake.remote_add("own-small", make_track("new1"))
    logged_in.post("/api/sync")
    row = playlist(database, "own small")
    assert row["role"] == "target" and row["role_source"] == "manual"


def test_unchanged_snapshot_skips_item_reads(logged_in, fake):
    fake.add_playlist("p1", "p1", tracks("a", 5))
    logged_in.post("/api/sync")
    fake.calls.clear()
    result = logged_in.post("/api/sync").json()
    assert result["playlists_changed"] == 0
    assert not any(path.endswith("/items") for _, path in fake.calls)


def test_remote_only_change_is_pulled(logged_in, fake, database):
    fake.add_playlist("p1", "p1", tracks("a", 3))
    logged_in.post("/api/sync")
    fake.remote_add("p1", make_track("late"))
    fake.remote_remove("p1", "a0")
    result = logged_in.post("/api/sync").json()
    assert result["playlists_changed"] == 1
    assert items(database, "p1") == ["a1", "a2", "late"]
    assert result["removed_items"] == 1


def test_liked_incremental_stops_at_known_track(logged_in, fake, database):
    fake.page_limit_cap = 5
    for t in tracks("s", 30):
        fake.add_saved(t)
    logged_in.post("/api/sync")
    fake.add_saved(make_track("fresh"))
    fake.calls.clear()
    result = logged_in.post("/api/sync").json()
    reads = [p for _, p in fake.calls if p == "/v1/me/tracks"]
    assert len(reads) <= 2  # total probe + first page, no full rescan
    assert items(database, "Brani piaciuti")[0] == "fresh"
    assert result["saved_tracks"] == 31


def test_liked_remote_removal_triggers_rescan(logged_in, fake, database):
    for t in tracks("s", 10):
        fake.add_saved(t)
    logged_in.post("/api/sync")
    fake.saved = [e for e in fake.saved if e["track"]["id"] != "s3"]
    result = logged_in.post("/api/sync").json()
    assert "s3" not in items(database, "Brani piaciuti")
    assert result["saved_tracks"] == 9 and result["removed_items"] == 1


def test_playlist_removed_remotely_is_flagged(logged_in, fake, database):
    fake.add_playlist("gone", "gone", tracks("g", 2))
    logged_in.post("/api/sync")
    del fake.playlists["gone"]
    logged_in.post("/api/sync")
    assert playlist(database, "gone")["removed_remotely_at"] is not None


def test_failure_midway_keeps_finished_playlists_and_resumes(logged_in, fake, database):
    fake.add_playlist("p1", "p1", tracks("a", 3))
    fake.add_playlist("p2", "p2", tracks("b", 3))
    fake.fail(500, "/playlists/p2/items", times=10)
    assert logged_in.post("/api/sync").status_code == 502
    assert items(database, "p1") == ["a0", "a1", "a2"]
    assert playlist(database, "p2")["snapshot_id"] is None
    fake.faults.clear()
    result = logged_in.post("/api/sync").json()
    assert result["playlists_changed"] == 1  # only p2 re-read
    assert items(database, "p2") == ["b0", "b1", "b2"]


def test_local_files_and_episodes_are_ignored(logged_in, fake, database):
    local = make_track("loc")
    local["is_local"] = True
    episode = make_track("ep")
    episode["type"] = "episode"
    fake.add_playlist("p", "p", [local, episode, make_track("ok")])
    logged_in.post("/api/sync")
    assert items(database, "p") == ["ok"]


def test_sync_queues_a_target_seed_then_intake_then_the_rest(logged_in, fake, database):
    fake.add_playlist("tgt", "tgt", tracks("t", 31))
    fake.add_saved(make_track("liked1"))
    logged_in.post("/api/sync")
    with database.session() as db:
        prio = dict(db.execute("SELECT track_id, priority FROM audio_analysis_runs").fetchall())
    # the first 25 members of each Target come first: profiles need them before intake tracks can match on audio
    assert prio["t0"] == prio["t24"] == 20
    assert prio["liked1"] == 10 and prio["t25"] == prio["t30"] == 0
    assert len(prio) == 32
    with database.session() as db:  # idempotent, and never touches runs already started
        db.execute("UPDATE audio_analysis_runs SET status='analyzed', priority=0 WHERE track_id='t1'")
        from backend.app.sync import enqueue_audio
        assert enqueue_audio(db) == 0
        prio = dict(db.execute("SELECT track_id, priority FROM audio_analysis_runs").fetchall())
    assert prio["t1"] == 0 and prio["t2"] == 20


def test_concurrent_sync_is_rejected(logged_in, app):
    lock = app.state.jobs.lock("sync:user-1")
    lock.acquire()
    try:
        assert logged_in.post("/api/sync").status_code == 409
    finally:
        lock.release()


def test_sync_requires_login(client):
    assert client.post("/api/sync").status_code == 401


def test_long_retry_after_pauses_sync_without_calling_spotify(logged_in, fake, database, monkeypatch):
    from backend.app import sync as sync_mod

    monkeypatch.setattr(sync_mod, "RATE_LIMITED_UNTIL", {})
    fake.fail(429, "/me/tracks", times=1, retry_after=5400)
    assert logged_in.post("/api/sync").status_code == 429
    calls = len(fake.calls)
    second = logged_in.post("/api/sync")
    assert second.status_code == 429 and "prossimo sync dopo le" in second.json()["detail"]
    assert len(fake.calls) == calls  # no request while banned
    with database.session() as db:
        assert [r[0] for r in db.execute("SELECT status FROM sync_runs")] == ["failed"]  # only the real attempt
    monkeypatch.setattr(sync_mod, "RATE_LIMITED_UNTIL", {})  # ban expired
    assert logged_in.post("/api/sync").status_code == 200
