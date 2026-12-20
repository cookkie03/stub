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


def test_confirming_suggested_role_prevents_later_reclassification(logged_in, fake, database):
    fake.add_playlist("mine", "My playlist", tracks("a", 30))
    logged_in.post("/api/sync")
    before = playlist(database, "My playlist")
    assert (before["role"], before["role_source"]) == ("intake", "auto")
    assert logged_in.patch(f"/api/playlists/{before['id']}", json={"role": "intake"}).status_code == 200
    fake.remote_add("mine", make_track("more"))
    logged_in.post("/api/sync")
    after = playlist(database, "My playlist")
    assert (after["item_total"], after["role"], after["role_source"]) == (31, "intake", "manual")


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


def test_sync_queues_a_target_seed_then_targets_then_intake_then_the_rest(logged_in, fake, database):
    fake.add_playlist("tgt", "tgt", tracks("t", 31))
    fake.add_playlist("other", "someone's", tracks("o", 2), owner_id="dj", owner_name="DJ")
    fake.add_saved(make_track("liked1"))
    logged_in.post("/api/sync")
    with database.session() as db:
        prio = dict(db.execute("SELECT track_id, priority FROM audio_analysis_runs").fetchall())
    # the first 25 members of each Target come first: profiles need them before intake tracks can match on audio
    assert prio["t0"] == prio["t24"] == 20
    assert prio["t25"] == prio["t30"] == 15  # the rest of the Target before any Inbox track (D035)
    assert prio["liked1"] == prio["o0"] == 10
    assert len(prio) == 34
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
    assert second.status_code == 429 and "next sync after" in second.json()["detail"]
    assert len(fake.calls) == calls  # no request while banned
    with database.session() as db:
        assert [r[0] for r in db.execute("SELECT status FROM sync_runs")] == ["failed"]  # only the real attempt
    monkeypatch.setattr(sync_mod, "RATE_LIMITED_UNTIL", {})  # ban expired
    assert logged_in.post("/api/sync").status_code == 200


def test_made_for_you_copy_is_recognised_and_never_an_auto_target(logged_in, fake, database):
    fake.add_playlist("dm", "Daily Mix 1", tracks("dm", 49))  # saved copy: owned, every item added the same day
    fake.add_playlist("hand", "This is my Avicii", tracks("av", 40), days_apart=True)
    fake.add_playlist("rr", "Release Radar", tracks("r", 5), owner_id="spotify")
    logged_in.post("/api/sync")
    assert (playlist(database, "Daily Mix 1")["origin"], playlist(database, "Daily Mix 1")["role"]) == ("spotify", "intake")
    assert (playlist(database, "This is my Avicii")["origin"], playlist(database, "This is my Avicii")["role"]) == ("mine", "target")
    assert playlist(database, "Release Radar")["origin"] == "spotify"
    shown = {p["name"]: p for p in logged_in.get("/api/playlists").json()["playlists"]}
    assert shown["Daily Mix 1"]["origin"] == "spotify" and shown["Daily Mix 1"]["origin_source"] == "auto"


def test_manual_origin_wins_over_the_heuristic(logged_in, fake, database):
    fake.add_playlist("dm", "Daily Mix 2", tracks("dm", 40))
    logged_in.post("/api/sync")
    pid = playlist(database, "Daily Mix 2")["id"]
    assert logged_in.patch(f"/api/playlists/{pid}", json={"origin": "mine"}).status_code == 200
    assert (playlist(database, "Daily Mix 2")["origin"], playlist(database, "Daily Mix 2")["role"]) == ("mine", "target")
    fake.remote_add("dm", make_track("dm-new", "new", ["A"]))
    logged_in.post("/api/sync")
    assert playlist(database, "Daily Mix 2")["origin"] == "mine"
    liked = playlist(database, "Brani piaciuti")
    assert logged_in.patch(f"/api/playlists/{liked['id']}", json={"origin": "spotify"}).status_code == 422


def test_contributors_count_distinct_adders(logged_in, fake, database):
    fake.add_playlist("solo", "solo", tracks("so", 4))
    fake.add_playlist("duo", "duo", tracks("du", 6), added_by=[fake.user_id, "friend"])
    fake.add_playlist("theirs", "theirs", tracks("th", 3), owner_id="dj", owner_name="DJ", added_by=["dj", "x", "y"])
    logged_in.post("/api/sync")
    assert playlist(database, "solo")["contributors"] == 1
    assert playlist(database, "duo")["contributors"] == 2
    assert playlist(database, "theirs")["contributors"] == 3
    assert playlist(database, "Brani piaciuti")["contributors"] == 1


def test_contributor_backfill_rereads_unchanged_playlists_a_few_per_sync(logged_in, fake, database, monkeypatch):
    from backend.app import sync
    monkeypatch.setattr(sync, "CONTRIBUTOR_BACKFILL", 2)
    for i in range(5):
        fake.add_playlist(f"p{i}", f"pl {i}", tracks(f"p{i}-", 3))
    logged_in.post("/api/sync")
    with database.session() as db:  # as after migration 003: items stored before added_by existed
        db.execute("UPDATE playlist_items SET added_by=NULL")
        db.execute("UPDATE playlists SET contributors=NULL WHERE kind='playlist'")
    assert logged_in.post("/api/sync").json()["playlists_changed"] == 2
    assert logged_in.post("/api/sync").json()["playlists_changed"] == 2
    assert logged_in.post("/api/sync").json()["playlists_changed"] == 1
    assert logged_in.post("/api/sync").json()["playlists_changed"] == 0
    with database.session() as db:
        assert db.execute("SELECT COUNT(*) FROM playlists WHERE contributors IS NULL").fetchone()[0] == 0
